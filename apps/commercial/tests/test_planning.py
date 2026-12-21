from copy import deepcopy

import pytest
from fastapi import HTTPException

from commercial.catalog import examples
from commercial.planning import Options, plan

OPT = Options(pallet="P01", zone="2~8℃")


def fixture(qtys, slots=8):
    c = examples()
    c["产品"][0].update(长mm="1200", 宽mm="1000", 最大层数="1")
    c["车辆"][0].update(内长mm="7200", 托位=str(slots))
    c["报价"][0]["城市组合"] = "苏州"
    lines = [
        dict(
            Site="A",
            原单号=str(i),
            数量=str(q),
            物料编码="DEMO-01",
            温区="2~8℃",
            城市="苏州",
            省份="江苏省",
            收货点=str(i),
            物理仓="示例仓",
        )
        for i, q in enumerate(qtys)
    ]
    return dict(confirmed=True, lines=lines, catalog=c)


def test_cross_site_three_stops():
    b = fixture([2, 3, 3], 12)
    b["lines"][1].update(城市="南京", Site="B", 原单号="0")
    b["catalog"]["报价"][0]["城市组合"] = "南京,苏州"
    result = plan(b, OPT)
    (t,) = result["trips"]
    assert t["utilization"] == "66.67" and t["cost"] == "1160.00"
    assert len(t["placements"]) == 8 and all(p["position_mm"][2] == 0 for p in t["placements"])
    assert result["cartons"] == 8
    b["catalog"]["报价"][0]["城市组合"] = "苏州"
    # A separate city without any quotation prevents a complete recommendation.
    assert plan(b, OPT)["total"] is None


def test_limits_and_money():
    b = fixture([1, 1, 1, 1])
    assert len(plan(b, OPT)["trips"]) == 2
    b = fixture([1, 1, 1], 2)
    assert plan(b, OPT)["total"] == "2080.00"
    b["catalog"]["车辆"][0].update(载重g="30000")
    assert len(plan(b, OPT)["trips"]) == 3
    b["catalog"]["车辆"][0].update(载重g="24000")
    with pytest.raises(HTTPException, match="单托"):
        plan(b, OPT)


def test_proven_split_only():
    b = fixture([9])
    result = plan(b, OPT)
    assert result["splits"][0]["count"] == 9 and not result["trips"]
    r = plan(b, Options(**{**OPT.model_dump(), "approved": [1]}))
    assert r["cartons"] == 9 and len(r["trips"]) == 2
    b["catalog"]["报价"] = []
    b["catalog"]["车辆"][0]["托位"] = "9"
    r = plan(b, OPT)
    assert not r["splits"] and r["total"] is None


def test_mixed_and_fallback():
    b = fixture([11, 9])
    b["catalog"]["产品"][0]["最大层数"] = "2"
    b["lines"][1]["收货点"] = "0"
    r = plan(b, OPT)
    assert sorted(len(t["placements"]) for t in r["trips"]) == [5, 6]
    b["catalog"]["车辆"][0]["托位"] = "10"
    (t,) = plan(b, OPT)["trips"]
    assert len(t["placements"]) == 10
    assert any("、" in p["group"] for p in t["placements"])
    b["lines"][1]["Site"] = "B"
    assert len(plan(b, OPT)["trips"]) == 2


def test_insulation_and_surcharge():
    b = fixture([96, 4], 12)
    c = b["catalog"]
    c["产品"] = examples()["产品"]
    c["产品"].append(
        dict(c["产品"][0], 物料编码="B", 温区="冷冻", 长mm="200", 宽mm="150", 毛重g="1000")
    )
    b["lines"][1].update(物料编码="B", 温区="冷冻")
    with pytest.raises(HTTPException, match="随车箱"):
        plan(b, OPT)
    c["温控箱"][0].update(温区="冷冻", 适用车温区="2~8℃", 随车占位="单层上托", 随车单价元="23.45")
    c["报价"][0]["附加费元"] = "10.01"
    result = plan(b, OPT)
    (t,) = result["trips"]
    assert result["cartons"] == 100 and t["boxes"] == {"T01": 1} and t["cost"] == "1113.46"
    units = [u for p in t["placements"] for u in p["placements"]]
    assert sum(not u["placements"] for u in units) == 96


def test_multi_carrier_and_models():
    b = fixture([1, 2], 1)
    c = b["catalog"]
    c["车辆"].append(dict(c["车辆"][0], 车型="V02", 托位="2"))
    c["报价"].append(dict(c["报价"][0], 报价编号="Q2", 供应商="C02", 规格="V02", 基价元="1100.00"))
    r = plan(b, OPT)
    assert r["total"] == "2200.00"
    r = plan(b, OPT.model_copy(update={"multi_supplier": True}))
    assert r["total"] == "2100.00"
    assert {t["vehicle"] for t in r["trips"]} == {"V01", "V02"}
    other = deepcopy(b)
    other["confirmed"] = False
    with pytest.raises(HTTPException, match="锁定"):
        plan(other, OPT)


def test_non_contiguous_and_legacy_snapshot():
    b = fixture([1, 1, 1], 2)
    for r, city in zip(b["lines"], "ABC", strict=True):
        r["城市"] = city
    q = b["catalog"]["报价"][0]
    del q["附加费元"]
    q["城市组合"] = "C,A"
    b["catalog"]["报价"].append(dict(q, 报价编号="Q2", 城市组合="B"))
    assert plan(b, OPT)["total"] == "2080.00"


def test_insulation_choice_cannot_prove_split():
    b = fixture([2], 1)
    c = b["catalog"]
    c["产品"] = examples()["产品"]
    c["车辆"][0]["温区"] = "室温"
    c["温控箱"][0].update(
        长mm="1200", 宽mm="1000", 适用车温区="室温", 随车占位="单层上托", 随车单价元="1"
    )
    with pytest.raises(HTTPException, match="无法证明"):
        plan(b, OPT.model_copy(update={"zone": "室温"}))


def test_province_and_no_cross_sku_support():
    b = fixture([1, 1])
    b["lines"][1]["省份"] = "浙江省"
    assert len(plan(b, OPT)["trips"]) == 2
    b["lines"][1].update(省份="江苏省", 物料编码="B", 收货点="0")
    products = b["catalog"]["产品"]
    products[0]["最大层数"] = "2"
    products.append(dict(products[0], 物料编码="B"))
    assert len(plan(b, OPT)["trips"][0]["placements"]) == 2
    products[0]["可承载物料"] = "B"
    assert len(plan(b, OPT)["trips"][0]["placements"]) == 1
