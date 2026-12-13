"""模拟会话、单票调整与批量操作。"""

from __future__ import annotations

import copy
import json
import threading
import uuid
from collections import OrderedDict
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from alds.adapters.persistence.repositories import DatasetRepository
from alds.adapters.spreadsheets.workbooks import (
    build_appointment_workbook,
    build_result_workbook,
)
from alds.application.master_data import capacities
from alds.application.orders import OrderSession
from alds.application.packing_jobs import PackingJobs
from alds.application.packing_service import verify_proposal
from alds.application.packing_worker import Worker
from alds.application.simulation_engine import build_context, order_id, run_scope
from alds.domain import adjustments as ADP
from alds.domain import costs as CC
from alds.domain import engine as B
from alds.domain import master
from alds.domain import packing as V
from alds.domain import schema as SCH
from alds.domain.master import zone_input
from alds.shared.errors import AppError

SELECTABLE_SOURCE = "recommended_auto"


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _money(value: object) -> str | None:
    return None if value in (None, "") else str(value)


def _slim_universe(result: dict[str, Any]) -> dict[str, Any]:
    comparisons = []
    for comparison in result.get("comparisons") or []:
        comparisons.append(
            {
                "order_id": comparison.get("order_id"),
                "selected_supplier": comparison.get("selected_supplier"),
                "proposals": [
                    {
                        "supplier_id": proposal.get("supplier_id"),
                        "complete": bool(proposal.get("complete")),
                        "under_constraint": bool(proposal.get("under_constraint", True)),
                        "total_amount": proposal.get("total_amount"),
                    }
                    for proposal in comparison.get("proposals") or []
                ],
            }
        )
    return {
        "comparisons": comparisons,
        "excluded": result.get("excluded") or [],
        "rejects": result.get("rejects") or [],
    }


def _sync_universe(result: dict[str, Any], oid: str) -> None:
    universe = result.get("_universe")
    if not universe:
        return
    comparison = next(
        (item for item in result.get("comparisons") or [] if item.get("order_id") == oid), None
    )
    if comparison is None:
        return
    entry = {
        "order_id": oid,
        "selected_supplier": comparison.get("selected_supplier"),
        "proposals": [
            {
                "supplier_id": proposal.get("supplier_id"),
                "complete": bool(proposal.get("complete")),
                "under_constraint": bool(proposal.get("under_constraint", True)),
                "total_amount": proposal.get("total_amount"),
            }
            for proposal in comparison.get("proposals") or []
        ],
    }
    universe["comparisons"] = [
        item for item in universe.get("comparisons") or [] if item.get("order_id") != oid
    ] + [entry]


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
            "rules": self.rules,
        }


@dataclass
class SimulationSession:
    simulation_id: str
    created_at: str
    parameters: SimulationParametersView
    raw_orders: list[dict[str, str]]
    order_ids: list[str]
    result: dict[str, Any]
    context: dict[str, Any]
    rate_index: dict[Any, Any]
    cfg: Any
    names: dict[str, str]
    revisions: dict[str, int] = field(default_factory=dict)
    pending: set[str] = field(default_factory=set)
    saved_at: dict[str, str] = field(default_factory=dict)
    committed: bool = False
    committed_at: str | None = None
    expired: bool = False
    lock: Any = field(default_factory=threading.RLock)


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


