"""从订单核对到整票测算及确认写入的包装尺寸边界。"""

from io import BytesIO
from typing import Any

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from .test_simulations import _order_csv, _order_row, _path_order_id

ORDERS = "/api/v1/orders"
EDIT = ORDERS + "/dimensions"
MASTER = "/api/v1/master"
RUN = "/api/v1/simulations"
MISSING = "CN04-IBI362020"
NEW = "000TEMP"
SIZE = {"length_mm": "120.25", "width_mm": "50", "height_mm": "30"}
PARAMS = {"parameters": {"suppliers": ["中集冷云"]}}


def _import(client: TestClient, *saps: str) -> dict[str, Any]:
    rows = []
    for index, sap in enumerate(saps):
        row = _order_row("P1" if index < 2 else "P2", "01", "1")
        row.update(药物SAP编码=sap, 医院所在城市="上海市")
        rows.append(row)
    client.post(
        ORDERS + "/import", files={"file": ("发运.csv", _order_csv(rows), "text/csv")}
    ).raise_for_status()
    return client.get(ORDERS).raise_for_status().json()


def _request(
    state: dict[str, Any], sap: str = MISSING, action: str = "temporary"
) -> dict[str, Any]:
    data = {k: state[k] for k in ("revision", "product_version")}
    data.update(sap_code=sap, action=action)
    if action == "temporary":
        data["dimensions"] = SIZE.copy()
    return data


def test_temporary_size_includes_all_sibling_lines_and_traces_internal_export(
    client: TestClient,
) -> None:
    master = client.get(MASTER).json()
    original = _import(client, "CN03-302003", MISSING, MISSING)
    (item,) = original["dimension_items"]
    assert item["line_numbers"] == [3, 4] and item["ticket_count"] == 2 and item["known"]
    assert client.post(RUN, json=PARAMS).status_code == 422
    saved = client.put(EDIT, json=_request(original)).raise_for_status().json()
    assert saved["dimension_items"][0]["temporary"]
    assert saved["rows"] == original["rows"] and saved["revision"] > original["revision"]
    assert client.put(EDIT, json=_request(original)).status_code == 409
    assert client.get(MASTER).json()["revision"] == master["revision"]
    assert client.get(MASTER + "/logs").json()["total"] == 0
    body = {"origin": "苏州", "suppliers": ["中集冷云"], "rows": saved["rows"]}
    assert client.post("/api/v1/datasets/review", json=body).raise_for_status().json() == []
    assert client.post("/api/v1/datasets/validate").raise_for_status().json() == []
    run = client.post(RUN, json=PARAMS).raise_for_status().json()
    assert [len(r["rows"]) for r in run["orders"]] == [2, 1]
    assert [r["temporary_dimensions"] for o in run["orders"] for r in o["rows"]] == [
        None,
        SIZE,
        SIZE,
    ]
    assert all(r["status"]["complete"] for r in run["orders"])
    sid = RUN + "/" + run["simulation_id"]
    path = sid + "/orders/" + _path_order_id(run["orders"][0]["order_id"])
    client.post(path + "/recalculate?confirm_reset=true&revision=0").raise_for_status()
    assert client.post(sid + "/commit").raise_for_status().json()["valid"]
    book = load_workbook(
        BytesIO(client.get(sid + "/exports/simulation").raise_for_status().content)
    )
    traced = [r for r in book["异常内容"].values if r[2] == "已临时补录"]
    assert [r[11] for r in traced] == [3, 4]
    assert all(
        "120.25 × 50 × 30" in r[7] and r[12] == MISSING and r[14] == "已发运" for r in traced
    )
    client.put(EDIT, json=_request(saved, action="clear")).raise_for_status()
    assert client.get(sid).json()["expired"]
    assert client.post(RUN, json=PARAMS).status_code == 422


