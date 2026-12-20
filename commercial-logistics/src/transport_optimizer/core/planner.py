"""运输规划器主模块"""

import logging
import math
import re
import ast
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..config.business_config import BusinessConfig
from ..config.transport_config import TransportConfig
from ..utils.file_utils import write_file_flexible, parse_supplier_box_prices, parse_supplier_truck_prices, parse_supplier_box_prices_detailed
from .demands import CapacityParser, DemandLoader
from .graph import CommonRoutes, Graph
from .optimization import OptimizationEngine


class TransportPlanner:
    """运输规划器主类"""
    
    def __init__(self, graph: Graph, common_routes: Optional[CommonRoutes] = None):
        self.graph = graph
        self.common_routes = common_routes
        self.demand_loader = DemandLoader(graph)
        self.optimizer = OptimizationEngine(graph)
        self.logger = logging.getLogger("transport_optimizer.planner")
        self.current_order_details = None  # 存储当前订单详情
        self.current_boxes_per_pallet: Dict[str, int] = {}  # 产品 -> 每托装载盒数
        self.box_size_volume_by_supplier: Dict[str, Dict[str, float]] = {}  # {supplier: {size_label: volume_l}}
        # 供应商报价数据
        self.supplier_box_prices: Dict[str, Dict[str, float]] = {}  # {城市: {供应商: 价格}}
        self.supplier_truck_prices: Dict[str, Dict[str, float]] = {}  # {城市: {供应商: 价格}}
        # 详细箱型报价 {城市: {供应商: {箱型: 价格}}}
        self.supplier_box_prices_detailed: Dict[str, Dict[str, Dict[str, float]]] = {}
        # 按供应商的装载容量数据 {供应商: {产品: {箱型: 装载量}}}
        self.box_caps_by_supplier: Dict[str, Dict[str, Dict[str, int]]] = {}
    
    @classmethod
    def from_configs(
        cls, 
        graph_config_path: Path, 
        common_routes_path: Optional[Path] = None
    ) -> "TransportPlanner":
        """从配置文件创建规划器"""
        graph = Graph.from_yaml(graph_config_path)
        common_routes = None
        if common_routes_path and common_routes_path.exists():
            common_routes = CommonRoutes.from_yaml(common_routes_path)
        return cls(graph, common_routes)
    
    def plan_transport(
        self,
        input_csv: Path,
        dealers_csv: Path,
        truck_csv: Path,
        box_capacity_csv: Path,
        box_price_csv: Optional[Path] = None,
        box_prices: Optional[Dict[str, float]] = None,
        picking_details_csv: Optional[Path] = None,
        supplier_box_price_file: Optional[Path] = None,
        supplier_truck_price_file: Optional[Path] = None,
        max_stops: Optional[int] = None,
        progress_callback=None,
    ) -> List[Dict[str, Any]]:
        """执行运输规划
        
        Args:
            progress_callback: 可选的进度回调函数，签名为 (progress: int, status: str) -> None
                              progress: 0-100 的进度百分比
                              status: 当前状态描述文本
        """
        def update_progress(progress: int, status: str):
            """更新进度的辅助函数"""
            if progress_callback:
                progress_callback(progress, status)
        
        update_progress(5, "📦 加载供应商报价...")
        # 0. 加载供应商报价数据（默认强制要求存在）
        if supplier_box_price_file is None:
            supplier_box_price_file = Path("input_tables/suppllier-price-of-box-tranport.xlsx")
        if supplier_truck_price_file is None:
            supplier_truck_price_file = Path("input_tables/suppllier-price-of-truck-tranport.xlsx")
        self._load_supplier_prices(supplier_box_price_file, supplier_truck_price_file)
        
        update_progress(15, "📋 加载需求数据...")
        # 1. 加载需求数据
        self.logger.info("加载需求数据...")
        demands, dealer_count_by_city, order_details, original_dealer_count_by_city = self.demand_loader.load_demands(
            input_csv, dealers_csv, picking_details_csv
        )
        self.current_order_details = order_details  # 存储订单详情供后续使用
        self.current_dealers_csv = dealers_csv  # 存储经销商清单路径
        self.current_max_stops = max_stops
        # 统计城市级订单数（按销售订单号或经销商编号兜底）
        order_count_by_city: Dict[str, int] = {}
        order_keys_by_city: Dict[str, set] = {}
        for od in order_details:
            city = str(od.get("city", "")).strip()
            if not city:
                continue
            sales_order_no = str(od.get("sales_order_no", "")).strip()
            dealer_id = str(od.get("dealer_id", "")).strip()
            order_key = sales_order_no or dealer_id
            if not order_key:
                continue
            order_keys_by_city.setdefault(city, set()).add(order_key)
        order_count_by_city = {c: len(v) for c, v in order_keys_by_city.items()}
        self.logger.info("解析到城市数: %d", len(demands))
        self.logger.info("经销商总数: %d", sum(dealer_count_by_city.values()))

        # region agent log
        try:
            import json, time
            if max_stops is not None:
                cities_to_check = ["天津", "杭州", "济南"]
                over_limit = {
                    city: dealer_count_by_city.get(city, 0)
                    for city in cities_to_check
                    if dealer_count_by_city.get(city, 0) > max_stops
                }
                with open(r"p:\项目\transport_optimization_model\.cursor\debug.log", "a", encoding="utf-8") as f:
                    f.write(json.dumps({
                        "sessionId": "debug-session",
                        "runId": "pre-fix",
                        "hypothesisId": "H7",
                        "location": "planner.py:plan_transport",
                        "message": "dealer count vs max_stops",
                        "data": {
                            "max_stops": max_stops,
                            "city_dealer_count": {c: dealer_count_by_city.get(c, 0) for c in cities_to_check},
                            "over_limit": over_limit,
                        },
                        "timestamp": int(time.time() * 1000),
                    }, ensure_ascii=False) + "\n")
        except Exception:
            pass
        # endregion

        # region agent log
        try:
            import json, time
            max_stops = getattr(self, "current_max_stops", None)
            if max_stops:
                id_orders = {}
                id_dealers = {}
                id_cities = {}
                for r in detailed_records:
                    if str(r.get("箱型/车型", "")).strip() != "冷链车":
                        continue
                    identifier = str(r.get("编号", "")).strip()
                    order_no = str(r.get("订单号", "")).strip()
                    dealer_id = str(r.get("收货公司代码", "")).strip()
                    city = str(r.get("目的城市", "")).strip()
                    if not identifier or identifier == "/":
                        continue
                    if order_no:
                        id_orders.setdefault(identifier, set()).add(order_no)
                    if dealer_id:
                        id_dealers.setdefault(identifier, set()).add(dealer_id)
                    if city:
                        id_cities.setdefault(identifier, set()).add(city)
                over_order = {
                    k: {
                        "order_count": len(v),
                        "dealer_count": len(id_dealers.get(k, set())),
                        "cities": sorted(list(id_cities.get(k, set()))),
                    }
                    for k, v in id_orders.items()
                    if len(v) > max_stops
                }
                if over_order:
                    with open(r"p:\项目\transport_optimization_model\.cursor\debug.log", "a", encoding="utf-8") as f:
                        f.write(json.dumps({
                            "sessionId": "debug-session",
                            "runId": "post-fix",
                            "hypothesisId": "H17",
                            "location": "planner.py:_save_detailed_plan",
                            "message": "identifier order count exceeds max_stops",
                            "data": {
                                "max_stops": max_stops,
                                "over_order": over_order,
                            },
                            "timestamp": int(time.time() * 1000),
                        }, ensure_ascii=False) + "\n")
        except Exception:
            pass
        # endregion
        
        # 拼车优化统计
        original_total = sum(original_dealer_count_by_city.values())
        optimized_total = sum(dealer_count_by_city.values())
        carpool_savings = original_total - optimized_total
        if carpool_savings > 0:
            self.logger.info("🚗 拼车优化效果: 原始%d个配送点 -> 优化后%d个配送点，节省%d个配送点", 
                           original_total, optimized_total, carpool_savings)
        
        if not demands:
            self.logger.error("未从输入中解析到任何需求。请检查输入文件与经销商清单映射是否正确")
            return []
        
        update_progress(25, "🔧 解析装载容量配置...")
        # 2. 解析装载容量配置
        self.logger.info("解析装载容量配置...")
        product_volume_file = Path("input_tables/product-volume-define.xlsx")
        product_volume_data = {}
        if product_volume_file.exists():
            product_volume_data = CapacityParser.parse_product_volume_define(product_volume_file)

        # 将产品体积表的键标准化为业务产品名（与 BusinessConfig 映射一致），避免物料码与产品名不一致
        if product_volume_data:
            normalized = {}
            for key, info in product_volume_data.items():
                normalized[key] = info  # 保留原键
                mapped = BusinessConfig.get_product_name(key)
                if mapped:
                    normalized[mapped] = info
            product_volume_data = normalized

        boxes_per_pallet_by_product = {
            name: info.get("boxes_per_pallet", 0)
            for name, info in product_volume_data.items()
            if info.get("boxes_per_pallet", 0) > 0
        }
        # 保存当前批次的托容量映射，供后续导出计算托数
        self.current_boxes_per_pallet = boxes_per_pallet_by_product

        # 温控箱装载量：优先使用 box_capacity_new.csv（旧版容量表），再回退到体积/旧表
        box_caps = CapacityParser.parse_box_capacities_new(box_capacity_csv)
        # 记录按供应商的实际体积，用于编号展示
        self.box_size_volume_by_supplier = CapacityParser.parse_box_volumes_by_supplier(box_capacity_csv)
        # 加载按供应商的装载容量数据 {供应商: {产品: {箱型: 装载量}}}
        self.box_caps_by_supplier = CapacityParser.parse_box_capacities_new_by_supplier(box_capacity_csv)

        # 其次：产品体积推算
        if not box_caps and product_volume_data:
            box_caps = CapacityParser.build_box_caps_from_product_volume(
                product_volume_data,
                TransportConfig.BoxConfig.BOX_VOLUME_UPPER_BOUNDS_L,
            )

        # 再次回退：基于体积的旧解析
        if not box_caps:
            box_caps = CapacityParser.parse_box_capacities_by_volume(box_capacity_csv, truck_csv)
        # 最后兜底：旧CSV解析
        if not box_caps:
            box_caps = CapacityParser.parse_box_capacities(box_capacity_csv)

        # 旧逻辑的托容量数据保留为兜底
        units_per_pallet = CapacityParser.parse_truck_pallet_capacities(truck_csv)
        # 为日志与兜底初始化为空字典，避免 None 参与 len()
        box_dimensions = {}
        pallet_volumes = {}
        
        self.logger.debug("解析车辆装载量条目: %d, 温控箱装载量产品数: %d", len(units_per_pallet), len(box_caps))
        self.logger.debug("基于体积计算 - 产品外箱尺寸: %d, 托盘体积容量: %d", len(box_dimensions), len(pallet_volumes))
        
        update_progress(35, "💰 处理温控箱价格...")
        # 3. 处理温控箱价格
        final_box_prices = self._prepare_box_prices(box_price_csv, box_prices)
        self.logger.info(
            "温控箱单价: 16-30L=%.1f, 31-60L=%.1f, 61-100L=%.1f, 101-130L=%.1f, 131-170L=%.1f",
            final_box_prices.get("16-30L", 0.0),
            final_box_prices.get("31-60L", 0.0),
            final_box_prices.get("61-100L", 0.0),
            final_box_prices.get("101-130L", 0.0),
            final_box_prices.get("131-170L", 0.0),
        )
        
        update_progress(50, "🚗 计算直达运输方案...")
        # 4. 计算直达运输方案
        self.logger.info("计算直达运输方案...")
        truck_plan = self.optimizer.plan_direct_routes(
            demands,
            units_per_pallet,
            dealer_count_by_city,
            pallet_volumes,
            box_dimensions,
            original_dealer_count_by_city,
            boxes_per_pallet_by_product,
            self.supplier_truck_prices,
            max_stops,
            order_count_by_city,
        )
        self.logger.info("生成直达运输 %d 条记录", len(truck_plan))
        
        update_progress(70, "🔍 逐城市成本对比与选择...")
        # 5. 逐城市成本对比与选择
        self.logger.info("开始逐城市成本对比与选择...")
        final_plan = self._select_per_city_optimal(
            truck_plan, demands, box_caps, final_box_prices, order_details, self.supplier_box_prices
        )

        # region agent log
        try:
            import json, time
            if max_stops is not None:
                over_limit_cities = [c for c, cnt in dealer_count_by_city.items() if cnt > max_stops]
                if over_limit_cities:
                    truck_counts = {}
                    for p in final_plan:
                        if p.get("mode") != "truck":
                            continue
                        city = p.get("city", "")
                        if city in over_limit_cities:
                            truck_counts.setdefault(city, []).append(int(p.get("vehicles_count", 1) or 1))
                    with open(r"p:\项目\transport_optimization_model\.cursor\debug.log", "a", encoding="utf-8") as f:
                        f.write(json.dumps({
                            "sessionId": "debug-session",
                            "runId": "pre-fix",
                            "hypothesisId": "H11",
                            "location": "planner.py:plan_transport",
                            "message": "max_stops vs truck vehicles_count",
                            "data": {
                                "max_stops": max_stops,
                                "over_limit_cities": {c: dealer_count_by_city.get(c, 0) for c in over_limit_cities},
                                "truck_vehicle_counts": truck_counts,
                            },
                            "timestamp": int(time.time() * 1000),
                        }, ensure_ascii=False) + "\n")
        except Exception:
            pass
        # endregion
        
        update_progress(90, "📊 统计最终方案...")
        # 6. 统计最终方案
        total_cost = sum(r.get("total_cost", 0.0) for r in final_plan)
        truck_count = sum(1 for r in final_plan if r.get("mode") == "truck")
        box_count = sum(1 for r in final_plan if r.get("mode") == "box")
        carpool_count = sum(1 for r in final_plan if r.get("carpool_optimized", False))
        total_carpool_savings = sum(r.get("carpool_savings", 0) for r in final_plan)
        
        self.logger.info("最终方案统计: 总成本=%.2f元, 冷链车记录=%d条, 温控箱记录=%d条",
                   total_cost, truck_count, box_count)
        if carpool_count > 0:
            eta_savings = total_carpool_savings * 0.5
            self.logger.info("🚗 拼车优化: %d个城市使用拼车, 节省%d个配送点, 节省%.1f天时效",
                       carpool_count, total_carpool_savings, eta_savings)
        
        update_progress(100, "✅ 优化完成！")
        return final_plan
    
    def _load_supplier_prices(
        self, 
        supplier_box_price_file: Optional[Path], 
        supplier_truck_price_file: Optional[Path]
    ) -> None:
        """加载供应商报价数据"""
        # 加载温控箱供应商报价（强制要求存在且非空）
        if not supplier_box_price_file or not supplier_box_price_file.exists():
            raise FileNotFoundError(f"温控箱供应商报价文件不存在: {supplier_box_price_file}")
        self.supplier_box_prices = parse_supplier_box_prices(supplier_box_price_file)
        if not self.supplier_box_prices:
            raise ValueError(f"温控箱供应商报价文件解析为空: {supplier_box_price_file}")
        self.logger.info("成功加载温控箱供应商报价，覆盖 %d 个城市", len(self.supplier_box_prices))
        
        # 加载详细箱型报价 {城市: {供应商: {箱型: 价格}}}
        self.supplier_box_prices_detailed = parse_supplier_box_prices_detailed(supplier_box_price_file)
        self.logger.info("成功加载温控箱供应商详细报价，覆盖 %d 个城市", len(self.supplier_box_prices_detailed))
        
        # 加载冷链车供应商报价（强制要求存在且非空）
        if not supplier_truck_price_file or not supplier_truck_price_file.exists():
            raise FileNotFoundError(f"冷链车供应商报价文件不存在: {supplier_truck_price_file}")
        self.supplier_truck_prices = parse_supplier_truck_prices(supplier_truck_price_file)
        if not self.supplier_truck_prices:
            raise ValueError(f"冷链车供应商报价文件解析为空: {supplier_truck_price_file}")
        self.logger.info("成功加载冷链车供应商报价，覆盖 %d 个城市", len(self.supplier_truck_prices))
                
    
    def _get_supplier_prices_for_city(self, city: str, transport_mode: str) -> Optional[Dict[str, float]]:
        """获取指定城市和运输方式的供应商报价"""
        if transport_mode == "box":
            return self.supplier_box_prices.get(city)
        elif transport_mode == "truck":
            return self.supplier_truck_prices.get(city)
        return None
    
    def _prepare_box_prices(
        self, 
        box_price_csv: Optional[Path], 
        box_prices: Optional[Dict[str, float]]
    ) -> Dict[str, float]:
        """准备温控箱价格配置：仅使用供应商报价的最低价"""
        # 供应商报价应已在 _load_supplier_prices 中加载到 self.supplier_box_prices
        # self.supplier_box_prices 结构: {city: {supplier: price_min_over_box_types}}
        # 因 supplier 解析已取最小箱型价，这里再取所有城市/供应商的全局最小价，作为各箱型区间的单价。
        prices = []
        for city_prices in self.supplier_box_prices.values():
            if city_prices:
                prices.extend([v for v in city_prices.values() if v is not None and v > 0])
        if not prices:
            raise ValueError("温控箱供应商报价解析为空，无法计算箱价")
        
        min_price = min(prices)
        final_box_prices = {
            label: min_price for label in TransportConfig.BoxConfig.BOX_VOLUME_UPPER_BOUNDS_L.keys()
        }
        return final_box_prices
    
    def _pack_order_by_supplier(
        self,
        city: str,
        order_demands: Dict[str, float],
        supplier: str,
    ) -> Optional[Dict[str, Any]]:
        """
        为单个订单模拟指定承运商的装箱方案（不支持混装）
        
        规则：任意不同产品必须分开装箱
        
        Args:
            city: 目的城市
            order_demands: 订单需求 {物料号: 数量}
            supplier: 承运商名称
        
        Returns:
            装箱方案 {"supplier": str, "total_cost": float, "box_details": [{volume_l, count, product}], "feasible": bool}
            若不可行返回 None
        """
        # 获取该供应商在该城市的箱型报价
        city_detailed_prices = self.supplier_box_prices_detailed.get(city, {})
        supplier_prices = city_detailed_prices.get(supplier, {})
        if not supplier_prices:
            return None
        
        # 获取该供应商的装载容量
        supplier_caps = self.box_caps_by_supplier.get(supplier, {})
        if not supplier_caps:
            return None
        
        # 箱型区间到实际体积的映射（从 box_size_volume_by_supplier 获取）
        supplier_volumes = self.box_size_volume_by_supplier.get(supplier, {})
        
        total_cost = 0.0
        total_waste_volume = 0.0
        box_details = []  # [{volume_l, count, product, size_label, unit_price}]
        
        # 按产品逐一装箱（不混装）
        # 同名产品（不同物料号）先合并，避免重复装箱
        product_demands: Dict[str, Dict[str, Any]] = {}
        for material_code, qty in order_demands.items():
            if qty <= 0:
                continue
            product_name = BusinessConfig.get_product_name(material_code)
            if not product_name:
                continue
            if product_name not in product_demands:
                product_demands[product_name] = {"qty": 0.0, "sample_code": material_code}
            product_demands[product_name]["qty"] += qty

        for product_name, info in product_demands.items():
            qty = info["qty"]
            sample_code = info["sample_code"]
            result = self._pack_single_product(
                sample_code, qty, supplier, supplier_caps,
                supplier_prices, supplier_volumes
            )
            if result is None:
                return None
            total_cost += result["cost"]
            total_waste_volume += float(result.get("waste_volume", 0.0) or 0.0)
            box_details.extend(result["details"])
        
        return {
            "supplier": supplier,
            "total_cost": total_cost,
            "box_details": box_details,
            "waste_volume": total_waste_volume,
            "feasible": True,
        }
    
    def _pack_single_product(
        self,
        material_code: str,
        qty: float,
        supplier: str,
        supplier_caps: Dict[str, Dict[str, int]],
        supplier_prices: Dict[str, float],
        supplier_volumes: Dict[str, float],
    ) -> Optional[Dict[str, Any]]:
        """单个产品独立装箱（不混装）"""
        product_name = BusinessConfig.get_product_name(material_code)
        prod_caps = self._get_product_caps(product_name, supplier_caps)
        
        if not prod_caps:
            return None
        
        cost = 0.0
        details = []
        
        # 多箱型组合：最少箱数，允许超装
        options = []  # [(size_label, cap, price, volume_l)]
        max_cap = 0
        for size_label, cap in prod_caps.items():
            if cap <= 0:
                continue
            price = self._get_box_price_for_size(supplier_prices, size_label, supplier_volumes)
            if price is None or price <= 0:
                continue
            volume_l = supplier_volumes.get(size_label, self._size_label_to_default_volume(size_label))
            options.append((size_label, cap, price, volume_l))
            if cap > max_cap:
                max_cap = cap
        
        if not options or max_cap <= 0:
            return None
        
        min_boxes = int(math.ceil(qty / float(max_cap)))
        max_sum = int(qty + max_cap)
        # sum -> (total_volume, total_cost, prev_sum, size_label)
        dp_steps = [{0: (0.0, 0.0, None, None)}]
        
        for _ in range(1, min_boxes + 1):
            prev = dp_steps[-1]
            current = {}
            for prev_sum, prev_entry in prev.items():
                prev_volume = prev_entry[0]
                prev_cost = prev_entry[1]
                for size_label, cap, price, volume_l in options:
                    total_sum = prev_sum + cap
                    if total_sum > max_sum:
                        continue
                    total_volume = prev_volume + float(volume_l or 0)
                    total_cost = prev_cost + price
                    existing = current.get(total_sum)
                    if (
                        existing is None
                        or total_volume < existing[0]
                        or (total_volume == existing[0] and total_cost < existing[1])
                    ):
                        current[total_sum] = (total_volume, total_cost, prev_sum, size_label)
            dp_steps.append(current)
        
        final_dp = dp_steps[min_boxes]
        if not final_dp:
            return None
        
        candidates = [s for s in final_dp.keys() if s >= qty]
        if not candidates:
            return None
        best_sum = None
        best_waste = None
        best_cost = None
        for total_sum in candidates:
            entry = final_dp.get(total_sum)
            if not entry:
                continue
            total_volume, total_cost, _, _ = entry
            if total_sum <= 0:
                continue
            waste_units = float(total_sum - qty)
            waste_volume = waste_units * (float(total_volume) / float(total_sum))
            if (
                best_sum is None
                or waste_volume < best_waste
                or (waste_volume == best_waste and total_cost < best_cost)
            ):
                best_sum = total_sum
                best_waste = waste_volume
                best_cost = total_cost
        if best_sum is None:
            return None
        
        # 回溯组合
        counts: Dict[str, int] = {}
        sum_cursor = best_sum
        for step in range(min_boxes, 0, -1):
            entry = dp_steps[step].get(sum_cursor)
            if not entry:
                return None
            _, _, prev_sum, size_label = entry
            if size_label is None:
                return None
            counts[size_label] = counts.get(size_label, 0) + 1
            sum_cursor = prev_sum
        
        # 生成明细与成本
        option_lookup = {opt[0]: opt for opt in options}
        items = []
        for size_label, count in counts.items():
            opt = option_lookup.get(size_label)
            volume_l = opt[3] if opt else None
            items.append((size_label, count, volume_l, opt))
        
        def _vol_key(item):
            vol = item[2]
            return float(vol) if vol is not None else 0.0
        
        for size_label, count, volume_l, opt in sorted(items, key=_vol_key, reverse=True):
            if not opt:
                continue
            _, cap, price, _ = opt
            cost += count * price
            details.append({
                "volume_l": volume_l,
                "count": count,
                "product": product_name,
                "size_label": size_label,
                "unit_price": price,
                "mixed": False,  # 标记为非混装
            })
        
        total_capacity = 0.0
        total_volume = 0.0
        size_counts = {}
        for size_label, count, volume_l, opt in items:
            if not opt:
                continue
            _, cap, _, _ = opt
            total_capacity += float(cap) * float(count)
            total_volume += float(volume_l or 0) * float(count)
            size_counts[size_label] = size_counts.get(size_label, 0) + count
        waste_volume = 0.0
        if total_capacity > 0:
            waste_volume = (float(total_capacity) - float(qty)) * (float(total_volume) / float(total_capacity))
        return {"cost": cost, "details": details, "waste_volume": waste_volume}
    
    def _pack_mixed_products(
        self,
        demands: Dict[str, float],
        supplier: str,
        supplier_caps: Dict[str, Dict[str, int]],
        supplier_prices: Dict[str, float],
        supplier_volumes: Dict[str, float],
    ) -> Optional[Dict[str, Any]]:
        """
        多产品混装装箱
        
        策略：按总需求量选择合适箱型，多个产品共享箱子空间
        """
        if not demands:
            return {"cost": 0.0, "details": []}
        
        cost = 0.0
        details = []
        
        # 收集所有产品的容量配置（取并集，用于确定可用箱型）
        all_size_caps = {}  # {size_label: min_cap}
        product_caps_map = {}  # {product_name: {size_label: cap}}
        
        for material_code, qty in demands.items():
            product_name = BusinessConfig.get_product_name(material_code)
            prod_caps = self._get_product_caps(product_name, supplier_caps)
            if not prod_caps:
                return None
            product_caps_map[product_name] = prod_caps
            
            for size_label, cap in prod_caps.items():
                if size_label not in all_size_caps:
                    all_size_caps[size_label] = cap
                else:
                    # 混装时使用各产品容量的最小值（保守估计）
                    all_size_caps[size_label] = min(all_size_caps[size_label], cap)
        
        # 按箱型从大到小处理
        size_labels_sorted = sorted(all_size_caps.keys(), key=lambda s: all_size_caps[s], reverse=True)
        
        # 转换需求为按产品名称索引
        remaining_demands = {}  # {product_name: remaining_qty}
        for material_code, qty in demands.items():
            product_name = BusinessConfig.get_product_name(material_code)
            remaining_demands[product_name] = remaining_demands.get(product_name, 0) + qty
        
        # 贪心装箱：尽量用大箱装更多产品
        for size_label in size_labels_sorted:
            price = self._get_box_price_for_size(supplier_prices, size_label, supplier_volumes)
            if price is None or price <= 0:
                continue
            
            volume_l = supplier_volumes.get(size_label, self._size_label_to_default_volume(size_label))
            
            # 持续装箱直到所有产品都装完或该箱型无法再装
            while True:
                # 计算该箱型还能装多少
                total_remaining = sum(remaining_demands.values())
                if total_remaining <= 0:
                    break
                
                # 计算该箱可装的总容量（取该箱型下所有产品的最小容量）
                box_capacity = all_size_caps[size_label]
                if box_capacity <= 0:
                    break
                
                # 计算需要多少箱
                boxes_needed = int(math.ceil(total_remaining / float(box_capacity)))
                
                # 一次只开一个箱，尝试塞满
                products_in_box = []
                remaining_space = box_capacity
                
                for product_name in list(remaining_demands.keys()):
                    if remaining_demands[product_name] <= 0:
                        continue
                    
                    # 该产品在当前箱型的容量
                    prod_cap = product_caps_map.get(product_name, {}).get(size_label, 0)
                    if prod_cap <= 0:
                        continue
                    
                    # 计算可装入的数量
                    can_fit = min(remaining_demands[product_name], remaining_space)
                    if can_fit > 0:
                        products_in_box.append((product_name, can_fit))
                        remaining_demands[product_name] -= can_fit
                        remaining_space -= can_fit
                
                if not products_in_box:
                    break  # 没有产品能装入该箱型
                
                # 记录这个箱子
                cost += price
                # 合并同一箱子中的产品描述
                product_names = "+".join([p[0] for p in products_in_box])
                details.append({
                    "volume_l": volume_l,
                    "count": 1,
                    "product": product_names,
                    "size_label": size_label,
                    "unit_price": price,
                    "mixed": len(products_in_box) > 1,  # 标记是否为混装
                    "contents": products_in_box,  # 详细内容
                })
        
        # 检查是否所有产品都装完
        total_remaining = sum(remaining_demands.values())
        if total_remaining > 0:
            return None
        
        return {"cost": cost, "details": details}
    
    def _get_product_caps(
        self,
        product_name: str,
        supplier_caps: Dict[str, Dict[str, int]],
    ) -> Dict[str, int]:
        """获取产品的容量配置，支持模糊匹配"""
        prod_caps = supplier_caps.get(product_name, {})
        
        if not prod_caps:
            def _normalize(s: str) -> str:
                return "".join(ch for ch in s.lower() if ch not in "/()（） ")
            pn_norm = _normalize(product_name)
            for k in supplier_caps.keys():
                kn = _normalize(k)
                if pn_norm and (pn_norm in kn or kn in pn_norm):
                    prod_caps = supplier_caps.get(k, {})
                    break
        
        return prod_caps
    
    def _get_box_price_for_size(
        self,
        supplier_prices: Dict[str, float],
        size_label: str,
        supplier_volumes: Dict[str, float],
    ) -> Optional[float]:
        """
        根据箱型标签获取对应的价格
        
        Args:
            supplier_prices: 该供应商的报价 {箱型: 价格}，如 {"96L": 200, "82L": 260}
            size_label: 箱型标签，如 "96L"（体积即标签）
            supplier_volumes: 供应商的箱型体积映射 {volume_label: volume_l}
        """
        if not supplier_prices or not size_label:
            return None
        # 仅使用体积标签精确匹配（如 "96L"）
        price = supplier_prices.get(str(size_label).strip())
        if price is None:
            return None
        return price
    
    def _volume_to_price_label(self, volume_l: float) -> Optional[str]:
        """将体积映射到价格区间标签"""
        if volume_l <= 30:
            return "16-30L"
        elif volume_l <= 60:
            return "31-60L"
        elif volume_l <= 100:
            return "61-100L"
        elif volume_l <= 130:
            return "101-130L"
        elif volume_l <= 170:
            return "131-170L"
        return None
    
    def _size_label_to_default_volume(self, size_label: str) -> float:
        """将箱型标签转换为默认体积"""
        m = re.search(r"(\d+(?:\.\d+)?)", str(size_label))
        if m:
            try:
                return float(m.group(1))
            except Exception:
                pass
        label_to_volume = {"A": 27, "B": 56, "C": 83, "D": 125, "E": 160}
        return label_to_volume.get(size_label, 100)
    
    def _compute_order_best_box_solution(
        self,
        city: str,
        order_demands: Dict[str, float],
        product_order: Optional[List[str]] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        为单个订单计算最优温控箱方案（遍历所有供应商取最低价）
        
        Args:
            city: 目的城市
            order_demands: 订单需求 {物料号: 数量}
        
        Returns:
            最优方案 {"supplier": str, "total_cost": float, "box_details": [...], "identifier": "56L*1+96L*2", "all_solutions": [...]}
            若不可行返回 None
        """
        # 先根据规则选定供应商
        product_codes = list(order_demands.keys())
        selected_supplier = BusinessConfig.select_logistics_supplier(
            city,
            "box",
            product_codes=product_codes,
        )
        suppliers = [selected_supplier]
        
        best_solution = None
        all_solutions = []  # 保存所有可行方案用于比较展示
        
        for supplier in suppliers:
            solution = self._pack_order_by_supplier(city, order_demands, supplier)
            if solution and solution.get("feasible"):
                # 记录所有可行方案
                all_solutions.append({
                    "supplier": solution["supplier"],
                    "total_cost": solution["total_cost"],
                })
                if best_solution is None:
                    best_solution = solution
                else:
                    best_waste = float(best_solution.get("waste_volume", 0.0) or 0.0)
                    best_cost = float(best_solution.get("total_cost", 0.0) or 0.0)
                    cand_waste = float(solution.get("waste_volume", 0.0) or 0.0)
                    cand_cost = float(solution.get("total_cost", 0.0) or 0.0)
                    if cand_waste < best_waste or (cand_waste == best_waste and cand_cost < best_cost):
                        best_solution = solution
        
        if best_solution:
            # 生成编号字符串，如 "56L*1+96L*2"
            identifier = self._generate_box_identifier(
                best_solution["box_details"],
                product_order=product_order,
            )
            best_solution["identifier"] = identifier
            # 按成本排序并添加所有方案列表
            best_solution["all_solutions"] = sorted(all_solutions, key=lambda x: x["total_cost"])
        
        return best_solution
    
    def _generate_box_identifier(
        self,
        box_details: List[Dict[str, Any]],
        product_order: Optional[List[str]] = None,
    ) -> str:
        """
        根据装箱明细生成编号字符串，如 "56L*1+96L*2"
        
        Args:
            box_details: [{volume_l, count, product, ...}]
        """
        if not box_details:
            return ""

        # 若提供产品顺序，按产品顺序输出并区分不同产品的装箱方式
        if product_order:
            product_volume_counts: Dict[str, Dict[int, int]] = {}
            seen_products: List[str] = []
            for detail in box_details:
                product = detail.get("product", "")
                vol = int(detail.get("volume_l", 0))
                cnt = detail.get("count", 0)
                if not product or vol <= 0 or cnt <= 0:
                    continue
                if product not in product_volume_counts:
                    product_volume_counts[product] = {}
                    seen_products.append(product)
                product_volume_counts[product][vol] = product_volume_counts[product].get(vol, 0) + cnt

            parts: List[str] = []
            product_sequence = list(product_order or [])
            for pname in seen_products:
                if pname not in product_sequence:
                    product_sequence.append(pname)
            
            for pname in product_sequence:
                vol_counts = product_volume_counts.get(pname, {})
                if not vol_counts:
                    continue
                sorted_items = sorted(vol_counts.items(), key=lambda x: x[0], reverse=True)
                part_str = "+".join([f"{vol}L*{cnt}" for vol, cnt in sorted_items])
                parts.append(f"({part_str})")
            
            return "+".join(parts)

        # 默认：按体积聚合计数
        volume_counts: Dict[int, int] = {}
        for detail in box_details:
            vol = int(detail.get("volume_l", 0))
            cnt = detail.get("count", 0)
            if vol > 0 and cnt > 0:
                volume_counts[vol] = volume_counts.get(vol, 0) + cnt

        if not volume_counts:
            return ""

        # 按体积降序排列
        sorted_items = sorted(volume_counts.items(), key=lambda x: x[0], reverse=True)
        parts = [f"{vol}L*{cnt}" for vol, cnt in sorted_items]
        return "+".join(parts)

    def _select_per_city_optimal(
        self,
        truck_plan: List[Dict[str, Any]], 
        demands: Dict[str, Dict[str, float]], 
        box_caps: Dict[str, Dict[str, int]], 
        box_prices: Dict[str, float],
        order_details: List[Dict[str, Any]] = None,
        supplier_box_prices: Optional[Dict[str, Dict[str, float]]] = None
    ) -> List[Dict[str, Any]]:
        """
        逐城市选择最优运输方式（冷链车 vs 温控箱）
        
        新逻辑：按订单号粒度计算温控箱方案，取最低价承运商，
        再与城市汇总的冷链车方案比较。
        """
        final_assignments = []
        
        # 按城市分组处理（直达运输下每个城市都是单独的路线）
        city_assignments: Dict[str, List[Dict[str, Any]]] = {}
        for assignment in truck_plan:
            city = assignment['city']
            city_assignments.setdefault(city, []).append(assignment)
        
        # 按城市、订单号聚合订单详情
        city_order_map: Dict[str, Dict[str, Dict[str, float]]] = {}  # {city: {order_no: {material: qty}}}
        city_order_product_order: Dict[str, Dict[str, List[str]]] = {}  # {city: {order_no: [product_name,...]}}
        if order_details:
            for od in order_details:
                city = od.get("city", "")
                order_no = od.get("sales_order_no", "") or f"ORD_{od.get('dealer_id', '')}"
                material = od.get("product", "")
                qty = float(od.get("quantity", 0) or 0)
                if city and material and qty > 0:
                    city_order_map.setdefault(city, {}).setdefault(order_no, {}).setdefault(material, 0.0)
                    city_order_map[city][order_no][material] += qty
                    product_name = BusinessConfig.get_product_name(material)
                    if product_name:
                        city_order_product_order.setdefault(city, {}).setdefault(order_no, [])
                        if product_name not in city_order_product_order[city][order_no]:
                            city_order_product_order[city][order_no].append(product_name)
        
        # 存储每个订单的最优温控箱方案，供后续输出使用
        self._order_box_solutions: Dict[str, Dict[str, Any]] = {}  # {order_no: solution}
        
        for city, assignments in city_assignments.items():
            # 计算冷链车方案总成本
            truck_total_cost = sum(a.get('total_cost', 0.0) for a in assignments)
            truck_total_distance = assignments[0].get('total_distance_km', 0.0)
            truck_total_eta = assignments[0].get('total_eta_days', 0.0)
            truck_pallets = sum(a.get('pallets_city', 0) for a in assignments)
            
            # 按订单计算温控箱方案并汇总
            city_orders = city_order_map.get(city, {})
            box_total_cost = 0.0
            all_box_solutions = []
            all_feasible = True
            
            if city_orders:
                for order_no, order_demands in city_orders.items():
                    product_order = city_order_product_order.get(city, {}).get(order_no, [])
                    solution = self._compute_order_best_box_solution(
                        city, order_demands, product_order=product_order
                    )
                    if solution:
                        box_total_cost += solution["total_cost"]
                        all_box_solutions.append(solution)
                        self._order_box_solutions[order_no] = solution
                    else:
                        all_feasible = False
                        break
            else:
                # 若无订单详情，回退到原有城市级别计算
                feasible, box_cost, box_assign, total_boxes, breakdown = self.optimizer.compute_box_feasibility_and_cost(
                    city, demands, box_caps, supplier_box_prices
                )
                all_feasible = feasible
                box_total_cost = box_cost
            
            # 记录成本对比
            self.logger.info("城市成本对比 - %s", city)
            self.logger.info("  冷链车方案: 成本=%.2f元, 距离=%.1fkm, 时效=%.1f天, 托盘=%d个", 
                       truck_total_cost, truck_total_distance, truck_total_eta, truck_pallets)
            if all_feasible:
                self.logger.info("  温控箱方案: 总成本=%.2f元 (按订单计算，共%d个订单)", 
                           box_total_cost, len(all_box_solutions))
                for sol in all_box_solutions:
                    self.logger.info(
                        "    订单方案: 供应商=%s 成本=%.2f 编号=%s",
                        sol.get("supplier", ""),
                        sol.get("total_cost", 0),
                        sol.get("identifier", ""),
                    )
            else:
                self.logger.info("  温控箱方案: 不可行(缺容量配置或供应商报价)")
            
            # 选择更优方案（仅按成本）
            if all_feasible and box_total_cost < truck_total_cost:
                self.logger.info("  → 选择温控箱方案 (可行且成本更低)")
                # 生成温控箱 assignments，并保存冷链车成本用于统计
                box_assignments = self._generate_box_assignments_from_solutions(
                    city, all_box_solutions, demands
                )
                for ba in box_assignments:
                    ba["truck_cost_alternative"] = truck_total_cost  # 保存冷链车成本用于统计运输模式节约
                final_assignments.extend(box_assignments)
            else:
                self.logger.info("  → 选择冷链车方案 (成本优势或温控箱不可行)")
                final_assignments.extend(assignments)
        
        return final_assignments
    
    def _generate_box_assignments_from_solutions(
        self,
        city: str,
        solutions: List[Dict[str, Any]],
        demands: Dict[str, Dict[str, float]],
    ) -> List[Dict[str, Any]]:
        """根据装箱方案生成 assignments 列表"""
        assignments = []
        for sol in solutions:
            total_boxes = sum(d.get("count", 0) for d in sol.get("box_details", []))
            # 聚合方案中的产品需求
            alloc = {}
            for detail in sol.get("box_details", []):
                product = detail.get("product", "")
                if product:
                    alloc[product] = alloc.get(product, 0) + detail.get("count", 0)
            alloc["box_size"] = sol.get("identifier", "")
            alloc["supplier"] = sol.get("supplier", "")
            
            assignments.append({
                "mode": "box",
                "route_name": f"{self.graph.origin}-{city}-air",
                "city": city,
                "eta_days": 1.0,
                "total_distance_km": 0.0,
                "total_eta_days": 1.0,
                "total_cost": sol.get("total_cost", 0.0),
                "vehicles_count": total_boxes,
                "pallets_city": 0,
                "route_cities": str([self.graph.origin, city]),
                "allocation": str(alloc),
                "box_identifier": sol.get("identifier", ""),
                "box_supplier": sol.get("supplier", ""),
            })
        return assignments
    
    def save_plan(self, plan: List[Dict[str, Any]], output_path: Path, order_details: List[Dict[str, Any]] = None) -> None:
        """保存规划结果到文件 (支持CSV和Excel格式)"""
        # 判断是否使用新的输出格式
        details_to_use = order_details or self.current_order_details
        if details_to_use and len(details_to_use) > 0:
            self._save_detailed_plan(plan, output_path, details_to_use)
        else:
            # 保持原有格式用于兼容性
            headers = [
                "mode", "route_name", "city", "eta_days", "total_distance_km",
                "total_eta_days", "total_cost", "vehicles_count", "pallets_city",
                "route_cities", "allocation", "carpool_optimized", "original_dealer_count",
                "optimized_dealer_count", "carpool_savings"
            ]
            write_file_flexible(output_path, headers, plan, "运输方案")
        self.logger.info("已生成方案: %s", str(output_path))
    
    def _save_detailed_plan(self, plan: List[Dict[str, Any]], output_path: Path, order_details: List[Dict[str, Any]]) -> None:
        """按照输出示例.csv格式保存详细运输方案"""
        # 新的输出格式头部
        headers = [
            "序号", "预约取件日期", "运单编号", "温度计编号", "车牌号", "订单号", "交货单号",
            "所属板块（商业物流/非商业物流", "发件方（公司全称）", "起始城市", "收货公司代码",
            "目的城市", "收件公司", "收货地址", "收货人", "收件人电话", "收货人backup", 
            "收件人手机", "装载形式（整车/零担）", "温度要求", "药品名", "箱型/车型", 
            "备注", "物流供应商", "所用数目", "编号", "拼车车辆编号", "托数（冷链车）"
        ]
        
        # 按城市聚合成本、托数、需求量，用于分摊到订单
        city_cost_map: Dict[str, float] = {}
        city_pallets_map: Dict[str, float] = {}
        for p in plan:
            city = p.get("city", "")
            if not city:
                continue
            city_cost_map[city] = city_cost_map.get(city, 0.0) + float(p.get("total_cost", 0.0) or 0.0)
            city_pallets_map[city] = city_pallets_map.get(city, 0.0) + float(p.get("pallets_city", 0.0) or 0.0)

        city_qty_map: Dict[str, float] = {}
        for order in order_details:
            city = order.get("city", "")
            qty = float(order.get("quantity", 0.0) or 0.0)
            if city:
                city_qty_map[city] = city_qty_map.get(city, 0.0) + qty
        
        # 生成车辆编号映射：拼车路线使用相同编号，直达路线使用不同编号
        vehicle_number_mapping = self._generate_vehicle_numbers(plan)

        # 为冷链车非拼车场景预分配车辆编号（按城市、按经销商，限制最大配送点）
        self._city_truck_vehicle_codes = {}
        self._city_dealer_vehicle_code = {}
        max_stops = getattr(self, "current_max_stops", None)
        if max_stops:
            # 计算各城市冷链车总车辆数
            city_truck_vehicle_total: Dict[str, int] = {}
            for p in plan:
                if p.get("mode") != "truck":
                    continue
                city = p.get("city", "")
                count = int(p.get("vehicles_count", 1) or 1)
                if city:
                    city_truck_vehicle_total[city] = city_truck_vehicle_total.get(city, 0) + max(1, count)
            # 构建每个城市的车辆编号列表
            for city, total_count in city_truck_vehicle_total.items():
                base_code = vehicle_number_mapping.get(city, "C0001")
                prefix = base_code[0]
                try:
                    start_num = int(base_code[1:])
                except Exception:
                    start_num = 1
                    prefix = "C"
                codes = [f"{prefix}{start_num + i:04d}" for i in range(max(1, total_count))]
                self._city_truck_vehicle_codes[city] = codes
            # 按城市分配经销商到车辆编号，单车最多 max_stops 个经销商
            city_dealers: Dict[str, List[str]] = {}
            for order in order_details:
                city = str(order.get("city", "")).strip()
                dealer_id = str(order.get("dealer_id", "")).strip()
                if not city or not dealer_id:
                    continue
                city_dealers.setdefault(city, [])
                if dealer_id not in city_dealers[city]:
                    city_dealers[city].append(dealer_id)
            for city, dealers in city_dealers.items():
                codes = self._city_truck_vehicle_codes.get(city, [])
                if not codes:
                    continue
                self._city_dealer_vehicle_code.setdefault(city, {})
                code_idx = 0
                code_count = 0
                for dealer_id in dealers:
                    if code_idx >= len(codes):
                        # 超出车辆数量时继续复用最后一个编号（避免空值）
                        code_idx = len(codes) - 1
                    self._city_dealer_vehicle_code[city][dealer_id] = codes[code_idx]
                    code_count += 1
                    if code_count >= max_stops:
                        code_idx += 1
                        code_count = 0

        # region agent log
        try:
            import json, time
            max_stops = getattr(self, "current_max_stops", None)
            if max_stops and self._city_truck_vehicle_codes:
                city_summary = {}
                for city, codes in self._city_truck_vehicle_codes.items():
                    dealer_map = self._city_dealer_vehicle_code.get(city, {})
                    counts = {}
                    for dealer_id, code in dealer_map.items():
                        counts[code] = counts.get(code, 0) + 1
                    over = {k: v for k, v in counts.items() if v > max_stops}
                    if city in {"济南", "杭州", "天津"} or over:
                        city_summary[city] = {
                            "vehicles": len(codes),
                            "dealer_count": len(dealer_map),
                            "over_limit": over,
                        }
                if city_summary:
                    with open(r"p:\项目\transport_optimization_model\.cursor\debug.log", "a", encoding="utf-8") as f:
                        f.write(json.dumps({
                            "sessionId": "debug-session",
                            "runId": "post-fix",
                            "hypothesisId": "H16",
                            "location": "planner.py:_save_detailed_plan",
                            "message": "dealer to vehicle assignment summary",
                            "data": {
                                "max_stops": max_stops,
                                "city_summary": city_summary,
                            },
                            "timestamp": int(time.time() * 1000),
                        }, ensure_ascii=False) + "\n")
        except Exception:
            pass
        # endregion
        
        detailed_records = []
        
        # 按订单号分组订单详情，聚合每个订单的车辆信息
        grouped_orders = self._group_orders_by_order_number(order_details, plan, vehicle_number_mapping)

        # 为冷链车非拼车场景预分配订单到车辆编号（按城市、按订单，限制最大配送点）
        self._city_order_vehicle_code = {}
        max_stops = getattr(self, "current_max_stops", None)
        if max_stops:
            city_orders: Dict[str, List[str]] = {}
            for order_no, group_data in grouped_orders.items():
                city = str(group_data.get("city", "")).strip()
                if not city:
                    continue
                city_orders.setdefault(city, []).append(order_no)
            for city, orders in city_orders.items():
                codes = self._city_truck_vehicle_codes.get(city, [])
                if not codes:
                    continue
                self._city_order_vehicle_code.setdefault(city, {})
                code_idx = 0
                code_count = 0
                for order_no in orders:
                    if code_idx >= len(codes):
                        code_idx = len(codes) - 1
                    self._city_order_vehicle_code[city][order_no] = codes[code_idx]
                    code_count += 1
                    if code_count >= max_stops:
                        code_idx += 1
                        code_count = 0
        
        # 为每个订单分组生成一条输出记录
        for seq_no, (order_no, group_data) in enumerate(grouped_orders.items(), 1):
            # 构建输出记录（传入订单号和分组数据）
            record = self._build_output_record_by_order(
                seq_no, order_no, group_data, plan, vehicle_number_mapping,
                city_cost_map, city_qty_map, city_pallets_map
            )
            detailed_records.append(record)

        # region agent log
        try:
            import json, time
            max_stops = getattr(self, "current_max_stops", None)
            if max_stops:
                id_orders = {}
                for r in detailed_records:
                    if str(r.get("箱型/车型", "")).strip() != "冷链车":
                        continue
                    identifier = str(r.get("编号", "")).strip()
                    order_no = str(r.get("订单号", "")).strip()
                    if not identifier or identifier == "/" or not order_no:
                        continue
                    id_orders.setdefault(identifier, set()).add(order_no)
                over_order = {k: len(v) for k, v in id_orders.items() if len(v) > max_stops}
                if over_order:
                    with open(r"p:\项目\transport_optimization_model\.cursor\debug.log", "a", encoding="utf-8") as f:
                        f.write(json.dumps({
                            "sessionId": "debug-session",
                            "runId": "post-fix",
                            "hypothesisId": "H18",
                            "location": "planner.py:_save_detailed_plan",
                            "message": "orders per identifier exceeds max_stops",
                            "data": {
                                "max_stops": max_stops,
                                "over_order": over_order,
                            },
                            "timestamp": int(time.time() * 1000),
                        }, ensure_ascii=False) + "\n")
        except Exception:
            pass
        # endregion

        # region agent log
        try:
            import json, time
            carpool_code_cities = {}
            for r in detailed_records:
                code = str(r.get("拼车车辆编号", "")).strip()
                city = str(r.get("目的城市", "")).strip()
                if not code or code == "/" or not city:
                    continue
                carpool_code_cities.setdefault(code, set()).add(city)
            cross_city_codes = {k: sorted(list(v)) for k, v in carpool_code_cities.items() if len(v) > 1}
            if cross_city_codes:
                with open(r"p:\项目\transport_optimization_model\.cursor\debug.log", "a", encoding="utf-8") as f:
                    f.write(json.dumps({
                        "sessionId": "debug-session",
                        "runId": "pre-fix",
                        "hypothesisId": "H8",
                        "location": "planner.py:_save_detailed_plan",
                        "message": "carpool code appears in multiple cities",
                        "data": {
                            "cross_city_codes": cross_city_codes,
                        },
                        "timestamp": int(time.time() * 1000),
                    }, ensure_ascii=False) + "\n")
        except Exception:
            pass
        # endregion

        # region agent log
        try:
            import json, time
            identifier_cities = {}
            for r in detailed_records:
                code = str(r.get("编号", "")).strip()
                city = str(r.get("目的城市", "")).strip()
                if not code or not city:
                    continue
                identifier_cities.setdefault(code, set()).add(city)
            cross_city_identifiers = {k: sorted(list(v)) for k, v in identifier_cities.items() if len(v) > 1}
            if cross_city_identifiers:
                with open(r"p:\项目\transport_optimization_model\.cursor\debug.log", "a", encoding="utf-8") as f:
                    f.write(json.dumps({
                        "sessionId": "debug-session",
                        "runId": "pre-fix",
                        "hypothesisId": "H9",
                        "location": "planner.py:_save_detailed_plan",
                        "message": "identifier appears in multiple cities",
                        "data": {
                            "cross_city_identifiers": cross_city_identifiers,
                        },
                        "timestamp": int(time.time() * 1000),
                    }, ensure_ascii=False) + "\n")
        except Exception:
            pass
        # endregion

        # region agent log
        try:
            import json, time, re
            # 检测冷链车编号范围是否跨城市重叠（如 C0003-C0004 与 C0004）
            truck_code_ranges = []  # [(city, start_num, end_num, raw)]
            for r in detailed_records:
                if str(r.get("箱型/车型", "")).strip() != "冷链车":
                    continue
                city = str(r.get("目的城市", "")).strip()
                raw_code = str(r.get("编号", "")).strip()
                if not city or not raw_code:
                    continue
                m = re.match(r"^C(\d{4})(?:-C(\d{4}))?$", raw_code)
                if not m:
                    continue
                start_num = int(m.group(1))
                end_num = int(m.group(2)) if m.group(2) else start_num
                truck_code_ranges.append((city, start_num, end_num, raw_code))
            overlaps = []
            for i in range(len(truck_code_ranges)):
                c1, s1, e1, r1 = truck_code_ranges[i]
                for j in range(i + 1, len(truck_code_ranges)):
                    c2, s2, e2, r2 = truck_code_ranges[j]
                    if c1 == c2:
                        continue
                    if not (e1 < s2 or e2 < s1):
                        overlaps.append({
                            "city_a": c1,
                            "code_a": r1,
                            "city_b": c2,
                            "code_b": r2,
                        })
            if overlaps:
                with open(r"p:\项目\transport_optimization_model\.cursor\debug.log", "a", encoding="utf-8") as f:
                    f.write(json.dumps({
                        "sessionId": "debug-session",
                        "runId": "pre-fix",
                        "hypothesisId": "H10",
                        "location": "planner.py:_save_detailed_plan",
                        "message": "truck code ranges overlap across cities",
                        "data": {
                            "overlaps": overlaps,
                        },
                        "timestamp": int(time.time() * 1000),
                    }, ensure_ascii=False) + "\n")
        except Exception:
            pass
        # endregion

        # region agent log
        try:
            import json, time
            max_stops = getattr(self, "current_max_stops", None)
            if max_stops:
                # 统计每辆车对应的经销商数量（冷链车）
                vehicle_dealers = {}
                vehicle_orders = {}
                vehicle_cities = {}
                for r in detailed_records:
                    if str(r.get("箱型/车型", "")).strip() != "冷链车":
                        continue
                    vehicle_code = str(r.get("拼车车辆编号", "")).strip()
                    if not vehicle_code or vehicle_code == "/":
                        continue
                    dealer_id = str(r.get("收货公司代码", "")).strip()
                    order_no = str(r.get("订单号", "")).strip()
                    city = str(r.get("目的城市", "")).strip()
                    if not dealer_id:
                        continue
                    vehicle_dealers.setdefault(vehicle_code, set()).add(dealer_id)
                    if order_no:
                        vehicle_orders.setdefault(vehicle_code, set()).add(order_no)
                    if city:
                        vehicle_cities.setdefault(vehicle_code, set()).add(city)
                over_limit = {
                    v: {
                        "dealer_count": len(ds),
                        "dealers": sorted(list(ds))[:20],
                        "orders": sorted(list(vehicle_orders.get(v, set())))[:20],
                        "cities": sorted(list(vehicle_cities.get(v, set()))),
                    }
                    for v, ds in vehicle_dealers.items()
                    if len(ds) > max_stops
                }
                if over_limit:
                    with open(r"p:\项目\transport_optimization_model\.cursor\debug.log", "a", encoding="utf-8") as f:
                        f.write(json.dumps({
                            "sessionId": "debug-session",
                            "runId": "post-fix",
                            "hypothesisId": "H13",
                            "location": "planner.py:_save_detailed_plan",
                            "message": "truck vehicle dealer count exceeds max_stops",
                            "data": {
                                "max_stops": max_stops,
                                "over_limit": over_limit,
                            },
                            "timestamp": int(time.time() * 1000),
                        }, ensure_ascii=False) + "\n")
        except Exception:
            pass
        # endregion

        # region agent log
        try:
            import json, time
            target_orders = {"100016920", "100016922", "100016924", "100017002", "100017017", "100017018", "100017019"}
            matched = []
            for r in detailed_records:
                order_no = str(r.get("订单号", "")).strip()
                if order_no in target_orders:
                    matched.append({
                        "order_no": order_no,
                        "city": str(r.get("目的城市", "")).strip(),
                        "dealer_id": str(r.get("收货公司代码", "")).strip(),
                        "vehicle_code": str(r.get("拼车车辆编号", "")).strip(),
                        "mode": str(r.get("箱型/车型", "")).strip(),
                    })
            if matched:
                with open(r"p:\项目\transport_optimization_model\.cursor\debug.log", "a", encoding="utf-8") as f:
                    f.write(json.dumps({
                        "sessionId": "debug-session",
                        "runId": "post-fix",
                        "hypothesisId": "H14",
                        "location": "planner.py:_save_detailed_plan",
                        "message": "target orders vehicle mapping",
                        "data": {
                            "orders": matched,
                        },
                        "timestamp": int(time.time() * 1000),
                    }, ensure_ascii=False) + "\n")
        except Exception:
            pass
        # endregion

        # region agent log
        try:
            import json, time
            target_orders = {"100016920", "100016922", "100016924", "100017002", "100017017", "100017018", "100017019"}
            matched = []
            for r in detailed_records:
                order_no = str(r.get("订单号", "")).strip()
                if order_no in target_orders:
                    matched.append({
                        "order_no": order_no,
                        "city": str(r.get("目的城市", "")).strip(),
                        "dealer_id": str(r.get("收货公司代码", "")).strip(),
                        "identifier": str(r.get("编号", "")).strip(),
                        "vehicle_code": str(r.get("拼车车辆编号", "")).strip(),
                        "vehicle_count": str(r.get("所用数目", "")).strip(),
                        "mode": str(r.get("箱型/车型", "")).strip(),
                    })
            if matched:
                with open(r"p:\项目\transport_optimization_model\.cursor\debug.log", "a", encoding="utf-8") as f:
                    f.write(json.dumps({
                        "sessionId": "debug-session",
                        "runId": "post-fix",
                        "hypothesisId": "H15",
                        "location": "planner.py:_save_detailed_plan",
                        "message": "target orders identifiers",
                        "data": {
                            "orders": matched,
                        },
                        "timestamp": int(time.time() * 1000),
                    }, ensure_ascii=False) + "\n")
        except Exception:
            pass
        # endregion
        
        # 写入文件
        write_file_flexible(output_path, headers, detailed_records, "运输方案")
    
    def _generate_vehicle_numbers(self, plan: List[Dict[str, Any]]) -> Dict[str, str]:
        """生成车辆编号映射：拼车路线使用相同编号，直达路线使用不同编号"""
        vehicle_mapping = {}
        truck_counter = 1
        box_counter = 1
        
        # 按模式和拼车状态分组处理
        truck_plans = [p for p in plan if p.get("mode") == "truck"]
        box_plans = [p for p in plan if p.get("mode") == "box"]
        
        # 处理冷链车路线
        truck_city_counts: Dict[str, int] = {}
        for truck_plan in truck_plans:
            city = truck_plan.get("city", "")
            count = int(truck_plan.get("vehicles_count", 1) or 1)
            truck_city_counts[city] = truck_city_counts.get(city, 0) + max(1, count)
        for city, total_count in truck_city_counts.items():
            vehicle_mapping[city] = f"C{truck_counter:04d}"
            truck_counter += max(1, total_count)
            # region agent log
            try:
                if city in {"天津", "杭州", "济南"} or not city:
                    import json, time
                    with open(r"p:\项目\transport_optimization_model\.cursor\debug.log", "a", encoding="utf-8") as f:
                        f.write(json.dumps({
                            "sessionId": "debug-session",
                            "runId": "post-fix",
                            "hypothesisId": "H4",
                            "location": "planner.py:_generate_vehicle_numbers",
                            "message": "truck vehicle mapping with count",
                            "data": {
                                "city": city,
                                "vehicle_code": vehicle_mapping.get(city),
                                "total_vehicles": total_count,
                            },
                            "timestamp": int(time.time() * 1000),
                        }, ensure_ascii=False) + "\n")
            except Exception:
                pass
            # endregion
        
        # 处理温控箱路线
        box_city_counts: Dict[str, int] = {}
        for box_plan in box_plans:
            city = box_plan.get("city", "")
            count = int(box_plan.get("vehicles_count", 1) or 1)
            box_city_counts[city] = box_city_counts.get(city, 0) + max(1, count)
        for city, total_count in box_city_counts.items():
            vehicle_mapping[city] = f"B{box_counter:04d}"
            box_counter += max(1, total_count)
        
        return vehicle_mapping
    
    def _group_orders_by_order_number(self, order_details: List[Dict[str, Any]], plan: List[Dict[str, Any]], vehicle_mapping: Dict[str, str]) -> Dict[str, Dict[str, Any]]:
        """按订单号分组订单详情，一个订单可能对应多辆车"""
        groups = {}
        
        for order in order_details:
            city = order.get("city", "")
            dealer_id = order.get("dealer_id", "")
            sales_order_no = str(order.get("sales_order_no", "")).strip()
            
            # 生成订单号作为分组键
            if sales_order_no:
                # 使用销售订单号作为稳定分组键，并按城市隔离
                order_no = f"{sales_order_no}__{city}" if city else sales_order_no
            else:
                order_no = f"{dealer_id[-6:]}{len(groups)+1:04d}" if dealer_id else f"ORD{len(groups)+1:06d}"
            
            if order_no not in groups:
                groups[order_no] = {
                    "orders": [],
                    "city": city,
                    "dealer_id": dealer_id
                }
            groups[order_no]["orders"].append(order)

            # region agent log
            try:
                if city in {"天津", "杭州", "济南"} or not city:
                    import json, time
                    with open(r"p:\项目\transport_optimization_model\.cursor\debug.log", "a", encoding="utf-8") as f:
                        f.write(json.dumps({
                            "sessionId": "debug-session",
                            "runId": "pre-fix",
                            "hypothesisId": "H5",
                            "location": "planner.py:_group_orders_by_order_number",
                            "message": "order grouping",
                            "data": {
                                "city": city,
                                "dealer_id": dealer_id,
                                "order_no": order_no,
                            },
                            "timestamp": int(time.time() * 1000),
                        }, ensure_ascii=False) + "\n")
            except Exception:
                pass
            # endregion
        
        return groups
    
    def _build_output_record_by_order(
        self,
        seq_no: int,
        order_no: str,
        group_data: Dict[str, Any],
        plan: List[Dict[str, Any]],
        vehicle_mapping: Dict[str, str],
        city_cost_map: Dict[str, float],
        city_qty_map: Dict[str, float],
        city_pallets_map: Dict[str, float],
    ) -> Dict[str, str]:
        """按订单号构建输出记录，聚合该订单的所有车辆信息"""
        from datetime import datetime, timedelta
        
        group_orders = group_data["orders"]
        city = group_data["city"]
        dealer_id = group_data["dealer_id"]
        order_total_qty = sum(float(o.get("quantity", 0.0) or 0.0) for o in group_orders)
        city_total_qty = city_qty_map.get(city, 0.0)
        city_total_cost = city_cost_map.get(city, None)
        city_total_pallets = city_pallets_map.get(city, None)
        
        # 使用第一个订单的基本信息
        first_order = group_orders[0]
        
        # 计算预约取件日期（当前日期 + 1天）
        pickup_date = (datetime.now() + timedelta(days=1)).strftime("%Y.%m.%d")
        def _pick_delivery_note_no(orders: List[Dict[str, Any]]) -> str:
            seen = []
            for o in orders:
                val = str(o.get("delivery_note_no", "")).strip()
                if val and val not in seen:
                    seen.append(val)
            if not seen:
                return ""
            if len(seen) == 1:
                return seen[0]
            return "/".join(seen)
        
        delivery_note_no = _pick_delivery_note_no(group_orders)
        delivery_no = delivery_note_no or f"DEL{seq_no:06d}"
        
        # 使用原始销售订单号，如果没有则使用传入的订单号
        original_sales_order_no = first_order.get("sales_order_no", "")
        if original_sales_order_no:
            final_order_no = original_sales_order_no
        else:
            final_order_no = order_no
        
        # 找到该城市对应的所有plan
        city_plans = [p for p in plan if p.get("city") == city]
        if not city_plans:
            city_plans = [{"mode": "truck", "vehicles_count": 1, "carpool_optimized": False}]
        
        # 使用第一个plan的基本信息
        main_plan = city_plans[0]
        mode = main_plan.get("mode", "truck")
        is_carpool = main_plan.get("carpool_optimized", False)
        
        # —— 按订单分摊车辆/箱数（避免城市总和） ——
        # 汇总该订单的物料需求
        order_qty_map: Dict[str, float] = {}
        for o in group_orders:
            mcode = o.get("product", "")
            qty = float(o.get("quantity", 0.0) or 0.0)
            if mcode:
                order_qty_map[mcode] = order_qty_map.get(mcode, 0.0) + qty
        
        def _parse_allocation_dict(allocation: Any) -> Dict[str, float]:
            """将 plan 的 allocation 转成 dict，过滤掉 box_size/supplier 等非数量键"""
            import ast
            if isinstance(allocation, dict):
                data = allocation
            elif isinstance(allocation, str):
                try:
                    data = ast.literal_eval(allocation)
                except Exception:
                    data = {}
            else:
                data = {}
            if not isinstance(data, dict):
                return {}
            # 过滤掉非数量键（box_size, supplier 等元信息字段）
            non_qty_keys = {"box_size", "supplier", "box_identifier", "box_supplier"}
            result = {}
            for k, v in data.items():
                if not k or k in non_qty_keys:
                    continue
                try:
                    result[k] = float(v)
                except (ValueError, TypeError):
                    # 跳过无法转换为数值的值
                    pass
            return result
        
        order_vehicle_count = 0
        box_counter: Dict[str, int] = {}
        
        # 遍历该城市的方案，只计入与当前订单物料有交集的部分
        for p in city_plans:
            if p.get("mode") != mode:
                continue
            allocation_raw = p.get("allocation", {})
            alloc_map = _parse_allocation_dict(allocation_raw)
            if not alloc_map:
                continue
            # 计算与本订单的重叠需求
            overlap_qty = {k: min(v, order_qty_map.get(k, 0.0)) for k, v in alloc_map.items() if k in order_qty_map and order_qty_map.get(k, 0.0) > 0}
            if not overlap_qty:
                continue
            alloc_total = sum(alloc_map.values())
            overlap_total = sum(overlap_qty.values())
            if alloc_total <= 0 or overlap_total <= 0:
                continue
            ratio = min(1.0, overlap_total / alloc_total)
            plan_count = int(p.get("vehicles_count", 1) or 1)
            # 按比例分摊箱/车数，至少分到1
            shared_count = max(1, int(math.ceil(plan_count * ratio)))
            order_vehicle_count += shared_count
            
            # 更新箱型计数（仅对温控箱输出编号）
            if mode == "box":
                box_size = ""
                if isinstance(allocation_raw, dict):
                    box_size = allocation_raw.get("box_size", "")
                elif isinstance(allocation_raw, str):
                    try:
                        alloc_obj = ast.literal_eval(allocation_raw)
                        if isinstance(alloc_obj, dict):
                            box_size = alloc_obj.get("box_size", "")
                    except Exception:
                        box_size = ""
                display_size = self._normalize_box_display(box_size, supplier=None)
                if display_size:
                    box_counter[display_size] = box_counter.get(display_size, 0) + shared_count
            
            # 减去已分配的订单需求，避免重复分摊
            for k, used in overlap_qty.items():
                order_qty_map[k] = max(0.0, order_qty_map.get(k, 0.0) - used)
        
        # 如未匹配到分摊，回退为城市总和逻辑，避免空值
        if order_vehicle_count == 0:
            order_vehicle_count = sum(p.get("vehicles_count", 1) for p in city_plans)
            if mode == "box":
                for p in city_plans:
                    if p.get("mode") != "box":
                        continue
                    count = int(p.get("vehicles_count", 1) or 1)
                    allocation_raw = p.get("allocation", {})
                    box_size = ""
                    if isinstance(allocation_raw, dict):
                        box_size = allocation_raw.get("box_size", "")
                    elif isinstance(allocation_raw, str):
                        try:
                            alloc_obj = ast.literal_eval(allocation_raw)
                            if isinstance(alloc_obj, dict):
                                box_size = alloc_obj.get("box_size", "")
                        except Exception:
                            box_size = ""
                    display_size = self._normalize_box_display(box_size, supplier=None)
                    if display_size:
                        box_counter[display_size] = box_counter.get(display_size, 0) + count
        
        # 生成车辆编号列表
        vehicle_codes = []
        carpool_vehicle_codes = []
        
        if order_vehicle_count > 1:
            base_vehicle_code = vehicle_mapping.get(city, "C0001")
            prefix = base_vehicle_code[0]  # C 或 B
            number = int(base_vehicle_code[1:])
            
            first_code = f"{prefix}{number:04d}"
            last_code = f"{prefix}{number + order_vehicle_count - 1:04d}"
            vehicle_codes = [first_code, last_code]  # 只保留首尾用于范围显示
            
            if is_carpool:
                carpool_vehicle_codes = [first_code, last_code]
        else:
            vehicle_code = vehicle_mapping.get(city, "C0001")
            vehicle_codes.append(vehicle_code)
            if is_carpool:
                carpool_vehicle_codes.append(vehicle_code)
        
        # 多车时使用范围格式（如 C0001-C0019），单车时直接显示编号
        if order_vehicle_count > 1:
            vehicle_codes_str = f"{vehicle_codes[0]}-{vehicle_codes[1]}"
            carpool_codes_str = f"{carpool_vehicle_codes[0]}-{carpool_vehicle_codes[1]}" if carpool_vehicle_codes else "/"
        else:
            vehicle_codes_str = vehicle_codes[0] if vehicle_codes else ""
            carpool_codes_str = carpool_vehicle_codes[0] if carpool_vehicle_codes else "/"

        # 非拼车冷链车：按经销商分配唯一车辆编号，避免单车重复显示
        if mode == "truck" and not is_carpool:
            # 优先按订单分配车辆编号，避免同车订单过多
            order_map = getattr(self, "_city_order_vehicle_code", {})
            assigned_code = order_map.get(city, {}).get(order_no)
            if not assigned_code:
                city_map = getattr(self, "_city_dealer_vehicle_code", {})
                assigned_code = city_map.get(city, {}).get(dealer_id)
            if assigned_code:
                if order_vehicle_count > 1:
                    prefix = assigned_code[0]
                    try:
                        start_num = int(assigned_code[1:])
                    except Exception:
                        start_num = int(vehicle_codes[0][1:]) if vehicle_codes else 1
                    vehicle_codes_str = f"{prefix}{start_num:04d}-{prefix}{start_num + order_vehicle_count - 1:04d}"
                else:
                    vehicle_codes_str = assigned_code
                carpool_codes_str = "/"

        # region agent log
        try:
            if city in {"天津", "杭州", "济南"} or not city or order_vehicle_count > 3:
                import json, time
                with open(r"p:\项目\transport_optimization_model\.cursor\debug.log", "a", encoding="utf-8") as f:
                    f.write(json.dumps({
                        "sessionId": "debug-session",
                        "runId": "pre-fix",
                        "hypothesisId": "H6",
                        "location": "planner.py:_build_output_record_by_order",
                        "message": "output record vehicle info",
                        "data": {
                            "city": city,
                            "dealer_id": dealer_id,
                            "mode": mode,
                            "is_carpool": is_carpool,
                            "order_vehicle_count": order_vehicle_count,
                            "vehicle_code_base": vehicle_mapping.get(city),
                            "vehicle_codes_str": vehicle_codes_str,
                            "carpool_codes_str": carpool_codes_str,
                        },
                        "timestamp": int(time.time() * 1000),
                    }, ensure_ascii=False) + "\n")
        except Exception:
            pass
        # endregion
        
        # 确定箱型/车型（仅展示模式标签）
        vehicle_type = "冷链车" if mode == "truck" else "温控箱"
        
        # 托数：冷链车按产品托容量换算，缺少映射时按城市托数占比兜底；温控箱留空
        pallet_value = ""
        if mode == "truck":
            pallets_direct = self._calculate_pallets_for_orders(group_orders)
            if pallets_direct is not None:
                pallet_value = str(math.ceil(pallets_direct))
            elif city_total_pallets is not None and city_total_qty > 0:
                pallet_share = city_total_pallets * (order_total_qty / city_total_qty)
                pallet_value = f"{pallet_share:.2f}"
        
        # 合并所有药品名称
        combined_drug_names = self._format_drug_quantities(group_orders)
        drug_order = []
        try:
            import json
            parsed = json.loads(combined_drug_names)
            if isinstance(parsed, dict):
                drug_order = list(parsed.keys())
        except Exception:
            drug_order = []
        
        # 确定装载形式
        loading_form = "整车" if mode == "truck" else "零担"
        
        # 获取产品代码（用于兼容旧规则调用）
        product_code = first_order.get("product", "")
        
        # 收集订单内所有产品名称（用于展示）
        product_names = []
        product_codes = []
        for order in group_orders:
            pc = order.get("product", "")
            name = self._get_drug_name(pc)
            if name and name not in product_names:
                product_names.append(name)
            if pc and pc not in product_codes:
                product_codes.append(pc)
        
        # 选择物流供应商（基于报价优先、特殊规则、经验规则）
        supplier_prices = self._get_supplier_prices_for_city(city, mode)
        supplier = BusinessConfig.select_logistics_supplier(
            city, mode, 
            supplier_prices=supplier_prices, 
            product_code=product_code,
            product_codes=product_codes,
            product_names=product_names
        )
        
        # 编号：冷链车保持原编号，温控箱使用实际体积编号（如 "56L*1+96L*2"）
        identifier_value = vehicle_codes_str
        if mode == "box":
            # 优先从 _order_box_solutions 中获取该订单的最优方案编号
            order_box_solutions = getattr(self, "_order_box_solutions", {})
            if final_order_no in order_box_solutions:
                solution = order_box_solutions[final_order_no]
                identifier_value = self._generate_box_identifier(
                    solution.get("box_details", []),
                    product_order=drug_order,
                ) or solution.get("identifier", "")
                # 同时更新供应商为最优方案的供应商
                if solution.get("supplier"):
                    supplier = solution["supplier"]
                    if mode == "box":
                        has_dabotan = any(code in BusinessConfig.DABOTAN_CODES for code in product_codes)
                        has_xinermei = any(code in BusinessConfig.XINERMEI_CODES for code in product_codes)
                        if has_dabotan:
                            supplier = "华欣"
                        elif has_xinermei:
                            supplier = "生生"
            elif box_counter:
                # 回退：使用已有箱型计数生成编号
                identifier_value = "+".join(
                    f"{size}*{cnt}" for size, cnt in sorted(box_counter.items(), key=lambda x: int(x[0].replace("L", "")) if x[0].replace("L", "").isdigit() else 0, reverse=True)
                )
            else:
                # 兜底：若未统计到箱型计数，尝试从计划中的 box_identifier 获取
                box_identifier = main_plan.get("box_identifier", "")
                if box_identifier:
                    identifier_value = box_identifier
                else:
                    # 最后兜底：尝试使用计划中的 box_size 和车辆数构建体积串
                    box_size = ""
                    allocation_raw = main_plan.get("allocation", {})
                    if isinstance(allocation_raw, dict):
                        box_size = allocation_raw.get("box_size", "")
                    elif isinstance(allocation_raw, str):
                        try:
                            alloc_obj = ast.literal_eval(allocation_raw)
                            if isinstance(alloc_obj, dict):
                                box_size = alloc_obj.get("box_size", "")
                        except Exception:
                            box_size = ""
                    if box_size:
                        # box_size 可能已经是 "56L*1+96L*2" 格式
                        identifier_value = box_size
                    else:
                        display_size = self._normalize_box_display(box_size, supplier=None)
                        if display_size:
                            identifier_value = f"{display_size}*{order_vehicle_count}"
        
        return {
            "序号": str(seq_no),
            "预约取件日期": pickup_date,
            "运单编号": "",
            "温度计编号": "",
            "车牌号": "",
            "订单号": final_order_no,
            "交货单号": delivery_no,
            "所属板块（商业物流/非商业物流": "商业物流",
            "发件方（公司全称）": "信达生物制药（苏州）有限公司",
            "起始城市": "苏州",
            "收货公司代码": dealer_id,
            "目的城市": city,
            "收件公司": self._get_dealer_company_name(dealer_id, city),
            "收货地址": self._get_dealer_address(dealer_id, city),
            "收货人": self._get_contact_person(dealer_id),
            "收件人电话": self._get_contact_phone(dealer_id),
            "收货人backup": "/",
            "收件人手机": "/",
            "装载形式（整车/零担）": loading_form,
            "温度要求": "2-8°",
            "药品名": combined_drug_names,
            "箱型/车型": vehicle_type,
            "备注": "",
            "物流供应商": supplier,
            "所用数目": str(order_vehicle_count),
            "编号": identifier_value,
            "拼车车辆编号": carpool_codes_str,
            "托数（冷链车）": pallet_value,
        }
    
    def _calculate_pallets_for_orders(self, orders: List[Dict[str, Any]]) -> Optional[float]:
        """根据产品托容量估算托数；若无有效映射返回None"""
        boxes_per_pallet = getattr(self, "current_boxes_per_pallet", {}) or {}
        if not boxes_per_pallet:
            return None
        
        total_pallets = 0.0
        used_mapping = False
        for order in orders:
            qty = float(order.get("quantity", 0.0) or 0.0)
            if qty <= 0:
                continue
            product_code = order.get("product", "")
            candidates = [product_code] if product_code else []
            mapped_name = BusinessConfig.get_product_name(product_code)
            if mapped_name and mapped_name not in candidates:
                candidates.append(mapped_name)
            
            pallet_cap = None
            for key in candidates:
                cap = boxes_per_pallet.get(key)
                if cap and cap > 0:
                    pallet_cap = cap
                    break
            if pallet_cap:
                used_mapping = True
                total_pallets += math.ceil(qty / float(pallet_cap))
        
        return total_pallets if used_mapping else None
    
    def _build_output_record_grouped(self, seq_no: int, group_orders: List[Dict[str, Any]], plan: Dict[str, Any], vehicle_code: str) -> Dict[str, str]:
        """构建分组后的输出记录，合并同一车辆的药品名"""
        from datetime import datetime, timedelta
        import ast
        
        # 使用第一个订单的基本信息
        first_order = group_orders[0]
        dealer_id = first_order.get("dealer_id", "")
        
        # 计算预约取件日期（当前日期 + 1天）
        pickup_date = (datetime.now() + timedelta(days=1)).strftime("%Y.%m.%d")
        
        # 使用原始销售订单号，如果没有则生成订单号
        sales_order_no = first_order.get("sales_order_no", "")
        if sales_order_no:
            order_no = sales_order_no
        else:
            # 回退到生成订单号（基于经销商ID和序号）
            dealer_id = first_order.get("dealer_id", "")
            order_no = f"{dealer_id[-6:]}{seq_no:04d}" if dealer_id else f"ORD{seq_no:06d}"
        def _pick_delivery_note_no(orders: List[Dict[str, Any]]) -> str:
            seen = []
            for o in orders:
                val = str(o.get("delivery_note_no", "")).strip()
                if val and val not in seen:
                    seen.append(val)
            if not seen:
                return ""
            if len(seen) == 1:
                return seen[0]
            return "/".join(seen)
        
        delivery_note_no = _pick_delivery_note_no(group_orders)
        delivery_no = delivery_note_no or f"DEL{seq_no:06d}"
        
        # 确定箱型/车型
        mode = plan.get("mode", "truck")
        city = first_order.get("city", "")
        
        vehicle_type = "冷链车" if mode == "truck" else "温控箱"
        
        # 合并所有药品名称，使用&连接
        drug_names = []
        for order in group_orders:
            product_code = order.get("product", "")
            drug_name = self._get_drug_name(product_code)
            if drug_name and drug_name not in drug_names:
                drug_names.append(drug_name)
        
        combined_drug_names = "&".join(drug_names)
        
        # 确定装载形式
        loading_form = "整车" if mode == "truck" else "零担"
        
        # 获取产品代码（用于兼容旧规则调用）
        product_code = first_order.get("product", "")
        
        # 选择物流供应商（基于报价优先、物料号规则、经验规则）
        # drug_names 已在上面收集，可直接用于展示
        product_codes = []
        for order in group_orders:
            pc = order.get("product", "")
            if pc and pc not in product_codes:
                product_codes.append(pc)
        supplier_prices = self._get_supplier_prices_for_city(city, mode)
        supplier = BusinessConfig.select_logistics_supplier(
            city, mode,
            supplier_prices=supplier_prices,
            product_code=product_code,
            product_codes=product_codes,
            product_names=drug_names
        )

        # 车辆相关信息
        is_carpool = plan.get("carpool_optimized", False)
        
        # 计算所用车辆数目
        vehicles_count = plan.get("vehicles_count", 1)
        
        # 编号：冷链车使用范围编号（如 C0001-C0019）；温控箱使用实际体积编号（如 "56L*1+96L*2"）
        if mode == "truck" and vehicles_count > 1:
            # 多车时生成范围编号
            prefix = vehicle_code[0] if vehicle_code else "C"
            try:
                number = int(vehicle_code[1:]) if vehicle_code else 1
            except ValueError:
                number = 1
            first_code = f"{prefix}{number:04d}"
            last_code = f"{prefix}{number + vehicles_count - 1:04d}"
            identifier_value = f"{first_code}-{last_code}"
        else:
            identifier_value = vehicle_code
            
        if mode == "box":
            # 优先使用订单级最优方案，并按“药品名”顺序生成编号
            order_box_solutions = getattr(self, "_order_box_solutions", {})
            if order_no in order_box_solutions:
                solution = order_box_solutions[order_no]
                identifier_value = self._generate_box_identifier(
                    solution.get("box_details", []),
                    product_order=drug_names,
                ) or solution.get("identifier", "")
                if solution.get("supplier"):
                    supplier = solution["supplier"]
                    if mode == "box":
                        has_dabotan = any(code in BusinessConfig.DABOTAN_CODES for code in product_codes)
                        has_xinermei = any(code in BusinessConfig.XINERMEI_CODES for code in product_codes)
                        if has_dabotan:
                            supplier = "华欣"
                        elif has_xinermei:
                            supplier = "生生"
            else:
                # 回退到计划中的 box_identifier 或 allocation
                box_identifier = plan.get("box_identifier", "")
                if box_identifier:
                    identifier_value = box_identifier
                    # 同时更新供应商
                    box_supplier = plan.get("box_supplier", "")
                    if box_supplier:
                        supplier = box_supplier
                else:
                    allocation = plan.get("allocation", {})
                    box_size = ""
                    if isinstance(allocation, dict):
                        box_size = allocation.get("box_size", "")
                    elif isinstance(allocation, str):
                        try:
                            alloc_obj = ast.literal_eval(allocation)
                            if isinstance(alloc_obj, dict):
                                box_size = alloc_obj.get("box_size", "")
                        except Exception:
                            box_size = ""
                    # box_size 可能已经是 "56L*1+96L*2" 格式
                    if box_size and ("*" in box_size or "L" in box_size):
                        identifier_value = box_size
                    else:
                        display_size = self._normalize_box_display(box_size, supplier)
                        if display_size:
                            identifier_value = f"{display_size}*{vehicles_count}"
        
        # 拼车车辆编号：如果是拼车，显示车辆编号；如果不是拼车，显示"/"
        carpool_vehicle_code = vehicle_code if is_carpool else "/"

        return {
            "序号": str(seq_no),
            "预约取件日期": pickup_date,
            "运单编号": "",
            "温度计编号": "",
            "车牌号": "",
            "订单号": order_no,
            "交货单号": delivery_no,
            "所属板块（商业物流/非商业物流": "商业物流",
            "发件方（公司全称）": "信达生物制药（苏州）有限公司",
            "起始城市": "苏州",
            "收货公司代码": dealer_id,
            "目的城市": first_order.get("city", ""),
            "收件公司": self._get_dealer_company_name(dealer_id, first_order.get("city", "")),
            "收货地址": self._get_dealer_address(dealer_id, first_order.get("city", "")),
            "收货人": self._get_contact_person(dealer_id),
            "收件人电话": self._get_contact_phone(dealer_id),
            "收货人backup": "/",
            "收件人手机": "/",
            "装载形式（整车/零担）": loading_form,
            "温度要求": "2-8°",
            "药品名": combined_drug_names,
            "箱型/车型": vehicle_type,
            "备注": "",
            "物流供应商": supplier,
            "所用数目": str(vehicles_count),
            "编号": identifier_value,
            "拼车车辆编号": carpool_vehicle_code,
        }
    
    def _build_output_record(self, seq_no: int, order: Dict[str, Any], plan: Dict[str, Any], vehicle_mapping: Dict[str, str]) -> Dict[str, str]:
        """构建单条输出记录"""
        from datetime import datetime, timedelta
        import ast
        
        # 计算预约取件日期（当前日期 + 1天）
        pickup_date = (datetime.now() + timedelta(days=1)).strftime("%Y.%m.%d")
        
        # 使用原始销售订单号，如果没有则生成订单号
        sales_order_no = order.get("sales_order_no", "")
        if sales_order_no:
            order_no = sales_order_no
        else:
            # 回退到生成订单号（基于经销商ID和序号）
            dealer_id = order.get("dealer_id", "")
            order_no = f"{dealer_id[-6:]}{seq_no:04d}" if dealer_id else f"ORD{seq_no:06d}"
        delivery_note_no = str(order.get("delivery_note_no", "")).strip()
        delivery_no = delivery_note_no or f"DEL{seq_no:06d}"
        
        # 确定箱型/车型（使用分配的车辆编号）
        mode = plan.get("mode", "truck")
        city = order.get("city", "")
        vehicle_code = vehicle_mapping.get(city, "C0001")
        
        vehicle_type = "冷链车" if mode == "truck" else "温控箱"
        
        # 药品名称（从物料号转换）
        product_code = order.get("product", "")
        drug_name = self._format_drug_quantities([order])
        
        # 获取产品名称（用于展示）
        product_name = self._get_drug_name(product_code)
        product_names = [product_name] if product_name else []
        product_codes = [product_code] if product_code else []
        
        # 选择物流供应商（基于报价优先、特殊规则、经验规则）
        supplier_prices = self._get_supplier_prices_for_city(city, mode)
        supplier = BusinessConfig.select_logistics_supplier(
            city, mode,
            supplier_prices=supplier_prices,
            product_code=product_code,
            product_codes=[product_code] if product_code else [],
            product_names=product_names
        )

        # 确定装载形式
        loading_form = "整车" if mode == "truck" else "零担"
        
        # 车辆相关信息
        is_carpool = plan.get("carpool_optimized", False)
        
        # 计算所用车辆数目
        vehicles_count = plan.get("vehicles_count", 1)
        
        # 编号：冷链车使用范围编号（如 C0001-C0019）；温控箱使用实际体积编号（如 "56L*1+96L*2"）
        if mode == "truck" and vehicles_count > 1:
            # 多车时生成范围编号
            prefix = vehicle_code[0] if vehicle_code else "C"
            try:
                number = int(vehicle_code[1:]) if vehicle_code else 1
            except ValueError:
                number = 1
            first_code = f"{prefix}{number:04d}"
            last_code = f"{prefix}{number + vehicles_count - 1:04d}"
            identifier_value = f"{first_code}-{last_code}"
        else:
            identifier_value = vehicle_code
            
        if mode == "box":
            # 优先从计划中获取 box_identifier
            box_identifier = plan.get("box_identifier", "")
            if box_identifier:
                identifier_value = box_identifier
                # 同时更新供应商
                box_supplier = plan.get("box_supplier", "")
                if box_supplier:
                    supplier = box_supplier
                    if mode == "box":
                        has_dabotan = any(code in BusinessConfig.DABOTAN_CODES for code in product_codes)
                        has_xinermei = any(code in BusinessConfig.XINERMEI_CODES for code in product_codes)
                        if has_dabotan:
                            supplier = "华欣"
                        elif has_xinermei:
                            supplier = "生生"
            else:
                allocation = plan.get("allocation", {})
                box_size = ""
                if isinstance(allocation, dict):
                    box_size = allocation.get("box_size", "")
                elif isinstance(allocation, str):
                    try:
                        alloc_obj = ast.literal_eval(allocation)
                        if isinstance(alloc_obj, dict):
                            box_size = alloc_obj.get("box_size", "")
                    except Exception:
                        box_size = ""
                # box_size 可能已经是 "56L*1+96L*2" 格式
                if box_size and ("*" in box_size or "L" in box_size):
                    identifier_value = box_size
                else:
                    display_size = self._normalize_box_display(box_size, supplier)
                    if display_size:
                        identifier_value = f"{display_size}*{vehicles_count}"
        
        # 拼车车辆编号：如果是拼车，显示车辆编号；如果不是拼车，显示"/"
        carpool_vehicle_code = vehicle_code if is_carpool else "/"

        return {
            "序号": str(seq_no),
            "预约取件日期": pickup_date,
            "运单编号": "",
            "温度计编号": "",
            "车牌号": "",
            "订单号": order_no,
            "交货单号": delivery_no,
            "所属板块（商业物流/非商业物流": "商业物流",
            "发件方（公司全称）": "信达生物制药（苏州）有限公司",
            "起始城市": "苏州",
            "收货公司代码": dealer_id,
            "目的城市": order.get("city", ""),
            "收件公司": self._get_dealer_company_name(dealer_id, order.get("city", "")),
            "收货地址": self._get_dealer_address(dealer_id, order.get("city", "")),
            "收货人": self._get_contact_person(dealer_id),
            "收件人电话": self._get_contact_phone(dealer_id),
            "收货人backup": "/",
            "收件人手机": "/",
            "装载形式（整车/零担）": loading_form,
            "温度要求": "2-8°",
            "药品名": drug_name,
            "箱型/车型": vehicle_type,
            "备注": "",
            "物流供应商": supplier,
            "所用数目": str(vehicles_count),
            "编号": identifier_value,
            "拼车车辆编号": carpool_vehicle_code,
        }
    
    def _determine_box_type(self, product_code: str) -> str:
        """根据产品代码确定温控箱型号"""
        # 这里可以根据实际业务逻辑调整
        box_mapping = {
            "CN10-004": "56L*1",
            "CN10-007": "96L*2", 
            "CN10-008": "96L*3",
            "CN10-375005": "56L*2",
            "CN10-IBI306002": "96L*1",
            "CN10-IBI311001": "96L*1",
        }
        return box_mapping.get(product_code, "96L*1")

    def _format_drug_quantities(self, orders: List[Dict[str, Any]]) -> str:
        """
        将订单中的产品与数量汇总为字典字符串，便于人工核对装载体积
        形如 {"信尔美（2支装）": 1000, "信必敏": 500}
        """
        from collections import OrderedDict
        summary: Dict[str, float] = OrderedDict()
        for order in orders:
            qty = float(order.get("quantity", 0.0) or 0.0)
            product_code = order.get("product", "")
            name = self._get_drug_name(product_code) or product_code or "未知产品"
            summary[name] = summary.get(name, 0.0) + qty
        try:
            import json
            return json.dumps(summary, ensure_ascii=False)
        except Exception:
            parts = [f"{k}:{v}" for k, v in summary.items()]
            return "{" + ", ".join(parts) + "}"

    def _normalize_box_display(self, box_size: str, supplier: Optional[str] = None) -> str:
        """
        将箱型标识（可能是旧A-E或包含体积的字符串）转换为显示用的体积串
        优先解析数字体积；否则用字母映射到默认体积区间上限；若提供供应商则优先使用供应商对应体积
        """
        if not box_size:
            return ""
        text = str(box_size).strip()
        # 去掉尾部的 *1 以避免重复带默认件数
        if text.endswith("*1"):
            text = text[:-2]
        # 若有供应商映射，优先使用
        if supplier and self.box_size_volume_by_supplier:
            volumes = self.box_size_volume_by_supplier.get(supplier)
            if volumes and text in volumes:
                vol = volumes[text]
                vol_str = str(int(vol)) if float(vol).is_integer() else f"{vol}"
                return f"{vol_str}L"
        # 若已包含体积数字，直接取第一组数字作为体积
        m = re.search(r"(\d+)", text)
        if m:
            return f"{m.group(1)}L"
        # 字母映射
        letter_map = {
            "A": "30L",
            "B": "60L",
            "C": "100L",
            "D": "130L",
            "E": "170L",
        }
        upper = text.upper()
        return letter_map.get(upper, text)
    
    def _get_drug_name(self, product_code: str) -> str:
        """将物料号转换为药品名称，支持多个产品代码用斜杠分隔"""
        from ..config.business_config import BusinessConfig
        
        if not product_code:
            return ""
        
        # 处理多个产品代码（用斜杠分隔）
        if "/" in product_code:
            products = [p.strip() for p in product_code.split("/") if p.strip()]
            drug_names = []
            for prod in products:
                name = BusinessConfig.get_product_name(prod)
                if name and name != prod:  # 如果找到了映射的名称
                    drug_names.append(name)
            
            if drug_names:
                return "               ".join(drug_names)  # 用多个空格分隔，模仿输出示例格式
            else:
                return product_code  # 如果都没找到映射，返回原代码
        else:
            # 单个产品代码
            return BusinessConfig.get_product_name(product_code)
    
    def _get_dealer_info(self, dealer_id: str) -> Dict[str, str]:
        """从经销商清单中获取经销商详细信息"""
        if not hasattr(self, 'current_dealers_csv') or not self.current_dealers_csv:
            return {"company_name": f"经销商_{dealer_id}", "address": "", "contact": "收货组", "phone": "0"}
        
        try:
            from ..utils.file_utils import read_file_flexible
            header, rows = read_file_flexible(self.current_dealers_csv)
            
            # 查找对应的经销商记录
            for row in rows:
                if len(row) > 0 and row[0].strip() == dealer_id:
                    company_name = row[2].strip() if len(row) > 2 else f"经销商_{dealer_id}"
                    address = row[3].strip() if len(row) > 3 else ""
                    contact = row[4].strip() if len(row) > 4 else "收货组"
                    phone = row[5].strip() if len(row) > 5 else "0"
                    
                    return {
                        "company_name": company_name,
                        "address": address,
                        "contact": contact,
                        "phone": phone
                    }
        except Exception:
            pass
        
        # 若经销商清单未命中，尝试从当前订单详情中提取名称（输入文件列“经销商名称/客户名称”）
        order_derived_name = ""
        try:
            for od in getattr(self, "current_order_details", []):
                if od.get("dealer_id") == dealer_id:
                    cand = (od.get("dealer_name") or "").strip()
                    if cand:
                        order_derived_name = cand
                        break
        except Exception:
            order_derived_name = ""
        
        if order_derived_name:
            return {
                "company_name": order_derived_name,
                "address": "",
                "contact": "收货组",
                "phone": "0"
            }
        
        # 默认值
        return {"company_name": f"经销商_{dealer_id}", "address": "", "contact": "收货组", "phone": "0"}
    
    def _get_dealer_company_name(self, dealer_id: str, city: str) -> str:
        """获取经销商公司名称"""
        return self._get_dealer_info(dealer_id)["company_name"]
    
    def _get_dealer_address(self, dealer_id: str, city: str) -> str:
        """获取经销商收货地址"""
        return self._get_dealer_info(dealer_id)["address"]
    
    def _get_contact_person(self, dealer_id: str) -> str:
        """获取联系人"""
        return self._get_dealer_info(dealer_id)["contact"]
    
    def _get_contact_phone(self, dealer_id: str) -> str:
        """获取联系电话"""
        return self._get_dealer_info(dealer_id)["phone"]


