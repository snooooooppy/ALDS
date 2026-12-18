"""模拟结果与预约单 Excel 导出。

金额与状态全部来自会话已保存结果，导出端不重新模拟、不重新计价。
外部导入的文本统一做 Excel 公式注入防护。
"""

from __future__ import annotations

import io
import re
from collections import defaultdict
from collections.abc import Iterable
from decimal import Decimal
from typing import Any

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from alds.domain import costs as CC
from alds.domain import schema as SCH

_DANGEROUS = ("=", "+", "-", "@", "\t", "\r")
_EDIT_FILL = PatternFill("solid", fgColor="FFFFE3A1")
_NUMERIC = re.compile(r"^-?\d+(?:\.\d+)?$")
_INVALID_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
_MASTERS = {
    "pv": "物料尺寸",
    "quotes": "供应商报价",
    "zones": "运输温区",
    "geo": "箱型规格",
    None: "订单信息",
}
_FIELDS_TO_CHECK = {
    "pv": "物料编码、长、宽、高",
    "quotes": "起止城市、温区及承运商报价",
    "zones": "适用运输温区",
    "geo": "温区与可用箱型",
    None: "包装单位",
}
_ISSUE_WIDTHS = {
    "待维护清单": (13, 34, 24, 18, 60, 26, 15),
    "异常内容": (34, 18, 22, 18, 13, 18, 24, 60, 28, 28, 24, 13, 24, 18, 15),
}


def safe_cell[T](value: T) -> T | str:
    """在导出时标出 XML 不支持的字符，并避免 Excel 将外部文本当作公式。"""
    if not isinstance(value, str):
        return value
    text = _INVALID_XML.sub("\ufffd", value)
    if text[:1] in _DANGEROUS and not _NUMERIC.match(text):
        return "'" + text
    return text


def _build_bytes(
    sheets: list[tuple[str, list[list[Any]], tuple[int, ...]]],
    *,
    comparison_notes: dict[tuple[int, int], str] | None = None,
) -> bytes:
    workbook = Workbook()
    default = workbook.active
    if default is not None:
        workbook.remove(default)
    for title, rows, text_columns in sheets:
        worksheet = workbook.create_sheet(title=title[:31])
        for row in rows:
            worksheet.append([safe_cell(value) for value in row])
        worksheet.freeze_panes = "A2"
        # Sorting comparison data must never move the bottom total into the ticket list.
        last = len(rows) - int(title in ("成本最优", "成本最差"))
        worksheet.auto_filter.ref = f"A1:{get_column_letter(worksheet.max_column)}{last}"
        if title == "比价情况":
            for (row_no, col_no), history in (comparison_notes or {}).items():
                cell = worksheet.cell(row_no, col_no)
                cell.fill = _EDIT_FILL
                cell.comment = Comment(_INVALID_XML.sub("\ufffd", history), "ALDS")
            worksheet.column_dimensions["G"].width = 46
            worksheet.column_dimensions["L"].width = 32
        if title in _ISSUE_WIDTHS:
            for i, width in enumerate(_ISSUE_WIDTHS[title], 1):
                worksheet.column_dimensions[get_column_letter(i)].width = width
            for cell in worksheet[1]:
                cell.font = Font(bold=True)
        for column in text_columns:
            for cells in worksheet.iter_rows(min_col=column, max_col=column):
                for cell in cells:
                    cell.number_format = "@"
    stream = io.BytesIO()
    workbook.save(stream)
    return stream.getvalue()


def build_review_workbook(issues: list[dict[str, Any]]) -> bytes:
    """Use the order review grid's one-based row numbers, including unsaved edits."""
    rows: list[list[Any]] = [
        ["订单行号", "订单号", "药物SAP编码", "待维护项目", "异常说明", "处理说明", "发运状态"]
    ]
    for issue in issues:
        rows.append(
            [
                issue["row"],
                issue["order_id"],
                issue["sap_code"],
                _MASTERS[issue["master"]],
                issue["message"],
                "补齐后重新核对",
                "未发运",
            ]
        )
    return _build_bytes([("待维护清单", rows, (2, 3))])


def _eligible(proposals: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        proposal
        for proposal in proposals
        if proposal.get("complete")
        and proposal.get("under_constraint", True)
        and proposal.get("total_amount") not in (None, "")
    ]


def _box_text(proposal: dict[str, Any]) -> str:
    return "；".join(
        f"{line['unit_id']}:"
        + ",".join(f"{box['box_id']}×{box['n']}" for box in line.get("boxes") or [])
        for line in proposal.get("lines") or []
    )


