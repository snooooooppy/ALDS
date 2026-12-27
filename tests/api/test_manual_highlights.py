"""Only user-edited inputs differ from the initial recommendation, including in exports."""

from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from alds.application.simulation_adjustments import _manual_specs
from alds.domain.adjustments import MANUAL_SOURCE_PRICE

from .test_simulations import (
    _create,
    _limit_sap1,
    _order_csv,
    _order_row,
    _path_order_id,
    _replace_master,
    _seed_all,
    _seed_datasets,
)


def _second_order(client: TestClient, *, split_b2: bool = True) -> tuple[str, str, dict]:
    _seed_all(client)
    if split_b2:
        _limit_sap1(client, "B2", 2, "S1", "S2")
    simulation = _create(client)
    base = "/api/v1/simulations/" + simulation["simulation_id"]
    order = simulation["orders"][1]
    return base, base + "/orders/" + _path_order_id(order["order_id"]), order


def _selected(order: dict) -> list[dict]:
    for proposal in order["proposals"]:
        if proposal["supplier_id"] == order["selected_supplier_id"]:
            return proposal["segments"]
    raise AssertionError("Missing selected supplier")


def test_only_box_or_explicit_reset_clears_manual_rate_for_affected_zone() -> None:
    lines = [
        dict(unit_id=zone, zone_id=zone, boxes=[dict(box_id="B1", n=1)])
        for zone in ("2-8℃", "15-25℃")
    ]
    rates = [
        dict(zone_id="2-8℃", source=MANUAL_SOURCE_PRICE, unit_price="362.70"),
        dict(zone_id="15-25℃", source=MANUAL_SOURCE_PRICE, unit_price="200.00"),
    ]
    for box, reset, rate in (("B1", False, "362.70"), ("B1", True, ""), ("B2", False, "")):
        edit = dict(unit_id="2-8℃", box_id=box, box_count=2, reset_price=reset)
        first, second = _manual_specs(dict(lines=lines), [edit], dict(segments=rates), {})
        assert (first.box_id, first.n_boxes, first.unit_price) == (box, 2, rate)
        assert (second.box_id, second.n_boxes, second.unit_price) == ("B1", 1, "200.00")


def test_highlight_preview_discard_save_and_restore(client: TestClient) -> None:
    base, path, order = _second_order(client)
    assert order["manual_changes"] == {} and _selected(order)[0]["manual_changes"] == {}
    segment = {"unit_id": order["order_id"], "box_id": "B2", "box_count": 2}
    edit = {"expected_revision": 0, "segments": [segment]}
    draft = client.post(path + "/preview", json=edit).raise_for_status().json()["order"]
    assert draft["current_amount"] == "380.00"
    original = {"box_id": "B1", "box_count": "1"}
    assert _selected(draft)[0]["manual_changes"] == original
    assert draft["manual_changes"] == {}
    for proposal in draft["proposals"]:
        if proposal["supplier_id"] != draft["selected_supplier_id"]:
            assert proposal["segments"][0]["manual_changes"] == {}
    discarded = (
        client.post(path + "/discard", json={"expected_revision": 0, "draft_id": draft["draft_id"]})
        .raise_for_status()
        .json()
    )
    assert discarded["order"] == order

    saved = client.patch(path, json=edit).raise_for_status().json()["order"]
    assert _selected(saved)[0]["manual_changes"] == original
    assert saved in client.get(base).json()["orders"]
    rejected = client.patch(
        path,
        json={
            "expected_revision": 1,
            "segments": [{**segment, "box_id": "B1", "box_count": 3}],
        },
    )
    assert rejected.status_code == 422
    assert saved in client.get(base).json()["orders"]
    restored = client.post(path + "/recalculate?revision=1&confirm_reset=true").raise_for_status()
    assert _selected(restored.json()["order"]) == _selected(order)


