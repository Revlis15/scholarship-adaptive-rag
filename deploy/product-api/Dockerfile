# ScholarLens product API image (GCP product deploy 2026-12-17): the private FastAPI service on
# Cloud Run CPU serving the owner-approved HUST index. Same app as the root Dockerfile, plus the
# E004M query encoder: BGE-M3 (revision 57aacf85...) on torch 2.15.0+cpu, versions and hashes taken
# from the Stage A research lock (deploy/product-api/ml-cpu.lock). Packages also pinned by uv.lock
# keep the uv.lock version. The weights are baked in (no download at start-up, offline only) and
# checked against bge-m3.sha256. No corpus, Gold data, secrets or keys are in the image.
# Build from the repository root, after deploy/product-api/model/ holds the pinned snapshot:
#   docker build -f deploy/product-api/Dockerfile .
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1 \
    SARAG_ENV=gcp-product \
    PORT=8000 \
    HF_HOME=/opt/hf \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1 \
    HF_HUB_DISABLE_TELEMETRY=1 \
    DO_NOT_TRACK=1

COPY --from=ghcr.io/astral-sh/uv:0.11.21 /uv /usr/local/bin/uv

WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY deploy/product-api/ml-cpu.lock /opt/ml-cpu.lock
RUN uv sync --locked --no-dev --extra gcp --no-install-project \
    && uv pip install --python /app/.venv/bin/python --require-hashes --no-deps -r /opt/ml-cpu.lock
COPY src ./src
COPY fixtures ./fixtures
RUN uv sync --locked --no-dev --extra gcp --inexact \
    && uv pip check --python /app/.venv/bin/python \
    && /app/.venv/bin/python -c "import sarag, sentence_transformers, torch; assert torch.__version__ == '2.15.0+cpu'"

ARG BGE_REV=57aacf8560157b7c1d4f771ce1a199877aeeec74
COPY deploy/product-api/model/ /opt/hf/hub/models--BAAI--bge-m3/snapshots/${BGE_REV}/
COPY deploy/product-api/bge-m3.sha256 /opt/bge-m3.sha256
RUN cd /opt/hf/hub/models--BAAI--bge-m3/snapshots/${BGE_REV} && sha256sum -c --strict /opt/bge-m3.sha256 \
    && mkdir -p /opt/hf/hub/models--BAAI--bge-m3/refs && printf %s "${BGE_REV}" > /opt/hf/hub/models--BAAI--bge-m3/refs/main \
    && useradd --system --uid 10001 app \
    && chown -R app /app

# PFR-01/03: product source metadata of the served index (programme/cycle of each source,
# verified official links). Versioned; built from the source registry, research data unchanged.
COPY deploy/product-api/product-sources.v3.json /opt/sl/product-sources.v3.json
ENV SARAG_PRODUCT_SOURCES=/opt/sl/product-sources.v3.json
# D1: the pipeline of the served index (bytes of the B2 index package pipeline.json, config hash
# c71be4c9...), so the API checks the index against the same chunking and embedding settings.
COPY deploy/product-api/pipeline.wave2-e004m-extended.json /opt/sl/pipeline.json
ENV SARAG_RAG_PIPELINE=/opt/sl/pipeline.json
# D1 runtime: the API runs on 1 vCPU; torch otherwise starts one thread per host core, and on one
# vCPU that made a query embedding ~25x slower (3.3 s instead of 0.13 s, local 1-CPU measurement).
ENV OMP_NUM_THREADS=1
# D1 runtime: read the libraries the preload imports in parallel at start (Cloud Run reads image
# files on first access; one file at a time made the imports I/O-bound). Measured on Cloud Run gen2,
# 1 vCPU: preload 30.4 s without, 21.8 s with this list, 25.0 s when the model weights were added.
ENV SARAG_PRELOAD_PREFETCH=/app/.venv/lib/python3.12/site-packages/torch:/app/.venv/lib/python3.12/site-packages/numpy:/app/.venv/lib/python3.12/site-packages/numpy.libs:/app/.venv/lib/python3.12/site-packages/scipy:/app/.venv/lib/python3.12/site-packages/scipy.libs:/app/.venv/lib/python3.12/site-packages/sklearn:/app/.venv/lib/python3.12/site-packages/scikit_learn.libs:/app/.venv/lib/python3.12/site-packages/transformers:/app/.venv/lib/python3.12/site-packages/sentence_transformers:/app/.venv/lib/python3.12/site-packages/tokenizers:/app/.venv/lib/python3.12/site-packages/safetensors:/app/.venv/lib/python3.12/site-packages/huggingface_hub

USER app
EXPOSE 8000
CMD ["/app/.venv/bin/sarag-api"]
