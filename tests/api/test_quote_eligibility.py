"""Route eligibility for named boxes is shared by packing, review and repricing."""

import pytest
from fastapi.testclient import TestClient
from httpx import Response

from alds.domain.master import FIELDS

from .test_simulations import _order_csv, _order_row, _path_order_id

Row = dict[str, str]
PRODUCT = dict(
    sap_code="SAP1",
    name="A",
    temperature="15-25℃",
    length_mm="100",
    width_mm="100",
    height_mm="100",
)


def _box(bid: str, **overrides: str) -> Row:
    side = "200" if bid == "12L" else "300"
    box = dict(
        supplier_id="S1",
        temperature="2-8℃",
        box_id=bid,
        inner_l_mm=side,
        inner_w_mm=side,
        inner_h_mm=side,
    )
    return {**box, **overrides}


def _quote(bid: str, duration: str, **overrides: str) -> Row:
    quote = dict(
        supplier_id="S1",
        temperature="2-8℃",
        box_id=bid,
        origin_city="苏州市",
        dest_city="北京市",
        unit_price="100",
        duration_hours=duration,
    )
    return {**quote, **overrides}


def _run(
    client: TestClient,
    boxes: list[Row],
    quotes: list[Row],
    *,
    products: list[Row] | None = None,
    orders: list[Row] | None = None,
) -> Response:
    repo = client.app.state.workspaces.original.datasets.repository
    for kind, rows in (("pv", products or [PRODUCT]), ("geo", boxes), ("quotes", quotes)):
        repo.save(kind, "test.xlsx", tuple(FIELDS[kind]), rows)
    csv = _order_csv(orders or [_order_row("P1", "01", "1")])
    client.post(
        "/api/v1/orders/import", files={"file": ("orders.csv", csv, "text/csv")}
    ).raise_for_status()
    suppliers = sorted({b["supplier_id"] for b in boxes})
    return client.post(
        "/api/v1/simulations", json={"parameters": {"strategy": "cost", "suppliers": suppliers}}
    )


def test_missing_quote_duration_blocks_a_route_until_completed(
    client: TestClient,
) -> None:
    _run(
        client,
        [_box("28L"), _box("130L")],
        [
            _quote("28L", "", origin_city="苏州", dest_city="北京"),
            _quote("130L", "", origin_city="苏州", dest_city="北京"),
        ],
    )
    params = {"suppliers": ["S1"]}
    review = {"rows": client.get("/api/v1/orders").json()["rows"], "origin": "苏州", **params}
    issues = client.post("/api/v1/datasets/review", json=review).raise_for_status().json()
    assert len(issues) == 1 and issues[0]["master"] == "quotes"
    message = issues[0]["message"]
    assert all(k in message for k in ("S1", "2-8℃", "28L", "130L", "线路时效"))
    blocked = client.post("/api/v1/simulations", json={"parameters": params})
    assert blocked.status_code == 422 and message in blocked.json()["message"]

    master = client.get("/api/v1/master").raise_for_status().json()
    quote = next(
        q
        for q in master["data"]["quotes"]
        if q["box_id"] == "28L" and q["temperature"] == "2-8℃" and q["dest_city"] == "北京"
    )
    quote["duration_hours"] = "96"
    client.put("/api/v1/master", json=master).raise_for_status()
    assert client.post("/api/v1/datasets/review", json=review).raise_for_status().json() == []
    allowed = client.post("/api/v1/simulations", json={"parameters": params}).raise_for_status()
    assert allowed.json()["orders"][0]["proposals"][0]["segments"][0]["box_id"] == "28L"


def _select_boxes(client: TestClient, *bids: str, enabled: bool = True) -> Response:
    master = client.get("/api/v1/master").raise_for_status().json()
    settings = master["settings"]
    settings["rules"]["duration_limit"] = dict(
        enabled=enabled, boxes=[dict(supplier="S1", box=bid) for bid in bids]
    )
    return client.put("/api/v1/master", json={"revision": master["revision"], "settings": settings})


def _calculate(client: TestClient) -> Response:
    return client.post("/api/v1/simulations", json={"parameters": {"suppliers": ["S1"]}})