def test_supplier_and_price_restore_independently(client: TestClient) -> None:
    _, path, order = _second_order(client)
    switched = (
        client.patch(path, json={"expected_revision": 0, "supplier_id": "S1"})
        .raise_for_status()
        .json()["order"]
    )
    assert switched["manual_changes"] == {"supplier_id": "S2"}
    assert _selected(switched)[0]["manual_changes"] == {}
    segment = {"unit_id": order["order_id"], "box_id": "B1", "box_count": 1}
    price = {**segment, "unit_price": "79.25"}
    invalid = client.patch(
        path, json={"expected_revision": 1, "segments": [{**price, "reset_price": True}]}
    )
    assert invalid.status_code == 422
    manual = (
        client.patch(path, json={"expected_revision": 1, "segments": [price]})
        .raise_for_status()
        .json()["order"]
    )
    assert _selected(manual)[0]["manual_changes"] == {"unit_price": "100.00"}
    segment.update(box_id="B2", box_count=2)
    changed = (
        client.patch(path, json={"expected_revision": 2, "segments": [segment]})
        .raise_for_status()
        .json()["order"]
    )
    assert changed["current_amount"] == "400.00"
    original = {"box_id": "B1", "box_count": "1"}
    assert _selected(changed)[0]["manual_changes"] == original
    assert not _selected(changed)[0]["manual_price"]
    cleared = (
        client.patch(
            path, json={"expected_revision": 3, "segments": [{**segment, "reset_price": True}]}
        )
        .raise_for_status()
        .json()["order"]
    )
    assert cleared["current_amount"] == "400.00"
    assert cleared["manual_changes"] == {"supplier_id": "S2"}
    assert _selected(cleared)[0]["manual_changes"] == original
    assert not _selected(cleared)[0]["manual_price"]
    restored = (
        client.patch(
            path,
            json={
                "expected_revision": 4,
                "supplier_id": "S2",
                "segments": [{**segment, "box_id": "B1", "box_count": 1}],
            },
        )
        .raise_for_status()
        .json()["order"]
    )
    assert restored["manual_changes"] == {} and _selected(restored)[0]["manual_changes"] == {}


def test_only_edited_segment_marked_and_price_reset_keeps_other_zone(client: TestClient) -> None:
    _seed_datasets(client)
    zones = ("2-8℃", "15-25℃")
    _replace_master(
        client,
        quotes=[
            ["S1", "苏州", "北京", zone, box, price, "24"]
            for zone, price in zip(zones, ("100.00", "120.00"), strict=True)
            for box in ("B1", "B2")
        ],
        geo=[["S1", box, "200", "200", "200", zone] for zone in zones for box in ("B1", "B2")],
    )
    _limit_sap1(client, "B2", 1, "S1")
    data = _order_csv(
        [
            {**_order_row("P001", "01", "2"), "运输温区": zone, "唯一值": key}
            for zone, key in zip(zones, ("00031", "00032"), strict=True)
        ]
    )
    client.post(
        "/api/v1/orders/import", files={"file": ("orders.csv", data, "text/csv")}
    ).raise_for_status()
    base = "/api/v1/simulations"
    sim = (
        client.post(base, json={"parameters": {"mode": "scalar", "suppliers": ["S1"]}})
        .raise_for_status()
        .json()
    )
    order = sim["orders"][0]
    path = base + "/" + sim["simulation_id"] + "/orders/" + _path_order_id(order["order_id"])
    first, second = _selected(order)
    price = {"unit_id": second["unit_id"], "box_id": "B1", "box_count": 1, "unit_price": "88.00"}
    edit = (
        client.patch(path, json={"expected_revision": 0, "segments": [price]})
        .raise_for_status()
        .json()["order"]
    )
    assert [s["unit_id"] for s in _selected(edit)] == [first["unit_id"], second["unit_id"]]
    assert [s["manual_changes"] for s in _selected(edit)] == [
        {},
        {"unit_price": second["unit_price"]},
    ]
    count = {"unit_id": first["unit_id"], "box_id": "B2", "box_count": 2}
    client.patch(path, json={"expected_revision": 1, "segments": [count]}).raise_for_status()
    restored = (
        client.patch(
            path,
            json={
                "expected_revision": 2,
                "segments": [{**price, "unit_price": None, "reset_price": True}],
            },
        )
        .raise_for_status()
        .json()["order"]
    )
    assert [s["manual_changes"] for s in _selected(restored)] == [
        {"box_id": "B1", "box_count": "1"},
        {},
    ]
    assert _selected(restored)[1]["unit_price"] == second["unit_price"]

    url = base + "/" + sim["simulation_id"]
    client.post(url + "/commit").raise_for_status()
    workbook = load_workbook(
        BytesIO(client.get(url + "/exports/appointment").raise_for_status().content)
    )
    appointment = workbook["原订单推荐信息"]
    assert appointment.auto_filter.ref == "A1:AN3"
    assert "B2:B3" in appointment.merged_cells
    for column, code in (("C", "01"), ("E", "0001")):
        assert f"{column}2:{column}3" in appointment.merged_cells
        assert appointment[column + "2"].value == code
        assert appointment[column + "2"].data_type == "s"
    # Different line identifiers must survive even in a mergeable column.
    assert "AH2:AH3" not in appointment.merged_cells
    assert [appointment[cell].value for cell in ("AH2", "AH3")] == ["00031", "00032"]
    # Product fields stay separate even when both rows contain the same SKU.
    assert "G2:G3" not in appointment.merged_cells
    assert [appointment[cell].value for cell in ("G2", "G3")] == ["SAP1", "SAP1"]
    assert appointment["AK2"].fill.patternType == "solid"
    booking = workbook["供应商预约信息"]
    assert booking["T2"].fill.patternType == "solid"
    assert booking["T3"].fill.patternType is None


