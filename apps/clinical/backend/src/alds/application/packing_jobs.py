"""Ephemeral previews tied to the frozen session and the saved order revision."""

from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore, Event, Lock
from time import monotonic
from typing import Any
from uuid import uuid4

from alds.application.packing_service import alternatives, verify_proposal
from alds.config.constants import PACKING_JOB_LIMIT, PACKING_SEARCH_SECONDS
from alds.shared.errors import AppError

Row = dict[str, Any]
# Shared by all users and batches in the single API process.
_PREVIEWS = BoundedSemaphore(2)
_LAYOUTS = BoundedSemaphore(2)


class _PreviewCancel(Event):
    """The preview stops on either request disconnect or whole-job cancellation."""

    def __init__(self, job: Event, disconnected: Event) -> None:
        super().__init__()
        self.job = job
        self.disconnected = disconnected

    def is_set(self) -> bool:
        return self.job.is_set() or self.disconnected.is_set()


class PackingJobs:
    def __init__(self) -> None:
        self.queue = ThreadPoolExecutor(max_workers=1)
        self.jobs: dict[str, Row] = {}
        self.lock = Lock()
        self.closed = False

    def submit(
        self, session: Any, oid: str, revision: int, deep: bool, draft_id: str | None = None
    ) -> str:
        with session.lock, self.lock:
            if self.closed:
                raise AppError("WORKSPACE_CHANGED", "工作区已切换，请刷新后重试", 409)
            comparison = next(
                (c for c in session.result["comparisons"] if c["order_id"] == oid), None
            )
            if not comparison:
                raise AppError("ORDER_NOT_FOUND", "未找到订单", 404)
            if session.parameters.mode == "scalar":
                raise AppError("SCALAR", "请启用三维预览", 422)
            if (
                session.pending.get(oid) != draft_id
                or session.expired
                or session.revisions.get(oid, 0) != revision
            ):
                raise AppError("STALE_JOB", "订单已更新，请刷新", 409)
            while len(self.jobs) >= PACKING_JOB_LIMIT:
                key = next((k for k, j in self.jobs.items() if j["status"] != "RUNNING"), None)
                if not key:
                    raise AppError("BUSY", "预览任务已满", 429)
                self.jobs.pop(key)["cancel"].set()
            jid = uuid4().hex
            job: Row = dict(
                job_id=jid,
                status="RUNNING",
                cancel=Event(),
                session=session,
                oid=oid,
                revision=revision,
                draft_id=draft_id,
                plans=[],
                progress=0,
                deep=deep,
            )
            self.jobs[jid] = job
            if not _PREVIEWS.acquire(blocking=False):
                self.jobs.pop(jid)
                raise AppError("BUSY", "预览繁忙，请稍后重试", 429)
            try:
                future = self.queue.submit(self._compute, job, comparison, session.result, deep)
            except Exception:
                _PREVIEWS.release()
                self.jobs.pop(jid)
                raise
            future.add_done_callback(lambda _: _PREVIEWS.release())
            return jid

    def _compute(self, job: Row, comparison: Row, result: Row, deep: bool) -> None:
        session = job["session"]
        try:
            units = [u for u in result["units"] if u["order_id"] == job["oid"]]
            proposals = sorted(
                comparison["proposals"],
                key=lambda p: (
                    p["supplier_id"] != comparison["selected_supplier"],
                    not p["complete"],
                ),
            )
            start = monotonic()
            for i, p in enumerate(proposals):
                if job["cancel"].is_set():
                    break
                check = verify_proposal(session.context, units, p, 30 if deep else 2, job["cancel"])
                job["plans"].append(
                    dict(
                        plan_id=str(i + 1),
                        supplier=p["supplier_id"],
                        selected=p["supplier_id"] == comparison["selected_supplier"],
                        amount=p["total_amount"],
                        **check,
                    )
                )
                job["progress"] = int(100 * (i + 1) / len(proposals))
            feasible = sum(bool(p["bins"]) for p in job["plans"])
            for proposal in proposals:
                if (
                    feasible >= 3
                    or job["cancel"].is_set()
                    or not proposal.get("under_constraint", True)
                ):
                    break
                for alt in alternatives(
                    session.context,
                    units,
                    proposal,
                    session.rate_index,
                    deadline=start + PACKING_SEARCH_SECONDS,
                    cancel=job["cancel"],
                ):
                    if (
                        feasible >= 3
                        or job["cancel"].is_set()
                        or monotonic() - start > PACKING_SEARCH_SECONDS
                    ):
                        break
                    check = verify_proposal(session.context, units, alt, 2, job["cancel"])
                    if not check["bins"]:
                        continue
                    job["plans"].append(
                        dict(
                            plan_id=str(len(job["plans"]) + 1),
                            supplier=alt["supplier_id"],
                            selected=False,
                            alternative=True,
                            amount=alt["total_amount"],
                            **check,
                        )
                    )
                    feasible += 1
            job["elapsed_ms"] = round(1000 * (monotonic() - start))
            job["status"] = "ERROR" if job["cancel"].is_set() else "DONE"
        except Exception as exc:
            job.update(status="ERROR", message=str(exc)[:180])

    def get(self, jid: str) -> Row:
        with self.lock:
            job = self.jobs.get(jid)
            if not job:
                raise AppError("NOT_FOUND", "预览已释放，请重新计算", 404)
            s = job["session"]
            if (
                job["cancel"].is_set()
                or s.pending.get(job["oid"]) != job["draft_id"]
                or s.expired
                or s.revisions.get(job["oid"], 0) != job["revision"]
            ):
                job["cancel"].set()
                raise AppError("STALE_JOB", "方案已过期，请重新计算", 409)
            return job

    def status(self, jid: str) -> Row:
        job = self.get(jid)
        return {
            k: job.get(k)
            for k in ("job_id", "revision", "status", "message", "progress", "elapsed_ms")
        }

    def plans(self, jid: str) -> list[Row]:
        return [
            {
                **plan,
                "bins": [{k: v for k, v in b.items() if k != "placements"} for b in plan["bins"]],
            }
            for plan in self.get(jid)["plans"]
        ]

    def original_bins(self, jid: str, plan_id: str) -> list[Row]:
        """Read the verified bill without waiting for any solver or alternatives."""
        job = self.get(jid)
        for plan in job["plans"]:
            if plan["plan_id"] == plan_id:
                return [
                    dict(box, revision=job["revision"], schema_version="1.1")
                    for box in plan["bins"]
                ]
        raise AppError("PLAN_NOT_FOUND", "方案不存在", 404)

    def bin_detail(
        self, jid: str, plan_id: str, bin_id: str, stage: int = 0, disconnected: Event | None = None
    ) -> Row:
        job = self.get(jid)
        for plan in job["plans"]:
            if plan["plan_id"] != plan_id:
                continue
            for box in plan["bins"]:
                if box["bin_id"] == bin_id:
                    ctx = job["session"].context
                    request = dict(
                        preview_bin=box,
                        stage=stage,
                        supplier=plan["supplier"],
                        rules=ctx["rules"],
                        revision=job["revision"],
                        deep=job["deep"],
                        order_id=job["oid"],
                    )
                    seconds = 30 if job["deep"] else (2, 6, 22)[stage]
                    cancel = _PreviewCancel(job["cancel"], disconnected or Event())
                    if not _LAYOUTS.acquire(blocking=False):
                        raise AppError("BUSY", "布局预览繁忙，请稍后重试", 429)
                    try:
                        result = ctx["worker"].run(request, seconds, cancel)
                    finally:
                        _LAYOUTS.release()
                    self.get(jid)
                    return {
                        **box,
                        **result.get(
                            "detail",
                            dict(
                                recommended_mode="original",
                                layouts={},
                                layout_warning=result.get("message", "优化未完成"),
                            ),
                        ),
                        "revision": job["revision"],
                        "schema_version": "1.1",
                    }
        raise AppError("BIN_NOT_FOUND", "箱体不存在", 404)

    def cancel(self, jid: str, *, require_existing: bool = False) -> None:
        with self.lock:
            job = self.jobs.pop(jid, None)
            if job:
                job["cancel"].set()
            elif require_existing:
                raise AppError("NOT_FOUND", "预览已释放，请重新计算", 404)

    def busy(self) -> bool:
        with self.lock:
            return any(job["status"] == "RUNNING" for job in self.jobs.values())

    def close(self) -> None:
        with self.lock:
            self.closed = True
            for job in self.jobs.values():
                job["cancel"].set()
            self.jobs.clear()
        self.queue.shutdown(wait=True, cancel_futures=True)
