import asyncio
import hashlib
import time

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from commercial import ocr_jobs as jobs
from commercial import ocr_versions as versions
from commercial.application import create_app
from commercial.batches import database, record_file
from commercial.catalog import examples
from commercial.ocr_details import details, route, text_layers

META = "Site: A\n原单号：TEST-021\n客户：示例客户甲\n完整地址：苏州市示例路1号\n"
ITEM = "物料编码：DEMO-01 批号：L201 数量：164 单位：盒"


def block(x, y, text):
    return dict(
        box=[[x, y], [x + 60, y], [x + 60, y + 20], [x, y + 20]], text=text, confidence=0.99
    )


def test_coordinates_headers_and_summary():
    catalog = examples()
    catalog["产品"][0]["物料编码"] = "000812"
    blocks = [
        block(0, 0, "Site: A"),
        block(0, 40, "原单号：TEST-021"),
        block(0, 80, "客户：示例客户甲"),
        block(0, 120, "完整地址：苏州市示例路1号"),
    ]
    for i, values in enumerate(
        [
            ["SKU", "批号", "数量", "单位"],
            ["000812", "B801", "8", "箱"],
            ["SKU", "批号", "数量", "单位"],
            ["000812", "8B02", "164", "B"],
            ["合计", "172"],
        ]
    ):
        blocks.extend(block(x * 120, 180 + i * 42 + x, v) for x, v in enumerate(values))
    page = route(1, "TEST-021 / COPY", True)
    page["blocks"] = list(reversed(blocks))
    rows, warnings = details([page], catalog)
    assert len(rows) == 2 and warnings
    assert rows[0]["物料编码"] == "000812" and rows[0]["cartons"] == "8"
    assert not rows[0]["issues"]
    assert rows[1]["单位"] == "B" and rows[1]["cartons"] == ""
    assert "单位异常" in rows[1]["issues"]
    assert len(rows[1]["evidence"][0]["indices"]) == 8  # Four header and four detail blocks.


def test_cross_page_and_duplicate_evidence():
    first = route(1, META + ITEM, False)
    repeat = route(2, META + ITEM, False)
    rows, warnings = details([first, repeat], examples())
    assert len(rows) == 1 and "重复" in warnings[0]
    assert [e["page"] for e in rows[0]["evidence"]] == [1, 2]
    assert rows[0]["cartons"] == "" and "请核定完整外箱数" in rows[0]["issues"]
    rows, _ = details([route(1, META + ITEM + "\n" + ITEM, False)], examples())
    assert len(rows) == 2
    p1 = route(1, META + "物料编码：DEMO-01 批号：L201", False)
    p2 = route(2, "数量：8 单位：箱", False)
    rows, issues = details([p1, p2], examples())
    assert len(rows) == 1 and rows[0]["cartons"] == "8" and issues
    rows, _ = details([p1, route(2, "原单号：OTHER 数量：8 单位：箱", False)], examples())
    assert len(rows) == 2


def test_missing_master_and_invalid_quantity():
    rows, _ = details(
        [route(1, "Site: z 客户：某公司 物料编码：00001 数量：-3 单位：箱", False)], examples()
    )
    assert {"物料未匹配", "Site 未匹配", "收货点未匹配", "数量异常"} <= set(rows[0]["issues"])
    assert rows[0]["cartons"] == ""


def test_no_missing_page_or_silent_raster(monkeypatch):
    monkeypatch.setattr("subprocess.check_output", lambda *a, **kw: b"text\f")
    with pytest.raises(ValueError):
        text_layers(b"pdf", 2)
    assert route(1, META + ITEM, True)["route"] == "text"
    assert route(1, "header", False)["route"] == "text"
    assert route(1, "header", True)["route"] == "mixed"
    assert route(1, "", True)["route"] == "scan"
    assert route(1, "", False)["route"] == "empty"


def test_only_image_pages_call_ocr_and_revisions_are_immutable(monkeypatch, tmp_path):
    path = tmp_path / "sample.db"
    with database(path, True) as db:
        sid = record_file(db, "test.pdf", b"synthetic", [])["id"]
    before = hashlib.sha256(path.read_bytes()).digest()
    calls = []

    def read(task, page, data, deadline):
        calls.append(page)
        return dict(page=page, blocks=[block(0, 0, ITEM)])

    monkeypatch.setattr(jobs, "request_page", read)
    monkeypatch.setattr(jobs, "page_count", lambda _: 3)
    monkeypatch.setattr(
        jobs, "text_layers", lambda *_: [(META + ITEM, False), ("", True), ("header", True)]
    )

    async def check():
        q = jobs.Jobs()
        for key, version in [("", 1), ("", 1), ("a" * 32, 2), ("a" * 32, 2), ("", 2)]:
            job = q.submit(path, sid, key)
            await q.worker
            assert job.state == "completed" and job.version == version
            assert [p["route"] for p in job.pages] == ["text", "scan", "mixed"]
        assert calls == [2, 3, 2, 3]

    asyncio.run(check())
    assert versions.previous(path, sid, version=1)["version"] == 1
    assert versions.previous(path, sid, version=3) is None
    assert hashlib.sha256(path.read_bytes()).digest() == before


