# -*- coding: utf-8 -*-
"""箱型推荐工作台 · 本地离线服务（v6）。

原始订单每次上传/在线编辑（35 列全列可编辑）；四类配套数据持久化记忆；
算法复用原领域层（boxrec / volume_sim / run_volume_sim 冻结，仅 load_all 的
quotes 入口有最小适配）。α 为参数页批级统一值，注入通道 W 的 geo_rows；
领域层 T 相关符号与后端固定 0.50 快照字段一律不删不改。
"""
from __future__ import annotations

import base64
import copy
import json
import re
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from dataclasses import asdict, replace
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import boxrec as B
import run_volume_sim as R
import volume_sim as V
import v5_schema as SCH
import v5_adapter as ADP
import workbench_blocks as BL
import workbench_cost as CC
import workbench_data as D
import workbench_export as E
import workbench_samples as SM
from common import read_csv_rows, read_table, read_xlsx_rows, write_xlsx

# 源码运行：资源与可写目录都在脚本旁边。
# PyInstaller 免安装 exe：资源（data/html/空白模板）在临时解包目录 _MEIPASS，
# 上传数据/生成的模板必须落在 exe 旁边，否则关掉程序就丢。
def _resource_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent


def _writable_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return _resource_root()


ROOT = _resource_root()      # 只读资源：data/、workbench.html、空白模板
BASE = _writable_root()      # 可写目录：uploads/、templates/、导出产物
DATA = ROOT / "data"
QUOTES_SAMPLE = DATA / "quotes_v2"
UPLOADS = BASE / "uploads"
TEMPLATES = BASE / "templates"
HTML = ROOT / "workbench.html"
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
SERVER_VERSION = 6

# ---------------------------------------------------------------------------
# v7 R2：三家示例报价的可见性开关。
# 「清除」是**内存隐藏标记**（文件不删、不写 data/**、不写 uploads/），
# 刷新页面仍保持；「清空本模块」才走 /api/reset 恢复内置示例。
# ---------------------------------------------------------------------------
EXAMPLE_QUOTES = {"loaded": False, "excluded": set()}

# 四类配套数据的对外列定义一律取 v5_schema 单一真源（12 / 8 / 10 / 5 列中文）。
DATASETS = {
    "quotes": {"label": "供应商报价", "multi": True, "expected": SCH.EXPECTED_CN["quotes"],
               "template": "供应商报价模板.xlsx", "sample": "data/quotes_v2/", "sheet": "报价模板",
               "desc": "12 列中文报价模板；可一次选择多家供应商文件，整类替换。"
                       "费率五键齐全，历史高级字段已停用。"},
    "geo": {"label": "箱型规格", "multi": False, "expected": SCH.EXPECTED_CN["geo"],
            "template": "箱型规格模板.xlsx", "sample": "data/箱型几何规格.csv", "sheet": "箱型规格",
            "desc": "8 列中文：供应商箱型、标称容积与箱内尺寸。"
                    "容积折减系数已在参数设置页统一设置，本卡片不再提供系数入口。"
                    "有效容积由系统按 α 计算，预览只读显示。"},
    "pv": {"label": "产品体积主数据", "multi": False, "expected": SCH.EXPECTED_CN["pv"],
           "template": "产品体积主数据模板.xlsx", "sample": "data/产品体积主数据.csv",
           "sheet": "产品体积主数据",
           "desc": "10 列中文：按药物SAP编码维护单件体积与尺寸体积。"},
    "cap": {"label": "产品&箱型适配矩阵", "multi": False, "expected": SCH.EXPECTED_CN["cap"],
            "template": "产品箱型适配矩阵模板.xlsx", "sample": "data/分配模拟容量矩阵.csv",
            "sheet": "适配矩阵",
            "desc": "5 列中文参考数据（供应商×箱型×产品）。无数据不阻断模拟："
                    "未命中按「有效容积÷单件体积」几何推导并标注容量来源。"},
}
ORDER_META = {"label": "待分析订单信息", "expected": D.ORDER_COLUMNS,
              "template": "待分析订单信息模板.xlsx", "sheet": "订单上传模板",
              "desc": "每次分析前上传；35 列全展示、全列可在网页编辑。"
                      "Backup 已拆为「Backup收货人 / Backup联系方式」两个独立列。"}
COLUMN_NOTES = {
    "quotes": {"供应商编码": "必填；新增供应商只需新增文件", "单价（元/箱）": "数字，禁止文本占位",
               "报价温区组编码": "与箱型规格/报价网格一致", "体积档编码": "按箱型标称容积落档"},
    "geo": {"箱型编码": "与适配矩阵一致",
            "标称容积（L）": "落档查价只用标称容积，不用有效容积或 α",
            "尺寸单位": "mm / cm；容积折减系数已在参数设置页统一设置，本表无系数列"},
    "pv": {"药物SAP编码": "主键，订单按此反查体积", "单件体积（L）": "几何推导 fallback 的分母"},
    "cap": {"最大装箱数量": "参考值；未命中时由系统按 α 几何推导，不阻断模拟"},
}


def _safe_name(name):
    name = Path(str(name)).name
    return (re.sub(r"[^\w.\-\u4e00-\u9fff]", "_", name)[:120] or "upload.csv")


def _decode_csv(raw):
    for enc in ("utf-8-sig", "gb18030", "utf-8", "latin-1"):
        try:
            return raw.decode(enc).lstrip("\ufeff")
        except UnicodeDecodeError:
            pass
    return raw.decode("utf-8", errors="replace")


def _kind_dir(kind):
    d = UPLOADS / kind
    d.mkdir(parents=True, exist_ok=True)
    return d


def list_uploads(kind):
    return sorted([p for p in _kind_dir(kind).iterdir() if p.is_file()
                   and not p.name.startswith("_pending_")
                   and p.suffix.lower() in (".csv", ".xlsx")],
                  key=lambda p: p.name)


def _sample_paths(kind):
    p = ROOT / DATASETS[kind]["sample"]
    return sorted(list(p.glob("*.csv")) + list(p.glob("*.xlsx"))) if kind == "quotes" \
        else ([p] if p.exists() else [])


def _header(path):
    if path.suffix.lower() == ".csv":
        rows = read_csv_rows(path)
    else:
        sheets = read_xlsx_rows(path)
        rows = sheets[0] if sheets else []
    return [str(x).strip() for x in rows[0]] if rows else []


def _describe(path, expected, kind=None):
    """按 v5 四类中文列逐列比对；中文优先 + 历史英文旧表头映射兜底。

    历史英文旧字段（22/20/19 列里的被停用字段）视为可忽略的历史列，
    不算「多列」；完全未知的列名才计入 extra。缺列/多列均令 header_ok=False。
    """
    header = _header(path)
    if kind in SCH.EXPECTED_EN:
        mapping = SCH.mapping_for(kind)
        norm = [mapping.get(c, c) for c in header]
        en_expected = SCH.EXPECTED_EN[kind]
        missing = [cn for cn, en in zip(expected, en_expected) if en not in norm]
        known_extra = (set(SCH.EN_ALIAS.get(kind, {}).keys())
                       | set(SCH.CN_LEGACY.get(kind, {}).keys())
                       | set(SCH.EN_ALIAS.get(kind, {}).values()))
        extra = [h for h, n in zip(header, norm)
                 if n not in en_expected and h not in known_extra and n not in known_extra]
    else:
        missing = [c for c in expected if c not in header]
        extra = [c for c in header if c and c not in expected]
    try:
        rows = len(read_table(path))
    except Exception as exc:
        rows, missing = 0, missing + [f"读取失败:{exc}"]
    return {"name": path.name, "rows": rows, "columns": len(header),
            "missing": missing, "extra": extra,
            "header_ok": not missing and not extra}


def _active_paths(kind):
    ups = list_uploads(kind)
    return ups if ups else _sample_paths(kind)


def _visible_supplier_paths():
    """当前**可见**的报价文件（v7 R2 唯一判据）。

    * 有上传报价 → 上传文件全部可见（示例不再参与）；
    * 无上传 → 必须点过「载入示例」且未被逐个清除才可见，否则一律空。
    """
    ups = list_uploads("quotes")
    if ups:
        return ups
    if not EXAMPLE_QUOTES["loaded"]:
        return []
    return [p for p in _sample_paths("quotes")
            if p.name not in EXAMPLE_QUOTES["excluded"]]


def _sample_supplier_map():
    """``{supplier_id: 示例报价文件名}``——逐个清除时定位文件用（只读、进程内缓存）。"""
    global _SAMPLE_SID_MAP
    if _SAMPLE_SID_MAP is None:
        out = {}
        for p in _sample_paths("quotes"):
            try:
                for r in D.internalize("quotes", read_table(p)):
                    sid = (r.get("supplier_id") or "").strip()
                    if sid:
                        out.setdefault(sid, p.name)
                        break
            except Exception:
                continue
        _SAMPLE_SID_MAP = out
    return dict(_SAMPLE_SID_MAP)


_SAMPLE_SID_MAP = None


def _visible_supplier_ids():
    """可见供应商编码集合；``None`` 表示「上传报价，不过滤」。

    R2 唯一判据：有上传报价 → 不过滤；无上传 → 必须载入示例且未被逐个清除。
    """
    if list_uploads("quotes"):
        return None
    if not EXAMPLE_QUOTES["loaded"]:
        return set()
    m = _sample_supplier_map()
    return {sid for sid, name in m.items()
            if name not in EXAMPLE_QUOTES["excluded"]}


def load_example():
    """POST /api/load_example：一次载入「50 票订单 + 三家示例报价」（R1/R2）。

    硬口径：**不自动跑模拟**（R3：只有点「运行分配模拟」才生成新方案）；
    已上传真实报价时拒绝载入示例并给中文指引（不静默覆盖用户数据）。
    """
    if list_uploads("quotes"):
        raise ValueError("已上传自有报价：如需改用内置示例，请先在「供应商报价」卡片"
                         "点「清空本模块」，再点「载入示例」。")
    EXAMPLE_QUOTES["loaded"] = True
    EXAMPLE_QUOTES["excluded"] = set()
    data = SM.build_sample_orders50()
    return {"rows": data["rows"], "tags": data["tags"],
            "coverage": SM.coverage_report(), "state": state(),
            "supplier_names": _supplier_names_from_paths(_visible_supplier_paths())}


def clear_supplier(sid):
    """POST /api/clear_supplier：逐个清除一家示例报价（R2）。

    只加内存隐藏标记：不删文件、不写 ``data/**``、不写 ``uploads/``，
    因此「清除」后可再点「载入示例」恢复。
    """
    sid = str(sid or "").strip()
    if not sid:
        raise ValueError("请提供要清除的供应商编码")
    if list_uploads("quotes"):
        raise ValueError("当前使用的是已上传报价，请用「清空本模块」整类替换")
    name = _sample_supplier_map().get(sid)
    if not name:
        raise ValueError(f"未找到供应商 {sid} 的报价文件")
    EXAMPLE_QUOTES["excluded"].add(name)
    return {"supplier_id": sid, "file": name, "state": state()}


def _supplier_names_from_paths(paths):
    names = {}
    for p in paths or []:
        try:
            for r in D.internalize("quotes", read_table(p)):
                s = (r.get("supplier_id") or "").strip()
                if s:
                    names.setdefault(s, (r.get("supplier_name") or "").strip() or s)
        except Exception:
            continue
    return names


