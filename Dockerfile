# API + job image (ADR-002 AD2-04). Render: the STAGING API as before. Cloud Run: the same image is
# the FastAPI service (sarag-api, honours $PORT, probes on /health and /ready) and the ELT/migration
# Cloud Run Job (sarag-job ...). The gcp extra adds psycopg and google-cloud-storage for the job.
# Synthetic fixtures and TEST DOUBLE models only: no model weights, no torch, no secrets in the image.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    SARAG_ENV=staging \
    PORT=8000

COPY --from=ghcr.io/astral-sh/uv:0.11.21 /uv /usr/local/bin/uv

WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
COPY fixtures ./fixtures
RUN uv sync --locked --no-dev --extra gcp \
    && useradd --system --uid 10001 app \
    && chown -R app /app

USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD ["python", "-c", "import urllib.request,os; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/healthz', timeout=4)"]
CMD ["/app/.venv/bin/sarag-api"]
