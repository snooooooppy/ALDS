"""Owner-scoped asynchronous clinical calculations."""

from typing import Annotated

from fastapi import APIRouter, Header, Query, Request, Response
from pydantic import BaseModel

from alds.adapters.persistence.calculations import Calculations
from alds.api.routes.batches import personal
from alds.api.schemas.simulations import SimulationRequest
from alds.application.master_data import order_gaps
from alds.application.simulation_engine import build_context, order_id
from alds.shared.errors import AppError

router = APIRouter(prefix="/calculation-jobs")


class Job(BaseModel):
    id: str
    batch: str
    number: str
    confirmed: bool = False
    plan_number: str | None = None
    revision: int
    master: str
    engine: str
    status: str
    attempt: int
    created: float
    started: float | None
    finished: float | None
    message: str | None
    draft_count: int = 0
    stale: bool
    position: int | None
    included_count: int | None = None
    deferred_count: int | None = None
    supplier_count: int | None = None


def owner(request: Request) -> int:
    if not request.state.user:
        raise AppError("PERSONAL_ONLY", "需要个人账号", 403)
    return int(request.state.user.user_id)


@router.post("", status_code=202)
def submit(
    request: Request,
    response: Response,
    payload: SimulationRequest,
    key: Annotated[
        str,
        Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.-]+$"),
    ],
) -> Job:
    write = personal()
    queue: Calculations = request.app.state.calculations

    def validate() -> tuple[int, int]:
        from alds.application.orders import validate_orders

        assert write.master and write.revision
        source = queue.journal.read(write.owner, write.batch, int(write.revision))
        rows = validate_orders(source["rows"])
        data, temperatures, settings = request.state.workspace.datasets.repository.frozen(
            write.master
        )
        params = payload.parameters
        ctx, _ = build_context(
            data,
            rows,
            params.default_origin_city,
            str(settings["alpha"]),
            temperatures,
            source["sizes"],
            duration_limit=settings.get("rules", {}).get("duration_limit"),
        )
        if not set(params.suppliers).issubset(ctx["suppliers"]):
            raise AppError("SUPPLIER_UNKNOWN", "原参选供应商已失效，请重新选择", 422)
        deferred = order_gaps(ctx, params.suppliers)
        eligible = {order_id(r) for r in rows} - deferred.keys()
        if not eligible:
            raise AppError("ORDER_LINES_EXCLUDED", "暂无可测算订单，请处理暂缓原因", 422)

        return len(eligible), len(deferred)

    jid = queue.submit(write, key, payload.parameters.model_dump(mode="json"), validate)
    response.headers["Location"] = "calculation-jobs/" + jid
    return Job(**queue.get(write.owner, jid))


@router.get("")
def jobs(
    request: Request,
    batch: str | None = None,
    ended: bool = False,
    offset: Annotated[int, Query(ge=0, le=2147483647)] = 0,
) -> list[Job]:
    uid = owner(request)
    return [
        Job(**r)
        for r in request.app.state.calculations.list_jobs(
            uid, batch=batch, ended=ended, offset=offset
        )
    ]


@router.get("/{jid}")
def status(request: Request, jid: str) -> Job:
    uid = owner(request)
    return Job(**request.app.state.calculations.get(uid, jid))


@router.post("/{jid}/cancel")
def cancel(request: Request, jid: str) -> Job:
    uid = owner(request)
    request.app.state.calculations.change(uid, jid, False)
    return status(request, jid)


@router.post("/{jid}/resume")
def resume(request: Request, jid: str) -> Job:
    uid = owner(request)
    request.app.state.calculations.change(uid, jid, True)
    return status(request, jid)
