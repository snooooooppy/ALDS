# API 契约

正式接口统一前缀 `/api/v1`，OpenAPI 为准；前端类型由 OpenAPI 生成，不手写。

## 金额

- 计算只在 Python 中完成，使用 `Decimal`；每段先 `quantize(0.01, ROUND_HALF_UP)` 再转整数分。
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
