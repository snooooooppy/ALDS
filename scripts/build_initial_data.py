"""校验并同步当前临床主数据与预约单模板，不连接运行中的数据库。"""

import argparse
import csv
import io
from collections import Counter
from pathlib import Path

from openpyxl import load_workbook

from alds.application.initial_data import INITIAL_SOURCES
from alds.application.master_center import COLUMNS
from alds.domain.master import business_key, validate

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "apps/clinical/backend/src/alds/resources"


def build() -> dict[Path, bytes]:
    output = {}
    tables = {}
    sources = {**INITIAL_SOURCES, "zones": "温区字典", "settings": "测算设置"}
    for kind, name in sources.items():
        source = ROOT / "docs/master-data" / f"MasterData - {name}.csv"
        with source.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))
        if kind == "geo" and "是否启用" not in rows[0]:
            for i, row in enumerate(rows):
                row.append("1" if i else "是否启用")
        fields = COLUMNS[kind] if kind != "settings" else {"key": "设置项", "value": "值"}
        if rows[0] != list(fields.values()):
            raise ValueError(f"{source.name} 表头不符")
        records = [dict(zip(fields, row, strict=True)) for row in rows[1:]]
        if kind in INITIAL_SOURCES:
            validate(kind, records)
            tables[kind] = records
            if len({business_key(kind, r) for r in records}) != len(records):
                raise ValueError(f"{source.name} 业务键重复")
        text = io.StringIO()
        csv.writer(text, lineterminator="\n").writerows(rows)
        output[OUTPUT / "initial" / f"{kind}.csv"] = text.getvalue().encode()
    boxes = {business_key("geo", r) for r in tables["geo"] if r["enabled"] == "1"}
    missing = Counter(key for r in tables["quotes"] if (key := business_key("geo", r)) not in boxes)
    report = io.StringIO()
    writer = csv.writer(report, lineterminator="\n")
    writer.writerow(["待补项", "物料编码", "供应商", "箱型", "温区", "受影响报价数"])
    for row in tables["pv"]:
        if any(row[d] in ("", "0") for d in ("length_mm", "width_mm", "height_mm")):
            writer.writerow(["产品尺寸", row["sap_code"], "", "", "", ""])
    for key, count in sorted(missing.items()):
        writer.writerow(["启用的箱型规格", "", *key, count])
    output[ROOT / "docs/data-contracts/主数据初始化核对清单.csv"] = report.getvalue().encode(
        "utf-8-sig"
    )
    template = ROOT / "docs/template/预约单模版.xlsx"
    book = load_workbook(template, read_only=True)
    try:
        if book.sheetnames != ["原订单推荐信息", "供应商预约信息", "箱型数量汇总"] or [
            s.max_column for s in book
        ] != [40, 21, 3]:
            raise ValueError("预约单模板结构不符")
    finally:
        book.close()
    output[OUTPUT / "appointment.xlsx"] = template.read_bytes()
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    check = parser.parse_args().check
    for path, data in build().items():
        if check:
            if not path.exists() or path.read_bytes() != data:
                raise SystemExit(f"请重新生成 {path.relative_to(ROOT)}")
        else:
            path.write_bytes(data)


if __name__ == "__main__":
    main()