class SimulationService:
    def __init__(
        self,
        store: SimulationStore,
        datasets: DatasetRepository,
        orders: OrderSession,
    ) -> None:
        self.worker = Worker()
        self.jobs = PackingJobs()
        self._store = store
        self._datasets = datasets
        self._orders = orders

    def start_job(self, sid: str, oid: str, revision: int, deep: bool) -> str:
        return self.jobs.submit(self._store.get(sid), oid, revision, deep)

    def create(
        self, parameters: dict[str, Any], order_rows: list[dict[str, str]] | None = None
    ) -> dict[str, Any]:
        generation = self._store.generation
        rows = order_rows if order_rows is not None else self._orders.rows()
        if not rows:
            raise AppError("ORDERS_EMPTY", "请先导入订单", 409)

        origin = str(parameters.get("default_origin_city") or "苏州").strip() or "苏州"
        alpha = str(parameters.get("alpha") or SCH.DEFAULT_ALPHA)
        datasets = self._datasets.latest_many(list(master.FIELDS))
        ctx, cfg = build_context(datasets, rows, origin, alpha)
        mode = parameters.get("mode", "preview_3d")
        rules = parameters.get("rules", {})
        from dataclasses import replace

        cfg = replace(cfg, volume_sim_mode=mode)
        ctx.update(cfg=cfg, worker=self.worker, mode=mode, rules=rules)
        units: dict[str, set[str]] = {}
        for line in ctx["line_rows"]:
            if line["unit"]:
                units.setdefault(line["sap_code"], set()).add(line["unit"])
        if any(len(u) > 1 for u in units.values()):
            raise AppError("UNIT_CONFLICT", "同一 SAP 的订单包装单位不一致，无法匹配尺寸", 422)
        for sap in rules.get("products", {}):
            if sap not in ctx["products"]:
                raise AppError("RULE", "约束中的 SAP 不存在：" + sap, 422)
        keys = set()
        for r in rules.get("boxes", []):
            k = (r["supplier"], r["box"], r["temperature"])
            if k in keys or k[:2] not in ctx["geo_by_zone"].get(k[2], {}):
                raise AppError("RULE", "箱型约束重复或无对应规格", 422)
            keys.add(k)
        all_suppliers = list(ctx["suppliers"])
        if not all_suppliers:
            raise AppError("NO_SUPPLIERS", "当前没有可用报价，请先导入供应商报价", 409)

        requested = parameters.get("suppliers")
        selected = (
            sorted({str(item).strip() for item in requested if str(item).strip()})
            if requested
            else list(all_suppliers)
        )
        if not selected:
            raise AppError("NO_SUPPLIERS_SELECTED", "请至少勾选一家供应商", 422)
        unknown = [supplier for supplier in selected if supplier not in all_suppliers]
        if unknown:
            raise AppError("SUPPLIER_UNKNOWN", f"供应商不在报价清单中：{unknown}", 422)

        scope = (
            "multi"
            if set(selected) == set(all_suppliers)
            else "custom:" + ",".join(sorted(selected))
        )
        result = json.loads(V.canonical_json(run_scope(ctx, scope, suppliers_override=selected)))
        universe = (
            result
            if set(selected) == set(all_suppliers)
            else json.loads(
                V.canonical_json(run_scope(ctx, "multi", suppliers_override=sorted(all_suppliers)))
            )
        )
        result["_universe"] = _slim_universe(universe)
        result["batch"] = ADP.append_alpha_to_batch(result["batch"], ctx["alpha"])
        result["capacity_source_map"] = ctx["capacity_source_map"]
        for comparison in result["comparisons"]:
            for proposal in comparison["proposals"]:
                codes = [
                    str(item).rsplit(":", 1)[-1]
                    for item in (proposal.get("incomplete_reasons") or [])
                ]
                proposal["incomplete_reasons_cn"] = SCH.scrub_internal_codes("；".join(codes))

        names: dict[str, str] = {}
        for rate in ctx["rates"]:
            sid = str(rate.get("supplier_id") or "")
            if sid:
                names.setdefault(sid, str(rate.get("supplier_name") or sid))

        order_ids: list[str] = []
        for row in rows:
            oid = order_id(row)
            if oid not in order_ids:
                order_ids.append(oid)

        session = SimulationSession(
            simulation_id=uuid.uuid4().hex,
            created_at=_now(),
            parameters=SimulationParametersView(
                suppliers=selected,
                default_origin_city=origin,
                alpha=ctx["alpha"],
                mode=mode,
                rules=rules,
            ),
            raw_orders=[dict(row) for row in rows],
            order_ids=order_ids,
            result=result,
            context=ctx,
            rate_index=B.build_rate_index(ctx["rates"], [], []),
            cfg=cfg,
            names=names,
        )
        self._store.add(session, generation)
        return self._view(session)

    def get(self, simulation_id: str) -> dict[str, Any]:
        return self._view(self._store.get(simulation_id))

    def preview(
        self,
        simulation_id: str,
        oid: str,
        segments: Sequence[dict[str, Any]],
        expected_revision: int,
        supplier_id: str | None = None,
    ) -> dict[str, Any]:
        session = self._store.get(simulation_id)
        self._ensure_active(session)
        with session.lock:
            self._check_revision(session, oid, expected_revision)
            work = copy.deepcopy(session.result)
            rec = self._apply(session, work, oid, segments, supplier_id)
            self._verify_changes(session, work, oid)
            session.pending.add(oid)
            return self._adjustment_view(session, work, oid, rec, expected_revision + 1)

    def save(
        self,
        simulation_id: str,
        oid: str,
        segments: Sequence[dict[str, Any]],
        expected_revision: int,
        supplier_id: str | None = None,
    ) -> dict[str, Any]:
        session = self._store.get(simulation_id)
        self._ensure_active(session)
        with session.lock:
            self._check_revision(session, oid, expected_revision)
            work = copy.deepcopy(session.result)
            rec = self._apply(session, work, oid, segments, supplier_id)
            self._verify_changes(session, work, oid)
            session.result = work
            session.revisions[oid] = expected_revision + 1
            session.pending.discard(oid)
            session.saved_at[oid] = _now()
            session.committed = False
            session.committed_at = None
            return self._adjustment_view(session, work, oid, rec, expected_revision + 1)

    def batch(
        self,
        simulation_id: str,
        mode: str,
        items: Sequence[dict[str, Any]],
    ) -> dict[str, Any]:
        session = self._store.get(simulation_id)
        self._ensure_active(session)
        results: list[dict[str, Any]] = []
        succeeded = failed = skipped = 0
        for item in items:
            oid = str(item.get("order_id") or "")
            segments = item.get("segments") or []
            supplier_id = item.get("supplier_id")
            expected = int(item.get("expected_revision") or 0)
            try:
                if mode == "save":
                    view = self.save(simulation_id, oid, segments, expected, supplier_id)
                    status = "saved"
                else:
                    view = self.preview(simulation_id, oid, segments, expected, supplier_id)
                    status = "applied"
                succeeded += 1
                results.append(
                    {
                        "order_id": oid,
                        "status": status,
                        "revision": expected + 1,
                        "message": "",
                        "order": view.get("order"),
                    }
                )
            except AppError as exc:
                if exc.code in {"REVISION_CONFLICT", "SIMULATION_EXPIRED"}:
                    status = "skipped"
                    skipped += 1
                else:
                    status = "failed"
                    failed += 1
                results.append(
                    {
                        "order_id": oid,
                        "status": status,
                        "revision": expected,
                        "message": exc.message,
                    }
                )
        return {
            "mode": mode,
            "total": len(items),
            "succeeded": succeeded,
            "failed": failed,
            "skipped": skipped,
            "items": results,
            "cost_summary": self._cost(session.result, session.order_ids),
        }

    def validate(self, simulation_id: str) -> dict[str, Any]:
        return self._validate(self._store.get(simulation_id))

    def _validate(self, session: SimulationSession) -> dict[str, Any]:
        blockers: list[dict[str, Any]] = []
        if session.expired:
            blockers.append(
                {
                    "code": "SIMULATION_EXPIRED",
                    "order_id": None,
                    "message": "参数或数据已变化，请重新模拟",
                }
            )
        for oid in sorted(session.pending):
            blockers.append(
                {"code": "UNSAVED_ORDER", "order_id": oid, "message": "存在未保存的修改"}
            )
        for item in session.result.get("excluded") or []:
            blockers.append(
                {
                    "code": "EXCLUDED_ORDER",
                    "order_id": item.get("order_id"),
                    "message": "红级阻断：" + str(item.get("detail") or item.get("reason") or ""),
                }
            )
        indexed = {unit["unit_id"]: unit for unit in session.result["units"]}
        for comparison in session.result.get("comparisons") or []:
            selected = next(
                (
                    proposal
                    for proposal in comparison.get("proposals") or []
                    if proposal.get("supplier_id") == comparison.get("selected_supplier")
                ),
                None,
            )
            if selected:
                try:
                    self._check_capacity(session.context, indexed, selected)
                except AppError as exc:
                    blockers.append(
                        dict(code=exc.code, order_id=comparison["order_id"], message=exc.message)
                    )
            manual = (selected or {}).get("manual_quote") or {}
            if (
                session.parameters.mode == "enforce_3d"
                and (selected or {}).get("packing_status") != "FEASIBLE"
            ):
                blockers.append(
                    dict(
                        code="PACKING_INVALID",
                        order_id=comparison["order_id"],
                        message="三维校验未通过",
                    )
                )
            if not (selected and selected.get("complete")) and not manual.get("released"):
                blockers.append(
                    {
                        "code": "INCOMPLETE_ORDER",
                        "order_id": comparison.get("order_id"),
                        "message": "该票没有完整可计价方案",
                    }
                )
        return {"valid": not blockers, "expired": session.expired, "blockers": blockers}

    def commit(self, simulation_id: str) -> dict[str, Any]:
        session = self._store.get(simulation_id)
        self._ensure_active(session)
        with session.lock:
            validation = self._validate(session)
            if not validation["valid"]:
                raise AppError(
                    "VALIDATION_FAILED", "存在阻断项，无法提交方案", 409, validation["blockers"]
                )
            session.committed = True
            session.committed_at = _now()
            return {
                "simulation_id": session.simulation_id,
                "committed_at": session.committed_at,
                "valid": True,
            }

    def export(self, simulation_id: str, kind: str) -> tuple[str, bytes]:
        session = self._store.get(simulation_id)
        self._ensure_active(session)
        with session.lock:
            if not session.committed:
                raise AppError("SIMULATION_NOT_COMMITTED", "请先提交方案后再导出", 409)
            validation = self._validate(session)
            if not validation["valid"]:
                raise AppError(
                    "VALIDATION_FAILED", "存在阻断项，无法导出", 409, validation["blockers"]
                )
            if kind == "appointment":
                data = build_appointment_workbook(session.result, session.raw_orders, session.names)
                return f"预约单_{session.simulation_id[:8]}.xlsx", data
            cost = self._cost(session.result, session.order_ids)
            data = build_result_workbook(
                session.result,
                session.order_ids,
                cost,
                session.names,
                list(session.context.get("capacity_notes") or []),
            )
            return f"模拟结果_{session.simulation_id[:8]}.xlsx", data

    def _ensure_active(self, session: SimulationSession) -> None:
        if session.expired:
            raise AppError("SIMULATION_EXPIRED", "参数或数据已变化，请重新模拟", 409)

    def _check_revision(self, session: SimulationSession, oid: str, expected: int) -> None:
        current = session.revisions.get(oid, 0)
        if expected != current:
            raise AppError(
                "REVISION_CONFLICT",
                "该订单已被其他操作修改，请刷新后重试",
                409,
                [{"row": None, "field": "expected_revision", "value": expected}],
            )

    @staticmethod
    def _check_capacity(
        ctx: dict[str, Any], indexed: dict[str, dict[str, Any]], proposal: dict[str, Any]
    ) -> None:
        sid = proposal["supplier_id"]
        for line in proposal["lines"]:
            unit = indexed.get(line["unit_id"])
            if unit is None:
                raise AppError("UNIT_UNKNOWN", "未找到对应发运单元", 422)
            geo = ctx["geo_by_zone"][unit["zone_id"]]
            codes = {item["sap_code"] for item in unit["lines"]}
            caps = capacities(ctx, unit, sid, geo) if len(codes) == 1 else {}
            usable = Decimal(0)
            capacity = 0
            for box in line["boxes"]:
                bid, count = box["box_id"], int(box["n"])
                if (sid, bid) not in geo:
                    raise AppError("BOX_UNKNOWN", "当前供应商或温区无此箱型", 422)
                usable += geo[sid, bid]["usable_volume_l"] * count
                capacity += count * caps.get(bid, 0)
            if Decimal(unit["total_volume_l"]) > usable or (
                len(codes) == 1 and unit["qty"] > capacity
            ):
                raise AppError(
                    "CAPACITY_EXCEEDED", "所选箱型和箱数不足，请检查有效容积与数量上限", 422
                )

    def _verify_changes(self, session: SimulationSession, work: dict[str, Any], oid: str) -> None:
        mode = session.parameters.mode
        comparison = next(c for c in work["comparisons"] if c["order_id"] == oid)
        units = [u for u in work["units"] if u["order_id"] == oid]
        for p in comparison["proposals"]:
            p.pop("packing_status", None)
            if p["supplier_id"] != comparison["selected_supplier"]:
                continue
            self._check_capacity(session.context, {u["unit_id"]: u for u in units}, p)
            if mode == "scalar":
                return
            check = verify_proposal(session.context, units, p)
            p["packing_status"] = check["status"]
            if mode == "enforce_3d" and check["status"] != "FEASIBLE":
                raise AppError(check["status"], check["message"], 422)

    def _apply(
        self,
        session: SimulationSession,
        work: dict[str, Any],
        oid: str,
        segments: Sequence[dict[str, Any]],
        supplier_id: str | None = None,
    ) -> Any:
        if supplier_id:
            self._switch_supplier(session, work, oid, supplier_id)
        if not segments:
            if supplier_id:
                return None
            raise AppError("NOTHING_TO_APPLY", "请提供供应商或逐段调整", 422)
        comparison = next(
            (item for item in work.get("comparisons") or [] if item.get("order_id") == oid), None
        )
        if comparison is None:
            raise AppError("ORDER_NOT_FOUND", "未找到该订单", 404)
        selected = next(
            (
                proposal
                for proposal in comparison.get("proposals") or []
                if proposal.get("supplier_id") == comparison.get("selected_supplier")
            ),
            None,
        )
        manual = (selected or {}).get("manual_quote") or {}
        use_manual = any(segment.get("unit_price") is not None for segment in segments) or bool(
            manual.get("released")
        )
        try:
            if use_manual:
                specs = self._manual_specs(selected or {}, segments, manual)
                rec = ADP.reprice_manual_order(
                    work,
                    oid,
                    specs,
                    session.rate_index,
                    session.context["volume_map"],
                    session.cfg,
                    supplier_id=comparison.get("selected_supplier"),
                    order_ids=session.order_ids,
                    missing_fields=manual.get("missing_fields") or [],
                    order_fields=manual.get("order_fields") or {},
                )
                self._carry_box_options(session, work, oid)
                return rec
            payload = [
                {
                    "unit_id": str(segment.get("unit_id") or ""),
                    "box_id": str(segment.get("box_id") or ""),
                    "n_boxes": segment.get("box_count"),
                }
                for segment in segments
            ]
            rec = ADP.reprice_order_segments(
                work,
                oid,
                payload,
                session.rate_index,
                session.context["volume_map"],
                session.cfg,
            )
            self._carry_box_options(session, work, oid)
            _sync_universe(work, oid)
            return rec
        except ADP.RecalcRejected as exc:
            detail = getattr(exc, "detail", None)
            raise AppError(
                str(getattr(exc, "code", "RECALC_REJECTED")),
                str(exc),
                422,
                [detail] if isinstance(detail, dict) else [],
            ) from exc

    def _switch_supplier(
        self,
        session: SimulationSession,
        work: dict[str, Any],
        oid: str,
        supplier_id: str,
    ) -> None:
        comparison = next(
            (item for item in work.get("comparisons") or [] if item.get("order_id") == oid), None
        )
        if comparison is None:
            raise AppError("ORDER_NOT_FOUND", "未找到该订单", 404)
        proposal = next(
            (
                item
                for item in comparison.get("proposals") or []
                if item.get("supplier_id") == supplier_id
            ),
            None,
        )
        if proposal is None:
            raise AppError("SUPPLIER_NOT_FOUND", f"该票没有供应商 {supplier_id} 的方案", 404)
        comparison["selected_supplier"] = supplier_id
        comparison["selection_source"] = "manual"
        comparison["selected_complete"] = bool(proposal.get("complete"))
        for item in comparison.get("proposals") or []:
            item["is_selected"] = item.get("supplier_id") == supplier_id
        work["dispatch"] = [
            row for row in work.get("dispatch") or [] if row.get("order_id") != oid
        ] + B.build_dispatch(comparison, session.cfg)

    def _manual_specs(
        self,
        selected: dict[str, Any],
        segments: Sequence[dict[str, Any]],
        manual: dict[str, Any],
    ) -> list[ADP.ManualSpec]:
        lines = {str(line.get("unit_id") or ""): line for line in selected.get("lines") or []}
        specs: list[ADP.ManualSpec] = []
        for segment in segments:
            uid = str(segment.get("unit_id") or "")
            line = lines.get(uid)
            if line is None:
                raise AppError("UNIT_NOT_FOUND", "未找到该温区段，请重新模拟", 422)
            zone = str(line.get("zone_id") or "")
            price = segment.get("unit_price")
            if price is None:
                for old in manual.get("segments") or []:
                    if old.get("zone_id") == zone:
                        price = old.get("unit_price")
                        break
            if price in (None, ""):
                raise AppError("MANUAL_UNIT_PRICE_REQUIRED", "请填写人工单价", 422)
            boxes = line.get("boxes") or []
            box = str(segment.get("box_id") or (boxes[0].get("box_id") if boxes else ""))
            if not box:
                raise AppError("MANUAL_BOX_REQUIRED", "请选择箱型", 422)
            count = segment.get("box_count")
            if not isinstance(count, int) or count <= 0:
                raise AppError("N_BOXES_INVALID", "箱数必须是正整数", 422)
            specs.append(
                ADP.ManualSpec(
                    zone_id=zone,
                    group_id=str(line.get("group_id") or ""),
                    box_id=box,
                    n_boxes=count,
                    unit_id=uid,
                    unit_price=str(price),
                    origin_city=str(line.get("origin_city") or ""),
                    dest_city=str(line.get("dest_city") or ""),
                    business_date=str(line.get("business_date") or ""),
                    origin_source=str(line.get("origin_source") or ""),
                )
            )
        return specs

    def _view(self, session: SimulationSession) -> dict[str, Any]:
        return {
            "simulation_id": session.simulation_id,
            "created_at": session.created_at,
            "parameters": session.parameters.payload(),
            "orders": [
                self._order_payload(comparison, session)
                for comparison in session.result.get("comparisons") or []
            ],
            "cost_summary": self._cost(session.result, session.order_ids),
            "expired": session.expired,
            "committed": session.committed,
            "committed_at": session.committed_at,
        }

    def _adjustment_view(
        self,
        session: SimulationSession,
        work: dict[str, Any],
        oid: str,
        rec: Any,
        revision: int,
    ) -> dict[str, Any]:
        comparison = next(
            item for item in work.get("comparisons") or [] if item.get("order_id") == oid
        )
        return {
            "order": self._order_payload(comparison, session),
            "revision": revision,
            "changed": bool(getattr(rec, "manually_adjusted", True)),
            "cost_summary": self._cost(work, session.order_ids),
        }

    def _carry_box_options(
        self,
        session: SimulationSession,
        work: dict[str, Any],
        oid: str,
        supplier_id: str | None = None,
    ) -> None:
        work_comparison = next(
            (item for item in work.get("comparisons") or [] if item.get("order_id") == oid), None
        )
        original_comparison = next(
            (
                item
                for item in session.result.get("comparisons") or []
                if item.get("order_id") == oid
            ),
            None,
        )
        if work_comparison is None or original_comparison is None:
            return
        selected_id = supplier_id or work_comparison.get("selected_supplier")
        work_proposal = next(
            (
                item
                for item in work_comparison.get("proposals") or []
                if item.get("supplier_id") == selected_id
            ),
            None,
        )
        original_proposal = next(
            (
                item
                for item in original_comparison.get("proposals") or []
                if item.get("supplier_id") == selected_id
            ),
            None,
        )
        if work_proposal is None or original_proposal is None:
            return
        original_lines = {
            str(line.get("unit_id") or ""): line for line in original_proposal.get("lines") or []
        }
        for line in work_proposal.get("lines") or []:
            if line.get("box_options"):
                continue
            original = original_lines.get(str(line.get("unit_id") or ""))
            if original and original.get("box_options"):
                line["box_options"] = original["box_options"]

    def _order_rows_payload(self, session: SimulationSession, oid: str) -> list[dict[str, Any]]:
        registry = session.context.get("zone_registry")
        raw_rows = [row for row in session.raw_orders if order_id(row) == oid]
        entries: list[dict[str, Any]] = []
        zone_ids: list[str] = []
        for index, raw in enumerate(raw_rows):
            tokens = B.split_zone_raw(str(raw.get("zone_raw") or ""))
            zone_id = ""
            if tokens:
                hit = B.norm_zone_token(zone_input(tokens[0]), registry)
                zone_id = str(hit[0]) if hit else ""
            zone_ids.append(zone_id)
            entries.append(
                {
                    "index": index,
                    "zone_id": zone_id,
                    "zone_label": SCH.ZONE_CN.get(zone_id, str(raw.get("zone_raw") or "")),
                    "sap_code": str(raw.get("drug_sap") or ""),
                    "drug_name": str(raw.get("drug_name") or ""),
                    "qty": str(raw.get("qty") or ""),
                }
            )
        distinct = {zone for zone in zone_ids if zone}
        multi_zone = len(distinct) > 1
        for entry in entries:
            entry["unit_id"] = (
                f"{oid}#{entry['zone_id']}" if multi_zone and entry["zone_id"] else oid
            )
        entries.sort(key=lambda item: (item["unit_id"], item["index"]))
        spans: dict[str, int] = {}
        starts: dict[str, int] = {}
        for position, entry in enumerate(entries, start=1):
            unit = entry["unit_id"]
            spans[unit] = spans.get(unit, 0) + 1
            starts.setdefault(unit, position)
        return [
            {
                "row_start": starts[entry["unit_id"]],
                "row_span": spans[entry["unit_id"]],
                "unit_id": entry["unit_id"],
                "sap_code": entry["sap_code"],
                "drug_name": entry["drug_name"],
                "zone_label": entry["zone_label"],
                "qty": entry["qty"],
            }
            for entry in entries
        ]

    def _order_payload(
        self, comparison: dict[str, Any], session: SimulationSession
    ) -> dict[str, Any]:
        selected_id = comparison.get("selected_supplier")
        proposals = [
            self._proposal_payload(proposal, session)
            for proposal in comparison.get("proposals") or []
        ]
        selected = next(
            (
                proposal
                for proposal in comparison.get("proposals") or []
                if proposal.get("supplier_id") == selected_id
            ),
            None,
        )
        oid = str(comparison.get("order_id") or "")
        raw_rows = [row for row in session.raw_orders if order_id(row) == oid]
        first = raw_rows[0] if raw_rows else {}
        return {
            "order_id": oid,
            "revision": session.revisions.get(oid, 0),
            "plan_no": str(first.get("plan_id") or ""),
            "applicant": str(first.get("submitter") or ""),
            "rows": self._order_rows_payload(session, oid),
            "status": self._status(comparison, selected),
            "selected_supplier_id": selected_id,
            "selection_source": comparison.get("selection_source") or SELECTABLE_SOURCE,
            "proposals": proposals,
            "current_amount": _money((selected or {}).get("total_amount")),
        }

    def _status(
        self, comparison: dict[str, Any], selected: dict[str, Any] | None
    ) -> dict[str, Any]:
        manual = (selected or {}).get("manual_quote") or {}
        if manual.get("released"):
            return {
                "text": "人工指定·已计入",
                "kind": "blue",
                "complete": False,
                "manual_released": True,
            }
        if selected and selected.get("complete"):
            return {"text": "完整", "kind": "ok", "complete": True, "manual_released": False}
        if not any(proposal.get("complete") for proposal in comparison.get("proposals") or []):
            return {
                "text": "无可用方案",
                "kind": "warn",
                "complete": False,
                "manual_released": False,
            }
        return {
            "text": "异常·未计入成本",
            "kind": "warn",
            "complete": False,
            "manual_released": False,
        }

    def _proposal_payload(
        self, proposal: dict[str, Any], session: SimulationSession
    ) -> dict[str, Any]:
        reasons: list[str] = []
        display = str(proposal.get("incomplete_reasons_cn") or "")
        if display:
            reasons = [part for part in display.split("；") if part]
        elif proposal.get("incomplete_reasons"):
            reasons = [
                str(item).rsplit(":", 1)[-1] for item in proposal.get("incomplete_reasons") or []
            ]
        manual = proposal.get("manual_quote") or {}
        editable = bool(proposal.get("complete")) or bool(manual.get("released"))
        return {
            "supplier_id": str(proposal.get("supplier_id") or ""),
            "packing_status": proposal.get("packing_status"),
            "supplier_name": session.names.get(str(proposal.get("supplier_id") or ""), ""),
            "complete": bool(proposal.get("complete")),
            "under_constraint": bool(proposal.get("under_constraint", True)),
            "total_amount": _money(proposal.get("total_amount")),
            "reasons": reasons,
            "segments": [
                self._segment_payload(line, editable) for line in proposal.get("lines") or []
            ],
        }

    def _segment_payload(self, line: dict[str, Any], editable: bool) -> dict[str, Any]:
        boxes = line.get("boxes") or []
        box_id = ",".join(str(box.get("box_id") or "") for box in boxes) or None
        zone_id = line.get("zone_id") or None
        zone_key = str(zone_id) if zone_id else ""
        options = line.get("box_options") or [
            {"box_id": str(box.get("box_id") or ""), "label": str(box.get("box_id") or "")}
            for box in boxes
            if box.get("box_id")
        ]
        parts = line.get("parts") or []
        unit_price = line.get("unit_price")
        if unit_price in (None, "") and len(parts) == 1:
            unit_price = parts[0].get("unit_price")
        return {
            "unit_id": str(line.get("unit_id") or ""),
            "zone_id": zone_id,
            "zone_label": SCH.ZONE_CN.get(zone_key, zone_key),
            "box_id": box_id,
            "box_count": int(line.get("n_boxes") or 0),
            "unit_price": _money(unit_price),
            "amount": _money(line.get("amount")),
            "capacity_source": None,
            "note": line.get("amount_status") or None,
            "box_options": options,
            "editable": bool(editable and box_id and "," not in str(box_id)),
        }

    def _cost(self, result: dict[str, Any], order_ids: list[str]) -> dict[str, Any]:
        universe = result.get("_universe")
        summary = CC.summarize_costs(
            result, order_ids, universe if isinstance(universe, dict) else result
        )
        data = asdict(summary)
        for order in data.get("orders") or []:
            if "reason_cn" in order:
                order["reason"] = order.pop("reason_cn")
        return data
