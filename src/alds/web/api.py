"""REST API：数据集、批次、逐票修改、放行与导出。"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from alds.adapters.persistence.models import (
    Account,
    AuditEvent,
    Batch,
    DatasetVersion,
    OrderVersion,
    Revision,
)
from alds.adapters.persistence.repositories import append_audit
from alds.adapters.spreadsheets.catalog import catalog_payload
from alds.adapters.spreadsheets.parsers import DatasetValidationError
from alds.adapters.spreadsheets.schemas import ORDER_FIELDS, HeaderError
from alds.adapters.spreadsheets.templates import template_filename, template_workbook
from alds.application.accounts import (
    change_password,
    create_account,
    disable_account,
    enable_account,
)
from alds.application.batches import (
    batch_release_problems,
    commit_changes,
    create_batch,
    get_batch_result,
    order_detail,
    order_options,
    preview_change,
    preview_changes,
    release_batch,
    save_change,
)
from alds.application.datasets import (
    delete_dataset,
    delete_datasets_by_kind,
    import_dataset,
    list_suppliers,
    preview_dataset,
    update_dataset_rows,
)
from alds.application.exports import export_revision
from alds.application.samples import load_samples, sample_diagnostics
from alds.config import MAX_UPLOAD_BYTES
from alds.domain.rules import SNAPSHOT_SCHEMA_VERSION, BatchParams
from alds.domain.serialization import (
    comparison_payload,
    cost_summary_payload,
    result_from_dict,
    result_to_dict,
)
from alds.web.deps import get_auth, get_db, require_admin, require_csrf
from alds.web.errors import ApiError
from alds.web.schemas import (
    AccountCreateRequest,
    AccountPatchRequest,
    BatchCreateRequest,
    BulkChangeRequest,
    BulkPreviewRequest,
    DatasetRowsRequest,
    ExportRequest,
    PreviewRequest,
    ReleaseRequest,
    SaveRequest,
)

router = APIRouter(prefix="/api/v1")
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _version_payload(outcome) -> dict:
    version = outcome.version
    return {
        "id": version.id,
        "kind": version.kind,
        "sha256": version.content_sha256,
        "rows": len(version.parsed_rows),
        "warnings": list(outcome.warnings),
    }


def _order_versions(db: Session, batch_id: int) -> dict[str, int]:
    rows = db.scalars(select(OrderVersion).where(OrderVersion.batch_id == batch_id)).all()
    return {row.order_id: row.version for row in rows}


def _batch_payload(
    db: Session, batch_id: int, revision: Revision, result: dict
) -> dict:
    batch = db.get(Batch, batch_id)
    snapshot = (batch.input_snapshot or {}) if batch is not None else {}
    return {
        "batch_id": batch_id,
        "revision_no": revision.revision_no,
        "revision_kind": revision.kind,
        "result": result,
        "order_versions": _order_versions(db, batch_id),
        "params": (batch.params if batch is not None else {}) or {},
        "dataset_version_ids": (batch.dataset_version_ids if batch is not None else {}) or {},
        "source_files": snapshot.get("source_files", []),
    }


@router.get("/dataset-kinds")
def dataset_kinds(auth=Depends(get_auth)) -> dict:
    return {"kinds": catalog_payload()}


@router.post("/datasets")
async def upload_dataset(
    kind: str = Form(...),
    file: UploadFile = File(...),
    auth=Depends(require_csrf),
    db: Session = Depends(get_db),
) -> dict:
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise ApiError("FILE_TOO_LARGE", "单个文件超过 20 MB 上限", status=413)
    filename = file.filename or "upload.csv"
    try:
        outcome = import_dataset(
            db,
            kind=kind,
            filename=filename,
            content=content,
            uploaded_by=auth.account.id,
        )
    except HeaderError as exc:
        raise ApiError(
            "DATASET_HEADER_INVALID",
            str(exc),
            status=422,
            detail={"missing": list(exc.missing), "extra": list(exc.extra)},
        ) from None
    except DatasetValidationError as exc:
        raise ApiError(
            "DATASET_INVALID",
            str(exc),
            status=422,
            detail={"errors": [str(item) for item in exc.errors]},
        ) from None
    return _version_payload(outcome)


@router.get("/datasets")
def list_datasets(
    kind: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    auth=Depends(get_auth),
    db: Session = Depends(get_db),
) -> dict:
    stmt = select(DatasetVersion).order_by(DatasetVersion.id.desc()).limit(limit)
    if kind:
        stmt = stmt.where(DatasetVersion.kind == kind)
    versions = db.scalars(stmt).all()
    return {
        "versions": [
            {
                "id": version.id,
                "kind": version.kind,
                "sha256": version.content_sha256,
                "rows": len(version.parsed_rows),
                "uploaded_at": version.uploaded_at.isoformat(),
            }
            for version in versions
        ]
    }


@router.get("/templates/{kind}")
def template_route(
    kind: str,
    shape: str | None = Query(default=None),
    auth=Depends(get_auth),
) -> Response:
    try:
        blob = template_workbook(kind, shape)
        filename = template_filename(kind)
    except ValueError as exc:
        raise ApiError("DATASET_KIND_UNKNOWN", str(exc), status=404) from None
    return Response(
        content=blob,
        media_type=XLSX,
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"
        },
    )


@router.get("/datasets/{dataset_id}/preview")
def dataset_preview_route(
    dataset_id: int,
    limit: int = Query(default=2000, ge=1, le=2000),
    alpha: str = Query(default="0.80"),
    auth=Depends(get_auth),
    db: Session = Depends(get_db),
) -> dict:
    return preview_dataset(db, dataset_id, limit=limit, alpha=alpha)


@router.put("/datasets/{dataset_id}/rows")
def dataset_rows_route(
    dataset_id: int,
    body: DatasetRowsRequest,
    auth=Depends(require_csrf),
    db: Session = Depends(get_db),
) -> dict:
    version = update_dataset_rows(
        db,
        dataset_id,
        expected_sha256=body.expected_sha256,
        patches=[patch.model_dump() for patch in body.patches],
    )
    return {
        "version": {
            "id": version.id,
            "kind": version.kind,
            "sha256": version.content_sha256,
            "rows": len(version.parsed_rows),
        }
    }


@router.delete("/datasets/{dataset_id}")
def dataset_delete_route(
    dataset_id: int,
    auth=Depends(require_csrf),
    db: Session = Depends(get_db),
) -> dict:
    return delete_dataset(db, dataset_id)


@router.delete("/datasets")
def dataset_delete_kind_route(
    kind: str = Query(...),
    auth=Depends(require_csrf),
    db: Session = Depends(get_db),
) -> dict:
    return delete_datasets_by_kind(db, kind)


@router.get("/dataset-suppliers")
def dataset_suppliers_route(
    ids: str = Query(...),
    auth=Depends(get_auth),
    db: Session = Depends(get_db),
) -> dict:
    try:
        version_ids = [int(item) for item in ids.split(",") if item.strip()]
    except ValueError:
        raise ApiError("IDS_INVALID", "ids 必须是逗号分隔的版本号", status=422) from None
    if not version_ids:
        raise ApiError("IDS_INVALID", "ids 不能为空", status=422)
    return {"suppliers": list_suppliers(db, version_ids)}


@router.get("/samples/diagnostics")
def sample_diagnostics_route(auth=Depends(get_auth)) -> dict:
    return sample_diagnostics()


@router.post("/samples/load")
def samples_load_route(
    scenario: Literal["standard", "full", "references"] = "standard",
    auth=Depends(require_csrf),
    db: Session = Depends(get_db),
) -> dict:
    kinds = {"region", "zones", "allowed_boxes", "volume_map"} if scenario == "references" else None
    return {"versions": load_samples(db, actor=auth.account.id, scenario=scenario, kinds=kinds)}


@router.post("/batches")
def create_batch_route(
    body: BatchCreateRequest,
    auth=Depends(require_csrf),
    db: Session = Depends(get_db),
) -> dict:
    try:
        params = BatchParams(
            alpha=Decimal(body.alpha),
            origin_city=body.origin_city,
            supplier_ids=tuple(body.supplier_ids),
        )
    except (InvalidOperation, ValueError) as exc:
        raise ApiError("PARAMS_INVALID", str(exc), status=422) from None
    created = create_batch(
        db,
        actor=auth.account.id,
        dataset_version_ids=body.dataset_version_ids,
        params=params,
    )
    return _batch_payload(
        db, created.batch.id, created.revision, result_to_dict(created.result)
    )


@router.get("/batches")
def list_batches_route(
    limit: int = Query(default=50, ge=1, le=200),
    auth=Depends(get_auth),
    db: Session = Depends(get_db),
) -> dict:
    stmt = (
        select(Batch, Account.username)
        .join(Account, Batch.created_by == Account.id)
        .order_by(Batch.id.desc())
        .limit(limit)
    )
    rows = db.execute(stmt).all()
    return {
        "batches": [
            {
                "id": batch.id,
                "created_by": batch.created_by,
                "created_by_name": username,
                "created_at": batch.created_at.isoformat(),
                "status": batch.status,
                "engine_version": batch.engine_version,
                "rule_version": batch.rule_version,
            }
            for batch, username in rows
        ]
    }


@router.get("/batches/{batch_id}/revisions")
def list_revisions_route(
    batch_id: int,
    auth=Depends(get_auth),
    db: Session = Depends(get_db),
) -> dict:
    revisions = db.scalars(
        select(Revision)
        .where(Revision.batch_id == batch_id)
        .order_by(Revision.revision_no)
    ).all()
    if not revisions:
        raise ApiError("BATCH_NOT_FOUND", "批次不存在或没有修订", status=404)
    return {
        "revisions": [
            {
                "revision_no": revision.revision_no,
                "kind": revision.kind,
                "parent_revision_no": revision.parent_revision_no,
                "reason": revision.reason,
                "created_by": revision.created_by,
                "created_at": revision.created_at.isoformat(),
                "sha256": revision.result_sha256,
            }
            for revision in revisions
        ]
    }


@router.get("/batches/{batch_id}")
def get_batch_route(
    batch_id: int,
    revision: int | None = Query(default=None),
    auth=Depends(get_auth),
    db: Session = Depends(get_db),
) -> dict:
    revision_row, snapshot = get_batch_result(db, batch_id, revision)
    return _batch_payload(db, batch_id, revision_row, snapshot)


def _bulk_payload(db: Session, batch_id: int, outcome) -> dict:
    return {
        "batch_id": batch_id,
        "revision_no": outcome.revision_no,
        "idempotent": outcome.idempotent,
        "results": outcome.results,
        "comparisons": [comparison_payload(item) for item in outcome.changed],
        "cost_summary": cost_summary_payload(outcome.cost_summary),
        "order_versions": _order_versions(db, batch_id),
    }


@router.post("/batches/{batch_id}/changes/preview")
def bulk_preview_route(
    batch_id: int,
    body: BulkPreviewRequest,
    auth=Depends(require_csrf),
    db: Session = Depends(get_db),
) -> dict:
    outcome = preview_changes(
        db,
        batch_id=batch_id,
        items=[item.model_dump() for item in body.items],
    )
    return _bulk_payload(db, batch_id, outcome)


@router.post("/batches/{batch_id}/changes")
def bulk_commit_route(
    batch_id: int,
    body: BulkChangeRequest,
    auth=Depends(require_csrf),
    db: Session = Depends(get_db),
) -> dict:
    outcome = commit_changes(
        db,
        actor=auth.account.id,
        batch_id=batch_id,
        items=[item.model_dump() for item in body.items],
        mutation_id=body.mutation_id,
        reason=body.reason,
    )
    return _bulk_payload(db, batch_id, outcome)


@router.get("/batches/{batch_id}/orders/{order_id}/detail")
def order_detail_route(
    batch_id: int,
    order_id: str,
    auth=Depends(get_auth),
    db: Session = Depends(get_db),
) -> dict:
    return {
        "columns": [{"key": field.key, "cn": field.cn} for field in ORDER_FIELDS],
        "rows": order_detail(db, batch_id=batch_id, order_id=order_id),
    }


@router.get("/batches/{batch_id}/validation")
def batch_validation_route(
    batch_id: int,
    revision: int | None = Query(default=None),
    auth=Depends(get_auth),
    db: Session = Depends(get_db),
) -> dict:
    row, snapshot = get_batch_result(db, batch_id, revision)
    return {
        "revision_no": row.revision_no,
        "snapshot_current": row.schema_version >= SNAPSHOT_SCHEMA_VERSION,
        "problems": batch_release_problems(result_from_dict(snapshot)),
    }


@router.get("/batches/{batch_id}/orders/{order_id}/options")
def order_options_route(
    batch_id: int,
    order_id: str,
    auth=Depends(get_auth),
    db: Session = Depends(get_db),
) -> dict:
    return order_options(db, batch_id=batch_id, order_id=order_id)


@router.post("/batches/{batch_id}/orders/{order_id}/preview")
def preview_route(
    batch_id: int,
    order_id: str,
    body: PreviewRequest,
    auth=Depends(require_csrf),
    db: Session = Depends(get_db),
) -> dict:
    result = preview_change(
        db, batch_id=batch_id, order_id=order_id, changes=body.changes
    )
    return {"batch_id": batch_id, "result": result_to_dict(result)}


@router.patch("/batches/{batch_id}/orders/{order_id}")
def save_route(
    batch_id: int,
    order_id: str,
    body: SaveRequest,
    auth=Depends(require_csrf),
    db: Session = Depends(get_db),
) -> dict:
    outcome = save_change(
        db,
        actor=auth.account.id,
        batch_id=batch_id,
        order_id=order_id,
        changes=body.changes,
        expected_order_version=body.expected_order_version,
        mutation_id=body.mutation_id,
        reason=body.reason,
    )
    return {
        **_batch_payload(db, batch_id, outcome.revision, result_to_dict(outcome.result)),
        "idempotent": outcome.idempotent,
    }


@router.post("/batches/{batch_id}/release")
def release_route(
    batch_id: int,
    body: ReleaseRequest,
    auth=Depends(require_csrf),
    db: Session = Depends(get_db),
) -> dict:
    revision = release_batch(
        db,
        actor=auth.account.id,
        batch_id=batch_id,
        reason=body.reason,
        revision_no=body.revision_no,
        expected_revision_no=body.expected_revision_no,
    )
    return {
        "batch_id": batch_id,
        "revision_no": revision.revision_no,
        "revision_kind": revision.kind,
    }


@router.post("/batches/{batch_id}/exports")
def export_route(
    batch_id: int,
    body: ExportRequest,
    auth=Depends(require_csrf),
    db: Session = Depends(get_db),
) -> Response:
    outcome = export_revision(
        db,
        actor=auth.account.id,
        batch_id=batch_id,
        revision_no=body.revision_no,
        kind=body.kind,
    )
    return Response(
        content=outcome.artifact.blob,
        media_type=XLSX,
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(outcome.filename)}"
        },
    )


@router.get("/audit")
def audit_route(
    limit: int = Query(default=100, ge=1, le=500),
    action: str | None = Query(default=None),
    actor: int | None = Query(default=None),
    object_type: str | None = Query(default=None),
    object_id: str | None = Query(default=None),
    from_: datetime | None = Query(default=None, alias="from"),
    to: datetime | None = Query(default=None),
    auth=Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    stmt = select(AuditEvent).order_by(AuditEvent.id.desc()).limit(limit)
    if action:
        stmt = stmt.where(AuditEvent.action == action)
    if actor is not None:
        stmt = stmt.where(AuditEvent.actor == actor)
    if object_type:
        stmt = stmt.where(AuditEvent.object_type == object_type)
    if object_id:
        stmt = stmt.where(AuditEvent.object_id == object_id)
    if from_ is not None:
        stmt = stmt.where(
            AuditEvent.at >= (from_.replace(tzinfo=None) if from_.tzinfo else from_)
        )
    if to is not None:
        stmt = stmt.where(AuditEvent.at <= (to.replace(tzinfo=None) if to.tzinfo else to))
    events = db.scalars(stmt).all()
    return {
        "events": [
            {
                "id": event.id,
                "at": event.at.isoformat(),
                "actor": event.actor,
                "action": event.action,
                "object_type": event.object_type,
                "object_id": event.object_id,
                "before": event.before,
                "after": event.after,
                "reason": event.reason,
                "request_id": event.request_id,
            }
            for event in events
        ]
    }


def _account_view(account: Account) -> dict:
    return {
        "id": account.id,
        "username": account.username,
        "role": account.role,
        "status": account.status,
    }


@router.get("/accounts")
def list_accounts(
    auth=Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    accounts = db.scalars(select(Account).order_by(Account.id)).all()
    return {"accounts": [_account_view(account) for account in accounts]}


@router.post("/accounts")
def create_account_route(
    body: AccountCreateRequest,
    auth=Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    try:
        account = create_account(
            db, username=body.username, password=body.password, role=body.role
        )
    except ValueError as exc:
        if "已存在" in str(exc):
            raise ApiError("USERNAME_TAKEN", str(exc), status=409) from None
        raise ApiError("ACCOUNT_INVALID", str(exc), status=422) from None
    append_audit(
        db,
        actor=auth.account.id,
        action="account.create",
        object_type="account",
        object_id=str(account.id),
        after={"username": account.username, "role": account.role},
    )
    return {"account": _account_view(account)}


@router.patch("/accounts/{account_id}")
def update_account_route(
    account_id: int,
    body: AccountPatchRequest,
    auth=Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    account = db.get(Account, account_id)
    if account is None:
        raise ApiError("ACCOUNT_NOT_FOUND", "账号不存在", status=404)

    if body.status == "disabled":
        if account_id == auth.account.id:
            raise ApiError("SELF_DISABLE", "不能停用自己的账号", status=409)
        if account.role == "admin":
            active_admins = db.scalar(
                select(func.count())
                .select_from(Account)
                .where(Account.role == "admin", Account.status == "active")
            )
            if (active_admins or 0) <= 1:
                raise ApiError("LAST_ADMIN", "至少保留一名可用管理员", status=409)
        disable_account(db, account_id)
        append_audit(
            db,
            actor=auth.account.id,
            action="account.disable",
            object_type="account",
            object_id=str(account_id),
            after={"username": account.username},
        )
    elif body.status == "active":
        enable_account(db, account_id)
        append_audit(
            db,
            actor=auth.account.id,
            action="account.enable",
            object_type="account",
            object_id=str(account_id),
            after={"username": account.username},
        )

    if body.password:
        change_password(db, account_id, body.password)
        append_audit(
            db,
            actor=auth.account.id,
            action="account.reset_password",
            object_type="account",
            object_id=str(account_id),
            after={"username": account.username},
        )

    return {"account": _account_view(account)}


__all__ = ["router"]
