# ALDS Agent Guidelines

ALDS is a local workbench for selecting cold-chain shipping boxes and comparing supplier quotes. Use synthetic orders and quotes only.

## Architecture
- `apps/clinical/backend/src/alds/`: `domain/` (packing & pricing rules), `application/` (workflow orchestration), `api/` (FastAPI routes & schemas), `adapters/` (SQLite, spreadsheets, Packvium).
- `apps/clinical/web/src/`: `pages/` (React pages), `modules/` (feature groups), `services/` (API clients).
- `apps/portal/` and `packages/`: portal and shared components. `commercial-logistics/` runs the UAT Streamlit app independently.

## Critical Rules
- **Money math**: Always use Python `Decimal` for cost calculations and send fixed-point strings to the UI.
- **API contract**: After changing API schemas, run `npm run api:types` in `web/` and commit both files in `apps/clinical/web/src/services/generated/`.
- **Changelog**: After completing a confirmed change, prepend a concise entry to `CHANGELOG.md` under `## [Unreleased]` (`Added`/`Changed`/`Fixed`; skip for docs-only or unconfirmed edits).
- **Commands**: Run `uv` from repo root; run `npm` from `web/`. Backend defaults to `127.0.0.1:18765`.

## Verification
- Full check: `uv run python tests/run_all.py` (lint, format, types, pytest, Vitest, web build, API contract).
- Cross-layer changes (simulation/submission/export): start with `tests/api/test_full_flow.py`.
- E2E (separate): `npm run test:e2e` in `web/`.

## 本机构建后的公开发布

- 本机完成 UAT 软件或 Docker 离线交付包构建并通过验收后，Agent 在同一次任务内主动发布并输出链接。用户要求仅本地构建时跳过。日常开发编译、测试镜像和中间产物不发布。
- 按包内 RELEASE.txt 的阶段和 Git 提交归档到 `dist/P8-<提交前7位>/`（阶段随版本调整）。放入本次完整包、增量包（如有）、各自同名的 `.sha256`、当版《升级说明.md》和《验收清单.md》。升级说明写明增量包文件名与适用基线。仅有完整包时可使用随包安装说明。核查包内外均无私钥、真实凭据、业务数据和内部日志，禁止整目录上传 dist。
- 在 ALDS-UAT 根目录执行 `python3 packaging/offline/publish.py`。默认使用当前提交的 P8 包，其他阶段或指定已构建版本可传入版本目录名。加 `--dry-run` 仅在本地预检。从本仓库的本地 Git 配置读取 SSH 目标 `alds.publishHost`、发布根目录 `alds.publishDir` 和 HTTPS 下载根地址 `alds.publishBase`。主机配置仅保存在本机。同版同内容可重复执行，冲突时保留原版，查清原因后使用新版本。
- 公网验证通过后，返回下载站的版本目录及每个部署包、校验文件和说明文档的直链。区分增量升级和全新安装，说明适用范围。失败时说明未完成的步骤，禁止把预览链接当作发布成功。
