from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Barrier

import pytest
from fastapi.testclient import TestClient

from alds.bootstrap.application import create_app
from tests.api.test_personal_workspaces import API, BASE, PASSWORD, bind_version, login, upload
from tests.api.test_security import _settings
from tests.api.test_simulations import _order_csv, _order_row, _seed_datasets


@pytest.fixture(autouse=True)
def server(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALDS_SERVER", "1")
    monkeypatch.setenv("ALDS_PUBLIC_HOST", "192.0.2.10")
    monkeypatch.setenv("ALDS_REQUIRE_LOGIN", "1")
    monkeypatch.setenv("ALDS_PUBLIC_SCHEME", "https")


def test_batches_restart_and_drafts(tmp_path: Path) -> None:
    cfg = _settings(tmp_path)
    app = create_app(cfg)
    with TestClient(app, base_url=BASE) as alice, TestClient(app, base_url=BASE) as bob:
        for client, user in ((alice, "alice"), (bob, "bob")):
            app.state.accounts.manage("create", user, PASSWORD, maintain=user in {"alice", "a"})
            login(client, user)
        upload(alice, "P101")
        first = alice.headers["X-ALDS-Batch"]
        content = _order_csv([_order_row("P101", "01", "10")])
        duplicate = alice.post(
            API + "/orders/import?check_duplicate=true",
            files={"file": ("renamed.csv", content, "text/csv")},
        )
        assert duplicate.status_code == 409
        assert duplicate.json()["details"][0]["value"] == first
        assert bob.get(API + "/batches").json() == []
        assert bob.get(API + "/orders", headers={"X-ALDS-Batch": first}).status_code == 404
        assert bob.get(f"{API}/batches/{first}/revisions/1").status_code == 404
        orders = alice.get(API + "/orders").json()
        rows = orders["rows"]
        rows[0]["qty"] = 23
        assert alice.put(API + "/orders", json={"rows": rows}).status_code == 409
        updated = (
            alice.put(API + "/orders", json={"rows": rows, "revision": 1}).raise_for_status().json()
        )
        assert updated["revision"] == 2
        assert alice.put(API + "/orders", json={"rows": rows, "revision": 1}).status_code == 409
        draft = {"base": "2", "revision": 0, "payload": {"rows": [{"qty": "pending"}]}}
        alice.put(API + "/drafts/orders", json=draft).raise_for_status()
        alice.put(
            API + "/drafts/orders", json=dict(draft, revision=1, preserve=True, payload=None)
        ).raise_for_status()
        assert alice.get(API + "/drafts/orders").json()[0]["payload"] == draft["payload"]
        upload(alice, "P102")
        assert alice.get(API + "/drafts/orders").json() == []
        assert len(alice.get(API + "/batches").json()) == 2
        assert alice.get(API + "/orders").json()["rows"][0]["plan_id"] == "P102"
        assert alice.get(API + "/orders", headers={"X-ALDS-Batch": first}).json()["revision"] == 2
    with TestClient(create_app(cfg), base_url=BASE) as restored:
        login(restored, "alice")
        restored.headers["X-ALDS-Batch"] = first
        assert restored.get(API + "/orders").json()["rows"] == rows
        assert restored.get(API + "/drafts/orders").json()[0]["payload"] == draft["payload"]
        history = [restored.get(f"{API}/batches/{first}/revisions/{i}").json() for i in (1, 2)]
        assert history[0]["lines"] == history[1]["lines"]
        assert history[0]["rows"][0]["qty"] == "10"
        assert history[1]["rows"][0]["qty"] == "23"


def test_simultaneous_drafts_and_order_save(tmp_path: Path) -> None:
    app = create_app(_settings(tmp_path))
    with TestClient(app, base_url=BASE) as a, TestClient(app, base_url=BASE) as b:
        app.state.accounts.manage("create", "alice", PASSWORD, maintain=True)
        for client in (a, b):
            login(client, "alice")
        upload(a, "P101")
        b.headers["X-ALDS-Batch"] = a.headers["X-ALDS-Batch"]
        bind_version(b)
        gate = Barrier(2)

        def race(client: TestClient, qty: int) -> tuple[int, int]:
            rows = client.get(API + "/orders").json()["rows"]
            rows[0]["qty"] = qty
            gate.wait(timeout=10)
            draft = client.put(
                API + "/drafts/orders", json={"base": "1", "revision": 0, "payload": {"rows": rows}}
            )
            gate.wait(timeout=10)
            formal = client.put(API + "/orders", json={"revision": 1, "rows": rows})
            return draft.status_code, formal.status_code

        with ThreadPoolExecutor(2) as pool:
            pairs = list(pool.map(race, [a, b], [20, 30]))
        assert sorted(p[0] for p in pairs) == [200, 409]
        assert sorted(p[1] for p in pairs) == [200, 409]
        copies = a.get(API + "/drafts/orders").json()
        assert {c["payload"]["rows"][0]["qty"] for c in copies} == {20, 30}
        assert sum(bool(c["conflict"]) for c in copies) == 1
        assert a.get(API + "/orders").json()["revision"] == 2
        stale = a.post(API + "/simulations", json={"parameters": {"suppliers": ["S1"]}})
        assert stale.status_code == 409


def test_master_snapshots_and_all_paths(tmp_path: Path) -> None:
    app = create_app(_settings(tmp_path))
    with TestClient(app, base_url=BASE) as client:
        app.state.accounts.manage("create", "alice", PASSWORD, maintain=True)
        login(client, "alice")
        _seed_datasets(client)
        bind_version(client)
        original = client.get(API + "/master").json()
        before = original["revision"]
        repo = app.state.workspaces.original.datasets.repository
        tables, labels, settings = repo.frozen(before)
        assert len(tables["cap"].rows) == 4
        assert settings["alpha"] == "0.9"
        request = {"revision": before, "settings": {**original["settings"], "alpha": "0.70"}}
        changed = client.put(API + "/master", json=request).raise_for_status().json()
        after = changed["revision"]
        assert after != before
        assert client.put(API + "/master", json=request).status_code == 409
        for kind in ("quotes", "cap"):
            assert client.delete(API + "/datasets/" + kind).status_code == 409
        assert (
            client.put(
                API + "/datasets/temperatures", json={"before": labels, "values": labels}
            ).status_code
            == 409
        )
        assert client.get(API + "/master").json()["revision"] == after
        request["revision"] = after
        assert client.put(API + "/master", json=request).json()["revision"] == after
        bind_version(client)
        client.delete(API + "/datasets/cap").raise_for_status()
        assert len(repo.frozen(before)[0]["cap"].rows) == 4
        assert not repo.frozen(repo.revision())[0]["cap"].rows
        assert repo.frozen(before)[2] == settings
        assert repo.frozen(after)[2]["alpha"] == "0.70"
        logs = client.get(API + "/master/logs").json()["items"]
        assert all(row["actor"] == "alice" for row in logs)
        assert any(row["kind"] == "settings" and row["snapshot"] == after for row in logs)
        with closing(app.state.accounts.connect()) as db:
            assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_private_sizes_and_atomic_publication(tmp_path: Path) -> None:
    cfg = _settings(tmp_path)
    app = create_app(cfg)
    with TestClient(app, base_url=BASE) as a, TestClient(app, base_url=BASE) as b:
        for client, user in [(a, "a"), (b, "b")]:
            app.state.accounts.manage("create", user, PASSWORD, maintain=user in {"alice", "a"})
            login(client, user)
        _seed_datasets(a)
        for client in (a, b):
            row = _order_row("P001", "01", "5")
            row["药物SAP编码"] = "NEW"
            data = _order_csv([row])
            batch = (
                client.post(API + "/orders/import", files={"file": ("a.csv", data, "text/csv")})
                .raise_for_status()
                .json()["batch_id"]
            )
            client.headers["X-ALDS-Batch"] = batch
            bind_version(client)
            state = client.get(API + "/orders").json()
            item = dict(
                revision=1,
                product_version=state["product_version"],
                sap_code="NEW",
                action="temporary",
                dimensions=dict(length_mm="10", width_mm="20", height_mm="30"),
            )
            response = client.put(API + "/orders/dimensions", json=item).raise_for_status()
            assert response.json()["revision"] == 2
        old = a.headers["X-ALDS-Batch"]
        other = b.headers["X-ALDS-Batch"]
    with TestClient(create_app(cfg), base_url=BASE) as a:
        login(a, "a")
        a.headers["X-ALDS-Batch"] = old
        bind_version(a)
        assert a.get(API + "/orders").json()["dimension_items"][0]["temporary"]
        item.update(
            revision=2, action="publish", name="新增物料", temperature="2-8℃", dimensions=None
        )
        gate = API + "/orders/dimensions"
        assert a.put(gate, json=item, headers={"X-ALDS-Master": "stale"}).status_code == 409
        assert a.get(API + "/orders").json()["revision"] == 2
        updated = a.put(gate, json=item).raise_for_status().json()
        assert updated["revision"] == 3
        assert a.get(API + "/master/logs").json()["items"][0]["source"] == "order_dimensions"
    with TestClient(create_app(cfg), base_url=BASE) as b:
        login(b, "b")
        b.headers["X-ALDS-Batch"] = other
        state = b.get(API + "/orders").json()
        assert state["revision"] == 3
        assert not any(x["temporary"] for x in state["dimension_items"])
        assert b.get(f"{API}/batches/{other}/revisions/2").json()["sizes"]["NEW"]
        assert not b.get(f"{API}/batches/{other}/revisions/3").json()["sizes"]


def test_import_racing_settings_and_private_master_drafts(tmp_path: Path) -> None:
    app = create_app(_settings(tmp_path))
    with TestClient(app, base_url=BASE) as a, TestClient(app, base_url=BASE) as b:
        for client, user in ((a, "alice"), (b, "bob")):
            app.state.accounts.manage("create", user, PASSWORD, maintain=True)
            login(client, user)
        _seed_datasets(a)
        bind_version(a)
        a.delete(API + "/datasets/cap").raise_for_status()
        for client in (a, b):
            bind_version(client)
        original = a.get(API + "/master").json()
        before = original["revision"]
        draft = {"base": before, "revision": 0, "payload": {"tag": "old"}}
        a.put(API + "/drafts/master", json=draft).raise_for_status()
        a.put(
            API + "/drafts/master",
            json={**draft, "revision": 1, "preserve": True, "payload": {"tag": "new"}},
        ).raise_for_status()
        copies = a.get(API + "/drafts/master").json()
        assert {bool(c["conflict"]): c["payload"]["tag"] for c in copies} == {
            True: "old",
            False: "new",
        }
        assert b.get(API + "/drafts/master").json() == []
        gate = Barrier(2)

        def publish(importing: bool) -> int:
            gate.wait(timeout=10)
            if importing:
                csv = b"supplier_id,box_id,sap_code,max_qty\nS1,B1,SAP1,5\n"
                return a.post(
                    API + "/datasets/cap/import", files={"files": ("cap.csv", csv, "text/csv")}
                ).status_code
            return b.put(
                API + "/master",
                json={"revision": before, "settings": {**original["settings"], "alpha": "0.70"}},
            ).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(publish, [True, False]))
        assert sorted(results) == [200, 409]
        latest = a.get(API + "/master").json()["revision"]
        assert latest != before
        tables, _, settings = app.state.workspaces.original.datasets.repository.frozen(latest)
        assert bool(tables["cap"].rows) == (results[0] == 200)
        assert (settings["alpha"] == "0.70") == (results[1] == 200)
        logs = a.get(API + "/master/logs").json()["items"]
        assert {row["actor"] for row in logs if row["snapshot"] == latest} == {
            "alice" if results[0] == 200 else "bob"
        }


