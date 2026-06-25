#!/usr/bin/env bash
# Build katada/engine:v0.1 from engines/ context (vendors katada_vggt_engine + kat_ppisp).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENGINES_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
IMAGE="${KATADA_ENGINE_IMAGE:-katada/engine:v0.1}"

echo ">> Build context: $ENGINES_DIR"
echo ">> Image tag:     $IMAGE"

docker build \
  -f "$SCRIPT_DIR/Dockerfile" \
  -t "$IMAGE" \
  "$ENGINES_DIR"

echo ""
echo ">> Built $IMAGE"
echo ">> Run:  KATADA_ENGINE_IMAGE=$IMAGE $SCRIPT_DIR/run.sh"
