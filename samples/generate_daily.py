"""生成一天 300 票的模拟订单与配套混装适配数据。

用法：uv run python samples/generate_daily.py
"""

from __future__ import annotations

import argparse
import csv
import io
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from alds.adapters.spreadsheets.schemas import ORDER_FIELDS, PACKING_FIELDS  # noqa: E402

SEED = 20261210
ORDERS = 300
OUT = Path(__file__).resolve().parent

SAPS = {
    "CN05-IBI363010": ("P001", 0.48, 100, 80, 60, "注射用重组蛋白A", "盒"),
    "CN04-IBI363019": ("P001", 1.20, 150, 100, 80, "注射用单抗B", "盒"),
    "CN04-IBI363020": ("P001", 0.315, 90, 70, 50, "口服溶液C", "瓶"),
    "CN05-024": ("P002", 3.00, 200, 150, 100, "冻干粉针D", "盒"),
    "CN05-IBI363005": ("P002", 0.756, 120, 90, 70, "片剂E", "盒"),
    "CN05-IBI363006": ("P002", 1.944, 180, 120, 90, "胶囊F", "瓶"),
    "CN03-IBI362001": ("P003", 5.40, 250, 180, 120, "大容量制剂G", "盒"),
    "CN05-IBI363011": ("P003", 0.65, 110, 85, 65, "检测试剂盒H", "盒"),
}

MIX_SETS = {
    "P001": [
        ("CN05-IBI363010", "CN04-IBI363019"),
        ("CN05-IBI363010", "CN04-IBI363020"),
        ("CN04-IBI363019", "CN04-IBI363020"),
        ("CN05-IBI363010", "CN04-IBI363019", "CN04-IBI363020"),
    ],
    "P002": [
        ("CN05-024", "CN05-IBI363005"),
        ("CN05-024", "CN05-IBI363006"),
        ("CN05-IBI363005", "CN05-IBI363006"),
        ("CN05-024", "CN05-IBI363005", "CN05-IBI363006"),
    ],
    "P003": [("CN03-IBI362001", "CN05-IBI363011")],
}

CITIES = ["北京", "上海", "杭州", "广州", "南京"]
SITES = [f"1560{30 + index}" for index in range(12)]
SUBMITTERS = ["张三(ZhangSan)", "李四(LiSi)", "王五(WangWu)", "赵六(ZhaoLiu)"]
DEPTS = ["临床供应链", "临床运营", "生物制品供应链"]
UNITS = {"盒": "盒", "瓶": "瓶"}
BOOL_TEXT = ["否（不强制要求连号）", "是（需连号）"]
EXPIRY_TEXT = ["无要求", "距效期≥6个月", "剩余效期≥12个月"]

BOX_USABLE = 28 * 0.80
BOX_INNER = (304, 304, 304)


def _qty_per_box(saps: tuple[str, ...], nominal: float = 28) -> dict[str, int]:
    budget = nominal * 0.80 * 0.85
    share = budget / len(saps)
    contents: dict[str, int] = {}
    for sap in saps:
        _, volume, length, width, height, _, _ = SAPS[sap]
        by_volume = max(1, int(share / volume))
        grid = min(
            BOX_INNER[0] // length,
            BOX_INNER[1] // width,
            BOX_INNER[2] // height,
        )
        contents[sap] = max(1, min(by_volume, grid))
    # 保证整箱体积不超限；超出则从最大件数开始减
    while sum(contents[sap] * SAPS[sap][1] for sap in saps) > nominal * 0.80:
        target = max(saps, key=lambda sap: contents[sap] * SAPS[sap][1])
        if contents[target] <= 1:
            break
        contents[target] -= 1
    return contents


