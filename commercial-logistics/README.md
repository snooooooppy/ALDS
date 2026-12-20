# 🚛 Transport Optimizer - 药品多渠道配送优化模型

[![Python](https://img.shields.io/badge/Python-3.8+-blue.svg)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Tests](https://img.shields.io/badge/Tests-Pytest-green.svg)](https://pytest.org/)
[![Code Style](https://img.shields.io/badge/Code%20Style-Black-black.svg)](https://black.readthedocs.io/)
[![Web Interface](https://img.shields.io/badge/Web%20Interface-Streamlit-FF6B6B.svg)](https://streamlit.io/)

🎯 **现代化智能运输规划系统** - 专为药品配送优化设计的全功能解决方案

✨ **核心特色**：Web可视化界面 | 智能拼车优化 | 多运输方式对比 | 实时成本分析 | 动态时效计算

## 🎯 项目概述

### 📍 业务背景
- **🏭 发货中心**：苏州（可配置其他城市）
- **🌏 服务范围**：全国各地经销商网络
- **💊 产品类型**：信必敏、苏立信、达攸同、达伯舒、信必乐、信尔美系列等药品
- **🚛 运输模式**：冷链车（陆运）+ 温控箱（空运）双重保障

### ⭐ 核心功能
- 🌐 **Web可视化界面**：现代化操作体验，无需命令行
- 🚗 **智能拼车优化**：同城多地址自动合并，降低配送成本
- 📦 **智能装载规划**：自动计算最优托盘配置和温控箱规格
- 💰 **成本智能对比**：实时分析冷链车vs温控箱最优方案
- ⏰ **动态时效计算**：基于实际路线数据+拼车影响的精准时效
- 🎯 **多城市分发**：支持经销商多地址分别发货策略
- 📊 **详细分析报表**：完整成本分析、时效统计、拼车效果展示
- 📥 **一键结果导出**：支持CSV格式，便于后续处理

## 🏗️ 系统架构

### 📁 项目结构
```
transport_optimizer/
├── 📄 pyproject.toml              # 项目配置+依赖管理
├── 🛠️ Makefile                    # 开发工具脚本
├── 📦 src/transport_optimizer/    # 🔥 核心应用包
│   ├── 🌐 web_app.py              # Streamlit Web界面
│   ├── 💻 cli.py                  # 命令行接口(支持web启动)
│   ├── ⚙️ config/                 # 配置管理模块
│   │   ├── settings.py         # 全局设置
│   │   ├── business_config.py  # 业务参数配置
│   │   ├── env_config.py       # 环境配置
│   │   └── transport_config.py # 运输网络配置
│   ├── 🧠 core/                   # 核心业务引擎
│   │   ├── graph.py            # 运输网络图+动态ETA加载
│   │   ├── demands.py          # 需求解析+拼车逻辑
│   │   ├── optimization.py     # 成本优化算法
│   │   └── planner.py          # 主规划器+详细输出
│   └── 🔧 utils/                  # 工具库
│       ├── file_utils.py       # 多格式文件处理
│       ├── date_utils.py       # 日期时间工具
│       └── logging_utils.py    # 结构化日志
├── 🧪 tests/                      # 完整测试套件
├── 📊 input_tables/               # 📂 业务数据目录
│   ├── 📋 input_sample_0724.csv   # 订单数据模板
│   ├── 🏪 dealers.txt             # 经销商地址信息
│   ├── 🗺️ detailer_config.yaml    # 运输网络配置
│   ├── 🚛 truck_capacity.csv      # 冷链车装载规格
│   ├── 📦 box_capacity.csv        # 温控箱容量配置
│   ├── 💰 box_price.csv           # 温控箱价格表
│   └── ⏰ route_cost_eta.csv      # 动态时效配置
├── 📝 logs/                       # 运行日志目录
├── 🎯 .streamlit/                 # Streamlit配置
└── 🛠️ scripts/                    # 实用工具脚本
```

### 🔄 数据流程
```mermaid
graph LR
    A[📁 订单文件] --> B[🔍 需求解析]
    C[🏪 经销商清单] --> B
    B --> D[🚗 拼车优化]
    D --> E[💰 成本计算]
    E --> F[📊 方案输出]
    G[⚙️ 配置文件] --> E
    H[🌐 Web界面] --> A
    H --> F
```

## 快速开始

### 环境要求
- Python 3.8+
- Windows/Linux/macOS

### 安装步骤

1. **克隆项目**
```bash
git clone <repository-url>
cd transport_optimizer
```

2. **安装项目**
```bash
# 基础安装
pip install -e .

# 安装Web界面支持
pip install -e ".[web]"

# 开发安装（包含测试和开发工具）
pip install -e ".[dev]"

# 完整安装（包含所有功能）
pip install -e ".[web,dev]"
```

3. **验证安装**
```bash
transport-optimizer --help
# 或
transport-optimizer validate
```

### 基本使用

#### 🌐 启动Web界面（推荐）
```bash
# 启动Web界面（需要安装web依赖）
transport-web

# 或使用命令行方式启动
transport-optimizer web

# 自定义端口和地址
transport-optimizer web --port 8080 --host 0.0.0.0
```

Web界面特性：
- 📁 可视化文件上传
- ⚙️ 直观的参数配置
- 📊 实时结果展示
- 📝 运行日志监控
- 📥 一键结果下载

#### 💻 命令行使用

##### 使用默认配置运行
```bash
transport-optimizer plan
```

##### 指定输入文件运行
```bash
transport-optimizer plan --input input_tables/input_sample_0724.csv
```

##### 调整温控箱价格
```bash
transport-optimizer plan --price-a 200 --price-b 260 --price-c 320
```

##### 指定输出文件
```bash
transport-optimizer plan --output my_plan.csv
```

##### 验证配置文件
```bash
transport-optimizer validate --config-dir input_tables
```

##### 查看版本信息
```bash
transport-optimizer version
```

## 输入文件说明

### 主要输入文件

| 文件名 | 用途 | 必需 |
|--------|------|------|
| input_sample_0724.csv | 订单需求数据 | ✅ |
| dealers.csv | 经销商城市映射 | ✅ |
| detailer_config.yaml | 运输网络配置 | ✅ |
| truck_capacity.csv | 冷链车装载规格 | ✅ |
| box_capacity.csv | 温控箱装载规格 | ✅ |
| box_price.csv | 温控箱价格 | 可选 |

### input_sample_0724.csv 字段说明

| 字段名 | 说明 | 示例 |
|--------|------|------|
| 经销商编号 | 经销商唯一标识 | 60000043 |
| 物料号 | 产品代码，支持/分隔多个 | CN10-004/CN10-008 |
| 销售订单数量 | 总订单数量 | 1,590.000 |
| 请求发货日期 | 发货请求日期 | 2025/7/25 |
| 经销商收货时间 | 期望收货时间 | 2025.07.28 19:20:00 |

## 运输方式详解

### 🚛 冷链车运输
- **特点**：陆路运输，可批量配送
- **装载单位**：托盘（每车最多10托）
- **成本构成**：距离×运费单价
- **时效**：固定72小时基础时效
- **适用场景**：大批量、成本敏感

### ✈️ 温控箱运输
- **特点**：航空运输，点对点直达
- **规格种类**：A(27L)、B(43L)、C(83L)、D(125L)、E(150L+)
- **成本构成**：箱数×单价
- **时效**：1天
- **适用场景**：小批量、时效敏感

## 核心算法

### 1. 需求解析
- 解析订单文件，提取城市-产品-数量映射
- 处理物料号中的多产品代码（用/分隔）
- 统计每个城市的经销商数量

### 2. 装载计算
```python
# 冷链车托盘计算
pallets = ceil(quantity / units_per_pallet)

# 温控箱数量计算  
boxes = ceil(quantity / boxes_per_container)
```

### 3. 时效计算
```python
# 基础时效：72小时
base_eta = 3.0  # 天

# 多经销商额外时间
additional_eta = max(0, dealer_count - 1) * 0.5

total_eta = base_eta + additional_eta
```

### 4. 成本优化
- 按城市计算冷链车和温控箱成本
- 选择成本较低的运输方式
- 考虑装载约束和时效要求

## 配置选项

### 命令行参数

| 参数 | 说明 | 默认值 |
|------|------|--------|
| `--input` | 输入订单文件 | 输入示例_0724.csv |
| `--dealers` | 经销商清单文件 | 经销商清单.csv |
| `--output` | 输出结果文件 | plan_output.csv |
| `--price-A` | A型温控箱单价 | 200.0 |
| `--price-B` | B型温控箱单价 | 260.0 |
| `--price-C` | C型温控箱单价 | 320.0 |
| `--price-D` | D型温控箱单价 | 420.0 |
| `--price-E` | E型温控箱单价 | 500.0 |
| `--log-level` | 日志级别 | INFO |
| `--log-console` | 控制台输出 | True |

### 配置文件修改

在 `config.py` 中可以修改：
- 起始城市（默认：苏州）
- 运输约束参数
- 日志配置
- 文件路径设置

## 输出说明

### 输出文件格式

生成的 `plan_output.csv` 包含以下字段：

| 字段 | 说明 |
|------|------|
| mode | 运输方式（truck/box） |
| route_name | 路线名称 |
| city | 目的城市 |
| eta_days | 预计到达时间（天） |
| total_distance_km | 运输距离（公里） |
| total_cost | 总成本（元） |
| vehicles_count | 车辆/箱体数量 |
| pallets_city | 托盘数量 |
| allocation | 产品分配详情 |

### 日志信息

程序运行过程中会在以下位置输出日志：
- **控制台**：实时显示运行状态
- **日志文件**：`logs/run.log`（详细日志，支持滚动）

日志包含：
- 数据加载状态
- 成本对比分析
- 最终方案统计
- 错误信息（如有）

## 开发指南

### 项目结构说明

- **`src/transport_optimizer/`**：核心包目录
  - **`cli.py`**：现代化命令行接口
  - **`config/`**：配置管理模块
  - **`core/`**：核心业务逻辑
  - **`utils/`**：通用工具模块
- **`tests/`**：完整的测试套件
- **`pyproject.toml`**：项目配置和依赖管理

### 开发工作流

使用Makefile简化开发工作：

```bash
# 设置开发环境
make dev-setup

# 运行测试
make test

# 代码格式化
make format

# 代码检查
make lint

# 生成覆盖率报告
make test-cov

# 完整的开发测试流程
make dev-test
```

### 扩展功能

1. **添加新的运输方式**
   - 在 `transport_config.py` 中添加新的运输配置
   - 在 `optimization.py` 中实现对应的成本计算函数

2. **修改时效计算规则**
   - 修改 `OptimizationEngine.plan_direct_routes` 中的时效计算逻辑

3. **增加约束条件**
   - 在需求解析或优化阶段添加新的约束检查

### 测试数据生成

使用内置脚本生成测试数据：
```bash
python scripts/generate_mock_input.py
```

### API使用

除了CLI，你也可以在Python代码中直接使用：

```python
from transport_optimizer import TransportPlanner
from pathlib import Path

# 创建规划器
planner = TransportPlanner.from_configs(
    Path("input_tables/detailer_config.yaml"),
    Path("input_tables/common_route.yaml")
)

# 执行规划
plan = planner.plan_transport(
    input_csv=Path("input_tables/input_sample_0724.csv"),
    dealers_csv=Path("input_tables/dealers.csv"),
    truck_csv=Path("input_tables/truck_capacity.csv"),
    box_capacity_csv=Path("input_tables/box_capacity.csv"),
)

# 保存结果
planner.save_plan(plan, Path("output.csv"))
```

## 常见问题

### Q: 程序运行时显示"未找到输入文件"
**A**: 确保输入文件路径正确，默认查找 `input_tables/输入示例_0724.csv`

### Q: 解析到的城市数为0
**A**: 检查经销商清单文件编码（建议使用UTF-8）和经销商编号映射

### Q: CSV文件读取时提示编码错误
**A**: v2.2.1版本已支持智能编码检测，自动适配UTF-8和GBK编码。如仍有问题：
1. 使用Excel打开CSV，选择"另存为"并选择"UTF-8 CSV"格式
2. 用记事本打开文件，"另存为"时选择UTF-8编码
3. 检查文件是否包含特殊字符或损坏

### Q: 温控箱成本显示为0
**A**: 检查温控箱装载量和价格配置文件，确保产品名称匹配

### Q: 程序运行速度较慢
**A**: 检查输入数据量，大数据集可能需要更多时间处理

### Q: 输出结果中某些城市被跳过
**A**: 确保该城市在 `detailer_config.yaml` 中有配置的运输边

## 📋 更新日志

### 🚀 v2.2.1 (最新版本)
- 🔍 **智能编码检测**：自动检测CSV文件编码（UTF-8/GBK），解决Windows平台编码问题
- 🛡️ **增强错误处理**：友好的错误提示和解决建议，提升用户体验
- 📊 **改进文件读取**：优化Web界面的文件上传和预览功能
- 🔧 **鲁棒性提升**：增强文件处理的容错能力，自动处理特殊字符

### 🚀 v2.2.0
- ✨ **Web可视化界面**：全新Streamlit Web应用，现代化UI设计
- 🚗 **智能拼车优化**：同城多地址自动合并，显著降低配送成本
- ⏰ **动态时效计算**：基于实际路线数据的精准时效预测
- 📊 **详细输出格式**：符合业务需求的完整字段输出
- 🚛 **车辆编号系统**：拼车路线统一编号，便于运输管理
- 📱 **响应式设计**：支持多设备访问，优秀的用户体验
- 🔄 **实时日志监控**：Web界面实时显示系统运行状态

### 🔧 v2.1.0
- 🏪 **经销商清单升级**：支持TXT格式，包含详细地址信息
- 🎯 **多城市分发策略**：单经销商多城市地址分别发货
- 💰 **成本计算优化**：修复温控箱成本计算中的产品映射问题
- 📝 **增强日志系统**：表情符号标识，更直观的信息展示
- 🔄 **物料号解析**：支持"/"分隔的多产品代码处理

### ⚡ v2.0.0
- 🎯 **单城市直达模式**：简化为点对点运输，提高计算效率
- ⏰ **固定时效基础**：72小时基础时效+多经销商额外时间
- 🧮 **算法优化**：取消复杂地理路径规划，专注成本优化
- 📊 **经销商统计优化**：准确计算城市经销商分布
- 🔧 **代码重构**：标准化Python项目结构

### 🌟 v1.0.0
- 🗺️ **多点路径规划**：基础地理位置优化算法
- ⚖️ **双模式对比**：冷链车vs温控箱成本分析
- 📦 **装载量计算**：自动托盘和温控箱规格匹配
- 📋 **配置化设计**：YAML配置文件支持
- 💻 **命令行界面**：基础CLI功能

## 📄 许可证

本项目采用 **MIT 许可证** - 详见 [LICENSE](LICENSE) 文件。

## 🤝 贡献指南

欢迎各种形式的贡献！我们特别欢迎以下类型的贡献：

### 🐛 Bug报告
- 使用GitHub Issues提交bug
- 详细描述问题复现步骤
- 附上相关日志和错误信息

### ✨ 功能请求
- 提交功能需求和使用场景
- 详细说明期望的功能表现
- 考虑向后兼容性

### 💻 代码贡献
1. **Fork 本项目**
2. **创建功能分支** (`git checkout -b feature/amazing-feature`)
3. **编写代码和测试** (确保测试覆盖率)
4. **提交更改** (`git commit -m 'Add amazing feature'`)
5. **推送分支** (`git push origin feature/amazing-feature`)
6. **创建 Pull Request**

### 📚 文档贡献
- 改进现有文档
- 添加使用示例
- 翻译文档内容
- 录制使用教程

## 🆘 技术支持

### 🔍 获取帮助
- 📋 **GitHub Issues**：[项目Issues页面](https://github.com/transport-optimizer/issues)
- 📖 **文档**：查看详细的使用文档和API参考
- 💬 **讨论区**：[GitHub Discussions](https://github.com/transport-optimizer/discussions)
- 📧 **邮件支持**：technical-support@transport-optimizer.com

### 🏆 社区
- ⭐ **Star本项目**：关注项目更新
- 👀 **Watch项目**：获取最新发布通知
- 🔀 **Fork项目**：创建自己的定制版本
- 📢 **分享项目**：帮助更多人了解这个工具

---

<div align="center">

### 🚛 Transport Optimizer

**专业的药品配送优化解决方案**

[![GitHub stars](https://img.shields.io/github/stars/transport-optimizer/transport-optimizer.svg?style=social&label=Star)](https://github.com/transport-optimizer/transport-optimizer)
[![GitHub forks](https://img.shields.io/github/forks/transport-optimizer/transport-optimizer.svg?style=social&label=Fork)](https://github.com/transport-optimizer/transport-optimizer)

📝 **注意**：本项目专为药品冷链配送优化设计，请根据实际业务需求调整配置参数。

🎯 **目标**：通过智能算法优化，为药品配送行业提供成本最优、时效保障的运输解决方案。

</div>
