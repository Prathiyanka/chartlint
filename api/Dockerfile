# syntax=docker/dockerfile:1
# ChartLint API image. Build from the repository root (it needs core/ and api/):
#   docker build -f api/Dockerfile -t chartlint-api .
#   docker run -p 8000:8000 -e CHARTLINT_CORS_ORIGINS=http://localhost:5173 chartlint-api

# --- build: resolve the locked dependencies into a virtualenv ---------------------------
FROM python:3.13-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /src

# Dependencies first, so code changes don't invalidate this layer.
COPY pyproject.toml uv.lock ./
COPY core/pyproject.toml core/pyproject.toml
COPY api/pyproject.toml api/pyproject.toml
RUN uv sync --locked --no-dev --package chartlint-api --no-install-workspace

# Then the two workspace packages themselves, installed (not editable) into the venv.
COPY core/src core/src
COPY api/src api/src
RUN uv sync --locked --no-dev --package chartlint-api --no-editable

# --- runtime: just Python and the virtualenv, running as a non-root user ------------------
FROM python:3.13-slim
RUN useradd --create-home --uid 10001 chartlint
COPY --from=build /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000 \
    CHARTLINT_DOCS=false
USER chartlint
EXPOSE 8000

# Container-level health check (hosts like Render also probe /health themselves).
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/health', timeout=2)"

# One worker: the free tier has a fraction of a CPU, and startup time matters more than
# parallelism when the service is woken from sleep. Hosts set $PORT.
CMD ["sh", "-c", "exec uvicorn chartlint_api.main:app --host 0.0.0.0 --port \"$PORT\" --workers 1 --proxy-headers --forwarded-allow-ips='*' --no-server-header"]
