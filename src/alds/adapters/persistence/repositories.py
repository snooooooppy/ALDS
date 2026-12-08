"""仓储读写：批次、修订、逐票版本、导出产物与审计。"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from alds.adapters.persistence.models import (
    AuditEvent,
    Batch,
    ExportArtifact,
    OrderVersion,
    Revision,
    utcnow,
)


def canonical_sha256(payload: Any) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def get_batch(db: Session, batch_id: int) -> Batch | None:
    return db.get(Batch, batch_id)


def latest_revision_no(db: Session, batch_id: int) -> int | None:
    stmt = (
        select(Revision.revision_no)
        .where(Revision.batch_id == batch_id)
        .order_by(Revision.revision_no.desc())
        .limit(1)
    )
    return db.scalar(stmt)


def get_revision(db: Session, batch_id: int, revision_no: int) -> Revision | None:
    return db.get(Revision, (batch_id, revision_no))


def add_revision(
    db: Session,
    *,
    batch_id: int,
    revision_no: int,
    kind: str,
    parent_revision_no: int | None,
    result_snapshot: dict,
    schema_version: int,
    created_by: int,
    reason: str | None = None,
    mutation_id: str | None = None,
) -> Revision:
    revision = Revision(
        batch_id=batch_id,
        revision_no=revision_no,
        kind=kind,
        parent_revision_no=parent_revision_no,
        result_snapshot=result_snapshot,
        result_sha256=canonical_sha256(result_snapshot),
        schema_version=schema_version,
        reason=reason,
        created_by=created_by,
        mutation_id=mutation_id,
    )
    db.add(revision)
    db.flush()
    return revision


def get_order_version(db: Session, batch_id: int, order_id: str) -> OrderVersion | None:
    return db.get(OrderVersion, (batch_id, order_id))


def set_order_version(
    db: Session, *, batch_id: int, order_id: str, version: int, revision_no: int
) -> None:
    row = db.get(OrderVersion, (batch_id, order_id))
    if row is None:
        db.add(
            OrderVersion(
                batch_id=batch_id,
                order_id=order_id,
                version=version,
                revision_no=revision_no,
            )
        )
    else:
        row.version = version
        row.revision_no = revision_no
    db.flush()


def get_export(db: Session, batch_id: int, revision_no: int, kind: str) -> ExportArtifact | None:
    return db.get(ExportArtifact, (batch_id, revision_no, kind))


def save_export(
    db: Session,
    *,
    batch_id: int,
    revision_no: int,
    kind: str,
    blob: bytes,
    created_by: int,
) -> ExportArtifact:
    artifact = ExportArtifact(
        batch_id=batch_id,
        revision_no=revision_no,
        kind=kind,
        blob=blob,
        sha256=hashlib.sha256(blob).hexdigest(),
        created_by=created_by,
    )
    db.add(artifact)
    db.flush()
    return artifact


def append_audit(
    db: Session,
    *,
    actor: int,
    action: str,
    object_type: str,
    object_id: str,
    before: dict | None = None,
    after: dict | None = None,
    reason: str | None = None,
    request_id: str | None = None,
) -> AuditEvent:
    event = AuditEvent(
        at=utcnow(),
        actor=actor,
        action=action,
        object_type=object_type,
        object_id=object_id,
        before=before,
        after=after,
        reason=reason,
        request_id=request_id,
    )
    db.add(event)
    db.flush()
    return event


__all__ = [
    "add_revision",
    "append_audit",
    "canonical_sha256",
    "get_batch",
    "get_export",
    "get_order_version",
    "get_revision",
    "latest_revision_no",
    "save_export",
    "set_order_version",
]
