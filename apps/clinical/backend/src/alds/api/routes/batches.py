"""The selected batch belongs to a browser tab, not to a process-wide session."""

from typing import Any, Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from alds.adapters.persistence import tasks
from alds.adapters.persistence.collaboration import Write, write_context
from alds.api.dependencies import require_maintenance
from alds.shared.errors import AppError

router = APIRouter()


class Draft(BaseModel):
    base: str = Field(min_length=1, max_length=64)
    revision: int = Field(ge=0)
    preserve: bool = False
    payload: dict[str, Any] | None


def personal() -> Write:
    write = write_context.get()
    if not write:
        raise AppError("PERSONAL_ONLY", "此处仅支持正式个人工作区", 403)
    return write


class Task(BaseModel):
    id: str
    number: str
    filename: str
    created: str
    sheet: str
    revision: int
    status: str
    origin: str
    suppliers: list[str]
    job_id: str | None
    message: str | None
    can_edit: bool
    actions: list[str]
    reminder: bool
    purge_at: int | None
    confirmed_at: str | None
    expires_at: int | None = None
    included_count: int | None = None
    deferred_count: int | None = None
    shipped: int | None
    amount: str | None
    files: list[str]


@router.get("/batches")
def batches(request: Request) -> list[Task]:
    w = personal()
    return [Task(**r) for r in tasks.tasks(request.app.state.calculations, w.owner, w.editor)]


@router.get("/batches/{batch}")
def task(request: Request, batch: str, result: str | None = None) -> Task:
    w = personal()
    rows = tasks.tasks(request.app.state.calculations, w.owner, w.editor, batch)
    if result:
        rows = [row for row in rows if row["job_id"] == result]
    if not rows:
        raise AppError("BATCH_NOT_FOUND", "任务不存在", 404)
    if len(rows) > 1:
        raise AppError("LEGACY_RESULTS", "该任务有多份历史结果，请从历史记录选择", 409)
    return Task(**rows[0])


@router.post("/batches/{batch}/editor/{action}")
def editor(
    request: Request, batch: str, action: Literal["claim", "renew", "release", "takeover"]
) -> bool:
    w = personal()
    return tasks.lease(request.app.state.calculations, w.owner, batch, w.editor, action)


@router.post("/batches/{batch}/{action}")
def change_task(
    request: Request, batch: str, action: Literal["abandon", "restore", "purge"]
) -> dict[str, bool]:
    w = personal()
    tasks.change(request.app.state.calculations, w.owner, batch, action)
    return {"ok": True}


@router.get("/batches/{batch}/revisions/{revision}")
def version(request: Request, batch: str, revision: int) -> dict[str, Any]:
    owner = personal().owner
    return dict(request.app.state.journal.read(owner, batch, revision))


def target(request: Request, kind: str) -> tuple[int, str]:
    write = personal()
    if kind == "master":
        require_maintenance(request)
        return write.owner, "master"
    if not write.batch:
        raise AppError("BATCH_REQUIRED", "请先选择订单批次", 409)
    return write.owner, write.batch


@router.get("/drafts/master/index")
def master_index(request: Request) -> list[dict[str, Any]]:
    return list(request.app.state.journal.draft_index(*target(request, "master")))


@router.get("/drafts/master/content")
def master_content(request: Request, revision: int, conflict: str = "") -> dict[str, Any]:
    return dict(
        request.app.state.journal.draft_payload(*target(request, "master"), revision, conflict)
    )


@router.get("/drafts/{kind}")
def drafts(request: Request, kind: Literal["orders", "master"]) -> list[dict[str, Any]]:
    owner, obj = target(request, kind)
    return list(request.app.state.journal.drafts(owner, obj))


@router.put("/drafts/{kind}")
def save_draft(request: Request, kind: Literal["orders", "master"], body: Draft) -> dict[str, Any]:
    owner, obj = target(request, kind)
    return dict(
        request.app.state.journal.draft(
            owner, obj, body.base, body.revision, body.payload, preserve=body.preserve
        )
    )
