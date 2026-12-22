"""数据版本与偏好仓储。"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, insert, select
from sqlalchemy.orm import Session, sessionmaker

from alds.adapters.persistence.models import DatasetVersion, MasterChange, Preference, SchemaMeta
from alds.domain.master import FIELDS, TEMPERATURES, business_key, default_zone
from alds.shared.errors import AppError

MASTER_BASELINE = "4"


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


def _dataset_record(
    kind: str,
    version: int,
    source_file: str,
    columns: Sequence[str],
    rows: Sequence[Mapping[str, str]],
) -> DatasetVersion:
    rows_json = json.dumps([dict(row) for row in rows], ensure_ascii=False, separators=(",", ":"))
    return DatasetVersion(
        kind=kind,
        version=version,
        created_at=datetime.now(UTC).isoformat(),
        source_file=source_file[:255],
        columns_json=json.dumps(list(columns), ensure_ascii=False),
        rows_json=rows_json,
        row_count=len(rows),
        checksum=hashlib.sha256(rows_json.encode("utf-8")).hexdigest(),
    )


class DatasetRepository:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    @staticmethod
    def _temperatures(session: Session) -> list[str]:
        record = session.get(Preference, "master.temperatures")
        return list(json.loads(record.value)) if record else list(TEMPERATURES)

    @staticmethod
    def _write_temperatures(session: Session, values: list[str]) -> None:
        session.merge(
            Preference(key="master.temperatures", value=json.dumps(values, ensure_ascii=False))
        )

    def temperatures(self) -> list[str]:
        with self._session_factory() as session:
            return self._temperatures(session)

    @staticmethod
    def _settings(session: Session) -> dict[str, Any]:
        pref = session.get(Preference, "master.calculation")
        # Only configurable inputs belong to workspace settings. Cost is a fixed objective.
        values = json.loads(pref.value) if pref else {}
        return {key: values[key] for key in ("alpha", "rules", "mode") if key in values}

    def calculation_settings(self) -> dict[str, Any]:
        with self._session_factory() as session:
            return self._settings(session)

    @staticmethod
    def _latest_record(session: Session, kind: str) -> DatasetVersion | None:
        return session.scalar(
            select(DatasetVersion)
            .where(DatasetVersion.kind == kind)
            .order_by(DatasetVersion.version.desc())
            .limit(1)
        )

    @staticmethod
    def _active(record: DatasetVersion | None) -> DatasetSnapshot | None:
        if record is None or record.kind not in FIELDS:
            return None
        # Historical snapshots remain available in backups, outside the active workspace.
        if json.loads(record.columns_json) != list(FIELDS[record.kind]):
            return None
        return _to_snapshot(record)

    def _center_state(
        self, session: Session
    ) -> tuple[str, dict[str, DatasetSnapshot], list[str], list[dict[str, str]], dict[str, Any]]:
        snapshots = {}
        versions = {}
        for kind in FIELDS:
            record = self._latest_record(session, kind)
            versions[kind] = (record.version, record.checksum) if record else None
            if snapshot := self._active(record):
                snapshots[kind] = snapshot
        labels = self._temperatures(session)
        pref = session.get(Preference, "master.zone_details")
        details = (
            json.loads(pref.value)
            if pref
            else [default_zone(t, i) for i, t in enumerate(labels, 1)]
        )
        settings = self._settings(session)
        revision = hashlib.sha256(
            json.dumps([versions, labels, details, settings]).encode()
        ).hexdigest()
        return revision, snapshots, labels, details, settings

    def center_state(
        self,
    ) -> tuple[str, dict[str, DatasetSnapshot], list[str], list[dict[str, str]], dict[str, Any]]:
        with self._session_factory() as session:
            session.connection().exec_driver_sql("BEGIN")
            return self._center_state(session)

    @staticmethod
    def _log_changes(
        session: Session,
        kind: str,
        version: int,
        before: Sequence[dict[str, str]],
        after: Sequence[dict[str, str]],
        imported: set[str],
        audit_source: str = "online",
    ) -> None:
        old = {business_key(kind, r): r for r in before}
        new = {business_key(kind, r): r for r in after}
        now = datetime.now(UTC).isoformat()
        changes = []
        for key in dict.fromkeys((*old, *new)):
            a, b = old.get(key), new.get(key)
            if a == b:
                continue
            from_file = json.dumps(key, ensure_ascii=False, separators=(",", ":")) in imported
            changes.append(
                dict(
                    created_at=now,
                    kind=kind,
                    version=version,
                    business_key=" / ".join(key),
                    action="delete" if b is None else "create" if a is None else "update",
                    before_json=json.dumps(a, ensure_ascii=False) if a else None,
                    after_json=json.dumps(b, ensure_ascii=False) if b else None,
                    source="import" if from_file else audit_source,
                )
            )
        if changes:
            session.execute(insert(MasterChange), changes)

    def change_log(self, limit: int, offset: int) -> dict[str, Any]:
        with self._session_factory() as session:
            session.connection().exec_driver_sql("BEGIN")
            total = session.scalar(select(func.count()).select_from(MasterChange))
            records = session.scalars(
                select(MasterChange).order_by(MasterChange.id.desc()).limit(limit).offset(offset)
            )
            return dict(
                total=total,
                items=[
                    dict(
                        created_at=r.created_at,
                        kind=r.kind,
                        version=r.version,
                        business_key=r.business_key,
                        action=r.action,
                        source=r.source,
                        before=json.loads(r.before_json) if r.before_json else None,
                        after=json.loads(r.after_json) if r.after_json else None,
                    )
                    for r in records
                ],
            )

    def save_center(
        self,
        revision: str,
        data: dict[str, list[dict[str, str]]],
        zones: list[dict[str, str]],
        sample: bool,
        settings: dict[str, Any] | None = None,
        imported_keys: dict[str, list[str]] | None = None,
        source: str | None = None,
        audit_source: str = "online",
    ) -> bool:
        changed = False
        with self._session_factory() as session, session.begin():
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            current, snapshots, _, details, previous = self._center_state(session)
            if revision != current:
                raise AppError("STALE_DATA", "主数据已变化，请刷新后重新核对", 409)
            if settings is not None and previous != settings:
                session.merge(Preference(key="master.calculation", value=json.dumps(settings)))
                changed = True
            for kind, rows in data.items():
                old = snapshots.get(kind)
                before = list(old.rows) if old else []
                if rows == before:
                    continue
                version = (
                    session.scalar(
                        select(func.max(DatasetVersion.version)).where(DatasetVersion.kind == kind)
                    )
                    or 0
                ) + 1
                imported = set((imported_keys or {}).get(kind, []))
                self._log_changes(session, kind, version, before, rows, imported, audit_source)
                label = source or ("Excel 导入" if imported else "在线维护")
                session.add(
                    _dataset_record(
                        kind, version, "内置示例" if sample else label, tuple(FIELDS[kind]), rows
                    )
                )
                changed = True
            if zones and details != zones:
                version = (
                    session.scalar(
                        select(func.max(MasterChange.version)).where(MasterChange.kind == "zones")
                    )
                    or 1
                ) + 1
                self._log_changes(session, "zones", version, details, zones, set())
                self._write_temperatures(
                    session, [z["temperature"] for z in zones if z["enabled"] == "1"]
                )
                session.merge(
                    Preference(
                        key="master.zone_details", value=json.dumps(zones, ensure_ascii=False)
                    )
                )
                changed = True
        return changed

    def latest(self, kind: str) -> DatasetSnapshot | None:
        with self._session_factory() as session:
            record = self._latest_record(session, kind)
        return self._active(record)

    def _latest_many(self, session: Session, kinds: Sequence[str]) -> dict[str, DatasetSnapshot]:
        return {
            kind: snapshot
            for kind in kinds
            if (snapshot := self._active(self._latest_record(session, kind))) is not None
        }

    def latest_many(self, kinds: Sequence[str]) -> dict[str, DatasetSnapshot]:
        with self._session_factory() as session:
            session.connection().exec_driver_sql("BEGIN")
            return self._latest_many(session, kinds)

    def latest_with_temperatures(
        self, kinds: Sequence[str]
    ) -> tuple[dict[str, DatasetSnapshot], list[str]]:
        with self._session_factory() as session:
            session.connection().exec_driver_sql("BEGIN")
            return self._latest_many(session, kinds), self._temperatures(session)

    def initialize_master_data(
        self, load: Callable[[], Mapping[str, tuple[str, list[dict[str, str]]]]]
    ) -> None:
        with self._session_factory() as session, session.begin():
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            key = "master_data_initialized"
            marker = session.get(SchemaMeta, key)
            if marker is not None and marker.value == MASTER_BASELINE:
                return
            if marker is not None and marker.value == "3":
                # Keep the operator's edits and the original version for audit.
                geo = self._latest_record(session, "geo")
                if geo is not None:
                    columns = tuple(FIELDS["geo"])
                    rows = [{k: r[k] for k in columns} for r in json.loads(geo.rows_json)]
                    session.add(
                        _dataset_record("geo", geo.version + 1, geo.source_file, columns, rows)
                    )
                marker.value = MASTER_BASELINE
                return
            # The three templates form one baseline. Never mix them with an old table.
            datasets = load()
            if set(datasets) != {"pv", "geo", "quotes"}:
                raise ValueError("初始化需要完整的产品、箱型和报价数据")
            for kind, (source, rows) in datasets.items():
                version = (
                    session.scalar(
                        select(func.max(DatasetVersion.version)).where(DatasetVersion.kind == kind)
                    )
                    or 0
                ) + 1
                session.add(_dataset_record(kind, version, source, tuple(FIELDS[kind]), rows))
            if marker is not None:
                session.execute(
                    delete(Preference).where(
                        Preference.key.in_(["master.zone_details", "master.calculation"])
                    )
                )
                # Retire old optional limits together with the old box identifiers.
                cap_version = session.scalar(
                    select(func.max(DatasetVersion.version)).where(DatasetVersion.kind == "cap")
                )
                if cap_version:
                    session.add(
                        _dataset_record("cap", cap_version + 1, "初始化", tuple(FIELDS["cap"]), [])
                    )
            self._write_temperatures(session, list(TEMPERATURES))
            session.merge(SchemaMeta(key=key, value=MASTER_BASELINE))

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
        with self._session_factory() as session, session.begin():
            # Serialize the version check and INSERT, including concurrent imports.
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            latest = session.scalar(
                select(func.max(DatasetVersion.version)).where(DatasetVersion.kind == kind)
            )
            if kind in ("quotes", "geo") and "temperature" in columns:
                current = self._temperatures(session)
                allowed = set(current)
                if any(row.get("temperature") not in allowed for row in payload):
                    raise AppError("STALE_DATA", "温区已变化，请刷新后重试", 409)
            # A legacy snapshot is not an active table and can be superseded by its first row.
            active_version = latest or 0
            if expected_version == 0 and latest:
                previous = session.scalar(
                    select(DatasetVersion.columns_json).where(
                        DatasetVersion.kind == kind, DatasetVersion.version == latest
                    )
                )
                if previous and json.loads(previous) != list(columns):
                    active_version = 0
            if expected_version is not None and active_version != expected_version:
                raise AppError("STALE_DATA", "数据版本已变化，请刷新后重试", 409)
            record = _dataset_record(kind, int(latest or 0) + 1, source_file, columns, payload)
            session.add(record)
            session.flush()
            return _to_snapshot(record)

    def clear(self, kind: str, expected_version: int | None = None) -> None:
        with self._session_factory() as session, session.begin():
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            if (
                expected_version is not None
                and session.scalar(
                    select(func.max(DatasetVersion.version)).where(DatasetVersion.kind == kind)
                )
                != expected_version
            ):
                raise AppError("STALE_DATA", "数据版本已变化，请刷新后重试", 409)
            session.execute(delete(DatasetVersion).where(DatasetVersion.kind == kind))


class PreferencesRepository:
    def __init__(self, session_factory: sessionmaker[Session], user_id: int | None = None) -> None:
        self.key = "preferences" if user_id is None else f"preferences.{user_id}"
        self._session_factory = session_factory

    def get(self) -> dict[str, Any]:
        with self._session_factory() as session:
            record = session.get(Preference, self.key)
        if record is None:
            return {}
        data = json.loads(record.value)
        return data if isinstance(data, dict) else {}

    def save(self, payload: Mapping[str, Any]) -> None:
        value = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        with self._session_factory() as session, session.begin():
            record = session.get(Preference, self.key)
            if record is None:
                session.add(Preference(key=self.key, value=value))
            else:
                record.value = value
