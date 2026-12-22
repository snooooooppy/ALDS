# ALDS 双工作台架构设计

## UAT 临床迁移 P1

本分支将 V2 的临床模块、门户和共享包接入现有 UAT 环境。**商业化继续运行原 Streamlit 服务。** 迁移、验证及回退见 [P1 说明](../migration/uat-clinical-p1.md)，页面路径和本地开发方式见[工作台页面](frontend-pages.md)。

### 办公网部署

[离线包](../../packaging/offline/README.md)只在服务器指定内网 IPv4 地址发布 TCP 8501。容器内部端口仅用于服务间访问。

| 浏览器路径 | 服务与资源 | 数据归属 |
| --- | --- | --- |
| `/` | `gateway` 托管独立门户，提供临床旧书签重定向 | 无业务数据 |
| `/clinical/` | `clinical:18765` 提供临床 React 静态资源及深链接回退 | 临床进程内会话 |
| `/clinical/api/v1/` | 网关仅对临床 API 去除 `/clinical` 前缀，转发到同一 FastAPI 服务 | 临床 SQLite 和备份，沿用 `alds-intranet_clinical-data` 卷 |
| `/commercial/` | `commercial:8501` 运行原 Streamlit，网关保留路径前缀并支持 WebSocket 和上传 | 商业化账号配置与 `input_tables/` 独立挂载 |

[打包脚本](../../packaging/offline/prepare-clinical.sh)以 `VITE_ALDS_SERVER=1` 构建门户和临床页面。网关保留客户端 Host 和 Origin，临床容器按实际入口校验请求。门户直接链接到商业化服务，商业化登录仍由 Streamlit 处理。临床工作区为共享环境，路由前缀不提供用户隔离。

### 代码与运行边界

```text
apps/portal/                          React 门户
apps/clinical/backend/src/alds/       临床 FastAPI、业务逻辑及数据访问
apps/clinical/web/                    临床 React 工作台
apps/clinical/tests/                  临床模块测试
packages/python/                      packing、spreadsheet
packages/frontend/                    workbench、packing、release-notes
commercial-logistics/                 原 Streamlit 服务和独立依赖
packaging/offline/                    办公网打包、网关和部署脚本
web/                                  本机前端组装、Vite 代理及浏览器测试
```

临床沿用 Python 包名 `alds`。uv 工作区管理临床和 Python 共享包，npm 工作区管理门户、临床前端和前端共享包。Streamlit 通过独立进程运行，保留自身依赖。当前工作区不包含 V2 的 `apps/commercial/`。本机启动器负责托管门户与临床构建产物，并检测商业化服务就绪状态。根目录 Compose 也使用本机入口，部署到办公网应使用 `packaging/offline/`。

## 原双工作台设计记录

下文保留 Q1–Q34 对新版商业化工作台的设计决策，配套文档见[商业化物流规则](../business-rules/commercial-planning.md)和[分阶段迁移与验收](../migration/dual-workbench.md)。独立的商业化 React、FastAPI 和批次库属于后续替换方向。UAT P1 的商业化入口、数据和部署以上述实现为准。

### 应用边界

统一首页提供两个入口。临床和商业化各自构建、部署、测试、备份和回滚。任一工作台停机时，首页和另一工作台仍应可访问。两个工作台使用一致的操作步骤，用户可以从任一工作台回到首页。

| 对外路径 | 部署单元 | 数据归属 |
| --- | --- | --- |
| / | Nginx 托管静态 Portal，复用现有双入口设计 | 无业务数据 |
| /clinical/ 和 /clinical/api/v1/ | 临床镜像，FastAPI 托管自身 React 构建产物 | 原临床 SQLite、备份及会话 |
| /commercial/ 和 /commercial/api/v1/ | 商业化镜像，FastAPI 托管自身 React 构建产物 | 独立 SQLite、备份、批次和方案快照 |

