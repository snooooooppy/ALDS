"""模拟、单票调整与批量操作接口。"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from alds.api.dependencies import get_simulation_service
from alds.api.schemas.simulations import (
    AdjustmentRequest,
    AdjustmentResult,
    BatchMode,
    BatchRequest,
    BatchResult,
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
