# -*- coding: utf-8 -*-
"""产品体积主数据 / 箱型几何 / 装箱模拟匹配 —— 领域层（纯函数）。

本轮把用户拍板的 D1–D5 全部落地，且**完全不改动 boxrec.py**（零回归保护）：
只 import 并复用它的纯函数（温区归一、城市归一、select_boxes 7 级字典序、
build_rate_index、price_unit、freeze_snapshot 的 _canon/_sha 等）。

落定口径：
  D1 体积模拟【前置过滤为主】：体积进 ① 四重硬约束——箱型级剔除(C_vol=0)
     + 方案级剔除(Σ体积>Σ有效容积)；选箱在剩余可行集里由原字典序产生。
     保留【冲突不静默可下钻】兜底：所有剔除/阻断都记原因码与明细到
     volume_reject_list；全不可行才红级阻断、不出预约单、不静默改选箱。
  D2 有效容积 = 内尺寸体积 × 系数（geo_source=inner_dims）；缺内尺寸才
     退化「标称容积 × 系数」并显式标 BOX_INNER_DIMS_MISSING。
  D3 P0 仅体积标量（volume_sim_mode=scalar），不启用每边 fit 前置剪枝。
  D4 以 sap_code 为主键；发运单元扩为【品规行列表】；同温区多 SAP 允许
     混装、逐 SAP 累加体积；max_qty 仍按 project_id×box 给、不按 SAP 拆。
  D5 max_qty 推导值仅交叉校验、经人工确认后生效、不自动替代；
     容积利用率只作展示/预警，不进字典序 ④。

零静默：缺值不填 0、不用相邻值、不猜单位、不静默改选箱；全部显式 issue_code。
全 Decimal，禁止 float 比较/累加。所有数值为模拟、非真实。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal
from typing import Any

from alds.domain import engine as B

Q2 = Decimal("0.01")
Q4 = Decimal("0.0001")

# D3：P0 只做体积标量，不启用每边 fit（不旋转、不坐标、不纳入组合变量）
VOLUME_SIM_MODE = "scalar"


@dataclass(frozen=True)
class VolumeRuleConfig:
    """基于 boxrec.RuleConfig 的 v2 配置：字段名兼容其纯函数的 duck typing。"""

    rule_version: str = "rule-2026-12-07-v2-volume"
    engine_version: str = "boxrec-0.2.0"  # 10 号 TP-21：算法实现变更须升版本
    default_origin_city: str = "苏州"
    load_threshold_T: str = "0.50"  # 沿用，不复用为容积系数
    max_boxes_per_order: int = 5
    allow_combo: bool = True
    cross_zone_merge_forbidden: bool = True  # B2 法规硬约束，不可关闭
    one_order_one_supplier: bool = True  # B5 一票不拆多家
    amount_requires_box_volume_map: bool = True  # B1 映射开关
    surcharge_included: bool = False
    volume_sim_mode: str = VOLUME_SIM_MODE
    product_volume_version: str = "PV-2026Q4-V1"
    box_geo_version: str = "GEO-2026Q4-V1"

    @property
    def T(self):
        return Decimal(self.load_threshold_T)


def _dec(s, default=None):
    try:
        return Decimal(str(s).strip())
    except Exception:
        return default


# ---------------------------------------------------------------------------
# F12 产品体积主数据索引（D4：sap_code 主键；零静默校验）
# ---------------------------------------------------------------------------
def build_product_volume_index(rows: list, issues: list):
    """{sap_code: {v, drug_name, project_id, unit, volume_source, ...}}。

    issue_code：DIM_NON_NUMERIC / DIM_UNIT_MISSING / ITEM_VOLUME_MISSING /
               VOLUME_SOURCE_CONFLICT / DUPLICATE_ITEM_VOLUME
    """
    idx, seen = {}, set()
    for i, r in enumerate(rows, 2):
        sap = (r.get("sap_code") or "").strip()
        file = "产品体积主数据.csv"
        if not sap:
            issues.append(
                B.mkissue(
                    file,
                    i,
                    "SAP_CODE_EMPTY",
                    "FATAL",
                    "",
                    "非空 sap_code",
                    "红级：该行整批阻断，不静默丢弃",
                )
            )
            continue
        key = (sap, (r.get("data_version") or "").strip())
        if key in seen:
            issues.append(
                B.mkissue(
                    file,
                    i,
                    "DUPLICATE_ITEM_VOLUME",
                    "FATAL",
                    key,
                    "同 sap_code+data_version 唯一",
                    "整批阻断，禁止静默取其一",
                )
            )
            continue
        seen.add(key)

        du = (r.get("dim_unit") or "").strip()
        if du not in ("mm", "cm"):
            issues.append(
                B.mkissue(
                    file,
                    i,
                    "DIM_UNIT_MISSING",
                    "FATAL",
                    du,
                    "mm / cm",
                    "该行进待维护清单，不做 mm<->cm 猜测",
                )
            )
            continue
        dims = []
        bad = False
        for col in ("length_mm", "width_mm", "height_mm"):
            v = _dec(r.get(col))
            if v is None or v <= 0:
                issues.append(
                    B.mkissue(
                        file,
                        i,
                        "DIM_NON_NUMERIC",
                        "FATAL",
                        r.get(col),
                        "正数尺寸",
                        f"{col} 缺失/非数值，不当 0",
                    )
                )
                bad = True
                break
            dims.append(v)
        if bad:
            continue

        div = Decimal(1_000_000) if du == "mm" else Decimal(1_000)
        calc = (dims[0] * dims[1] * dims[2] / div).quantize(Q4, rounding=ROUND_HALF_UP)

        eff_raw = (r.get("volume_l_per_unit") or "").strip()
        src = (r.get("volume_source") or "calc").strip()
        reason = (r.get("override_reason") or "").strip()
        if not eff_raw:
            issues.append(
                B.mkissue(
                    file,
                    i,
                    "ITEM_VOLUME_MISSING",
                    "FATAL",
                    eff_raw,
                    "生效单件体积",
                    "该品规显式标未维护，不进模拟、不被当 0",
                )
            )
            continue
        eff = _dec(eff_raw)
        if eff is None or eff <= 0:
            issues.append(
                B.mkissue(
                    file, i, "DIM_NON_NUMERIC", "FATAL", eff_raw, "正数体积", "不当 0、不截断取数"
                )
            )
            continue
        eff = eff.quantize(Q4, rounding=ROUND_HALF_UP)

        if src == "manual":
            if not reason:
                issues.append(
                    B.mkissue(
                        file,
                        i,
                        "VOLUME_SOURCE_CONFLICT",
                        "WARN",
                        f"calc={calc} manual={eff}",
                        "manual 须填 override_reason",
                        "人工覆盖缺留痕，仍以申报值生效但标 WARN",
                    )
                )
            elif abs(eff - calc) / calc > Decimal("0.05"):
                # 偏差 >5% 有 override_reason：合法人工覆盖，留痕可下钻
                pass
        else:
            if eff != calc:
                issues.append(
                    B.mkissue(
                        file,
                        i,
                        "VOLUME_SOURCE_CONFLICT",
                        "WARN",
                        f"calc={calc} filled={eff}",
                        "calc 应等于推导值",
                        "以工具重算值为准并留痕，不静默采用填报值",
                    )
                )
                eff = calc

        status = (r.get("status") or "生效").strip()
        if status != "生效":
            continue  # 停用/待核实不参与模拟，但保留可追溯
        idx[sap] = {
            "sap_code": sap,
            "drug_name": (r.get("drug_name") or "").strip(),
            "project_id": (r.get("project_id") or "").strip(),
            "unit": (r.get("unit") or "").strip(),
            "v": eff,
            "dim_volume_l_calc": calc,
            "volume_source": src,
            "override_reason": reason,
            "packaging_spec": (r.get("packaging_spec") or "").strip(),
            "data_version": key[1],
        }
    return idx


# ---------------------------------------------------------------------------
# F13 箱型几何规格索引（D2：有效容积 = 内尺寸体积 × 系数）
# ---------------------------------------------------------------------------
def build_box_geo_index(rows: list, issues: list):
    """{(supplier_id, box_id): {usable, nominal, inner, factor, geo_source, volume_check_ok}}。

    issue_code：FACTOR_OUT_OF_RANGE / BOX_INNER_DIMS_MISSING / ALPHA_UNCONFIRMED /
               GEO_SUPPLIER_AMBIGUOUS / EFFECTIVE_VOLUME_CONFLICT
    """
    idx = {}
    for i, r in enumerate(rows, 2):
        sid = (r.get("supplier_id") or "").strip()
        box = (r.get("box_id") or "").strip()
        file = "箱型几何规格.csv"
        if not sid or not box:
            issues.append(
                B.mkissue(
                    file,
                    i,
                    "GEO_KEY_EMPTY",
                    "FATAL",
                    (sid, box),
                    "supplier_id + box_id",
                    "该行整批阻断",
                )
            )
            continue
        if (sid, box) in idx:
            issues.append(
                B.mkissue(
                    file,
                    i,
                    "GEO_SUPPLIER_AMBIGUOUS",
                    "FATAL",
                    (sid, box),
                    "唯一规格行",
                    "整批阻断该箱型几何，转人工，不静默取其一",
                )
            )
            continue
        nominal = _dec(r.get("nominal_volume_l"))
        if nominal is None or nominal <= 0:
            issues.append(
                B.mkissue(
                    file,
                    i,
                    "DIM_NON_NUMERIC",
                    "FATAL",
                    r.get("nominal_volume_l"),
                    "正数标称容积",
                    "该箱型不进候选集",
                )
            )
            continue

        factor_raw = (r.get("volume_threshold_factor") or "").strip()
        # ALPHA_UNCONFIRMED：系数缺失 → 该箱型不参与体积模拟（黄级），
        # 但 volume_check_ok=False 而非硬剔除，保留 max_qty 主链路（D1 兜底 / T25）
        if not factor_raw:
            issues.append(
                B.mkissue(
                    file,
                    i,
                    "ALPHA_UNCONFIRMED",
                    "WARN",
                    (sid, box),
                    "供应商逐箱书面确认的系数",
                    "不参与体积模拟；不阻塞 max_qty 主链路",
                )
            )
            idx[(sid, box)] = {
                "supplier_id": sid,
                "box_id": box,
                "nominal_volume_l": nominal,
                "usable_volume_l": None,
                "factor": None,
                "geo_source": "unconfirmed",
                "inner": (None, None, None),
                "volume_check_ok": False,
                "status": (r.get("status") or "").strip(),
            }
            continue
        factor = _dec(factor_raw)
        if factor is None or factor <= 0 or factor > 1:
            issues.append(
                B.mkissue(
                    file,
                    i,
                    "FACTOR_OUT_OF_RANGE",
                    "FATAL",
                    factor_raw,
                    "0 < f <= 1",
                    "该箱型不进候选集；不默认 1.0/0.8",
                )
            )
            continue

        inner, has_inner = [], True
        for col in ("inner_l_mm", "inner_w_mm", "inner_h_mm"):
            v = _dec(r.get(col))
            if v is None or v <= 0:
                has_inner = False
                break
            inner.append(v)
        du = (r.get("dim_unit") or "mm").strip()
        div = Decimal(1_000_000) if du == "mm" else Decimal(1_000)

        if has_inner and len(inner) == 3:
            # D2 主路径：内尺寸体积 × 系数
            inner_vol = inner[0] * inner[1] * inner[2] / div
            usable = (inner_vol * factor).quantize(Q2, rounding=ROUND_HALF_UP)
            geo_source = "inner_dims"
        else:
            # 退化路径：标称容积 × 系数，并显式标注
            issues.append(
                B.mkissue(
                    file,
                    i,
                    "BOX_INNER_DIMS_MISSING",
                    "WARN",
                    (sid, box),
                    "箱内尺寸 L/W/H",
                    "退化为标称容积×系数，不静默当 0",
                )
            )
            usable = (nominal * factor).quantize(Q2, rounding=ROUND_HALF_UP)
            geo_source = "nominal"

        filled = _dec(r.get("effective_volume_l"))
        if filled is not None and filled != usable:
            issues.append(
                B.mkissue(
                    file,
                    i,
                    "EFFECTIVE_VOLUME_CONFLICT",
                    "WARN",
                    f"filled={filled} recalc={usable}",
                    "填报值应等于重算值",
                    "以工具重算值为准并留痕",
                )
            )
        idx[(sid, box)] = {
            "supplier_id": sid,
            "box_id": box,
            "nominal_volume_l": nominal,
            "usable_volume_l": usable,
            "factor": factor.quantize(Q4, rounding=ROUND_HALF_UP),
            "geo_source": geo_source,
            "inner": tuple(str(x) for x in inner)
            if has_inner and len(inner) == 3
            else (None, None, None),
            "volume_check_ok": True,
            "status": (r.get("status") or "").strip(),
        }
    return idx


# ---------------------------------------------------------------------------
# D4：发运单元扩为「品规行列表」；B2 逐温区拆分；逐 SAP 累加体积
# ---------------------------------------------------------------------------
def build_ship_units_v2(
    lines: list,
    pv_index: dict,
    cfg: VolumeRuleConfig,
    region_dict: dict,
    issues: list,
    zone_registry=None,
):
    """返回 (units, excluded)。

    unit.lines = 品规行列表（一个发运单元内同温区可含多个 sap_code）；
    qty_total = Σ 件数（供 max_qty 数量容量用）；
    total_volume_l = Σ(qty_s × v_s)（逐 SAP 累加，禁止按 project 取代表值）；
    v_max = 单元内最大单件体积（箱型级前置过滤用）。
    """
    buckets = {}
    excluded = []
    for i, r in enumerate(lines, 2):
        oid = (r.get("order_id") or "").strip()
        sap = (r.get("sap_code") or "").strip()
        file = "订单品规明细.csv"

        dest, iss = B.norm_city(r.get("dest_city", ""), region_dict, file, oid)
        if iss:
            issues.append(iss)
            excluded.append(
                {
                    "order_id": oid,
                    "reason": iss.code,
                    "raw": r.get("dest_city", ""),
                    "detail": "城市归一失败",
                }
            )
            continue
        ov = (r.get("origin_override") or "").strip()
        if ov:
            origin, iss2 = B.norm_city(ov, region_dict, file, oid)
            if iss2:
                issues.append(iss2)
                excluded.append(
                    {
                        "order_id": oid,
                        "reason": iss2.code,
                        "raw": ov,
                        "detail": "起点 override 归一失败",
                    }
                )
                continue
            origin_source = "override"
        else:
            origin, origin_source = cfg.default_origin_city, "default"

        toks = B.split_zone_raw(r.get("zone_raw", ""))
        if not toks:
            issues.append(
                B.mkissue(
                    file,
                    oid,
                    "ZONE_EMPTY",
                    "FATAL",
                    r.get("zone_raw", ""),
                    "至少一个可识别温区",
                    "红级阻断该行",
                )
            )
            excluded.append(
                {
                    "order_id": oid,
                    "reason": "ZONE_EMPTY",
                    "raw": r.get("zone_raw", ""),
                    "detail": "温区为空",
                }
            )
            continue
        hit = B.norm_zone_token(toks[0], zone_registry)
        if hit is None:
            issues.append(
                B.mkissue(
                    file,
                    oid,
                    "ZONE_PARSE_ERROR",
                    "FATAL",
                    toks[0],
                    "已登记温区写法",
                    "红级阻断，不猜相邻温区",
                )
            )
            excluded.append(
                {
                    "order_id": oid,
                    "reason": "ZONE_PARSE_ERROR",
                    "raw": toks[0],
                    "detail": "温区无法归一",
                }
            )
            continue
        zone_id, group_id, is_dry = hit
        if len(toks) > 1:
            issues.append(
                B.mkissue(
                    file,
                    oid,
                    "MULTI_ZONE_IN_LINE",
                    "FATAL",
                    toks,
                    "一行仅一个温区",
                    "多温区请拆成多行，不静默取第一个",
                )
            )
            continue

        qty = _dec(r.get("qty"))
        if qty is None or qty <= 0:
            issues.append(
                B.mkissue(
                    file, oid, "QTY_NON_NUMERIC", "FATAL", r.get("qty"), "正数件数", "红级阻断该行"
                )
            )
            continue
        qty = int(qty)

        # D4：订单侧直接以 sap_code 反查体积；A20 明确 project_id 与 sap_code 无映射关系
        pv = pv_index.get(sap)
        if pv is None:
            issues.append(
                B.mkissue(
                    file,
                    oid,
                    "SAP_UNMATCHED",
                    "FATAL",
                    sap,
                    "产品体积主数据中已生效的 sap_code",
                    "红级阻断该发运单元、进未纳入清单；不按 project_id 猜代表体积",
                )
            )
            excluded.append(
                {
                    "order_id": oid,
                    "reason": "SAP_UNMATCHED",
                    "raw": sap,
                    "detail": "订单 SAP 在产品体积主数据中无匹配（A20 无映射，不互推）",
                }
            )
            continue

        proj = (r.get("project_id") or "").strip()
        if not proj:
            issues.append(
                B.mkissue(
                    file,
                    oid,
                    "CAPACITY_KEY_MISSING",
                    "FATAL",
                    proj,
                    "非空 project_id（容量矩阵键）",
                    "红级阻断该行",
                )
            )
            continue

        bkey = (oid, zone_id)
        b = buckets.setdefault(
            bkey,
            {
                "unit_id": oid,
                "order_id": oid,
                "zone_id": zone_id,
                "group_id": group_id,
                "is_dry_ice": is_dry,
                "dest_city": dest,
                "origin_city": origin,
                "origin_source": origin_source,
                "business_date": (r.get("business_date") or "").strip(),
                "lines": [],
                "projects": set(),
            },
        )
        b["projects"].add(proj)
        vol = (pv["v"] * qty).quantize(Q4, rounding=ROUND_HALF_UP)
        b["lines"].append(
            {
                "line_no": (r.get("line_no") or "").strip(),
                "sap_code": sap,
                "drug_name": pv["drug_name"],
                "qty": qty,
                "unit": pv["unit"],
                "project_id": proj,
                "volume_l_per_unit": pv["v"],
                "volume_l": vol,
                "volume_source": pv["volume_source"],
                "override_reason": pv["override_reason"],
            }
        )

    # 同一发运单元内若出现多个 project_id：容量矩阵键歧义，红级阻断、不静默取其一
    units = []
    for (oid, zone_id), b in sorted(buckets.items()):
        if len(b["projects"]) != 1:
            issues.append(
                B.mkissue(
                    "订单品规明细.csv",
                    oid,
                    "CAPACITY_KEY_AMBIGUOUS",
                    "FATAL",
                    sorted(b["projects"]),
                    "单元内单一 project_id",
                    "红级阻断该发运单元；max_qty 仍按 project×box，不静默取其一",
                )
            )
            excluded.append(
                {
                    "order_id": oid,
                    "reason": "CAPACITY_KEY_AMBIGUOUS",
                    "raw": ",".join(sorted(b["projects"])),
                    "detail": "同温区多 SAP 行 project_id 不一致",
                }
            )
            continue
        lines_sorted = sorted(b["lines"], key=lambda x: (x["line_no"], x["sap_code"]))
        qty_total = sum(x["qty"] for x in lines_sorted)
        total_vol = sum((x["volume_l"] for x in lines_sorted), Decimal("0")).quantize(
            Q4, rounding=ROUND_HALF_UP
        )
        v_max = max(x["volume_l_per_unit"] for x in lines_sorted)
        units.append(
            {
                "unit_id": oid if zone_id == units_zone_first(buckets, oid) else f"{oid}#{zone_id}",
                "order_id": oid,
                "zone_id": zone_id,
                "group_id": b["group_id"],
                "is_dry_ice": b["is_dry_ice"],
                "project_id": next(iter(b["projects"])),
                "qty": qty_total,
                "lines": lines_sorted,
                "total_volume_l": total_vol,
                "v_max": v_max,
                "dest_city": b["dest_city"],
                "origin_city": b["origin_city"],
                "origin_source": b["origin_source"],
                "business_date": b["business_date"],
            }
        )
    # 同票多温区：所有单元 id 加 #zone 后缀，保证唯一且 B2 拆分可验证
    by_order = {}
    for u in units:
        by_order.setdefault(u["order_id"], []).append(u)
    for oid, us in by_order.items():
        if len(us) > 1:
            for u in us:
                u["unit_id"] = f"{oid}#{u['zone_id']}"
    return units, excluded


def units_zone_first(buckets, oid):
    """辅助：判断某票第一个温区（用于 unit_id 稳定性）。"""
    zs = sorted(z for (o, z) in buckets if o == oid)
    return zs[0] if zs else ""


# ---------------------------------------------------------------------------
# D1：体积前置过滤（① 四重硬约束）+ 冲突不静默可下钻兜底
# ---------------------------------------------------------------------------
def capacities_for(unit, supplier_id, cap_rows, allowed_by_zone, box_geo_index):
    """该供应商可用箱型 ∩ 温区白名单 ∩ 容量矩阵 → {box_id: max_qty}。

    D4：max_qty 仍按 project_id×box 给、不按 SAP 拆。
    新增功能：single 模式下只取该供应商【自己提供】的箱型（几何规格表里有行）。
    """
    allowed = allowed_by_zone.get(unit["zone_id"], set())
    provided = {box for (sid, box) in box_geo_index if sid == supplier_id}
    out = {}
    for r in cap_rows:
        box = r["box_id"]
        if r["project_id"] == unit["project_id"] and box in allowed and box in provided:
            out[box] = int(r["max_qty"])
    return out


def volume_prefilter(unit, capacities, supplier_id, box_geo_index, issues, rejects):
    """箱型级前置过滤：C_vol=0（单件最大体积 > 有效容积）的箱型直接剔除。

    返回 kept = {box_id: max_qty}。
    冲突不静默可下钻：每个被剔除/未验证箱型写 volume_reject_list（原因码 + 明细）。
    ALPHA_UNCONFIRMED / 几何缺失 → 不静默剔除，保留在候选集但标 volume_verified=False
    （不阻塞 max_qty 主链路，T25）。
    """
    kept = {}
    for box in sorted(capacities):
        geo = box_geo_index.get((supplier_id, box))
        base = {
            "unit_id": unit["unit_id"],
            "order_id": unit["order_id"],
            "supplier_id": supplier_id,
            "box_id": box,
            "zone_id": unit["zone_id"],
            "max_qty": capacities[box],
            "total_volume_l": str(unit["total_volume_l"]),
            "v_max": str(unit["v_max"]),
            "sap_lines": ";".join(f"{x['sap_code']}x{x['qty']}" for x in unit["lines"]),
        }
        if geo is None or not geo.get("volume_check_ok"):
            rejects.append(
                {
                    **base,
                    "reason_code": "ALPHA_UNCONFIRMED",
                    "severity": "WARN",
                    "usable_volume_l": "",
                    "inner_dims": "",
                    "factor": "",
                    "detail": "系数未确认/几何缺失：保留 max_qty 主链路，体积结论标未验证",
                    "action": "候选集保留，方案级标 volume_verified=False；不静默剔除",
                }
            )
            kept[box] = capacities[box]
            continue
        usable = geo["usable_volume_l"]
        if unit["v_max"] > usable:
            rejects.append(
                {
                    **base,
                    "reason_code": "VOLUME_INFEASIBLE",
                    "severity": "WARN",
                    "usable_volume_l": str(usable),
                    "inner_dims": "x".join(str(x) for x in geo["inner"]),
                    "factor": str(geo["factor"]),
                    "detail": f"单件最大体积 {unit['v_max']}L > 有效容积 {usable}L，C_vol=0",
                    "action": "① 硬约束前置剔除该箱型，不进 select_boxes；可下钻",
                }
            )
            continue
        kept[box] = capacities[box]
    return kept


def _plan_usable(plan, supplier_id, box_geo_index, issues):
    """Σ(n_j × usable_j)；含未验证箱型 → 返回 (总量, False)。"""
    total, verified = Decimal("0"), True
    for box, n in plan["boxes"]:
        geo = box_geo_index.get((supplier_id, box))
        if geo is None or not geo.get("volume_check_ok") or geo["usable_volume_l"] is None:
            verified = False
            continue
        total += geo["usable_volume_l"] * n
    return total.quantize(Q2, rounding=ROUND_HALF_UP), verified


def choose_boxes_with_volume(
    unit, capacities, supplier_id, box_geo_index, cfg: VolumeRuleConfig, issues, rejects
):
    """D1 主路径：前置过滤 → select_boxes（原 7 级字典序）→ 方案级体积剔除 → 取最优。

    - 箱型级过滤：volume_prefilter（C_vol=0 剔除）
    - 方案级过滤：Σ(qty_s×v_s) ≤ Σ(n_j × usable_j)，不满足剔除并记 VOLUME_OVER
    - 全不可行：返回 None + 红级 VOLUME_INFEASIBLE，不出预约单、不静默改选箱
    - 7 级字典序后 6 级字节不变：直接用 boxrec.select_boxes 生成的 sort_key
    - D5：容积利用率只作展示，不进字典序 ④
    """
    kept = volume_prefilter(unit, capacities, supplier_id, box_geo_index, issues, rejects)
    if not kept:
        issues.append(
            B.mkissue(
                "volume_sim",
                unit["unit_id"],
                "VOLUME_INFEASIBLE",
                "FATAL",
                supplier_id,
                "至少一个体积可行箱型",
                "红级阻断该单元、不出预约单；不静默改选箱、不降级",
            )
        )
        rejects.append(
            {
                "unit_id": unit["unit_id"],
                "order_id": unit["order_id"],
                "supplier_id": supplier_id,
                "box_id": "*",
                "zone_id": unit["zone_id"],
                "max_qty": "",
                "reason_code": "VOLUME_INFEASIBLE",
                "severity": "FATAL",
                "usable_volume_l": "",
                "inner_dims": "",
                "factor": "",
                "total_volume_l": str(unit["total_volume_l"]),
                "v_max": str(unit["v_max"]),
                "sap_lines": "",
                "detail": "候选集被体积前置过滤清空",
                "action": "红级阻断，进装不下清单；不静默改选箱",
            }
        )
        return None

    cands = B.select_boxes(unit["qty"], kept, cfg)
    survivors = []
    for p in cands:
        usable_total, verified = _plan_usable(p, supplier_id, box_geo_index, issues)
        if verified and unit["total_volume_l"] > usable_total:
            rejects.append(
                {
                    "unit_id": unit["unit_id"],
                    "order_id": unit["order_id"],
                    "supplier_id": supplier_id,
                    "box_id": ",".join(f"{b}x{n}" for b, n in p["boxes"]),
                    "zone_id": unit["zone_id"],
                    "max_qty": "",
                    "reason_code": "VOLUME_OVER",
                    "severity": "WARN",
                    "usable_volume_l": str(usable_total),
                    "inner_dims": "",
                    "factor": "",
                    "total_volume_l": str(unit["total_volume_l"]),
                    "v_max": str(unit["v_max"]),
                    "sap_lines": "",
                    "detail": f"方案 Σ体积 {unit['total_volume_l']}L > Σ有效容积 {usable_total}L",
                    "action": "① 硬约束候选阶段剔除该方案，不再事后判不可行；可下钻",
                }
            )
            continue
        p = dict(p)
        p["volume_verified"] = verified
        p["volume_usable_l"] = usable_total
        p["volume_utilization"] = (
            (unit["total_volume_l"] / usable_total).quantize(Q4, rounding=ROUND_HALF_UP)
            if verified and usable_total > 0
            else None
        )  # D5：仅展示/预警，不进 sort_key
        survivors.append(p)

    if not survivors:
        issues.append(
            B.mkissue(
                "volume_sim",
                unit["unit_id"],
                "VOLUME_INFEASIBLE",
                "FATAL",
                supplier_id,
                "至少一个体积可行方案",
                "红级阻断该单元、不出预约单；不静默改选箱、不拆给别家",
            )
        )
        rejects.append(
            {
                "unit_id": unit["unit_id"],
                "order_id": unit["order_id"],
                "supplier_id": supplier_id,
                "box_id": "*",
                "zone_id": unit["zone_id"],
                "max_qty": "",
                "reason_code": "VOLUME_INFEASIBLE",
                "severity": "FATAL",
                "usable_volume_l": "",
                "inner_dims": "",
                "factor": "",
                "total_volume_l": str(unit["total_volume_l"]),
                "v_max": str(unit["v_max"]),
                "sap_lines": "",
                "detail": "全部候选方案被方案级体积约束剔除",
                "action": "红级阻断，进装不下清单；不静默改选箱",
            }
        )
        return None
    return min(survivors, key=lambda p: p["sort_key"])


# ---------------------------------------------------------------------------
# D5：max_qty 推导值只作交叉校验，不自动替代
# ---------------------------------------------------------------------------
def capacity_volume_crosscheck(unit, capacities, supplier_id, box_geo_index, cfg):
    """输出交叉校验行：derived_max_qty = floor(usable / v_max)。

    capacity_source 恒为 manual（人工 max_qty 仍是算法唯一数量容量 C_qty）；
    derived_max_qty 仅展示，冲突标 conflict 并红级提示，但不自动写回、不进选箱。
    """
    out = []
    for box in sorted(capacities):
        geo = box_geo_index.get((supplier_id, box))
        derived, status, note = None, "unverified", ""
        if geo and geo.get("volume_check_ok") and geo["usable_volume_l"] is not None:
            derived = int(
                (geo["usable_volume_l"] / unit["v_max"]).to_integral_value(rounding=ROUND_FLOOR)
            )
            status = "consistent" if derived >= capacities[box] else "conflict"
            note = (
                "推导值 >= 人工值"
                if status == "consistent"
                else "推导值 < 人工值：仅提示人工确认，不自动替代（D5）"
            )
        out.append(
            {
                "unit_id": unit["unit_id"],
                "supplier_id": supplier_id,
                "box_id": box,
                "project_id": unit["project_id"],
                "v_max": str(unit["v_max"]),
                "manual_max_qty": capacities[box],
                "derived_max_qty": "" if derived is None else derived,
                "capacity_source": "manual",
                "cross_check_status": status,
                "usable_volume_l": ""
                if not geo or geo["usable_volume_l"] is None
                else str(geo["usable_volume_l"]),
                "note": note or "系数未确认/几何缺失，不做推导",
            }
        )
    return out


# ---------------------------------------------------------------------------
# 新增功能：supplier_scope = multi / single:<sid>
# ---------------------------------------------------------------------------
def resolve_scope(scope: str, suppliers: list):
    """返回 (模式, 参与供应商列表)。非法 scope 显式报错，不静默回退。"""
    if scope == "multi":
        return "multi", sorted(suppliers)
    if scope.startswith("single:"):
        sid = scope.split(":", 1)[1].strip()
        if sid not in suppliers:
            raise ValueError(f"SCOPE_SUPPLIER_UNKNOWN: {sid} 不在供应商清单 {suppliers}")
        return "single", [sid]
    raise ValueError(f"SCOPE_INVALID: {scope}（仅 multi / single:<sid>）")


# ---------------------------------------------------------------------------
# 冻结快照 v2（在 boxrec.freeze_snapshot 基础上加体积版本字段）
# ---------------------------------------------------------------------------
def freeze_snapshot_v2(
    cfg: VolumeRuleConfig, inputs: dict, rate_index, issues, product_volume_index, box_geo_index
):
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
        "volume_sim_mode": cfg.volume_sim_mode,  # D3
        "product_volume_version": cfg.product_volume_version,
        "box_geo_version": cfg.box_geo_version,
        "product_volume_ref_list": sorted(product_volume_index.keys()),
        "box_geo_ref_list": sorted(f"{s}|{b}" for (s, b) in box_geo_index),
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
