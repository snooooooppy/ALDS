"""运输网络图模块"""

from pathlib import Path
from typing import Any, Dict, List, Optional, Set

try:
    import yaml
except ImportError:
    yaml = None

from ..config.transport_config import TransportConfig
from ..config.business_config import BusinessConfig
from ..utils.file_utils import read_file_flexible


class Graph:
    """运输网络图，包含城市节点和边的信息"""
    
    def __init__(self) -> None:
        self.origin: str = BusinessConfig.ORIGIN_CITY
        self.city_to_edge: Dict[str, Dict[str, float]] = {}
        self.unload_cost_per_extra_stop: float = TransportConfig.TruckConfig.UNLOAD_COST_PER_EXTRA_STOP
        self.max_pallets: int = TransportConfig.TruckConfig.MAX_PALLETS
        self.city_names: Set[str] = set()
        # 温控箱价格（每只）
        self.box_prices: Dict[str, float] = {"A": 0.0, "B": 0.0, "C": 0.0, "D": 0.0, "E": 0.0}
        # 节点位置信息
        self.nodes: List[Dict[str, Any]] = []
    
    @classmethod
    def from_yaml(cls, detailer_config_path: Path) -> "Graph":
        """从YAML配置文件加载图数据"""
        if yaml is None:
            raise RuntimeError("PyYAML 未安装。请安装 PyYAML 依赖。")
        
        cfg = yaml.safe_load(detailer_config_path.read_text(encoding="utf-8"))
        g = cls()
        
        # nodes → 城市名集合和节点信息
        for n in cfg.get("nodes", []) or []:
            nid = str(n.get("id", "")).strip()
            ncity = str(n.get("city", "")).strip()
            if nid:
                g.city_names.add(nid)
            if ncity:
                g.city_names.add(ncity)
            # 存储节点信息（包括经纬度）
            g.nodes.append(n)
        
        # truck spec
        truck_spec = cfg.get("truck_spec", {})
        g.max_pallets = int(truck_spec.get("max_pallets", TransportConfig.TruckConfig.MAX_PALLETS) or TransportConfig.TruckConfig.MAX_PALLETS)
        g.unload_cost_per_extra_stop = float(cfg.get("unload_cost_per_extra_stop", TransportConfig.TruckConfig.UNLOAD_COST_PER_EXTRA_STOP) or TransportConfig.TruckConfig.UNLOAD_COST_PER_EXTRA_STOP)
        
        # edges
        edges = cfg.get("edges", [])
        for e in edges:
            if e.get("source") != g.origin:
                continue
            city = str(e.get("target"))
            distance_km = float(e.get("distance_km", 0.0) or 0.0)
            eta_days = float(e.get("eta_days", 0.0) or 0.0)
            cost_per_km = float(e.get("cost_per_km", 0.0) or 0.0)
            g.city_to_edge[city] = {
                "distance_km": distance_km,
                "eta_days": eta_days,
                "cost_per_km": cost_per_km,
            }
        
        # box prices if provided
        for bs in cfg.get("box_specs", []) or []:
            name = str(bs.get("name", "")).strip().upper()
            up = float(bs.get("unit_price", 0.0) or 0.0)
            if name in {"A", "B", "C", "D", "E"}:
                g.box_prices[name] = up
        
        # 尝试从目的地路线运费与时效.csv文件补充/覆盖时效数据
        g._load_eta_from_csv(detailer_config_path)
        
        return g
    
    def edge(self, city: str) -> Optional[Dict[str, float]]:
        """获取到指定城市的边信息"""
        return self.city_to_edge.get(city)
    
    def has_city(self, city: str) -> bool:
        """检查图中是否包含指定城市"""
        return city in self.city_to_edge
    
    def get_cities(self) -> List[str]:
        """获取所有可达城市列表"""
        return list(self.city_to_edge.keys())
    
    def _load_eta_from_csv(self, detailer_config_path: Path) -> None:
        """从目的地路线运费与时效.csv文件加载时效数据"""
        # 尝试找到CSV文件，假设它与YAML配置文件在同一目录下
        csv_path = detailer_config_path.parent / "目的地路线运费与时效.csv"
        
        if not csv_path.exists():
            # 如果找不到文件，静默返回，使用YAML中的配置
            return
        
        try:
            header, rows = read_file_flexible(csv_path)
            
            # 解析CSV头部，查找列索引
            origin_idx = -1
            dest_idx = -1 
            eta_idx = -1
            
            for i, col in enumerate(header):
                col_lower = str(col).lower()
                if "始发" in col_lower or "起点" in col_lower:
                    origin_idx = i
                elif "目的" in col_lower or "终点" in col_lower:
                    dest_idx = i
                elif "时效" in col_lower and "天" in col_lower:
                    eta_idx = i
            
            if dest_idx == -1 or eta_idx == -1:
                # 如果找不到必要的列，跳过
                return
            
            # 读取数据并更新时效信息
            for row in rows:
                if len(row) <= max(dest_idx, eta_idx):
                    continue
                
                # 获取目的地和时效
                dest_city = str(row[dest_idx]).strip()
                eta_str = str(row[eta_idx]).strip()
                
                # 检查起始地是否匹配（如果有起始地列的话）
                if origin_idx >= 0 and origin_idx < len(row):
                    origin_city = str(row[origin_idx]).strip()
                    if origin_city != self.origin:
                        continue  # 跳过不是从当前起始城市出发的路线
                
                # 解析时效数据
                if not eta_str or eta_str in ['-', '', 'null', 'None']:
                    continue
                
                try:
                    eta_days = float(eta_str)
                    
                    # 更新对应城市的时效数据
                    if dest_city in self.city_to_edge:
                        self.city_to_edge[dest_city]["eta_days"] = eta_days
                        
                except (ValueError, TypeError):
                    # 如果时效数据无法解析为数字，跳过
                    continue
                    
        except Exception:
            # 如果读取CSV文件出现任何错误，静默跳过，使用原有配置
            pass


class CommonRoutes:
    """常用路线配置"""
    
    def __init__(self) -> None:
        self.routes: List[Dict[str, Any]] = []
        self.max_points_per_vehicle: int = TransportConfig.RouteConfig.MAX_POINTS_PER_VEHICLE
    
    @classmethod
    def from_yaml(cls, path: Path) -> "CommonRoutes":
        """从YAML配置文件加载常用路线"""
        if yaml is None:
            raise RuntimeError("PyYAML 未安装。请安装 PyYAML 依赖。")
        
        cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
        c = cls()
        rules = cfg.get("delivery_rules", {})
        c.max_points_per_vehicle = int(rules.get("max_points_per_vehicle", TransportConfig.RouteConfig.MAX_POINTS_PER_VEHICLE) or TransportConfig.RouteConfig.MAX_POINTS_PER_VEHICLE)
        
        for region in rules.get("routes", []):
            for r in region.get("routes", []):
                name = r.get("name")
                main_points = list(r.get("main_points", []))
                add_points = list(r.get("additional_points", []))
                c.routes.append({
                    "name": name,
                    "points": main_points,
                    "additional": add_points,
                })
        return c
    
    def candidate_routes_for_city(self, city: str) -> List[Dict[str, Any]]:
        """获取包含指定城市的候选路线"""
        res: List[Dict[str, Any]] = []
        for r in self.routes:
            if city in r["points"] or city in r["additional"]:
                res.append(r)
        return res