建议 Nginx 转发时剥离工作台前缀，应用内部保留 /api/v1。分别设置 Vite 资源基址、React Router basename、API 客户端基址和服务端外部路径。下载链接、重定向及懒加载资源也必须保留工作台前缀。API 错误不能回退到首页 HTML。网关要能在任一上游缺席时启动，容器重建后可重新解析服务地址。

同域部署时，浏览器存储键按工作台加前缀。两套应用不通过浏览器存储传递订单、偏好或结果。路径区分用于路由，不提供用户访问控制。部署面向受控内网，仅网关发布端口。本期不建设账号、权限、集中式数据库、多人任务隔离、动态插件或 Windows 发行包。

### 目标仓库与依赖方向

建议沿用 Python 3.12、uv、React、TypeScript、Vite 和 npm，分别以 uv workspace 和 npm workspaces 管理本地依赖。单仓锁定依赖，各镜像仅打包本应用及其依赖。共享包在构建时引入，无需运行公共算法服务。

```text
apps/
  portal/
  clinical/       backend/src/alds/         web/  tests/  Dockerfile
  commercial/     backend/src/commercial/   web/  tests/  Dockerfile
packages/
  python/         packing/  spreadsheet/  foundation/
  frontend/       ui/  data-grid/  data-import/  viewer-3d/
infrastructure/
  nginx/
commercial-logistics/    旧版只读参考，不进入运行时依赖
```

每个后端保留 domain、application、adapters、api 的分层。前端各自维护 pages、modules、services、状态和生成的 API 类型。临床继续使用 alds 包名，降低迁移时的导入改动。先保留应用内代码，第二个业务有明确调用场景和契约测试时再提取对应能力。

| 能力 | 共享契约 | 各应用自行负责 |
| --- | --- | --- |
| 工作台 | 布局、导航控件、反馈状态、表格、导入预览 | 路由、步骤状态、列定义、校验与提交 |
| 表格和金额 | 工作簿读写、定点字符串转换、单位换算 | 模板字段、合同规则、费率和舍入时点 |
| 装载计算 | 尺寸、坐标、旋转、边界、碰撞、支撑、求解器适配及结果校验 | 温区、混托、拼车、箱型与车型选择 |
| 三维查看器 | 容器、带 ID 的对象、位置、朝向、样式与选中事件 | 图例、订单关联、详情面板、业务操作 |
| 数据访问 | 可复用无业务含义的工具函数 | 数据模型、迁移、仓储、主数据、备份与历史 |

**禁止跨应用导入、读写对方数据库、调用对方业务 API 或共享订单模型。** Portal 只依赖通用展示组件。共享包不能反向导入应用。CI 检查 Python 导入、TypeScript 路径别名与包依赖，并通过单应用构建验证边界。

### 求解与展示契约

建议几何输入使用统一的毫米坐标和整数克，记录容器可用尺寸、对象实例 ID、允许的朝向及显式约束。输出包含实际摆位、未装载对象、失败原因和求解状态。业务层自行保存对象 ID 到订单行的映射。每种求解结果须经过独立校验，避免把超时或未找到解判为物理上不可行。

- 临床装箱沿用现有三维结果和校验语义，先通过适配器转换为展示数据。
- 商业化组托采用三维放置，托盘底座占用实际高度和重量。温控箱单独执行三维装箱。
- 车厢按二维地板排布，另校验高度和总重。查看器使用托盘实际高度构造三维场景，可从车辆下钻至托盘。求解坐标是展示的唯一依据。
- Packvium 对临床的现有支持不等于满足商业化全部约束。先验证旋转、异形组合支撑、堆叠层数和兼容规则，不能直接复用的部分由适配器或独立算法处理。

### 变更隔离

独立维护 OpenAPI 契约和客户端生成物。共享包变更运行两套消费者测试，应用内部变更运行本应用检查及双入口冒烟测试。升级一个工作台无需同步替换另一个镜像。临床继续使用现有会话生命周期，商业化独立保存多批次历史。
