# UAT 临床迁移 P1

临时分支 `codex/uat-clinical-p1` 从 `refactor-commercial` 的 `017254e` 建立，以 `refactor-v2` 的 `ce17f9b` 为临床基线。P1 用于兼容性验收，不代表内网已升级。

## 代码边界

| 范围 | 来源与约束 |
|---|---|
| `apps/clinical/`、`packages/` | 引入 Dev 临床前后端、领域测试，以及装箱、表格和界面共享包。保持统一路径，便于后续移植单个修复。 |
| `apps/portal/`、启动器、构建脚本 | 门户和临床采用 Dev 的独立构建。UAT 保留原 Streamlit 就绪检查与跳转、旧书签、内网 HTTP 主数据编辑以及网关路径。 |
| `commercial-logistics/` | 沿用原项目、账号和输入目录。独立进程和依赖，未引入 Dev 的 `apps/commercial`。 |
| `packaging/offline/` | 保持端口 8501、项目名 `alds-intranet` 和临床卷。使用独立镜像标签，便于回退。 |

## 并行开发

`ALDS-UAT` 继续检出可发版的 `refactor-commercial`。`ALDS-Dev` 继续在 `refactor-v2` 开发商业化。迁移验收使用 `ALDS-UAT-P1`，各自安装依赖，不共享数据库、账号文件或运行目录。

并跑时为每个工作树配置独立的根目录 `.env`。下面是一组 P1 本机示例。Vite 还会占用紧邻的下一个端口。根目录 Compose 默认使用相同的本地镜像标签，若同时重建多套本地容器，应为各套覆盖不同的镜像名。

```dotenv
COMPOSE_PROJECT_NAME=alds-uat-p1
ALDS_PORT=18965
ALDS_COMMERCIAL_PORT=8521
ALDS_VITE_PORT=5193
ALDS_DATA_DIR=../alds-uat-p1-data
```

## 验收与后续同步

1. 在临时工作树执行[发布自检](../delivery/release-checklist.md)。按[离线指南](../../packaging/offline/README.md)用独立主机和备份副本演练升级与回退。
2. 核对临床主数据、个人列偏好、示例测算、人工改价及两类导出。通过原路径验证商业化登录、文件上传页面和 WebSocket。业务样本验收与发版单独安排。
3. 验收通过后再把 P1 合入 `refactor-commercial`。不要将整条 P1 分支合入 Dev，避免覆盖商业化、门户集成或部署配置。
4. 后续临床需求从 UAT 的共同基线开始，业务代码和测试放在同一提交。尽量将 UAT 专属入口及部署改动另行提交。Dev 工作树用 `git cherry-pick -x <临床提交>` 同步，重跑两侧测试。共享包变更还需复测 Dev 商业化调用方。

检查两侧差异时可执行 `git diff --stat refactor-v2 HEAD -- apps/clinical packages`。启动器、服务入口和内网兼容代码存在有意差异，业务规则和数据格式应保持一致。
