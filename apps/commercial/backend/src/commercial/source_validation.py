"""Validate submitted rows against the stored source, never the browser's copy."""

import re
from collections import defaultdict
from datetime import UTC, datetime

from .catalog import ORDER, Row, require
from .intake import carton_total, source_total

SEPARATOR = re.compile(r"[、,，;+；\n]+")
CARTONS = {"箱", "外箱", "完整外箱"}
IDENTITY = ("Site", "原单号", "客户", "完整地址")


def codes(value: str) -> set[str]:
    return {s.strip() for s in SEPARATOR.split(value) if s.strip()}


def listed(original: Row) -> set[str]:
    value = re.sub(
        r"^(?:合计|汇总)\s*[:：]?\s*|\s*[（(]?(?:合计|汇总)\s*(?:\d+\s*箱)?[）)]?$",
        "",
        original["物料编码"],
    )
    return codes(value)


def manual_list(original: Row) -> bool:
    if not original.get("提示"):
        return False
    parts = listed(original)
    return len(parts) < 2 or any(re.search(r"合计|汇总|[?？…]", k) for k in parts)


def source_info(original: Row) -> Row:
    return {
        "需物料清单": "是" if manual_list(original) else "",
        "需核定箱数": "是" if original.get("提示") and not source_total(original) else "",
        **{"原始" + k: original.get(k, "") for k in ORDER},
    }


def summary_problem(original: Row, rows: list[Row], products: set[str]) -> str:
    if len({tuple(row[k] for k in IDENTITY) for row in rows}) != 1:
        return "同一汇总行的 Site、原单号、客户及完整地址必须一致"
    actual = {row["物料编码"] for row in rows}
    if len(actual) < 2:
        return "汇总行须补录逐物料明细"
    if manual_list(original):
        expected = codes(rows[0]["人工物料清单"])
        if not expected or any(codes(r["人工物料清单"]) != expected for r in rows):
            return "请对照原件填写并确认同一份人工物料清单"
        missing = (listed(original) & products) - expected
        if missing:
            return "人工物料清单缺少已识别物料 " + "、".join(sorted(missing))
    else:
        expected = listed(original)
    if expected != actual:
        return "，".join(
            label + "、".join(sorted(items))
            for label, items in [("缺少物料 ", expected - actual), ("多出物料 ", actual - expected)]
            if items
        )
    quantity = source_total(original)
    if quantity and all(carton_total(r) for r in rows):
        total = sum(int(row["数量"]) for row in rows)
        if total != int(quantity):
            return f"原单合计 {quantity} 箱，明细合计 {total} 箱，请核对逐物料数量"
    return ""


def differences(original: Row, row: Row) -> str:
    summary = bool(original.get("提示"))
    changes = []
    for key in ORDER:
        if summary and key in ("物料编码", "数量", "单位"):
            continue
        before = original.get(key, "")
        if key == "单位" and before in CARTONS and row[key] in CARTONS:
            continue
        if before != row[key]:
            changes.append(f"{key} {before or '空'} → {row[key] or '空'}")
    if manual_list(original):
        changes.append("人工物料清单 " + row["人工物料清单"])
    if summary and not source_total(original):
        changes.append("原单无可靠合计，人工核定 " + row["数量"] + " 箱")
    return "，".join(changes)


def validate_sources(
    originals: dict[str, Row],
    lines: list[Row],
    checked: list[Row],
    version: int,
    products: set[str],
) -> list[str]:
    groups: dict[str, list[Row]] = defaultdict(list)
    stamp = datetime.now(UTC).isoformat(timespec="seconds")
    for i, (line, row) in enumerate(zip(lines, checked, strict=True), 1):
        ref = line.get("ref", "")
        require(not ref or ref in originals, "来源记录不存在")
        verified = line.get("核对") == "是" and line.get("核对版本") == str(version)
        row.update(
            ref=ref, 核对="是" if verified else "", 核对版本=str(version) if verified else ""
        )
        if not ref:
            row.update(文件="手工录入", 位置=f"第{i}行", 原文="", 提示="")
            continue
        original = originals[ref]
        if "OCR版本" in original:
            row.update({k: original[k] for k in ("OCR版本", "OCR证据", "OCR疑点")})
            row["OCR回执"] = line.get("OCR回执", "") if verified else ""
        groups[ref].append(row)
        row.update(
            **source_info(original),
            文件=original["文件"],
            位置=original["位置"],
            原文=original["原文"],
            提示=original.get("提示", ""),
        )
        row["人工物料清单"] = line.get("人工物料清单", "").strip() if manual_list(original) else ""
        delta = differences(original, row)
        if delta:
            reason = line.get("修订原因", "").strip()
            ack = line.get("修订确认") == "是" and verified
            row.update(修订原因=reason, 修订确认="是" if ack else "", 修订差异=delta)
            if not row["问题"]:
                if not reason or not ack:
                    row["问题"] = "请填写修订原因并确认原单差异"
                elif verified:
                    row["修订时间"] = stamp
    require(groups.keys() == originals.keys(), "必须逐行保留全部来源记录")
    for ref, rows in groups.items():
        original = originals[ref]
        if original.get("提示"):
            problem = summary_problem(original, rows, products)
        else:
            problem = "普通来源行不可重复补录" if len(rows) > 1 else ""
        if problem:
            for row in rows:
                row["问题"] = "；".join(filter(None, [row["问题"], problem]))
    return [
        f"第{i}行 " + (row["问题"] or "请按当前主数据版本重新核对原单")
        for i, row in enumerate(checked, 1)
        if row["问题"] or row["核对"] != "是"
    ]
