# 测试夹具

- `orders_35.csv`：35 列中文表头订单，2 行；用于 `tests/api/test_orders_api.py`。
- `orders_34.csv`：旧 34 列格式，含合并的 `backup收货人及电话` 列，1 行；用于验证上传时自动拆列。

均为模拟数据。数据契约见 `src/alds/domain/schema.py` 与 `docs/data-contracts/dataset-contracts.md`。
