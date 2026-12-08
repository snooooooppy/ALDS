# -*- coding: utf-8 -*-
"""公共层：统一报价模板列定义 + 纯标准库 CSV/XLSX 读写。

不依赖任何第三方库，保证本地离线可运行、便于后续打包 exe。
"""
from __future__ import annotations

import csv
import datetime as _dt
import re
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape
import xml.etree.ElementTree as ET

# openpyxl 为可选增强：可用时用于生成/读取更规范的 xlsx（含样式、下拉校验、
# Excel 日期格式等），不可用时自动回退到本文件的纯标准库实现。
# 领域层与引擎运行本身不依赖它，便于打包成零依赖 exe。
try:
    import openpyxl as _openpyxl
    HAS_OPENPYXL = True
except Exception:
    _openpyxl = None
    HAS_OPENPYXL = False

# ---------------------------------------------------------------------------
# 统一报价模板：所有供应商共用同一份，列名 / 顺序 / 含义完全一致。
# 新增供应商 = 新增数据行，或新增一个同样表头的文件，不改模板结构。
# v5：本 22 列英文常量降级为「通道 S 自检基准夹具」，值不动；工作台对外一律改用 v5_schema 的 12 列中文真源。
# ---------------------------------------------------------------------------
TEMPLATE_COLUMNS = [
    "supplier_id",            # 供应商编码，必填
    "supplier_name",          # 供应商名称，必填
    "quote_version",          # 报价版本号，必填
    "effective_from",         # 生效日 YYYY-MM-DD，必填
    "effective_to",           # 失效日，可空（空=长期有效）
    "currency",               # 币种，必填
    "tax_included",           # 是否含税：Y / N / UNKNOWN 三态，必填
    "price_type",             # per_band=体积档单价 / surcharge=分项
    "price_zone_group_id",    # 报价温区组 ID，per_band 必填
    "price_zone_group_name",  # 报价温区组名（原文）
    "group_zones",            # 组内业务温区，逐温区用 | 分隔（B2 关键列）
    "volume_band_id",         # 体积档 ID，per_band 必填，各家可自定义
    "band_label",             # 档位标签，如 0-15L
    "min_l",                  # 档位下限（L）
    "max_l",                  # 档位上限（L）
    "origin_city",            # 始发城市，标准名，必填
    "dest_city",              # 目的城市，标准名，必填
    "unit_price",             # 单价（元/箱），Decimal，必填，禁止文本占位
    "lead_time_h",            # 时效（小时），可空
    "surcharge_type",         # 分项类型，仅 price_type=surcharge 时填
    "source_ref",             # 原始出处，可空
    "remark",                 # 备注，可空
]

_NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_NS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_NS_PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
_CT = "http://schemas.openxmlformats.org/package/2006/content-types"
_OO = "application/vnd.openxmlformats-officedocument.spreadsheetml"

_STYLES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    f'<styleSheet xmlns="{_NS_MAIN}">'
    '<fonts count="1"><font><sz val="11"/><name val="Microsoft YaHei"/></font></fonts>'
    '<fills count="2"><fill><patternFill patternType="none"/></fill>'
    '<fill><patternFill patternType="gray125"/></fill></fills>'
    '<borders count="1"><border/></borders>'
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
    '<cellXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/></cellXfs>'
    '</styleSheet>'
)


