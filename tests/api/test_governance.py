"""P5 lifecycle and recovery on isolated synthetic workspaces."""

import sqlite3
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from alds.bootstrap.application import create_app
from alds.ops.backup import backup_database, restore_database
from alds.ops.maintenance import ZONE, daily, verify
from tests.api.test_calculations import API, BASE, BODY, URL, login, setup, submit
from tests.api.test_plans import choose, commit, multiple, run
from tests.api.test_security import _settings

G = API + "/governance"


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("ALDS_SERVER", "1")
    monkeypatch.setenv("ALDS_PUBLIC_HOST", "192.0.2.10")
    monkeypatch.setenv("ALDS_PUBLIC_SCHEME", "https")
    monkeypatch.setenv("ALDS_REQUIRE_LOGIN", "1")
    app = create_app(_settings(tmp_path))
    with TestClient(app, base_url=BASE) as a:
        setup(app, a)
        yield app, a, app.state.settings.paths


def test_master_restore(workspace):
    app, a, _ = workspace
    url = G + "/master/quotes"
    geo = G + "/master/geo"
    with TestClient(app, base_url=BASE) as b:
        setup(app, b, "bob")
        assert b.get(url).status_code == 403
    h = a.get(url).raise_for_status().json()
    boxes = a.get(geo).json()["active"]
    body = dict(action="disable", target=next(iter(boxes)), revision=h["revision"])
    assert a.post(geo + "/preview", json=body).raise_for_status().json()["blocked"]
    key = next(iter(h["active"]))
    body["target"] = key

    def apply(change):
        result = a.post(url + "/preview", json=change).raise_for_status().json()
        assert len(result["changes"]) == 1 and not result.get("blocked")
        assert a.post(url + "/publish", json=change).status_code == 409
        payload = dict(change, preview=result["preview"])
        a.post(url + "/publish", json=payload).raise_for_status()
        assert a.post(url + "/publish", json=payload).status_code == 409
        return a.get(url).json()

    disabled = apply(body)
    assert disabled["disabled"][key] == h["active"][key]
    enabled = apply(dict(action="enable", target=key, revision=disabled["revision"]))
    assert enabled["active"] == h["active"]
    restored = apply(
        dict(action="restore", target=disabled["revision"], revision=enabled["revision"])
    )
    assert restored["active"] == disabled["active"]
    assert a.get(geo).json()["active"] == boxes


def test_restore_retains_disabled_box_state(workspace):
    _, client, _ = workspace
    master = API + "/master"
    history = G + "/master/geo"
    initial = client.get(master).raise_for_status().json()
    boxes = initial["data"]["geo"]
    added = dict(boxes[0], box_id="temporarily-paused", enabled="0")
    boxes.append(added)
    client.put(master, json=initial).raise_for_status()
    state = client.get(history).raise_for_status().json()
    key = next(k for k, row in state["active"].items() if row["box_id"] == added["box_id"])
    for action, bucket in (("disable", "disabled"), ("enable", "active")):
        body = dict(action=action, target=key, revision=state["revision"])
        diff = client.post(history + "/preview", json=body).raise_for_status().json()
        assert not diff.get("blocked")
        client.post(
            history + "/publish", json={**body, "preview": diff["preview"]}
        ).raise_for_status()
        state = client.get(history).raise_for_status().json()
        assert state[bucket][key]["enabled"] == "0"


