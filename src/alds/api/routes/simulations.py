"""模拟、单票调整与批量操作接口。"""

from __future__ import annotations

from io import BytesIO
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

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
    BatchMode,
    BatchRequest,
    BatchResult,
    CommitResult,
    DiscardRequest,
    ShipmentSelection,
    ShipmentSummary,
    SimulationRequest,
    SimulationResponse,
    ValidationResult,
)
from alds.application.simulations import SimulationService

router = APIRouter()


@router.post("/simulations", response_model=SimulationResponse)
def create_simulation(
    payload: SimulationRequest,
    service: SimulationService = Depends(get_simulation_service),
) -> SimulationResponse:
    parameters = payload.parameters.model_dump()
    # Preserve the difference between an explicit direction lock and a weight-only rule.
    # The billable solver still defaults to XYZ, while previews try all axes.
    for sap, product in payload.parameters.rules.products.items():
        if "rotations" not in product.model_fields_set:
            parameters["rules"]["products"][sap].pop("rotations", None)
    view = service.create(parameters)
    return SimulationResponse.model_validate(view)


@router.get("/simulations/{simulation_id}", response_model=SimulationResponse)
def get_simulation(
    simulation_id: str,
    service: SimulationService = Depends(get_simulation_service),
) -> SimulationResponse:
    return SimulationResponse.model_validate(service.get(simulation_id))


@router.post(
    "/simulations/{simulation_id}/orders/{order_id}/preview", response_model=AdjustmentResult
)
def preview_adjustment(
    simulation_id: str,
    order_id: str,
    payload: AdjustmentRequest,
    service: SimulationService = Depends(get_simulation_service),
) -> AdjustmentResult:
    view = service.preview(
        simulation_id,
        order_id,
        [segment.model_dump() for segment in payload.segments],
        payload.expected_revision,
        payload.supplier_id,
        payload.draft_id,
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


@router.post("/simulations/{simulation_id}/batch", response_model=BatchResult)
def batch_operation(
    simulation_id: str,
    payload: BatchRequest,
    service: SimulationService = Depends(get_simulation_service),
) -> BatchResult:
    view = service.batch(
        simulation_id,
        payload.mode.value if isinstance(payload.mode, BatchMode) else str(payload.mode),
        [item.model_dump() for item in payload.items],
    )
    return BatchResult.model_validate(view)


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
def cancel_job(job_id: str, service: SimulationService = Depends(get_simulation_service)) -> None:
    service.jobs.cancel(job_id)


@router.get("/packing-jobs/{job_id}/plans", response_model=list[PackingPlanSummary])
def job_plans(
    job_id: str, service: SimulationService = Depends(get_simulation_service)
) -> list[dict[str, Any]]:
    return service.jobs.plans(job_id)


@router.get("/packing-jobs/{job_id}/plans/{plan_id}/bins/{bin_id}", response_model=PackingBinDetail)
def job_bin(
    job_id: str,
    plan_id: str,
    bin_id: str,
    service: SimulationService = Depends(get_simulation_service),
) -> dict[str, Any]:
    return service.jobs.bin_detail(job_id, plan_id, bin_id)


@router.post("/simulations/{simulation_id}/shipment")
def shipment_summary(
    simulation_id: str,
    payload: ShipmentSelection,
    confirm: bool = False,
    service: SimulationService = Depends(get_simulation_service),
) -> ShipmentSummary:
    return ShipmentSummary.model_validate(
        service.shipment_summary(simulation_id, payload.revisions, confirm)
    )


@router.post("/simulations/{simulation_id}/orders/{order_id}/recalculate")
def recalculate(
    simulation_id: str,
    order_id: str,
    revision: int,
    service: SimulationService = Depends(get_simulation_service),
) -> AdjustmentResult:
    return AdjustmentResult.model_validate(service.recalculate(simulation_id, order_id, revision))


@router.get("/reports")
def recent_reports(
    service: SimulationService = Depends(get_simulation_service),
) -> list[ShipmentSummary]:
    return [ShipmentSummary.model_validate(item) for item in service.archive.recent()]


@router.get("/reports/{simulation_id}/{kind}")
def download_report(
    simulation_id: str,
    kind: ExportKind,
    service: SimulationService = Depends(get_simulation_service),
) -> StreamingResponse:
    filename = "供应商发运预约单.xlsx" if kind.value == "appointment" else "模拟与比价结果.xlsx"
    return StreamingResponse(
        BytesIO(service.archive.download(simulation_id, kind.value)),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename, safe='')}"},
    )
