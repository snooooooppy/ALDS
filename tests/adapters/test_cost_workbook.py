"""The internal workbook must use the saved same-box comparison, even after a manual edit."""

from io import BytesIO

from openpyxl import load_workbook

from alds.adapters.spreadsheets.workbooks import build_result_workbook


def _offer(sid: str, box: str, unit_price: str, amount: str) -> dict:
    return {
        "supplier_id": sid,
        "total_amount": amount,
        "complete": True,
        "lines": [
            {
                "unit_id": "P1",
                "origin_city": "苏州",
                "dest_city": "上海",
                "zone_id": "2-8℃",
                "boxes": [{"box_id": box, "n": 2}],
                "parts": [{"box_id": box, "unit_price": unit_price}],
            }
        ],
    }


def _report(offers: list[dict], quotes: list[dict], **amounts: str):
    order = {
        "order_id": "P1",
        "current": "220.00",
        "manual": True,
        "benchmark_mean": None,
        "benchmark_saving": None,
        "pool_alternative": None,
        "pool_difference": None,
        "pool_alternative_suppliers": ["B"] if amounts.get("pool_alternative") else [],
        "quotes": quotes,
        **amounts,
    }
    summary = {
        "covered": 1,
        "total": 1,
        "no_plan": 0,
        "blocked": 0,
        "current": "220.00",
        "benchmark_count": int(order["benchmark_mean"] is not None),
        "pool_count": int(order["pool_alternative"] is not None),
        "benchmark_mean": order["benchmark_mean"],
        "benchmark_saving": order["benchmark_saving"],
        "pool_alternative": order["pool_alternative"],
        "pool_difference": order["pool_difference"],
        "orders": [order],
    }
    ticket = {
        "order_id": "P1",
        "selected_supplier": "A",
        "proposals": [_offer("A", "S", "110.00", "220.00"), *offers],
    }
    report = build_result_workbook({"comparisons": [ticket]}, ["P1"], summary, {}, [])
    return load_workbook(BytesIO(report))


def test_export_distinguishes_actual_bill_from_proposal_and_same_box_contracts() -> None:
    book = _report(
        [_offer("B", "L", "120.005", "240.01")],
        [
            dict(supplier_id="C", amount="240.00", in_pool=False, reason=""),
            dict(supplier_id="B", amount="200.00", in_pool=True, reason=""),
            dict(supplier_id="A", amount="210.00", in_pool=True, reason=""),
            dict(supplier_id="=D", amount=None, in_pool=False, reason="未通过装箱校验"),
        ],
        benchmark_mean="216.67",
        benchmark_saving="-3.33",
        pool_alternative="200.00",
        pool_difference="-20.00",
    )
    assert book.sheetnames == ["异常内容", "执行方案", "竞价池比价", "全库基准分析", "成本汇总"]
    execution = book["执行方案"]
    assert execution.max_row == 2
    assert execution["C2"].value == 220
    assert "2-8℃" in execution["E2"].value and "S×2" in execution["E2"].value
    assert execution["F2"].value == 2

    headers, chosen, rival = book["竞价池比价"].values
    assert headers[14] == "本轮竞价节省（元）"
    assert chosen[9] == 210 and chosen[12:] == (220, 200, -20, "B")
    assert rival[3] == 240.01
    assert "L×2" in rival[6] and "120.005" in rival[11]
    assert "S×2" in rival[8] and rival[9] == 200
    assert rival[12:] == (None,) * 4

    headers, *benchmark = book["全库基准分析"].values
    assert headers[8:] == ("全库有效报价均价（元）", "较市场基准节省（元）")
    rows = {row[1]: row for row in benchmark}
    assert len(rows) == len(benchmark) == 4
    assert rows["C"][2:5] == (240, "否", "否")
    assert rows["'=D"][2] is None and rows["'=D"][6] == "未通过装箱校验"
    assert rows["A"][7:] == (220, 216.67, -3.33)
    assert sum(row[9] for row in benchmark if row[9] is not None) == -3.33
    summary = book["成本汇总"]
    assert [summary[f"A{i}"].value for i in range(3, 8)] == [
        "最优方案运输总费用",
        "全库有效报价均价合计",
        "较市场基准节省",
        "池内最低备选价合计",
        "本轮竞价节省",
    ]
    assert [summary[f"B{i}"].value for i in range(3, 8)] == [220, 216.67, -3.33, 200, -20]
    assert summary["B5"].number_format == "0.00"


def test_mean_comparison_does_not_require_a_rival_in_the_pool() -> None:
    book = _report(
        [],
        [
            dict(supplier_id="A", amount="220.00", in_pool=True, reason=""),
            dict(supplier_id="B", amount="220.00", in_pool=False, reason=""),
        ],
        benchmark_mean="220.00",
        benchmark_saving="0.00",
    )
    assert book["竞价池比价"]["O2"].value == "暂无可比报价"
    assert book["全库基准分析"]["J2"].value == 0
    summary = book["成本汇总"]
    assert summary["C5"].value == 1 and summary["C7"].value == 0
    assert summary["B5"].value == 0 and summary["B7"].value == "暂无可比报价"


def test_sole_quote_contributes_to_execution_only() -> None:
    book = _report([], [dict(supplier_id="A", amount="220.00", in_pool=True, reason="")])
    assert book["全库基准分析"]["J2"].value == "暂无可比报价"
    summary = book["成本汇总"]
    assert summary["B3"].value == 220
    assert summary["B5"].value == summary["B7"].value == "暂无可比报价"
