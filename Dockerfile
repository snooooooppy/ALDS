ARG APP=clinical
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS deps
WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY packages/python/packing/pyproject.toml packages/python/packing/
COPY packages/python/spreadsheet/pyproject.toml packages/python/spreadsheet/
COPY apps/clinical/backend/pyproject.toml apps/clinical/backend/
COPY apps/commercial/backend/pyproject.toml apps/commercial/backend/
ARG APP
RUN case "$APP" in clinical) pkg=alds ;; commercial) pkg=alds-commercial ;; *) exit 1 ;; esac && \
    uv sync --package "$pkg" --frozen --no-install-workspace --no-dev --no-cache

FROM node:22-alpine AS frontend
WORKDIR /web
COPY package*.json ./
COPY apps/clinical/web/package.json apps/clinical/web/
COPY apps/commercial/web/package.json apps/commercial/web/
COPY apps/portal/package.json apps/portal/
COPY packages/frontend/packing/package.json packages/frontend/packing/
COPY packages/frontend/workbench/package.json packages/frontend/workbench/
COPY packages/frontend/release-notes/package.json packages/frontend/release-notes/
RUN npm ci --no-audit --no-fund
ARG APP
COPY web/tsconfig.react.json web/
COPY packages/frontend/ packages/frontend/
COPY apps/${APP}/web/ apps/${APP}/web/
RUN VITE_ALDS_SERVER=1 npm run build -w "@alds/$APP"

FROM python:3.12-slim AS runtime
ARG APP
RUN if [ "$APP" = commercial ]; then \
    apt-get update && apt-get install -y --no-install-recommends poppler-utils tesseract-ocr tesseract-ocr-chi-sim && \
    rm -rf /var/lib/apt/lists/*; fi
WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" PYTHONPATH=/app/apps/${APP}/backend/src:/app/packages/python/spreadsheet/src:/app/packages/python/packing/src PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 ALDS_PRODUCTION=1 ALDS_SERVER=1
COPY --from=deps /app/.venv .venv
COPY --from=frontend /web/apps/${APP}/web/dist web/dist/${APP}/
COPY packages/python/packing/src/ packages/python/packing/src/
COPY packages/python/spreadsheet/src/ packages/python/spreadsheet/src/
COPY apps/${APP}/backend/src/ apps/${APP}/backend/src/
RUN mkdir -p /var/lib/alds /var/lib/commercial && chown 10001:10001 /var/lib/alds /var/lib/commercial
USER 10001:10001
EXPOSE 18765
HEALTHCHECK --interval=10s --timeout=4s --start-period=10s --retries=5 \
    CMD ["python", "-c", "import json, urllib.request as u; exit(json.load(u.urlopen('http://127.0.0.1:18765/api/v1/health', timeout=3))['status'] != 'ok')"]

FROM runtime AS clinical
CMD ["python", "-m", "uvicorn", "alds.bootstrap.application:create_app", "--factory", "--host", "0.0.0.0", "--port", "18765", "--no-proxy-headers"]

FROM runtime AS commercial
CMD ["python", "-m", "uvicorn", "commercial.application:create_app", "--factory", "--host", "0.0.0.0", "--port", "18765", "--no-proxy-headers"]

FROM ${APP}