def _price_text(proposal: dict[str, Any]) -> str:
    return "；".join(
        f"{line['zone_id']} {part['box_id']}×{part['unit_price']}"
        for line in proposal.get("lines") or []
        for part in line.get("parts") or []
        if part.get("unit_price") is not None
    )


def _comparison_notes(order: dict[str, Any], supplier: str) -> dict[int, str]:
    """Cell notes are internal only. Never send other carriers' prices to a supplier."""
    if supplier != order.get("selected_supplier_id"):
        return {}
    notes: dict[int, list[str]] = defaultdict(list)
    if previous := order.get("manual_changes", {}).get("supplier_id"):
        notes[2].append(f"原推荐供应商 {previous}")
    labels = {
        "zone_id": "原推荐温区",
        "box_id": "原推荐箱型",
        "box_count": "原推荐箱数",
        "unit_price": "合同单价",
    }
    for proposal in order["proposals"]:
        if proposal["supplier_id"] == supplier:
            for segment in proposal["segments"]:
                for field, previous in segment.get("manual_changes", {}).items():
                    notes[12 if field == "unit_price" else 7].append(
                        f"{segment['zone_label']} {labels[field]} {previous}"
                    )
    return {col: "\n".join(lines) for col, lines in notes.items()}


def _reasons_text(proposal: dict[str, Any]) -> str:
    if not proposal.get("under_constraint", True) and proposal.get("constraint_reason_cn"):
        return str(proposal["constraint_reason_cn"])
    display = str(proposal.get("incomplete_reasons_cn") or "")
    if display:
        return display
    return "；".join(
        SCH.scrub_internal_codes(str(item).rsplit(":", 1)[-1])
        for item in proposal.get("incomplete_reasons") or []
    )


