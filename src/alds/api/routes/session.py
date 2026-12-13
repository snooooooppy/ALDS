"""本机会话令牌：只用于阻止跨站伪造的写请求。"""

from __future__ import annotations

from fastapi import APIRouter, Request

from alds.api.schemas.common import SessionResponse

router = APIRouter()


@router.get("/session", response_model=SessionResponse)
def get_session(request: Request) -> SessionResponse:
    return SessionResponse(token=str(request.app.state.session_token))
