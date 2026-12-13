"""数据准备用例：导入、预览、清空、模板。"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from alds.adapters.persistence.repositories import DatasetRepository
from alds.adapters.spreadsheets.catalog import DatasetCatalog, DatasetSpec
from alds.adapters.spreadsheets.reader import Table, TableReadError, read_table
from alds.adapters.spreadsheets.templates import build_template
from alds.config.constants import (
    MAX_BATCH_BYTES,
    MAX_UPLOAD_BYTES,
)
from alds.domain import master
from alds.shared.dataset_kinds import DatasetKind
from alds.shared.errors import AppError

PREVIEW_LIMIT = 200


@dataclass(frozen=True)
class DatasetStatusResult:
    kind: DatasetKind
    label: str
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
        for filename, data in files:
            if not data:
                raise AppError("DATASET_EMPTY_FILE", f"{filename} 为空", 422)
            if len(data) > MAX_UPLOAD_BYTES:
                raise AppError("FILE_TOO_LARGE", f"{filename} 超过 20MB", 413)
            try:
                table = read_table(data, filename)
            except TableReadError as exc:
                raise AppError("DATASET_READ_FAILED", f"{filename}：{exc}", 422) from exc
            combined.extend(self._canonical_rows(spec, table, filename))

        master.validate(kind.value, combined)
        self._check_duplicates(spec, combined)
        source = "、".join(Path(filename).name for filename, _ in files)
        self._repository.save(kind.value, source, spec.columns, combined)
        if self._on_change is not None:
            self._on_change()
        return DatasetImportResult(kind=kind, imported=len(combined), replaced=True, warnings=[])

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

    def edit(
        self,
        kind: DatasetKind,
        index: int,
        before: list[str],
        values: list[str],
        expected_version: int | None = None,
    ) -> None:
        spec = self._catalog.get(kind)
        snap = self._repository.latest(kind.value)
        if (
            not snap
            or kind.value not in master.FIELDS
            or snap.columns != spec.columns
            or not 0 <= index < len(snap.rows)
        ):
            raise AppError("INVALID_ROW", "数据行不存在或已变化", 422)
        if len(values) != len(spec.columns) or any(len(v) > 256 for v in values):
            raise AppError("INVALID_ROW", "列数或长度错误", 422)
        if [snap.rows[index][k] for k in spec.columns] != before:
            raise AppError("STALE_DATA", "数据已变化，请刷新", 409)
        rows = list(snap.rows)
        rows[index] = dict(zip(spec.columns, values, strict=True))
        master.validate(kind.value, rows)
        self._check_duplicates(spec, rows)
        self._repository.save(
            kind.value,
            snap.source_file,
            spec.columns,
            rows,
            expected_version=snap.version if expected_version is None else expected_version,
        )
        if self._on_change:
            self._on_change()

    def export(self, kind: DatasetKind) -> bytes:
        spec = self._catalog.get(kind)
        snap = self._repository.latest(kind.value)
        if not snap or snap.columns != spec.columns:
            raise AppError("INVALID_MASTER", "请先导入主数据", 422)
        return build_template(spec.label, spec.columns, dict(spec.labels), snap.rows)

    def clear(self, kind: DatasetKind) -> None:
        self._catalog.get(kind)
        self._repository.clear(kind.value)
        if self._on_change is not None:
            self._on_change()

    def template(self, kind: DatasetKind) -> tuple[str, bytes]:
        spec = self._catalog.get(kind)
        content = build_template(spec.label, spec.columns, dict(spec.labels))
        return f"{spec.label}模板.xlsx", content

    def _canonical_rows(
        self, spec: DatasetSpec, table: Table, filename: str
    ) -> list[dict[str, str]]:
        mapped = [spec.aliases.get(header, header) for header in table.headers]
        if len(set(mapped)) != len(mapped):
            raise AppError("DATASET_COLUMNS_MISMATCH", f"{filename} 存在重复列", 422)

        missing = [column for column in spec.columns if column not in mapped]
        extra = [column for column in mapped if column not in spec.columns]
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

    def suppliers(self) -> list[str]:
        snapshot = self._repository.latest("quotes")
        return sorted({r["supplier_id"] for r in snapshot.rows}) if snapshot else []

    def validate(self, orders: list[dict[str, str]], origin: str) -> list[str]:
        from alds.application.master_data import check_orders
        from alds.application.simulation_engine import build_context

        data = self._repository.latest_many(list(master.FIELDS))
        ctx, _ = build_context(data, orders, origin, "0.80")
        return check_orders(ctx)
