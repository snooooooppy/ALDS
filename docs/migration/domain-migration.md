# 领域算法迁移（批次 03）

## 迁移映射

| 冻结原型 | 正式领域层 | 说明 |
|---|---|---|
| `prototype/boxrec.py` | `src/alds/domain/engine.py` | 温区/城市归一、发运单元、选箱、费率索引、计价、比价、发运单、快照 |
| `prototype/volume_sim.py` | `src/alds/domain/packing.py` | 产品体积、箱型几何、有效容积、体积前置过滤、装箱、容量交叉校验 |
| `prototype/v5_schema.py` | `src/alds/domain/schema.py` | 四类中文列契约、35 列订单、α/T、Backup 拆列、异常中文 |
| `prototype/workbench_cost.py` | `src/alds/domain/costs.py` | 三成本汇总、红级/人工放行判定 |
| `prototype/v5_adapter.py` | `src/alds/domain/adjustments.py` | α 注入、几何推导、单票重算、人工指定/人工单价、异常行 |

`engine` / `packing` / `schema` / `costs` / `adjustments` 在迁移阶段**只改 import 与格式化**，函数与常量定义保持不变。原型目录下的冻结文件未做任何修改。

## 分层门面

为对齐目标目录结构，新增只做重导出的门面模块，调用方优先依赖这些名字：

- `domain/models.py`：规则配置与结果数据类
- `domain/temperature.py`：温区、城市、发运单元
- `domain/pricing.py`：费率索引、计价、人工改价
- `domain/comparison.py`：多供应商比价、发运单、快照
- `domain/capacity.py`：选箱、体积推导、装箱
- `domain/errors.py`：`Issue`、`CrossZoneMergeForbidden`、`RecalcRejected`

## 等价性证明

`tests/domain/` 分三层锁定：

1. **AST 等价**（`test_ported_equivalence.py`）：逐文件比较顶层函数、类与常量的 AST；当前应用对订单表头和有效容积比较有两处明确差异，其他定义仍与冻结原型保持一致。
2. **逐输入对照**（`test_domain_parity.py`）：选箱/组合、温区、城市、订单键、Backup 拆列、α 校验、体积/几何索引新旧结果逐字段相等。
3. **端到端等价**（`test_end_to_end_parity.py`）：把原型五个模块替换为指向 `alds.domain` 的 shim，重跑 `run_demo`、`run_volume_sim` 与 `workbench.selftest()`，比较批次快照 sha256、29 条主断言、Backup 7 条、demo 35 条、扩展性 5 条及 v6/v7 自证结果。

## 暂缓项（按方案顺序）

- 命名收紧与函数拆分：等等价测试稳定后再做，避免与口径调整同批。
- 类型收紧：迁移模块暂由 mypy 覆盖规则跳过（`pyproject.toml` 有注释）；拆分时逐模块补齐注解并移除豁免。
- Ruff 的 `E501/E741` 等历史风格豁免同样只作用于迁移模块。
