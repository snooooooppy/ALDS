"""Append-only clinical inputs and private drafts. Enabled only on account databases."""

from __future__ import annotations

import hashlib
import json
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

    def batches(self, owner: int) -> list[Row]:
        with self.database.session_factory() as db:
            return [
                dict(row)
                for row in db.execute(
                    text("""SELECT id,number,filename,created,
                revision,source,status FROM order_batch WHERE owner=:owner
                ORDER BY created DESC"""),
                    {"owner": owner},
                ).mappings()
            ]

    @staticmethod
    def _read(db: Session, owner: int, batch: str, revision: int | None = None) -> Row:
        row = (
            db.execute(
                text("""SELECT b.filename,b.warnings,r.* FROM order_batch b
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
                revision=row["revision"],
                master=row["master"],
                warnings=json.loads(row["warnings"]) if row["revision"] == 1 else [],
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
        check_duplicate: bool,
    ) -> str:
        checksum = hashlib.sha256(content).hexdigest()
        batch = uuid4().hex
        with self.transaction() as db:
            if check_duplicate:
                duplicate = db.execute(
                    text("""SELECT id,number FROM order_batch WHERE owner=:owner
                    AND checksum=:checksum ORDER BY created DESC LIMIT 1"""),
                    {"owner": owner, "checksum": checksum},
                ).first()
                if duplicate:
                    raise AppError(
                        "DUPLICATE_BATCH",
                        f"已导入相同文件（{duplicate.number}）",
                        409,
                        [{"field": "batch", "value": duplicate.id, "row": None}],
                    )
            date = datetime.now(timezone(timedelta(hours=8))).strftime("ORD-%Y%m%d-")
            seq = (
                int(
                    db.scalar(
                        text("SELECT COUNT(*) FROM order_batch WHERE number LIKE :prefix"),
                        {"prefix": date + "%"},
                    )
                    or 0
                )
                + 1
            )
            db.execute(
                text("""INSERT INTO order_batch
                (id,number,owner,created,filename,checksum,warnings,revision)
                VALUES(:id,:number,:owner,:created,:filename,:checksum,:warnings,0)"""),
                dict(
                    id=batch,
                    number=f"{date}{seq:03d}",
                    owner=owner,
                    created=now(),
                    filename=filename,
                    checksum=checksum,
                    warnings=encode(warnings),
                ),
            )
            self.append(db, owner, batch, 0, rows, {})
        return batch

    @staticmethod
    def append(
        db: Session,
        owner: int,
        batch: str,
        expected: int,
        rows: list[dict[str, str]],
        sizes: dict[str, dict[str, str]],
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
                line=i + 2,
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
        # Retire across unopened batches too. A later deletion must not revive old sizes.
        found = False
        batches = db.execute(
            text("""SELECT b.id,b.revision,r.sizes
             FROM order_batch b JOIN order_revision r ON b.id=r.batch
             AND b.revision=r.revision WHERE r.sizes!='{}'""")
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
    ) -> None:
        with self.transaction() as db:
            require_head(db)
            self.append(db, owner, batch, expected, rows, sizes)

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
