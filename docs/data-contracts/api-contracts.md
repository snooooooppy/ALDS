# API 契约

临床后端与本机前端使用 `/api/v1`。内网浏览器使用 `/clinical/api/v1`，网关转发时移除 `/clinical`。前端类型由 OpenAPI 生成。路径中的 `{sid}` 表示 `simulation_id`，`{oid}` 表示经 URL 编码的 `order_id`。

- 个人账号模式下，`POST /session/register` 只接受 `username` 和 `password`，注册成功返回 201，重名返回 409。注册和登录要求同源，无需会话令牌。
- `POST /session/login` 成功返回 204 并写入会话 Cookie。
- 登录后使用 `GET /session` 获取 `token`，写请求通过 `X-ALDS-Token` 传入。
- 操作主数据或补录尺寸时，通过 `X-ALDS-Workspace` 传入 `GET /datasets` 的 `workspace_id` 或 `GET /master` 的 `workspace`。工作区已切换时返回 `409 WORKSPACE_CHANGED`。

## 个人账号正式工作区

- `GET /batches` 仅列本人批次。每次主动导入都会新建批次并返回 `batch_id`。即使文件内容相同或旧客户端传入 `check_duplicate=true`，也会创建新批次。需要续用时，请从任务记录打开原批次。
- 每个标签页以 `X-ALDS-Batch` 选择批次。`GET /batches/{batch}/revisions/{revision}` 读取本人指定版本。保存订单须带原 `revision`，行数变化须另行导入。
- 从 `GET /datasets` 获取 `master_revision` 和 `order_summary.revision`，通过 `X-ALDS-Master` 和 `X-ALDS-Revision` 回传。公共维护、订单保存、尺寸补录及测算需校验相应版本。`PUT /master` 以请求体中的 `revision` 为准。版本冲突返回 409，重新核对后再提交。
- 以下为旧版兼容接口，工作台不再调用。`GET /drafts/{kind}` 读取本人草稿与冲突副本。`kind` 为 `orders` 或 `master`，后者要求维护权限。`PUT` 提交字符串基准 `base`、草稿修订 `revision`（初始为 0）和 `payload`。另起编辑传 `preserve=true` 保留原稿。冲突时非空内容另存并返回 409。正式保存后以新基准和匹配的草稿修订提交 `payload=null` 清空主稿。

- `GET /governance` 返回磁盘水位、本人长期未操作方案数量和最早五项。管理员另见最近备份时间与复制结果。空间不足时大写入返回 `507 STORAGE_LOW`，允许查询及下载。
- `POST /governance/plans/{sid}/{action}` 是旧版方案入口，仅接受本人未确认且状态为 `succeeded` 或 `ended` 的方案，按整个任务执行。结束（`end`）前须保存或撤销单票草稿，否则返回 `409 UNSAVED_ORDER`，传入兼容参数 `discard_stale_drafts=true` 也不会自动丢弃草稿。已放弃的任务可重开（`reopen`）。永久清除（`purge`）仅限已放弃、已停止执行且无关联引用的任务。任务 `confirmed` 标记已确认，`ended` 和 `expired` 分别表示已结束、归档过期。报表摘要 `expired=true` 时不能下载原件，仍可继续剩余订单。

## 主数据

- 维护员用 `GET /governance/master/{kind}` 获取修订、可恢复版本及启停记录。向同路径追加 `/preview` 后 POST 提交 `revision`、`action`（`disable`、`enable` 或 `restore`）及 `target`（业务键字符串或快照 ID）。检查 `changes` 与 `blocked`，确认时原参数附加返回的 `preview`，POST 至 `/publish`。预览或版本失效返回 409。支持 `pv/geo/quotes/cap`，`zones/settings` 仅支持恢复。