def test_retention(workspace, tmp_path, monkeypatch):
    app, a, paths = workspace
    a.put(API + "/preferences", json={"hidden_order_columns": ["plan_id"]}).raise_for_status()
    master = a.get(API + "/master").json()
    changed = (
        a.put(
            API + "/master",
            json={
                "revision": master["revision"],
                "settings": {**master["settings"], "alpha": "0.70"},
            },
        )
        .raise_for_status()
        .json()
    )
    batch = multiple(a)
    path = run(app, a, "first")
    view = a.get(path).raise_for_status().json()
    sid = view["simulation_id"]
    report = API + "/reports/" + sid
    oid = view["orders"][0]["order_id"]
    choose(a, path, [1])
    commit(a, path, oid, selection_version=1).raise_for_status()
    file = a.get(report + "/appointment").raise_for_status().content
    assert a.post(G + "/plans/" + sid + "/end").status_code == 409
    independent = multiple(a)
    sibling = run(app, a, "sibling")
    choose(a, sibling, [2])
    a.headers["X-ALDS-Batch"] = batch
    monkeypatch.setenv("ALDS_STOP_MIB", "999999999")
    assert a.get(G).json()["critical"]
    assert commit(a, path, oid, selection_version=1).is_success
    a.headers["X-ALDS-Batch"] = independent
    assert (
        commit(a, sibling, view["orders"][1]["order_id"], "new", selection_version=1).status_code
        == 507
    )
    assert a.post(URL, json=BODY, headers={"Idempotency-Key": "low"}).status_code == 507
    assert a.get(report + "/appointment").content == file
    monkeypatch.delenv("ALDS_STOP_MIB")
    # Keep a queued job through restore. Never replay old work on startup.
    multiple(a)
    job = submit(a, "later")
    at = datetime.now(ZONE)
    replica = tmp_path / "replica"
    with pytest.raises(ValueError):
        daily(paths, at, replica)
    assert not a.get(G).json()["last_backup"]
    replica.mkdir()
    daily(paths, at, replica)
    assert a.get(G).json()["replicated"]
    copy = next(replica.iterdir())
    verify(copy)
    recovered = _settings(tmp_path / "restore")
    target = recovered.paths.database_path
    restore_database(copy / "alds.db", target)
    with pytest.raises(FileExistsError):
        restore_database(copy / "alds.db", target)
    with sqlite3.connect(target) as db:
        assert db.execute("SELECT count(*) FROM clinical_session").fetchone()[0] == 0
        assert (
            db.execute("SELECT status FROM calculation_job WHERE id=?", (job["id"],)).fetchone()[0]
            == "interrupted"
        )
        assert (
            db.execute("SELECT content FROM report_file WHERE kind='appointment'").fetchone()[0]
            == file
        )
        assert db.execute("SELECT count(*) FROM order_revision WHERE batch=?", (batch,)).fetchone()[
            0
        ]
        assert db.execute("SELECT count(*) FROM master_change").fetchone()[0]
    db.close()
    with TestClient(create_app(recovered), base_url=BASE) as client:
        client.cookies.update(a.cookies)
        assert client.get(API + "/session").status_code == 401
        login(client, "alice")
        current = client.get(API + "/master").raise_for_status().json()
        assert current["revision"] == changed["revision"]
        assert current["settings"] == changed["settings"]
        assert client.get(API + "/preferences").json()["preferences"]["hidden_order_columns"] == [
            "plan_id"
        ]
        assert client.get(report + "/appointment").raise_for_status().content == file
        assert (
            client.get(report + "/simulation").raise_for_status().content
            == a.get(report + "/simulation").content
        )
    monkeypatch.setenv("ALDS_BACKUP_DAYS", "2")
    daily(paths, at + timedelta(days=89), replica)
    assert a.get(report + "/appointment").content == file
    daily(paths, at + timedelta(days=91), replica)
    assert len(list(replica.iterdir())) == 2
    expired = a.get(API + "/reports").json()[0]
    assert expired["expired"] and expired["cost"]["total"] == 1
    assert expired["cost"]["current"] == view["orders"][0]["current_amount"]
    assert expired["cost"]["orders"] == []
    assert all(expired[key] == [] for key in ("order_ids", "boxes", "carriers", "files"))
    task = a.get(API + "/batches/" + batch).raise_for_status().json()
    assert task["status"] == "expired" and task["files"] == [] and task["shipped"] == 1
    assert task["amount"] == expired["cost"]["current"]
    a.headers["X-ALDS-Batch"] = independent
    choose(a, sibling, [1], 1)
    assert commit(a, sibling, oid, "after-expiry", selection_version=2).is_success
    assert a.get(report + "/appointment").status_code == 404
    assert a.post(report + "/batches/remaining").status_code == 404
    assert a.post(G + "/plans/" + sid + "/purge").status_code == 409
    config = next(replica.iterdir()) / "config.json"
    config.write_text("{}")
    with pytest.raises(ValueError):
        verify(config.parent)


