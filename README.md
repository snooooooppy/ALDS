# ALDS · 临床冷链箱型智能推荐工作台

面向内部业务人员的 Windows 单机离线工作台：导入报价、箱型、产品尺寸与当次订单，按温区逐段推荐箱型、多供应商并列比价、支持人工调整，最后校验并导出模拟结果与预约单。

> 仓库内全部为模拟测试数据，不代表任何真实报价、订单或供应商价格。

查看 [ALDS 产品功能总览](docs/product-guide.md)，或下载 [PDF 版](docs/ALDS-product-guide.pdf)。

双工作台重构已进入 [P0 临床基线](docs/migration/p0-clinical.md)。按[架构设计](docs/architecture/dual-workbench.md)和[迁移计划](docs/migration/dual-workbench.md)，P2 将由网关统一发布 `8501`，首页、临床、商业化分别使用 `/`、`/clinical/`、`/commercial/`。当前运行方式和默认端口仍为下文的单应用配置。

## 目录

| 路径 | 说明 |
|---|---|
| `src/alds/` | 后端：`domain`（纯算法）、`application`（用例）、`adapters`（Packvium、表格、SQLite）、`api`（FastAPI）、`bootstrap`（启动/装配）、`ops`（备份） |
| `web/` | React 19 + TypeScript + Vite 前端 |
| `tests/` | pytest 覆盖装箱、业务规则、契约、数据导入、模拟/调整/导出、安全 |
| `docs/` | 架构、业务规则、数据契约、迁移与交付文档 |
| `packaging/windows/` | PyInstaller 免安装打包与 Windows CI |

## Docker 快速部署（本机）

在仓库根目录执行以下命令，首次构建需联网下载依赖。

```bash
docker compose up -d --build --wait
```

打开 [ALDS 工作台](http://127.0.0.1:18765/)。端口占用时，在根目录 `.env` 中设置 `ALDS_PORT=18766` 后重新执行，访问对应端口。若 Docker 缺少 Buildx 且支持传统构建器，可改用以下命令。

```bash
DOCKER_BUILDKIT=0 docker build -t alds:local .
docker compose up -d --no-build --wait
```

- 容器内由一个进程托管前端和 API，宿主机只绑定 `127.0.0.1`。应用无账号鉴权，请勿直接暴露到公网。
- 命名卷 `alds-data` 挂载到 `/var/lib/alds`，保存数据库、备份和日志。首次启动从内置的业务模板快照初始化主数据，开发数据库与容器数据相互独立。
- 更新前先导出需要保留的订单与模拟结果，重启会清空本次会话。重新执行构建启动命令即可更新。容器配置了自动重启，需停服时使用 `docker compose down`，不要加 `-v`，以免删除数据卷。

```bash
docker compose ps
docker compose logs --tail 100 alds
docker compose exec alds python -c 'from alds.ops.backup import main; main()'
docker compose cp alds:/var/lib/alds/backups ./alds-backups
```

## 快速开始（开发）

```bash
uv sync --extra dev
uv run alds                      # 启动本机工作台，默认 127.0.0.1:18765
```

前端开发：

```bash
cd web
npm ci
npm run dev                      # 5173，/api 代理到 18765
```

生产构建（由 FastAPI 同源托管 `web/dist`）：

```bash
cd web && npm run build
```

本地开发将根目录 `.env.example` 复制为 `.env` 即可。从仓库任意子目录启动都会读取**根目录的 `.env`**（当前目录另有 `.env` 时优先使用当前目录）；打包版读取可执行文件旁的 `.env`。`.env` 中的相对 `ALDS_DATA_DIR` 按 `.env` 所在目录解析；系统环境变量中的相对路径按当前目录解析。命令行参数优先于系统环境变量，系统环境变量优先于文件配置。Vite 使用根目录的 `ALDS_PORT`，如端口被占用，请为前后端指定同一可用端口并重启。

开发时 API 文档见 `http://127.0.0.1:18765/docs`；打包版关闭调试与文档路由。

## 测试

```bash
uv run ruff format --check src tests
uv run ruff check src tests
uv run mypy src/alds
uv run pytest

cd web
npm run format:check
npm run lint
npm run typecheck
npm test
npm run build
npm run api:check
```

## 四步流程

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

## 打包

见 [`packaging/windows/README.md`](packaging/windows/README.md) 与 [`docs/delivery/windows-packaging.md`](docs/delivery/windows-packaging.md)。PyInstaller 必须在 Windows 上执行，CI 会在 `windows-latest` 生成免安装 zip、SHA-256 与第三方依赖清单。

## 文档索引

- [架构](docs/architecture/persistence.md) · [前端页面](docs/architecture/frontend-pages.md)
- [领域规则](docs/business-rules/simulation-and-manual-adjustment.md)
- [数据契约](docs/data-contracts/dataset-contracts.md) · [API 契约](docs/data-contracts/api-contracts.md)
- [领域迁移](docs/migration/domain-migration.md)
- [导出说明](docs/delivery/export-spec.md) · [安全](docs/delivery/security.md) · [发布清单](docs/delivery/release-checklist.md)
