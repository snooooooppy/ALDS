FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS deps
WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY apps/clinical/backend/pyproject.toml apps/clinical/backend/
COPY packages/python/packing/pyproject.toml packages/python/packing/
COPY packages/python/spreadsheet/pyproject.toml packages/python/spreadsheet/
RUN uv sync --frozen --package alds --no-dev --no-install-workspace --no-cache

FROM node:22-alpine AS frontend
WORKDIR /web
COPY package*.json ./
COPY apps/clinical/web/package.json apps/clinical/web/
COPY apps/portal/package.json apps/portal/
COPY packages/frontend/packing/package.json packages/frontend/packing/
COPY packages/frontend/release-notes/package.json packages/frontend/release-notes/
COPY packages/frontend/workbench/package.json packages/frontend/workbench/
RUN npm ci --no-audit --no-fund
COPY apps/clinical/web/ apps/clinical/web/
COPY apps/portal/ apps/portal/
COPY packages/frontend/ packages/frontend/
COPY web/ web/
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" PYTHONPATH=/app/apps/clinical/backend/src:/app/packages/python/packing/src:/app/packages/python/spreadsheet/src PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 ALDS_DATA_DIR=/var/lib/alds ALDS_PRODUCTION=1
RUN mkdir -p /var/lib/alds && chown 10001:10001 /var/lib/alds
COPY infrastructure/integration/alds_integration/ alds_integration/
COPY --from=deps /app/.venv .venv
COPY --from=frontend /web/web/dist web/dist
COPY packages/python/packing/src/ packages/python/packing/src/
COPY packages/python/spreadsheet/src/ packages/python/spreadsheet/src/
COPY apps/clinical/backend/src/ apps/clinical/backend/src/
USER 10001:10001
EXPOSE 18765
HEALTHCHECK --interval=15s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:18765/api/v1/health', timeout=3).close()"]
CMD ["python", "-m", "alds_integration.launcher", "--no-browser", "--host", "0.0.0.0", "--port", "18765"]
