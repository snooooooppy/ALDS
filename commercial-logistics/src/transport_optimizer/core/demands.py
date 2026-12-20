"""需求分析和加载模块"""

import logging
import math
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from ..config.business_config import BusinessConfig
from ..config.transport_config import TransportConfig
from ..utils.date_utils import parse_date, to_number
from ..utils.file_utils import read_file_flexible
from .graph import Graph


class DemandLoader:
    """需求数据加载器"""
    
    # 省份名称误用为城市名的修正映射
    PROVINCE_TO_CITY_FIX = {
        "贵州": "贵阳",
        "贵州市": "贵阳",
        "云南": "昆明",
        "云南市": "昆明",
        "四川": "成都",
        "四川市": "成都",
        "陕西": "西安",
        "陕西市": "西安",
        "甘肃": "兰州",
        "甘肃市": "兰州",
        "青海": "西宁",
        "青海市": "西宁",
        "西藏": "拉萨",
        "西藏市": "拉萨",
        "新疆": "乌鲁木齐",
        "新疆市": "乌鲁木齐",
        "内蒙古": "呼和浩特",
        "内蒙古市": "呼和浩特",
        "广西": "南宁",
        "广西市": "南宁",
        "宁夏": "银川",
        "宁夏市": "银川",
        "海南": "海口",
        "海南市": "海口",
    }
    
    def __init__(self, graph: Graph):
        self.graph = graph
        # 初始化专用日志器，避免缺失
        self.logger = logging.getLogger("transport_optimizer.demand_loader")
        self.logger = logging.getLogger("transport_optimizer.demands")
    
    @staticmethod
    def normalize_city_name(city: str) -> str:
        """标准化城市名称
        
        1. 移除 "市" 后缀（如 "广州市" -> "广州"）
        2. 修正省份名称误用为城市名的情况（如 "贵州市" -> "贵阳"）
        """
        if not city:
            return ""
        
        city = city.strip()
        
        # 先检查是否需要修正省份名误用
        if city in DemandLoader.PROVINCE_TO_CITY_FIX:
            return DemandLoader.PROVINCE_TO_CITY_FIX[city]
        
        # 移除 "市" 后缀进行标准化
        if city.endswith("市") and len(city) > 1:
            normalized = city[:-1]
            # 再次检查标准化后是否需要修正
            if normalized in DemandLoader.PROVINCE_TO_CITY_FIX:
                return DemandLoader.PROVINCE_TO_CITY_FIX[normalized]
            return normalized
        
        return city
    
    def load_demands(
        self, 
        input_csv: Path, 
        dealers_csv: Path,
        picking_details_csv: Optional[Path] = None
    ) -> Tuple[Dict[str, Dict[str, float]], Dict[str, int], List[Dict[str, Any]], Dict[str, int]]:
        """
        按日期分组后再按城市聚合各产品需求量，支持同城市拼车逻辑
        
        Returns:
            (city: {product: qty}, optimized_dealer_count, order_details, original_dealer_count)
        """
        # 经销商清单：需要经销商编号 -> 城市映射，并记录详细地址信息
        self.logger.info("📂 开始解析经销商清单文件: %s", dealers_csv)
        try:
            dealer_header, dealer_rows = read_file_flexible(dealers_csv)
            self.logger.info("   ✅ 成功读取经销商文件，标题行: %s", dealer_header)
            self.logger.info("   📊 数据行数: %d", len(dealer_rows))
        except Exception as e:
            self.logger.error("   ❌ 读取经销商文件失败: %s", e)
            raise
        
        # 基于启发式推断列序
        dealer_id_idx = self._find_dealer_id_column(dealer_header)
        city_idx = self._find_city_column(dealer_header, dealer_rows)
        self.logger.info("   🔍 推断列索引 - 经销商编号列: %d, 城市列: %s", dealer_id_idx, city_idx)
        
        # 建立经销商到城市的映射，同时记录详细地址信息用于拼车逻辑
        dealer_to_city, dealer_address_info = self._build_dealer_city_mapping_with_addresses(
            dealer_rows, dealer_id_idx, city_idx, dealer_header
        )
        
        self.logger.info("🏢 经销商映射统计:")
        self.logger.info("   总经销商数量: %d", len(dealer_to_city))
        mapped_dealers = [k for k, v in dealer_to_city.items() if v]
        self.logger.info("   成功映射城市的经销商: %d", len(mapped_dealers))
        unmapped_dealers = [k for k, v in dealer_to_city.items() if not v]
        if unmapped_dealers:
            self.logger.warning("   ⚠️ 未映射城市的经销商: %s", unmapped_dealers[:10])  # 只显示前10个
            if len(unmapped_dealers) > 10:
                self.logger.warning("      ... 还有 %d 个未映射的经销商", len(unmapped_dealers) - 10)
        
        # 显示已映射的城市（不再与 graph.city_to_edge 对比，城市完全由 dealers.csv 决定）
        mapped_cities = set(v for v in dealer_to_city.values() if v)
        self.logger.info("   📍 从经销商清单映射到的城市 (%d 个): %s", len(mapped_cities), sorted(mapped_cities))
        
        # 显示经销商到城市的映射示例
        if dealer_to_city:
            self.logger.info("   📋 经销商映射示例:")
            sample_dealers = list(dealer_to_city.items())[:5]
            for dealer_id, city in sample_dealers:
                self.logger.info("     - %s -> %s", dealer_id, city if city else '(未映射)')
            if len(dealer_to_city) > 5:
                self.logger.info("     ... 共 %d 个经销商", len(dealer_to_city))
        
        # 读取拣货单详情文件（如果提供）
        picking_details_data = {}  # 转储单编号 -> {物料号: 数量}
        if picking_details_csv and picking_details_csv.exists():
            self.logger.info("📂 开始解析拣货单详情文件: %s", picking_details_csv)
            try:
                pick_header, pick_rows = read_file_flexible(picking_details_csv)
                self.logger.info("   ✅ 成功读取拣货单详情文件，标题行: %s", pick_header)
                self.logger.info("   📊 数据行数: %d", len(pick_rows))
                
                # 字段对应关系：{"拣配单号"："转储单编号"，"物料号"："物料"，"销售订单数量"："源发地目标数量"，"销售订单日期":"创建日期"}
                pick_columns = self._find_picking_columns(pick_header)
                self.logger.info("   🔍 推断拣货单详情列索引: %s", pick_columns)
                
                # 解析拣货单详情数据
                for r in pick_rows:
                    if not r or len(r) <= max(pick_columns.values()):
                        continue
                        
                    transfer_order_no = r[pick_columns["transfer_order_no"]].strip() if pick_columns["transfer_order_no"] < len(r) else ""
                    material_code = r[pick_columns["material_code"]].strip() if pick_columns["material_code"] < len(r) else ""
                    qty = to_number(r[pick_columns["quantity"]]) if pick_columns["quantity"] < len(r) else 0.0
                    
                    if transfer_order_no and material_code and qty > 0:
                        if transfer_order_no not in picking_details_data:
                            picking_details_data[transfer_order_no] = {}
                        # 累加同一转储单号+同一物料号的多个项目数量
                        picking_details_data[transfer_order_no][material_code] = \
                            picking_details_data[transfer_order_no].get(material_code, 0) + qty
                
                self.logger.info("   📋 成功解析拣货单详情: %d 个转储单", len(picking_details_data))
                
            except Exception as e:
                self.logger.error("   ❌ 读取拣货单详情文件失败: %s", e)
                picking_details_data = {}
        
        # 读取输入示例，映射到城市
        self.logger.info("📂 开始解析输入数据文件: %s", input_csv)
        try:
            in_header, in_rows = read_file_flexible(input_csv)
            self.logger.info("   ✅ 成功读取输入文件，标题行: %s", in_header)
            self.logger.info("   📊 数据行数: %d", len(in_rows))
        except Exception as e:
            self.logger.error("   ❌ 读取输入文件失败: %s", e)
            raise
        
        column_indices = self._find_input_columns(in_header)
        self.logger.info("   🔍 推断关键列索引: %s", column_indices)
        
        # 检测是否为拣货单详情文件格式
        is_picking_list = self._is_picking_list_format(in_header)
        if is_picking_list:
            self.logger.info("📋 检测到拣货单详情文件格式，将使用转储单编号作为标识符")
        else:
            self.logger.info("📋 检测到标准输入文件格式，将使用经销商编号作为标识符")

        # 经销商编号列用于城市映射，转储单编号列用于拣货单匹配
        transfer_order_idx = column_indices.get("transfer_order", -1)
        if transfer_order_idx >= 0:
            self.logger.info("📌 检测到转储单编号列（索引 %d），将用于拣货单匹配", transfer_order_idx)
        elif picking_details_data:
            self.logger.warning("⚠️ 提供了拣货单但未找到转储单编号列，将使用经销商编号进行匹配")
        
        # 按销售订单创建日期分组订单
        orders_by_date = self._group_orders_by_date(in_rows, column_indices, dealer_to_city, dealer_address_info)
        
        # 输出日期分组统计信息
        if orders_by_date:
            self.logger.info("📅 按销售订单创建日期分组处理:")
            for order_date, date_orders in sorted(orders_by_date.items()):
                self.logger.info("  %s: %d 个订单", order_date, len(date_orders))
        else:
            self.logger.warning("⚠️ 警告: 未能按日期分组任何订单数据")
        
        # 汇总所有日期的需求数据
        demands: Dict[str, Dict[str, float]] = {}
        city_dealer_count: Dict[str, Set] = {}
        city_dealer_addresses: Dict[str, Dict[str, Dict]] = {}  # 城市 -> {经销商ID: 地址信息}
        order_details: List[Dict[str, Any]] = []
        
        # 处理每个日期分组的订单
        for order_date, date_orders in orders_by_date.items():
            date_demands, date_city_dealer_count, date_city_dealer_addresses, date_order_details = self._process_date_group_orders(
                date_orders, dealer_to_city, dealer_address_info, column_indices, order_date, is_picking_list, picking_details_data
            )
            
            # 合并到总体数据中
            for city, products in date_demands.items():
                for product, qty in products.items():
                    demands.setdefault(city, {}).setdefault(product, 0.0)
                    demands[city][product] += qty
            
            for city, dealers in date_city_dealer_count.items():
                city_dealer_count.setdefault(city, set()).update(dealers)
            
            for city, addresses in date_city_dealer_addresses.items():
                city_dealer_addresses.setdefault(city, {}).update(addresses)
            
            order_details.extend(date_order_details)
            
            # 输出当日处理结果
            if date_demands:
                self.logger.info("   📊 %s: 解析到 %d 个城市的需求，共 %d 个有效订单项", order_date, len(date_demands), len(date_order_details))
            else:
                self.logger.warning("   ⚠️ %s: 未解析到任何有效需求", order_date)
        
        # 输出最终汇总统计
        self.logger.info("📊 最终数据汇总统计:")
        self.logger.info("   🏙️ 解析到的城市数: %d", len(demands))
        self.logger.info("   🏢 经销商总数: %d", sum(len(dealers) for dealers in city_dealer_count.values()))
        self.logger.info("   📦 订单详情总数: %d", len(order_details))
        
        if demands:
            self.logger.info("   📋 各城市需求明细:")
            for city, products in demands.items():
                total_qty = sum(products.values())
                dealer_count = len(city_dealer_count.get(city, set()))
                self.logger.info("     - %s: %d 种产品，总量 %.1f，%d 个经销商", city, len(products), total_qty, dealer_count)
        else:
            self.logger.error("   ❌ 未解析到任何城市需求数据")
            self.logger.error("   🔍 可能的原因:")
            self.logger.error("     - 输入文件格式不正确")
            self.logger.error("     - 经销商清单中的城市名称与运输网络配置不匹配")
            self.logger.error("     - 经销商编号在输入文件和经销商清单中不一致")
            self.logger.error("     - 数据字段解析错误")
        
        # 应用拼车逻辑：同城市多个地址的经销商优先拼车发货
        optimized_dealer_count_by_city = self._apply_carpool_logic(
            city_dealer_addresses, city_dealer_count
        )
        
        # 验证多城市经销商分发逻辑
        self._log_multi_city_dealers(dealer_address_info, city_dealer_count)
        
        # 填充订单详情中的经销商数量信息
        for order in order_details:
            city = order["city"]
            order["dealer_count_in_city"] = optimized_dealer_count_by_city.get(city, 1)
            order["carpool_optimized"] = optimized_dealer_count_by_city.get(city, 1) < len(city_dealer_count.get(city, set()))
        
        # 计算原始经销商数量（拼车优化前）
        original_dealer_count_by_city = {city: len(dealers) for city, dealers in city_dealer_count.items()}
        
        return demands, optimized_dealer_count_by_city, order_details, original_dealer_count_by_city
    
    def _group_orders_by_date(
        self, 
        in_rows: List[List[str]], 
        column_indices: Dict[str, int],
        dealer_to_city: Dict[str, str],
        dealer_address_info: Dict[str, Dict]
    ) -> Dict[str, List[List[str]]]:
        """按销售订单创建日期分组订单"""
        orders_by_date: Dict[str, List[List[str]]] = {}
        order_date_idx = column_indices.get("order_create_date", -1)
        
        for r in in_rows:
            if not r or len(r) <= max(column_indices.values()):
                continue
            
            # 解析订单创建日期
            order_date_str = ""
            if order_date_idx >= 0 and order_date_idx < len(r):
                order_date_str = r[order_date_idx].strip()
            
            # 如果没有日期或日期解析失败，使用默认分组
            if not order_date_str:
                order_date_str = "未知日期"
            else:
                # 尝试解析日期并标准化格式
                parsed_date = parse_date(order_date_str)
                if parsed_date:
                    order_date_str = parsed_date.strftime("%Y-%m-%d")
                else:
                    order_date_str = "未知日期"
            
            orders_by_date.setdefault(order_date_str, []).append(r)
        
        return orders_by_date
    
    def _process_date_group_orders(
        self,
        date_orders: List[List[str]],
        dealer_to_city: Dict[str, str],
        dealer_address_info: Dict[str, Dict],
        column_indices: Dict[str, int],
        order_date: str,
        is_picking_list: bool = False,
        picking_details_data: Dict[str, Dict[str, float]] = None
    ) -> Tuple[Dict[str, Dict[str, float]], Dict[str, Set], Dict[str, Dict[str, Dict]], List[Dict[str, Any]]]:
        """处理单个日期分组的订单，返回该日期的需求数据"""
        demands: Dict[str, Dict[str, float]] = {}
        city_dealer_count: Dict[str, Set] = {}
        city_dealer_addresses: Dict[str, Dict[str, Dict]] = {}
        order_details: List[Dict[str, Any]] = []
        
        self.logger.info("🔄 处理日期 %s 的 %d 个订单", order_date, len(date_orders))
        
        processed_count = 0
        skipped_count = 0
        error_details = []
        
        for r in date_orders:
            # 检查行数据完整性
            max_col_idx = max(v for v in column_indices.values() if v >= 0)
            if not r or len(r) <= max_col_idx:
                skipped_count += 1
                error_details.append(f"行数据不完整或为空")
                continue
                
            dealer_id = r[column_indices["dealer"]].strip() if column_indices["dealer"] >= 0 and column_indices["dealer"] < len(r) else ""
            
            # 获取转储单编号（用于拣货单匹配）
            transfer_order_idx = column_indices.get("transfer_order", -1)
            transfer_order_no = ""
            if transfer_order_idx >= 0 and transfer_order_idx < len(r):
                transfer_order_no = r[transfer_order_idx].strip()
            
            dealer_name = ""
            dealer_name_idx = column_indices.get("dealer_name", -1)
            if dealer_name_idx >= 0 and dealer_name_idx < len(r):
                dealer_name = r[dealer_name_idx].strip()
            product_codes = r[column_indices["product"]].strip() if column_indices["product"] >= 0 and column_indices["product"] < len(r) else ""
            qty = to_number(r[column_indices["qty"]]) if column_indices["qty"] >= 0 and column_indices["qty"] < len(r) else 0.0
            
            # 读取销售订单号
            sales_order_no = ""
            if column_indices["sales_order_no"] >= 0 and column_indices["sales_order_no"] < len(r):
                sales_order_no = r[column_indices["sales_order_no"]].strip()
            
            # 读取发货单号
            delivery_note_no = ""
            delivery_note_idx = column_indices.get("delivery_note_no", -1)
            if delivery_note_idx >= 0 and delivery_note_idx < len(r):
                delivery_note_no = r[delivery_note_idx].strip()
            
            # 验证关键字段
            if not dealer_id:
                skipped_count += 1
                error_details.append(f"经销商编号为空")
                continue
            if not product_codes:
                skipped_count += 1
                error_details.append(f"产品代码为空 (经销商: {dealer_id})")
                continue
            
            # 实现匹配逻辑：优先使用拣货单详情，找不到匹配则使用原计算方式
            matched_picking_details = False
            original_qty = qty
            
            # 确定用于拣货单匹配的键：优先使用转储单编号，其次使用经销商编号
            picking_match_key = transfer_order_no if transfer_order_no else dealer_id
            
            # 如果提供了拣货单详情文件，尝试匹配转储单编号
            if picking_details_data and picking_match_key in picking_details_data:
                # 找到匹配的转储单，检查物料号是否匹配
                transfer_details = picking_details_data[picking_match_key]
                
                # 处理物料号中用/分隔的多个产品代码
                products = [p.strip() for p in product_codes.split('/') if p.strip()]
                matched_products = {}
                
                # 尝试匹配每个产品代码
                for product in products:
                    normalized_product = CapacityParser.normalize_product_name(product)
                    if normalized_product in transfer_details:
                        matched_products[normalized_product] = transfer_details[normalized_product]
                        matched_picking_details = True
                
                if matched_picking_details:
                    # 使用拣货单详情中的数量信息
                    self.logger.debug("✅ 转储单 %s 匹配成功，使用拣货单详情数量", picking_match_key)
                    # 将匹配的产品和数量信息用于后续处理
                    qty = sum(matched_products.values())  # 总数量
                    products = list(matched_products.keys())  # 更新产品列表
                else:
                    # 虽然找到转储单，但物料号不匹配，使用原数量
                    products = [CapacityParser.normalize_product_name(p.strip()) for p in product_codes.split('/') if p.strip()]
                    self.logger.debug("⚠️ 转储单 %s 找到但物料号不匹配，使用原数量", picking_match_key)
            else:
                # 没有提供拣货单详情或未找到匹配的转储单，使用原计算方式
                products = [CapacityParser.normalize_product_name(p.strip()) for p in product_codes.split('/') if p.strip()]
                if picking_details_data:
                    self.logger.debug("ℹ️ 转储单 %s 未在拣货单详情中找到，使用原数量", picking_match_key)
            
            # 验证最终数量
            if qty <= 0:
                skipped_count += 1
                error_details.append(f"数量无效 (经销商: {dealer_id}, 数量: {qty})")
                continue
            
            # 对于拣货单详情文件，dealer_id实际上是转储单编号
            if is_picking_list:
                # 对于拣货单详情文件，使用默认城市处理逻辑
                city = self._determine_city(r, dealer_id, dealer_to_city, column_indices)
                if not city:
                    skipped_count += 1
                    error_details.append(f"转储单 {dealer_id} 无法确定城市")
                    continue
                # 不再检查 city_to_edge，城市有效性由 dealers.csv 决定
                
                # 对于拣货单详情文件，使用转储单编号作为虚拟经销商ID
                virtual_dealer_id = f"转储单_{dealer_id}"
                city_dealer_count.setdefault(city, set()).add(virtual_dealer_id)
                # 为拣货单创建虚拟地址信息
                city_dealer_addresses.setdefault(city, {})[virtual_dealer_id] = {
                    "dealer_id": virtual_dealer_id,
                    "city": city,
                    "address": f"转储单{dealer_id}目标地址",
                    "company_name": f"转储单{dealer_id}",
                }
            else:
                # 标准输入示例文件的处理逻辑
                city = self._determine_city(r, dealer_id, dealer_to_city, column_indices)
                if not city:
                    skipped_count += 1
                    error_details.append(f"经销商 {dealer_id} 无法确定城市")
                    continue
                # 不再检查 city_to_edge，城市有效性由 dealers.csv 决定
                
                # 记录经销商及其地址信息
                city_dealer_count.setdefault(city, set()).add(dealer_id)
                if dealer_id in dealer_address_info:
                    city_dealer_addresses.setdefault(city, {})[dealer_id] = dealer_address_info[dealer_id]
            
            # 计算时效要求
            time_requirement_days = self._calculate_time_requirement(r, column_indices)
            
            # 按产品分配数量
            if products:
                # 确定用于记录的dealer_id
                record_dealer_id = f"转储单_{dealer_id}" if is_picking_list else dealer_id
                
                # 如果是匹配了拣货单详情的情况，使用精确数量；否则平均分配
                if matched_picking_details and picking_details_data and picking_match_key in picking_details_data:
                    # 使用拣货单详情中的精确数量
                    transfer_details = picking_details_data[picking_match_key]
                    for product in products:
                        normalized_product = CapacityParser.normalize_product_name(product)
                        if normalized_product in transfer_details:
                            product_qty = transfer_details[normalized_product]
                            demands.setdefault(city, {}).setdefault(normalized_product, 0.0)
                            demands[city][normalized_product] += product_qty
                            
                            # 记录订单详情，包含日期信息
                            order_details.append({
                                "dealer_id": record_dealer_id,
                                "city": city,
                                "dealer_name": dealer_name,
                                "product": normalized_product,
                                "quantity": product_qty,
                                "time_requirement_days": time_requirement_days,
                                "total_original_qty": original_qty,
                                "order_date": order_date,
                                "sales_order_no": sales_order_no,
                                "delivery_note_no": delivery_note_no,
                                "dealer_count_in_city": None,
                                "picking_details_matched": True  # 标记使用了拣货单详情
                            })
                else:
                    # 原始逻辑：平均分配给所有产品
                    qty_per_product = qty / len(products)
                    for product in products:
                        normalized_product = CapacityParser.normalize_product_name(product)
                        demands.setdefault(city, {}).setdefault(normalized_product, 0.0)
                        demands[city][normalized_product] += qty_per_product
                        
                        # 记录订单详情，包含日期信息
                        order_details.append({
                            "dealer_id": record_dealer_id,
                            "city": city,
                            "dealer_name": dealer_name,
                            "product": normalized_product,
                            "quantity": qty_per_product,
                            "time_requirement_days": time_requirement_days,
                            "total_original_qty": original_qty,
                            "order_date": order_date,
                            "sales_order_no": sales_order_no,
                            "delivery_note_no": delivery_note_no,
                            "dealer_count_in_city": None,
                            "picking_details_matched": False  # 标记未使用拣货单详情
                        })
            
            processed_count += 1
        
        # 输出处理结果统计
        self.logger.info("   ✅ 成功处理: %d 个订单", processed_count)
        if skipped_count > 0:
            self.logger.warning("   ⚠️ 跳过: %d 个订单", skipped_count)
            # 显示前几个错误详情
            for i, error in enumerate(error_details[:5]):
                self.logger.warning("      - %s", error)
            if len(error_details) > 5:
                self.logger.warning("      - ... 还有 %d 个错误", len(error_details) - 5)
        
        return demands, city_dealer_count, city_dealer_addresses, order_details
    
    def _find_dealer_id_column(self, header: List[str]) -> int:
        """查找经销商编号列"""
        for i, h in enumerate(header):
            hs = str(h)
            if any(k in hs for k in ["经销商编号", "客户", "编码", "编号"]):
                return i
        return 0
    
    def _find_city_column(self, header: List[str], rows: List[List[str]]) -> Optional[int]:
        """查找城市列，基于表头名称匹配"""
        if len(header) == 0:
            return None

        # 优先基于表头名称匹配城市列
        city_keywords = ["城市", "市", "目的城市", "目的地", "发货城市"]
        for i, h in enumerate(header):
            hs = str(h).strip()
            for kw in city_keywords:
                if kw in hs:
                    return i
        
        # 如果没有找到，默认使用第2列（索引1），因为 dealers.csv 通常格式是：
        # 客户编号, 城市, 名称, 地址, ...
        if len(header) >= 2:
            return 1
        
        return None
    
    def _build_dealer_city_mapping(
        self, 
        dealer_rows: List[List[str]], 
        dealer_id_idx: int, 
        city_idx: Optional[int]
    ) -> Dict[str, str]:
        """构建经销商ID到城市的映射
        
        城市信息直接从 city_idx 列获取，并进行标准化处理
        """
        dealer_to_city: Dict[str, str] = {}
        
        for r in dealer_rows:
            if not r:
                continue
            did = r[dealer_id_idx].strip() if len(r) > dealer_id_idx else ""
            if not did:
                continue
            
            # 直接从城市列获取城市并标准化
            city = ""
            if city_idx is not None and city_idx >= 0 and len(r) > city_idx:
                city = self.normalize_city_name(r[city_idx])
            dealer_to_city[did] = city
        
        return dealer_to_city
    
    def _build_dealer_city_mapping_with_addresses(
        self, 
        dealer_rows: List[List[str]], 
        dealer_id_idx: int, 
        city_idx: Optional[int],
        header: List[str]
    ) -> Tuple[Dict[str, str], Dict[str, Dict]]:
        """构建经销商ID到城市的映射，同时返回地址详细信息
        
        城市信息直接从 city_idx 列获取，并进行标准化处理
        """
        dealer_to_city: Dict[str, str] = {}
        dealer_address_info: Dict[str, Dict] = {}
        
        # 识别地址相关列
        address_col = self._find_address_column(header)
        name_col = self._find_company_name_column(header)
        
        for r in dealer_rows:
            if not r:
                continue
            did = r[dealer_id_idx].strip() if len(r) > dealer_id_idx else ""
            if not did:
                continue
            
            # 直接从城市列获取城市并标准化
            city = ""
            if city_idx is not None and city_idx >= 0 and len(r) > city_idx:
                city = self.normalize_city_name(r[city_idx])
            
            addr_val = r[address_col].strip() if address_col >= 0 and len(r) > address_col else ""
            
            dealer_to_city[did] = city
            
            # 记录地址详细信息
            dealer_address_info[did] = {
                "dealer_id": did,
                "city": city,
                "address": addr_val,
                "company_name": r[name_col].strip() if name_col >= 0 and len(r) > name_col else "",
            }
        
        return dealer_to_city, dealer_address_info
    
    def _find_address_column(self, header: List[str]) -> int:
        """查找地址列"""
        for i, h in enumerate(header):
            hs = str(h).lower()
            if any(k in hs for k in ["地址", "街道", "详细地址", "收货地址"]):
                return i
        return -1
    
    def _find_company_name_column(self, header: List[str]) -> int:
        """查找公司名称列"""
        for i, h in enumerate(header):
            hs = str(h)
            if any(k in hs for k in ["名称", "公司", "经销商名称", "企业名称"]):
                return i
        return -1
    
    def _apply_carpool_logic(
        self, 
        city_dealer_addresses: Dict[str, Dict[str, Dict]], 
        city_dealer_count: Dict[str, Set]
    ) -> Dict[str, int]:
        """
        应用拼车逻辑：同城市多个地址的经销商优先拼车发货
        
        返回优化后的各城市"经销商点数"（用于计算运输时效）
        拼车逻辑：同城市的不同地址可以拼车，减少实际配送点数
        """
        optimized_count = {}
        
        for city, dealers in city_dealer_count.items():
            dealer_addresses = city_dealer_addresses.get(city, {})
            
            if len(dealers) <= 1:
                # 单个经销商，无需拼车
                optimized_count[city] = len(dealers)
                continue
            
            # 分析同城市的地址分布，识别可以拼车的地址
            unique_addresses = set()
            address_groups = {}  # 地址 -> [经销商列表]
            
            for dealer_id in dealers:
                if dealer_id in dealer_addresses:
                    addr_info = dealer_addresses[dealer_id]
                    address = addr_info.get("address", "")
                    company_name = addr_info.get("company_name", "")
                    
                    # 基于地址相似性进行分组（简化版：相同地址或相同公司名）
                    group_key = self._get_address_group_key(address, company_name)
                    if group_key not in address_groups:
                        address_groups[group_key] = []
                    address_groups[group_key].append(dealer_id)
                    unique_addresses.add(group_key)
                else:
                    # 没有地址信息的经销商单独计算
                    unique_addresses.add(f"unknown_{dealer_id}")
            
            # 拼车后的实际配送点数等于独特地址组数
            carpool_delivery_points = len(unique_addresses)
            optimized_count[city] = carpool_delivery_points

            # region agent log
            try:
                if city in {"天津", "杭州", "济南"} or len(dealers) > 5:
                    import json, time
                    with open(r"p:\项目\transport_optimization_model\.cursor\debug.log", "a", encoding="utf-8") as f:
                        f.write(json.dumps({
                            "sessionId": "debug-session",
                            "runId": "pre-fix",
                            "hypothesisId": "H3",
                            "location": "demands.py:_apply_carpool_logic",
                            "message": "carpool grouping summary",
                            "data": {
                                "city": city,
                                "dealer_count": len(dealers),
                                "group_count": carpool_delivery_points,
                                "sample_groups": list(unique_addresses)[:5],
                            },
                            "timestamp": int(time.time() * 1000),
                        }, ensure_ascii=False) + "\n")
            except Exception:
                pass
            # endregion
            
            if carpool_delivery_points < len(dealers):
                savings_eta = (len(dealers) - carpool_delivery_points) * 0.5
                self.logger.info("🚗 拼车优化 - %s: %d个经销商 -> %d个配送点 (节省%.1f天时效)", city, len(dealers), carpool_delivery_points, savings_eta)
        
        return optimized_count
    
    def _get_address_group_key(self, address: str, company_name: str) -> str:
        """
        生成地址分组的键值，用于判断是否可以拼车
        
        拼车规则：
        1. 相同详细地址的可以拼车
        2. 相同公司名称的不同地址可以拼车（同一公司的不同库房）
        """
        if address:
            # 提取关键地址信息（去除门牌号等细节）
            import re
            # 去除具体门牌号
            addr_clean = re.sub(r'\d+号|\d+楼|\d+层|\d+单元', '', address)
            addr_clean = re.sub(r'[0-9-]+号?', '', addr_clean)
            return f"addr_{addr_clean}"
        elif company_name:
            # 相同公司名称的归为一组
            return f"company_{company_name}"
        else:
            return "unknown"
    
    def _log_multi_city_dealers(
        self, 
        dealer_address_info: Dict[str, Dict], 
        city_dealer_count: Dict[str, Set]
    ) -> None:
        """记录多城市经销商分发情况"""
        # 统计基础经销商代码（去除后缀）出现在多个城市的情况
        base_dealer_cities = {}  # 基础经销商代码 -> [城市列表]
        
        for dealer_id, addr_info in dealer_address_info.items():
            city = addr_info.get("city", "")
            if not city:
                continue
            
            # 提取基础经销商代码（去除-1, -2等后缀）
            base_dealer = dealer_id.split('-')[0]
            if base_dealer not in base_dealer_cities:
                base_dealer_cities[base_dealer] = []
            if city not in base_dealer_cities[base_dealer]:
                base_dealer_cities[base_dealer].append(city)
        
        # 识别多城市分布的经销商
        multi_city_dealers = {
            dealer: cities for dealer, cities in base_dealer_cities.items() 
            if len(cities) > 1
        }
        
        if multi_city_dealers:
            self.logger.info("🏢 发现 %d 个经销商在多个城市有分布，将分别发货:", len(multi_city_dealers))
            for dealer, cities in multi_city_dealers.items():
                self.logger.info("  %s: %s", dealer, ', '.join(cities))
        
        # 统计拼车优化效果
        total_dealers = sum(len(dealers) for dealers in city_dealer_count.values())
        total_cities = len(city_dealer_count)
        self.logger.info("📊 经销商分布统计: %d 个城市，%d 个经销商点位", total_cities, total_dealers)
    
    def _detect_city_from_row(self, row: List[str]) -> str:
        """从行数据中检测城市 - 此方法已弃用，城市信息直接从 city_idx 列获取"""
        # 不再依赖 graph.city_names，直接返回空字符串
        # 城市应由 _find_city_column 定位的列直接提供
        return ""
    
    def _is_picking_list_format(self, header: List[str]) -> bool:
        """检测是否为拣货单详情文件格式"""
        picking_list_indicators = ["转储单编号", "源发地目标数量", "目的地存储仓位"]
        found_indicators = sum(1 for indicator in picking_list_indicators 
                             if any(indicator in str(h) for h in header))

        # 修正：若文件包含明显的经销商列，则优先视为标准订单文件，避免误把经销商编号当转储单号
        dealer_like_cols = ["经销商编号", "客户编码", "客户", "经销商"]
        has_dealer_cols = any(any(key in str(h) for key in dealer_like_cols) for h in header)

        # 只有在缺少经销商列且拣货单特征≥2 时，才判定为拣货单格式
        if found_indicators >= 2 and not has_dealer_cols:
            return True
        return False
    
    def _find_picking_columns(self, header: List[str]) -> Dict[str, int]:
        """查找拣货单详情文件的关键列索引"""
        def idx_of(keys: List[str], default: int = -1) -> int:
            for i, h in enumerate(header):
                hs = str(h)
                if any(k in hs for k in keys):
                    return i
            return default
        
        return {
            "transfer_order_no": idx_of(["转储单编号", "拣配单号"], 0),
            "material_code": idx_of(["物料号", "物料"], 2),
            "quantity": idx_of(["源发地目标数量", "销售订单数量"], 7),
            "create_date": idx_of(["创建日期", "销售订单日期"], 14),
        }
    
    def _find_input_columns(self, header: List[str]) -> Dict[str, int]:
        """查找输入文件的关键列索引，支持拣货单详情文件格式"""
        def idx_of(keys: List[str], default: int = -1) -> int:
            for i, h in enumerate(header):
                hs = str(h)
                if any(k in hs for k in keys):
                    return i
            return default
        
        return {
            "dealer": idx_of(["经销商编号", "客户编码", "客户", "经销商"], 1),
            "transfer_order": idx_of(["转储单编号", "拣配单号", "转储单号", "拣货单号"], -1),  # 转储单编号用于拣货单匹配
            "product": idx_of(["产品", "物料", "物料号"], 9),
            "qty": idx_of(["销售订单数量", "数量", "源发地目标数量"], 8),
            "req_ship_date": idx_of(["请求发货日期", "期望发货日期"], 12),
            "latest_arrival": idx_of(["经销商收货时间", "最晚到货", "收货"], 23),
            "province": idx_of(["省份描述", "省份", "省"], 3),
            "dealer_name": idx_of(["经销商名称", "客户名称"], 4),
            "order_create_date": idx_of(["销售订单创建日期", "订单创建日期", "创建日期"], 11),
            "sales_order_no": idx_of(["销售订单号", "订单号", "销售订单"], 7),
            "delivery_note_no": idx_of(["发货单号"], -1),
        }

    def _find_transfer_order_column(self, header: List[str]) -> Optional[int]:
        """查找转储单编号列，供拣货单匹配优先使用"""
        for i, h in enumerate(header):
            hs = str(h)
            if any(k in hs for k in ["转储单编号", "拣配单号", "转储单号", "拣货单号"]):
                return i
        return None
    
    def _determine_city(
        self, 
        row: List[str], 
        dealer_id: str, 
        dealer_to_city: Dict[str, str], 
        column_indices: Dict[str, int]
    ) -> str:
        """确定订单所属城市，仅使用 dealers.csv 中的城市映射"""
        # 直接从经销商清单获取城市，不再依赖 graph.city_to_edge 验证
        city = dealer_to_city.get(dealer_id, "").strip()
        
        # 如果经销商清单中没有找到城市，返回空字符串
        # 不再使用省份推断、经销商名称匹配等备选方案
        # 城市信息应完全来自 dealers.csv
        
        return city
    
    def _calculate_time_requirement(
        self, 
        row: List[str], 
        column_indices: Dict[str, int]
    ) -> Optional[float]:
        """计算时效要求（天数）"""
        req_ship_date = None
        latest_arrival_date = None
        
        req_ship_idx = column_indices["req_ship_date"]
        if req_ship_idx >= 0 and req_ship_idx < len(row):
            req_ship_date = parse_date(row[req_ship_idx])
        
        latest_arrival_idx = column_indices["latest_arrival"]
        if latest_arrival_idx >= 0 and latest_arrival_idx < len(row):
            latest_arrival_date = parse_date(row[latest_arrival_idx])
        
        if req_ship_date and latest_arrival_date:
            time_diff = latest_arrival_date - req_ship_date
            return time_diff.total_seconds() / (24 * 3600)  # 转换为天数
        
        return None


