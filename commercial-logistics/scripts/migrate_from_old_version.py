#!/usr/bin/env python
"""从旧版本迁移到新版本的脚本"""

import shutil
import sys
from pathlib import Path


def main():
    """迁移脚本主函数"""
    print("🚀 Transport Optimizer 迁移工具")
    print("=" * 50)
    
    # 检查旧文件是否存在
    old_files = [
        "run_planner.py",
        "config.py", 
        "logging_setup.py",
        "requirements.txt"
    ]
    
    existing_old_files = [f for f in old_files if Path(f).exists()]
    
    if not existing_old_files:
        print("✅ 未发现需要迁移的旧文件")
        return
    
    print(f"📁 发现以下旧文件需要备份: {', '.join(existing_old_files)}")
    
    # 创建备份目录
    backup_dir = Path("backup_old_files")
    backup_dir.mkdir(exist_ok=True)
    
    # 备份旧文件
    for file in existing_old_files:
        src = Path(file)
        dst = backup_dir / file
        print(f"📂 备份 {file} -> {dst}")
        shutil.copy2(src, dst)
    
    print("\n🔧 迁移完成！")
    print("新的使用方式:")
    print("  pip install -e .")
    print("  transport-optimizer plan")
    print("\n📖 详细文档请查看 README.md")
    print("💾 旧文件已备份到 backup_old_files/ 目录")


if __name__ == "__main__":
    main()
