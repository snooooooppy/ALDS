"""Build separate internal and carrier-specific files from a reviewed snapshot."""

from collections import Counter
from decimal import Decimal
from typing import Any

from alds_spreadsheet.writer import build_workbook

from .catalog import require


def export(data: dict, carrier: str | None) -> bytes:
    require(data["reviewed"], "仓库复核通过后才可导出")
    batch = data["batch"]
    config = data["config"]
    selected = data["selected"]
    lines = batch["lines"]
    names = {r["供应商"]: r["名称"] for r in batch["catalog"]["供应商"]}
    origins = {r["Site"]: r["发货城市"] for r in batch["catalog"]["仓库"]}
    booking: list[list[Any]] = [
        [
            "序号",
            "发货日期",
            "时段",
            "承运商",
            "方式",
            "车次或零担序号",
            "车型",
            "车辆数",
            "发货仓",
            "始发城市",
            "目的省",
            "目的城市",
            "客户",
            "收货点",
            "完整地址",
            "托数",
            "保温箱规格及数量",
            "温度计编号",
            "车牌号",
            "业务编号",
        ]
    ]
    internal: list[list[Any]] = [
        [
            "序号",
            "原单行",
            "Site",
            "原单号",
            "批号",
            "物料编码",
            "原文件",
            "位置",
            "收货点",
            "方式",
            "车次或零担序号",
            "承运商",
            "托盘或温控箱",
            "本行分配外箱",
            "装载件数",
            "装载单位",
        ]
    ]
    costs: list[list[Any]] = [["车次或零担序号", "承运商", "报价编号", "费用元"]]
    checks: list[list[Any]] = [["车次", "收货点", "预计托数", "实托数", "差异"]]
    allocated: Counter[int] = Counter()

    def book(
        code: str,
        provider: str,
        index: int,
        vehicle: str,
        number: int,
        pallets: int,
        boxes: Counter,
    ) -> None:
        if provider != carrier:
            return
        r = lines[index - 1]
        booking.append(
            [
                len(booking),
                batch["date"],
                batch["period"],
                names[provider],
                config["mode"],
                code,
                vehicle,
                number,
                r["物理仓"],
                origins[r["Site"]],
                r["省份"],
                r["城市"],
                r["客户"],
                r["收货点"],
                r["完整地址"],
                pallets,
                "、".join(f"{k} × {v}" for k, v in boxes.items()),
                "",
                "",
                "",
            ]
        )

    def record(
        code: str, provider: str, index: int, unit: str, cartons: int, pieces: int, kind: str
    ) -> None:
        r = lines[index - 1]
        allocated[index] += cartons
        internal.append(
            [
                len(internal),
                index,
                r["Site"],
                r["原单号"],
                r["批号"],
                r["物料编码"],
                r["文件"],
                r["位置"],
                r["收货点"],
                config["mode"],
                code,
                provider,
                unit,
                cartons,
                pieces,
                kind,
            ]
        )

    for trip in selected.get("trips", []):
        code = "车" + trip["route"]
        provider = trip["carrier"]
        costs.append([code, provider, trip["quote"], Decimal(trip["cost"])])
        for j, check in enumerate(trip["checks"]):
            stop = check["stop"]
            checks.append(
                [
                    code,
                    stop,
                    check["expected"],
                    check["actual"],
                    check["actual"] - check["expected"],
                ]
            )
            pallets = [pl for pl in trip["placements"] if lines[pl["line"] - 1]["收货点"] == stop]
            boxes = Counter(
                u["instance_id"].rsplit(" · ", 1)[0]
                for pl in pallets
                for u in pl["placements"]
                if u["placements"]
            )
            book(
                code,
                provider,
                pallets[0]["line"],
                trip["vehicle"],
                int(j == 0),
                len(pallets),
                boxes,
            )
            for pl in pallets:
                counts = Counter(
                    u["line"] for item in pl["placements"] for u in (item["placements"] or [item])
                )
                for index, qty in counts.items():
                    record(code, provider, index, pl["instance_id"], qty, qty, "外箱")
    for j, order in enumerate(selected.get("orders", []), 1):
        code = f"零担{j}"
        provider = order["carrier"]
        costs.append(
            [
                code,
                provider,
                "、".join(x["quote"] for x in order["charges"]),
                Decimal(order["total"]),
            ]
        )
        book(
            code,
            provider,
            int(order["route"]),
            "",
            0,
            0,
            Counter(x["spec"] for x in order["boxes"]),
        )
        for row in order["detail"]:
            specs = Counter(
                b["spec"]
                for b in order["boxes"]
                if any(u["line"] == row["line"] for u in b["placements"])
            )
            record(
                code,
                provider,
                row["line"],
                "、".join(f"{k} × {n}" for k, n in specs.items()),
                row["cartons"],
                row["pieces"],
                row["unit"],
            )
    require(
        allocated == Counter({i: int(r["数量"]) for i, r in enumerate(lines, 1)}), "导出数量不守恒"
    )
    if carrier is not None:
        require(len(booking) > 1, "该承运商没有发运任务")
        title = "供应商约车表" if selected.get("trips") else "零担发运表"
        return build_workbook(
            [(title, booking, (6, 14, 18, 19, 20))],
            widths={
                title: (
                    9,
                    16,
                    10,
                    23,
                    12,
                    18,
                    14,
                    10,
                    18,
                    15,
                    14,
                    15,
                    24,
                    16,
                    42,
                    10,
                    28,
                    19,
                    16,
                    19,
                )
            },
        )
    costs.extend(
        [
            ["人工调整", "", config["reason"], Decimal(config["delta"])],
            ["总计", data["name"], f"V{data['version']}", Decimal(data["total"])],
        ]
    )
    sheets = [
        ("内部原单核对表", internal, (3, 4, 5, 6, 9, 11, 12, 13)),
        ("费用核对", costs, (2, 3)),
    ]
    if len(checks) > 1:
        sheets.append(("仓库复核", checks, (1, 2)))
    return build_workbook(
        sheets,
        widths={
            "内部原单核对表": (10, 12, 14, 22, 18, 20, 32, 16, 14, 14, 20, 16, 28, 18, 15, 14),
            "费用核对": (22, 25, 42, 16),
            "仓库复核": (15, 18, 14, 14, 12),
        },
    )
