"""Opt-in OCR with mutually exclusive live and sample scopes."""

import asyncio
import hashlib
import json
import os
import re
import secrets
import sqlite3
import subprocess
from collections import deque
from contextlib import closing
from dataclasses import dataclass, field
from http.client import HTTPConnection
from pathlib import Path
from time import monotonic

from fastapi import FastAPI, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field

from . import ocr_review, ocr_versions
from .intake import MAX_PAGES
from .ocr_details import PARSER_VERSION, details, route, text_layers

PAGE_SECONDS = 10
FILE_SECONDS = 180
MAX_RESPONSE = 256 * 1024


class Block(BaseModel):
    text: str = Field(max_length=4096)
    confidence: float = Field(ge=0, le=1)
    box: list[tuple[float, float]] = Field(min_length=4, max_length=4)


class Page(BaseModel):
    task: str
    page: int
    width: int
    height: int
    model: str
    engine: str
    detector_max_side: int
    elapsed_ms: int
    blocks: list[Block] = Field(min_length=1, max_length=1000)


def read_pdf(path: Path, sid: str) -> tuple[bytes, str]:
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        row = db.execute("SELECT name,data,raw FROM sources WHERE id=?", (sid,)).fetchone()
    if not row:
        raise HTTPException(404, "找不到原文件")
    name, data, raw = row
    if not name.lower().endswith(".pdf") or len(data) > 12 * 1024**2:
        raise HTTPException(422, "仅支持已导入的 PDF")
    if hashlib.sha256(data).hexdigest() != sid:
        raise ValueError
    return data, raw


def page_count(data: bytes) -> int:
    info = subprocess.check_output(
        ["pdfinfo", "-"], input=data, timeout=10, stderr=subprocess.DEVNULL
    )
    match = re.search(rb"Pages:\s+(\d+)", info)
    if not match or not 1 <= int(match[1]) <= MAX_PAGES:
        raise ValueError
    return int(match[1])


def request_page(task: str, page: int, data: bytes, deadline: float) -> dict:
    png = subprocess.check_output(
        [
            "pdftoppm",
            "-singlefile",
            "-f",
            str(page),
            "-l",
            str(page),
            "-scale-to",
            "2400",
            "-png",
            "-",
        ],
        input=data,
        timeout=min(10, max(0.01, deadline - monotonic())),
        stderr=subprocess.DEVNULL,
    )
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise TimeoutError
    headers = {"X-Task": task, "X-Page": str(page), "Content-Type": "image/png"}
    with closing(HTTPConnection("ocr", 8080, timeout=min(PAGE_SECONDS, remaining))) as conn:
        conn.request("POST", "/v1/recognize", png, headers)
        response = conn.getresponse()
        if response.status != 200:
            raise OSError
        raw = response.read(MAX_RESPONSE + 1)
    if len(raw) > MAX_RESPONSE:
        raise ValueError
    result = Page.model_validate_json(raw)
    w, h = int.from_bytes(png[16:20]), int.from_bytes(png[20:24])
    if (result.task, result.page, result.width, result.height) != (task, page, w, h):
        raise ValueError
    if any(not (0 <= x <= w and 0 <= y <= h) for b in result.blocks for x, y in b.box):
        raise ValueError
    return result.model_dump(mode="json")


@dataclass
class Job:
    path: Path
    sid: str
    request_id: str = ""
    version: int = 0
    snapshot: dict = field(default_factory=dict)
    task: str = field(default_factory=lambda: secrets.token_hex(16))
    state: str = "queued"
    total: int = 0
    done: int = 0
    error: str = ""
    pages: list[dict] = field(default_factory=list)
    baseline: list[dict] = field(default_factory=list)