def test_paged_quotes_and_lazy_drafts(tmp_path: Path) -> None:
    app = create_app(_settings(tmp_path))
    with TestClient(app, base_url=BASE) as a, TestClient(app, base_url=BASE) as b:
        for client, name in [(a, "a"), (b, "b")]:
            app.state.accounts.manage("create", name, PASSWORD, maintain=True)
            login(client, name)
        url = API + "/master"
        a.headers["X-ALDS-Page"] = "1"
        summary = a.get(url).raise_for_status()
        base = summary.json()
        assert base["data"]["quotes"] == [] and base["quote_count"] == 24397
        page = url + "/page"
        query = {"revision": base["revision"]}
        first = a.post(page, json=query).raise_for_status()
        print("summary, first page bytes", len(summary.content), len(first.content))
        assert len(summary.content) < 150000 and len(first.content) < 100000
        second = a.post(page, json=dict(query, page=1)).raise_for_status().json()
        assert len(first.json()["rows"]) == len(second["rows"]) == 20
        assert second["rows"][0]["id"] == "quotes20"
        row = second["rows"][0]
        filtered = a.post(
            page, json=dict(query, search=row["dest_city"], supplier=row["supplier_id"])
        ).json()
        assert all(r["supplier_id"] == row["supplier_id"] for r in filtered["rows"])
        patch = {
            "edits": {"quotes20": None, "quotes0": dict(first.json()["rows"][0], unit_price="10")}
        }
        payload = {"quote_changes": patch}
        draft = API + "/drafts/master"
        a.put(
            draft, json=dict(base=base["revision"], revision=0, payload=payload)
        ).raise_for_status()
        index = a.get(draft + "/index").json()
        assert len(index) == 1 and index[0]["available"] and "payload" not in index[0]
        assert b.get(draft + "/content?revision=1").status_code == 409
        assert a.get(draft + "/content?revision=1").json() == payload
        data = base["data"]
        del data["quotes"]
        saved = (
            a.put(url, json=dict(query, data=data, quote_changes=patch)).raise_for_status().json()
        )
        assert saved["quote_count"] == 24396
        assert a.post(page, json=query).status_code == 409
        assert a.put(url, json=dict(query, data=data, quote_changes=patch)).status_code == 409
        assert (
            a.post(page, json={"revision": saved["revision"]}).json()["rows"][0]["unit_price"]
            == "10"
        )


def test_pre_duration_master_snapshot_reopens_without_rewriting_history(tmp_path: Path) -> None:
    cfg = _settings(tmp_path)
    app = create_app(cfg)
    repo = app.state.workspaces.original.datasets.repository
    before = repo.revision()
    with closing(app.state.accounts.connect()) as db:
        db.execute(
            "UPDATE master_snapshot SET settings=json_remove(settings,'$.rules.duration_limit')"
        )
        db.commit()
    restarted = create_app(cfg)
    repo = restarted.state.workspaces.original.datasets.repository
    assert repo.revision() == before
    assert "duration_limit" not in repo.frozen(before)[2]["rules"]
