#!/usr/bin/env bash
# Run Katada engine_repo v0.1 on local or cloud GPU.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
IMAGE="${KATADA_ENGINE_IMAGE:-katada/engine:v0.1}"

: "${AWS_ACCESS_KEY_ID:?Set AWS_ACCESS_KEY_ID}"
: "${AWS_SECRET_ACCESS_KEY:?Set AWS_SECRET_ACCESS_KEY}"
: "${S3_BUCKET:?Set S3_BUCKET}"
: "${KATADA_STORAGE_PREFIX:?Set KATADA_STORAGE_PREFIX}"

AWS_REGION="${AWS_REGION:-ap-southeast-1}"
MODE="${KATADA_RUN_MODE:-production}"
CONN_MOUNT=()

if [[ -f "${KATADA_CONNECTION_FILE:-./connection.json}" ]]; then
  CONN_MOUNT=(-v "$(cd "$(dirname "${KATADA_CONNECTION_FILE:-./connection.json}")" && pwd)/$(basename "${KATADA_CONNECTION_FILE:-./connection.json}"):/run/connection.json:ro")
fi

echo ">> Image:   $IMAGE"
echo ">> Mode:    $MODE"
echo ">> Project: $KATADA_STORAGE_PREFIX"
echo ">> Bucket:  $S3_BUCKET"

docker run --gpus all --rm \
  "${CONN_MOUNT[@]}" \
  -e AWS_ACCESS_KEY_ID \
  -e AWS_SECRET_ACCESS_KEY \
  -e AWS_REGION \
  -e S3_BUCKET \
  -e KATADA_STORAGE_PREFIX \
  -e S3_ENDPOINT_URL \
  -e HF_TOKEN \
  -e HUGGING_FACE_HUB_TOKEN \
  -e VGGT_CHECKPOINT_URL \
  -e KATADA_VRAM_GB \
  -v katada-work:/workspace \
  "$IMAGE" \
  "$MODE"
