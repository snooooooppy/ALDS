# UAT 与 Dev 并行开发和临床同步

## 日常分工

| 工作树 | 本地分支 | 交付范围 |
|---|---|---|
| ALDS-UAT | `refactor-commercial` | 临床优化、原 Streamlit 商业化兼容、Ubuntu 内网离线包 |
| ALDS-Dev | `refactor-v2` | 新商业化、OCR、联合回归及商业化独立验收 |

临床改动先在 UAT 完成，再逐条带到 Dev。Dev 发现临床问题时也先在 UAT 复现、修复。保留两边各自的门户、启动器、部署和商业化实现。不要整分支互相合并或覆盖目录。两个工作树共享 Git 历史，各自维护依赖、`.env`、账号挂载和数据卷。

以下命令在注明的工作树根目录执行，示例假定两个目录相邻。开始前确认分支、工作区和上游进度。当前本机 UAT 的门户和 Streamlit 使用 18865、8511，取值由本机 `.env` 决定。Dev 日常网关默认 8501。内网服务器仍使用其 IPv4 的 TCP 8501。

```bash
git worktree list
git fetch origin
git status -sb
git branch -vv
python3 scripts/clinical_sync.py check
```

脚本只读本地分支，不执行 fetch、pull、push 或部署。fetch 只更新远程跟踪引用。若本地落后，在对应工作树核对改动后执行 `git pull --ff-only`，分叉时先人工处理。工具依赖完整 Git 历史及两条本地分支，建议 Python 3.12。

本地临床联调可在 UAT 运行 `docker compose up -d --build --wait`，用 `docker compose ps` 核对实际端口。旧商业化登录需在本机的 compose.override.yaml 将获准的账号文件只读挂到 commercial 服务的 /app/user_config.json，示例见下方。不要提交账号、输入表或本机配置。停止 UAT 使用 `docker compose down`，保留卷。

```yaml
services:
  commercial:
    volumes:
      - type: bind
        source: ../ALDS/commercial-logistics/user_config.json
        target: /app/user_config.json
        read_only: true
        bind:
          create_host_path: false
```

## P3.1 应用边界

- 首次切换后在两个工作树分别执行 `uv sync --extra dev --locked`，再按下方步骤构建前端。日常使用 `uv run alds`。工作区入口放在 `infrastructure/integration/alds_integration/`，UAT 管理本机 Streamlit 进程与就绪跳转，Dev 提供新版商业化静态页面。Dev 的商业化 API 由独立后端提供。
- `uv run alds-clinical --no-browser` 单独运行临床服务，直接打开其 `/clinical/`。此入口不注册商业化路由。两边共用临床配置、旧书签跳转和内网 HTTP 编辑逻辑。UAT 集成入口仍默认使用 Vite 5183，Dev 使用 5173，可用 `ALDS_VITE_PORT` 覆盖。
- 服务器由各自网关分流。UAT 保留离线包和 Streamlit，Dev 保留新版商业化容器。集成测试放在 `tests/integration/` 和 `web/e2e/integration/`。两套 Docker 验收分别准备网关，再运行同一份临床发运测试。

## 读懂差异

- `check` 以 Dev → UAT 显示文件状态。A 表示 UAT 独有，D 表示 Dev 独有，M 表示不同。用 `check --diff` 看所有差异的补丁。每侧最多列出 10 条相关历史，可能包含已移植的提交，需逐条查看。未提交文件只列状态，分别用 `git diff`、`git diff --cached` 检查。
- 逐文件比较 `apps/clinical/`、`packages/`、`tests/`、`web/e2e/` 的内容和文件模式。排除两处 integration 目录、测试说明、商业化专用浏览器用例与工作台隔离用例。精确范围见 [SCOPE](../../scripts/clinical_sync.py)。门户、集成层、商业化、根依赖清单和锁文件、部署、文档等需另行评审。
- P3.1 已统一原有 6 个临床文件和 6 个测试文件涉及的共用逻辑。历史起点仅限制可移植的提交和日志范围，不豁免差异。不要通过改动起点或排除临床文件来消除告警。
- 退出码 0 表示范围内完全一致且工作树无相关改动，1 表示存在差异或未提交改动，2 表示检查条件不满足或同步被拒绝。先核对原因再同步，文件一致后仍须双侧回归。

## 临床需求与提交

1. 在 UAT 开始前跑一次检查，记录已有差异。用合成订单和报价复现问题，补回归测试，再实现修复。金额使用 Decimal，API 返回定点字符串。
2. 修改接口模型后执行 `(cd web && npm run api:types)`，将生成的 OpenAPI 和类型文件随临床代码一起提交。共享包尽量单独提交，评估 Dev 商业化的装箱、表格和界面调用方。根依赖或锁文件如有变化，在两侧各自安装和验证。
3. 在 UAT 根目录执行以下检查。首次或依赖变化时先运行 `uv sync --extra dev --locked` 和 `(cd web && npm ci && npm run build)`。从旧目录迁移时，如果 `(cd web && npm prefix)` 仍指向 web，先移走旧的 web/node_modules，再安装并重建 web/dist。

