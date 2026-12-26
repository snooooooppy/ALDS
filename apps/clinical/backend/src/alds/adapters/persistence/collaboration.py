"""Append-only clinical inputs and private drafts. Enabled only on account databases."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session

from alds.adapters.persistence.db import Database
from alds.ops.backup import backup_database
from alds.shared.errors import AppError

Row = dict[str, Any]
DDL = {
    "master_snapshot": """CREATE TABLE master_snapshot(
        id TEXT PRIMARY KEY, previous TEXT REFERENCES master_snapshot(id),
        created TEXT NOT NULL, actor INTEGER REFERENCES clinical_account(id),
        source TEXT NOT NULL, versions TEXT NOT NULL, zones TEXT NOT NULL,
        temperatures TEXT NOT NULL, settings TEXT NOT NULL)""",
    "order_batch": """CREATE TABLE order_batch(
        id TEXT PRIMARY KEY, number TEXT UNIQUE NOT NULL, owner INTEGER NOT NULL
        REFERENCES clinical_account(id), created TEXT NOT NULL, filename TEXT NOT NULL,
        checksum TEXT NOT NULL, warnings TEXT NOT NULL, revision INTEGER NOT NULL,
        source TEXT NOT NULL DEFAULT 'import', status TEXT NOT NULL DEFAULT 'active')""",
    "order_revision": """CREATE TABLE order_revision(
        batch TEXT NOT NULL REFERENCES order_batch(id), revision INTEGER NOT NULL,
        created TEXT NOT NULL, rows_json TEXT NOT NULL, sizes TEXT NOT NULL,
        lines TEXT NOT NULL, master TEXT NOT NULL REFERENCES master_snapshot(id),
        PRIMARY KEY(batch,revision))""",
    "private_draft": """CREATE TABLE private_draft(
        owner INTEGER NOT NULL REFERENCES clinical_account(id), object TEXT NOT NULL,
        base TEXT NOT NULL, revision INTEGER NOT NULL, created TEXT NOT NULL,
        conflict TEXT NOT NULL, payload TEXT, PRIMARY KEY(owner,object,conflict))""",
}


@dataclass(frozen=True)
class Write:
    owner: int
    master: str | None
    source: str
    batch: str
    revision: str | None
    csrf: str = ""
    editor: str = ""


write_context: ContextVar[Write | None] = ContextVar("clinical_write", default=None)


def encode(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def now() -> str:
    return datetime.now(UTC).isoformat()


def head(db: Session) -> str:
    return str(db.scalar(text("SELECT value FROM schema_meta WHERE key='master_head'")) or "")


def require_head(db: Session, *, maintain: bool = False) -> Write:
    write = write_context.get()
    if not write or not write.master or write.master != head(db):
        raise AppError("STALE_DATA", "主数据版本缺失或已变化，请刷新后核对", 409)
    if not db.scalar(
        text("""SELECT 1 FROM clinical_account
        WHERE id=:owner AND enabled AND (NOT :maintain OR maintain)"""),
        {"owner": write.owner, "maintain": maintain},
    ):
        raise AppError("ACCESS_CHANGED", "账号权限已变化，请重新登录", 403)
    return write


# The lease and the business change must be checked under the same SQLite write lock.
LOCKED = "('queued','running','cancelling','interrupted','succeeded','expired','ended')"


def check_editor(
    db: sqlite3.Connection | Session, owner: int, batch: str, *, orders: bool = False
) -> None:
    write = write_context.get()
    sql = f"""SELECT status,editor,edit_until>unixepoch(),
        EXISTS(SELECT 1 FROM calculation_job WHERE batch=:id AND status IN {LOCKED})
        FROM order_batch WHERE id=:id AND owner=:owner"""
    params = {"id": batch, "owner": owner}
    row = (
        db.execute(text(sql), params).first()
        if isinstance(db, Session)
        else db.execute(sql, params).fetchone()
    )
    if not row:
        raise AppError("BATCH_NOT_FOUND", "找不到该任务", 404)
    if row[0] != "active" or (orders and row[3]):
        raise AppError("TASK_LOCKED", "任务已锁定，请打开当前任务查看进度或结果", 409)
    if row[1] and (not write or write.editor != row[1] or not row[2]):
        raise AppError("EDITOR_CHANGED", "编辑权已转移或到期，请重新核对任务", 409)


class Journal:
    def __init__(self, database: Database):
        self.database = database

    @contextmanager
    def transaction(self) -> Iterator[Session]:
        with self.database.session_factory() as db, db.begin():
            db.connection().exec_driver_sql("BEGIN IMMEDIATE")
            yield db

    def migrate(self, db: Session) -> bool:
        version = db.scalar(text("SELECT value FROM schema_meta WHERE key='collaboration'"))
        tables = (
            set(db.scalars(text("SELECT name FROM sqlite_master WHERE type='table'"))) & DDL.keys()
        )
        if (
            version == "1"
            and tables == set(DDL)
            and db.scalar(text("SELECT 1 FROM master_snapshot WHERE id=:id"), {"id": head(db)})
        ):
            return False
        if version is not None or tables or head(db):
            raise RuntimeError("临床协作库版本或快照异常，拒绝启动")
        backup_database(self.database.path, self.database.backup_dir / "before-collaboration")
        for statement in DDL.values():
            db.execute(text(statement))
        db.execute(text("CREATE INDEX owner_batches ON order_batch(owner,created DESC)"))
        db.execute(
            text(
                "ALTER TABLE master_change ADD COLUMN snapshot TEXT REFERENCES master_snapshot(id)"
            )
        )
        db.execute(text("INSERT INTO schema_meta VALUES('collaboration','1')"))
        return True

    def require_batch(self, owner: int, batch: str) -> None:
        with self.database.session_factory() as db:
            if not db.scalar(
                text("SELECT 1 FROM order_batch WHERE id=:id AND owner=:owner"),
                dict(id=batch, owner=owner),
            ):
                raise AppError("BATCH_NOT_FOUND", "找不到该任务", 404)

    def require_editable(self, owner: int, batch: str) -> None:
        with self.database.session_factory() as db:
            check_editor(db, owner, batch, orders=True)

    def initialize_tasks(self) -> None:
        """Add metadata without rewriting immutable inputs, results or report files."""
        with self.transaction() as db:
            version = db.scalar(text("SELECT value FROM schema_meta WHERE key='tasks'"))
            if version == "1":
                db.execute(
                    text(
                        "SELECT sheet,origin,suppliers,abandoned,editor,edit_until "
                        "FROM order_batch LIMIT 0"
                    )
                )
                return
            if version is not None:
                raise RuntimeError("临床任务库版本不兼容")
            backup_database(self.database.path, self.database.backup_dir / "before-tasks")
            for column in (
                "sheet TEXT NOT NULL DEFAULT ''",
                "origin TEXT NOT NULL DEFAULT '苏州'",
                "suppliers TEXT NOT NULL DEFAULT '[]'",
                "abandoned INTEGER",
                "editor TEXT",
                "edit_until INTEGER",
            ):
                db.execute(text(f"ALTER TABLE order_batch ADD COLUMN {column}"))
            for column in ("included_count", "deferred_count"):
                db.execute(text(f"ALTER TABLE calculation_job ADD COLUMN {column} INTEGER"))
            db.execute(text("CREATE INDEX task_attempts ON calculation_job(batch,seq DESC)"))
            db.execute(text("""CREATE TABLE task_numbers(number TEXT PRIMARY KEY)"""))
            db.execute(text("INSERT INTO task_numbers SELECT number FROM order_batch"))
            db.execute(
                text("""UPDATE order_batch AS b SET (origin,suppliers)=(
                SELECT coalesce(json_extract(params,'$.default_origin_city'),'苏州'),
                       coalesce(json_extract(params,'$.suppliers'),'[]')
                FROM calculation_job j WHERE j.batch=b.id ORDER BY seq DESC LIMIT 1)
                WHERE EXISTS(SELECT 1 FROM calculation_job j WHERE j.batch=b.id)""")
            )
            # Only a single historical ended result represents an abandoned upload.
            db.execute(
                text("""UPDATE order_batch AS b SET status='abandoned',abandoned=(
                SELECT p.ended FROM calculation_job j JOIN shipment_plan p ON p.sid=j.id
                WHERE j.batch=b.id AND j.status='ended')
                WHERE EXISTS(SELECT 1 FROM calculation_job j JOIN shipment_plan p ON p.sid=j.id
                    WHERE j.batch=b.id AND j.status='ended' AND p.ended IS NOT NULL
                    AND j.revision=b.revision
                    AND j.seq=(SELECT max(seq) FROM calculation_job WHERE batch=b.id)
                    AND NOT EXISTS(SELECT 1 FROM ticket_change t
                                   WHERE t.sid=j.id AND t.draft IS NOT NULL))
                AND NOT EXISTS(SELECT 1 FROM private_draft d
                               WHERE d.object=b.id AND d.payload IS NOT NULL)
                AND NOT EXISTS(SELECT 1 FROM related_batch r WHERE r.batch=b.id OR r.root=b.id)
                AND (SELECT count(*) FROM calculation_job j WHERE j.batch=b.id AND
                     j.status IN ('ended','succeeded','expired','queued','running',
                                  'interrupted','cancelling'))=1""")
            )
            db.execute(text("INSERT INTO schema_meta VALUES('tasks','1')"))

    @staticmethod
    def _read(db: Session, owner: int, batch: str, revision: int | None = None) -> Row:
        row = (
            db.execute(
                text("""SELECT b.filename,b.number,b.sheet,b.origin,b.suppliers,b.warnings,r.*
            FROM order_batch b
            JOIN order_revision r ON b.id=r.batch AND r.revision=coalesce(:rev,b.revision)
            WHERE b.id=:id AND b.owner=:owner"""),
                {"owner": owner, "id": batch, "rev": revision},
            )
            .mappings()
            .first()
        )
        if not row:
            raise AppError("BATCH_NOT_FOUND", "找不到该批次或版本", 404)
        return dict(row)

    def read(self, owner: int, batch: str, revision: int | None = None) -> Row:
        with self.database.session_factory() as db:
            row = self._read(db, owner, batch, revision)
            return dict(
                filename=row["filename"],
                number=row["number"],
                sheet=row["sheet"],
                origin=row["origin"],
                suppliers=json.loads(row["suppliers"]),
                revision=row["revision"],
                master=row["master"],
                warnings=json.loads(row["warnings"]),
                rows=json.loads(row["rows_json"]),
                sizes=json.loads(row["sizes"]),
                lines=json.loads(row["lines"]),
            )

    def create(
        self,
        owner: int,
        filename: str,
        content: bytes,
        rows: list[dict[str, str]],
        warnings: list[str],
        *,
        sheet: str = "",
        lines: list[int] | None = None,
        origin: str = "苏州",
        suppliers: list[str] | None = None,
    ) -> str:
        checksum = hashlib.sha256(content).hexdigest()
        batch = uuid4().hex
        with self.transaction() as db:
            date = datetime.now(timezone(timedelta(hours=8))).strftime("ORD-%Y%m%d-")
            seq = (
                int(
                    db.scalar(
                        text(
                            "SELECT coalesce(max(CAST(substr(number,14) AS INTEGER)),0) "
                            "FROM task_numbers WHERE number LIKE :prefix"
                        ),
                        {"prefix": date + "%"},
                    )
                    or 0
                )
                + 1
            )
            db.execute(
                text("INSERT INTO task_numbers VALUES(:number)"), dict(number=f"{date}{seq:03d}")
            )
            db.execute(
                text("""INSERT INTO order_batch
                (id,number,owner,created,filename,checksum,warnings,revision,sheet,origin,suppliers)
                VALUES(:id,:number,:owner,:created,:filename,:checksum,:warnings,0,:sheet,:origin,:suppliers)"""),
                dict(
                    id=batch,
                    number=f"{date}{seq:03d}",
                    owner=owner,
                    created=now(),
                    filename=filename,
                    checksum=checksum,
                    warnings=encode(warnings),
                    sheet=sheet,
                    origin=origin,
                    suppliers=encode(suppliers or []),
                ),
            )
            self.append(db, owner, batch, 0, rows, {}, lines)
        return batch

    @staticmethod
    def append(
        db: Session,
        owner: int,
        batch: str,
        expected: int,
        rows: list[dict[str, str]],
        sizes: dict[str, dict[str, str]],
        source_rows: list[int] | None = None,
    ) -> None:
        previous = []
        if expected:
            old = Journal._read(db, owner, batch)
            if old["revision"] != expected:
                raise AppError("ORDERS_CHANGED", "订单版本已变化，请刷新后核对", 409)
            previous = json.loads(old["lines"])
            if len(previous) != len(rows):
                raise AppError("ROW_COUNT_CHANGED", "请重新导入增删行后的订单", 422)
        lines = previous or [
            dict(
                id=uuid4().hex,
                line=source_rows[i] if source_rows else i + 2,
                original_ticket=[r[k].strip() for k in ("plan_id", "center_id", "center_sap")],
            )
            for i, r in enumerate(rows)
        ]
        params = dict(
            owner=owner,
            batch=batch,
            expected=expected,
            rev=expected + 1,
            created=now(),
            rows=encode(rows),
            sizes=encode(sizes),
            lines=encode(lines),
            master=head(db),
        )
        changed = db.scalar(
            text("""UPDATE order_batch SET revision=:rev WHERE owner=:owner
            AND id=:batch AND revision=:expected RETURNING revision"""),
            params,
        )
        if not changed:
            raise AppError("ORDERS_CHANGED", "订单版本冲突", 409)
        db.execute(
            text("""INSERT INTO order_revision VALUES
            (:batch,:rev,:created,:rows,:sizes,:lines,:master)"""),
            params,
        )

    @staticmethod
    def retire_sizes(
        db: Session, completed: set[str], publishing: str | None, expected: str | None
    ) -> None:
        if publishing:
            write = write_context.get()
            assert write is not None
            check_editor(db, write.owner, publishing, orders=True)
        # Retire across unopened batches too. A later deletion must not revive old sizes.
        found = False
        batches = db.execute(
            text(f"""SELECT b.id,b.revision,r.sizes
             FROM order_batch b JOIN order_revision r ON b.id=r.batch
             AND b.revision=r.revision WHERE r.sizes!='{{}}' AND b.status='active'
             AND NOT EXISTS(SELECT 1 FROM calculation_job j WHERE j.batch=b.id
             AND j.status IN {LOCKED})""")
        ).all()
        for batch, revision, raw in batches:
            sizes = json.loads(raw)
            remaining = {k: v for k, v in sizes.items() if k not in completed}
            if sizes == remaining:
                continue
            if publishing == batch:
                found = True
                if str(revision) != expected:
                    raise AppError("ORDERS_CHANGED", "订单已变化", 409)
            params = dict(
                batch=batch, rev=revision, created=now(), sizes=encode(remaining), master=head(db)
            )
            db.execute(
                text("""INSERT INTO order_revision
                SELECT batch,revision+1,:created,rows_json,:sizes,lines,:master
                FROM order_revision WHERE batch=:batch AND revision=:rev"""),
                params,
            )
            db.execute(text("UPDATE order_batch SET revision=revision+1 WHERE id=:batch"), params)
        if publishing and not found:
            raise AppError("ORDERS_CHANGED", "临时尺寸已变化，请重新核对", 409)

    def save(
        self,
        owner: int,
        batch: str,
        expected: int,
        rows: list[dict[str, str]],
        sizes: dict[str, dict[str, str]],
        *,
        origin: str | None = None,
        suppliers: list[str] | None = None,
    ) -> None:
        with self.transaction() as db:
            require_head(db)
            check_editor(db, owner, batch, orders=True)
            self.append(db, owner, batch, expected, rows, sizes)
            if origin is not None or suppliers is not None:
                db.execute(
                    text("""UPDATE order_batch SET origin=coalesce(:origin,origin),
                         suppliers=coalesce(:suppliers,suppliers) WHERE id=:batch"""),
                    dict(
                        origin=origin,
                        suppliers=encode(suppliers) if suppliers is not None else None,
                        batch=batch,
                    ),
                )

    @staticmethod
    def _base(db: Session, owner: int, obj: str) -> str:
        if obj == "master":
            return head(db)
        rev = db.scalar(
            text("SELECT revision FROM order_batch WHERE owner=:owner AND id=:id"),
            {"owner": owner, "id": obj},
        )
        if not rev:
            raise AppError("BATCH_NOT_FOUND", "批次不存在", 404)
        return str(rev)

    def draft_index(self, owner: int, obj: str) -> list[Row]:
        with self.database.session_factory() as db:
            self._base(db, owner, obj)
            return [
                dict(row)
                for row in db.execute(
                    text("""SELECT base,revision,created,conflict,payload IS NOT NULL AS available
              FROM private_draft WHERE owner=:owner AND object=:obj
              ORDER BY conflict='',created DESC"""),
                    {"owner": owner, "obj": obj},
                ).mappings()
            ]

    def draft_payload(self, owner: int, obj: str, revision: int, conflict: str) -> Row:
        with self.database.session_factory() as db:
            self._base(db, owner, obj)
            data = db.scalar(
                text("""SELECT payload FROM private_draft WHERE owner=:owner
              AND object=:obj AND revision=:revision AND conflict=:conflict"""),
                dict(owner=owner, obj=obj, revision=revision, conflict=conflict),
            )
            if not data:
                raise AppError("DRAFT_CHANGED", "草稿已变化，请刷新后核对", 409)
            return dict(json.loads(data))

    def drafts(self, owner: int, obj: str) -> list[Row]:
        with self.database.session_factory() as db:
            self._base(db, owner, obj)
            return [
                dict(row, payload=json.loads(row["payload"]) if row["payload"] else None)
                for row in db.execute(
                    text("""SELECT base,revision,created,conflict,payload
                    FROM private_draft WHERE owner=:owner AND object=:obj
                    ORDER BY conflict='',created DESC"""),
                    {"owner": owner, "obj": obj},
                ).mappings()
            ]

    def draft(
        self,
        owner: int,
        obj: str,
        base: str,
        revision: int,
        payload: Row | None,
        *,
        preserve: bool = False,
    ) -> Row:
        data = encode(payload) if payload is not None else None
        if data and len(data.encode()) > 50 * 1024 * 1024:
            raise AppError("DRAFT_SIZE", "草稿超过 50 MB", 413)
        with self.transaction() as db:
            current = self._base(db, owner, obj)
            if obj != "master":
                check_editor(db, owner, obj, orders=True)
            args = dict(owner=owner, obj=obj, base=base, created=now(), payload=data)
            last = (
                db.scalar(
                    text("""SELECT revision FROM private_draft
                WHERE owner=:owner AND object=:obj AND conflict=''"""),
                    args,
                )
                or 0
            )
            conflict = last != revision or current != base
            if conflict and data is None:
                raise AppError("DRAFT_CHANGED", "草稿已更新，未删除", 409)
            if preserve and data is None:
                return dict(revision=last)
            if not conflict:
                # Keep drafts based on an older published revision available for comparison.
                db.execute(
                    text("""UPDATE private_draft SET conflict=:copy
                    WHERE owner=:owner AND object=:obj AND conflict=''
                    AND (base!=:base OR :preserve) AND payload IS NOT NULL"""),
                    dict(args, copy=uuid4().hex, preserve=preserve),
                )
            key = uuid4().hex if conflict else ""
            db.execute(
                text("""INSERT OR REPLACE INTO private_draft
                (owner,object,base,revision,created,conflict,payload)
                VALUES(:owner,:obj,:base,:rev,:created,:key,:payload)"""),
                dict(args, rev=revision + 1, key=key),
            )
        if conflict:
            raise AppError("DRAFT_CHANGED", "版本冲突，已单独保留本次草稿，请刷新后核对", 409)
        return dict(revision=revision + 1)