def test_price_highlight_uses_current_box_contract(client: TestClient) -> None:
    _, path, order = _second_order(client, split_b2=False)
    edit = {"unit_id": order["order_id"], "box_id": "B2", "box_count": 1}
    for rev, price, expected in [
        (0, "90.00", {"box_id": "B1", "unit_price": "190.00"}),
        (1, "190", {"box_id": "B1"}),
    ]:
        updated = (
            client.patch(
                path, json={"expected_revision": rev, "segments": [{**edit, "unit_price": price}]}
            )
            .raise_for_status()
            .json()["order"]
        )
        assert _selected(updated)[0]["manual_changes"] == expected


def test_shipment_exports_mark_inputs_only_without_disclosing_original_to_carrier(
    client: TestClient,
) -> None:
    base, path, order = _second_order(client)
    oid = order["order_id"]
    edit = {"unit_id": oid, "box_id": "B2", "box_count": 2, "unit_price": "129.85"}
    client.patch(
        path, json={"expected_revision": 0, "supplier_id": "S1", "segments": [edit]}
    ).raise_for_status()
    client.post(base + "/shipment?confirm=true", json={"revisions": {oid: 1}}).raise_for_status()

    appointment = load_workbook(BytesIO(client.get(base + "/exports/appointment").content))[
        "原订单推荐信息"
    ]
    assert appointment.auto_filter.ref == "A1:AN2"
    for col in ("AJ", "AK", "AM"):
        assert appointment[col + "2"].fill.patternType == "solid"
    assert all(c.comment is None for c in appointment[2])
    internal = load_workbook(BytesIO(client.get(base + "/exports/simulation").content))
    compare = internal["竞价池比价"]
    assert compare.auto_filter.ref == "A1:P3"
    execution = internal["执行方案"]
    assert execution["C2"].value == 259.7
    assert {c.column_letter for c in execution[2] if c.fill.patternType == "solid"} == {
        "B",
        "E",
        "F",
        "G",
    }
    assert "合同单价 200.00" in execution["G2"].comment.text
    rows = list(compare.rows)[1:]
    assert {row[1].value for row in rows} == {"S1", "S2"}
    for row in rows:
        if row[1].value == "S1":
            assert row[5].value == "是"
            assert {c.column_letter for c in row if c.fill.patternType == "solid"} == {
                "B",
                "G",
                "L",
            }
            assert "S2" in row[1].comment.text
            assert "B1" in row[6].comment.text
            assert "合同单价 200.00" in row[11].comment.text
            assert "129.85" in row[11].value
            assert row[9].value == 400
            assert row[12].value == 259.7
        else:
            assert all(c.fill.patternType is None and c.comment is None for c in row)
    for sheet in internal:
        assert sheet.freeze_panes == "A2" and sheet.auto_filter.ref == sheet.dimensions
        assert all("最优性" not in c.value and "终止原因" not in c.value for c in sheet[1])


def test_template_header_filters_cover_visible_sheets_only(client: TestClient) -> None:
    for template in ("templates/quotes", "orders/template"):
        book = load_workbook(BytesIO(client.get("/api/v1/" + template).raise_for_status().content))
        for sheet in book:
            if sheet.sheet_state == "visible":
                assert sheet.auto_filter.ref == sheet.dimensions and sheet.freeze_panes == "A2"
