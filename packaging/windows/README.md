> 历史资料。P2 起停止 Windows 免安装包发布，现使用 Docker 部署。

# Windows 免安装打包

PyInstaller 不能跨平台生成 Windows exe，必须在 Windows 或 GitHub Actions 上执行。

## 本地（Windows）

```powershell
uv sync --extra dev --extra packaging
cd web
npm ci
npm run build
cd ..
uv run python packaging/windows/build.py --skip-web-build
uv run python packaging/windows/smoke.py build/windows/ALDS/ALDS.exe
```

冒烟测试使用独立临时数据目录，检查 50 票示例测算、计算子进程数量、三维预览和退出清理。详见[打包与发布](../../docs/delivery/windows-packaging.md)。

产物：

```text
dist/release/ALDS-v<版本>-windows-x64.zip
dist/release/ALDS-v<版本>-windows-x64.zip.sha256
```

zip 内包含 `ALDS.exe`、`_internal/`、使用说明、版本说明与第三方依赖清单。

## GitHub Actions

打 `v*` 标签或手动触发 `.github/workflows/windows-release.yml`，在 `windows-latest` 上运行测试、构建前端、PyInstaller 打包并上传 artifact。

## 说明

- 应用默认监听 `127.0.0.1:18765`；端口被占用时自动顺延。
- 若已有 ALDS 实例在默认端口运行，启动器会直接打开该实例，避免两个进程写同一份本地数据。
- 打包后 `web/dist` 位于 `_MEIPASS/web/dist`，由 FastAPI 同源托管。