def state():
    out = {}
    for kind, meta in DATASETS.items():
        ups = list_uploads(kind)
        if kind == "quotes":
            # v7 R2：报价文件的可见清单由 EXAMPLE_QUOTES 决定（默认空 = 隐藏）
            paths = _visible_supplier_paths()
        else:
            paths = ups or _sample_paths(kind)
        files = [_describe(p, meta["expected"], kind) for p in paths]
        if not ups and kind == "cap":
            # 通道 S 内置矩阵是 4 列英文历史样本（project_id/box_id/max_qty/unit），
            # 不是 v5 的 5 列中文上传模板；G 项已把它降为只读参考数据，
            # 故内置样本不判表头失败。用户上传仍走 _validated_temp 的 5 列中文严格校验。
            legacy = set(SCH.EN_ALIAS["cap"])
            for info, p in zip(files, paths):
                if info["missing"] and set(_header(p)) == legacy:
                    info["missing"], info["extra"] = [], []
                    info["header_ok"] = True
                    info["legacy_sample"] = True
        out[kind] = {**{k: meta[k] for k in ("label", "multi", "expected", "template", "desc")},
                     "core": False, "columns_count": len(meta["expected"]),
                     "source": "uploaded" if ups else "sample", "files": files,
                     "rows": sum(x["rows"] for x in files),
                     "header_ok": all(x["header_ok"] for x in files) if files else False,
                     "note": "已记住本模块上传数据；重新上传将整类替换。" if ups
                             else "当前使用内置示例，可在线查看。"}
    # 架构 §4.4#1：lines 为 /api/state 的顶层字段（前端列显隐/35 列编辑取这里）。
    lines_meta = {**ORDER_META, "core": True, "multi": False,
                  "columns_count": len(D.ORDER_COLUMNS),
                  "source": "session", "files": [], "rows": 0, "header_ok": True,
                  "note": "订单不保留上传记忆；每次分析都需上传或编辑当次订单。"}
    quote_paths = _visible_supplier_paths()
    names = _supplier_names_from_paths(quote_paths)
    suppliers = set(names)
    # v7 R2：报价来源三态 + 示例开关留痕（前端只读这三项决定「载入示例」按钮态）
    quote_source = ("uploaded" if list_uploads("quotes")
                    else ("example" if quote_paths else "none"))
    # A 项：defaults 只暴露三项中的两项常量（供应商范围由 suppliers 提供），
    # 移除 load_threshold_T；B 项：后端固定 0.50 继续写快照，不在此暴露。
    return {"datasets": out, "lines": lines_meta,
            "suppliers": sorted(suppliers), "supplier_names": names,
            "example_loaded": bool(EXAMPLE_QUOTES["loaded"]),
            "example_excluded": sorted(EXAMPLE_QUOTES["excluded"]),
            "quote_source": quote_source,
            "defaults": {"default_origin_city": "苏州", "alpha": SCH.DEFAULT_ALPHA},
            "engine": {"engine_version": V.VolumeRuleConfig().engine_version,
                       "rule_version": V.VolumeRuleConfig().rule_version,
                       "volume_sim_mode": V.VOLUME_SIM_MODE,
                       "product_volume_version": V.VolumeRuleConfig().product_volume_version,
                       "box_geo_version": V.VolumeRuleConfig().box_geo_version},
            "uploads_dir": str(UPLOADS)}


# C 项：箱型规格已改为 8 列模板，旧附件里的「容积折减系数」「有效容积（L）」
# 两列不再接收。这里只登记被禁用的内部字段，列名一律由 v5_schema 的显式映射
# 归一带出，不在此另造一套中文表头清单。
_GEO_BANNED_INTERNAL = {"volume_threshold_factor", "effective_volume_l"}


def _geo_banned_columns(header):
    """返回上传 geo 表头里不再接收的中文列名（含全/半角括号变体、CN_LEGACY 等价名）。

    只由 ``_validated_temp``（上传校验）调用；``state()`` / ``_describe()`` 描述
    通道 S 内置 20 列英文样本时不经过本函数，故内置样本与 29/29 零影响。
    按「只对上传文件、且只对中文禁用列名」隔离，英文旧表头不在此拦截范围。
    """
    def norm(s):
        return (str(s or "").strip().replace("（", "(").replace("）", ")")
                .replace(" ", "").replace("\u3000", "").lower())

    mapping = SCH.mapping_for("geo")
    norm_map = {}
    for col, en in mapping.items():
        norm_map.setdefault(norm(col), en)
    # 字面兜底：映射表将来调整时，这两类列名仍必须拦住
    literal = {norm(x) for x in ("容积折减系数", "有效容积（L）",
                                 "有效容积(L)", "有效容积")}
    banned = []
    for h in header:
        text = str(h or "").strip()
        if not text or not re.search(r"[\u4e00-\u9fff]", text):
            continue
        n = norm(text)
        # 前缀匹配覆盖全/半角括号、单位、括注等中文变体（如「有效容积(L)」
        # 「有效容积（L，系统按 α 计算）」），同时不误伤「标称容积（L）」。
        if (n in literal or n.startswith("有效容积") or n.startswith("容积折减系数")
                or norm_map.get(n) in _GEO_BANNED_INTERNAL):
            banned.append(text)
    return banned


def _validated_temp(kind, filename, raw):
    meta = DATASETS[kind]
    name = _safe_name(filename)
    suffix = Path(name).suffix.lower()
    if suffix not in (".csv", ".xlsx"):
        raise ValueError("仅支持 .csv / .xlsx")
    path = _kind_dir(kind) / ("_pending_" + name)
    try:
        if suffix == ".csv":
            path.write_text(_decode_csv(raw), encoding="utf-8-sig", newline="")
        else:
            path.write_bytes(raw)
        info = _describe(path, meta["expected"], kind)
        if kind == "geo":
            # C 项：只拦上传文件里的中文系数/有效容积列，明确拒绝并给中文指引。
            # 拒绝发生在「写临时文件校验、通过才替换」之内：异常会由下方
            # except 删除临时文件，不会走到 upload() 里删除既有合法文件的分支。
            banned = _geo_banned_columns(_header(path))
            if banned:
                raise ValueError(
                    "箱型规格已改为 8 列模板；旧附件中的『容积折减系数』"
                    "『有效容积（L）』两列不再接收；容积折减系数请在参数设置页"
                    "统一设置（系统按批级 α 计算有效容积）；请下载最新模板后重报。"
                    f"本次检出禁用列：{'、'.join(banned)}")
        if not info["header_ok"]:
            parts = []
            if info["missing"]:
                parts.append("缺少必需列：" + ", ".join(str(x) for x in info["missing"][:8]))
            if info["extra"]:
                parts.append("多出未知列：" + ", ".join(info["extra"][:8]))
            raise ValueError(f"表头需为 {len(meta['expected'])} 列中文模板；"
                             + "；".join(parts) + "；请下载新模板后重报")
        return path, name, info
    except Exception:
        path.unlink(missing_ok=True)
        raise


def upload(kind, filename, content_b64):
    if kind not in DATASETS:
        raise ValueError("未知数据类别")
    raw = base64.b64decode(content_b64, validate=False)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError("单个文件超过 20 MB 上限")
    tmp, name, info = _validated_temp(kind, filename, raw)
    try:
        for old in list_uploads(kind):
            old.unlink()
        target = _kind_dir(kind) / name
        tmp.replace(target)
        info = _describe(target, DATASETS[kind]["expected"], kind)
    finally:
        tmp.unlink(missing_ok=True)
    return {"kind": kind, "file": info, "state": state()}


def parse_order(filename, content_b64):
    """解析当次订单：35 列新中文表头优先、旧 34 列合并列拆列兼容、英文别名兜底。"""
    raw = base64.b64decode(content_b64, validate=False)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError("订单文件超过 20 MB")
    name = _safe_name(filename)
    suffix = Path(name).suffix.lower()
    if suffix not in (".csv", ".xlsx"):
        raise ValueError("订单仅支持 .csv / .xlsx")
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / name
        if suffix == ".csv":
            p.write_text(_decode_csv(raw), encoding="utf-8-sig", newline="")
        else:
            p.write_bytes(raw)
        header = _header(p)
        mode, canon = SCH.normalize_order_header(header)
        source_rows = read_table(p)
    if not source_rows:
        raise ValueError("订单文件没有数据行")
    rows, need_review_rows = [], []
    for i, r in enumerate(source_rows, 1):
        nr = {c: "" for c in SCH.ORDER_COLUMNS}
        for h, c in zip(header, canon):
            val = str(r.get(h, "") or "")
            if c == SCH.BACKUP_MERGED:
                sp = SCH.split_backup(val)
                nr[SCH.BACKUP_NAME_COL] = sp.name
                nr[SCH.BACKUP_CONTACT_COL] = sp.contact
                if sp.need_review:
                    need_review_rows.append(i)
            elif c in nr:
                nr[c] = val
        rows.append(nr)
    errors = D.validate_raw_orders(rows)
    if errors:
        raise ValueError("；".join(f"第{x['row']}行{x['field']}{x['message']}"
                                  for x in errors[:6]))
    return {"filename": name, "rows": rows, "header_mode": mode,
            "need_review_rows": need_review_rows,
            "columns_count": len(SCH.ORDER_COLUMNS)}


def upload_batch(kind, files):
    if kind not in DATASETS:
        raise ValueError("未知数据类别")
    pending = []
    try:
        for item in files:
            raw = base64.b64decode(item["content_b64"], validate=False)
            if len(raw) > MAX_UPLOAD_BYTES:
                raise ValueError(f"{item['filename']} 超过 20 MB")
            pending.append(_validated_temp(kind, item["filename"], raw))
        for old in list_uploads(kind):
            old.unlink()
        infos = []
        for tmp, name, _ in pending:
            target = _kind_dir(kind) / name
            tmp.replace(target)
            infos.append(_describe(target, DATASETS[kind]["expected"], kind))
        return {"kind": kind, "files": infos, "state": state()}
    finally:
        for tmp, _, _ in pending:
            tmp.unlink(missing_ok=True)


def reset(kind=None):
    keys = [kind] if kind else list(DATASETS)
    for k in keys:
        if k not in DATASETS:
            raise ValueError("未知数据类别")
        for p in list_uploads(k):
            p.unlink()
    return {"state": state()}


