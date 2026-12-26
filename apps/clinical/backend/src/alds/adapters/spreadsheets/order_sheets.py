"""读取临床订单工作表，保留物理行号、文本编号和无缓存的公式位置。"""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Iterator
from contextlib import ExitStack
from typing import Any

import xlrd
from openpyxl import load_workbook

from alds.adapters.spreadsheets.reader import Table, TableReadError
from alds.config.constants import MAX_DATA_COLUMNS, MAX_DATA_ROWS, MAX_UNCOMPRESSED_BYTES
from alds.shared.errors import AppError


def _choose(names: list[str], sheet: str | None) -> str:
    if not names:
        raise TableReadError("工作簿中没有非空工作表")
    if sheet in names and sheet is not None:
        return sheet
    if len(names) == 1 and not sheet:
        return names[0]
    raise AppError(
        "SHEET_REQUIRED",
        "请选择要导入的工作表",
        422,
        [{"field": "sheet", "value": name, "row": None} for name in names],
    )


def _text(value: Any, fmt: str = "") -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, int) and re.fullmatch(r"0{2,128}", fmt or ""):
        return str(value).zfill(len(fmt))
    return str(value).strip()


def _materialize(sheet: str, cells: Iterator[list[tuple[str, bool]]], warnings: list[str]) -> Table:
    headers: tuple[str, ...] = ()
    rows = []
    numbers = []
    for line, fields in enumerate(cells, start=1):
        if not any(value or bad for value, bad in fields):
            continue
        if not headers:
            while fields and not fields[-1][0]:
                fields.pop()
            headers = tuple(value for value, _ in fields)
            if not headers or len(set(headers)) != len(headers):
                raise TableReadError("表头为空或存在重复列名")
            if len(headers) > MAX_DATA_COLUMNS:
                raise TableReadError("订单列数超过上限")
            continue
        if any(value or bad for value, bad in fields[len(headers) :]):
            raise TableReadError(f"第 {line} 行数据超出表头范围")
        for header, (_, bad) in zip(headers, fields, strict=False):
            if bad:
                warnings.append(
                    f"工作表「{sheet}」第 {line} 行「{header}」公式结果不可读取，请核实"
                )
        numbers.append(line)
        rows.append(
            tuple(value for value, _ in fields[: len(headers)])
            + ("",) * (len(headers) - len(fields))
        )
        if len(rows) > MAX_DATA_ROWS:
            raise TableReadError(f"数据行数超过上限（{MAX_DATA_ROWS}）")
    if not rows:
        raise TableReadError("工作表中没有订单数据")
    return Table(headers, tuple(rows), tuple(numbers))


def _xlsx(data: bytes, sheet: str | None, warnings: list[str]) -> tuple[Table, str]:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if sum(info.file_size for info in archive.infolist()) > MAX_UNCOMPRESSED_BYTES:
            raise TableReadError("XLSX 解压后体积超过限制")
    with ExitStack() as stack:
        # openpyxl 的 data_only 视图无法区分空格和没有缓存结果的公式。
        original = load_workbook(io.BytesIO(data), read_only=True, data_only=False)
        stack.callback(original.close)
        names = [
            ws.title
            for ws in original.worksheets
            if any(_text(value) for row in ws.iter_rows(values_only=True) for value in row)
        ]
        chosen = _choose(names, sheet)
        cached = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        stack.callback(cached.close)

        def read() -> Iterator[list[tuple[str, bool]]]:
            raw = original[chosen].iter_rows()
            for src, values in zip(raw, cached[chosen].iter_rows(), strict=True):
                fields = []
                for before, cell in zip(src, values, strict=True):
                    bad = cell.data_type == "e" or (before.data_type == "f" and cell.value is None)
                    fields.append(("" if bad else _text(cell.value, cell.number_format), bad))
                yield fields

        return _materialize(chosen, read(), warnings), chosen


def _xls(data: bytes, sheet: str | None, warnings: list[str]) -> tuple[Table, str]:
    book = xlrd.open_workbook(file_contents=data, on_demand=True, formatting_info=True)
    try:
        names = [
            ws.name
            for ws in book.sheets()
            if any(_text(value) for row in range(ws.nrows) for value in ws.row_values(row))
        ]
        chosen = _choose(names, sheet)
        ws = book.sheet_by_name(chosen)

        def read() -> Iterator[list[tuple[str, bool]]]:
            for row in range(ws.nrows):
                fields = []
                for column, cell in enumerate(ws.row(row)):
                    # BIFF 空公式结果在 xlrd 中为零长度文本。普通的空单元格
                    # 则是 XL_CELL_BLANK 或 XL_CELL_EMPTY，不能把它们一并标成错误。
                    bad = cell.ctype == xlrd.XL_CELL_ERROR or (
                        cell.ctype == xlrd.XL_CELL_TEXT and cell.value == ""
                    )
                    value: Any = cell.value
                    if cell.ctype == xlrd.XL_CELL_DATE:
                        value = xlrd.xldate_as_datetime(float(value), book.datemode)
                    xf = book.xf_list[ws.cell_xf_index(row, column)]
                    fmt = book.format_map.get(xf.format_key)
                    fields.append(("" if bad else _text(value, fmt.format_str if fmt else ""), bad))
                yield fields

        return _materialize(chosen, read(), warnings), chosen
    finally:
        book.release_resources()


def read_order_sheet(
    data: bytes, *, xls: bool, sheet: str | None, warnings: list[str]
) -> tuple[Table, str]:
    try:
        return (_xls if xls else _xlsx)(data, sheet, warnings)
    except (AppError, TableReadError):
        raise
    except Exception as exc:
        raise TableReadError("无法读取工作簿，请检查文件格式或重新保存后上传") from exc
