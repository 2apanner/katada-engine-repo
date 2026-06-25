#!/usr/bin/env python3
"""
Sequential dependency installer for engine_repo v0.1.

Used by:
  - Docker image build (layers run in order — no pip conflicts)
  - Colab notebook (same order as Docker — validates parity)

Order (one after another):
  1 base → 2 pytorch → 3 vggt → 4 train → 5 ppisp → 6 production → 7 verify
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
REQ_DIR = REPO_ROOT / "requirements"
CONSTRAINTS = REQ_DIR / "constraints.txt"

TORCH_INDEX = "https://download.pytorch.org/whl/cu121"


def _log(msg: str) -> None:
    print(msg, flush=True)


def _run(cmd: list[str], *, label: str, check: bool = True) -> int:
    _log(f"\n>> [{label}] {' '.join(cmd)}")
    proc = subprocess.run(cmd, check=False)
    if check and proc.returncode != 0:
        raise RuntimeError(f"{label} failed (exit {proc.returncode})")
    return proc.returncode


def _pip_install(
    args: list[str],
    *,
    label: str,
    constraints: bool = True,
    check: bool = True,
) -> None:
    cmd = [sys.executable, "-m", "pip", "install", "--no-cache-dir", *args]
    if constraints and CONSTRAINTS.is_file():
        cmd.extend(["-c", str(CONSTRAINTS)])
    _run(cmd, label=label, check=check)


def _torch_versions_ok() -> bool:
    try:
        import torch
        import torchvision

        return torch.__version__.startswith("2.3") and torchvision.__version__.startswith("0.18")
    except Exception:
        return False


def layer_base() -> None:
    _pip_install(["-r", str(REQ_DIR / "01-base.txt")], label="LAYER-1-BASE")


def layer_pytorch(*, mode: str) -> None:
    if mode == "colab" and _torch_versions_ok():
        _log(">> [LAYER-2-PYTORCH] Colab torch OK — skip reinstall")
        return
    _pip_install(
        [
            "torch==2.3.1",
            "torchvision==0.18.1",
            "--index-url",
            TORCH_INDEX,
        ],
        label="LAYER-2-PYTORCH",
        constraints=False,
    )


def layer_vggt() -> None:
    _pip_install(["-r", str(REQ_DIR / "02-vggt.txt")], label="LAYER-3-VGGT")


def layer_train() -> None:
    # nerfstudio can try to bump torch — constraints file prevents it
    _pip_install(["-r", str(REQ_DIR / "03-train.txt")], label="LAYER-4-TRAIN")


def layer_ppisp(ppisp_root: Path) -> None:
    if not ppisp_root.is_dir():
        raise FileNotFoundError(f"PPISP not found: {ppisp_root}")
    _pip_install(
        ["--no-deps", "--no-build-isolation", "-e", str(ppisp_root)],
        label="LAYER-5-PPISP",
        constraints=False,
    )
    _pip_install(["matplotlib", "numpy==1.26.1"], label="LAYER-5-PPISP-DEPS", check=False)


def layer_production() -> None:
    _pip_install(["-r", str(REQ_DIR / "04-production.txt")], label="LAYER-6-PRODUCTION")


def layer_extractor(extractor_root: Path) -> None:
    """Kat_360Extractor — CLI deps (PySide6 for headless QCoreApplication)."""
    if not extractor_root.is_dir():
        _log(f">> [LAYER-EXTRACTOR] skip — not found: {extractor_root}")
        return
    req = extractor_root / "requirements.txt"
    if req.is_file():
        _pip_install(["-r", str(req)], label="LAYER-EXTRACTOR", check=False)
    os.environ["KATADA_360EXTRACTOR_ROOT"] = str(extractor_root)


def layer_verify(vggt_root: Path, ppisp_root: Path, engine_repo: Path) -> None:
    env = os.environ.copy()
    paths = [str(vggt_root), str(ppisp_root), str(engine_repo)]
    env["PYTHONPATH"] = ":".join(paths + [env.get("PYTHONPATH", "")])

    checks = [
        ("vggt", "from katada.version import ENGINE_VERSION; print(ENGINE_VERSION)"),
        (
            "ppisp",
            "from ppisp import PPISP; from katada.splatfacto_ppisp import splatfacto_ppisp_method; "
            "print(splatfacto_ppisp_method.config.method_name)",
        ),
        ("engine_repo", "import katada_engine; print(katada_engine.ENGINE_REPO_VERSION)"),
        ("nerfstudio", "import nerfstudio; print('nerfstudio-ok')"),
        ("ultralytics", "import ultralytics; print('ultralytics-ok')"),
    ]
    for name, code in checks:
        _log(f"\n>> [VERIFY-{name}]")
        proc = subprocess.run(
            [sys.executable, "-c", code],
            env=env,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"verify failed: {name}")


def install_all(
    *,
    mode: str,
    vggt_root: Path,
    ppisp_root: Path,
    engine_repo: Path,
    extractor_root: Path | None = None,
    skip_verify: bool = False,
) -> None:
    _log(f">> install_stack mode={mode}")
    layer_base()
    layer_pytorch(mode=mode)
    layer_vggt()
    layer_train()
    layer_ppisp(ppisp_root)
    layer_production()
    if extractor_root is not None:
        layer_extractor(extractor_root)
    if not skip_verify:
        layer_verify(vggt_root, ppisp_root, engine_repo)
    _log("\n>> install_stack complete")


def main() -> int:
    parser = argparse.ArgumentParser(description="Katada engine_repo sequential installer")
    parser.add_argument(
        "--mode",
        choices=("docker", "colab"),
        default="docker",
        help="docker: always reinstall torch; colab: skip torch if compatible",
    )
    parser.add_argument(
        "--vggt-root",
        default=os.environ.get("KATADA_ENGINE_ROOT", "/opt/katada/vendor/katada_vggt_engine"),
    )
    parser.add_argument(
        "--ppisp-root",
        default=os.environ.get("KATADA_PPISP_ROOT", "/opt/katada/vendor/kat_ppisp"),
    )
    parser.add_argument(
        "--engine-repo",
        default=os.environ.get("KATADA_ENGINE_REPO", "/opt/katada/engine_repo"),
    )
    parser.add_argument(
        "--extractor-root",
        default=os.environ.get("KATADA_360EXTRACTOR_ROOT", ""),
        help="Kat_360Extractor path (optional; bundled in Docker / Colab vendor tar)",
    )
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--skip-verify", action="store_true")
    args = parser.parse_args()

    vggt_root = Path(args.vggt_root)
    ppisp_root = Path(args.ppisp_root)
    engine_repo = Path(args.engine_repo)
    extractor_root = Path(args.extractor_root) if args.extractor_root else None

    if args.verify_only:
        layer_verify(vggt_root, ppisp_root, engine_repo)
        return 0

    install_all(
        mode=args.mode,
        vggt_root=vggt_root,
        ppisp_root=ppisp_root,
        engine_repo=engine_repo,
        extractor_root=extractor_root,
        skip_verify=args.skip_verify,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
