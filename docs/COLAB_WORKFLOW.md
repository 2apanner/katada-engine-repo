# Colab test workflow — engine_repo v0.1

Colab Enterprise cannot run custom Docker images as the runtime. Instead we **validate the same stack and entrypoint** as Docker:

| Docker | Colab |
|--------|-------|
| `install_stack.py --mode docker` | `install_stack.py --mode colab` |
| `python -m katada_engine.run` | `python -m katada_engine.run` |
| Vendor engines COPY at build | `vendor_engines.tar.gz` from S3 |

When Colab passes, the Docker image is trusted for Vast / RunPod later.

---

## Install order (no conflicts)

Layers run **one after another** (never parallel pip):

```
1 base        boto3, pillow, huggingface_hub …
2 pytorch     torch==2.3.1 + torchvision==0.18.1 (Colab skips if already OK)
3 vggt        pycolmap, hydra, lightglue …
4 train       nerfstudio, gsplat (constrained — won't bump torch)
5 ppisp       pip install --no-deps -e kat_ppisp
6 production  ultralytics
7 verify      import all components
```

Pinned in `requirements/constraints.txt`.

---

## One-time setup

### 1. Build Docker (local GPU machine or CI)

```bash
cd production/dev/engines
chmod +x engine_repo_v0.1/docker/*.sh engine_repo_v0.1/scripts/*.sh
./engine_repo_v0.1/docker/build.sh
```

First build: 20–40 min (PyTorch + nerfstudio + PPISP CUDA compile).

### 2. Publish Colab notebook to GCS

```bash
export COLAB_GCS_BUCKET=gs://katada-500219-colab
./engine_repo_v0.1/scripts/publish_to_gcs.sh
# → COLAB_GCS_ENGINE_NOTEBOOK_URI=gs://.../engine_repo_v0.1/katada_engine_colab.ipynb
```

### 3. Publish engine bundle to project S3

**Automatic:** Katada App publishes on **Start production** (`engine_bundle_publish.py`).

Manual (dev):

```bash
export KATADA_PREFIX=marina-tower-east-a1b2c3d4
cd production/dev/pilot   # uses pilot_s3.py + .env AWS creds
../engines/engine_repo_v0.1/scripts/publish_to_s3.sh
```

Uploads to `projects/{prefix}/pipeline/engine_repo_v0.1/`.

---

## Run on Colab Enterprise

### Option A — App triggers (production)

Set in `katada_app/.env`:

```env
COLAB_GCS_ENGINE_NOTEBOOK_URI=gs://katada-500219-colab/engine_repo_v0.1/katada_engine_colab.ipynb
```

(Wire app to use this notebook for new jobs — or trigger manually below.)

### Option B — Manual trigger

```bash
export COLAB_GCP_PROJECT=...
export COLAB_REGION=...
export COLAB_RUNTIME_TEMPLATE=katada-production
export COLAB_SERVICE_ACCOUNT=...
export COLAB_GCS_OUTPUT_URI=gs://katada-500219-colab/executions/
export COLAB_GCS_ENGINE_NOTEBOOK_URI=gs://.../katada_engine_colab.ipynb
export COLAB_DISPLAY_NAME=engine-v01-test-marina

./engine_repo_v0.1/scripts/trigger_colab.sh
```

### Colab runtime env vars

Set on the Colab Enterprise runtime template or execution:

| Var | Example |
|-----|---------|
| `KATADA_PREFIX` | `marina-tower-east-a1b2c3d4` |
| `S3_BUCKET` / `KATADA_BUCKET` | `katadas3` |
| `AWS_ACCESS_KEY_ID` | from app |
| `AWS_SECRET_ACCESS_KEY` | from app |
| `AWS_REGION` | `ap-southeast-1` |
| `HF_TOKEN` | optional |

---

## Notebook cells (summary)

1. Set `KATADA_PREFIX`, `S3_BUCKET`, AWS creds on runtime
2. **Bootstrap:** `python3 colab_bootstrap.py --install --fetch-connection --run`
   - Fetches `projects/{prefix}/pipeline/engine_repo_v0.1/` from S3
   - Extracts `vendor_engines.tar.gz` (vggt + ppisp + kat_360extractor)
   - Runs `install_stack.py --mode colab`
   - Loads `pipeline/connection.json` (includes `pipeline_tuning`)
   - Runs `python -m katada_engine.run`

---

## Verify Docker locally (optional)

```bash
export AWS_ACCESS_KEY_ID=... AWS_SECRET_ACCESS_KEY=...
export S3_BUCKET=katadas3 KATADA_STORAGE_PREFIX=your-prefix
./engine_repo_v0.1/docker/run.sh
```

---

## Troubleshooting

| Issue | Fix |
|-------|-----|
| torch/torchvision mismatch after nerfstudio | Re-run `install_stack.py` — constraints pin versions |
| PPISP build fails | Need CUDA devel image (Docker) or Colab GPU runtime |
| connection.json not found | App must write `pipeline/connection.json` before trigger |
| raw zip missing | Upload footage first → `raw/ingest/images.zip` |

---

## Next: Vast.ai

Once Colab green:

```bash
docker tag katada/engine:v0.1 your-registry/katada-engine:0.1
docker push your-registry/katada-engine:0.1
```

Same `connection.json` + `katada_engine.run` inside container.
