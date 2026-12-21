# P1 工作区与双入口验收

本阶段从 [P0 临床基线](p0-clinical.md) 的本地提交 `32241e0` 迁移。保留临床 Python 包名、领域算法、模板、API、SQLite 路径与备份方式。商业化仅有独立前端和健康检查。实际业务规则见[商业化规划](../business-rules/commercial-planning.md)。

## 可访问范围

| 入口 | 本机访问路径 | 已验证行为 |
| --- | --- | --- |
| [门户截图](p1/portal.png) | / | 两个工作台入口、临床主数据快捷入口、更新日志 |
| 临床 | /clinical/ | 进入发运配置。旧书签保留查询串和哈希，核对、测算、预览、人工调整、确认与导出依旧由临床应用处理 |
| [商业化截图](p1/commercial.png) | /commercial/ | 展示整外箱与同省三点拼车的示意，可返回门户，不读取订单或调用临床 API |

P1 默认本机端口为 18765，开发入口为 5173。商业化健康检查单独启动时使用独立端口。统一发布 8501、应用 API 前缀和独立容器属于 [P2](dual-workbench.md#p2-单端口验收)。P1 的商业化预览不要求商业化后端运行。

## 工作区命令

在仓库根目录执行 uv。web/ 保留前端命令入口，npm 从上级目录识别工作区和唯一的 package-lock.json。

```bash
uv sync --locked --extra dev
(cd web && npm ci && npm run build)
uv run alds
```

按需单独运行下列命令。各前端的独立构建写入对应 dist。完整构建还会组装 web/dist 供本机服务使用。两个后端可分别用 uv build 构建 wheel。

```bash
(cd web && npm run build:portal)
(cd web && npm run build:clinical)
(cd web && npm run build:commercial)
uv build --package alds --wheel
uv build --package alds-commercial --wheel
uv run uvicorn commercial.application:create_app --factory --host 127.0.0.1 --port 18766
```

临床单元测试迁到 apps/clinical/tests，根目录保留 tests/api、tests/ops、合成夹具和总入口。web/e2e 负责跨应用浏览器验证。工作区脚本按应用导出 OpenAPI 和 TypeScript，检查模式不写入生成文件。

## 实测结果

| 检查 | 结果 |
| --- | --- |
| `uv run pytest tests/api/test_full_flow.py` | 迁移前后均通过。64 行、50 票，初始合计 19782.96 元，调整后 20089.86 元 |
| `uv run python tests/run_all.py` | 434 项 pytest、64 项 Vitest 通过。格式、静态检查、类型、三份前端构建及两套 API 契约均通过 |
| `cd web && npm run test:e2e` | 41 项通过。首次运行发现旧报价页链接断言仍使用根路径，已改为精确检查 /clinical/master-data#quotes。新增旧书签及跨工作台返回后的会话检查 |
| 隔离构建 | 两个后端各用一个仅安装自身依赖的虚拟环境，验证另一应用不可导入，两个 FastAPI 实例均可创建，两个 wheel 构建通过 |
| 输入与规则 | 依据 P0 文件指纹按新路径逐一比对，4 份合成输入和 2 份临床契约一致。临床 domain、application、adapters、api 下的 76 个文件内容未变 |
| 手工路径复核 | Chromium 检查开发与生产构建的双入口、临床主数据深链接、移动端商业化页面。375 像素视口无水平溢出 |

P0 指纹记录原路径，不能直接对迁移后的目录执行旧清单。锁文件因工作区成员变化重新生成。临床计算和导出基线继续由 tests/api/test_full_flow.py 保护。P0 已记录的 Starlette 弃用和前端大分块提示仍存在。

## 回退与部署

P1 没有数据库迁移。回退时使用 P0 版本的应用、锁文件和旧版前端构建，保留原卷映射。重启前导出会话内尚未保存的结果。构建时显式使用 compose.yaml，避免叠加本机仅有商业化挂载定义的 compose.override.yaml。未替换正在运行的服务或数据卷。

本机已有临床容器使用 alds:local，镜像 ID 前缀 d0f77b27ce60，挂载 alds_alds-data 到 /var/lib/alds。首次构建遇到本机 python:3.12-slim 缺少 ARM64 层，补齐后以独立标签成功构建 P1 单容器镜像（528a692cb736）。在不挂载业务卷、不发布端口的隔离容器内检查首页、两个工作台、静态资源、旧链接和示例计算，得到 50 票及 19782.96 元，与 P0 一致。测试容器已退出。Windows 打包路径已更新，未在 Windows 实机验证。
