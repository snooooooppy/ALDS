"""订单分段：把订单行聚成发运单元，产出红级/警告。纯函数。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from decimal import ROUND_HALF_UP, Decimal

from alds.domain.errors import DomainError
from alds.domain.models import Anomaly, AnomalyLevel, Order, OrderLine, Product, Segment
from alds.domain.normalize import ZoneRegistry, normalize_city, split_zone_raw

Q4 = Decimal("0.0001")


@dataclass(frozen=True)
class OrderSegments:
    order_id: str
    segments: tuple[Segment, ...] = ()
    anomalies: tuple[Anomaly, ...] = ()
    blocked: bool = False
    review_required: bool = False
    review_reasons: tuple[str, ...] = ()
    has_excluded_lines: bool = False


@dataclass
class _Bucket:
    zone_id: str
    zone_label: str
    group_id: str
    is_dry_ice: bool
    lines: list[tuple[OrderLine, Product]] = field(default_factory=list)
    projects: set[str] = field(default_factory=set)
    dest_city: str = ""
    dest_mismatch: bool = False


def _fatal(
    code: str,
    message: str,
    line: OrderLine | None = None,
    *,
    order_id: str = "",
    field_name: str = "",
    current: str = "",
    suggestion: str = "",
) -> Anomaly:
    return Anomaly(
        level=AnomalyLevel.FATAL,
        code=code,
        message=message,
        order_id=line.order_id if line else order_id,
        field=field_name,
        current_value=current,
        suggestion=suggestion,
    )


def build_order_segments(
    order: Order,
    *,
    zone_registry: ZoneRegistry,
    region_dict: Mapping[str, str],
    products: Mapping[str, Product],
    origin_city: str,
) -> OrderSegments:
    if not order.lines:
        return OrderSegments(order_id=order.order_id)

    try:
        origin = normalize_city(origin_city, region_dict)
    except DomainError as exc:
        return OrderSegments(
            order_id=order.order_id,
            blocked=True,
            anomalies=(
                _fatal(
                    exc.code,
                    exc.message,
                    order_id=order.order_id,
                    field_name="批次起点城市",
                    current=origin_city,
                ),
            ),
        )

    anomalies: list[Anomaly] = []
    buckets: dict[str, _Bucket] = {}
    dest_failed = False
    dest_values: set[str] = set()
    address_values: set[str] = set()
    date_values: set[str] = set()
    address_missing = 0
    date_missing = 0

    for line in order.lines:
        try:
            dest = normalize_city(line.dest_city, region_dict)
        except DomainError as exc:
            anomalies.append(
                _fatal(
                    exc.code,
                    exc.message,
                    line,
                    field_name="医院所在城市",
                    current=line.dest_city,
                    suggestion="核对区域字典或订单城市写法",
                )
            )
            dest_failed = True
            continue

        dest_values.add(dest)
        address = str(line.hospital_address or "").strip()
        if address:
            address_values.add(address)
        else:
            address_missing += 1
        date = str(line.business_date or "").strip()
        if date:
            date_values.add(date)
        else:
            date_missing += 1

        tokens = split_zone_raw(line.zone_raw)
        if not tokens:
            anomalies.append(
                _fatal("ZONE_EMPTY", "运输温区为空，红级阻断该行", line, field_name="运输温区")
            )
            continue
        if len(tokens) > 1:
            anomalies.append(
                _fatal(
                    "MULTI_ZONE_IN_LINE",
                    "同一行填写了多种温区，法规禁止混装",
                    line,
                    field_name="运输温区",
                    current=line.zone_raw,
                    suggestion="拆成多行，每行一个温区",
                )
            )
            continue
        zone = zone_registry.resolve(tokens[0])
        if zone is None:
            anomalies.append(
                _fatal(
                    "ZONE_PARSE_ERROR",
                    "运输温区写法无法识别，红级阻断该行",
                    line,
                    field_name="运输温区",
                    current=line.zone_raw,
                    suggestion="按 2-8℃ / 15-25℃ 等写法填写",
                )
            )
            continue

        if line.qty <= 0:
            anomalies.append(
                _fatal("QTY_NON_NUMERIC", "数量必须为正整数，红级阻断该行", line, field_name="数量")
            )
            continue

        product = products.get(line.sap_code)
        if product is None or product.volume_l_per_unit <= 0:
            anomalies.append(
                _fatal(
                    "SAP_UNMATCHED",
                    "产品体积主数据缺该药品 SAP 的单件体积",
                    line,
                    field_name="药物SAP编码",
                    current=line.sap_code,
                    suggestion="补充产品体积主数据后重新模拟",
                )
            )
            continue

        unit = str(line.unit or "").strip()
        if unit and unit != product.unit:
            anomalies.append(
                _fatal(
                    "UNIT_MISMATCH",
                    "订单单位与产品主数据单位不一致，需核对",
                    line,
                    field_name="最小包装单位",
                    current=f"{unit}≠{product.unit}",
                    suggestion="留空或改为主数据单位",
                )
            )
            continue
        effective_line = replace(line, unit=product.unit)

        project_id = line.project_id.strip()
        if not project_id:
            anomalies.append(
                _fatal(
                    "CAPACITY_KEY_MISSING",
                    "缺方案编号（容量矩阵键），红级阻断该行",
                    line,
                    field_name="方案编号",
                )
            )
            continue

        bucket = buckets.get(zone.zone_id)
        if bucket is None:
            bucket = _Bucket(
                zone_id=zone.zone_id,
                zone_label=zone.name,
                group_id=zone.price_zone_group_id,
                is_dry_ice=zone.is_dry_ice,
                dest_city=dest,
            )
            buckets[zone.zone_id] = bucket
        bucket.lines.append((effective_line, product))
        bucket.projects.add(project_id)

    accepted = sum(len(bucket.lines) for bucket in buckets.values())
    has_excluded_lines = dest_failed or accepted < len(order.lines)

    if dest_failed and not buckets:
        return OrderSegments(
            order_id=order.order_id,
            blocked=True,
            anomalies=tuple(anomalies),
            has_excluded_lines=True,
        )

    multi_zone = len(buckets) > 1
    segments: list[Segment] = []
    for zone_id, bucket in sorted(buckets.items()):
        if len(bucket.projects) > 1:
            anomalies.append(
                _fatal(
                    "CAPACITY_KEY_AMBIGUOUS",
                    "同一发运单元出现多个方案编号，容量键歧义，红级阻断",
                    order_id=order.order_id,
                    current="、".join(sorted(bucket.projects)),
                )
            )
            has_excluded_lines = True
            continue
        bucket.lines.sort(key=lambda item: (item[0].line_no, item[0].sap_code))
        lines = tuple(line for line, _ in bucket.lines)
        total_volume = sum(
            (product.volume_l_per_unit * line.qty for line, product in bucket.lines),
            Decimal("0"),
        ).quantize(Q4, rounding=ROUND_HALF_UP)
        max_unit_volume = max(product.volume_l_per_unit for _, product in bucket.lines)
        segments.append(
            Segment(
                unit_id=f"{order.order_id}#{zone_id}" if multi_zone else order.order_id,
                order_id=order.order_id,
                zone_id=zone_id,
                zone_label=bucket.zone_label,
                lines=lines,
                qty_total=sum(line.qty for line in lines),
                total_volume_l=total_volume,
                max_unit_volume_l=max_unit_volume,
                project_id=next(iter(bucket.projects)),
                price_zone_group_id=bucket.group_id,
                origin_city=origin,
                dest_city=bucket.dest_city,
                business_date=lines[0].business_date,
                origin_source="default",
            )
        )

    review_reasons: list[str] = []
    if len(dest_values) > 1:
        review_reasons.append(
            "同一订单出现多个目的城市：" + " / ".join(sorted(dest_values))
        )
    if len(address_values) > 1:
        review_reasons.append("同一订单出现多个收货地址")
    elif address_values and address_missing:
        review_reasons.append("部分行缺少收货地址，无法确认一致")
    if len(date_values) > 1:
        review_reasons.append(
            "同一订单出现多个到货日期：" + " / ".join(sorted(date_values))
        )
    elif date_values and date_missing:
        review_reasons.append("部分行缺到货日期，无法确认一致")

    return OrderSegments(
        order_id=order.order_id,
        segments=tuple(segments),
        anomalies=tuple(anomalies),
        blocked=not segments,
        review_required=bool(review_reasons),
        review_reasons=tuple(review_reasons),
        has_excluded_lines=has_excluded_lines,
    )


__all__ = ["OrderSegments", "build_order_segments"]
