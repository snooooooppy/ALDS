import io
import json

from fastapi.testclient import TestClient
from openpyxl import Workbook

from commercial.application import create_app
from commercial.intake import page_rows

API = "/api/v1"


def session(path):
    client = TestClient(create_app(path))
    state = client.get(API + "/workspace").raise_for_status().json()
    client.headers["X-Commercial-Token"] = state["token"]
    return client, state["masters"]


def upload(c, filename, data):
    return c.post(API + "/sources", files={"file": (filename, data)})


def sample(c):
    data = c.get(API + "/template?sample=true").content
    result = upload(c, "原单.xlsx", data).raise_for_status().json()
    assert c.get(API + "/sources/" + result["id"]).content == data
    return dict(
        name="同仓跨市",
        date="2026-12-22",
        period="上午",
        lines=result["lines"],
        sources=[result["id"]],
        catalog_version=1,
    )


def test_confirmation_and_snapshot(tmp_path):
    c, m = session(tmp_path)
    draft = sample(c)
    assert c.post(API + "/batches?confirm=true", json=draft).status_code == 422
    first = c.post(API + "/batches", json=draft).raise_for_status().json()
    assert "外箱" in first["lines"][1]["问题"]
    assert "第3行" in first["lines"][1]["位置"]
    url = API + "/batches?key=" + first["id"]
    assert c.post(url, json=draft).status_code == 409
    for row in first["lines"]:
        row["核对"] = "是"
    first["lines"][1].update(数量="2", 单位="箱", 原文="altered")
    final = c.post(url + "&confirm=true", json=first).raise_for_status().json()
    assert final["groups"][0]["lines"] == [1, 2]
    assert "164" in final["lines"][1]["原文"]
    assert c.post(url, json=final).status_code == 409
    m["tables"]["报价"][0]["基价元"] = "1234.50"
    c.put(API + "/masters", json=m).raise_for_status()
    assert c.put(API + "/masters", json=m).status_code == 409
    new, m2 = session(tmp_path)
    assert m2["tables"]["报价"][0]["基价元"] == "1234.50"
    snapshot = new.get(API + "/batches/" + first["id"]).json()
    assert snapshot == final and final["catalog"]["报价"][0]["基价元"] == "1000.00"
    assert (
        new.get(API + "/batches/" + first["id"] + "?revision=1").json()["lines"][1]["单位"] == "盒"
    )
    later = {**draft, "period": "下午", "catalog_version": 2}
    assert new.post(API + "/batches", json=later).json()["id"] != first["id"]


def test_boundaries(tmp_path):
    c, m = session(tmp_path)
    tables = m["tables"]
    tables["仓库"].append({"Site": "C", "物理仓": "第二仓", "发货城市": "苏州"})
    tables["收货点"].append(
        {"收货点": "S03", "客户": "甲", "完整地址": "杭州路", "城市": "杭州", "省份": "浙江省"}
    )
    c.put(API + "/masters", json=m).raise_for_status()
    draft = sample(c)
    draft.update(catalog_version=2)
    a, b = draft["lines"]
    a["核对"] = "是"
    b.update(核对="是", 单位="箱", 数量="3", Site="C")
    draft["lines"].append(dict(a, ref="", 客户="甲", 完整地址="杭州路", 原单号="002"))
    assert len(c.post(API + "/batches?confirm=true", json=draft).json()["groups"]) == 3
    for changes in [
        {"数量": "2.5"},
        {"数量": "0"},
        {"单位": "盒"},
        {"客户": "未匹配"},
        {"物料编码": "A+B"},
        {"Site": "无"},
        {"核对": ""},
    ]:
        bad = dict(draft, lines=[dict(a, **changes), b])
        assert c.post(API + "/batches?confirm=true", json=bad).status_code == 422
    assert c.post(API + "/batches", json=dict(draft, lines=[a])).status_code == 422
    assert (
        c.post(
            API + "/batches", json=draft, headers={"Origin": "https://other.invalid"}
        ).status_code
        == 403
    )


