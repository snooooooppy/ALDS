"""End-to-end decisions made before and after native packing."""

from io import BytesIO
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from alds.application.packing_service import verify_proposal

from .test_simulations import _order_csv, _order_row, _replace_master, _seed_datasets

pytestmark = pytest.mark.usefixtures("solver_defaults")


def _load(client: TestClient, rows: list[dict[str, str]]) -> None:
    client.post(
        "/api/v1/orders/import", files={"file": ("rows.csv", _order_csv(rows), "text/csv")}
    ).raise_for_status()


def _simulate(client: TestClient, **extra: object) -> dict:
    return (
        client.post(
            "/api/v1/simulations",
            json={"parameters": {"suppliers": ["S1"], **extra}},
        )
        .raise_for_status()
        .json()
    )


def test_delivery_conflicts_quarantine_the_whole_ticket_during_review_and_simulation(
    client: TestClient,
) -> None:
    _seed_datasets(client)
    a = dict(_order_row("A", "01", "1"), 医院地址="东区 1 号")
    b = dict(_order_row("B", "02", "1"), 医院地址="院区一")
    ok = dict(_order_row("C", "03", "1"), 医院地址="东区 1 号")
    _load(
        client,
        [
            a,
            dict(a, 医院地址="西区 2 号"),
            b,
            dict(b, 到货时间="2026-12-15 14:00"),
            ok,
            dict(ok, 医院地址=" 东区 1 号 ", 到货时间="2026/12/15 10:00:00"),
        ],
    )
    rows = client.get("/api/v1/orders").json()["rows"]
    payload = dict(rows=rows, origin="苏州", suppliers=["S1"])
    issues = client.post("/api/v1/datasets/review", json=payload).raise_for_status().json()
    assert {(i["row"], i["field"]) for i in issues} == {
        (1, "hospital_address"),
        (2, "hospital_address"),
        (3, "arrival_time"),
        (4, "arrival_time"),
    }
    assert all(i["master"] is None for i in issues)
    report = client.post("/api/v1/datasets/review/export", json=payload).raise_for_status()
    book = load_workbook(BytesIO(report.content))
    assert "地址" in book.active["E2"].value and "到货时间" in book.active["E4"].value
    result = _simulate(client)
    assert [o["plan_no"] for o in result["orders"]] == ["C"]
    assert set(result["pending_orders"]) == {"A|01|0001", "B|02|0002"}
    assert result["cost_summary"]["current"] == "100.00"


@pytest.mark.parametrize(
    ("code", "reason", "termination"),
    [
        ("UNKNOWN", "计算时限", "time_limit"),
        ("UNKNOWN", "工作量", "effort_limit"),
        ("VALIDATION_FAILED", "重心偏移超限", "complete"),
        ("ENGINE_ERROR", "计算进程", None),
        ("INFEASIBLE", "无法装入", "complete"),
    ],
)
def test_unpriced_segment_preserves_context_without_claiming_a_valid_carton(
    client: TestClient,
    code: str,
    reason: str,
    termination: str | None,
) -> None:
    _seed_datasets(client)
    _load(client, [_order_row("X", "01", "1")])
    raw = dict(
        status=code,
        bins=[],
        termination=termination,
        message={
            "VALIDATION_FAILED": "重心偏移超限",
            "ENGINE_ERROR": "internal crash /tmp/private",
        }.get(code, "Packvium 未找到通过约束的完整布局"),
    )
    with patch("alds.application.packing_worker.Worker.run", return_value=raw):
        result = _simulate(client)
    (order,) = result["orders"]
    (offer,) = order["proposals"]
    assert not offer["complete"] and offer["total_amount"] is None
    assert offer["packing_status"] == code
    assert any(reason in x and "2-8℃" in x for x in offer["reasons"])
    assert "private" not in str(offer)
    (segment,) = offer["segments"]
    assert segment["box_id"] is None and segment["box_count"] == 0
    assert {b["box_id"] for b in segment["box_options"]} == {"B1", "B2"}
    assert segment["packing_failure"]["code"] == code
    assert segment["packing_failure"]["termination"] == termination
    assert reason in segment["packing_failure"]["message"]
    service = client.app.state.workspaces.original.simulations
    session = service._store.get(result["simulation_id"])
    proposal = session.result["comparisons"][0]["proposals"][0]
    with patch.object(service.worker, "run", side_effect=AssertionError("empty stock retried")):
        detail = verify_proposal(session.context, session.result["units"], proposal)
    assert detail["status"] == code and reason in detail["message"] and detail["bins"] == []
    assert not client.get("/api/v1/simulations/" + result["simulation_id"] + "/validation").json()[
        "valid"
    ]


def test_actual_missing_mass_gives_a_specific_action_instead_of_internal_code(
    client: TestClient,
) -> None:
    _seed_datasets(client)
    _load(client, [_order_row("X", "01", "1")])
    rules = dict(
        boxes=[
            dict(supplier="S1", box=k, temperature="2-8℃", max_payload_g=10000)
            for k in ("B1", "B2")
        ]
    )
    offer = _simulate(client, rules=rules)["orders"][0]["proposals"][0]
    assert "单件重量" in offer["reasons"][0]
    assert offer["segments"][0]["packing_failure"]["code"] == "INVALID_INPUT"


