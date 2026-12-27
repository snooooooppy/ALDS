import io
import json

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from commercial.application import create_app
from commercial.intake import page_rows
from commercial.ocr_details import parse, route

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
        row.update(核对="是", 核对版本="1")
    first["lines"][1].update(
        数量="2", 单位="箱", 原文="altered", 修订原因="原件确认两箱", 修订确认="是"
    )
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
    a.update(核对="是", 核对版本="2")
    b.update(
        核对="是",
        单位="箱",
        数量="3",
        Site="C",
        核对版本="2",
        修订原因="核实发货仓及外箱",
        修订确认="是",
    )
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
    line.update(物料编码="DEMO-01", 核对="是", 核对版本="1", 数量="6")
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
    line = dict(src["lines"][0], 核对="是", 核对版本="2", 合计箱数="12", 原文="替换")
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


def source_case(tmp_path, sku="DEMO-01"):
    c, m = session(tmp_path)
    for code in ("B", "C", "D"):
        m["tables"]["产品"].append(dict(m["tables"]["产品"][0], 物料编码=code))
    m = c.put(API + "/masters", json=m).raise_for_status().json()
    raw = dict(
        页码=1,
        Site="A",
        客户="示例客户甲",
        完整地址="苏州市示例路1号",
        原单号="001",
        批号="X",
        物料编码=sku,
        数量=6,
        单位="箱",
    )
    src = upload(c, "source.json", json.dumps([raw])).raise_for_status().json()
    line = dict(src["lines"][0], 核对="是", 核对版本="2")
    draft = dict(
        name="P91",
        period="上午",
        date="2026-12-22",
        sources=[src["id"]],
        catalog_version=2,
        lines=[line],
    )
    return c, m, draft


def test_ordinary_source_cannot_double_even_if_split_or_acknowledged(tmp_path):
    c, _, d = source_case(tmp_path)
    a = d["lines"][0]
    for qty in ("6", "3"):
        d["lines"] = [dict(a, 数量=qty, 修订原因="确认", 修订确认="是")] * 2
        assert c.post(API + "/batches?confirm=true", json=d).status_code == 422
        saved = c.post(API + "/batches", json=d).raise_for_status().json()
        assert all("重复" in r["问题"] for r in saved["lines"])


def test_change_ordinary_line_requires_audit(tmp_path):
    c, _, d = source_case(tmp_path)
    a = d["lines"][0]
    url = API + "/batches?confirm=true"
    a.update(数量="12", 原文="12", 修订时间="伪造")
    assert c.post(url, json=d).status_code == 422
    a.update(修订原因="核对原件后更正识别错误")
    assert c.post(url, json=d).status_code == 422
    a.update(修订确认="是")
    saved = c.post(url, json=d).raise_for_status().json()
    row = saved["lines"][0]
    assert row["修订时间"] and row["修订时间"] != "伪造"
    assert row["修订原因"] == a["修订原因"] and "6" in row["修订差异"] and "12" in row["修订差异"]
    assert c.get(API + "/batches/" + saved["id"]).json() == saved


