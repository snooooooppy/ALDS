"""Dev 本地门户同时提供新版商业化页面，API 由独立进程提供。"""

import os

from fastapi import FastAPI, HTTPException
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from alds.bootstrap.application import create_app as clinical_app
from alds.bootstrap.launcher import main as run
from alds.config.runtime_paths import resource_root
from alds.config.settings import Settings


def create_app(settings: Settings | None = None) -> FastAPI:
    app = clinical_app(settings)
    site = resource_root() / "web/dist/commercial"
    if os.getenv("ALDS_SERVER") == "1" or not (site / "index.html").is_file():
        return app
    if (site / "assets").is_dir():
        app.mount(
            "/commercial/assets",
            GZipMiddleware(
                StaticFiles(directory=site / "assets"), minimum_size=1024, compresslevel=4
            ),
        )

    @app.get("/commercial/{path:path}", include_in_schema=False)
    async def commercial_page(path: str) -> FileResponse:
        if path.split("/", 1)[0] == "api":
            raise HTTPException(status_code=404)
        return FileResponse(site / "index.html")

    return app


def main() -> None:
    run(factory=create_app)