- `GET /master` 返回三张业务表、温区字典、测算设置和工作区版本标识。各表列及业务键见[主数据契约](dataset-contracts.md)。
- `GET /master/{tab}/template` 与 `POST /master/{tab}/preview` 支持 `pv`、`geo` 和 `quotes`。预览只做解析与格式归一，保留错误值供修正。
- `PUT /master` 提交 `revision`、核对后的完整 `data` 和可选 `settings`。仅修改公共测算设置时可只提交 `revision` 和 `settings`。可通过 `imported_keys` 标明导入记录的业务键。并发修改返回 `409 STALE_DATA`。
- `GET /master/logs?limit=25&offset=0` 分页读取本工作区的操作日志。
- `POST /datasets/{kind}/import` 新增、跳过同值行，遇到待确认更新返回 `409 CONFIRM_UPDATE` 和变更前后数据。请在维护页预览确认后提交。
- `GET /datasets` 的 `row_count` 为已保存条数，`blocked_count` 为暂不能参与测算的条数。产品和箱型检查尺寸，报价检查对应规格、单价及线路时效。
- `GET /datasets` 同时返回当前工作区的 `suppliers` 和 `order_summary`。供应商按箱型规格去重、排序，与 `GET /datasets/suppliers` 一致。订单摘要包含文件名 `filename`、行数 `row_count`、票数 `ticket_count` 和订单版本 `revision`。票数按方案编号、中心编号和收货中心 SAP 编号组合去重。核对明细时再调用 `GET /orders`。

## 当次订单与核对

- `POST /orders/sample` 载入 50 票示例订单及配套主数据，`DELETE /orders/sample` 退出示例并恢复原工作区。
- `GET /orders/template` 下载订单模板，`POST /orders/import` 使用表单字段 `file` 上传。
- `GET /orders`、`PUT /orders` 返回订单版本 `revision`、产品版本 `product_version` 和按物料编码归集的 `dimension_items`。待补项含原始行号、票数、包装单位、单位冲突和临时补录状态。
- `PUT /orders/dimensions` 携带 `X-ALDS-Workspace`、上述两项版本和 `sap_code`。订单或产品版本过期返回 409。响应结构与 `GET /orders` 一致。
- `action=temporary` 传入 `dimensions`，其中 `length_mm`、`width_mm`、`height_mm` 为大于零且不超过 100000 的十进制字符串，最多两位小数。`action=clear` 撤销该物料本批次的补录。
- `action=publish` 只能确认已保存的临时尺寸，不接受新的 `dimensions`。新增物料还需 `name` 和 `temperature`。正式写入产品与操作日志使用同一事务，日志来源为 `order_dimensions`。
- `POST /datasets/review` 和 `POST /datasets/review/export` 接收 `rows`、`origin` 和 `suppliers`。行数据包含 `hospital_address` 与 `arrival_time`。同票内非空值冲突时，按原始行号返回对应字段，`master=null`。

## 测算与装箱

个人账号正式工作区使用 `POST /calculation-jobs`，携带批次、版本和 `Idempotency-Key`（1–128 个字母、数字、点、下划线或短横线）。202 返回任务和相对查询地址。同账号同键重发返回原任务，换参返回 409。相同输入的活跃任务复用，完成后用新键重新计算。每人最多 5 项，全局 50 项，超限返回 429。

- `GET /calculation-jobs` 返回本人最多 50 项，优先显示活跃和中断任务。可用 `batch` 筛选，`ended=true` 只取已结束方案，`offset` 按条目从 0 起算。任务的 `draft_count` 为未保存调整票数。每 3 秒查询，排队位置从 1 开始，时间为 Unix 秒。
- `GET /calculation-jobs/{id}` 查询单项。`POST /calculation-jobs/{id}/cancel` 取消排队或执行中的任务。`POST /calculation-jobs/{id}/resume` 按原输入恢复中断任务。查看和操作他人任务均返回 404。
- `succeeded` 后带任务所属批次请求 `GET /simulations/{id}`。输入已变化时 `stale=true`，结果标为过期。排队前检查请求结构和版本，求解阶段的业务错误通过任务 `failed` 和 `message` 返回。

本机、共享模式和示例继续使用 `POST /simulations` 同步创建测算。`parameters.suppliers` 指定本次竞价池，至少勾选一家。以下请求只让两家参与推荐，全库供应商仍可参与基准核价。

```json
{
  "parameters": {
    "suppliers": ["中集冷云", "生生物流"],
    "default_origin_city": "苏州"
  }
}
```

