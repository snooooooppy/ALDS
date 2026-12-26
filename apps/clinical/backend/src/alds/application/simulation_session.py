"""Simulation lifetime, revisions and workspace generation."""

from __future__ import annotations

import threading
from collections import Counter, OrderedDict
from collections.abc import Iterator
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, field
from decimal import Decimal
from functools import cached_property
from typing import Any

from alds.application.packing_service import max_box_count
from alds.shared.errors import AppError


@dataclass(frozen=True)
class SimulationParametersView:
    suppliers: list[str]
    default_origin_city: str
    alpha: str
    mode: str
    rules: dict[str, Any]

    def payload(self) -> dict[str, Any]:
        return {
            "suppliers": list(self.suppliers),
            "default_origin_city": self.default_origin_city,
            "alpha": self.alpha,
            "mode": self.mode,
            "strategy": "cost",
            "rules": self.rules,
        }


def order_workspace(result: dict[str, Any], oid: str) -> dict[str, Any]:
    """Copy only editable branches of one order. Units and batch metadata are immutable."""
    work = dict(result)
    work["comparisons"] = [
        deepcopy(c) if c["order_id"] == oid else c for c in result["comparisons"]
    ]
    overrides = dict(result.get("_before_manual", {}))
    if oid in overrides:
        overrides[oid] = deepcopy(overrides[oid])
    work["_before_manual"] = overrides
    # Adjustment functions replace dispatch with a new list.
    work["dispatch"] = list(result["dispatch"])
    return work


@dataclass(frozen=True)
class SavedOrder:
    """References into a published snapshot. Edits always operate on a private copy."""

    comparison: dict[str, Any]
    before_manual: dict[str, Any]
    dispatch: list[dict[str, Any]]

    @classmethod
    def capture(cls, result: dict[str, Any], oid: str) -> SavedOrder:
        return cls(
            next(c for c in result["comparisons"] if c["order_id"] == oid),
            result.get("_before_manual", {}).get(oid, {}),
            [d for d in result["dispatch"] if d["order_id"] == oid],
        )

    def restore(self, work: dict[str, Any]) -> None:
        oid = self.comparison["order_id"]
        work["comparisons"] = [
            self.comparison if c["order_id"] == oid else c for c in work["comparisons"]
        ]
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
    batch_number: str = ""
    filename: str = ""
    sample: bool = False
    files: list[str] = field(default_factory=list)
    plan_number: str | None = None
    positions: list[int] | None = None
    selection_version: int = 0
    baseline: dict[str, Any] = field(default_factory=dict, repr=False)
    shipment_ids: list[str] | None = None
    committed: bool = False
    committed_at: str | None = None
    expired: bool = False
    lock: Any = field(default_factory=threading.RLock)

    def __post_init__(self) -> None:
        # order_workspace deep-copies a ticket before any edit. Its published first
        # comparison can be retained by reference, including every carrier's offer.
        if not self.baseline:
            self.baseline = dict(self.result)
        if not self.recommendations:
            self.recommendations = {c["order_id"]: c for c in self.result["comparisons"]}

    # Order lines and unit contents stay fixed through adjustments and proposal resets.
    @cached_property
    def source_order(self) -> dict[str, int]:
        return {oid: i for i, oid in enumerate(self.order_ids, 1)}

    @cached_property
    def box_limits(self) -> dict[str, int]:
        return {u["unit_id"]: max_box_count(u) for u in self.result["units"]}

    @cached_property
    def cargo_liters(self) -> dict[str, Decimal]:
        return {u["unit_id"]: Decimal(u["total_volume_l"]) for u in self.result["units"]}


class SimulationStore:
    def __init__(self, limit: int = 20) -> None:
        self._limit = limit
        self.generation = 0
        self._items: OrderedDict[str, SimulationSession] = OrderedDict()
        self._lock = threading.RLock()
        self._pins: Counter[str] = Counter()

    @contextmanager
    def pin(self, sid: str) -> Iterator[None]:
        with self._lock:
            self._pins[sid] += 1
        try:
            yield
        finally:
            with self._lock:
                self._pins[sid] -= 1
                if not self._pins[sid]:
                    del self._pins[sid]
                self._trim()

    def _trim(self) -> None:
        while len(self._items) > self._limit:
            victim = next((sid for sid in self._items if sid not in self._pins), None)
            if victim is None:
                break
            del self._items[victim]

    def add(self, session: SimulationSession, expected: int | None = None) -> None:
        with self._lock:
            if expected is not None and expected != self.generation:
                raise AppError("SIMULATION_EXPIRED", "计算期间数据已更新，请重新模拟", 409)
            self.generation += 1
            for other in self._items.values():
                other.expired = True
            self._items[session.simulation_id] = session
            self._trim()

    def attach(self, session: SimulationSession) -> SimulationSession:
        # Only personal plans backed by the journal enter through attach.
        with self._lock:
            sid = session.simulation_id
            current = self._items.setdefault(sid, session)
            self._items.move_to_end(sid)
            self._trim()
            return current

    def get(self, simulation_id: str) -> SimulationSession:
        with self._lock:
            session = self._items.get(simulation_id)
            if session is not None:
                self._items.move_to_end(simulation_id)
        if session is None:
            raise AppError("SIMULATION_NOT_FOUND", "模拟会话不存在或已过期", 404)
        return session

    def detach(self, simulation_id: str) -> None:
        with self._lock:
            self._items.pop(simulation_id, None)

    def expire_all(self) -> None:
        with self._lock:
            self.generation += 1
            for session in self._items.values():
                session.expired = True
