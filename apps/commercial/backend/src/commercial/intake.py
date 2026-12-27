"""Read local source files. Keep the original bytes and location even on uncertain matches."""

import io
import json
import re
import subprocess
import tempfile
import zipfile
from collections.abc import Mapping
from pathlib import Path

from fastapi import HTTPException
from openpyxl import load_workbook

from alds_spreadsheet.writer import build_workbook

from .catalog import ORDER, Row, is_summary, require

MAX_LINES = 1000
MAX_PAGES = 20
IDENTITY = ("Site", "原单号", "客户", "完整地址")
ALIASES = {
    "来源 Site": "Site",
    "订单号": "原单号",
    "公司": "客户",
    "地址": "完整地址",
    "客户名称": "客户",
    "SKU": "物料编码",
    "完整外箱数": "数量",
    "外箱数": "数量",
}


KEYS = "|".join(sorted([*ORDER, *ALIASES], key=len, reverse=True))
SUMMARY = re.compile(
    r"^(?:小计|合计|总计|汇总|本页合计|累计)(?:\s|[:：]|$|(?:数量|(?:完整)?外箱数)\s*[:：])"
)


def template(sample: bool) -> bytes:
    rows = [ORDER]
    if sample:
        rows.extend(
            [
                ["A", "001", "L01", "示例客户甲", "苏州市示例路1号", "DEMO-01", "4", "箱"],
                ["B", "001", "L02", "示例客户乙", "南京市示例路2号", "DEMO-01", "164", "盒"],
            ]
        )
    return build_workbook(
        [("发运明细", rows, (1, 2, 3, 6))], widths={"发运明细": (14, 20, 18, 25, 44, 20, 14, 12)}
    )


def fields(raw: Mapping[str, object]) -> Row:
    row = {ALIASES.get(k, k): str(v if v is not None else "").strip() for k, v in raw.items()}
    if ("完整外箱数" in raw or "外箱数" in raw) and "单位" not in row:
        row["单位"] = "箱"
    return {k: row.get(k, "") for k in ORDER}


def excel(data: bytes) -> list[Row]:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        require(sum(f.file_size for f in archive.infolist()) <= 40 * 1024**2, "工作簿解压后过大")
    book = load_workbook(io.BytesIO(data), read_only=True, data_only=False)
    try:
        require(len(book.worksheets) == 1, "请将待导入明细单独保存为一张工作表")
        sheet = book.worksheets[0]
        sheet.reset_dimensions()
        rows = sheet.iter_rows(values_only=True)
        headers = [str(x or "").strip() for x in next(rows)]
        keys = [ALIASES.get(k, k) for k in headers]
        require(
            0 < len(keys) <= 80 and len(keys) == len(set(keys)) and "物料编码" in keys,
            "请检查模板的物料编码、重复列或列数",
        )
        result = []
        for n, values in enumerate(rows, 2):
            require(n <= 10001 and len(values) <= len(headers), "存在无表头的列或行号超限")
            if not any(v is not None for v in values):
                continue
            raw = dict(zip(headers, values, strict=False))
            result.append(
                {
                    **fields(raw),
                    "位置": f"{sheet.title} 第{n}行",
                    "原文": json.dumps(raw, ensure_ascii=False, default=str),
                }
            )
            require(len(result) <= MAX_LINES, "单批最多 1000 行")
        return result
    finally:
        book.close()


def run(*args: str) -> str:
    try:
        return subprocess.run(args, check=True, capture_output=True, timeout=25).stdout.decode()
    except FileNotFoundError as exc:
        raise HTTPException(503, "缺少 PDF 识别组件，请使用 Docker 版或导入 OCR JSON") from exc
    except (subprocess.SubprocessError, UnicodeError) as exc:
        raise HTTPException(422, "PDF 识别失败或超时，请分拆文件或使用 OCR JSON") from exc


