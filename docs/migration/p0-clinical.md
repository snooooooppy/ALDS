# P0 临床工作台回归基线

2026-12-21 在 refactor-v2 分支建立。应用源码基准为 `67de26a1ea4d1053d27f85d62c5ff7dc126d9e5f`。本次增加回归断言、恢复演练和测试串行设置。未改业务代码、API、运行端口、部署文件或现有业务数据库。

**结果**　临床应用自动化检查通过。Docker 记录只覆盖静态配置，实际镜像和卷仍需在部署环境核对。下一阶段见[迁移计划](dual-workbench.md)。

## 复跑与结果

环境为 macOS arm64，Python 3.12.13、uv 0.13.15、Node 24.15.0、npm 11.12.1、Playwright 1.66.0。CI 的 Node 版本为 22。使用全新临时数据目录和内置模拟数据。

```bash
export ALDS_DATA_DIR="$(mktemp -d)"
uv run pytest tests/api/test_full_flow.py
uv run python tests/run_all.py
(cd web && npm run test:e2e)
git diff --exit-code -- web/src/services/generated
shasum -a 256 -c docs/migration/p0/inputs.sha256
```

| 验证项 | 首次运行 | 加固后 |
| --- | --- | --- |
| 临床全流程 | 1 通过 | 1 通过，计入 pytest 总数 |
| pytest | 429 通过 | 430 通过，新增应用级恢复演练 |
| Vitest | 14 文件、64 通过 | 14 文件、64 通过 |
| Ruff、mypy、Prettier、ESLint、TypeScript、生产构建、API 契约 | 通过 | 通过 |
| 浏览器端到端 | 5 个 worker，34 通过、6 失败 | 1 个 worker，40 通过，无跳过 |

首次失败位置为 dimensions.spec.ts 第 3 行、packing.spec.ts 第 4 行、result-controls.spec.ts 第 12、41、75、116 行。多个浏览器共用一个测试服务器和活动工作区。失败快照出现“工作区已切换，请重新测算”，等待结果区超时。默认采用串行测试，未放宽业务断言、增加重试或修改运行时会话。该结果不代表支持并发调度员。

现存非阻断警告包括 Starlette TestClient 的 httpx 弃用提示及 Vite 大于 500 kB 的构建分块提示。OpenAPI 含 43 个路径、81 个 schema。生成的 JSON 和 TypeScript 均与基准一致。依赖锁、合成样例、契约、Dockerfile 和 Compose 指纹见[输入清单](p0/inputs.sha256)，迁移后按新路径核对文件内容。

## 业务结果

[全流程测试](../../tests/api/test_full_flow.py)载入内置示例，苏州始发，全部 3 家模拟供应商，alpha 为 0.80。64 个商品行合计 50 票，全部可提交，阻断票数为 0。将 P101 的首段改为 BX130 一箱，预览后保存，P102 金额不变。

| 定点金额（元） | 初次测算 | 保存调整后 |
| --- | ---: | ---: |
| P101 执行价 | 279.00 | 585.90 |
| 执行总价 | 19782.96 | 20089.86 |
| 全库基准均价合计 | 20784.04 | 21122.44 |
| 基准节省 | 1001.08 | 1032.58 |
| 竞价池替代价合计 | 21272.00 | 21602.00 |
| 竞价池差额 | 1489.04 | 1512.14 |

- 提交前导出返回 409。提交后模拟结果的异常内容、执行方案、竞价池比价、全库基准分析、成本汇总分别含 0、50、150、150、6 行数据。逐票金额以 Decimal 汇总并对照接口和工作表。预约单 Sheet1 有 64 个数据行。再次编辑后恢复导出拦截。
- P122 的三家候选均为 BX56 一箱，推荐价 241.80 元。见[示例测试](../../tests/api/test_samples_api.py)。另有[温区与三维校验](../../tests/api/test_packing3d.py)、[报价缺失与精度](../../tests/api/test_quote_eligibility.py)、[分段约束与人工改价](../../tests/api/test_adjustment_constraints.py)。
- 比对业务字段与金额，排除会话 ID、时间戳及 Excel 容器元数据。费用变化时先核对样例、配置、候选与求解状态，不能直接刷新期望值。

## 视觉基线

Chromium，1440 × 900，关闭动态效果。先打开门户，在临床发运配置中载入示例，查看主数据，再进入订单核对并使用默认参数测算，打开首票 3D 预览。门户的商业化入口尚未开放，P1 后这一处允许按设计变化。

| [首页](p0/portal.png) | [示例主数据](p0/master.png) |
| --- | --- |
| ![首页](p0/portal.png) | ![主数据](p0/master.png) |
| [测算结果](p0/results.png) | [三维装箱](p0/packing.png) |
| ![结果](p0/results.png) | ![装箱](p0/packing.png) |

## 恢复演练和部署边界

[应用级恢复测试](../../tests/ops/test_backup.py)在合成库写入偏好，在线备份后改写源库。将备份恢复到独立目录，用新应用实例读取偏好并比对全部主数据，同时验证源库未回退。卷外合成备份已保留在本机 Git 忽略目录 `alds-backups/p0/`，SQLite integrity_check 返回 ok。此演练未读取或恢复任何在用卷。

- `docker compose -f compose.yaml config` 通过。解析项目名为 alds，镜像标签为 alds:local，宿主机 127.0.0.1:18765 映射容器 18765。逻辑卷 alds-data 解析为 alds_alds-data，挂载 /var/lib/alds，数据库相对路径 data/alds.db。
- 本机 Colima 已停止，未验证运行时镜像 ID 和实际卷。默认 `docker compose config` 自动合并本机未跟踪的 compose.override.yaml，其中 commercial 缺少对应的镜像或构建定义，校验失败。该文件未修改。
- P2 切换前在目标环境核对实际项目名、镜像 ID、挂载和覆盖配置，保存卷外备份并在副本演练恢复。避免空卷被当作新库初始化。共享 8501 属于 [P2 验收](dual-workbench.md#p2-单端口验收)。
