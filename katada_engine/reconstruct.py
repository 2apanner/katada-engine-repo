"""VGGT + splatfacto / PPISP reconstruction with v2 S3 upload."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from katada.connection import ConnectionSettings
from katada.reconstruct import (
    apply_checkpoint_env,
    run_full_reconstruction,
    run_ns_process_colmap,
)
from katada.batch_plan import vggt_batch_plan_from_vram
from katada.pipeline import copy_scene_images, engine_root, run_demo_colmap
from katada.version import ENGINE_VERSION

from katada_engine.options import normalize_model, output_stem
from katada_engine.s3_upload import upload_reconstruction_outputs


def _log(msg: str) -> None:
    print(msg, flush=True)


def _ensure_ppisp_registered() -> None:
    ppisp_root = os.environ.get("KATADA_PPISP_ROOT", "/opt/katada/vendor/kat_ppisp")
    if ppisp_root not in sys.path:
        sys.path.insert(0, ppisp_root)
    try:
        from ppisp import PPISP  # noqa: F401
        from katada.splatfacto_ppisp import splatfacto_ppisp_method  # noqa: F401

        _log(">> PPISP stack ready (splatfacto-ppisp)")
    except Exception as exc:
        raise RuntimeError(f"PPISP not available in image: {exc}") from exc


def _connection_settings(conn: dict[str, Any]) -> ConnectionSettings:
    settings = ConnectionSettings.from_dict(conn)
    settings.validate()
    return settings


def _run_splatfacto(
    processed_dir: Path,
    work_dir: Path,
    *,
    train_iters: int,
    output_stem_name: str,
    model: str,
    ppisp_activation_ratio: float | None = None,
) -> Path:
    ns_method = "splatfacto-ppisp" if normalize_model(model) == "ppisp" else "splatfacto"
    if ns_method == "splatfacto-ppisp":
        _ensure_ppisp_registered()

    train_dir = work_dir / "nerfstudio_outputs"
    output_dir = work_dir / "outputs"
    export_dir = work_dir / "nerfstudio_export"
    output_dir.mkdir(parents=True, exist_ok=True)

    if train_dir.exists():
        shutil.rmtree(train_dir)

    _log(f"\n=== Train {ns_method} ({train_iters} iters) ===")
    train_cmd = [
        "ns-train",
        ns_method,
        "--data",
        str(processed_dir),
        "--vis",
        "tensorboard",
        "--viewer.quit-on-train-completion",
        "True",
        "--max-num-iterations",
        str(train_iters),
        "--output-dir",
        str(train_dir),
        "--logging.steps-per-log",
        "100",
        "--pipeline.model.camera-optimizer.mode",
        "off",
        "--steps-per-eval-image",
        "0",
        "--steps-per-eval-all-images",
        "0",
        "--pipeline.model.use-absgrad",
        "False",
    ]
    if ns_method == "splatfacto-ppisp":
        activation = ppisp_activation_ratio if ppisp_activation_ratio is not None else 0.8
        train_cmd.extend(
            [
                "--pipeline.model.ppisp-max-optimization-iters",
                str(train_iters),
                "--pipeline.model.ppisp-controller-activation-ratio",
                str(activation),
                "--pipeline.model.num-cameras",
                "1",
            ]
        )

    proc = subprocess.run(train_cmd, env=os.environ.copy())
    if proc.returncode != 0:
        raise RuntimeError(f"ns-train {ns_method} failed (exit {proc.returncode})")

    configs = sorted(train_dir.glob("**/config.yml"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not configs:
        raise RuntimeError("Nerfstudio finished but config.yml not found")

    if export_dir.exists():
        shutil.rmtree(export_dir)
    export_dir.mkdir(parents=True)

    _log("\n=== Export gaussian splat ===")
    from katada.reconstruct import _ensure_ns_export_deps, _ns_export_env

    _ensure_ns_export_deps()
    export_proc = subprocess.run(
        [
            "ns-export",
            "gaussian-splat",
            "--load-config",
            str(configs[0]),
            "--output-dir",
            str(export_dir),
        ],
        env={**os.environ, **_ns_export_env()},
    )
    if export_proc.returncode != 0:
        raise RuntimeError(f"ns-export failed (exit {export_proc.returncode})")

    for pattern in ("*.splat", "*.ply"):
        matches = sorted(export_dir.glob(pattern), key=lambda p: p.stat().st_size, reverse=True)
        if matches:
            dest = output_dir / f"{output_stem_name}{matches[0].suffix}"
            shutil.copy2(matches[0], dest)
            _log(f">> Output: {dest} ({dest.stat().st_size / 1024 / 1024:.1f} MB)")
            return dest

    raise RuntimeError("Export produced no .splat or .ply file")


def run_vggt_reconstruction(
    input_dir: Path,
    work_dir: Path,
    conn: dict[str, Any],
) -> tuple[Path, Path]:
    """Run VGGT poses + splatfacto/PPISP train. Returns (output_file, processed_dir)."""
    settings = _connection_settings(conn)
    model = normalize_model(conn.get("model"))
    stem = output_stem(
        settings.storage_prefix,
        model,
        conn.get("shot_name"),
    )

    _log(f"\n=== VGGT + 3DGS (engine v{ENGINE_VERSION}, model={model}) ===")
    _log(f">> Output stem: {stem}")

    if not (engine_root() / "demo_colmap.py").is_file():
        raise FileNotFoundError(f"VGGT engine missing at {engine_root()}")

    os.environ.update(apply_checkpoint_env(settings))

    scene_dir = work_dir / "facade_scene"
    processed_dir = work_dir / "nerfstudio_processed"
    if scene_dir.exists():
        shutil.rmtree(scene_dir)
    scene_dir.mkdir(parents=True, exist_ok=True)

    frame_count = copy_scene_images(input_dir, scene_dir, max_frames=None)
    batch_plan = vggt_batch_plan_from_vram(float(os.environ.get("KATADA_VRAM_GB", "24")), frame_count)
    vggt_opts = conn.get("vggt") or {}
    recon_opts = conn.get("reconstruction") or {}

    raw_batch = vggt_opts.get("batch_size")
    if raw_batch is not None and int(raw_batch) > 0:
        batch_size = int(raw_batch)
    else:
        batch_size = batch_plan["vggt_batch_size"]

    raw_overlap = vggt_opts.get("batch_overlap")
    if raw_overlap is not None and int(raw_overlap) >= 0:
        batch_overlap = int(raw_overlap)
    else:
        batch_overlap = batch_plan["vggt_batch_overlap"]

    if "use_bundle_adjustment" in vggt_opts:
        use_ba = bool(vggt_opts["use_bundle_adjustment"])
    else:
        use_ba = settings.quality_tier in ("balanced", "full") and batch_plan.get("vggt_single_pass", False)

    inference_resolution = int(vggt_opts.get("inference_resolution") or 518)
    building_focus = bool(vggt_opts.get("building_focus", False))
    mask_trees = bool(vggt_opts.get("mask_trees", False))
    train_iters = int(conn.get("train_iters") or recon_opts.get("train_iters") or settings.train_iters)
    ppisp_activation = recon_opts.get("ppisp_controller_activation_ratio")
    ppisp_activation_ratio = float(ppisp_activation) if ppisp_activation is not None else None

    _log(
        f"\n=== VGGT poses ({settings.quality_tier}, {frame_count} frames, "
        f"res={inference_resolution}, BA={'on' if use_ba else 'off'}) ==="
    )
    run_demo_colmap(
        scene_dir,
        use_ba=use_ba,
        batch_size=batch_size,
        batch_overlap=batch_overlap,
        inference_resolution=inference_resolution,
        building_focus=building_focus,
        mask_trees=mask_trees,
    )
    run_ns_process_colmap(scene_dir, processed_dir)

    output_file = _run_splatfacto(
        processed_dir,
        work_dir,
        train_iters=train_iters,
        output_stem_name=stem,
        model=model,
        ppisp_activation_ratio=ppisp_activation_ratio,
    )
    return output_file, processed_dir


def run_pilot_reconstruction(
    input_dir: Path,
    work_dir: Path,
    conn: dict[str, Any],
) -> tuple[Path, Path]:
    """Thin wrapper around katada.run_pilot reconstruct path."""
    settings = _connection_settings(conn)
    os.environ.update(apply_checkpoint_env(settings))
    output_file = run_full_reconstruction(input_dir, work_dir, settings)
    processed_dir = work_dir / "nerfstudio_processed"
    return output_file, processed_dir


def run_and_upload(
    s3,
    bucket: str,
    input_dir: Path,
    work_dir: Path,
    conn: dict[str, Any],
) -> Path:
    pipeline = str(conn.get("pipeline") or "prod")
    output_file, processed_dir = run_vggt_reconstruction(input_dir, work_dir, conn)

    log_path = work_dir / "outputs" / "engine_run.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(
        f"engine_version={ENGINE_VERSION}\n"
        f"model={conn.get('model')}\n"
        f"output={output_file.name}\n"
        f"bytes={output_file.stat().st_size}\n",
        encoding="utf-8",
    )

    upload_reconstruction_outputs(
        s3,
        bucket,
        conn["storage_prefix"],
        output_file,
        pipeline=pipeline,
        processed_dir=processed_dir,
        log_file=log_path,
    )
    return output_file
