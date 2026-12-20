"""业务配置参数"""

from typing import Dict, List, Optional, Tuple


class BusinessConfig:
    """业务配置参数"""
    
    # 发货起点城市
    ORIGIN_CITY = "苏州"
    
    # 物流供应商配置（5个供应商）
    LOGISTICS_SUPPLIERS = ["华欣", "生生", "点通", "中集"]
    
    # 温控箱供应商选择相关物料号（精确匹配）
    DABOTAN_CODES = ["CN10-375004", "CN10-375005"]
    XINERMEI_CODES = [
        "CN10-IBI362002",
        "CN10-IBI362005",
        "CN10-IBI362013",
        "CN10-IBI362014",
        "CN10-IBI362008",
        "CN10-IBI362003",
        "CN10-IBI362006",
        "CN10-IBI362009",
        "CN10-IBI362011",
    ]
    
    # 江浙沪皖地区城市列表
    JIANGZHEHUWAN_CITIES = [
        # 江苏省
        "南京", "无锡", "徐州", "常州", "苏州", "南通", "连云港", "淮安", "盐城", 
        "扬州", "镇江", "泰州", "宿迁",
        # 浙江省
        "杭州", "宁波", "温州", "嘉兴", "湖州", "绍兴", "金华", "衢州", "舟山", 
        "台州", "丽水",
        # 上海市
        "上海",
        # 安徽省
        "合肥", "芜湖", "蚌埠", "淮南", "马鞍山", "淮北", "铜陵", "安庆", "黄山",
        "滁州", "阜阳", "宿州", "六安", "亳州", "池州", "宣城"
    ]
    
    # 产品信息统一配置：物料号 -> 产品名称
    PRODUCT_CATALOG = {
        "CN10-004": "达攸同",
        "CN10-007": "达伯华",
        "CN10-008": "苏立信",
        "CN10-306002": "信必乐",  # 旧版本物料号
        "CN10-308001": "达伯舒",
        "CN10-375004": "达伯坦",
        "CN10-375005": "达伯坦",
        "CN10-IBI306002": "信必乐",  # 新版本物料号
        "CN10-IBI311001": "信必敏",
        "CN10-IBI311002": "信必敏",
        "CN10-IBI310001": "达伯欣",
        "CN10-IBI362002": "信尔美（2支装）",
        "CN10-IBI362005": "信尔美（2支装）",
        "CN10-IBI362013": "信尔美（2支装）",
        "CN10-IBI362014": "信尔美（2支装）",
        "CN10-IBI362015": "信尔美（2支装）",
        "CN10-IBI362008": "信尔美（2支装）",
        "CN10-IBI362003": "信尔美（4支装）",
        "CN10-IBI362006": "信尔美（4支装）",
        "CN10-IBI362009": "信尔美（4支装）",
        "CN10-IBI362011": "信尔美（4支装）",
        "CN10-IBI344001": "达伯乐",
        "CN10-IBI351001": "达伯特",
        "CN10-IBI112001": "信美悦",
        "CN10-IBI301001": "达伯华",
    }
    
    # 省份代码映射（数字代码 -> 省份全称）
    PROVINCE_CODE_MAP = {
        "010": "北京市",
        "020": "上海市",
        "030": "天津市",
        "040": "内蒙古自治区",
        "050": "黑龙江省",
        "060": "河北省",
        "070": "辽宁省",
        "080": "吉林省",
        "090": "黑龙江省",
        "100": "江苏省",
        "110": "浙江省",
        "120": "山东省",
        "130": "浙江省",
        "140": "安徽省",
        "150": "福建省",
        "160": "湖南省",
        "170": "湖北省",
        "180": "广东省",
        "190": "海南省",
        "200": "重庆市",
        "210": "广西壮族自治区",
        "220": "贵州省",
        "230": "四川省",
        "240": "云南省",
        "250": "陕西省",
        "260": "甘肃省",
        "270": "青海省",
        "280": "宁夏回族自治区",
        "290": "新疆维吾尔自治区",
    }

    # 省份到省会城市的映射（经销商清单无法识别城市时的兜底方案）
    PROVINCE_TO_CAPITAL = {
        "北京市": "北京",
        "天津市": "天津", 
        "上海市": "上海",
        "重庆市": "重庆",
        "河北省": "石家庄",
        "山西省": "太原",
        "辽宁省": "沈阳",
        "吉林省": "长春",
        "黑龙江省": "哈尔滨",
        "江苏省": "南京",
        "浙江省": "杭州",
        "安徽省": "合肥",
        "福建省": "福州",
        "江西省": "南昌",
        "山东省": "济南",
        "河南省": "郑州",
        "湖北省": "武汉",
        "湖南省": "长沙",
        "广东省": "广州",
        "海南省": "海口",
        "四川省": "成都",
        "贵州省": "贵阳",
        "云南省": "昆明",
        "陕西省": "西安",
        "甘肃省": "兰州",
        "青海省": "西宁",
        "台湾省": "台北",
        "内蒙古自治区": "呼和浩特",
        "广西壮族自治区": "南宁",
        "宁夏回族自治区": "银川",
        "新疆维吾尔自治区": "乌鲁木齐",
        "西藏自治区": "拉萨",
    }
    
    @classmethod
    def get_product_name(cls, material_code: str) -> str:
        """根据物料号获取产品名称"""
        return cls.PRODUCT_CATALOG.get(material_code, material_code)
    
    @classmethod
    def get_all_products(cls) -> Dict[str, str]:
        """获取所有产品的物料号和名称映射"""
        return cls.PRODUCT_CATALOG.copy()
    
    @classmethod
    def get_product_list(cls) -> List[Tuple[str, str]]:
        """获取产品列表，返回(产品名称, 物料号)的元组列表"""
        return [(name, code) for code, name in cls.PRODUCT_CATALOG.items()]
        
    @classmethod
    def get_province_capital(cls, province: str) -> str:
        """获取省份对应省会城市"""
        return cls.PROVINCE_TO_CAPITAL.get(province, "")
        
    @classmethod
    def normalize_province(cls, name: str) -> str:
        """标准化省份名称，补全缩写"""
        s = str(name or "").strip()
        if not s:
            return s

        # 数字省份代码 -> 省份全称
        if s.isdigit():
            code = s.zfill(3)
            mapped = cls.PROVINCE_CODE_MAP.get(code)
            if mapped:
                return mapped

        # 处理可能的缩写，如"江苏"→"江苏省"
        if s.endswith("省") or s.endswith("市") or s.endswith("自治区"):
            return s
        # 常见省份简写补后缀
        for suf in ("省", "市", "自治区"):
            # 简单规则：若为已知键去匹配
            if s + suf in cls.PROVINCE_TO_CAPITAL:
                return s + suf
        return s
    
    @classmethod
    def is_jiangzhehuwan_city(cls, city: str) -> bool:
        """判断城市是否属于江浙沪皖地区"""
        return city in cls.JIANGZHEHUWAN_CITIES
    
    @classmethod
    def _normalize_product_codes(cls, product_codes: Optional[List[str]], product_code: Optional[str]) -> List[str]:
        """统一得到订单内的物料号列表（精确匹配）"""
        codes: List[str] = []
        if product_codes:
            for code in product_codes:
                value = str(code or "").strip()
                if value and value not in codes:
                    codes.append(value)
        if product_code:
            value = str(product_code or "").strip()
            if value:
                if "/" in value:
                    for item in (c.strip() for c in value.split("/") if c.strip()):
                        if item not in codes:
                            codes.append(item)
                elif value not in codes:
                    codes.append(value)
        return codes

    @classmethod
    def select_logistics_supplier(
        cls, 
        city: str, 
        transport_mode: str,
        supplier_prices: Optional[Dict[str, float]] = None,
        product_code: Optional[str] = None,
        product_codes: Optional[List[str]] = None,
        product_names: Optional[List[str]] = None
    ) -> str:
        """
        根据城市和运输方式选择物流供应商
        
        Args:
            city: 目的城市
            transport_mode: 运输方式，"truck"表示冷链车，"box"表示温控箱
            supplier_prices: 各供应商对该路线的报价，格式为 {供应商名称: 价格}
            product_code: 产品物料号（兼容旧调用）
            product_codes: 订单内的产品物料号列表（精确匹配）
            product_names: 订单内的产品名称列表（已不用于规则判断）
        
        Returns:
            选择的供应商名称
        
        选择逻辑（优先级从高到低）：
            1. 温控箱物料号规则：
               - 包含达伯坦物料号（CN10-375004 / CN10-375005）→ 选择华欣
               - 包含信尔美物料号（CN10-IBI362xxx），且不包含达伯坦物料号 → 选择生生
            2. 报价优先：从报价数据中选择最低报价的供应商
            3. 经验规则（回退）：
               - 温控箱：江浙沪皖 -> 华欣，其他 -> 生生
               - 冷链车：江浙沪皖 -> 点通，其他 -> 华欣
        """
        # 1. 温控箱物料号规则（精确匹配）
        if transport_mode == "box":
            codes = cls._normalize_product_codes(product_codes, product_code)
            has_dabotan = any(code in cls.DABOTAN_CODES for code in codes)
            has_xinermei = any(code in cls.XINERMEI_CODES for code in codes)
            if has_dabotan:
                return "华欣"
            if has_xinermei:
                return "生生"
        
        # 2. 报价优先：如果有报价数据，选择最低报价的供应商
        if supplier_prices:
            # 过滤掉无效价格（None、0、负数）
            valid_prices = {
                supplier: price 
                for supplier, price in supplier_prices.items() 
                if price is not None and price > 0
            }
            if valid_prices:
                # 选择最低报价的供应商
                best_supplier = min(valid_prices, key=valid_prices.get)
                return best_supplier
        
        # 3. 回退到经验选择规则
        return cls._select_by_experience_rule(city, transport_mode)
    
    @classmethod
    def _select_by_experience_rule(cls, city: str, transport_mode: str) -> str:
        """
        基于经验的供应商选择规则（回退逻辑）
        
        选择逻辑：
            - 温控箱：江浙沪皖 -> 华欣，其他 -> 生生
            - 冷链车：江浙沪皖 -> 点通，其他 -> 华欣
        """
        is_jiangzhehuwan = cls.is_jiangzhehuwan_city(city)
        
        if transport_mode == "box":
            # 温控箱：江浙沪皖选华欣，其他选生生
            return "华欣" if is_jiangzhehuwan else "生生"
        elif transport_mode == "truck":
            # 冷链车：江浙沪皖选点通，其他选华欣
            return "点通" if is_jiangzhehuwan else "华欣"
        else:
            # 默认返回第一个供应商
            return cls.LOGISTICS_SUPPLIERS[0]
