"""
用户配置管理模块
静态存储用户名和密码到文件中
"""
import json
import os
from pathlib import Path
from typing import Dict, Optional


class UserConfig:
    """用户配置管理类"""
    
    def __init__(self, config_file: str = "user_config.json"):
        """
        初始化用户配置管理器
        
        Args:
            config_file: 配置文件名，默认为user_config.json
        """
        # 获取项目根目录，将用户配置文件放在项目根目录下
        project_root = Path(__file__).parent.parent.parent
        self.config_path = project_root / config_file
        self._ensure_config_file()
    
    def _ensure_config_file(self):
        """确保配置文件存在"""
        if not self.config_path.exists():
            # 创建默认配置文件，包含一个默认管理员账户
            default_config = { "users": {} }
            self._save_config(default_config)
    
    def _load_config(self) -> Dict:
        """加载配置文件"""
        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            # 如果加载失败，返回默认配置
            return {"users": {}}
    
    def _save_config(self, config: Dict):
        """保存配置文件"""
        try:
            with open(self.config_path, 'w', encoding='utf-8') as f:
                json.dump(config, f, ensure_ascii=False, indent=2)
        except Exception as e:
            raise Exception(f"保存用户配置失败: {str(e)}")
    
    def authenticate(self, username: str, password: str) -> bool:
        """
        验证用户名和密码
        
        Args:
            username: 用户名
            password: 密码
            
        Returns:
            bool: 验证是否成功
        """
        if not username or not password:
            return False
            
        config = self._load_config()
        users = config.get("users", {})
        
        if username in users:
            return users[username].get("password") == password
        
        return False
    
    def add_user(self, username: str, password: str, role: str = "user") -> bool:
        """
        添加新用户
        
        Args:
            username: 用户名
            password: 密码
            role: 用户角色，默认为user
            
        Returns:
            bool: 添加是否成功
        """
        if not username or not password:
            return False
            
        config = self._load_config()
        users = config.get("users", {})
        
        # 检查用户是否已存在
        if username in users:
            return False
        
        # 添加新用户
        from datetime import datetime
        users[username] = {
            "password": password,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "role": role
        }
        
        config["users"] = users
        try:
            self._save_config(config)
            return True
        except Exception:
            return False
    
    def change_password(self, username: str, old_password: str, new_password: str) -> bool:
        """
        修改用户密码
        
        Args:
            username: 用户名
            old_password: 旧密码
            new_password: 新密码
            
        Returns:
            bool: 修改是否成功
        """
        if not self.authenticate(username, old_password):
            return False
        
        config = self._load_config()
        users = config.get("users", {})
        
        if username in users:
            users[username]["password"] = new_password
            config["users"] = users
            try:
                self._save_config(config)
                return True
            except Exception:
                return False
        
        return False
    
    def get_user_info(self, username: str) -> Optional[Dict]:
        """
        获取用户信息
        
        Args:
            username: 用户名
            
        Returns:
            dict: 用户信息，不包含密码
        """
        config = self._load_config()
        users = config.get("users", {})
        
        if username in users:
            user_info = users[username].copy()
            # 移除密码字段
            user_info.pop("password", None)
            user_info["username"] = username
            return user_info
        
        return None
    
    def list_users(self) -> Dict[str, Dict]:
        """
        列出所有用户（不包含密码）
        
        Returns:
            dict: 用户列表
        """
        config = self._load_config()
        users = config.get("users", {})
        
        result = {}
        for username, user_data in users.items():
            user_info = user_data.copy()
            user_info.pop("password", None)
            user_info["username"] = username
            result[username] = user_info
        
        return result
