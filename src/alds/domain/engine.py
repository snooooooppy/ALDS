"""领域引擎入口：输入 + 规则 → 整批结果。纯函数。"""

from __future__ import annotations

from alds.domain.comparison import SupplierCatalog, compare_order, summarize_costs
from alds.domain.inputs import BatchInputs
from alds.domain.models import BatchResult, Zone
from alds.domain.normalize import ZoneRegistry
from alds.domain.pricing import build_rate_index
from alds.domain.rules import RuleConfig
from alds.domain.segmentation import build_order_segments


def run_batch(inputs: BatchInputs, config: RuleConfig) -> BatchResult:
    products = {product.sap_code: product for product in inputs.products}
    boxes_by_supplier: dict[str, list] = {}
    for box in inputs.boxes:
        boxes_by_supplier.setdefault(box.supplier_id, []).append(box)
    allowed = {
        zone_id: frozenset(box_ids) for zone_id, box_ids in inputs.allowed_by_zone.items()
    }
    registry = ZoneRegistry.build(
        [
            (
                Zone(
                    zone_id=spec.zone_id,
                    price_zone_group_id=spec.price_zone_group_id,
                    name=spec.name,
                    is_dry_ice=spec.is_dry_ice,
                ),
                spec.aliases,
            )
            for spec in inputs.zones
        ]
    )
    catalog = SupplierCatalog(
        boxes_by_supplier=boxes_by_supplier,
        allowed_by_zone=allowed,
        products=products,
        capacity_matrix={(s, b, sap): qty for s, b, sap, qty in inputs.capacity},
        volume_map={(s, g, b): band for s, g, b, band in inputs.volume_map},
        rate_index=build_rate_index(inputs.rates),
        packing_schemes=inputs.packing,
    )
    supplier_ids = tuple(sorted({rate.supplier_id for rate in inputs.rates}))

    comparisons = []
    anomalies = []
    for order in inputs.orders:
        segments = build_order_segments(
            order,
            zone_registry=registry,
            region_dict=inputs.region,
            products=products,
            origin_city=inputs.origin_city,
        )
        outcome = compare_order(
            order_id=order.order_id,
            segments=segments.segments,
            supplier_ids=supplier_ids,
            catalog=catalog,
            alpha=inputs.alpha,
            config=config,
            review_required=segments.review_required,
            review_reasons=segments.review_reasons,
            has_excluded_lines=segments.has_excluded_lines,
        )
        comparisons.append(outcome.comparison)
        anomalies.extend(segments.anomalies)
        anomalies.extend(outcome.anomalies)

    order_ids = tuple(order.order_id for order in inputs.orders)
    by_order = {comparison.order_id: comparison for comparison in comparisons}
    return BatchResult(
        comparisons=tuple(comparisons),
        anomalies=tuple(anomalies),
        cost_summary=summarize_costs(by_order, order_ids),
        supplier_ids=supplier_ids,
        order_ids=order_ids,
        engine_version=config.engine_version,
        rule_version=config.rule_version,
    )


__all__ = ["run_batch"]