- `GET /simulations/{sid}` 读取结果。`parameters` 返回生效参数。`settings.strategy` 和 `parameters.strategy` 仅支持 `cost`。单箱与多箱一起按运费比较。三维约束和求解参数见[三维装箱](../packing3d.md)。
- 测算独立复核订单。资料缺失或同票收货地址、到货时间冲突等问题按整票列入 `pending_orders`，不计入本次 `cost_summary.total`。同步测算全部待维护时返回 `422 ORDER_LINES_EXCLUDED`。
- `orders[].proposals[]` 只包含池内供应商。各家可以使用不同的箱型组合。先按已通过校验的整票 `total_amount` 选最低价，每票全部温区由同一家承运。未取得完整方案时可再复核所选箱单，若发现池内更便宜且可执行的同箱单报价，自动推荐同步更新承运商、金额和布局。池外供应商只能参与基准比较。
- `orders[].selected_supplier_id`、`current_amount` 表示当前执行供应商和金额。`selection_source` 为 `recommended_auto` 或 `manual`。`rows[].temporary_dimensions` 记录本批次临时采用的三个尺寸，使用主数据时为空。
- `segments[].peak_box_utilization` 取本温区已验证布局中最高的单箱有效容积装载率。结果页跨温区取最高值并据此排序和筛选。原 `volume_utilization` 仍表示本温区总货物体积除以总有效容积，缺少逐箱布局时作为回退值。
- `proposals[].segments[]` 按运输温区分段，使用 `unit_id` 定位。`max_box_count` 为本票该温区所有订单行的件数之和，每箱至少一件。自动和人工都使用该上限。单温区超过 50,000 件时停止求解。`box_count` 是该段总箱数，混用多种箱型时从 `box_parts[]` 读取各自的 `box_id`、`count` 和 `unit_price`。
- `termination` 可记录 Packvium 原生终止原因，如 `complete`、`effort_limit`、`time_limit`。达到时限仍可能有完整可行方案。推荐价表示已验证方案中的最低运输费用。原生最优性、下界和搜索差距仅供内部诊断，不作为费用指标返回。
- 有合同报价但装箱未通过时，保留温区、可选箱型和 `packing_failure`，此时 `box_id=null`、`box_count=0`、`amount=null`。`packing_failure.code` 可为 `UNKNOWN`、`INFEASIBLE`、`INVALID_INPUT`、`VALIDATION_FAILED` 或 `ENGINE_ERROR`，同时提供 `message` 与可用的 `termination`。

## 费用与整票核价

测算和单票调整响应使用 `cost_summary`，发运和报表摘要使用 `cost`。两者均为 `CostSummary`，其中 `orders[]` 按票返回 `OrderCost`。

核价固定同票的路线与温区，允许各家使用不同箱型与箱数。每家供应商必须有全票有效的合同单价、线路时效和匹配规格，按自家尺寸及业务约束通过装箱校验。只有等效且已验证的布局可以复用。每家每票仅计一个完整合同金额，包含执行供应商的原合同价。人工调价只改变执行费用。

| 字段 | 单票口径 | 汇总口径 |
|---|---|---|
| `current` | 执行费用，无可执行方案为 `null` | 全部可执行订单的费用合计，无可执行订单为 `"0.00"` |
| `pool_alternative` | 池内除执行供应商外的最低有效可执行整票合同价 | 逐票备选价合计 |
| `pool_difference` | `pool_alternative − current` | 本轮竞价节省，仅累加池内可比订单的差额，票数为 `pool_count` |
| `benchmark_mean` | 全库有效可执行整票合同价的算术平均值，至少两家有效，逐票四舍五入到分 | 逐票市场基准价合计 |
| `benchmark_saving` | `benchmark_mean − current` | 较市场基准节省，仅累加基准可比订单的差额，票数为 `benchmark_count` |

缺少有效参照时，相应的参照价和差额均为 `null`。汇总无可比订单时同样返回 `null`，对应票数为 0。两项差额独立计算，允许负值，`"0.00"` 表示持平。两组可比订单可能不同，不能直接用参照价合计减全部执行费用，也不能把两个差额相加。

