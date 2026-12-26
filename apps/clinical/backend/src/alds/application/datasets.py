"""数据准备用例：导入、预览、清空、模板。"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import cast

from alds.adapters.persistence.repositories import DatasetRepository
from alds.adapters.spreadsheets.catalog import DatasetCatalog
from alds.adapters.spreadsheets.reader import TableReadError, read_table
from alds.adapters.spreadsheets.templates import build_template
from alds.application import master_center as center
from alds.application.master_data import OrderIssue, blocked_counts, order_gaps
from alds.config.constants import MAX_BATCH_BYTES, MAX_UPLOAD_BYTES
from alds.domain import master, temperature
from alds.shared.dataset_kinds import DatasetKind
from alds.shared.errors import AppError

PREVIEW_LIMIT = 200


@dataclass(frozen=True)
class DatasetStatusResult:
    kind: DatasetKind
    label: str
    columns: list[str]
    version: int
    required: bool
    loaded: bool
    row_count: int
    blocked_count: int
    disabled_count: int
    available_count: int
    updated_at: str | None
    source: str | None


@dataclass(frozen=True)
class DatasetOverview:
    statuses: tuple[DatasetStatusResult, ...]
    origins: list[str]
    box_count: int
    sap_count: int
    suppliers: list[str]
    temperatures: list[str]


@dataclass(frozen=True)
class DatasetImportResult:
    kind: DatasetKind
    imported: int
    replaced: bool
    warnings: list[str]
    added_temperatures: list[str]


@dataclass(frozen=True)
class DatasetPreviewResult:
    kind: DatasetKind
    version: int
    page_size: int
    columns: list[str]
    rows: list[list[str]]
    total: int


class DatasetService:
    def __init__(
        self,
        repository: DatasetRepository,
        catalog: DatasetCatalog,
        on_change: Callable[[], None] | None = None,
        orders: Callable[[], list[dict[str, str]]] = list,
        sample: bool = False,
        temporary_sizes: Callable[[], dict[str, dict[str, str]]] = dict,
    ) -> None:
        self._repository = repository
        self._catalog = catalog
        self._on_change = on_change
        self._orders = orders
        self._sample = sample
        self._temporary_sizes = temporary_sizes

    @property
    def repository(self) -> DatasetRepository:
        return self._repository

    def invalidate(self) -> None:
        if self._on_change:
            self._on_change()

    def overview(self) -> DatasetOverview:
        specs = [s for s in self._catalog.all() if s.kind.value in master.CORE]
        latest, temperatures = self._repository.latest_with_temperatures(master.CORE)
        data = {kind: center.records(latest, kind) for kind in master.CORE}
        blocked = blocked_counts(data)
        results: list[DatasetStatusResult] = []
        for spec in specs:
            snapshot = latest.get(spec.kind.value)
            row_count = snapshot.row_count if snapshot else 0
            disabled = (
                sum(r.get("enabled") == "0" for r in data["geo"])
                if spec.kind is DatasetKind.GEO
                else 0
            )
            results.append(
                DatasetStatusResult(
                    kind=spec.kind,
                    label=spec.label,
                    columns=[spec.labels[k] for k in spec.columns],
                    version=snapshot.version if snapshot else 0,
                    required=spec.required,
                    loaded=bool(snapshot and snapshot.row_count),
                    row_count=row_count,
                    disabled_count=disabled,
                    available_count=row_count - disabled - blocked[spec.kind.value],
                    blocked_count=blocked[spec.kind.value],
                    updated_at=snapshot.created_at if snapshot else None,
                    source=snapshot.source_file if snapshot else None,
                )
            )
        return DatasetOverview(
            statuses=tuple(results),
            origins=sorted({r["origin_city"] for r in data["quotes"] if r.get("origin_city")}),
            box_count=len({r["box_id"] for r in data["geo"] if r.get("box_id")}),
            sap_count=len({r["sap_code"] for r in data["pv"] if r.get("sap_code")}),
            suppliers=sorted({r["supplier_id"] for r in data["geo"]}),
            temperatures=temperatures,
        )

    def import_files(
        self, kind: DatasetKind, files: Sequence[tuple[str, bytes]]
    ) -> DatasetImportResult:
        spec = self._catalog.get(kind)
        if not files:
            raise AppError("DATASET_NO_FILES", "请选择要导入的文件")
        if kind is not DatasetKind.QUOTES and len(files) > 1:
            raise AppError("DATASET_MULTI_FILE_NOT_ALLOWED", f"{spec.label} 一次只能导入一个文件")
        if sum(len(data) for _, data in files) > MAX_BATCH_BYTES:
            raise AppError("BATCH_TOO_LARGE", "批量上传总量超过限制", 413)

        combined: list[dict[str, str]] = []
        for filename, content in files:
            if len(content) > MAX_UPLOAD_BYTES:
                raise AppError("FILE_TOO_LARGE", f"{filename} 超过 20MB", 413)
            if kind is DatasetKind.CAP:
                # Internal packing limits are separate from the three business templates.
                try:
                    table = read_table(content, filename)
                except TableReadError as exc:
                    raise AppError("DATASET_READ_FAILED", str(exc), 422) from exc
                headers = [spec.aliases.get(h, h) for h in table.headers]
                if set(headers) != set(spec.columns) or len(headers) != len(spec.columns):
                    raise AppError("DATASET_COLUMNS_MISMATCH", "装箱限制列不符", 422)
                combined.extend(dict(zip(headers, row, strict=True)) for row in table.rows)
            else:
                combined.extend(center.preview(cast(center.Tab, kind.value), filename, content))
        source = "、".join(Path(filename).name for filename, _ in files)
        if kind is DatasetKind.CAP:
            combined = master.normalized_limits(combined)
            self._repository.save(kind.value, source, spec.columns, combined)
            self.invalidate()
            return DatasetImportResult(kind, len(combined), True, [], [])
        revision, data, _, _ = center.load(self._repository)
        name = kind.value
        current = {master.business_key(name, r): r for r in data[name]}
        incoming: dict[tuple[str, ...], dict[str, str]] = {}
        for r in combined:
            key = master.business_key(name, r)
            # Numeric formatting in Excel is not a business change.
            prior = incoming.get(key) or current.get(key)
            if prior:
                for field, value in r.items():
                    if not (field.endswith(("_mm", "_hours")) or field == "unit_price"):
                        continue
                    if prior[field] and value and prior[field] != value:
                        with suppress(InvalidOperation):
                            if Decimal(prior[field]) == Decimal(value):
                                r[field] = prior[field]
            if key in incoming and incoming[key] != r:
                raise AppError(
                    "DATASET_DUPLICATE_KEY", "导入文件中同一业务键存在冲突：" + " / ".join(key), 422
                )
            incoming[key] = r
        changes = [
            {"key": key, "before": current[key], "after": r}
            for key, r in incoming.items()
            if key in current and current[key] != r
        ]
        if changes:
            raise AppError(
                "CONFIRM_UPDATE",
                f"{len(changes)} 条已有记录将被修改，请在主数据页核对差异并确认",
                409,
                changes,
            )
        additions = {key: r for key, r in incoming.items() if key not in current}
        data[name].extend(additions.values())
        imported = {
            name: [json.dumps(k, ensure_ascii=False, separators=(",", ":")) for k in additions]
        }
        if center.save(
            self._repository,
            revision,
            data,
            self._orders(),
            self._sample,
            imported_keys=imported,
            source=source,
        ):
            self.invalidate()
        warnings = []
        if kind is DatasetKind.QUOTES:
            boxes = {master.business_key("geo", b) for b in data["geo"] if b.get("enabled") != "0"}
            pending = sum(master.business_key("geo", q) not in boxes for q in incoming.values())
            if pending:
                warnings.append(f"{pending} 条报价未匹配启用的箱型规格，待补齐或启用后参与测算")
        return DatasetImportResult(kind, len(additions), False, warnings, [])

    def preview(self, kind: DatasetKind, offset: int = 0) -> DatasetPreviewResult:
        spec = self._catalog.get(kind)
        snapshot = self._repository.latest(kind.value)
        if snapshot is None or not snapshot.row_count:
            raise AppError("DATASET_NOT_LOADED", f"{spec.label} 尚未导入", 404)
        extra = kind.value in ("pv", "geo") and snapshot.columns == spec.columns
        return DatasetPreviewResult(
            kind=kind,
            columns=[spec.labels.get(column, column) for column in snapshot.columns]
            + (["几何容积（L，自动）"] if extra else []),
            rows=[
                [row.get(column, "") for column in snapshot.columns]
                + (
                    [
                        str(master.liters(row))
                        if all(v for k, v in row.items() if k.endswith("_mm"))
                        else ""
                    ]
                    if extra
                    else []
                )
                for row in snapshot.rows[offset : offset + PREVIEW_LIMIT]
            ],
            version=snapshot.version,
            page_size=PREVIEW_LIMIT,
            total=len(snapshot.rows),
        )

    def temperatures(self) -> list[str]:
        return self._repository.temperatures()

    def replace_temperatures(
        self, before: list[str], values: list[str], orders: list[dict[str, str]]
    ) -> list[str]:
        normalized = master.normalize_temperatures(values)
        removed = {center.key(t): t for t in set(before) - set(normalized)}
        for row in [] if self._repository.journal else orders:
            for token in temperature.split_zone_raw(row["zone_raw"]):
                key = center.key(token)
                if key in removed:
                    raise AppError(
                        "TEMPERATURE_IN_USE",
                        f"{removed[key]} 正在被当次订单使用，请先调整订单",
                        409,
                    )
        revision, data, _, _ = center.load(self._repository)
        if before != [z["temperature"] for z in data["zones"] if z["enabled"] == "1"]:
            raise AppError("STALE_DATA", "温区已变化，请刷新后重试", 409)
        for table in master.CORE:
            if any(r["temperature"] not in normalized for r in data[table]):
                raise AppError("TEMPERATURE_IN_USE", "温区正在被主数据引用，请先调整对应记录", 409)
        known = {z["temperature"]: z for z in data["zones"]}
        data["zones"] = [
            dict(known.get(t, dict(master.default_zone(t, 0), zone_id="")), enabled="1")
            for t in normalized
        ]
        data["zones"].extend(
            z for t, z in known.items() if t not in normalized and z["enabled"] == "0"
        )
        if center.save(self._repository, revision, data, orders, self._sample):
            self.invalidate()
        return normalized

    def edit(
        self,
        kind: DatasetKind,
        index: int | None,
        before: list[str],
        values: list[str] | None,
        expected_version: int | None = None,
    ) -> None:
        """Append when index is absent, delete when values are absent, otherwise replace."""
        spec = self._catalog.get(kind)
        revision, snapshots, _, zones, _ = self._repository.center_state()
        snap = snapshots.get(kind.value)
        version = snap.version if snap else 0
        if expected_version is not None and expected_version != version:
            raise AppError("STALE_DATA", "数据版本已变化，请刷新后重试", 409)
        rows = list(snap.rows) if snap else []
        if index is not None:
            if not 0 <= index < len(rows):
                raise AppError("INVALID_ROW", "数据行不存在或已变化", 422)
            if [rows[index][k] for k in spec.columns] != before:
                raise AppError("STALE_DATA", "数据已变化，请刷新", 409)
        if values is not None:
            if len(values) != len(spec.columns) or any(len(v) > 256 for v in values):
                raise AppError("INVALID_ROW", "列数或长度错误", 422)
            row = dict(zip(spec.columns, values, strict=True))
            if index is None:
                rows.append(row)
            else:
                rows[index] = {**rows[index], **row}
        elif index is not None:
            del rows[index]
        else:
            raise AppError("INVALID_ROW", "请选择要删除的数据行", 422)
        if kind is not DatasetKind.CAP:
            data = {k: center.records(snapshots, k) for k in master.CORE}
            data.update(zones=zones)
            data[kind.value] = rows
            if center.save(self._repository, revision, data, self._orders(), self._sample):
                self.invalidate()
            return
        if rows:
            rows = master.normalized_limits(rows)
            self._repository.save(
                kind.value,
                snap.source_file if snap else "在线维护",
                spec.columns,
                rows,
                expected_version=version,
            )
        else:
            self._repository.clear(kind.value, expected_version=version)
        if self._on_change:
            self._on_change()

    def export(self, kind: DatasetKind) -> bytes:
        spec = self._catalog.get(kind)
        snap = self._repository.latest(kind.value)
        if not snap or snap.columns != spec.columns:
            raise AppError("INVALID_MASTER", "请先导入主数据", 422)
        return build_template(
            spec.label, spec.columns, dict(spec.labels), snap.rows, temperatures=self.temperatures()
        )

    def clear(self, kind: DatasetKind) -> None:
        self._catalog.get(kind)
        if kind is DatasetKind.CAP:
            self._repository.clear(kind.value)
            self.invalidate()
            return
        revision, data, _, _ = center.load(self._repository)
        data[kind.value] = []
        if center.save(self._repository, revision, data, self._orders(), self._sample):
            self.invalidate()

    def template(self, kind: DatasetKind) -> tuple[str, bytes]:
        spec = self._catalog.get(kind)
        content = build_template(
            spec.label, spec.columns, dict(spec.labels), temperatures=self.temperatures()
        )
        return f"{spec.label}模板.xlsx", content

    def suppliers(self) -> list[str]:
        snapshot = self._repository.latest("geo")
        return sorted({r["supplier_id"] for r in snapshot.rows}) if snapshot else []

    def validate(self, orders: list[dict[str, str]], origin: str) -> list[str]:
        from alds.application.master_data import check_orders
        from alds.application.simulation_engine import build_context

        data, temperatures = self._repository.latest_with_temperatures(list(master.FIELDS))
        ctx, _ = build_context(
            data,
            orders,
            origin,
            "0.80",
            temperatures,
            self._temporary_sizes(),
            duration_limit=self._repository.calculation_settings()
            .get("rules", {})
            .get("duration_limit"),
        )
        return check_orders(ctx)

    def review(
        self, rows: list[dict[str, str]], origin: str, suppliers: list[str]
    ) -> list[OrderIssue]:
        from alds.application.simulation_engine import build_context

        data, temperatures = self._repository.latest_with_temperatures(list(master.FIELDS))
        ctx, _ = build_context(
            data,
            rows,
            origin,
            "0.80",
            temperatures,
            self._temporary_sizes(),
            duration_limit=self._repository.calculation_settings()
            .get("rules", {})
            .get("duration_limit"),
        )
        issues: list[OrderIssue] = []
        order_gaps(ctx, suppliers or ctx["suppliers"], issues=issues)
        return issues

    def export_review(self, rows: list[dict[str, str]], origin: str, suppliers: list[str]) -> bytes:
        from alds.adapters.spreadsheets.workbooks import build_review_workbook
        from alds.application.simulation_engine import issue_details

        issues = self.review(rows, origin, suppliers)
        return build_review_workbook(issue_details(rows, issues))
