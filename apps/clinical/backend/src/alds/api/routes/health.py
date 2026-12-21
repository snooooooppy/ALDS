"""健康检查。"""

from __future__ import annotations

from fastapi import APIRouter

from alds import __version__
from alds.api.schemas.common import HealthResponse

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok", version=__version__)
