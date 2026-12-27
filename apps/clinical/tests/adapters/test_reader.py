from __future__ import annotations

import io

import pytest
from openpyxl import Workbook

from alds.adapters.spreadsheets.reader import TableReadError, read_table


def test_read_csv_with_bom() -> None:
    data = "﻿zone_id,box_id\nZ1,B1\n".encode()

    table = read_table(data, "zones.csv")

    assert table.headers == ("zone_id", "box_id")
    assert table.rows == (("Z1", "B1"),)


def test_read_csv_gb18030() -> None:
    text = "温区编码,箱型编码\n2-8℃,B1\n"

    table = read_table(text.encode("gb18030"), "zones.csv")

    assert table.headers == ("温区编码", "箱型编码")
    assert table.rows == (("2-8℃", "B1"),)


def test_read_csv_latin1_fallback() -> None:
    table = read_table(b"code\n\xff\n", "codes.csv")

    assert table.rows == (("ÿ",),)


def test_read_xlsx() -> None:
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["zone_id", "box_id"])
    sheet.append(["Z1", "B1"])
    buffer = io.BytesIO()
    workbook.save(buffer)

    table = read_table(buffer.getvalue(), "zones.xlsx")

    assert table.headers == ("zone_id", "box_id")
    assert table.rows == (("Z1", "B1"),)


def test_rejects_unknown_suffix() -> None:
    with pytest.raises(TableReadError):
        read_table(b"zone_id,box_id\n", "zones.txt")


def test_rejects_empty_file() -> None:
    with pytest.raises(TableReadError):
        read_table(b"", "zones.csv")


def test_rejects_ragged_rows() -> None:
    with pytest.raises(TableReadError):
        read_table(b"zone_id,box_id\nZ1\n", "zones.csv")
