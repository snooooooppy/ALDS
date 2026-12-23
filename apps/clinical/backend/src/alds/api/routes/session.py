"""临床登录与会话绑定的写入令牌。"""

from urllib.parse import quote

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field, SecretStr

from alds.api.schemas.common import SessionResponse
from alds.shared.errors import AppError

router = APIRouter()


class Credentials(BaseModel, extra="forbid"):
    username: str = Field(min_length=1, max_length=64)
    password: SecretStr = Field(min_length=1, max_length=256)


class Login(Credentials):
    remember: bool = False


@router.post("/session/register", status_code=201)
def register(request: Request, body: Credentials) -> Response:
    request.app.state.accounts.register(body.username, body.password.get_secret_value())
    return Response(status_code=201)


@router.get("/session", response_model=SessionResponse)
def get_session(request: Request, response: Response) -> SessionResponse:
    user = request.state.user
    if user:
        response.headers["X-ALDS-Username"] = quote(user.username, safe="")
        response.headers["X-ALDS-User-ID"] = str(user.user_id)
        response.headers["X-ALDS-Maintain"] = "1" if user.maintain else "0"
    return SessionResponse(token=request.state.csrf)


@router.post("/session/login", status_code=204)
def login(request: Request, body: Login) -> Response:
    accounts = request.app.state.accounts
    if not accounts:
        raise AppError("LOGIN_DISABLED", "未启用登录", 403)
    if body.remember and not accounts.secure:
        raise AppError("REMEMBER_DISABLED", "HTTP 测试模式禁止保持登录", 400)
    lifetime = (7 * 86400 if body.remember else 8 * 3600) if accounts.secure else 3600
    token = accounts.login(body.username, body.password.get_secret_value(), lifetime)
    accounts.logout(request.cookies.get(accounts.cookie, ""))
    response = Response(status_code=204)
    response.set_cookie(
        accounts.cookie,
        token,
        path="/",
        secure=accounts.secure,
        httponly=True,
        samesite="strict",
        max_age=lifetime if body.remember else None,
    )
    return response


@router.post("/session/logout", status_code=204)
def logout(request: Request) -> Response:
    accounts = request.app.state.accounts
    if not accounts:
        return Response(status_code=204)
    accounts.logout(request.cookies.get(accounts.cookie, ""))
    response = Response(status_code=204)
    response.delete_cookie(
        accounts.cookie, path="/", secure=accounts.secure, httponly=True, samesite="strict"
    )
    return response
