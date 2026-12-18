# 领域算法迁移（批次 03）

## 历史迁移映射

| 冻结原型 | 正式领域层 | 说明 |
|---|---|---|
| `prototype/boxrec.py` | `src/alds/domain/engine.py` | 温区/城市归一、发运单元、费率索引、计价、比价、发运单、快照 |
| `prototype/volume_sim.py` | `src/alds/domain/packing.py` | 产品体积、箱型几何、有效容积、容量交叉校验 |
| `prototype/v5_schema.py` | `src/alds/domain/schema.py` | 四类中文列契约、35 列订单、α/T、Backup 拆列、异常中文 |
| `prototype/workbench_cost.py` | `src/alds/domain/costs.py` | 三成本汇总、红级/人工放行判定 |
| `prototype/v5_adapter.py` | `src/alds/domain/adjustments.py` | α 注入、几何推导、单票重算、人工指定/人工单价、异常行 |

旧原型已从仓库移除。正式装箱由 `adapters/solvers/packvium_adapter.py` 调用 Packvium 1.13.0 完成。`application/packing_service.py` 传递温区、可用箱型和业务规则，复核结果后交给计价模块。详见[三维装箱流程](../packing3d.md#三维求解流程)。

## 分层门面

为对齐目标目录结构，新增只做重导出的门面模块，调用方优先依赖这些名字：

- `domain/models.py`：规则配置与结果数据类
- `domain/temperature.py`：温区、城市、发运单元
- `domain/pricing.py`：费率索引、计价、人工改价
- `domain/comparison.py`：多供应商比价、发运单、快照
- `domain/capacity.py`：发运单元、体积推导、容量核对
- `domain/errors.py`：`Issue`、`CrossZoneMergeForbidden`、`RecalcRejected`

## 回归检查

- `tests/domain/test_domain_parity.py` 根据固定输入检查温区、城市、订单键、联系人拆列、α 和几何索引。
- `tests/domain/test_ported_equivalence.py` 和 `test_end_to_end_parity.py` 检查容量报表、报价、成本、快照、跨温区计价与预约单。
- `tests/application/test_packvium_integration.py` 检查发给 Packvium 的完整请求、实际多箱分配、货物实例及独立复核。装箱布局和运费可以随引擎变化。