def preview(kind, filename=None, alpha=None):
    """在线预览：按 v5 中文列展示；箱型追加只读有效容积；矩阵追加容量来源。"""
    paths = _active_paths(kind)
    if filename:
        paths = [p for p in paths if p.name == filename]
    if not paths:
        return {"columns": [], "rows": [], "source": "sample", "total": 0}
    p = paths[0]
    try:
        a = SCH.validate_alpha(alpha or SCH.DEFAULT_ALPHA)
    except ValueError:
        a = SCH.DEFAULT_ALPHA
    rows = D.internalize(kind, read_table(p)) if kind != "lines" else read_table(p)
    source = "uploaded" if list_uploads(kind) else "sample"
    if kind not in SCH.EXPECTED_CN:
        return {"file": p.name, "source": source,
                "columns": list(rows[0]) if rows else [],
                "rows": rows[:2000], "total": len(rows), "alpha": a}
    cn_cols = SCH.EXPECTED_CN[kind]
    mapping = SCH.CN2EN[kind]
    display = [{c: r.get(mapping[c], "") for c in cn_cols} for r in rows]
    columns = list(cn_cols)
    extra_info = {}
    if kind == "geo":
        eff = ADP.compute_effective_volume(rows, a)
        col = "有效容积（L，系统按 α 计算）"
        columns = columns + [col]
        for i, d in enumerate(display):
            d[col] = eff[i].get("_effective_volume_l", "") if i < len(eff) else ""
        extra_info["effective_volume_note"] = "只读：系统按参数页 α 计算，不作为模板列、不落档查价"
    if kind == "cap":
        columns = columns + ["容量来源", "命中情况"]
        hit = miss = 0
        for d in display:
            if str(d.get("最大装箱数量", "")).strip():
                hit += 1
                d["容量来源"] = SCH.CAPACITY_SOURCE_LABEL_MATRIX
                d["命中情况"] = "矩阵命中（参考值）"
            else:
                miss += 1
                d["容量来源"] = SCH.CAPACITY_SOURCE_LABEL_GEOMETRY
                d["命中情况"] = "未命中，按体积推算"
        extra_info.update({"hit_count": hit, "miss_count": miss,
                           "capacity_note": "参考数据，无数据不阻断模拟；缺失行按 α 几何推导"})
        # 投影统计：即使上传的是空矩阵，也能直观看到「按体积推算」的行数（G 项）
        try:
            pctx, _ = build_ctx({"alpha": a})
            vals = list(pctx["capacity_source_map"].values())
            extra_info["projection_hit_count"] = sum(1 for v in vals if v == SCH.SOURCE_MATRIX)
            extra_info["projection_miss_count"] = sum(1 for v in vals if v == SCH.SOURCE_GEOMETRY)
        except Exception:
            extra_info["projection_hit_count"] = 0
            extra_info["projection_miss_count"] = 0
    return {"file": p.name, "source": source, "columns": columns,
            "rows": display[:2000], "total": len(rows), "alpha": a, **extra_info}


def ensure_templates():
    """生成 12/8/10/5 列中文模板 + 订单 35 列模板（无裸列号硬编码）。"""
    TEMPLATES.mkdir(parents=True, exist_ok=True)
    for kind, meta in DATASETS.items():
        cols = SCH.EXPECTED_CN[kind]
        ex = SCH.TEMPLATE_EXAMPLE[kind]
        sample = [ex.get(c, "") for c in cols]
        notes = [["中文列名", "填写说明"]]
        for c in cols:
            notes.append([c, COLUMN_NOTES.get(kind, {}).get(
                c, "按模板填写；留空可能导致校验失败或无法报价")])
        write_xlsx(TEMPLATES / meta["template"], [
            (meta["sheet"], [cols, sample]),
            ("字段说明", notes),
        ])
    tcols = SCH.derive_text_columns(SCH.ORDER_COLUMNS)
    sample = D.sample_orders()
    write_xlsx(TEMPLATES / ORDER_META["template"], [
        (ORDER_META["sheet"], [SCH.ORDER_COLUMNS]),
        ("填写示例", [SCH.ORDER_COLUMNS] + [[r[c] for c in SCH.ORDER_COLUMNS]
                                          for r in sample]),
        ("可编辑字段", [["字段", "说明"]] + [[c, "上传后可在网页修改"]
                                        for c in D.ORDER_EDITABLE]),
    ], text_columns={ORDER_META["sheet"]: tcols, "填写示例": tcols})


def template_bytes(kind):
    """模板字节流；``lines_sample50`` 与「载入 50 条」同源（同一函数生成）。

    50 条示例写临时目录再读回，不往 ``templates/`` 里留产物（交付目录保持干净）。
    """
    if kind == "lines_sample50":
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "示例订单50条.xlsx"
            SM.write_sample_workbook(path)
            return path.name, path.read_bytes()
    meta = DATASETS.get(kind) or (ORDER_META if kind == "lines" else None)
    if not meta:
        raise ValueError("未知模板类别")
    ensure_templates()
    return meta["template"], (TEMPLATES / meta["template"]).read_bytes()


_CTX_CACHE = {}          # 键 → R.load_all 的原始上下文（只读模板，用时 deepcopy）
_CTX_CACHE_MAX = 4


def _data_mtime_sig():
    """数据目录 / 示例报价目录 / 上传目录的 (路径, mtime, size) 指纹。

    上传、重置、换数据文件都会改变指纹 → 缓存自然失效，无需显式清理；
    同时保证「同一份数据 + 同一起点」只在首次请求付磁盘 IO 的钱。
    """
    sig = []
    for root in (DATA, QUOTES_SAMPLE, UPLOADS):
        root = Path(root)
        if not root.exists():
            continue
        for p in sorted(root.rglob("*")):
            if p.is_file() and not p.name.startswith("_pending_"):
                st = p.stat()
                sig.append((str(p), int(st.st_mtime), st.st_size))
    return tuple(sig)


def _cached_load_all(quotes, overrides, cfg, origin):
    """``R.load_all`` 的文件读取结果缓存（v6 新增，仅供通道 W 提速）。

    只缓存磁盘 IO 的产物；α 注入、订单校验、cap_rows 推导仍逐请求计算，
    因此缓存不会改变任何金额，也不会让「改 α / 换订单」读到旧结果。
    """
    key = (origin, tuple(sorted(overrides.items())), str(quotes), _data_mtime_sig())
    hit = _CTX_CACHE.get(key)
    if hit is not None:
        return hit
    ctx = R.load_all(base=DATA, quotes=quotes, overrides=overrides, cfg=cfg)
    if len(_CTX_CACHE) >= _CTX_CACHE_MAX:
        _CTX_CACHE.pop(next(iter(_CTX_CACHE)))
    _CTX_CACHE[key] = ctx
    return ctx


def build_ctx(params):
    """构造通道 W 上下文：固定 T=0.50、读 α、注入 geo_rows、几何推导 cap_rows。

    通道 S 的 ``R.load_all()`` 无参调用完全不经过本函数，故三条断言与
    ``snapshot_sha256`` 基准零改动。

    v6：文件读取结果按数据指纹缓存，逐请求 deepcopy 后再加工——`/api/recalc_order`
    的快路径（A-11 要求 ``elapsed_ms < 50``）不再为每票重付一次全量磁盘 IO。
    """
    overrides = {}
    for kind in DATASETS:
        if kind != "quotes" and list_uploads(kind):
            overrides[kind] = list_uploads(kind)[0]
    quotes = UPLOADS / "quotes" if list_uploads("quotes") else QUOTES_SAMPLE
    base = V.VolumeRuleConfig()
    origin = str(params.get("default_origin_city") or "苏州").strip()
    alpha = SCH.validate_alpha(params.get("alpha", SCH.DEFAULT_ALPHA))
    # B 项：参数页删除 T 输入 = 后端不再暴露；cfg.load_threshold_T 固定 0.50，
    # 领域层符号不删不改，ZERO-REGRESSION 断言继续锁 "0.50"。
    cfg = replace(base, default_origin_city=origin, load_threshold_T=SCH.FIXED_T)
    ctx = copy.deepcopy(_cached_load_all(quotes, overrides, cfg, origin))

    # v7 R2：按可见性过滤供应商（示例报价被逐个清除）。
    # 只在**本次会话已载入示例**时过滤：示例未载入时「隐藏」是页面态（chips 为空，
    # 前端拦在「请至少勾选一家供应商」），后端不因此拒绝对带显式 suppliers 的调用，
    # 历史 QA / 脚本的 ``simulate({"suppliers": [...]})`` 因此逐字段不变（零回归）。
    vis_ids = _visible_supplier_ids()
    if (vis_ids is not None and params.get("suppliers") is not None
            and EXAMPLE_QUOTES["loaded"]):
        ctx["rates"] = [r for r in ctx["rates"]
                        if str(r.get("supplier_id") or "") in vis_ids]
        ctx["suppliers"] = [s for s in ctx["suppliers"] if s in vis_ids]

    # 跳 4：α 注入 geo_rows（领域层 build_box_geo_index 零改动）
    ctx["geo_rows"] = ADP.inject_alpha(ctx["geo_rows"], alpha)

    raw = params.get("order_rows")
    if raw is None:
        raw = D.sample_orders()
    if not raw:
        # v7 W-5：空订单 → 中文指引，不落到领域层的英文/内部报错
        raise ValueError("请先上传或载入订单后再运行")
    errors = D.validate_raw_orders(raw)
    if errors:
        raise ValueError("订单校验未通过：" + "；".join(
            f"第{x['row']}行{x['field']}{x['message']}" for x in errors[:6]))
    ctx["line_rows"] = D.raw_orders_to_lines(raw)
    for row in raw:
        city = str(row.get("医院所在城市", "") or "").strip()
        if city.endswith("市") and len(city) > 2:
            ctx["region_dict"].setdefault(city, city[:-1])
    ctx["raw_orders"] = raw

    # G 项：5 列参考矩阵 → 领域层期望的 cap_rows（维度桥接 + 几何推导 fallback）
    geo_idx = V.build_box_geo_index(ctx["geo_rows"], [])
    ctx["geo_index"] = geo_idx                      # v6：十四列块装配复用，纯附加键
    pv_idx = V.build_product_volume_index(ctx["pv_rows"], [])
    proj = ADP.project_cap_rows(
        cap5=ctx["cap_rows"], line_rows=ctx["line_rows"], geo_idx=geo_idx,
        alpha=alpha, suppliers=ctx["suppliers"], pv_idx=pv_idx,
        allowed_by_zone=ctx["allowed_by_zone"])
    ctx["cap_rows"] = proj.cap_rows
    ctx["capacity_source_map"] = {f"{pid}|{box}": src
                                  for (pid, box), src in proj.source_map.items()}
    ctx["capacity_notes"] = list(proj.notes)
    ctx["alpha"] = alpha
    # v7：块装配需要「默认起始城市」与城市字典（人工指定时解析目的城市）
    ctx["default_origin"] = origin
    return ctx, cfg


def _enrich_packing(result, ctx):
    caps = {(r["project_id"], r["box_id"]): int(r["max_qty"]) for r in ctx["cap_rows"]}
    unit_proj = {u["unit_id"]: u.get("project_id", "") for u in result.get("units", [])}
    for c in result["comparisons"]:
        for p in c["proposals"]:
            for line in p["lines"]:
                line["box_capacity"] = {
                    b["box_id"]: caps.get((unit_proj.get(line["unit_id"], ""),
                                          b["box_id"]), 0)
                    for b in line["boxes"]}
    return result


def _apply_selection(result, selections):
    for c in result["comparisons"]:
        sid = selections.get(c["order_id"], c.get("selected_supplier"))
        p = next((p for p in c["proposals"] if p["supplier_id"] == sid), None)
        c["selected_supplier"] = sid
        c["selection_source"] = "manual" if selections else c.get("selection_source", "recommended_auto")
        c["selected_complete"] = bool(p and p["complete"])
        for x in c["proposals"]:
            x["is_selected"] = x["supplier_id"] == c.get("selected_supplier")
    result["dispatch"] = []
    for c in result["comparisons"]:
        result["dispatch"].extend(R.B.build_dispatch(c, ctx_cfg(result)))
    return result


