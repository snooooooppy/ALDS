# 临床冷链箱型智能推荐工具 · 可运行原型

本目录是「先实现功能、跑测试数据验证可用性」的交付物。全部为**模拟测试数据**，不是真实报价、不是真实订单，不代表任何供应商的实际价格。真实数据请让供应商按《统一报价模板》重报后替换。

## 架构与目录

代码已整理为 `alds/` 分层包，依赖方向单向：`interface → application → adapters → domain`，`infra` 被各层复用。分层、冻结内核边界、兼容垫片与测试基建见 [`ARCHITECTURE.md`](ARCHITECTURE.md)。

```text
prototype/
  workbench.py          兼容入口（薄壳）→ alds.interface.cli
  alds/                 分层包（domain / adapters / application / interface / infra / compat）
  static/               前端：index.html + app.js + styles.css
  boxrec.py             冻结领域内核（字节不可改）
  volume_sim.py         冻结领域内核（字节不可改）
  run_volume_sim.py     冻结领域内核（字节不可改）
  common.py             兼容垫片（冻结内核依赖）→ alds.infra.tables
  workbench_data.py     兼容垫片（冻结内核依赖）→ alds.adapters.order_data
  data/                 22 个模拟业务数据文件（冻结基线）
  templates/            业务模板（报价 / 箱型 / 产品体积 / 适配矩阵 / 订单）
  *_空白.csv / *_空白.xlsx   通道 S 空白模板
  模板字段说明*.md      业务字段说明
  qa_harness.py/.js     测试共享基建
  qa_arch_check.py      分层依赖守卫
  qa_v6/v7/v8_*.py/.js  当前验收脚本
  启动工作台.bat        Windows 双击启动
```

## 如何运行

需要 Python 3.9+。工作台与主回归链路**零第三方依赖**；`openpyxl` 为可选增强（仅 `qa_v6_http.py` 实读 xlsx 时需要）。

```bash
# 工作台（推荐日常使用，支持上传真实数据）
python workbench.py                # 启动并自动打开浏览器
python workbench.py --no-browser   # 仅启动服务

# 基线链路（通道 S）
python make_data.py                # 生成统一报价模板 + 模拟测试数据
python run_demo.py                 # 主流程 + 35 条断言
python verify_extensibility.py     # 验证「新增供应商无需改代码」

# 体积 / 装箱模拟链路
python make_volume_data.py
python run_volume_sim.py
```

服务只监听 `127.0.0.1`，默认端口 18765（被占用自动顺延），访问地址以控制台打印为准。

## 工作台四步流程

**数据准备 → 参数设置 → 模拟结果 → 校验与导出**

- 支持供应商报价 / 箱型规格 / 产品体积主数据 / 产品&箱型适配矩阵四类配套数据上传，含表头校验与模板下载。
- 结果页支持逐温区段调整箱型与数量、多供应商并列比价、人工指定与留痕。
- 导出「模拟结果」与「预约单」两类 Excel。

## 核心口径

| 决策 | 落地要点 |
|---|---|
| 按具名箱型建模 | 箱型体积档映射缺失时不出金额、不进预约单 |
| 温区严禁混装（法规硬性） | `zone_id` 为不可关闭分组键，跨温区合并直接抛异常 |
| 起点默认苏州、逐票可改 | `origin_source` 留痕，缺线路走人工补录费率并进快照 |
| 多供应商并列比价 | 每票对全部供应商各出整票方案，推荐最低价，支持人工选定；一票不拆供应商 |

## 验证

```bash
python qa_arch_check.py            # 分层依赖守卫
python qa_v6_check.py              # 后端 v6 断言
python qa_v7_check.py              # 后端 v7 断言
python qa_v8_check.py              # 后端 v8 断言
python qa_v7_http.py               # HTTP 端到端
python qa_v8_http.py               # HTTP 端到端
node qa_v6_front.js                # 前端函数级
node qa_v7_front.js
node qa_v8_front.js
node qa_v8_batch.js
```

冻结三文件 sha256 与 `data/**` 由各套件首部断言锁定；`qa_v6_check`/`qa_v7_check`
含历史快照与 mtime 检查，在本机离线 checkout 下可能出现已知红，不代表业务回归。

## 已知限制

1. 真实容量矩阵、单件体积、箱型↔体积档映射仍为模拟值，须由项目方与供应商提供。
2. 分项费用已登记但不纳入总运费；正式报价的生效日期、版本、币种待启用。
3. 重量字段、每边 fit、真 3D 摆放本期不做。
4. 免安装 exe 未签名；PyInstaller 打包需随资源带上 `static/`、`data/`、`templates/`。
