"""Translate clinical material codes to solver compatibility tags."""

from decimal import Decimal

from alds_packing import packvium_adapter as solver
from alds_packing.geometry import Row, Size
from alds_packing.packvium_adapter import ENGINE as ENGINE


def _specs(items: list[Row]) -> list[Row]:
    return [dict(item, tag=item["sap_code"]) for item in items]


def pack_containers(
    boxes: list[Row],
    items: list[Row],
    seconds: float,
    *,
    alpha: Decimal,
    max_containers: int,
    fixed: bool = False,
    stage: int = 0,
) -> tuple[str, solver.Packed, Row]:
    return solver.pack_containers(
        boxes,
        _specs(items),
        seconds,
        alpha=alpha,
        max_containers=max_containers,
        fixed=fixed,
        stage=stage,
    )


def pack_variants(
    size: Size,
    items: list[Row],
    seconds: float,
    *,
    max_payload_g: int | None = None,
    stage: int = 0,
) -> list[list[Row]]:
    return solver.pack_variants(
        size, _specs(items), seconds, max_payload_g=max_payload_g, stage=stage
    )