def test_end_and_remind(workspace):
    app, a, paths = workspace
    first = run(app, a, "original")
    url = G + "/plans/" + first.split("/")[-1]
    a.post(url + "/end").raise_for_status()
    assert a.get(first).status_code >= 400
    a.post(url + "/reopen").raise_for_status()
    a.get(first).raise_for_status()
    a.post(url + "/end").raise_for_status()
    active_batch = multiple(a)
    second = run(app, a, "second")
    failed_batch = multiple(a)
    failed = submit(a, "fail")
    q = app.state.calculations
    q.finish(q.claim("worker"), "failed")
    with q.connect(True) as db:
        db.execute("UPDATE shipment_plan SET touched=1")
    assert a.get(G).json()["reminders"] == 1
    assert a.get(G).json()["oldest"][0]["id"] == second.split("/")[-1]
    assert a.get(API + "/batches/" + active_batch).json()["reminder"]
    now = datetime.now(ZONE)
    daily(paths, now + timedelta(days=8))
    assert a.get(URL + "/" + failed["id"]).status_code == 404
    assert a.get(API + "/batches/" + failed_batch).json()["status"] == "review"
    assert a.get(API + "/orders").json()["rows"][0]["plan_id"] == "P101"
    assert a.get(URL + "/" + first.split("/")[-1]).json()["status"] == "ended"
    daily(paths, now + timedelta(days=16))
    assert a.post(url + "/reopen").status_code == 404
    a.headers["X-ALDS-Batch"] = active_batch
    a.get(second).raise_for_status()


def test_preview_against_new_settings(workspace):
    _, a, _ = workspace
    master = API + "/master"
    original = a.get(master).json()
    url = G + "/master/quotes"
    data = a.get(url).json()
    change = dict(action="disable", target=next(iter(data["active"])), revision=data["revision"])
    change["preview"] = a.post(url + "/preview", json=change).raise_for_status().json()["preview"]
    settings = {**original["settings"], "alpha": "0.70"}
    revision = (
        a.put(master, json=dict(revision=data["revision"], settings=settings))
        .raise_for_status()
        .json()["revision"]
    )
    assert a.post(url + "/publish", json=change).status_code == 409
    change["revision"] = revision
    assert a.post(url + "/publish", json=change).status_code == 409
    change["preview"] = a.post(url + "/preview", json=change).raise_for_status().json()["preview"]
    a.post(url + "/publish", json=change).raise_for_status()
    assert a.get(master).json()["settings"]["alpha"] == "0.70"
    url = G + "/master/settings"
    restore = dict(
        action="restore", target=original["revision"], revision=a.get(master).json()["revision"]
    )
    restore["preview"] = a.post(url + "/preview", json=restore).raise_for_status().json()["preview"]
    a.post(url + "/publish", json=restore).raise_for_status()
    assert a.get(master).json()["settings"] == original["settings"]
    assert change["target"] in a.get(G + "/master/quotes").json()["disabled"]


def test_cleanup_only_after_valid_backup(workspace, tmp_path):
    app, a, paths = workspace
    sid = run(app, a, "end").split("/")[-1]
    url = G + "/plans/" + sid
    assert a.post(url + "/purge").status_code == 409
    a.post(url + "/end").raise_for_status()
    with TestClient(app, base_url=BASE) as b:
        setup(app, b, "bob")
        assert b.post(url + "/purge").status_code == 404
    later = datetime.now(ZONE) + timedelta(days=40)
    log = paths.log_dir / "alds.log.2020-01-01"
    log.parent.mkdir(exist_ok=True)
    log.write_text("synthetic")
    with pytest.raises(ValueError):
        daily(paths, later, tmp_path / "missing")
    assert log.exists()
    assert a.get(URL + "/" + sid).json()["status"] == "ended"
    a.post(url + "/purge").raise_for_status()
    assert a.get(URL + "/" + sid).status_code == 404
    daily(paths, later)
    assert not log.exists()


