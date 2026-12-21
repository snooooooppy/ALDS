# P5 商业化数据与发运批次

从 [8501 商业化入口](http://127.0.0.1:8501/commercial/)进入。首次使用仅初始化合成主数据与模拟报价，不导入旧工程或临床资料。使用真实订单前，先核定主数据，并确认内网访问范围和原单留存安排。

## 从原单到确认批次

1. 在「主数据」维护产品、仓库、收货点、托盘、车辆、温控箱、供应商、报价和时效。按 Site 映射物理仓，按客户和完整地址匹配收货点。尺寸用毫米，重量用克。保存产生新版本。
2. 新建发运批次，指定日期、时段和名称。上午、下午分别收单，后到订单另建批次。可多次上传或手工补录。同一批次拒绝内容完全相同的文件，不同文件中的重复业务明细需人工核对。
3. 下载示例 Excel 练习复核。两个 Site 的同号订单分别保留。「164 盒」不能推算成完整外箱数。查原单后逐物料填写正整数箱数，逐行确认。识别出的多物料合计行须在同一来源下补齐不同物料的明细，不能均摊。
4. 「保存草稿并校验」允许保留问题。全部通过才可确认。批次内按物理仓、目的省和相同温区分组，允许同仓多 Site、同省跨市。组内可以有多个车次，每车三点上限留到分车环节。后续可从已确认批次进入 [P6 冷链车试算](p6-trucks.md)。
5. 「历史版本」保留原文件、来源位置、原文、核对结果和当时的主数据及报价。每次保存追加版本，仅最新未确认草稿可继续编辑。确认后锁定。主数据发生变化时，先重新核对再提交。

## 输入边界

单文件上限 12 MB。上传成功即在商业化库保存原件，未保存的页面修改不会自动成为草稿。

- Excel 使用下载的单表 XLSX 模板，最多 1000 行明细。编码、单号和批号使用文本格式以保留前导零。
- PDF 最多 20 页。逐页优先读取文本，无文本时本地调用 Poppler 和 Tesseract 中英文识别。建议使用带 Site、原单号、批号、客户、完整地址、物料编码、数量和单位标签的单据。复杂表格、重复标签或扫描误识别需要对照原件手工补全。识别结果必须复核。
- 外部 OCR 暂用 UTF-8 JSON 数组，待与上游核定。页码必填，行号可选。该方式保存上传的 JSON，不自动关联外部 PDF。

```json
[{"页码":1,"行号":3,"Site":"A","原单号":"001","批号":"L01","客户":"示例客户甲","完整地址":"苏州市示例路1号","物料编码":"DEMO-01","数量":4,"单位":"箱"}]
```

## 开发与验证

本地分别运行临床启动器、下列商业化服务和前端开发服务器，通过 5173 访问。商业化本地目录默认为 ~/.local/share/alds-commercial，可用 COMMERCIAL_DATA_DIR 指定独立测试目录。PDF 依赖已装在商业化镜像中。

```sh
uv run uvicorn commercial.application:create_app --factory --host 127.0.0.1 --port 18766
(cd web && npm run dev)
```

在临时目录运行后端测试，端到端测试使用测试专用双应用入口。部署前另在隔离 Compose 项目验证网关和容器重启，改价后核对历史报价与原件字节。

```sh
export ALDS_DATA_DIR="$(mktemp -d)"
uv run pytest tests/api/test_full_flow.py apps/commercial/tests
uv run python tests/run_all.py
(cd web && npm run test:e2e)
```

## 数据保护与回退

仅商业化容器挂载 commercial-data。按需使用 SQLite 在线备份并检查完整性，将备份复制到受控目录。

```sh
docker compose -f compose.yaml exec -T commercial python -c 'import sqlite3; src=sqlite3.connect("file:/var/lib/commercial/commercial.sqlite3?mode=ro",uri=True); dst=sqlite3.connect("/tmp/p5.db"); src.backup(dst); assert dst.execute("PRAGMA integrity_check").fetchone()==("ok",); dst.close()' &&
docker compose -f compose.yaml cp commercial:/tmp/p5.db "./commercial-$(date +%Y%m%d-%H%M%S).db"
```

回退时将保留的 P4 商业化镜像重新标记为当前部署标签，再执行下列命令。P4 无批次功能，保留原卷以便恢复 P5。临床容器和网关保持运行，禁止删除项目卷。

```sh
docker compose -f compose.yaml up -d --no-deps --no-build --wait commercial
```
