# UAT 临床迁移 P1

临时分支 `codex/uat-clinical-p1` 从 `refactor-commercial` 的 `017254e` 建立，以 `refactor-v2` 的 `ce17f9b` 为临床基线。P1 已在 `feb5e11` 合入 UAT，临时分支、工作树和验收环境已清理。内网升级单独安排。后续操作见[并行开发与临床同步](clinical-sync.md)。

## 代码边界

| 范围 | 来源与约束 |
|---|---|
| `apps/clinical/`、`packages/` | 引入 Dev 临床前后端、领域测试，以及装箱、表格和界面共享包。保持统一路径，便于后续移植单个修复。 |
| `apps/portal/`、启动器、构建脚本 | 门户和临床采用 Dev 的独立构建。UAT 保留原 Streamlit 就绪检查与跳转、旧书签、内网 HTTP 主数据编辑以及网关路径。 |
| `commercial-logistics/` | 沿用原项目、账号和输入目录。独立进程和依赖，未引入 Dev 的 `apps/commercial`。 |
| `packaging/offline/` | 保持端口 8501、项目名 `alds-intranet` 和临床卷。使用独立镜像标签，便于回退。 |
