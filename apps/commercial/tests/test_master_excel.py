from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from commercial.application import create_app
from commercial.catalog import COLUMNS

API = "/api/v1"


@pytest.fixture
def session(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        state = client.get(API + "/workspace").json()
        client.headers["X-Commercial-Token"] = state["token"]
        book = load_workbook(BytesIO(client.get(API + "/masters/template").content))
        yield client, book, state["masters"]


def upload(c, book):
    stream = BytesIO()
    book.save(stream)
    return c.post(
        API + "/masters/preview?version=1", files={"file": ("模板.xlsx", stream.getvalue())}
    )


def test_plain_template(session):
    c, b, _ = session
    assert set(b.sheetnames) == set(COLUMNS) | {"填写指南", "字段说明"}
    assert {(r[0], r[1]) for r in list(b["字段说明"].values)[1:]} == {
        (k, v) for k, cols in COLUMNS.items() for v in cols
    }
    for s in b:
        assert not s.tables and not s.freeze_panes and not s.data_validations.count
        assert not any(cell.has_style for row in s for cell in row)
    for k, cols in COLUMNS.items():
        assert list(b[k].values) == [tuple(cols)]
    assert upload(c, b).status_code == 422


def test_merge_preview_and_save(session):
    c, b, m = session
    b["供应商"].append(["C01", "调整后的名称"])
    b["供应商"].append(["0002", "新承运商"])
    b["报价"].append(["Q02", "0002", "示例仓", "江苏省", "苏州", "冷链车", "V01", 100, 0])
    preview = upload(c, b).raise_for_status().json()
    assert preview["changes"]["供应商"] == dict(added=1, matched=1)
    assert c.get(API + "/workspace").json()["masters"] == m
    tables = preview["tables"]
    assert tables["产品"] == m["tables"]["产品"]
    assert tables["供应商"][0]["默认省份"] == ""
    assert tables["报价"][-1]["加点费元"] == "0.00"
    assert tables["报价"][-1]["供应商"] == "0002"
    saved = c.put(API + "/masters", json=dict(version=1, tables=tables)).raise_for_status().json()
    assert saved == dict(version=2, tables=tables)
    assert upload(c, b).status_code == 409
    assert c.put(API + "/masters", json=m).status_code == 409


def test_multiple_errors_do_not_change_any_rows(session):
    c, b, m = session
    b["仓库"].append(["Z", "新仓", "上海"])
    b["托盘"].append([])
    b["托盘"].append(["P02", 1000, 900, 180, 150, 10000, 0])
    b["报价"].append(["Q02", "错误供应商", "未知仓", "江苏省", "苏州", "冷链车", "不存在", -5])
    res = upload(c, b)
    assert res.status_code == 422
    for field in [
        "托盘第3行 自重g",
        "托盘第3行 限高",
        "报价第2行 供应商",
        "物理仓",
        "规格",
        "基价元",
    ]:
        assert field in res.json()["detail"]
    assert c.get(API + "/workspace").json()["masters"] == m


def test_conditional_fields(session):
    c, b, m = session
    box = m["tables"]["温控箱"][0]
    quote = m["tables"]["报价"][0]
    box["适用车温区"] = "冷冻"
    quote["加点费元"] = ""
    for kind, row in [("温控箱", box), ("报价", quote)]:
        b[kind].append([row[k] for k in COLUMNS[kind]])
    errors = upload(c, b).json()["detail"]
    assert "随车单价元" in errors and "加点费元" in errors
    b["温控箱"]["L2"] = "单层上托"
    b["温控箱"]["M2"] = 0
    b["报价"]["I2"] = 0
    assert upload(c, b).status_code == 200


@pytest.mark.parametrize(
    ("cell", "value", "error"),
    [
        ("A1", "编号", "表头"),
        ("A3", "C01", "重复"),
        ("B2", "=1+1", "公式"),
        ("A2", None, "请填写供应商"),
    ],
)
def test_partial_workbook_validation(session, cell, value, error):
    c, b, _ = session
    for name in b.sheetnames:
        if name != "供应商":
            del b[name]
    b["供应商"].append(["C01", "测试"])
    assert upload(c, b).status_code == 200
    b["供应商"][cell] = value
    assert error in upload(c, b).json()["detail"]


def test_plain_template_explains_allowed_values_without_dropdowns(session):
    _, book, _ = session
    formats = {(row[0], row[1]): row[3] for row in list(book["字段说明"].values)[1:]}
    assert all("下拉" not in text for text in formats.values())
    assert "拆箱" in formats["产品", "零担装箱方式"]
    for kind in ("报价", "时效"):
        assert "冷链车" in formats[kind, "方式"] and "温控箱" in formats[kind, "方式"]
    assert "单层上托" in formats["温控箱", "随车占位"]