@pytest.mark.parametrize("hours", ["24", "24.01", "48", "96"])
def test_long_route_excludes_chosen_box_only_above_24h(client: TestClient, hours: str) -> None:
    initial = _run(
        client,
        [_box("VIP12"), _box("28L")],
        [_quote("VIP12", hours), _quote("28L", hours, unit_price="200")],
    ).raise_for_status()
    assert initial.json()["orders"][0]["proposals"][0]["segments"][0]["box_id"] == "VIP12"
    _select_boxes(client, "VIP12").raise_for_status()
    result = _calculate(client).raise_for_status().json()
    segment = result["orders"][0]["proposals"][0]["segments"][0]
    assert segment["zone_id"] == "2-8℃"
    options = {item["box_id"] for item in segment["box_options"]}
    if hours == "24":
        assert segment["box_id"] == "VIP12"
        assert options == {"VIP12", "28L"}
        return
    assert segment["box_id"] == "28L"
    assert options == {"28L"}
    order = result["orders"][0]
    path = (
        f"/api/v1/simulations/{result['simulation_id']}/orders/{_path_order_id(order['order_id'])}"
    )
    change = dict(unit_id=segment["unit_id"], box_id="VIP12", box_count=1, unit_price="1")
    rejected = client.patch(path, json={"expected_revision": 0, "segments": [change]})
    assert rejected.status_code == 422 and "24 小时" in rejected.json()["message"]


def test_duration_limit_settings_and_review(client: TestClient) -> None:
    _run(client, [_box("12L")], [_quote("12L", "48")]).raise_for_status()
    assert _select_boxes(client, "unknown").status_code == 422
    assert _select_boxes(client, "12L", "12L").status_code == 422
    assert _select_boxes(client).status_code == 422
    _select_boxes(client, "12L").raise_for_status()
    blocked = _calculate(client)
    assert blocked.status_code == 422 and "24 小时" in blocked.json()["message"]
    review = dict(rows=client.get("/api/v1/orders").json()["rows"], origin="苏州", suppliers=["S1"])
    assert "24 小时" in client.post("/api/v1/datasets/review", json=review).json()[0]["message"]
    saved = _select_boxes(client, "12L", enabled=False).raise_for_status().json()
    assert saved["settings"]["rules"]["duration_limit"]["rules"][0]["boxes"] == [
        dict(supplier="S1", box="12L")
    ]
    assert client.post("/api/v1/datasets/review", json=review).json() == []
    assert _calculate(client).is_success
    _select_boxes(client, enabled=False).raise_for_status()
    assert _calculate(client).json()["parameters"]["rules"]["duration_limit"]["rules"] == []


def test_duration_limit_is_supplier_specific(client: TestClient) -> None:
    _run(
        client,
        [_box("SMALL"), _box("12L"), _box("SMALL", supplier_id="S2")],
        [_quote("SMALL", "48"), _quote("12L", "48"), _quote("SMALL", "48", supplier_id="S2")],
    ).raise_for_status()
    _select_boxes(client, "SMALL", "12L").raise_for_status()
    result = (
        client.post("/api/v1/simulations", json={"parameters": {"suppliers": ["S1", "S2"]}})
        .raise_for_status()
        .json()
    )
    assert result["orders"][0]["selected_supplier_id"] == "S2"
    assert not next(p for p in result["orders"][0]["proposals"] if p["supplier_id"] == "S1")[
        "segments"
    ]


def test_same_box_id_is_scoped_to_supplier_and_temperature(client: TestClient) -> None:
    response = _run(
        client,
        [
            _box("12L", inner_h_mm=""),
            _box("12L", supplier_id="S2"),
            _box("12L", temperature="15-25℃"),
        ],
        [
            _quote("12L", "48"),
            _quote("12L", "24", supplier_id="S2", unit_price="250"),
            _quote("12L", "48", temperature="15-25℃"),
        ],
    ).raise_for_status()
    simulation = response.json()
    target = simulation["orders"][0]
    assert target["selected_supplier_id"] == "S2"
    assert target["current_amount"] == "250.00"
    rejected = next(p for p in target["proposals"] if p["supplier_id"] == "S1")
    assert not rejected["segments"] and "内尺寸" in rejected["reasons"][0]
    path = (
        f"/api/v1/simulations/{simulation['simulation_id']}"
        f"/orders/{_path_order_id(target['order_id'])}"
    )
    switched = client.patch(path, json={"supplier_id": "S1", "expected_revision": 0})
    assert switched.status_code == 422 and "内尺寸" in switched.json()["message"]


def test_incomplete_quotes_and_boxes_cannot_be_used_even_with_manual_prices(
    client: TestClient,
) -> None:
    simulation = (
        _run(
            client,
            [
                _box("12L"),
                _box("28L"),
                _box("56L", inner_w_mm=""),
                _box("12L", supplier_id="S2"),
                _box("12L", temperature="15-25℃"),
            ],
            [
                _quote("12L", ""),
                _quote("28L", "48", unit_price="200"),
                _quote("56L", "48"),
                _quote("12L", "24", dest_city="上海市"),
            ],
        )
        .raise_for_status()
        .json()
    )
    target = simulation["orders"][0]
    proposal = next(p for p in target["proposals"] if p["supplier_id"] == "S1")
    segment = proposal["segments"][0]
    assert segment["box_id"] == "28L"
    assert [item["box_id"] for item in segment["box_options"]] == ["28L"]
    path = (
        f"/api/v1/simulations/{simulation['simulation_id']}"
        f"/orders/{_path_order_id(target['order_id'])}"
    )
    for bid, reason in (("12L", "线路时效"), ("56L", "内尺寸")):
        for price in (None, "5"):
            change = dict(unit_id=segment["unit_id"], box_id=bid, box_count=1, unit_price=price)
            body = {"expected_revision": 0, "segments": [change]}
            for response in (
                client.post(path + "/preview", json=body),
                client.patch(path, json=body),
            ):
                assert response.status_code == 422
                assert reason in response.json()["message"]
    change = dict(unit_id=segment["unit_id"], box_id="28L", box_count=1, unit_price="5")
    saved = client.patch(path, json={"expected_revision": 0, "segments": [change]})
    assert saved.raise_for_status().json()["order"]["current_amount"] == "5.00"