def test_mixed_carton_cost_is_rounded_once_in_the_temperature_segment(client: TestClient) -> None:
    boxes = [("M", "200", "100.005"), ("S", "100", "80.005"), ("L", "300", "180.011")]
    offers = [
        *(("S1", *box) for box in boxes),
        ("S2", "M", "200", "110.005"),
        ("S2", "S", "100", "90.005"),
        ("S3", "M", "200", "10.00"),  # Two M cartons cover all three units.
    ]
    _replace_master(
        client,
        pv=[["SAP1", "药", "2-8℃", "100", "100", "100"]],
        geo=[[sid, bid, length, "100", "100", "2-8℃"] for sid, bid, length, _ in offers],
        quotes=[[sid, "苏州", "北京", "2-8℃", bid, price, "24"] for sid, bid, _, price in offers],
    )
    _load(client, [_order_row("X", "01", "3")])
    result = _simulate(client, alpha="1")
    (order,) = result["orders"]
    (segment,) = order["proposals"][0]["segments"]
    assert {p["unit_price"] for p in segment["box_parts"]} == {"80.005", "100.005"}
    assert (
        segment["amount"]
        == order["current_amount"]
        == result["cost_summary"]["current"]
        == "180.01"
    )
    cost = result["cost_summary"]
    quotes = {q["supplier_id"]: q for q in cost["orders"][0]["quotes"]}
    assert quotes["S2"]["amount"] == "200.01"
    assert quotes["S3"]["amount"] == "20.00" and not quotes["S3"]["in_pool"]
    assert cost["benchmark_mean"] == "133.34" and cost["benchmark_saving"] == "-46.67"
    assert cost["pool_difference"] is None
    url = "/api/v1/simulations/" + result["simulation_id"]
    summary = (
        client.post(url + "/shipment?confirm=true", json={"revisions": {order["order_id"]: 0}})
        .raise_for_status()
        .json()
    )
    assert summary["cost"]["current"] == "180.01"
    report = client.get(
        "/api/v1/reports/" + result["simulation_id"] + "/simulation"
    ).raise_for_status()
    book = load_workbook(BytesIO(report.content))
    assert book["执行方案"]["C2"].value == 180.01
    assert book["全库基准分析"]["C2"].value == 180.01
    assert book["竞价池比价"]["J2"].value == 180.01
    assert "2-8℃" in book["执行方案"]["E2"].value


def test_preview_never_presents_a_stale_layout_for_a_rejected_offer(client: TestClient) -> None:
    from .test_adjustment_constraints import _box, _seed
    from .test_adjustment_constraints import _simulate as create

    _seed(client)
    base, path, order = create(client, ["A", "B", "C"])
    client.patch(
        path, json={"expected_revision": 0, "segments": [_box(order["order_id"], "2-8℃")]}
    ).raise_for_status()
    service = client.app.state.workspaces.original.simulations
    session = service._store.get(base.rsplit("/", 1)[-1])
    proposal = next(
        p for p in session.result["comparisons"][0]["proposals"] if p["supplier_id"] == "C"
    )
    assert not proposal["under_constraint"]
    result = verify_proposal(session.context, session.result["units"], proposal)
    assert result["bins"] == []
    assert result["message"] == proposal["constraint_reason_cn"]
    client.post(base + "/commit").raise_for_status()
    report = client.get(base + "/exports/simulation").raise_for_status()
    sheet = load_workbook(BytesIO(report.content))["竞价池比价"]
    rejected = next(row for row in sheet.values if row[1] == "C")
    assert rejected[7] == proposal["constraint_reason_cn"]
    # No old recommendation, boxes, prices or proof against the rejected specification.
    assert all(rejected[index] is None for index in (3, 4, 6, 11, 12, 13))


@pytest.mark.parametrize(
    "extra", [{"strategy": "boxes"}, {"strategy": "balanced"}, {"compare_multi_box_cost": False}]
)
def test_obsolete_recommendation_switches_are_rejected(client: TestClient, extra: dict) -> None:
    _seed_datasets(client)
    _load(client, [_order_row("X", "01", "1")])
    response = client.post(
        "/api/v1/simulations", json={"parameters": {"suppliers": ["S1"], **extra}}
    )
    assert response.status_code == 422


def test_one_carrier_must_cover_every_temperature_for_the_ticket(client: TestClient) -> None:
    combinations = [("A", "2-8℃"), ("B", "15-25℃"), ("C", "2-8℃"), ("C", "15-25℃")]
    _replace_master(
        client,
        pv=[
            ["SAP1", "药品一", "2-8℃", "100", "100", "100"],
            ["SAP2", "药品二", "15-25℃", "100", "100", "100"],
        ],
        geo=[[supplier, "B1", "200", "200", "200", zone] for supplier, zone in combinations],
        quotes=[
            [supplier, "苏州", "北京", zone, "B1", "100.00", "24"]
            for supplier, zone in combinations
        ],
    )
    cold = _order_row("A", "01", "3")
    ambient = dict(cold, 运输温区="15-25℃", 药物SAP编码="SAP2")
    _load(client, [cold, ambient])
    lines = client.get("/api/v1/orders").json()["rows"]
    payload = dict(rows=lines, origin="苏州", suppliers=["A", "B"])
    url = "/api/v1/datasets/review"
    issues = client.post(url, json=payload).raise_for_status().json()
    assert [item["row"] for item in issues] == [1, 2]
    assert all("同一供应商" in item["message"] for item in issues)
    lines[0]["drug_sap"] = "缺少尺寸"
    both = client.post(url, json=payload).raise_for_status().json()
    assert {item["master"] for item in both} == {"pv", "quotes"}
    lines[0]["drug_sap"] = "SAP1"
    payload["suppliers"].append("C")
    assert not client.post(url, json=payload).raise_for_status().json()
