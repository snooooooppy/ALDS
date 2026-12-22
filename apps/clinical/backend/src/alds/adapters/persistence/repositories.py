"""数据版本与偏好仓储。"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import delete, func, insert, select, text
from sqlalchemy.orm import Session, sessionmaker

from alds.adapters.persistence.collaboration import (
    Journal,
    encode,
    head,
    now,
    require_head,
)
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
        self.journal: Journal | None = None

    def enable_collaboration(self, journal: Journal) -> None:
        self.journal = journal
        with journal.transaction() as db:
            if journal.migrate(db):
                self._snapshot(db, None, "baseline", None)
            else:
                current = head(db)
                frozen, labels, settings = self._read_snapshot(db, current)
                _, live, active, zones, configured = self._center_state(db)
                from alds.api.schemas.simulations import CalculationSettings

                effective = CalculationSettings.model_validate(configured).model_dump(
                    mode="json", exclude={"strategy"}
                )
                stored = db.scalar(
                    text("SELECT zones FROM master_snapshot WHERE id=:id"), {"id": current}
                )
                if (
                    frozen != live
                    or active != labels
                    or json.loads(stored or "[]") != zones
                    or effective != settings
                ):
                    raise RuntimeError("当前主数据与活动快照不一致，请核对数据库及备份")

    def revision(self) -> str:
        with self._session_factory() as db:
            return head(db) if self.journal else ""

    def _snapshot(self, db: Session, actor: int | None, source: str, last_log: int | None) -> str:
        from alds.api.schemas.simulations import CalculationSettings

        db.flush()
        previous = head(db)
        _, tables, labels, zones, settings = self._center_state(db)
        settings = CalculationSettings.model_validate(settings).model_dump(
            mode="json", exclude={"strategy"}
        )
        versions = {kind: [table.version, table.checksum] for kind, table in tables.items()}
        snapshot = uuid4().hex
        db.execute(
            text("""INSERT INTO master_snapshot VALUES
            (:id,:previous,:created,:actor,:source,:versions,:zones,:labels,:settings)"""),
            dict(
                id=snapshot,
                previous=previous or None,
                created=now(),
                actor=actor,
                source=source,
                versions=encode(versions),
                zones=encode(zones),
                labels=encode(labels),
                settings=encode(settings),
            ),
        )
        if last_log is not None:
            db.execute(
                text("UPDATE master_change SET snapshot=:id WHERE id>:last"),
                dict(id=snapshot, last=last_log),
            )
        db.execute(
            text("INSERT OR REPLACE INTO schema_meta VALUES('master_head',:id)"), dict(id=snapshot)
        )
        return snapshot

    def _read_snapshot(
        self, db: Session, revision: str
    ) -> tuple[dict[str, DatasetSnapshot], list[str], dict[str, Any]]:
        item = (
            db.execute(text("SELECT * FROM master_snapshot WHERE id=:id"), dict(id=revision))
            .mappings()
            .first()
        )
        if not item:
            raise AppError("SNAPSHOT_NOT_FOUND", "主数据快照不存在", 404)
        tables = {}
        for kind, (version, checksum) in json.loads(item["versions"]).items():
            record = db.scalar(
                select(DatasetVersion).where(
                    DatasetVersion.kind == kind, DatasetVersion.version == version
                )
            )
            if (
                not record
                or record.checksum != checksum
                or hashlib.sha256(record.rows_json.encode()).hexdigest() != checksum
            ):
                raise RuntimeError("主数据快照引用缺失或内容已变化")
            tables[kind] = _to_snapshot(record)
        return tables, json.loads(item["temperatures"]), json.loads(item["settings"])

    def frozen(self, revision: str) -> tuple[dict[str, DatasetSnapshot], list[str], dict[str, Any]]:
        with self._session_factory() as db:
            db.connection().exec_driver_sql("BEGIN")
            return self._read_snapshot(db, revision)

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
        return head(session) if self.journal else revision, snapshots, labels, details, settings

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
            actors = {}
            if self.journal:
                actors = {
                    row.id: (row.username, row.snapshot)
                    for row in session.execute(
                        text("""
                    SELECT m.id,a.username,m.snapshot FROM master_change m
                    LEFT JOIN master_snapshot s ON s.id=m.snapshot
                    LEFT JOIN clinical_account a ON a.id=s.actor
                    ORDER BY m.id DESC LIMIT :limit OFFSET :offset"""),
                        dict(limit=limit, offset=offset),
                    )
                }
            return dict(
                total=total,
                items=[
                    dict(
                        **(
                            dict(actor=actors[r.id][0] or "历史记录", snapshot=actors[r.id][1])
                            if self.journal
                            else {}
                        ),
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
            write = require_head(session, maintain=True) if self.journal else None
            if write and settings is not None:
                previous = json.loads(
                    session.scalar(
                        text("SELECT settings FROM master_snapshot WHERE id=:id"), {"id": current}
                    )
                    or "{}"
                )
            last_log = session.scalar(select(func.max(MasterChange.id))) or 0
            if settings is not None and previous != settings:
                if self.journal:
                    session.add(
                        MasterChange(
                            created_at=now(),
                            kind="settings",
                            version=last_log + 1,
                            business_key="测算设置",
                            action="update",
                            source=audit_source,
                            before_json=encode(previous),
                            after_json=encode(settings),
                        )
                    )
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
                if self.journal:
                    keys = {encode(business_key(kind, r)) for r in rows}
                    parked = set(
                        session.scalars(
                            text("SELECT identity FROM disabled_master WHERE kind=:kind"),
                            dict(kind=kind),
                        )
                    )
                    for identity in keys.intersection(parked):
                        if audit_source not in ("enable", "restore"):
                            raise AppError("DISABLED_MASTER", "业务键已停用，请先重新启用", 409)
                        session.execute(
                            text(
                                "DELETE FROM disabled_master WHERE kind=:kind AND identity=:ident"
                            ),
                            dict(kind=kind, ident=identity),
                        )
                    if audit_source in ("disable", "restore"):
                        for item in before:
                            identity = encode(business_key(kind, item))
                            if identity not in keys:
                                session.execute(
                                    text("""INSERT INTO disabled_master(kind,identity,payload)
                                    VALUES(:kind,:identity,:payload)"""),
                                    dict(kind=kind, identity=identity, payload=encode(item)),
                                )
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
                self._log_changes(session, "zones", version, details, zones, set(), audit_source)
                self._write_temperatures(
                    session, [z["temperature"] for z in zones if z["enabled"] == "1"]
                )
                session.merge(
                    Preference(
                        key="master.zone_details", value=json.dumps(zones, ensure_ascii=False)
                    )
                )
                changed = True
            if changed and write:
                self._snapshot(session, write.owner, write.source, last_log)
                if "pv" in data:
                    from alds.application.master_data import has_dimensions

                    completed = {r["sap_code"] for r in data["pv"] if has_dimensions(r)}
                    Journal.retire_sizes(
                        session,
                        completed,
                        write.batch if audit_source == "order_dimensions" else None,
                        write.revision,
                    )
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
        if self.journal:
            revision, snapshots, _, _, _ = self.center_state()
            old = snapshots.get(kind)
            if expected_version is not None and expected_version != (old.version if old else 0):
                raise AppError("STALE_DATA", "数据已变化，请刷新", 409)
            self.save_center(
                revision,
                {kind: payload},
                [],
                False,
                source=source_file,
                audit_source="import" if expected_version is None else "online",
            )
            result = self.latest(kind)
            if result is None:
                raise AppError("EMPTY_DATASET", "未提供有效数据", 422)
            return result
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
        if self.journal:
            revision, snapshots, _, _, _ = self.center_state()
            if expected_version is not None and (
                kind not in snapshots or snapshots[kind].version != expected_version
            ):
                raise AppError("STALE_DATA", "数据已变化，请刷新", 409)
            self.save_center(revision, {kind: []}, [], False, audit_source="clear")
            return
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
