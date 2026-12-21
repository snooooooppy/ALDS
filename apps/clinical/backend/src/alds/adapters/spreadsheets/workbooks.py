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
_UNAVAILABLE = "暂无可比报价"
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
    None: "订单信息",
}
_SHEET_WIDTHS = {
    "待维护清单": (13, 34, 24, 18, 60, 26, 15),
    "异常内容": (34, 18, 22, 18, 13, 18, 24, 60, 28, 28, 24, 13, 24, 18, 15),
    "执行方案": (34, 20, 19, 24, 40, 12, 42, 14, 48),
    "竞价池比价": (34, 20, 20, 23, 13, 13, 42, 44, 42, 24, 44, 42, 17, 20, 21, 28),
    "全库基准分析": (34, 20, 24, 13, 13, 42, 44, 17, 23, 25),
    "成本汇总": (30, 20, 12, 92),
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
    edit_notes: dict[str, dict[tuple[int, int], str]] | None = None,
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
        worksheet.auto_filter.ref = worksheet.dimensions
        for (row_no, col_no), history in (edit_notes or {}).get(title, {}).items():
            cell = worksheet.cell(row_no, col_no)
            cell.fill = _EDIT_FILL
            cell.comment = Comment(_INVALID_XML.sub("\ufffd", history), "ALDS")
        for i, width in enumerate(_SHEET_WIDTHS[title], 1):
            worksheet.column_dimensions[get_column_letter(i)].width = width
        for cell in worksheet[1]:
            cell.font = Font(bold=True)
        for row in worksheet.iter_rows(min_row=2):
            for cell in row:
                if cell.column in text_columns:
                    cell.number_format = "@"
                elif isinstance(cell.value, Decimal):
                    cell.number_format = "0.00"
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
        f"{line['zone_id']} "
        + "、".join(f"{box['box_id']}×{box['n']}" for box in line.get("boxes") or [])
        for line in proposal.get("lines") or []
        if line.get("boxes")
    )


def _price_text(proposal: dict[str, Any]) -> str:
    return "；".join(
        f"{line['zone_id']} {part['box_id']} {part['unit_price']}"
        for line in proposal.get("lines") or []
        for part in line.get("parts") or []
        if part.get("unit_price") is not None
    )


def _money(value: str | None, missing: str = "") -> Decimal | str:
    return Decimal(value) if value is not None and value != "" else missing


def _summary_rows(cost: dict[str, Any]) -> list[list[Any]]:
    """Render the two independent ticket populations without recomputing either metric."""
    benchmark = cost["benchmark_count"]
    pool = cost["pool_count"]
    return [
        ["指标", "金额（元）", "票数", "计算口径"],
        ["发运范围", "", cost["total"], "本次勾选发运的订单"],
        [
            "当前方案运输总费用",
            _money(cost["current"]),
            cost["covered"],
            "汇总实际执行方案，含人工调整。以下两项差额使用不同参照，不可相加。",
        ],
        [
            "全库有效报价均价合计",
            _money(cost["benchmark_mean"], _UNAVAILABLE),
            benchmark,
            "同箱单至少两家有效报价，含执行方原合同价。逐票取算术平均值，四舍五入到分后加总。",
        ],
        [
            "较市场基准节省",
            _money(cost["benchmark_saving"], _UNAVAILABLE),
            benchmark,
            "逐票按全库有效报价均价减执行价，汇总可比票的测算差额。负值表示执行价高于基准。",
        ],
        [
            "池内最低备选价合计",
            _money(cost["pool_alternative"], _UNAVAILABLE),
            pool,
            "本次竞价池内除执行方以外，按相同箱单可承运的最低整票合同价逐票合计。",
        ],
        [
            "本轮竞价节省",
            _money(cost["pool_difference"], _UNAVAILABLE),
            pool,
            "逐票按最低备选价减执行价，再加总可比票。负值表示高于最低备选价。",
        ],
    ]


