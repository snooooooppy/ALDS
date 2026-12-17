"""数据准备用例：导入、预览、清空、模板。"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from alds.adapters.persistence.repositories import DatasetRepository
from alds.adapters.spreadsheets.catalog import DatasetCatalog, DatasetSpec
from alds.adapters.spreadsheets.reader import Table, TableReadError, read_table
from alds.adapters.spreadsheets.templates import build_template
from alds.application.master_data import OrderIssue, order_gaps
from alds.config.constants import (
    MAX_BATCH_BYTES,
    MAX_UPLOAD_BYTES,
)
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
    updated_at: str | None
    source: str | None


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
    ) -> None:
        self._repository = repository
        self._catalog = catalog
        self._on_change = on_change

    @property
    def repository(self) -> DatasetRepository:
        return self._repository

    def invalidate(self) -> None:
        if self._on_change:
            self._on_change()

    def statuses(self) -> tuple[DatasetStatusResult, ...]:
        specs = self._catalog.all()
        latest = self._repository.latest_many([spec.kind.value for spec in specs])
        results: list[DatasetStatusResult] = []
        for spec in specs:
            snapshot = latest.get(spec.kind.value)
            results.append(
                DatasetStatusResult(
                    kind=spec.kind,
                    label=spec.label,
                    columns=[spec.labels[k] for k in spec.columns],
                    version=snapshot.version if snapshot else 0,
                    required=spec.required,
                    loaded=snapshot is not None,
                    row_count=snapshot.row_count if snapshot else 0,
                    updated_at=snapshot.created_at if snapshot else None,
                    source=snapshot.source_file if snapshot else None,
                )
            )
        return tuple(results)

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
        warnings = []
        for filename, data in files:
            if not data:
                raise AppError("DATASET_EMPTY_FILE", f"{filename} 为空", 422)
            if len(data) > MAX_UPLOAD_BYTES:
                raise AppError("FILE_TOO_LARGE", f"{filename} 超过 20MB", 413)
            try:
                table = read_table(data, filename)
            except TableReadError as exc:
                raise AppError("DATASET_READ_FAILED", f"{filename}：{exc}", 422) from exc
            rows = self._canonical_rows(spec, table, filename)
            if kind is DatasetKind.QUOTES:
                rounded = master.normalize_quote_rows(rows, filename)
                if rounded:
                    warnings.append(f"{filename} 有 {rounded} 行单价已四舍五入至分")
            combined.extend(rows)

        before = self.temperatures()
        added: list[str] = []
        if kind is DatasetKind.PV:
            previous = self._repository.latest("pv")
            lookup = {r["sap_code"]: r for r in previous.rows} if previous else {}
            for row in combined:
                old = lookup.get(row["sap_code"], {})
                for field in ("name", "temperature"):
                    if not row.get(field) and old.get(field):
                        row[field] = old[field]
                if row.get("temperature") and row["temperature"] not in before:
                    raise AppError(
                        "INVALID_MASTER", "默认存储温区未启用：" + row["temperature"], 422
                    )
        if kind is DatasetKind.QUOTES:
            known = set(before)
            added = list(
                dict.fromkeys(
                    row["temperature"] for row in combined if row["temperature"] not in known
                )
            )
            if added:
                # Also check semantic collisions, e.g. a numeric range aliasing dry ice.
                master.normalize_temperatures(before + added)
        master.validate(kind.value, combined, before + added)
        self._check_duplicates(spec, combined)
        source = "、".join(Path(filename).name for filename, _ in files)
        self._repository.save(
            kind.value,
            source,
            spec.columns,
            combined,
            temperature_extension=(before, added) if added else None,
        )
        if self._on_change is not None:
            self._on_change()
        return DatasetImportResult(
            kind=kind,
            imported=len(combined),
            replaced=True,
            warnings=warnings,
            added_temperatures=added,
        )

    def preview(self, kind: DatasetKind, offset: int = 0) -> DatasetPreviewResult:
        spec = self._catalog.get(kind)
        snapshot = self._repository.latest(kind.value)
        if snapshot is None:
            raise AppError("DATASET_NOT_LOADED", f"{spec.label} 尚未导入", 404)
        extra = kind.value in ("pv", "geo") and snapshot.columns == spec.columns
        return DatasetPreviewResult(
            kind=kind,
            columns=[spec.labels.get(column, column) for column in snapshot.columns]
            + (["几何容积（L，自动）"] if extra else []),
            rows=[
                [row.get(column, "") for column in snapshot.columns]
                + ([str(master.liters(row))] if extra else [])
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
        removed = {
            temperature.zone_key_from_raw(master.zone_input(t)): t
            for t in set(before) - set(normalized)
        }
        for row in orders:
            for token in temperature.split_zone_raw(row["zone_raw"]):
                key = temperature.zone_key_from_raw(master.zone_input(token))
                if key in removed:
                    raise AppError(
                        "TEMPERATURE_IN_USE",
                        f"{removed[key]} 正在被当次订单使用，请先调整订单",
                        409,
                    )
        self._repository.replace_temperatures(before, normalized)
        if self._on_change and normalized != before:
            self._on_change()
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
        snap = self._repository.latest(kind.value)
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
        if rows:
            master.validate(kind.value, rows, self.temperatures())
            self._check_duplicates(spec, rows)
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
        self._repository.clear(kind.value)
        if self._on_change is not None:
            self._on_change()

    def template(self, kind: DatasetKind) -> tuple[str, bytes]:
        spec = self._catalog.get(kind)
        content = build_template(
            spec.label, spec.columns, dict(spec.labels), temperatures=self.temperatures()
        )
        return f"{spec.label}模板.xlsx", content

    def _canonical_rows(
        self, spec: DatasetSpec, table: Table, filename: str
    ) -> list[dict[str, str]]:
        aliases = dict(spec.aliases)
        optional: set[str] = set()
        if spec.kind is DatasetKind.PV:
            aliases.update(master.PV_ALIASES)
            optional.update(("name", "temperature"))
        mapped = [aliases.get(header, header) for header in table.headers]
        if len(set(mapped)) != len(mapped):
            raise AppError("DATASET_COLUMNS_MISMATCH", f"{filename} 存在重复列", 422)

        missing = [column for column in spec.columns if column not in mapped]
        extra = [
            column for column in mapped if column not in spec.columns and column not in optional
        ]
        if missing or extra:
            details = [{"row": None, "field": column, "value": "缺失"} for column in missing] + [
                {"row": None, "field": column, "value": "多余"} for column in extra
            ]
            raise AppError(
                "DATASET_COLUMNS_MISMATCH",
                f"{filename} 的列与《{spec.label}》契约不一致",
                422,
                details,
            )

        result: list[dict[str, str]] = []
        for index, values in enumerate(table.rows, start=2):
            row = dict(zip(mapped, values, strict=True))
            empty = [key for key in spec.duplicate_key if not row.get(key, "").strip()]
            if empty:
                raise AppError(
                    "DATASET_KEY_EMPTY",
                    f"{filename} 第 {index} 行缺少必填键：{', '.join(empty)}",
                    422,
                    [{"row": index, "field": key, "value": ""} for key in empty],
                )
            result.append(row)
        return result

    def _check_duplicates(self, spec: DatasetSpec, rows: Sequence[dict[str, str]]) -> None:
        seen: dict[tuple[str, ...], int] = {}
        for index, row in enumerate(rows, start=2):
            key = tuple(row.get(column, "").strip() for column in spec.duplicate_key)
            if key in seen:
                raise AppError(
                    "DATASET_DUPLICATE_KEY",
                    f"{spec.label} 第 {index} 行与第 {seen[key]} 行重复：{' | '.join(key)}",
                    422,
                    [
                        {
                            "row": index,
                            "field": "/".join(spec.duplicate_key),
                            "value": " | ".join(key),
                        }
                    ],
                )
            seen[key] = index

    def dispatch_catalog(self) -> dict[str, list[str]]:
        data = self._repository.latest_many(["quotes", "geo", "pv"])
        return {
            kind: sorted({row[key] for row in data[kind].rows if row.get(key)})
            if kind in data
            else []
            for kind, key in (("quotes", "origin_city"), ("geo", "box_id"), ("pv", "sap_code"))
        }

    def suppliers(self) -> list[str]:
        snapshot = self._repository.latest("quotes")
        return sorted({r["supplier_id"] for r in snapshot.rows}) if snapshot else []

    def validate(self, orders: list[dict[str, str]], origin: str) -> list[str]:
        from alds.application.master_data import check_orders
        from alds.application.simulation_engine import build_context

        data = self._repository.latest_many(list(master.FIELDS))
        ctx, _ = build_context(data, orders, origin, "0.80", self.temperatures())
        return check_orders(ctx)

    def review(
        self, rows: list[dict[str, str]], origin: str, suppliers: list[str]
    ) -> list[OrderIssue]:
        from alds.application.simulation_engine import build_context

        data = self._repository.latest_many(list(master.FIELDS))
        ctx, _ = build_context(data, rows, origin, "0.80", self.temperatures())
        issues: list[OrderIssue] = []
        order_gaps(ctx, suppliers or ctx["suppliers"], issues=issues)
        return issues

    def export_review(self, rows: list[dict[str, str]], origin: str, suppliers: list[str]) -> bytes:
        from alds.adapters.spreadsheets.workbooks import build_review_workbook
        from alds.application.simulation_engine import issue_details

        issues = self.review(rows, origin, suppliers)
        return build_review_workbook(issue_details(rows, issues))
