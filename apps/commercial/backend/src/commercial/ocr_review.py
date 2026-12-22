"""Workspace-scoped evidence and server-validated line approvals for immutable OCR versions."""

import hmac
import json
import re
import secrets
import sqlite3
import subprocess
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel

from . import ocr_versions as versions
from .catalog import ORDER, Row, is_summary, require, review
from .ocr_details import PARSER_VERSION
from .source_validation import differences, source_info

PREFIX = "ocr-"


def in_scope(request: Request) -> bool:
    return bool(request.query_params.get("sample_id")) == request.app.state.ocr_sample_only


def enabled(request: Request) -> bool:
    return hasattr(request.app.state, "ocr_key") and in_scope(request)


def receipt(request: Request, *values: object) -> str:
    body = json.dumps([str(request.state.path), *values], ensure_ascii=False).encode()
    return hmac.digest(request.app.state.ocr_key, body, "sha256").hex()


def approval(request: Request, line: Row, version: int) -> str:
    return receipt(
        request,
        "approval",
        version,
        line["ref"],
        *[line.get(k, "").strip() for k in [*ORDER, "修订原因", "修订确认"]],
    )


def snapshot(db: sqlite3.Connection, source: str, latest: bool = True) -> dict:
    match = re.fullmatch(r"ocr-([0-9a-f]{64})-([1-9][0-9]{0,2})", source)
    if not match:
        raise HTTPException(404, "识别来源不存在")
    sid, number = match.groups()
    row = db.execute(
        "SELECT payload FROM versions WHERE sid=? AND version=?", (sid, number)
    ).fetchone()
    if not row:
        raise HTTPException(404, "识别版本不存在")
    if latest and db.execute("SELECT max(version) FROM versions WHERE sid=?", (sid,)).fetchone()[
        0
    ] != int(number):
        raise HTTPException(409, "识别版本已更新，请用最新版本重新核对")
    data = json.loads(row[0])
    if latest and data.get("parser_version") != PARSER_VERSION:
        raise HTTPException(409, "识别规则已更新，请新建批次重新导入 PDF 并核对")
    data["version"] = int(number)
    return data


def original(data: dict, i: int) -> Row:
    require(0 <= i < len(data["lines"]), "识别行不存在")
    line = data["lines"][i]
    evidence: list[dict] = []
    low = False
    for ref in line["evidence"]:
        page = data["pages"][ref["page"] - 1]
        blocks = [page["blocks"][j] for j in ref["indices"]] if page["blocks"] else []
        low = low or any(b["confidence"] < 0.9 for b in blocks)
        if evidence and evidence[-1]["page"] == ref["page"]:
            evidence[-1]["boxes"].extend(b["box"] for b in blocks)
            continue
        evidence.append(
            dict(
                page=ref["page"],
                width=page.get("width"),
                height=page.get("height"),
                boxes=[b["box"] for b in blocks],
                route=page["route"],
            )
        )
    warnings = [*line["issues"], *data["warnings"]]
    if low:
        warnings.append("文字置信度低于 90%，请逐字核实")
    return {
        **{k: line[k] for k in ORDER},
        "文件": f"PDF 原单 {data['sid'][:8]} · V{data['version']}",
        "位置": "、".join(f"第{e['page']}页" for e in evidence),
        "原文": " · ".join(line[k] for k in ORDER),
        "OCR证据": json.dumps(evidence),
        "OCR疑点": "；".join(dict.fromkeys(warnings)),
        "OCR版本": str(data["version"]),
    }


def ensure_complete(data: dict) -> None:
    require(data["lines"], "没有可核对的明细，请检查原件")
    # Each OCR receipt binds one source row to one reviewed row.
    require(
        not any(is_summary(line["物料编码"]) for line in data["lines"]),
        "PDF 含多物料汇总行，请使用逐物料明细文件导入",
    )
    require(
        not any("未定位明细" in w for w in data["warnings"]),
        "存在未定位明细的页面，请核实完整原件后重新导入",
    )