- `quotes[]` 按执行箱单列出全库各家的核价结果。`in_pool` 标明是否参与推荐。有效报价返回 `amount` 和空字符串 `reason`，无法核价时返回 `amount=null` 和具体原因。无执行方案时列表为空。
- `pool_alternative_suppliers` 列出并列最低的所有有效池内备选供应商，无备选时为空列表。`manual` 表示本票执行了已放行的人工报价。
- `total` 为本次统计范围内的票数，`covered` 为有执行费用的票数，`blocked` 为受阻票数，`no_plan` 为其余未选定有效方案的票数。`incomplete_selected` 统计其中存在有效备选的票数。`manual_released` 为已放行人工报价的执行票数。

内置示例 P122 使用一只 BX56。以下为该票的 `OrderCost`。池外华冷医药物流的有效报价计入市场基准，三家均价为（241.80 + 275.60 + 260.00）÷ 3 ≈ 259.13 元。

```json
{
  "order_id": "P122|1027|0010000022",
  "current": "241.80",
  "benchmark_mean": "259.13",
  "benchmark_saving": "17.33",
  "pool_alternative": "260.00",
  "pool_difference": "18.20",
  "pool_alternative_suppliers": ["生生物流"],
  "quotes": [
    {"supplier_id": "中集冷云", "in_pool": true, "amount": "241.80", "reason": ""},
    {"supplier_id": "华冷医药物流", "in_pool": false, "amount": "275.60", "reason": ""},
    {"supplier_id": "生生物流", "in_pool": true, "amount": "260.00", "reason": ""}
  ],
  "manual": false
}
```

## 单票调整与三维预览

以下相对路径以 `/simulations/{sid}/orders/{oid}` 为起点。人工调整保留指定选择，并按当前执行箱单重新核价。调整响应含 `order`、`revision`、`changed` 和 `cost_summary`。预览和保存请求可传 `reason`，当前服务不保存此字段。

1. 前端使用 `POST /preview?persist=false` 预览调整，不改版本或保存状态。旧接口省略参数时保留原行为。请求传入订单的 `expected_revision`，可选 `supplier_id` 和要修改的 `segments[]`。再次预览或保存草稿时携带最新 `order.draft_id`。`expected_revision` 始终取 `order.revision`，预览响应顶层的 `revision` 为拟保存版本。订单或草稿冲突分别返回 `409 REVISION_CONFLICT`、`409 DRAFT_CONFLICT`。
2. 用 `PATCH /simulations/{sid}/orders/{oid}` 保存。可直接提交调整，也可只传 `expected_revision` 和 `draft_id` 保存当前草稿。`POST /discard` 使用同样两项标识丢弃草稿。
3. `POST /recalculate?revision=N&confirm_reset=true` 个人账号正式方案恢复本票冻结推荐，其他模式重新计算。已有保存修改时，缺少确认返回 `409 RESET_CONFIRMATION_REQUIRED`。

每个修改段用 `unit_id` 标识，同次请求不得重复。指定 `box_id` 和 `box_count` 时，要求使用 1 至 `max_box_count` 个确切的非空箱。找不到符合指定数量的完整布局时返回 422，保留原方案和版本。历次调整只替换相应温区。`unit_price` 为人工单价，`reset_price=true` 清除人工单价，两者互斥。订单与温区段的 `manual_changes` 仅列出实际变化字段及其对照值。

三维预览读取已保存版本。`POST /packing-jobs?revision=N` 返回 202 和 `job_id`，可附加 `&deep=true`。有未保存草稿、版本变化或测算过期时返回 `409 STALE_JOB`。`scalar` 模式关闭预览，返回 `422 SCALAR`。以下路径从 `/api/v1` 开始。

- `GET /packing-jobs/{id}` 查询进度，`GET /packing-jobs/{id}/plans` 读取方案和箱体摘要。
- `GET /packing-jobs/{id}/plans/{pid}/bins/{bid}` 获取单箱坐标、摆放方式和引擎版本。
- `DELETE /packing-jobs/{id}` 取消并释放任务。

## 发运与报表