@pytest.mark.parametrize(
    ("box", "quote", "message"),
    [
        (_box("12L"), _quote("12L", ""), "线路时效"),
        (_box("12L"), _quote("12L", "0"), "线路时效"),
        (_box("12L"), _quote("12L", "24", unit_price=""), "每箱价格"),
        (_box("12L"), _quote("28L", "24"), "箱型规格"),
        (_box("12L", inner_l_mm=""), _quote("12L", "24"), "内尺寸"),
    ],
)
def test_unusable_quote_blocks_even_without_alternative(
    client: TestClient, box: Row, quote: Row, message: str
) -> None:
    response = _run(client, [box], [quote])
    assert response.status_code == 422
    assert response.json()["code"] == "ORDER_LINES_EXCLUDED"
    assert message in response.json()["message"]


def test_missing_product_dimensions_are_pending_only_for_affected_ticket(
    client: TestClient,
) -> None:
    orders = [_order_row(f"P{i}", "01", "1") for i in range(1, 4)]
    for i, order in enumerate(orders, 1):
        order["药物SAP编码"] = f"SAP{i}"
    result = (
        _run(
            client,
            [_box("12L")],
            [_quote("12L", "24")],
            products=[
                PRODUCT,
                dict(PRODUCT, sap_code="SAP2", width_mm=""),
                dict(PRODUCT, sap_code="SAP3", height_mm="0"),
            ],
            orders=orders,
        )
        .raise_for_status()
        .json()
    )
    assert len(result["orders"]) == 1
    assert len(result["pending_orders"]) == 2
    assert all("产品尺寸" in messages[0] for messages in result["pending_orders"].values())

    master = client.get("/api/v1/master").raise_for_status().json()
    master["data"]["geo"].append(_box("28L", inner_h_mm=""))
    master["settings"]["rules"] = {
        "products": {"SAP2": {"weight_g": 50}},
        "boxes": [{"supplier": "S1", "box": "28L", "temperature": "2-8℃", "reserved_height_mm": 5}],
    }
    client.put("/api/v1/master", json=master).raise_for_status()
    again = client.post("/api/v1/simulations", json={"parameters": {"suppliers": ["S1"]}})
    assert again.raise_for_status().json()["pending_orders"] == result["pending_orders"]


def test_three_decimal_quote_is_rounded_only_after_multiplication(client: TestClient) -> None:
    result = (
        _run(
            client,
            [_box("12L", inner_l_mm="110", inner_w_mm="110", inner_h_mm="110")],
            [_quote("12L", "24", unit_price="100.123")],
            orders=[_order_row("P1", "01", "3")],
        )
        .raise_for_status()
        .json()
    )
    segment = result["orders"][0]["proposals"][0]["segments"][0]
    assert segment["unit_price"] == "100.123"
    assert segment["amount"] == "300.37"


def test_disabled_box_excluded_from_selection_and_adjustment(client: TestClient) -> None:
    result = (
        _run(
            client,
            [_box("12L", enabled="0"), _box("28L", enabled="1")],
            [_quote("12L", "24", unit_price="1"), _quote("28L", "24")],
        )
        .raise_for_status()
        .json()
    )
    segment = result["orders"][0]["proposals"][0]["segments"][0]
    assert segment["box_id"] == "28L"
    assert {item["box_id"] for item in segment["box_options"]} == {"28L"}


@pytest.mark.parametrize("bid", ["12 L", "12l", "12升", "VIP12", "112L"])
def test_no_boxes_excluded_by_name(client: TestClient, bid: str) -> None:
    _run(client, [_box(bid)], [_quote(bid, "48")]).raise_for_status()


def _condition(op: str, hours: str, *boxes: str, enabled: bool = True) -> dict:
    return dict(
        operator=op,
        hours=hours,
        enabled=enabled,
        boxes=[dict(supplier="S1", box=bid) for bid in boxes],
    )


