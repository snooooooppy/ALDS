# -*- coding: utf-8 -*-
"""工作台 v6 五十条示例订单（纯常量 + 纯函数，不写 ``data/**``、不写 ``output/``）。

设计要点（docs/19 §3.7）：

* **11 类场景 8/6/6/6/5/4/4/3/3/3/2 = 50 条**，每条带场景标签；
* 标签只存在于 ``tags[]``（按 ``row_index`` 关联），**绝不新增列**到订单表头 ——
  否则 35 列表头与「下载后可直接上传」全部失效（§8-15）；
* 「载入 50 条」与「下载 xlsx」**同源**：``write_sample_workbook()`` 必须调用
  ``build_sample_orders50()``，不允许另写一份（§8-17）；
* 全部内容按内置样本的**实测**数据构造（城市报价覆盖、SAP 体积、箱型矩阵），
  不凭空编造 —— 详见 docs/19 §3.7.3 的 P1–P5 探测结论。

**两处与设计文本的偏差（已实测，不硬做）**：
1. 第 9 类第 1 条原定 ``CAPACITY_KEY_AMBIGUOUS``。该原因码要求「同一 ``(order_id,
   zone_id)`` 内出现多个 ``project_id``」，而 ``project_id`` 取自 35 列的「方案编号」，
   后者又是 ``order_key`` 的组成部分 —— 同一订单内两者恒等，**该原因码在 35 列订单上
   不可达**。故以同等口径的红级路径 ``ZONE_PARSE_ERROR``（温区写法无法归一）替代，
   仍满足 A-21「状态显示红级阻断、不参与求和」。
2. 第 10 类「仅一家有完整方案」在**内置样本上不可达**：S1 的箱型集合是 S2、S3 的并集
   （``S1 ⊇ S2``、``S1 ⊇ S3``），因此「别家能装下的，S1 一定也能装下」；而三家报价
   覆盖的线路完全相同，故不存在「只有一家完整」的组合。实测构造为
   **「干冰温区 + 需 BX290 的体积」→ S2 无 BX290 被剔除，仅 S1/S3 完整**，
   覆盖度断言按「完整方案数 < 供应商数且至少一家完整」校验（见 ``assert_coverage``）。
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path

from alds.infra.tables import write_xlsx
from alds.domain import schema as SCH

# ---------------------------------------------------------------------------
# 1. 11 类场景（条数与 PRD §7.1 逐类对齐）
# ---------------------------------------------------------------------------
SCENARIOS = [
    {"no": 1, "name": "单温区 + 单供应商 + 单品规", "count": 8, "tag": "S1"},
    {"no": 2, "name": "单温区 + 多供应商", "count": 6, "tag": "S2"},
    {"no": 3, "name": "多温区拆分（2 段）", "count": 6, "tag": "S3"},
    {"no": 4, "name": "多品规同温区", "count": 6, "tag": "S4"},
    {"no": 5, "name": "大数量（≥100）", "count": 5, "tag": "S5"},
    {"no": 6, "name": "SAP 未匹配产品体积", "count": 4, "tag": "S6"},
    {"no": 7, "name": "省级城市需修正", "count": 4, "tag": "S7"},
    {"no": 8, "name": "无报价线路", "count": 3, "tag": "S8"},
    {"no": 9, "name": "红级阻断（温区禁混装 / 无可用箱型）", "count": 3, "tag": "S9"},
    {"no": 10, "name": "仅一家有完整方案", "count": 3, "tag": "S10"},
    {"no": 11, "name": "改箱型后价格明显变化", "count": 2, "tag": "S11"},
]

EXPECTED = {s["tag"]: s["count"] for s in SCENARIOS}

# 箱型→标称容积档（内置样本实测，S11 断言用）
_BOX_BAND_HINT = {"BX28": "V2", "BX56": "V3", "BX70": "V4", "BX97": "V4",
                  "BX130": "V5", "BX290": "V6"}

# ---------------------------------------------------------------------------
# 2. 订单规格（每条 = 一票；lines = 若干品规行）
#    tag, 方案编号, 中心编号, 收货中心SAP编号, 提交人, 医院城市, lines[(温区,SAP,数量)]
# ---------------------------------------------------------------------------
_ORDERS = [
    # --- S1 单温区 + 单供应商 + 单品规（8）
    ("S1", "P101", "1024", "0010000001", "张三( ZhangSan)", "北京",
     [("2-8℃", "CN04-IBI363019", 10)]),
    ("S1", "P102", "1024", "0010000002", "李四(LiSi)", "上海",
     [("2-8℃", "CN05-024", 5)]),
    ("S1", "P103", "1024", "0010000003", "王五(WangWu)", "南京",
     [("15~25℃", "CN05-IBI363005", 3)]),
    ("S1", "P104", "1024", "0010000004", "赵六(ZhaoLiu)", "广州",
     [("20~25℃", "CN05-IBI363010", 8)]),
    ("S1", "P105", "1024", "0010000005", "钱七(QianQi)", "杭州",
     [("20~30℃", "CN05-IBI363011", 6)]),
    ("S1", "P106", "1024", "0010000006", "孙八(SunBa)", "北京",
     [("负25-负15℃", "CN04-IBI363020", 20)]),
    ("S1", "P107", "1024", "0010000007", "周九(ZhouJiu)", "上海",
     [("负20-负100℃（干冰）", "CN05-IBI363006", 4)]),
    ("S1", "P108", "1024", "0010000008", "吴十(WuShi)", "南京",
     [("2-8℃", "CN03-IBI362001", 6)]),

    # --- S2 单温区 + 多供应商（6）
    ("S2", "P109", "1025", "0010000009", "张三( ZhangSan)", "上海",
     [("2-8℃", "CN04-IBI363019", 12)]),
    ("S2", "P110", "1025", "0010000010", "李四(LiSi)", "广州",
     [("15~25℃", "CN05-024", 9)]),
    ("S2", "P111", "1025", "0010000011", "王五(WangWu)", "杭州",
     [("2-8℃", "CN05-IBI363010", 30)]),
    ("S2", "P112", "1025", "0010000012", "赵六(ZhaoLiu)", "北京",
     [("20~25℃", "CN03-IBI362001", 4)]),
    ("S2", "P113", "1025", "0010000013", "钱七(QianQi)", "南京",
     [("负20-负100℃（干冰）", "CN04-IBI363020", 15)]),
    ("S2", "P114", "1025", "0010000014", "孙八(SunBa)", "上海",
     [("2-8℃", "CN05-IBI363011", 25)]),

    # --- S3 多温区拆分（2 段）（6）
    ("S3", "P115", "1026", "0010000015", "张三( ZhangSan)", "北京",
     [("2-8℃", "CN04-IBI363019", 10), ("15~25℃", "CN05-IBI363005", 3)]),
    ("S3", "P116", "1026", "0010000016", "李四(LiSi)", "上海",
     [("2-8℃", "CN05-024", 6), ("20~25℃", "CN05-IBI363010", 8)]),
    ("S3", "P117", "1026", "0010000017", "王五(WangWu)", "南京",
     [("2-8℃", "CN05-IBI363011", 12), ("负25-负15℃", "CN04-IBI363020", 20)]),
    ("S3", "P118", "1026", "0010000018", "赵六(ZhaoLiu)", "广州",
     [("15~25℃", "CN03-IBI362001", 3), ("20~30℃", "CN05-024", 5)]),
    ("S3", "P119", "1026", "0010000019", "钱七(QianQi)", "杭州",
     [("2-8℃", "CN04-IBI363020", 18), ("负20-负100℃（干冰）", "CN05-IBI363006", 4)]),
    ("S3", "P120", "1026", "0010000020", "孙八(SunBa)", "北京",
     [("20~25℃", "CN05-IBI363010", 9), ("15~25℃", "CN04-IBI363019", 11)]),

    # --- S4 多品规同温区（6）
    ("S4", "P121", "1027", "0010000021", "张三( ZhangSan)", "北京",
     [("2-8℃", "CN04-IBI363019", 10), ("2-8℃", "CN04-IBI363020", 20)]),
    ("S4", "P122", "1027", "0010000022", "李四(LiSi)", "上海",
     [("2-8℃", "CN05-024", 6), ("2-8℃", "CN05-IBI363005", 9),
      ("2-8℃", "CN05-IBI363010", 12)]),
    ("S4", "P123", "1027", "0010000023", "王五(WangWu)", "南京",
     [("15~25℃", "CN05-IBI363005", 3), ("15~25℃", "CN05-IBI363011", 7)]),
    ("S4", "P124", "1027", "0010000024", "赵六(ZhaoLiu)", "广州",
     [("20~25℃", "CN04-IBI363020", 18), ("20~25℃", "CN05-IBI363006", 5)]),
    ("S4", "P125", "1027", "0010000025", "钱七(QianQi)", "北京",
     [("2-8℃", "CN03-IBI362001", 4), ("2-8℃", "CN04-IBI363019", 8)]),
    ("S4", "P126", "1027", "0010000026", "孙八(SunBa)", "杭州",
     [("负20-负100℃（干冰）", "CN05-IBI363006", 3), ("负20-负100℃（干冰）", "CN04-IBI363020", 12)]),

    # --- S5 大数量（≥100）（5）
    ("S5", "P127", "1028", "0010000027", "张三( ZhangSan)", "北京",
     [("2-8℃", "CN04-IBI363019", 300)]),
    ("S5", "P128", "1028", "0010000028", "李四(LiSi)", "上海",
     [("2-8℃", "CN05-IBI363010", 150)]),
    ("S5", "P129", "1028", "0010000029", "王五(WangWu)", "南京",
     [("15~25℃", "CN05-IBI363011", 120)]),
    ("S5", "P130", "1028", "0010000030", "赵六(ZhaoLiu)", "广州",
     [("20~25℃", "CN05-IBI363005", 100)]),
    ("S5", "P131", "1028", "0010000031", "钱七(QianQi)", "杭州",
     [("2-8℃", "CN04-IBI363020", 200)]),

    # --- S6 SAP 未匹配产品体积（4）
    ("S6", "P132", "1029", "0010000032", "张三( ZhangSan)", "北京",
     [("2-8℃", "CN99-IBI999901", 10)]),
    ("S6", "P133", "1029", "0010000033", "李四(LiSi)", "上海",
     [("15~25℃", "CN99-IBI999902", 5)]),
    ("S6", "P134", "1029", "0010000034", "王五(WangWu)", "南京",
     [("2-8℃", "CN99-IBI999903", 3), ("15~25℃", "CN05-IBI363005", 2)]),
    ("S6", "P135", "1029", "0010000035", "赵六(ZhaoLiu)", "广州",
     [("2-8℃", "CN99-IBI999904", 8)]),

    # --- S7 省级城市需修正（4）
    ("S7", "P136", "1030", "0010000036", "张三( ZhangSan)", "江苏省",
     [("2-8℃", "CN04-IBI363019", 10)]),
    ("S7", "P137", "1030", "0010000037", "李四(LiSi)", "浙江省",
     [("15~25℃", "CN05-024", 5)]),
    ("S7", "P138", "1030", "0010000038", "王五(WangWu)", "广东省",
     [("20~25℃", "CN05-IBI363010", 8)]),
    ("S7", "P139", "1030", "0010000039", "赵六(ZhaoLiu)", "四川省",
     [("2-8℃", "CN05-IBI363011", 6)]),

    # --- S8 无报价线路（3）
    ("S8", "P140", "1031", "0010000040", "张三( ZhangSan)", "宁波",
     [("2-8℃", "CN04-IBI363019", 10)]),
    ("S8", "P141", "1031", "0010000041", "李四(LiSi)", "拉萨",
     [("15~25℃", "CN05-024", 5)]),
    ("S8", "P142", "1031", "0010000042", "王五(WangWu)", "宁波",
     [("20~25℃", "CN05-IBI363010", 6)]),

    # --- S9 红级阻断（3）：多温区写在一行 / 体积不可行 / 温区无法归一
    ("S9", "P143", "1032", "0010000043", "张三( ZhangSan)", "北京",
     [("2-8℃|15~25℃", "CN04-IBI363019", 10)]),
    ("S9", "P144", "1032", "0010000044", "李四(LiSi)", "上海",
     [("2-8℃", "CN03-IBI362001", 300)]),
    ("S9", "P145", "1032", "0010000045", "王五(WangWu)", "南京",
     [("常温", "CN05-024", 5)]),

    # --- S10 仅一家有完整方案（3）：干冰温区需 BX290，S2 无该箱型被剔除
    ("S10", "P146", "1033", "0010000046", "张三( ZhangSan)", "北京",
     [("负20-负100℃（干冰）", "CN03-IBI362001", 105)]),
    ("S10", "P147", "1033", "0010000047", "李四(LiSi)", "上海",
     [("负20-负100℃（干冰）", "CN03-IBI362001", 110)]),
    ("S10", "P148", "1033", "0010000048", "王五(WangWu)", "南京",
     [("负20-负100℃（干冰）", "CN03-IBI362001", 100)]),

    # --- S11 改箱型后价格明显变化（2）：同温区箱型单价差 > 100%
    ("S11", "P149", "1034", "0010000049", "张三( ZhangSan)", "北京",
     [("2-8℃", "CN05-IBI363011", 6)]),
    ("S11", "P150", "1034", "0010000050", "李四(LiSi)", "上海",
     [("2-8℃", "CN04-IBI363019", 10)]),
]

# SAP → (药品名称, 最小包装单位)：内置「产品体积主数据」实测值，示例与主数据自洽
_SAP_INFO = {
    "CN03-IBI362001": ("大容量制剂G", "盒"),
    "CN04-IBI363019": ("注射用单抗B", "盒"),
    "CN04-IBI363020": ("口服溶液C", "瓶"),
    "CN05-024": ("冻干粉针D", "盒"),
    "CN05-IBI363005": ("片剂E", "盒"),
    "CN05-IBI363006": ("胶囊F", "瓶"),
    "CN05-IBI363010": ("注射用重组蛋白A", "盒"),
    "CN05-IBI363011": ("检测试剂盒H", "盒"),
}
_UNKNOWN_SAP = ("未维护产品Z", "盒")


def _sap_info(sap: str) -> tuple:
    return _SAP_INFO.get(sap, _UNKNOWN_SAP)


def _one_row(spec: dict) -> dict:
    """按 35 列构造一行订单（必填项齐全，可直接通过上传校验）。"""
    row = {c: "" for c in SCH.ORDER_COLUMNS}
    drug, unit = _sap_info(spec["sap"])
    row.update({
        "提交人": spec["submit"],
        "方案编号": spec["plan"],
        "中心编号（如：01， 02）": spec["center"],
        "物流部审核修改项": "无",
        "收货中心SAP编号": spec["sapcenter"],
        "药物名称": drug,
        "药物SAP编码": spec["sap"],
        "运输温区": spec["zone"],
        "最小包装单位": unit,
        "数量（不拆盒发货，单只产品请注意数量）": str(spec["qty"]),
        "指定包装批次（AP开头）": "",
        "IRT系统订单号（杉互艾尔通、Calyx、Endpoint等）": "",
        "到货时间": "2026-12-15 10:00",
        "特殊要求（无特殊要求就不填）": "模拟示例（非真实订单）",
        "医院所在城市": spec["city"],
        "医院名称": f"{spec['city']}示例医院",
        "医院地址": "模拟地址（非真实）",
        "第一收货人（收货人名字）": "模拟收货人",
        "第一收货人电话": "13800000000",
        "Backup收货人": "模拟备用联系人",
        "Backup联系方式": "13900000000",
        "申请单附件（需上传已批准版本--PDF）": "",
        "医院是否要求药物编码连号": "否（不强制要求连号）",
        "医院对药物效期要求": "无要求",
        "提交时间": "2026-12-10 09:00",
        "更新时间": "2026-12-10 09:00",
        "创建人": spec["submit"],
        "创建人.部门": "物流部",
        "创建人.部门树": "模拟公司/物流部",
        "创建人.直属上级": "模拟主管",
        "创建人.职位": "专员",
        "创建人.邮箱": "demo@example.com",
        "更新人": spec["submit"],
        "唯一值": f"{spec['plan']}|{spec['center']}|{spec['sapcenter']}|{spec['zone']}",
        "父记录": "",
    })
    return row


def build_sample_orders50() -> dict:
    """返回 ``{"rows": [35 列中文 dict × 50], "tags": [...]}``（唯一数据源）。"""
    rows, tags = [], []
    for tag, plan, center, sapcenter, submit, city, lines in _ORDERS:
        first_row_index = len(rows)
        for (zone, sap, qty) in lines:
            rows.append(_one_row({"plan": plan, "center": center,
                                  "sapcenter": sapcenter, "submit": submit,
                                  "city": city, "zone": zone, "sap": sap,
                                  "qty": qty}))
        scenario_no = next(s["no"] for s in SCENARIOS if s["tag"] == tag)
        tags.append({"row_index": first_row_index, "scenario_no": scenario_no,
                     "tag": tag, "order_id": f"{plan}|{center}|{sapcenter}"})
    return {"rows": rows, "tags": tags}


def scenario_tags() -> list:
    """场景标签（只在此处，绝不写入 35 列）。"""
    return build_sample_orders50()["tags"]


def coverage_report() -> dict:
    """静态覆盖度（基于订单内容，不依赖用户当前上传的数据源）。"""
    tags = scenario_tags()
    actual = dict(Counter(t["tag"] for t in tags))
    missing = [s["tag"] for s in SCENARIOS if actual.get(s["tag"], 0) != s["count"]]
    return {
        "expected": dict(EXPECTED),
        "actual": actual,
        "total": len(tags),
        "rows": len(build_sample_orders50()["rows"]),
        "ok": (len(tags) == 50 and not missing
               and set(actual) == set(EXPECTED)),
        "missing": missing,
    }


def assert_coverage(behavior: bool = True) -> list:
    """可自动化校验的覆盖度断言（无浏览器、无服务即可跑）。

    ``behavior=True`` 时额外跑一次 ``/api/simulate`` 同源的领域层链路，
    逐类验证「该场景真的被触发」（只数条数会造假）。
    """
    data = build_sample_orders50()
    rows, tags = data["rows"], data["tags"]
    rep = coverage_report()
    out = []

    def chk(name, cond, detail=""):
        out.append({"name": name, "pass": bool(cond), "detail": str(detail)})

    chk("v6-sample-01 恰好 50 票、11 个标签（多品规票占多行）",
        len(tags) == 50 and len(rows) >= 50
        and set(t["tag"] for t in tags) == set(EXPECTED),
        f"{len(tags)} 票 / {len(rows)} 行 / {len(set(t['tag'] for t in tags))} 类")
    chk("v6-sample-02 每类条数与 PRD §7.1 一致",
        rep["actual"] == EXPECTED, rep["actual"])
    chk("v6-sample-03 表头恒为 35 列且无标签列",
        all(set(r) == set(SCH.ORDER_COLUMNS) for r in rows)
        and len(SCH.ORDER_COLUMNS) == 35,
        f"订单列数={len(SCH.ORDER_COLUMNS)}")
    chk("v6-sample-04 订单号唯一",
        len({f"{r['方案编号']}|{r['中心编号（如：01， 02）']}|{r['收货中心SAP编号']}"
             for r in rows}) == 50, "50 个唯一订单号")
    if not behavior:
        return out

    # ---- 行为级断言：真跑一遍领域层，逐类验证场景被触发 ----
    # 只允许 samples -> simulation 的函数内单向导入；simulation 不反向 import samples。
    from alds.application import simulation as _simulation

    sim = _simulation.simulate({"alpha": "0.80", "order_rows": rows})
    res = sim["result"]
    cmp_by_oid = {c["order_id"]: c for c in res["comparisons"]}
    units_by_oid = {}
    for u in res["units"]:
        units_by_oid.setdefault(u["order_id"], []).append(u)
    fatal_ids = {str(x.get("order_id") or "").strip()
                 for x in res["rejects"] if str(x.get("severity")).upper() == "FATAL"}
    excluded_ids = {str(x.get("order_id") or "").strip() for x in res["excluded"]}
    anomaly_text = "；".join(
        f"{a.get('reason', '')}{a.get('need_change', {}).get('suggested_action', '')}"
        for a in sim["anomaly_rows"])

    def oids(tag):
        return [t["order_id"] for t in tags if t["tag"] == tag]

    def complete_ids(oid):
        c = cmp_by_oid.get(oid) or {}
        return [p["supplier_id"] for p in c.get("proposals") or [] if p["complete"]]

    # S3：两段 unit_id 均含 "#"
    s3 = oids("S3")
    ok3 = len(s3) == 6
    for oid in s3:
        us = units_by_oid.get(oid) or []
        if len(us) != 2 or not all("#" in u["unit_id"] for u in us):
            ok3 = False
            break
    chk("v6-sample-05 S3 多温区：每票 2 个发运单元且 unit_id 均含温区后缀", ok3,
        f"样例单元数={[len(units_by_oid.get(o) or []) for o in s3[:3]]}")

    # S5：某段箱数 > 1
    s5 = oids("S5")
    ok5 = False
    for oid in s5:
        for p in (cmp_by_oid.get(oid) or {}).get("proposals") or []:
            for ln in p["lines"]:
                if int(ln.get("n_boxes") or 0) > 1:
                    ok5 = True
    chk("v6-sample-06 S5 大数量：至少一票出现多箱", ok5, "n_boxes>1 已命中")

    # S6：异常卡含「体积主数据」类中文说明
    chk("v6-sample-07 S6 SAP 未匹配：异常卡有「产品体积主数据」提示",
        "体积主数据" in anomaly_text and all(o in excluded_ids for o in oids("S6")),
        f"命中 {sum(1 for o in oids('S6') if o in excluded_ids)}/4 票")

    # S8 / S9：C_i 为空 或 红级
    def empty_or_fatal(tag):
        ids = oids(tag)
        return all((not complete_ids(o)) or (o in fatal_ids) or (o in excluded_ids)
                   for o in ids), ids
    ok8, ids8 = empty_or_fatal("S8")
    ok9, ids9 = empty_or_fatal("S9")
    chk("v6-sample-08 S8 无报价线路：该票无完整方案", ok8,
        f"{[len(complete_ids(o)) for o in ids8]}")
    chk("v6-sample-09 S9 红级阻断：该票无完整方案 / 进红级清单", ok9,
        f"fatal={[o in fatal_ids for o in ids9]} excluded={[o in excluded_ids for o in ids9]}")

    # S10：完整方案数 < 供应商数，且至少一家完整
    s10 = oids("S10")
    ok10 = all(0 < len(complete_ids(o)) < len((cmp_by_oid.get(o) or {}).get("proposals") or [])
               for o in s10)
    chk("v6-sample-10 S10 部分供应商被剔除（该箱型只有部分供应商具备）", ok10,
        f"完整方案数={[len(complete_ids(o)) for o in s10]}")

    # S11：同温区两候选箱型单价差 ≥30%
    from alds.domain.engine import B

    ctx, _cfg = _simulation.build_ctx({"alpha": "0.80"})
    ri = B.build_rate_index(ctx["rates"], [], [])
    pairs = [("BX28", "BX130"), ("BX28", "BX290"), ("BX56", "BX130")]
    worst = 0.0
    for a, b in pairs:
        pa = ri.get(("S1", "G1", _BOX_BAND_HINT[a], "苏州", "北京"))
        pb = ri.get(("S1", "G1", _BOX_BAND_HINT[b], "苏州", "北京"))
        if pa and pb:
            lo, hi = sorted([float(pa["price"]), float(pb["price"])])
            worst = max(worst, (hi - lo) / lo)
    chk("v6-sample-11 S11 同温区候选箱型单价差 ≥30%", worst >= 0.30,
        f"最大价差={worst:.0%}")

    # 汇总：全批可模拟、且三成本可算
    chk("v6-sample-12 50 条可一次模拟完成（无异常抛出）",
        len(res["comparisons"]) > 0 and sim["scope"],
        f"比价块={len(res['comparisons'])}，红级票={len(excluded_ids | fatal_ids)}")
    return out


def write_sample_workbook(path: Path) -> Path:
    """下载用 xlsx：35 列表头 + 50 行，与 ``build_sample_orders50()`` 同源。"""
    rows = build_sample_orders50()["rows"]
    table = [[r.get(c, "") for c in SCH.ORDER_COLUMNS] for r in rows]
    write_xlsx(path, [("订单模板", [list(SCH.ORDER_COLUMNS)] + table)],
               text_columns={"订单模板": SCH.derive_text_columns(SCH.ORDER_COLUMNS)})
    return path