def _edit_notes(order: dict[str, Any], supplier: str, *, execution: bool) -> dict[int, str]:
    """Only annotate edited inputs on the selected carrier's two internal rows."""
    if supplier != order.get("selected_supplier_id"):
        return {}
    notes: dict[int, list[str]] = defaultdict(list)
    if previous := order.get("manual_changes", {}).get("supplier_id"):
        notes[2].append(f"原推荐供应商 {previous}")
    labels = {
        "zone_id": (5 if execution else 7, "原推荐温区"),
        "box_id": (5 if execution else 7, "原推荐箱型"),
        "box_count": (6 if execution else 7, "原推荐箱数"),
        "unit_price": (7 if execution else 12, "合同单价"),
    }
    for proposal in order["proposals"]:
        if proposal["supplier_id"] == supplier:
            for segment in proposal["segments"]:
                for field, previous in segment.get("manual_changes", {}).items():
                    column, label = labels[field]
                    notes[column].append(f"{segment['zone_label']} {label} {previous}")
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
    shipped = set(order_ids)
    selected = {o["order_id"]: o for o in selected_orders}
    costs = {o["order_id"]: o for o in cost_summary["orders"]}
    notes: dict[str, dict[tuple[int, int], str]] = defaultdict(dict)
    execution: list[list[Any]] = [
        [
            "订单号",
            "执行供应商",
            "执行价（元）",
            "运输路线",
            "执行箱型及数量",
            "总箱数",
            "单箱金额（元/箱）",
            "人工调整",
            "说明",
        ]
    ]
    pool: list[list[Any]] = [
        [
            "订单号",
            "供应商",
            "方案状态",
            "本家方案整票价（元）",
            "是否推荐",
            "是否执行",
            "本家方案箱型及数量",
            "方案异常说明",
            "执行箱型及数量",
            "同箱型整票合同价（元）",
            "同箱核价异常",
            "本家方案单价（元/箱）",
            "执行价（元）",
            "最低备选价（元）",
            "本轮竞价节省（元）",
            "最低备选供应商",
        ]
    ]
    benchmark: list[list[Any]] = [
        [
            "订单号",
            "供应商",
            "同箱型整票合同价（元）",
            "在竞价池",
            "是否执行",
            "执行箱型及数量",
            "同箱核价异常",
            "执行价（元）",
            "全库有效报价均价（元）",
            "较市场基准节省（元）",
        ]
    ]

    for comparison in comparisons:
        oid = comparison["order_id"]
        if oid not in shipped:
            continue
        cost = costs[oid]
        sid = comparison["selected_supplier"]
        proposals = comparison["proposals"]
        chosen = next((p for p in proposals if p["supplier_id"] == sid), None)
        current = _money(cost["current"])
        boxes = ""
        if chosen and cost["current"] is not None:
            lines = chosen["lines"]
            boxes = _box_text(chosen)
            routes = dict.fromkeys(f"{line['origin_city']} → {line['dest_city']}" for line in lines)
            changes = _edit_notes(selected.get(oid, {}), sid, execution=True)
            execution.append(
                [
                    oid,
                    supplier_names.get(sid, sid),
                    current,
                    "、".join(routes),
                    boxes,
                    sum(b["n"] for line in lines for b in line["boxes"]),
                    _price_text(chosen),
                    "是" if changes or cost["manual"] else "否",
                    "人工调整单价，基准仍用合同价" if cost["manual"] else "",
                ]
            )
            for col, text in changes.items():
                notes["执行方案"][len(execution), col] = text

        # Each supplier's proposal can use a different carton mix. The separate
        # contract column always uses the shipment's exact mix and saved tariff.
        quotes = {q["supplier_id"]: q for q in cost["quotes"]}
        for proposal in proposals:
            supplier = proposal["supplier_id"]
            picked = supplier == sid and cost["current"] is not None
            quote = quotes.get(supplier, {})
            status = "完整" if _eligible([proposal]) else "异常"
            if CC.manual_ok(proposal):
                status = "人工指定·已计入" if picked else "人工指定"
            # Rejected proposals can contain a stale, previously verified plan.
            matches = proposal.get("under_constraint", True)
            pool.append(
                [
                    oid,
                    supplier_names.get(supplier, supplier),
                    status,
                    _money(proposal.get("total_amount")) if matches else "",
                    "是" if matches and proposal.get("is_recommended") else "",
                    "是" if picked else "否",
                    _box_text(proposal) if matches else "",
                    _reasons_text(proposal),
                    boxes,
                    _money(quote.get("amount")),
                    quote.get("reason", ""),
                    _price_text(proposal) if matches else "",
                    current if picked else "",
                    _money(cost["pool_alternative"], _UNAVAILABLE) if picked else "",
                    _money(cost["pool_difference"], _UNAVAILABLE) if picked else "",
                    "、".join(supplier_names.get(s, s) for s in cost["pool_alternative_suppliers"])
                    if picked
                    else "",
                ]
            )
            if picked:
                for col, text in _edit_notes(selected.get(oid, {}), sid, execution=False).items():
                    notes["竞价池比价"][len(pool), col] = text

        # Show per-ticket amounts exactly once so summing a column reproduces
        # the summary even when there are tied quotes or rejected suppliers.
        for supplier, quote in quotes.items():
            picked = supplier == sid and cost["current"] is not None
            benchmark.append(
                [
                    oid,
                    supplier_names.get(supplier, supplier),
                    _money(quote["amount"]),
                    "是" if quote["in_pool"] else "否",
                    "是" if picked else "否",
                    boxes,
                    quote["reason"],
                    current if picked else "",
                    _money(cost["benchmark_mean"], _UNAVAILABLE) if picked else "",
                    _money(cost["benchmark_saving"], _UNAVAILABLE) if picked else "",
                ]
            )

    return _build_bytes(
        [
            ("异常内容", _exceptions(result, shipped, capacity_label), (1, 2, 13)),
            ("执行方案", execution, (1, 2)),
            ("竞价池比价", pool, (1, 2)),
            ("全库基准分析", benchmark, (1, 2)),
            ("成本汇总", _summary_rows(cost_summary), ()),
        ],
        edit_notes=notes,
    )


def _exceptions(result: dict[str, Any], shipped: set[str], capacity_label: str) -> list[list[Any]]:
    comparisons = result.get("comparisons") or []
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
    review: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for issue in result.get("review_issues", []):
        review[issue["order_id"]].append(issue)

    for comparison in comparisons:
        proposals = comparison.get("proposals") or []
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
                    "；".join(filter(None, map(_reasons_text, proposals))) or "该订单没有完整方案",
                    "核对各温区的报价和装箱条件后重新测算",
                    "",
                    capacity_label,
                ]
            )

    # Include pending tickets on the internal exceptions sheet, never in pricing.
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

    return [common + ["订单行号", "药物SAP编码", "待维护项目", "发运状态"]] + abnormal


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
