# 发布自检清单

## 自动化

```bash
uv run pytest tests/api/test_full_flow.py
uv run python tests/run_all.py
(cd web && npm run test:e2e)
docker compose -f compose.yaml build
uv run pytest tests/api/docker_check.py
```

运行 `uv run python scripts/benchmark_simulation.py` 复核 50 票内置示例。打开「3D 预览 → 校验明细」，确认装箱引擎显示 `Packvium 1.13.0`。

## Docker 验收

1. 按[部署手册](../migration/p2-docker.md)核对项目名、端口、卷和库版本。更新前导出当前临床任务，保存并验证卷外备份。
2. 从首页进入两个工作台，刷新临床深链接，确认静态资源、健康检查和返回入口可用。
3. 在隔离环境使用合成订单完成测算、三维预览、调整、校验、提交及两类 Excel 下载。检查跨来源写入及错误令牌均被拒绝。
4. 单独重建一个应用，确认门户与另一个工作台仍可用。临床重启后主数据与列偏好仍在，临时任务清空。
5. 在副本上演练备份恢复，确认版本不兼容时启动中止。

## 人工确认（试点前）

- 真实报价与供应商模板验收
- 供应商、线路、运输温区与箱型匹配，报价的线路时效为正数
- 人工单价、异常放行与成本统计口径
- 真实脱敏订单推荐结果对照
- 内网访问范围、浏览器兼容性和容器健康状态
- 本地备份与保留要求
