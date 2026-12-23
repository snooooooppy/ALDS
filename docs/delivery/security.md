# 本机安全约束

本节描述本机临床服务。内网交付通过[离线网关](../../packaging/offline/README.md)公开指定 IPv4 的 8501 端口，临床后端校验公开地址和端口，禁用网页关机接口。内网门户统一登录，商业化页面和 WebSocket 由网关校验会话。旧灰度临床工作区共享，新版可用 HTTPS 个人账号，另支持仅限模拟数据的显式 HTTP 试验模式，见[隔离范围与放行条件](../multi-user/release.md)。

## 监听范围

- 仅监听 `127.0.0.1`；启动器默认端口 18765，被占用时顺延。
- Host 头只接受 `127.0.0.1` / `localhost`，其他值返回 400。
- 正式打包版关闭 `/docs`、`/redoc`、`/openapi.json`。

## 写请求防护

- 应用启动时生成随机会话令牌；`GET /api/v1/session` 返回。
- 所有 `POST / PUT / PATCH / DELETE` 的 `/api/v1` 请求必须带 `X-ALDS-Token`，否则 403。
- 若请求带 `Origin`，必须与当前 Host 同源（开发额外允许本机门户端口 `ALDS_VITE_PORT`，默认 5183）；否则 403。
- 前端 `httpClient` 在首次写请求前自动获取并缓存令牌。

上述约束适用于本机工作区。内网版仅登录和注册允许同源匿名提交，网关对两个入口合并限流。默认管理员可直接登录，部署时应限制门户可达范围，避免他人使用默认凭据。自助注册账号没有管理员和共享主数据维护权限。

## 响应头

- `X-Content-Type-Options: nosniff`
- `X-Frame-Options: DENY`
- `Referrer-Policy: no-referrer`
- `Content-Security-Policy: default-src 'self'; ...`
- API 响应 `Cache-Control: no-store`

## 日志与隐私

- 日志只记录级别、模块、request_id 与操作摘要，不记录订单内容、个人信息或原始报价。
- 日志文件按 5MB × 5 轮转，位于本地数据目录。
- 运行时配置全部由后端读取；前端不包含密钥或外部服务地址。
