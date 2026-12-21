"""系统控制：应用退出。"""

from __future__ import annotations

from fastapi import APIRouter, Request

from alds.api.schemas.common import ShutdownResponse

router = APIRouter()


@router.post("/shutdown", response_model=ShutdownResponse)
def shutdown(request: Request) -> ShutdownResponse:
    hook = getattr(request.app.state, "shutdown_hook", None)
    if callable(hook):
        hook()
    return ShutdownResponse(status="shutting-down")
