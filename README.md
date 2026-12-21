# ALDS · 物流智能决策工作台

[统一首页](http://127.0.0.1:18765/)提供两个入口。[临床工作台](http://127.0.0.1:18765/clinical/)支持订单导入、温区装箱、多供应商比价、人工调整、校验和导出。[商业化工作台](http://127.0.0.1:18765/commercial/)目前仅展示规划范围，尚未开放业务操作。

仓库开发和测试使用合成订单与模拟报价。查看[临床产品总览](docs/product-guide.md)、[商业化规则](docs/business-rules/commercial-planning.md)与[双工作台架构](docs/architecture/dual-workbench.md)。

当前处于 [P1 工作区迁移](docs/migration/p1-workspace.md)，本机默认端口仍为 18765。[P2 部署](docs/migration/dual-workbench.md)将由 Nginx 统一发布 8501。

## 目录

| 路径 | 说明 |
|---|---|
| `apps/portal/` | 独立 React 门户 |
| `apps/clinical/` | 临床 backend、web 和单元测试，保留 Python 包名 alds |
| `apps/commercial/` | 商业化 backend、web 和单元测试 |
| `packages/frontend/` | 共享前端包 |
| `web/` | npm 命令入口、开发服务器、构建组装和 Playwright 测试 |
| `tests/` | 接口及恢复测试、工作区检查、夹具和总测试入口 |
| `docs/` | 业务规则、数据契约、迁移与验收文档 |

## Docker 快速部署（本机）

在仓库根目录执行以下命令，首次构建需联网下载依赖。

```bash
docker compose -f compose.yaml up -d --build --wait
```

打开 [ALDS 工作台](http://127.0.0.1:18765/)。端口占用时，在根目录 `.env` 中设置 `ALDS_PORT=18766` 后重新执行，访问对应端口。若 Docker 缺少 Buildx 且支持传统构建器，可改用以下命令。

```bash
DOCKER_BUILDKIT=0 docker build -t alds:local .
docker compose -f compose.yaml up -d --no-build --wait
```

- 容器内由一个进程托管前端和 API，宿主机只绑定 `127.0.0.1`。应用无账号鉴权，请勿直接暴露到公网。
- 命名卷 `alds-data` 挂载到 `/var/lib/alds`，保存数据库、备份和日志。首次启动从内置的业务模板快照初始化主数据，开发数据库与容器数据相互独立。
- 更新前先导出需要保留的订单与模拟结果，重启会清空本次会话。重新执行构建启动命令即可更新。容器配置了自动重启，需停服时使用 `docker compose -f compose.yaml down`，不要加 `-v`，以免删除数据卷。

```bash
docker compose -f compose.yaml ps
docker compose -f compose.yaml logs --tail 100 alds
docker compose -f compose.yaml exec alds python -c 'from alds.ops.backup import main; main()'
docker compose -f compose.yaml cp alds:/var/lib/alds/backups ./alds-backups
```

## 快速开始（开发）

```bash
uv sync --extra dev
(cd web && npm ci && npm run build)
uv run alds                      # 启动本机工作台，默认 127.0.0.1:18765
```

前端开发：

```bash
cd web
npm ci
npm run dev                      # 5173 统一开发入口，另使用本机 5174 和 5175，/api 代理到 18765
```

生产构建（由 FastAPI 同源托管 `web/dist`）：

```bash
cd web && npm run build
```

本地开发将根目录 `.env.example` 复制为 `.env` 即可。从仓库任意子目录启动都会读取**根目录的 `.env`**（当前目录另有 `.env` 时优先使用当前目录）；打包版读取可执行文件旁的 `.env`。`.env` 中的相对 `ALDS_DATA_DIR` 按 `.env` 所在目录解析；系统环境变量中的相对路径按当前目录解析。命令行参数优先于系统环境变量，系统环境变量优先于文件配置。Vite 使用根目录的 `ALDS_PORT`，如端口被占用，请为前后端指定同一可用端口并重启。

开发时 API 文档见 `http://127.0.0.1:18765/docs`；打包版关闭调试与文档路由。

## 测试

```bash
uv run python tests/run_all.py

cd web
npm run format:check
npm run lint
npm run typecheck
npm test
npm run build
npm run api:check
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

## 打包

见 [`packaging/windows/README.md`](packaging/windows/README.md) 与 [`docs/delivery/windows-packaging.md`](docs/delivery/windows-packaging.md)。PyInstaller 必须在 Windows 上执行，CI 会在 `windows-latest` 生成免安装 zip、SHA-256 与第三方依赖清单。

## 文档索引

- [架构](docs/architecture/persistence.md) · [前端页面](docs/architecture/frontend-pages.md)
- [领域规则](docs/business-rules/simulation-and-manual-adjustment.md)
- [数据契约](docs/data-contracts/dataset-contracts.md) · [API 契约](docs/data-contracts/api-contracts.md)
- [领域迁移](docs/migration/domain-migration.md)
- [导出说明](docs/delivery/export-spec.md) · [安全](docs/delivery/security.md) · [发布清单](docs/delivery/release-checklist.md)