- `GET /simulations/{sid}/validation` 返回校验结果与 `blockers`。`POST /simulations/{sid}/shipment` 接收本次发运订单及各自的保存版本，例如 `{"revisions":{"P122|1027|0010000022":0}}`。返回 `order_ids`、按供应商和箱型合并的 `boxes` 及限定在本次订单的 `cost` 等信息。空集合或范围错误返回 `422 DISPATCH_RANGE`，订单版本变化返回 `409 DISPATCH_CHANGED`。
- 正式个人工作区按 `X-ALDS-Batch` 选择批次。`GET /plans` 按完成时间倒序返回本批方案、供应商和确认编号。`PUT /simulations/{sid}/selection` 提交 `positions`（订单的 `source_order`）和 `version`（读取方案时的 `selection_version`），返回新版本。版本冲突须刷新。
- 确认时传 `Idempotency-Key`（默认方案 ID）与 `selection_version`。相同方案、选票和修订返回原确认，换参或同源重复确认返回 409。跨批疑似重复时预览返回 `duplicate=true`，复核后方可传 `acknowledge_duplicate=true`。响应含 `report_id` 和确认时剩余票数 `remaining`。
- `POST /reports/{sid}/batches/remaining` 从完整来源扣除已占用原票，含待维护行，重复请求返回同一 `batch_id`。`POST /reports/{sid}/batches/revision` 每次显式创建一份已确认范围的业务修订。两者只允许本人调用。
- 同一发运请求加 `?confirm=true`，校验选中的订单后锁定发运范围并保存两份报表。`GET /reports` 按确认时间倒序返回本人发运摘要（非正式工作区仅保留内存记录），每次最多三条。响应头含 `X-Reports-Before` 时，将其值作为下一次请求的 `before` 参数获取更早批次。`GET /reports/{sid}/{kind}` 下载确认时的文件，过期返回 `404 REPORT_MISSING`。
- 正式个人工作区拒绝旧式整批提交，`/exports/{kind}` 仅读取已确认原件。本机、共享模式和示例整批提交可使用 `POST /simulations/{sid}/commit`，提交后通过 `GET /simulations/{sid}/exports/{kind}` 下载。`kind=simulation` 为含比价明细的内部报表，`kind=appointment` 为供应商发运预约单，不含全库核价数据。

## 金额

- 后端使用 `Decimal`。合同单价最多三位小数，人工单价最多两位。每个温区先对各箱型单价乘箱数求和，再按 `ROUND_HALF_UP` 舍入到分。整票金额等于各温区结算金额之和。
- 接口金额使用十进制定点字符串，如 `"123.45"`、`"-0.50"`。前端仅展示与透传金额，使用后端返回的差额和统计值。

## 标识符

- 订单号、SAP 编码、中心编号、箱型编码等一律使用字符串，保留前导零（如 `"0010000709"`）。
- 禁止转成 number 后再回写。

## 错误信封

业务错误使用统一结构。前端按稳定的 `code` 判断。

```json
{
  "code": "INVALID_ORDER_QUANTITY",
  "message": "订单数量必须为正整数",
  "details": [{ "row": 12, "field": "quantity", "value": "1.5" }],
  "request_id": "..."
}
```

- `message` 可直接展示，`details` 定位到行和字段。
- HTTP 状态码仅作传输语义，业务分支必须用 `code`。

## 超时

| 场景 | 默认超时 |
|---|---|
| 普通请求 | 15 秒 |
| 单箱摆放详情 | 40 秒 |
| 发运汇总、发运确认和核对清单导出 | 120 秒 |
| 创建测算和恢复推荐 | 300 秒 |

请求支持 `AbortSignal` 取消。超时与取消分别映射为 `TIMEOUT`、`CANCELED`，前端可区分展示。浏览器中止等待不保证后台同步测算已经停止。

## 生成流程

```bash
# 后端导出 OpenAPI
uv run python scripts/export_openapi.py

# 生成前端类型（自动先导出 OpenAPI）
(cd web && npm run api:types)

# 检查是否漂移（CI 使用）
(cd web && npm run api:check)
```

临床与商业化分别生成以下文件。

- `apps/clinical/web/src/services/generated/openapi.json`
- `apps/clinical/web/src/services/generated/api-types.ts`

- `apps/commercial/web/src/services/generated/openapi.json`
- `apps/commercial/web/src/services/generated/api-types.ts`

禁止手工修改生成文件。契约变更先改 Pydantic 模型，再重新生成。
