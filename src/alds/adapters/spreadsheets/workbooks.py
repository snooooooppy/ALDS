"""两类 Excel 导出：从批次结果快照渲染，不重新计算。"""

from __future__ import annotations

import io
from collections import Counter

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from alds.adapters.spreadsheets.schemas import ORDER_FIELDS
from alds.domain.rules import cents_to_str

HEADER_FILL = PatternFill("solid", fgColor="2F5597")
HEADER_FONT = Font(name="Microsoft YaHei", bold=True, color="FFFFFF", size=11)
HEADER_ALIGN = Alignment(horizontal="center", vertical="center", wrap_text=True)
BODY_ALIGN = Alignment(vertical="center", wrap_text=True)
LEVEL_CN = {"fatal": "红级阻断", "warn": "警告", "skip": "已跳过", "info": "提示"}
EXTRA_COLUMNS = ["推荐供应商", "推荐箱型信息", "发运温区", "方案金额（元）", "方案状态"]


def _write_sheet(
    workbook: Workbook,
    title: str,
    header: list[str],
    rows: list[list],
    *,
    text_columns: tuple[int, ...] = (),
) -> None:
    sheet = workbook.create_sheet(title)
    sheet.append(header)
    for row in rows:
        sheet.append(row)

    for cell in sheet[1]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = HEADER_ALIGN
    sheet.row_dimensions[1].height = 30
    sheet.freeze_panes = "A2"

    for column in range(1, len(header) + 1):
        longest = max(
            (
                len(str(sheet.cell(row=row, column=column).value or ""))
                for row in range(1, sheet.max_row + 1)
            ),
            default=10,
        )
        sheet.column_dimensions[get_column_letter(column)].width = min(46, max(10, longest + 2))

    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = BODY_ALIGN
    for column in text_columns:
        for row in range(2, sheet.max_row + 1):
            sheet.cell(row=row, column=column).number_format = "@"


def _amount(cents: int | None) -> str:
    return cents_to_str(cents) if cents is not None else ""


def _box_text(segments: list[dict]) -> str:
    parts = []
    for segment in segments:
        boxes = "+".join(
            f"{part['box_id']}×{part['n_boxes']}" for part in segment.get("parts", [])
        )
        if boxes:
            parts.append(f"{segment['segment']['unit_id']}:{boxes}")
    return "；".join(parts)


def _need_change(anomaly: dict) -> str:
    pieces = []
    if anomaly.get("field"):
        pieces.append(f"字段：{anomaly['field']}")
    if anomaly.get("current_value"):
        pieces.append(f"当前值：{anomaly['current_value']}")
    if anomaly.get("suggestion"):
        pieces.append(f"建议：{anomaly['suggestion']}")
    return "；".join(pieces)


def _proposal_row(comparison: dict, proposal: dict) -> list:
    return [
        comparison["order_id"],
        proposal["supplier_id"],
        "完整" if proposal["complete"] else "异常",
        _amount(proposal["total_cents"]),
        "是" if proposal["is_recommended"] else "",
        "是" if proposal["is_selected"] else "",
        _box_text(proposal["segments"]),
        "；".join(proposal.get("incomplete_reasons", [])),
        "",
        "",
        "",
    ]


