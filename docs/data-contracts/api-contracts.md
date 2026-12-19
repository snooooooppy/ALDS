# API 契约

正式接口统一前缀 `/api/v1`，OpenAPI 为准；前端类型由 OpenAPI 生成，不手写。

## 主数据

- `GET /master` 返回三张业务表、温区字典、测算设置和工作区版本标识。各表列及业务键见[主数据契约](dataset-contracts.md)。
- `GET /master/{tab}/template` 与 `POST /master/{tab}/preview` 支持 `pv`、`geo` 和 `quotes`。预览只做解析与格式归一，保留错误值供修正。
- `PUT /master` 提交 `revision`、核对后的完整 `data` 和可选 `settings`。可通过 `imported_keys` 标明导入记录的业务键。并发修改返回 `409 STALE_DATA`。
- `GET /master/logs?limit=25&offset=0` 分页读取本工作区的操作日志。
- `POST /datasets/{kind}/import` 新增、跳过同值行，遇到待确认更新返回 `409 CONFIRM_UPDATE` 和变更前后数据。请在维护页预览确认后提交。
- `GET /datasets` 的 `row_count` 为已保存条数，`blocked_count` 为暂不能参与测算的条数。产品和箱型检查尺寸，报价检查对应规格、单价及线路时效。
- `GET /datasets` 同时返回当前工作区的 `suppliers` 和 `order_summary`。供应商按箱型规格去重、排序，与 `GET /datasets/suppliers` 一致。订单摘要包含文件名 `filename`、行数 `row_count`、票数 `ticket_count` 和订单版本 `revision`。票数按方案编号、中心编号和收货中心 SAP 编号组合去重。核对明细时再调用 `GET /orders`。

## 当次订单与测算

- `settings.compare_multi_box_cost` 和测算参数 `parameters.compare_multi_box_cost` 是布尔值，缺省为 `false`。仅在 `strategy=cost` 时生效。关闭时优先采用各温区均为单箱的可行方案，开启时允许更便宜的多箱方案替代单箱。新测算优先使用工作区已保存的设置，回放保留该次测算的参数。
- `GET /orders`、`PUT /orders` 返回订单版本 `revision`、产品版本 `product_version` 和按物料编码归集的 `dimension_items`。待补项含原始行号、票数、包装单位、单位冲突和临时补录状态。
- `PUT /orders/dimensions` 携带 `X-ALDS-Workspace`、上述两项版本和 `sap_code`。订单或产品版本过期返回 409。响应结构与 `GET /orders` 一致。
- `action=temporary` 传入 `dimensions`，其中 `length_mm`、`width_mm`、`height_mm` 为大于零且不超过 100000 的十进制字符串，最多两位小数。`action=clear` 撤销该物料本批次的补录。
- `action=publish` 只能确认已保存的临时尺寸，不接受新的 `dimensions`。新增物料还需 `name` 和 `temperature`。正式写入产品与操作日志使用同一事务，日志来源为 `order_dimensions`。
- 测算行 `temporary_dimensions` 返回本批次临时采用的三个尺寸，使用主数据时为空。订单和温区段的 `manual_changes` 按实际变化的字段名返回对照值。调整时用 `reset_price=true` 清除该段人工单价，不可同时提供单价。

## 金额

- Python 使用 `Decimal` 计算。合同单价保留至三位小数，同一箱型的单价乘箱数后按 `ROUND_HALF_UP` 舍入到分。
- API 传输为十进制定点字符串，如 `"123.45"`；`null` 表示不可计价。
- 前端不得对金额做加减乘除，只负责展示与透传。

## 标识符

- 订单号、SAP 编码、中心编号、箱型编码等一律使用字符串，保留前导零（如 `"0010000709"`）。
- 禁止转成 number 后再回写。

## 错误信封

所有业务错误返回同一结构，前端按稳定 `code` 判断，不依赖文案：

```json
{
  "code": "INVALID_ORDER_QUANTITY",
  "message": "订单数量必须为正整数",
  "details": [{ "row": 12, "field": "quantity", "value": "1.5" }],
  "request_id": "..."
}
```

- `code`：稳定错误码；`message`：可直接展示的中文；`details`：定位到行/字段。
- HTTP 状态码仅作传输语义，业务分支必须用 `code`。

## 超时

| 场景 | 默认超时 |
|---|---|
| 普通请求 | 15 秒 |
| 导入、模拟、导出 | 120 秒 |

请求支持 `AbortSignal` 取消；超时与取消分别映射为 `TIMEOUT`、`CANCELED`，前端可区分展示。

## 生成流程

```bash
# 后端导出 OpenAPI
uv run python scripts/export_openapi.py

# 生成前端类型（自动先导出 OpenAPI）
cd web && npm run api:types

# 检查是否漂移（CI 使用）
cd web && npm run api:check
```

生成文件：

- `web/src/services/generated/openapi.json`
- `web/src/services/generated/api-types.ts`

禁止手工修改生成文件；契约变更先改 Pydantic 模型，再重新生成。
