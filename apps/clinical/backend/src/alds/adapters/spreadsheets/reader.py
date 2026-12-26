"""Clinical limits and public import path for spreadsheet readers."""

from dataclasses import replace

from alds.config.constants import MAX_DATA_COLUMNS, MAX_DATA_ROWS, MAX_UNCOMPRESSED_BYTES
from alds_spreadsheet.reader import ReadLimits, Table, TableReadError
from alds_spreadsheet.reader import read_table as parse_table

__all__ = ["Table", "TableReadError", "read_table"]

_LIMITS = ReadLimits(MAX_DATA_COLUMNS, MAX_DATA_ROWS, MAX_UNCOMPRESSED_BYTES)


def read_table(data: bytes, filename: str, *, order_csv: bool = False) -> Table:
    limits = replace(_LIMITS, skip_leading_blank_csv_rows=True) if order_csv else _LIMITS
    return parse_table(data, filename, limits)