def write_csv(path, rows, header=None, bom=True):
    """写 CSV。默认 utf-8-sig，Excel 直接打开中文不乱码。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig" if bom else "utf-8", newline="") as f:
        w = csv.writer(f)
        if header is not None:
            w.writerow(header)
        w.writerows(rows)
    return path


def read_csv_rows(path):
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        return [list(r) for r in csv.reader(f)]


def _col_letter(n):
    s = ""
    while n > 0:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _col_index(letters):
    n = 0
    for ch in letters:
        n = n * 26 + (ord(ch) - 64)
    return n


def _sheet_xml(rows):
    out = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        f'<worksheet xmlns="{_NS_MAIN}"><sheetData>',
    ]
    for i, row in enumerate(rows, 1):
        out.append(f'<row r="{i}">')
        for j, v in enumerate(row, 1):
            if v is None:
                continue
            s = str(v)
            if s == "":
                continue
            ref = f"{_col_letter(j)}{i}"
            if re.fullmatch(r"-?\d+(?:\.\d+)?", s):
                out.append(f'<c r="{ref}"><v>{s}</v></c>')
            else:
                out.append(
                    f'<c r="{ref}" t="inlineStr"><is>'
                    f'<t xml:space="preserve">{escape(s)}</t></is></c>'
                )
        out.append("</row>")
    out.append("</sheetData></worksheet>")
    return "".join(out)


def write_xlsx(path, sheets, text_columns=None, merge_cols=None):
    """生成可下载的 .xlsx。sheets = [(名称, 二维行数据), ...]。

    text_columns: {sheet名: [列号]}，这些列强制文本，防止前导零丢失。
    merge_cols: {sheet名: [列号]}，相邻行同值且非空时纵向合并（预约单用）。
    openpyxl 可用时生成规范工作簿；否则回退纯标准库实现（无合并单元格）。
    """
    text_columns = text_columns or {}
    merge_cols = merge_cols or {}
    if HAS_OPENPYXL:
        from openpyxl.styles import Font, PatternFill, Alignment
        from openpyxl.worksheet.datavalidation import DataValidation
        wb = _openpyxl.Workbook()
        wb.remove(wb.active)
        for name, rows in sheets:
            ws = wb.create_sheet(name)
            text_cols = set(text_columns.get(name, []))
            for r in rows:
                ws.append(["" if v is None else (str(v) if j in text_cols else _xl_value(v))
                           for j, v in enumerate(r, 1)])
            # 预约单：同一订单的订单级字段纵向合并，品规级字段不合并。
            for col in merge_cols.get(name, []):
                start = 2
                while start <= ws.max_row:
                    end = start
                    value = ws.cell(start, col).value
                    while end + 1 <= ws.max_row and value not in (None, "") and ws.cell(end + 1, col).value == value:
                        end += 1
                    if end > start:
                        ws.merge_cells(start_row=start, start_column=col, end_row=end, end_column=col)
                        ws.cell(start, col).alignment = Alignment(vertical="center", wrap_text=True)
                    start = end + 1
            for c in ws[1]:
                c.font = Font(name="Microsoft YaHei", bold=True, size=11, color="FFFFFF")
                c.fill = PatternFill("solid", fgColor="2F5597")
                c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            ws.freeze_panes = "A2"
            ws.row_dimensions[1].height = 30
            for col in ws.columns:
                width = max((len(str(c.value or "")) for c in col), default=8)
                ws.column_dimensions[col[0].column_letter].width = min(max(width + 2, 10), 46)
            if name == "报价模板":
                _add_template_validations(ws, DataValidation)
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        wb.save(path)
        return path
    return _write_xlsx_stdlib(path, sheets)


def _xl_value(v):
    """数字串转成数字单元格，其余保留文本（避免模板序号/单价被写成文本）。"""
    s = str(v)
    if re.fullmatch(r"-?\d+", s) and len(s) < 15:
        return int(s)
    if re.fullmatch(r"-?\d+\.\d+", s):
        return float(s)
    return s


def _add_template_validations(ws, DataValidation):
    cols = {c.value: c.column_letter for c in ws[1]}
    dv_map = {
        "tax_included": '"Y,N,UNKNOWN"',
        "price_type": '"per_band,surcharge"',
        "currency": '"CNY,USD,EUR"',
        "price_zone_group_id": '"G1,G2,G3"',
    }
    for key, formula in dv_map.items():
        if key not in cols:
            continue
        dv = DataValidation(type="list", formula1=formula, allow_blank=False)
        dv.error = "请从下拉列表中选择"
        dv.errorTitle = "取值不合法"
        dv.showErrorMessage = True
        ws.add_data_validation(dv)
        dv.add(f"{cols[key]}2:{cols[key]}2000")


def _write_xlsx_stdlib(path, sheets):
    """纯标准库回退实现（无 openpyxl 时）。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    n = len(sheets)

    ct = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        f'<Types xmlns="{_CT}">',
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
        '<Default Extension="xml" ContentType="application/xml"/>',
        f'<Override PartName="/xl/workbook.xml" ContentType="{_OO}.sheet.main+xml"/>',
    ]
    for i in range(1, n + 1):
        ct.append(
            f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
            f'ContentType="{_OO}.worksheet+xml"/>'
        )
    ct.append(f'<Override PartName="/xl/styles.xml" ContentType="{_OO}.styles+xml"/>')
    ct.append("</Types>")

    wb_sheets = "".join(
        f'<sheet name="{escape(name)}" sheetId="{i}" r:id="rId{i}"/>'
        for i, (name, _) in enumerate(sheets, 1)
    )
    workbook = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<workbook xmlns="{_NS_MAIN}" xmlns:r="{_NS_REL}">'
        f"<sheets>{wb_sheets}</sheets></workbook>"
    )
    rels = "".join(
        f'<Relationship Id="rId{i}" Type="{_NS_REL}/worksheet" '
        f'Target="worksheets/sheet{i}.xml"/>'
        for i in range(1, n + 1)
    )
    wb_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{_NS_PKG}">{rels}'
        f'<Relationship Id="rId{n + 1}" Type="{_NS_REL}/styles" Target="styles.xml"/>'
        "</Relationships>"
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{_NS_PKG}">'
        f'<Relationship Id="rId1" Type="{_NS_REL}/officeDocument" '
        'Target="xl/workbook.xml"/></Relationships>'
    )

    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "".join(ct))
        z.writestr("_rels/.rels", root_rels)
        z.writestr("xl/workbook.xml", workbook)
        z.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        z.writestr("xl/styles.xml", _STYLES)
        for i, (_, rows) in enumerate(sheets, 1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", _sheet_xml(rows))
    return path


def read_xlsx_rows(path):
    """读 xlsx 全部 sheet，返回 [[sheet1 rows], [sheet2 rows], ...]。

    支持 inlineStr / sharedStrings / 数值 / str，覆盖本工具自生成的模板，
    以及 Excel 另存后的常见形态。
    """
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        shared = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root.findall(f"{{{_NS_MAIN}}}si"):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{_NS_MAIN}}}t")))
        sheet_names = sorted(
            [n for n in names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)],
            key=lambda s: int(re.search(r"sheet(\d+)", s).group(1)),
        )
        result = []
        for nm in sheet_names:
            root = ET.fromstring(z.read(nm))
            rows = []
            for row in root.iter(f"{{{_NS_MAIN}}}row"):
                cells = {}
                for c in row.findall(f"{{{_NS_MAIN}}}c"):
                    m = re.match(r"([A-Z]+)", c.get("r", ""))
                    col = _col_index(m.group(1)) if m else len(cells) + 1
                    t = c.get("t")
                    v = c.find(f"{{{_NS_MAIN}}}v")
                    if t == "inlineStr":
                        isn = c.find(f"{{{_NS_MAIN}}}is")
                        val = (
                            "".join(x.text or "" for x in isn.iter(f"{{{_NS_MAIN}}}t"))
                            if isn is not None else ""
                        )
                    elif t == "s":
                        idx = int(v.text) if v is not None and v.text else -1
                        val = shared[idx] if 0 <= idx < len(shared) else ""
                    else:
                        val = (v.text or "") if v is not None else ""
                    cells[col] = val
                rows.append([cells.get(i, "") for i in range(1, max(cells) + 1)] if cells else [])
            result.append(rows)
        return result


