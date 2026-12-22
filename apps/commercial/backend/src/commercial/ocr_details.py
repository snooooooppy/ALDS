"""Read-only PDF routing and evidence-backed candidates for the commercial sandbox."""

import re
import subprocess
from statistics import median

from .catalog import ORDER, Catalog
from .intake import ALIASES, MAX_LINES, carton_total, fields
from .source_validation import CARTONS, IDENTITY

PARSER_VERSION = 2
KEYS = "|".join(sorted([*ORDER, *ALIASES], key=len, reverse=True))
SUMMARY = re.compile(r"^(?:小计|合计|总计|汇总|本页合计|累计)(?:\s|[:：]|$)")


def text_layers(data: bytes, count: int) -> list[tuple[str, bool]]:
    """Poppler form feeds preserve empty pages, including the last scan."""

    def run(*args: str) -> str:
        return subprocess.check_output(
            [*args, "-"], input=data, timeout=10, stderr=subprocess.DEVNULL
        ).decode()

    raw = run("pdftotext", "-layout", "-")
    if len(raw) > 2_000_000:
        raise ValueError("PDF text layer too large")
    text = raw.split("\f")
    if len(text) != count + 1 or text[-1].strip():
        raise ValueError("Incomplete PDF text layer")
    images = set()
    for line in run("pdfimages", "-list").splitlines():
        cols = line.split()
        if len(cols) < 5 or not cols[0].isdigit() or cols[2] != "image":
            continue
        page = int(cols[0])
        if not 1 <= page <= count:
            raise ValueError("Invalid PDF image index")
        if not text[page - 1].strip() or int(cols[3]) * int(cols[4]) >= 40000:
            images.add(page)
    return [(t.strip(), i in images) for i, t in enumerate(text[:-1], 1)]


def grouped(blocks: list[dict]) -> list[list[tuple[float, str, int]]]:
    boxes = []
    for i, b in enumerate(blocks):
        xs, ys = zip(*b["box"], strict=True)
        height = max(1, max(ys) - min(ys))
        boxes.append((median(ys), min(xs), height, b["text"].strip(), i))
    rows: list[list[tuple[float, str, int]]] = []
    center = height = 0.0
    for y, x, h, value, i in sorted(boxes):
        if not rows or abs(y - center) > min(h, height) * 0.55:
            rows.append([])
            center, height = y, h
        rows[-1].append((x, value, i))
    return [sorted(r) for r in rows]


def text_lines(text: str) -> list[list[tuple[float, str, int]]]:
    return [
        [(float(m.start()), m[0].strip(), i) for m in re.finditer(r"\S.*?(?=\s{2,}|$)", line)]
        for i, line in enumerate(text.splitlines())
    ]


def continuation(previous: dict, row: dict) -> bool:
    return bool(
        previous["物料编码"]
        and not previous["数量"]
        and not row["物料编码"]
        and row["数量"]
        and all(not row[k] or row[k] == previous[k] for k in IDENTITY)
        and all(not row[k] or not previous[k] or row[k] == previous[k] for k in ("批号", "单位"))
    )


