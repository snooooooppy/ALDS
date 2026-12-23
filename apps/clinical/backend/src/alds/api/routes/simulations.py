"""模拟、单票调整与发运报表接口。"""

from __future__ import annotations

import asyncio
from io import BytesIO
from threading import Event
from typing import Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel

from alds.api.dependencies import get_simulation_service
from alds.api.schemas.exports import ExportKind
from alds.api.schemas.packing import (
    PackingBinDetail,
    PackingJobCreated,
    PackingJobStatus,
    PackingPlanSummary,
)
from alds.api.schemas.simulations import (
    AdjustmentRequest,
    AdjustmentResult,
    CommitResult,
    DiscardRequest,
    PlanSelection,
    ShipmentSelection,
    ShipmentSummary,
    SimulationRequest,
    SimulationResponse,
    ValidationResult,
)
from alds.application.simulations import SimulationService
from alds.shared.errors import AppError

router = APIRouter()


def _simulation_json(view: dict[str, Any]) -> bytes:
    return SimulationResponse.model_validate(view).model_dump_json(by_alias=True).encode("utf-8")


@router.post("/simulations", response_model=SimulationResponse)
def create_simulation(
    request: Request,
    payload: SimulationRequest,
    service: SimulationService = Depends(get_simulation_service),
) -> Response:
    accounts = request.app.state.accounts
    if accounts and request.state.workspace is request.state.workspaces.original:
        raise AppError("QUEUE_REQUIRED", "请刷新页面，通过测算队列提交", 409)
    guard = (
        accounts.publication(request.cookies[accounts.cookie], request.state.user.user_id)
        if accounts
        else None
    )
    body = service.create_serialized(payload.parameters.model_dump(), _simulation_json, guard)
    return Response(body, media_type="application/json")


@router.get("/simulations/{simulation_id}", response_model=SimulationResponse)
def get_simulation(
    simulation_id: str,
    service: SimulationService = Depends(get_simulation_service),
) -> Response:
    body = service.get_serialized(simulation_id, _simulation_json)
    return Response(body, media_type="application/json")


@router.post(
    "/simulations/{simulation_id}/orders/{order_id}/preview", response_model=AdjustmentResult
)
def preview_adjustment(
    simulation_id: str,
    order_id: str,
    payload: AdjustmentRequest,
    service: SimulationService = Depends(get_simulation_service),
    persist: bool = True,
) -> AdjustmentResult:
    view = service.preview(
        simulation_id,
        order_id,
        [segment.model_dump() for segment in payload.segments],
        payload.expected_revision,
        payload.supplier_id,
        payload.draft_id,
        persist=persist,
    )
    return AdjustmentResult.model_validate(view)


@router.post(
    "/simulations/{simulation_id}/orders/{order_id}/discard", response_model=AdjustmentResult
)
def discard_adjustment(
    simulation_id: str,
    order_id: str,
    payload: DiscardRequest,
    service: SimulationService = Depends(get_simulation_service),
) -> AdjustmentResult:
    return AdjustmentResult.model_validate(
        service.discard(simulation_id, order_id, payload.expected_revision, payload.draft_id)
    )


@router.patch("/simulations/{simulation_id}/orders/{order_id}", response_model=AdjustmentResult)
def save_adjustment(
    simulation_id: str,
    order_id: str,
    payload: AdjustmentRequest,
    service: SimulationService = Depends(get_simulation_service),
) -> AdjustmentResult:
    view = service.save(
        simulation_id,
        order_id,
        [segment.model_dump() for segment in payload.segments],
        payload.expected_revision,
        payload.supplier_id,
        payload.draft_id,
    )
    return AdjustmentResult.model_validate(view)


@router.get("/simulations/{simulation_id}/validation", response_model=ValidationResult)
def validate_simulation(
    simulation_id: str,
    service: SimulationService = Depends(get_simulation_service),
) -> ValidationResult:
    return ValidationResult.model_validate(service.validate(simulation_id))


@router.post("/simulations/{simulation_id}/commit", response_model=CommitResult)
def commit_simulation(
    simulation_id: str,
    service: SimulationService = Depends(get_simulation_service),
) -> CommitResult:
    return CommitResult.model_validate(service.commit(simulation_id))


@router.get("/simulations/{simulation_id}/exports/{kind}")
def export_simulation(
    simulation_id: str,
    kind: ExportKind,
    service: SimulationService = Depends(get_simulation_service),
) -> StreamingResponse:
    filename, content = service.export(simulation_id, kind.value)
    return StreamingResponse(
        BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename, safe='')}"},
    )


@router.post(
    "/simulations/{simulation_id}/orders/{order_id}/packing-jobs",
    status_code=202,
    response_model=PackingJobCreated,
)
def start_job(
    simulation_id: str,
    order_id: str,
    revision: int,
    deep: bool = False,
    service: SimulationService = Depends(get_simulation_service),
) -> dict[str, str]:
    return {"job_id": service.start_job(simulation_id, order_id, revision, deep)}


@router.get("/packing-jobs/{job_id}", response_model=PackingJobStatus)
def job_status(
    job_id: str, service: SimulationService = Depends(get_simulation_service)
) -> dict[str, Any]:
    return service.jobs.status(job_id)


