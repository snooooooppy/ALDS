"""环境配置支持"""

import os
from pathlib import Path
from typing import Dict, Optional

from .settings import Settings


class EnvConfig:
    """环境配置管理器"""
    
    @staticmethod
    def load_from_env() -> Dict[str, str]:
        """从环境变量加载配置"""
        env_vars = {}
        
        # 所有支持的环境变量前缀
        prefix = "TRANSPORT_"
        
        for key, value in os.environ.items():
            if key.startswith(prefix):
                # 移除前缀并转换为小写
                config_key = key[len(prefix):].lower()
                env_vars[config_key] = value
        
        return env_vars
    
    @staticmethod
    def load_from_file(config_file: Optional[Path] = None) -> Dict:
        """从配置文件加载设置"""
        if config_file is None:
            # 尝试默认位置
            possible_files = [
                Path(".env"),
                Path("config.toml"),
                Path("transport_optimizer.toml"),
            ]
            for file_path in possible_files:
                if file_path.exists():
                    config_file = file_path
                    break
        
        if config_file is None or not config_file.exists():
            return {}
        
        # 根据文件类型加载
        if config_file.suffix == ".toml":
            return EnvConfig._load_toml(config_file)
        elif config_file.suffix in [".env", ".ini"]:
            return EnvConfig._load_env_file(config_file)
        
        return {}
    
    @staticmethod
    def _load_toml(config_file: Path) -> Dict:
        """加载TOML配置文件"""
        try:
            import tomllib  # Python 3.11+
        except ImportError:
            try:
                import tomli as tomllib  # fallback
            except ImportError:
                return {}
        
        try:
            with open(config_file, "rb") as f:
                return tomllib.load(f)
        except Exception:
            return {}
    
    @staticmethod
    def _load_env_file(config_file: Path) -> Dict:
        """加载.env格式配置文件"""
        config = {}
        try:
            with open(config_file, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        key, value = line.split("=", 1)
                        config[key.strip()] = value.strip().strip('"\'')
        except Exception:
            pass
        return config
    
    @classmethod
    def create_settings(
        cls, 
        config_file: Optional[Path] = None,
        override_settings: Optional[Dict] = None
    ) -> Settings:
        """创建配置对象，支持多层级配置"""
        # 创建基础Settings对象
        settings = Settings()
        
        # 2. 配置文件设置
        file_config = cls.load_from_file(config_file)
        if file_config:
            cls._apply_config_to_settings(settings, file_config)
        
        # 3. 环境变量设置
        env_config = cls.load_from_env()
        if env_config:
            cls._apply_config_to_settings(settings, env_config)
        
        # 4. 显式覆盖设置
        if override_settings:
            cls._apply_config_to_settings(settings, override_settings)
        
        return settings
    
    @staticmethod
    def _apply_config_to_settings(settings: Settings, config: Dict):
        """将配置应用到Settings对象"""
        for key, value in config.items():
            if hasattr(settings, key):
                # 类型转换
                if key in ["log_console"] and isinstance(value, str):
                    value = value.lower() in ["true", "1", "yes", "on"]
                elif key in ["log_max_bytes", "log_backup_count"] and isinstance(value, str):
                    try:
                        value = int(value)
                    except ValueError:
                        continue
                elif key in ["project_root", "input_tables_dir", "logs_dir", "output_dir"] and isinstance(value, str):
                    value = Path(value) if key == "project_root" else value
                
                setattr(settings, key, value)


def get_settings(
    config_file: Optional[Path] = None,
    **override_settings
) -> Settings:
    """获取配置实例的便捷函数"""
    return EnvConfig.create_settings(config_file, override_settings)