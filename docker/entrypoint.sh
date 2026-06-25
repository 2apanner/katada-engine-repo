#!/usr/bin/env bash
# Katada engine_repo v0.1 entrypoint
set -euo pipefail

export PYTHONPATH="${KATADA_ENGINE_ROOT}:${KATADA_PPISP_ROOT}:${KATADA_ENGINE_REPO}:${PYTHONPATH:-}"
export KATADA_360EXTRACTOR_ROOT="${KATADA_360EXTRACTOR_ROOT:-/opt/katada/vendor/kat_360extractor}"
export KATADA_WORK_DIR="${KATADA_WORK_DIR:-/workspace}"

cmd="${1:-production}"
shift || true

case "$cmd" in
  help|-h)
    cat <<EOF
Katada engine_repo v0.1 — unified GPU pipeline image

  production [--connection-file PATH]   Full pipeline (extract + defects + 3DGS)
  pilot       [--connection-file PATH]   VGGT + splatfacto only (legacy pilot lane)
  version                              Print pinned versions
  shell                                Interactive bash

Connection (pick one):
  A) Mount:  -v ./connection.json:/run/connection.json:ro
  B) Env:    AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, S3_BUCKET, KATADA_STORAGE_PREFIX

Optional: HF_TOKEN, VGGT_CHECKPOINT_URL, KATADA_WORK_DIR
EOF
    ;;
  version)
    python3 -c "from katada.version import ENGINE_VERSION; from katada_engine import ENGINE_REPO_VERSION; print(f'engine_repo={ENGINE_REPO_VERSION} vggt={ENGINE_VERSION}')"
    ;;
  production|prod|run)
    exec python3 -m katada_engine.run "$@"
    ;;
  pilot)
    exec python3 -m katada.run_pilot "$@"
    ;;
  shell|bash)
    exec bash
    ;;
  *)
    exec "$cmd" "$@"
    ;;
esac
