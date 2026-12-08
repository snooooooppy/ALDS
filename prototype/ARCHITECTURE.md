# 架构说明（重构后）

## 分层

```text
interface  →  application  →  adapters  →  domain
      ↘            ↘             ↘          ↓
                    infra  ←（被所有层依赖）
```

| 层 | 目录 | 职责 | 禁止 |
|---|---|---|---|
| interface | `alds/interface/` | HTTP 路由/处理器/服务器、CLI 启动、状态码映射 | 计价与业务口径 |
| application | `alds/application/` | 用例编排：数据目录、上下文、模拟、订单重算、导出、诊断 | import interface / 旧顶层模块 |
| adapters | `alds/adapters/` | 通道 W 输入输出整形、旧脚本延迟边界 | import application / interface |
| domain | `alds/domain/` | 冻结内核门面、12/8/10/5 列 schema、纯成本计算 | import adapters / application / interface |
| infra | `alds/infra/` | 路径、CSV/XLSX、文件、锁、缓存 | import 任何上层 |

运行 `python qa_arch_check.py` 用 AST 守卫以上依赖方向。

## 冻结内核与 frozen seam

`boxrec.py` / `volume_sim.py` / `run_volume_sim.py` 保留在 `prototype/` 根，内容字节不可改
（QA 以 sha256 校验）。原因：`run_volume_sim.py` 用 `Path(__file__).parent` 定位
`data/`、根目录空白模板与 `output/`，移动会破坏资源解析。

包内统一从 `alds.domain.engine` 取 `B / V / R`。`run_volume_sim` 既有的
`common` / `make_volume_data` / `workbench_data` import 由根名兼容垫片承接，
这是一条**有意保留的 frozen seam**，不要在其他模块复制这种反向依赖。

## 兼容垫片

`common.py`、`v5_schema.py`、`v5_adapter.py`、`workbench_data.py`、
`workbench_cost.py`、`workbench_blocks.py`、`workbench_export.py`、
`workbench_samples.py` 为 3 行 `sys.modules` 别名，指向包内真实模块；
`workbench.py` 是薄壳，经 `alds.compat.workbench_api` 显式转发。

因此：

- `python workbench.py` 与 `启动工作台.bat` 行为不变；
- 旧 QA 的 `import workbench as W` / `import v5_adapter as ADP` 仍然可用；
- 新代码请直接 import `alds.*`，不要新增对垫片的依赖。

## 前端

`static/index.html`（结构）+ `static/app.js`（全局函数）+ `static/styles.css`（样式）。
服务端只做白名单静态路由（`/`、`/app.js`、`/styles.css`），不拼接请求路径。
Node QA 通过 `qa_harness.js::readPage()` 读取前端全文。

PyInstaller 打包时：`alds` 包由 import 自动收集；`static/` 需显式加入 datas，
与 `data/`、根目录空白模板保持同样的 `_MEIPASS` 相对布局。

## 测试

- `qa_harness.py`：`chk` / `b64` / `sha256` / `frontend_text` / `FROZEN_SHA256`。
- `qa_harness.js`：`readApp` / `readPage`。
- 各 `qa_v*.py` / `qa_v*.js` 保留脚本形态与断言逻辑。
- `qa_arch_check.py`：分层依赖守卫。

```bash
python qa_arch_check.py
python run_demo.py && python run_volume_sim.py && python verify_extensibility.py
python qa_v6_check.py && python qa_v7_check.py && python qa_v8_check.py
python qa_v7_http.py && python qa_v8_http.py
node qa_v6_front.js && node qa_v7_front.js && node qa_v8_front.js && node qa_v8_batch.js
```

## 已知技术债（有意不合并）

- 冻结文件内两份 `_canon/_sha`；
- `run_demo` / `run_volume_sim` / `alds.application.workbooks` 的报价加载与比较；
- `channel_w` 与 `boxrec.price_unit` 的计价重复；
- 两个数据生成器的模板常量；
- `common.TEMPLATE_COLUMNS`（通道 S 夹具）与 `alds.domain.schema`（通道 W 真源）。

以上任一合并都必须先建立逐字段 golden 对比，确保 35/35、29/29、5/5 与快照不变。
