# Katada engine_repo v0.1 — pre-baked GPU runtime (sequential install, no conflicts).
#
# Build context: production/dev/engines/
#   ./engine_repo_v0.1/docker/build.sh

FROM nvidia/cuda:12.1.1-cudnn8-devel-ubuntu22.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    KATADA_ENGINE_ROOT=/opt/katada/vendor/katada_vggt_engine \
    KATADA_PPISP_ROOT=/opt/katada/vendor/kat_ppisp \
    KATADA_360EXTRACTOR_ROOT=/opt/katada/vendor/kat_360extractor \
    KATADA_ENGINE_REPO=/opt/katada/engine_repo \
    KATADA_CONNECTION_FILE=/run/connection.json \
    KATADA_WORK_DIR=/workspace \
    PYTHONPATH=/opt/katada/vendor/katada_vggt_engine:/opt/katada/vendor/kat_ppisp:/opt/katada/engine_repo

RUN apt-get update -qq && apt-get install -y -qq \
    python3.10 python3-pip python3.10-venv python3.10-dev \
    git ffmpeg build-essential ninja-build \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/katada

COPY katada_vggt_engine /opt/katada/vendor/katada_vggt_engine
COPY kat_ppisp /opt/katada/vendor/kat_ppisp
COPY kat_360extractor /opt/katada/vendor/kat_360extractor
COPY engine_repo_v0.1 /opt/katada/engine_repo

# Sequential layers (same order as Colab install_stack.py)
RUN python3 /opt/katada/engine_repo/scripts/install_stack.py \
      --mode docker \
      --vggt-root /opt/katada/vendor/katada_vggt_engine \
      --ppisp-root /opt/katada/vendor/kat_ppisp \
      --engine-repo /opt/katada/engine_repo \
      --extractor-root /opt/katada/vendor/kat_360extractor

COPY engine_repo_v0.1/docker/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

VOLUME ["/workspace", "/run"]

ENTRYPOINT ["/entrypoint.sh"]
CMD ["production"]
