"""Editable physical sizes over legacy carrier-specific geometry and volume tariffs."""

from decimal import Decimal, InvalidOperation
from typing import Any, Literal
from uuid import uuid4

from alds.adapters.persistence.repositories import DatasetRepository, DatasetSnapshot
from alds.adapters.spreadsheets.reader import TableReadError, read_table
from alds.application.master_data import carrier_boxes
from alds.config.constants import MAX_DATA_ROWS, MAX_UPLOAD_BYTES
from alds.domain import master as m
from alds.domain.temperature import split_zone_raw, zone_key_from_raw
from alds.shared.errors import AppError

Tab = Literal["quotes", "geo", "pv", "zones"]
Row = dict[str, str]
Tables = dict[str, list[Row]]
DIMS = {"inner_l_mm": "长（mm）", "inner_w_mm": "宽（mm）", "inner_h_mm": "高（mm）"}
COLUMNS = {
    "quotes": {
        "supplier_id": "物流承运商",
        "origin_city": "起始城市",
        "dest_city": "目的城市",
        "temperature": "运输温区",
        "box_ref": "箱型规格",
        "unit_price": "价格（元）",
    },
    "geo": {**DIMS, "temperature": "适用温区"},
    "pv": {
        "sap_code": "物料编码",
        "name": "药品/物料名称",
        "temperature": "默认存储温区",
        "length_mm": "长（mm）",
        "width_mm": "宽（mm）",
        "height_mm": "高（mm）",
    },
    "zones": {
        "temperature": "温区标签",
        "name": "温区名称",
        "low": "温度下限（℃）",
        "high": "温度上限（℃）",
        "note": "防混装隔离说明",
        "enabled": "是否启用",
    },
}


def preview(tab: Tab, filename: str, content: bytes) -> list[Row]:
    if len(content) > MAX_UPLOAD_BYTES:
        raise AppError("FILE_TOO_LARGE", "文件超过 20 MB", 413)
    try:
        sheet = read_table(content, filename)
    except TableReadError as exc:
        raise AppError("INVALID_FILE", str(exc), 422) from exc
    columns = COLUMNS[tab]
    headers = sheet.headers
    if tab == "pv":
        headers = tuple(columns.get(m.PV_ALIASES.get(h, h), h) for h in headers)
        if len(set(headers)) != len(headers):
            raise AppError("INVALID_HEADERS", "物料表中存在重复列", 422)
    if not set(columns.values()).intersection(headers):
        raise AppError("INVALID_HEADERS", "无法识别表头，请下载本页标准模板", 422)
    result = []
    for cells in sheet.rows:
        row = dict(zip(headers, cells, strict=False))
        values = {k: row.get(label, "").strip() for k, label in columns.items()}
        if tab == "zones":
            values["enabled"] = {"启用": "1", "停用": "0", "是": "1", "否": "0"}.get(
                values["enabled"], values["enabled"]
            )
        result.append(values)
    return result


def check(valid: bool, message: str) -> None:
    if not valid:
        raise AppError("INVALID_MASTER", message, 422)


def key(label: str) -> str:
    return zone_key_from_raw(m.zone_input(label)) or "label:" + label


def default_zone(label: str) -> Row:
    low, _, high = key(label).partition("~")
    return dict(
        temperature=label,
        name={"2-8℃": "冷藏", "15-25℃": "控温", "-25至-15℃": "深冷"}.get(label, label),
        low=low if high else "",
        high=high,
        note="不同温区分箱运输",
        enabled="1",
    )


def records(snapshots: dict[str, DatasetSnapshot], kind: str) -> list[Row]:
    return list(snapshots[kind].rows) if kind in snapshots else []


def sizes(snapshots: dict[str, DatasetSnapshot]) -> Tables:
    groups: Tables = {}
    ids: dict[tuple[object, ...], str] = {}
    for index, r in enumerate(records(snapshots, "geo")):
        ref = ids.setdefault((*m.dims(r), r["temperature"]), r.get("box_ref") or f"old-{index}")
        groups.setdefault(ref, []).append(r)
    return groups


def matches(q: Row, groups: Tables) -> list[str]:
    if q.get("box_ref"):
        return [q["box_ref"]]
    low, high = m.bounds(q["volume_range"])
    return [
        ref
        for ref, boxes in groups.items()
        if any(
            b["temperature"] == q["temperature"]
            and b["supplier_id"] == q["supplier_id"]
            and low <= Decimal(b["billing_volume_l"]) <= high
            for b in boxes
        )
    ]


def load(repo: DatasetRepository) -> tuple[str, Tables, dict[str, Any], list[Row]]:
    revision, snapshots, labels, details, settings = repo.center_state()
    known = {r["temperature"]: r for r in details}
    zones = [dict(known.get(t, default_zone(t)), enabled="1") for t in labels]
    zones.extend(r for r in details if r["enabled"] == "0" and r["temperature"] not in labels)
    groups = sizes(snapshots)
    data = {
        "zones": zones,
        "geo": [
            dict({k: rows[0][k] for k in COLUMNS["geo"]}, box_ref=ref)
            for ref, rows in groups.items()
        ],
        "quotes": [
            dict(q, links=",".join(matches(q, groups))) for q in records(snapshots, "quotes")
        ],
        "pv": records(snapshots, "pv"),
    }
    options = carrier_boxes(records(snapshots, "geo"), data["quotes"])
    return (
        revision,
        data,
        settings,
        [
            dict(supplier=b["supplier_id"], box=b["box_id"], temperature=b["temperature"])
            for b in options
        ],
    )