def test_summary_requires_exact_set_and_same_order(tmp_path):
    c, _, d = source_case(tmp_path, "DEMO-01、B、C")
    line = d["lines"][0]
    url = API + "/batches?confirm=true"
    for codes in [("DEMO-01", "B"), ("DEMO-01", "B", "D"), ("DEMO-01", "B", "C")]:
        d["lines"] = [
            dict(
                line,
                物料编码=k,
                数量=str(6 // len(codes)),
                修订原因="核对",
                修订确认="是",
                人工物料清单="DEMO-01,B,D",
            )
            for k in codes
        ]
        if "C" not in codes:
            assert c.post(url, json=d).status_code == 422
    d["lines"][0]["原单号"] = "002"
    assert c.post(url, json=d).status_code == 422
    d["lines"][0]["原单号"] = "001"
    assert c.post(url, json=d).raise_for_status().json()["confirmed"]


def test_ambiguous_summary_needs_explicit_list(tmp_path):
    c, _, d = source_case(tmp_path, "汇总")
    d["lines"] = [dict(d["lines"][0], 物料编码=k, 数量="3") for k in ("B", "C")]
    url = API + "/batches?confirm=true"
    assert c.post(url, json=d).status_code == 422
    for row in d["lines"]:
        row.update(人工物料清单="B,D", 修订原因="原件复核", 修订确认="是")
    assert c.post(url, json=d).status_code == 422
    for row in d["lines"]:
        row["人工物料清单"] = "B,C"
    assert c.post(url, json=d).raise_for_status().json()["confirmed"]


def test_new_version_cannot_reuse_old_review(tmp_path):
    c, m, d = source_case(tmp_path)
    saved = c.post(API + "/batches", json=d).raise_for_status().json()
    url = API + "/batches?key=" + saved["id"]
    c.put(API + "/masters", json=m).raise_for_status()
    saved["catalog_version"] = 3
    assert c.post(url + "&confirm=true", json=saved).status_code in (409, 422)
    updated = c.post(url, json=saved).raise_for_status().json()
    assert updated["lines"][0]["核对"] == "" and not updated["groups"]
    updated["lines"][0].update(核对="是", 核对版本="3")
    assert c.post(url + "&confirm=true", json=updated).raise_for_status().json()["confirmed"]


def test_partial_ocr_cannot_drop_recognized_products(tmp_path):
    c, _, draft = source_case(tmp_path, "DEMO-01、B、？")
    draft["lines"] = [
        dict(
            draft["lines"][0],
            物料编码=code,
            数量="3",
            人工物料清单="B,C",
            修订原因="原件复核",
            修订确认="是",
        )
        for code in ("B", "C")
    ]
    res = c.post(API + "/batches?confirm=true", json=draft)
    assert res.status_code == 422 and "DEMO-01" in res.json()["detail"]


def test_missing_review_version_and_immutable_source_identity(tmp_path):
    c, _, draft = source_case(tmp_path)
    row = draft["lines"][0]
    url = API + "/batches?confirm=true"
    row.pop("核对版本")
    assert c.post(url, json=draft).status_code == 422
    row.update(核对版本="2", 原始数量="12", 数量="12", 提示="汇总", 修订差异="无")
    assert c.post(url, json=draft).status_code == 422
    row.update(数量="6", 物料编码="B")
    assert c.post(url, json=draft).status_code == 422
    row.update(物料编码="DEMO-01", 单位="完整外箱")
    assert c.post(url, json=draft).raise_for_status().json()["confirmed"]


def test_file_limit_and_saved_sources_cannot_be_detached(tmp_path):
    c, _ = session(tmp_path)
    limit = c.get(API + "/workspace").json()["max_sources"]
    assert limit == 100
    draft = sample(c)
    sources = draft["sources"]
    for i in range(1, limit):
        src = (
            upload(c, f"{i}.json", json.dumps([{"页码": 1, "原单号": str(i)}]))
            .raise_for_status()
            .json()
        )
        sources.append(src["id"])
        draft["lines"].extend(src["lines"])
    url = API + "/batches"
    saved = c.post(url, json=draft).raise_for_status().json()
    assert c.post(url, json=dict(draft, sources=sources + ["new"])).status_code == 422
    result = c.post(
        url + "?key=" + saved["id"],
        json=dict(saved, sources=sources[:-1], lines=saved["lines"][:-1]),
    )
    assert result.status_code == 422 and "原文件不可移除" in result.json()["detail"]
    assert c.get(url + "/" + saved["id"]).json() == saved


def test_pdf_continuations_do_not_replace_material_identity():
    first = "Site: A 原单号: 1 客户: 甲 完整地址: 示例路 批号: T1 物料编码: DEMO-01"
    for conflict in (
        "原单号: 2 批号: T2",
        "批号: T2",
        "Site: B",
        "客户: 乙",
        "完整地址: 另一条路",
        "原单号: 2\n",
    ):
        text = first + "\n" + conflict + " 数量: 2 单位: 箱"
        material, other = page_rows(text, 1)
        assert (material["原单号"], material["物料编码"], material["批号"]) == (
            "1",
            "DEMO-01",
            "T1",
        )
        assert material["数量"] == other["物料编码"] == ""
        assert other["数量"] == "2" and other["位置"] != material["位置"]
        assert material["原文"] == other["原文"] == text
    (joined,) = page_rows(first + "\n原单号: 1 批号: T1 数量: 2 单位: 箱", 1)
    assert (joined["物料编码"], joined["数量"], joined["批号"]) == ("DEMO-01", "2", "T1")


@pytest.mark.parametrize(
    "summary",
    ["合计 数量: 7 单位: 箱", "合计数量：7 单位：箱", "总计外箱数：7", "本页合计完整外箱数：7"],
)
def test_pdf_subtotals_never_supply_a_missing_quantity(summary):
    text = (
        "Site: A 原单号: 1 客户: 甲 完整地址: 示例路\n"
        "物料编码: DEMO-01 批号: T1 数量: 2 单位: 箱\n"
        "物料编码: DEMO-01 批号: T2\n"
        f"   {summary}"
    )
    first, second = page_rows(text, 1)
    assert (first["批号"], first["数量"]) == ("T1", "2")
    assert (second["批号"], second["数量"]) == ("T2", "")
    assert second["原文"] == text
    rows, _ = parse(route(1, text, False))
    assert [(r["批号"], r["数量"]) for r in rows] == [("T1", "2"), ("T2", "")]
