"""Personal clinical task transitions, isolation and retention on synthetic databases."""

from fastapi.testclient import TestClient

from alds.application.master_data import lost_routes
from alds.ops.governance import DAY
from tests.api.test_calculations import API, BASE, BODY, URL, setup, submit
from tests.api.test_governance import workspace as workspace
from tests.api.test_personal_workspaces import bind_version, upload
from tests.api.test_plans import choose, run
from tests.api.test_simulations import _order_csv, _order_row

TASKS = API + "/batches"
ORDERS = API + "/orders"


def import_rows(client, rows):
    response = client.post(
        ORDERS + "/import", files={"file": ("clinical.csv", _order_csv(rows), "text/csv")}
    ).raise_for_status()
    client.headers["X-ALDS-Batch"] = response.json()["batch_id"]
    bind_version(client)
    return TASKS + "/" + client.headers["X-ALDS-Batch"]


def test_same_lines_and_same_upload_are_independent(workspace):
    app, c, _ = workspace
    row = _order_row("0007", "01", "3")
    first = import_rows(c, [row, row])
    first_result = run(app, c, "same-first")
    second = import_rows(c, [row, row])
    assert c.get(first).json()["number"] != c.get(second).json()["number"]
    assert c.get(first).json()["status"] == "pending"
    assert c.get(first).json()["included_count"] == 1
    assert c.get(first).json()["deferred_count"] == 0
    assert c.get(second).json()["status"] == "review"
    data = c.get(ORDERS).json()["rows"]
    assert [int(r["qty"]) for r in data] == [3, 3]
    assert [r["plan_id"] for r in data] == ["0007", "0007"]
    assert first_result != run(app, c, "same-second")
    assert len(c.get(TASKS).json()) == 3


def test_editor_takeover_separates_reads_and_writes(workspace):
    app, c, _ = workspace
    batch = c.headers["X-ALDS-Batch"]
    task = TASKS + "/" + batch
    here = {"X-ALDS-Editor": "one"}
    there = {"X-ALDS-Editor": "two"}
    c.headers.update(here)
    assert c.post(task + "/editor/claim").json() is True
    assert c.post(task + "/editor/claim", headers=there).json() is False
    assert c.get(task, headers=there).json()["actions"] == ["takeover"]
    assert c.post(task + "/editor/takeover", headers=there).json() is True
    assert c.post(task + "/editor/renew").json() is False
    rows = c.get(ORDERS).json()["rows"]
    assert c.put(ORDERS, json={"rows": rows}).json()["code"] == "EDITOR_CHANGED"
    assert c.post(task + "/abandon").status_code == 409
    assert c.post(URL, json=BODY, headers={"Idempotency-Key": "late"}).status_code == 409
    upload(c, "other")
    assert c.post(TASKS + "/" + c.headers["X-ALDS-Batch"] + "/editor/claim").json()
    c.headers.update(there)
    c.headers["X-ALDS-Batch"] = batch
    bind_version(c)
    result = run(app, c, "two")
    assert (
        c.put(result + "/selection", json={"positions": [], "version": 0}, headers=here).status_code
        == 409
    )
    assert choose(c, result, []) == 1
    assert c.post(task + "/editor/release", headers=here).json() is False
    assert c.post(task + "/editor/renew").json()
    with TestClient(app, base_url=BASE) as other:
        setup(app, other, "bob")
        assert other.get(task).status_code == 404
        assert other.post(task + "/editor/takeover", headers=here).json() is False


def test_failed_cancelled_and_deferred_attempts(workspace):
    app, c, _ = workspace
    q = app.state.calculations
    task = TASKS + "/" + c.headers["X-ALDS-Batch"]
    first = submit(c, "cancel")
    assert c.post(URL + "/" + first["id"] + "/cancel").json()["status"] == "cancelled"
    assert "submit" in c.get(task).json()["actions"]
    submit(c, "fail")
    assert not q.finish(q.claim("f"), "failed", message="failed")
    assert c.get(task).json()["status"] == "failed"
    run(app, c, "third")
    assert c.post(URL, json=BODY, headers={"Idempotency-Key": "fourth"}).status_code == 409
    bad = _order_row("0009", "01", "3")
    bad["药物SAP编码"] = "missing"
    deferred = import_rows(c, [bad])
    assert (
        c.post(URL, json=BODY, headers={"Idempotency-Key": "gap"}).json()["code"]
        == "ORDER_LINES_EXCLUDED"
    )
    assert c.get(deferred).json()["job_id"] is None
    assert q.claim("empty") is None


