# Windows 打包与发布

## 产物

```text
dist/release/ALDS-v<版本>-windows-x64.zip
dist/release/ALDS-v<版本>-windows-x64.zip.sha256
```

zip 内：

```text
ALDS/
├── ALDS.exe
├── _internal/            # Python 运行时、依赖、web/dist
├── 使用说明.txt
├── 版本说明.md
└── THIRD-PARTY-NOTICES.txt
```

## 构建

PyInstaller 不支持跨平台生成 Windows exe，必须在 Windows 上构建：

```powershell
uv sync --extra dev --extra packaging
cd web
npm ci
npm run build
cd ..
uv run python packaging/windows/build.py --skip-web-build
uv run python packaging/windows/smoke.py build/windows/ALDS/ALDS.exe
```

`build.py` 会：

1. 校验 `web/dist`；
2. 以 `packaging/windows/alds.spec` 生成 onedir 版 `ALDS.exe`；
3. 复制使用说明、版本说明与第三方依赖清单；
4. 压缩 zip 并写入 SHA-256。

Packvium 随应用一起打包，在本地子进程中计算。打包配置保留 Python 包的版本元数据，供单箱详情返回引擎版本。`THIRD-PARTY-NOTICES.txt` 包含 Packvium 的版本和 MIT 许可全文。

`smoke.py` 使用临时数据目录启动打包程序，载入示例并执行三维校验。脚本会查询预览任务的单箱详情，检查引擎标识为 `Packvium 1.13.0` 且摆放坐标非空。

## CI

`.github/workflows/windows-release.yml` 在 `windows-latest` 上运行测试、构建前端、调用打包脚本并上传 artifact。触发方式：手动或推送 `v*` 标签。

## 运行行为

- 默认 `127.0.0.1:18765`，端口占用自动顺延。
- 启动前探测同端口是否已有 ALDS 实例；有则直接打开，避免并发写本地数据。
- 浏览器在健康检查通过后自动打开。
- 退出时提示：当次订单与模拟结果会清除。
