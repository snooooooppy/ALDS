import hashlib
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import date
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, Field

from .catalog import Catalog, Row, examples, require, review
from .intake import MAX_LINES, source_total


class Draft(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    date: str
    period: str = Field(min_length=1, max_length=30)
    revision: int = 0
    catalog_version: int
    lines: list[Row] = Field(max_length=MAX_LINES)
    sources: list[str] = Field(default_factory=list, max_length=100)


class Masters(BaseModel):
    version: int
    tables: Catalog


def encode(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)


@contextmanager
def database(path: Path, write: bool = False) -> Iterator[sqlite3.Connection]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        db.row_factory = sqlite3.Row
        db.executescript("""
        CREATE TABLE IF NOT EXISTS catalog(version INTEGER PRIMARY KEY, data TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS sources(id TEXT PRIMARY KEY,name TEXT,data BLOB,raw TEXT);
        CREATE TABLE IF NOT EXISTS history(id TEXT,revision INTEGER,name TEXT,day TEXT,period TEXT,
        confirmed INTEGER,details TEXT,created TEXT DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY(id,revision));
        """)
        if write:
            db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM catalog").fetchone():
            db.execute("INSERT OR IGNORE INTO catalog VALUES (1,?)", (encode(examples()),))
        yield db


def masters(db: sqlite3.Connection) -> Masters:
    version, data = db.execute("SELECT * FROM catalog ORDER BY version DESC LIMIT 1").fetchone()
    return Masters(version=version, tables=json.loads(data))


def source(db: sqlite3.Connection, key: str) -> sqlite3.Row:
    row = db.execute("SELECT * FROM sources WHERE id=?", (key,)).fetchone()
    if row is None:
        raise HTTPException(404, "找不到原文件")
    return row


def record_file(db: sqlite3.Connection, name: str, data: bytes, rows: list[Row]) -> dict:
    sid = hashlib.sha256(data).hexdigest()
    db.execute("INSERT OR IGNORE INTO sources VALUES(?,?,?,?)", (sid, name, data, encode(rows)))
    record = source(db, sid)
    return dict(
        id=sid,
        lines=[{**row, "ref": f"{sid}:{i}", "文件": record["name"]} for i, row in enumerate(rows)],
    )


def latest(db: sqlite3.Connection, key: str, revision: int | None = None) -> dict:
    row = db.execute(
        "SELECT details FROM history WHERE id=? AND (? IS NULL OR revision=?) "
        "ORDER BY revision DESC LIMIT 1",
        (key, revision, revision),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "找不到批次或版本")
    return json.loads(row[0])


def save(db: sqlite3.Connection, draft: Draft, key: str | None, confirm: bool) -> dict:
    try:
        date.fromisoformat(draft.date)
    except ValueError as exc:
        raise HTTPException(422, "发货日期无效") from exc
    require(draft.name.strip() and draft.period.strip(), "请填写批次和时段")
    current = masters(db)
    if draft.catalog_version != current.version:
        raise HTTPException(409, "主数据已更新，请重新载入并复核")
    previous = latest(db, key) if key else None
    if previous and (previous["confirmed"] or draft.revision != previous["revision"]):
        raise HTTPException(409, "批次已锁定或版本已更改，请重新打开")
    if previous:
        require(set(previous["sources"]) <= set(draft.sources), "原文件不可移除")
    require(len(set(draft.sources)) == len(draft.sources), "重复上传同一文件")
    originals: dict[str, Row] = {}
    for sid in draft.sources:
        file = source(db, sid)
        for i, row in enumerate(json.loads(file["raw"])):
            originals[f"{sid}:{i}"] = {**row, "文件": file["name"]}
    refs = [r.get("ref", "") for r in draft.lines]
    require(set(refs) - {""} == set(originals), "必须逐行保留全部来源记录")
    checked = review(draft.lines, current.tables)
    issues = []
    groups: dict[tuple[str, ...], list[int]] = {}
    for i, (line, row, ref) in enumerate(zip(draft.lines, checked, refs, strict=True), 1):
        original = originals.get(ref, {"文件": "手工录入", "位置": f"第{i}行", "原文": ""})
        row.update(
            ref=ref,
            文件=original["文件"],
            位置=original["位置"],
            原文=original["原文"],
            提示=original.get("提示", ""),
            核对=line.get("核对", ""),
        )
        if row["问题"] or row["核对"] != "是":
            issues.append(f"第{i}行 " + (row["问题"] or "请确认已核对原单"))
        group = (row["物理仓"], row.get("省份", ""), row["温区"])
        groups.setdefault(group, []).append(i)
    for ref, original in originals.items():
        if original.get("提示"):
            indices = [i for i, r in enumerate(checked) if r["ref"] == ref]
            expected = source_total(original)
            msg = ""
            if len({checked[i]["物料编码"] for i in indices}) < 2:
                msg = "汇总行须补录逐物料明细"
            elif expected and not any(checked[i]["问题"] for i in indices):
                total = sum(int(checked[i]["数量"]) for i in indices)
                if total != int(expected):
                    msg = f"原单合计 {expected} 箱，明细合计 {total} 箱，请核对逐物料数量"
            if msg:
                for i in indices:
                    checked[i]["问题"] = "；".join(filter(None, [checked[i]["问题"], msg]))
                issues.append(f"第{indices[0] + 1}行 {msg}")
    if confirm:
        require(checked, "批次不能为空")
        require(not issues, "；".join(issues[:5]))
    key = key or uuid4().hex
    rev = previous["revision"] + 1 if previous else 1
    details = {
        **draft.model_dump(),
        "id": key,
        "revision": rev,
        "confirmed": confirm,
        "lines": checked,
        "catalog": current.tables,
        "issues": issues,
        "groups": [
            {"warehouse": w, "province": p, "temperature": t, "lines": indices}
            for (w, p, t), indices in groups.items()
        ]
        if not issues
        else [],
    }
    db.execute(
        "INSERT INTO history(id,revision,name,day,period,confirmed,details) VALUES(?,?,?,?,?,?,?)",
        (key, rev, draft.name, draft.date, draft.period, confirm, encode(details)),
    )
    return details
