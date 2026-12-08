"""登录、登出与当前会话。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from alds.application.accounts import (
    AuthContext,
    authenticate,
    issue_session,
    revoke_session,
)
from alds.config import Settings
from alds.web.deps import get_auth, get_db, get_settings
from alds.web.errors import ApiError

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class AccountView(BaseModel):
    id: int
    username: str
    role: str


class LoginResponse(BaseModel):
    account: AccountView
    csrf_token: str


@router.post("/login", response_model=LoginResponse)
def login(
    body: LoginRequest,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> LoginResponse:
    account = authenticate(db, body.username, body.password)
    if account is None:
        raise ApiError("INVALID_CREDENTIALS", "用户名或口令错误", status=401)
    token, csrf = issue_session(db, account.id, settings.session_ttl_hours)
    response.set_cookie(
        key=settings.cookie_name,
        value=token,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        max_age=settings.session_ttl_hours * 3600,
        path="/",
    )
    return LoginResponse(
        account=AccountView(id=account.id, username=account.username, role=account.role),
        csrf_token=csrf,
    )


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, bool]:
    token = request.cookies.get(settings.cookie_name)
    if token:
        revoke_session(db, token)
    response.delete_cookie(settings.cookie_name, path="/")
    return {"ok": True}


@router.get("/me", response_model=LoginResponse)
def me(auth: AuthContext = Depends(get_auth)) -> LoginResponse:
    return LoginResponse(
        account=AccountView(
            id=auth.account.id,
            username=auth.account.username,
            role=auth.account.role,
        ),
        csrf_token=auth.session.csrf_token,
    )


__all__ = ["router"]
