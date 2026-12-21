# P2 双工作台部署与恢复

## 当前部署

Compose 项目名为 `alds-p2`。网关托管静态首页，按 Docker 服务名转发请求。两个应用各有独立的镜像、网络、运行进程和数据卷。它们只在各自容器内监听 18765。网关可以在任一应用缺席时启动，重建应用后会重新解析地址。

| 入口 | 服务 | 持久数据 |
| --- | --- | --- |
| [首页](http://127.0.0.1:8501/) | gateway | 无 |
| [临床](http://127.0.0.1:8501/clinical/) | clinical | alds-p2_clinical-data 挂载至 /var/lib/alds |
| [商业化](http://127.0.0.1:8501/commercial/) | commercial | alds-p2_commercial-data 挂载至 /var/lib/commercial，P2 仅提供预览和健康检查 |

**本次切换采用全新临床卷。** 旧库的结构版本为 1，主数据标记为 2，按体积区间计价。当前版本分别为 2 和 4，按箱型计价。两个版本之间没有自动报价映射。新版从 P1 内置模板初始化，未导入旧报价。旧容器末次运行期间的访问日志只有健康检查，未收到业务请求。已移除旧容器与 `alds:local` 镜像。原卷 `alds_alds-data` 保持离线，卷外备份保存在本机被 Git 忽略的 `alds-backups/` 目录，需另行安排异机保管。

## 构建和启动

使用 Docker Compose v2 或更新版本。在仓库根目录执行，显式指定配置文件以排除本机旧覆盖配置。已有部署应先核对项目名、镜像和实际卷名。更改项目名会创建另一组卷。

```bash
docker compose -f compose.yaml config
docker compose -f compose.yaml up -d --build --wait
docker compose -f compose.yaml ps
curl -fsS http://127.0.0.1:8501/clinical/api/v1/health
curl -fsS http://127.0.0.1:8501/commercial/api/v1/health
```

本机缺少 Buildx 且仍支持传统构建器时，以下命令可分别构建和启动三个服务。

```bash
DOCKER_BUILDKIT=0 docker build -t alds-p2-gateway:local -f infrastructure/nginx/Dockerfile .
DOCKER_BUILDKIT=0 docker build --build-arg APP=clinical -t alds-p2-clinical:local .
DOCKER_BUILDKIT=0 docker build --build-arg APP=commercial -t alds-p2-commercial:local .
docker compose -f compose.yaml up -d --no-build --wait
```

### 发布到受控内网

默认仅本机可访问。在目标服务器的仓库根目录 `.env` 设置以下变量，将示例 IP 改为服务器的实际内网接口地址。ALDS_PUBLIC_HOST 填浏览器使用的单个 IP 或 DNS 名，省略协议和端口。防火墙仅放行可信网段。当前仅支持 HTTP，未实现身份认证或多人工作区隔离。

```dotenv
COMPOSE_FILE=compose.yaml
ALDS_BIND_IP=192.168.1.20
ALDS_PUBLIC_HOST=192.168.1.20
# ALDS_PORT=8501
```

修改地址或端口后，重新执行 `docker compose -f compose.yaml up -d --wait`，从另一台内网电脑检查首页、两条健康检查与临床操作。若使用 DNS，确保客户端解析到上述接口。旧 `.env` 中的 ALDS_PORT 会覆盖网关端口，也影响本机开发启动器。默认不设置该变量，Docker 使用 8501，本机开发使用 18765。

### 按应用升级

更新前先保存当前镜像标识和数据库备份。临床会话不会跨重启保留，需提前导出订单与模拟结果。单独重建商业化不会重启临床，更新网关时两个入口会短暂中断。

```bash
docker compose -f compose.yaml images
docker compose -f compose.yaml up -d --build --wait commercial
docker compose -f compose.yaml logs --tail 100 commercial
```

停用单个服务使用 `docker compose -f compose.yaml stop commercial`，恢复使用 `docker compose -f compose.yaml start commercial`。整体停服使用 `docker compose -f compose.yaml down`。保留卷，避免使用 `-v` 或清理未挂载的数据卷。

## 临床备份和恢复

SQLite 在线备份包含持久化主数据和偏好。以下命令将备份从临床卷复制到宿主机。

```bash
umask 077
mkdir -p alds-backups
snapshot=$(docker compose -f compose.yaml exec -T clinical python -c 'from alds.ops.backup import main; main()')
docker compose -f compose.yaml cp "clinical:$snapshot" ./alds-backups/
shasum -a 256 "alds-backups/$(basename "$snapshot")" > "alds-backups/$(basename "$snapshot").sha256"
```

恢复时先校验 SHA-256。用新项目和空卷演练，避免直接写入当前服务。以下示例在上一步的同一终端运行，选择与当前镜像兼容的新版备份。恢复命令在独立容器中检查版本和完整性，拒绝覆盖已有数据库。

```bash
shasum -a 256 -c "alds-backups/$(basename "$snapshot").sha256"
drill="alds-restore-$(date +%Y%m%d%H%M%S)"
docker compose -p "$drill" -f compose.yaml run --rm --no-deps -T clinical python -c '
import sys
from pathlib import Path
from alds.adapters.persistence.db import check_server_database
from alds.ops.backup import restore_database
src = Path("/tmp/restore.db")
src.write_bytes(sys.stdin.buffer.read())
check_server_database(src)
dst = Path("/var/lib/alds/data/alds.db")
if dst.exists():
    raise SystemExit("目标库已存在")
restore_database(src, dst)
check_server_database(dst)
' < "alds-backups/$(basename "$snapshot")"
docker compose -p "$drill" -f compose.yaml up -d --no-build --wait clinical
docker compose -p "$drill" -f compose.yaml down
```

演练卷会保留。正式回退时停止相关写入，再备份当前状态。选用与快照匹配的镜像，在独立项目核对主数据、偏好和合成订单费用后切换。旧版体积报价库只能使用匹配的历史版本或经验证的转换流程，禁止把旧卷直接挂入新版。新版服务器启动时会在初始化前检查 SQLite、结构版本、主数据标记及业务表。已有 data 目录缺库时中止启动。

## 验收记录

- 本机 8501 上首页、临床和商业化入口、深链接与两条健康检查均返回 200，未知 API 返回 404。Docker 已停止发布 18765。本机另有独立的开发启动器监听 18765，开发数据库与 Docker 卷相互独立。
- 在独立 Compose 项目用 18501 轮流停用两个应用并冷启动网关。另一个应用与门户仍可用。错误 Host、Origin、令牌及网页关机请求被拒绝。
- Docker 内运行临床合成示例 64 行、50 票，费用为 19782.96 元。人工调整、校验、提交、两种导出和撤销通过。浏览器经网关打开临床 3D 预览。
- 旧库在线备份两次的文件内容一致。恢复副本完整性通过，新版拒绝加载且未改写副本。新版备份恢复后可启动并读取主数据。
- 自动化复跑见[发布清单](../delivery/release-checklist.md)。`uv run pytest tests/api/docker_check.py` 需要已构建的本地镜像和空闲的 18501，仅清理本次随机项目的临时卷。
