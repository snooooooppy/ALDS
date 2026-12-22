"""本机门户接入原 Streamlit。内网部署由 Nginx 直接转发。"""

import os
import sys
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from dotenv import dotenv_values
from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import PlainTextResponse, RedirectResponse, Response

from alds.bootstrap.application import create_app as clinical_app
from alds.bootstrap.launcher import _is_free
from alds.bootstrap.launcher import main as run
from alds.config.runtime_paths import resource_root
from alds.config.settings import Settings

from .commercial import CommercialService

VITE_PORT = 5183


def commercial_port() -> int:
    name = "ALDS_COMMERCIAL_PORT"
    value = os.environ.get(
        name, dotenv_values(Settings.env_file(), interpolate=False).get(name) or "8501"
    )
    return int(value) if value.isdecimal() else 0


def _start_commercial(settings: Settings) -> CommercialService | None:
    if getattr(sys, "frozen", False):
        return None
    port = commercial_port()
    if not 1 <= port <= 65535:
        print("商业化端口配置无效，临床工作台仍可使用。")
        return None
    if os.environ.get("ALDS_COMMERCIAL_MODE") == "compose":
        return CommercialService(port)
    root = resource_root() / "commercial-logistics"
    if not (root / "src/transport_optimizer/web_app.py").is_file():
        return None
    if port == settings.port or not _is_free("127.0.0.1", port):
        print(f"商业化端口 {port} 已占用，请调整 ALDS_COMMERCIAL_PORT。")
        return None
    try:
        return CommercialService.launch(root, port)
    except (OSError, ValueError, KeyError) as exc:
        print(f"商业化服务启动失败，临床工作台仍可使用。{exc}")
        return None


def create_app(
    settings: Settings | None = None,
    *,
    start_commercial: Callable[[Settings], CommercialService | None] | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env(default_vite_port=VITE_PORT)
    app = clinical_app(settings)
    if os.getenv("ALDS_SERVER") == "1":
        return app

    @asynccontextmanager
    async def lifespan(main: FastAPI) -> AsyncIterator[None]:
        service = start_commercial(main.state.settings) if start_commercial else None
        main.state.commercial = service
        try:
            yield
        finally:
            if service is not None:
                service.stop()

    router = APIRouter(lifespan=lifespan)

    @router.api_route("/commercial/", methods=["GET", "HEAD"], include_in_schema=False)
    def commercial_entry(request: Request) -> Response:
        service: CommercialService | None = app.state.commercial
        headers = {"Cache-Control": "no-store"}
        if service is None or not service.ready():
            return PlainTextResponse(
                "商业化服务暂不可用，请返回首页稍后重试。", status_code=503, headers=headers
            )
        if request.method == "HEAD":
            return Response(status_code=204, headers=headers)
        return RedirectResponse(
            f"http://127.0.0.1:{service.port}/", status_code=302, headers=headers
        )

    app.include_router(router)
    return app


def main() -> None:
    run(
        factory=lambda settings: create_app(settings, start_commercial=_start_commercial),
        default_vite_port=VITE_PORT,
    )


if __name__ == "__main__":
    main()
