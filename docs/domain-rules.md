# 领域规则（新系统规格）

本文件是实现依据。数值一律 `Decimal`；金额 `Q2 = 0.01`，体积 `Q4 = 0.0001`；金额舍入 `ROUND_HALF_UP`，箱数 `ROUND_CEILING`，推导容量 `ROUND_FLOOR`。禁止 float。

## 1. 归一化

### 1.1 温区

```text
normalize_zone(raw) -> zone_key | None
  去掉括号说明（含温度记录/干冰等）
  去掉 ℃ °C 度 空白
  负 -> -
  各类破折号 ～ – — - -> ~
  匹配 ^(-?\d+(\.\d+)?)~(-?\d+(\.\d+)?)$
  上下限排序，输出去尾零的 "lo~hi"
```

- 字典的 `raw_aliases`（`|` 分隔）与 `zone_name` 都映射到 `(zone_id, price_zone_group_id, is_dry_ice)`。
- 单元格按 `|` 拆多温区；**新系统统一为「一行一个温区」**：单行多温区直接红级 `MULTI_ZONE_IN_LINE`，并进入 excluded（修正原型的路径不一致）。
- 负温必须写 `负25~负15`；新解析器同时接受字面 `-25~-15`（修正原型的解析缺陷）。

### 1.2 城市

```text
normalize_city(raw, region_dict):
  空 -> CITY_EMPTY
  精确命中 -> 标准名
  去/加「市」重试 -> 标准名
  含「省」或「自治区」 -> PROVINCE_LEVEL_NOT_CITY
  否则 -> CITY_UNMAPPED
```

## 2. 发运单元（Segment）

按 `(order_id, zone_id)` 聚合订单行：

- 行数 ≥ 1；每行 `qty > 0` 且为整数（**非整数直接拒绝**，修正原型的静默截断）。
- 每行必须命中产品体积主数据，否则 `SAP_UNMATCHED` 红级。
- 每个单元只能有一个 `project_id`，否则 `CAPACITY_KEY_AMBIGUOUS` 红级。
- 单元字段：`qty_total = Σqty`；`total_volume_l = Σ(qty × volume_l_per_unit)`；`max_unit_volume_l = max(volume_l_per_unit)`；行按 `(line_no, sap_code)` 排序。
- `unit_id = order_id`（单温区）或 `order_id#zone_id`（多温区）。
- 起点 = 批次参数 `origin_city`（35 列订单无起点列）；目的地 = `医院所在城市` 归一化。

## 3. 箱型与容量

### 3.1 有效容积

```text
usable = inner_l × inner_w × inner_h / unit_div × alpha      # mm: 1e6, cm: 1e3
若缺箱内尺寸: usable = nominal_volume_l × alpha，标 BOX_INNER_DIMS_MISSING
usable 按 Q2 舍入
alpha 必须满足 0 < alpha ≤ 1，否则红级
```

### 3.2 容量（每个单元 × 供应商 × 箱型）

1. 箱型必须由该供应商提供（几何规格表有 `(supplier, box)` 行）。
2. 箱型必须在 `allowed_by_zone[zone_id]` 白名单内。
3. 若 5 列矩阵对**该单元的全部 SAP** 都有 `(supplier, box, sap)` 行：容量 = 这些 `max_qty` 的 **最小值**，来源 `matrix`。
4. 否则：容量 = `min over 单元行( floor(usable / volume_l_per_unit) )`，来源 `geometry`；任一结果 ≤ 0 则该箱型不可用。
5. `max_qty ≤ 0` 或无效 → 该箱型不可用。

> 与原型差异：原型把每个 SAP 的容量行投影成同键多行，后写覆盖，结果依赖迭代顺序；新实现取最严值，且矩阵/几何不混用。

### 3.3 体积预筛

- `unit.max_unit_volume_l > usable` → 该箱型剔除（`VOLUME_INFEASIBLE`）。
- 候选为空 → 单元红级 `VOLUME_INFEASIBLE`，无方案、无预约行。

## 4. 选箱与排序

### 4.1 箱数

```text
单箱型: n = ceil(qty / max_qty)
组合（allow_combo，默认 true）:
  对每个大箱 b1(容量 c1): k = floor(qty / c1)，要求 1 <= k < max_boxes_per_order
    rest = qty - k*c1；若 rest <= 0 跳过
    对每个小箱 b2(c2 < c1): n2 = ceil(rest / c2)
  去重（组合相同）、丢弃 0 箱、总箱数 > max_boxes_per_order(默认 5) 丢弃
```

- 只用「件数容量」，体积不参与箱数计算；体积只做候选与方案级校验。
- 组合只允许两种箱型，大箱在前。

### 4.2 方案校验

- `usable_total = Σ(n × usable)`；若方案内所有箱型都已验证且 `total_volume_l > usable_total` → 丢弃（`VOLUME_OVER`）。
- 方案含未验证箱型时跳过体积校验，标 `volume_verified=false`。
- 无存活方案 → 单元红级 `VOLUME_INFEASIBLE`。

### 4.3 排序键（取最小）

