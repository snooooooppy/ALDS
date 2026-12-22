# 双工作台分阶段迁移与验收

## UAT 分支当前范围

[UAT 临床迁移 P1](uat-clinical-p1.md) 聚焦临床代码对齐。原始路线图中的工作区改造、临床部署、前端共享和装载能力在本次迁移中一并接入。旧商业化服务仍需运行，独立商业化 React 和 FastAPI 的交付另行验收。

| 范围 | 本次迁移后应核对的行为 |
| --- | --- |
| 临床 | `apps/clinical/` 和 `packages/` 工作正常。用同一组合成订单对照费用、人工调整、提交与两类导出 |
| 门户 | `apps/portal/` 提供双入口。旧书签跳转至 `/clinical/`，刷新深链接可用，返回临床后保留会话 |
| 商业化 | 保留 `commercial-logistics/`。本机入口在 Streamlit 就绪后启用，服务未启动时临床可正常使用 |
| 前端联调 | 通过 `ALDS_VITE_PORT`（默认 5183）进入，下一端口供临床前端使用。Playwright 使用独立测试端口 18894 |
| 离线交付 | [办公网网关](../../packaging/offline/gateway.conf)沿用内网 IP 和 8501，分别验证临床 API、静态资源、原 Streamlit 登录、文件上传及重连 |

详细路由见[页面说明](../architecture/frontend-pages.md)。本地验收和服务器切换分别记录。升级前导出当前会话，保留既有镜像、配置、商业化输入资料和临床卷外备份，在隔离副本上核验数据兼容性及回退。

## 后续开发与历史路线

临床同步、测试入口及独立发版统一见[双分支操作说明](clinical-sync.md)。

原双工作台 P0–P8 路线中的商业化空壳、独立业务库与 Streamlit 退役安排不适用于当前 UAT。历史验收和回退表保存在[原提交](https://github.com/snooooooppy/ALDS/blob/2803b2edfbb6d7a5865367904e7d1ed418df2cab/docs/migration/dual-workbench.md)。离线可用 `git show 2803b2e:docs/migration/dual-workbench.md` 查阅。
