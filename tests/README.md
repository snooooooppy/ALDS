# 测试总览

## 目录

| 路径 | 内容 |
|---|---|
| `tests/api/` | HTTP 接口：健康/会话安全、数据集导入、订单导入与编辑、模拟/调整/批量、提交与导出、契约、示例数据、全流程 |
| `tests/application/` | 应用服务：内置示例数据种子 |
| `tests/adapters/` | 表格适配器：CSV/XLSX 读取、35/34 列订单解析 |
| `tests/domain/` | 领域算法：与冻结原型的 AST 等价、逐输入对照、端到端 shim 等价 |
| `tests/ops/` | SQLite 备份/恢复 |
| `tests/shared/` | Decimal 金额工具 |
| `tests/regression/` | 原型回归基线脚本与结果 |
| `tests/fixtures/` | 订单接口测试用 CSV（35 列 / 旧 34 列） |

## 执行

```bash
# 后端全部
uv run pytest

# 仅接口
uv run pytest tests/api -q

# 前端
cd web
npm test

# 一键执行全部质量门禁（后端 + 前端）
uv run python tests/run_all.py

# 额外复跑冻结原型回归基线
uv run python tests/run_all.py --with-baseline
```

## 说明

- `tests/conftest.py` 提供带会话令牌的 `client` fixture；除示例/全流程测试外，默认通过 `ALDS_SKIP_SAMPLE_SEED=1` 跳过自动示例种子，保证用例独立。
- 示例数据位于 `src/alds/resources/samples/`，由 `SampleDataSeeder` 在首次启动时写入。
- 全流程用例 `tests/api/test_full_flow.py` 覆盖：示例数据 → 载入订单 → 模拟 → 单票保存 → 校验 → 提交 → 两类 Excel → 保存后撤销提交。
