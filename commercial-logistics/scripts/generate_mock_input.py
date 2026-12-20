import csv
import os
import random
from datetime import datetime, timedelta
from typing import Dict, List, Tuple
from pathlib import Path
import sys

# 添加项目根目录到路径以便导入配置
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from config import BusinessConfig, MockDataConfig, ParsingConfig


# 使用配置中的产品列表
PRODUCTS = BusinessConfig.PRODUCTS


HEADER = [
    "销售组织",
    "经销商编号",
    "省份代码",
    "省份描述",
    "经销商名称",
    "订单类型",
    "订单类型名称",
    "销售订单号",
    "销售订单数量",
    "产品",
    "物料号",
    "批次号",
    "销售订单创建日期",
    "请求发货日期",
    "交货单打印",
    "发货单号",
    "发货数量",
    "发货单创建日期",
    "发货单过账日期",
    "拣配单打印",
    "拣配单号",
    "发票创建日期",
    "发票过帐日期",
    "承运商提货时间",
    "经销商收货时间",
    "金税发票号",
    "订单审批状态",
    "消息文本",
    "销售组",
    "商务负责人",
]


def try_read_lines(path: str) -> List[str]:
    """使用配置中的编码列表尝试读取文件"""
    for enc in ParsingConfig.TRY_ENCODINGS + ["cp936"]:
        try:
            with open(path, "r", encoding=enc, newline="") as f:
                return f.read().splitlines()
        except Exception:
            continue
    raise RuntimeError(f"无法用常见编码读取文件: {path}")


def parse_distributors(lines: List[str]) -> List[Tuple[str, str, str]]:
    # 返回 (经销商编号, 城市, 经销商名称)
    records: List[Tuple[str, str, str]] = []
    # 识别分隔符：优先制表符
    sep = "\t" if any("\t" in ln for ln in lines[:5]) else ","

    # 跳过第一行表头（可能乱码），仅处理后续行
    for raw in lines[1:]:
        if not raw.strip():
            continue
        parts = [p.strip().strip('"') for p in raw.split(sep)]
        if len(parts) < 3:
            continue

        dealer_id = parts[0]
        city = parts[1]
        dealer_name = parts[2]

        # 过滤无效记录
        if not dealer_id or dealer_id == "-":
            continue
        # 仅保留看起来像数字的编号
        if not dealer_id.replace("-", "").isdigit():
            continue
        # 城市和名称至少要有中文或字母
        if not city:
            continue
        if not dealer_name:
            dealer_name = "经销商" + dealer_id

        records.append((dealer_id, city, dealer_name))

    # 去重
    seen: set = set()
    unique_records: List[Tuple[str, str, str]] = []
    for r in records:
        key = (r[0], r[1])
        if key in seen:
            continue
        seen.add(key)
        unique_records.append(r)
    return unique_records


def rand_between(start: datetime, end: datetime) -> datetime:
    delta = end - start
    seconds = random.randint(0, int(delta.total_seconds()))
    return start + timedelta(seconds=seconds)


def format_date(d: datetime) -> str:
    return f"{d.year}/{d.month}/{d.day}"


def format_dt(d: datetime) -> str:
    return d.strftime("%Y.%m.%d %H:%M:%S")


