"""优化算法模块"""

import logging
import math
import re
from typing import Any, Dict, List, Optional, Tuple

from ..config.business_config import BusinessConfig
from ..config.transport_config import TransportConfig
from .graph import Graph


class OptimizationEngine:
    """运输优化引擎"""
    
    def __init__(self, graph: Graph):
        self.graph = graph
    
    def compute_city_pallets_by_volume(
        self,
        demands: Dict[str, Dict[str, float]],
        pallet_volumes: Dict[str, float],
        box_dimensions: Dict[str, Tuple[float, float, float, int]],
    ) -> Tuple[Dict[str, Dict[str, int]], Dict[str, int]]:
        """基于体积计算每个城市的托盘数量"""
        pallets_by_city_by_product: Dict[str, Dict[str, int]] = {}
        total_pallets_by_city: Dict[str, int] = {}
        
        for city, prod_map in demands.items():
            prod_pal: Dict[str, int] = {}
            total = 0
            
            for material_code, qty in prod_map.items():
                # 将物料号转换为产品名称
                product_name = BusinessConfig.get_product_name(material_code)
                
                # 获取该产品的托盘体积容量和外箱信息
                pallet_volume = pallet_volumes.get(product_name)
                box_dim = box_dimensions.get(product_name)
                
                if pallet_volume and box_dim:
                    length, width, height, boxes_per_case = box_dim
                    case_volume = length * width * height
                    
                    # 计算需要的总体积（盒数 -> 箱数 -> 体积）
                    cases_needed = math.ceil(qty / boxes_per_case)
                    total_volume_needed = cases_needed * case_volume
                    
                    # 计算需要的托盘数
                    pallets = int(math.ceil(total_volume_needed / pallet_volume))
                else:
                    # 备用计算方式：使用默认值
                    default_units_per_pallet = TransportConfig.TruckConfig.DEFAULT_UNITS_PER_PALLET
                    pallets = int(math.ceil((qty or 0.0) / max(1, default_units_per_pallet)))
                
                if pallets > 0:
                    prod_pal[material_code] = pallets
                    total += pallets
                    
            pallets_by_city_by_product[city] = prod_pal
            total_pallets_by_city[city] = total
            
        return pallets_by_city_by_product, total_pallets_by_city
    
    def compute_city_pallets(
        self,
        demands: Dict[str, Dict[str, float]],
        units_per_pallet: Dict[str, int],
    ) -> Tuple[Dict[str, Dict[str, int]], Dict[str, int]]:
        """计算每个城市按"盒/托"向上取整后的托数"""
        pallets_by_city_by_product: Dict[str, Dict[str, int]] = {}
        total_pallets_by_city: Dict[str, int] = {}
        default_units_per_pallet = TransportConfig.TruckConfig.DEFAULT_UNITS_PER_PALLET
        
        for city, prod_map in demands.items():
            prod_pal: Dict[str, int] = {}
            total = 0
            for prod, qty in prod_map.items():
                upp = units_per_pallet.get(prod, default_units_per_pallet)
                pallets = int(math.ceil((qty or 0.0) / max(1, upp)))
                if pallets > 0:
                    prod_pal[prod] = pallets
                    total += pallets
            pallets_by_city_by_product[city] = prod_pal
            total_pallets_by_city[city] = total
        return pallets_by_city_by_product, total_pallets_by_city
    
    def compute_city_pallets_from_table(
        self,
        demands: Dict[str, Dict[str, float]],
        boxes_per_pallet_by_product: Dict[str, int],
    ) -> Tuple[Dict[str, Dict[str, int]], Dict[str, int]]:
        """使用产品维度的盒/托数据计算托盘数（直接基于box/pallet列）"""
        pallets_by_city_by_product: Dict[str, Dict[str, int]] = {}
        total_pallets_by_city: Dict[str, int] = {}
        default_units_per_pallet = TransportConfig.TruckConfig.DEFAULT_UNITS_PER_PALLET

        for city, prod_map in demands.items():
            prod_pal: Dict[str, int] = {}
            total = 0
            for material_code, qty in prod_map.items():
                product_name = BusinessConfig.get_product_name(material_code)
                upp = boxes_per_pallet_by_product.get(product_name, default_units_per_pallet)
                pallets = int(math.ceil((qty or 0.0) / max(1, upp)))
                if pallets > 0:
                    prod_pal[material_code] = pallets
                    total += pallets
            pallets_by_city_by_product[city] = prod_pal
            total_pallets_by_city[city] = total

        return pallets_by_city_by_product, total_pallets_by_city
    
    def plan_direct_routes(
        self,
        demands: Dict[str, Dict[str, float]],
        units_per_pallet: Dict[str, int],
        dealer_count_by_city: Dict[str, int],
        pallet_volumes: Dict[str, float] = None,
        box_dimensions: Dict[str, Tuple[float, float, float, int]] = None,
        original_dealer_count_by_city: Dict[str, int] = None,
        boxes_per_pallet_by_product: Dict[str, int] = None,
        supplier_truck_prices: Optional[Dict[str, Dict[str, float]]] = None,
        max_stops: Optional[int] = None,
        order_count_by_city: Optional[Dict[str, int]] = None,
    ) -> List[Dict[str, Any]]:
        """单城市直达运输规划，固定72h运输时效，同城市多个经销商时每个+0.5天"""
        # 优先使用产品表中的盒/托数据
        if boxes_per_pallet_by_product:
            pallets_by_city_by_product, total_pallets_by_city = self.compute_city_pallets_from_table(
                demands, boxes_per_pallet_by_product
            )
        elif pallet_volumes and box_dimensions:
            pallets_by_city_by_product, total_pallets_by_city = self.compute_city_pallets_by_volume(
                demands, pallet_volumes, box_dimensions)
        else:
            pallets_by_city_by_product, total_pallets_by_city = self.compute_city_pallets(demands, units_per_pallet)
        
        assignments: List[Dict[str, Any]] = []
        
        def cost_for_direct_city(city: str, dealer_count: int) -> Tuple[float, float, float]:
            """返回单城市直达的 (distance_km, eta_days, total_cost)，优先使用供应商整车报价"""
            edge = self.graph.edge(city)
            if edge is None:
                return 0.0, 3.0, 0.0  # 默认值
            
            distance_km = edge["distance_km"]
            base_eta = edge.get("eta_days", 3.0)  # 兜底72h = 3天
            additional_eta = max(0, dealer_count - 1) * 0.5
            total_eta = base_eta + additional_eta
            
            # 优先供应商整车价（city 最低报价），否则按距离计费
            supplier_cost = None
            if supplier_truck_prices:
                city_prices = supplier_truck_prices.get(city)
                if city_prices:
                    vals = [v for v in city_prices.values() if v is not None and v > 0]
                    if vals:
                        supplier_cost = min(vals)
            
            if supplier_cost is not None:
                total_cost = supplier_cost
            else:
                cost_per_km = edge["cost_per_km"]
                total_cost = distance_km * cost_per_km
            
            return distance_km, total_eta, total_cost

        # 按城市单独处理，采用直达运输
        for city in demands.keys():
            city_pallets = total_pallets_by_city.get(city, 0)
            if city_pallets <= 0:
                continue
            
            dealer_count = dealer_count_by_city.get(city, 1)
            original_dealer_count = original_dealer_count_by_city.get(city, dealer_count) if original_dealer_count_by_city else dealer_count
            is_carpool_optimized = original_dealer_count > dealer_count
            carpool_savings = original_dealer_count - dealer_count if is_carpool_optimized else 0

            # region agent log
            try:
                if city in {"天津", "杭州", "济南"} or original_dealer_count > 5:
                    import json, time
                    with open(r"p:\项目\transport_optimization_model\.cursor\debug.log", "a", encoding="utf-8") as f:
                        f.write(json.dumps({
                            "sessionId": "debug-session",
                            "runId": "pre-fix",
                            "hypothesisId": "H2",
                            "location": "optimization.py:plan_direct_routes",
                            "message": "city route inputs",
                            "data": {
                                "city": city,
                                "city_pallets": city_pallets,
                                "dealer_count": dealer_count,
                                "original_dealer_count": original_dealer_count,
                                "carpool_optimized": is_carpool_optimized,
                                "carpool_savings": carpool_savings,
                            },
                            "timestamp": int(time.time() * 1000),
                        }, ensure_ascii=False) + "\n")
            except Exception:
                pass
            # endregion
            
            dist, eta, cost = cost_for_direct_city(city, dealer_count)
            
            # 按最大配送点拆分车辆（只对冷链车）
            stops_vehicle_count = 1
            if max_stops and max_stops > 0:
                order_count = order_count_by_city.get(city, 0) if order_count_by_city else 0
                stop_base = max(dealer_count, order_count)
                if stop_base > max_stops:
                    stops_vehicle_count = int(math.ceil(stop_base / float(max_stops)))

            # 处理超大城市（托数>车载上限）
            if city_pallets > self.graph.max_pallets:
                num_vehicles = int(math.ceil(city_pallets / float(self.graph.max_pallets)))
                num_vehicles = max(num_vehicles, stops_vehicle_count)
                # 生成单条记录，vehicles_count 为实际车辆数
                assignments.append({
                    "mode": "truck",
                    "route_name": f"{self.graph.origin}-{city}-直达{'🚗拼车' if is_carpool_optimized else ''}",
                    "city": city,
                    "eta_days": eta,
                    "total_distance_km": dist,
                    "total_eta_days": eta,
                    "total_cost": cost,  # 总成本
                    "vehicles_count": num_vehicles,  # 实际需要的车辆数
                    "pallets_city": city_pallets,  # 总托数
                    "route_cities": str([city]),
                    "allocation": str(demands.get(city, {})),
                    "carpool_optimized": is_carpool_optimized,
                    "original_dealer_count": original_dealer_count,
                    "optimized_dealer_count": dealer_count,
                    "carpool_savings": carpool_savings,
                })
            else:
                # 单辆车可以装下的城市
                num_vehicles = max(1, stops_vehicle_count)
                assignments.append({
                    "mode": "truck",
                    "route_name": f"{self.graph.origin}-{city}-直达{'🚗拼车' if is_carpool_optimized else ''}",
                    "city": city,
                    "eta_days": eta,
                    "total_distance_km": dist,
                    "total_eta_days": eta,
                    "total_cost": cost,
                    "vehicles_count": num_vehicles,
                    "pallets_city": city_pallets,
                    "route_cities": str([city]),
                    "allocation": str(demands.get(city, {})),
                    "carpool_optimized": is_carpool_optimized,
                    "original_dealer_count": original_dealer_count,
                    "optimized_dealer_count": dealer_count,
                    "carpool_savings": carpool_savings,
                })

            # region agent log
            try:
                if max_stops and (city in {"天津", "杭州", "济南"} or dealer_count > max_stops):
                    import json, time
                    order_count = order_count_by_city.get(city, 0) if order_count_by_city else 0
                    with open(r"p:\项目\transport_optimization_model\.cursor\debug.log", "a", encoding="utf-8") as f:
                        f.write(json.dumps({
                            "sessionId": "debug-session",
                            "runId": "post-fix",
                            "hypothesisId": "H12",
                            "location": "optimization.py:plan_direct_routes",
                            "message": "max_stops applied to vehicle_count",
                            "data": {
                                "city": city,
                                "dealer_count": dealer_count,
                                "order_count": order_count,
                                "max_stops": max_stops,
                                "stops_vehicle_count": stops_vehicle_count,
                                "vehicles_count": assignments[-1].get("vehicles_count"),
                            },
                            "timestamp": int(time.time() * 1000),
                        }, ensure_ascii=False) + "\n")
            except Exception:
                pass
            # endregion

        return assignments
    
    def plan_boxes(
        self,
        demands: Dict[str, Dict[str, float]],
        box_caps: Dict[str, Dict[str, int]],
        box_prices: Dict[str, float],
        origin_city: str,
    ) -> List[Dict[str, Any]]:
        """按城市与产品独立打箱（不混装），选取单位成本最低的箱型"""
        assignments: List[Dict[str, Any]] = []
        
        for city, prod_map in demands.items():
            for prod, qty in prod_map.items():
                prod_caps = box_caps.get(prod, {})
                if not prod_caps:
                    continue
                    
                # 选择成本最低的箱型：ceil(q/capacity) * price
                best: Optional[Tuple[str, int, float]] = None  # (size, boxes, cost)
                for size, cap in prod_caps.items():
                    price = self._get_box_price_from_ranges(box_prices, size)
                    if cap <= 0 or price <= 0:
                        continue
                    boxes_needed = int(math.ceil(qty / float(cap)))
                    cost = boxes_needed * price
                    if best is None or cost < best[2]:
                        best = (size, boxes_needed, cost)
                        
                if best is None:
                    continue
                    
                size, boxes_needed, cost = best

                assignments.append({
                    "mode": "box",
                    "route_name": f"{origin_city}-{city}-air",
                    "city": city,
                    "eta_days": 1.0,
                    "total_distance_km": 0.0,
                    "total_eta_days": 1.0,
                    "total_cost": cost,
                    "vehicles_count": boxes_needed,
                    "pallets_city": 0,
                    "route_cities": str([origin_city, city]),
                    "allocation": str({prod: qty, "box_size": size}),
                })
        return assignments
    
    def compute_box_feasibility_and_cost(
        self,
        city: str,
        demands: Dict[str, Dict[str, float]],
        box_caps: Dict[str, Dict[str, int]],
        supplier_box_prices: Optional[Dict[str, Dict[str, float]]],
    ) -> Tuple[bool, float, List[Dict[str, Any]], int, List[Dict[str, Any]]]:
        """
        计算该城市所有产品使用温控箱的成本，用于与冷链车方案头对头比较。
        允许混搭箱型（按容量由大到小贪心），无箱数限制。
        返回 (可行, 总成本, assignments, 总箱数, 明细列表)
        """
        logger = logging.getLogger("transport_optimizer.optimization.box")
        city_demands = demands.get(city, {})
        if not city_demands:
            logger.info("温控箱判定 | 城市=%s 无需求", city)
            return False, float("inf"), [], 0, []
        
        # 获取该城市最低的供应商箱价（已在 supplier 解析时取过箱型最低价）
        min_price = None
        if supplier_box_prices:
            city_prices = supplier_box_prices.get(city, {})
            vals = [v for v in city_prices.values() if v is not None and v > 0]
            if vals:
                min_price = min(vals)
        if min_price is None:
            logger.info("温控箱判定 | 城市=%s 无供应商箱价或报价<=0", city)
            return False, float("inf"), [], 0, []

        total_boxes = 0
        assignments: List[Dict[str, Any]] = []
        breakdown: List[Dict[str, Any]] = []
        
        for material_code, qty in city_demands.items():
            product_name = BusinessConfig.get_product_name(material_code)
            prod_caps = box_caps.get(product_name, {})

            # 若未命中，尝试模糊匹配（处理“达攸同/达伯华/信必敏”这类合并名称）
            if not prod_caps:
                def _normalize(s: str) -> str:
                    return "".join(ch for ch in s.lower() if ch not in "/()（） ")

                pn_norm = _normalize(product_name)
                fuzzy_hit = None
                for k in box_caps.keys():
                    kn = _normalize(k)
                    if pn_norm and (pn_norm in kn or kn in pn_norm):
                        fuzzy_hit = k
                        break

                if fuzzy_hit:
                    prod_caps = box_caps.get(fuzzy_hit, {})

            if not prod_caps:
                logger.info("温控箱判定 | 城市=%s 产品=%s 缺少容量配置", city, product_name)

                return False, float("inf"), [], 0, []
            
            # 按容量降序选择，贪心用大箱型
            caps_sorted = sorted(prod_caps.items(), key=lambda kv: kv[1], reverse=True)
            chosen_size = caps_sorted[0][0]
            cap = caps_sorted[0][1]
            if cap <= 0:
                logger.info("温控箱判定 | 城市=%s 产品=%s 箱型容量为0", city, product_name)
                return False, float("inf"), [], 0, []
            
            boxes_needed = int(math.ceil(qty / float(cap)))
            total_boxes += boxes_needed
            
            assignments.append({
                "mode": "box",
                "route_name": f"{self.graph.origin}-{city}-air",
                "city": city,
                "eta_days": 1.0,
                "total_distance_km": 0.0,
                "total_eta_days": 1.0,
                "total_cost": boxes_needed * min_price,
                "vehicles_count": boxes_needed,
                "pallets_city": 0,
                "route_cities": str([self.graph.origin, city]),
                "allocation": str({material_code: qty, "box_size": chosen_size}),
            })
            breakdown.append({
                "product": product_name,
                "material_code": material_code,
                "chosen_size": chosen_size,
                "capacity_boxes": cap,
                "qty_boxes": qty,
                "boxes_needed": boxes_needed,
            })
        
        total_cost = total_boxes * min_price
        logger.info(
            "温控箱判定 | 城市=%s 可行 总箱数=%d 供应商最低单价=%.2f 总成本=%.2f",
            city,
            total_boxes,
            min_price,
            total_cost,
        )
        for item in breakdown:
            logger.info(
                "温控箱明细 | 城市=%s 产品=%s 箱型=%s 装载=%d 需求=%.2f 需箱数=%d",
                city,
                item["product"],
                item["chosen_size"],
                item["capacity_boxes"],
                item["qty_boxes"],
                item["boxes_needed"],
            )
        return True, total_cost, assignments, total_boxes, breakdown
    
    def compute_city_box_cost(
        self, 
        city: str, 
        demands: Dict[str, Dict[str, float]], 
        box_caps: Dict[str, Dict[str, int]], 
        box_prices: Dict[str, float], 
        origin_city: str
    ) -> float:
        """已废弃的旧成本方法，保留接口避免引用错误"""
        return float('inf')
    
    def generate_box_assignments_for_cities(
        self, 
        cities: List[str], 
        demands: Dict[str, Dict[str, float]], 
        box_caps: Dict[str, Dict[str, int]], 
        box_prices: Dict[str, float], 
        origin_city: str
    ) -> List[Dict[str, Any]]:
        """为指定城市列表生成温控箱分配方案"""
        assignments = []
        
        for city in cities:
            city_demands = demands.get(city, {})
            
            # 获取到目标城市的距离（仅用于计算运输距离）
            distance_km = 0.0
            if self.graph.edge(city):
                distance_km = self.graph.edge(city)["distance_km"]
            
            # 获取最大体积温控箱的装载量作为数量上限
            max_capacity = 0
            for material_code, qty in city_demands.items():
                product_name = BusinessConfig.get_product_name(material_code)
                prod_caps = box_caps.get(product_name, {})
                
                if not prod_caps:
                    prod_caps = {
                        "30L": 48,
                        "60L": 72,
                        "100L": 96,
                        "130L": 192,
                        "170L": 192,
                    }
                
                # 找到该产品的最大装载量（通常是最大体积）
                product_max_cap = max(prod_caps.values()) if prod_caps else 192
                max_capacity = max(max_capacity, product_max_cap)
            
            for material_code, qty in city_demands.items():
                # 温控箱适用于小订单量散件，检查数量上限
                if qty > max_capacity:
                    # 超过最大体积温控箱装载量，跳过此产品的温控箱方案
                    continue
                # 将物料号转换为产品名称
                product_name = BusinessConfig.get_product_name(material_code)
                prod_caps = box_caps.get(product_name, {})
                
                if not prod_caps:
                    # 使用默认规格
                    prod_caps = {"30L": 48, "60L": 72, "100L": 96, "130L": 192, "170L": 192}
                
                # 选择成本最低的箱型
                best: Optional[Tuple[str, int, float]] = None  # (size, boxes, cost)
                for size, cap in prod_caps.items():
                    box_price = self._get_box_price_from_ranges(box_prices, size)
                    if cap <= 0 or box_price <= 0:
                        continue
                    boxes_needed = int(math.ceil(qty / float(cap)))
                    box_cost = boxes_needed * box_price
                    
                    # 仅计算温控箱成本
                    total_cost = box_cost
                    
                    if best is None or total_cost < best[2]:
                        best = (size, boxes_needed, total_cost)
                
                if best is not None:
                    size, boxes_needed, total_cost = best
                    assignments.append({
                        "mode": "box",
                        "route_name": f"{origin_city}-{city}-air",
                        "city": city,
                        "eta_days": 1.0,
                        "total_distance_km": distance_km,
                        "total_eta_days": 1.0,
                        "total_cost": total_cost,
                        "vehicles_count": boxes_needed,
                        "pallets_city": 0,
                        "route_cities": str([origin_city, city]),
                        "allocation": str({
                            material_code: qty, 
                            "product_name": product_name, 
                            "box_size": size, 
                            "box_cost": box_cost
                        }),
                    })
        return assignments

    @staticmethod
    def _extract_volume_l(size_label: str) -> Optional[float]:
        """从箱型标签中解析体积（L），例如 '96L' -> 96"""
        if not size_label:
            return None
        m = re.search(r"(\d+(?:\.\d+)?)", str(size_label))
        if not m:
            return None
        try:
            return float(m.group(1))
        except Exception:
            return None

    @staticmethod
    def _volume_to_price_label(volume_l: float) -> Optional[str]:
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

    def _get_box_price_from_ranges(self, box_prices: Dict[str, float], size_label: str) -> float:
        """从价格区间表获取箱价，支持体积标签"""
        if not box_prices:
            return 0.0
        # 允许直接命中（例如自定义价格以体积标签存储）
        direct = box_prices.get(size_label)
        if direct:
            return float(direct)
        volume_l = self._extract_volume_l(size_label)
        if volume_l is None:
            return 0.0
        price_label = self._volume_to_price_label(volume_l)
        if price_label:
            return float(box_prices.get(price_label, 0.0) or 0.0)
        return 0.0
    
    def analyze_order_priorities(self, order_details: List[Dict[str, Any]]) -> Dict[str, bool]:
        """分析订单优先级，返回符合温控箱优先条件的城市列表"""
        # 过滤有效的时效要求订单
        valid_orders = [order for order in order_details if order["time_requirement_days"] is not None]
        
        if not valid_orders:
            return {}
        
        # 计算时效要求的分位点
        time_requirements = sorted([order["time_requirement_days"] for order in valid_orders])
        percentile_index = int(len(time_requirements) * TransportConfig.BoxConfig.PRIORITY_URGENT_PERCENTILE)
        urgent_threshold = time_requirements[percentile_index] if percentile_index < len(time_requirements) else time_requirements[0]
        
        # 按城市分析订单
        city_priorities: Dict[str, bool] = {}
        
        for order in valid_orders:
            city = order["city"]
            quantity = order["total_original_qty"]
            time_req = order["time_requirement_days"]
            dealer_count = order["dealer_count_in_city"]
            
            # 检查三个条件
            is_small_batch = quantity < TransportConfig.BoxConfig.PRIORITY_SMALL_BATCH_THRESHOLD
            is_urgent = time_req <= urgent_threshold
            is_single_dealer = dealer_count == 1
            
            # 只有同时满足三个条件才优先使用温控箱
            should_prioritize = is_small_batch and is_urgent and is_single_dealer
            
            # 如果城市已经有优先决策，保持温控箱优先（或操作）
            city_priorities[city] = city_priorities.get(city, False) or should_prioritize
        
        return city_priorities
