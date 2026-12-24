"""主数据维护、跨表关联校验与原子提交。"""

from contextlib import suppress
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from alds.adapters.persistence.repositories import DatasetRepository, DatasetSnapshot
from alds.adapters.spreadsheets.reader import TableReadError, read_table
from alds.config.constants import MAX_DATA_ROWS, MAX_UPLOAD_BYTES
from alds.domain import duration
from alds.domain import master as m
from alds.domain.temperature import split_zone_raw, zone_key_from_raw
from alds.shared.errors import AppError

Tab = Literal["quotes", "geo", "pv"]
Row = dict[str, str]
Tables = dict[str, list[Row]]
COLUMNS = {k: m.FIELDS[k] for k in m.CORE}
COLUMNS["zones"] = {
    "zone_id": "温区编码",
    "temperature": "温区标签",
    "name": "温区名称",
    "low": "温度下限（℃）",
    "high": "温度上限（℃）",
    "note": "防混装隔离说明",
    "enabled": "是否启用",
}


def preview(tab: Tab, filename: str, content: bytes) -> list[Row]:
    if len(content) > MAX_UPLOAD_BYTES:
        raise AppError("FILE_TOO_LARGE", "文件超过 20 MB", 413)
    try:
        sheet = read_table(content, filename)
    except TableReadError as exc:
        raise AppError("INVALID_FILE", str(exc), 422) from exc
    columns = COLUMNS[tab]
    aliases = {**{v: k for k, v in columns.items()}, **m.ALIASES.get(tab, {})}
    headers = tuple(aliases.get(h, h) for h in sheet.headers)
    missing = set(columns) - set(headers)
    if tab == "geo":
        missing.discard("enabled")
    extra = set(headers) - set(columns)
    if missing or extra or len(headers) != len(set(headers)):
        raise AppError(
            "DATASET_COLUMNS_MISMATCH",
            f"{filename} 表头不符或存在重复列，请使用本页标准模板",
            422,
            [{"field": columns[k], "value": "缺失"} for k in sorted(missing)]
            + [{"field": k, "value": "多余"} for k in sorted(extra)],
        )
    return [m.normalized_row(tab, dict(zip(headers, cells, strict=True))) for cells in sheet.rows]


def check(valid: bool, message: str) -> None:
    if not valid:
        raise AppError("INVALID_MASTER", message, 422)


def key(label: str) -> str:
    value = m.zone_input(label)
    return zone_key_from_raw(value) or "label:" + value


def records(snapshots: dict[str, DatasetSnapshot], kind: str) -> list[Row]:
    return list(snapshots[kind].rows) if kind in snapshots else []


def load(repo: DatasetRepository) -> tuple[str, Tables, dict[str, Any], list[Row]]:
    revision, snapshots, _, zones, settings = repo.center_state()
    data = {k: records(snapshots, k) for k in m.CORE}
    data["zones"] = zones
    options = [
        dict(supplier=b["supplier_id"], box=b["box_id"], temperature=b["temperature"])
        for b in data["geo"]
        if b.get("enabled") != "0"
    ]
    return revision, data, settings, options


def check_rules(settings: dict[str, Any], products: list[Row], geo: list[Row]) -> None:
    rules = settings.get("rules", {})
    saps = {p["sap_code"] for p in products}
    for sap in rules.get("products", {}):
        check(sap in saps, "高级测算设置引用了不存在的物料：" + sap)
    boxes = {m.business_key("geo", b) for b in geo}
    models = {(supplier, box) for supplier, box, _ in boxes}
    for number, rule in enumerate(duration.normalize(rules.get("duration_limit"))["rules"], 1):
        for item in rule["boxes"]:
            key = (item["supplier"], item["box"])
            check(
                key in models, f"时效规则 {number} 引用了不存在的箱型，请先移除：" + " / ".join(key)
            )
    for row in rules.get("boxes", []):
        box_key = (row["supplier"], row["box"], row["temperature"])
        check(box_key in boxes, "高级测算设置中的箱型重复或不存在：" + " / ".join(box_key))
        boxes.remove(box_key)


