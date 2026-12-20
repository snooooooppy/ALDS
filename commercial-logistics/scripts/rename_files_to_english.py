#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
文件重命名脚本 - 将input_tables中的中文文件名重命名为英文

执行方式：
    python scripts/rename_files_to_english.py
"""

import os
import shutil
from pathlib import Path


def main():
    """重命名input_tables中的中文文件为英文名"""
    
    # 获取项目根目录
    project_root = Path(__file__).parent.parent
    input_tables_dir = project_root / "input_tables"
    
    # 文件名映射表（中文 -> 英文）
    rename_map = {
        # 配置文件
        "冷链车装载量.csv": "truck_capacity.csv",
        "温控箱装载量.csv": "box_capacity.csv",
        "温控箱类型与单价.csv": "box_price.csv",
        "经销商清单.csv": "dealers.csv",
        "经销商清单.txt": "dealers.txt",
        "目的地路线运费与时效.csv": "route_cost_eta.csv",
        
        # 输入示例文件
        "输入示例_0724.csv": "input_sample_0724.csv",
        "输入示例_0724.xlsx": "input_sample_0724.xlsx",
        "输入示例_0815.csv": "input_sample_0815.csv",
        "输入示例_0815.xlsx": "input_sample_0815.xlsx",
        "输入示例_0822-2.csv": "input_sample_0822-2.csv",
        "输入示例_0822-3.csv": "input_sample_0822-3.csv",
        "输入示例_0822.csv": "input_sample_0822.csv",
        "输入示例_0822.xlsx": "input_sample_0822.xlsx",
        "输入示例.csv": "input_sample.csv",
        "输入示例.xlsx": "input_sample.xlsx",
        
        # 输出示例
        "输出示例.csv": "output_sample.csv",
        
        # 拣货单详情
        "拣货单详情082x.csv": "picking_details_082x.csv",
        "拣货单详情202508.csv": "picking_details_202508.csv",
        
        # Mock文件
        "mock_输入示例_生成.csv": "mock_input_sample_generated.csv",
    }
    
    print("=" * 70)
    print("文件重命名工具 - 将中文文件名转换为英文")
    print("=" * 70)
    print(f"\n输入目录: {input_tables_dir}")
    print(f"是否存在: {input_tables_dir.exists()}\n")
    
    if not input_tables_dir.exists():
        print(f"❌ 错误：输入目录不存在: {input_tables_dir}")
        return
    
    # 创建备份目录
    backup_dir = project_root / "input_tables_backup"
    if not backup_dir.exists():
        print(f"📦 创建备份目录: {backup_dir}")
        backup_dir.mkdir(parents=True, exist_ok=True)
    
    renamed_count = 0
    skipped_count = 0
    backup_count = 0
    
    # 执行重命名
    for old_name, new_name in rename_map.items():
        old_path = input_tables_dir / old_name
        new_path = input_tables_dir / new_name
        
        if old_path.exists():
            # 如果目标文件已存在，先备份
            if new_path.exists():
                backup_path = backup_dir / f"{new_name}.backup"
                print(f"⚠️  目标文件已存在，备份: {new_name} -> {backup_path.name}")
                shutil.copy2(new_path, backup_path)
                backup_count += 1
            
            # 备份原文件
            backup_old = backup_dir / old_name
            shutil.copy2(old_path, backup_old)
            
            # 重命名
            print(f"✅ 重命名: {old_name}")
            print(f"   -> {new_name}")
            os.rename(old_path, new_path)
            renamed_count += 1
        else:
            print(f"⏭️  跳过（文件不存在）: {old_name}")
            skipped_count += 1
    
    # 输出统计信息
    print("\n" + "=" * 70)
    print("重命名完成！")
    print("=" * 70)
    print(f"✅ 成功重命名: {renamed_count} 个文件")
    print(f"⏭️  跳过: {skipped_count} 个文件（不存在）")
    print(f"📦 备份文件: {backup_count} 个（目标已存在）")
    print(f"📂 备份目录: {backup_dir}")
    print("\n⚠️  注意：原文件已备份到 input_tables_backup 目录")
    print("如需恢复，请手动复制回去。\n")


if __name__ == "__main__":
    main()