def _csv_bytes(header: list[str], rows: list[dict]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    for values in rows:
        writer.writerow([values.get(key, "") for key in header])
    return buffer.getvalue().encode("utf-8-sig")


def main(order_count: int = ORDERS) -> None:
    random.seed(SEED)

    schemes: dict[tuple[str, tuple[str, ...]], dict[str, int]] = {}
    for project, sets in MIX_SETS.items():
        for saps in sets:
            schemes[(project, saps)] = _qty_per_box(saps)

    order_rows: list[dict] = []
    pending_keys: set[str] = set()
    for index in range(order_count):
        project = random.choices(["P001", "P002", "P003"], weights=[5, 3, 2])[0]
        pool = [sap for sap, meta in SAPS.items() if meta[0] == project]
        kind = random.choices(["single", "mixed", "multi_zone"], weights=[68, 22, 10])[0]

        if kind == "single":
            lines = [(random.choice(pool), random.randint(5, 50), random.choice(["2-8℃", "15-25℃"]))]
        elif kind == "mixed":
            saps = random.choice(MIX_SETS[project])
            contents = schemes[(project, saps)]
            lines = [
                (
                    sap,
                    random.randint(1, max(1, int(contents[sap] * 4))),
                    "2-8℃",
                )
                for sap in saps
            ]
        else:
            first, second = random.sample(pool, 2)
            lines = [
                (first, random.randint(5, 40), "2-8℃"),
                (second, random.randint(5, 40), "15-25℃"),
            ]

        site = SITES[index % len(SITES)]
        center_sap = f"00{index + 1:08d}"
        city = random.choice(CITIES)
        submitter = random.choice(SUBMITTERS)
        dept = random.choice(DEPTS)
        day = random.randint(11, 18)
        hour = random.choice(["09:00", "10:30", "14:00", "16:00"])
        arrival = f"2026-12-{day:02d} {hour}"
        address = f"{city}市示例区测试路 {random.randint(1, 99)} 号（模拟）"
        hospital = f"{city}示例医院{random.randint(1, 6)}"
        receiver = f"模拟收货人{random.randint(1, 9)}"
        phone = f"138{random.randint(10000000, 99999999)}"
        backup_name = f"模拟备用{random.randint(1, 9)}"
        backup_phone = f"139{random.randint(10000000, 99999999)}"
        submit_time = f"2026-12-{random.randint(8, 10):02d} 08:30"
        batch = f"AP{random.randint(20260101, 20261231)}" if random.random() < 0.3 else ""
        irt = f"IRT-2026-{random.randint(1000, 9999)}" if random.random() < 0.5 else ""

        for sap, qty, zone in lines:
            _, _, _, _, _, drug, unit = SAPS[sap]
            order_rows.append(
                {
                    "提交人": submitter,
                    "方案编号": project,
                    "中心编号（如：01， 02）": site,
                    "物流部审核修改项": "",
                    "收货中心SAP编号": center_sap,
                    "药物名称": drug,
                    "药物SAP编码": sap,
                    "运输温区": zone.replace("15-25℃", "15~25℃"),
                    "最小包装单位": unit,
                    "数量（不拆盒发货，单只产品请注意数量）": str(qty),
                    "指定包装批次（AP开头）": batch,
                    "IRT系统订单号（杉互艾尔通、Calyx、Endpoint等）": irt,
                    "到货时间": arrival,
                    "特殊要求（无特殊要求就不填）": "",
                    "医院所在城市": city,
                    "医院名称": hospital,
                    "医院地址": address,
                    "第一收货人（收货人名字）": receiver,
                    "第一收货人电话": phone,
                    "Backup收货人": backup_name,
                    "Backup联系方式": backup_phone,
                    "申请单附件（需上传已批准版本--PDF）": "",
                    "医院是否要求药物编码连号": random.choice(BOOL_TEXT),
                    "医院对药物效期要求": random.choice(EXPIRY_TEXT),
                    "提交时间": submit_time,
                    "更新时间": submit_time,
                    "创建人": submitter,
                    "创建人.部门": dept,
                    "创建人.部门树": f"创新药事业部/{dept}",
                    "创建人.直属上级": "李经理",
                    "创建人.职位": "临床供应链专员",
                    "创建人.邮箱": "test@example.com",
                    "更新人": submitter,
                    "唯一值": f"{project}{site}{zone.replace('15-25℃', '15~25℃')}",
                    "父记录": "",
                }
            )

    # 订单模板列顺序
    order_header = [field.cn for field in ORDER_FIELDS]
    (OUT / "orders_日批_300.csv").write_bytes(_csv_bytes(order_header, order_rows))

    # XLSX 版本
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "订单上传模板"
    sheet.append(order_header)
    for values in order_rows:
        sheet.append([values.get(key, "") for key in order_header])
    workbook.save(OUT / "orders_日批_300.xlsx")

    # 混装适配：S1/S2 各一套，覆盖所有出现的混装 SAP 组合
    packing_header = [field.cn for field in PACKING_FIELDS]
    packing_rows: list[dict] = []
    present = {row["药物SAP编码"] for row in order_rows}
    supplier_boxes = {"S1": ("BX28", 28), "S2": ("BX28", 28), "S3": ("BX56", 56)}
    for (project, saps), contents in sorted(schemes.items(), key=lambda item: item[0][1]):
        # 只保留数据中实际出现的组合
        if not set(saps) <= present:
            continue
        scheme_id = "SC-MIX-" + "-".join(sap.split("-")[-1] for sap in saps)
        for supplier, (box_id, nominal) in supplier_boxes.items():
            supplier_contents = (
                contents if nominal == 28 else _qty_per_box(saps, nominal)
            )
            for sap in saps:
                packing_rows.append(
                    {
                        "供应商编码": supplier,
                        "温区编码": "Z_2_8",
                        "箱型编码": box_id,
                        "适配方案编号": scheme_id,
                        "药品SAP编码": sap,
                        "每箱件数": str(supplier_contents[sap]),
                        "确认依据": "供应商书面确认（模拟测试数据）",
                        "确认人": "测试",
                        "确认日期": "2026-12-10",
                    }
                )
    (OUT / "packing_日批.csv").write_bytes(_csv_bytes(packing_header, packing_rows))

    print(f"orders={order_count} lines={len(order_rows)}")
    print(f"mixed schemes={len({(p, s) for p, s in schemes})} packing rows={len(packing_rows)}")
    print("files: orders_日批_300.csv/.xlsx, packing_日批.csv")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="生成模拟日批订单")
    parser.add_argument("--orders", type=int, default=ORDERS)
    main(parser.parse_args().orders)
