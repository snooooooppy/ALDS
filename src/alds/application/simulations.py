from __future__ import annotations

import uuid
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from alds.adapters.persistence.repositories import DatasetRepository
from alds.adapters.spreadsheets.workbooks import (
    build_appointment_workbook,
    build_result_workbook,
)
from alds.application import simulation_presenter as presenter
from alds.application.dispatch import ReportArchive, shipment, totals
from alds.application.master_data import OrderIssue, order_gaps
from alds.application.orders import OrderSession
from alds.application.packing_jobs import PackingJobs
from alds.application.packing_worker import PackingWorkers
from alds.application.simulation_adjustments import apply_adjustment
from alds.application.simulation_engine import build_context, issue_details, order_id, run_scope
from alds.application.simulation_session import (
    SavedOrder,
    SimulationParametersView,
    SimulationSession,
    order_workspace,
)
from alds.application.simulation_session import SimulationStore as SimulationStore
from alds.application.simulation_validation import validate_session, verify_changes
from alds.domain import adjustments as ADP
from alds.domain import master, pricing
from alds.domain import packing as V
from alds.domain import schema as SCH
from alds.shared.errors import AppError

MAX_CACHED_VIEW_BYTES = 4 * 1024 * 1024
ViewEncoder = Callable[[dict[str, Any]], bytes]


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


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