def read_table(path):
    """读一张表为 list[dict]，第一行为表头；支持 .csv / .xlsx。

    xlsx 优先用 openpyxl（能正确还原 Excel 日期、数字、公式结果单元格），
    否则回退到纯标准库解析。
    """
    p = Path(path)
    if p.suffix.lower() == ".csv":
        rows = read_csv_rows(p)
    elif p.suffix.lower() == ".xlsx":
        if HAS_OPENPYXL:
            wb = _openpyxl.load_workbook(p, data_only=True, read_only=True)
            ws = wb.worksheets[0]
            rows = [[_cell_text(c) for c in row] for row in ws.iter_rows(values_only=True)]
            wb.close()
        else:
            sheets = read_xlsx_rows(p)
            rows = sheets[0] if sheets else []
    else:
        raise ValueError(f"不支持的文件类型: {p.name}")
    rows = [r for r in rows if any(str(x).strip() for x in r)]
    if not rows:
        return []
    header = [str(x).strip() for x in rows[0]]
    out = []
    for r in rows[1:]:
        out.append({
            k: (str(r[i]).strip() if i < len(r) and r[i] is not None else "")
            for i, k in enumerate(header)
        })
    return out


def _cell_text(v):
    if v is None:
        return ""
    if isinstance(v, (_dt.datetime, _dt.date)):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)
