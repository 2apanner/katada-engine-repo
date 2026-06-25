#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENGINE_REPO="$(cd "$SCRIPT_DIR/.." && pwd)"
ENGINES_DIR="$(cd "$ENGINE_REPO/.." && pwd)"
PILOT_ROOT="$(cd "$ENGINES_DIR/../pilot" && pwd)"

: "${KATADA_PREFIX:?Set KATADA_PREFIX (project storage_prefix)}"

export ENGINE_REPO ENGINES_DIR
cd "$PILOT_ROOT"
python3 - <<'PY'
import os
import sys
import tarfile
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(".").resolve()))
from pilot_s3 import get_s3_client, upload_file, S3_BUCKET

prefix = os.environ["KATADA_PREFIX"]
engine_repo = Path(os.environ["ENGINE_REPO"])
engines_dir = Path(os.environ["ENGINES_DIR"])

client = get_s3_client()
s3_prefix = f"projects/{prefix}/pipeline/engine_repo_v0.1"

def upload(local: Path, key_suffix: str) -> None:
    key = f"{s3_prefix}/{key_suffix}"
    upload_file(client, S3_BUCKET, key, local, skip_existing=False)
    print(f"Uploaded s3://{S3_BUCKET}/{key}")

for name in ("manifest.json", "VERSION"):
    path = engine_repo / name
    if path.is_file():
        upload(path, name)

install_script = engine_repo / "scripts" / "install_stack.py"
upload(install_script, "scripts/install_stack.py")

bootstrap = engine_repo / "scripts" / "colab_bootstrap.py"
if bootstrap.is_file():
    upload(bootstrap, "scripts/colab_bootstrap.py")

for path in sorted((engine_repo / "katada_engine").rglob("*.py")):
    rel = path.relative_to(engine_repo)
    upload(path, str(rel))

for path in sorted((engine_repo / "requirements").glob("*.txt")):
    upload(path, f"requirements/{path.name}")

with tempfile.NamedTemporaryFile(suffix=".tar.gz", delete=False) as tmp:
    tar_path = Path(tmp.name)

with tarfile.open(tar_path, "w:gz") as tar:

    def _filter(member: tarfile.TarInfo) -> tarfile.TarInfo | None:
        if ".git" in member.name.split("/"):
            return None
        return member

    for name in ("katada_vggt_engine", "kat_ppisp", "kat_360extractor"):
        src = engines_dir / name
        if src.is_dir():
            tar.add(src, arcname=name, filter=_filter)

upload(tar_path, "vendor_engines.tar.gz")
tar_path.unlink(missing_ok=True)
print(f"\nColab bundle: s3://{S3_BUCKET}/{s3_prefix}/")
PY
