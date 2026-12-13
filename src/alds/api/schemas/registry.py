"""所有需要在 OpenAPI 中暴露的契约模型。"""

from __future__ import annotations

from pydantic import BaseModel

from alds.api.schemas.common import (
    ErrorDetail,
    ErrorResponse,
    HealthResponse,
    SessionResponse,
    ShutdownResponse,
)
from alds.api.schemas.datasets import (
    DatasetPreview,
    DatasetStatus,
    DatasetStatusResponse,
    ImportResult,
)
from alds.api.schemas.exports import ExportRequest
from alds.api.schemas.orders import (
    OrderImportRequest,
    OrderImportResult,
    OrderListResponse,
    OrderPatch,
    OrderRow,
    OrderRowsUpdate,
)
from alds.api.schemas.preferences import Preferences, PreferencesResponse
from alds.api.schemas.simulations import (
    AdjustmentRequest,
    AdjustmentResult,
    BatchItem,
    BatchItemResult,
    BatchRequest,
    BatchResult,
    BoxOption,
    CommitResult,
    CostSummary,
    OrderCost,
    OrderLineResult,
    OrderResult,
    OrderStatus,
    SegmentAdjustment,
    SegmentResult,
    SimulationParameters,
    SimulationRequest,
    SimulationResponse,
    SupplierProposal,
    ValidationBlocker,
    ValidationResult,
)

CONTRACT_MODELS: tuple[type[BaseModel], ...] = (
    ErrorDetail,
    ErrorResponse,
    HealthResponse,
    SessionResponse,
    ShutdownResponse,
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
    OrderRowsUpdate,
    OrderListResponse,
    OrderPatch,
    OrderStatus,
    SimulationParameters,
    SegmentResult,
    BoxOption,
    SupplierProposal,
    OrderLineResult,
    OrderResult,
    OrderCost,
    CostSummary,
    SimulationRequest,
    SimulationResponse,
    SegmentAdjustment,
    AdjustmentRequest,
    AdjustmentResult,
    BatchItem,
    BatchRequest,
    BatchItemResult,
    BatchResult,
    CommitResult,
    ValidationBlocker,
    ValidationResult,
)