```bash
uv run pytest tests/api/test_full_flow.py tests/test_clinical_sync.py
uv run python tests/run_all.py
(cd web && npm run test:e2e)
git status --short
git diff --check
```

4. 按文件暂存一个可独立移植的临床修复及其测试。用 `git diff --cached` 复核后提交，记录 `git rev-parse HEAD`。按项目约定更新 CHANGELOG，分支专属文档、入口、部署和日志另行提交。若走临时需求分支，先将已验收提交合入本地 refactor-commercial 再检查。不要使用整包混合提交做自动同步。

## UAT → Dev 同步

在 **ALDS-Dev** 根目录执行。先确定实际临床提交，多个提交按依赖顺序逐个处理。

```bash
python3 scripts/clinical_sync.py check --diff
git log --oneline feb5e11..refactor-commercial -- apps/clinical packages tests/api web/e2e
printf '输入已核对的 UAT 临床提交 SHA '
read -r sha
git show "$sha"
python3 scripts/clinical_sync.py sync "$sha"
```

默认只预览。确认提交和目标分支后执行以下命令。涉及共享包时预览和执行都需追加 `--include-shared`，完成后还要验证 Dev 商业化。两边工作树都要干净，包括范围外的改动。

```bash
python3 scripts/clinical_sync.py sync "$sha" --apply
git log -1 --format=full
python3 scripts/clinical_sync.py check
uv run python tests/run_all.py
npm run test:e2e
```

- 脚本仅可在 Dev 写入，通过 `git cherry-pick -x` 保留来源。它检查 UAT 历史起点之后的单父提交、变动路径和 Dev 文件起点。重复应用、缺失同文件前置变更、跨边界重命名、范围外文件都需人工处理。不同文件之间的依赖仍需人核对。
- 如果脚本提前拒绝，先查 `git status`，不要重置工作树。混合提交或兼容层改动在 Dev 用 `git show "$sha" -- 路径` 对照手工移植业务部分，补齐测试并在提交说明记录源 SHA。若 Git 报告正在移植且出现冲突，核对后用 `git add` 和 `git cherry-pick --continue`，或用 `git cherry-pick --abort` 取消本次移植。已提交的错误移植可用 `git revert` 撤销对应 Dev 提交。
- Dev 回归通过后独立推送 `git push origin refactor-v2`。记录源 SHA、目标 SHA、测试结论、剩余偏差和负责人。每次临床提交后、两边发版前和最终整合前都运行检查。临床紧急发版可以先行，未同步项保留到 Dev 验证完成。

## 两条发布路径

**UAT 内网发版**。在 ALDS-UAT 使用该分支的 `docs/delivery/release-checklist.md` 和 `packaging/offline/README.md`。临床修复和旧商业化回归通过后即可独立交付。核对 Git 状态干净并归档旧压缩包和校验文件，打包脚本会复用文件名和镜像标签。

```bash
git status -sb
git rev-parse HEAD
git push origin refactor-commercial
uv sync --extra dev --locked
ALDS_TEST_USERS_FILE="$PWD/../ALDS/commercial-logistics/user_config.json" bash packaging/offline/build.sh
(cd dist && shasum -a 256 -c alds-office-ubuntu24.04-amd64.tar.gz.sha256)
```

示例使用主仓库中获准的四个测试账号。包内有明文配置，禁止提交 Git，限受控内网传递。先在独立 Docker 环境执行 `uv run pytest tests/api/docker_check.py`，本机 8501 已被 Dev 占用时换测试主机。记录提交号和 SHA-256。升级前导出会话并备份数据库，保留原卷、.env、config 和 input_tables。按离线指南部署，验证七个 HTTP 200、临床测算与两类导出、商业化登录和上传。回退时停止新版，用上一版包及配套配置和备份恢复，禁止删除数据卷。

**Dev 商业化验收**。在 ALDS-Dev 先跑 `uv run pytest apps/commercial/tests` 及前述全量检查。使用独立验收卷，避免改动日常 Dev 网关。OCR 与后续部署配置参见该分支的 `docs/migration/p2-docker.md`。

```bash
docker compose -f compose.uat.yaml up -d --build --wait
docker compose -f compose.uat.yaml ps
# 在 http://127.0.0.1:18509/commercial/ 验收，完成后停服
docker compose -f compose.uat.yaml stop
```

Dev 的商业化验收不替换内网 Streamlit。最终切换前逐项关闭待同步差异，复测共享包、业务样本、数据库迁移、离线部署和回退，再单独审批统一版本。
