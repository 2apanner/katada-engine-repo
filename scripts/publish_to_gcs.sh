#!/usr/bin/env bash
# Publish Colab test notebook to GCS.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
NOTEBOOK="$SCRIPT_DIR/../colab/katada_engine_colab.ipynb"

: "${COLAB_GCS_BUCKET:?Set COLAB_GCS_BUCKET (e.g. gs://katada-500219-colab)}"
DEST="${COLAB_GCS_ENGINE_NOTEBOOK_URI:-${COLAB_GCS_BUCKET}/engine_repo_v0.1/katada_engine_colab.ipynb}"

if [[ ! -f "$NOTEBOOK" ]]; then
  echo "Notebook not found: $NOTEBOOK" >&2
  exit 1
fi

echo "Publishing $NOTEBOOK → $DEST"
gsutil cp "$NOTEBOOK" "$DEST"
echo "Done. Set COLAB_GCS_ENGINE_NOTEBOOK_URI=$DEST"
