"""Simulation lifetime, revisions and workspace generation."""

from __future__ import annotations

import threading
from collections import OrderedDict
from copy import deepcopy
from dataclasses import dataclass, field
from decimal import Decimal
from functools import cached_property
from typing import Any

from alds.shared.errors import AppError


@dataclass(frozen=True)
class SimulationParametersView:
    suppliers: list[str]
    default_origin_city: str
    alpha: str
    mode: str
    strategy: str
    rules: dict[str, Any]
    compare_multi_box_cost: bool = False

    def payload(self) -> dict[str, Any]:
        return {
            "suppliers": list(self.suppliers),
            "default_origin_city": self.default_origin_city,
            "alpha": self.alpha,
            "mode": self.mode,
            "strategy": self.strategy,
            "compare_multi_box_cost": self.compare_multi_box_cost,
            "rules": self.rules,
        }


def order_workspace(result: dict[str, Any], oid: str) -> dict[str, Any]:
    """Copy only editable branches of one order. Units and batch metadata are immutable."""
    work = dict(result)
    work["_universe"] = dict(result["_universe"])
    for container in (work, work["_universe"]):
        container["comparisons"] = [
            deepcopy(c) if c["order_id"] == oid else c for c in container["comparisons"]
        ]
    for key in ("_outside", "_before_manual"):
        branch = dict(result.get(key, {}))
        if oid in branch:
            branch[oid] = deepcopy(branch[oid])
        work[key] = branch
    # Adjustment functions replace dispatch with a new list.
    work["dispatch"] = list(result["dispatch"])
    return work


@dataclass(frozen=True)
class SavedOrder:
    """References into a published snapshot. Edits always operate on a private copy."""

    comparison: dict[str, Any]
    universe: dict[str, Any]
    outside: list[dict[str, Any]]
    before_manual: dict[str, Any]
    dispatch: list[dict[str, Any]]

    @classmethod
    def capture(cls, result: dict[str, Any], oid: str) -> SavedOrder:
        return cls(
            next(c for c in result["comparisons"] if c["order_id"] == oid),
            next(c for c in result["_universe"]["comparisons"] if c["order_id"] == oid),
            result["_outside"][oid],
            result.get("_before_manual", {}).get(oid, {}),
            [d for d in result["dispatch"] if d["order_id"] == oid],
        )

    def restore(self, work: dict[str, Any]) -> None:
        oid = self.comparison["order_id"]
        for container, saved in ((work, self.comparison), (work["_universe"], self.universe)):
            container["comparisons"] = [
                saved if c["order_id"] == oid else c for c in container["comparisons"]
            ]
        work["_outside"][oid] = self.outside
        work.setdefault("_before_manual", {})[oid] = self.before_manual
        others = [r for r in work["dispatch"] if r["order_id"] != oid]
        order = {c["order_id"]: i for i, c in enumerate(work["comparisons"])}
        work["dispatch"] = sorted(others + self.dispatch, key=lambda r: order[r["order_id"]])


@dataclass
class SimulationSession:
    simulation_id: str
    created_at: str
    parameters: SimulationParametersView
    raw_orders: list[dict[str, str]]
    rows_by_order: dict[str, list[dict[str, str]]]
    order_ids: list[str]
    result: dict[str, Any]
    context: dict[str, Any]
    rate_index: dict[Any, Any]
    cfg: Any
    names: dict[str, str]
    # Unlike draft originals, this baseline survives saves and shipment subsets.
    recommendations: dict[str, dict[str, Any]] = field(default_factory=dict, repr=False)
    revisions: dict[str, int] = field(default_factory=dict)
    # result is the working snapshot. Pending orders cannot be committed or exported.
    originals: dict[str, SavedOrder] = field(default_factory=dict)
    pending: dict[str, str] = field(default_factory=dict)
    saved_at: dict[str, str] = field(default_factory=dict)
    shipment_ids: list[str] | None = None
    committed: bool = False
    committed_at: str | None = None
    expired: bool = False
    lock: Any = field(default_factory=threading.RLock)

    def __post_init__(self) -> None:
        # order_workspace deep-copies a ticket before any edit. Its published first
        # comparison can be retained by reference, including every carrier's offer.
        if not self.recommendations:
            self.recommendations = {c["order_id"]: c for c in self.result["comparisons"]}

    # Order lines and unit contents stay fixed through adjustments and proposal resets.
    @cached_property
    def source_order(self) -> dict[str, int]:
        return {oid: i for i, oid in enumerate(self.order_ids, 1)}

    @cached_property
    def cargo_liters(self) -> dict[str, Decimal]:
        return {u["unit_id"]: Decimal(u["total_volume_l"]) for u in self.result["units"]}


class SimulationStore:
    def __init__(self, limit: int = 20) -> None:
        self._limit = limit
        self.generation = 0
        self._items: OrderedDict[str, SimulationSession] = OrderedDict()
        self._lock = threading.RLock()

    def add(self, session: SimulationSession, expected: int | None = None) -> None:
        with self._lock:
            if expected is not None and expected != self.generation:
                raise AppError("SIMULATION_EXPIRED", "计算期间数据已更新，请重新模拟", 409)
            self.generation += 1
            for other in self._items.values():
                other.expired = True
            self._items[session.simulation_id] = session
            while len(self._items) > self._limit:
                self._items.popitem(last=False)

    def get(self, simulation_id: str) -> SimulationSession:
        with self._lock:
            session = self._items.get(simulation_id)
        if session is None:
            raise AppError("SIMULATION_NOT_FOUND", "模拟会话不存在或已过期", 404)
        return session

    def expire_all(self) -> None:
        with self._lock:
            self.generation += 1
            for session in self._items.values():
                session.expired = True
