"""领域模型：类型化、不可变、无 IO。

金额约定：单价与体积用 ``Decimal``；金额结果统一存整数分 ``amount_cents``。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum


class AnomalyLevel(StrEnum):
    FATAL = "fatal"
    WARN = "warn"
    INFO = "info"


class AccountRole(StrEnum):
    OPERATOR = "operator"
    ADMIN = "admin"


class RevisionKind(StrEnum):
    DRAFT = "draft"
    RELEASED = "released"


class CapacitySource(StrEnum):
    MATRIX = "matrix"
    GEOMETRY = "geometry"


@dataclass(frozen=True)
class Supplier:
    supplier_id: str
    name: str


@dataclass(frozen=True)
class Zone:
    zone_id: str
    price_zone_group_id: str
    name: str
    is_dry_ice: bool = False


@dataclass(frozen=True)
class Rate:
    supplier_id: str
    price_zone_group_id: str
    volume_band_id: str
    origin_city: str
    dest_city: str
    unit_price: Decimal
    band_label: str = ""
    min_l: Decimal | None = None
    max_l: Decimal | None = None
    tax_included: str = "UNKNOWN"
    source: str = "quote"


@dataclass(frozen=True)
class BoxType:
    supplier_id: str
    box_id: str
    box_name: str
    nominal_volume_l: Decimal
    inner_l_mm: Decimal | None
    inner_w_mm: Decimal | None
    inner_h_mm: Decimal | None
    dim_unit: str = "mm"
    effective_volume_l: Decimal | None = None


@dataclass(frozen=True)
class VolumeBand:
    volume_band_id: str
    label: str
    min_l: Decimal
    max_l: Decimal


@dataclass(frozen=True)
class Product:
    sap_code: str
    drug_name: str
    volume_l_per_unit: Decimal
    unit: str
    packaging_spec: str = ""
    length_mm: Decimal | None = None
    width_mm: Decimal | None = None
    height_mm: Decimal | None = None
    dim_unit: str = "mm"


@dataclass(frozen=True)
class PackingScheme:
    """供应商确认的装箱适配组合：一箱各 SAP 的最大件数。"""

    supplier_id: str
    zone_id: str
    box_id: str
    scheme_id: str
    contents: tuple[tuple[str, int], ...]
    evidence: str = ""


@dataclass(frozen=True)
class OrderLine:
    order_id: str
    line_no: int
    sap_code: str
    drug_name: str
    qty: int
    zone_raw: str
    dest_city: str
    project_id: str
    unit: str = ""
    business_date: str = ""
    remark: str = ""
    hospital_address: str = ""


@dataclass(frozen=True)
class Order:
    order_id: str
    lines: tuple[OrderLine, ...]
    plan_id: str = ""
    center_id: str = ""
    center_sap: str = ""


@dataclass(frozen=True)
class Segment:
    """一个发运单元：同一订单、同一温区的行。"""

    unit_id: str
    order_id: str
    zone_id: str
    zone_label: str
    lines: tuple[OrderLine, ...]
    qty_total: int
    total_volume_l: Decimal
    max_unit_volume_l: Decimal
    project_id: str
    price_zone_group_id: str = ""
    origin_city: str = ""
    dest_city: str = ""
    business_date: str = ""
    origin_source: str = "default"


@dataclass(frozen=True)
class BoxOption:
    box_id: str
    capacity_units: int
    capacity_source: CapacitySource


@dataclass(frozen=True)
class BoxPlan:
    box_id: str
    n_boxes: int
    capacity_units: int
    load_rate: Decimal
    capacity_source: CapacitySource


@dataclass(frozen=True)
class BoxPart:
    box_id: str
    n_boxes: int
    unit_price: Decimal | None = None
    amount_cents: int | None = None
    band_id: str = ""


@dataclass(frozen=True)
class BoxAllocation:
    box_id: str
    contents: tuple[tuple[str, int], ...] = ()


@dataclass(frozen=True)
class PricedSegment:
    segment: Segment
    parts: tuple[BoxPart, ...] = ()
    amount_cents: int | None = None
    status: str = "OK"
    allocations: tuple[BoxAllocation, ...] = ()

    @property
    def box_id(self) -> str:
        return ",".join(sorted({part.box_id for part in self.parts}))

    @property
    def n_boxes(self) -> int:
        return sum(part.n_boxes for part in self.parts)


@dataclass(frozen=True)
class ManualQuote:
    released: bool
    source: str
    total_cents: int
    unit_price: Decimal | None = None
    segments: tuple[dict, ...] = ()
    order_fields: dict = field(default_factory=dict)
    missing_fields: tuple[str, ...] = ()


@dataclass(frozen=True)
class Proposal:
    order_id: str
    supplier_id: str
    segments: tuple[PricedSegment, ...] = ()
    total_cents: int | None = None
    complete: bool = True
    incomplete_reasons: tuple[str, ...] = ()
    is_recommended: bool = False
    is_selected: bool = False
    manual_quote: ManualQuote | None = None
    proposal_id: str = ""
    objective: str = ""
    box_count: int = 0


@dataclass(frozen=True)
class DispatchRow:
    order_id: str
    supplier_id: str
    business_date: str
    zone_id: str
    origin_city: str
    dest_city: str
    unit_id: str
    box_id: str
    n_boxes: int
    band_id: str
    amount_cents: int
    origin_source: str = "default"


@dataclass(frozen=True)
class OrderComparison:
    order_id: str
    proposals: tuple[Proposal, ...]
    segments: tuple[Segment, ...] = ()
    recommended_supplier_id: str | None = None
    selected_supplier_id: str | None = None
    selected_complete: bool = False
    blocked: bool = False
    selected_proposal_id: str | None = None
    fewest_proposal_id: str | None = None
    cheapest_proposal_id: str | None = None
    selection_pending: bool = False
    review_required: bool = False
    review_reasons: tuple[str, ...] = ()
    has_excluded_lines: bool = False
    bookable: bool = True
    benchmark_best_cents: int | None = None
    benchmark_worst_cents: int | None = None


@dataclass(frozen=True)
class Anomaly:
    level: AnomalyLevel
    code: str
    message: str
    order_id: str = ""
    supplier_id: str = ""
    unit_id: str = ""
    field: str = ""
    current_value: str = ""
    suggestion: str = ""


@dataclass(frozen=True)
class CostSummary:
    best_cents: int | None
    current_cents: int | None
    worst_cents: int | None
    gap_cents: int | None
    covered: int
    total: int
    no_plan: int
    blocked: int = 0
    comparable: bool = True
    manual_released: int = 0
    benchmark_covered: int = 0
    pending_selection: int = 0


@dataclass(frozen=True)
class BatchResult:
    """一次计算的完整领域结果；修订快照直接序列化它。"""

    comparisons: tuple[OrderComparison, ...]
    anomalies: tuple[Anomaly, ...]
    cost_summary: CostSummary
    supplier_ids: tuple[str, ...]
    order_ids: tuple[str, ...]
    engine_version: str
    rule_version: str
    extras: dict = field(default_factory=dict)


__all__ = [
    "AccountRole",
    "Anomaly",
    "AnomalyLevel",
    "BatchResult",
    "BoxAllocation",
    "BoxOption",
    "BoxPart",
    "BoxPlan",
    "BoxType",
    "CapacitySource",
    "CostSummary",
    "DispatchRow",
    "ManualQuote",
    "Order",
    "OrderComparison",
    "OrderLine",
    "PackingScheme",
    "PricedSegment",
    "Product",
    "Proposal",
    "Rate",
    "RevisionKind",
    "Segment",
    "Supplier",
    "VolumeBand",
    "Zone",
]
