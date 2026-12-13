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
| `preference` | 用户偏好（当前为订单列显隐） |
| `schema_meta` | 结构版本，当前为 `1` |

- 每次导入按 `kind` 递增 `version`，旧版本保留用于追溯。
- 行数据以 JSON 文本保存，导入时已统一为内部英文字段。
- 连接启用 WAL、`busy_timeout=5000` 与外键检查。

## 事务与失败语义

- 多文件先全部读取、映射、去重校验，再写一次新版本。
- 任一步失败直接抛业务错误，不产生新版本；页面继续读旧版本。
- 清空操作删除该类别全部版本，需要显式 `DELETE` 请求。

## 结构升级与备份

- 启动时读取 `schema_meta.schema_version`；与当前版本不一致且库非空时，先在线备份再建表/升级。
- 备份使用 `sqlite3` 在线 backup API，不阻塞当前连接。
- 命令行：

```bash
alds-backup                    # 备份到默认 backups/
alds-backup --restore 路径.db  # 从备份恢复（应用应处于退出状态）
```

## 边界

- 首版单进程、单用户，SQLite 单写者；不引入多实例或远程数据库。
- 订单与模拟结果不落库，应用退出即清空。
