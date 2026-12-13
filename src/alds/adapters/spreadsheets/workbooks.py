"""模拟结果与预约单 Excel 导出。

金额与状态全部来自会话已保存结果，导出端不重新模拟、不重新计价。
外部导入的文本统一做 Excel 公式注入防护。
"""

from __future__ import annotations

import io
import re
from collections import Counter, defaultdict
from decimal import Decimal
from typing import Any

from openpyxl import Workbook

from alds.adapters.spreadsheets.orders import ORDER_CN_TO_EN
from alds.domain import costs as CC
from alds.domain import schema as SCH

EXTRA_COLS = ["推荐供应商", "推荐箱型信息", "发运温区", "方案金额（元）", "方案状态"]
_DANGEROUS = ("=", "+", "-", "@", "\t", "\r")
_NUMERIC = re.compile(r"^-?\d+(?:\.\d+)?$")


def safe_cell(value: object) -> object:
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


def _raw_to_cn(raw: dict[str, Any]) -> list[str]:
    return [str(raw.get(ORDER_CN_TO_EN[column], "") or "") for column in SCH.ORDER_COLUMNS]


def build_appointment_workbook(
    result: dict[str, Any],
    raw_orders: list[dict[str, Any]],
    supplier_names: dict[str, str],
) -> bytes:
    comparisons = result.get("comparisons") or []
    selected: dict[str, str] = {}
    amounts: dict[str, str] = {}
    selected_proposals: dict[str, dict[str, Any]] = {}
    for comparison in comparisons:
        oid = str(comparison.get("order_id") or "")
        sid = str(comparison.get("selected_supplier") or "")
        selected[oid] = sid
        proposal = next(
            (item for item in comparison.get("proposals") or [] if item.get("supplier_id") == sid),
            None,
        )
        if proposal is not None:
            selected_proposals[oid] = proposal
            amounts[oid] = str(proposal.get("total_amount") or "")

    dispatch_by_order: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in result.get("dispatch") or []:
        dispatch_by_order[str(row.get("order_id") or "")].append(row)

    rows: list[list[Any]] = []
    for raw in raw_orders:
        oid = "|".join(
            str(raw.get(key, "") or "").strip() for key in ("plan_id", "center_id", "center_sap")
        )
        dispatch = dispatch_by_order.get(oid, [])
        box_text = "；".join(
            f"{row['zone_id']}:{row['box_id']}（{row['n_boxes']}箱）" for row in dispatch
        )
        zone_text = "；".join(dict.fromkeys(str(row["zone_id"]) for row in dispatch))
        proposal = selected_proposals.get(oid)
        manual = (proposal or {}).get("manual_quote") or {}
        ok = bool(proposal and (proposal.get("complete") or manual.get("released")) and dispatch)
        rows.append(
            _raw_to_cn(raw)
            + [
                selected.get(oid) or "",
                box_text,
                zone_text,
                amounts.get(oid) or "",
                "已选方案" if ok else "方案异常",
            ]
        )

    detail: list[list[Any]] = [
        [
            "订单号",
            "供应商编码",
            "业务日期",
            "温区",
            "始发城市",
            "目的城市",
            "发运单元",
            "预约箱型",
            "箱型数量",
            "体积档",
            "金额（元）",
            "起点来源",
        ]
    ]
    for row in result.get("dispatch") or []:
        detail.append(
            [
                row.get("order_id", ""),
                row.get("supplier_id", ""),
                row.get("business_date", ""),
                row.get("zone_id", ""),
                row.get("origin_city", ""),
                row.get("dest_city", ""),
                row.get("unit_id", ""),
                row.get("box_id", ""),
                row.get("n_boxes", 0),
                row.get("band_id", ""),
                row.get("amount", ""),
                row.get("origin_source", ""),
            ]
        )

    counter: Counter[tuple[str, str]] = Counter()
    for comparison in comparisons:
        proposal = selected_proposals.get(str(comparison.get("order_id") or ""))
        if proposal is None:
            continue
        sid = str(proposal.get("supplier_id") or "")
        for line in proposal.get("lines") or []:
            for box in line.get("boxes") or []:
                counter[(sid, str(box.get("box_id") or ""))] += int(box.get("n") or 0)
    summary: list[list[Any]] = [["供应商编码", "箱型编码", "预约箱数"]]
    for (sid, box), count in sorted(counter.items()):
        summary.append([sid, box, count])

    text_columns = tuple(SCH.derive_text_columns(SCH.ORDER_COLUMNS))
    return _build_bytes(
        [
            ("原订单推荐信息", [SCH.ORDER_COLUMNS + EXTRA_COLS] + rows, text_columns),
            ("供应商预约信息", detail, tuple(range(1, 13))),
            ("箱型数量汇总", summary, (1, 2)),
        ]
    )