def ctx_cfg(result):
    # build_dispatch 仅使用 max_boxes_per_order / rule_version 等默认值。
    return R.B.RuleConfig()


def _names_from_ctx(ctx):
    names = {}
    for r in ctx["rates"]:
        sid = r.get("supplier_id", "")
        if sid:
            names.setdefault(sid, r.get("supplier_name") or sid)
    return names


# v6 错误码单一真源：code → HTTP 状态 / 可直接展示的中文
RECALC_HTTP = {
    "ORDER_NOT_FOUND": 400, "PROPOSAL_NOT_FOUND": 400, "N_BOXES_INVALID": 400,
    "UNIT_NOT_FOUND": 400, "MULTI_UNIT_IN_ZONE": 400,
    "NO_RATE_FOR_BOX": 422, "COST_SUMMARY_MISMATCH": 409, "SIMULATE_FAILED": 500,
    # ★ v7 新增（人工指定 / 人工填写单价 / 城市）
    "MANUAL_ZONE_UNKNOWN": 422, "MANUAL_SEGMENT_INCOMPLETE": 400,
    "MANUAL_UNIT_PRICE_REQUIRED": 400, "MANUAL_UNIT_PRICE_INVALID": 400,
    "MANUAL_BOX_REQUIRED": 400, "MANUAL_DUPLICATE_ZONE": 400,
    "CITY_INVALID": 422,
}
RECALC_ERRORS = {
    "ORDER_NOT_FOUND": "未找到该订单，请重新模拟",
    "PROPOSAL_NOT_FOUND": "该供应商在本票没有方案",
    "N_BOXES_INVALID": "箱数必须是正整数",
    "UNIT_NOT_FOUND": "未找到该温区段，请重新模拟",
    "MULTI_UNIT_IN_ZONE": "该温区存在多个发运段，请按段分别调整",
    "NO_RATE_FOR_BOX": "该箱型在所选温区无报价",
    "COST_SUMMARY_MISMATCH": "金额校验不一致，请联系维护",
    "SIMULATE_FAILED": "重新计算失败",
    # ★ v7：文案一律取 v5_adapter.manual_need_text（前端不另造）
    "MANUAL_ZONE_UNKNOWN": ADP.manual_need_text("MANUAL_ZONE_UNKNOWN"),
    "MANUAL_SEGMENT_INCOMPLETE": ADP.manual_need_text("MANUAL_SEGMENT_INCOMPLETE"),
    "MANUAL_UNIT_PRICE_REQUIRED": ADP.manual_need_text("MANUAL_UNIT_PRICE_REQUIRED"),
    "MANUAL_UNIT_PRICE_INVALID": ADP.manual_need_text("MANUAL_UNIT_PRICE_INVALID"),
    "MANUAL_BOX_REQUIRED": ADP.manual_need_text("MANUAL_BOX_REQUIRED"),
    "MANUAL_DUPLICATE_ZONE": ADP.manual_need_text("MANUAL_DUPLICATE_ZONE"),
    "CITY_INVALID": ADP.manual_need_text("CITY_INVALID"),
}


class CostSummaryMismatch(ValueError):
    """页面三成本与服务端重算不一致 → 阻断导出（docs/19 §11-③ 已拍板 409）。"""

    def __init__(self, mismatch: dict):
        super().__init__(RECALC_ERRORS["COST_SUMMARY_MISMATCH"])
        self.code = "COST_SUMMARY_MISMATCH"
        self.detail = {"mismatch": mismatch}


def _others_fingerprint(result, oid):
    """除该票以外的比价块 + 预约单行的逐字节指纹（``other_orders_unchanged`` 用）。"""
    comps = [x for x in (result.get("comparisons") or [])
             if x.get("order_id") != oid]
    disp = [x for x in (result.get("dispatch") or []) if x.get("order_id") != oid]
    return V.canonical_json({"comparisons": comps, "dispatch": disp})


def _slim_universe(result):
    """``_universe``：全集供应商比价结果的最小投影（v7 R8 三成本口径）。

    只保留 ``summarize_costs`` 需要的三件东西：逐票逐供应商的
    ``complete / under_constraint / total_amount``、``excluded``、``rejects``；
    **不含 lines / dispatch / units**，响应体不会因多跑一次 run_scope 而膨胀。
    这里绝不写入任何人工单价或人工指定结果（⑤：不污染 best/worst）。
    """
    comps = []
    for c in (result or {}).get("comparisons") or []:
        comps.append({
            "order_id": c.get("order_id"),
            "selected_supplier": c.get("selected_supplier"),
            "proposals": [{
                "supplier_id": p.get("supplier_id"),
                "complete": bool(p.get("complete")),
                "under_constraint": bool(p.get("under_constraint", True)),
                "total_amount": p.get("total_amount"),
            } for p in (c.get("proposals") or [])],
        })
    return {"comparisons": comps,
            "excluded": (result or {}).get("excluded") or [],
            "rejects": (result or {}).get("rejects") or []}


def _cost_summary(result, order_ids=None):
    """三成本汇总（dict 形态，供 JSON 响应与导出共用同一个真源）。

    v7：best/worst 取 ``result["_universe"]``（全集），current 取 ``result``
    （当前勾选 + 人工赋值）；``_universe`` 缺失时自动退化为 ``result``。
    """
    return asdict(CC.summarize_costs(result, order_ids, (result or {}).get("_universe")))


def _order_ids(raw_orders):
    """订单文件的权威订单号列表（保序、去重）。"""
    out = []
    for r in raw_orders or []:
        oid = SCH.order_key(r)
        if oid not in out:
            out.append(oid)
    return out


def _sync_universe(result, oid):
    """把**该票**的全集比价条目刷新为当前结果（逐票重算后 best/worst 必须跟着变）。

    R8 的「全集」只解决**供应商范围**（不随页面勾选变化）；一旦用户对这一票改了
    箱型/箱数，该票的全集条目必须换成同一约束下的全部供应商金额，否则该票的
    best/worst 会停留在模拟时刻的旧值（A-06 会红）。
    人工放行票不同步：``summarize_costs`` 已把人工票整票排除在 best/worst 之外，
    同步反而会把人工单价混进全集（⑤ 不污染）。
    """
    uni = (result or {}).get("_universe")
    if not uni:
        return
    c = next((x for x in (result.get("comparisons") or [])
              if x.get("order_id") == oid), None)
    if c is None:
        return
    entry = {
        "order_id": oid,
        "selected_supplier": c.get("selected_supplier"),
        "proposals": [{
            "supplier_id": p.get("supplier_id"),
            "complete": bool(p.get("complete")),
            "under_constraint": bool(p.get("under_constraint", True)),
            "total_amount": p.get("total_amount"),
        } for p in c.get("proposals") or []],
    }
    uni["comparisons"] = [x for x in (uni.get("comparisons") or [])
                          if x.get("order_id") != oid] + [entry]


def _apply_order_segments(result, order_segments, rate_index, ctx, cfg):
    """逐票施加人工段约束（与 ``/api/recalc_order`` **同一个函数**）。

    返回「被跳过」的订单号：约束在当前参数下已不可计价（改了 α / 换了报价），
    该票回退到推荐值而**不阻断整批模拟**；失败零写入由
    :func:`v5_adapter.reprice_order_segments` 保证。
    """
    skipped = []
    for oid in sorted(order_segments or {}):
        segs = order_segments.get(oid) or []
        if not segs:
            continue
        try:
            ADP.reprice_order_segments(result, str(oid), segs, rate_index,
                                       ctx["volume_map"], cfg)
            _sync_universe(result, str(oid))
        except ADP.RecalcRejected:
            skipped.append(str(oid))
    return skipped


def _blocks(result, ctx, names, rate_index):
    """十二列块装配（后端算好 row_start / row_span / box_options，前端零推导）。"""
    return BL.build_order_blocks(
        result, ctx["raw_orders"], names, ctx["zone_registry"],
        ctx.get("geo_index") or V.build_box_geo_index(ctx["geo_rows"], []),
        ctx["volume_map"], rate_index, ctx["allowed_by_zone"],
        ctx["capacity_source_map"], ctx.get("region_dict") or {},
        ctx.get("default_origin") or "苏州",
        CC.released_orders(result), ctx["suppliers"])


def _one_block(oid, result, ctx, names, rate_index):
    return BL.build_one_block(
        oid, result, ctx["raw_orders"], names, ctx["zone_registry"],
        ctx.get("geo_index") or V.build_box_geo_index(ctx["geo_rows"], []),
        ctx["volume_map"], rate_index, ctx["allowed_by_zone"],
        ctx["capacity_source_map"], None, ctx.get("region_dict") or {},
        ctx.get("default_origin") or "苏州",
        CC.released_orders(result), ctx["suppliers"])


# ---------------------------------------------------------------------------
# v7：人工指定 / 人工填写单价（接口层只做「数据解析」，计价与写回全在适配层）
# ---------------------------------------------------------------------------
def _zone_group_map(ctx):
    out = {}
    for _k, hit in (ctx.get("zone_registry") or {}).items():
        if hit and hit[0] and hit[0] not in out:
            out[hit[0]] = hit[1]
    return out


def _resolve_manual_specs(segments, ctx, result, oid, order_fields=None):
    """把前端的人工段归一为 ``ManualSpec``（温区组 / 线路 / 发运单元全部后端解析）。

    三条纪律：
    * 温区**只**由前端给 ``zone_id``（下拉选项来自后端 ``assign.zone_options``），
      后端再反查 ``group_id``，不让前端猜温区组；
    * 目的城市取「补齐的订单字段 → 订单原始行」，统一走 ``boxrec.norm_city``；
    * 起始城市取参数页「默认起始城市」，运单日期取该票已有发运单元，缺失留空。
    """
    fields = order_fields or {}
    raw = next((r for r in (ctx.get("raw_orders") or [])
                if SCH.order_key(r) == oid), {}) or {}
    city = str(fields.get("医院所在城市") or raw.get("医院所在城市") or "").strip()
    dest, _issue = B.norm_city(city, ctx.get("region_dict") or {}) if city else (None, None)
    origin = str(ctx.get("default_origin") or "苏州")
    zone_group = _zone_group_map(ctx)
    units = {str(u.get("zone_id") or ""): u for u in (result.get("units") or [])
             if u.get("order_id") == oid}
    zone_ids = {str(s.get("zone_id") or "") for s in segments or []
                if str(s.get("zone_id") or "")}
    single = len({z for z in zone_ids if z}) == 1

    out = []
    for s in segments or []:
        if not isinstance(s, dict):
            continue
        zid = str(s.get("zone_id") or "").strip()
        u = units.get(zid) or {}
        out.append(ADP.ManualSpec(
            zone_id=zid,
            group_id=zone_group.get(zid) or str(u.get("group_id") or ""),
            box_id=str(s.get("box_id") or "").strip(),
            n_boxes=s.get("n_boxes"),
            unit_id=str(s.get("unit_id") or u.get("unit_id")
                        or (oid if single or not zid else f"{oid}#{zid}")),
            unit_price=s.get("unit_price"),
            origin_city=str(u.get("origin_city") or origin),
            dest_city=str(u.get("dest_city") or dest or ""),
            business_date=str(u.get("business_date") or ""),
            origin_source=str(u.get("origin_source") or "参数默认"),
        ))
    return out


