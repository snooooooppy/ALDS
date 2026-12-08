"""数据集导入与不可变版本发布。"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from alds.adapters.persistence.models import DatasetVersion
from alds.adapters.spreadsheets.parsers import parse_dataset
from alds.config import DATASETS_DIR

KINDS = (
    "quotes",
    "geo",
    "pv",
    "cap",
    "orders",
    "region",
    "zones",
    "allowed_boxes",
    "volume_map",
)


@dataclass(frozen=True)
class ImportOutcome:
    version: DatasetVersion
    warnings: tuple[str, ...] = ()


def _raw_path(base: Path, kind: str, sha256: str, suffix: str) -> Path:
    return base / f"{kind}-{sha256}{suffix}"


def import_dataset(
    db: Session,
    *,
    kind: str,
    filename: str,
    content: bytes,
    uploaded_by: int,
    raw_dir: Path | None = None,
) -> ImportOutcome:
    if kind not in KINDS:
        raise ValueError(f"未知数据集类型：{kind}")

    parsed = parse_dataset(kind, filename, content)
    sha256 = hashlib.sha256(content).hexdigest()

    existing = db.scalar(
        select(DatasetVersion).where(
            DatasetVersion.kind == kind, DatasetVersion.content_sha256 == sha256
        )
    )
    if existing is not None:
        return ImportOutcome(version=existing, warnings=tuple(parsed.warnings))

    suffix = Path(filename).suffix.lower()
    target = _raw_path(raw_dir or DATASETS_DIR, kind, sha256, suffix)
    target.parent.mkdir(parents=True, exist_ok=True)
    created = not target.exists()
    temp = target.with_suffix(target.suffix + ".tmp")
    temp.write_bytes(content)
    temp.replace(target)

    version = DatasetVersion(
        kind=kind,
        content_sha256=sha256,
        raw_path=str(target),
        parsed_rows=parsed.rows,
        uploaded_by=uploaded_by,
        status="published",
    )
    try:
        db.add(version)
        db.flush()
    except Exception:
        if created:
            target.unlink(missing_ok=True)
        raise
    return ImportOutcome(version=version, warnings=tuple(parsed.warnings))


__all__ = ["KINDS", "ImportOutcome", "import_dataset"]
