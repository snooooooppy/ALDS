"""Clinical lifecycle rules. Cleanup runs only after a verified daily backup."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
from pathlib import Path
from time import time

from sqlalchemy import text

from alds.adapters.persistence.calculations import Calculations
from alds.adapters.persistence.collaboration import Row
from alds.ops.backup import backup_database
from alds.shared.errors import AppError

DAY = 86400
DDL = [
    "DROP TRIGGER create_plan",
    """CREATE TRIGGER create_plan AFTER UPDATE OF status ON calculation_job
       WHEN NEW.status='succeeded' AND OLD.status='running' BEGIN
       INSERT INTO shipment_plan(sid,number) VALUES(NEW.id,
       printf('SIM-%s-%03d',strftime('%Y%m%d',NEW.started,'unixepoch','+8 hours'),NEW.seq)); END""",
    """CREATE TABLE disabled_master(kind TEXT NOT NULL, identity TEXT NOT NULL,
        payload TEXT NOT NULL, PRIMARY KEY(kind,identity))""",
    "ALTER TABLE shipment_plan ADD COLUMN touched INTEGER",
    "ALTER TABLE shipment_plan ADD COLUMN ended INTEGER",
    "ALTER TABLE shipment_report ADD COLUMN expired INTEGER",
    """CREATE TRIGGER plan_created AFTER INSERT ON shipment_plan
       BEGIN UPDATE shipment_plan SET touched=unixepoch() WHERE sid=NEW.sid; END""",
    """CREATE TRIGGER plan_edited AFTER INSERT ON ticket_change
       BEGIN UPDATE shipment_plan SET touched=unixepoch() WHERE sid=NEW.sid; END""",
    """CREATE TRIGGER plan_selected AFTER UPDATE OF selection ON shipment_plan
       BEGIN UPDATE shipment_plan SET touched=unixepoch() WHERE sid=NEW.sid; END""",
    "UPDATE shipment_plan SET touched=unixepoch()",
    """CREATE TABLE maintenance_run(day TEXT PRIMARY KEY, completed INTEGER NOT NULL,
       replicated INTEGER NOT NULL, counts TEXT NOT NULL)""",
]


def setting(name: str, default: int) -> int:
    value = int(os.getenv("ALDS_" + name, str(default)))
    if value < 1:
        raise ValueError(f"ALDS_{name} 必须为正整数")
    return value


def disk(path: Path) -> Row:
    free = shutil.disk_usage(path.parent).free // (1024**2)
    stop = setting("STOP_MIB", 1024)
    warn = max(stop, setting("WARN_MIB", 4096))
    return dict(free_mib=free, critical=free <= stop, warning=free <= warn)


def require_space(path: Path) -> None:
    if disk(path)["critical"]:
        raise AppError("STORAGE_LOW", "磁盘空间不足，已暂停新增数据、测算与归档，请联系管理员", 507)


def _remove(db: sqlite3.Connection, sid: str) -> None:
    if db.execute("SELECT 1 FROM shipment_report WHERE sid=?", (sid,)).fetchone():
        raise AppError("REFERENCED", "已确认记录不可清除", 409)
    db.execute("DELETE FROM ticket_change WHERE sid=?", (sid,))
    db.execute("DELETE FROM shipment_plan WHERE sid=?", (sid,))
    db.execute("DELETE FROM calculation_request WHERE job=?", (sid,))
    db.execute("DELETE FROM calculation_job WHERE id=?", (sid,))


class Governance(Calculations):
    def initialize(self) -> None:
        with self.journal.transaction() as db:
            version = db.scalar(text("SELECT value FROM schema_meta WHERE key='governance'"))
            if version == "1":
                db.execute(text("SELECT 1 FROM maintenance_run,disabled_master LIMIT 0"))
                return
            if version is not None:
                raise RuntimeError("临床治理表版本不兼容")
            backup_database(self.path, self.journal.database.backup_dir / "before-governance")
            for sql in DDL:
                db.execute(text(sql))
            db.execute(text("INSERT INTO schema_meta VALUES('governance','1')"))

    def status(self, owner: int, admin: bool) -> Row:
        with self.connect() as db:
            last = db.execute(
                "SELECT completed,replicated FROM maintenance_run ORDER BY day DESC LIMIT 1"
            ).fetchone()
            pending = db.execute(
                """SELECT count(*) OVER (),p.sid,p.number FROM shipment_plan p
                JOIN calculation_job j ON j.id=p.sid
                WHERE j.owner=? AND j.status='succeeded' AND p.touched<=?
                AND NOT EXISTS(SELECT 1 FROM shipment_report r WHERE r.sid=p.sid)
                ORDER BY p.touched,p.sid LIMIT 5""",
                (owner, time() - setting("REMIND_DAYS", 30) * DAY),
            ).fetchall()
            return dict(
                **disk(self.path),
                reminders=pending[0][0] if pending else 0,
                oldest=[dict(id=row[1], number=row[2]) for row in pending],
                admin=admin,
                last_backup=last[0] if admin and last else None,
                replicated=bool(last and last[1]) if admin else None,
            )

    def change_plan(
        self, owner: int, sid: str, action: str, *, discard_stale_drafts: bool = False
    ) -> None:
        # Legacy links use the same task transition, never remove only the lock.
        from alds.adapters.persistence.tasks import change

        job = self.get(owner, sid)
        if job["status"] not in ("succeeded", "ended"):
            raise AppError("PLAN_STATE", "请通过任务记录进行操作", 409)
        with self.connect() as db:
            if db.execute("SELECT 1 FROM shipment_report WHERE sid=?", (sid,)).fetchone():
                raise AppError("REFERENCED", "已确认任务不可清除", 409)
        change(
            self,
            owner,
            job["batch"],
            {"end": "abandon", "reopen": "restore", "purge": "purge"}[action],
        )

    def cleanup(self, day: str, replicated: bool, at: int) -> Row:
        with self.connect(True) as db:
            if db.execute("SELECT 1 FROM maintenance_run WHERE day=?", (day,)).fetchone():
                return {}
            expired = db.execute(
                """SELECT sid FROM shipment_report WHERE expired IS NULL
                AND unixepoch(created)<=?""",
                (at - setting("REPORT_DAYS", 90) * DAY,),
            ).fetchall()
            for (sid,) in expired:
                # Keep input revisions, report identity and original-ticket reservations.
                db.execute("DELETE FROM report_file WHERE sid=?", (sid,))
                db.execute("DELETE FROM ticket_change WHERE sid=?", (sid,))
                db.execute("UPDATE shipment_plan SET selection=NULL WHERE sid=?", (sid,))
                db.execute(
                    "UPDATE calculation_job SET status='expired',result=NULL WHERE id=?", (sid,)
                )
                db.execute("UPDATE shipment_report SET expired=? WHERE sid=?", (at, sid))
            from alds.adapters.persistence.tasks import purge

            abandoned = db.execute(
                """SELECT id FROM order_batch b WHERE status='abandoned'
               AND abandoned<=? AND NOT EXISTS(SELECT 1 FROM related_batch
                 WHERE batch=b.id OR root=b.id)""",
                (at - setting("ENDED_DAYS", 15) * DAY,),
            ).fetchall()
            for (batch,) in abandoned:
                purge(db, batch)
            removable = db.execute(
                """SELECT j.id FROM calculation_job j
                WHERE j.status IN ('failed','cancelled','timeout') AND j.finished<=?
                AND NOT EXISTS(SELECT 1 FROM shipment_report r WHERE r.sid=j.id)""",
                (at - setting("FAILED_DAYS", 7) * DAY,),
            ).fetchall()
            for (sid,) in removable:
                _remove(db, sid)
            counts = dict(expired=len(expired), removed=len(removable) + len(abandoned))
            db.execute(
                "INSERT INTO maintenance_run VALUES(?,?,?,?)",
                (day, at, replicated, json.dumps(counts)),
            )
            return counts
