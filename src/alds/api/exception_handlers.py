"""统一业务错误与异常响应。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


@dataclass(slots=True)
class AppError(Exception):
    """可预期的业务错误。前端依据 code 判断，不依赖文案。"""

    code: str
    message: str
    status_code: int = 400
    details: list[dict[str, Any]] = field(default_factory=list)


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", ""))


def _payload(
    code: str, message: str, request_id: str, details: list[dict[str, Any]] | None
) -> dict[str, Any]:
    return {
        "code": code,
        "message": message,
        "details": details or [],
        "request_id": request_id,
    }


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_payload(exc.code, exc.message, _request_id(request), exc.details),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        details = [
            {
                "row": None,
                "field": ".".join(str(part) for part in err.get("loc", ())),
                "value": err.get("input"),
            }
            for err in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content=_payload("VALIDATION_ERROR", "请求数据校验失败", _request_id(request), details),
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_payload("HTTP_ERROR", str(exc.detail), _request_id(request), None),
        )