def _selected_proposal(result, oid):
    """取该票当前选中方案（v8 已放行票再次修改共用）。"""
    c = next((x for x in (result.get("comparisons") or [])
              if x.get("order_id") == oid), None)
    if c is None:
        return None, None
    sid = str(c.get("selected_supplier") or "")
    p = next((x for x in (c.get("proposals") or [])
              if x.get("supplier_id") == sid), None)
    return c, p


def _released_merge_segments(p_sel, incoming):
    """已放行票再次改箱型/箱数：把新段合并进 ``manual_quote``，保留其他温区。

    A 档（``source=人工指定``）旧段里的 ``unit_price`` 是**当时查到的真实报价**，
    不是人工单价；合并时必须丢弃，否则 ``reprice_manual_order`` 会把它当成
    「人工填写单价」，换箱型后不再重新查价。B 档（``source=人工填写单价``）
    才保留旧单价；若本次显式填了新单价，则以新值为准。
    """
    q = (p_sel or {}).get("manual_quote") or {}
    existing = q.get("segments") or []
    keep_price = str(q.get("source") or "") == "人工填写单价"
    unit_zone = {str(ln.get("unit_id") or ""): str(ln.get("zone_id") or "")
                 for ln in (p_sel or {}).get("lines") or []}
    merged, order = {}, []
    for s in existing:
        zid = str(s.get("zone_id") or "").strip()
        if not zid:
            continue
        merged[zid] = {
            "zone_id": zid,
            "box_id": str(s.get("box_id") or ""),
            "n_boxes": s.get("n_boxes"),
            "unit_price": str(s.get("unit_price") or "") if keep_price else "",
        }
        if zid not in order:
            order.append(zid)
    for s in incoming or []:
        zid = str(s.get("zone_id") or "").strip() or unit_zone.get(
            str(s.get("unit_id") or ""), "")
        if not zid:
            continue
        base = merged.get(zid) or {}
        if zid not in order:
            order.append(zid)
        price = s.get("unit_price")
        if price in (None, ""):
            price = base.get("unit_price") or ""
        merged[zid] = {
            "zone_id": zid,
            "box_id": str(s.get("box_id") or base.get("box_id") or ""),
            "n_boxes": s.get("n_boxes", base.get("n_boxes")),
            "unit_price": str(price or ""),
        }
    return [merged[z] for z in order if z in merged]


def _apply_order_releases(result, order_releases, rate_index, ctx, cfg):
    """逐票施加「人工指定 / 人工填写单价」（与 ``/api/recalc_order`` 同一函数）。

    返回 ``(applied, skipped)``：``skipped`` 是当前参数下已不可计价的票
    （改了 α / 换了报价），该票回退推荐值而**不阻断整批模拟**。
    """
    applied, skipped = [], []
    order_ids = _order_ids(ctx.get("raw_orders"))
    for oid in sorted(order_releases or {}):
        rel = order_releases.get(oid) or {}
        segs = rel.get("segments") or []
        if not segs:
            skipped.append(str(oid))
            continue
        specs = _resolve_manual_specs(segs, ctx, result, str(oid),
                                      rel.get("order_fields"))
        try:
            ADP.reprice_manual_order(
                result, str(oid), specs, rate_index, ctx["volume_map"], cfg,
                supplier_id=rel.get("supplier_id"), order_ids=order_ids,
                missing_fields=rel.get("missing_fields") or [],
                order_fields=rel.get("order_fields") or {})
            applied.append(str(oid))
        except ADP.RecalcRejected:
            skipped.append(str(oid))
    return applied, skipped



def simulate(params):
    """通道 W 全流程：α 注入 → run_scope → batch.alpha → 中文异常 → 单订单人工值。"""
    ctx, cfg = build_ctx(params)
    all_sup = ctx["suppliers"]
    if not all_sup:
        raise ValueError("当前没有可用报价：请点「载入示例」载入三家示例报价，"
                         "或上传自有报价后再运行")
    sel = sorted(set(str(s).strip() for s in (params.get("suppliers") or all_sup)))
    if not sel:
        raise ValueError("请至少勾选一家供应商")
    unknown = [s for s in sel if s not in all_sup]
    if unknown:
        raise ValueError(f"供应商不在报价清单中：{unknown}")
    scope = "multi" if sel == sorted(all_sup) else "custom:" + ",".join(sel)
    result = R.run_scope(ctx, scope, suppliers_override=sel)
    result = json.loads(V.canonical_json(result))
    # ★ v7 R8：三成本 best/worst 必须按**全集供应商**算（不随页面勾选变化）。
    # 关键：必须在 _apply_selection / _apply_order_segments / 人工赋值**之前**算好。
    if len(sel) == len(sorted(all_sup)):
        universe = copy.deepcopy(result)
    else:
        universe = json.loads(V.canonical_json(
            R.run_scope(ctx, "multi", suppliers_override=sorted(all_sup))))
    result["_universe"] = _slim_universe(universe)
    alpha = ctx["alpha"]
    # 跳 8：batch.alpha 可读留痕（freeze_snapshot_v2 一行不改）
    result["batch"] = ADP.append_alpha_to_batch(result["batch"], alpha)
    result["capacity_source_map"] = ctx["capacity_source_map"]
    _enrich_packing(result, ctx)
    result = _apply_selection(result, params.get("selections") or {})

    rate_index = B.build_rate_index(ctx["rates"], [], [])
    # J 项 / P1-3：人工单订单值同步进结果，保证「界面已改、导出也改」
    order_overrides = params.get("order_overrides") or {}
    for oid in sorted(order_overrides):
        adj = order_overrides[oid] or {}
        try:
            ADP.reprice_single_order(
                result, str(oid), str(adj.get("box_id") or ""),
                int(adj.get("n_boxes") or adj.get("n") or 0),
                rate_index, ctx["volume_map"], R.B.RuleConfig())
        except ValueError:
            # 约束在当前参数下不可计价 → 该票回推荐值，不阻断整批
            pass

    # v6：段级人工约束（前端只透传已保存的 savedSegments，见 docs/19 §3.6.2 I3）
    order_segments = params.get("order_segments") or {}
    segments_skipped = _apply_order_segments(
        result, order_segments, rate_index, ctx, R.B.RuleConfig())

    # v7：人工指定 / 人工填写单价（只取前端已保存的 order_releases，见 I5）
    order_releases = params.get("order_releases") or {}
    releases_applied, releases_skipped = _apply_order_releases(
        result, order_releases, rate_index, ctx, R.B.RuleConfig())

    # K 项：结果页「逐票方案选择」的异常说明列必须为中文。领域层
    # run_volume_sim.py / boxrec.py 一字不动，只在通道 W 的结果副本上补一个
    # 展示字段；复用 v5_schema 的 ANOMALY_CN / ZONE_CN 单一真源，不另造中文表。
    # 领域层原因串形如 "<unit_id>:<原因码>"（run_volume_sim.py L175），unit_id
    # 内部还可能含 "#Z_15_25" 之类的温区码；整串 scrub 会残留 unit_id 与 "#"。
    # 这里只取冒号后的原因码段交给单一真源，保证渲染文本零内部码，且与
    # workbench_export.py 已中文化的「异常说明」口径一致。
    for c in result["comparisons"]:
        for p in c["proposals"]:
            codes = [str(x).rsplit(":", 1)[-1]
                     for x in (p.get("incomplete_reasons") or [])]
            p["incomplete_reasons_cn"] = SCH.scrub_internal_codes("；".join(codes))

    names = _names_from_ctx(ctx)
    anomaly_rows = ADP.build_anomaly_rows(
        result, ctx["raw_orders"], names, ctx["capacity_source_map"])
    order_ids = _order_ids(ctx["raw_orders"])
    return {
        "scope": scope, "suppliers": sel, "all_suppliers": all_sup,
        "supplier_names": names, "result": result,
        "params": {"default_origin_city": cfg.default_origin_city,
                   "alpha": alpha,
                   "load_threshold_T": cfg.load_threshold_T},  # 留痕，非输入
        "data_sources": {k: ("uploaded" if list_uploads(k) else "sample") for k in DATASETS},
        "raw_orders": ctx["raw_orders"],
        "anomaly_rows": anomaly_rows,
        "capacity_source_map": ctx["capacity_source_map"],
        "capacity_notes": ctx["capacity_notes"],
        # ★ v6 新增（v5 全部字段一个不动）
        "order_blocks": _blocks(result, ctx, names, rate_index),
        "cost_summary": _cost_summary(result, order_ids),
        "order_ids": order_ids,
        "order_segments_skipped": segments_skipped,
        # ★ v7 新增（v6 字段一个不动）
        "order_releases_applied": releases_applied,
        "order_releases_skipped": releases_skipped,
        "visible_suppliers": sorted(all_sup),
        "example": {"loaded": bool(EXAMPLE_QUOTES["loaded"]),
                    "excluded": sorted(EXAMPLE_QUOTES["excluded"]),
                    "source": "uploaded" if list_uploads("quotes")
                              else ("example" if EXAMPLE_QUOTES["loaded"] else "none")},
    }


