FROM python:3.12-slim-bookworm
WORKDIR /app
ENV PYTHONPATH=/app/src:/app/lib PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOME=/app
RUN mkdir -p /var/lib/alds && chown 10001:10001 /app /var/lib/alds
COPY --chown=10001:10001 lib/ lib/
COPY src/ src/
USER 10001:10001
