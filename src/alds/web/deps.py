"""FastAPI 依赖：数据库会话、当前账号、管理员与 CSRF。"""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from alds.adapters.persistence.db import get_session_factory
from alds.application.accounts import AuthContext, resolve_session
from alds.config import Settings, load_settings
from alds.web.errors import ApiError

CSRF_HEADER = "X-CSRF-Token"


def get_settings() -> Settings:
    return load_settings()


def get_db() -> Iterator[Session]:
    session = get_session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_auth(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthContext:
    token = request.cookies.get(settings.cookie_name)
    ctx = resolve_session(db, token)
    if ctx is None:
        raise ApiError("UNAUTHENTICATED", "请先登录", status=401)
    return ctx


def require_admin(auth: AuthContext = Depends(get_auth)) -> AuthContext:
    if auth.account.role != "admin":
        raise ApiError("FORBIDDEN", "需要管理员权限", status=403)
    return auth


def require_csrf(
    request: Request,
    auth: AuthContext = Depends(get_auth),
) -> AuthContext:
    token = request.headers.get(CSRF_HEADER)
    if not token or token != auth.session.csrf_token:
        raise ApiError("CSRF_INVALID", "请求校验失败，请刷新页面后重试", status=403)
    return auth


__all__ = [
    "CSRF_HEADER",
    "get_auth",
    "get_db",
    "get_settings",
    "require_admin",
    "require_csrf",
]
