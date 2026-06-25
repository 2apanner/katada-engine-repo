#!/usr/bin/env python3
"""
Colab runtime bootstrap — download engine_repo bundle from S3, install, optionally run.

Same stack as Docker (`install_stack.py --mode colab`), but vendors come from S3
instead of image COPY.

Usage (Colab / Vertex):
  export KATADA_PREFIX=marina-tower-east-a1b2c3d4
  export S3_BUCKET=katadas3
  export AWS_ACCESS_KEY_ID=... AWS_SECRET_ACCESS_KEY=... AWS_REGION=ap-southeast-1
  python3 colab_bootstrap.py --install
  python3 colab_bootstrap.py --run --connection-file /content/katada_connection.json
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tarfile
from pathlib import Path

import boto3

BUNDLE_SUFFIX = "pipeline/engine_repo_v0.1"
VENDOR_NAMES = ("katada_vggt_engine", "kat_ppisp", "kat_360extractor")


def _log(msg: str) -> None:
    print(msg, flush=True)


def _s3_client():
    return boto3.client(
        "s3",
        aws_access_key_id=os.environ["AWS_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["AWS_SECRET_ACCESS_KEY"],
        region_name=os.environ.get("AWS_REGION", "ap-southeast-1"),
    )


def _fetch(s3, bucket: str, key: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    obj = s3.get_object(Bucket=bucket, Key=key)
    dest.write_bytes(obj["Body"].read())
    _log(f"Fetched s3://{bucket}/{key}")


def download_bundle(
    *,
    prefix: str,
    bucket: str,
    engine_repo: Path,
    vendor_root: Path,
) -> Path:
    """Download engine_repo + vendor tar from project S3 prefix."""
    s3 = _s3_client()
    bundle_prefix = f"projects/{prefix}/{BUNDLE_SUFFIX}"

    for name in ("manifest.json", "VERSION"):
        key = f"{bundle_prefix}/{name}"
        try:
            _fetch(s3, bucket, key, engine_repo / name)
        except Exception as exc:
            _log(f"Skip {name}: {exc}")

    _fetch(s3, bucket, f"{bundle_prefix}/scripts/install_stack.py", engine_repo / "scripts" / "install_stack.py")
    bootstrap_key = f"{bundle_prefix}/scripts/colab_bootstrap.py"
    try:
        _fetch(s3, bucket, bootstrap_key, engine_repo / "scripts" / "colab_bootstrap.py")
    except Exception:
        pass

    paginator = s3.get_paginator("list_objects_v2")
    for sub in ("katada_engine/", "requirements/"):
        for page in paginator.paginate(Bucket=bucket, Prefix=f"{bundle_prefix}/{sub}"):
            for obj in page.get("Contents", []):
                rel = obj["Key"][len(bundle_prefix) + 1 :]
                _fetch(s3, bucket, obj["Key"], engine_repo / rel)

    vendor_tar = engine_repo / "vendor_engines.tar.gz"
    _fetch(s3, bucket, f"{bundle_prefix}/vendor_engines.tar.gz", vendor_tar)
    vendor_root.mkdir(parents=True, exist_ok=True)
    with tarfile.open(vendor_tar, "r:gz") as tar:
        tar.extractall(vendor_root)
    _log(f"Vendor engines extracted to {vendor_root}")
    return engine_repo


def load_connection_from_s3(*, prefix: str, bucket: str, dest: Path) -> dict:
    s3 = _s3_client()
    for key in (
        f"projects/{prefix}/pipeline/connection.json",
        f"projects/{prefix}/pilot/connection.json",
    ):
        try:
            obj = s3.get_object(Bucket=bucket, Key=key)
            conn = json.loads(obj["Body"].read())
            conn["pipeline"] = "prod"
            dest.write_text(json.dumps(conn, indent=2), encoding="utf-8")
            _log(f"Loaded connection from {key}")
            tuning = conn.get("pipeline_tuning")
            if tuning:
                _log(f"Pipeline tuning profile={tuning.get('profile')}")
            return conn
        except Exception as exc:
            _log(f"Skip {key}: {exc}")
    raise RuntimeError("connection.json not found — start production from Katada App first")


def install_stack(engine_repo: Path, vendor_root: Path) -> None:
    vggt_root = vendor_root / "katada_vggt_engine"
    ppisp_root = vendor_root / "kat_ppisp"
    extractor_root = vendor_root / "kat_360extractor"

    os.environ["KATADA_ENGINE_ROOT"] = str(vggt_root)
    os.environ["KATADA_PPISP_ROOT"] = str(ppisp_root)
    os.environ["KATADA_ENGINE_REPO"] = str(engine_repo)
    if extractor_root.is_dir():
        os.environ["KATADA_360EXTRACTOR_ROOT"] = str(extractor_root)
    os.environ["PYTHONPATH"] = ":".join(
        [str(vggt_root), str(ppisp_root), str(engine_repo), os.environ.get("PYTHONPATH", "")]
    )

    subprocess.run(["apt-get", "update", "-qq"], check=False)
    subprocess.run(["apt-get", "install", "-y", "-qq", "ffmpeg", "git"], check=False)

    cmd = [
        sys.executable,
        str(engine_repo / "scripts" / "install_stack.py"),
        "--mode",
        "colab",
        "--vggt-root",
        str(vggt_root),
        "--ppisp-root",
        str(ppisp_root),
        "--engine-repo",
        str(engine_repo),
    ]
    if extractor_root.is_dir():
        cmd.extend(["--extractor-root", str(extractor_root)])
    _log(f">> {' '.join(cmd)}")
    proc = subprocess.run(cmd)
    if proc.returncode != 0:
        raise RuntimeError("install_stack failed")


def run_pipeline(connection_file: Path, work_dir: Path) -> int:
    os.environ["KATADA_WORK_DIR"] = str(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, "-m", "katada_engine.run", "--connection-file", str(connection_file)]
    _log(f">> {' '.join(cmd)}")
    return subprocess.call(cmd)


def main() -> int:
    parser = argparse.ArgumentParser(description="Katada Colab S3 bootstrap")
    parser.add_argument("--prefix", default=os.environ.get("KATADA_PREFIX", "").strip())
    parser.add_argument("--bucket", default=os.environ.get("KATADA_BUCKET") or os.environ.get("S3_BUCKET", ""))
    parser.add_argument("--engine-repo", default="/content/engine_repo")
    parser.add_argument("--vendor-root", default="/content/vendor")
    parser.add_argument("--work-dir", default="/content/katada_work")
    parser.add_argument("--connection-file", default="/content/katada_connection.json")
    parser.add_argument("--install", action="store_true", help="Download S3 bundle + install_stack")
    parser.add_argument("--fetch-connection", action="store_true", help="Load connection.json from S3")
    parser.add_argument("--run", action="store_true", help="Run katada_engine.run")
    args = parser.parse_args()

    if not args.prefix:
        raise SystemExit("Set KATADA_PREFIX or pass --prefix")
    if not args.bucket:
        raise SystemExit("Set S3_BUCKET or KATADA_BUCKET")

    engine_repo = Path(args.engine_repo)
    vendor_root = Path(args.vendor_root)
    connection_file = Path(args.connection_file)

    if args.install or not (engine_repo / "scripts" / "install_stack.py").is_file():
        download_bundle(
            prefix=args.prefix,
            bucket=args.bucket,
            engine_repo=engine_repo,
            vendor_root=vendor_root,
        )
        install_stack(engine_repo, vendor_root)

    if args.fetch_connection or not connection_file.is_file():
        load_connection_from_s3(prefix=args.prefix, bucket=args.bucket, dest=connection_file)

    if args.run:
        return run_pipeline(connection_file, Path(args.work_dir))

    _log("Bootstrap complete (use --run to start pipeline)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
