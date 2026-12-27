import time

import pytest
from fastapi.testclient import TestClient

from commercial import ocr_jobs, ocr_review
from commercial.application import create_app
from commercial.samples import seed

BASE = "/api/v1/"
TEXT = (
    "Site: A\n原单号：TEST-021\n客户：示例客户甲\n完整地址：苏州市示例路1号\n"
    "物料编码：DEMO-01 批号：L201 数量：164 单位：盒"
)


def wait(c, job):
    for _ in range(200):
        result = c.get(BASE + "ocr/jobs/" + job["task"]).raise_for_status().json()
        if result["state"] == "completed":
            return result
        assert result["state"] != "failed", result
        time.sleep(0.005)
    raise AssertionError("job did not finish")


@pytest.fixture(params=["uat", "live"])
def session(tmp_path, monkeypatch, request):
    live = request.param == "live"
    monkeypatch.setenv("COMMERCIAL_OCR_MODE", "rapid")
    monkeypatch.setenv("COMMERCIAL_OCR_UAT", "0" if live else "1")
    monkeypatch.setenv("COMMERCIAL_OCR_LIVE", "1" if live else "0")
    if live:
        seed(tmp_path / "commercial.sqlite3")
    monkeypatch.setattr(ocr_jobs, "page_count", lambda data: 1)
    monkeypatch.setattr(ocr_jobs, "text_layers", lambda *_: [(TEXT, False)])
    monkeypatch.setattr(
        ocr_review.subprocess, "check_output", lambda *args, **kwargs: b"\x89PNG\r\n\x1a\n"
    )
    with TestClient(create_app(tmp_path)) as c:
        real = c.get(BASE + "workspace").json()
        assert bool(real.get("ocr_review")) == live
        c.headers["X-Commercial-Token"] = real["token"]
        if not live:
            c.params = {"sample_id": c.post(BASE + "sample").json()["id"]}
        work = c.get(BASE + "workspace").json()
        assert work["ocr_review"]
        c.headers["X-Commercial-Token"] = work["token"]
        files = {"file": ("mock.pdf", b"%PDF-1.4")}
        assert c.post(BASE + "sources", files=files).status_code == 422
        job = c.post(BASE + "ocr/import", files=files).raise_for_status().json()
        result = wait(c, job)
        source = f"ocr-{job['sid']}-{result['version']}"
        url = BASE + "ocr/review/" + source
        prepared = c.get(url).raise_for_status().json()
        line = prepared["lines"][0]
        assert line["数量"] == line["单位"] == "" and line["原始数量"] == "164"
        assert "核定" in line["OCR疑点"]
        draft = dict(
            name="测试",
            date="2026-12-22",
            period="上午",
            lines=[line],
            sources=[source],
            catalog_version=work["masters"]["version"],
        )
        yield c, url, draft


def check(c, url, draft):
    page = c.get(url + "/pages/1").raise_for_status()
    line = draft["lines"][0]
    line.update(
        数量="2",
        单位="箱",
        修订原因="仓库核实两箱",
        修订确认="是",
        核对="是",
        核对版本=str(draft["catalog_version"]),
    )
    payload = dict(
        line=line,
        verified=True,
        resolved=True,
        pages={1: page.headers["X-Page-Proof"]},
        catalog_version=draft["catalog_version"],
    )
    proof = c.post(url + "/lines/0", json=payload).raise_for_status().json()["proof"]
    line["OCR回执"] = proof
    return payload


def test_ocr_requires_original_and_explicit_correction(session):
    c, url, draft = session
    body = check(c, url, draft)
    for patch in [
        {"pages": {}},
        {"verified": False},
        {"resolved": False},
        {"pages": {"1": "forged"}},
    ]:
        assert c.post(url + "/lines/0", json={**body, **patch}).status_code == 422
    for patch in [
        {"单位": "盒"},
        {"数量": "0"},
        {"修订原因": ""},
        {"修订确认": ""},
        {"物料编码": "unknown"},
    ]:
        assert (
            c.post(url + "/lines/0", json={**body, "line": {**body["line"], **patch}}).status_code
            == 422
        )
    assert c.get(url + "/pages/2").status_code == 422


