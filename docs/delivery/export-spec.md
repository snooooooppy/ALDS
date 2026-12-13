# 导出说明

## 前置条件

导出只读会话中**已保存**的结果，不重新模拟、不重新计价。必须同时满足：

1. 会话未过期；
2. 校验无阻断项；
3. 方案已提交（`POST /simulations/{id}/commit`）。

任何单票保存都会撤销提交状态，需重新校验并提交后才能再次导出。

## 模拟结果（5 sheet）

| sheet | 内容 |
|---|---|
| 异常内容 | 无完整方案、红级阻断（excluded / FATAL rejects）、需处理说明 |
| 比价情况 | 每票 × 每供应商：金额、推荐/选中、箱型信息、异常说明 |
| 成本最优 | 全集供应商逐票最低价明细 + 合计 |
| 成本最差 | 全集供应商逐票最高价明细 + 合计 |
| 成本汇总 | `costs.summary_rows` 单一真源：最优/当前/最差/差额/覆盖票数 |

页面三成本与 sheet5 使用同一个 `summarize_costs` 结果。

## 预约单（Sheet1）

按《模拟结果订单信息.xlsx》输出 14 列。每票合并选择、供应商、申请人、方案编号、中心编号、状态和整票金额。药品按温区逐行列出 SAP 编码、名称、温区和数量。同一温区的单一箱型合并展示推荐箱型、箱数和单箱金额。混合箱型逐行列出各自数量与单价，不重复药品数量。

预约单只包含已计价（`amount` 非空）的发运行；红级阻断票不产生预约行。

## Excel 公式注入防护

外部导入的文本写入 Excel 前统一检查首字符：

- 以 `= + - @ TAB CR` 开头且不是纯数字 → 前加单引号，按文本写入；
- 负数金额（如 `-12.30`）保持原样，不误加前缀。

订单号、SAP 编码、电话等列设置为文本格式，保留前导零。

## 接口

| 方法 | 路径 |
|---|---|
| POST | `/api/v1/simulations/{id}/commit` |
| GET | `/api/v1/simulations/{id}/exports/simulation` |
| GET | `/api/v1/simulations/{id}/exports/appointment` |

导出返回 `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`，文件名含模拟编号前 8 位。
