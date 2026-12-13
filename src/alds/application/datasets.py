"""数据集导入与不可变版本发布。"""

from __future__ import annotations

import csv
import hashlib
import io
import threading
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from alds.adapters.persistence.models import DatasetVersion
from alds.adapters.spreadsheets.catalog import get_kind
from alds.adapters.spreadsheets.parsers import DatasetValidationError, parse_dataset
from alds.adapters.spreadsheets.schemas import ORDER_FIELDS, HeaderError
from alds.config import DATASETS_DIR
from alds.domain.errors import DomainError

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
    "packing",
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


_EDIT_LOCKS: dict[int, threading.Lock] = {}
_EDIT_GUARD = threading.Lock()


def _edit_lock(version_id: int) -> threading.Lock:
    with _EDIT_GUARD:
        return _EDIT_LOCKS.setdefault(version_id, threading.Lock())


def _get_version(db: Session, version_id: int) -> DatasetVersion:
    version = db.get(DatasetVersion, version_id)
    if version is None:
        raise DomainError("DATASET_NOT_FOUND", "数据版本不存在", status=404)
    return version


def _decimal_value(value: object) -> Decimal | None:
    try:
        return Decimal(str(value))
    except Exception:
        return None


def _effective_volume(row: dict, alpha: Decimal) -> str:
    dims = [
        _decimal_value(row.get(key))
        for key in ("inner_l_mm", "inner_w_mm", "inner_h_mm")
    ]
    if all(dim is not None and dim > 0 for dim in dims):
        div = Decimal("1000000") if str(row.get("dim_unit") or "mm") == "mm" else Decimal("1000")
        value = (dims[0] * dims[1] * dims[2] / div * alpha).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        return format(value, "f")
    nominal = _decimal_value(row.get("nominal_volume_l"))
    if nominal is not None and nominal > 0:
        return format(
            (nominal * alpha).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), "f"
        )
    return ""


def preview_dataset(
    db: Session,
    version_id: int,
    *,
    limit: int = 2000,
    alpha: str = "0.80",
) -> dict:
    version = _get_version(db, version_id)
    kind = get_kind(version.kind)
    fields = kind.fields if kind is not None else ()
    limit = max(1, min(int(limit), 2000))
    all_rows = [dict(row) for row in (version.parsed_rows or [])]
    notes: list[str] = []
    columns = [
        {
            "key": field.key,
            "cn": field.cn,
            "note": kind.notes.get(field.key, "") if kind is not None else "",
        }
        for field in fields
    ]

    if version.kind == "geo":
        try:
            parsed_alpha = Decimal(str(alpha))
        except Exception:
            parsed_alpha = Decimal("0.80")
        if not parsed_alpha.is_finite() or not (Decimal("0") < parsed_alpha <= Decimal("1")):
            parsed_alpha = Decimal("0.80")
        for row in all_rows:
            row["effective_volume_l"] = _effective_volume(row, parsed_alpha)
        columns.append(
            {
                "key": "effective_volume_l",
                "cn": f"有效容积（L，按 α={parsed_alpha}）",
                "note": "按箱内尺寸与 α 计算；落体积档使用标称容积",
            }
        )
        notes.append("有效容积只用于装箱；体积档按标称容积匹配报价。")
    elif version.kind == "cap":
        if any("project_id" in row and "sap_code" not in row for row in all_rows):
            columns.insert(0, {"key": "project_id", "cn": "方案编号", "note": "旧版项目容量矩阵"})
        columns.append({"key": "capacity_source", "cn": "容量来源", "note": "按订单匹配后使用"})
        for row in all_rows:
            row["capacity_source"] = "项目矩阵参考" if "sap_code" not in row else "SAP 矩阵参考"
        notes.append(f"文件中有 {len(all_rows)} 条矩阵参考。订单未命中时按有效容积÷单件体积推导容量。")

    return {
        "version_id": version.id,
        "kind": version.kind,
        "label": kind.label if kind is not None else version.kind,
        "sha256": version.content_sha256,
        "filename": Path(version.raw_path).name,
        "uploaded_at": version.uploaded_at.isoformat(),
        "columns": columns,
        "rows": all_rows[:limit],
        "total": len(all_rows),
        "notes": notes,
    }