class Jobs:
    """All queue mutations run on the single commercial ASGI event loop."""

    def __init__(self, mode: str = "shadow", *, live: bool = False) -> None:
        self.live = live
        self.mode = mode
        self.items: dict[str, Job] = {}
        self.waiting: deque[Job] = deque()
        self.worker: asyncio.Task[None] | None = None

    def pending(self, path: Path, sid: str, request_id: str = "") -> Job | None:
        for job in self.items.values():
            if (job.path, job.sid) == (path, sid) and job.state in ("queued", "running", "saving"):
                if job.request_id != request_id:
                    raise HTTPException(409, "同一文件正在识别")
                return job
        if len(self.waiting) >= 2:
            raise HTTPException(429, "OCR 队列已满，请稍后重试")
        return None

    def submit(self, path: Path, sid: str, request_id: str = "") -> Job:
        existing = self.pending(path, sid, request_id)
        if existing:
            return existing
        job = Job(path, sid, request_id)
        self.items[job.task] = job
        if self.worker is None:
            self.worker = asyncio.create_task(self.run(job))
        else:
            self.waiting.append(job)
        return job

    def cancel(self, job: Job) -> None:
        if job in self.waiting:
            self.waiting.remove(job)
        if job.state in ("queued", "running"):
            job.state = "cancelled"
            self.expire(job)

    def expire(self, job: Job) -> None:
        asyncio.get_running_loop().call_later(300, self.items.pop, job.task, None)
        finished = [
            k for k, v in self.items.items() if v.state not in ("queued", "running", "saving")
        ]
        for key in finished[:-8]:
            self.items.pop(key)

    async def run(self, job: Job) -> None:
        try:
            while True:
                if job.state != "cancelled":
                    job.state = "running"
                    try:
                        await self.process(job)
                    except (TimeoutError, subprocess.TimeoutExpired):
                        job.error = "timeout"
                    except HTTPException as exc:
                        job.error = (
                            "storage_full" if exc.status_code == 507 else "recognition_failed"
                        )
                    except Exception:
                        job.error = "recognition_failed"
                    if job.state != "cancelled":
                        job.state = "failed" if job.error else "completed"
                        self.expire(job)
                if not self.waiting:
                    return
                job = self.waiting.popleft()
        finally:
            self.worker = None

    async def process(self, job: Job) -> None:
        deadline = monotonic() + FILE_SECONDS
        cached = await asyncio.to_thread(ocr_versions.previous, job.path, job.sid, job.request_id)
        if job.state == "cancelled":
            return
        # Keep explicit retries idempotent. A fresh import upgrades older parsing results.
        if cached and (job.request_id or cached.get("parser_version") == PARSER_VERSION):
            job.version = cached.pop("version")
            job.snapshot = cached
            job.pages = cached["pages"]
            job.baseline = cached["baseline"]
            job.done = job.total = len(job.pages)
            return
        if self.mode == "rapid":
            data = await asyncio.to_thread(ocr_versions.staged, job.path, job.sid)
            raw = "[]"
        else:
            data, raw = await asyncio.to_thread(read_pdf, job.path, job.sid)
        version, catalog = await asyncio.to_thread(ocr_versions.catalog, job.path)
        job.total = await asyncio.to_thread(page_count, data)
        layers = await asyncio.to_thread(text_layers, data, job.total)
        if len(layers) != job.total:
            raise ValueError
        pages = []
        for page, (text, image) in enumerate(layers, 1):
            if job.state == "cancelled":
                return
            if monotonic() >= deadline:
                raise TimeoutError
            result = route(page, text, image)
            if result["route"] in ("mixed", "scan"):
                reply = await asyncio.to_thread(request_page, job.task, page, data, deadline)
                result.update(reply)
            if job.state == "cancelled":
                return
            if monotonic() >= deadline:
                raise TimeoutError
            pages.append(result)
            job.done = page
        lines, warnings = await asyncio.to_thread(details, pages, catalog)
        if job.state == "cancelled":
            return
        if monotonic() >= deadline:
            raise TimeoutError
        keys = ("位置", "物料编码", "批号", "数量", "单位")
        baseline = (
            [{k: row.get(k, "") for k in keys} for row in json.loads(raw)]
            if self.mode == "shadow"
            else []
        )
        snapshot = dict(
            parser_version=PARSER_VERSION,
            sid=job.sid,
            catalog_version=version,
            pages=pages,
            lines=lines,
            warnings=warnings,
            baseline=baseline,
            preview_only=not self.live,
        )
        job.state = "saving"
        job.version = await asyncio.to_thread(
            ocr_versions.append,
            job.path,
            job.sid,
            job.request_id or f"parser-{PARSER_VERSION}",
            snapshot,
            live=self.live,
        )
        job.snapshot = snapshot
        job.baseline = baseline
        job.pages = pages


