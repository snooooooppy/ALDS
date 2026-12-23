"""Whole-ticket price comparisons, including carriers outside the tender."""

from unittest.mock import patch

from fastapi.testclient import TestClient

from alds.application.packing_service import verify_proposal

from .test_simulations import _order_csv, _order_row, _path_order_id, _replace_master


def _batch(client: TestClient, pool: list[str]) -> dict:
    # Use its own L tariff even when A executes in S. E's S has the wrong shape.
    offers = [
        ("A", "S", "120", "100"),
        ("B", "S", "120", "120"),
        ("B", "L", "200", "110"),
        ("C", "S", "120", "80"),
        ("D", "S", "120", "9999"),
        ("E", "S", "90", "101"),
        ("F", "L", "200", "80"),
    ]
    _replace_master(
        client,
        pv=[["SAP1", "药品", "2-8℃", "100", "100", "100"]],
        geo=[[sid, b, x, "200", "200", "2-8℃"] for sid, b, x, _ in offers],
        quotes=[[sid, "苏州", "北京", "2-8℃", b, p, "24"] for sid, b, _, p in offers],
    )
    client.post(
        "/api/v1/orders/import",
        files={"file": ("orders.csv", _order_csv([_order_row("O", "01", "1")]), "text/csv")},
    ).raise_for_status()
    return (
        client.post("/api/v1/simulations", json={"parameters": {"suppliers": pool}})
        .raise_for_status()
        .json()
    )


def test_carriers_use_their_own_feasible_boxes_inside_and_outside_pool(client: TestClient):
    run = _batch(client, ["A", "B"])
    order = run["orders"][0]
    assert order["selected_supplier_id"] == "A"
    assert [(p["supplier_id"], p["total_amount"]) for p in order["proposals"]] == [
        ("A", "100.00"),
        ("B", "110.00"),
    ]
    cost = run["cost_summary"]
    assert cost["current"] == "100.00"
    assert cost["benchmark_mean"] == "2073.80" and cost["benchmark_saving"] == "1973.80"
    assert cost["pool_alternative"] == "110.00" and cost["pool_difference"] == "10.00"
    quotes = {q["supplier_id"]: q for q in cost["orders"][0]["quotes"]}
    assert quotes["C"]["amount"] == "80.00" and not quotes["C"]["in_pool"]
    assert quotes["E"]["amount"] is None and quotes["E"]["reason"]
    assert quotes["F"]["amount"] == "80.00" and not quotes["F"]["in_pool"]


def test_manual_edit_reanchors_quotes_but_keeps_rates_and_undo(client: TestClient):
    run = _batch(client, ["A", "B"])
    oid = run["orders"][0]["order_id"]
    path = "/api/v1/simulations/" + run["simulation_id"] + "/orders/" + _path_order_id(oid)
    edit = {
        "supplier_id": "B",
        "expected_revision": 0,
        "segments": [{"unit_id": oid, "box_id": "L", "box_count": 1, "unit_price": "130.00"}],
    }
    transient = client.post(path + "/preview?persist=false", json=edit).raise_for_status().json()
    assert transient["order"]["draft_id"] is None
    assert transient["order"]["current_amount"] == "130.00"
    original = client.get("/api/v1/simulations/" + run["simulation_id"]).raise_for_status().json()
    assert original["orders"] == run["orders"]
    assert original["cost_summary"] == run["cost_summary"]
    draft = client.post(path + "/preview", json=edit).raise_for_status().json()
    assert draft["order"]["minimum_cost_confirmed"] is None
    cost = draft["cost_summary"]
    assert (cost["current"], cost["benchmark_mean"], cost["benchmark_saving"]) == (
        "130.00",
        "2073.80",
        "1943.80",
    )
    assert cost["pool_count"] == 1 and cost["pool_difference"] == "-30.00"
    undo = (
        client.post(
            path + "/discard", json={"draft_id": draft["order"]["draft_id"], "expected_revision": 0}
        )
        .raise_for_status()
        .json()
    )
    assert undo["cost_summary"] == run["cost_summary"]


