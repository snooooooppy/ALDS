"""导出用例：从修订快照渲染两类 Excel，产物入库可重复取回。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from sqlalchemy.orm import Session

from alds.adapters.persistence.models import Batch, DatasetVersion, ExportArtifact
from alds.adapters.persistence.repositories import (
    append_audit,
    get_export,
    save_export,
)
from alds.adapters.spreadsheets.workbooks import appointment_workbook, result_workbook
from alds.application.batches import get_batch_result
from alds.domain.errors import DomainError

ExportKind = Literal["result", "appointment"]


@dataclass(frozen=True)
class ExportOutcome:
    artifact: ExportArtifact
    filename: str


def _filename(batch_id: int, revision_no: int, kind: str) -> str:
    label = "模拟结果" if kind == "result" else "预约单"
    return f"{label}-{batch_id}-R{revision_no}.xlsx"


def _order_rows(db: Session, batch: Batch) -> list[dict]:
    ids = batch.dataset_version_ids.get("orders", [])
    id_list = [ids] if isinstance(ids, int) else list(ids)
    rows: list[dict] = []
    for version_id in id_list:
        version = db.get(DatasetVersion, version_id)
        if version is not None:
            rows.extend(version.parsed_rows)
    return rows


def export_revision(
    db: Session,
    *,
    actor: int,
    batch_id: int,
    revision_no: int | None,
    kind: ExportKind,
) -> ExportOutcome:
    if kind not in {"result", "appointment"}:
        raise DomainError("UNKNOWN_EXPORT_KIND", "未知导出类型", status=422)

    revision, _snapshot = get_batch_result(db, batch_id, revision_no)
    if kind == "appointment" and revision.kind != "released":
        raise DomainError(
            "APPOINTMENT_REQUIRES_RELEASE",
            "预约单只能从已放行修订导出",
            detail={"revision_no": revision.revision_no, "kind": revision.kind},
            status=409,
        )

    filename = _filename(batch_id, revision.revision_no, kind)
    existing = get_export(db, batch_id, revision.revision_no, kind)
    if existing is not None:
        return ExportOutcome(artifact=existing, filename=filename)

    snapshot = revision.result_snapshot
    if kind == "result":
        blob = result_workbook(snapshot)
    else:
        batch = db.get(Batch, batch_id)
        if batch is None:
            raise DomainError("BATCH_NOT_FOUND", "批次不存在", status=404)
        blob = appointment_workbook(snapshot, _order_rows(db, batch))

    artifact = save_export(
        db,
        batch_id=batch_id,
        revision_no=revision.revision_no,
        kind=kind,
        blob=blob,
        created_by=actor,
    )
    append_audit(
        db,
        actor=actor,
        action="export.create",
        object_type="export",
        object_id=f"{batch_id}:{revision.revision_no}:{kind}",
        after={"sha256": artifact.sha256, "size": len(blob)},
    )
    return ExportOutcome(artifact=artifact, filename=filename)


__all__ = ["ExportKind", "ExportOutcome", "export_revision"]