def test_direct_text_import_needs_no_ocr_and_cannot_be_locked(monkeypatch, tmp_path):
    monkeypatch.setenv("COMMERCIAL_OCR_MODE", "rapid")
    monkeypatch.setenv("COMMERCIAL_OCR_UAT", "1")
    monkeypatch.setattr(jobs, "page_count", lambda _: 1)
    monkeypatch.setattr(jobs, "text_layers", lambda *_: [(META + ITEM, False)])
    monkeypatch.setattr(jobs, "request_page", lambda *_: pytest.fail("Unexpected OCR call"))
    with TestClient(create_app(tmp_path)) as c:
        c.headers["X-Commercial-Token"] = c.get("/api/v1/workspace").json()["token"]
        key = c.post("/api/v1/sample").json()["id"]
        c.params = {"sample_id": key}
        c.headers["X-Commercial-Token"] = c.get("/api/v1/workspace").json()["token"]
        job = (
            c.post("/api/v1/ocr/import", files={"file": ("test.pdf", b"%PDF-1.4")})
            .raise_for_status()
            .json()
        )
        for _ in range(100):
            result = c.get("/api/v1/ocr/jobs/" + job["task"]).json()
            if result["state"] == "completed":
                break
            time.sleep(0.01)
        assert result["preview_only"] and result["version"] == 1
        sid = job["sid"]
        assert c.get("/api/v1/sources/" + sid).status_code == 404
        assert c.get(f"/api/v1/ocr/versions/{sid}/1").json()["lines"] == result["lines"]
        assert c.get(f"/api/v1/ocr/versions/{sid}/2").status_code == 404
        draft = dict(
            name="隔离预览",
            date="2026-12-22",
            period="上午",
            catalog_version=result["catalog_version"],
            sources=[sid],
            lines=[],
        )
        rejected = c.post("/api/v1/batches?confirm=true", json=draft)
        assert rejected.status_code == 404 and "原文件" in rejected.json()["detail"]


def test_failed_reprocess_retains_old_snapshot(monkeypatch, tmp_path):
    path = tmp_path / "snapshot.db"
    with database(path, True) as db:
        sid = record_file(db, "one.pdf", b"test", [])["id"]
    monkeypatch.setattr(jobs, "page_count", lambda _: 1)
    monkeypatch.setattr(jobs, "text_layers", lambda *_: [(META + ITEM, False)])

    async def check():
        q = jobs.Jobs()
        first = q.submit(path, sid)
        await q.worker
        assert first.version == 1
        original = versions.previous(path, sid)
        monkeypatch.setattr(jobs, "text_layers", lambda *_: [])
        retry = q.submit(path, sid, "b" * 32)
        await q.worker
        assert retry.state == "failed" and retry.version == 0 and not retry.snapshot
        assert versions.previous(path, sid) == original
        assert versions.previous(path, sid, version=2) is None

    asyncio.run(check())


def test_synchronous_pdf_rejects_scans_without_legacy_engine(monkeypatch):
    from commercial import intake

    def text_only(program, *args):
        return {"pdfinfo": "Pages: 1", "pdftotext": ""}[program]

    monkeypatch.setattr(intake, "run", text_only)
    with pytest.raises(HTTPException) as error:
        intake.pdf(b"%PDF-1.4")
    assert error.value.status_code == 422
    assert "新版 OCR" in error.value.detail


@pytest.mark.parametrize(
    "change", ["原单号：OTHER", "Site: B", "客户：乙", "完整地址：其他", "批号：L202", "单位：箱"]
)
def test_same_page_continuation_conflict(change):
    first = META + "物料编码：DEMO-01 批号：L201 单位：盒"
    rows, warnings = details([route(1, first + "\n" + change + " 数量：8", False)], examples())
    assert len(rows) == 2
    assert rows[0]["数量"] == "" and rows[0]["批号"] == "L201"
    assert rows[1]["物料编码"] == "" and rows[1]["数量"] == "8"
    assert any("续行" in message for message in warnings)


def test_same_page_continuation_with_changed_header():
    first = META + "物料编码：DEMO-01 批号：L201"
    for header, count in [("", 1), ("原单号：OTHER\n", 2)]:
        rows, _ = details([route(1, first + "\n" + header + "数量：8 单位：箱", False)], examples())
        assert len(rows) == count
        assert rows[0]["原单号"] == "TEST-021"
        assert rows[-1]["cartons"] == "8"


def test_inherited_header_evidence_and_confidence():
    from commercial.ocr_review import original

    blocks = [
        block(0, i * 40, text)
        for i, text in enumerate([*META.splitlines(), ITEM, "原单号：OTHER", ITEM])
    ]
    blocks[1]["confidence"] = 0.6
    page = route(1, "", True)
    page.update(blocks=blocks, width=500, height=500)
    lines, warnings = details([page], examples())
    data = dict(lines=lines, pages=[page], warnings=warnings, sid="test", version=1)
    assert set(lines[0]["evidence"][0]["indices"]) == {0, 1, 2, 3, 4}
    assert set(lines[1]["evidence"][0]["indices"]) == {0, 2, 3, 5, 6}
    assert "置信度" in original(data, 0)["OCR疑点"]
    assert "置信度" not in original(data, 1)["OCR疑点"]