def generate_rows(
    distributors: List[Tuple[str, str, str]],
    min_unique_cities: int = MockDataConfig.GenerationConfig.MIN_UNIQUE_CITIES,
    min_rows: int = MockDataConfig.GenerationConfig.MIN_ROWS,
) -> List[List[str]]:
    # city -> list of distributors
    city_to_dealers: Dict[str, List[Tuple[str, str, str]]] = {}
    for d in distributors:
        city_to_dealers.setdefault(d[1], []).append(d)

    if len(city_to_dealers) < min_unique_cities:
        raise RuntimeError(f"城市数量不足：仅有{len(city_to_dealers)}个，无法覆盖{min_unique_cities}个城市")

    # 选择目标城市集合
    target_cities = list(city_to_dealers.keys())
    random.shuffle(target_cities)
    target_cities = target_cities[:min_unique_cities]

    rows: List[List[str]] = []

    # 确保7种产品至少各出现一次
    seed_products = PRODUCTS.copy()
    random.shuffle(seed_products)

    order_no_base = MockDataConfig.ORDER_NO_BASE
    delivery_no_base = MockDataConfig.DELIVERY_NO_BASE
    pick_no_base = MockDataConfig.PICK_NO_BASE

    start_date = datetime(2025, 8, 20)
    end_date = datetime(2025, 9, 5)

    sales_org = MockDataConfig.SALES_ORG
    order_type = MockDataConfig.ORDER_TYPE
    order_type_name = MockDataConfig.ORDER_TYPE_NAME
    print_flag = MockDataConfig.PRINT_FLAG
    approve_status = MockDataConfig.APPROVE_STATUS
    leaders = MockDataConfig.LEADERS

    # 每个城市1-4个经销商，每个经销商2-6条不同产品记录
    for city in target_cities:
        dealers = city_to_dealers[city]
        random.shuffle(dealers)
        chosen_dealers = dealers[: random.randint(MockDataConfig.GenerationConfig.DEALERS_PER_CITY_RANGE[0], min(MockDataConfig.GenerationConfig.DEALERS_PER_CITY_RANGE[1], len(dealers)))]

        for dealer_id, dealer_city, dealer_name in chosen_dealers:
            # 选择产品集并混搭
            product_choices = PRODUCTS.copy()
            random.shuffle(product_choices)
            k = random.randint(*MockDataConfig.GenerationConfig.PRODUCTS_PER_DEALER_RANGE)
            for i in range(k):
                if seed_products:
                    product_name, material = seed_products.pop()
                else:
                    product_name, material = product_choices[i % len(product_choices)]

                order_no = str(order_no_base)
                order_no_base += 1

                qty = random.choice([
                    str(random.randint(100, 5000)),
                    f"{random.randint(1, 19)},{random.randint(100, 900)}.00",
                ])

                batch = "AP" + str(random.randint(25000000, 25999999))

                created = rand_between(start_date, end_date - timedelta(days=5))
                req_ship = created + timedelta(days=random.randint(0, 5))
                del_create = created + timedelta(days=random.randint(0, 3))
                del_post = del_create
                invoice_create = req_ship + timedelta(days=random.randint(0, 2))
                invoice_post = invoice_create

                delivery_no = str(delivery_no_base)
                delivery_no_base += 1

                pick_no = str(pick_no_base)
                pick_no_base += 1

                pickup_dt = rand_between(created, req_ship)
                receive_dt = pickup_dt + timedelta(hours=random.randint(2, 72))

                sales_group = str(random.randint(101, 199))
                leader = random.choice(leaders)

                row = [
                    sales_org,
                    dealer_id,
                    "",  # 省份代码（留空）
                    "",  # 省份描述（留空）
                    dealer_name,
                    order_type,
                    order_type_name,
                    order_no,
                    qty,
                    product_name,
                    material,
                    batch,
                    format_date(created),
                    format_date(req_ship),
                    print_flag,
                    delivery_no,
                    qty,
                    format_date(del_create),
                    format_date(del_post),
                    print_flag,
                    pick_no,
                    format_date(invoice_create),
                    format_date(invoice_post),
                    format_dt(pickup_dt),
                    format_dt(receive_dt),
                    "",
                    approve_status,
                    "",
                    sales_group,
                    leader,
                ]
                rows.append(row)

    # 若不足min_rows，继续从已选城市补齐（保持唯一城市数≥min_unique_cities）
    if len(rows) < min_rows:
        supplement_cities = target_cities.copy()
        random.shuffle(supplement_cities)
        idx_city = 0
        while len(rows) < min_rows and supplement_cities:
            city = supplement_cities[idx_city % len(supplement_cities)]
            idx_city += 1
            dealer_id, dealer_city, dealer_name = random.choice(city_to_dealers[city])
            product_name, material = random.choice(PRODUCTS)

            order_no = str(order_no_base)
            order_no_base += 1
            qty = str(random.randint(100, 5000))
            batch = "AP" + str(random.randint(25000000, 25999999))
            created = rand_between(start_date, end_date - timedelta(days=3))
            req_ship = created + timedelta(days=random.randint(0, 3))
            del_create = created + timedelta(days=random.randint(0, 2))
            del_post = del_create
            invoice_create = req_ship
            invoice_post = invoice_create
            delivery_no = str(delivery_no_base)
            delivery_no_base += 1
            pick_no = str(pick_no_base)
            pick_no_base += 1
            pickup_dt = rand_between(created, req_ship)
            receive_dt = pickup_dt + timedelta(hours=random.randint(2, 48))
            sales_group = str(random.randint(101, 199))
            leader = random.choice(leaders)

            row = [
                sales_org,
                dealer_id,
                "",
                "",
                dealer_name,
                order_type,
                order_type_name,
                order_no,
                qty,
                product_name,
                material,
                batch,
                format_date(created),
                format_date(req_ship),
                print_flag,
                delivery_no,
                qty,
                format_date(del_create),
                format_date(del_post),
                print_flag,
                pick_no,
                format_date(invoice_create),
                format_date(invoice_post),
                format_dt(pickup_dt),
                format_dt(receive_dt),
                "",
                approve_status,
                "",
                sales_group,
                leader,
            ]
            rows.append(row)

    return rows


def main():
    base = os.path.dirname(os.path.dirname(__file__))
    dealer_path = os.path.join(base, "input_tables", "经销商清单.txt")
    out_path = os.path.join(base, "input_tables", "mock_输入示例_生成.csv")

    lines = try_read_lines(dealer_path)
    distributors = parse_distributors(lines)

    rows = generate_rows(distributors)

    # 写出
    with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(HEADER)
        writer.writerows(rows)

    # 验证：唯一城市数（基于经销商->城市映射）
    dealer_to_city = {d[0]: d[1] for d in distributors}
    uniq_cities = set()
    product_set = set()
    for r in rows:
        dealer_id = r[1]
        city = dealer_to_city.get(dealer_id)
        if city:
            uniq_cities.add(city)
        product_set.add(r[9])

    all_products_present = all(p[0] in product_set for p in PRODUCTS)
    print(
        f"已生成: {len(rows)} 行；覆盖城市数: {len(uniq_cities)}；7种产品齐全: {all_products_present}；输出: {out_path}"
    )


if __name__ == "__main__":
    random.seed(42)
    main()