def _conditions(client: TestClient, *rules: dict, enabled: bool = True) -> Response:
    master = client.get("/api/v1/master").raise_for_status().json()
    settings = master["settings"]
    settings["rules"]["duration_limit"] = dict(enabled=enabled, rules=list(rules))
    return client.put("/api/v1/master", json={"revision": master["revision"], "settings": settings})


@pytest.mark.parametrize(
    ("op", "excluded"),
    [
        ("gt", {"C"}),
        ("ge", {"B", "C"}),
        ("eq", {"B"}),
        ("le", {"A", "B"}),
        ("lt", {"A"}),
        ("ne", {"A", "C"}),
    ],
)
def test_duration_comparisons(client: TestClient, op: str, excluded: set[str]) -> None:
    _run(
        client,
        [_box(b) for b in "ABC"],
        [_quote("A", "17.49"), _quote("B", "17.50"), _quote("C", "17.51")],
    ).raise_for_status()
    _conditions(client, _condition(op, "17.5", "A", "B", "C")).raise_for_status()
    result = _calculate(client).raise_for_status().json()
    segment = result["orders"][0]["proposals"][0]["segments"][0]
    assert {item["box_id"] for item in segment["box_options"]} == set("ABC") - excluded


def test_rules_union_and_explanation(client: TestClient) -> None:
    _run(client, [_box(b) for b in "AB"], [_quote("A", "36"), _quote("B", "18")]).raise_for_status()
    first = _condition("gt", "30", "A")
    second = _condition("le", "18", "B")
    for invalid in (
        _condition("xx", "12", "B"),
        _condition("gt", "0", "A"),
        _condition("eq", "5"),
        _condition("gt", "-1", "B"),
    ):
        assert _conditions(client, invalid).status_code == 422
    _conditions(client, first, second).raise_for_status()
    blocked = _calculate(client)
    assert blocked.status_code == 422
    assert (
        "超过 30 小时" in blocked.json()["message"]
        and "不超过 18 小时" in blocked.json()["message"]
    )
    _conditions(client, first, dict(second, enabled=False)).raise_for_status()
    assert _calculate(client).json()["orders"][0]["proposals"][0]["segments"][0]["box_id"] == "B"
    _conditions(client, first, second, enabled=False).raise_for_status()
    assert _calculate(client).is_success


@pytest.mark.parametrize(
    ("op", "remaining"),
    [("between", "D"), ("open", "ACD"), ("left_open", "AD"), ("right_open", "CD")],
)
def test_interval_preview_and_packing(client: TestClient, op: str, remaining: str) -> None:
    _run(
        client,
        [_box(b) for b in "ABCD"],
        [_quote(b, t) for b, t in zip("ABCD", ["24", "24.25", "48", "49"], strict=True)],
    ).raise_for_status()
    rule = dict(_condition(op, "24", "A", "B", "C", "D"), upper_hours="48")
    revision = client.get("/api/v1/master").json()["revision"]
    body = dict(revision=revision, limit=dict(enabled=True, rules=[rule, rule]))
    preview = client.post("/api/v1/master/duration-impact", json=body).raise_for_status().json()
    assert (preview["excluded"], preview["routes"], preview["blocked"]) == (
        4 - len(remaining),
        1,
        0,
    )
    assert preview["warnings"] and "重复" in preview["warnings"][0]
    assert client.get("/api/v1/master").json()["revision"] == revision
    _conditions(client, rule).raise_for_status()
    segment = (
        _calculate(client).raise_for_status().json()["orders"][0]["proposals"][0]["segments"][0]
    )
    assert {item["box_id"] for item in segment["box_options"]} == set(remaining)


def test_interval_conflicts_and_drafts(client: TestClient) -> None:
    _run(client, [_box("A")], [_quote("A", "24")]).raise_for_status()
    revision = client.get("/api/v1/master").json()["revision"]
    path = "/api/v1/master/duration-impact"
    rules = [_condition("gt", "24", "A"), _condition("lt", "24", "A")]
    body = dict(revision=revision, limit=dict(enabled=True, rules=rules))
    result = client.post(path, json=body).raise_for_status().json()
    assert result["blocked"] == 0 and not result["warnings"]
    edits = {"quotes0": _quote("A", "48")}
    result = (
        client.post(path, json=dict(body, quote_changes=dict(edits=edits)))
        .raise_for_status()
        .json()
    )
    assert result["blocked"] == 1 and not result["warnings"]
    rules[0]["operator"] = "ge"
    result = client.post(path, json=body).raise_for_status().json()
    assert result["blocked"] == 1 and "全部时效" in result["warnings"][0]
    assert client.post(path, json=dict(body, revision="stale")).status_code == 409
    rules[1]["enabled"] = False
    assert not client.post(path, json=body).json()["warnings"]
    for upper in [None, "24", "12"]:
        assert (
            _conditions(
                client, dict(_condition("between", "24", "A"), upper_hours=upper)
            ).status_code
            == 422
        )