def test_master_change_cannot_discard_draft_or_change_saved_adjustment(workspace):
    from urllib.parse import quote

    app, a, _ = workspace
    path = run(app, a, "stale")
    sid = path.split("/")[-1]
    end = G + "/plans/" + sid + "/end"
    order = path + "/orders/" + quote(a.get(path).json()["orders"][0]["order_id"], safe="")
    saved = (
        a.patch(order, json={"expected_revision": 0, "supplier_id": "S2"})
        .raise_for_status()
        .json()["order"]
    )
    a.post(
        order + "/preview", json={"expected_revision": 1, "supplier_id": "S1"}
    ).raise_for_status()
    assert a.post(end + "?discard_stale_drafts=true").status_code == 409
    master = a.get(API + "/master").json()
    a.put(
        API + "/master",
        json={"revision": master["revision"], "settings": {**master["settings"], "alpha": "0.70"}},
    ).raise_for_status()
    assert a.post(end).status_code == 409
    assert a.get(URL + "/" + sid).json()["draft_count"] == 1
    assert a.post(end + "?discard_stale_drafts=true").status_code == 409
    view = a.get(path).raise_for_status().json()
    assert not view["expired"] and view["orders"][0]["draft_id"]
    a.post(
        order + "/discard", json={"expected_revision": 1, "draft_id": view["orders"][0]["draft_id"]}
    ).raise_for_status()
    a.post(end).raise_for_status()
    a.post(G + "/plans/" + sid + "/reopen").raise_for_status()
    assert a.get(path).raise_for_status().json()["orders"][0] == saved


def test_ended_pagination(workspace):
    app, a, _ = workspace
    sid = run(app, a, "oldest").split("/")[-1]
    a.post(G + "/plans/" + sid + "/end").raise_for_status()
    with app.state.calculations.connect(True) as db:
        db.executemany(
            """INSERT INTO calculation_job
            (id,owner,batch,revision,master,engine,params,digest,status,created)
        SELECT ?,owner,batch,revision,master,engine,params,digest,status,created
        FROM calculation_job WHERE id=?""",
            [(f"recent{i}", sid) for i in range(51)],
        )
    assert len(a.get(URL).json()) == 50
    assert [j["id"] for j in a.get(URL + "?ended=true&offset=50").json()] == ["recent0", sid]
    assert a.get(URL + "?offset=-1").status_code == 422
    # A legacy batch with multiple results remains inspectable, never auto-selected.
    assert a.post(G + "/plans/" + sid + "/reopen").status_code == 409
    assert len(a.get(URL + "?ended=true&offset=50").json()) == 2


def _legacy_result(queue, source, second):
    with queue.connect(True) as db:
        db.execute(
            """INSERT INTO calculation_job
            (id,owner,batch,revision,master,engine,params,digest,status,created,started,finished,result)
            SELECT ?,owner,batch,revision,master,engine,params,digest,
                   'running',created,started,finished,result
            FROM calculation_job WHERE id=?""",
            (second, source),
        )
        db.execute("UPDATE calculation_job SET status='succeeded' WHERE id=?", (second,))


