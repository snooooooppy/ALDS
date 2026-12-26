"""Durable, single-slot FIFO for immutable clinical inputs."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from time import time
from uuid import uuid4

from sqlalchemy import text

from alds.adapters.persistence.collaboration import Journal, Row, Write, check_editor, encode
from alds.ops.backup import backup_database
from alds.shared.errors import AppError

# Bump when solver semantics or the saved recommendation format change.
ENGINE = "clinical-1"
LIMIT = 900
LEASE = 30
DDL = [
    """CREATE TABLE calculation_job(
        seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE NOT NULL,
        owner INTEGER NOT NULL REFERENCES clinical_account(id), batch TEXT NOT NULL,
        revision INTEGER NOT NULL, master TEXT NOT NULL REFERENCES master_snapshot(id),
        engine TEXT NOT NULL, params TEXT NOT NULL, digest TEXT NOT NULL,
        status TEXT NOT NULL, created REAL NOT NULL, started REAL, heartbeat REAL,
        finished REAL, executor TEXT, attempt INTEGER NOT NULL DEFAULT 0,
        retries INTEGER NOT NULL DEFAULT 0, message TEXT, result TEXT,
        FOREIGN KEY(batch,revision) REFERENCES order_revision(batch,revision))""",
    "CREATE INDEX calculation_fifo ON calculation_job(status,seq)",
    "CREATE INDEX calculation_owner ON calculation_job(owner,seq)",
    """CREATE UNIQUE INDEX calculation_slot ON calculation_job((1))
       WHERE status IN ('running','cancelling')""",
    """CREATE TABLE calculation_request(owner INTEGER NOT NULL, key TEXT NOT NULL,
       job TEXT NOT NULL REFERENCES calculation_job(id), PRIMARY KEY(owner,key))""",
    """CREATE TRIGGER disable_calculations AFTER UPDATE OF enabled ON clinical_account
       WHEN NEW.enabled=0 BEGIN
       UPDATE calculation_job SET status='cancelled',finished=unixepoch()
       WHERE owner=NEW.id AND status='queued';
       UPDATE calculation_job SET status='cancelling'
       WHERE owner=NEW.id AND status='running'; END""",
]
# A submitted revision and master are immutable. Later publications do not invalidate them.
STALE = "j.status='expired'"
FIELDS = f"""j.id,j.batch,j.revision,j.master,j.engine,j.status,j.created,j.started,
j.finished,j.attempt,j.message,b.number,j.included_count,j.deferred_count,
json_array_length(j.params,'$.suppliers') supplier_count,
EXISTS(SELECT 1 FROM shipment_report WHERE sid=j.id) confirmed,
(SELECT number FROM shipment_plan WHERE sid=j.id) plan_number,
{STALE} stale,
(SELECT count(*) FROM ticket_change WHERE sid=j.id AND draft IS NOT NULL) draft_count,
CASE WHEN j.status='queued' THEN
(SELECT count(*) FROM calculation_job WHERE status='queued' AND seq<=j.seq) END position"""
LEASE_MATCH = (
    "id=:id AND executor=:executor AND attempt=:attempt AND status IN ('running','cancelling')"
)


class Calculations:
    def __init__(self, journal: Journal):
        self.journal = journal
        self.path = journal.database.path

    def initialize(self) -> None:
        with self.journal.transaction() as db:
            version = db.scalar(text("SELECT value FROM schema_meta WHERE key='calculations'"))
            if version == "1":
                db.execute(text("SELECT 1 FROM calculation_job,calculation_request LIMIT 0"))
                return
            if version is not None:
                raise RuntimeError("测算队列版本不兼容")
            backup_database(self.path, self.journal.database.backup_dir / "before-calculations")
            for statement in DDL:
                db.execute(text(statement))
            db.execute(text("INSERT INTO schema_meta VALUES('calculations','1')"))

    @contextmanager
    def connect(self, write: bool = False) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                if write:
                    db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    def submit(
        self, w: Write, key: str, params: Row, validate: Callable[[], tuple[int, int]]
    ) -> str:
        params = {**params, "suppliers": sorted(set(params["suppliers"]))}
        digest = hashlib.sha256(
            json.dumps([w.batch, w.revision, w.master, params], sort_keys=True).encode()
        ).hexdigest()
        with self.connect(True) as db:
            prior = db.execute(
                """SELECT j.id,j.digest FROM calculation_request r
                JOIN calculation_job j ON j.id=r.job
                WHERE r.owner=? AND r.key=?""",
                (w.owner, key),
            ).fetchone()
            if prior:
                if prior["digest"] != digest:
                    raise AppError("REQUEST_CONFLICT", "同一提交编号不能更换测算输入", 409)
                return str(prior["id"])
            check_editor(db, w.owner, w.batch)
            current = db.execute(
                """SELECT b.revision,(SELECT value FROM schema_meta WHERE key='master_head') master
                FROM order_batch b JOIN clinical_account a ON b.owner=a.id
                WHERE b.id=? AND b.owner=? AND a.enabled""",
                (w.batch, w.owner),
            ).fetchone()
            if (
                not current
                or str(current["revision"]) != w.revision
                or current["master"] != w.master
            ):
                raise AppError("STALE_DATA", "请重新选择批次并核对订单和主数据版本", 409)
            prior = db.execute(
                """SELECT id FROM calculation_job WHERE owner=? AND digest=? AND engine=?
                AND status IN ('queued','running','cancelling')""",
                (w.owner, digest, ENGINE),
            ).fetchone()
            jid = str(prior["id"]) if prior else uuid4().hex
            if not prior:
                check_editor(db, w.owner, w.batch, orders=True)
                self._capacity(db, w.owner)
                included, deferred = validate()
                db.execute(
                    """UPDATE order_batch SET origin=?,suppliers=? WHERE id=?""",
                    (params["default_origin_city"], encode(params["suppliers"]), w.batch),
                )
                db.execute(
                    """INSERT INTO calculation_job
                    (id,owner,batch,revision,master,engine,params,digest,status,created,included_count,deferred_count)
                    VALUES(?,?,?,?,?,?,?,?,'queued',?,?,?)""",
                    (
                        jid,
                        w.owner,
                        w.batch,
                        w.revision,
                        w.master,
                        ENGINE,
                        encode(params),
                        digest,
                        time(),
                        included,
                        deferred,
                    ),
                )
            db.execute("INSERT INTO calculation_request VALUES(?,?,?)", (w.owner, key, jid))
            return jid

    @staticmethod
    def _capacity(db: sqlite3.Connection, owner: int) -> None:
        total, own = db.execute(
            """SELECT count(*),coalesce(sum(owner=?),0) FROM calculation_job
            WHERE status IN ('queued','running','cancelling')""",
            (owner,),
        ).fetchone()
        if total >= 50 or own >= 5:
            raise AppError("QUEUE_FULL", "待处理测算已达上限，请稍后再试", 429)

    def list_jobs(
        self,
        owner: int,
        jid: str | None = None,
        batch: str | None = None,
        *,
        ended: bool = False,
        offset: int = 0,
    ) -> list[Row]:
        with self.connect() as db:
            rows = db.execute(
                f"""SELECT {FIELDS} FROM calculation_job j JOIN order_batch b ON b.id=j.batch
              WHERE j.owner=? AND (? IS NULL OR j.id=?) AND (? IS NULL OR j.batch=?)
              AND (NOT ? OR j.status='ended')
              ORDER BY j.status IN ('queued','running','cancelling','interrupted') DESC,
              j.seq DESC LIMIT 50 OFFSET ?""",
                (owner, jid, jid, batch, batch, ended, offset),
            )
            return [dict(r) for r in rows]

    def get(self, owner: int, jid: str) -> Row:
        rows = self.list_jobs(owner, jid)
        if not rows:
            raise AppError("JOB_NOT_FOUND", "测算任务不存在", 404)
        return rows[0]

    def change(self, owner: int, jid: str, retry: bool) -> None:
        with self.connect(True) as db:
            job = db.execute(
                "SELECT status,engine,digest,batch FROM calculation_job WHERE owner=? AND id=?",
                (owner, jid),
            ).fetchone()
            if not job:
                raise AppError("JOB_NOT_FOUND", "测算任务不存在", 404)
            check_editor(db, owner, job["batch"])
            status = job["status"]
            if retry:
                if status != "interrupted" or job["engine"] != ENGINE:
                    raise AppError(
                        "RESTART_UNAVAILABLE", "仅可恢复引擎兼容的中断任务，请重新测算", 409
                    )
                if db.execute(
                    """SELECT 1 FROM calculation_job WHERE owner=? AND batch=?
                    AND status IN ('queued','running','cancelling',
                                   'succeeded','expired','ended')""",
                    (owner, job["batch"]),
                ).fetchone():
                    raise AppError("JOB_ACTIVE", "相同输入的测算正在处理中", 409)
                self._capacity(db, owner)
                db.execute(
                    """UPDATE calculation_job SET status='queued',started=NULL,finished=NULL,
                    executor=NULL,heartbeat=NULL,message=NULL WHERE id=? AND EXISTS
                    (SELECT 1 FROM clinical_account WHERE id=? AND enabled)""",
                    (jid, owner),
                )
            elif status in ("queued", "interrupted"):
                db.execute(
                    "UPDATE calculation_job SET status='cancelled',finished=? WHERE id=?",
                    (time(), jid),
                )
            elif status == "running":
                db.execute("UPDATE calculation_job SET status='cancelling' WHERE id=?", (jid,))
            elif status not in ("cancelled", "cancelling"):
                raise AppError("JOB_FINISHED", "任务已结束，无法取消", 409)

    def claim(self, executor: str) -> Row | None:
        with self.connect(True) as db:
            now = time()
            db.execute(
                """UPDATE calculation_job SET status=CASE WHEN status='cancelling'
                THEN 'cancelled' ELSE 'interrupted' END,finished=?,message=NULL
                WHERE status IN ('running','cancelling') AND heartbeat<?""",
                (now, now - LEASE),
            )
            if db.execute(
                "SELECT 1 FROM calculation_job WHERE status IN ('running','cancelling')"
            ).fetchone():
                return None
            db.execute(
                """UPDATE calculation_job SET status='failed',
                message='引擎版本已变，请重新测算',finished=?
                WHERE status='queued' AND engine!=?""",
                (now, ENGINE),
            )
            job = db.execute(
                """UPDATE calculation_job SET status='running',attempt=attempt+1,executor=?,
                started=?,heartbeat=? WHERE seq=(SELECT min(seq) FROM calculation_job
                WHERE status='queued'
                AND owner IN (SELECT id FROM clinical_account WHERE enabled)) RETURNING *""",
                (executor, now, now),
            ).fetchone()
            return dict(job) if job else None

    def progress(self, job: Row, message: str) -> None:
        """Publish only the current attempt's latest status without blocking the solver."""
        try:
            with self.connect() as db:
                db.execute("PRAGMA busy_timeout=0")
                db.execute(
                    f"""UPDATE calculation_job SET message=:message WHERE {LEASE_MATCH}
                    AND status='running' AND heartbeat>=:cutoff""",
                    dict(job, message=message, cutoff=time() - LEASE),
                )
        except sqlite3.OperationalError:
            # Progress is best effort. Only the supervisor can renew the lease.
            return

    def pulse(self, job: Row) -> bool:
        with self.connect(True) as db:
            return bool(
                db.execute(
                    f"""UPDATE calculation_job SET heartbeat=:now WHERE {LEASE_MATCH}
                AND status='running' AND heartbeat>=:cutoff""",
                    dict(job, now=time(), cutoff=time() - LEASE),
                ).rowcount
            )

    def finish(
        self, job: Row, status: str, message: str | None = None, result: str | None = None
    ) -> bool:
        with self.connect(True) as db:
            current = db.execute(
                f"SELECT status,retries,heartbeat FROM calculation_job WHERE {LEASE_MATCH}", job
            ).fetchone()
            if not current:
                return False
            if current["status"] == "cancelling":
                status, message = "cancelled", None
            elif current["heartbeat"] < time() - LEASE:
                status, message = "interrupted", "执行器心跳已过期"
            elif time() - job["started"] >= LIMIT:
                status, message = "timeout", "执行超过 15 分钟，请缩小批次"
            elif status == "engine_error":
                status = "queued" if current["retries"] == 0 else "failed"
            if (
                status == "succeeded"
                and db.execute(
                    "SELECT 1 FROM calculation_job WHERE batch=? "
                    "AND status IN ('succeeded','ended','expired')",
                    (job["batch"],),
                ).fetchone()
            ):
                status, message = "failed", "该任务已有成功结果，请打开原结果"
            if status == "queued":
                db.execute(
                    """UPDATE calculation_job SET retries=retries+1,status='queued',
                  started=NULL,executor=NULL,heartbeat=NULL,message=NULL WHERE id=?""",
                    (job["id"],),
                )
            else:
                db.execute(
                    """UPDATE calculation_job SET status=?,message=?,finished=?,result=?
                    WHERE id=?""",
                    (status, message, time(), result if status == "succeeded" else None, job["id"]),
                )
            return status == "succeeded"

    @contextmanager
    def publication(self, owner: int, batch: str, jid: str) -> Iterator[None]:
        # Only the final in-memory publication is serialized with concurrent writes.
        with self.connect(True) as db:
            if not db.execute(
                """SELECT 1 FROM calculation_job j
                JOIN clinical_account a ON a.id=j.owner AND a.enabled
                JOIN order_batch b ON b.id=j.batch AND b.status='active'
                WHERE j.owner=? AND j.batch=? AND j.id=? AND j.status='succeeded'""",
                (owner, batch, jid),
            ).fetchone():
                raise AppError("SIMULATION_EXPIRED", "测算依据已更新或账号已停用", 409)
            check_editor(db, owner, batch)
            yield

    def result(self, owner: int, batch: str, jid: str) -> Row:
        with self.connect() as db:
            record = db.execute(
                """SELECT * FROM calculation_job WHERE owner=? AND batch=? AND id=?
                AND status='succeeded'""",
                (owner, batch, jid),
            ).fetchone()
            if not record:
                raise AppError("SIMULATION_NOT_FOUND", "测算结果不存在", 404)
            if record["engine"] != ENGINE:
                raise AppError("ENGINE_CHANGED", "引擎版本已变，请重新测算", 409)
            return dict(record)
