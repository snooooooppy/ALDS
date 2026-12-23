# 测试总览

临床及通用测试由两个分支共用。`tests/integration/` 和 `web/e2e/integration/` 存放各分支的商业化接入与门户测试。`tests/api/docker_check.py` 通过分支各自的网关运行同一套临床验收。详见[并行开发与同步](../docs/migration/clinical-sync.md)。

## 目录

| 路径 | 内容 |
|---|---|
| `tests/test_workspace.py` | 跨应用导入及工作区包依赖检查 |
| `tests/integration/test_streamlit.py` | 本地 Streamlit 的进程、就绪探测、门户跳转 |
| `tests/test_spreadsheet.py` | 共享表格读写、工作表格式和公式防护 |
| `tests/api/` | HTTP 接口：健康/会话安全、数据集导入、订单导入与编辑、模拟/调整/批量、提交与导出、契约、示例数据、全流程 |
| `apps/clinical/tests/application/` | 应用服务：内置示例数据种子 |
| `apps/clinical/tests/adapters/` | 表格适配器：CSV/XLSX 读取、35 列订单解析 |
| `apps/clinical/tests/domain/` | 临床领域规则、计价、装箱和迁移回归 |
| `tests/ops/` | SQLite 备份/恢复 |
| `apps/clinical/tests/shared/` | Decimal 金额工具 |
| `tests/regression/` | [冻结原型的历史验收结果](regression/README.md) |
| `tests/fixtures/` | 订单接口测试用 CSV（35 列） |

## 执行

在仓库根目录执行。首次运行前使用 `uv sync --extra dev --locked` 和 `(cd web && npm ci)` 安装依赖。浏览器测试另需 `(cd web && npx playwright install chromium)`。

```bash
# 后端全部
uv run pytest

# 仅接口
uv run pytest tests/api -q

# 前端
(cd web && npm test)

# 后端及前端质量检查，不含浏览器和 Docker 验收
uv run python tests/run_all.py

# 按业务复跑回归用例
uv run pytest apps/clinical/tests/domain tests/integration/test_streamlit.py

# 浏览器端到端测试（单独运行）
(cd web && npm run test:e2e)
```

## 离线镜像验收

在本机 Docker 中准备好[离线包](../packaging/offline/README.md)的三个 `offline-uat-p8` 镜像，确认本机回环端口 8501 空闲，再运行以下命令。

```bash
uv run pytest tests/api/docker_check.py
# 使用更新后的网关与临床镜像，测试临时证书仅供本次客户端信任
uv run pytest tests/integration/docker_https_check.py
# 需已安装 Playwright Chromium，在 8501 空闲时串行运行。逐项日志含毫秒原始值
uv run pytest -s tests/integration/docker_overlap_check.py
# 事先将旧包临床镜像另标为 rollback，再加载新版。使用三个独立临时卷。
ALDS_ROLLBACK_IMAGE=alds-clinical:rollback uv run pytest tests/integration/docker_rollback_check.py
```

该测试独立于默认 pytest。它使用随机 Compose 项目、合成账号和临时卷，验证门户、深链接、网关转发和 Streamlit 健康接口，再停止该项目的商业化容器，验证临床仍可模拟、调整、提交和导出。结束时清理本次项目和卷。离线包安装、新旧卷隔离及浏览器登录仍需按[发布清单](../docs/delivery/release-checklist.md)复核。

## 个人工作区性能回放

在仓库根目录运行，使用独立临时库、内置模拟报价和真实执行器。输出目录须为新路径，按轮保存完整结果。每组首轮预热，随后计算 5 次中位数。计时从提交到服务端写入完成，另列读取时延。RSS 按操作系统原生单位输出。

```bash
uv run --frozen python -u -m scripts.benchmark_personal dist/replay > replay.log
uv run --frozen python -u -m scripts.benchmark_personal dist/extended --extended > extended.log
```

标准组为 50、变数量 300 和 100 票，末次确认 70 票并继续 30 票。扩展组为 100 个不同物料及 300 票双温区，其中 30 票缺少资料。两组都备份至空目录并验证恢复。耗时和业务判据见[验收记录](../docs/multi-user/release.md)。

## 说明

- `tests/conftest.py` 提供带会话令牌的 `client` fixture；每次测试使用独立空库，示例数据由示例接口显式加载。
- 示例数据位于 `apps/clinical/backend/src/alds/resources/samples/`，点击「载入示例」时在独立内存库中加载，退出后恢复原数据。
- 全流程用例 `tests/api/test_full_flow.py` 覆盖：示例数据 → 载入订单 → 模拟 → 单票保存 → 校验 → 提交 → 两类 Excel → 保存后撤销提交。
