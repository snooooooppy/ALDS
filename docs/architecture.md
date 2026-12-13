# 架构

## 分层

```text
web (FastAPI) → application → adapters → domain
                     ↘            ↘
                       ops / config
```

- `domain/`：纯函数，无 IO、无框架依赖。`models`、`rules`、`normalize`、`segmentation`、`packing`、`pricing`、`comparison`、`engine`、`inputs`、`serialization`。
- `application/`：用例编排。`datasets`（导入发布）、`batch_inputs`（行 → 领域输入）、`batches`（建批次、预览、保存、放行）、`exports`、`accounts`。
- `adapters/`：`spreadsheets`（CSV/XLSX 读写、表头契约、解析、工作簿）、`persistence`（SQLAlchemy 模型、仓储）。
- `web/`：路由、请求模型、鉴权依赖、错误映射。
- `ops/`：SQLite 在线备份、校验与保留策略。

依赖方向由代码结构保证；领域层只依赖标准库与自身类型。

## 状态模型

```text
dataset_version（不可变） ─┐
                           ├─ batch（冻结 input_snapshot + 指纹）
orders/quotes/geo/pv/cap  ─┘        │
                                    ├─ revision 0（draft，整份结果快照）
                                    ├─ revision n（逐票保存产生的草稿）
                                    └─ revision m（released，预约单门禁）
```

- **批次输入**：`domain/inputs.py` 把解析后的费率、箱型、产品、容量、体积档、区域、温区、订单与参数冻结成 JSON；解冻后直接构造领域对象，不读文件。
- **修订快照**：`domain/serialization.py` 对 `BatchResult` 做完整往返；页面与两类 Excel 都从同一份快照渲染。快照带 `schema_version`；旧版本草稿不能直接放行，需用原数据新建批次，已放行的旧修订仍可导出。
- **双目标方案**：每家供应商保留「最少箱 / 最低价」两个方案，稳定 `proposal_id`；同案自动选中，异案待选择（`selection_pending`）。
- **逐票版本**：`order_version(batch_id, order_id, version)`；保存时校验 `expected_order_version`，同票冲突返回 409。
- **幂等**：`revision.mutation_id` 唯一；重复请求返回原修订。
- **审计**：追加写，记录操作者、动作、对象、前后值、原因与请求号。

## 金额与舍入

- 内部计算使用 `Decimal`；每段先 `quantize(0.01, ROUND_HALF_UP)`，再转整数分。
- 数据库持久化整数分；API 与 Excel 输出两位小数。
- 箱数 `ceil`，几何推导容量 `floor`；禁止 float 参与金额计算。

## 领域规则

见 [`domain-rules.md`](domain-rules.md)；数据契约见 [`data-contracts.md`](data-contracts.md)。

## 部署约束

- 单进程 `uvicorn --workers 1`：SQLite 单写者 + 进程内逐批次写锁。
- 数据库与 `state/datasets` 位于本地盘；每日在线备份到独立目录，保留 14 份。
- 前端构建产物由后端托管；TLS 由 nginx 终止，Cookie 需 HTTPS。

## 非目标

- 首版不做 PostgreSQL、多实例、JWT。
- 不改计价与温区规则；规则变更单独验收。