def test_ten_carriers_one_vote_each_and_only_invited_can_be_promoted(client: TestClient):

    offers = dict(
        zip(
            "ABCDEFGHIJ",
            ["120", "110", "100", "50", "60", "70", "80", "90", "200", "9999"],
            strict=True,
        )
    )
    _replace_master(
        client,
        pv=[["SAP1", "药品", "2-8℃", "100", "100", "100"]],
        geo=[[s, "S", "150" if s == "C" else "200", "200", "200", "2-8℃"] for s in offers],
        quotes=[[s, "苏州", "北京", "2-8℃", "S", amount, "24"] for s, amount in offers.items()],
    )
    client.post(
        "/api/v1/orders/import",
        files={"file": ("orders.csv", _order_csv([_order_row("O", "01", "2")]), "text/csv")},
    ).raise_for_status()
    service = client.app.state.workspaces.original.simulations
    select = service.worker.select

    def interrupted(requests, cache):
        # The automatic run didn't finish for C. Require an exact physical
        # recheck in C's smaller S box, not a copy of B's layout.
        rows = list(requests)
        answers = select(rows, cache)
        for key, req in rows:
            if key[1] == "C" and "max_containers" in req:
                answers[key] = dict(status="UNKNOWN", termination="time_limit", message="超时")
        return answers

    # Exercise manual / fixed-bill recovery after even the retry budget is exhausted.
    with (
        patch.object(service.worker, "select", side_effect=interrupted),
        patch("alds.application.cost_search.BATCH_SECONDS", 0),
    ):
        run = (
            client.post("/api/v1/simulations", json={"parameters": {"suppliers": ["A", "B", "C"]}})
            .raise_for_status()
            .json()
        )
    (order,) = run["orders"]
    assert order["selected_supplier_id"] == "C"
    summary = run["cost_summary"]
    assert summary["current"] == "100.00"
    assert len(summary["orders"][0]["quotes"]) == 10
    assert (summary["benchmark_mean"], summary["benchmark_saving"]) == ("1087.90", "987.90")
    assert summary["pool_difference"] == "10.00"
    session = service._store.get(run["simulation_id"])
    with patch.object(service.worker, "run", side_effect=AssertionError("missing promoted layout")):
        check = verify_proposal(
            session.context,
            session.result["units"],
            session.result["comparisons"][0]["proposals"][2],
        )
    assert check["bins"][0]["inner_size_mm"] == [150, 200, 200]


def test_price_only_edits_reuse_verified_fixed_bills(client: TestClient):
    _replace_master(
        client,
        pv=[["SAP1", "药品", "2-8℃", "100", "100", "100"]],
        geo=[[s, "S", x, "200", "200", "2-8℃"] for s, x in [("A", "150"), ("B", "190")]],
        quotes=[[s, "苏州", "北京", "2-8℃", "S", p, "24"] for s, p in [("A", "100"), ("B", "120")]],
    )
    client.post(
        "/api/v1/orders/import",
        files={"file": ("orders.csv", _order_csv([_order_row("O", "01", "2")]), "text/csv")},
    ).raise_for_status()
    run = (
        client.post("/api/v1/simulations", json={"parameters": {"suppliers": ["A"]}})
        .raise_for_status()
        .json()
    )
    oid = run["orders"][0]["order_id"]
    path = "/api/v1/simulations/" + run["simulation_id"] + "/orders/" + _path_order_id(oid)
    worker = client.app.state.workspaces.original.simulations.worker
    with patch.object(worker, "select", wraps=worker.select) as search:
        body = (
            client.patch(
                path,
                json={
                    "expected_revision": 0,
                    "segments": [
                        {"unit_id": oid, "box_id": "S", "box_count": 1, "unit_price": "99"}
                    ],
                },
            )
            .raise_for_status()
            .json()
        )
    assert body["cost_summary"]["benchmark_saving"] == "11.00"
    assert search.call_count == 0
