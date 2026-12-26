"""模拟、人工调整与成本汇总契约。"""

from __future__ import annotations

from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field, PlainSerializer, WithJsonSchema, model_validator

from alds.api.schemas.common import ApiModel, Identifier, Money
from alds.api.schemas.orders import DimensionInput
from alds.domain import duration
from alds.domain.packing3d.layers import DEFAULT_ROTATIONS, RotationCode


def _unit_price(value: Decimal) -> str:
    return format(value, ".3f").removesuffix("0")


UnitPrice = Annotated[
    Decimal,
    Field(decimal_places=3),
    PlainSerializer(_unit_price, return_type=str, when_used="json"),
    WithJsonSchema({"type": "string", "pattern": r"^\d+(?:\.\d{1,3})?$"}, mode="validation"),
    WithJsonSchema({"type": "string", "pattern": r"^\d+\.\d{2,3}$"}, mode="serialization"),
]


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
    rotations: list[RotationCode] = Field(default=list(DEFAULT_ROTATIONS), min_length=1)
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


class DurationBox(ApiModel):
    supplier: Identifier
    box: Identifier


class DurationRule(ApiModel):
    enabled: bool = True
    operator: Literal[
        "gt", "ge", "eq", "ne", "lt", "le", "between", "open", "left_open", "right_open"
    ]
    hours: Decimal = Field(gt=0, allow_inf_nan=False)
    upper_hours: Decimal | None = Field(
        default=None, gt=0, allow_inf_nan=False, exclude_if=lambda v: v is None
    )
    boxes: list[DurationBox] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_selection(self) -> DurationRule:
        if self.operator in duration.INTERVALS:
            if self.upper_hours is None or self.upper_hours <= self.hours:
                raise ValueError("时效区间的上限必须大于下限")
        elif self.upper_hours is not None:
            raise ValueError("仅区间条件可设置时效上限")
        if len({(b.supplier, b.box) for b in self.boxes}) != len(self.boxes):
            raise ValueError("时效限制中的供应商和箱型不能重复")
        return self


class DurationLimit(ApiModel):
    enabled: bool = False
    rules: list[DurationRule] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def upgrade_list(cls, data: object) -> object:
        return duration.normalize(data) if isinstance(data, dict) else data

    @model_validator(mode="after")
    def check_enabled(self) -> DurationLimit:
        if self.enabled and not self.rules:
            raise ValueError("启用箱型时效限制时请至少添加一条规则")
        return self


class PackingRules(ApiModel):
    duration_limit: DurationLimit = Field(default_factory=DurationLimit)
    products: dict[str, ProductRule] = Field(default_factory=dict)
    boxes: list[BoxRule] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def drop_legacy_switch(cls, data: object) -> object:
        if isinstance(data, dict) and "limit_12l" in data:
            return {k: v for k, v in data.items() if k != "limit_12l"}
        return data


class CalculationSettings(ApiModel):
    strategy: Literal["cost"] = "cost"
    mode: Literal["scalar", "preview_3d", "shadow_3d", "enforce_3d"] = "enforce_3d"
    rules: PackingRules = Field(default_factory=PackingRules)
    alpha: Decimal = Field(default=Decimal("0.80"), gt=0, le=1)


class SimulationParameters(CalculationSettings):
    suppliers: list[Identifier] = Field(min_length=1)
    default_origin_city: Identifier = "苏州"


class BoxOption(ApiModel):
    capacity: int | None = None
    box_id: Identifier
    label: str = ""


class BoxPart(ApiModel):
    box_id: str
    count: int
    unit_price: UnitPrice | None = None


class PackingFailure(ApiModel):
    """有匹配合同报价，但没有通过装箱校验的温区。"""

    code: str
    message: str
    termination: str | None = None


class SegmentResult(ApiModel):
    minimum_cost_confirmed: bool | None = None
    packing_failure: PackingFailure | None = None
    max_box_count: int = Field(ge=1)
    termination: str | None = None
    manual_changes: dict[str, str] = Field(
        default_factory=dict,
        description="人工修改的字段及该承运商首次推荐值，单价按当前箱型合同价对比",
    )
    volume_utilization: str | None = None
    peak_box_utilization: float | None = None
    box_parts: list[BoxPart] = Field(default_factory=list)
    unit_id: Identifier
    zone_id: Identifier | None = None
    zone_label: str = ""
    box_id: str | None = None
    box_count: int = Field(default=0, ge=0)
    unit_price: UnitPrice | None = None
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
    temporary_dimensions: DimensionInput | None = None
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
    minimum_cost_confirmed: bool | None = None
    cost_review_reason: str | None = None
    manual_changes: dict[str, str] = Field(
        default_factory=dict, description="本票人工修改的字段及首次推荐值"
    )
    source_order: int = Field(ge=1)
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


class ContractQuote(ApiModel):
    """按各家可执行方案核实的整票合同价。缺少可比报价时保留原因。"""

    supplier_id: Identifier
    in_pool: bool
    amount: Money | None
    reason: str


class CostMetrics(ApiModel):
    benchmark_mean: Money | None
    benchmark_saving: Money | None
    pool_alternative: Money | None
    pool_difference: Money | None


class OrderCost(CostMetrics):
    order_id: Identifier
    current: Money | None
    pool_alternative_suppliers: list[Identifier]
    quotes: list[ContractQuote]
    manual: bool


class CostSummary(CostMetrics):
    current: Money
    benchmark_count: int = Field(ge=0)
    pool_count: int = Field(ge=0)
    covered: int = Field(ge=0)
    total: int = Field(ge=0)
    no_plan: int = Field(ge=0)
    blocked: int = Field(ge=0)
    incomplete_selected: int = Field(ge=0)
    manual_released: int = Field(ge=0)
    orders: list[OrderCost]


class SimulationRequest(ApiModel):
    parameters: SimulationParameters


class SimulationResponse(ApiModel):
    plan_number: str | None = None
    batch_number: str = ""
    filename: str = ""
    default_positions: list[int] = Field(default_factory=list)
    shipment_ids: list[str] | None = None
    files: list[str] = Field(default_factory=list)
    positions: list[int] | None = None
    selection_version: int = 0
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
    reset_price: bool = False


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


class ValidationBlocker(ApiModel):
    code: str
    order_id: Identifier | None = None
    message: str


class ValidationResult(ApiModel):
    valid: bool
    expired: bool
    blockers: list[ValidationBlocker]


class PlanSelection(ApiModel):
    positions: list[int]
    version: int = Field(ge=0)


class ShipmentSelection(ApiModel):
    selection_version: int = Field(default=0, ge=0)
    draft_id: Identifier | None = None
    revisions: dict[str, int]


class Reservation(ApiModel):
    supplier: str
    box: str
    count: int


class CarrierSummary(ApiModel):
    supplier: str
    count: int
    boxes: int
    amount: Money


class ShipmentSummary(ApiModel):
    batch_number: str = ""
    filename: str = ""
    carriers: list[CarrierSummary] = Field(default_factory=list)
    files: list[str] = Field(default_factory=list)
    expired: bool = False
    report_id: str | None = None
    remaining: int = 0
    simulation_id: str
    origin: str
    destination: str
    order_ids: list[str]
    boxes: list[Reservation]
    cost: CostSummary
    committed_at: str | None
