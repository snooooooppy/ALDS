# 原型验收记录

[冻结原型基线](baseline/prototype-baseline.json)保留当时的执行结果、日志摘要和产物哈希，用于核对迁移前的行为。原型源码已移出仓库，当前测试不再生成或覆盖这份记录。

临床回归用例与业务规则的对应关系见[领域迁移说明](../../docs/migration/domain-migration.md)。从仓库根目录运行以下命令检查当前实现。

```bash
uv run pytest apps/clinical/tests/domain tests/api/test_full_flow.py
```