def build_result_workbook(
    result: dict[str, Any],
    order_ids: list[str],
    cost_summary: dict[str, Any],
    supplier_names: dict[str, str],
    capacity_notes: list[str],
    *,
    selected_orders: Iterable[dict[str, Any]] = (),
) -> bytes:
    comparisons = result.get("comparisons") or []
    capacity_label = "；".join(capacity_notes) if capacity_notes else ""
    common = [
        "订单号",
        "供应商",
        "方案状态/异常类型",
        "整票金额（元）",
        "是否推荐",
        "是否人工选择",
        "推荐箱型信息",
        "异常说明",
        "需要更改的内容",
        "处理说明",
        "容量来源",
    ]

    abnormal: list[list[Any]] = []
    compare: list[list[Any]] = []
    best: list[list[Any]] = []
    worst: list[list[Any]] = []
    shipped = set(order_ids)
    selected = {o["order_id"]: o for o in selected_orders}
    notes: dict[tuple[int, int], str] = {}
    review: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for issue in result.get("review_issues", []):
        review[issue["order_id"]].append(issue)

    for comparison in comparisons:
        proposals = comparison.get("proposals") or []
        for proposal in proposals:
            supplier = str(proposal.get("supplier_id") or "")
            manual = CC.manual_ok(proposal)
            chosen = comparison.get("selected_supplier") == supplier
            previous = _comparison_notes(selected.get(comparison["order_id"], {}), supplier)
            for col, text in previous.items():
                notes[len(compare) + 2, col] = text
            status = "完整" if _eligible([proposal]) else "异常"
            note = ""
            if manual and chosen:
                note = "；".join(
                    f"已人工补价，原第 {i['row']} 行 SAP {i['sap_code']}：{i['message']}"
                    for i in review.get(comparison["order_id"], [])
                )
            compare.append(
                [
                    comparison.get("order_id", ""),
                    supplier_names.get(supplier, supplier),
                    "人工指定·已计入" if manual and chosen else "人工指定" if manual else status,
                    proposal.get("total_amount") or "",
                    "是" if proposal.get("is_recommended") else "",
                    "是" if previous else "",
                    _box_text(proposal),
                    _reasons_text(proposal),
                    "",
                    note,
                    capacity_label,
                    _price_text(proposal),
                ]
            )
        if not _eligible(proposals) and not any(
            CC.manual_ok(p) and p["supplier_id"] == comparison.get("selected_supplier")
            for p in proposals
        ):
            abnormal.append(
                [
                    comparison.get("order_id", ""),
                    "",
                    "无完整方案",
                    "",
                    "",
                    "",
                    "",
                    "该订单没有完整方案，需补齐报价或箱型映射后重新模拟",
                    "字段：供应商报价 / 箱型规格；当前值：方案不完整；建议：补齐缺失数据后重新模拟",
                    "",
                    capacity_label,
                ]
            )

    # Tickets eligible for manual pricing have review issues but may never enter pending_orders.
    for oid, issues in review.items():
        if oid in shipped:
            continue
        for issue in issues:
            abnormal.append(
                [
                    oid,
                    "",
                    "待维护（未计入）",
                    "",
                    "",
                    "",
                    "",
                    f"第 {issue['row']} 行 {issue['message']}",
                    _FIELDS_TO_CHECK[issue["master"]],
                    "补齐后整票重新测算",
                    "",
                    issue["row"],
                    issue["sap_code"],
                    _MASTERS[issue["master"]],
                    "未发运",
                ]
            )
    for item in result.get("temporary_dimensions", []):
        dimensions = " × ".join(str(item[k]) for k in ("length_mm", "width_mm", "height_mm"))
        abnormal.append(
            [
                item["order_id"],
                "",
                "已临时补录",
                "",
                "",
                "",
                "",
                f"第 {item['row']} 行原缺少产品尺寸，按 {dimensions} mm / {item['unit']} 测算",
                "仍需维护产品尺寸",
                "仅本次测算使用，未写入产品主数据",
                "",
                item["row"],
                item["sap_code"],
                "物料尺寸",
                "已发运" if item["order_id"] in shipped else "未发运",
            ]
        )
    for item in result.get("excluded") or []:
        abnormal.append(
            [
                item.get("order_id", ""),
                "",
                "红级阻断",
                "",
                "",
                "",
                "",
                SCH.scrub_internal_codes(str(item.get("detail") or item.get("reason") or "")),
                "字段：订单原始数据；当前值："
                + str(item.get("raw", ""))
                + "；建议：核对后重新模拟",
                "",
                capacity_label,
            ]
        )
    for item in result.get("rejects") or []:
        if item.get("severity") == "FATAL":
            abnormal.append(
                [
                    item.get("unit_id", ""),
                    item.get("supplier_id", ""),
                    "红级阻断",
                    "",
                    "",
                    "",
                    SCH.scrub_internal_codes(str(item.get("box_id", ""))),
                    SCH.scrub_internal_codes(str(item.get("reason_code", ""))),
                    "字段：箱型规格 / 体积；当前值：体积结论未验证；建议：核对箱内尺寸与 α",
                    "",
                    capacity_label,
                ]
            )

    universe = result.get("_universe") or {"comparisons": comparisons}
    # Use the same per-ticket benchmark as the API. A tie is one ticket, not
    # multiple billable amounts. Keep all tied carrier codes for reconciliation.
    benchmark = {o["order_id"]: o for o in cost_summary["orders"]}
    for comparison in universe.get("comparisons") or []:
        oid = comparison["order_id"]
        order = benchmark.get(oid)
        if not order:
            continue
        eligible = _eligible(comparison.get("proposals") or [])
        for key, target, label in (("best", best, "成本最优"), ("worst", worst, "成本最高")):
            value = order[key]
            if value is None:
                continue
            suppliers = [
                str(p["supplier_id"])
                for p in eligible
                if Decimal(str(p["total_amount"])) == Decimal(value)
            ]
            target.append([oid, "、".join(suppliers), value, label])

    comparable = bool(cost_summary.get("comparable"))
    best.append(
        ["合计", "", cost_summary.get("best") if comparable else "无可比方案", "最优选择成本合计"]
    )
    worst.append(
        ["合计", "", cost_summary.get("worst") if comparable else "无可比方案", "最差选择成本合计"]
    )

    summary_rows = CC.summary_rows(cost_summary)
    paired = sum(o["current"] is not None and o["best"] is not None for o in benchmark.values())
    if cost_summary["covered"]:
        summary_rows[2][1] = cost_summary["current"]
    if not paired:
        summary_rows[4][1:] = ["不可比", "没有同时具备当前金额和有效报价的订单"]
    else:
        summary_rows[4][1:] = [
            cost_summary["gap"],
            f"按同一组 {paired} 票计算，最低价取全部供应商的有效报价",
        ]
    if "saving" in cost_summary:
        summary_rows.append(
            [
                "较最高价方案节省差额",
                cost_summary["saving"] if paired else "不可比",
                f"可比价 {paired} 票",
            ]
        )
    return _build_bytes(
        [
            (
                "异常内容",
                [common + ["订单行号", "药物SAP编码", "待维护项目", "发运状态"]] + abnormal,
                (1, 2, 13),
            ),
            ("比价情况", [common + ["单箱金额（元/箱）"]] + compare, (1, 2)),
            ("成本最优", [["订单号", "供应商编码", "整票金额（元）", "结论"]] + best, (1, 2)),
            ("成本最差", [["订单号", "供应商编码", "整票金额（元）", "结论"]] + worst, (1, 2)),
            ("成本汇总", summary_rows, (1, 2)),
        ],
        comparison_notes=notes,
    )