def save_order(body):
    """POST /api/save_order：只保存该订单，只重算该订单金额与预约单对应行。

    v6 形态入参 ``segments``（逐段）；v5 旧形态 ``box_id`` / ``n_boxes`` 仍接受，
    自动转成「每段同一箱型同箱数」（内部同一个 ``reprice_order_segments``）。
    """
    oid = str(body.get("order_id") or "").strip()
    if not oid:
        raise ValueError("请提供订单号")
    params = body.get("params") or {}
    base = body.get("base_result")
    if isinstance(base, dict) and base.get("comparisons"):
        result = json.loads(json.dumps(base, ensure_ascii=False))
    else:
        result = simulate(params)["result"]
    ctx, _cfg = build_ctx(params)
    rate_index = B.build_rate_index(ctx["rates"], [], [])
    before = _others_fingerprint(result, oid)
    c_sel, p_sel = _selected_proposal(result, oid)

    segs = body.get("segments")
    manual = body.get("manual") or body.get("release")
    manual_quote = None
    if manual and (manual.get("segments") or []):
        # v7：人工指定 / 人工填写单价（A 档 / B 档统一入口，与 /api/recalc_order 同函数）
        specs = _resolve_manual_specs(manual["segments"], ctx, result, oid,
                                      manual.get("order_fields"))
        rec = ADP.reprice_manual_order(
            result, oid, specs, rate_index, ctx["volume_map"], R.B.RuleConfig(),
            supplier_id=manual.get("supplier_id"),
            order_ids=_order_ids(ctx["raw_orders"]),
            missing_fields=manual.get("missing_fields") or [],
            order_fields=manual.get("order_fields") or {})
        amount, dispatch_rows = rec.total_amount, rec.dispatch_rows
        saved_at, manually = rec.saved_at, True
        manual_quote = rec.manual_quote
    elif segs and CC.manual_ok(p_sel):
        # v8：已放行票再次改箱型/箱数 —— 合并进 manual_quote，保留其他温区
        q = p_sel.get("manual_quote") or {}
        merged = _released_merge_segments(p_sel, segs)
        specs = _resolve_manual_specs(merged, ctx, result, oid,
                                      q.get("order_fields"))
        rec = ADP.reprice_manual_order(
            result, oid, specs, rate_index, ctx["volume_map"], R.B.RuleConfig(),
            supplier_id=(c_sel or {}).get("selected_supplier"),
            order_ids=_order_ids(ctx["raw_orders"]),
            missing_fields=q.get("missing_fields") or [],
            order_fields=q.get("order_fields") or {})
        amount, dispatch_rows = rec.total_amount, rec.dispatch_rows
        saved_at, manually = rec.saved_at, True
        manual_quote = rec.manual_quote
    elif segs:
        rec = ADP.reprice_order_segments(
            result, oid, segs, rate_index, ctx["volume_map"], R.B.RuleConfig())
        _sync_universe(result, oid)
        amount, dispatch_rows = rec.total_amount, rec.dispatch_rows
        saved_at, manually = rec.saved_at, True
    else:
        box_id = str(body.get("box_id") or "").strip()
        try:
            n_boxes = int(body.get("n_boxes") or 0)
        except (TypeError, ValueError):
            raise ADP.RecalcRejected("N_BOXES_INVALID", RECALC_ERRORS["N_BOXES_INVALID"],
                                     {"order_id": oid})
        if not box_id or n_boxes <= 0:
            raise ValueError("请提供订单号、箱型与正整数箱数")
        patch = ADP.reprice_single_order(
            result, oid, box_id, n_boxes, rate_index, ctx["volume_map"],
            R.B.RuleConfig())
        amount, dispatch_rows = patch.amount, patch.dispatch_rows
        saved_at, manually = patch.saved_at, patch.manually_adjusted

    names = _names_from_ctx(ctx)
    return {
        "order_id": oid, "amount": amount,
        "dispatch_rows": dispatch_rows,
        "manually_adjusted": manually,
        "saved_at": saved_at,
        "other_orders_unchanged": _others_fingerprint(result, oid) == before,
        "result": result,
        # ★ v6 新增
        "block": _one_block(oid, result, ctx, names, rate_index),
        "cost_summary": _cost_summary(result, _order_ids(ctx["raw_orders"])),
        # ★ v7 新增：人工放行留痕（前端据此把该票切到「人工指定·已计入」）
        "manual_quote": manual_quote,
        "released": bool(manual_quote and manual_quote.get("released")),
    }


def recalc_order(body):
    """POST /api/recalc_order：只重算一票（不跑 run_scope，其他订单零触碰）。

    请求 ``{order_id, supplier_id?, segments?, params?, base_result}``；
    带 ``base_result`` 走快路径（不再模拟全批），缺失才 ``simulate()`` 兜底并标
    ``slow_path``。校验失败抛 :class:`v5_adapter.RecalcRejected`（**零写入**）。
    """
    t0 = time.perf_counter()
    oid = str(body.get("order_id") or "").strip()
    if not oid:
        raise ADP.RecalcRejected("ORDER_NOT_FOUND", RECALC_ERRORS["ORDER_NOT_FOUND"],
                                 {"order_id": oid})
    params = body.get("params") or {}
    base = body.get("base_result")
    slow = False
    if isinstance(base, dict) and base.get("comparisons"):
        result = json.loads(json.dumps(base, ensure_ascii=False))
    else:
        result = simulate(params)["result"]
        slow = True
    ctx, _cfg = build_ctx(params)
    rate_index = B.build_rate_index(ctx["rates"], [], [])
    names = _names_from_ctx(ctx)
    c = next((x for x in (result.get("comparisons") or [])
              if x.get("order_id") == oid), None)
    manual = body.get("manual") or body.get("release")
    manual_segs = (manual or {}).get("segments") or []
    if c is None and not manual_segs:
        raise ADP.RecalcRejected("ORDER_NOT_FOUND", RECALC_ERRORS["ORDER_NOT_FOUND"],
                                 {"order_id": oid})

    before = _others_fingerprint(result, oid)
    manual_quote = None
    if manual_segs:
        # ★ v7 人工指定 / 人工填写单价：所有异常票都可赋值（A 档 box / B 档 missing_data）。
        # 红级被整行剔除的票在 comparisons 里没有块，由适配层补最小壳后计价。
        specs = _resolve_manual_specs(manual_segs, ctx, result, oid,
                                      (manual or {}).get("order_fields"))
        rec = ADP.reprice_manual_order(
            result, oid, specs, rate_index, ctx["volume_map"], R.B.RuleConfig(),
            supplier_id=(manual or {}).get("supplier_id"),
            order_ids=_order_ids(ctx["raw_orders"]),
            missing_fields=(manual or {}).get("missing_fields") or [],
            order_fields=(manual or {}).get("order_fields") or {})
        manual_quote = rec.manual_quote
        switched = False
        c = next((x for x in (result.get("comparisons") or [])
                  if x.get("order_id") == oid), None)
    else:
        p_sel = next((x for x in c.get("proposals") or []
                      if x.get("supplier_id") == c.get("selected_supplier")), None)
        new_sid = str(body.get("supplier_id") or "").strip()
        switched = bool(new_sid and new_sid != c.get("selected_supplier"))
        if switched:
            p_new = next((x for x in c.get("proposals") or []
                          if x.get("supplier_id") == new_sid), None)
            if p_new is None:
                raise ADP.RecalcRejected("PROPOSAL_NOT_FOUND",
                                         RECALC_ERRORS["PROPOSAL_NOT_FOUND"],
                                         {"order_id": oid, "supplier_id": new_sid})
            c["selected_supplier"] = new_sid
            c["selection_source"] = "manual"
            c["selected_complete"] = bool(p_new.get("complete"))
            for x in c.get("proposals") or []:
                x["is_selected"] = (x.get("supplier_id") == new_sid)

        if CC.manual_ok(p_sel) and not switched:
            # v8：已放行票的内联改箱型/箱数 —— 合并进人工段后重算，
            # **不能**回落 reprice_order_segments（那会把 complete=false 的
            # 人工票判成 under_constraint=false，整票金额置空/倒退红级）。
            q = p_sel.get("manual_quote") or {}
            merged = _released_merge_segments(p_sel, body.get("segments") or [])
            specs = _resolve_manual_specs(merged, ctx, result, oid,
                                          q.get("order_fields"))
            rec = ADP.reprice_manual_order(
                result, oid, specs, rate_index, ctx["volume_map"], R.B.RuleConfig(),
                supplier_id=c.get("selected_supplier"),
                order_ids=_order_ids(ctx["raw_orders"]),
                missing_fields=q.get("missing_fields") or [],
                order_fields=q.get("order_fields") or {})
            manual_quote = rec.manual_quote
        else:
            # Q4：切供应商一律用新供应商的推荐段（唯一清空 savedSegments 的路径）
            segs = [] if switched else (body.get("segments") or [])
            rec = ADP.reprice_order_segments(
                result, oid, segs, rate_index, ctx["volume_map"], R.B.RuleConfig(),
                supplier_id=c.get("selected_supplier"))
            if switched:
                result["dispatch"] = []
                for x in result.get("comparisons") or []:
                    result["dispatch"].extend(B.build_dispatch(x, R.B.RuleConfig()))
            _sync_universe(result, oid)

    block = _one_block(oid, result, ctx, names, rate_index)
    if switched:
        block["status"]["state"] = "clean"
        block["status"]["manual_adjusted"] = False
        block["status"]["saved_at"] = ""
    data = {
        "order_id": oid,
        "supplier_id": (c or {}).get("selected_supplier") or rec.supplier_id,
        "block": block,
        "segments": block["segments"],
        "proposals": [asdict(x) for x in rec.proposals],
        "total_amount": block["total_amount"],
        "best": rec.best,
        "worst": rec.worst,
        "cost_summary": _cost_summary(result, _order_ids(ctx["raw_orders"])),
        "manually_adjusted": True,
        "saved_at": rec.saved_at,
        "other_orders_unchanged": _others_fingerprint(result, oid) == before,
        "elapsed_ms": int((time.perf_counter() - t0) * 1000),
        "switched": switched,
        # ★ v7 新增
        "manual_quote": manual_quote,
        "released": bool(manual_quote and manual_quote.get("released")),
        "result_comparisons": result.get("comparisons") or [],
    }
    if slow:
        data["slow_path"] = True
    return data


def sample_orders_50():
    """GET /api/sample_orders_50：50 条示例订单（35 列）+ 场景标签 + 覆盖度。"""
    data = SM.build_sample_orders50()
    return {"rows": data["rows"], "tags": data["tags"],
            "coverage": SM.coverage_report()}


def _demo_regression():
    """实测 run_demo 的 35/35（纯内存，不改数据目录）。"""
    try:
        import run_demo as RD
        c = RD.load_all()
        r = RD.run_pipeline(c, {"O004": "S1"})
        r2 = RD.run_pipeline(c, {"O004": "S1"})
        ck = RD.verify(c, r, r2)
        return {"passed": sum(1 for x in ck if x["pass"]), "total": len(ck)}
    except Exception as exc:
        return {"passed": 0, "total": 35, "error": str(exc)}


def _ext_regression():
    """实测 verify_extensibility 的 5/5（临时文件由该函数 finally 清理）。"""
    try:
        import verify_extensibility as VE
        rc = VE.main()
        return {"passed": 5 if rc == 0 else 0, "total": 5}
    except Exception as exc:
        return {"passed": 0, "total": 5, "error": str(exc)}


def _v6_segment_checks():
    """段级重算自证：P001 基线 / 只改一段箱数 / 无报价零写入 / 包装等价性。"""
    out = []

    def chk(name, cond, detail=""):
        out.append({"name": name, "pass": bool(cond), "detail": str(detail)})

    try:
        rows = D.sample_orders()
        ctx, _cfg = build_ctx({"alpha": "0.80", "order_rows": rows})
        ri = B.build_rate_index(ctx["rates"], [], [])
        sim = simulate({"alpha": "0.80", "order_rows": rows})
        result = sim["result"]
        c0 = result["comparisons"][0]
        oid = c0["order_id"]
        zmap = {u["zone_id"]: u["unit_id"] for u in result["units"]
                if u["order_id"] == oid}
        base = [{"unit_id": zmap["Z_2_8"], "box_id": "BX130", "n_boxes": 1},
                {"unit_id": zmap["Z_15_25"], "box_id": "BX28", "n_boxes": 1}]
        r0 = copy.deepcopy(result)
        o0 = ADP.reprice_order_segments(r0, oid, base, ri, ctx["volume_map"],
                                       R.B.RuleConfig(), supplier_id="S2")
        chk("v6-seg-01 P001 两温区基线 = 864.90（585.90 + 279.00）",
            o0.total_amount == "864.90", o0.total_amount)
        r1 = copy.deepcopy(result)
        o1 = ADP.reprice_order_segments(
            r1, oid, [{"unit_id": zmap["Z_2_8"], "box_id": "BX130", "n_boxes": 3}],
            ri, ctx["volume_map"], R.B.RuleConfig(), supplier_id="S2")
        chk("v6-seg-02 只改 2-8℃ 箱数 3 → 2036.70（非两段同乘的 2594.7）",
            o1.total_amount == "2036.70", o1.total_amount)
        before = V.canonical_json(result)
        try:
            ADP.reprice_order_segments(
                result, oid,
                [{"unit_id": zmap["Z_15_25"], "box_id": "BX290", "n_boxes": 1}],
                ri, ctx["volume_map"], R.B.RuleConfig(), supplier_id="S2")
            chk("v6-seg-03 无报价箱型 → 拒绝", False, "未抛异常")
        except ADP.RecalcRejected as exc:
            chk("v6-seg-03 无报价箱型 → NO_RATE_FOR_BOX 且零写入",
                exc.code == "NO_RATE_FOR_BOX"
                and V.canonical_json(result) == before,
                f"{exc.code} / {exc.message}")
        r2 = copy.deepcopy(result)
        p0 = next(x for x in r2["comparisons"][0]["proposals"]
                  if x["supplier_id"] == c0["selected_supplier"])["total_amount"]
        patch = ADP.reprice_single_order(r2, oid, "BX56", 2, ri, ctx["volume_map"],
                                         R.B.RuleConfig())
        chk("v6-seg-04 v5 兼容包装仍返回 OrderPatch（五字段齐备）",
            set(patch.__dataclass_fields__) == {
                "order_id", "amount", "dispatch_rows", "manually_adjusted",
                "saved_at", "other_orders_unchanged"} and patch.amount != p0,
            f"{p0} → {patch.amount}")
    except Exception as exc:                     # 自检不得抛，只记失败
        chk("v6-seg-00 段级重算自检执行", False, repr(exc))
    return out