def test_bounded_plan_and_batch_cache(workspace):
    app, a, _ = workspace
    cache = app.state.personal
    cache._limit = 1
    batch = multiple(a)
    overview = a.get(API + "/datasets").json()
    first = run(app, a, "first")
    _legacy_result(app.state.calculations, first.split("/")[-1], "legacy")
    second = API + "/simulations/legacy"
    key = next(k for k in cache._users if k[1] == batch)
    spaces = cache._users[key]
    store = spaces.original.simulations._store
    store._limit = 1
    view = a.get(first).raise_for_status().json()
    with store.pin(view["simulation_id"]):
        a.get(second).raise_for_status()
        assert list(store._items) == [view["simulation_id"]]
    a.get(second).raise_for_status()
    assert list(store._items) == [second.split("/")[-1]]
    assert a.get(first).json() == view
    with cache.lease(*key):
        assert a.get(API + "/batches").status_code == 503
        assert cache._users[key] is spaces
    a.get(API + "/batches").raise_for_status()
    assert key not in cache._users and spaces.original.simulations.jobs.closed
    a.headers["X-ALDS-Workspace"] = overview["workspace_id"]
    assert a.get(first).raise_for_status().json() == view
    assert len(cache._users) == 1


def test_upgrade_multi_result_from_backup_preserves_reports_and_unconfirmed(workspace, tmp_path):
    app, a, paths = workspace
    batch = a.headers["X-ALDS-Batch"]
    path = run(app, a, "archived")
    sid = path.split("/")[-1]
    oid = a.get(path).json()["orders"][0]["order_id"]
    summary = commit(a, path, oid).raise_for_status().json()
    report = API + "/reports/" + sid
    originals = {k: a.get(report + "/" + k).raise_for_status().content for k in summary["files"]}
    _legacy_result(app.state.calculations, sid, "unfinished")
    unfinished = API + "/simulations/unfinished"
    saved = (
        a.patch(unfinished + "/orders/" + oid, json={"supplier_id": "S1", "expected_revision": 0})
        .raise_for_status()
        .json()["order"]
    )
    # Remove only the new task migration from a synthetic copy to emulate the old schema.
    legacy = backup_database(paths.database_path, tmp_path / "legacy")
    with sqlite3.connect(legacy) as db:
        db.execute("DROP INDEX task_attempts")
        db.execute("DROP TABLE task_numbers")
        for column in ("sheet", "origin", "suppliers", "abandoned", "editor", "edit_until"):
            db.execute(f"ALTER TABLE order_batch DROP COLUMN {column}")
        for column in ("included_count", "deferred_count"):
            db.execute(f"ALTER TABLE calculation_job DROP COLUMN {column}")
        db.execute("DELETE FROM schema_meta WHERE key='tasks'")
        db.execute("""UPDATE shipment_report SET summary=json_set(
            json_remove(summary,'$.files','$.carriers','$.batch_number','$.filename'),
            '$.duplicate',0)""")
        db.execute("""UPDATE calculation_job SET
            result=json_remove(result,'$.pending_orders','$.review_issues')""")
    restored = _settings(tmp_path / "upgrade")
    restore_database(legacy, restored.paths.database_path)
    with TestClient(create_app(restored), base_url=BASE) as client:
        login(client, "alice")
        client.headers["X-ALDS-Batch"] = batch
        rows = client.get(API + "/batches").raise_for_status().json()
        assert {(row["job_id"], row["status"]) for row in rows} == {
            (sid, "confirmed"),
            ("unfinished", "pending"),
        }
        url = API + "/batches/" + batch
        assert client.get(url).json()["code"] == "LEGACY_RESULTS"
        assert client.get(url + "?result=" + sid).json()["amount"] == summary["cost"]["current"]
        assert {"adjust", "confirm"} <= set(
            client.get(url + "?result=unfinished").json()["actions"]
        )
        assert client.get(unfinished).json()["orders"][0] == saved
        assert client.get(path).json()["committed"]
        assert client.get(API + "/reports").json()[0]["cost"] == summary["cost"]
        for kind, content in originals.items():
            assert client.get(report + "/" + kind).content == content
        assert client.post(URL, json=BODY, headers={"Idempotency-Key": "again"}).status_code == 409
        assert client.post(url + "/purge").status_code == 409
        assert list(restored.paths.backup_dir.glob("before-tasks/alds-*.db"))