```text
load = (qty / total_capacity).quantize(0.01, HALF_UP)
key  = (n_boxes, 0 if load >= T else 1, -load, tuple(box_ids))
```

等价于：箱数最少 → 达到装载率阈值 T（默认 0.50）优先 → 装载率高优先 → 箱型编码序列字典序。体积利用率不参与排序。

## 5. 计价

### 5.1 费率索引

- 键 = `(supplier_id, price_zone_group_id, volume_band_id, origin_city, dest_city)`。
- 单价按 Q2 舍入；非数字跳过；`price_type != per_band` 跳过。
- 重复键 → **导入期红级**（新系统在数据集发布时拒绝，不再「首行胜出 + 告警」）。
- 有效期/币种/含税只记录；首版不参与筛选。

### 5.2 单段计价

```text
band = volume_map[(supplier, group, box)]
缺 band -> MAPPING_MISSING，金额空，方案不完整
rate = rate_index[(supplier, group, band, origin, dest)]
缺 rate -> NO_ROUTE_PRICE，金额空，方案不完整
amount = (rate.unit_price × n).quantize(0.01, HALF_UP)   -> 转整数分
```

- 每段先舍入再转分；段金额求和；整票金额 = 已舍入段金额之和，不再二次舍入。
- 无任何回退（不找相邻档、不换城市、不加分项费用）。

## 6. 整票方案与推荐

- 每家供应商对**全部单元**逐一选箱、计价；任一单元无方案或金额为空 → 该方案不完整，`total_cents = None`。
- 完整方案才参与推荐：`min(total_cents, supplier_id)`。
- 一票只选一家：推荐即默认选中；人工可改选或人工补价。
- 发运行（dispatch）：只取**已选中**供应商的方案，逐单元一行，金额为空的行不生成；按 `(supplier, business_date, zone, origin, dest, unit, box)` 排序。

## 7. 异常与状态

- 级别：`FATAL / WARN / SKIP / INFO`；中文分别「红级阻断 / 警告 / 已跳过 / 提示」。
- 红级来源：单元排除（城市/温区/数量/SAP/项目键/容量键）、单元体积不可行、整票无完整方案。
- 警告来源：箱型级体积不可行、方案体积超限、容量未确认、缺体积档、缺线路报价。
- 订单状态优先级：`人工指定·已计入` → `红级阻断` → `无可用方案` → `异常·未计入成本` → `完整`。

## 8. 三成本

对每个订单：

- `best` = 全部供应商中完整方案的最低价；`worst` = 最高价；`current` = 当前选中方案金额。
- 人工放行且有效（已放行 + 来源为人工指定/人工填写单价 + 金额非空）→ 计入 `current` 与 `covered`，**不计入 best/worst 基准**。
- 红级阻断或当前勾选下不可行 → `blocked`，不计入成本。
- 无任何可用方案 → `no_plan`。
- 不变量：`covered + no_plan + blocked = total`。
- `gap = current - best`，可为负；当 `covered < best 覆盖票数` 时显示「不可比」。

## 9. 人工改价与放行

### 9.1 改箱/改供应商（不改变 `complete`）

- 校验：单元存在且唯一；箱数为正整数；所选箱型在该供应商该温区组有体积档映射与线路报价。
- 不校验：体积是否装得下、`max_qty`、白名单、是否超配（允许人工超配）。
- 只重算该票；其他票的金额与发运行不变；校验失败零写入。

### 9.2 人工指定 / 人工填写单价（放行）

- 逐温区段：`box_id` 必填、`n_boxes` 正整数；单价为空走真实费率，否则必须是正数。
- 金额 = `(单价 × 箱数).quantize(0.01)`；`source = 人工填写单价 | 人工指定`。
- `released = true`；不改领域层 `complete`；人工票计入当前成本与覆盖票数，不进 best/worst 基准。
- 重复温区拒绝；其他供应商按同一段规格用各自费率试算，缺报价则其金额置空。

## 10. 干净实现有意修正的点

| 原型行为 | 新系统 | 理由 |
|---|---|---|
| 单行多温区：领域判红、界面拆分 | 统一红级并进入 excluded | 法规与契约都是「一行一个温区」 |
| 小数数量静默截断 | 拒绝 | 数量是正整数 |
| `-25~-15` 解析失败 | 支持字面负号 | 数据健壮性 |
| 重复费率首行胜出 | 导入期拒绝 | 不留隐性歧义 |
| 容量行后写覆盖 | 同键取最小，矩阵/几何不混用 | 消除迭代顺序依赖 |
| `best/worst` 两处口径不同 | 统一为「完整方案或已放行人工票」 | 同一指标一个定义 |
| 发运行可来自不完整方案 | 只取完整方案或已放行票的发运行 | 预约单不能带残缺方案 |

## 11. 待业务确认（默认沿用原型）

1. 报价生效日期、币种、含税是否参与筛选（默认只记录）。
2. `tax_included=UNKNOWN` 是否阻断计价（默认不阻断）。
3. 人工补录费率文件是否纳入首版（默认不做，改价走逐票人工指定）。
4. 35 列订单是否需要「按单起点」（默认只有批次起点）。
5. 排序是否应改为体积装载率优先（默认沿用件数装载率）。
