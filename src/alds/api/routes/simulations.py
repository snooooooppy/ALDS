"""模拟、单票调整与批量操作接口。"""

from __future__ import annotations

from io import BytesIO
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from alds.api.dependencies import get_simulation_service
from alds.api.schemas.exports import ExportKind
from alds.api.schemas.simulations import (
    AdjustmentRequest,
    AdjustmentResult,
    BatchMode,
    BatchRequest,
    BatchResult,
    CommitResult,
    SimulationRequest,
    SimulationResponse,
    ValidationResult,
)
from alds.application.simulations import SimulationService
from alds.domain.packing3d.layouts import preview_layouts
from alds.shared.errors import AppError

router = APIRouter()


@router.post("/simulations", response_model=SimulationResponse)
def create_simulation(
    payload: SimulationRequest,
    service: SimulationService = Depends(get_simulation_service),
) -> SimulationResponse:
    view = service.create(payload.parameters.model_dump())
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
    )
    return AdjustmentResult.model_validate(view)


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


@router.post("/simulations/{simulation_id}/orders/{order_id}/packing-jobs", status_code=202)
def start_job(
    simulation_id: str,
    order_id: str,
    revision: int,
    deep: bool = False,
    service: SimulationService = Depends(get_simulation_service),
) -> dict[str, str]:
    return {"job_id": service.start_job(simulation_id, order_id, revision, deep)}


@router.get("/packing-jobs/{job_id}")
def job_status(
    job_id: str, service: SimulationService = Depends(get_simulation_service)
) -> dict[str, Any]:
    j = service.jobs.get(job_id)
    return {
        k: j.get(k) for k in ("job_id", "revision", "status", "message", "progress", "elapsed_ms")
    }


@router.delete("/packing-jobs/{job_id}", status_code=204)
def cancel_job(job_id: str, service: SimulationService = Depends(get_simulation_service)) -> None:
    service.jobs.cancel(job_id)


@router.get("/packing-jobs/{job_id}/plans")
def job_plans(
    job_id: str, service: SimulationService = Depends(get_simulation_service)
) -> list[dict[str, Any]]:
    plans = []
    for plan in service.jobs.get(job_id)["plans"]:
        bins = [{k: v for k, v in b.items() if k != "placements"} for b in plan["bins"]]
        plans.append({**plan, "bins": bins})
    return plans


@router.get("/packing-jobs/{job_id}/plans/{plan_id}/bins/{bin_id}")
def job_bin(
    job_id: str,
    plan_id: str,
    bin_id: str,
    service: SimulationService = Depends(get_simulation_service),
) -> dict[str, Any]:
    job = service.jobs.get(job_id)
    for plan in job["plans"]:
        if plan["plan_id"] == plan_id:
            for b in plan["bins"]:
                if b["bin_id"] == bin_id:
                    return dict(
                        **{
                            **b,
                            **preview_layouts(b, plan["supplier"], job["session"].context["rules"]),
                        },
                        revision=job["revision"],
                        schema_version="1.0",
                        engine="packingsolver.box 0.1.1429",
                    )
    raise AppError("BIN_NOT_FOUND", "箱体不存在", 404)