def _zones(rows: list[Row], previous: list[Row]) -> list[Row]:
    existing = {z["zone_id"] for z in previous}
    counter = max((int(code[1:]) for code in existing), default=0)
    zones = []
    for row in rows:
        z = {k: row.get(k, "").strip() for k in COLUMNS["zones"]}
        if not z["zone_id"]:
            counter += 1
            z["zone_id"] = f"Z{counter:02d}"
        else:
            check(z["zone_id"] in existing, "温区编码由系统生成")
        # Numeric aliases must use the same label as Excel and order matching.
        with suppress(AppError):
            z["temperature"] = m.normalize_temperature(z["temperature"])
        check(
            all((z["name"], z["temperature"]))
            and z["enabled"] in ("1", "0")
            and not any(c in z["temperature"] for c in '|,"')
            and all(len(v) <= 256 for v in z.values()),
            "请核对温区字段",
        )
        if z["temperature"] != "干冰" or z["low"] or z["high"]:
            try:
                low, high = Decimal(z["low"]), Decimal(z["high"])
                check(low.is_finite() and high.is_finite() and low < high, "温度下限必须小于上限")
            except InvalidOperation as exc:
                raise AppError("INVALID_MASTER", "请填写有效温度", 422) from exc
        zones.append(z)
    check(len({z["zone_id"] for z in zones}) == len(zones), "温区编码重复")
    check(len({key(z["temperature"]) for z in zones}) == len(zones), "温区标签重复或等价")
    return zones


def save(
    repo: DatasetRepository,
    revision: str,
    data: Tables | None,
    orders: list[Row],
    sample: bool,
    settings: dict[str, Any] | None = None,
    imported_keys: dict[str, list[str]] | None = None,
    source: str | None = None,
    audit_source: str = "online",
    validate_only: bool = False,
    only: str | None = None,
) -> bool:
    current, snapshots, labels, details, previous = repo.center_state()
    if current != revision:
        raise AppError("STALE_DATA", "主数据已变化，请刷新后重新核对", 409)
    if data is None:
        if settings is None:
            raise AppError("INVALID_MASTER", "请提交主数据或测算设置", 422)
        check_rules(settings, records(snapshots, "pv"), records(snapshots, "geo"))
        if validate_only:
            return False
        return repo.save_center(revision, {}, [], sample, settings, audit_source=audit_source)
    check(set(data) == set(COLUMNS), "请提交全部四张表")
    check(all(len(rows) <= MAX_DATA_ROWS for rows in data.values()), "记录数超过限制")
    zones = _zones(data["zones"], data["zones"] if audit_source == "restore" else details)
    active = [z["temperature"] for z in zones if z["enabled"] == "1"]
    check(bool(active), "至少启用一个温区")
    removed = {key(t) for t in labels} - set(map(key, active))
    tables = {k: [m.normalized_row(k, row) for row in data[k]] for k in m.CORE}
    pending = {
        m.business_key("quotes", r) for r in records(snapshots, "quotes") if not r["duration_hours"]
    }
    if only == "quotes":
        pending.update(
            m.business_key("quotes", r) for r in tables["quotes"] if not r["duration_hours"]
        )
    for kind, rows in tables.items():
        m.validate(kind, rows, active, pending_durations=pending)
    removed_saps = {p["sap_code"] for p in records(snapshots, "pv")} - {
        p["sap_code"] for p in tables["pv"]
    }
    for order in [] if repo.journal else orders:
        check(
            not any(key(t) in removed for t in split_zone_raw(order["zone_raw"])),
            "温区正在被当次订单使用",
        )
        check(order["drug_sap"] not in removed_saps, "物料正在被当次订单使用：" + order["drug_sap"])
    removed_boxes = {m.business_key("geo", r) for r in records(snapshots, "geo")} - {
        m.business_key("geo", r) for r in tables["geo"]
    }
    affected = sum(m.business_key("geo", q) in removed_boxes for q in tables["quotes"])
    check(not affected, f"箱型仍被 {affected} 条报价引用，请先调整关联报价")
    check_rules(settings or previous, tables["pv"], tables["geo"])
    if validate_only:
        return False
    if only:
        tables = {only: tables[only]} if only in tables else {}
        if only != "zones":
            zones = []
    return repo.save_center(
        revision, tables, zones, sample, settings, imported_keys, source, audit_source
    )