@router.delete("/packing-jobs/{job_id}", status_code=204)
def cancel_job(
    request: Request, job_id: str, service: SimulationService = Depends(get_simulation_service)
) -> None:
    service.jobs.cancel(job_id, require_existing=bool(request.state.user))


@router.get("/packing-jobs/{job_id}/plans", response_model=list[PackingPlanSummary])
def job_plans(
    job_id: str, service: SimulationService = Depends(get_simulation_service)
) -> list[dict[str, Any]]:
    return service.jobs.plans(job_id)


@router.get(
    "/packing-jobs/{job_id}/plans/{plan_id}/original", response_model=list[PackingBinDetail]
)
def job_original(
    job_id: str, plan_id: str, service: SimulationService = Depends(get_simulation_service)
) -> list[dict[str, Any]]:
    return service.jobs.original_bins(job_id, plan_id)


@router.get("/packing-jobs/{job_id}/plans/{plan_id}/bins/{bin_id}", response_model=PackingBinDetail)
async def job_bin(
    request: Request,
    job_id: str,
    plan_id: str,
    bin_id: str,
    stage: int = Query(0, ge=0, le=2),
    service: SimulationService = Depends(get_simulation_service),
) -> dict[str, Any]:
    disconnected = Event()

    async def watch_connection() -> None:
        while not await request.is_disconnected():
            await asyncio.sleep(0.1)
        disconnected.set()

    watcher = asyncio.create_task(watch_connection())
    try:
        return await run_in_threadpool(
            service.jobs.bin_detail, job_id, plan_id, bin_id, stage, disconnected
        )
    finally:
        disconnected.set()
        watcher.cancel()
        await asyncio.gather(watcher, return_exceptions=True)


class PlanEntry(BaseModel):
    id: str
    number: str
    revision: int
    suppliers: list[str]
    report_id: str | None


@router.get("/plans")
def list_plans(
    request: Request, service: SimulationService = Depends(get_simulation_service)
) -> list[PlanEntry]:
    if not service.plans or not request.state.user:
        raise AppError("PERSONAL_ONLY", "需要个人账号", 403)
    return [
        PlanEntry(**plan)
        for plan in service.plans.history(
            request.state.user.user_id, request.state.workspace.orders.batch
        )
    ]


@router.put("/simulations/{simulation_id}/selection")
def choose_tickets(
    simulation_id: str,
    payload: PlanSelection,
    service: SimulationService = Depends(get_simulation_service),
) -> dict[str, int]:
    return {"version": service.choose(simulation_id, payload.positions, payload.version)}


@router.post("/reports/{sid}/batches/{kind}")
def related_batch(
    request: Request,
    sid: str,
    kind: Literal["remaining", "revision"],
    service: SimulationService = Depends(get_simulation_service),
) -> dict[str, str]:
    if not service.plans or not request.state.user:
        raise AppError("PERSONAL_ONLY", "需要正式个人账号", 403)
    return {"batch_id": service.plans.related(request.state.user.user_id, sid, kind)}


@router.post("/simulations/{simulation_id}/shipment")
def shipment_summary(
    simulation_id: str,
    payload: ShipmentSelection,
    confirm: bool = False,
    key: str = Header(default="", alias="Idempotency-Key", max_length=128),
    service: SimulationService = Depends(get_simulation_service),
) -> ShipmentSummary:
    return ShipmentSummary.model_validate(
        service.shipment_summary(
            simulation_id,
            payload.revisions,
            confirm,
            key,
            payload.selection_version,
            payload.acknowledge_duplicate,
        )
    )


@router.post("/simulations/{simulation_id}/orders/{order_id}/recalculate")
def recalculate(
    simulation_id: str,
    order_id: str,
    revision: int,
    confirm_reset: bool = False,
    service: SimulationService = Depends(get_simulation_service),
) -> AdjustmentResult:
    return AdjustmentResult.model_validate(
        service.recalculate(simulation_id, order_id, revision, confirm_reset=confirm_reset)
    )


@router.get("/reports")
def recent_reports(
    request: Request,
    response: Response,
    before: int | None = Query(None, ge=0),
    service: SimulationService = Depends(get_simulation_service),
) -> list[ShipmentSummary]:
    reports, cursor = (
        service.plans.recent(request.state.user.user_id, before)
        if service.plans
        else service.archive.recent(before)
    )
    if cursor:
        response.headers["X-Reports-Before"] = str(cursor)
    return [ShipmentSummary.model_validate(item) for item in reports]


@router.get("/reports/{simulation_id}/{kind}")
def download_report(
    request: Request,
    simulation_id: str,
    kind: ExportKind,
    service: SimulationService = Depends(get_simulation_service),
) -> StreamingResponse:
    filename = "供应商发运预约单.xlsx" if kind.value == "appointment" else "模拟与比价结果.xlsx"
    if request.state.workspace is not request.state.workspaces.original:
        filename = "示例-" + filename
    return StreamingResponse(
        BytesIO(
            service.plans.download(request.state.user.user_id, simulation_id, kind.value)
            if service.plans
            else service.archive.download(simulation_id, kind.value)
        ),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename, safe='')}"},
    )
