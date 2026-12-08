# ALDS · 临床冷链发运工作台

服务端部署、团队共享批次、具名账号登录的冷链发运工作台。流程：**数据准备 → 参数设置 → 模拟结果 → 校验与导出**。

- 一次模拟绑定订单、报价、主数据、参数与规则版本；
- 每次人工修改生成不可变修订，页面、成本汇总与两类 Excel 读同一修订；
- 换报价、重启或重新导出，历史批次仍可按原修订复核；
- 人工修改可追溯到具体账号。

## 目录

| 路径 | 说明 |
|---|---|
| `src/alds/` | 后端：`domain`（纯计算）、`application`（用例）、`adapters`（表格/持久化）、`web`（FastAPI）、`ops`（备份） |
| `web/` | React + TypeScript 前端（Vite） |
| `tests/` | pytest（领域、接口、适配器、备份）；`tests/fixtures` 为业务数据夹具 |
| `deploy/` | systemd、nginx、备份与恢复演练 |
| `docs/` | 数据契约、领域规则、架构说明 |
| `prototype/` | 旧原型，仅作规则参照，新系统不引用 |

## 快速开始（开发）

```bash
uv sync --extra dev
uv run alembic upgrade head
uv run alds-admin create-admin --username admin
uv run uvicorn alds.web.main:app --host 127.0.0.1 --port 8000
```

前端开发：

```bash
cd web
npm ci
npm run dev        # 5173，/api 代理到 8000
```

生产构建（由 FastAPI 直接托管 `web/dist`）：

```bash
cd web && npm run build
```

## 测试

```bash
uv run pytest                 # 领域、API、适配器、备份
cd web && npm test            # Vitest
cd web && npm run build       # TypeScript + 生产构建
```

## 核心不变式

1. **批次冻结解析后的输入**，计算路径不读文件；后续上传只影响新批次。
2. **修订存整份结果快照**；导出从快照渲染，同一修订重复导出字节一致。
3. **逐票版本 CAS** + 幂等键；同票并发只有一次成功。
4. **金额整数分**；每段 `(单价 × 箱数).quantize(0.01)` 后转分，段求和；不先求和再舍入。
5. **温区不可混装**；一票只选一家供应商。

## 部署

见 [`deploy/README.md`](deploy/README.md)：systemd、nginx TLS、每日在线备份、恢复演练。

## 数据说明

仓库内全部为**模拟测试数据**，不是真实报价、订单或供应商价格。真实数据请按模板重报后导入；试点前由业务方确认容量、体积档映射与费用口径。
