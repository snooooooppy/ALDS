"""健康检查。"""

from __future__ import annotations

from fastapi import APIRouter

from alds import __version__

router = APIRouter()


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}
