"""Saved ticket changes and the two immutable report originals share one SQLite commit."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from io import BytesIO
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

from sqlalchemy import text

from alds.adapters.persistence.calculations import Calculations
from alds.adapters.persistence.collaboration import Row, encode, now, write_context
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


def _number(db: sqlite3.Connection, kind: str) -> str:
    prefix = datetime.now(timezone(timedelta(hours=8))).strftime(kind + "-%Y%m%d-")
    table = "order_batch" if kind == "ORD" else "shipment_report"
    n = db.execute(f"SELECT COUNT(*) FROM {table} WHERE number LIKE ?", (prefix + "%",)).fetchone()[
        0
    ]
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
        JOIN order_batch b ON b.id=j.batch AND b.revision=j.revision
        JOIN clinical_account a ON a.id=j.owner AND a.enabled
        JOIN clinical_session s ON s.account=a.id AND s.expires>unixepoch() AND s.csrf=?
        WHERE j.owner=? AND j.batch=? AND j.id=? AND j.status='succeeded'
        AND j.master=(SELECT value FROM schema_meta WHERE key='master_head')""",
            (write.csrf, write.owner, write.batch, sid),
        ).fetchone()
    ):
        raise AppError("SIMULATION_EXPIRED", "测算依据已更新或账号已停用", 409)
    if db.execute("SELECT 1 FROM shipment_report WHERE sid=?", (sid,)).fetchone():
        raise _conflict()


def _input(db: sqlite3.Connection, sid: str) -> Row:
    row = db.execute(
        """SELECT r.rows_json,r.lines,r.sizes,coalesce(l.root,j.batch) root
        FROM calculation_job j JOIN order_revision r ON r.batch=j.batch AND r.revision=j.revision
        LEFT JOIN related_batch l ON l.batch=j.batch WHERE j.id=?""",
        (sid,),
    ).fetchone()
    if not row:
        raise _missing()
    return dict(
        root=row["root"],
        rows=json.loads(row["rows_json"]),
        lines=json.loads(row["lines"]),
        sizes=json.loads(row["sizes"]),
    )


def _claimed(db: sqlite3.Connection, root: str) -> set[str]:
    return {r[0] for r in db.execute("SELECT original FROM confirmed_ticket WHERE root=?", (root,))}


