"""商业化服务独立托管工作台和健康检查。"""

import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles


def create_app() -> FastAPI:
    server = os.getenv("ALDS_SERVER") == "1"
    app = FastAPI(title="ALDS 商业化物流", openapi_url=None if server else "/openapi.json")

    @app.get("/api/v1/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "commercial"}

    if server:
        dist = Path(__file__).resolve().parents[5] / "web/dist/commercial"
        app.mount("/commercial", StaticFiles(directory=dist, html=True))
    return app
