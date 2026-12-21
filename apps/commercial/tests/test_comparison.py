from copy import deepcopy

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from commercial.application import create_app
from commercial.catalog import normalize
from commercial.comparison import compare
from commercial.planning import Options
from commercial.samples import catalog

OPT = Options(pallet="P01", zone="2~8℃")


def batch():
    c = catalog()
    line = dict(
        Site="A",
        原单号="001",
        温区="2~8℃",
        物料编码="DEMO-01",
        数量="2",
        城市="苏州",
        收货点="S01",
        物理仓="示例仓",
        省份="江苏省",
    )
    return dict(confirmed=True, catalog=c, lines=[line])


def test_price_before_eta_and_regional_default():
    b = batch()
    c = b["catalog"]
    for q in c["报价"]:
        q["基价元"] = "2080.00" if q["方式"] == "冷链车" else "2200.00"
    before = deepcopy(b)
    r = compare(b, OPT)
    assert r["best"] == ["冷链车"] and r["difference"] == "120.00"
    assert r["truck"]["hours"] == 72 and r["box"]["hours"] == 24
    assert b == before
    c["时效"] = []
    assert compare(b, OPT)["best"] == ["冷链车"]
    for q in c["报价"]:
        if q["供应商"] == "C02":
            q["基价元"] = "5.00"
    r = compare(b, OPT)
    assert r["defaults"] == {"江苏省": "C01"}
    assert r["best"] == ["冷链车", "温控箱"] and r["difference"] == "0.00"
    assert r["truck"]["trips"][0]["carrier"] == "C02"
    assert r["box"]["orders"][0]["carrier"] == "C02"
    assert len(r["truck"]["offers"]) == 2


def test_missing_information_does_not_produce_zero():
    b = batch()
    c = b["catalog"]
    c["车辆"] = []
    r = compare(b, OPT)
    assert r["best"] == ["温控箱"] and r["difference"] is None and r["truck"]["error"]
    c["报价"] = []
    r = compare(b, OPT)
    assert r["best"] == [] and r["box"]["total"] is None and r["difference"] is None
    b["confirmed"] = False
    with pytest.raises(HTTPException, match="锁定"):
        compare(b, OPT)


def test_inner_mapping_and_old_catalog():
    b = batch()
    p = b["catalog"]["产品"][0]
    p.pop("零担装箱方式")
    p.update(每箱内包装数="40", 内长mm="50", 内宽mm="50", 内高mm="50", 内重g="10")
    assert compare(b, OPT)["box"]["orders"][0]["detail"][0]["pieces"] == 2
    p["零担装箱方式"] = "拆箱"
    r = compare(b, OPT)
    assert r["cartons"] == r["truck"]["cartons"] == 2
    items = [u for box in r["box"]["orders"][0]["boxes"] for u in box["placements"]]
    assert {u["instance_id"] for u in items} == {
        f"L1-{i}.{j}" for i in (1, 2) for j in range(1, 41)
    }
    p["内重g"] = ""
    assert "内重g" in compare(b, OPT)["box"]["orders"][0]["error"]
    with pytest.raises(HTTPException, match="内重g"):
        normalize(b["catalog"])


def test_assorted_sizes_and_decimal():
    b = batch()
    b["lines"][0]["数量"] = "3"
    c = b["catalog"]
    c["温控箱"].append(dict(c["温控箱"][1], 箱型="T03", 内高mm="250"))
    c["报价"] = [q for q in c["报价"] if q["方式"] == "冷链车"]
    q = c["报价"][0]
    for spec, price in [("T02", "9.11"), ("T03", "6.21")]:
        c["报价"].append(
            dict(q, 规格=spec, 城市组合="苏州", 方式="温控箱", 基价元=price, 附加费元="0.01")
        )
    r = compare(b, OPT)
    assert r["box"]["total"] == "15.34"
    assert {x["spec"] for x in r["box"]["orders"][0]["boxes"]} == {"T02", "T03"}


def test_no_cross_order_boxes_and_incomplete_city_quote():
    b = batch()
    b["lines"][0]["数量"] = "1"
    b["lines"].append(dict(b["lines"][0], Site="B"))
    r = compare(b, OPT)
    assert r["box"]["total"] == "76.00" and len(r["box"]["orders"]) == 2
    b["lines"][1]["城市"] = "南京"
    c = b["catalog"]
    c["报价"] = [q for q in c["报价"] if q["城市组合"] != "南京"]
    r = compare(b, OPT)
    assert r["box"]["total"] is None and r["best"] == ["冷链车"] and r["difference"] is None
    c["报价"] = [q for q in c["报价"] if "," not in q["城市组合"]]
    assert compare(b, OPT)["best"] == []


def test_sample_comparison_uses_only_isolated_snapshot(tmp_path):
    client = TestClient(create_app(tmp_path), base_url="http://testserver/api/v1/")
    live = client.get("workspace").json()
    params = {
        "sample_id": client.post("sample", headers={"X-Commercial-Token": live["token"]}).json()[
            "id"
        ]
    }
    sample = client.get("workspace", params=params).json()
    url = "batches/" + sample["history"][0]["id"] + "/compare"
    headers = {"X-Commercial-Token": sample["token"]}
    assert client.post(url, json=OPT.model_dump(), params=params).status_code == 403
    r = (
        client.post(url, json=OPT.model_dump(), params=params, headers=headers)
        .raise_for_status()
        .json()
    )
    assert r["truck"]["total"] == "1160.00" and r["box"]["total"] == "1254.00"
    assert client.get("workspace").json() == live
