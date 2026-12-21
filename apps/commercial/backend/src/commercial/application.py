"""独立启动的商业化服务，P1 仅提供存活检查。"""

from fastapi import FastAPI


def create_app() -> FastAPI:
    app = FastAPI(title="ALDS 商业化物流")

    @app.get("/api/v1/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "commercial"}

    return app
