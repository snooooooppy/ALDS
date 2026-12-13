# 本机安全约束

## 监听范围

- 仅监听 `127.0.0.1`；启动器默认端口 18765，被占用时顺延。
- Host 头只接受 `127.0.0.1` / `localhost`，其他值返回 400。
- 正式打包版关闭 `/docs`、`/redoc`、`/openapi.json`。

## 写请求防护

- 应用启动时生成随机会话令牌；`GET /api/v1/session` 返回。
- 所有 `POST / PUT / PATCH / DELETE` 的 `/api/v1` 请求必须带 `X-ALDS-Token`，否则 403。
- 若请求带 `Origin`，必须与当前 Host 同源（开发额外允许 5173）；否则 403。
- 前端 `httpClient` 在首次写请求前自动获取并缓存令牌。

说明：首版无账号体系，令牌用于阻断浏览器跨站伪造，不是多用户鉴权。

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
