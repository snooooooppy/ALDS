# 模拟会话与人工调整

[业务评审与样本对照](business-review.md)

## 会话生命周期

- `POST /simulations` 创建会话：冻结数据集版本、参数（供应商、起点、α）与当次订单行，返回 `simulation_id`。
- 会话只活在进程内存：应用退出即销毁。
- 新会话创建或任一数据集导入/清空时，旧会话标记为 `expired`；过期会话禁止预览、保存与导出。
- 模拟结果结构固定为 `comparisons + dispatch + batch + _universe`；`_universe` 是全集供应商的最小投影，仅用于三成本 best/worst。

## 逐票修订

- 每票维护独立 `revision`，初始为 0。
- 预览与保存都必须携带 `expected_revision`；不匹配返回 `409 REVISION_CONFLICT`。
- 预览在副本上计算，校验成功后更新会话工作快照并生成 `order.draft_id`。刷新后仍可看到预览，成本汇总包含全部草稿。草稿仅存于进程内，退出应用或重新模拟后失效。
- 继续编辑时传入当前 `draft_id`。保存原样草稿时传入 `draft_id`、`expected_revision` 和空 `segments`，无需重建报价。草稿标识冲突返回 `409 DRAFT_CONFLICT`。保存成功才递增订单版本并清除草稿标识。
- 已有草稿时，省略或传空草稿编号也会触发冲突。撤销需携带当前草稿编号和订单版本，仅恢复本票上次保存的状态，版本保持不变，导出前仍需提交。
- 单票保存只改目标票的 lines、金额与 dispatch 行，其他票逐字节不变。

## 调整能力

| 能力 | 请求 | 行为 |
|---|---|---|
| 逐段改箱型/箱数 | `segments[{unit_id, box_id, box_count}]` | `reprice_order_segments`，逐段查真实报价 |
| 人工单价 | `segments[].unit_price` | `reprice_manual_order`，B 档；未给单价的段沿用已保存人工价，其余段查真实报价 |
| 再次修改 | 已有人工票再次提交箱数 | 复用 `manual_quote` 中同温区单价，保留其他温段 |
| 切换供应商 | `supplier_id` | 仅改目标票选中方案与 dispatch，`selection_source=manual` |

硬约束不变：一票只选一家供应商；不同温区不混装；允许增加箱数，减少箱数时仍须满足有效容积与单品数量限制；金额按段 `(单价 × 箱数)` 量化后求和。

## 批量操作

`POST /simulations/{id}/batch`：

```json
{ "mode": "apply | save", "items": [{ "order_id": "...", "segments": [...], "supplier_id": null, "expected_revision": 0 }] }
```

- `apply` 走预览、`save` 走保存，二者与单票接口共用同一实现。
- 返回真实 `succeeded / failed / skipped / total` 与逐票状态：
  - `applied` / `saved`；
  - `skipped`：修订冲突或会话过期；
  - `failed`：定位不到订单/温区、单价缺失、箱型不存在等。
- 单票业务校验失败不影响其余票。网页按票顺序发送请求，中止后等待当前票完成，跳过余下订单。

## 校验

`GET /simulations/{id}/validation` 返回：

- `SIMULATION_EXPIRED`：参数或数据已变化；
- `UNSAVED_ORDER`：存在已预览未保存的票；
- `INCOMPLETE_ORDER`：选中方案不完整且未人工放行。

存在任一阻断项时 `valid=false`，不得导出。修改后需重新提交才能导出。

## 三成本

- `best / current / worst` 取 `costs.summarize_costs` 单一真源。
- best/worst 使用全集供应商的 `_universe`；current 使用当前勾选与人工结果。
- 人工放行票只进 current 与 covered，不进 best/worst；逐段改箱型后同步该票在 `_universe` 中的条目。

## 接口

| 方法 | 路径 |
|---|---|
| POST | `/api/v1/orders/import` |
| GET / PUT | `/api/v1/orders` |
| POST | `/api/v1/simulations` |
| GET | `/api/v1/simulations/{id}` |
| POST | `/api/v1/simulations/{id}/orders/{orderId}/preview` |
| POST | `/api/v1/simulations/{id}/orders/{orderId}/discard` |
| PATCH | `/api/v1/simulations/{id}/orders/{orderId}` |
| POST | `/api/v1/simulations/{id}/batch` |
| GET | `/api/v1/simulations/{id}/validation` |