def test_ocr_lock_and_history(session):
    c, url, draft = session
    check(c, url, draft)
    lock = BASE + "batches"
    missing = c.post(lock, params={"confirm": True}, json=draft)
    assert missing.status_code == 422
    assert missing.json()["detail"] == "请先保存并校验 OCR 草稿"
    saved = c.post(lock, json=draft).raise_for_status().json()
    assert saved["issues"] == []
    assert saved["lines"][0]["OCR回执"]
    params = {"confirm": True, "key": saved["id"]}
    for patch in [
        {"OCR回执": ""},
        {"数量": "3"},
        {"核对": ""},
        {"修订原因": "篡改"},
        {"核对版本": "888"},
    ]:
        altered = {**saved, "lines": [{**saved["lines"][0], **patch}]}
        rejected = c.post(lock, params=params, json=altered)
        assert rejected.status_code == 422
        assert "请填写修订原因并确认原单差异" in rejected.json()["detail"]
    for lines in [[], saved["lines"] * 2]:
        rejected = c.post(lock, params=params, json={**saved, "lines": lines})
        assert rejected.status_code == 422
        assert "来源" in rejected.json()["detail"]
    locked = (
        c.post(lock, params={"confirm": True, "key": saved["id"]}, json=saved)
        .raise_for_status()
        .json()
    )
    assert locked["confirmed"]
    assert locked["lines"][0]["修订原因"] == "仓库核实两箱"
    assert c.post(lock, params={"confirm": True, "key": saved["id"]}, json=saved).status_code == 409
    assert c.get(BASE + "batches/" + saved["id"]).json() == locked


def test_ocr_stale_version_cannot_lock(session):
    c, url, draft = session
    check(c, url, draft)
    sid = draft["sources"][0].split("-")[1]
    new = (
        c.post(BASE + "ocr/jobs", params=dict(sid=sid, reprocess="a" * 32))
        .raise_for_status()
        .json()
    )
    assert wait(c, new)["version"] == 2
    assert c.get(url).status_code == 409
    assert c.get(url + "/pages/1").status_code == 200
    assert c.post(BASE + "batches", params={"confirm": True}, json=draft).status_code == 409


def test_ocr_stale_master_cannot_lock(session):
    c, url, draft = session
    body = check(c, url, draft)
    masters = c.get(BASE + "workspace").json()["masters"]
    c.put(BASE + "masters", json=masters).raise_for_status()
    assert c.post(url + "/lines/0", json=body).status_code == 409
    assert c.post(BASE + "batches", params={"confirm": True}, json=draft).status_code == 409


def test_live_restart_rollback_and_missing_evidence(tmp_path, monkeypatch):
    monkeypatch.setenv("COMMERCIAL_OCR_MODE", "rapid")
    monkeypatch.setenv("COMMERCIAL_OCR_LIVE", "1")
    monkeypatch.delenv("COMMERCIAL_OCR_UAT", raising=False)
    monkeypatch.setattr(ocr_jobs, "page_count", lambda data: 1)
    monkeypatch.setattr(ocr_jobs, "text_layers", lambda *_: [(TEXT, False)])
    monkeypatch.setattr(
        ocr_review.subprocess, "check_output", lambda *args, **kwargs: b"\x89PNG\r\n\x1a\n"
    )
    path = tmp_path / "commercial.sqlite3"
    seed(path)
    with TestClient(create_app(tmp_path)) as c:
        w = c.get(BASE + "workspace").json()
        c.headers["X-Commercial-Token"] = w["token"]
        files = {"file": ("scan.pdf", b"%PDF-1.4")}
        job = c.post(BASE + "ocr/import", files=files).raise_for_status().json()
        result = wait(c, job)
        assert not result["preview_only"]
        source = f"ocr-{job['sid']}-1"
        url = BASE + "ocr/review/" + source
        draft = dict(
            name="正式工作区",
            date="2026-12-22",
            period="上午",
            lines=c.get(url).json()["lines"],
            sources=[source],
            catalog_version=w["masters"]["version"],
        )
        check(c, url, draft)
        saved = c.post(BASE + "batches", json=draft).raise_for_status().json()
        sample = c.post(BASE + "sample").json()["id"]
        c.params = {"sample_id": sample}
        demo = c.get(BASE + "workspace").json()
        assert "ocr_review" not in demo
        c.headers["X-Commercial-Token"] = demo["token"]
        assert c.get(url).status_code == 403
        assert c.post(BASE + "ocr/import", files=files).status_code == 403

    lock = BASE + "batches?confirm=true&key=" + saved["id"]
    monkeypatch.setenv("COMMERCIAL_OCR_MODE", "legacy")
    with TestClient(create_app(tmp_path)) as c:
        legacy = c.get(BASE + "workspace").json()
        c.headers["X-Commercial-Token"] = legacy["token"]
        assert "ocr_review" not in legacy and c.get(url).status_code == 404
        assert c.get(BASE + "batches/" + saved["id"]).json() == saved
        assert c.post(lock, json=saved).status_code == 422

    monkeypatch.setenv("COMMERCIAL_OCR_MODE", "rapid")
    with TestClient(create_app(tmp_path)) as c:
        c.headers["X-Commercial-Token"] = w["token"]
        assert c.get(url).status_code == 403
        c.headers["X-Commercial-Token"] = c.get(BASE + "workspace").json()["token"]
        assert c.get(url + "/pages/1").status_code == 200
        assert wait(c, c.post(BASE + "ocr/import", files=files).json())["version"] == 1
        with ocr_review.versions.store(path) as db:
            db.execute("UPDATE uploads SET pdf=?", (b"bad",))
        assert c.post(lock, json=saved).status_code == 404
        with ocr_review.versions.store(path) as db:
            db.execute("UPDATE uploads SET pdf=?", (b"%PDF-1.4",))
        assert c.post(lock, json=saved).raise_for_status().json()["confirmed"]


