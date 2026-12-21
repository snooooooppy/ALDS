# P3 共用工作台组件和工作簿工具

[双工作台架构](../architecture/dual-workbench.md) · [阶段计划](dual-workbench.md) · [部署与恢复](p2-docker.md)

## 从页面验证

从[商业化工作台](http://127.0.0.1:8501/commercial/)下载示例 Excel，点击「预览外箱示例」。三行合成数据中，第二行故意填入 2.5 箱。筛选「待核对」，输入正整数并移出焦点，确认该行离开待核对列表。关闭后重新打开，示例恢复原值。下载提供原始示例，试改不会保存或提交。

从[临床工作台](http://127.0.0.1:8501/clinical/)打开主数据维护。原有导入预览、冲突提示、合并草稿和操作日志继续使用临床规则。切换工作台不清空临床会话。临床订单、报价、API 和数据库结构保持不变。

## 复用边界

| 位置 | 共用能力 | 各应用传入 |
| --- | --- | --- |
| `@alds/workbench/layout` | 页面框架、流程导航区域、返回门户、反馈区域 | 品牌、导航链接、菜单、加载提示、内容 |
| `@alds/workbench/table` | 组合筛选、排序、空值处理、恢复顺序 | 列值读取函数与筛选变化处理 |
| `@alds/workbench/filter-table` | 带分页、空态和重置按钮的表格 | 行渲染、列标题与页大小 |
| `@alds/workbench/preview` | 预览对话框、筛选、编辑时保留焦点行、关闭事件 | 行标识、校验、筛选条件、统计、按钮及业务处理 |
| `@alds/workbench/storage` | 浏览器存储键和旧键兼容 | 独立的工作台名、键名、存储介质 |
| `alds_spreadsheet.reader` | CSV、XLS、XLSX、XLSM 第一张工作表读取、表头和容量检查 | 行数、列数、解压体积限制，后续字段校验 |
| `alds_spreadsheet.writer` | XLSX 输出、文本保护、数字样式、批注 | 表名、行数据、文本列、列宽、改动记录 |

临床保留原有读取入口与容量限制。报价舍入、校验、操作日志业务键、导入冲突、提交和预约单排版均由临床处理。商业化只用自己的示例列和完整外箱校验。P5 再接入真实业务流程所需的 OCR、Excel 导入和批次持久化。

## 状态和示例文件

- 临床会话使用 `alds:clinical:workbench`，列偏好使用 `alds:clinical:show-all`。新键缺失时分别读取原 `alds-workbench` 和 `alds-show-all`，保留旧键以便回退。
- 商业化只在当前标签页记住 `alds:commercial:example-filter`。外箱试改保存在组件内存，关闭即丢弃。
- 修改示例时，在根目录执行 `uv run python -m commercial.carton_example`。生成器先导出 Excel，再从同一份 Excel 读回 JSON，两个文件位于 `apps/commercial/web/src/examples/`。两个文件一起提交，构建前端时无需 Python。示例下载和预览不依赖业务 API。
- Python 和前端共享包不得引用任一应用。Docker 构建只复制选中应用的源代码和公共库，临床、商业化继续分开运行和挂卷。

## 复跑和回退

```bash
uv sync --extra dev --locked
(cd web && npm ci)
uv run pytest tests/test_spreadsheet.py apps/commercial/tests tests/api/test_full_flow.py
uv run python tests/run_all.py
(cd web && npm run test:e2e)
docker compose -f compose.yaml build
uv run pytest tests/api/docker_check.py
```

开发回退点为 P2 提交 `fca82f0`。可单独切回上一版应用镜像，保留原 Compose 项目、网络和卷。先导出临床活动任务，避免重启丢失会话。旧版只认旧浏览器键，升级后修改的偏好不会同步回写旧键。

## 本机验收结果

- 442 项 Python 测试、临床 64 项和商业化 2 项前端测试、42 项浏览器测试通过。两套 API 契约检查通过。
- 两个工作台各自的容器内均可加载工作簿包，未安装对方的应用包。隔离的 Docker 项目通过单端口、单应用停服、临床示例 50 票合计 19782.96 元及两种 Excel 导出的验收。
- 本机 8501 保留原 Compose 项目和数据卷，逐个更新工作台。切换时无活动临床订单。切换前后两份临床 SQLite 在线备份完整性检查通过，SQL 导出内容一致。
- 从 8501 检查首页、临床主数据表格和商业化示例。桌面与 375 像素窄屏均能完成列筛选，下载工作簿与仓库内示例逐字节相同。
