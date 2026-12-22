"""Commercial master sheets. Preview a merge without writing any data."""

from io import BytesIO
from zipfile import ZipFile

from fastapi import HTTPException
from openpyxl import Workbook, load_workbook

from .batches import Masters
from .catalog import COLUMNS, Catalog, normalize, require
from .master_guide import FIELDS, GUIDE

MAX_BYTES = 12 * 1024**2
MAX_ROWS = 10000


def template() -> bytes:
    book = Workbook(write_only=True)
    guide = book.create_sheet("填写指南")
    guide.append(["业务场景", "填写方法"])
    for line in GUIDE:
        guide.append(line)
    fields = book.create_sheet("字段说明")
    fields.append(["数据表", "字段名", "填写要求", "格式", "示例值", "业务作用与填写规则"])
    for (kind, key), description in FIELDS.items():
        fields.append([kind, key, *description])
    for kind in ("产品", "仓库", "收货点", "托盘", "车辆", "供应商", "报价", "温控箱", "时效"):
        book.create_sheet(kind).append(COLUMNS[kind])
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()


def read_rows(data: bytes) -> tuple[Catalog, dict[tuple[str, str], int]]:
    with ZipFile(BytesIO(data)) as archive:
        require(sum(f.file_size for f in archive.infolist()) <= 40 * 1024**2, "工作簿解压后过大")
        require(not any(f.endswith("vbaProject.bin") for f in archive.namelist()), "不支持宏")
    book = load_workbook(BytesIO(data), read_only=True, keep_links=False)
    incoming: Catalog = {}
    locations: dict[tuple[str, str], int] = {}
    try:
        for sheet in book.worksheets:
            kind = sheet.title
            if kind in ("填写指南", "字段说明"):
                continue
            require(kind in COLUMNS, f"无法识别工作表「{kind}」，请使用主数据模板")
            cols = COLUMNS[kind]
            sheet.reset_dimensions()
            rows = sheet.iter_rows()
            headers = [str(c.value or "").strip() for c in next(rows, ())]
            while headers and not headers[-1]:
                headers.pop()
            require(
                sorted(headers) == sorted(cols),
                f"{kind}第1行表头不匹配，请保留模板全部字段且不要重复",
            )
            for number, cells in enumerate(rows, 2):
                require(number <= MAX_ROWS + 1, f"{kind}超过 {MAX_ROWS} 行")
                if all(c.value is None for c in cells):
                    continue
                prefix = f"{kind}第{number}行 "
                row = {}
                for index, cell in enumerate(cells):
                    if cell.value is None:
                        continue
                    require(index < len(headers), prefix + "存在无表头的数据")
                    key = headers[index]
                    require(
                        cell.data_type in ("s", "inlineStr", "n"),
                        prefix + key + "请填文本或数字，不支持公式、日期或错误值",
                    )
                    value = cell.value
                    if isinstance(value, float) and value.is_integer():
                        value = int(value)
                    row[key] = str(value).strip()
                if not any(row.values()):
                    continue
                code = row.get(cols[0], "")
                require(code, prefix + "请填写" + cols[0])
                require((kind, code) not in locations, prefix + cols[0] + "重复")
                locations[kind, code] = number
                require(len(locations) <= MAX_ROWS, f"每次最多导入 {MAX_ROWS} 条记录")
                incoming.setdefault(kind, []).append(row)
        require(locations, "没有可导入的主数据，请从数据表第 2 行填写")
        return incoming, locations
    finally:
        book.close()


def preview(data: bytes, current: Masters) -> dict:
    try:
        incoming, locations = read_rows(data)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(422, "无法读取工作簿，请使用未加密的 .xlsx 主数据模板") from exc
    merged = current.tables.copy()
    changes = {}
    for kind, rows in incoming.items():
        key = COLUMNS[kind][0]
        indexed = {row[key]: row for row in merged[kind]}
        added = sum(row[key] not in indexed for row in rows)
        indexed.update((row[key], row) for row in rows)
        merged[kind] = list(indexed.values())
        changes[kind] = {"added": added, "matched": len(rows) - added}
    return dict(tables=normalize(merged, locations), changes=changes)
