# 发布自检清单

## 自动化

```bash
uv run ruff format --check src tests
uv run ruff check src tests
uv run mypy src/alds
uv run pytest

cd web
npm run format:check
npm run lint
npm run typecheck
npm test
npm run build
npm run api:check
```

运行 `uv run python scripts/benchmark_simulation.py` 复核 50 票内置示例。打开「3D 预览 → 校验明细」，确认装箱引擎显示 `Packvium 1.13.0`。

## 打包（Windows / CI）

```powershell
uv sync --extra dev --extra packaging
cd web; npm ci; npm run build; cd ..
uv run pytest
uv run python packaging/windows/build.py --skip-web-build
```

产物：

- `dist/release/ALDS-v<版本>-windows-x64.zip`
- `dist/release/ALDS-v<版本>-windows-x64.zip.sha256`

## 离线冒烟（Windows 干净环境）

1. 解压 zip，双击 `ALDS.exe`；浏览器自动打开 `127.0.0.1:18765`。
2. 在新工作区核对 209 个可用产品、15 条可用箱型规格和 2,280 条可用报价。确认缺少线路时效或对应箱型的报价显示待补，再导入 35 列订单。
3. 运行模拟 → 调整一票 → 校验 → 提交 → 下载两类 Excel。
4. 关闭应用，重新启动：基础数据与列偏好仍在，订单与模拟结果已清空。
5. 再次双击：应打开已运行实例，而不是启动第二个进程。
6. 断网、非管理员、中文路径下重复 1–5。

## 人工确认（试点前）

- 真实报价与供应商模板验收
- 供应商、线路、运输温区与箱型匹配，报价的线路时效为正数
- 人工单价、异常放行与成本统计口径
- 真实脱敏订单推荐结果对照
- Windows 终端兼容性与签名
- 本地备份与保留要求
