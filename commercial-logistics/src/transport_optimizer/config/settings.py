"""全局设置和配置管理"""

import os
from pathlib import Path
from typing import Dict, List, Optional


class Settings:
    """应用程序全局设置"""
    
    def __init__(self):
        # 项目根目录
        self.project_root = Path.cwd()
        
        # 文件路径配置
        self.input_tables_dir = "input_tables"
        self.logs_dir = "logs"
        self.output_dir = "."
        
        # 默认文件名
        self.default_input_csv = "input_sample_0724.csv"
        self.default_dealers_csv = "dealers.txt"
        self.default_graph_yaml = "detailer_config.yaml"
        self.default_common_route_yaml = "common_route.yaml"
        self.default_truck_csv = "truck_capacity.csv"
        self.default_box_capacity_csv = "box_capacity_new.csv"
        self.default_box_price_csv = "box_price.csv"
        
        # 输出文件名
        self.default_output_excel = "plan_output.xlsx"  # 默认Excel输出
        self.default_output_csv = "plan_output.csv"  # 兼容旧版本
        self.default_output_json = "plan_output.json"
        self.default_log_file = "run.log"
        
        # 日志配置
        self.log_level = os.getenv("TRANSPORT_LOG_LEVEL", "INFO")
        self.log_console = os.getenv("TRANSPORT_LOG_CONSOLE", "true").lower() == "true"
        self.log_format = "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
        self.log_date_format = "%Y-%m-%d %H:%M:%S"
        self.log_max_bytes = 5 * 1024 * 1024  # 5MB
        self.log_backup_count = 5
        self.log_encoding = "utf-8"
        
        # CSV处理配置
        self.csv_encodings = ["utf-8-sig", "utf-8", "gbk", "gb2312", "latin1"]
        self.csv_delimiters = ",\t|;"
        self.csv_output_encoding = "utf-8-sig"
        
        # 日期格式支持
        self.date_formats = [
            "%Y/%m/%d",
            "%Y-%m-%d", 
            "%Y.%m.%d",
            "%Y.%m.%d %H:%M:%S",
            "%Y/%m/%d %H:%M:%S",
            "%Y-%m-%d %H:%M:%S",
        ]
        
    def get_input_path(self, filename: str) -> Path:
        """获取输入文件的完整路径"""
        if Path(filename).is_absolute():
            return Path(filename)
        return self.project_root / self.input_tables_dir / filename
        
    def get_output_path(self, filename: str) -> Path:
        """获取输出文件的完整路径"""
        if Path(filename).is_absolute():
            return Path(filename)
        return self.project_root / self.output_dir / filename
        
    def get_log_path(self, filename: str) -> Path:
        """获取日志文件的完整路径"""
        if Path(filename).is_absolute():
            return Path(filename)
        log_dir = self.project_root / self.logs_dir
        log_dir.mkdir(parents=True, exist_ok=True)
        return log_dir / filename
        
    def validate_paths(self) -> bool:
        """验证关键路径是否存在"""
        input_dir = self.project_root / self.input_tables_dir
        if not input_dir.exists():
            print(f"警告：输入表格目录不存在: {input_dir}")
            return False
        
        # 创建日志目录
        logs_dir = self.project_root / self.logs_dir
        logs_dir.mkdir(parents=True, exist_ok=True)
        
        return True


# 全局设置实例
settings = Settings()