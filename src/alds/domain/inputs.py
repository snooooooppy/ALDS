"""批次输入：冻结成可复现的 JSON 快照，解冻回领域对象。"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal

from alds.domain.models import BoxType, Order, OrderLine, PackingScheme, Product, Rate


@dataclass(frozen=True)
class ZoneSpec:
    zone_id: str
    price_zone_group_id: str
    name: str
    aliases: tuple[str, ...] = ()
    is_dry_ice: bool = False


@dataclass(frozen=True)
class BatchInputs:
    rates: tuple[Rate, ...]
    boxes: tuple[BoxType, ...]
    products: tuple[Product, ...]
    capacity: tuple[tuple[str, str, str, int], ...]
    volume_map: tuple[tuple[str, str, str, str], ...]
    allowed_by_zone: Mapping[str, tuple[str, ...]]
    region: Mapping[str, str]
    zones: tuple[ZoneSpec, ...]
    orders: tuple[Order, ...]
    alpha: Decimal
    origin_city: str
    packing: tuple[PackingScheme, ...] = ()
    orders_raw: tuple[dict, ...] = ()
    source_files: tuple[dict, ...] = ()


def _s(value: Decimal | None) -> str:
    return "" if value is None else format(value, "f")


def _d(value: str | None) -> Decimal | None:
    if value in (None, ""):
        return None
    return Decimal(str(value))


def freeze_inputs(inputs: BatchInputs) -> dict:
    return {
        "rates": [
            {
                "supplier_id": rate.supplier_id,
                "price_zone_group_id": rate.price_zone_group_id,
                "volume_band_id": rate.volume_band_id,
                "origin_city": rate.origin_city,
                "dest_city": rate.dest_city,
                "unit_price": _s(rate.unit_price),
                "band_label": rate.band_label,
                "min_l": _s(rate.min_l),
                "max_l": _s(rate.max_l),
                "tax_included": rate.tax_included,
                "source": rate.source,
            }
            for rate in inputs.rates
        ],
        "boxes": [
            {
                "supplier_id": box.supplier_id,
                "box_id": box.box_id,
                "box_name": box.box_name,
                "nominal_volume_l": _s(box.nominal_volume_l),
                "inner_l_mm": _s(box.inner_l_mm),
                "inner_w_mm": _s(box.inner_w_mm),
                "inner_h_mm": _s(box.inner_h_mm),
                "dim_unit": box.dim_unit,
            }
            for box in inputs.boxes
        ],
        "products": [
            {
                "sap_code": product.sap_code,
                "drug_name": product.drug_name,
                "volume_l_per_unit": _s(product.volume_l_per_unit),
                "unit": product.unit,
                "packaging_spec": product.packaging_spec,
            }
            for product in inputs.products
        ],
        "capacity": [
            [supplier_id, box_id, sap_code, max_qty]
            for supplier_id, box_id, sap_code, max_qty in inputs.capacity
        ],
        "volume_map": [
            [supplier_id, group_id, box_id, band_id]
            for supplier_id, group_id, box_id, band_id in inputs.volume_map
        ],
        "allowed_by_zone": {
            zone_id: sorted(box_ids) for zone_id, box_ids in inputs.allowed_by_zone.items()
        },
        "region": dict(inputs.region),
        "zones": [
            {
                "zone_id": zone.zone_id,
                "price_zone_group_id": zone.price_zone_group_id,
                "name": zone.name,
                "aliases": list(zone.aliases),
                "is_dry_ice": zone.is_dry_ice,
            }
            for zone in inputs.zones
        ],
        "orders": [
            {
                "order_id": order.order_id,
                "plan_id": order.plan_id,
                "center_id": order.center_id,
                "center_sap": order.center_sap,
                "lines": [
                    {
                        "line_no": line.line_no,
                        "sap_code": line.sap_code,
                        "drug_name": line.drug_name,
                        "qty": line.qty,
                        "zone_raw": line.zone_raw,
                        "dest_city": line.dest_city,
                        "project_id": line.project_id,
                        "unit": line.unit,
                        "business_date": line.business_date,
                        "remark": line.remark,
                    }
                    for line in order.lines
                ],
            }
            for order in inputs.orders
        ],
        "packing": [
            {
                "supplier_id": scheme.supplier_id,
                "zone_id": scheme.zone_id,
                "box_id": scheme.box_id,
                "scheme_id": scheme.scheme_id,
                "contents": [[sap, qty] for sap, qty in scheme.contents],
                "evidence": scheme.evidence,
            }
            for scheme in inputs.packing
        ],
        "orders_raw": [dict(row) for row in inputs.orders_raw],
        "alpha": _s(inputs.alpha),
        "origin_city": inputs.origin_city,
        "source_files": list(inputs.source_files),
    }


def thaw_inputs(snapshot: dict) -> BatchInputs:
    return BatchInputs(
        rates=tuple(
            Rate(
                supplier_id=item["supplier_id"],
                price_zone_group_id=item["price_zone_group_id"],
                volume_band_id=item["volume_band_id"],
                origin_city=item["origin_city"],
                dest_city=item["dest_city"],
                unit_price=Decimal(item["unit_price"]),
                band_label=item.get("band_label", ""),
                min_l=_d(item.get("min_l")),
                max_l=_d(item.get("max_l")),
                tax_included=item.get("tax_included", "UNKNOWN"),
                source=item.get("source", "quote"),
            )
            for item in snapshot.get("rates", [])
        ),
        boxes=tuple(
            BoxType(
                supplier_id=item["supplier_id"],
                box_id=item["box_id"],
                box_name=item.get("box_name", ""),
                nominal_volume_l=Decimal(item["nominal_volume_l"]),
                inner_l_mm=_d(item.get("inner_l_mm")),
                inner_w_mm=_d(item.get("inner_w_mm")),
                inner_h_mm=_d(item.get("inner_h_mm")),
                dim_unit=item.get("dim_unit", "mm"),
            )
            for item in snapshot.get("boxes", [])
        ),
        products=tuple(
            Product(
                sap_code=item["sap_code"],
                drug_name=item.get("drug_name", ""),
                volume_l_per_unit=Decimal(item["volume_l_per_unit"]),
                unit=item.get("unit", ""),
                packaging_spec=item.get("packaging_spec", ""),
                length_mm=_d(item.get("length_mm")),
                width_mm=_d(item.get("width_mm")),
                height_mm=_d(item.get("height_mm")),
                dim_unit=item.get("dim_unit", "mm"),
            )
            for item in snapshot.get("products", [])
        ),
        capacity=tuple(
            (item[0], item[1], item[2], int(item[3])) for item in snapshot.get("capacity", [])
        ),
        volume_map=tuple(
            (item[0], item[1], item[2], item[3]) for item in snapshot.get("volume_map", [])
        ),
        allowed_by_zone={
            zone_id: tuple(box_ids)
            for zone_id, box_ids in snapshot.get("allowed_by_zone", {}).items()
        },
        region=dict(snapshot.get("region", {})),
        zones=tuple(
            ZoneSpec(
                zone_id=item["zone_id"],
                price_zone_group_id=item["price_zone_group_id"],
                name=item["name"],
                aliases=tuple(item.get("aliases", [])),
                is_dry_ice=bool(item.get("is_dry_ice", False)),
            )
            for item in snapshot.get("zones", [])
        ),
        orders=tuple(
            Order(
                order_id=item["order_id"],
                plan_id=item.get("plan_id", ""),
                center_id=item.get("center_id", ""),
                center_sap=item.get("center_sap", ""),
                lines=tuple(
                    OrderLine(
                        order_id=item["order_id"],
                        line_no=int(line["line_no"]),
                        sap_code=line["sap_code"],
                        drug_name=line.get("drug_name", ""),
                        qty=int(line["qty"]),
                        zone_raw=line["zone_raw"],
                        dest_city=line["dest_city"],
                        project_id=line["project_id"],
                        unit=line.get("unit", ""),
                        business_date=line.get("business_date", ""),
                        remark=line.get("remark", ""),
                    )
                    for line in item.get("lines", [])
                ),
            )
            for item in snapshot.get("orders", [])
        ),
        packing=tuple(
            PackingScheme(
                supplier_id=item["supplier_id"],
                zone_id=item["zone_id"],
                box_id=item["box_id"],
                scheme_id=item["scheme_id"],
                contents=tuple((sap, int(qty)) for sap, qty in item.get("contents", [])),
                evidence=item.get("evidence", ""),
            )
            for item in snapshot.get("packing", [])
        ),
        orders_raw=tuple(dict(row) for row in snapshot.get("orders_raw", [])),
        alpha=Decimal(snapshot["alpha"]),
        origin_city=snapshot["origin_city"],
        source_files=tuple(snapshot.get("source_files", [])),
    )


def inputs_fingerprint(snapshot: dict) -> str:
    raw = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


__all__ = [
    "BatchInputs",
    "ZoneSpec",
    "freeze_inputs",
    "inputs_fingerprint",
    "thaw_inputs",
]
