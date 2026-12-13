"""模拟、人工调整与成本汇总契约。"""

from __future__ import annotations

from decimal import Decimal
from enum import StrEnum
from typing import Literal

from pydantic import Field

from alds.api.schemas.common import ApiModel, Identifier, Money
from alds.domain.selection import Strategy


class StatusKind(StrEnum):
    OK = "ok"
    WARN = "warn"
    BAD = "bad"
    BLUE = "blue"
    DEFAULT = "default"


class SelectionSource(StrEnum):
    RECOMMENDED_AUTO = "recommended_auto"
    MANUAL = "manual"


class StatusSource(StrEnum):
    MATRIX = "matrix"
    GEOMETRY = "geometry"


class OrderStatus(ApiModel):
    text: str
    kind: StatusKind = StatusKind.DEFAULT
    complete: bool = False
    manual_released: bool = False


class ProductRule(ApiModel):
    rotations: list[Literal["XYZ", "YXZ", "XZY", "YZX", "ZXY", "ZYX"]] = Field(
        default=["XYZ"], min_length=1
    )
    weight_g: int | None = Field(default=None, gt=0)
    max_above_g: int | None = Field(default=None, ge=0)
    max_layers: int | None = Field(default=None, gt=0)


class BoxRule(ApiModel):
    supplier: Identifier
    box: Identifier
    temperature: Identifier
    max_payload_g: int | None = Field(default=None, gt=0)
    reserved_height_mm: int = Field(default=0, ge=0)
    max_offset_mm: int | None = Field(default=None, ge=0)


class PackingRules(ApiModel):
    products: dict[str, ProductRule] = Field(default_factory=dict)
    boxes: list[BoxRule] = Field(default_factory=list)


class SimulationParameters(ApiModel):
    strategy: Strategy = "boxes"
    mode: Literal["scalar", "preview_3d", "shadow_3d", "enforce_3d"] = "enforce_3d"
    rules: PackingRules = Field(default_factory=PackingRules)
    suppliers: list[Identifier] = Field(min_length=1)
    default_origin_city: Identifier = "苏州"
    alpha: Decimal = Field(default=Decimal("0.80"), gt=0, le=1)


class BoxOption(ApiModel):
    capacity: int | None = None
    box_id: Identifier
    label: str = ""


class SegmentResult(ApiModel):
    unit_id: Identifier
    zone_id: Identifier | None = None
    zone_label: str = ""
    box_id: str | None = None
    box_count: int = Field(default=0, ge=0)
    unit_price: Money | None = None
    manual_price: bool = False
    amount: Money | None = None
    capacity_source: StatusSource | None = None
    note: str | None = None
    box_options: list[BoxOption] = Field(default_factory=list)
    editable: bool = False


class OrderLineResult(ApiModel):
    row_start: int = Field(ge=1)
    row_span: int = Field(ge=1)
    unit_id: Identifier
    sap_code: str
    drug_name: str
    zone_label: str
    qty: str


class SupplierProposal(ApiModel):
    packing_status: str | None = None
    supplier_id: Identifier
    supplier_name: str = ""
    complete: bool = False
    under_constraint: bool = True
    total_amount: Money | None = None
    reasons: list[str] = Field(default_factory=list)
    segments: list[SegmentResult]


class OrderResult(ApiModel):
    hospital_name: str = ""
    hospital_city: str = ""
    center_id: str = ""
    draft_id: Identifier | None = None
    order_id: Identifier
    revision: int = Field(default=0, ge=0)
    plan_no: str = ""
    applicant: str = ""
    rows: list[OrderLineResult]
    status: OrderStatus
    selected_supplier_id: Identifier | None = None
    selection_source: SelectionSource = SelectionSource.RECOMMENDED_AUTO
    proposals: list[SupplierProposal]
    current_amount: Money | None = None


class OrderCost(ApiModel):
    order_id: Identifier
    best: Money | None = None
    worst: Money | None = None
    current: Money | None = None
    included: bool = False
    reason: str = ""
    selected_complete: bool = False
    n_complete: int = Field(default=0, ge=0)
    capped: bool = False
    manual: bool = False


class CostSummary(ApiModel):
    best: Money
    current: Money
    worst: Money
    gap: Money
    covered: int = Field(ge=0)
    total: int = Field(ge=0)
    no_plan: int = Field(ge=0)
    blocked: int = Field(ge=0)
    incomplete_selected: int = Field(ge=0)
    comparable: bool
    orders: list[OrderCost] = Field(default_factory=list)
    manual_released: int = Field(default=0, ge=0)


class SimulationRequest(ApiModel):
    parameters: SimulationParameters


class SimulationResponse(ApiModel):
    simulation_id: Identifier
    created_at: str
    parameters: SimulationParameters
    orders: list[OrderResult]
    pending_orders: dict[str, list[str]] = Field(default_factory=dict)
    cost_summary: CostSummary
    expired: bool = False
    committed: bool = False
    committed_at: str | None = None


class CommitResult(ApiModel):
    simulation_id: Identifier
    committed_at: str
    valid: bool


class SegmentAdjustment(ApiModel):
    unit_id: Identifier
    box_id: Identifier | None = None
    box_count: int | None = Field(default=None, ge=0)
    unit_price: Money | None = None


class AdjustmentRequest(ApiModel):
    draft_id: Identifier | None = None
    segments: list[SegmentAdjustment] = Field(default_factory=list)
    supplier_id: Identifier | None = None
    expected_revision: int = Field(ge=0)
    reason: str = ""


class DiscardRequest(ApiModel):
    draft_id: Identifier
    expected_revision: int = Field(ge=0)


class AdjustmentResult(ApiModel):
    order: OrderResult
    revision: int = Field(ge=0)
    changed: bool
    cost_summary: CostSummary


class BatchMode(StrEnum):
    APPLY = "apply"
    SAVE = "save"


class BatchItem(ApiModel):
    draft_id: Identifier | None = None
    order_id: Identifier
    segments: list[SegmentAdjustment] = Field(default_factory=list)
    supplier_id: Identifier | None = None
    expected_revision: int = Field(ge=0)


class BatchRequest(ApiModel):
    mode: BatchMode = BatchMode.APPLY
    items: list[BatchItem] = Field(min_length=1)


class BatchItemStatus(StrEnum):
    APPLIED = "applied"
    SAVED = "saved"
    FAILED = "failed"
    SKIPPED = "skipped"


class BatchItemResult(ApiModel):
    order_id: Identifier
    status: BatchItemStatus
    revision: int = Field(ge=0)
    message: str = ""
    order: OrderResult | None = None


class BatchResult(ApiModel):
    mode: BatchMode
    total: int = Field(ge=0)
    succeeded: int = Field(ge=0)
    failed: int = Field(ge=0)
    skipped: int = Field(ge=0)
    items: list[BatchItemResult] = Field(default_factory=list)
    cost_summary: CostSummary


class ValidationBlocker(ApiModel):
    code: str
    order_id: Identifier | None = None
    message: str


class ValidationResult(ApiModel):
    valid: bool
    expired: bool
    blockers: list[ValidationBlocker]


class ShipmentSelection(ApiModel):
    revisions: dict[str, int]


class Reservation(ApiModel):
    supplier: str
    box: str
    count: int


class ShipmentSummary(ApiModel):
    simulation_id: str
    origin: str
    destination: str
    order_ids: list[str]
    boxes: list[Reservation]
    cost: CostSummary
    saving: str
    comparable_count: int
    committed_at: str | None