_APPOINTMENT_HEADERS = (
    "选择",
    "供应商",
    "申请人",
    "方案编号",
    "中心编号",
    "SAP编码",
    "药品名称",
    "温区",
    "数量",
    "状态",
    "推荐箱型",
    "箱数",
    "单箱金额",
    "整票金额",
)


def build_appointment_workbook(orders: Iterable[dict[str, Any]]) -> bytes:
    """与结果页共用已保存的药品行、温区分段及最终选定报价。"""
    workbook = Workbook()
    sheet = workbook.worksheets[0]
    sheet.title = "Sheet1"
    sheet.append(_APPOINTMENT_HEADERS)
    for col, width in enumerate((7, 20, 14, 19, 14, 22, 37, 17, 9, 20, 20, 9, 14, 15), 1):
        sheet.column_dimensions[get_column_letter(col)].width = width

    def merge(start: int, end: int, cols: tuple[int, ...]) -> None:
        if end > start:
            for col in cols:
                sheet.merge_cells(start_row=start, end_row=end, start_column=col, end_column=col)

    cursor = 2
    for order in orders:
        sid = order["selected_supplier_id"]
        selected = next(p for p in order["proposals"] if p["supplier_id"] == sid)
        if selected["total_amount"] is None:
            continue
        by_unit: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in order["rows"]:
            by_unit[row["unit_id"]].append(row)
        first = cursor
        for segment in selected["segments"]:
            if segment["amount"] is None:
                continue
            changed = segment.get("manual_changes", {})
            drugs = by_unit[segment["unit_id"]]
            parts = segment["box_parts"] or [
                {
                    "box_id": segment["box_id"],
                    "count": segment["box_count"],
                    "unit_price": segment["unit_price"],
                }
            ]
            start = cursor
            for drug in drugs:
                for col, value in enumerate(
                    (
                        drug["sap_code"],
                        drug["drug_name"],
                        drug["zone_label"].replace("~", "-")
                        if not drug["zone_label"].startswith("-")
                        else drug["zone_label"],
                        int(drug["qty"]),
                    ),
                    6,
                ):
                    sheet.cell(cursor, col, safe_cell(value))
                if "zone_id" in changed:
                    sheet.cell(cursor, 8).fill = _EDIT_FILL
                cursor += 1
            # 混合箱型逐行列出，不能重复药品数量或将不同单价平均。
            cursor = max(cursor, start + len(parts))
            for idx, part in enumerate(parts, start):
                sheet.cell(idx, 11, safe_cell(part["box_id"]))
                sheet.cell(idx, 12, part["count"])
                if part["unit_price"] is not None:
                    sheet.cell(idx, 13, Decimal(part["unit_price"]))
                for col, key in enumerate(("box_id", "box_count", "unit_price"), 11):
                    if key in changed:
                        sheet.cell(idx, col).fill = _EDIT_FILL
            if len(parts) == 1:
                merge(start, cursor - 1, (11, 12, 13))
        if cursor == first:
            continue
        for col, value in enumerate(
            (
                "⚪",
                selected["supplier_name"] or sid,
                order["applicant"],
                order["plan_no"],
                order["center_id"],
            ),
            1,
        ):
            sheet.cell(first, col, safe_cell(value))
        sheet.cell(first, 10, safe_cell(order["status"]["text"]))
        if "supplier_id" in order.get("manual_changes", {}):
            sheet.cell(first, 2).fill = _EDIT_FILL
        sheet.cell(first, 14, Decimal(selected["total_amount"]))
        merge(first, cursor - 1, (1, 2, 3, 4, 5, 10, 14))

    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    thin = Side(style="thin")
    grid = Border(left=thin, right=thin, top=thin, bottom=thin)
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    regular = Font(name="等线", size=11)
    symbol = Font(name="Segoe UI Symbol", size=11)
    for row_index, row in enumerate(sheet.iter_rows(), 1):
        for cell in row:
            cell.border = grid
            cell.font = symbol if cell.column == 1 and row_index > 1 else regular
            if row_index > 1:
                if cell.column not in (7, 8, 9):
                    cell.alignment = center
                if cell.column in (4, 5, 6):
                    cell.number_format = "@"
                elif cell.column == 13:
                    cell.number_format = "0.00#"
                elif cell.column == 14:
                    cell.number_format = "0.00"
    stream = io.BytesIO()
    workbook.save(stream)
    return stream.getvalue()
