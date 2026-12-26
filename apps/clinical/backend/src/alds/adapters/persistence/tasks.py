"""One owner-scoped task per upload. Keep all pre-migration results addressable by id."""

import json
import sqlite3
from datetime import datetime
from time import time

from alds.adapters.persistence.calculations import Calculations
from alds.adapters.persistence.collaboration import Row, check_editor
from alds.ops.governance import DAY, _remove, setting
from alds.shared.errors import AppError

RUNNING = {"queued", "running", "cancelling", "interrupted"}
TASKS = """
SELECT b.id,b.number,b.filename,b.sheet,b.origin,b.suppliers,b.created,b.revision,b.abandoned,
    count(*) OVER (PARTITION BY b.id) AS records, b.editor,b.edit_until,
    j.id AS job_id,j.status AS attempt,j.message,j.params,
    j.included_count,j.deferred_count,p.touched,r.created AS confirmed_at,r.expired,
    json_array_length(r.summary,'$.order_ids') AS shipped,
    json_extract(r.summary,'$.cost.current') AS amount,
    (SELECT json_group_array(kind) FROM report_file WHERE sid=j.id) AS files,
    (SELECT unixepoch(created) FROM order_revision
     WHERE batch=b.id AND revision=b.revision) AS edited
FROM order_batch b
LEFT JOIN calculation_job j ON j.batch=b.id AND
    (j.status IN ('succeeded','ended','expired','running','queued','interrupted','cancelling') OR
    (j.seq=(SELECT max(seq) FROM calculation_job WHERE batch=b.id)
    AND NOT EXISTS(SELECT 1 FROM calculation_job
                   WHERE batch=b.id AND status IN ('succeeded','ended','expired',
                       'running','queued','interrupted','cancelling'))))
LEFT JOIN shipment_plan p ON p.sid=j.id
LEFT JOIN shipment_report r ON r.sid=j.id
WHERE b.owner=:owner AND (:batch IS NULL OR b.id=:batch)
ORDER BY b.created DESC,j.seq DESC
"""


def _task(row: sqlite3.Row, editor: str) -> Row:
    task = dict(row)
    status = task.pop("attempt") or "review"
    if task["confirmed_at"]:
        status = "expired" if task["expired"] else "confirmed"
    elif task["abandoned"] is not None or status == "ended":
        status = "abandoned"
    elif status == "succeeded":
        status = "pending"
    params = json.loads(task.pop("params") or "{}")
    if status in RUNNING | {"pending", "confirmed", "expired", "abandoned"} and params:
        task["origin"] = params.get("default_origin_city", task["origin"])
        task["suppliers"] = json.dumps(params.get("suppliers", []))
    task["suppliers"] = json.loads(task["suppliers"])
    task["files"] = json.loads(task["files"])
    expires = task.pop("edit_until") or 0
    holder = task.pop("editor")
    occupied = bool(holder and expires > time() and holder != editor)
    if status == "abandoned":
        actions = ["restore", "purge"] if task["abandoned"] is not None else ["restore"]
    elif status == "expired":
        actions = ["summary"]
    elif status == "confirmed":
        actions = ["view", "download"]
    elif status in RUNNING:
        actions = ["progress"]
        if status == "interrupted":
            actions.append("resume")
        if status != "cancelling":
            actions.append("cancel")
    elif status == "pending":
        actions = ["adjust", "confirm", "abandon"]
    else:
        actions = ["review", "submit", "abandon"]
    if task["records"] > 1:
        actions = [a for a in actions if a not in {"abandon", "restore", "purge"}]
    touched = task["touched"] if task["touched"] is not None else task["edited"]
    abandoned = task["abandoned"]
    task["reminder"] = bool(
        status in ("review", "pending")
        and touched is not None
        and touched <= time() - setting("REMIND_DAYS", 30) * DAY
    )
    task["purge_at"] = (
        abandoned + setting("ENDED_DAYS", 15) * DAY if abandoned is not None else None
    )
    if task["confirmed_at"]:
        task["expires_at"] = (
            int(datetime.fromisoformat(task["confirmed_at"]).timestamp())
            + setting("REPORT_DAYS", 90) * DAY
        )
    task["can_edit"] = not occupied and status not in {"confirmed", "expired", "abandoned"}
    task["actions"] = (
        actions
        if not occupied or status in {"confirmed", "expired", "abandoned"}
        else [a for a in actions if a in {"progress", "view", "download", "summary"}] + ["takeover"]
    )
    task["status"] = status
    return task


def tasks(queue: Calculations, owner: int, editor: str, batch: str | None = None) -> list[Row]:
    with queue.connect() as db:
        return [_task(row, editor) for row in db.execute(TASKS, dict(owner=owner, batch=batch))]