def _scope(
    db: sqlite3.Connection, sid: str, revisions: dict[str, int]
) -> tuple[str, set[str], int, bool]:
    data = _input(db, sid)
    root = data["root"]
    taken = _claimed(db, root)
    claimed: set[str] = set()
    selected = set()
    rest = set()
    for row, line in zip(data["rows"], data["lines"], strict=True):
        oid = _ticket(row)
        original = encode(line["original_ticket"])
        if original in taken:
            claimed.add(oid)
        if oid in revisions:
            selected.add(original)
        elif original not in taken:
            rest.add(original)
    if claimed.intersection(revisions):
        raise AppError(
            "TICKET_CONFIRMED",
            "部分订单已在同源批次确认，请核对剩余订单",
            409,
            [{"field": "order_id", "value": oid, "row": None} for oid in sorted(claimed)],
        )
    if rest.intersection(selected):
        raise AppError("SPLIT_TICKET", "同一原票被拆分，请完整选择或先核对订单", 409)
    duplicate = any(
        db.execute(
            "SELECT 1 FROM confirmed_current_ticket WHERE current=? AND root!=? LIMIT 1",
            (oid, root),
        ).fetchone()
        for oid in revisions
    )
    return root, selected, len(rest), duplicate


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
            # Reservations are unique per original. Duplicate warnings cover every
            # selected current key, including splits in expired v1 reports.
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

    def history(self, owner: int, batch: str) -> list[Row]:
        with self.connect() as db:
            records = db.execute(
                """SELECT j.id,p.number,j.revision,j.params,r.number report_id
                FROM calculation_job j JOIN shipment_plan p ON p.sid=j.id
                LEFT JOIN shipment_report r ON r.sid=j.id
                WHERE j.owner=? AND j.batch=? AND j.status='succeeded'
                ORDER BY j.finished DESC,j.seq DESC""",
                (owner, batch),
            )
            return [
                dict(
                    id=row["id"],
                    number=row["number"],
                    revision=row["revision"],
                    suppliers=json.loads(row["params"])["suppliers"],
                    report_id=row["report_id"],
                )
                for row in records
            ]

    def load(self, sid: str) -> Row:
        with self.connect() as db:
            db.execute("BEGIN")
            plan = dict(db.execute("SELECT * FROM shipment_plan WHERE sid=?", (sid,)).fetchone())
            plan["tickets"] = [
                dict(row) for row in db.execute("SELECT * FROM ticket_change WHERE sid=?", (sid,))
            ]
            report = db.execute(
                "SELECT summary FROM shipment_report WHERE sid=?", (sid,)
            ).fetchone()
            plan["report"] = json.loads(report[0]) if report else None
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

    def preview(self, sid: str, revisions: dict[str, int]) -> Row:
        with self.connect() as db:
            db.execute("BEGIN")
            _, _, remaining, duplicate = _scope(db, sid, revisions)
            return dict(remaining=remaining, duplicate=duplicate)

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
            "SELECT revisions,summary FROM shipment_report WHERE owner=? AND sid=?", (owner, sid)
        ).fetchone()
        if not row:
            return None
        if revisions is not None:
            if json.loads(row["revisions"]) != revisions:
                raise _conflict()
            db.execute("INSERT OR IGNORE INTO shipment_request VALUES(?,?,?)", (owner, key, sid))
        return dict(json.loads(row["summary"]))

    def confirm_report(
        self,
        owner: int,
        summary: Row,
        revisions: dict[str, int],
        key: str,
        version: int,
        acknowledged: bool,
        files: dict[str, bytes],
    ) -> Row:
        require_space(self.path)
        sid = summary["simulation_id"]
        originals = []
        for kind in ("simulation", "appointment"):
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
            if any(changes.get(oid, (0, None)) != (rev, None) for oid, rev in revisions.items()):
                raise _conflict()
            root, selected, remaining, duplicate = _scope(db, sid, revisions)
            if duplicate and not acknowledged:
                raise AppError(
                    "POSSIBLE_DUPLICATE", "其他批次已确认相同订单信息，请复核后再确认", 409
                )
            number = _number(db, "RPT")
            result = dict(summary, report_id=number, remaining=remaining, duplicate=duplicate)
            db.execute(
                """INSERT INTO shipment_report(sid,owner,number,created,revisions,summary)
            VALUES(?,?,?,?,?,?)""",
                (sid, owner, number, summary["committed_at"], encode(revisions), encode(result)),
            )
            db.execute("INSERT INTO shipment_request VALUES(?,?,?)", (owner, key, sid))
            db.executemany("INSERT INTO report_file VALUES(?,?,?,?)", originals)
            db.executemany(
                "INSERT INTO confirmed_ticket(root,original,sid) VALUES(?,?,?)",
                [(root, k, sid) for k in selected],
            )
            db.executemany(
                "INSERT INTO confirmed_current_ticket VALUES(?,?,?)",
                [(sid, root, oid) for oid in revisions],
            )
            return result

    def recent(self, owner: int, before: int | None) -> tuple[list[Row], int]:
        with self.connect() as db:
            rows = db.execute(
                """SELECT seq,summary,expired FROM shipment_report WHERE owner=?
                AND (? IS NULL OR seq<?) ORDER BY seq DESC LIMIT 4""",
                (owner, before, before),
            ).fetchall()
            return [
                dict(json.loads(r["summary"]), expired=r["expired"] is not None) for r in rows[:3]
            ], rows[2]["seq"] if len(rows) > 3 else 0

    def download(self, owner: int, sid: str, kind: str) -> bytes:
        with self.connect() as db:
            file = db.execute(
                """SELECT f.checksum,f.content FROM report_file f
                JOIN shipment_report r ON r.sid=f.sid
              WHERE r.owner=? AND f.sid=? AND f.kind=?""",
                (owner, sid, kind),
            ).fetchone()
            if not file:
                raise _missing()
            data = bytes(file["content"])
            if hashlib.sha256(data).hexdigest() != file["checksum"]:
                raise AppError("REPORT_CORRUPT", "报表校验失败，请联系管理员恢复备份", 500)
            return data

    def related(self, owner: int, sid: str, kind: str) -> str:
        with self.connect(True) as db:
            if not db.execute(
                """SELECT 1 FROM shipment_report r JOIN clinical_account a ON a.id=r.owner
                WHERE owner=? AND sid=? AND a.enabled""",
                (owner, sid),
            ).fetchone():
                raise _missing()
            if kind == "remaining":
                linked = db.execute(
                    "SELECT batch FROM related_batch WHERE sid=? AND kind='remaining'", (sid,)
                ).fetchone()
                if linked:
                    return str(linked[0])
            data = _input(db, sid)
            taken = _claimed(db, data["root"])
            own = {
                r[0]
                for r in db.execute("SELECT original FROM confirmed_ticket WHERE sid=?", (sid,))
            }
            rows, lines = [], []
            for row, line in zip(data["rows"], data["lines"], strict=True):
                original = encode(line["original_ticket"])
                include = original not in taken if kind == "remaining" else original in own
                if include:
                    rows.append(row)
                    lines.append(line)
            if not rows:
                raise AppError("NO_REMAINING", "没有剩余订单", 409)
            batch = uuid4().hex
            root = data["root"] if kind == "remaining" else batch
            number = _number(db, "ORD")
            current = json.loads(
                db.execute(
                    """SELECT r.sizes FROM calculation_job j
                JOIN order_batch b ON b.id=j.batch
                JOIN order_revision r ON r.batch=b.id AND r.revision=b.revision
                WHERE j.id=?""",
                    (sid,),
                ).fetchone()[0]
            )
            products = {r["drug_sap"] for r in rows}
            sizes = {k: v for k, v in current.items() if k in products}
            master = db.execute("SELECT value FROM schema_meta WHERE key='master_head'").fetchone()[
                0
            ]
            db.execute(
                """INSERT INTO order_batch(id,number,owner,created,filename,
                checksum,warnings,revision,source)
              VALUES(?,?,?,?,?,?,'[]',1,?)""",
                (
                    batch,
                    number,
                    owner,
                    now(),
                    ("剩余订单" if kind == "remaining" else "业务修订") + number,
                    hashlib.sha256(encode(rows).encode()).hexdigest(),
                    kind,
                ),
            )
            db.execute(
                """INSERT INTO order_revision(batch,revision,created,rows_json,sizes,lines,master)
              VALUES(?,1,?,?,?,?,?)""",
                (batch, now(), encode(rows), encode(sizes), encode(lines), master),
            )
            db.execute("INSERT INTO related_batch VALUES(?,?,?,?)", (batch, root, sid, kind))
            return batch