def _v6_cost_checks():
    """三成本真源自证：与逐票 min/max 手工统计逐字段相等。"""
    out = []

    def chk(name, cond, detail=""):
        out.append({"name": name, "pass": bool(cond), "detail": str(detail)})

    try:
        rows = SM.build_sample_orders50()["rows"]
        sim = simulate({"alpha": "0.80", "order_rows": rows})
        result = sim["result"]
        oids = _order_ids(rows)
        cs = CC.summarize_costs(result, oids)
        excluded_ids, fatal_ids = CC.blocked_orders(result)
        best_sum, worst_sum, covered = Decimal("0"), Decimal("0"), 0
        for c in result["comparisons"]:
            oid = c["order_id"]
            amts = [Decimal(p["total_amount"]) for p in c["proposals"]
                    if p["complete"] and p.get("under_constraint", True)
                    and p["total_amount"] not in (None, "")]
            if oid in excluded_ids or (oid in fatal_ids and not amts):
                continue                      # 红级票按同一口径不计入
            if amts:
                covered += 1
                best_sum += min(amts)
                worst_sum += max(amts)
        chk("v6-cost-01 best/worst = 逐票 min/max 之和",
            Decimal(cs.best) == best_sum.quantize(Decimal("0.01"))
            and Decimal(cs.worst) == worst_sum.quantize(Decimal("0.01")),
            f"{cs.best}/{cs.worst} vs {best_sum}/{worst_sum}")
        chk("v6-cost-02 covered + no_plan + blocked = 订单总数",
            cs.covered + cs.no_plan + cs.blocked == cs.total == len(oids),
            f"{cs.covered}+{cs.no_plan}+{cs.blocked}={cs.total}")
        rows5 = CC.summary_rows(cs)
        chk("v6-cost-03 成本汇总 7 行、第 2 列表头「金额（元）／票数」",
            len(rows5) == 7 and rows5[0][1] == "金额（元）／票数", rows5[0])
        chk("v6-cost-04 覆盖票数文案「覆盖 N/M 票」",
            rows5[5][1] == f"覆盖 {cs.covered}/{cs.total} 票", rows5[5][1])
        empty = {"comparisons": [], "rejects": [], "excluded": []}
        chk("v6-cost-05 全无方案 → comparable=False 且页面显示无可比方案",
            CC.summarize_costs(empty).comparable is False
            and CC.summary_rows(CC.summarize_costs(empty))[1][1] == "无可比方案",
            "无可比方案")
    except Exception as exc:
        chk("v6-cost-00 三成本自检执行", False, repr(exc))
    return out


def _v6_block_checks():
    """十四列块自证：段跨度 / 段温区配对 / 单价与报价一致 / 金额格式。"""
    out = []

    def chk(name, cond, detail=""):
        out.append({"name": name, "pass": bool(cond), "detail": str(detail)})

    try:
        rows = SM.build_sample_orders50()["rows"]
        ctx, _cfg = build_ctx({"alpha": "0.80", "order_rows": rows})
        ri = B.build_rate_index(ctx["rates"], [], [])
        sim = simulate({"alpha": "0.80", "order_rows": rows})
        result, blocks = sim["result"], sim["order_blocks"]
        unit_by_id = {u["unit_id"]: u for u in result["units"]}

        chk("v6-blk-01 每块段跨度合计 = 行数",
            all(sum(x["row_span"] for x in b["segments"]) == len(b["rows"])
                for b in blocks), f"{len(blocks)} 块")
        multi = [b for b in blocks if len(b["segments"]) >= 2]
        chk("v6-blk-02 多段块的段温区互不相同（未按下标/字符串排序错配）",
            bool(multi) and all(len({x["zone_id"] for x in b["segments"]})
                                == len(b["segments"]) for b in multi),
            f"多段块={len(multi)}")
        # 段的跨度必须严格覆盖「同一温区原始写法的连续行」，且同一温区的行已聚拢
        ok_zone = True
        for b in blocks:
            covered = []
            for x in b["segments"]:
                seg_rows = b["rows"][x["row_start"] - 1:
                                     x["row_start"] - 1 + x["row_span"]]
                labels = {r["zone_label"] for r in seg_rows}
                if len(labels) != 1 or not x["row_span"]:
                    ok_zone = False
                covered.extend(labels)
            if len(covered) != len(set(covered)):
                ok_zone = False
        chk("v6-blk-03 段跨度覆盖同一温区的连续行且温区不重复", ok_zone, "逐段核对")

        # A-09：段单箱金额 = 该 (供应商, 温区组, 箱型) → 体积档 → 线路报价单价
        bad = []
        for b in blocks:
            for x in b["segments"]:
                if not x["box_id"] or "," in x["box_id"] or not x["unit_price"]:
                    continue
                u = unit_by_id.get(x["unit_id"])
                if not u:
                    continue
                band = ctx["volume_map"].get(
                    (b["supplier_id"], u["group_id"], x["box_id"]))
                rate = ri.get((b["supplier_id"], u["group_id"], band,
                               u["origin_city"], u["dest_city"]))
                if not band or not rate:
                    continue
                if str(rate["price"]) != str(Decimal(x["unit_price"])):
                    bad.append((x["unit_id"], x["box_id"],
                                str(rate["price"]), x["unit_price"]))
        chk("v6-blk-04 段单箱金额与报价索引逐段相等（A-09）", not bad, bad[:3])

        ok_amt = True
        for b in blocks:
            for x in b["segments"]:
                if x["unit_price"] and not re.match(r"^\d+\.\d{2}$", x["unit_price"]):
                    ok_amt = False
            if b["total_amount"] and not re.match(r"^\d+\.\d{2}$", b["total_amount"]):
                ok_amt = False
        chk("v6-blk-05 单箱金额与整票金额均为 2 位小数", ok_amt, "格式核对")

        # A-10：块总金额 = 选中方案整单金额
        cmp_by_oid = {c["order_id"]: c for c in result["comparisons"]}
        ok_total = True
        for b in blocks:
            c = cmp_by_oid.get(b["order_id"])
            if not c:
                continue
            p_sel = next((p for p in c["proposals"]
                          if p["supplier_id"] == c.get("selected_supplier")), None)
            want = str((p_sel or {}).get("total_amount") or "")
            if (b["total_amount"] or "") != want:
                ok_total = False
        chk("v6-blk-06 块总金额 = 选中方案整单金额（A-10）", ok_total, "逐票核对")
    except Exception as exc:
        chk("v6-blk-00 十四列块自检执行", False, repr(exc))
    return out


_SELFTEST_LOCK = threading.Lock()


def _v7_checks():
    """v7 自证：12 列块 / 示例可见性 / 人工指定计费 / 全集三成本 / 导出说明列。"""
    out = []

    def chk(name, cond, detail=""):
        out.append({"name": name, "pass": bool(cond), "detail": str(detail)})

    try:
        chk("v7-01 块为 12 列且无方案编号/中心编号",
            len(BL.BLOCK_COLUMNS) == 12
            and "方案编号" not in BL.BLOCK_COLUMNS
            and "中心编号" not in BL.BLOCK_COLUMNS,
            len(BL.BLOCK_COLUMNS))
        chk("v7-02 合并键为 AC/H/L",
            tuple(BL.ROWSPAN_KEYS) == ("AC", "H", "L"), BL.ROWSPAN_KEYS)
        chk("v7-03 列宽合计 1008px（1366 视口不横滚）",
            sum(BL.COLUMN_WIDTHS) == 1008
            and len(BL.COLUMN_WIDTHS) == len(BL.BLOCK_COLUMNS),
            sum(BL.COLUMN_WIDTHS))

        saved = (EXAMPLE_QUOTES["loaded"], set(EXAMPLE_QUOTES["excluded"]))
        try:
            EXAMPLE_QUOTES["loaded"] = False
            EXAMPLE_QUOTES["excluded"] = set()
            st0 = state()
            chk("v7-04 未载入示例时三家示例报价默认隐藏",
                st0["suppliers"] == [] and st0["example_loaded"] is False
                and st0["quote_source"] == "none",
                f"{st0['suppliers']} / {st0['quote_source']}")
            ex = load_example()
            chk("v7-05 载入示例后三家报价出现且带 50 票订单（不自动跑模拟）",
                len(ex["state"]["suppliers"]) >= 3 and len(ex["rows"]) == 64
                and "cost_summary" not in ex,
                f"{ex['state']['suppliers']} / {len(ex['rows'])} 行")
            sid0 = sorted(ex["state"]["suppliers"])[0]
            cs = clear_supplier(sid0)["state"]
            chk("v7-06 逐个清除后该供应商从可见清单消失（文件仍在）",
                sid0 not in cs["suppliers"] and cs["example_excluded"],
                cs["example_excluded"])
        finally:
            EXAMPLE_QUOTES["loaded"], EXAMPLE_QUOTES["excluded"] = saved

        rows = SM.build_sample_orders50()["rows"]
        sim = simulate({"alpha": "0.80", "order_rows": rows})
        result = sim["result"]
        cs = sim["cost_summary"]
        chk("v7-07 50 票三成本保持 25143.26 / 25143.26 / 30018.16",
            (cs["best"], cs["current"], cs["worst"])
            == ("25143.26", "25143.26", "30018.16"),
            (cs["best"], cs["current"], cs["worst"]))
        chk("v7-08 全部异常块都可赋值（assignable=true）",
            all(b["assign"]["assignable"] for b in sim["order_blocks"]
                if not b["status"]["complete"]),
            sum(1 for b in sim["order_blocks"] if not b["status"]["complete"]))

        ctx, _cfg = build_ctx({"alpha": "0.80", "order_rows": rows})
        ri = B.build_rate_index(ctx["rates"], [], [])
        oid = "P132|1029|0010000032"
        r2 = json.loads(json.dumps(result, ensure_ascii=False))
        spec = ADP.ManualSpec(zone_id="Z_2_8", group_id="G1", box_id="BX130",
                              n_boxes=2, unit_id=oid, origin_city="苏州",
                              dest_city="北京", business_date="")
        rec = ADP.reprice_manual_order(r2, oid, [spec], ri, ctx["volume_map"],
                                       R.B.RuleConfig(), supplier_id="S2",
                                       order_ids=sim["order_ids"])
        chk("v7-09 A 档人工指定 2 箱按真实报价计价（585.90×2）",
            rec.total_amount == "1171.80" and rec.released,
            f"{rec.total_amount} / {(rec.manual_quote or {}).get('source')}")
        cs2 = CC.summarize_costs(r2, sim["order_ids"], result.get("_universe"))
        chk("v7-10 人工票计入 current/covered、不进 best/worst",
            cs2.covered == 37 and cs2.manual_released == 1
            and Decimal(cs2.best) == Decimal("25143.26")
            and Decimal(cs2.current) == Decimal("26315.06"),
            (cs2.covered, cs2.manual_released, cs2.best, cs2.current))
        chk("v7-11 覆盖+无方案+红级 = 总票数",
            cs2.covered + cs2.no_plan + cs2.blocked == cs2.total == 50,
            (cs2.covered, cs2.no_plan, cs2.blocked, cs2.total))

        r3 = json.loads(json.dumps(result, ensure_ascii=False))
        spec2 = ADP.ManualSpec(zone_id="Z_2_8", group_id="G1", box_id="BX130",
                               n_boxes=3, unit_id="P140|1031|0010000040",
                               unit_price="500", origin_city="苏州",
                               dest_city="宁波", business_date="")
        rec2 = ADP.reprice_manual_order(r3, "P140|1031|0010000040", [spec2], ri,
                                        ctx["volume_map"], R.B.RuleConfig(),
                                        supplier_id="S2", order_ids=sim["order_ids"],
                                        missing_fields=["单价（元/箱）"])
        chk("v7-12 B 档人工填写单价按 单价×箱数 计价（500×3）",
            rec2.total_amount == "1500.00"
            and (rec2.manual_quote or {}).get("source") == "人工填写单价",
            rec2.total_amount)
        try:
            bad = ADP.ManualSpec(zone_id="Z_2_8", group_id="G1", box_id="BX130",
                                 n_boxes=1, unit_id=oid, unit_price="")
            ADP.reprice_manual_order(
                json.loads(json.dumps(result, ensure_ascii=False)),
                "P140|1031|0010000040", [bad], ri, ctx["volume_map"],
                R.B.RuleConfig(), supplier_id="S2")
            chk("v7-13 B 档漏填单价被拦截", False, "未抛异常")
        except ADP.RecalcRejected as exc:
            chk("v7-13 B 档漏填单价被拦截（NO_RATE_FOR_BOX，不填 0）",
                exc.code == "NO_RATE_FOR_BOX", f"{exc.code}/{exc.message}")

        chk("v7-14 成本汇总第 5 行说明列已改为「计入成本的票数（含人工指定）」",
            CC.summary_rows(cs2)[5][2] == "计入成本的票数（含人工指定）",
            CC.summary_rows(cs2)[5])
        chk("v7-15 每块带 anomaly / assign / supplier_options / box_catalog 四键",
            all({"anomaly", "assign", "supplier_options", "box_catalog"} <= set(b)
                for b in sim["order_blocks"]), f"{len(sim['order_blocks'])} 块")
    except Exception as exc:                     # 自检不得抛，只记失败
        chk("v7-00 v7 自检执行", False, repr(exc))
    return out


