"""数据版本与偏好仓储。"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, sessionmaker

from alds.adapters.persistence.models import DatasetVersion, Preference, SchemaMeta
from alds.domain.master import FIELDS, TEMPERATURES, zone_input
from alds.domain.temperature import zone_key_from_raw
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

    def replace_temperatures(self, before: list[str], values: list[str]) -> None:
        with self._session_factory() as session, session.begin():
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            if self._temperatures(session) != before:
                raise AppError("STALE_DATA", "温区已变化，请刷新后重试", 409)
            removed = set(before) - set(values)
            for kind, label in (("quotes", "供应商报价"), ("geo", "箱型规格")):
                if not removed:
                    break
                record = session.scalar(
                    select(DatasetVersion)
                    .where(DatasetVersion.kind == kind)
                    .order_by(DatasetVersion.version.desc())
                    .limit(1)
                )
                if record and json.loads(record.columns_json) == list(FIELDS[kind]):
                    used = removed.intersection(
                        row["temperature"] for row in json.loads(record.rows_json)
                    )
                    if used:
                        raise AppError(
                            "TEMPERATURE_IN_USE",
                            f"{'、'.join(sorted(used))} 正在被{label}使用，请先调整对应数据",
                            409,
                        )
            self._write_temperatures(session, values)

    @staticmethod
    def _settings(session: Session) -> dict[str, Any]:
        pref = session.get(Preference, "master.calculation")
        return json.loads(pref.value) if pref else {}

    def calculation_settings(self) -> dict[str, Any]:
        with self._session_factory() as session:
            return self._settings(session)

    def _center_state(
        self, session: Session
    ) -> tuple[str, dict[str, DatasetSnapshot], list[str], list[dict[str, str]], dict[str, Any]]:
        snapshots = {}
        versions = {}
        for kind in FIELDS:
            record = session.scalar(
                select(DatasetVersion)
                .where(DatasetVersion.kind == kind)
                .order_by(DatasetVersion.version.desc())
                .limit(1)
            )
            versions[kind] = (record.version, record.checksum) if record else None
            if record and json.loads(record.columns_json) == list(FIELDS[kind]):
                snapshots[kind] = _to_snapshot(record)
        labels = self._temperatures(session)
        pref = session.get(Preference, "master.zone_details")
        details = json.loads(pref.value) if pref else []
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

    def save_center(
        self,
        revision: str,
        data: dict[str, list[dict[str, str]]],
        zones: list[dict[str, str]],
        sample: bool,
        settings: dict[str, Any] | None = None,
    ) -> None:
        with self._session_factory() as session, session.begin():
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            current, snapshots, _, _, _ = self._center_state(session)
            if revision != current:
                raise AppError("STALE_DATA", "主数据已变化，请刷新后重新核对", 409)
            if settings is not None:
                session.merge(Preference(key="master.calculation", value=json.dumps(settings)))
            if not data:
                return
            for kind, rows in data.items():
                old = snapshots.get(kind)
                if rows == (list(old.rows) if old else []):
                    continue
                version = session.scalar(
                    select(func.max(DatasetVersion.version)).where(DatasetVersion.kind == kind)
                )
                session.add(
                    _dataset_record(
                        kind,
                        (version or 0) + 1,
                        "内置示例" if sample else "在线维护",
                        tuple(FIELDS[kind]),
                        rows,
                    )
                )
            self._write_temperatures(
                session, [z["temperature"] for z in zones if z["enabled"] == "1"]
            )
            session.merge(
                Preference(key="master.zone_details", value=json.dumps(zones, ensure_ascii=False))
            )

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

    def initialize_master_data(
        self, load: Callable[[], Mapping[str, tuple[str, list[dict[str, str]]]]]
    ) -> None:
        with self._session_factory() as session, session.begin():
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            key = "master_data_initialized"
            marker = session.get(SchemaMeta, key)
            if marker is not None and marker.value == "2":
                return
            for kind, (source, rows) in load().items():
                latest = session.scalar(
                    select(DatasetVersion)
                    .where(DatasetVersion.kind == kind)
                    .order_by(DatasetVersion.version.desc())
                    .limit(1)
                )
                if latest is None:
                    # The previous initializer had no way to distinguish clears from missing rows.
                    if marker is not None:
                        continue
                elif json.loads(latest.columns_json) == list(FIELDS[kind]):
                    continue
                if kind == "quotes":
                    current = self._temperatures(session)
                    by_zone = {zone_key_from_raw(zone_input(value)): value for value in current}
                    for row in rows:
                        value = row["temperature"]
                        row["temperature"] = by_zone.setdefault(
                            zone_key_from_raw(zone_input(value)), value
                        )
                    if len(by_zone) != len(current):
                        self._write_temperatures(session, list(by_zone.values()))
                version = latest.version + 1 if latest is not None else 1
                session.add(_dataset_record(kind, version, source, tuple(FIELDS[kind]), rows))
            if marker is None:
                session.add(SchemaMeta(key=key, value="2"))
            else:
                marker.value = "2"

    def save(
        self,
        kind: str,
        source_file: str,
        columns: Sequence[str],
        rows: Sequence[Mapping[str, str]],
        *,
        expected_version: int | None = None,
        temperature_extension: tuple[list[str], list[str]] | None = None,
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
                if kind == "quotes" and temperature_extension:
                    before, added = temperature_extension
                    if before != current:
                        raise AppError("STALE_DATA", "温区已变化，请刷新后重新导入", 409)
                    current = current + added
                    self._write_temperatures(session, current)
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
