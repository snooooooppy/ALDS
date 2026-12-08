"""自检与诊断：selftest 分组、示例订单端点、旧脚本回归适配。"""
from __future__ import annotations

import copy
import json
import re
import threading
from decimal import Decimal

from alds.domain.engine import B, R, V
from alds.domain import schema as SCH
from alds.domain import costs as CC
from alds.adapters import channel_w as ADP
from alds.adapters import order_data as D
from alds.adapters import legacy_scripts
from alds.application import order_blocks as BL
from alds.application import samples as SM
from alds.application.catalog import clear_supplier, load_example, state
from alds.application.session import EXAMPLE_QUOTES
from alds.application.simulation import _order_ids, build_ctx, simulate


def sample_orders_50():
    """GET /api/sample_orders_50：50 条示例订单（35 列）+ 场景标签 + 覆盖度。"""
    data = SM.build_sample_orders50()
    return {"rows": data["rows"], "tags": data["tags"],
            "coverage": SM.coverage_report()}


def _demo_regression():
    """实测 run_demo 的 35/35（延迟加载旧脚本，不进入启动图）。"""
    return legacy_scripts.demo_regression()


def _ext_regression():
    """实测 verify_extensibility 的 5/5（临时文件由其 finally 清理）。"""
    return legacy_scripts.ext_regression()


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