class CapacityParser:
    """装载容量解析器"""
    
    @staticmethod
    def normalize_product_name(name: str) -> str:
        """
        归一化产品名称，处理别名/缩写，避免容量匹配失败
        """
        if not name:
            return ""
        s = str(name).strip()
        alias_map = {
            "信尔美-2": "信尔美（2支装）",
            "信尔美-4": "信尔美（4支装）",
            "信尔美-6": "信尔美（4支装）",  # 无6支装容量数据，暂按4支装归并
        }
        return alias_map.get(s, s)

    @staticmethod
    def parse_truck_pallet_capacities(truck_csv: Path) -> Dict[str, int]:
        """解析冷链车每托可装"盒"数量：返回 {产品名称: 盒/托}"""
        header, rows = read_file_flexible(truck_csv)
        prod_idx = 0 if not header else 0
        capacities: Dict[str, int] = {}
        box_per_pallet_pattern = re.compile(r"(\d+)箱/(\d+)盒")
        
        for r in rows:
            if not r:
                continue
            name = r[prod_idx].strip()
            text = " ".join(r)
            m = box_per_pallet_pattern.search(text)
            if m:
                # groups: boxes_per_pallet, units_per_pallet(盒)
                units_per_pallet = int(m.group(2))
                capacities[name] = units_per_pallet
        return capacities
    
    @staticmethod
    def parse_product_box_dimensions(box_csv: Path) -> Dict[str, Tuple[float, float, float, int]]:
        """解析产品外箱尺寸，返回 {产品名称: (长mm, 宽mm, 高mm, 盒/箱)}"""
        header, rows = read_file_flexible(box_csv)
        dimensions: Dict[str, Tuple[float, float, float, int]] = {}
        
        product_idx = 0  # 产品名称
        spec_idx = 1     # 产品规格（盒/箱）
        size_idx = 2     # 产品外箱外径尺寸（MM）
        
        for r in rows:
            if not r or len(r) <= max(product_idx, spec_idx, size_idx):
                continue
                
            product_name = CapacityParser.normalize_product_name(r[product_idx].strip())
            spec_str = r[spec_idx].strip()
            size_str = r[size_idx].strip()
            
            if not product_name or not spec_str or not size_str:
                continue
                
            # 解析盒/箱数量
            spec_match = re.search(r'(\d+)盒/箱', spec_str)
            if not spec_match:
                continue
            boxes_per_case = int(spec_match.group(1))
            
            # 解析外箱尺寸 (长*宽*高)
            size_match = re.search(r'(\d+)\*(\d+)\*(\d+)', size_str)
            if not size_match:
                continue
            length = float(size_match.group(1))
            width = float(size_match.group(2))
            height = float(size_match.group(3))
            
            dimensions[product_name] = (length, width, height, boxes_per_case)
        
        return dimensions
    
    @staticmethod
    def calculate_pallet_volume_capacity(truck_csv: Path, box_csv: Path) -> Dict[str, float]:
        """基于体积计算每托装载能力，返回 {产品名称: 体积(立方毫米)/托}"""
        # 获取冷链车每托装箱数
        truck_capacities = {}
        header, rows = read_file_flexible(truck_csv)
        for r in rows:
            if not r:
                continue
            name = r[0].strip()
            text = " ".join(r)
            # 提取每托箱数
            boxes_match = re.search(r'每托：(\d+)箱', text)
            if boxes_match:
                truck_capacities[name] = int(boxes_match.group(1))
        
        # 获取产品外箱尺寸
        box_dimensions = CapacityParser.parse_product_box_dimensions(box_csv)
        
        # 计算每托体积容量
        pallet_volumes: Dict[str, float] = {}
        for product, boxes_per_pallet in truck_capacities.items():
            if product in box_dimensions:
                length, width, height, _ = box_dimensions[product]
                # 单箱体积（立方毫米）
                case_volume = length * width * height
                # 每托总体积容量
                pallet_volume = case_volume * boxes_per_pallet
                pallet_volumes[product] = pallet_volume
        
        return pallet_volumes
    
    @staticmethod
    def parse_box_capacities_by_volume(box_csv: Path, truck_csv: Path) -> Dict[str, Dict[str, int]]:
        """基于体积计算温控箱装载量，输出 {产品: {volume_label(如"83L"): 盒数}}"""
        # 获取产品外箱尺寸
        box_dimensions = CapacityParser.parse_product_box_dimensions(box_csv)
        
        # 温控箱规格定义（升 -> 立方毫米）
        box_volumes = {
            "27L": 27 * 1000000,    # 27L = 27,000,000 mm³
            "43L": 43 * 1000000,    # 43L = 43,000,000 mm³
            "83L": 83 * 1000000,    # 83L = 83,000,000 mm³
            "125L": 125 * 1000000,  # 125L = 125,000,000 mm³
            "150L": 150 * 1000000,  # 150L = 150,000,000 mm³ (假设)
        }
        
        capacities: Dict[str, Dict[str, int]] = {}
        
        for product_name, (length, width, height, boxes_per_case) in box_dimensions.items():
            # 计算单箱体积（立方毫米）
            case_volume = length * width * height
            
            # 计算每个温控箱规格的装载能力
            product_capacities = {}
            for size_label, box_volume in box_volumes.items():
                # 计算可装箱数
                cases_per_box = int(box_volume // case_volume)
                # 计算可装盒数
                boxes_per_box = cases_per_box * boxes_per_case
                
                if boxes_per_box > 0:
                    product_capacities[size_label] = boxes_per_box
            
            if product_capacities:
                capacities[product_name] = product_capacities
        
        return capacities
    
    @staticmethod
    def parse_product_volume_define(volume_file: Path) -> Dict[str, Dict[str, float]]:
        """
        读取 product-volume-define.xlsx，输出 {产品名: 信息字典}
        支持“产品名称”列作为物料映射后的标准名称（与 BusinessConfig.get_product_name 对齐）
        """
        header, rows = read_file_flexible(volume_file)
        if not header or not rows:
            return {}

        header_l = [str(h).strip().lower() for h in header]

        def idx(keys: List[str]) -> int:
            for i, h in enumerate(header_l):
                if any(k in h for k in keys):
                    return i
            return -1

        product_idx = idx(["product", "产品"])
        mapped_name_idx = idx(["产品名称", "product name", "product_name", "映射"])
        size_idx = idx(["box size", "尺寸"])
        volume_idx = idx(["box volume", "体积"])
        box_case_idx = idx(["box/case", "盒/箱"])
        box_pallet_idx = idx(["box/pallet", "盒/托"])

        size_pattern = re.compile(r"(\d+(?:\.\d+)?)\s*[xX*]\s*(\d+(?:\.\d+)?)\s*[xX*]\s*(\d+(?:\.\d+)?)")

        def to_float(v) -> Optional[float]:
            try:
                s = str(v).replace(",", "").strip()
                if not s:
                    return None
                return float(s)
            except Exception:
                return None

        product_info: Dict[str, Dict[str, float]] = {}

        for r in rows:
            if product_idx < 0 or len(r) <= product_idx:
                continue
            raw_name = str(r[product_idx]).strip()
            if not raw_name:
                continue
            mapped_name = ""
            if mapped_name_idx >= 0 and mapped_name_idx < len(r):
                mapped_name = str(r[mapped_name_idx]).strip()
            # 使用映射列优先，其次回落到原始 Product 列
            product_name = CapacityParser.normalize_product_name(mapped_name or raw_name)

            # 解析单盒尺寸
            length = width = height = None
            if size_idx >= 0 and size_idx < len(r):
                m = size_pattern.search(str(r[size_idx]))
                if m:
                    length, width, height = (float(m.group(1)), float(m.group(2)), float(m.group(3)))

            single_box_volume = None
            if volume_idx >= 0 and volume_idx < len(r):
                single_box_volume = to_float(r[volume_idx])

            if single_box_volume is None and length and width and height:
                single_box_volume = length * width * height

            boxes_per_case = None
            if box_case_idx >= 0 and box_case_idx < len(r):
                v = to_float(r[box_case_idx])
                boxes_per_case = int(v) if v and v > 0 else None

            boxes_per_pallet = None
            if box_pallet_idx >= 0 and box_pallet_idx < len(r):
                v = to_float(r[box_pallet_idx])
                boxes_per_pallet = int(v) if v and v > 0 else None

            info = {
                "length": length,
                "width": width,
                "height": height,
                "single_box_volume": single_box_volume or 0.0,
                "boxes_per_case": boxes_per_case or 0,
                "boxes_per_pallet": boxes_per_pallet or 0,
            }

            product_info[product_name] = info
            # 若有映射列且原始名不同，为兼容旧名也写入一份
            if mapped_name and raw_name != mapped_name and raw_name not in product_info:
                product_info[raw_name] = info

        return product_info

    @staticmethod
    def build_box_caps_from_product_volume(
        product_volume_data: Dict[str, Dict[str, float]],
        box_volume_upper_bounds_l: Dict[str, float],
    ) -> Dict[str, Dict[str, int]]:
        """
        基于产品单盒体积和温控箱体积区间计算装载量（盒数）
        返回 {产品: {volume_label(如"100L"): 盒数}}
        """
        if not product_volume_data:
            return {}

        capacities: Dict[str, Dict[str, int]] = {}
        for product_name, info in product_volume_data.items():
            single_box_volume = info.get("single_box_volume", 0.0) or 0.0
            if single_box_volume <= 0:
                continue

            product_caps: Dict[str, int] = {}
            for _, upper_l in box_volume_upper_bounds_l.items():
                box_volume_mm3 = float(upper_l) * 1_000_000  # L -> mm³
                boxes_per_box = int(box_volume_mm3 // single_box_volume)
                volume_label = f"{int(upper_l)}L" if float(upper_l).is_integer() else f"{upper_l}L"
                if boxes_per_box > 0:
                    product_caps[volume_label] = boxes_per_box

            if product_caps:
                capacities[product_name] = product_caps
        return capacities

    @staticmethod
    def parse_box_capacities_new(box_csv: Path) -> Dict[str, Dict[str, int]]:
        """
        解析 box_capacity_new.csv（含承运商列），输出 {产品: {volume_label(如"96L"): 盒/箱}}
        列示例:
        承运商,产品名称,产品规格,产品外箱外径尺寸（MM）,温控箱型（L）,温控内胆箱内径尺寸（MM）,最大装载量（盒）,最大装载量（箱）
        """
        header, rows = read_file_flexible(box_csv)
        if not header or not rows:
            return {}

        header_l = [str(h).strip().lower() for h in header]

        def idx(keys: List[str]) -> int:
            for i, h in enumerate(header_l):
                if any(k in h for k in keys):
                    return i
            return -1

        # 尽量根据表头定位，避免列顺序变动
        product_idx = idx(["产品名称", "product"])
        volume_idx = idx(["温控箱型", "箱型", "l"])
        capacity_idx = idx(["最大装载量", "装载量", "盒"])
        supplier_idx = idx(["承运商", "供应商", "carrier", "provider"])

        if product_idx < 0 or volume_idx < 0 or capacity_idx < 0:
            return {}

        def volume_to_label(volume: float) -> Optional[str]:
            """将体积(L)映射到体积标签，如 96 -> "96L" """
            try:
                v = float(volume)
            except Exception:
                return None
            if float(v).is_integer():
                return f"{int(v)}L"
            return f"{v}L"

        capacities: Dict[str, Dict[str, int]] = {}

        for r in rows:
            if len(r) <= max(product_idx, volume_idx, capacity_idx):
                continue

            raw_product_name = str(r[product_idx]).strip()
            volume_str = str(r[volume_idx]).strip()
            capacity_str = str(r[capacity_idx]).strip()
            supplier = str(r[supplier_idx]).strip() if supplier_idx >= 0 and supplier_idx < len(r) else ""

            if not raw_product_name or not volume_str or not capacity_str:
                continue

            # 解析箱型体积
            vol_match = re.search(r"(\d+)", volume_str)
            if not vol_match:
                continue
            try:
                volume_val = float(vol_match.group(1))
            except Exception:
                continue
            volume_label = volume_to_label(volume_val)
            if not volume_label:
                continue

            # 解析装载量（盒），兼容 "<48" 等格式
            cap_match = re.search(r"(\d+)", capacity_str)
            if not cap_match:
                continue
            try:
                capacity = int(cap_match.group(1))
                if capacity_str.startswith("<") or capacity_str.startswith("＜"):
                    capacity = max(1, capacity - 5)  # 保守估计
            except Exception:
                continue

            if capacity <= 0:
                continue

            # 拆分组合产品名称（如 "达攸同/达伯华/信必敏" -> ["达攸同", "达伯华", "信必敏"]）
            product_names = [p.strip() for p in raw_product_name.split('/') if p.strip()]
            if not product_names:
                continue
            
            # 为每个拆分后的产品名称创建容量配置
            for product_name in product_names:
                normalized_name = CapacityParser.normalize_product_name(product_name)
                # 若同一产品同一size出现多次（多供应商/多体积记录），取更大容量
                prev = capacities.setdefault(normalized_name, {}).get(volume_label)
                if prev is None or capacity > prev:
                    capacities[normalized_name][volume_label] = capacity
            
            # 同时保留原始组合名称的容量配置（用于兼容性）
            if len(product_names) > 1:
                normalized_combo = CapacityParser.normalize_product_name(raw_product_name)
                prev = capacities.setdefault(normalized_combo, {}).get(volume_label)
                if prev is None or capacity > prev:
                    capacities[normalized_combo][volume_label] = capacity

        return capacities

    @staticmethod
    def parse_box_capacities_new_by_supplier(box_csv: Path) -> Dict[str, Dict[str, Dict[str, int]]]:
        """
        解析 box_capacity_new.csv，保留承运商维度，输出 {供应商: {产品: {volume_label(如"96L"): 盒/箱}}}
        供按承运商逐单比价使用
        """
        header, rows = read_file_flexible(box_csv)
        if not header or not rows:
            return {}

        header_l = [str(h).strip().lower() for h in header]

        def idx(keys: List[str]) -> int:
            for i, h in enumerate(header_l):
                if any(k in h for k in keys):
                    return i
            return -1

        product_idx = idx(["产品名称", "product"])
        volume_idx = idx(["温控箱型", "箱型", "l"])
        capacity_idx = idx(["最大装载量", "装载量", "盒"])
        supplier_idx = idx(["承运商", "供应商", "carrier", "provider"])

        if product_idx < 0 or volume_idx < 0 or capacity_idx < 0 or supplier_idx < 0:
            return {}

        def volume_to_label(volume: float) -> Optional[str]:
            try:
                v = float(volume)
            except Exception:
                return None
            if float(v).is_integer():
                return f"{int(v)}L"
            return f"{v}L"

        capacities: Dict[str, Dict[str, Dict[str, int]]] = {}

        for r in rows:
            if len(r) <= max(product_idx, volume_idx, capacity_idx, supplier_idx):
                continue

            raw_product_name = str(r[product_idx]).strip()
            supplier = str(r[supplier_idx]).strip()
            volume_str = str(r[volume_idx]).strip()
            capacity_str = str(r[capacity_idx]).strip()

            if not supplier or not raw_product_name or not volume_str or not capacity_str:
                continue

            vol_match = re.search(r"(\d+)", volume_str)
            if not vol_match:
                continue
            try:
                volume_val = float(vol_match.group(1))
            except Exception:
                continue
            volume_label = volume_to_label(volume_val)
            if not volume_label:
                continue

            cap_match = re.search(r"(\d+)", capacity_str)
            if not cap_match:
                continue
            try:
                capacity = int(cap_match.group(1))
                if capacity_str.startswith("<") or capacity_str.startswith("＜"):
                    capacity = max(1, capacity - 5)
            except Exception:
                continue
            if capacity <= 0:
                continue

            # 拆分组合产品名称（如 "达攸同/达伯华/信必敏" -> ["达攸同", "达伯华", "信必敏"]）
            # 同时保留原始组合名称作为一个额外的键
            product_names = [p.strip() for p in raw_product_name.split('/') if p.strip()]
            if not product_names:
                continue
            
            # 为每个拆分后的产品名称创建容量配置
            for product_name in product_names:
                normalized_name = CapacityParser.normalize_product_name(product_name)
                prev = (
                    capacities.setdefault(supplier, {})
                    .setdefault(normalized_name, {})
                    .get(volume_label)
                )
                if prev is None or capacity > prev:
                    capacities[supplier][normalized_name][volume_label] = capacity
            
            # 同时保留原始组合名称的容量配置（用于兼容性）
            if len(product_names) > 1:
                normalized_combo = CapacityParser.normalize_product_name(raw_product_name)
                prev = (
                    capacities.setdefault(supplier, {})
                    .setdefault(normalized_combo, {})
                    .get(volume_label)
                )
                if prev is None or capacity > prev:
                    capacities[supplier][normalized_combo][volume_label] = capacity

        return capacities

    @staticmethod
    def parse_box_volumes_by_supplier(box_csv: Path) -> Dict[str, Dict[str, float]]:
        """
        解析 box_capacity_new.csv，按供应商记录箱型体积（L），输出 {供应商: {volume_label: volume}}
        仅用于展示，容量仍由 parse_box_capacities_new 计算。
        """
        header, rows = read_file_flexible(box_csv)
        if not header or not rows:
            return {}

        header_l = [str(h).strip().lower() for h in header]

        def idx(keys: List[str]) -> int:
            for i, h in enumerate(header_l):
                if any(k in h for k in keys):
                    return i
            return -1

        supplier_idx = idx(["承运商", "供应商", "carrier", "provider"])
        volume_idx = idx(["温控箱型", "箱型", "l"])
        if supplier_idx < 0 or volume_idx < 0:
            return {}

        def volume_to_label(volume: float) -> Optional[str]:
            try:
                v = float(volume)
            except Exception:
                return None
            if float(v).is_integer():
                return f"{int(v)}L"
            return f"{v}L"

        mapping: Dict[str, Dict[str, float]] = {}
        for r in rows:
            if len(r) <= max(supplier_idx, volume_idx):
                continue
            supplier = str(r[supplier_idx]).strip()
            volume_str = str(r[volume_idx]).strip()
            if not supplier or not volume_str:
                continue
            vol_match = re.search(r"(\d+(?:\.\d+)?)", volume_str)
            if not vol_match:
                continue
            try:
                volume_val = float(vol_match.group(1))
            except Exception:
                continue
            volume_label = volume_to_label(volume_val)
            if not volume_label:
                continue
            mapping.setdefault(supplier, {})
            # 若同一供应商同一volume_label出现多次，保留首次或更小的体积作为代表
            if volume_label not in mapping[supplier] or volume_val < mapping[supplier][volume_label]:
                mapping[supplier][volume_label] = volume_val

        return mapping

    @staticmethod
    def parse_box_capacities(box_csv: Path) -> Dict[str, Dict[str, int]]:
        """解析温控箱装载量文件，输出 {产品: {volume_label(如"83L"): 盒/箱}}"""
        header, rows = read_file_flexible(box_csv)
        capacities: Dict[str, Dict[str, int]] = {}
        
        # 找到各列的索引
        product_idx = 0  # 产品名称
        volume_idx = 3   # 温控箱型（L）
        capacity_idx = 5 # 最大装载量（盒）
        
        for r in rows:
            if not r or len(r) <= max(product_idx, volume_idx, capacity_idx):
                continue
                
            product_name = CapacityParser.normalize_product_name(r[product_idx].strip())
            volume_str = r[volume_idx].strip()
            capacity_str = r[capacity_idx].strip()
            
            if not product_name or not volume_str or not capacity_str:
                continue
                
            # 解析温控箱容积
            try:
                volume = float(volume_str)
                size_label = f"{int(volume)}L" if float(volume).is_integer() else f"{volume}L"
            except (ValueError, TypeError):
                continue
                
            # 解析装载量（盒）
            # 处理 "<48" 这种格式，提取数字
            capacity_match = re.search(r'(\d+)', capacity_str)
            if not capacity_match:
                continue
                
            try:
                capacity = int(capacity_match.group(1))
                # 如果是 "<XX" 格式，使用稍小的值作为容量
                if capacity_str.startswith('<') or capacity_str.startswith('＜'):
                    capacity = max(1, capacity - 5)  # 保守估计
            except (ValueError, TypeError):
                continue
                
            # 存储到结果中
            if product_name not in capacities:
                capacities[product_name] = {}
            capacities[product_name][size_label] = capacity
                
        return capacities
    
    @staticmethod
    def parse_box_prices_from_csv(price_csv: Path) -> Dict[str, float]:
        """从温控箱类型与单价.csv 解析价格，返回 {A-E: price}（旧版格式，保留兼容）"""
        if not price_csv.exists():
            return {}
        header, rows = read_file_flexible(price_csv)
        prices: Dict[str, float] = {}
        if not rows:
            return prices
        
        # 新的解析逻辑：直接按列索引读取第3行（单价行）
        if len(rows) >= 3:  # 确保有足够的行数
            price_row = rows[2]  # 第3行是单价行（索引2）
            # 按列索引读取 A,B,C,D,E 的价格
            for i, size in enumerate(["A", "B", "C", "D", "E"], 1):  # 从第2列开始
                if i < len(price_row):
                    v = to_number(price_row[i])
                    if v is not None and v > 0:
                        prices[size] = float(v)
        
        # 备用解析：寻找包含"单价"的行
        if not prices:
            for r in rows:
                line = "".join(r)
                if "单价" in line:
                    # 尝试按 header 中 A-E 列号读取
                    try:
                        colmap = {ch: idx for idx, ch in enumerate(header)}
                        for size in ["A", "B", "C", "D", "E"]:
                            idx = colmap.get(size)
                            if idx is not None and idx < len(r):
                                v = to_number(r[idx])
                                if v is not None:
                                    prices[size] = float(v)
                    except Exception:
                        pass
                    break
        return prices



