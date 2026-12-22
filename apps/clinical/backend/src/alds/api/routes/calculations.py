"""Owner-scoped asynchronous clinical calculations."""

from typing import Annotated

from fastapi import APIRouter, Header, Query, Request, Response
from pydantic import BaseModel

from alds.adapters.persistence.calculations import Calculations
from alds.api.routes.batches import personal
from alds.api.schemas.simulations import SimulationRequest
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
    jid = queue.submit(write, key, payload.parameters.model_dump(mode="json"))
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
