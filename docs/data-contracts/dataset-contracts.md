# 数据集与基础字典契约

## 数据类别

| kind | 名称 | 必需 | 去重键 |
|---|---|---|---|
| `quotes` | 供应商报价 | 是 | supplier_id + 温区组 + 体积档 + 始发城市 + 目的城市 |
| `geo` | 箱型规格 | 是 | supplier_id + box_id |
| `pv` | 产品体积主数据 | 是 | sap_code |
| `cap` | 产品&箱型适配矩阵 | 否 | supplier_id + box_id + sap_code |
| `zones` | 业务温区字典 | 是 | zone_id |
| `region` | 区域字典 | 是 | raw_city |
| `allowed_boxes` | 温区允许箱型 | 是 | zone_id + box_id |
| `volume_map` | 箱型体积档映射 | 是 | supplier_id + 温区组 + box_id |
| `packing` | 订单品规明细 | 否 | order_id + line_no |

前四类的列契约取自领域层 `alds.domain.schema`（12/8/10/5 列中文模板）；后五类见 [catalog.py](../../src/alds/adapters/spreadsheets/catalog.py)。

## 导入规则

- 支持 `.csv` 与 `.xlsx`；CSV 自动尝试 UTF-8 BOM / GB18030 / UTF-8 / Latin-1。
- 表头同时接受英文内部字段、当前中文列名与历史中文别名；映射由 `schema.mapping_for` 提供。
- 列必须与契约完全一致：缺列或多列直接拒绝，并在 `details` 指出具体字段。
- 去重键任一为空即拒绝；同一次导入中出现重复键即拒绝并指出行号。
- 仅 `quotes` 支持一次导入多个文件（多供应商），其余类别一次一个文件。
- 导入前全部文件先读取与校验；任一失败不写入，旧版本保持可用。

## 限制

| 项 | 上限 |
|---|---|
| 单文件 | 20 MB |
| 批量上传总量 | 60 MB |
| XLSX 解压后体积 | 100 MB |
| 数据行数 | 50,000 |
| 列数 | 100 |

## 错误码

| code | HTTP | 含义 |
|---|---|---|
| `DATASET_NO_FILES` | 400 | 未选择文件 |
| `DATASET_MULTI_FILE_NOT_ALLOWED` | 400 | 该类别只允许单文件 |
| `DATASET_EMPTY_FILE` | 422 | 空文件 |
| `DATASET_READ_FAILED` | 422 | 编码/格式/行列非法 |
| `DATASET_COLUMNS_MISMATCH` | 422 | 列契约不一致 |
| `DATASET_KEY_EMPTY` | 422 | 去重键为空 |
| `DATASET_DUPLICATE_KEY` | 422 | 去重键重复 |
| `DATASET_NOT_LOADED` | 404 | 预览了尚未导入的数据 |
| `FILE_TOO_LARGE` / `BATCH_TOO_LARGE` | 413 | 超出体积限制 |
| `UNKNOWN_DATASET_KIND` | 404 | 未知数据类别 |

## 生命周期

- 每次导入生成新的不可变版本；状态与预览读取最新版本。
- 清空模块删除该类别全部版本，不自动回填样例数据。
- 订单与模拟结果只保留在进程内存，不写入 SQLite。
