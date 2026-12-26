"""模拟结果与预约单 Excel 导出。

金额与状态全部来自会话已保存结果，导出端不重新模拟、不重新计价。
外部导入的文本统一做 Excel 公式注入防护。
"""

from __future__ import annotations

import io
from collections import Counter, defaultdict
from collections.abc import Iterable
from copy import copy
from decimal import Decimal
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.utils import get_column_letter

from alds.adapters.spreadsheets.orders import ORDER_CN_TO_EN
from alds.domain import costs as CC
from alds.domain import schema as SCH
from alds_spreadsheet.writer import EDIT_FILL as _EDIT_FILL
from alds_spreadsheet.writer import build_workbook
from alds_spreadsheet.writer import safe_cell as safe_cell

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
    return build_workbook([("待维护清单", rows, (2, 3))], widths=_SHEET_WIDTHS)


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
            "同票、同线路、同温区至少两家可执行报价，允许不同箱型和箱数，含执行方原合同价。逐票取算术平均值，四舍五入到分后加总。",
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
            "本次竞价池内除执行方以外，同线路、同温区各家可执行方案中的最低整票合同价逐票合计。",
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
            "可执行整票合同价（元）",
            "整票核价异常",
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
            "可执行整票合同价（元）",
            "在竞价池",
            "是否执行",
            "执行箱型及数量",
            "整票核价异常",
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

    return build_workbook(
        [
            ("异常内容", _exceptions(result, shipped, capacity_label), (1, 2, 13)),
            ("执行方案", execution, (1, 2)),
            ("竞价池比价", pool, (1, 2)),
            ("全库基准分析", benchmark, (1, 2)),
            ("成本汇总", _summary_rows(cost_summary), ()),
        ],
        widths=_SHEET_WIDTHS,
        edit_notes=notes,
    )


def _exceptions(result: dict[str, Any], shipped: set[str], capacity_label: str) -> list[list[Any]]:
    comparisons = result.get("all_comparisons", result.get("comparisons")) or []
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


