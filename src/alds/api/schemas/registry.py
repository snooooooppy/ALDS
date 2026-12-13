"""所有需要在 OpenAPI 中暴露的契约模型。"""

from __future__ import annotations

from pydantic import BaseModel

from alds.api.schemas.common import ErrorDetail, ErrorResponse, HealthResponse
from alds.api.schemas.datasets import (
    DatasetPreview,
    DatasetStatus,
    DatasetStatusResponse,
    ImportResult,
)
from alds.api.schemas.exports import ExportRequest
from alds.api.schemas.orders import OrderImportRequest, OrderImportResult, OrderPatch, OrderRow
from alds.api.schemas.preferences import Preferences, PreferencesResponse
from alds.api.schemas.simulations import (
    AdjustmentRequest,
    AdjustmentResult,
    CostSummary,
    OrderCost,
    OrderResult,
    OrderStatus,
    SegmentAdjustment,
    SegmentResult,
    SimulationParameters,
    SimulationRequest,
    SimulationResponse,
    SupplierProposal,
)

CONTRACT_MODELS: tuple[type[BaseModel], ...] = (
    ErrorDetail,
    ErrorResponse,
    HealthResponse,
    Preferences,
    PreferencesResponse,
    DatasetStatus,
    DatasetStatusResponse,
    DatasetPreview,
    ImportResult,
    ExportRequest,
    OrderRow,
    OrderImportRequest,
    OrderImportResult,
    OrderPatch,
    OrderStatus,
    SimulationParameters,
    SegmentResult,
    SupplierProposal,
    OrderResult,
    OrderCost,
    CostSummary,
    SimulationRequest,
    SimulationResponse,
    SegmentAdjustment,
    AdjustmentRequest,
    AdjustmentResult,
)