def _orders_csv(rows: list[dict]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([field.cn for field in ORDER_FIELDS])
    for row in rows:
        writer.writerow([row.get(field.key, "") for field in ORDER_FIELDS])
    return buffer.getvalue().encode("utf-8-sig")


def update_dataset_rows(
    db: Session,
    version_id: int,
    *,
    expected_sha256: str | None,
    patches: list[dict],
) -> DatasetVersion:
    version = _get_version(db, version_id)
    if version.kind != "orders":
        raise DomainError("DATASET_KIND_MISMATCH", "只有订单数据支持在线编辑", status=422)

    with _edit_lock(version_id):
        db.refresh(version)
        if expected_sha256 and expected_sha256 != version.content_sha256:
            raise DomainError(
                "DATASET_CONFLICT",
                "数据已被他人修改，请刷新后重试",
                detail={"expected": expected_sha256, "actual": version.content_sha256},
                status=409,
            )

        rows = [dict(row) for row in (version.parsed_rows or [])]
        allowed = {field.key for field in ORDER_FIELDS}
        for patch in patches or []:
            try:
                index = int(patch.get("index"))
            except (TypeError, ValueError):
                raise DomainError("ROW_INDEX_INVALID", "行号无效", status=422) from None
            if not 0 <= index < len(rows):
                raise DomainError(
                    "ROW_INDEX_INVALID", f"行号超出范围：{index}", status=422
                )
            values = patch.get("values") or {}
            unknown = set(values) - allowed
            if unknown:
                raise DomainError(
                    "FIELD_NOT_EDITABLE",
                    "存在不可编辑字段：" + "、".join(sorted(unknown)),
                    status=422,
                )
            rows[index].update({key: values[key] for key in values})

        content = _orders_csv(rows)
        try:
            parsed = parse_dataset("orders", "orders-edit.csv", content)
        except HeaderError as exc:
            raise DomainError(
                "DATASET_INVALID",
                str(exc),
                detail={"missing": list(exc.missing), "extra": list(exc.extra)},
                status=422,
            ) from None
        except DatasetValidationError as exc:
            raise DomainError(
                "DATASET_INVALID",
                str(exc),
                detail={"errors": [str(item) for item in exc.errors]},
                status=422,
            ) from None

        sha256 = hashlib.sha256(content).hexdigest()
        target = _raw_path(DATASETS_DIR, "orders", sha256, ".csv")
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_suffix(target.suffix + ".tmp")
        temp.write_bytes(content)
        temp.replace(target)

        old_path = Path(version.raw_path)
        version.parsed_rows = parsed.rows
        version.content_sha256 = sha256
        version.raw_path = str(target)
        db.flush()

        if old_path != target and not db.scalar(
            select(DatasetVersion.id).where(DatasetVersion.raw_path == str(old_path))
        ):
            old_path.unlink(missing_ok=True)
    return version


def delete_dataset(db: Session, version_id: int) -> dict:
    version = _get_version(db, version_id)
    kind = version.kind
    raw = Path(version.raw_path)
    db.delete(version)
    db.flush()
    if not db.scalar(
        select(DatasetVersion.id).where(DatasetVersion.raw_path == str(raw))
    ):
        raw.unlink(missing_ok=True)
    return {"id": version_id, "kind": kind}


def delete_datasets_by_kind(db: Session, kind: str) -> dict:
    versions = db.scalars(
        select(DatasetVersion).where(DatasetVersion.kind == kind)
    ).all()
    ids = [version.id for version in versions]
    raws = {Path(version.raw_path) for version in versions}
    for version in versions:
        db.delete(version)
    db.flush()
    for raw in raws:
        if not db.scalar(
            select(DatasetVersion.id).where(DatasetVersion.raw_path == str(raw))
        ):
            raw.unlink(missing_ok=True)
    return {"kind": kind, "deleted": len(ids), "ids": ids}


def list_suppliers(db: Session, version_ids: list[int]) -> list[dict]:
    suppliers: dict[str, dict] = {}
    for version_id in version_ids:
        version = _get_version(db, version_id)
        if version.kind != "quotes":
            raise DomainError(
                "DATASET_KIND_MISMATCH",
                "只有报价数据可以列出供应商",
                status=422,
            )
        for row in version.parsed_rows or []:
            supplier_id = str(row.get("supplier_id") or "").strip()
            if not supplier_id:
                continue
            entry = suppliers.setdefault(
                supplier_id,
                {
                    "supplier_id": supplier_id,
                    "supplier_name": str(row.get("supplier_name") or supplier_id),
                    "rows": 0,
                },
            )
            entry["rows"] += 1
    return sorted(suppliers.values(), key=lambda item: item["supplier_id"])


__all__ = [
    "KINDS",
    "ImportOutcome",
    "delete_dataset",
    "delete_datasets_by_kind",
    "import_dataset",
    "list_suppliers",
    "preview_dataset",
    "update_dataset_rows",
]
