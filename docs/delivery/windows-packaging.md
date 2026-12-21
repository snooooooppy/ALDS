> 历史资料。P2 起停止 Windows 免安装包发布，现使用 Docker 部署。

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

`smoke.py` 使用临时数据目录启动打包程序，验证 50 票示例订单全部计价，并查询三维预览任务的单箱详情，检查引擎标识为 `Packvium 1.13.0` 且摆放坐标非空。

Windows 上的检查使用系统自带的 Windows PowerShell 和 `Get-CimInstance`，只统计由本次工作台启动的计算子进程。少于 4 个逻辑处理器时应有 1 个计算进程，达到 4 个时预期有 2 个。辅助进程无法启动时，脚本会记录回退并继续验证单进程测算。未找到计算进程、进程数超过上限、工作台异常退出或正常关闭后仍有计算进程残留都会导致检查失败。

## CI

`.github/workflows/windows-release.yml` 在 `windows-latest` 上运行测试、构建前端、调用打包脚本并上传 artifact。触发方式：手动或推送 `v*` 标签。

## 运行行为

- 默认 `127.0.0.1:18765`，端口占用自动顺延。
- 启动前探测同端口是否已有 ALDS 实例；有则直接打开，避免并发写本地数据。
- 浏览器在健康检查通过后自动打开。
- 退出时提示：当次订单与模拟结果会清除。