def test_batch_and_packaging_unit_isolation(client: TestClient) -> None:
    state = _import(client, NEW, NEW)
    assert not state["dimension_items"][0]["known"]
    saved = client.put(EDIT, json=_request(state, NEW)).raise_for_status().json()
    result = client.post(RUN, json=PARAMS).raise_for_status().json()
    assert result["orders"][0]["status"]["complete"]
    saved["rows"][1]["qty"] = 2
    updated = client.put(ORDERS, json={"rows": saved["rows"], "revision": saved["revision"]}).json()
    assert updated["dimension_items"][0]["temporary"]
    updated["rows"][1]["unit"] = "瓶"
    changed = client.put(
        ORDERS, json={"rows": updated["rows"], "revision": updated["revision"]}
    ).json()
    assert (
        changed["dimension_items"][0]["conflict"] and not changed["dimension_items"][0]["temporary"]
    )
    assert client.put(EDIT, json=_request(changed, NEW)).json()["code"] == "UNIT_CONFLICT"
    state = _import(client, NEW)
    client.put(EDIT, json=_request(state, NEW)).raise_for_status()
    assert not _import(client, NEW)["dimension_items"][0]["temporary"]


@pytest.mark.parametrize("sap", [MISSING, NEW])
def test_publish_only_confirmed_size_and_audit(client: TestClient, sap: str) -> None:
    state = _import(client, sap)
    assert client.put(EDIT, json=_request(state, sap, "publish")).status_code == 422
    saved = client.put(EDIT, json=_request(state, sap)).raise_for_status().json()
    request = _request(saved, sap, "publish")
    if sap == NEW:
        assert client.put(EDIT, json=request).status_code == 422
        request.update(name="新增物料", temperature="15-25℃")
    response = client.put(EDIT, json=request).raise_for_status().json()
    assert response["dimension_items"] == []
    assert response["product_version"] == state["product_version"] + 1
    (event,) = client.get(MASTER + "/logs").json()["items"]
    assert event["source"] == "order_dimensions"
    assert event["action"] == ("create" if sap == NEW else "update")
    assert event["business_key"] == sap and event["after"].items() >= SIZE.items()
    if sap == NEW:
        assert event["after"]["temperature"] == "15-25℃"
    else:
        assert event["after"]["name"] == event["before"]["name"]
    assert _import(client, sap)["dimension_items"] == []


def test_reject_invalid_size_existing_product_and_stale_snapshot(client: TestClient) -> None:
    state = _import(client, MISSING, "CN03-302003")
    for v in ("NaN", "0", "-1", "100001", "1.234", "1e2", ""):
        request = _request(state)
        request["dimensions"]["height_mm"] = v
        assert client.put(EDIT, json=request).status_code == 422
    assert client.put(EDIT, json=_request(state, "CN03-302003")).json()["code"] == "SIZE_EXISTS"
    assert client.put(EDIT, json=_request(state, NEW)).json()["code"] == "UNKNOWN_PRODUCT"
    assert (
        client.put(EDIT, json=_request(state), headers={"X-ALDS-Workspace": "other"}).status_code
        == 409
    )
    assert client.get(ORDERS).json() == state
    data = client.get(MASTER).json()
    data["data"]["pv"][0]["length_mm"] = "12"
    client.put(MASTER, json=data).raise_for_status()
    assert client.put(EDIT, json=_request(state)).json()["code"] == "STALE_DATA"


def test_completed_master_retires_temporary_size_permanently(client: TestClient) -> None:
    state = _import(client, MISSING)
    client.put(EDIT, json=_request(state)).raise_for_status()
    data = client.get(MASTER).json()
    product = next(p for p in data["data"]["pv"] if p["sap_code"] == MISSING)
    product.update(SIZE, length_mm="65")
    updated = client.put(MASTER, json=data).raise_for_status().json()
    assert not client.get(ORDERS).json()["dimension_items"]
    run = client.post(RUN, json=PARAMS).raise_for_status().json()
    assert run["orders"][0]["rows"][0]["temporary_dimensions"] is None
    product = next(p for p in updated["data"]["pv"] if p["sap_code"] == MISSING)
    product["height_mm"] = ""
    client.put(MASTER, json=updated).raise_for_status()
    (missing,) = client.get(ORDERS).json()["dimension_items"]
    assert not missing["temporary"]
    assert missing["length_mm"] == "65" and missing["height_mm"] == ""
    assert client.post(RUN, json=PARAMS).status_code == 422
