# 免安装 exe 打包说明（v8）

日期：2026-12-08　｜　产物：`share/箱型推荐工作台_v8_免安装版.zip`（9.66 MB）

## 1. 环境

| 项 | 值 |
|---|---|
| Python | 3.12.10（64 位） |
| PyInstaller | 6.22.3 |
| openpyxl | 3.1.5 |
| 目标系统 | Windows 10/11 x64 |
| 构建方式 | `--onefile --console`（单文件，双击运行；保留控制台便于看地址/停止） |

## 2. 为 frozen 做的源码改动（`workbench.py`）

源码运行时资源与可写目录都在脚本旁边；PyInstaller 单文件会把资源解包到临时目录，因此拆成两个根：

```python
ROOT = _resource_root()   # frozen: sys._MEIPASS；源码: __file__ 所在目录
BASE = _writable_root()   # frozen: sys.executable 所在目录；源码: ROOT
DATA = ROOT / "data"
UPLOADS = BASE / "uploads"        # 上传数据必须在 exe 旁边，否则关掉即丢
TEMPLATES = BASE / "templates"    # 模板可写，启动时重新生成
HTML = ROOT / "workbench.html"
```

这样：

- `data/`、`workbench.html`、根目录空白模板从 `_MEIPASS` 只读；
- `uploads/`、`templates/`、导出产物落在 exe 同级，持久化；
- 源码运行行为不变（`BASE == ROOT`）。

## 3. 打包命令（在只含运行文件的 staging 目录执行）

```bat
python -m PyInstaller --noconfirm --clean --onefile --console ^
  --name 箱型推荐工作台_v8 ^
  --add-data "data;data" ^
  --add-data "templates;templates" ^
  --add-data "workbench.html;." ^
  --add-data "产品体积主数据_空白.csv;." ^
  --add-data "产品体积主数据_空白.xlsx;." ^
  --add-data "箱型几何规格_空白.csv;." ^
  --add-data "箱型几何规格_空白.xlsx;." ^
  --add-data "统一报价模板_空白.csv;." ^
  --add-data "统一报价模板_空白.xlsx;." ^
  --collect-all openpyxl ^
  --exclude-module PIL --exclude-module numpy --exclude-module pandas ^
  --exclude-module matplotlib --exclude-module scipy --exclude-module lxml ^
  --exclude-module aiohttp --exclude-module attrs --exclude-module certifi ^
  --exclude-module chardet --exclude-module charset_normalizer ^
  --exclude-module cryptography --exclude-module frozenlist ^
  --exclude-module multidict --exclude-module propcache --exclude-module psutil ^
  --exclude-module pydantic --exclude-module pydantic_core --exclude-module tqdm ^
  --exclude-module tzdata --exclude-module ujson --exclude-module yaml ^
  --exclude-module yarl --exclude-module win32 --exclude-module pywin32 ^
  --exclude-module tkinter --exclude-module test --exclude-module unittest ^
  workbench.py
```

## 4. 为什么排除这些模块

- `--collect-all openpyxl` 会把 openpyxl 的可选/测试依赖一起拉进来；本机环境中命中了 `PIL / numpy / pandas / lxml / aiohttp / cryptography / pydantic / yaml` 等，使 exe 从 **9.86 MB 膨胀到 54 MB**。
- 本工具只用到 openpyxl 的 xlsx 读写，不使用图片/DataFrame/网络客户端/加密库，因此逐项排除。
- 排除后 **9,862,132 字节**；实测 selftest 29/29、导出模拟结果/预约单、模板下载全部正常。

## 5. 实测（解压 zip → 双击 exe）

| 检查 | 结果 |
|---|---|
| `/api/ping` | 200 |
| `/api/selftest` | 29/29；v6 四组 + v7 15 条 |
| 载入示例 + 模拟 | 50 票；best/current/worst = 25143.26 / 25143.26 / 30018.16 |
| P134 两温区人工指定 | 200 / 520.80 |
| 导出模拟结果 / 预约单 | 200 / 合法 xlsx（内置 openpyxl） |
| 模板下载 | 200 / 合法 xlsx |
| 中文 exe 名 + 中文目录 | 正常启动 |
| 首次运行生成 | `uploads/`、`templates/` 在 exe 同级 |

## 6. 已知限制 / 分发注意

1. **未代码签名**：Windows SmartScreen 会提示「已保护你的电脑」，需「更多信息 → 仍要运行」；部分杀毒软件会把 PyInstaller 单文件误报为风险，需加信任。
2. **依赖 `%TEMP%` 可写**：单文件启动会解包到临时目录；公司安全策略若禁止从 `%TEMP%` 运行可执行文件，会启动失败。此时改用源码版分享包，或改打 `--onedir` 目录版。
3. **exe 必须放在可写目录**：`uploads/`、`templates/` 写在 exe 旁边；不要放 `Program Files` 或只读共享盘。
4. **Windows x64 only**：构建于 64 位 Python；不支持 32 位系统。
5. **体积**：9.66 MB zip / 9.86 MB exe；适合微信/邮件附件。

## 7. 产物

- `share/箱型推荐工作台_v8_免安装版.zip`（含 exe、README、版本信息、v8 文档）
- `share/箱型推荐工作台_v8_免安装版.zip.sha256`
- `share/箱型推荐工作台_v8_免安装版/`（未压缩目录，便于复验）
