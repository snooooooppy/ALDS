"""发运单元、产品体积、箱型几何数据与容量核对报表。"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal
from typing import Any

from alds.domain import engine as B

Q2 = Decimal("0.01")
Q4 = Decimal("0.0001")


@dataclass(frozen=True)
class VolumeRuleConfig:
    """发运规则与批次快照的元数据。"""

    rule_version: str = "rule-2026-12-07-v2-volume"
    engine_version: str = "Packvium"
    default_origin_city: str = "苏州"
    load_threshold_T: str = "0.50"  # 沿用，不复用为容积系数
    max_boxes_per_order: int = 5
    cross_zone_merge_forbidden: bool = True  # B2 法规硬约束，不可关闭
    one_order_one_supplier: bool = True  # B5 一票不拆多家
    amount_requires_box_volume_map: bool = True  # B1 映射开关
    surcharge_included: bool = False
    volume_sim_mode: str = "enforce_3d"
    product_volume_version: str = "PV-2026Q4-V1"
    box_geo_version: str = "GEO-2026Q4-V1"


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
        # 保留未确认折减系数的原始记录，供容量核对报表提示。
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
    v_max = 单元内最大单件体积（供容量报表交叉核对）。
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
# D5：max_qty 推导值只作交叉校验，不自动替代
# ---------------------------------------------------------------------------
def capacity_volume_crosscheck(unit, capacities, supplier_id, box_geo_index, cfg):
    """输出交叉校验行：derived_max_qty = floor(usable / v_max)。

    按人工上限对比推导数量，差异仅供展示，保留原值。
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
# 冻结快照 v2（含产品和箱型数据版本）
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
        "cross_zone_merge_forbidden": cfg.cross_zone_merge_forbidden,
        "one_order_one_supplier": cfg.one_order_one_supplier,
        "amount_requires_box_volume_map": cfg.amount_requires_box_volume_map,
        "surcharge_included": cfg.surcharge_included,
        "volume_sim_mode": cfg.volume_sim_mode,
        "product_volume_version": cfg.product_volume_version,
        "box_geo_version": cfg.box_geo_version,
        "product_volume_ref_list": sorted(product_volume_index.keys()),
        "box_geo_ref_list": sorted(f"{s}|{b}" for (s, b) in box_geo_index),
        "inputs_sha256": {k: _sha(canonical_data(v)) for k, v in sorted(inputs.items())},
        "rate_id_list": sorted(r["rate_id"] for r in rate_index.values()),
        "issue_count": len(issues),
    }
    payload["snapshot_sha256"] = _sha(canonical_data(payload))
    return payload


def canonical_data(obj: Any) -> Any:
    """Return a detached, JSON-compatible snapshot without encoding it as text."""
    if isinstance(obj, Decimal):
        return str(obj)
    if isinstance(obj, dict):
        return {
            str(k): canonical_data(v) for k, v in sorted(obj.items(), key=lambda kv: str(kv[0]))
        }
    if isinstance(obj, (list, tuple, set)):
        return [canonical_data(x) for x in obj]
    return obj


def _sha(obj):
    return hashlib.sha256(
        json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def canonical_json(obj):
    return json.dumps(
        canonical_data(obj), ensure_ascii=False, sort_keys=True, separators=(",", ":"), indent=2
    )