def check_rules(
    settings: dict[str, Any], products: list[Row], geo: list[Row], quotes: list[Row]
) -> None:
    rules = settings.get("rules", {})
    saps = {p["sap_code"] for p in products}
    for sap in rules.get("products", {}):
        check(sap in saps, "高级测算设置引用了不存在的物料：" + sap)
    boxes = {(b["supplier_id"], b["box_id"], b["temperature"]) for b in carrier_boxes(geo, quotes)}
    for row in rules.get("boxes", []):
        key = (row["supplier"], row["box"], row["temperature"])
        check(key in boxes, "高级测算设置中的箱型重复或不存在：" + " / ".join(key))
        boxes.remove(key)


def save(
    repo: DatasetRepository,
    revision: str,
    data: Tables | None,
    orders: list[Row],
    sample: bool,
    settings: dict[str, Any] | None = None,
) -> None:
    current, snapshots, labels, _, previous = repo.center_state()
    if current != revision:
        raise AppError("STALE_DATA", "主数据已变化，请刷新后重新核对", 409)
    if data is None:
        if settings is None:
            raise AppError("INVALID_MASTER", "请提交主数据或测算设置", 422)
        check_rules(
            settings,
            records(snapshots, "pv"),
            records(snapshots, "geo"),
            records(snapshots, "quotes"),
        )
        repo.save_center(revision, {}, [], sample, settings)
        return
    check(set(data) == set(COLUMNS), "请提交全部四张表")
    for tab, rows in data.items():
        check(len(rows) <= MAX_DATA_ROWS, "记录数超过限制")
        for row in rows:
            for field in COLUMNS[tab]:
                row[field] = row.get(field, "").strip()
    zones = [{k: r[k] for k in COLUMNS["zones"]} for r in data["zones"]]
    for z in zones:
        check(
            all(z.values())
            and z["enabled"] in ("1", "0")
            and not any(c in z["temperature"] for c in '|,"'),
            "请核对温区字段",
        )
        try:
            low, high = Decimal(z["low"]), Decimal(z["high"])
            check(low.is_finite() and high.is_finite() and low < high, "温度下限必须小于上限")
        except InvalidOperation as exc:
            raise AppError("INVALID_MASTER", "请填写有效温度", 422) from exc
    check(len({key(z["temperature"]) for z in zones}) == len(zones), "温区标签重复或等价")
    active = [z["temperature"] for z in zones if z["enabled"] == "1"]
    check(bool(active), "至少启用一个温区")
    removed = {key(t) for t in labels} - set(map(key, active))
    for order in orders:
        check(
            not any(key(t) in removed for t in split_zone_raw(order["zone_raw"])),
            "温区正在被当次订单使用",
        )
    products = [{k: r[k] for k in COLUMNS["pv"]} for r in data["pv"]]
    old_products = {r["sap_code"]: r for r in records(snapshots, "pv")}
    m.validate("pv", products)
    check(len({p["sap_code"] for p in products}) == len(products), "物料编码重复")
    for p in products:
        old = old_products.get(p["sap_code"])
        for field in ("temperature", "name"):
            check(
                bool(p[field]) or (old is not None and not old.get(field)),
                "请填写物料名称和默认温区",
            )
        check(not p["temperature"] or p["temperature"] in active, "物料引用了未启用温区")
    groups = sizes(snapshots)
    refs: dict[str, str] = {}
    geo: list[Row] = []
    by_ref = {}
    unique = set()
    for r in data["geo"]:
        ref = r.get("box_ref", "")
        check(bool(ref) and ref not in refs, "箱型引用无效")
        stable = ref if ref in groups and not ref.startswith("old-") else uuid4().hex
        refs[ref] = stable
        fields = {k: r[k] for k in COLUMNS["geo"]}
        box = dict(
            fields, supplier_id="*", box_id=stable, box_ref=stable, billing_volume_l="1", shared="1"
        )
        m.validate("geo", [box], active)
        signature = (*m.dims(box), box["temperature"])
        check(signature not in unique, "同温区箱型尺寸重复")
        unique.add(signature)
        box["billing_volume_l"] = format(m.liters(box), "f")
        by_ref[stable] = box
        if ref in groups and groups[ref][0]["supplier_id"] != "*":
            geo.extend(dict(b, **fields, box_ref=stable) for b in groups[ref])
        else:
            geo.append(box)
    quotes = []
    priced: set[tuple[str, ...]] = set()
    old_bands = {r["volume_range"] for r in records(snapshots, "quotes") if not r.get("box_ref")}
    for q in data["quotes"]:
        rate = {k: q.get(k, "") for k in m.FIELDS["quotes"]}
        if q["box_ref"]:
            ref = refs.get(q["box_ref"], "")
            check(
                ref in by_ref and by_ref[ref]["temperature"] == q["temperature"],
                "报价引用的箱型不存在或温区不符",
            )
            v = by_ref[ref]["billing_volume_l"]
            rate.update(box_ref=ref, volume_range=f"{v}-{v}")
        else:
            check(rate["volume_range"] in old_bands, "请选择报价箱型")
            check(
                all(
                    ref in refs and by_ref[refs[ref]]["temperature"] == rate["temperature"]
                    for ref in matches(rate, groups)
                ),
                "请先调整引用该箱型的报价",
            )
        check(rate["supplier_id"] != "*", "请填写实际承运商名称")
        for linked in matches(q, groups):
            route = (
                rate["supplier_id"],
                rate["temperature"],
                m.city(rate["origin_city"]),
                m.city(rate["dest_city"]),
                linked,
            )
            check(route not in priced, "同一线路、温区和箱型已有报价，请修改原记录")
            priced.add(route)
        quotes.append(rate)
    m.validate("quotes", quotes, active)
    check_rules(settings or previous, products, geo, quotes)
    repo.save_center(revision, dict(quotes=quotes, geo=geo, pv=products), zones, sample, settings)