def selftest():
    """29 条原断言一条不改 + Backup 7/7 独立分组 + 35/35、5/5 实测统计。"""
    with _SELFTEST_LOCK:
        ctx = R.load_all()  # 通道 S：无参，只读内置 22 列英文样本
        scopes = ["multi"] + [f"single:{s}" for s in ctx["suppliers"]]
        results = {sc: R.run_scope(ctx, sc) for sc in scopes}
        results["_multi_repeat"] = R.run_scope(ctx, "multi")
        checks = R.verify(ctx, results, R.run_t27(ctx))
        backup = SCH.run_backup_cases()
        # 展示副本：断言名/明细里的内部标识符全部转中文，页面不出现任何代码；
        # ``checks`` 本体保持 R.verify 原样，供 QA 逐条比对（29 条一条不改）。
        checks_display = [{"name": SCH.scrub_internal_codes(c["name"]),
                           "pass": c["pass"]} for c in checks]
        return {
            "checks": checks,
            "checks_display": checks_display,
            "passed": sum(c["pass"] for c in checks), "total": len(checks),
            "backup_checks": backup,
            "backup_passed": sum(c["pass"] for c in backup),
            "backup_total": len(backup),
            "demo": _demo_regression(),
            "extensibility": _ext_regression(),
            "snapshot_sha256": results["multi"]["batch"]["snapshot_sha256"],
            # ★ v6 并列分组（29 条原断言、结构、passed/total 一律不动）
            "v6": {
                "coverage": SM.assert_coverage(behavior=True),
                "segments": _v6_segment_checks(),
                "cost": _v6_cost_checks(),
                "blocks": _v6_block_checks(),
            },
            # ★ v7 并列分组（v6 分组与 29 条原断言一律不动）
            "v7": {"checks": _v7_checks()},
        }


class Handler(BaseHTTPRequestHandler):
    server_version = "BoxWorkbench/6.0"

    def log_message(self, fmt, *args):
        sys.stderr.write("  %s\n" % (fmt % args))

    def _bytes(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._bytes(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def _fail(self, exc, code=400):
        """失败响应：顶层 ``code`` 为 v6 新增（v5 只读 ok / error，向后兼容）。"""
        payload = {"ok": False, "error": str(exc)}
        rcode = getattr(exc, "code", None)
        if rcode:
            payload["code"] = rcode
            payload["data"] = dict(getattr(exc, "detail", None) or {})
            status = RECALC_HTTP.get(rcode)
            if status:
                code = status
        else:
            payload["code"] = ("NOT_FOUND" if code == 404
                               else ("INTERNAL" if code >= 500 else "BAD_REQUEST"))
        self._json(payload, code)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        try:
            if u.path in ("/", "/index.html"):
                self._bytes(200, HTML.read_bytes(), "text/html; charset=utf-8")
            elif u.path == "/api/state":
                self._json({"ok": True, "data": state()})
            elif u.path == "/api/preview":
                self._json({"ok": True, "data": preview(
                    q.get("kind", [""])[0], q.get("file", [None])[0],
                    q.get("alpha", [None])[0])})
            elif u.path == "/api/sample_orders":
                self._json({"ok": True, "data": D.sample_orders()})
            elif u.path == "/api/sample_orders_50":
                self._json({"ok": True, "data": sample_orders_50()})
            elif u.path == "/api/template":
                name, blob = template_bytes(q.get("kind", [""])[0])
                self._bytes(200, blob,
                            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            {"Content-Disposition":
                             f"attachment; filename*=UTF-8''{urllib.parse.quote(name)}"})
            elif u.path == "/api/ping":
                self._json({"ok": True,
                            "data": {"status": "running", "version": SERVER_VERSION}})
            else:
                self._fail(FileNotFoundError(u.path), 404)
        except Exception as exc:
            self._fail(exc)

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length > MAX_UPLOAD_BYTES * 4:
                raise ValueError("请求体过大")
            body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
            if u.path == "/api/parse_order":
                data = parse_order(body["filename"], body["content_b64"])
            elif u.path == "/api/upload":
                data = upload(body["kind"], body["filename"], body["content_b64"])
            elif u.path == "/api/upload_batch":
                data = upload_batch(body["kind"], body["files"])
            elif u.path == "/api/reset":
                data = reset(body.get("kind"))
            elif u.path == "/api/simulate":
                data = simulate(body)
            elif u.path == "/api/save_order":
                data = save_order(body)
            elif u.path == "/api/recalc_order":
                data = recalc_order(body)
            elif u.path == "/api/selftest":
                data = selftest()
            elif u.path == "/api/load_example":
                data = load_example()
            elif u.path == "/api/clear_supplier":
                data = clear_supplier(body.get("supplier_id"))
            elif u.path == "/api/export":
                with tempfile.TemporaryDirectory() as td:
                    p = Path(td) / "export.xlsx"
                    params = body.get("params") or {}
                    sim = simulate(params)
                    sim["anomaly_edits"] = body.get("anomaly_edits") or {}
                    # v6：施加人工段约束（与 recalc 同一函数）后再算三成本，
                    # 前端回传的 cost_summary 只用于比对，绝不作为数据源（A-20）
                    segments = body.get("order_segments") or {}
                    releases = body.get("order_releases") or {}
                    if segments or releases:
                        ctx, _c = build_ctx(params)
                        ri = B.build_rate_index(ctx["rates"], [], [])
                        _apply_order_segments(sim["result"], segments, ri, ctx,
                                              R.B.RuleConfig())
                        _apply_order_releases(sim["result"], releases, ri, ctx,
                                              R.B.RuleConfig())
                        sim["order_blocks"] = _blocks(
                            sim["result"], ctx, _names_from_ctx(ctx), ri)
                    sim["cost_summary"] = _cost_summary(
                        sim["result"], sim.get("order_ids"))
                    client_summary = body.get("cost_summary")
                    if client_summary:
                        mism = CC.summary_diff(client_summary, sim["cost_summary"])
                        if mism:
                            raise CostSummaryMismatch(mism)
                    if body.get("kind") == "appointment":
                        E.appointment_workbook(p, sim,
                                               body.get("order_rows") or sim["raw_orders"])
                        name = "预约单.xlsx"
                    else:
                        E.result_workbook(p, sim, sim["result"].get("_universe"))
                        name = "模拟结果.xlsx"
                    blob = p.read_bytes()
                self._bytes(200, blob,
                            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            {"Content-Disposition":
                             f"attachment; filename*=UTF-8''{urllib.parse.quote(name)}"})
                return
            else:
                return self._fail(FileNotFoundError(u.path), 404)
            self._json({"ok": True, "data": data})
        except Exception as exc:
            self._fail(exc)


class Server(ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = True


def _probe(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=2) as r:
            j = json.loads(r.read())
            return j.get("ok") and j.get("data", {}).get("version") == SERVER_VERSION
    except Exception:
        return False


def main():
    UPLOADS.mkdir(parents=True, exist_ok=True)
    ensure_templates()
    srv, port = None, 18765
    for i in range(20):
        cand = 18765 + i
        try:
            candidate = Server(("127.0.0.1", cand), Handler)
        except OSError:
            continue
        th = threading.Thread(target=candidate.serve_forever, daemon=True)
        th.start()
        if _probe(cand):
            srv, port = candidate, cand
            break
        candidate.shutdown()
        candidate.server_close()
    if srv is None:
        raise SystemExit("18765–18784 端口均不可用")
    url = f"http://127.0.0.1:{port}/"
    print("=" * 66)
    print("箱型推荐工作台 v6 · 本地离线服务")
    print(f"访问地址: {url}")
    print(f"上传目录: {UPLOADS}\n模板目录: {TEMPLATES}")
    print("停止服务: 在本窗口按 Ctrl+C")
    print("=" * 66, flush=True)
    if "--no-browser" not in sys.argv:
        webbrowser.open(url)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n服务已停止。")
    finally:
        srv.shutdown()
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
