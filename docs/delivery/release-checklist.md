# UAT 发布自检清单

在仓库根目录执行。仅使用模拟订单、报价和专用测试账号。

```bash
uv sync --extra dev --locked
(cd web && npm ci && npx playwright install chromium)
uv run python tests/run_all.py
(cd web && npm run test:e2e)
uv run python scripts/build_initial_data.py --check
```

## Ubuntu 24.04 AMD64 离线验收

构建完成后，在本机用 `uv run pytest tests/api/docker_check.py` 验收三个离线镜像。运行条件见[测试说明](../../tests/README.md)。个人账号包另跑 HTTPS、HTTP 试验、旧镜像回退及五人并发用例。部署前记录镜像摘要、挂载来源、卷空间和备份结果，核对受控试验范围，先单人再扩围。

1. 按[内网离线部署](../../packaging/offline/README.md)构建和校验压缩包。在独立测试主机上验证从空卷启动、管理员直接登录、自助注册和重复部署。保留旧卷、旧包与备份。
2. 运行 `bash check.sh`，核对未登录时商业化返回 302 和各健康检查结果。在浏览器通过同一服务器 IPv4 的 8501 端口打开门户、临床主数据深链接和商业化上传页。
3. 核对新库产品、规格、报价和待补数量。载入临床示例，确认 64 行、50 票，运行模拟，调整一票、校验、提交、下载模拟结果和预约单。核对金额、报价和箱型，退出示例后复核原主数据。
4. 从已登录的门户打开商业化，确认上传界面可用且 WebSocket 持续连接。准备配套模拟数据后复核运输优化结果。
5. 先导出需要的结果再重启，确认主数据和偏好持久化、临时会话清空。按离线指南演练回退，保留旧包、配置和配套备份。

## 业务确认

- 复核脱敏模板、线路时效、运输温区与箱型匹配。
- 核对人工单价、异常放行与成本统计口径。
- 确认维护窗口、访问范围和备份保留要求。