def test_abandon_restores_legal_state_and_reserves_number(workspace):
    app, c, _ = workspace
    batch = c.headers["X-ALDS-Batch"]
    task = TASKS + "/" + batch
    for status in ("review", "pending"):
        if status == "pending":
            run(app, c, "pending")
            c.get(API + "/simulations/" + c.get(task).json()["job_id"]).raise_for_status()
        c.post(task + "/abandon").raise_for_status()
        assert c.get(task).json()["actions"] == ["restore", "purge"]
        assert c.post(task + "/abandon").status_code == 409
        c.post(task + "/restore").raise_for_status()
        assert c.get(task).json()["status"] == status
    assert c.put(ORDERS, json={"rows": c.get(ORDERS).json()["rows"]}).status_code == 409
    with app.state.calculations.connect(True) as db:
        db.execute("UPDATE shipment_plan SET touched=unixepoch()-?", (29 * DAY,))
    assert not c.get(task).json()["reminder"]
    with app.state.calculations.connect(True) as db:
        db.execute("UPDATE shipment_plan SET touched=unixepoch()-?", (30 * DAY,))
    assert c.get(task).json()["reminder"]
    c.post(task + "/abandon").raise_for_status()
    archived = c.get(task).json()
    until = archived["purge_at"]
    assert app.state.governance.cleanup("before", False, until - 1)["removed"] == 0
    assert app.state.governance.cleanup("boundary", False, until)["removed"] == 1
    del c.headers["X-ALDS-Batch"]
    assert c.get(task).status_code == 404
    upload(c, "again")
    assert c.get(TASKS).json()[0]["number"] != archived["number"]


def test_personal_demo_is_isolated_by_browser(workspace):
    app, _, _ = workspace
    with TestClient(app, base_url=BASE) as c:
        setup(app, c, "operator")
        formal = c.get(API + "/datasets").json()
        headers = {"X-ALDS-Sample": "own-tab", "X-ALDS-Workspace": formal["workspace_id"]}
        c.post(ORDERS + "/sample", headers=headers).raise_for_status()
        headers.pop("X-ALDS-Workspace")
        demo = c.get(API + "/datasets", headers=headers).json()
        assert demo["sample_mode"] and demo["order_summary"]["ticket_count"] == 50
        assert c.get(API + "/master", headers=headers).status_code == 200
        assert c.get(API + "/master").status_code == 403
        assert not c.get(API + "/datasets").json()["sample_mode"]
        assert c.get(ORDERS).json()["rows"][0]["plan_id"] == "P101"
        c.delete(ORDERS + "/sample", headers=headers).raise_for_status()
        assert c.get(ORDERS, headers=headers).json()["code"] == "SAMPLE_ENDED"
        assert len(c.get(TASKS).json()) == 1


def test_only_newly_lost_routes(workspace):
    _, c, _ = workspace
    data = c.get(API + "/master").json()["data"]
    q = data["quotes"][0]
    # Three routes already have no price. Two boxes may cover the same route.
    quotes = [dict(q, dest_city=f"目的地{i}", unit_price="0" if i < 3 else "90") for i in range(16)]
    before = dict(data, quotes=quotes + [dict(quotes[-1], box_id="B2")])
    after = dict(
        before, geo=[dict(b, enabled="0") if b["box_id"] == "B1" else b for b in data["geo"]]
    )
    lost = lost_routes(before, after, None, None)
    assert len(lost) == 12
    assert not any("目的地15" in line for line in lost)


def test_saved_quote_can_only_be_parked_before_reimport(workspace):
    from alds.adapters.persistence.collaboration import encode
    from alds.domain.master import business_key
    from tests.api.test_simulations import _csv

    _, c, _ = workspace
    url = API + "/master"
    base = c.get(url).raise_for_status().json()
    quote = base["data"]["quotes"][0]
    c.put(
        url,
        json={
            "revision": base["revision"],
            "data": {},
            "quote_changes": {"edits": {"quotes0": None}},
        },
    ).raise_for_status()
    bind_version(c)
    key = encode(business_key("quotes", quote))
    history = API + "/governance/master/quotes"
    old = c.get(history).raise_for_status().json()
    assert old["disabled"][key] == quote
    payload = _csv(list(quote), [list(quote.values())])
    rows = (
        c.post(url + "/quotes/preview", files={"file": ("parked.csv", payload, "text/csv")})
        .raise_for_status()
        .json()
    )
    assert rows[0]["_disabled"] == key
    assert c.get(history).json() == old
    response = c.put(url, json={"revision": old["revision"], "data": base["data"]})
    assert response.json()["code"] == "DISABLED_MASTER"
    choice = dict(action="enable", target=key, revision=old["revision"])
    preview = c.post(history + "/preview", json=choice).raise_for_status().json()
    assert len(preview["changes"]) == 1
    assert c.get(history).json() == old
    c.post(history + "/publish", json=dict(choice, preview=preview["preview"])).raise_for_status()
    assert c.get(history).json()["active"][key] == quote
