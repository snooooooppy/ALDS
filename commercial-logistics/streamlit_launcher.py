#!/usr/bin/env python3
"""
Streamlit Web应用启动器
独立启动脚本，避免相对导入问题
"""

import sys
import os
from pathlib import Path

def main():
    """主启动函数"""
    try:
        # 添加项目根目录到Python路径
        project_root = Path(__file__).parent
        sys.path.insert(0, str(project_root))
        
        # 导入运输优化模块 - 更稳健的导入方式
        import importlib.util
        web_app_path = project_root / "src" / "transport_optimizer" / "web_app.py"
        
        spec = importlib.util.spec_from_file_location("web_app", web_app_path)
        web_app_module = importlib.util.module_from_spec(spec)
        
        # 执行模块
        sys.modules["web_app"] = web_app_module
        spec.loader.exec_module(web_app_module)
        
        # 启动Web应用
        web_app_module.main()
        
    except ImportError as e:
        print(f"❌ 导入错误: {e}")
        print("💡 请确保安装了Web依赖: pip install -e \".[web]\"")
        import traceback
        traceback.print_exc()
        sys.exit(1)
    except Exception as e:
        print(f"❌ 启动失败: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

if __name__ == "__main__":
    main()
