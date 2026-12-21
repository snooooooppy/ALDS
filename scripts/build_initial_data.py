"""从 docs/template 生成随应用发布的 CSV 和业务核对清单。使用 --check 可只读校验。"""

import argparse
import csv
from collections import defaultdict
from decimal import Decimal
from io import StringIO
from pathlib import Path

from openpyxl import load_workbook

from alds.application.initial_data import INITIAL_SOURCES
from alds.domain.master import ALIASES, FIELDS, business_key, normalized_row, validate

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "apps/clinical/backend/src/alds/resources/initial"
REPORT = ROOT / "docs/data-contracts/主数据初始化核对清单.csv"

type Row = dict[str, str]
type Entry = tuple[Row, list[int]]
type Issue = tuple[str, str, list[int], str, str]


def _line_numbers(lines: list[int]) -> str:
    numbers = sorted(lines)
    start = end = numbers[0]
    groups: list[str] = []
    for n in numbers[1:]:
        if n != end + 1:
            groups.append(str(start) if start == end else f"{start}–{end}")
            start = n
        end = n
    groups.append(str(start) if start == end else f"{start}–{end}")
    if len(groups) > 5:
        return f"{numbers[0]}–{numbers[-1]}（非连续，按涉及对象和核对项筛选）"
    return "、".join(groups)


def _read_sheet(source: str) -> list[list[str]]:
    # 保留工作表中的空白行占位，清单中的行号须对应 Excel 原始行号。
    workbook = load_workbook(ROOT / "docs/template" / source, read_only=True, data_only=True)
    try:
        return [
            ["" if v is None else str(v).strip() for v in values]
            for values in workbook.worksheets[0].iter_rows(values_only=True)
        ]
    finally:
        workbook.close()


def _merge(kind: str, previous: Row, row: Row) -> Row:
    if previous == row:
        return previous
    # 只接受完整记录覆盖同一物料的空值，不能拼接两组不同的尺寸。
    if kind == "pv":
        for partial, complete in ((row, previous), (previous, row)):
            if all(not v or v == complete[k] for k, v in partial.items()):
                return complete
    key = " / ".join(business_key(kind, row))
    raise ValueError(f"{INITIAL_SOURCES[kind]} 同一业务键存在冲突，请先核实 {key}")


def _read(kind: str, issues: list[Issue]) -> list[Entry]:
    source = INITIAL_SOURCES[kind]
    headers, *sheet = _read_sheet(source)
    labels = {label: field for field, label in FIELDS[kind].items()}
    labels.update(ALIASES.get(kind, {}))
    columns = [labels.get(label, "") for label in headers]
    missing = set(FIELDS[kind]).difference(columns)
    if missing or "" in columns or len(columns) != len(set(columns)):
        raise ValueError(f"{source} 表头不符，请核对 {headers}")

    rows: dict[tuple[str, ...], Entry] = {}
    mappings: dict[tuple[str, str, str], list[int]] = defaultdict(list)
    for line, values in enumerate(sheet, start=2):
        if not any(values):
            continue
        raw = dict(zip(columns, values, strict=True))
        row = normalized_row(kind, raw)
        key = business_key(kind, row)
        for field in ("supplier_id", "temperature"):
            if raw.get(field) != row.get(field):
                mappings[FIELDS[kind][field], raw[field], row[field]].append(line)
        if key in rows:
            previous, lines = rows[key]
            rows[key] = _merge(kind, previous, row), [*lines, line]
        else:
            rows[key] = row, [line]
    if not rows:
        raise ValueError(f"{source} 没有数据行")
    for key, (_, lines) in rows.items():
        if len(lines) > 1:
            issues.append(
                ("已合并", source, lines, " / ".join(key), "重复记录，保留内容完整的一条")
            )
    for (label, old, new), lines in mappings.items():
        issues.append(("已规范", source, lines, f"{label} / {old}", f"已统一为“{new}”"))
    pending = {key for key, (row, _) in rows.items() if row.get("duration_hours") == ""}
    validate(kind, [row for row, _ in rows.values()], pending_durations=pending)
    return list(rows.values())


def _issues(data: dict[str, list[Entry]]) -> list[Issue]:
    issues: list[Issue] = []
    pv, geo, quotes = (INITIAL_SOURCES[k] for k in ("pv", "geo", "quotes"))
    for row, lines in data["pv"]:
        if any(not Decimal(row[k] or "0") for k in ("length_mm", "width_mm", "height_mm")):
            product = f"{row['sap_code']} / {row['name']}"
            issues.append(("缺产品尺寸", pv, lines, product, "请补齐最小包装长、宽、高（mm）"))

    boxes = set()
    for row, lines in data["geo"]:
        key = business_key("geo", row)
        boxes.add(key)
        if any(not Decimal(row[k] or "0") for k in ("inner_l_mm", "inner_w_mm", "inner_h_mm")):
            issues.append(("缺箱型尺寸", geo, lines, " / ".join(key), "请补充有效内尺寸（mm）"))

    missing_boxes: dict[tuple[str, ...], list[int]] = defaultdict(list)
    missing_times: dict[tuple[str, ...], list[int]] = defaultdict(list)
    precise: dict[str, list[int]] = defaultdict(list)
    for row, lines in data["quotes"]:
        key = business_key("geo", row)
        if key not in boxes:
            missing_boxes[key].extend(lines)
        if not row["duration_hours"]:
            missing_times[row["supplier_id"], row["origin_city"], row["dest_city"]].extend(lines)
        if len(row["unit_price"].partition(".")[2]) > 2:
            precise[row["temperature"]].extend(lines)
    for key, lines in missing_boxes.items():
        issues.append(
            ("缺关联箱型", quotes, lines, " / ".join(key), "请补充该温区的箱型有效内尺寸")
        )
    for key, lines in missing_times.items():
        issues.append(("缺线路时效", quotes, lines, " / ".join(key), "请逐条核实并补充时效（h）"))
    for zone, lines in precise.items():
        issues.append(("确认计价精度", quotes, lines, zone, "原价超过两位小数，初始化保留原始精度"))
    return issues


def build() -> dict[Path, str]:
    notes: list[Issue] = []
    data = {kind: _read(kind, notes) for kind in INITIAL_SOURCES}
    files = {}
    for kind, rows in data.items():
        output = StringIO()
        writer = csv.DictWriter(output, fieldnames=list(FIELDS[kind]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(row for row, _ in rows)
        files[OUTPUT / f"{kind}.csv"] = output.getvalue()
    report = StringIO()
    csv_report = csv.writer(report, lineterminator="\n")
    csv_report.writerow(
        ["核对项", "来源文件", "源 Excel 行号", "涉及对象", "涉及原始行数（可重叠）", "处理说明"]
    )
    for issue, source, lines, subject, note in _issues(data) + notes:
        csv_report.writerow([issue, source, _line_numbers(lines), subject, len(lines), note])
    files[REPORT] = "\ufeff" + report.getvalue()  # 便于 Excel 直接打开
    return files


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="仅检查生成结果是否与模板一致")
    args = parser.parse_args()
    for path, content in build().items():
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != content:
                raise SystemExit(f"请重新生成 {path.relative_to(ROOT)}")
        else:
            path.write_text(content, encoding="utf-8", newline="")


if __name__ == "__main__":
    main()
