import asyncio
import hashlib
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from commercial import ocr_jobs as ocr
from commercial.application import create_app
from commercial.batches import database, record_file


@pytest.mark.parametrize("mode,uat", [("legacy", "1"), ("shadow", "0"), ("rapid", "0"), ("x", "1")])
def test_disabled_by_default(tmp_path, monkeypatch, mode, uat):
    monkeypatch.setenv("COMMERCIAL_OCR_MODE", mode)
    monkeypatch.setenv("COMMERCIAL_OCR_UAT", uat)
    with TestClient(create_app(tmp_path)) as c:
        assert c.get("/api/v1/ocr/jobs/unknown").status_code == 404
        assert c.get("/api/v1/health").status_code == 200
        assert c.get("/api/v1/template").content.startswith(b"PK")


def test_workspace_scope(tmp_path, monkeypatch):
    monkeypatch.setenv("COMMERCIAL_OCR_MODE", "shadow")
    monkeypatch.setenv("COMMERCIAL_OCR_UAT", "1")
    with TestClient(create_app(tmp_path)) as c:
        token = c.get("/api/v1/workspace").json()["token"]
        c.headers["X-Commercial-Token"] = token
        route = "/api/v1/ocr/jobs"
        sid = "a" * 64
        assert c.post(route, params={"sid": sid}).status_code == 403
        samples = [c.post("/api/v1/sample").json()["id"] for _ in range(2)]
        c.params = {"sample_id": samples[0]}
        assert c.post(route, params={"sid": sid}).status_code == 403
        c.headers["X-Commercial-Token"] = c.get("/api/v1/workspace").json()["token"]
        job = c.post(route, params={"sid": sid}).raise_for_status().json()
        url = route + "/" + job["task"]
        assert c.get(url).status_code == 200
        c.params = {"sample_id": samples[1]}
        assert c.get(url).status_code == 403
        c.headers["X-Commercial-Token"] = c.get("/api/v1/workspace").json()["token"]
        assert c.get(url).status_code == 404
        assert c.delete(url).status_code == 404


def test_backpressure_dedup_and_cancel(monkeypatch, tmp_path):
    async def check():
        queue = ocr.Jobs()
        started = asyncio.Event()
        release = asyncio.Event()
        seen = []

        async def block(job):
            seen.append(job.sid)
            started.set()
            await release.wait()

        monkeypatch.setattr(queue, "process", block)
        active = queue.submit(tmp_path, "1")
        await started.wait()
        assert queue.submit(tmp_path, "1") is active
        second = queue.submit(tmp_path, "2")
        third = queue.submit(tmp_path, "3")
        with pytest.raises(HTTPException) as err:
            queue.submit(tmp_path, "4")
        assert err.value.status_code == 429
        queue.cancel(second)
        fourth = queue.submit(tmp_path, "4")
        queue.cancel(active)
        release.set()
        await queue.worker
        assert seen == ["1", "3", "4"]
        assert active.state == second.state == "cancelled"
        assert third.state == fourth.state == "completed"

    asyncio.run(check())


@pytest.mark.parametrize("failure", [TimeoutError, OSError, ValueError])
def test_partial_failure_does_not_change_source(tmp_path, monkeypatch, failure):
    path = tmp_path / "synthetic.db"
    data = (Path(__file__).parent / "fixtures/ocr/D01-mixed.pdf").read_bytes()
    with database(path, True) as db:
        sid = record_file(db, "test.pdf", data, [])["id"]
    before = hashlib.sha256(path.read_bytes()).digest()
    monkeypatch.setattr(ocr, "page_count", lambda _: 2)

    monkeypatch.setattr(ocr, "text_layers", lambda *_: [("", True)] * 2)

    def fail(task, page, data, deadline):
        if page == 2:
            raise failure("do not expose")
        return {"page": page}

    monkeypatch.setattr(ocr, "request_page", fail)

    async def check():
        queue = ocr.Jobs()
        job = queue.submit(path, sid)
        await queue.worker
        assert job.state == "failed" and job.done == 1 and job.pages == []
        assert job.error == ("timeout" if failure is TimeoutError else "recognition_failed")
        monkeypatch.setattr(ocr, "request_page", lambda *args: {"page": args[1]})
        retry = queue.submit(path, sid)
        await queue.worker
        assert retry.state == "completed" and [p["page"] for p in retry.pages] == [1, 2]

    asyncio.run(check())
    assert hashlib.sha256(path.read_bytes()).digest() == before


@pytest.mark.parametrize("bad", ["task", "page", "width", "box", "confidence", "empty"])
def test_untrusted_response_must_match_request(tmp_path, monkeypatch, bad):
    import json

    png = b"\x00" * 16 + (100).to_bytes(4) * 2
    monkeypatch.setattr(ocr.subprocess, "check_output", lambda *a, **kw: png)
    block = dict(text="盒", box=[[0, 0], [80, 0], [80, 40], [0, 40]], confidence=0.99)
    result = dict(
        task="a" * 32,
        page=1,
        width=100,
        height=100,
        model="PP-OCRv6-small",
        engine="rapidocr-3.10.1",
        detector_max_side=1280,
        elapsed_ms=100,
        blocks=[block],
    )

    class Response:
        status = 200

        def request(self, *args):
            pass

        def getresponse(self):
            return self

        def read(self, limit):
            return json.dumps(result).encode()

        def close(self):
            pass

    monkeypatch.setattr(ocr, "HTTPConnection", lambda *a, **kw: Response())
    args = ("a" * 32, 1, b"pdf", ocr.monotonic() + 20)
    assert ocr.request_page(*args) == result
    if bad == "box":
        block["box"][0] = [101, 0]
    elif bad == "confidence":
        block["confidence"] = 1.1
    elif bad == "empty":
        result["blocks"] = []
    else:
        result[bad] = "b" * 32 if bad == "task" else 2
    with pytest.raises(ValueError):
        ocr.request_page(*args)
