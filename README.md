# ALDS · 物流智能决策工作台

**开发与商业化验收** · 工作树 `ALDS-Dev`，分支 `dev`。临床改动先在 `uat` 验证，再逐项同步到 `dev`。

[并行开发、临床差异检查与独立发版](docs/migration/clinical-sync.md) · 在仓库根目录运行 `python3 scripts/clinical_sync.py check`。

[统一首页](http://127.0.0.1:8501/)提供两个入口。[临床工作台](http://127.0.0.1:8501/clinical/)支持订单导入、温区装箱、多供应商比价、人工调整、校验和导出。[商业化工作台](http://127.0.0.1:8501/commercial/)支持[主数据、订单复核和发运批次](docs/migration/p5-commercial.md)。可直接点击[载入示例](docs/migration/p6-trucks.md#一键载入示例)体验四种场景。确认批次后可[生成冷链车方案](docs/migration/p6-trucks.md)，查看逐车费用和实际装车图，也可[整批比较冷链车与独立零担温控箱](docs/migration/p7-comparison.md)。通过[调度与仓库复核](docs/migration/p8-delivery.md)保存方案版本并分承运商导出。[3D 装车示例](docs/migration/p4-packing.md)仍可独立使用。

[商业化首轮验收](docs/acceptance/commercial-uat-01.md)的汇总箱数修复已发布至 [8501 商业化工作台](http://127.0.0.1:8501/commercial/)。演练请使用「载入示例」。

仓库开发和测试使用合成订单与模拟报价。查看[临床产品总览](docs/product-guide.md)、[商业化规则](docs/business-rules/commercial-planning.md)与[双工作台架构](docs/architecture/dual-workbench.md)。

[P3 共享组件与表格](docs/migration/p3-workbench.md)已接入两个工作台。[P2 部署与恢复](docs/migration/p2-docker.md)使用独立应用镜像和数据卷。Docker 默认入口为 `127.0.0.1:8501`，本机开发启动器仍使用 `127.0.0.1:18765`。

## 目录

| 路径 | 说明 |
|---|---|
| `apps/portal/` | 独立 React 门户 |
| `apps/clinical/` | 临床 backend、web 和单元测试，保留 Python 包名 alds |
| `apps/commercial/` | 商业化 backend、web 和单元测试 |
| `packages/frontend/` | 工作台框架、筛选表格、导入预览与更新日志 |
| `packages/python/packing/`、`packages/frontend/packing/` | 几何校验、求解器和三维查看器 |
| `packages/python/spreadsheet/` | 表格读取、工作簿输出和文本保护 |
| `web/` | 开发服务器、构建组装和 Playwright 测试 |
| `tests/` | 接口及恢复测试、工作区检查、夹具和总测试入口 |
| `docs/` | 业务规则、数据契约、迁移与验收文档 |
| `outputs/` | [商业化验收资料与离线模板](outputs/README.md) |
| `scripts/` | 初始化数据生成、模拟性能测试和 OpenAPI 导出 |

## Docker 部署

在仓库根目录执行。首次构建需联网下载依赖。已有部署请先运行 `docker compose ls` 查看当前文件组合，更新时沿用原组合。**已启用扫描件识别的环境仅用基础配置重建商业化服务会关闭 OCR。**

| 场景 | Compose 文件 | 用途 |
|---|---|---|
| 日常部署 | [compose.yaml](compose.yaml) | 网关、临床和商业化，默认端口 8501，PDF 只读取文字层 |
| 日常部署启用 OCR | 基础配置叠加 [compose.ocr-live.yaml](compose.ocr-live.yaml)，加 `--profile ocr` | 商业化正式工作区支持扫描件复核，沿用日常数据卷 |
| 商业化页面验收 | 单独使用 [compose.uat.yaml](compose.uat.yaml) | 独立网关和商业化数据卷，本机端口 18509 |
| OCR 隔离验收 | 单独使用 [compose.ocr-uat.yaml](compose.ocr-uat.yaml) | 临时示例环境，无宿主机端口，可测试识别引擎 |

各环境的启动、检查与停止命令见[部署手册](docs/migration/p2-docker.md#选择部署配置)。以下为**基础配置**的启动示例。

```bash
docker compose -f compose.yaml up -d --build --wait
docker compose -f compose.yaml ps
```

打开[统一首页](http://127.0.0.1:8501/)。只有网关发布端口。临床和商业化可以单独更新，例如 `docker compose -f compose.yaml up -d --build --wait commercial`。停服使用 `docker compose -f compose.yaml down`，保留数据卷。重启临床前先导出当前订单和模拟结果。

**首次部署使用新卷与按箱型计价的初始模板。** 旧版按体积区间计价的数据库不自动迁移。内网地址、端口覆盖、缺少 Buildx 的构建方法、备份和恢复见[部署手册](docs/migration/p2-docker.md)。

## 快速开始（开发）

```bash
uv sync --extra dev
npm ci && npm run build
uv run alds                      # 启动本机工作台，默认 127.0.0.1:18765
```

开发双工作台时，保持临床启动器运行，另开两个终端分别启动商业化后端和前端。通过 [5173 开发入口](http://127.0.0.1:5173/) 访问。18765 仅提供临床 API 和构建后的静态页面。

```bash
uv run uvicorn commercial.application:create_app --factory --host 127.0.0.1 --port 18766
```

```bash
npm run dev                      # 5173 统一开发入口，另使用本机 5174 和 5175，/api 代理到 18765
```

本地开发将根目录 `.env.example` 复制为 `.env` 即可。从仓库任意子目录启动都会读取**根目录的 `.env`**（当前目录另有 `.env` 时优先使用当前目录）；打包版读取可执行文件旁的 `.env`。`.env` 中的相对 `ALDS_DATA_DIR` 按 `.env` 所在目录解析；系统环境变量中的相对路径按当前目录解析。命令行参数优先于系统环境变量，系统环境变量优先于文件配置。Vite 使用根目录的 `ALDS_PORT`，如端口被占用，请为前后端指定同一可用端口并重启。

开发时 API 文档见 `http://127.0.0.1:18765/docs`；打包版关闭调试与文档路由。

## 测试

在仓库根目录运行。第一条命令包含后端检查、前端静态检查、单元测试、构建和 API 契约检查。浏览器测试单独执行，分项命令见[测试说明](tests/README.md)。

```bash
uv run python tests/run_all.py
npm run test:e2e
```

## 临床四步流程

**数据准备 → 参数设置 → 模拟结果 → 校验与导出**

- 在「调度员 → 主数据维护」维护产品（6 列）、箱型规格（6 列）、供应商报价（7 列）和运输温区字典。支持增量导入、差异确认、在线编辑与操作日志。详见[主数据契约](docs/data-contracts/dataset-contracts.md)。
- 新工作区从 `docs/template` 载入 232 个产品、15 条箱型规格和 5,345 条报价。其中 209 个产品、15 条箱型规格和 2,280 条报价可用于测算。详见[初始化核对清单](docs/data-contracts/主数据初始化核对清单.csv)。
- [推荐策略与性能实测](docs/business-rules/business-review.md) 只按成本优先推荐。单箱和多箱方案一起比价，每票由一家供应商承运。默认启用三维强校验。
- [三维装箱与主数据](docs/packing3d.md) 使用 [Packvium 1.13.0](https://pypi.org/project/packvium/1.13.0/) 在本地完成选箱、分箱、旋转和摆放。所有模式共用同一引擎，在「3D 预览 → 校验明细」查看实际版本。点击「载入示例」可在独立的临时环境中测试 50 票订单。
- 订单：35 列在线编辑、列显隐；仅保留在本次运行中。
- 结果支持分温区改箱、切换供应商和调整单价。按执行箱单逐票对照竞价池内最低备选价和全库有效整票合同均价，分别汇总本轮竞价节省和较市场基准节省。
- 导出：提交方案后从同一已保存快照生成模拟结果（5 sheet）与预约单（单表 14 列），带公式注入防护。

## 核心不变式

1. 数据导入先全部校验，再事务写入；失败保留旧版本。
2. 模拟会话冻结数据集版本、参数与订单；数据或参数变化使结果过期。
3. 每票独立 `revision`；预览零写入，保存后才更新权威状态。
4. 金额用 `Decimal`，API 传输定点字符串；前端不参与金额运算。
5. 温区禁止混装；一票只选一家供应商。
6. 未提交、已过期或校验失败的方案不能导出；任何保存都会撤销提交。

## 本地数据

```text
%LOCALAPPDATA%/ALDS/     # 非 Windows 为 ~/.local/share/alds
├── data/alds.db
├── backups/
├── logs/
└── temp/
```

备份/恢复：`alds-backup`、`alds-backup --restore <文件>`。

## 交付

当前交付渠道为 Docker。[Windows 打包脚本和许可证](packaging/windows/README.md)保留用于历史版本核查，免安装包已停止发布。

## 文档索引

[测试入口与覆盖范围](tests/README.md)列出日常检查命令。[v1.0 基线](docs/v1.0-baseline.md)和 [12 月需求档案](docs/requirements-archived/)保留历史规则及评审依据。当前规则见下方业务文档。

- [架构](docs/architecture/persistence.md) · [前端页面](docs/architecture/frontend-pages.md)
- [领域规则](docs/business-rules/simulation-and-manual-adjustment.md)
- [数据契约](docs/data-contracts/dataset-contracts.md) · [API 契约](docs/data-contracts/api-contracts.md)
- [领域迁移](docs/migration/domain-migration.md)
- [导出说明](docs/delivery/export-spec.md) · [安全](docs/delivery/security.md) · [发布清单](docs/delivery/release-checklist.md)