def install(app: FastAPI, path: Path) -> None:
    mode = os.getenv("COMMERCIAL_OCR_MODE", "legacy")
    uat = os.getenv("COMMERCIAL_OCR_UAT") == "1"
    live = os.getenv("COMMERCIAL_OCR_LIVE") == "1"
    if live == uat or mode not in ("shadow", "rapid") or (live and mode != "rapid"):
        return
    app.state.ocr_sample_only = uat
    jobs = Jobs(mode, live=live)
    admission = asyncio.Lock()

    def scope(request: Request) -> Path:
        if not ocr_review.in_scope(request) or not secrets.compare_digest(
            request.headers.get("X-Commercial-Token", ""), request.state.token
        ):
            raise HTTPException(403, "当前工作区未授权使用 OCR")
        return request.state.path

    def lookup(request: Request, task: str) -> Job:
        path = scope(request)
        job = jobs.items.get(task)
        if not job or job.path != path:
            raise HTTPException(404, "任务不存在或已过期")
        return job

    @app.post("/api/v1/ocr/jobs", status_code=202)
    async def submit(request: Request, sid: str, reprocess: str = "") -> dict:
        path = scope(request)
        if not re.fullmatch("[0-9a-f]{64}", sid):
            raise HTTPException(422, "原文件标识无效")
        if reprocess and not re.fullmatch("[a-f0-9]{32}", reprocess):
            raise HTTPException(422, "请提供 32 位重识别请求号")
        async with admission:
            job = jobs.submit(path, sid, reprocess)
        return dict(task=job.task, mode=mode)

    if mode == "rapid":
        ocr_review.install(app, scope, path if live else None)

        @app.post("/api/v1/ocr/import", status_code=202)
        async def ingest(request: Request, file: UploadFile) -> dict:
            path = scope(request)
            data = await file.read(12 * 1024**2 + 1)
            # Reject overflow before persisting a file that will never enter the queue.
            sid = hashlib.sha256(data).hexdigest()
            async with admission:
                job = jobs.pending(path, sid)
                if not job:
                    await asyncio.to_thread(ocr_versions.stage, path, data, live=live)
                    job = jobs.submit(path, sid)
            return dict(task=job.task, sid=sid, mode=mode)

    @app.get("/api/v1/ocr/versions/{sid}/{version}")
    def historical(request: Request, sid: str, version: int) -> dict:
        result = ocr_versions.previous(scope(request), sid, version=version)
        if not result:
            raise HTTPException(404, "识别版本不存在")
        return result

    @app.get("/api/v1/ocr/jobs/{task}")
    async def status(request: Request, task: str) -> dict:
        job = lookup(request, task)
        return dict(
            task=task,
            mode=mode,
            state=job.state,
            total=job.total,
            done=job.done,
            error=job.error,
            failed_page=job.done + 1 if job.error and job.done < job.total else None,
            version=job.version,
            **(job.snapshot or dict(pages=[], lines=[], baseline=[], warnings=[])),
        )

    @app.delete("/api/v1/ocr/jobs/{task}")
    async def cancel(request: Request, task: str) -> dict:
        job = lookup(request, task)
        jobs.cancel(job)
        return dict(state=job.state)
