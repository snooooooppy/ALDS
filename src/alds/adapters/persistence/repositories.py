"""数据版本与偏好仓储。"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, sessionmaker

from alds.adapters.persistence.models import DatasetVersion, Preference
from alds.domain.master import FIELDS
from alds.shared.errors import AppError


@dataclass(frozen=True)
class DatasetSnapshot:
    kind: str
    version: int
    created_at: str
    source_file: str
    columns: tuple[str, ...]
    rows: tuple[dict[str, str], ...]
    row_count: int
    checksum: str


def _to_snapshot(record: DatasetVersion) -> DatasetSnapshot:
    raw_columns = json.loads(record.columns_json)
    raw_rows = json.loads(record.rows_json)
    columns = tuple(str(column) for column in raw_columns) if isinstance(raw_columns, list) else ()
    rows: list[dict[str, str]] = []
    if isinstance(raw_rows, list):
        for raw_row in raw_rows:
            if isinstance(raw_row, dict):
                rows.append({str(key): str(value) for key, value in raw_row.items()})
    return DatasetSnapshot(
        kind=record.kind,
        version=record.version,
        created_at=record.created_at,
        source_file=record.source_file,
        columns=columns,
        rows=tuple(rows),
        row_count=record.row_count,
        checksum=record.checksum,
    )


class DatasetRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def latest(self, kind: str) -> DatasetSnapshot | None:
        with self._session_factory() as session:
            record = session.scalar(
                select(DatasetVersion)
                .where(DatasetVersion.kind == kind)
                .order_by(DatasetVersion.version.desc())
                .limit(1)
            )
        if record is None or kind not in FIELDS:
            return None
        # Historical snapshots remain available in backups, outside the active workspace.
        if json.loads(record.columns_json) != list(FIELDS[kind]):
            return None
        return _to_snapshot(record)

    def latest_many(self, kinds: Sequence[str]) -> dict[str, DatasetSnapshot]:
        return {kind: snapshot for kind in kinds if (snapshot := self.latest(kind)) is not None}

    def save(
        self,
        kind: str,
        source_file: str,
        columns: Sequence[str],
        rows: Sequence[Mapping[str, str]],
        *,
        expected_version: int | None = None,
    ) -> DatasetSnapshot:
        payload = [dict(row) for row in rows]
        rows_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        checksum = hashlib.sha256(rows_json.encode("utf-8")).hexdigest()
        created_at = datetime.now(UTC).isoformat()

        with self._session_factory() as session, session.begin():
            # Serialize the version check and INSERT, including concurrent imports.
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            latest = session.scalar(
                select(func.max(DatasetVersion.version)).where(DatasetVersion.kind == kind)
            )
            if expected_version is not None and latest != expected_version:
                raise AppError("STALE_DATA", "数据版本已变化，请刷新后重试", 409)
            record = DatasetVersion(
                kind=kind,
                version=int(latest or 0) + 1,
                created_at=created_at,
                source_file=source_file[:255],
                columns_json=json.dumps(list(columns), ensure_ascii=False),
                rows_json=rows_json,
                row_count=len(payload),
                checksum=checksum,
            )
            session.add(record)
            session.flush()
            return _to_snapshot(record)

    def clear(self, kind: str) -> None:
        with self._session_factory() as session, session.begin():
            session.execute(delete(DatasetVersion).where(DatasetVersion.kind == kind))


class PreferencesRepository:
    KEY = "preferences"

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def get(self) -> dict[str, Any]:
        with self._session_factory() as session:
            record = session.get(Preference, self.KEY)
        if record is None:
            return {}
        data = json.loads(record.value)
        return data if isinstance(data, dict) else {}

    def save(self, payload: Mapping[str, Any]) -> None:
        value = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        with self._session_factory() as session, session.begin():
            record = session.get(Preference, self.KEY)
            if record is None:
                session.add(Preference(key=self.KEY, value=value))
            else:
                record.value = value
