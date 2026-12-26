from __future__ import annotations

import json
import uuid
from base64 import b64decode, b64encode
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager, nullcontext
from dataclasses import asdict, replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from alds.adapters.persistence.calculations import Calculations
from alds.adapters.persistence.collaboration import Row, encode, write_context
from alds.adapters.persistence.plans import Plans
from alds.adapters.persistence.repositories import DatasetRepository
from alds.application import simulation_presenter as presenter
from alds.application.contract_quotes import refresh_quotes, verified_price
from alds.application.dispatch import ReportArchive, attachment, shipment, totals
from alds.application.master_data import OrderIssue, order_gaps
from alds.application.orders import OrderSession, validate_orders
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
from alds.ops.governance import require_space
from alds.shared.errors import AppError

MAX_CACHED_VIEW_BYTES = 4 * 1024 * 1024
ViewEncoder = Callable[[dict[str, Any]], bytes]


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


class SimulationService:
    def __init__(
        self,
        store: SimulationStore,
        datasets: DatasetRepository,
        orders: OrderSession,
        *,
        sample: bool = False,
    ) -> None:
        self.sample = sample
        self.archive = ReportArchive()
        self.plans = Plans(datasets.journal) if datasets.journal else None
        self.worker = PackingWorkers()
        self.jobs = PackingJobs()
        self._store = store
        self.pin = store.pin
        self._datasets = datasets
        self._orders = orders
        self._cached_view: tuple[tuple[Any, ...], bytes] | None = None

    def start_job(
        self, sid: str, oid: str, revision: int, deep: bool, draft_id: str | None = None
    ) -> str:
        return self.jobs.submit(self._store.get(sid), oid, revision, deep, draft_id)

    def create(
        self, parameters: dict[str, Any], order_rows: list[dict[str, str]] | None = None
    ) -> dict[str, Any]:
        return presenter.view(self._create_session(parameters, order_rows))

    def calculate(self, job: Row, queue: Calculations) -> str:
        queue.progress(job, "正在读取本批订单与报价快照")
        output: Row = {}
        self._create_session(json.loads(job["params"]), frozen=(job, queue), output=output)
        queue.progress(job, "正在汇总运费与节省金额")
        return encode(output)

    def reopen(self, queue: Calculations, owner: int, batch: str, sid: str) -> None:
        status = queue.get(owner, sid)
        if status["batch"] != batch:
            raise AppError("SIMULATION_NOT_FOUND", "测算结果不存在", 404)
        if status["status"] != "succeeded":
            raise AppError("PLAN_CLOSED", "方案已结束或已过保留期", 409)
        try:
            session = self._store.get(sid)
        except AppError:
            session = None
        if session and (
            (session.pending and not status["draft_count"])
            or (not session.committed and status["confirmed"])
        ):
            # A separate process may have confirmed the report or discarded a legacy draft.
            self._store.detach(sid)
            session = None
        if session is None:
            job = queue.result(owner, batch, sid)
            session = self._create_session(json.loads(job["params"]), frozen=(job, queue))
            assert self.plans
            plan = self.plans.load(sid)
            session.plan_number = plan["number"]
            session.selection_version = plan["selection_version"]
            session.positions = json.loads(plan["selection"]) if plan["selection"] else None
            if not plan["report"]:
                refresh_quotes(session.result)
            session.baseline = dict(session.result)
            for item in plan["tickets"]:
                oid = item["oid"]
                change = json.loads(item["payload"])
                SavedOrder(**change["work"]).restore(session.result)
                session.revisions[oid] = item["revision"]
                if item["saved"]:
                    session.saved_at[oid] = item["saved"]
                if item["draft"]:
                    session.pending[oid] = item["draft"]
                    session.originals[oid] = SavedOrder(**change["prior"])
            if report := plan["report"]:
                # The job can predate the pricing basis used at confirmation.
                # Existing archived prices take precedence over the initial run.
                archived = {
                    o["order_id"]: o["quotes"] for o in report["cost"]["orders"] if o.get("quotes")
                }
                for comparison in session.result["comparisons"]:
                    if comparison["order_id"] in archived:
                        comparison["quotes"] = archived[comparison["order_id"]]
                if report["cost"].get("pool_difference") is None:
                    # Legacy same-box comparisons omitted feasible offers that used
                    # a different box. Only fill missing invited prices in memory.
                    shipped = set(report["order_ids"])
                    for item in session.result["comparisons"]:
                        if item["order_id"] not in shipped or item.get("independent_quotes"):
                            continue
                        offers = {p["supplier_id"]: p for p in item["proposals"]}
                        for quote in item.get("quotes", []):
                            if quote["amount"] is not None or not quote["in_pool"]:
                                continue
                            price = verified_price(offers.get(quote["supplier_id"]))
                            if price is not None:
                                quote.update(amount=price, reason="")
                session.committed = True
                session.committed_at = report["committed_at"]
                session.shipment_ids = report["order_ids"]
                session.files = report["files"]
            else:
                refresh_quotes(session.result)
            session = self._store.attach(session)

    def _publication(self, sid: str) -> AbstractContextManager[None]:
        write = write_context.get()
        if self._datasets.journal and write:
            return Calculations(self._datasets.journal).publication(write.owner, write.batch, sid)
        return nullcontext()

    def _create_session(
        self,
        parameters: dict[str, Any],
        order_rows: list[dict[str, str]] | None = None,
        *,
        publication: AbstractContextManager[None] | None = None,
        frozen: tuple[Row, Calculations] | None = None,
        output: Row | None = None,
    ) -> SimulationSession:
        generation = self._store.generation
        write = write_context.get() if self._datasets.journal and order_rows is None else None
        if frozen:
            job, queue = frozen
            write = None
            snapshot = queue.journal.read(job["owner"], job["batch"], job["revision"])
            order_rows = snapshot["rows"]
            datasets, temperatures, settings = self._datasets.frozen(job["master"])
            parameters = {**parameters, **settings}
        if order_rows is None and not write:
            # New runs use the workspace master. Replays keep their frozen parameters.
            parameters = {**parameters, **self._datasets.calculation_settings()}
        current_rows, filename, revision, _, temporary = self._orders.snapshot()
        rows = order_rows if order_rows is not None else current_rows
        if not rows:
            raise AppError("ORDERS_EMPTY", "请先导入订单", 409)

        source_rows = rows
        rows = validate_orders(rows)
        line_numbers = self._orders.source_rows if order_rows is None else []
        if frozen:
            temporary = snapshot["sizes"]
            line_numbers = [item["line"] for item in snapshot["lines"]]
        elif write:
            if not write.batch or write.revision != str(revision):
                raise AppError("ORDERS_CHANGED", "批次或订单版本已变化，请重新核对", 409)
            if not write.master or self._datasets.revision() != write.master:
                raise AppError("STALE_DATA", "主数据版本已变化，请重新核对", 409)
            datasets, temperatures, settings = self._datasets.frozen(write.master)
            parameters = {**parameters, **settings}
        else:
            datasets, temperatures = self._datasets.latest_with_temperatures(list(master.FIELDS))
        origin = str(parameters.get("default_origin_city") or "苏州").strip() or "苏州"
        alpha = str(parameters.get("alpha") or SCH.DEFAULT_ALPHA)
        rules = dict(parameters.get("rules", {}))
        rules.pop("limit_12l", None)
        ctx, cfg = build_context(
            datasets,
            rows,
            origin,
            alpha,
            temperatures,
            temporary,
            duration_limit=rules.get("duration_limit"),
        )
        if len(line_numbers) == len(rows):
            for item in ctx["temporary_dimensions"]:
                item["row"] = line_numbers[item["row"] - 1]
        mode = parameters.get("mode", "enforce_3d")
        cfg = replace(cfg, volume_sim_mode=mode)
        ctx.update(
            source_rows=source_rows,
            cfg=cfg,
            queued=output is not None,
            worker=self.worker,
            mode=mode,
            rules=rules,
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
        replay = frozen is not None and output is None
        saved = json.loads(frozen[0]["result"]) if frozen and replay else {}
        if "pending_orders" in saved:
            pending = saved["pending_orders"]
            review = saved["review_issues"]
        else:
            pending = order_gaps(ctx, selected, issues=issues)
            review = issue_details(rows, issues)
            if len(line_numbers) == len(rows):
                for item in review:
                    item["row"] = line_numbers[item["row"] - 1]
            if replay:
                # Pre-upgrade jobs lack the pending list. Never let newer validation
                # rules drop a ticket present in the original solver output.
                included = {c["order_id"] for c in saved["result"]["comparisons"]}
                pending = {oid: issues for oid, issues in pending.items() if oid not in included}
                review = [i for i in review if i["order_id"] not in included]
                for source in rows:
                    if order_id(source) not in included:
                        pending.setdefault(order_id(source), ["原测算未纳入"])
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
                    f"{first} · {'；'.join(pending[first][:3])}",
                    422,
                    [{"field": "order_id", "value": oid, "row": None} for oid in pending],
                )

        scope = (
            "multi"
            if set(selected) == set(all_suppliers)
            else "custom:" + ",".join(sorted(selected))
        )
        if frozen and output is not None:
            active, calculator = frozen
            calculator.progress(active, f"已匹配 {len(selected)} 家参选供应商，正在核对线路报价")
            ctx["progress"] = lambda text: calculator.progress(active, text)
        rate_issues: list[Any] = []
        rate_index = pricing.build_rate_index(ctx["rates"], [], rate_issues)
        if frozen and output is None:
            ctx["verified_layouts"] = {
                (uid, supplier): {
                    **value,
                    "counts": tuple(map(tuple, value["counts"])),
                    "layout": b64decode(value["layout"]),
                }
                for uid, supplier, value in saved["layouts"]
            }
        result = (
            saved["result"]
            if frozen and output is None
            else V.canonical_data(
                run_scope(
                    ctx,
                    scope,
                    suppliers_override=selected,
                    rate_index=rate_index,
                    rate_issues=rate_issues,
                )
            )
        )
        if output is not None:
            output["result"] = dict(result)
            output["pending_orders"] = pending
            output["review_issues"] = review
            output["layouts"] = [
                [uid, supplier, {**value, "layout": b64encode(value["layout"]).decode("ascii")}]
                for (uid, supplier), value in ctx.get("verified_layouts", {}).items()
            ]
        result["temporary_dimensions"] = ctx["temporary_dimensions"]
        result["pending_orders"] = pending
        result["review_issues"] = review
        result["batch"] = ADP.append_alpha_to_batch(result["batch"], ctx["alpha"])
        result["capacity_source_map"] = ctx["capacity_source_map"]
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
            simulation_id=frozen[0]["id"] if frozen else uuid.uuid4().hex,
            created_at=datetime.fromtimestamp(frozen[0]["started"], UTC).isoformat()
            if frozen
            else _now(),
            parameters=SimulationParametersView(
                suppliers=selected,
                default_origin_city=origin,
                alpha=ctx["alpha"],
                mode=mode,
                rules=rules,
            ),
            batch_number=snapshot["number"] if frozen else "",
            filename=snapshot["filename"] if frozen else filename,
            sample=self.sample,
            raw_orders=raw_orders,
            rows_by_order=rows_by_order,
            order_ids=list(rows_by_order),
            result=result,
            context=ctx,
            rate_index=rate_index,
            cfg=cfg,
            names=names,
        )
        if frozen:
            return session
        with publication or nullcontext():
            if write and self._datasets.revision() != write.master:
                raise AppError("STALE_DATA", "计算期间主数据已变化，请重新核对", 409)
            self._store.add(session, generation)
        return session

    def get(self, simulation_id: str) -> dict[str, Any]:
        session = self._store.get(simulation_id)
        with session.lock:
            return presenter.view(session)

    def create_serialized(
        self,
        parameters: dict[str, Any],
        encode: ViewEncoder,
        publication: AbstractContextManager[None] | None = None,
    ) -> bytes:
        return self._serialized_view(
            self._create_session(parameters, publication=publication), encode
        )

    def get_serialized(self, simulation_id: str, encode: ViewEncoder) -> bytes:
        return self._serialized_view(self._store.get(simulation_id), encode)

    def _serialized_view(self, session: SimulationSession, encode: ViewEncoder) -> bytes:
        """Share one validated response across reads of the current workspace snapshot."""
        with session.lock:
            key = (
                session.simulation_id,
                tuple(session.revisions.items()),
                tuple(session.pending.items()),
                session.selection_version,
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

    def choose(self, sid: str, positions: list[int], version: int) -> int:
        session = self._store.get(sid)
        with session.lock:
            self._ensure_active(session)
            if session.selection_version != version:
                raise AppError("DISPATCH_CHANGED", "勾选已变更，请刷新确认", 409)
            if len(presenter.selected_ids(session, positions)) != len(positions):
                raise AppError("DISPATCH_RANGE", "请仅选择可发运订单，不可重复", 422)
            positions = sorted(positions)
            if self.plans:
                self.plans.choose(sid, version, positions)
            session.positions = positions
            session.selection_version = version + 1
            return version + 1

    def _edit(
        self,
        session: SimulationSession,
        oid: str,
        work: Row,
        revision: int,
        draft: str | None,
        saved: str | None,
    ) -> None:
        if not self.plans:
            return
        prior = session.originals.get(oid) or SavedOrder.capture(session.result, oid)
        payload = {
            "work": asdict(SavedOrder.capture(work, oid)),
            "prior": asdict(prior) if draft else None,
        }
        self.plans.edit(
            session.simulation_id,
            oid,
            session.revisions.get(oid, 0),
            session.pending.get(oid),
            revision,
            draft,
            saved,
            encode(V.canonical_data(payload)),
        )

    def preview(
        self,
        simulation_id: str,
        oid: str,
        segments: Sequence[dict[str, Any]],
        expected_revision: int,
        supplier_id: str | None = None,
        draft_id: str | None = None,
        *,
        persist: bool = True,
    ) -> dict[str, Any]:
        session = self._store.get(simulation_id)
        with session.lock:
            self._ensure_active(session)
            self._check_revision(session, oid, expected_revision, draft_id)
            work = order_workspace(session.result, oid)
            rec = apply_adjustment(session, work, oid, segments, supplier_id)
            verify_changes(session, work, oid, rec)
            self._ensure_active(session)
            if not persist:
                return presenter.adjustment_view(session, work, oid, rec, expected_revision)
            token = uuid.uuid4().hex
            self._edit(session, oid, work, expected_revision, token, session.saved_at.get(oid))
            if oid not in session.pending:
                session.originals[oid] = SavedOrder.capture(session.result, oid)
            session.result = work
            session.pending[oid] = token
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
            self._edit(session, oid, work, expected_revision, None, session.saved_at.get(oid))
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
            saved = _now()
            self._edit(session, oid, work, expected_revision + 1, None, saved)
            session.result = work
            session.revisions[oid] = expected_revision + 1
            session.pending.pop(oid, None)
            session.originals.pop(oid, None)
            session.saved_at[oid] = saved
            session.committed = False
            session.committed_at = None
            return presenter.adjustment_view(session, work, oid, rec, expected_revision + 1)

    def shipment_summary(
        self,
        sid: str,
        revisions: dict[str, int],
        confirm: bool,
        key: str = "",
        version: int = 0,
        draft_id: str | None = None,
    ) -> Row:
        session = self._store.get(sid)
        with session.lock:
            write = write_context.get()
            if self.plans and write:
                # Legacy callers already supply a unique simulation id and exact revisions.
                key = key or sid
                existing = self.plans.existing(
                    write.owner, sid, revisions if confirm else None, key
                )
                if existing:
                    # A legacy report can lack the aggregate although its frozen
                    # ticket prices survive. Never widen a partial shipment.
                    if (
                        not confirm
                        and not existing.get("expired")
                        and existing["cost"].get("pool_difference") is None
                    ):
                        ids = existing["order_ids"]
                        saved = existing["cost"]
                        restored = presenter.cost(session.result, ids)
                        if (
                            restored["pool_difference"] is not None
                            and restored["current"] == saved["current"]
                            and {o["order_id"]: o["current"] for o in restored["orders"]}
                            == {o["order_id"]: o["current"] for o in saved["orders"]}
                        ):
                            return dict(existing, cost=restored)
                    return existing
            if session.shipment_ids is not None:
                if confirm and revisions != {
                    oid: session.revisions.get(oid, 0) for oid in session.shipment_ids
                }:
                    raise AppError("DISPATCH_CHANGED", "任务已确认，发运范围不可修改", 409)
                return self.archive.summary(sid)
            self._ensure_active(session)
            batch = shipment(session, revisions)
            summary = totals(batch)
            if not confirm:
                if draft_id != next(iter(batch.pending.values()), None):
                    raise AppError("DRAFT_CONFLICT", "草稿已变化，请刷新后重试", 409)
                return summary
            if session.pending or draft_id:
                raise AppError("UNSAVED_ORDER", "确认前请先保存或撤销本票调整", 409)
            if session.selection_version != version:
                raise AppError("DISPATCH_CHANGED", "勾选已变更，请刷新确认", 409)
            if (self.plans or session.positions is not None) and set(
                revisions
            ) != presenter.selected_ids(session):
                raise AppError("DISPATCH_CHANGED", "发运范围与已保存清单不符，请重新核对", 409)
            summary["committed_at"] = _now()
            if self.plans:
                assert write
                require_space(self.plans.path)
                files = self.archive.build_files(batch, summary)
                summary = self.plans.confirm_report(
                    write.owner,
                    V.canonical_data(summary),
                    revisions,
                    key,
                    version,
                    files,
                )
            else:
                self.archive.confirm(session, batch, summary, self._publication(sid))
            session.shipment_ids = batch.order_ids
            session.files = summary["files"]
            session.committed = True
            session.committed_at = summary["committed_at"]
            return summary

    def recalculate(
        self,
        sid: str,
        oid: str,
        revision: int,
        *,
        confirm_reset: bool = False,
        draft_id: str | None = None,
    ) -> dict[str, Any]:
        session = self._store.get(sid)
        with session.lock:
            self._ensure_active(session)
            self._check_revision(session, oid, revision, draft_id)
            if oid not in session.rows_by_order:
                raise AppError("ORDER_UNKNOWN", "订单不存在", 404)
            if (revision > 0 or draft_id) and not confirm_reset:
                raise AppError(
                    "RESET_CONFIRMATION_REQUIRED",
                    "恢复系统推荐会清除本票全部调整，请先确认",
                    409,
                )
            work = order_workspace(session.result, oid)
            SavedOrder.capture(session.baseline, oid).restore(work)
            saved = _now()
            self._edit(session, oid, work, revision + 1, None, saved)
            session.result = work
            session.revisions[oid] = revision + 1
            session.pending.pop(oid, None)
            session.originals.pop(oid, None)
            session.saved_at[oid] = saved
            return presenter.adjustment_view(session, work, oid, None, revision + 1)

    def validate(self, simulation_id: str) -> dict[str, Any]:
        session = self._store.get(simulation_id)
        with session.lock:
            return validate_session(session)

    def commit(self, simulation_id: str) -> dict[str, Any]:
        if self.plans:
            self._ensure_active(self._store.get(simulation_id))
            raise AppError("SHIPMENT_REQUIRED", "请刷新页面并明确勾选发运范围", 409)
        session = self._store.get(simulation_id)
        self._ensure_active(session)
        with session.lock:
            validation = validate_session(session)
            if not validation["valid"]:
                raise AppError(
                    "VALIDATION_FAILED", "存在阻断项，无法提交方案", 409, validation["blockers"]
                )
            revisions = {oid: session.revisions.get(oid, 0) for oid in session.order_ids}
            summary = self.shipment_summary(
                simulation_id, revisions, True, version=session.selection_version
            )
            return {
                "simulation_id": session.simulation_id,
                "committed_at": summary["committed_at"],
                "valid": True,
            }

    def download(self, sid: str, kind: str, owner: int | None) -> tuple[str, bytes]:
        if self.plans and owner is not None:
            plans = self.plans
            summary = plans.existing(owner, sid, None, "")
            if not summary:
                raise AppError("REPORT_MISSING", "报表不存在或已过期", 404)
            return attachment(
                summary, kind, lambda item: plans.download(owner, sid, item), sample=False
            )
        return attachment(
            self.archive.summary(sid),
            kind,
            lambda item: self.archive.download(sid, item),
            sample=self.sample,
        )

    def export(self, simulation_id: str, kind: str) -> tuple[str, bytes]:
        if self.plans and (write := write_context.get()):
            return self.download(simulation_id, kind, write.owner)
        session = self._store.get(simulation_id)
        with session.lock:
            if session.shipment_ids is None:
                self._ensure_active(session)
                raise AppError("SIMULATION_NOT_COMMITTED", "请先确认发运后再导出", 409)
            return self.download(simulation_id, kind, None)

    def _ensure_active(self, session: SimulationSession) -> None:
        if session.shipment_ids is not None:
            raise AppError("LOCKED", "发运已确认，本任务只读", 409)
        if session.expired:
            raise AppError("SIMULATION_EXPIRED", "参数或数据已变化，请重新模拟", 409)

    def _check_revision(
        self, session: SimulationSession, oid: str, expected: int, draft_id: str | None
    ) -> None:
        if session.pending and oid not in session.pending:
            raise AppError("UNSAVED_ORDER", "请先保存或撤销正在调整的订单", 409)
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