@pytest.mark.parametrize("mode", ["legacy", "shadow", "rapid"])
def test_conflicting_scopes_fail_closed(tmp_path, monkeypatch, mode):
    monkeypatch.setenv("COMMERCIAL_OCR_MODE", mode)
    monkeypatch.setenv("COMMERCIAL_OCR_UAT", "1")
    monkeypatch.setenv("COMMERCIAL_OCR_LIVE", "1")
    with TestClient(create_app(tmp_path)) as c:
        assert "ocr_review" not in c.get(BASE + "workspace").json()
        assert c.get(BASE + "ocr/jobs/unknown").status_code == 404
    assert not (tmp_path / "commercial.ocr.sqlite3").exists()


def test_live_capacity_refuses_upload_without_writing(tmp_path, monkeypatch):
    monkeypatch.setenv("COMMERCIAL_OCR_MODE", "rapid")
    monkeypatch.setenv("COMMERCIAL_OCR_LIVE", "1")
    monkeypatch.delenv("COMMERCIAL_OCR_UAT", raising=False)
    monkeypatch.setattr(ocr_review.versions, "LIVE_LIMIT", 1)
    with TestClient(create_app(tmp_path)) as c:
        c.headers["X-Commercial-Token"] = c.get(BASE + "workspace").json()["token"]
        files = {"file": ("scan.pdf", b"%PDF-1.4")}
        assert c.post(BASE + "ocr/import", files=files).status_code == 507
        with ocr_review.versions.store(tmp_path / "commercial.sqlite3") as db:
            assert db.execute("SELECT COUNT(*) FROM uploads").fetchone()[0] == 0


def test_summary_cannot_be_corrected_into_one_sku(session, monkeypatch):
    c, _, draft = session
    text = TEXT.replace("DEMO-01", "DEMO-01、B").replace("164 单位：盒", "8 单位：箱")
    monkeypatch.setattr(ocr_jobs, "text_layers", lambda *_: [(text, False)])
    job = c.post(BASE + "ocr/import", files={"file": ("sum.pdf", b"%PDF-summary")}).json()
    result = wait(c, job)
    source = f"ocr-{job['sid']}-{result['version']}"
    url = BASE + "ocr/review/" + source
    draft["sources"] = [source]
    line = draft["lines"][0]
    line.update(ref=source + ":0", 数量="8", 单位="箱", 修订原因="改为单物料", 修订确认="是")
    page = c.get(url + "/pages/1").raise_for_status()
    body = dict(
        line=line,
        verified=True,
        resolved=True,
        pages={1: page.headers["X-Page-Proof"]},
        catalog_version=draft["catalog_version"],
    )
    for response in [
        c.get(url),
        c.post(url + "/lines/0", json=body),
        c.post(BASE + "batches", json=draft),
        c.post(BASE + "batches", params={"confirm": True}, json=draft),
    ]:
        assert response.status_code == 422
        assert "汇总" in response.json()["detail"]


def test_old_parser_snapshot_is_upgraded_once(session, monkeypatch):
    c, _, draft = session
    files = {"file": ("old.pdf", b"%PDF-old")}
    with monkeypatch.context() as old:
        old.setattr(ocr_jobs, "PARSER_VERSION", 1)
        job = c.post(BASE + "ocr/import", files=files).raise_for_status().json()
        assert wait(c, job)["version"] == 1
    sid = job["sid"]
    source = f"ocr-{sid}-1"
    url = BASE + "ocr/review/" + source
    assert c.get(url).status_code == 409
    draft["sources"] = [source]
    assert c.post(BASE + "batches", json=draft).status_code == 409
    for _ in range(2):
        job = c.post(BASE + "ocr/import", files=files).raise_for_status().json()
        assert wait(c, job)["version"] == 2
    assert c.get(BASE + f"ocr/review/ocr-{sid}-2").status_code == 200
    assert c.get(url + "/pages/1").status_code == 200
    assert c.get(BASE + f"ocr/versions/{sid}/1").json()["parser_version"] == 1
