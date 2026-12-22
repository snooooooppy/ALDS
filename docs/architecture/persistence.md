# 本地持久化

## 目录

```text
%LOCALAPPDATA%/ALDS/          # 非 Windows 为 ~/.local/share/alds
├── data/alds.db              # SQLite 主库
├── backups/                  # 自动/手动备份，保留 14 份
├── logs/alds.log             # 轮转日志
└── temp/                     # 临时文件
```

可通过 `ALDS_DATA_DIR` 覆盖根目录。

## 表结构

| 表 | 用途 |
|---|---|
| `dataset_version` | 不可变数据版本：kind、version、列、行 JSON、来源文件、sha256 |
| `master_change` | 各表业务键、时间、操作、变更前后值、版本与来源 |
| `preference` | 订单列偏好、温区字典与高级测算设置 |
| `schema_meta` | 结构版本 `2` 和主数据初始化标记 `4` |

个人账号模式另有以下协作表。初始化标记为 `schema_meta.collaboration=1`，当前公共快照由 `schema_meta.master_head` 指向。

| 表 | 用途 |
|---|---|
| `master_snapshot` | 前版、操作者、时间、来源、各表版本与校验值、温区和计算设置。通过 `master_change.snapshot` 关联变更 |
| `order_batch`、`order_revision` | 本人批次、文件元数据和逐版规范化订单、原票与行标识、临时尺寸、公共快照引用。不保存原文件 |
| `private_draft` | 按账号与对象区分主草稿和冲突副本。清空保留修订号，防止过期写入 |
| `calculation_job` | 队列顺序、批次版本、公共快照、参数、引擎版本、执行权、心跳和原始推荐。已验证的压缩布局随结果保存 |
| `calculation_request` | 账号与请求键唯一，多次重发可指向同一任务 |
| `shipment_plan`、`ticket_change` | 成功任务对应一份 SIM 方案，按方案存勾选版本，按票存修订、调整和草稿前值 |
| `shipment_report`、`shipment_request`、`report_file` | 每份方案至多一次 RPT 确认，保存选票版本、归属、请求键、两份原件和 SHA-256 |
| `confirmed_ticket`、`confirmed_current_ticket`、`related_batch` | 原票按来源批次唯一占用。每份确认另存全部当前票键供跨批查重。继续批次继承来源，业务修订另起来源并保留关联 |

- 数据实际变化时按 `kind` 递增 `version`，旧版本保留用于追溯。
- 行数据以 JSON 文本保存，导入时已统一为内部英文字段。
- 连接启用 WAL、`busy_timeout=5000` 与外键检查。

## 事务与失败语义

- 多文件先全部读取、映射、去重校验，再写一次新版本。
- 任一步失败直接抛业务错误，不产生新版本；页面继续读旧版本。
- 三张业务表清空时新增空版本，先检查引用，再记录逐条删除日志。

## 业务数据初始化

新工作区在同一事务中加载三份模板快照。初始化标记从 `3` 升至 `4` 时，系统仅将当前箱型规格的六个业务字段写入新版快照，保留产品、报价、温区字典和测算设置。更早版本按三份模板重新初始化，重置温区字典及旧版装箱规则，保留用户列偏好。后续启动依据初始化标记跳过加载。生成与复核步骤见[主数据契约](../data-contracts/dataset-contracts.md)。

## 结构升级与备份

- P7 将 `schema_meta.plans` 从 1 升为 2。先备份至 `before-ticket-keys`，再从归档的 `shipment_report.revisions` 回填当前票键，包括文件已过期的记录。原票占用不变。

- 启动时读取 `schema_meta.schema_version`；与当前版本不一致且库非空时，先在线备份再建表/升级。
- 结构版本变化或手动调用时，使用 `sqlite3` 在线备份临床库并校验。手动备份默认轮换 14 份数据库文件。个人账号正式报表随数据库备份。内存工作区不进入备份。
- 个人账号首次启用 P5 前备份到 `before-governance`，标记 `schema_meta.governance=1`。新增停用项、方案活动和结束时间、报表过期标记及每日维护记录。独立维护进程按业务日备份至 `backups/daily`，副本和恢复步骤见[离线说明](../../packaging/offline/README.md)。
- 命令行：

```bash
alds-backup                    # 备份到默认 backups/
alds-backup --restore 路径.db  # 从单文件备份恢复到空目录，应用须退出
```

## 边界

- 个人账号正式工作区运行一个 API、一个独立执行器和一个维护进程，使用同一本地 SQLite 库。新增队列表前备份到 `before-calculations`，初始化标记为 `schema_meta.calculations=1`。恢复整库时先停这三项服务。恢复命令撤销会话，将排队和执行中的任务置为中断，取消中的任务置为已取消。
- 本机、共享模式及示例仍使用内存订单与测算。个人账号首次迁移方案表前备份至 `before-plans`，标记为 `schema_meta.plans=1`。P3 成功任务自动补建方案。P3 仅存在内存中的调整和报表须在升级前导出。
