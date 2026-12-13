FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS deps
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --no-cache

FROM node:22-alpine AS frontend
WORKDIR /web
COPY web/package*.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 ALDS_DATA_DIR=/var/lib/alds ALDS_PRODUCTION=1
RUN mkdir -p /var/lib/alds && chown 10001:10001 /var/lib/alds
COPY --from=deps /app/.venv .venv
COPY --from=frontend /web/dist web/dist
COPY src/ src/
USER 10001:10001
EXPOSE 18765
HEALTHCHECK --interval=15s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import json, urllib.request as u; exit(json.load(u.urlopen('http://127.0.0.1:18765/api/v1/health', timeout=3))['status'] != 'ok')"]
CMD ["python", "-m", "alds.bootstrap.launcher", "--no-browser", "--host", "0.0.0.0", "--port", "18765"]
