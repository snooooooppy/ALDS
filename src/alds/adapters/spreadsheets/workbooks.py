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
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.utils import get_column_letter

from alds.domain import costs as CC
from alds.domain import schema as SCH

_DANGEROUS = ("=", "+", "-", "@", "\t", "\r")
_NUMERIC = re.compile(r"^-?\d+(?:\.\d+)?$")


def safe_cell[T](value: T) -> T | str:
    """外部文本以 = + - @ 等开头时加前导单引号，避免被 Excel 当公式执行。"""
    if isinstance(value, str) and value[:1] in _DANGEROUS and not _NUMERIC.match(value):
        return "'" + value
    return value


def _build_bytes(sheets: list[tuple[str, list[list[Any]], tuple[int, ...]]]) -> bytes:
    workbook = Workbook()
    default = workbook.active
    if default is not None:
        workbook.remove(default)
    for title, rows, text_columns in sheets:
        worksheet = workbook.create_sheet(title=title[:31])
        for row in rows:
            worksheet.append([safe_cell(value) for value in row])
        worksheet.freeze_panes = "A2"
        for column in text_columns:
            for cells in worksheet.iter_rows(min_col=column, max_col=column):
                for cell in cells:
                    cell.number_format = "@"
    stream = io.BytesIO()
    workbook.save(stream)
    return stream.getvalue()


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

    for comparison in comparisons:
        proposals = comparison.get("proposals") or []
        for proposal in proposals:
            supplier = str(proposal.get("supplier_id") or "")
            manual = CC.manual_ok(proposal)
            chosen = comparison.get("selected_supplier") == supplier
            status = "完整" if _eligible([proposal]) else "异常"
            compare.append(
                [
                    comparison.get("order_id", ""),
                    supplier_names.get(supplier, supplier),
                    "人工指定·已计入" if manual and chosen else "人工指定" if manual else status,
                    proposal.get("total_amount") or "",
                    "是" if proposal.get("is_recommended") else "",
                    "是"
                    if chosen
                    and (
                        comparison.get("selection_source") == "manual"
                        or proposal.get("manually_adjusted")
                    )
                    else "",
                    _box_text(proposal),
                    _reasons_text(proposal),
                    "",
                    "",
                    capacity_label,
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

    for oid, reasons in result.get("pending_orders", {}).items():
        for reason in reasons:
            abnormal.append(
                [oid, "", "待维护（未计入）", "", "", "", "", reason, "补齐后重新模拟", "", ""]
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
    for comparison in universe.get("comparisons") or []:
        eligible = _eligible(comparison.get("proposals") or [])
        if not eligible:
            continue
        amounts = [Decimal(str(proposal["total_amount"])) for proposal in eligible]
        low, high = min(amounts), max(amounts)
        for proposal in eligible:
            amount = Decimal(str(proposal["total_amount"]))
            if amount == low:
                best.append(
                    [
                        comparison.get("order_id", ""),
                        proposal.get("supplier_id", ""),
                        proposal.get("total_amount", ""),
                        "成本最优",
                    ]
                )
            if amount == high:
                worst.append(
                    [
                        comparison.get("order_id", ""),
                        proposal.get("supplier_id", ""),
                        proposal.get("total_amount", ""),
                        "成本最高",
                    ]
                )

    comparable = bool(cost_summary.get("comparable"))
    best.append(
        ["合计", "", cost_summary.get("best") if comparable else "无可比方案", "最优选择成本合计"]
    )
    worst.append(
        ["合计", "", cost_summary.get("worst") if comparable else "无可比方案", "最差选择成本合计"]
    )

    summary_rows = CC.summary_rows(cost_summary)
    if "saving" in cost_summary:
        summary_rows.append(
            [
                "较最高价方案节省差额",
                cost_summary["saving"],
                f"可比价 {cost_summary['comparable_count']} 票",
            ]
        )
    if any((o["current"] is None) != (o["best"] is None) for o in cost_summary.get("orders", [])):
        summary_rows[4][1:] = ["不可比", "当前方案与报价基准覆盖的订单不同，不能直接比较差额"]
    elif cost_summary.get("manual_released"):
        summary_rows[4][1:] = [cost_summary["gap"], "当前成本含人工指定金额，最优成本取供应商报价"]
    return _build_bytes(
        [
            ("异常内容", [common] + abnormal, (1, 2)),
            ("比价情况", [common] + compare, (1, 2)),
            ("成本最优", [["订单号", "供应商编码", "整票金额（元）", "结论"]] + best, (1, 2)),
            ("成本最差", [["订单号", "供应商编码", "整票金额（元）", "结论"]] + worst, (1, 2)),
            ("成本汇总", summary_rows, (1, 2)),
        ]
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
                cursor += 1
            # 混合箱型逐行列出，不能重复药品数量或将不同单价平均。
            cursor = max(cursor, start + len(parts))
            for idx, part in enumerate(parts, start):
                sheet.cell(idx, 11, safe_cell(part["box_id"]))
                sheet.cell(idx, 12, part["count"])
                if part["unit_price"] is not None:
                    sheet.cell(idx, 13, Decimal(part["unit_price"]))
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
        sheet.cell(first, 14, Decimal(selected["total_amount"]))
        merge(first, cursor - 1, (1, 2, 3, 4, 5, 10, 14))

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
                elif cell.column in (13, 14):
                    cell.number_format = "0.00"
    stream = io.BytesIO()
    workbook.save(stream)
    return stream.getvalue()