def result_workbook(snapshot: dict) -> bytes:
    comparisons = snapshot.get("comparisons", [])
    anomalies = snapshot.get("anomalies", [])
    summary = snapshot.get("cost_summary", {})

    anomaly_rows: list[list] = []
    for anomaly in anomalies:
        anomaly_rows.append(
            [
                anomaly.get("order_id", ""),
                anomaly.get("supplier_id", ""),
                LEVEL_CN.get(anomaly.get("level", ""), "警告"),
                "",
                "",
                "",
                "",
                anomaly.get("message", ""),
                _need_change(anomaly),
                "",
                "",
            ]
        )
    for comparison in comparisons:
        if comparison.get("blocked"):
            continue
        if not any(item["complete"] for item in comparison.get("proposals", [])):
            anomaly_rows.append(
                [
                    comparison["order_id"],
                    "",
                    "无完整方案",
                    "",
                    "",
                    "",
                    "",
                    "该订单没有完整方案，需补齐报价或箱型映射后重新模拟",
                    "字段：供应商报价 / 箱型规格；当前值：方案不完整；建议：补齐缺失数据后重新模拟",
                    "",
                    "",
                ]
            )

    compare_rows = [
        _proposal_row(comparison, proposal)
        for comparison in comparisons
        for proposal in comparison.get("proposals", [])
    ]

    best_rows: list[list] = []
    worst_rows: list[list] = []
    for comparison in comparisons:
        complete = [
            proposal
            for proposal in comparison.get("proposals", [])
            if proposal["complete"] and proposal["total_cents"] is not None
        ]
        if not complete:
            continue
        low = min(item["total_cents"] for item in complete)
        high = max(item["total_cents"] for item in complete)
        for proposal in complete:
            if proposal["total_cents"] == low:
                best_rows.append(
                    [comparison["order_id"], proposal["supplier_id"],
                     _amount(low), "成本最优"]
                )
            if proposal["total_cents"] == high and high != low:
                worst_rows.append(
                    [comparison["order_id"], proposal["supplier_id"],
                     _amount(high), "成本最高"]
                )
    best_rows.append(
        ["合计", "", _amount(summary.get("best_cents")) or "无可比方案", "最优选择成本合计"]
    )
    worst_rows.append(
        ["合计", "", _amount(summary.get("worst_cents")) or "无可比方案", "最差选择成本合计"]
    )

    gap = summary.get("gap_cents")
    if not summary.get("comparable", False):
        gap_text = (
            f"不可比（当前覆盖 {summary.get('covered', 0)} 票，"
            f"最优基准 {summary.get('benchmark_covered', 0)} 票）"
        )
        gap_note = "仅对同时具备基准价与执行价的订单计算差额"
    else:
        negative = gap is not None and gap < 0
        gap_text = f"{cents_to_str(gap)}（异常）" if negative else _amount(gap)
        gap_note = "负值表示当前低于最优（异常）" if negative else "当前方案与最优基准的差额"
    summary_rows = [
        [
            "最优选择成本",
            _amount(summary.get("best_cents")) or "无可比方案",
            "逐票完整方案最低价求和",
        ],
        ["当前方案成本", _amount(summary.get("current_cents")), "逐票当前选中方案求和"],
        [
            "最差选择成本",
            _amount(summary.get("worst_cents")) or "无可比方案",
            "逐票完整方案最高价求和",
        ],
        ["当前与最优差额", gap_text, gap_note],
        [
            "覆盖票数",
            f"覆盖 {summary.get('covered', 0)}/{summary.get('total', 0)} 票",
            "计入成本的票数（含人工指定）",
        ],
        ["无可用方案票数", f"{summary.get('no_plan', 0)} 票", "不计入三成本求和"],
    ]

    workbook = Workbook()
    workbook.remove(workbook.active)
    _write_sheet(
        workbook,
        "异常内容",
        ["订单号", "供应商", "方案状态/异常类型", "整票金额（元）", "是否推荐", "是否人工选择",
         "推荐箱型信息", "异常说明", "需要更改的内容", "处理说明", "容量来源"],
        anomaly_rows,
        text_columns=(1, 2),
    )
    _write_sheet(
        workbook,
        "比价情况",
        ["订单号", "供应商", "方案状态/异常类型", "整票金额（元）", "是否推荐", "是否人工选择",
         "推荐箱型信息", "异常说明", "需要更改的内容", "处理说明", "容量来源"],
        compare_rows,
        text_columns=(1, 2),
    )
    _write_sheet(
        workbook, "成本最优",
        ["订单号", "供应商编码", "整票金额（元）", "结论"],
        best_rows, text_columns=(1, 2),
    )
    _write_sheet(
        workbook, "成本最差",
        ["订单号", "供应商编码", "整票金额（元）", "结论"],
        worst_rows, text_columns=(1, 2),
    )
    _write_sheet(
        workbook, "成本汇总",
        ["指标", "金额（元）／票数", "说明"],
        summary_rows,
    )

    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _selected_proposal(comparison: dict) -> dict | None:
    proposal_id = comparison.get("selected_proposal_id")
    if proposal_id:
        found = next(
            (
                proposal
                for proposal in comparison.get("proposals", [])
                if proposal.get("proposal_id") == proposal_id
            ),
            None,
        )
        if found is not None:
            return found
    supplier_id = comparison.get("selected_supplier_id")
    return next(
        (
            proposal
            for proposal in comparison.get("proposals", [])
            if proposal["supplier_id"] == supplier_id
        ),
        None,
    )