def build_appointment_workbook(orders: Iterable[dict[str, Any]]) -> bytes:
    """Use the three supplied sheets. Never export template examples or rival offers."""
    book = load_workbook(Path(__file__).resolve().parents[2] / "resources/appointment.xlsx")
    detail, booking, totals = book.worksheets

    def style_of(cell: Any) -> Any:
        # openpyxl does not move style metadata when inserting a column.
        return copy(cell._style)

    booking.insert_cols(2)
    for i in (1, 2):
        target: Any = booking.cell(i, 2)
        target._style = style_of(booking.cell(i, 3))
    booking.cell(1, 2).value = "供应商"
    for i in range(22, 2, -1):
        booking.column_dimensions[get_column_letter(i)].width = booking.column_dimensions[
            get_column_letter(i - 1)
        ].width
    booking.column_dimensions["B"].width = 18
    styles = {}
    for sheet in book:
        styles[sheet.title] = [style_of(cell) for cell in sheet[2]]
        for group in list(sheet.merged_cells.ranges):
            sheet.unmerge_cells(str(group))
        sheet.delete_rows(2, sheet.max_row - 1)

    last = {sheet.title: 1 for sheet in book}

    def append(sheet: Any, values: list[Any]) -> int:
        index = last[sheet.title] + 1
        for col, (value, style) in enumerate(zip(values, styles[sheet.title], strict=True), 1):
            cell = sheet.cell(index, col, safe_cell(value))
            cell._style = copy(style)
        last[sheet.title] = index
        return index

    counts: Counter[tuple[str, str]] = Counter()
    reservations: list[tuple[str, list[Any], dict[str, str]]] = []
    for order in orders:
        sid = order["selected_supplier_id"]
        selected = next(p for p in order["proposals"] if p["supplier_id"] == sid)
        if selected["total_amount"] is None:
            continue
        supplier = selected["supplier_name"] or sid
        originals = order["originals"]
        first = originals[0]
        boxes, zones = [], []
        changed = set()
        for segment in selected["segments"]:
            zone = segment["zone_label"]
            zones.append(zone)
            edits = segment.get("manual_changes", {})
            changed.update(edits)
            for part in segment["box_parts"] or [
                dict(box_id=segment["box_id"], count=segment["box_count"])
            ]:
                box, count = part["box_id"], int(part["count"])
                boxes.append(f"{segment['zone_id']}:{box}（{count}箱）")
                counts[supplier, box] += count
                reservations.append(
                    (
                        supplier,
                        [
                            None,
                            None,
                            None,
                            None,
                            first["plan_id"],
                            first["center_id"],
                            order["origin"],
                            first["hospital_city"],
                            first["hospital_name"],
                            first["hospital_address"],
                            first["receiver"],
                            first["receiver_phone"],
                            first["backup_receiver"],
                            first["backup_contact"],
                            first["arrival_time"],
                            "；".join(
                                dict.fromkeys(
                                    r["special_requirement"]
                                    for r in originals
                                    if r["special_requirement"]
                                )
                            ),
                            zone,
                            box,
                            count,
                            "需要",
                            None,
                        ],
                        edits,
                    )
                )
        extra = [
            supplier,
            "；".join(boxes),
            "；".join(dict.fromkeys(zones)),
            Decimal(selected["total_amount"]),
            order["status"]["text"],
        ]
        start = last[detail.title] + 1
        end = start + len(originals) - 1
        for raw in originals:
            values = [raw.get(ORDER_CN_TO_EN[label], "") for label in SCH.ORDER_COLUMNS]
            values[9] = int(raw["qty"])
            append(detail, values + extra)
        for col in (*range(1, 6), *range(13, 41)):
            if end > start and len({detail.cell(i, col).value for i in range(start, end + 1)}) == 1:
                detail.merge_cells(start_row=start, end_row=end, start_column=col, end_column=col)
        if "supplier_id" in order.get("manual_changes", {}):
            detail.cell(start, 36).fill = _EDIT_FILL
        for field, col in (("box_id", 37), ("box_count", 37), ("zone_id", 38), ("unit_price", 39)):
            if field in changed:
                detail.cell(start, col).fill = _EDIT_FILL
    for index, (supplier, values, edits) in enumerate(
        sorted(reservations, key=lambda item: item[0]), 1
    ):
        values[0] = index
        values.insert(1, supplier)
        row = append(booking, values)
        for field, col in (("zone_id", 18), ("box_id", 19), ("box_count", 20)):
            if field in edits:
                booking.cell(row, col).fill = _EDIT_FILL
    for (supplier, box), count in sorted(counts.items()):
        append(totals, [supplier, box, count])
    for sheet in book:
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
    stream = io.BytesIO()
    book.save(stream)
    return stream.getvalue()


def build_remaining_workbook(rows: Iterable[dict[str, str]]) -> bytes:
    """Re-importable 35-column source, without costs, overrides or diagnostic columns."""
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "剩余订单"
    sheet.append(list(SCH.ORDER_COLUMNS))
    for index, source in enumerate(rows, 2):
        # Explicit text cells preserve leading zeroes and literal '=' prefixes. Do not
        # add an apostrophe to business identifiers on each export/re-import cycle.
        for col, label in enumerate(SCH.ORDER_COLUMNS, 1):
            # A non-formula prefix uses the shared XML sanitiser without quoting identifiers.
            text = safe_cell(" " + str(source.get(ORDER_CN_TO_EN[label], "")))[1:]
            cell = sheet.cell(index, col, text)
            cell.data_type = "s"
            cell.number_format = "@"
    for col in range(1, len(SCH.ORDER_COLUMNS) + 1):
        sheet.column_dimensions[get_column_letter(col)].width = 22
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    stream = io.BytesIO()
    workbook.save(stream)
    return stream.getvalue()


def mark_sample(content: bytes) -> bytes:
    """Make the sample visible in Excel and on print, retaining literal template headers."""
    book = load_workbook(io.BytesIO(content))
    for sheet in book:
        assert sheet.oddHeader is not None
        sheet.oddHeader.center.text = "示例数据 · 仅供演练"
        for row in sheet.iter_rows():
            for entry in row:
                if entry.data_type == "inlineStr" and entry.value is None:
                    entry.value = ""
        cell = sheet["A1"]
        cell.number_format = '0;-0;0;"示例数据 · "@'
        cell.comment = Comment("示例数据 · 仅供演练，不能用于正式发运", "ALDS")
        sheet.column_dimensions["A"].width = max(sheet.column_dimensions["A"].width, 30)
    stream = io.BytesIO()
    book.save(stream)
    return stream.getvalue()