def candidates(data: dict, source: str) -> dict:
    ensure_complete(data)
    rows = []
    for i, item in enumerate(data["lines"]):
        row = original(data, i)
        row.update(source_info(row))
        if not item["cartons"]:
            row["数量"] = row["单位"] = ""
        rows.append({**row, "ref": f"{source}:{i}"})
    return dict(id=source, lines=rows)


class Confirmation(BaseModel):
    line: Row
    catalog_version: int
    pages: dict[int, str]
    verified: bool
    resolved: bool = False


def install(app: FastAPI, scope: Callable[[Request], Path], live_path: Path | None) -> None:
    app.state.ocr_key = versions.review_key(live_path) if live_path else secrets.token_bytes(32)

    @app.get("/api/v1/ocr/review/{source}")
    def prepare(request: Request, source: str) -> dict:
        path = scope(request)
        with versions.store(path) as db:
            data = snapshot(db, source)
        if versions.catalog(path)[0] != data["catalog_version"]:
            raise HTTPException(409, "主数据已变更，请重新识别")
        return candidates(data, source)

    @app.get("/api/v1/ocr/review/{source}/pages/{page}")
    def image(request: Request, source: str, page: int) -> Response:
        path = scope(request)
        with versions.store(path) as db:
            data = snapshot(db, source, False)
        require(1 <= page <= len(data["pages"]), "页号无效")
        pdf = versions.staged(path, data["sid"])
        try:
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
                input=pdf,
                timeout=10,
                stderr=subprocess.DEVNULL,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise HTTPException(422, "原图读取失败") from exc
        require(png.startswith(b"\x89PNG\r\n\x1a\n"), "原图不可用")
        return Response(
            png,
            media_type="image/png",
            headers={"X-Page-Proof": receipt(request, "page", source, page)},
        )

    @app.post("/api/v1/ocr/review/{source}/lines/{index}")
    def confirm(request: Request, source: str, index: int, body: Confirmation) -> dict:
        path = scope(request)
        with versions.store(path) as db:
            data = snapshot(db, source)
        ensure_complete(data)
        version, tables = versions.catalog(path)
        if version != body.catalog_version or version != data["catalog_version"]:
            raise HTTPException(409, "主数据版本已更改，请重新识别")
        row = original(data, index)
        line = body.line
        require(line.get("ref") == f"{source}:{index}" and body.verified, "请逐行核对原单")
        for ref in data["lines"][index]["evidence"]:
            page = ref["page"]
            require(
                body.pages.get(page) == receipt(request, "page", source, page), "请查看全部关联原图"
            )
        require(not row["OCR疑点"] or body.resolved, "请核实本行全部疑点")
        checked = review([line], tables)[0]
        require(not checked["问题"], checked["问题"])
        if differences(row, checked):
            require(
                line.get("修订确认") == "是" and line.get("修订原因", "").strip(),
                "请填写修订原因并确认差异",
            )
        return {"proof": approval(request, line, version)}


@contextmanager
def guard(
    request: Request, sources: list[str], lines: list[Row], version: int
) -> Iterator[dict[str, Row]]:
    selected = [s for s in sources if s.startswith(PREFIX)]
    if not selected:
        yield {}
        return
    require(enabled(request), "当前环境不支持 OCR 复核")
    require(
        len({s.split("-")[1] for s in selected}) == len(selected)
        and not any(s.split("-")[1] in sources for s in selected),
        "同一 PDF 不可重复计入批次",
    )
    originals = {}
    with versions.store(request.state.path) as db:
        # Serialize version publication with validation and the main database commit.
        db.execute("BEGIN IMMEDIATE")
        for source in selected:
            data = snapshot(db, source)
            if data["catalog_version"] != version:
                raise HTTPException(409, "主数据已更新，请重新识别")
            ensure_complete(data)
            versions.verify_upload(db, data["sid"])
            for i in range(len(data["lines"])):
                originals[f"{source}:{i}"] = original(data, i)
        for line in lines:
            ref = line.get("ref", "")
            if ref in originals:
                proof = line.get("OCR回执", "")
                if not secrets.compare_digest(
                    proof.encode(), approval(request, line, version).encode()
                ):
                    line["核对"] = line["核对版本"] = line["OCR回执"] = ""
        yield originals
