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

`uv run python scripts/capture_prototype_baseline.py` 可复跑冻结原型基线。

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
2. 首次使用导入供应商报价、箱型规格、产品尺寸和 35 列订单，按需导入装箱数量限制。
3. 运行模拟 → 调整一票 → 校验 → 提交 → 下载两类 Excel。
4. 关闭应用，重新启动：基础数据与列偏好仍在，订单与模拟结果已清空。
5. 再次双击：应打开已运行实例，而不是启动第二个进程。
6. 断网、非管理员、中文路径下重复 1–5。

## 人工确认（试点前）

- 真实报价与供应商模板验收
- 线路、标准温区、箱型计价容积和报价区间匹配准确性
- 人工单价、异常放行与成本统计口径
- 真实脱敏订单推荐结果对照
- Windows 终端兼容性与签名
- 本地备份与保留要求
