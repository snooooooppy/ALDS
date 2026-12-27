from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from commercial.application import create_app
from commercial.samples import seed

API = "/api/v1/"
CFG = dict(mode="冷链车", options=dict(zone="2~8℃", pallet="P01"))


def session(path):
    c = TestClient(create_app(path), base_url="http://testserver/api/v1/")
    w = c.get("workspace").raise_for_status().json()
    c.headers["X-Commercial-Token"] = w["token"]
    return c, w


@pytest.fixture()
def setup(tmp_path):
    seed(tmp_path / "commercial.sqlite3")
    c, w = session(tmp_path)
    return c, w, ["batches/" + b["id"] + "/plans" for b in w["history"]]


def calculate(c, url, **changes):
    return c.post(url + "/preview", json={**CFG, **changes}).raise_for_status().json()


def save(c, url, preview, reviewed=True):
    return (
        c.post(
            url,
            json=dict(
                name="方案", reviewed=reviewed, config=preview["config"], digest=preview["digest"]
            ),
        )
        .raise_for_status()
        .json()
    )


def workbook(c, url):
    return load_workbook(BytesIO(c.get(url).raise_for_status().content))


def test_revisions_restart_and_latest(setup, tmp_path):
    c, w, urls = setup
    url = urls[0]
    assert c.get(url).raise_for_status().json() == []
    assert c.get(url + "/1").status_code == 404
    original = save(c, url, calculate(c, url), False)
    assert c.get(url + "/1/xlsx").status_code == 422
    updated = calculate(c, url, parent=1, actual={"1:S01": 3}, delta="-10.50", reason="折扣")
    assert updated["total"] == "1149.50"
    assert len(updated["selected"]["trips"][0]["placements"]) == 9
    forged = dict(updated["config"], delta="1.50")
    assert (
        c.post(
            url, json=dict(name="无效", reviewed=True, config=forged, digest=updated["digest"])
        ).status_code
        == 422
    )
    saved = save(c, url, updated)
    assert saved["version"] == 2
    m = w["masters"]
    m["tables"]["报价"][0]["基价元"] = "1001.00"
    c.put("masters", json=m).raise_for_status()
    c, _ = session(tmp_path)
    assert c.get(url + "/1").json() == original
    assert c.get(url + "/2").json() == saved
    assert calculate(c, url)["total"] == "1160.00"
    assert calculate(c, url, catalog_version=-1)["total"] == "1161.00"
    assert c.get(urls[1] + "/2").status_code == 404
    assert [v["version"] for v in c.get(url).json()] == [2, 1]


def test_export_split_and_carrier_fields(setup):
    c, _, urls = setup
    url = urls[2]
    assert c.post(url + "/preview", json=CFG).status_code == 422
    save(c, url, calculate(c, url, options=dict(CFG["options"], approved=[1])))
    wb = workbook(c, url + "/1/xlsx")
    rows = list(wb.worksheets[0].values)[1:]
    assert sum(r[13] for r in rows) == 104 and len({r[10] for r in rows}) == 2
    assert {r[3] for r in rows} == {"301"}
    carrier = workbook(c, url + "/1/xlsx?carrier=C02")
    assert carrier.sheetnames == ["供应商约车表"]
    header, *body = list(carrier.active.values)
    assert header[-3:] == ("温度计编号", "车牌号", "业务编号")
    assert sum(r[7] for r in body) == 2 and sum(r[15] for r in body) == 13
    assert not set(header) & {"物料编码", "费用", "批号", "原单号"}
    assert c.get(url + "/1/xlsx?carrier=C01").status_code == 422


def test_actual_and_move(setup):
    c, _, urls = setup
    url = urls[0]
    p = calculate(c, url, actual={"1:S01": 3}, carriers={"1": "C02"}, vehicles={"1": "V01"})
    assert p["total"] == "1260.00"
    save(c, url, p)
    wb = workbook(c, url + "/1/xlsx")
    assert list(wb["仓库复核"].values)[1][2:] == (2, 3, 1)
    ext = workbook(c, url + "/1/xlsx?carrier=C02")
    assert sum(r[7] for r in list(ext.active.values)[1:]) == 1
    unit = p["selected"]["assignments"][0]["key"]
    moved = calculate(c, url, moves={unit: 2})
    assert len(moved["selected"]["trips"]) == 2 and moved["total"] != "1260.00"
    for changes in [
        dict(delta="5"),
        dict(delta="-5000", reason="负数"),
        dict(actual={"1:S01": 1}),
        dict(actual={"1:S02": 14}),
        dict(vehicles={"1": "无"}),
        dict(carriers={"1": "无"}),
        dict(moves={"fake": 1}),
    ]:
        assert c.post(url + "/preview", json={**CFG, **changes}).status_code == 422


def test_four_stops_or_unconfirmed_blocked(setup):
    c, _, urls = setup
    assert c.post(urls[3] + "/preview", json=CFG).status_code == 422
    url = urls[1]
    items = calculate(c, url)["selected"]["assignments"]
    r = c.post(url + "/preview", json=dict(CFG, moves={a["key"]: 1 for a in items}))
    assert r.status_code == 422 and "三个停靠点" in r.text


def test_parcels_private_files_and_inner_conservation(setup):
    c, _, urls = setup
    url = urls[1]
    p = calculate(c, url, mode="温控箱", carriers={"4": "C01"})
    save(c, url, p)
    rows = list(workbook(c, url + "/1/xlsx").active.values)[1:]
    assert sum(r[13] for r in rows) == 28 and rows[-1][14:] == (40, "内包装")
    a = list(workbook(c, url + "/1/xlsx?carrier=C01").active.values)[1:]
    b = list(workbook(c, url + "/1/xlsx?carrier=C02").active.values)[1:]
    assert {r[13] for r in a} == {"S04"}
    assert {r[13] for r in b} == {"S01", "S02", "S03"}


def test_grouped_insulation_review_and_exports(setup):
    import json

    c, w, _ = setup
    rows = [
        dict(
            页码=1,
            行号=i,
            Site="A",
            原单号="F01",
            批号="LOT1",
            物料编码="DEMO-02",
            客户="示例客户甲",
            完整地址="苏州市示例路1号",
            单位="箱",
            数量=1,
        )
        for i in range(1, 5)
    ]
    src = (
        c.post("sources", files={"file": ("frozen.json", json.dumps(rows))})
        .raise_for_status()
        .json()
    )
    version = w["masters"]["version"]
    batch = (
        c.post(
            "batches?confirm=true",
            json=dict(
                name="同批分行",
                date="2026-12-22",
                period="上午",
                catalog_version=version,
                sources=[src["id"]],
                lines=[dict(r, 核对="是", 核对版本=str(version)) for r in src["lines"]],
            ),
        )
        .raise_for_status()
        .json()
    )
    url = "batches/" + batch["id"] + "/plans"
    data = calculate(c, url, actual={"1:S01": 1})
    assert data["baseline"]["total"] == data["total"] == "875.00"
    assert data["selected"]["trips"][0]["boxes"] == {"T01": 1}
    assert data["rule"] == "P9.2"
    saved = save(c, url, data)
    assert c.get(url + "/1").json() == saved
    sheet = workbook(c, url + "/1/xlsx")["内部原单核对表"]
    details = list(sheet.values)[1:]
    assert sorted((r[1], r[6], r[7], r[13]) for r in details) == [
        (i, "frozen.json", f"第1页 第{i}行", 1) for i in range(1, 5)
    ]
    booking = workbook(c, url + "/1/xlsx?carrier=C02")
    assert list(booking.active.values)[1][16] == "T01 × 1"
