#!/usr/bin/env python3
"""
Katada engine_repo v0.1 — full production pipeline entry.

  connection.json → S3 download → extract → defects + reconstruct → S3 upload
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from katada_engine import ENGINE_REPO_VERSION
from katada_engine.options import build_production_connection, slugify_shot_name
from katada_engine.completion import notify_production_complete
from katada_engine.reconstruct import run_and_upload
from katada_engine.s3_client import download_raw_zip, load_connection_file, make_s3_client
from katada_engine.s3_upload import upload_defects_bundle, upload_extract_meta, upload_frames_bundle
from katada_engine.steps.defect_detect import run_defect_detection
from katada_engine.steps.extract_360 import run_extract_360


def _log(msg: str) -> None:
    print(msg, flush=True)


def _default_work_dir() -> Path:
    for candidate in (
        Path(os.environ.get("KATADA_WORK_DIR", "")),
        Path("/workspace/katada"),
        Path("/tmp/katada"),
    ):
        if not str(candidate):
            continue
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            return candidate
        except OSError:
            continue
    return Path("/tmp/katada")


def _merge_connection(conn: dict, updated: dict) -> dict:
    merged = dict(updated)
    for key in (
        "aws_access_key_id",
        "aws_secret_access_key",
        "aws_region",
        "s3_endpoint_url",
        "bucket",
        "github_token",
        "hf_token",
        "vggt_checkpoint_url",
        "vggt_repo",
        "engine_repo",
        "ppisp_repo",
    ):
        if conn.get(key) and not merged.get(key):
            merged[key] = conn[key]
    return merged


def _defect_worker(
    frames_dir: Path,
    findings_path: Path,
    assets_dir: Path,
    options: dict,
    errors: list[str],
) -> None:
    try:
        run_defect_detection(
            frames_dir,
            findings_path,
            options=options,
            assets_dir=assets_dir,
        )
    except Exception as exc:
        errors.append(f"defect_detection: {exc}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Katada engine_repo v0.1 production pipeline")
    parser.add_argument(
        "--connection-file",
        default=os.getenv("KATADA_CONNECTION_FILE", "/run/connection.json"),
        help="Path to connection.json",
    )
    parser.add_argument("--prefix", default=None, help="Override storage_prefix")
    parser.add_argument("--shot-name", default=None)
    parser.add_argument("--model", default="ppisp")
    parser.add_argument("--profile", default="production", choices=["preview", "production", "hero"])
    parser.add_argument("--work-dir", default=None)
    parser.add_argument("--skip-defects", action="store_true")
    parser.add_argument("--skip-extract", action="store_true", help="Use zip frames as-is")
    args = parser.parse_args()

    _log(f">> Katada engine_repo v{ENGINE_REPO_VERSION}")

    conn_path = Path(args.connection_file)
    conn = load_connection_file(conn_path) if conn_path.is_file() else {}

    prefix = args.prefix or conn.get("storage_prefix") or os.getenv("KATADA_STORAGE_PREFIX")
    if not prefix:
        print("ERROR: storage_prefix required", file=sys.stderr)
        return 1

    updated = build_production_connection(
        prefix,
        shot_name=args.shot_name or conn.get("shot_name"),
        model=args.model or conn.get("model") or "ppisp",
        frame_count=conn.get("frame_count"),
        profile=args.profile or conn.get("profile") or "production",
        pose_engine=conn.get("pose_engine") or "auto",
        extract_360=conn.get("extract_360"),
        defect_detection=conn.get("defect_detection"),
    )
    conn = _merge_connection(conn, updated)

    for required in ("aws_access_key_id", "aws_secret_access_key", "bucket"):
        if not conn.get(required) and os.getenv(required.upper()):
            conn[required] = os.getenv(required.upper())

    bucket = str(conn["bucket"])
    s3 = make_s3_client(conn)
    shot_slug = slugify_shot_name(conn.get("shot_name") or prefix)

    work_dir = Path(args.work_dir).resolve() if args.work_dir else _default_work_dir()
    work_dir.mkdir(parents=True, exist_ok=True)

    raw_zip = work_dir / "images.zip"
    frames_dir = work_dir / "extracted_frames"
    findings_path = work_dir / "findings.json"
    defects_assets = work_dir / "defects_ai"

    download_raw_zip(s3, bucket, prefix, raw_zip)

    extract_opts = conn.get("extract_360") or {}
    keyframes_dir: Path | None = None
    full_dir: Path | None = None

    if not args.skip_extract and extract_opts.get("enabled", True):
        _log("\n=== 360° preprocessing ===")
        extract_meta = run_extract_360(
            raw_zip,
            frames_dir,
            options=extract_opts,
            work_dir=work_dir,
        )
        keyframes_dir = Path(extract_meta.get("keyframes_dir") or work_dir / "keyframes")
        full_dir = Path(extract_meta.get("full_equirect_dir") or work_dir / "full_equirect")
    else:
        if frames_dir.exists():
            shutil.rmtree(frames_dir)
        frames_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(raw_zip, "r") as zf:
            zf.extractall(frames_dir)
        extract_meta = {
            "method": "passthrough",
            "pinhole_count": len(list(frames_dir.glob("*.jpg"))),
        }

    _log("\n=== Upload frames (v2) ===")
    frame_stats = upload_frames_bundle(
        s3,
        bucket,
        prefix,
        pinhole_dir=frames_dir,
        keyframes_dir=keyframes_dir if keyframes_dir and keyframes_dir.is_dir() else None,
        full_dir=full_dir if full_dir and full_dir.is_dir() else None,
        shot_slug=shot_slug,
        extract_meta=extract_meta,
    )
    _log(f">> Frame upload: {frame_stats}")

    meta_path = frames_dir / "extract_360.meta.json"
    if meta_path.is_file():
        upload_extract_meta(s3, bucket, prefix, meta_path)

    defect_opts = conn.get("defect_detection") or {}
    defect_errors: list[str] = []
    recon_error: list[str] = []

    def recon_worker() -> None:
        try:
            run_and_upload(s3, bucket, frames_dir, work_dir, conn)
        except Exception as exc:
            recon_error.append(str(exc))

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = []
        if not args.skip_defects and defect_opts.get("enabled", True):
            futures.append(
                pool.submit(
                    _defect_worker,
                    frames_dir,
                    findings_path,
                    defects_assets,
                    defect_opts,
                    defect_errors,
                )
            )
        else:
            findings_path.write_text(
                json.dumps({"enabled": False, "detections": []}, indent=2),
                encoding="utf-8",
            )

        futures.append(pool.submit(recon_worker))

        for future in as_completed(futures):
            future.result()

    if defect_errors:
        for err in defect_errors:
            _log(f"WARNING: {err}")

    _log("\n=== Upload defects (v2) ===")
    upload_defects_bundle(
        s3,
        bucket,
        prefix,
        findings_path,
        crops_dir=defects_assets / "crops" if (defects_assets / "crops").is_dir() else None,
        overlays_dir=defects_assets / "overlays" if (defects_assets / "overlays").is_dir() else None,
    )

    if recon_error:
        _log(f"ERROR: reconstruction failed: {recon_error[0]}")
        return 1

    _log("\n=== ENGINE PIPELINE COMPLETE ===")
    _log(f"Frames:   s3://{bucket}/projects/{prefix}/processed/frames/")
    _log(f"3DGS:     s3://{bucket}/projects/{prefix}/processed/reconstruction/production/")
    _log(f"Defects:  s3://{bucket}/projects/{prefix}/processed/defects/ai/")

    if notify_production_complete(conn):
        _log("App notified — production job marked done in Postgres")
    else:
        _log("App callback skipped or failed — status poll will sync from S3")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