def parse(page: dict) -> tuple[list[dict], list[str]]:
    lines = grouped(page["blocks"]) if page["blocks"] else text_lines(page["text"])
    common: dict[str, str] = {}
    origins: dict[str, list[int]] = {}
    header: dict[str, float] = {}
    rows: list[dict] = []
    issues = []
    for line in lines:
        if not line:
            continue
        raw = " ".join(t for _, t, _ in line)
        if SUMMARY.match(raw):
            continue
        columns = {ALIASES.get(t, t): x for x, t, _ in line if ALIASES.get(t, t) in ORDER}
        if "物料编码" in columns and "数量" in columns:
            header = columns
            if len(header) != len(line):
                issues.append("表头列不明确")
            continue
        parts = re.split(rf"({KEYS})\s*[:：]", raw)
        values = {}
        indices = [i for _, _, i in line]
        if len(parts) > 1:
            for k, v in zip(parts[1::2], parts[2::2], strict=True):
                key = ALIASES.get(k, k)
                if key in values:
                    issues.append("同一行字段重复")
                values[key] = v.strip()
                if key in IDENTITY:
                    origins[key] = indices
                if k in ("外箱数", "完整外箱数"):
                    values.setdefault("单位", "箱")
        elif header:
            if re.fullmatch(r"第\s*\d+\s*页.*", raw):
                continue
            for x, v, index in line:
                key = min(header, key=lambda k: abs(header[k] - x))
                if key in values:
                    issues.append("列位置不明确")
                    continue
                values[key] = v
                if key in IDENTITY:
                    origins[key] = [index]
        if not values:
            continue
        common.update({k: v for k, v in values.items() if k in IDENTITY})
        if not any(k in values for k in ("物料编码", "数量", "单位", "批号")):
            continue
        row = fields({**common, **values})
        inherited = [i for key in common if key not in values for i in origins[key]]
        evidence = list(dict.fromkeys([*indices, *inherited]))
        if rows and not row["物料编码"] and row["数量"] and not rows[-1]["数量"]:
            if continuation(rows[-1], row):
                rows[-1].update({k: v for k, v in row.items() if v})
                ref = rows[-1]["evidence"][0]
                ref["indices"] = list(dict.fromkeys([*ref["indices"], *evidence]))
                continue
            issues.append("疑似续行信息冲突，已保留为独立明细，请核对")
        rows.append({**row, "evidence": [{"page": page["page"], "indices": evidence}]})
    return rows, issues


def route(number: int, text: str, image: bool) -> dict:
    page = {"page": number, "text": text, "blocks": [], "route": "text"}
    if not text.strip():
        page["route"] = "scan" if image else "empty"
    elif image:
        rows, issues = parse(page)
        if (
            issues
            or not rows
            or any(not all(r[k] for k in ("物料编码", "数量", "单位")) for r in rows)
        ):
            page["route"] = "mixed"
        else:
            page["check_image"] = True
    return page


def details(pages: list[dict], catalog: Catalog) -> tuple[list[dict], list[str]]:
    products = {r["物料编码"] for r in catalog["产品"]}
    sites = {r["Site"] for r in catalog["仓库"]}
    destinations = {(r["客户"], r["完整地址"]) for r in catalog["收货点"]}
    result: list[dict] = []
    warnings: list[str] = []
    for page in pages:
        number = page["page"]
        rows, issues = parse(page)
        if not rows:
            issues.append("未定位明细")
        if page.get("check_image"):
            issues.append("存在图片，请核对文字层是否覆盖全部明细")
        if page["route"] == "mixed":
            issues.append("图文混排，请核对原图与文字层")
        warnings.extend(f"第{number}页 {msg}" for msg in dict.fromkeys(issues))
        for index, row in enumerate(rows):
            if index == 0 and result and result[-1]["evidence"][-1]["page"] == number - 1:
                prev = result[-1]
                if all(row[k] for k in ORDER) and all(row[k] == prev[k] for k in ORDER):
                    prev["evidence"].extend(row["evidence"])
                    warnings.append(f"第{number}页 首行与上页末行重复，须核定实际行数")
                    continue
                if continuation(prev, row):
                    prev.update({k: row[k] for k in ORDER if row[k]})
                    prev["evidence"].extend(row["evidence"])
                    warnings.append(f"第{number}页 疑似跨页续行，请核对")
                    continue
            result.append(row)
            if len(result) > MAX_LINES:
                raise ValueError("Too many details")
    for row in result:
        issues = []
        if row["物料编码"] not in products:
            issues.append("物料未匹配")
        if row["Site"] not in sites:
            issues.append("Site 未匹配")
        if (row["客户"], row["完整地址"]) not in destinations:
            issues.append("收货点未匹配")
        if not row["原单号"] or not row["批号"]:
            issues.append("缺少原单号或批号")
        if row["单位"] not in CARTONS:
            issues.append("请核定完整外箱数" if row["单位"] == "盒" else "单位异常")
        if not re.fullmatch(r"[1-9][0-9]{0,8}", row["数量"]):
            issues.append("数量异常")
        row["issues"] = issues
        row["cartons"] = carton_total(row)
    return result, warnings
