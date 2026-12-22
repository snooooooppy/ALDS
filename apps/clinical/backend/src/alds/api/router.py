"""API 路由装配。"""

from __future__ import annotations

from fastapi import APIRouter

from alds.api.routes import (
    batches,
    calculations,
    datasets,
    governance,
    health,
    orders,
    preferences,
    session,
    simulations,
    system,
)
from alds.config.constants import API_PREFIX

router = APIRouter(prefix=API_PREFIX)
router.include_router(calculations.router, tags=["calculations"])
router.include_router(batches.router, tags=["batches"])
router.include_router(governance.router, tags=["governance"])
router.include_router(health.router, tags=["health"])
router.include_router(session.router, tags=["session"])
router.include_router(system.router, tags=["system"])
router.include_router(datasets.router, tags=["datasets"])
router.include_router(orders.router, tags=["orders"])
router.include_router(simulations.router, tags=["simulations"])
router.include_router(preferences.router, tags=["preferences"])
