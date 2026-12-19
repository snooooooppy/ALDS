"""Typed wire contracts for packing jobs. Summaries deliberately exclude coordinates."""

from typing import Literal, NotRequired, TypedDict

Vec = tuple[float, float, float]


class PackingJobCreated(TypedDict):
    job_id: str


class PackingJobStatus(PackingJobCreated):
    revision: int
    status: Literal["RUNNING", "DONE", "ERROR"]
    message: str | None
    progress: int
    elapsed_ms: int | None


class PackingPlacement(TypedDict):
    instance_id: str
    sap_code: str
    position_mm: Vec
    oriented_size_mm: Vec
    rotation: str
    step: int
    supported_by: list[str]


class LayerSummary(TypedDict):
    z_mm: float
    count: int
    coverage: float
    regions: int


class LayoutMetrics(TypedDict, total=False):
    layers: list[LayerSummary]
    isolated_upper_count: int
    side_contact_ratio: float
    lateral_clearance_mm: float
    adjacent_step_mm: float
    layer_inset: float
    rotation_changes: int
    layer_count: int
    max_stack_layers: int
    compactness: float
    uneven_heights: int
    floor_count: int
    floor_ratio: float
    height_mm: float
    column_height_spread_mm: float
    offset_mm: float
    center_height_mm: float
    center_of_gravity_mm: Vec


class PackingMetrics(LayoutMetrics):
    packed_count: int
    packed_volume_l: float
    geometric_utilization: float
    effective_utilization: float
    packed_weight_g: NotRequired[int]


class PackingLayout(TypedDict):
    layout_source: NotRequired[str]
    placements: list[PackingPlacement]
    metrics: LayoutMetrics


class PackingBinSummary(TypedDict):
    bin_id: str
    box_type: str
    temperature: str
    unit_price: str | None
    billing_volume_l: str
    inner_size_mm: Vec
    sequence_mode: str
    checks: dict[str, str]
    metrics: PackingMetrics


class PackingBinDetail(PackingBinSummary):
    recommended_mode: NotRequired[str]
    search_depth: NotRequired[int]
    preview_rank: NotRequired[list[float]]
    layout_source: NotRequired[str]
    layout_warning: NotRequired[str]
    placements: list[PackingPlacement]
    layouts: NotRequired[dict[str, PackingLayout]]
    revision: int
    schema_version: str
    engine: str


class PackingPlanSummary(TypedDict):
    plan_id: str
    supplier: str
    selected: bool
    alternative: NotRequired[bool]
    amount: str | None
    status: str
    message: NotRequired[str]
    bins: list[PackingBinSummary]
