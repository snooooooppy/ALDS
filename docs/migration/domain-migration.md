# 领域算法迁移（批次 03）

## 历史迁移映射

| 原型文件 | 正式领域层 | 当前职责 |
|---|---|---|
| `prototype/boxrec.py` | `apps/clinical/backend/src/alds/domain/engine.py` | 温区和城市归一、发运单元、费率索引、计价、发运单及快照 |
| `prototype/volume_sim.py` | `apps/clinical/backend/src/alds/domain/packing.py` | 产品体积、箱型几何、有效容积、容量交叉校验 |
| `prototype/v5_schema.py` | `apps/clinical/backend/src/alds/domain/schema.py` | 列契约、订单字段、联系人拆列及异常中文说明 |
| `prototype/workbench_cost.py` | `apps/clinical/backend/src/alds/domain/costs.py` | 整票执行费用、本轮竞价节省、较市场基准节省。市场基准取全库同箱型有效整票合同均价 |
| `prototype/v5_adapter.py` | `apps/clinical/backend/src/alds/domain/adjustments.py` | 有效容积推导、单票重算、人工指定及人工单价 |

旧原型已移出仓库。当前装箱计算由 Packvium 1.13.0 完成，报表和页面共用同一份逐票成本汇总。

## 职责划分

以下模块路径相对于 `apps/clinical/backend/src/alds`。

1. `application/simulation_engine.py` 按勾选供应商和发运单元组织自动选箱请求。`application/packing_service.py` 传入商品、箱型、价格和约束，经 `adapters/solvers/packvium_adapter.py` 调用 Packvium 并复核结果。可用箱数上限按每个温区的货物件数确定。
2. `domain/selection.py` 按整票费用、供应商编号排序。每票只选一家能完整覆盖所有温区的承运商。
3. `application/contract_quotes.py` 用执行箱单向全库核价，按各家实际箱体规格和约束复核可行性。只有自动推荐可以采用核价中发现的勾选范围内更低报价。人工选定的承运商保持不变。
4. `domain/costs.py` 的 `summarize_costs` 读取已保存的逐票报价和执行金额。两个差额分别汇总各自的可比票。单家有效报价、池内无备选、价格相同和负差额分别处理。
5. `application/dispatch.py` 按发运范围汇总并归档。`adapters/spreadsheets/workbooks.py` 只将已确认的数据写入报表，不重新选箱或计价。

领域层另由 `domain/models.py`、`temperature.py`、`pricing.py`、`comparison.py`、`capacity.py` 和 `errors.py` 集中导出规则配置、发运单元、计价、比价、容量及业务异常。

## 回归检查

| 检查内容 | 用例 |
|---|---|
| 模板字段、温区、城市、订单键、联系人拆列与几何索引 | `apps/clinical/tests/domain/test_domain_parity.py`、`test_ported_equivalence.py`、`test_end_to_end_parity.py` |
| 原生装箱请求、实际分配、独立复核与多箱上限 | `apps/clinical/tests/application/test_packvium_integration.py`、`tests/api/test_box_counts.py` |
| 市场均价、最低备选、同箱合同价与人工调整 | `apps/clinical/tests/domain/test_contract_metrics.py`、`tests/api/test_contract_comparison.py`、`tests/api/test_cost_scope.py` |
| 五张内部报表、归档批次、预约单与逐票金额核对 | `apps/clinical/tests/adapters/test_cost_workbook.py`、`tests/api/test_shipment.py`、`tests/api/test_full_flow.py` |

详见[三维求解流程](../packing3d.md#三维求解流程)、[模拟会话与人工调整](../business-rules/simulation-and-manual-adjustment.md)和[导出说明](../delivery/export-spec.md)。
