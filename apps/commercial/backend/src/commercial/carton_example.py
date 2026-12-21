"""Build the synthetic workbook and its static preview for the commercial workbench."""

import json
from pathlib import Path

from alds_spreadsheet.reader import ReadLimits, TableReadError, read_table
from alds_spreadsheet.writer import build_workbook

SHEET = "完整外箱示例"
COLUMNS = {
    "order": "原单号",
    "site": "来源 Site",
    "city": "目的城市",
    "sku": "物料编码",
    "cartons": "完整外箱数",
}
# A fractional quantity is intentional. The operator must check the source.
EXAMPLE: list[list[str | int]] = [
    ["DEMO-01", "A", "苏州", "000101", 12],
    ["DEMO-02", "B", "南京", "000102", "2.5"],
    ["DEMO-03", "A", "无锡", "000103", 8],
]


def example_workbook() -> bytes:
    return build_workbook(
        [(SHEET, [list(COLUMNS.values()), *EXAMPLE], (1, 2, 4))],
        widths={SHEET: (18, 16, 18, 18, 18)},
    )


def example_preview(data: bytes) -> list[dict[str, str]]:
    table = read_table(data, "cartons.xlsx", ReadLimits(20, 100, 1024 * 1024))
    if table.headers != tuple(COLUMNS.values()):
        raise TableReadError("外箱示例列与预览不匹配")
    return [dict(zip(COLUMNS, row, strict=True)) for row in table.rows]


if __name__ == "__main__":
    directory = Path(__file__).resolve().parents[3] / "web/src/examples"
    directory.mkdir(parents=True, exist_ok=True)
    workbook = example_workbook()
    (directory / "cartons.xlsx").write_bytes(workbook)
    (directory / "cartons.json").write_text(
        json.dumps(example_preview(workbook), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