def lease(queue: Calculations, owner: int, batch: str, editor: str, action: str) -> bool:
    if not editor or len(editor) > 128:
        raise AppError("EDITOR_REQUIRED", "缺少页面标识", 422)
    with queue.connect(True) as db:
        if action == "release":
            db.execute(
                """UPDATE order_batch SET edit_until=0
                WHERE id=? AND owner=? AND editor=?""",
                (batch, owner, editor),
            )
            return False
        return bool(
            db.execute(
                """UPDATE order_batch SET editor=:editor,edit_until=unixepoch()+60
            WHERE id=:batch AND owner=:owner AND status='active'
            AND (editor=:editor OR :takeover OR
                 (:claim AND (editor IS NULL OR edit_until<=unixepoch())))
            AND NOT EXISTS(SELECT 1 FROM calculation_job j JOIN shipment_report r ON r.sid=j.id
                           WHERE j.batch=:batch AND NOT EXISTS(SELECT 1 FROM calculation_job k
                              WHERE k.batch=j.batch AND k.status='succeeded'
                              AND NOT EXISTS(SELECT 1 FROM shipment_report x WHERE x.sid=k.id)))""",
                dict(
                    batch=batch,
                    owner=owner,
                    editor=editor,
                    takeover=action == "takeover",
                    claim=action == "claim",
                ),
            ).rowcount
        )


def purge(db: sqlite3.Connection, batch: str) -> None:
    if not db.execute(
        """SELECT 1 FROM order_batch WHERE id=? AND status='abandoned'
           AND abandoned IS NOT NULL AND NOT EXISTS(SELECT 1 FROM calculation_job
            WHERE batch=? AND status IN
                ('queued','running','interrupted','cancelling','succeeded'))""",
        (batch, batch),
    ).fetchone():
        raise AppError("TASK_LOCKED", "仅可清除已放弃且停止执行的任务", 409)
    if db.execute("SELECT 1 FROM related_batch WHERE root=? OR batch=?", (batch, batch)).fetchone():
        raise AppError("REFERENCED", "旧记录仍有关联，不能删除", 409)
    for (sid,) in db.execute("SELECT id FROM calculation_job WHERE batch=?", (batch,)).fetchall():
        _remove(db, sid)
    db.execute("DELETE FROM private_draft WHERE object=?", (batch,))
    db.execute("DELETE FROM order_revision WHERE batch=?", (batch,))
    db.execute("DELETE FROM order_batch WHERE id=?", (batch,))


def change(queue: Calculations, owner: int, batch: str, action: str) -> None:
    with queue.connect(True) as db:
        rows = db.execute(TASKS, dict(owner=owner, batch=batch)).fetchall()
        if not rows:
            raise AppError("BATCH_NOT_FOUND", "任务不存在", 404)
        if len(rows) != 1:
            raise AppError("LEGACY_RESULTS", "该旧任务有多份历史结果，请逐项查看", 409)
        row = rows[0]
        if row["confirmed_at"] or row["attempt"] in RUNNING:
            raise AppError("TASK_LOCKED", "已确认或执行中的任务不能放弃", 409)
        sid = row["job_id"]
        if action == "abandon":
            check_editor(db, owner, batch)
            if db.execute(
                "SELECT 1 FROM ticket_change WHERE sid=? AND draft IS NOT NULL", (sid,)
            ).fetchone():
                raise AppError("UNSAVED_ORDER", "请先保存或撤销本票调整", 409)
            db.execute(
                """UPDATE order_batch SET status='abandoned',abandoned=unixepoch(),
                    editor=NULL,edit_until=NULL WHERE id=?""",
                (batch,),
            )
            if row["attempt"] == "succeeded":
                db.execute("UPDATE shipment_plan SET ended=unixepoch() WHERE sid=?", (sid,))
                db.execute("UPDATE calculation_job SET status='ended' WHERE id=?", (sid,))
        elif row["abandoned"] is None and row["attempt"] != "ended":
            raise AppError("TASK_STATE", "仅可恢复或永久删除已放弃的任务", 409)
        elif action == "restore":
            db.execute("UPDATE order_batch SET status='active',abandoned=NULL WHERE id=?", (batch,))
            if row["attempt"] == "ended":
                db.execute(
                    "UPDATE shipment_plan SET ended=NULL,touched=unixepoch() WHERE sid=?", (sid,)
                )
                db.execute("UPDATE calculation_job SET status='succeeded' WHERE id=?", (sid,))
        elif action == "purge":
            purge(db, batch)
