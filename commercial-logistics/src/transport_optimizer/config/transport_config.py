"""运输相关配置参数"""

from typing import Dict


class TransportConfig:
    """运输相关配置参数"""
    
    class TruckConfig:
        """卡车运输配置"""
        # 最大载货托盘数
        MAX_PALLETS = 10
        
        # 每增加一个卸货点的额外费用（元）
        UNLOAD_COST_PER_EXTRA_STOP = 200.0
        
        # 默认每托盘容量（盒数，当产品配置缺失时使用）
        DEFAULT_UNITS_PER_PALLET = 2000
        
        # 默认运输成本（元/公里）
        DEFAULT_COST_PER_KM = 5.0
    
    class BoxConfig:
        """温控箱运输配置"""
        # 温控箱类型区间（按上限体积L）
        BOX_VOLUME_UPPER_BOUNDS_L = {
            "16-30L": 30,
            "31-60L": 60,
            "61-100L": 100,
            "101-130L": 130,
            "131-170L": 170,
        }

        # 温控箱默认单价（元/个），键名与区间一致
        DEFAULT_BOX_PRICES = {
            "16-30L": 200.0,
            "31-60L": 260.0,
            "61-100L": 320.0,
            "101-130L": 420.0,
            "131-170L": 500.0,
        }
        
        # 航空运输默认时效（天）
        DEFAULT_AIR_ETA_DAYS = 1.0
        
        # 空运单价（元/公里）
        AIR_COST_PER_KM = 6.5
        
        # 温控箱优先策略配置
        PRIORITY_SMALL_BATCH_THRESHOLD = 200  # 小批量订单阈值
        PRIORITY_URGENT_PERCENTILE = 0.2     # 紧急订单百分比（前20%）
    
    class RouteConfig:
        """路线规划配置"""
        # 每辆车最大经停点数
        MAX_POINTS_PER_VEHICLE = 3
        
        # 地理计算参数
        class GeoConfig:
            """地理计算配置"""
            # 地球半径（公里）
            EARTH_RADIUS_KM = 6371.0
            
            # 平均行驶速度（公里/小时）
            AVERAGE_SPEED_KMH = 60
            
            # 每天行驶小时数
            DAILY_DRIVING_HOURS = 8
            
            # 每天最大行驶距离（公里）
            MAX_DAILY_DISTANCE_KM = AVERAGE_SPEED_KMH * DAILY_DRIVING_HOURS  # 480km
        
        # 每增加一个卸货点的时间延迟（天）
        TIME_DELAY_PER_STOP = 0.5
    
    @classmethod
    def get_box_price(cls, box_type: str) -> float:
        """获取温控箱价格"""
        return cls.BoxConfig.DEFAULT_BOX_PRICES.get(box_type, 0.0)
        
    @classmethod
    def ensure_box_prices_with_defaults(cls, box_prices: Dict[str, float]) -> Dict[str, float]:
        """确保温控箱价格有合理默认值"""
        defaults = cls.BoxConfig.DEFAULT_BOX_PRICES.copy()
        result = defaults.copy()
        for k, v in box_prices.items():
            if v > 0:
                result[k] = v
        return result
