# -*- coding: utf-8 -*-
"""临床冷链箱型智能推荐工具 —— 领域层（纯函数）。

本模块不 import 任何 UI / Excel / 网络库，只接受已解析好的 dict/list，
保证同一冻结输入必然得到同一结果（可复现四件套中的「领域层纯函数」）。

已落地的口径：
  B1 具名箱型建模，保留体积档字段；box_volume_map 未补齐 -> 不出金额、不出预约单
  B2 逐温区粒度；不同温区严禁混合运输（法规硬性，不可关闭）；单票多温区拆独立发运单元
  B3 起运城市默认苏州 + 逐票 override 留痕；线路缺价支持人工补录费率并留痕
  B5 多供应商并列比价 + 推荐最低价 + 人工选定；一票订单不拆给不同供应商
  通用 零静默 ImportIssue 分级、Decimal 归一、稳定排序、冻结快照
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from typing import Any

Q2 = Decimal("0.01")


# ---------------------------------------------------------------------------
# 规则配置（进批次快照；改任何一项都会影响历史批次回放）
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class RuleConfig:
    rule_version: str = "rule-2026-12-07-demo"
    engine_version: str = "boxrec-0.1.0"
    default_origin_city: str = "苏州"
    load_threshold_T: str = "0.50"
    max_boxes_per_order: int = 5
    allow_combo: bool = True
    # 以下为法规 / 用户拍板级硬约束，不提供关闭开关
    cross_zone_merge_forbidden: bool = True
    one_order_one_supplier: bool = True
    amount_requires_box_volume_map: bool = True
    surcharge_included: bool = False  # 分项费用本期不纳入总运费（A' 口径）

    @property
    def T(self):
        return Decimal(self.load_threshold_T)


# ---------------------------------------------------------------------------
# 显式报错对象：禁止 0 / 相邻值 / 默认区域 / 相邻温区价 静默填充
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Issue:
    file: str
    row: Any
    code: str
    severity: str  # FATAL / WARN / SKIP
    raw: str
    expected: str
    action: str

    def line(self):
        return (
            f"[{self.severity:<5}] {self.code:<28} file={self.file} row={self.row} "
            f"raw={self.raw!r} -> {self.action}"
        )


def mkissue(file, row, code, severity, raw, expected, action):
    return Issue(str(file), row, code, severity, str(raw), str(expected), str(action))


# ---------------------------------------------------------------------------
# 温区归一（覆盖真实数据里的 12 种写法）；业务温区字典由 run_demo 校验加载
# ---------------------------------------------------------------------------
_ZONE_CANON = {
    "2~8": ("Z_2_8", "G1", False),
    "15~25": ("Z_15_25", "G1", False),
    "20~25": ("Z_20_25", "G1", False),
    "20~30": ("Z_20_30", "G1", False),
    "-25~-15": ("Z_NEG25_15", "G1", False),
    "0~30": ("Z_0_30", "G2", False),
    "-100~-20": ("Z_DRYICE", "G3", True),  # 负20-负100℃ 归一后按升序
}


def _num(d: Decimal):
    """避免 Decimal.normalize() 把 100 写成 1E+2，破坏温区 canon key。"""
    if d == d.to_integral():
        return str(int(d))
    return format(d.normalize(), "f")


def zone_key_from_raw(raw: str):
    """把任意温区写法归一成 canon key（如 '2~8' / '-100~-20'）；失败返回 None。"""
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    s = re.sub(r"[（(][^）)]*[）)]", "", s)  # 剥离（含温度记录）/（干冰）等备注
    s = s.replace("整车温控", "").replace("\n", "").replace("含温度记录", "")
    s = s.replace("°C", "").replace("℃", "").replace("度", "")
    s = s.replace("～", "~").replace("–", "~").replace("—", "~").replace("-", "~")
    s = s.replace("负", "-")
    s = re.sub(r"\s+", "", s)
    m = re.fullmatch(r"(-?\d+(?:\.\d+)?)~(-?\d+(?:\.\d+)?)", s)
    if not m:
        return None
    a, b = Decimal(m.group(1)), Decimal(m.group(2))
    lo, hi = (a, b) if a <= b else (b, a)
    return f"{_num(lo)}~{_num(hi)}"


def build_zone_registry(zone_rows: list):
    """从「业务温区字典.csv」构造 {canon_key: (zone_id, group_id, is_dry_ice)}。

    逐温区由数据驱动；同一报价组可含多个温区，但 zone_id 各自独立（B2）。
    """
    reg = {}
    for r in zone_rows:
        aliases = [a.strip() for a in str(r.get("raw_aliases", "")).split("|") if a.strip()]
        aliases.append(r.get("zone_name", ""))
        for a in aliases:
            key = zone_key_from_raw(a)
            if key:
                reg[key] = (
                    r["zone_id"],
                    r["price_zone_group_id"],
                    str(r.get("is_dry_ice", "N")).upper() in ("Y", "TRUE", "1"),
                )
    return reg


def norm_zone_token(raw: str, registry=None):
    """返回 (zone_id, group_id, is_dry_ice)；无法识别返回 None。"""
    key = zone_key_from_raw(raw)
    if key is None and registry and isinstance(raw, str):
        return registry.get(("label", raw.strip()))
    if key is None:
        return None
    hit = (registry or _ZONE_CANON).get(key)
    if not hit:
        return None
    zone_id, group_id, canon_dry = hit
    return (zone_id, group_id, ("干冰" in str(raw)) or canon_dry)


def split_zone_raw(raw: str):
    """订单单元格里的多温区用 | 分隔（避免与报价组名里的 / 混淆）。"""
    if raw is None:
        return []
    return [p.strip() for p in str(raw).split("|") if p.strip()]


# ---------------------------------------------------------------------------
# 城市归一：按地级市，不做省级猜测；映射失败红级阻断该票
# ---------------------------------------------------------------------------
PROVINCE_HINT = ("省", "自治区")


def norm_city(raw: str, region_dict: dict, file="orders", row="?"):
    s = (raw or "").strip()
    if not s:
        return None, mkissue(
            file, row, "CITY_EMPTY", "FATAL", raw, "非空的城市名", "红级阻断该票，进未纳入清单"
        )
    if s in region_dict:
        return region_dict[s], None
    if s.endswith("市") and s[:-1] in region_dict:
        return region_dict[s[:-1]], None
    if (s + "市") in region_dict:
        return region_dict[s + "市"], None
    if any(h in s for h in PROVINCE_HINT):
        return None, mkissue(
            file,
            row,
            "PROVINCE_LEVEL_NOT_CITY",
            "FATAL",
            s,
            "地级市/自治州/地区",
            "红级阻断：城市粒度不足，需人工补录到地级市",
        )
    return None, mkissue(
        file,
        row,
        "CITY_UNMAPPED",
        "FATAL",
        s,
        "区域字典中已登记的写法",
        "红级阻断该票，进未纳入清单（不得默认代填）",
    )


# ---------------------------------------------------------------------------
# B2 法规硬约束：不同温区绝不合并（无 override 参数，体现「不可关闭」）
# ---------------------------------------------------------------------------
class CrossZoneMergeForbidden(Exception):
    pass


def try_merge(u1: dict, u2: dict):
    """尝试把两个发运单元合并为一组。跨温区一律拒绝，不提供人工放行入口。"""
    if u1["zone_id"] != u2["zone_id"]:
        raise CrossZoneMergeForbidden(
            f"CROSS_ZONE_MERGE_FORBIDDEN: {u1['zone_id']} != {u2['zone_id']} "
            f"(orders {u1['order_id']} / {u2['order_id']}) —— 法规硬性要求，不可人工放行"
        )
    return [u1, u2]


def can_merge(u1: dict, u2: dict):
    if u1["zone_id"] != u2["zone_id"]:
        return False
    return (
        u1["origin_city"] == u2["origin_city"]
        and u1["dest_city"] == u2["dest_city"]
        and u1["business_date"] == u2["business_date"]
    )


# ---------------------------------------------------------------------------
# 发运单元构建（B3 起运城市 + B2 逐温区拆分）
# ---------------------------------------------------------------------------
def build_ship_units(
    orders: list, cfg: RuleConfig, region_dict: dict, issues: list, zone_registry=None
):
    units, excluded = [], []
    for o in sorted(orders, key=lambda x: str(x.get("order_id", ""))):
        oid = o.get("order_id", "?")
        dest, iss = norm_city(o.get("dest_city", ""), region_dict, "orders", oid)
        if iss:
            issues.append(iss)
            excluded.append({"order_id": oid, "reason": iss.code, "raw": o.get("dest_city", "")})
            continue

        ov = (o.get("origin_override") or "").strip()
        if ov:
            origin, iss2 = norm_city(ov, region_dict, "orders", oid)
            if iss2:
                issues.append(iss2)
                excluded.append({"order_id": oid, "reason": iss2.code, "raw": ov})
                continue
            origin_source = "override"
        else:
            origin = cfg.default_origin_city
            origin_source = "default"

        toks = split_zone_raw(o.get("zone_raw", ""))
        if not toks:
            issues.append(
                mkissue(
                    "orders",
                    oid,
                    "ZONE_EMPTY",
                    "FATAL",
                    o.get("zone_raw", ""),
                    "至少一个可识别温区",
                    "红级阻断该票",
                )
            )
            excluded.append({"order_id": oid, "reason": "ZONE_EMPTY", "raw": o.get("zone_raw", "")})
            continue

        parsed, bad = [], False
        for t in toks:
            hit = norm_zone_token(t, zone_registry)
            if hit is None:
                issues.append(
                    mkissue(
                        "orders",
                        oid,
                        "ZONE_PARSE_ERROR",
                        "FATAL",
                        t,
                        "12 种已登记写法之一",
                        "红级阻断，不得猜相邻温区",
                    )
                )
                bad = True
                break
            parsed.append(hit)
        if bad:
            excluded.append(
                {"order_id": oid, "reason": "ZONE_PARSE_ERROR", "raw": o.get("zone_raw", "")}
            )
            continue

        for i, (zone_id, group_id, is_dry) in enumerate(parsed, 1):
            units.append(
                {
                    "unit_id": f"{oid}#{i}" if len(parsed) > 1 else oid,
                    "order_id": oid,
                    "zone_id": zone_id,
                    "group_id": group_id,
                    "is_dry_ice": is_dry,
                    "project_id": o.get("project_id", ""),
                    "qty": int(Decimal(str(o.get("qty", "0")))),
                    "unit_name": o.get("unit", ""),
                    "dest_city": dest,
                    "origin_city": origin,
                    "origin_source": origin_source,
                    "business_date": o.get("business_date", ""),
                    "remark": o.get("remark", ""),
                }
            )
        if len(parsed) > 1:
            issues.append(
                mkissue(
                    "orders",
                    oid,
                    "MULTI_ZONE_SPLIT",
                    "WARN",
                    o.get("zone_raw", ""),
                    f"拆为 {len(parsed)} 个独立发运单元",
                    "逐温区分别选箱/查价/出预约单，不得合并",
                )
            )
    return units, excluded


# ---------------------------------------------------------------------------
# B1 选箱：具名箱型 + max_qty（数量容量），确定性排序 + 去重
# ---------------------------------------------------------------------------
def _ceil_div(a, b):
    return int((Decimal(a) / Decimal(b)).to_integral_value(rounding=ROUND_CEILING))


def select_boxes(qty: int, capacities: dict, cfg: RuleConfig):
    """capacities: {box_id: max_qty}（已按温区白名单过滤）。

    候选 = 单一箱型多箱 + 两种箱型组合；按 box 组成去重，sort_key 对应
    架构评审的 7 级 tuple（A' 口径下 ⑤总运费不参与）。
    """
    cands, seen = [], set()

    def add(boxes):
        boxes = [(b, n) for b, n in boxes if n > 0]
        key = tuple(sorted(boxes))
        if key in seen:
            return
        seen.add(key)
        n = sum(c for _, c in boxes)
        if n <= 0 or n > cfg.max_boxes_per_order:
            return
        total_cap = sum(int(capacities[b]) * c for b, c in boxes)
        if total_cap <= 0:
            return
        load = (Decimal(qty) / Decimal(total_cap)).quantize(Q2, rounding=ROUND_HALF_UP)
        n_over = n if load >= cfg.T else 0
        cands.append(_mkplan(boxes, n, load, n_over))

    ids = sorted(capacities.keys())
    valid = {b: int(capacities[b]) for b in ids if int(capacities[b]) > 0}

    # 单一箱型
    for b, c in valid.items():
        add([(b, _ceil_div(qty, c))])

    # 两箱型组合：大箱装 k 箱，余量用小箱补齐（小箱容量 < 大箱）
    if cfg.allow_combo:
        for b1, c1 in valid.items():
            k = qty // c1
            if k < 1 or k >= cfg.max_boxes_per_order:
                continue
            rest = qty - k * c1
            if rest <= 0:
                continue
            for b2, c2 in valid.items():
                if c2 >= c1:
                    continue
                n2 = _ceil_div(rest, c2)
                add([(b1, k), (b2, n2)])

    return cands


def _mkplan(boxes, n, load, n_over):
    # ① 硬约束(本层均通过) ② −总箱数 ③ 满足阈值箱数最多 ④ 总装载率最高 ⑥ box_id 序列
    key = (0, n, -n_over, -load, tuple(b for b, _ in boxes))
    return {"boxes": boxes, "n_boxes": n, "load_rate": load, "n_over_T": n_over, "sort_key": key}


def choose_boxes(qty, capacities, cfg):
    cands = select_boxes(qty, capacities, cfg)
    if not cands:
        return None
    return min(cands, key=lambda p: p["sort_key"])


# ---------------------------------------------------------------------------
# 费率索引（B3 人工补录留痕）
# ---------------------------------------------------------------------------
def _is_number(s):
    try:
        Decimal(str(s))
        return True
    except Exception:
        return False


def build_rate_index(rates: list, manual: list, issues: list):
    """index[(supplier_id, group_id, band_id, origin, dest)] = rate dict"""
    idx, seen = {}, {}
    for src, tag in ((rates, "quote"), (manual, "manual")):
        for r in src:
            if (r.get("price_type") or "per_band").strip() != "per_band":
                issues.append(
                    mkissue(
                        r.get("_file", "?"),
                        r.get("_row", "?"),
                        "SURCHARGE_NOT_CONSUMED",
                        "SKIP",
                        r.get("surcharge_type", ""),
                        "per_band 主网格",
                        "分项费用独立登记，本期不纳入总运费",
                    )
                )
                continue
            raw_price = (r.get("unit_price") or "").strip()
            if not _is_number(raw_price):
                issues.append(
                    mkissue(
                        r.get("_file", "?"),
                        r.get("_row", "?"),
                        "NON_NUMERIC_PRICE",
                        "SKIP",
                        raw_price,
                        "数字单价",
                        "置 NULL 进待人工确认清单，不得当 0 / 截断取数",
                    )
                )
                continue
            key = (
                r["supplier_id"].strip(),
                r["price_zone_group_id"].strip(),
                r["volume_band_id"].strip(),
                r["origin_city"].strip(),
                r["dest_city"].strip(),
            )
            if key in seen:
                issues.append(
                    mkissue(
                        r.get("_file", "?"),
                        r.get("_row", "?"),
                        "DUPLICATE_RATE",
                        "FATAL",
                        key,
                        "命中规则唯一",
                        "整批阻断该费率，禁止静默取其一",
                    )
                )
                continue
            seen[key] = True
            idx[key] = {
                "rate_id": f"{tag}:{r.get('_file', '?')}#{r.get('_row', '?')}",
                "price": Decimal(raw_price).quantize(Q2, rounding=ROUND_HALF_UP),
                "version": r.get("quote_version", ""),
                "effective_from": r.get("effective_from", ""),
                "currency": r.get("currency", "CNY"),
                "tax_included": r.get("tax_included", "UNKNOWN"),
                "rate_source": tag,
                "entered_by": r.get("entered_by", ""),
                "entered_at": r.get("entered_at", ""),
                "basis": r.get("basis", ""),
                "source_ref": r.get("source_ref", ""),
            }
    return idx


# ---------------------------------------------------------------------------
# 定价（B1 映射开关）
# ---------------------------------------------------------------------------
def price_unit(unit, plan, supplier_id, volume_map, rate_index, cfg, issues):
    line = {
        "unit_id": unit["unit_id"],
        "order_id": unit["order_id"],
        "zone_id": unit["zone_id"],
        "group_id": unit["group_id"],
        "origin_city": unit["origin_city"],
        "origin_source": unit["origin_source"],
        "dest_city": unit["dest_city"],
        "business_date": unit.get("business_date", ""),
        "qty": unit["qty"],
        "boxes": [{"box_id": b, "n": n} for b, n in plan["boxes"]],
        "n_boxes": plan["n_boxes"],
        "load_rate": str(plan["load_rate"]),
        "supplier_id": supplier_id,
        "amount": None,
        "rate_id": None,
        "band_id": None,
        "amount_status": "",
        "reason": "",
        "parts": [],
    }
    mapped = []
    for b, n in plan["boxes"]:
        band = volume_map.get((supplier_id, unit["group_id"], b))
        if not band:
            line["amount_status"] = "MAPPING_MISSING"
            line["reason"] = f"box_volume_map 缺 ({supplier_id}, {unit['group_id']}, {b})"
            if cfg.amount_requires_box_volume_map:
                issues.append(
                    mkissue(
                        "box_volume_map",
                        unit["unit_id"],
                        "MAPPING_MISSING",
                        "WARN",
                        f"{supplier_id}/{unit['group_id']}/{b}",
                        "具名箱型→体积档映射",
                        "不出金额、不出预约单（B1 开关）",
                    )
                )
                return line
        else:
            mapped.append((b, n, band))

    total = Decimal("0")
    for b, n, band in mapped:
        key = (supplier_id, unit["group_id"], band, unit["origin_city"], unit["dest_city"])
        rate = rate_index.get(key)
        if rate is None:
            line["amount_status"] = "NO_ROUTE_PRICE"
            line["reason"] = f"线路无有效报价 {key}"
            issues.append(
                mkissue(
                    "freight_rate",
                    unit["unit_id"],
                    "NO_ROUTE_PRICE",
                    "WARN",
                    key,
                    "唯一有效价或人工补录价",
                    "该供应商整票方案不完整，不参与推荐（并列展示并标原因）",
                )
            )
            return line
        amt = (rate["price"] * n).quantize(Q2, rounding=ROUND_HALF_UP)
        total += amt
        line["parts"].append(
            {
                "box_id": b,
                "n": n,
                "band_id": band,
                "rate_id": rate["rate_id"],
                "unit_price": str(rate["price"]),
                "amount": str(amt),
                "rate_source": rate["rate_source"],
            }
        )
    line["band_id"] = ",".join(sorted({p["band_id"] for p in line["parts"]}))
    line["rate_id"] = ",".join(sorted({p["rate_id"] for p in line["parts"]}))
    line["amount"] = str(total.quantize(Q2, rounding=ROUND_HALF_UP))
    line["amount_status"] = "OK"
    return line


# ---------------------------------------------------------------------------
# B5：多供应商并列比价 + 推荐最低价 + 人工选定（按「一票」为粒度）
# ---------------------------------------------------------------------------
def compare_suppliers(
    units,
    plans_by_unit,
    suppliers,
    volume_map,
    rate_index,
    cfg,
    issues,
    manual_selection=None,
    order_id="",
):
    """一票订单的所有发运单元由同一供应商承运；每家给出一个完整方案并列展示。

    manual_selection: 人工选定的 supplier_id 字符串（必须落在已展示方案内）；
    None 表示采用推荐。
    """
    proposals = []
    for sid in sorted(suppliers):
        lines, complete, reasons = [], True, []
        for u in units:
            plan = plans_by_unit[u["unit_id"]]
            ln = price_unit(u, plan, sid, volume_map, rate_index, cfg, issues)
            lines.append(ln)
            if ln["amount"] is None:
                complete = False
                reasons.append(f"{ln['unit_id']}:{ln['amount_status']}")
        total = None
        if complete:
            total = sum((Decimal(l["amount"]) for l in lines), Decimal("0")).quantize(
                Q2, rounding=ROUND_HALF_UP
            )
        proposals.append(
            {
                "supplier_id": sid,
                "one_order_one_supplier": True,  # 该方案内不出现第二家供应商
                "complete": complete,
                "total_amount": str(total) if total is not None else None,
                "incomplete_reasons": reasons,
                "lines": lines,
            }
        )

    eligible = [p for p in proposals if p["complete"]]
    recommended = (
        min(eligible, key=lambda p: (Decimal(p["total_amount"]), p["supplier_id"]))["supplier_id"]
        if eligible
        else None
    )
    shown_ids = [p["supplier_id"] for p in proposals]
    if manual_selection and manual_selection in shown_ids:
        selected, source = manual_selection, "manual"
    else:
        selected, source = recommended, "recommended_auto"

    for p in proposals:
        p["is_recommended"] = p["supplier_id"] == recommended
        p["is_selected"] = p["supplier_id"] == selected
    sel_prop = next((p for p in proposals if p["supplier_id"] == selected), None)
    return {
        "order_id": order_id,
        "proposals": proposals,
        "recommended_supplier": recommended,
        "selected_supplier": selected,
        "selection_source": source,
        "selected_complete": bool(sel_prop and sel_prop["complete"]),
    }


# ---------------------------------------------------------------------------
# 预约单：仅对「选定供应商 + 有金额」的行输出（B1 开关）
# ---------------------------------------------------------------------------
def build_dispatch(comparison, cfg):
    rows = []
    for p in comparison["proposals"]:
        if p["supplier_id"] != comparison["selected_supplier"]:
            continue
        for ln in p["lines"]:
            if ln["amount"] is None:
                continue
            rows.append(
                {
                    "order_id": ln["order_id"],
                    "supplier_id": p["supplier_id"],
                    "business_date": ln["business_date"],
                    "zone_id": ln["zone_id"],  # B2：分组键含逐温区，不可关闭
                    "origin_city": ln["origin_city"],
                    "dest_city": ln["dest_city"],
                    "unit_id": ln["unit_id"],
                    "box_id": ",".join(sorted({b["box_id"] for b in ln["boxes"]})),
                    "n_boxes": ln["n_boxes"],
                    "band_id": ln["band_id"],
                    "amount": ln["amount"],
                    "origin_source": ln["origin_source"],
                }
            )
    return sorted(
        rows,
        key=lambda r: (
            r["supplier_id"],
            r["business_date"],
            r["zone_id"],
            r["origin_city"],
            r["dest_city"],
            r["unit_id"],
            r["box_id"],
        ),
    )


# ---------------------------------------------------------------------------
# 冻结快照 + 可复现序列化
# ---------------------------------------------------------------------------
def freeze_snapshot(cfg, inputs: dict, rate_index, issues):
    payload = {
        "rule_version": cfg.rule_version,
        "engine_version": cfg.engine_version,
        "default_origin_city": cfg.default_origin_city,
        "load_threshold_T": cfg.load_threshold_T,
        "max_boxes_per_order": cfg.max_boxes_per_order,
        "allow_combo": cfg.allow_combo,
        "cross_zone_merge_forbidden": cfg.cross_zone_merge_forbidden,
        "one_order_one_supplier": cfg.one_order_one_supplier,
        "amount_requires_box_volume_map": cfg.amount_requires_box_volume_map,
        "surcharge_included": cfg.surcharge_included,
        "inputs_sha256": {k: _sha(_canon(v)) for k, v in sorted(inputs.items())},
        "rate_id_list": sorted(r["rate_id"] for r in rate_index.values()),
        "issue_count": len(issues),
    }
    payload["snapshot_sha256"] = _sha(_canon(payload))
    return payload


def _canon(obj):
    if isinstance(obj, Decimal):
        return str(obj)
    if isinstance(obj, dict):
        return {str(k): _canon(v) for k, v in sorted(obj.items(), key=lambda kv: str(kv[0]))}
    if isinstance(obj, (list, tuple, set)):
        return [_canon(x) for x in obj]
    return obj


def _sha(obj):
    return hashlib.sha256(
        json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def canonical_json(obj):
    return json.dumps(
        _canon(obj), ensure_ascii=False, sort_keys=True, separators=(",", ":"), indent=2
    )