def appointment_workbook(snapshot: dict, order_rows: list[dict]) -> bytes:
    comparisons = {item["order_id"]: item for item in snapshot.get("comparisons", [])}

    order_sheet_rows: list[list] = []
    for row in order_rows:
        comparison = comparisons.get(row.get("order_id", ""))
        selected = _selected_proposal(comparison) if comparison else None
        boxes = ""
        zones = ""
        amount = ""
        status = "未生成方案"
        supplier = ""
        if comparison and selected:
            supplier = selected["supplier_id"]
            zones = "；".join(
                sorted({segment["segment"]["zone_label"] for segment in selected["segments"]})
            )
            boxes = "；".join(
                f"{segment['segment']['zone_label']}:"
                + "+".join(
                    f"{part['box_id']}（{part['n_boxes']}箱）"
                    for part in segment.get("parts", [])
                )
                for segment in selected["segments"]
            )
            amount = _amount(selected["total_cents"])
            complete = selected["complete"] or (
                selected.get("manual_quote") and selected["manual_quote"]["released"]
            )
            status = "已选方案" if complete and selected["segments"] else "方案异常"
        order_sheet_rows.append(
            [row.get(field.key, "") for field in ORDER_FIELDS]
            + [supplier, boxes, zones, amount, status]
        )

    dispatch_rows: list[list] = []
    box_counter: Counter[tuple[str, str]] = Counter()
    for comparison in snapshot.get("comparisons", []):
        selected = _selected_proposal(comparison)
        if selected is None:
            continue
        manual = selected.get("manual_quote")
        if not selected["complete"] and not (manual and manual["released"]):
            continue
        for segment in selected["segments"]:
            meta = segment["segment"]
            for part in segment.get("parts", []):
                dispatch_rows.append(
                    [
                        comparison["order_id"],
                        selected["supplier_id"],
                        meta.get("business_date", ""),
                        meta["zone_id"],
                        meta.get("origin_city", ""),
                        meta.get("dest_city", ""),
                        meta["unit_id"],
                        part["box_id"],
                        int(part["n_boxes"]),
                        part.get("band_id", ""),
                        _amount(part.get("amount_cents")),
                        meta.get("origin_source", "default"),
                    ]
                )
                box_counter[(selected["supplier_id"], part["box_id"])] += int(
                    part["n_boxes"]
                )
    dispatch_rows.sort(key=lambda row: (row[1], row[2], row[3], row[6], row[7]))

    box_rows = [
        [supplier_id, box_id, count]
        for (supplier_id, box_id), count in sorted(box_counter.items())
    ]

    workbook = Workbook()
    workbook.remove(workbook.active)
    _write_sheet(
        workbook,
        "原订单推荐信息",
        [field.cn for field in ORDER_FIELDS] + EXTRA_COLUMNS,
        order_sheet_rows,
        text_columns=(3, 5, 7, 12, 19, 20, 21, 22, 34),
    )
    _write_sheet(
        workbook,
        "供应商预约信息",
        ["订单号", "供应商编码", "业务日期", "温区", "始发城市", "目的城市", "发运单元",
         "预约箱型", "箱型数量", "体积档", "金额（元）", "起点来源"],
        dispatch_rows,
        text_columns=(1, 2, 8, 10),
    )
    _write_sheet(
        workbook,
        "箱型数量汇总",
        ["供应商编码", "箱型编码", "预约箱数"],
        box_rows,
        text_columns=(1, 2),
    )

    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


__all__ = ["appointment_workbook", "result_workbook"]
