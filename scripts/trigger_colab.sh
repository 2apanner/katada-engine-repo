#!/usr/bin/env bash
# Trigger Colab Enterprise execution for engine_repo v0.1 test workflow.
set -euo pipefail

: "${COLAB_GCP_PROJECT:?Set COLAB_GCP_PROJECT}"
: "${COLAB_REGION:?Set COLAB_REGION}"
: "${COLAB_RUNTIME_TEMPLATE:?Set COLAB_RUNTIME_TEMPLATE}"
: "${COLAB_SERVICE_ACCOUNT:?Set COLAB_SERVICE_ACCOUNT}"

NOTEBOOK_URI="${COLAB_GCS_ENGINE_NOTEBOOK_URI:-}"
if [[ -z "$NOTEBOOK_URI" ]]; then
  echo "Set COLAB_GCS_ENGINE_NOTEBOOK_URI (run publish_to_gcs.sh first)" >&2
  exit 1
fi

: "${COLAB_GCS_OUTPUT_URI:?Set COLAB_GCS_OUTPUT_URI}"

DISPLAY_NAME="${COLAB_DISPLAY_NAME:-katada-engine-v0.1}"
TIMEOUT="${COLAB_EXECUTION_TIMEOUT:-24h}"

echo "Creating Colab Enterprise execution: $DISPLAY_NAME"
echo "Notebook: $NOTEBOOK_URI"

gcloud colab executions create \
  --project="$COLAB_GCP_PROJECT" \
  --region="$COLAB_REGION" \
  --display-name="$DISPLAY_NAME" \
  --runtime-template="$COLAB_RUNTIME_TEMPLATE" \
  --gcs-notebook-uri="$NOTEBOOK_URI" \
  --gcs-output-uri="$COLAB_GCS_OUTPUT_URI" \
  --service-account="$COLAB_SERVICE_ACCOUNT" \
  --execution-timeout="$TIMEOUT"
