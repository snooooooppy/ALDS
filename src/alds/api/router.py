"""API 路由装配。"""

from __future__ import annotations

from fastapi import APIRouter

from alds.api.routes import health
from alds.config.constants import API_PREFIX

router = APIRouter(prefix=API_PREFIX)
router.include_router(health.router, tags=["health"])
