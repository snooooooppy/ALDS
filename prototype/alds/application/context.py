"""上下文构造与 ``R.load_all`` 文件读取缓存。"""
from __future__ import annotations

import copy
from dataclasses import replace
from pathlib import Path

from alds.domain.engine import R, V
from alds.domain import schema as SCH
from alds.adapters import channel_w as ADP
from alds.adapters import order_data as D
from alds.application.catalog import _visible_supplier_ids, list_uploads
from alds.application.datasets import DATASETS
from alds.application.session import EXAMPLE_QUOTES, LOCK
from alds.infra.paths import DATA, QUOTES_SAMPLE, UPLOADS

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
    with LOCK:
        hit = _CTX_CACHE.get(key)
    if hit is not None:
        return hit
    ctx = R.load_all(base=DATA, quotes=quotes, overrides=overrides, cfg=cfg)
    with LOCK:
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
    with LOCK:
        example_loaded = bool(EXAMPLE_QUOTES["loaded"])
    if (vis_ids is not None and params.get("suppliers") is not None
            and example_loaded):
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
