# engine_repo v0.1 — two delivery paths

Same pipeline code (`katada_engine.run`), same `connection.json` (with `pipeline_tuning`),
two ways to get a GPU runtime:

| | **Docker** | **Colab (S3 bootstrap)** |
|--|------------|--------------------------|
| **Best for** | Vast.ai, RunPod, your GPU VM | Google Colab Enterprise |
| **Cold start** | Pull image (~minutes once built) | S3 download + `install_stack` (~10–15 min) |
| **Vendors** | `COPY` at image build | `vendor_engines.tar.gz` from S3 |
| **Install** | `install_stack.py --mode docker` | `install_stack.py --mode colab` |
| **Entry** | `docker run … production` | `colab_bootstrap.py --install --run` |
| **Tuning** | `connection.json` mount or S3 fetch | `connection.json` on S3 (app writes on job start) |

---

## Docker path (pre-baked)

```bash
cd production/dev/engines
./engine_repo_v0.1/docker/build.sh   # bundles katada_vggt_engine + kat_ppisp + kat_360extractor

docker run --gpus all --rm \
  -e AWS_ACCESS_KEY_ID -e AWS_SECRET_ACCESS_KEY \
  -e S3_BUCKET=katadas3 -e KATADA_STORAGE_PREFIX=your-prefix \
  katada/engine:v0.1 production
```

Image includes:
- `KATADA_ENGINE_ROOT` → VGGT engine
- `KATADA_PPISP_ROOT` → PPISP
- `KATADA_360EXTRACTOR_ROOT` → Kat_360Extractor fork
- `KATADA_ENGINE_REPO` → orchestrator (`katada_engine`)

---

## Colab path (S3 download)

### 1. App publishes bundle (automatic)

When you **Start production** in Katada App, the server uploads:

```
projects/{prefix}/pipeline/engine_repo_v0.1/
├── manifest.json
├── VERSION
├── scripts/install_stack.py
├── scripts/colab_bootstrap.py
├── katada_engine/**/*.py
├── requirements/*.txt
└── vendor_engines.tar.gz    # katada_vggt_engine + kat_ppisp + kat_360extractor
```

Manual publish (dev):

```bash
KATADA_PREFIX=your-prefix ./engine_repo_v0.1/scripts/publish_to_s3.sh
```

### 2. Colab runtime

Set env on the Colab Enterprise template:

| Variable | Value |
|----------|-------|
| `KATADA_PREFIX` | project `storage_prefix` |
| `S3_BUCKET` | `katadas3` |
| `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` | worker creds |
| `AWS_REGION` | `ap-southeast-1` |

### 3. Bootstrap + run

```python
# One-liner in notebook (after env vars set):
!python3 /content/engine_repo/scripts/colab_bootstrap.py --install --fetch-connection --run
```

Or step-by-step:

```bash
python3 colab_bootstrap.py --install          # S3 → vendor tar → install_stack
python3 colab_bootstrap.py --fetch-connection # load pipeline/connection.json
python3 colab_bootstrap.py --run              # python -m katada_engine.run
```

`connection.json` carries user **pipeline tuning** from the Process panel:

- `extract_360` — Kat_360Extractor params
- `vggt` — inference resolution, BA, masks
- `reconstruction` — train iters, PPISP activation

---

## GitHub repos (source of truth)

| Repo | Role |
|------|------|
| [katada-vggt-engine](https://github.com/2apanner/katada-vggt-engine) | VGGT poses |
| [kat_ppisp](https://github.com/2apanner/kat_ppisp) | PPISP + splatfacto-ppisp |
| [Kat_360Extractor](https://github.com/2apanner/Kat_360Extractor) | 360° preprocessing |
| `katada-engine-repo` (optional) | This `engine_repo_v0.1` orchestrator |

Colab does **not** git-clone vendors at runtime — it uses the S3 tar for reproducibility.
Docker bakes the same vendor folders at build time.

Push all engines: `./scripts/push_all_engines.sh` (requires `gh auth login`).