def pdf(data: bytes) -> list[Row]:
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "order.pdf"
        path.write_bytes(data)
        count = int(re.findall(r"Pages:\s+(\d+)", run("pdfinfo", str(path)))[0])
        require(0 < count <= MAX_PAGES, "PDF 限 20 页")
        result = []
        for i in range(1, count + 1):
            page = str(i)
            raw = run("pdftotext", "-layout", "-f", page, "-l", page, str(path), "-").strip()
            require(bool(raw), "扫描页需要新版 OCR，请在启用识别的工作区导入 PDF")
            result.extend(page_rows(raw, i))
        return result


def continuation(previous: Row, row: Row) -> bool:
    return bool(
        previous.get("物料编码")
        and not previous.get("数量")
        and not row.get("物料编码")
        and row.get("数量")
        and all(not row.get(k) or row[k] == previous.get(k) for k in IDENTITY)
        and all(
            not row.get(k) or not previous.get(k) or row[k] == previous[k] for k in ("批号", "单位")
        )
    )


def page_rows(text: str, page: int) -> list[Row]:
    # One row per labelled material line. Keep all page text for nonstandard layouts.
    matches = []
    common: Row = {}
    for n, line in enumerate(text.splitlines(), 1):
        if SUMMARY.match(line.lstrip()):
            continue
        parts = re.split(rf"({KEYS})\s*[:：]", line)
        labels = [ALIASES.get(k, k) for k in parts[1::2]]
        if len(labels) != len(set(labels)):
            matches.append({**common, "位置": f"第{page}页 第{n}行"})
            continue
        raw = dict(zip(parts[1::2], parts[2::2], strict=True))
        found = {k: v for k, v in fields(raw).items() if v}
        if "物料编码" not in found and "数量" not in found:
            common.update(found)
            continue
        row = {**common, **found}
        if matches and continuation(matches[-1], row):
            matches[-1].update(row)
        else:
            matches.append({**row, "位置": f"第{page}页 第{n}行"})
    if not matches:
        matches = [{**common, "位置": f"第{page}页"}]
    return [
        {**fields(row), "位置": row["位置"], "原文": text or "未识别文字，请查看原 PDF"}
        for row in matches
    ]


def carton_total(row: Row) -> str:
    if row.get("单位") in ("箱", "外箱", "完整外箱") and re.fullmatch(
        r"[1-9][0-9]{0,8}", row.get("数量", "")
    ):
        return row["数量"]
    return ""


def source_total(original: Row) -> str:
    """Use only the stored source, including pre-UAT drafts with no parsed total."""
    if "合计箱数" in original:
        return original["合计箱数"]
    raw = original["原文"]
    if original["文件"].lower().endswith(".pdf"):
        page = re.match(r"第([0-9]+)页", original["位置"])
        if page:
            for item in page_rows(raw, int(page[1])):
                if item["位置"] == original["位置"]:
                    return carton_total(item)
        return ""
    return carton_total(fields(json.loads(raw)))


def decode(name: str, data: bytes) -> list[Row]:
    try:
        ext = Path(name).suffix.lower()
        if ext == ".xlsx":
            rows = excel(data)
        elif ext == ".pdf":
            rows = pdf(data)
        elif ext == ".json":
            parsed = json.loads(data)
            require(isinstance(parsed, list), "OCR JSON 须为明细数组")
            rows = []
            for n, item in enumerate(parsed, 1):
                require(
                    isinstance(item, dict)
                    and re.fullmatch(r"[1-9][0-9]*", str(item.get("页码", ""))),
                    "OCR 行必须含页码",
                )
                rows.append(
                    {
                        **fields(item),
                        "位置": f"第{item['页码']}页 第{item.get('行号', n)}行",
                        "原文": json.dumps(item, ensure_ascii=False),
                    }
                )
        else:
            raise HTTPException(422, "仅支持 XLSX、PDF 或 OCR JSON")
        require(
            0 < len(rows) <= MAX_LINES and sum(len(r["原文"]) for r in rows) < 2000000,
            "文件为空或明细过多，请分批导入",
        )
        for row in rows:
            if is_summary(row["物料编码"]):
                row["合计箱数"] = carton_total(row)
                row["数量"] = ""
                row["提示"] = "合计数量不可直接使用，请按原单逐项填写物料和完整外箱数。"
        return rows
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(422, "文件格式异常，无法读取明细") from exc
