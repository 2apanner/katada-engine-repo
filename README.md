# Katada engine_repo v0.1

Single orchestrator with **two delivery paths** — same pipeline, same `connection.json` + pipeline tuning:

| Path | Doc |
|------|-----|
| **Docker** (Vast / RunPod) | Pre-baked image — `docker/build.sh` |
| **Colab** (S3 bootstrap) | Download bundle → `colab_bootstrap.py` |

See **[docs/DELIVERY.md](./docs/DELIVERY.md)** for the full split.

Single pre-baked Docker image with **all** cloud pipeline components:

| Component | Source | Role |
|-----------|--------|------|
| **katada_vggt_engine** | `../katada_vggt_engine` | VGGT pose + building masks |
| **kat_ppisp** | `../kat_ppisp` | PPISP photometric + `splatfacto-ppisp` |
| **nerfstudio + splatfacto** | pip (in image) | 3D Gaussian training + export |
| **Kat_360Extractor** | bundled in image / S3 tar | 360° → pinhole (tuning via `extract_360` in connection) |
| **YOLOv8** | ultralytics | AI defect detection |
| **katada_engine** | this repo | Orchestrator + v2 S3 upload |

## Layout

```
engine_repo_v0.1/
├── manifest.json              # Pinned versions (from test_production)
├── requirements.txt           # Merged pip deps
├── katada_engine/
│   ├── run.py                 # Full production entry
│   ├── reconstruct.py         # VGGT + PPISP + S3 upload
│   ├── options.py             # connection.json builder
│   ├── storage_layout.py      # v2 S3 keys
│   ├── s3_client.py / s3_upload.py
│   └── steps/
│       ├── extract_360.py
│       └── defect_detect.py
└── docker/
    ├── Dockerfile             # Build context = engines/ (parent)
    ├── build.sh
    ├── run.sh
    └── entrypoint.sh
```

Vendor engines are **not duplicated** — the Dockerfile `COPY`s sibling folders
`katada_vggt_engine/`, `kat_ppisp/`, and `kat_360extractor/` at build time.
Colab downloads the same trio as `vendor_engines.tar.gz` from S3.

## Colab test workflow (recommended first)

Colab validates the **same** `install_stack.py` + `katada_engine.run` as Docker.

See [docs/COLAB_WORKFLOW.md](./docs/COLAB_WORKFLOW.md).

```bash
# 1. Publish notebook to GCS
COLAB_GCS_BUCKET=gs://katada-500219-colab ./scripts/publish_to_gcs.sh

# 2. Publish engine bundle to project S3 (after footage upload)
KATADA_PREFIX=your-prefix ./scripts/publish_to_s3.sh

# 3. Trigger Colab Enterprise
COLAB_GCS_ENGINE_NOTEBOOK_URI=gs://.../katada_engine_colab.ipynb ./scripts/trigger_colab.sh
```

## Install order (Docker + Colab)

Layers install **sequentially** to avoid pip conflicts:

```
01-base → pytorch → 02-vggt → 03-train → ppisp (--no-deps) → 04-production → verify
```

Managed by `scripts/install_stack.py` + `requirements/constraints.txt`.

## Build Docker

Requires Docker + NVIDIA GPU driver on the host (for runtime; build is CPU-only).

```bash
cd production/dev/engines
chmod +x engine_repo_v0.1/docker/*.sh
./engine_repo_v0.1/docker/build.sh
```

Image tag: `katada/engine:v0.1` (override with `KATADA_ENGINE_IMAGE`).

First build downloads PyTorch + nerfstudio + compiles PPISP CUDA — **15–30 min**.

## Run (full production pipeline)

```bash
export AWS_ACCESS_KEY_ID=...
export AWS_SECRET_ACCESS_KEY=...
export AWS_REGION=ap-southeast-1
export S3_BUCKET=katadas3
export KATADA_STORAGE_PREFIX=marina-tower-east-a1b2c3d4

# Optional: mount connection.json from app
export KATADA_CONNECTION_FILE=/path/to/connection.json

./engine_repo_v0.1/docker/run.sh
```

Or manually:

```bash
docker run --gpus all --rm \
  -v ./connection.json:/run/connection.json:ro \
  -e AWS_ACCESS_KEY_ID -e AWS_SECRET_ACCESS_KEY \
  -e S3_BUCKET -e KATADA_STORAGE_PREFIX \
  -v katada-work:/workspace \
  katada/engine:v0.1 production
```

## Pipeline flow

```
S3 raw/ingest/images.zip
  → 360° extract (keyframes + pinhole)
  → parallel: YOLOv8 defects | VGGT → PPISP → splatfacto
  → S3 processed/frames/, reconstruction/production/, defects/ai/
```

## Modes

| Command | Description |
|---------|-------------|
| `production` | Full ML pipeline (default) |
| `pilot` | VGGT + splatfacto only (`katada.run_pilot`) |
| `version` | Print engine versions |
| `shell` | Debug shell |

## vs Colab notebook path

| | Colab Enterprise | engine_repo Docker |
|--|------------------|-------------------|
| Cold start | git clone + pip each run | Pre-baked |
| Runner | Notebook cells | `python -m katada_engine.run` |
| Best for | Google-managed GPU | Vast.ai, RunPod, custom GPU |
| S3 contract | Same `connection.json` + v2 layout | Same |

## Push to registry (Vast / cloud)

```bash
docker tag katada/engine:v0.1 your-registry/katada-engine:0.1
docker push your-registry/katada-engine:0.1
```

Store image URI in S3 manifest or app config; worker pulls image + reads
`projects/{prefix}/pipeline/connection.json` at runtime.

## Fork / pin versions

Edit `manifest.json` → rebuild image. Engine source lives in:

- `engines/katada_vggt_engine` — fork `2apanner/katada-vggt-engine`
- `engines/kat_ppisp` — fork `2apanner/kat_ppisp`

VGGT weights default to HuggingFace; set `VGGT_CHECKPOINT_URL` or bake into image later.
