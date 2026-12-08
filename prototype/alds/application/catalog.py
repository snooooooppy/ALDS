"""数据目录用例：上传/校验/预览/状态/示例可见性/模板。"""
from __future__ import annotations

import base64
import re
import tempfile
from pathlib import Path

from alds.config import MAX_UPLOAD_BYTES
from alds.infra.files import _decode_csv, _kind_dir, _safe_name, list_uploads
from alds.infra.locks import kind_lock
from alds.infra.paths import DATA, QUOTES_SAMPLE, ROOT, TEMPLATES, UPLOADS
from alds.infra.tables import read_csv_rows, read_table, read_xlsx_rows, write_xlsx
from alds.domain.engine import V
from alds.domain import schema as SCH
from alds.adapters import channel_w as ADP
from alds.adapters import order_data as D
from alds.application import samples as SM
from alds.application import session
from alds.application.datasets import COLUMN_NOTES, DATASETS, ORDER_META

EXAMPLE_QUOTES = session.EXAMPLE_QUOTES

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
    with session.LOCK:
        loaded = bool(EXAMPLE_QUOTES["loaded"])
        excluded = set(EXAMPLE_QUOTES["excluded"])
    if not loaded:
        return []
    return [p for p in _sample_paths("quotes") if p.name not in excluded]


def _sample_supplier_map():
    """``{supplier_id: 示例报价文件名}``——逐个清除时定位文件用（只读、进程内缓存）。"""
    global _SAMPLE_SID_MAP
    with session.LOCK:
        if _SAMPLE_SID_MAP is not None:
            return dict(_SAMPLE_SID_MAP)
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
        return dict(out)


_SAMPLE_SID_MAP = None


def _visible_supplier_ids():
    """可见供应商编码集合；``None`` 表示「上传报价，不过滤」。

    R2 唯一判据：有上传报价 → 不过滤；无上传 → 必须载入示例且未被逐个清除。
    """
    if list_uploads("quotes"):
        return None
    with session.LOCK:
        loaded = bool(EXAMPLE_QUOTES["loaded"])
        excluded = set(EXAMPLE_QUOTES["excluded"])
    if not loaded:
        return set()
    m = _sample_supplier_map()
    return {sid for sid, name in m.items() if name not in excluded}


def load_example():
    """POST /api/load_example：一次载入「50 票订单 + 三家示例报价」（R1/R2）。

    硬口径：**不自动跑模拟**（R3：只有点「运行分配模拟」才生成新方案）；
    已上传真实报价时拒绝载入示例并给中文指引（不静默覆盖用户数据）。
    """
    if list_uploads("quotes"):
        raise ValueError("已上传自有报价：如需改用内置示例，请先在「供应商报价」卡片"
                         "点「清空本模块」，再点「载入示例」。")
    with session.LOCK:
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
    with session.LOCK:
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
    with session.LOCK:
        example_loaded = bool(EXAMPLE_QUOTES["loaded"])
        example_excluded = sorted(EXAMPLE_QUOTES["excluded"])
    # A 项：defaults 只暴露三项中的两项常量（供应商范围由 suppliers 提供），
    # 移除 load_threshold_T；B 项：后端固定 0.50 继续写快照，不在此暴露。
    return {"datasets": out, "lines": lines_meta,
            "suppliers": sorted(suppliers), "supplier_names": names,
            "example_loaded": example_loaded,
            "example_excluded": example_excluded,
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
    with kind_lock(kind):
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
    with kind_lock(kind):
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
        finally:
            for tmp, _, _ in pending:
                tmp.unlink(missing_ok=True)
    return {"kind": kind, "files": infos, "state": state()}


def reset(kind=None):
    keys = [kind] if kind else list(DATASETS)
    for k in keys:
        if k not in DATASETS:
            raise ValueError("未知数据类别")
        with kind_lock(k):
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


def build_ctx(params):
    """惰性代理：避免 catalog <-> context 的模块级循环依赖。"""
    from alds.application.context import build_ctx as _impl
    return _impl(params)
