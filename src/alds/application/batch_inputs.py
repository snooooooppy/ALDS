"""把已发布的数据集行组装成冻结的批次输入。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal

from alds.domain.errors import DomainError
from alds.domain.inputs import BatchInputs, ZoneSpec
from alds.domain.models import BoxType, Order, OrderLine, PackingScheme, Product, Rate
from alds.domain.rules import BatchParams

REQUIRED_KINDS = (
    "quotes",
    "geo",
    "pv",
    "orders",
    "region",
    "zones",
    "allowed_boxes",
    "volume_map",
)


def _decimal(value: object) -> Decimal | None:
    text = str(value or "").strip()
    return Decimal(text) if text else None


def _boxes(rows: Sequence[dict]) -> tuple[BoxType, ...]:
    return tuple(
        BoxType(
            supplier_id=str(row["supplier_id"]),
            box_id=str(row["box_id"]),
            box_name=str(row.get("box_name", "")),
            nominal_volume_l=Decimal(str(row["nominal_volume_l"])),
            inner_l_mm=_decimal(row.get("inner_l_mm")),
            inner_w_mm=_decimal(row.get("inner_w_mm")),
            inner_h_mm=_decimal(row.get("inner_h_mm")),
            dim_unit=str(row.get("dim_unit") or "mm"),
        )
        for row in rows
    )


def _orders(rows: Sequence[dict]) -> tuple[Order, ...]:
    grouped: dict[str, list[OrderLine]] = {}
    meta: dict[str, dict] = {}
    for index, row in enumerate(rows, start=1):
        order_id = str(row["order_id"])
        grouped.setdefault(order_id, []).append(
            OrderLine(
                order_id=order_id,
                line_no=index,
                sap_code=str(row["sap_code"]),
                drug_name=str(row.get("drug_name", "")),
                qty=int(row["qty"]),
                zone_raw=str(row["zone_raw"]),
                dest_city=str(row["hospital_city"]),
                project_id=str(row["plan_id"]),
                unit=str(row.get("unit", "")),
                business_date=str(row.get("arrival_time", ""))[:10],
                remark=str(row.get("special_requirement", "")),
                hospital_address=str(row.get("hospital_address", "")),
            )
        )
        meta.setdefault(
            order_id,
            {
                "plan_id": str(row.get("plan_id", "")),
                "center_id": str(row.get("center_id", "")),
                "center_sap": str(row.get("center_sap", "")),
            },
        )
    return tuple(
        Order(order_id=order_id, lines=tuple(lines), **meta[order_id])
        for order_id, lines in grouped.items()
    )


def _capacity(
    rows: Sequence[dict],
    boxes: Sequence[BoxType],
    orders: Sequence[Order],
) -> tuple[tuple[str, str, str, int], ...]:
    if not rows:
        return ()
    pairs: dict[tuple[str, str, str], int] = {}
    first = rows[0]
    if "supplier_id" in first and "sap_code" in first:
        for row in rows:
            key = (str(row["supplier_id"]), str(row["box_id"]), str(row["sap_code"]))
            value = int(row["max_qty"])
            pairs[key] = min(value, pairs.get(key, value))
        return tuple((*key, value) for key, value in sorted(pairs.items()))

    boxes_by_supplier: dict[str, set[str]] = {}
    for box in boxes:
        boxes_by_supplier.setdefault(box.supplier_id, set()).add(box.box_id)
    project_saps: dict[str, set[str]] = {}
    for order in orders:
        for line in order.lines:
            project_saps.setdefault(line.project_id, set()).add(line.sap_code)

    for row in rows:
        project_id = str(row["project_id"])
        box_id = str(row["box_id"])
        value = int(row["max_qty"])
        for sap_code in project_saps.get(project_id, ()):
            for supplier_id, offered in boxes_by_supplier.items():
                if box_id not in offered:
                    continue
                key = (supplier_id, box_id, sap_code)
                pairs[key] = min(value, pairs.get(key, value))
    return tuple((*key, value) for key, value in sorted(pairs.items()))


def build_inputs(
    rows_by_kind: Mapping[str, Sequence[dict]],
    params: BatchParams,
    source_files: Sequence[dict] = (),
) -> BatchInputs:
    missing = [kind for kind in REQUIRED_KINDS if kind not in rows_by_kind]
    if missing:
        raise DomainError("DATASET_MISSING", f"缺少数据集：{'、'.join(missing)}")

    boxes = _boxes(rows_by_kind["geo"])
    orders = _orders(rows_by_kind["orders"])
    products = tuple(
        Product(
            sap_code=str(row["sap_code"]),
            drug_name=str(row.get("drug_name", "")),
            volume_l_per_unit=Decimal(str(row["volume_l_per_unit"])),
            unit=str(row.get("unit", "")),
            packaging_spec=str(row.get("packaging_spec", "")),
            length_mm=_decimal(row.get("length_mm")),
            width_mm=_decimal(row.get("width_mm")),
            height_mm=_decimal(row.get("height_mm")),
            dim_unit=str(row.get("dim_unit") or "mm"),
        )
        for row in rows_by_kind["pv"]
    )

    zones = tuple(
        ZoneSpec(
            zone_id=str(row["zone_id"]),
            price_zone_group_id=str(row["price_zone_group_id"]),
            name=str(row["zone_name"]),
            aliases=tuple(
                part.strip()
                for part in str(row.get("raw_aliases", "")).split("|")
                if part.strip()
            ),
            is_dry_ice=bool(row.get("is_dry_ice", False)),
        )
        for row in rows_by_kind["zones"]
    )

    allowed: dict[str, list[str]] = {}
    for row in rows_by_kind["allowed_boxes"]:
        allowed.setdefault(str(row["zone_id"]), []).append(str(row["box_id"]))

    region: dict[str, str] = {}
    for row in rows_by_kind["region"]:
        region[str(row["raw_city"])] = str(row["standard_city"])

    scheme_groups: dict[tuple[str, str, str, str], dict] = {}
    for row in rows_by_kind.get("packing", []):
        key = (
            str(row["supplier_id"]),
            str(row["zone_id"]),
            str(row["box_id"]),
            str(row["scheme_id"]),
        )
        group = scheme_groups.setdefault(key, {"contents": {}, "evidence": ""})
        group["contents"][str(row["sap_code"])] = int(row["qty_per_box"])
        if not group["evidence"]:
            group["evidence"] = str(row.get("evidence", ""))
    packing = tuple(
        PackingScheme(
            supplier_id=supplier_id,
            zone_id=zone_id,
            box_id=box_id,
            scheme_id=scheme_id,
            contents=tuple(sorted(group["contents"].items())),
            evidence=group["evidence"],
        )
        for (supplier_id, zone_id, box_id, scheme_id), group in sorted(scheme_groups.items())
    )

    rates = tuple(
        Rate(
            supplier_id=str(row["supplier_id"]),
            price_zone_group_id=str(row["price_zone_group_id"]),
            volume_band_id=str(row["volume_band_id"]),
            origin_city=str(row["origin_city"]),
            dest_city=str(row["dest_city"]),
            unit_price=Decimal(str(row["unit_price"])),
            band_label=str(row.get("band_label", "")),
            min_l=_decimal(row.get("min_l")),
            max_l=_decimal(row.get("max_l")),
            tax_included=str(row.get("tax_included", "UNKNOWN")),
        )
        for row in rows_by_kind["quotes"]
    )

    if params.supplier_ids:
        requested = set(params.supplier_ids)
        available = {rate.supplier_id for rate in rates}
        unknown = requested - available
        if unknown:
            raise DomainError(
                "SUPPLIER_UNKNOWN",
                "报价中不存在这些供应商：" + "、".join(sorted(unknown)),
            )
        rates = tuple(rate for rate in rates if rate.supplier_id in requested)

    scheme_groups: dict[tuple[str, str, str, str], dict] = {}
    for row in rows_by_kind.get("packing", []):
        key = (
            str(row["supplier_id"]),
            str(row["zone_id"]),
            str(row["box_id"]),
            str(row["scheme_id"]),
        )
        group = scheme_groups.setdefault(key, {"contents": {}, "evidence": ""})
        group["contents"][str(row["sap_code"])] = int(row["qty_per_box"])
        if not group["evidence"]:
            group["evidence"] = str(row.get("evidence", ""))
    packing = tuple(
        PackingScheme(
            supplier_id=supplier_id,
            zone_id=zone_id,
            box_id=box_id,
            scheme_id=scheme_id,
            contents=tuple(sorted(group["contents"].items())),
            evidence=group["evidence"],
        )
        for (supplier_id, zone_id, box_id, scheme_id), group in sorted(scheme_groups.items())
    )

    return BatchInputs(
        rates=rates,
        boxes=boxes,
        products=products,
        capacity=_capacity(rows_by_kind.get("cap", ()), boxes, orders),
        volume_map=tuple(
            (
                str(row["supplier_id"]),
                str(row["price_zone_group_id"]),
                str(row["box_id"]),
                str(row["volume_band_id"]),
            )
            for row in rows_by_kind["volume_map"]
        ),
        allowed_by_zone={zone_id: tuple(sorted(box_ids)) for zone_id, box_ids in allowed.items()},
        region=region,
        zones=zones,
        orders=orders,
        alpha=params.alpha,
        origin_city=params.origin_city,
        packing=packing,
        orders_raw=tuple(dict(row) for row in rows_by_kind["orders"]),
        source_files=tuple(source_files),
    )


__all__ = ["REQUIRED_KINDS", "build_inputs"]
