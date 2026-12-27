"""Synthetic workspaces exercising races across independent API and worker lifetimes."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from threading import Barrier, Event
from time import time

import pytest
from fastapi.testclient import TestClient

from alds.adapters.persistence.calculations import LIMIT
from alds.bootstrap.application import create_app
from alds.ops.backup import backup_database, restore_database
from alds.ops.calculator import execute, solve
from tests.api.test_personal_workspaces import API, BASE, PASSWORD, bind_version, login, upload
from tests.api.test_security import _settings
from tests.api.test_simulations import _seed_datasets

URL = API + "/calculation-jobs"
BODY = {"parameters": {"suppliers": ["S1", "S2"]}}


@pytest.fixture(autouse=True)
def server(monkeypatch):
    monkeypatch.setenv("ALDS_SERVER", "1")
    monkeypatch.setenv("ALDS_PUBLIC_HOST", "192.0.2.10")
    monkeypatch.setenv("ALDS_REQUIRE_LOGIN", "1")
    monkeypatch.setenv("ALDS_PUBLIC_SCHEME", "https")


def submit(client, key):
    r = client.post(URL, json=BODY, headers={"Idempotency-Key": key})
    assert r.status_code == 202, r.text
    return r.json()


def setup(app, client, name="alice"):
    app.state.accounts.manage(
        "create", name, PASSWORD, maintain=name == "alice", admin=name == "alice"
    )
    login(client, name)
    if name == "alice":
        _seed_datasets(client)
    upload(client, "P101")


def test_five_concurrent_owners_fifo_and_retries(tmp_path: Path):
    app = create_app(_settings(tmp_path))
    q = app.state.calculations
    with ExitStack() as stack:
        clients = [stack.enter_context(TestClient(app, base_url=BASE)) for _ in range(5)]
        for client, name in zip(clients, ["alice", "bob", "c", "d", "e"], strict=True):
            setup(app, client, name)
        gate = Barrier(5)

        def send(client):
            gate.wait(timeout=10)
            return submit(client, "same")

        with ThreadPoolExecutor(5) as pool:
            jobs = list(pool.map(send, clients))
        assert sorted(submit(c, "alias")["position"] for c in clients) == [1, 2, 3, 4, 5]
        assert len({j["id"] for j in jobs}) == 5
        a, b = clients[:2]
        jid = jobs[0]["id"]
        assert b.get(URL + "/" + jid).status_code == 404
        assert b.post(URL + "/" + jid + "/cancel").status_code == 404
        assert (
            a.post(
                URL, json={"parameters": {"suppliers": ["S1"]}}, headers={"Idempotency-Key": "same"}
            ).status_code
            == 409
        )
        assert a.post(API + "/simulations", json=BODY).status_code == 409
        assert a.post(URL + "/" + jid + "/cancel").json()["status"] == "cancelled"
        assert submit(a, "alias")["id"] == jid
        for job in sorted(jobs[1:], key=lambda j: j["created"]):
            with ThreadPoolExecutor(2) as pool:
                claimed = [r for r in pool.map(q.claim, ["w1", "w2"]) if r]
            assert len(claimed) == 1 and claimed[0]["id"] == job["id"]
            work = claimed[0]
            assert q.finish(work, "succeeded", result=solve(q, work))
            assert not q.finish(work, "failed")
            assert a.get(API + "/simulations/" + work["id"]).status_code == 404
            client = clients[jobs.index(job)]
            assert client.get(API + "/simulations/" + work["id"]).status_code == 200
            assert client.post(URL + "/" + work["id"] + "/cancel").status_code == 409
        assert q.claim("idle") is None


def test_restart_frozen_input_and_original_result(tmp_path: Path):
    cfg = _settings(tmp_path)
    app = create_app(cfg)
    q = app.state.calculations
    with TestClient(app, base_url=BASE) as a:
        setup(app, a)
        jid = submit(a, "one")["id"]
        batch = a.headers["X-ALDS-Batch"]
        master = a.get(API + "/master").json()
        master["data"]["quotes"][0]["unit_price"] = "150.00"
        a.put(
            API + "/master", json={"revision": master["revision"], "data": master["data"]}
        ).raise_for_status()
        bind_version(a)
        assert a.post(URL, json=BODY, headers={"Idempotency-Key": "two"}).status_code == 409
        job = q.claim("independent")
        assert job["id"] == jid
        rows = a.get(API + "/orders").json()["rows"]
        rows[0]["qty"] = 51
        assert a.put(API + "/orders", json={"revision": 1, "rows": rows}).status_code == 409
        a.post(API + "/session/logout").raise_for_status()
    # API restart does not reset a healthy lease. The worker uses another connection.
    app = create_app(cfg)
    assert app.state.calculations.claim("other") is None
    execute(q, job, Event())
    assert q.get(job["owner"], jid)["status"] == "succeeded"
    with TestClient(app, base_url=BASE) as a:
        login(a, "alice")
        a.headers["X-ALDS-Batch"] = batch
        assert len(a.get(URL).json()) == 1
        assert not a.get(URL + "/" + jid).json()["stale"]
        path = API + "/simulations/" + jid
        result = a.get(path).raise_for_status().json()
        assert not result["expired"]
        assert result["orders"][0]["rows"][0]["qty"] == "10"
        bind_version(a)
        assert a.post(URL, json=BODY, headers={"Idempotency-Key": "three"}).status_code == 409
        assert a.put(API + "/orders", json={"revision": 1, "rows": rows}).status_code == 409
        assert a.get(path).json() == result
        assert q.claim("next") is None
        upload(a, "P101")
        current = submit(a, "new-upload")
        assert current["batch"] != batch
        assert current["master"] != job["master"]


def test_lost_lease_timeout_cancellation_and_restore(tmp_path: Path):
    app = create_app(_settings(tmp_path))
    q = app.state.calculations
    with TestClient(app, base_url=BASE) as a:
        setup(app, a)
        jid = submit(a, "one")["id"]
        old = q.claim("lost")
        with q.connect(True) as db:
            db.execute("UPDATE calculation_job SET heartbeat=0")
        assert q.claim("next") is None
        assert a.get(URL + "/" + jid).json()["status"] == "interrupted"
        a.post(URL + "/" + jid + "/resume").raise_for_status()
        new = q.claim("next")
        assert new["attempt"] == 2
        assert not q.pulse(old) and not q.finish(old, "succeeded", result="{}")
        q.progress(new, "正在装箱")
        q.progress(old, "过期进度")
        assert a.get(URL + "/" + jid).json()["message"] == "正在装箱"
        assert q.pulse(new)
        assert a.post(URL + "/" + jid + "/cancel").json()["status"] == "cancelling"
        assert not q.finish(new, "succeeded", result="{}")
        assert a.get(URL + "/" + jid).json()["status"] == "cancelled"
        retry = submit(a, "two")["id"]
        for i in (1, 2):
            task = q.claim("retry")
            assert task["attempt"] == i
            q.finish(task, "engine_error")
        assert a.get(URL + "/" + retry).json()["status"] == "failed"
        timed = submit(a, "three")["id"]
        task = q.claim("timed")
        task["started"] = time() - LIMIT - 1
        assert not q.finish(task, "succeeded", result="{}")
        assert a.get(URL + "/" + timed).json()["status"] == "timeout"
        submit(a, "four")
        backup = backup_database(q.path, tmp_path / "copy")
        restore_database(backup, tmp_path / "restored" / "data" / "alds.db")
        restored = create_app(_settings(tmp_path / "restored")).state.calculations
        assert restored.claim("worker") is None
        assert restored.get(old["owner"], submit(a, "four")["id"])["status"] == "interrupted"


def test_price_change_during_solve_and_submission_limits(tmp_path: Path, monkeypatch):
    from alds.application import simulations

    app = create_app(_settings(tmp_path))
    q = app.state.calculations
    with TestClient(app, base_url=BASE) as a:
        setup(app, a)
        original = simulations.run_scope
        entered, release = Event(), Event()

        def pause(*args, **kwargs):
            entered.set()
            assert release.wait(15)
            return original(*args, **kwargs)

        monkeypatch.setattr(simulations, "run_scope", pause)
        jid = submit(a, "price")["id"]
        job = q.claim("compute")
        with ThreadPoolExecutor(1) as pool:
            result = pool.submit(solve, q, job)
            try:
                assert entered.wait(10)
                assert "参选供应商" in a.get(URL + "/" + jid).json()["message"]
                master = a.get(API + "/master").json()
                for quote in master["data"]["quotes"]:
                    quote["unit_price"] = "155.00"
                a.put(
                    API + "/master", json={"revision": master["revision"], "data": master["data"]}
                ).raise_for_status()
                assert submit(a, "price")["id"] == jid
                assert a.post(URL, json=BODY, headers={"Idempotency-Key": "new"}).status_code == 409
            finally:
                release.set()
            assert q.finish(job, "succeeded", result=result.result())
            assert a.get(URL + "/" + jid).json()["message"] is None
        path = API + "/simulations/"
        old = a.get(path + jid).raise_for_status().json()
        assert not old["expired"]
        upload(a, "P101")
        newer = submit(a, "new")
        job = q.claim("compute")
        assert q.finish(job, "succeeded", result=solve(q, job))
        fresh = a.get(path + newer["id"]).raise_for_status().json()
        assert not fresh["expired"]
        assert old["cost_summary"]["current"] != fresh["cost_summary"]["current"]
        for i in range(6):
            upload(a, "P101")
            r = a.post(
                URL,
                headers={"Idempotency-Key": str(i)},
                json={"parameters": {"suppliers": ["S1"], "default_origin_city": "苏州"}},
            )
            assert r.status_code == (202 if i < 5 else 429)


def _preview_session():
    from threading import RLock
    from types import SimpleNamespace

    comparison = {
        "order_id": "one",
        "selected_supplier": "A",
        "proposals": [
            {"supplier_id": "A", "complete": False, "under_constraint": False, "total_amount": None}
        ],
    }
    return SimpleNamespace(
        lock=RLock(),
        context={},
        result={"comparisons": [comparison], "units": []},
        parameters=SimpleNamespace(mode="enforce_3d"),
        pending={},
        expired=False,
        revisions={},
    )


def test_preview_capacity_is_shared_and_released(monkeypatch):
    from alds.application.packing_jobs import PackingJobs
    from alds.shared.errors import AppError

    workers = [PackingJobs() for _ in range(3)]
    release = Event()
    monkeypatch.setattr(PackingJobs, "_compute", lambda *_: release.wait(10))
    session = _preview_session()
    try:
        for worker in workers[:2]:
            worker.submit(session, "one", 0, False)
        with pytest.raises(AppError) as error:
            workers[2].submit(session, "one", 0, False)
        assert error.value.status_code == 429
        release.set()
        workers[0].close()
        assert workers[2].submit(session, "one", 0, False)
    finally:
        release.set()
        for worker in workers:
            worker.close()


def test_stale_preview_releases_workspace_capacity_without_delete(monkeypatch):
    from alds.application import packing_jobs
    from alds.shared.errors import AppError

    monkeypatch.setattr(packing_jobs, "PACKING_JOB_LIMIT", 1)
    jobs = packing_jobs.PackingJobs()
    session = _preview_session()
    release = Event()
    try:
        # Hold the sole worker until the queued preview has become stale.
        jobs.queue.submit(release.wait, 10)
        jid = jobs.submit(session, "one", 0, False)
        queued = jobs.get(jid)
        session.pending["one"] = "draft"
        with pytest.raises(AppError) as stale:
            jobs.status(jid)
        assert (stale.value.code, stale.value.status_code) == ("STALE_JOB", 409)
        release.set()
        assert not jobs.queue.submit(jobs.busy).result(timeout=5)
        assert queued["plans"] == []

        session.pending.clear()
        with pytest.raises(AppError) as discarded:
            jobs.plans(jid)
        assert discarded.value.code == "STALE_JOB"
        replacement = jobs.submit(session, "one", 0, False)
        status = jobs.queue.submit(jobs.status, replacement).result(timeout=5)
        assert status["status"] == "DONE"
        assert [p["status"] for p in jobs.plans(replacement)] == ["VALIDATION_FAILED"]
    finally:
        release.set()
        jobs.close()


def test_five_simultaneous_logins(tmp_path):
    app = create_app(_settings(tmp_path))
    with ExitStack() as stack:
        clients = [stack.enter_context(TestClient(app, base_url=BASE)) for _ in range(5)]
        for i in range(5):
            app.state.accounts.manage("create", f"operator{i}", PASSWORD)
        gate = Barrier(5)

        def sign_in(index):
            gate.wait(timeout=10)
            login(clients[index], f"operator{index}")
            return clients[index].headers["X-ALDS-Token"]

        with ThreadPoolExecutor(5) as pool:
            assert len(set(pool.map(sign_in, range(5)))) == 5
