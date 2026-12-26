"""Saved ticket changes and all immutable report originals share one SQLite commit."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from io import BytesIO
from zipfile import BadZipFile, ZipFile

from sqlalchemy import text

from alds.adapters.persistence.calculations import Calculations
from alds.adapters.persistence.collaboration import Row, check_editor, encode, write_context
from alds.ops.backup import backup_database
from alds.ops.governance import require_space
from alds.shared.errors import AppError

DDL = [
    """CREATE TABLE shipment_plan(
    sid TEXT PRIMARY KEY REFERENCES calculation_job(id), number TEXT UNIQUE NOT NULL,
    selection TEXT, selection_version INTEGER NOT NULL DEFAULT 0)""",
    """CREATE TABLE ticket_change(
    sid TEXT NOT NULL REFERENCES shipment_plan(sid), oid TEXT NOT NULL,
    revision INTEGER NOT NULL, draft TEXT, saved TEXT, payload TEXT NOT NULL,
    PRIMARY KEY(sid,oid))""",
    """CREATE TABLE shipment_report(
    seq INTEGER PRIMARY KEY AUTOINCREMENT, sid TEXT UNIQUE NOT NULL REFERENCES shipment_plan(sid),
    owner INTEGER NOT NULL REFERENCES clinical_account(id), number TEXT UNIQUE NOT NULL,
    created TEXT NOT NULL, revisions TEXT NOT NULL, summary TEXT NOT NULL)""",
    "CREATE INDEX reports_owner ON shipment_report(owner,seq)",
    """CREATE TABLE shipment_request(owner INTEGER NOT NULL,key TEXT NOT NULL,
    sid TEXT NOT NULL REFERENCES shipment_report(sid), PRIMARY KEY(owner,key))""",
    """CREATE TABLE report_file(
    sid TEXT NOT NULL REFERENCES shipment_report(sid),kind TEXT NOT NULL,
    checksum TEXT NOT NULL,content BLOB NOT NULL,PRIMARY KEY(sid,kind))""",
    """CREATE TABLE confirmed_ticket(root TEXT NOT NULL REFERENCES order_batch(id),
    original TEXT NOT NULL,
    sid TEXT NOT NULL REFERENCES shipment_report(sid),
    PRIMARY KEY(root,original))""",
    """CREATE TABLE related_batch(
    batch TEXT PRIMARY KEY REFERENCES order_batch(id),root TEXT NOT NULL REFERENCES order_batch(id),
    sid TEXT NOT NULL REFERENCES shipment_report(sid),kind TEXT NOT NULL)""",
    "CREATE UNIQUE INDEX remaining_once ON related_batch(sid) WHERE kind='remaining'",
    """INSERT INTO shipment_plan(sid,number)
    SELECT id,printf('SIM-%s-%03d',strftime('%Y%m%d',started,'unixepoch','+8 hours'),seq)
    FROM calculation_job WHERE status='succeeded'""",
    """CREATE TRIGGER create_plan AFTER UPDATE OF status ON calculation_job
    WHEN NEW.status='succeeded' BEGIN
    INSERT INTO shipment_plan(sid,number) VALUES(NEW.id,
    printf('SIM-%s-%03d',strftime('%Y%m%d',NEW.started,'unixepoch','+8 hours'),NEW.seq)); END""",
]


def _number(db: sqlite3.Connection) -> str:
    prefix = datetime.now(timezone(timedelta(hours=8))).strftime("RPT-%Y%m%d-")
    n = db.execute(
        "SELECT COUNT(*) FROM shipment_report WHERE number LIKE ?", (prefix + "%",)
    ).fetchone()[0]
    return f"{prefix}{n + 1:03d}"


def _ticket(row: Row) -> str:
    return "|".join(row[key].strip() for key in ("plan_id", "center_id", "center_sap"))


def _missing() -> AppError:
    return AppError("REPORT_MISSING", "报表不存在或已过期", 404)


def _conflict() -> AppError:
    return AppError("DISPATCH_CHANGED", "方案已确认或发运范围已变化，请刷新核对", 409)


def _check(db: sqlite3.Connection, sid: str) -> None:
    write = write_context.get()
    if (
        not write
        or not db.execute(
            """SELECT 1 FROM calculation_job j
        JOIN order_batch b ON b.id=j.batch AND b.owner=j.owner
        JOIN clinical_account a ON a.id=j.owner AND a.enabled
        JOIN clinical_session s ON s.account=a.id AND s.expires>unixepoch() AND s.csrf=?
        WHERE j.owner=? AND j.batch=? AND j.id=? AND j.status='succeeded'""",
            (write.csrf, write.owner, write.batch, sid),
        ).fetchone()
    ):
        raise AppError("SIMULATION_EXPIRED", "测算已结束或账号已停用", 409)
    check_editor(db, write.owner, write.batch)
    if db.execute("SELECT 1 FROM shipment_report WHERE sid=?", (sid,)).fetchone():
        raise _conflict()


def _check_scope(db: sqlite3.Connection, sid: str, revisions: dict[str, int]) -> int:
    """The submitted order revision is the only scope. Never reserve tickets across tasks."""
    record = db.execute(
        """SELECT r.rows_json,r.lines FROM calculation_job j
        JOIN order_revision r ON r.batch=j.batch AND r.revision=j.revision WHERE j.id=?""",
        (sid,),
    ).fetchone()
    if not record:
        raise _missing()
    tickets: set[str] = set()
    dispatched: dict[tuple[str, ...], bool] = {}
    for row, line in zip(json.loads(record["rows_json"]), json.loads(record["lines"]), strict=True):
        oid = _ticket(row)
        tickets.add(oid)
        original = tuple(line["original_ticket"])
        selected = oid in revisions
        if all(original) and dispatched.setdefault(original, selected) != selected:
            raise AppError("SPLIT_TICKET", "同一原票被拆分，请完整选择或先核对订单", 409)
    if not revisions or not revisions.keys() <= tickets:
        raise _conflict()
    return len(tickets) - len(revisions)


def _summary(raw: str, *, expired: bool = False) -> Row:
    """Read legacy two-file reports in place. Do not rewrite any old summary or file."""
    data: Row = json.loads(raw)
    data.pop("duplicate", None)
    data.setdefault("files", ["simulation", "appointment"])
    if expired:
        # Keep the original cost.total and cost.current as the confirmation receipt.
        data.update(expired=True, files=[], order_ids=[], boxes=[], carriers=[])
        data["cost"]["orders"] = []
    return data


class Plans(Calculations):
    def initialize(self) -> None:
        with self.journal.transaction() as db:
            version = db.scalar(text("SELECT value FROM schema_meta WHERE key='plans'"))
            if version == "2":
                db.execute(
                    text(
                        "SELECT 1 FROM shipment_plan,shipment_report,report_file,"
                        "confirmed_current_ticket LIMIT 0"
                    )
                )
                return
            if version not in (None, "1"):
                raise RuntimeError("方案库版本不兼容")
            backup = "before-ticket-keys" if version else "before-plans"
            backup_database(self.path, self.journal.database.backup_dir / backup)
            if version:
                db.execute(text("DROP INDEX confirmed_current"))
                db.execute(text("ALTER TABLE confirmed_ticket DROP COLUMN current"))
            else:
                for ddl in DDL:
                    db.execute(text(ddl))
            # Keep the v1 → v2 schema upgrade for old backups. New tasks never write reservations.
            db.execute(
                text("""CREATE TABLE confirmed_current_ticket(
                sid TEXT NOT NULL REFERENCES shipment_report(sid),
                root TEXT NOT NULL REFERENCES order_batch(id), current TEXT NOT NULL,
                PRIMARY KEY(sid,current))""")
            )
            db.execute(
                text("CREATE INDEX confirmed_current ON confirmed_current_ticket(current,root)")
            )
            db.execute(
                text("""INSERT INTO confirmed_current_ticket
                SELECT s.sid,t.root,k.key FROM shipment_report s
                JOIN (SELECT DISTINCT sid,root FROM confirmed_ticket) t ON t.sid=s.sid
                JOIN json_each(s.revisions) k""")
            )
            db.execute(text("INSERT OR REPLACE INTO schema_meta VALUES('plans','2')"))

    def load(self, sid: str) -> Row:
        with self.connect() as db:
            db.execute("BEGIN")
            row = db.execute("SELECT * FROM shipment_plan WHERE sid=?", (sid,)).fetchone()
            if row is None:
                raise _missing()
            plan = dict(row)
            plan["tickets"] = [
                dict(row) for row in db.execute("SELECT * FROM ticket_change WHERE sid=?", (sid,))
            ]
            report = db.execute(
                "SELECT summary,expired FROM shipment_report WHERE sid=?", (sid,)
            ).fetchone()
            if report and report["expired"] is not None:
                raise AppError("PLAN_CLOSED", "该结果已过保留期，请查看确认摘要", 409)
            plan["report"] = _summary(report[0]) if report else None
            return plan

    def edit(
        self,
        sid: str,
        oid: str,
        expected: int,
        prior: str | None,
        revision: int,
        draft: str | None,
        saved: str | None,
        payload: str,
    ) -> None:
        with self.connect(True) as db:
            _check(db, sid)
            if (
                db.execute(
                    "SELECT 1 FROM ticket_change WHERE sid=? AND oid!=? AND draft IS NOT NULL",
                    (sid, oid),
                ).fetchone()
                and not prior
            ):
                raise AppError("UNSAVED_ORDER", "请先保存或撤销正在调整的订单", 409)
            old = db.execute(
                "SELECT revision,draft FROM ticket_change WHERE sid=? AND oid=?", (sid, oid)
            ).fetchone()
            if (tuple(old) if old else (0, None)) != (expected, prior):
                raise AppError("REVISION_CONFLICT", "订单或草稿已更新，请刷新", 409)
            db.execute(
                "INSERT OR REPLACE INTO ticket_change VALUES(?,?,?,?,?,?)",
                (sid, oid, revision, draft, saved, payload),
            )

    def choose(self, sid: str, version: int, positions: list[int]) -> None:
        with self.connect(True) as db:
            _check(db, sid)
            if not db.execute(
                """UPDATE shipment_plan SET selection=?,selection_version=selection_version+1
                WHERE sid=? AND selection_version=?""",
                (encode(positions), sid, version),
            ).rowcount:
                raise _conflict()

    def existing(
        self, owner: int, sid: str, revisions: dict[str, int] | None, key: str
    ) -> Row | None:
        with self.connect(bool(revisions is not None)) as db:
            return self._existing(db, owner, sid, revisions, key)

    @staticmethod
    def _existing(
        db: sqlite3.Connection, owner: int, sid: str, revisions: dict[str, int] | None, key: str
    ) -> Row | None:
        if (
            revisions is not None
            and db.execute(
                "SELECT 1 FROM shipment_request WHERE owner=? AND key=? AND sid!=?",
                (owner, key, sid),
            ).fetchone()
        ):
            raise _conflict()
        row = db.execute(
            "SELECT revisions,summary,expired FROM shipment_report WHERE owner=? AND sid=?",
            (owner, sid),
        ).fetchone()
        if not row:
            return None
        if revisions is not None:
            if json.loads(row["revisions"]) != revisions:
                raise _conflict()
            db.execute("INSERT OR IGNORE INTO shipment_request VALUES(?,?,?)", (owner, key, sid))
        return _summary(row["summary"], expired=row["expired"] is not None)

    def confirm_report(
        self,
        owner: int,
        summary: Row,
        revisions: dict[str, int],
        key: str,
        version: int,
        files: dict[str, bytes],
    ) -> Row:
        require_space(self.path)
        sid = summary["simulation_id"]
        originals = []
        expected = ["simulation", "appointment"]
        if summary["remaining"]:
            expected.append("remaining")
        if set(files) != set(expected):
            raise AppError("REPORT_INVALID", "归档文件不完整，请重试", 500)
        for kind in expected:
            content = files[kind]
            try:
                with ZipFile(BytesIO(content)) as book:
                    if book.testzip() or "xl/workbook.xml" not in book.namelist():
                        raise BadZipFile()
            except BadZipFile as exc:
                raise AppError("REPORT_INVALID", "报表生成失败，请重试", 500) from exc
            originals.append((sid, kind, hashlib.sha256(content).hexdigest(), content))
        with self.connect(True) as db:
            previous = self._existing(db, owner, sid, revisions, key)
            if previous:
                return previous
            _check(db, sid)
            if (
                db.execute(
                    "SELECT selection_version FROM shipment_plan WHERE sid=?", (sid,)
                ).fetchone()[0]
                != version
            ):
                raise _conflict()
            changes = {
                r[0]: (r[1], r[2])
                for r in db.execute(
                    "SELECT oid,revision,draft FROM ticket_change WHERE sid=?", (sid,)
                )
            }
            if any(draft for _, draft in changes.values()) or any(
                changes.get(oid, (0, None)) != (rev, None) for oid, rev in revisions.items()
            ):
                raise _conflict()
            if _check_scope(db, sid, revisions) != summary["remaining"]:
                raise _conflict()
            number = _number(db)
            result = dict(summary, report_id=number, files=expected)
            db.execute(
                """INSERT INTO shipment_report(sid,owner,number,created,revisions,summary)
            VALUES(?,?,?,?,?,?)""",
                (sid, owner, number, summary["committed_at"], encode(revisions), encode(result)),
            )
            db.execute("INSERT INTO shipment_request VALUES(?,?,?)", (owner, key, sid))
            db.executemany("INSERT INTO report_file VALUES(?,?,?,?)", originals)
            return result

    def recent(self, owner: int, before: int | None) -> tuple[list[Row], int]:
        with self.connect() as db:
            rows = db.execute(
                """SELECT seq,summary,expired FROM shipment_report WHERE owner=?
                AND (? IS NULL OR seq<?) ORDER BY seq DESC LIMIT 4""",
                (owner, before, before),
            ).fetchall()
            return [
                _summary(r["summary"], expired=r["expired"] is not None) for r in rows[:3]
            ], rows[2]["seq"] if len(rows) > 3 else 0

    def download(self, owner: int, sid: str, kind: str) -> bytes:
        with self.connect() as db:
            file = db.execute(
                """SELECT f.checksum,f.content FROM report_file f
                JOIN shipment_report r ON r.sid=f.sid
              WHERE r.owner=? AND f.sid=? AND f.kind=? AND r.expired IS NULL""",
                (owner, sid, kind),
            ).fetchone()
            if not file:
                raise _missing()
            data = bytes(file["content"])
            if hashlib.sha256(data).hexdigest() != file["checksum"]:
                raise AppError("REPORT_CORRUPT", "报表校验失败，请联系管理员恢复备份", 500)
            return data
