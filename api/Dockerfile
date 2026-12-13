# syntax=docker/dockerfile:1.7
# Marginalia API for any container host. Production runs on Vercel Functions instead
# (docs/DECISIONS.md, decision 20); CI builds and smoke-tests this image on every push.
# Build from api/:  docker build -t marginalia-api .

ARG PYTHON_IMAGE=python:3.12.16-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

FROM ghcr.io/astral-sh/uv:0.13.15 AS uv

# --- build: locked dependencies, then the embedding model baked into the image ---------------
FROM ${PYTHON_IMAGE} AS build
COPY --from=uv /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project
# A cold start must not wait on a model download: fetch it once, at build time.
RUN /app/.venv/bin/python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5', cache_dir='/app/models')"
COPY alembic.ini ./
COPY migrations ./migrations
COPY marginalia ./marginalia

# --- runtime: no build tools, no uv; an unprivileged user, uid 1000 --------------------------
FROM ${PYTHON_IMAGE} AS runtime
RUN useradd --create-home --uid 1000 --shell /usr/sbin/nologin marginalia
WORKDIR /app
COPY --from=build --chown=marginalia:marginalia /app /app
ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    ENVIRONMENT=production \
    MODEL_CACHE_DIR=/app/models \
    HF_HUB_OFFLINE=1 \
    PORT=7860
USER marginalia
EXPOSE 7860

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen(f\"http://127.0.0.1:{os.environ['PORT']}/healthz\", timeout=4)"]

# Migrations run before the server, for hosts with no release step. They are additive and work
# with the version still running (docs/RUNBOOK.md).
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn marginalia.asgi:app --host 0.0.0.0 --port \"$PORT\" --no-access-log --timeout-graceful-shutdown 20"]