def test_ocr_and_sheet_traceability(tmp_path):
    c, _ = session(tmp_path)
    source = json.dumps([{"页码": 3, "行号": 7, "公司": "示例", "数量": 164, "单位": "盒"}])
    line = upload(c, "a.json", source).json()["lines"][0]
    assert line["位置"] == "第3页 第7行" and line["客户"] == "示例"
    lines = page_rows("客户：示例\n物料编码：A 数量：2 单位：箱\n物料编码：B 数量：12 单位：盒", 1)
    assert len(lines) == 2 and lines[1]["物料编码"] == "B" and lines[1]["单位"] == "盒"
    assert page_rows("无法匹配", 2)[0]["原文"] == "无法匹配"
    wb = Workbook()
    wb.active.append(["物料编码", "数量"])
    wb.active.append([])
    wb.active.append(["SKU", "=1+2"])
    data = io.BytesIO()
    wb.save(data)
    row = upload(c, "test.xlsx", data.getvalue()).json()["lines"][0]
    assert row["数量"] == "=1+2" and "第3行" in row["位置"]
    assert upload(c, "bad.xlsx", b"broken").status_code == 422


def test_total_quantity_cannot_be_used_for_one_product(tmp_path):
    c, _ = session(tmp_path)
    row = {
        "页码": 1,
        "物料编码": "DEMO-01、B",
        "Site": "A",
        "客户": "示例客户甲",
        "完整地址": "苏州市示例路1号",
        "原单号": "002",
        "批号": "A",
        "数量": 6,
        "单位": "箱",
    }
    result = upload(c, "ocr.json", json.dumps([row])).json()
    line = result["lines"][0]
    assert line["数量"] == "" and "6" in line["原文"]
    line.update(物料编码="DEMO-01", 核对="是", 数量="6")
    body = dict(
        name="汇总",
        date="2026-12-22",
        period="上午",
        lines=[line],
        sources=[result["id"]],
        catalog_version=1,
    )
    assert c.post(API + "/batches?confirm=true", json=body).status_code == 422


def test_source_total_survives_partial_corrections_and_cannot_be_spoofed(tmp_path):
    c, m = session(tmp_path)
    m["tables"]["产品"].append(dict(m["tables"]["产品"][0], 物料编码="B"))
    c.put(API + "/masters", json=m).raise_for_status()
    row = dict(
        页码=1,
        Site="A",
        客户="示例客户甲",
        完整地址="苏州市示例路1号",
        原单号="001",
        批号="合成",
        物料编码="DEMO-01、B",
        数量=6,
        单位="箱",
    )
    src = upload(c, "summary.json", json.dumps([row])).raise_for_status().json()
    line = dict(src["lines"][0], 核对="是", 合计箱数="12", 原文="替换")
    draft = dict(
        name="D02",
        date="2026-12-22",
        period="上午",
        catalog_version=2,
        sources=[src["id"]],
        lines=[dict(line, 物料编码=k, 数量="6") for k in ["DEMO-01", "B"]],
    )
    saved = c.post(API + "/batches", json=draft).raise_for_status().json()
    assert not saved["groups"] and all("6 箱" in r["问题"] for r in saved["lines"])
    target = API + "/batches?confirm=true&key=" + saved["id"]
    for num in ("6", "2"):
        for detail in saved["lines"]:
            detail["数量"] = num
        assert c.post(target, json=saved).status_code == 422
    saved["lines"][1]["数量"] = "4"
    assert c.post(target, json=saved).raise_for_status().json()["confirmed"]


def test_old_summary_sources_only_reconcile_explicit_cartons():
    from commercial.intake import source_total

    raw = "物料编码：A、B 数量：6 单位：箱"
    assert source_total(dict(文件="旧版.PDF", 位置="第2页 第1行", 原文=raw)) == "6"
    assert source_total(dict(文件="旧版.xlsx", 原文=json.dumps({"完整外箱数": 6}))) == "6"
    assert source_total(dict(文件="旧版.json", 原文=json.dumps({"数量": 164, "单位": "盒"}))) == ""
