# ALDS · 临床冷链箱型智能推荐工作台

[并行开发、临床差异检查与独立发版](docs/migration/clinical-sync.md) · 在仓库根目录运行 `python3 scripts/clinical_sync.py check`。

面向内部业务人员的临床工作台，支持本机运行和内网离线部署。导入报价、箱型、产品尺寸与当次订单，按温区逐段推荐箱型、多供应商并列比价、支持人工调整，最后校验并导出模拟结果与预约单。

> 仓库内全部为模拟测试数据，不代表任何真实报价、订单或供应商价格。

查看 [ALDS 产品功能总览](docs/product-guide.md)，或下载 [PDF 版](docs/ALDS-product-guide.pdf)。

Ubuntu 24.04 x86_64 服务器请参阅[内网离线部署](packaging/offline/README.md)。办公电脑直接访问 `http://服务器IP:8501/`。离线包包含本机四个测试账号的明文配置，仅限受控内网。在装有 Docker、uv 和 npm 且能联网的构建机上可用 `bash packaging/offline/build.sh` 重新打包。

本地源码和 Docker Compose 都可一次启动两个应用。打开 [智能物流门户](http://127.0.0.1:18765/)，点击「商业化物流智能助手」进入原 Streamlit 登录页。浏览器后退即可返回门户。商业化服务就绪后入口自动启用，等待期间可使用临床工作台。

详见 [P1 迁移记录](docs/migration/uat-clinical-p1.md)。

## 目录

| 路径 | 说明 |
|---|---|
| `apps/clinical/backend/src/alds/` | 后端：`domain`（纯算法）、`application`（用例）、`adapters`（Packvium、表格、SQLite）、`api`（FastAPI）、`bootstrap`（启动/装配）、`ops`（备份） |
| `apps/clinical/web/` | 临床 React 页面和 API 客户端 |
| `apps/portal/` | 双入口门户 |
| `packages/` | 装箱、表格、前端组件等共享包 |
| `web/` | 工作区脚本、浏览器测试和本机构建输出 |
| `commercial-logistics/` | 独立运行的商业化物流智能助手（Streamlit） |
| `tests/` | pytest 覆盖装箱、业务规则、契约、数据导入、模拟/调整/导出、安全 |
| `docs/` | 架构、业务规则、数据契约、迁移与交付文档 |
| `packaging/offline/` | 内网服务器的 Ubuntu 24.04 AMD64 离线交付 |

## Docker 快速部署（本机）

在仓库根目录执行以下命令，首次构建需联网下载依赖。

```bash
docker compose up -d --build --wait
```

在运行 Docker 的电脑上打开门户。默认端口为 `ALDS_PORT=18765` 和 `ALDS_COMMERCIAL_PORT=8501`。如有冲突，在仓库根目录的 `.env` 中修改对应端口，再运行启动命令。若 Docker 缺少 Buildx 且支持传统构建器，可改用以下命令。

```bash
DOCKER_BUILDKIT=0 docker compose up -d --build --wait
```

- `alds` 容器托管门户、临床前端和 API，`commercial` 容器运行商业化应用。两者只绑定宿主机的 `127.0.0.1`。临床应用无账号鉴权，请勿直接暴露到公网。
- 如商业化容器启动失败，可用 `docker compose logs --tail 100 commercial` 排查，单独启动临床服务可用 `docker compose up -d --build --wait alds`。
- 命名卷 `alds-data` 挂载到 `/var/lib/alds`，保存数据库、备份和日志。首次启动从内置的业务模板快照初始化主数据，开发数据库与容器数据相互独立。
- 更新前先导出需要保留的订单与模拟结果，重启会清空本次会话。重新执行构建启动命令即可更新。容器配置了自动重启，需停服时使用 `docker compose down`，不要加 `-v`，以免删除数据卷。

```bash
docker compose ps
docker compose logs --tail 100 alds
docker compose exec alds python -c 'from alds.ops.backup import main; main()'
docker compose cp alds:/var/lib/alds/backups ./alds-backups
```

## 快速开始（开发）

首次使用先准备前端。更新前端后需重新构建 `web/dist`。

```bash
uv sync --extra dev --locked
(cd web && npm ci && npm run build)
uv run alds
```

日常在仓库根目录运行 `uv run alds` 即可。启动器在独立的 uv 环境中运行商业化项目，首次准备依赖需要联网。按 Ctrl+C 或点击「调度员 → 退出应用」会一并关闭本次启动的商业化服务。若商业化端口被占用，修改 `ALDS_COMMERCIAL_PORT` 后重启。

商业化登录使用 `commercial-logistics/user_config.json`。需要容器登录时，可用本机的 `compose.override.yaml` 将该文件只读挂载到商业化容器的 `/app/user_config.json`，通过默认的 `docker compose up` 命令自动加载。两个文件均不纳入 Git，新克隆的仓库不包含本机测试账号。

仓库未附带 `commercial-logistics/input_tables/detailer_config.yaml` 等默认输入文件，执行运输优化前需另行准备路线配置和模拟数据。

需要前端热更新时，在另一个终端运行以下命令。

```bash
cd web
npm run dev                      # 访问 5183 门户，5184 由临床前端使用。可用 ALDS_VITE_PORT 修改起始端口
```

本地开发将根目录 `.env.example` 复制为 `.env` 即可。从仓库任意子目录启动都会读取**根目录的 `.env`**（当前目录另有 `.env` 时优先使用当前目录）；打包版读取可执行文件旁的 `.env`。`.env` 中的相对 `ALDS_DATA_DIR` 按 `.env` 所在目录解析；系统环境变量中的相对路径按当前目录解析。命令行参数优先于系统环境变量，系统环境变量优先于文件配置。Vite 使用根目录的 `ALDS_PORT`，如端口被占用，请为前后端指定同一可用端口并重启。

开发时 API 文档见 `http://127.0.0.1:18765/docs`；打包版关闭调试与文档路由。

## 测试

```bash
uv run python tests/run_all.py
(cd web && npx playwright install chromium && npm run test:e2e)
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

内网交付请按[离线部署指南](packaging/offline/README.md)构建、校验并演练回滚。原工作树中的账号和输入表不会随 Git 工作树创建自动复制。

## 文档索引

- [架构](docs/architecture/persistence.md) · [前端页面](docs/architecture/frontend-pages.md)
- [领域规则](docs/business-rules/simulation-and-manual-adjustment.md)
- [数据契约](docs/data-contracts/dataset-contracts.md) · [API 契约](docs/data-contracts/api-contracts.md)
- [领域迁移](docs/migration/domain-migration.md)
- [导出说明](docs/delivery/export-spec.md) · [安全](docs/delivery/security.md) · [发布清单](docs/delivery/release-checklist.md)
