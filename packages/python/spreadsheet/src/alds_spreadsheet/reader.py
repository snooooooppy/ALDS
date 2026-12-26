"""表格读取：CSV / XLSX → 原始字符串矩阵。"""

from __future__ import annotations

import csv
import io
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from openpyxl import load_workbook


@dataclass(frozen=True)
class ReadLimits:
    columns: int
    rows: int
    uncompressed_bytes: int
    skip_leading_blank_csv_rows: bool = False


class TableReadError(ValueError):
    pass


@dataclass(frozen=True)
class Table:
    headers: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    source_rows: tuple[int, ...] = field(default=(), compare=False)


def _decode(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "gb18030", "utf-8", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise TableReadError("无法识别文件编码")


def _cell_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _check_headers(headers: list[str], limits: ReadLimits) -> tuple[str, ...]:
    if not headers or all(not header.strip() for header in headers):
        raise TableReadError("文件缺少表头")
    if len(headers) > limits.columns:
        raise TableReadError(f"列数超过上限（{limits.columns}）")
    cleaned = tuple(header.strip() for header in headers)
    if len(set(cleaned)) != len(cleaned):
        raise TableReadError("存在重复列名")
    return cleaned


def _read_csv(data: bytes, limits: ReadLimits) -> Table:
    reader = csv.reader(io.StringIO(_decode(data), newline=""))
    iterator = iter(reader)
    headers = next(iterator, None)
    while (
        limits.skip_leading_blank_csv_rows
        and headers is not None
        and not any(cell.strip() for cell in headers)
    ):
        headers = next(iterator, None)
    if headers is None:
        raise TableReadError("文件为空")
    checked = _check_headers(headers, limits)

    rows: list[tuple[str, ...]] = []
    source_rows = []
    next_line = reader.line_num + 1
    for row in iterator:
        line_no, next_line = next_line, reader.line_num + 1
        if not any(cell.strip() for cell in row):
            continue
        if len(row) != len(checked):
            raise TableReadError(f"第 {line_no} 行有 {len(row)} 列，表头为 {len(checked)} 列")
        source_rows.append(line_no)
        rows.append(tuple(cell.strip() for cell in row))
        if len(rows) > limits.rows:
            raise TableReadError(f"数据行数超过上限（{limits.rows}）")
    if not rows:
        raise TableReadError("文件没有数据行")
    return Table(headers=checked, rows=tuple(rows), source_rows=tuple(source_rows))


def _check_zip_size(data: bytes, limits: ReadLimits) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            total = sum(info.file_size for info in archive.infolist())
    except zipfile.BadZipFile as exc:
        raise TableReadError("XLSX 文件损坏") from exc
    if total > limits.uncompressed_bytes:
        raise TableReadError("XLSX 解压后体积超过限制")


def _read_xlsx(data: bytes, limits: ReadLimits) -> Table:
    _check_zip_size(data, limits)
    try:
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001 - openpyxl 异常类型不稳定
        raise TableReadError(f"无法读取 XLSX：{exc}") from exc

    try:
        worksheet = workbook.worksheets[0]
        iterator = worksheet.iter_rows(values_only=True)
        header_row = next(iterator, None)
        if header_row is None:
            raise TableReadError("文件为空")
        checked = _check_headers([_cell_text(cell) for cell in header_row], limits)

        rows: list[tuple[str, ...]] = []
        for line_no, row in enumerate(iterator, start=2):
            values = tuple(_cell_text(cell) for cell in row)
            if not any(values):
                continue
            if len(values) != len(checked):
                raise TableReadError(
                    f"第 {line_no} 行有 {len(values)} 列，表头为 {len(checked)} 列"
                )
            rows.append(values)
            if len(rows) > limits.rows:
                raise TableReadError(f"数据行数超过上限（{limits.rows}）")
        if not rows:
            raise TableReadError("文件没有数据行")
        return Table(headers=checked, rows=tuple(rows))
    finally:
        workbook.close()


def read_table(data: bytes, filename: str, limits: ReadLimits) -> Table:
    suffix = Path(filename).suffix.lower()
    if suffix == ".xls":
        import xlrd

        try:
            book = xlrd.open_workbook(file_contents=data, on_demand=True)
            try:
                sheet = book.sheet_by_index(0)
                headers = _check_headers([_cell_text(v) for v in sheet.row_values(0)], limits)
                if sheet.nrows > limits.rows + 1:
                    raise TableReadError("数据行数超过上限")
                rows = []
                for i in range(1, sheet.nrows):
                    row = tuple(
                        _cell_text(
                            xlrd.xldate_as_datetime(float(c.value), book.datemode)
                            if c.ctype == xlrd.XL_CELL_DATE
                            else c.value
                        )
                        for c in sheet.row(i)
                    )
                    if any(row):
                        rows.append(row)
                if not rows:
                    raise TableReadError("文件没有数据行")
                return Table(headers, tuple(rows))
            finally:
                book.release_resources()
        except Exception as exc:
            raise TableReadError(f"无法读取 XLS：{exc}") from exc
    if suffix == ".csv":
        return _read_csv(data, limits)
    if suffix in {".xlsx", ".xlsm"}:
        return _read_xlsx(data, limits)
    raise TableReadError("仅支持 CSV 或 XLSX 文件")