class SimulationService:
    def __init__(
        self,
        store: SimulationStore,
        datasets: DatasetRepository,
        orders: OrderSession,
    ) -> None:
        self.archive = ReportArchive()
        self.worker = PackingWorkers()
        self.jobs = PackingJobs()
        self._store = store
        self._datasets = datasets
        self._orders = orders
        self._cached_view: tuple[tuple[Any, ...], bytes] | None = None

    def start_job(self, sid: str, oid: str, revision: int, deep: bool) -> str:
        return self.jobs.submit(self._store.get(sid), oid, revision, deep)

    def create(
        self, parameters: dict[str, Any], order_rows: list[dict[str, str]] | None = None
    ) -> dict[str, Any]:
        return presenter.view(self._create_session(parameters, order_rows))

    def _create_session(
        self, parameters: dict[str, Any], order_rows: list[dict[str, str]] | None = None
    ) -> SimulationSession:
        generation = self._store.generation
        if order_rows is None:
            # New runs use the workspace master. Replays keep their frozen parameters.
            parameters = {**parameters, **self._datasets.calculation_settings()}
        current_rows, _, _, _, temporary = self._orders.snapshot()
        rows = order_rows if order_rows is not None else current_rows
        if not rows:
            raise AppError("ORDERS_EMPTY", "请先导入订单", 409)

        origin = str(parameters.get("default_origin_city") or "苏州").strip() or "苏州"
        alpha = str(parameters.get("alpha") or SCH.DEFAULT_ALPHA)
        datasets, temperatures = self._datasets.latest_with_temperatures(list(master.FIELDS))
        ctx, cfg = build_context(datasets, rows, origin, alpha, temperatures, temporary)
        mode = parameters.get("mode", "enforce_3d")
        strategy = parameters.get("strategy", "boxes")
        compare_multi_box_cost = parameters.get("compare_multi_box_cost", False)
        rules = parameters.get("rules", {})
        cfg = replace(cfg, volume_sim_mode=mode)
        ctx.update(
            cfg=cfg,
            worker=self.worker,
            mode=mode,
            strategy=strategy,
            rules=rules,
            compare_multi_box_cost=compare_multi_box_cost,
        )
        # Rules may reference pending rows. Only their own tickets need maintenance.
        saps = {p["sap_code"] for p in datasets["pv"].rows}
        specs = {master.business_key("geo", b) for b in datasets["geo"].rows}
        for sap in rules.get("products", {}):
            if sap not in saps:
                raise AppError("RULE", "约束中的 SAP 不存在：" + sap, 422)
        keys = set()
        for r in rules.get("boxes", []):
            k = (r["supplier"], r["box"], r["temperature"])
            if k in keys or k not in specs:
                raise AppError("RULE", "箱型约束重复或无对应规格", 422)
            keys.add(k)
            # Report and compare the same usable volume that Packvium receives.
            reserve = r.get("reserved_height_mm", 0)
            box = ctx["geo_by_zone"].get(k[2], {}).get(k[:2])
            if reserve and box:
                x, y, z = (Decimal(d) for d in box["inner"])
                box["usable_volume_l"] = x * y * max(z - reserve, 0) * Decimal(alpha) / 1_000_000
        all_suppliers = list(ctx["suppliers"])
        if not all_suppliers:
            raise AppError("NO_SUPPLIERS", "当前没有供应商，请先导入箱型规格", 409)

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
            raise AppError("SUPPLIER_UNKNOWN", f"供应商不在箱型规格中：{unknown}", 422)

        # Check the whole ticket before unpriced routes move it to the pending list.
        destinations: dict[str, str] = {}
        for line in ctx["line_rows"]:
            oid = line["order_id"]
            dest = master.city(line["dest_city"])
            if destinations.setdefault(oid, dest) != dest:
                raise AppError("DESTINATION_CONFLICT", f"订单 {oid} 包含不同收货城市，请拆票", 422)

        issues: list[OrderIssue] = []
        pending = order_gaps(ctx, selected, issues=issues)
        review = issue_details(rows, issues)
        if pending:
            ctx["line_rows"] = [
                line for line in ctx["line_rows"] if line["order_id"] not in pending
            ]
            rows = [row for row in rows if order_id(row) not in pending]
            ctx["raw_orders"] = rows
            if not rows:
                first = next(iter(pending))
                raise AppError(
                    "ORDER_LINES_EXCLUDED",
                    f"全部 {len(pending)} 票待维护，请在数据准备查看明细。"
                    f"{first} · {pending[first][0]}",
                    422,
                    [{"field": "order_id", "value": oid, "row": None} for oid in pending],
                )

        scope = (
            "multi"
            if set(selected) == set(all_suppliers)
            else "custom:" + ",".join(sorted(selected))
        )
        rate_issues: list[Any] = []
        rate_index = pricing.build_rate_index(ctx["rates"], [], rate_issues)
        selection_cache: dict[str, tuple[tuple[str, int], ...]] = {}

        def simulate(scope: str, suppliers: list[str]) -> dict[str, Any]:
            raw = run_scope(
                ctx,
                scope,
                suppliers_override=suppliers,
                rate_index=rate_index,
                rate_issues=rate_issues,
                selection_cache=selection_cache,
            )
            return V.canonical_data(raw)

        result = simulate(scope, selected)
        result["temporary_dimensions"] = ctx["temporary_dimensions"]
        result["pending_orders"] = pending
        result["review_issues"] = review
        outside = sorted(set(all_suppliers) - set(selected))
        universe = _slim_universe(result)
        result["_outside"] = {c["order_id"]: [] for c in result["comparisons"]}
        if outside:
            extra = simulate("multi", outside)
            result["_outside"] = {c["order_id"]: c["proposals"] for c in extra["comparisons"]}
            extra_summary = _slim_universe(extra)
            summaries = {c["order_id"]: c for c in extra_summary["comparisons"]}
            for c in universe["comparisons"]:
                c["proposals"].extend(summaries[c["order_id"]]["proposals"])
            universe["rejects"] = [*universe["rejects"], *extra_summary["rejects"]]
        result["_universe"] = universe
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

        raw_orders = [dict(row) for row in rows]
        rows_by_order: dict[str, list[dict[str, str]]] = {}
        for row in raw_orders:
            rows_by_order.setdefault(order_id(row), []).append(row)

        session = SimulationSession(
            simulation_id=uuid.uuid4().hex,
            created_at=_now(),
            parameters=SimulationParametersView(
                suppliers=selected,
                default_origin_city=origin,
                alpha=ctx["alpha"],
                mode=mode,
                strategy=strategy,
                compare_multi_box_cost=compare_multi_box_cost,
                rules=rules,
            ),
            raw_orders=raw_orders,
            rows_by_order=rows_by_order,
            order_ids=list(rows_by_order),
            result=result,
            context=ctx,
            rate_index=rate_index,
            cfg=cfg,
            names=names,
        )
        self._store.add(session, generation)
        return session

    def get(self, simulation_id: str) -> dict[str, Any]:
        session = self._store.get(simulation_id)
        with session.lock:
            return presenter.view(session)

    def create_serialized(self, parameters: dict[str, Any], encode: ViewEncoder) -> bytes:
        return self._serialized_view(self._create_session(parameters), encode)

    def get_serialized(self, simulation_id: str, encode: ViewEncoder) -> bytes:
        return self._serialized_view(self._store.get(simulation_id), encode)

    def _serialized_view(self, session: SimulationSession, encode: ViewEncoder) -> bytes:
        """Share one validated response across reads of the current workspace snapshot."""
        with session.lock:
            key = (
                session.simulation_id,
                tuple(session.revisions.items()),
                tuple(session.pending.items()),
                session.committed,
                session.committed_at,
                session.expired,
                encode,
            )
            cached = self._cached_view
            if cached is not None and cached[0] == key:
                return cached[1]
            body = encode(presenter.view(session))
            # A late read of a superseded run must not evict the active one.
            if not session.expired:
                self._cached_view = (key, body) if len(body) <= MAX_CACHED_VIEW_BYTES else None
            return body

    def preview(
        self,
        simulation_id: str,
        oid: str,
        segments: Sequence[dict[str, Any]],
        expected_revision: int,
        supplier_id: str | None = None,
        draft_id: str | None = None,
    ) -> dict[str, Any]:
        session = self._store.get(simulation_id)
        with session.lock:
            self._ensure_active(session)
            self._check_revision(session, oid, expected_revision, draft_id)
            work = order_workspace(session.result, oid)
            rec = apply_adjustment(session, work, oid, segments, supplier_id)
            verify_changes(session, work, oid, rec)
            self._ensure_active(session)
            if oid not in session.pending:
                session.originals[oid] = SavedOrder.capture(session.result, oid)
            session.result = work
            session.pending[oid] = uuid.uuid4().hex
            session.committed = False
            session.committed_at = None
            return presenter.adjustment_view(session, work, oid, rec, expected_revision + 1)

    def discard(
        self, simulation_id: str, oid: str, expected_revision: int, draft_id: str
    ) -> dict[str, Any]:
        session = self._store.get(simulation_id)
        with session.lock:
            self._ensure_active(session)
            self._check_revision(session, oid, expected_revision, draft_id)
            work = order_workspace(session.result, oid)
            session.originals[oid].restore(work)
            self._ensure_active(session)
            session.result = work
            del session.pending[oid]
            del session.originals[oid]
            return presenter.adjustment_view(session, work, oid, None, expected_revision)

    def save(
        self,
        simulation_id: str,
        oid: str,
        segments: Sequence[dict[str, Any]],
        expected_revision: int,
        supplier_id: str | None = None,
        draft_id: str | None = None,
    ) -> dict[str, Any]:
        session = self._store.get(simulation_id)
        with session.lock:
            self._ensure_active(session)
            self._check_revision(session, oid, expected_revision, draft_id)
            if draft_id and not segments and supplier_id is None:
                # Commit exactly the verified preview, including mixed boxes and manual prices.
                work = session.result
                rec = None
            else:
                work = order_workspace(session.result, oid)
                rec = apply_adjustment(session, work, oid, segments, supplier_id)
                verify_changes(session, work, oid, rec)
                self._ensure_active(session)
                session.result = work
            session.revisions[oid] = expected_revision + 1
            session.pending.pop(oid, None)
            session.originals.pop(oid, None)
            session.saved_at[oid] = _now()
            session.committed = False
            session.committed_at = None
            return presenter.adjustment_view(session, work, oid, rec, expected_revision + 1)

    def shipment_summary(
        self, sid: str, revisions: dict[str, int], confirm: bool
    ) -> dict[str, Any]:
        session = self._store.get(sid)
        with session.lock:
            if session.shipment_ids is not None:
                for report in self.archive.recent():
                    if report["simulation_id"] == sid:
                        return report
                raise AppError("REPORT_MISSING", "报表已过期", 404)
            self._ensure_active(session)
            batch = shipment(session, revisions)
            summary = totals(batch)
            if confirm:
                summary["committed_at"] = _now()
                self.archive.confirm(session, batch, summary)
                session.shipment_ids = batch.order_ids
                session.committed = True
                session.committed_at = summary["committed_at"]
            return summary

    def recalculate(
        self, sid: str, oid: str, revision: int, *, confirm_reset: bool = False
    ) -> dict[str, Any]:
        session = self._store.get(sid)
        with session.lock:
            self._ensure_active(session)
            self._check_revision(session, oid, revision, None)
            if oid not in session.rows_by_order:
                raise AppError("ORDER_UNKNOWN", "订单不存在", 404)
            if revision > 0 and not confirm_reset:
                raise AppError(
                    "RESET_CONFIRMATION_REQUIRED",
                    "恢复系统推荐会覆盖本票已保存的调整，请先确认",
                    409,
                )
            from copy import copy

            isolated = copy(self)
            isolated._store = SimulationStore()
            view = isolated.create(session.parameters.payload(), session.rows_by_order[oid])
            fresh = isolated._store.get(view["simulation_id"])
            if not fresh.result["comparisons"] or not view["orders"][0]["status"]["complete"]:
                raise AppError("NO_PLAN", "未找到可用方案", 422)
            work = order_workspace(session.result, oid)
            SavedOrder.capture(fresh.result, oid).restore(work)
            for key in ("rejects", "excluded"):
                work[key] = [
                    r for r in work.get(key, []) if r.get("order_id") != oid
                ] + fresh.result.get(key, [])
            self._ensure_active(session)
            session.result = work
            session.revisions[oid] = revision + 1
            session.saved_at[oid] = _now()
            session.committed = False
            session.committed_at = None
            return presenter.adjustment_view(session, work, oid, None, revision + 1)

    def validate(self, simulation_id: str) -> dict[str, Any]:
        session = self._store.get(simulation_id)
        with session.lock:
            return validate_session(session)

    def commit(self, simulation_id: str) -> dict[str, Any]:
        session = self._store.get(simulation_id)
        self._ensure_active(session)
        with session.lock:
            validation = validate_session(session)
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
        with session.lock:
            if session.shipment_ids is not None:
                return (
                    "预约单.xlsx" if kind == "appointment" else "模拟结果.xlsx",
                    self.archive.download(simulation_id, kind),
                )
            self._ensure_active(session)
            if not session.committed:
                raise AppError("SIMULATION_NOT_COMMITTED", "请先提交方案后再导出", 409)
            validation = validate_session(session)
            if not validation["valid"]:
                raise AppError(
                    "VALIDATION_FAILED", "存在阻断项，无法导出", 409, validation["blockers"]
                )
            if kind == "appointment":
                data = build_appointment_workbook(presenter.appointment_orders(session))
                return f"预约单_{session.simulation_id[:8]}.xlsx", data
            cost = presenter.cost(session.result, session.order_ids)
            data = build_result_workbook(
                session.result,
                session.order_ids,
                cost,
                session.names,
                list(session.context.get("capacity_notes") or []),
                selected_orders=presenter.appointment_orders(session),
            )
            return f"模拟结果_{session.simulation_id[:8]}.xlsx", data

    def _ensure_active(self, session: SimulationSession) -> None:
        if session.shipment_ids is not None:
            raise AppError("LOCKED", "方案已锁定，请重新测算", 409)
        if session.expired:
            raise AppError("SIMULATION_EXPIRED", "参数或数据已变化，请重新模拟", 409)

    def _check_revision(
        self, session: SimulationSession, oid: str, expected: int, draft_id: str | None
    ) -> None:
        if draft_id != session.pending.get(oid):
            raise AppError("DRAFT_CONFLICT", "草稿已变化，请刷新后重试", 409)
        current = session.revisions.get(oid, 0)
        if expected != current:
            raise AppError(
                "REVISION_CONFLICT",
                "该订单已被其他操作修改，请刷新后重试",
                409,
                [{"row": None, "field": "expected_revision", "value": expected}],
            )
