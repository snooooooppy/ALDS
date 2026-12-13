"""计价：费率索引与逐段定价。纯函数。"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from alds.domain.errors import DomainError
from alds.domain.models import BoxPart, PricedSegment, Rate, Segment
from alds.domain.packing import Plan
from alds.domain.rules import quantize_yuan, to_cents

RateKey = tuple[str, str, str, str, str]


@dataclass(frozen=True)
class RateIndex:
    rates: Mapping[RateKey, Rate]


@dataclass(frozen=True)
class PriceOutcome:
    segment: PricedSegment | None
    code: str = ""
    message: str = ""


def build_rate_index(rates: Iterable[Rate]) -> RateIndex:
    index: dict[RateKey, Rate] = {}
    for rate in rates:
        key = (
            rate.supplier_id,
            rate.price_zone_group_id,
            rate.volume_band_id,
            rate.origin_city,
            rate.dest_city,
        )
        if key in index:
            raise DomainError(
                "DUPLICATE_RATE",
                f"同一线路报价重复：{rate.supplier_id} / {rate.price_zone_group_id} / "
                f"{rate.volume_band_id} / {rate.origin_city}→{rate.dest_city}",
            )
        index[key] = rate
    return RateIndex(rates=index)


def price_segment(
    segment: Segment,
    plan: Plan,
    supplier_id: str,
    *,
    volume_map: Mapping[tuple[str, str, str], str],
    rate_index: RateIndex,
) -> PriceOutcome:
    parts: list[BoxPart] = []
    total_cents = 0
    status = "OK"
    message = ""

    for box_id, n_boxes in plan.boxes:
        band_id = volume_map.get((supplier_id, segment.price_zone_group_id, box_id), "")
        if not band_id:
            parts.append(BoxPart(box_id=box_id, n_boxes=n_boxes))
            if status == "OK":
                status, message = "MAPPING_MISSING", "箱型缺体积档映射，无法计价"
            continue
        rate = rate_index.rates.get(
            (
                supplier_id,
                segment.price_zone_group_id,
                band_id,
                segment.origin_city,
                segment.dest_city,
            )
        )
        if rate is None:
            parts.append(BoxPart(box_id=box_id, n_boxes=n_boxes, band_id=band_id))
            if status == "OK":
                status, message = "NO_ROUTE_PRICE", "该线路缺有效报价"
            continue
        amount_cents = to_cents(quantize_yuan(rate.unit_price * n_boxes))
        parts.append(
            BoxPart(
                box_id=box_id,
                n_boxes=n_boxes,
                unit_price=rate.unit_price,
                amount_cents=amount_cents,
                band_id=band_id,
            )
        )
        total_cents += amount_cents

    if status != "OK":
        return PriceOutcome(
            segment=PricedSegment(
                segment=segment,
                parts=tuple(parts),
                amount_cents=None,
                status=status,
                allocations=plan.allocations,
            ),
            code=status,
            message=message,
        )
    return PriceOutcome(
        segment=PricedSegment(
            segment=segment,
            parts=tuple(parts),
            amount_cents=total_cents,
            status="OK",
            allocations=plan.allocations,
        ),
        code="OK",
    )


__all__ = ["PriceOutcome", "RateIndex", "build_rate_index", "price_segment"]
