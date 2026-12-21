import json
from pathlib import Path

import pytest

from alds_spreadsheet.reader import TableReadError
from commercial.carton_example import example_preview, example_workbook

ASSETS = Path(__file__).resolve().parents[1] / "web/src/examples"


def test_download_matches_preview() -> None:
    expected = json.loads((ASSETS / "cartons.json").read_text(encoding="utf-8"))
    assert example_preview(example_workbook()) == expected
    assert example_preview((ASSETS / "cartons.xlsx").read_bytes()) == expected
    assert expected[0]["sku"] == "000101"
    assert expected[1]["cartons"] == "2.5"


def test_rejects_other_columns() -> None:
    from alds_spreadsheet.writer import build_workbook

    other = build_workbook([("其他", [["箱型"], ["A"]], ())], widths={"其他": (18,)})
    with pytest.raises(TableReadError, match="外箱示例列"):
        example_preview(other)
