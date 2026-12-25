# ALDS 办公网离线部署 · Ubuntu 24.04 x86_64

办公电脑通过服务器内网 IPv4 和 TCP 8501 直接访问。只有 Nginx 绑定指定的服务器地址。无需 SSH 转发，堡垒机用于上传和维护。请确认办公网到该地址的 TCP 8501 已放通，访问来源限于获准的内网网段。建议预留 5 GB 磁盘空间。

包内含临床主数据，按内部资料保管。新库预置管理员，业务人员可自助注册。门户、临床与商业化共用登录。

## 版本边界

本包使用 `offline-uat-p8` 镜像标签。核对 `RELEASE.txt` 中的提交和三个镜像 ID。网关托管独立门户，`clinical` 镜像同时提供临床页面和 API，`commercial` 继续运行原 Streamlit 服务。临床和商业化沿用相同的外部地址。网关保留商业化的 WebSocket 连接设置。升级整包会重建相关容器，请安排维护窗口。

### 在联网构建机准备离线包

需要支持 Linux AMD64 的 Docker、Node.js 22、npm 和 uv。可将 `ALDS_DEB_CACHE` 指向已下载的 deb 目录，脚本按锁定的摘要逐个验证。在仓库根目录执行。

```bash
uv sync --extra dev --locked
bash packaging/offline/build.sh
```

交付 `dist/` 下的压缩包及配套校验文件。再次构建前，按版本归档上一次的两份文件并记录 Git 提交，避免同名产物覆盖。只验证门户与临床构建时，可以在安装依赖后执行以下命令，无需账号或 Docker。

```bash
(cd web && npm ci)
stage=$(mktemp -d)
bash packaging/offline/prepare-clinical.sh "$stage"
```

临时目录中的 `gateway/portal/` 为门户资源，`clinical/app/` 为临床与共享包源码和页面，`clinical.txt` 仅列出外部 Python 依赖。该步骤不生成完整离线包。

## 1. 上传和解压

将 alds-office-ubuntu24.04-amd64.tar.gz 及同名 .sha256 上传至服务器同一个新目录。以下命令在该目录内执行，校验失败请停止。

```bash
umask 077
sha256sum -c alds-office-ubuntu24.04-amd64.tar.gz.sha256 &&
tar -xzf alds-office-ubuntu24.04-amd64.tar.gz &&
cd alds-offline &&
sha256sum -c SHA256SUMS
```

本版从空卷初始化，不导入旧库。部署前在隔离主机验证门户登录、临床测算和导出、商业化上传。仅切换目录无法隔离同名 Compose 项目。

先导出所需结果，按旧版说明备份并在旧目录运行 `sudo docker compose down`，保留旧卷与旧包。新项目使用 `alds-intranet_clinical-data-p8`，重复部署继续使用该卷。不要执行 down -v。

## 2. 准备 Docker

已有运行中的 Docker Engine 和支持 --wait 的 Compose 插件时跳过本节。否则在公司允许安装容器运行时的前提下执行以下命令。

```bash
sudo bash install-docker.sh
```

脚本只使用随包的本地 deb，不自动卸载冲突组件。已有 Docker 但缺少 Compose 时只补插件。已有 Docker 但未运行时执行 sudo systemctl start docker。若有其他容器运行时或缺少基础系统包，请联系管理员确认兼容性。

## 3. 选择 IP 并部署

在 SHOAPSUMO01 上执行以下命令。输入办公电脑能访问的服务器网卡 IPv4，不带斜杠、掩码或端口。跳过 lo、docker0、br-* 等虚拟接口。

```bash
ip -br -4 addr
read -rp '请输入服务器内网 IPv4 地址: ' SERVER_IP
sudo bash deploy.sh "$SERVER_IP" http http-test
```

上述命令仅供私网模拟测试，使用专用测试口令。HTTP 无加密，口令和业务内容可被截获。有证书时跳过上述部署命令，使用下节 HTTPS 命令。部署脚本验证 IP、镜像和卷后启动服务。

### 使用内网 IP 证书

IP 和端口可以保留。新包支持 `https://服务器IP:8501`。由公司 CA 签发服务器证书，SAN 中的 IP 地址项必须与访问的 IPv4 一致，端口不写入证书。由 IT 将签发 CA 配置为办公设备的受信任根。不要忽略浏览器警告。换 IP 时重新核验证书。

仅在部署主机的解压目录内准备 `tls/`（目录权限 700），放入 `fullchain.pem`（服务器证书在前，随后为中间证书）、`server.key`（匹配的无口令服务私钥，权限 600）和 `ca.pem`（信任根公钥证书）。不要上传 CA 私钥。不要把目录打进离线包或提交到仓库。主机需安装 openssl、curl。

首次切换执行 `sudo bash deploy.sh "$SERVER_IP" https`。脚本预检 IP、链和密钥，随后使用 HTTPS 自检。重复部署沿用 .env 中的协议，升级到新目录时一并安全迁移 .env 和 tls/。更新证书后重建 gateway 并重新执行 check.sh。没有证书的旧灰度环境只限模拟数据，维持单人轮用，默认 http。两个协议不能同时占用同一 IP 的 8501。

### 初始化门户账号

首次启动时，空账号库自动创建 `admin`，具备管理和主数据维护权限。已有账号不会被覆盖。使用 `admin` 和初始密码 `admin123` 直接登录门户，首次登录无需改密。任何可访问门户且知道默认凭据的人都能以管理员身份登录。请限制访问来源。若忘记密码，通过控制台执行 `sudo docker compose exec clinical python -m alds.ops.accounts reset admin`。

业务人员点击「注册账号」，设置用户名和 12 至 256 个字符的密码。注册后返回登录，默认可使用两个板块，无管理或共享主数据维护权限。仅向获准的内网人员开放门户，能访问门户的人均可自行注册。账号和权限由临床服务持久化，商业化订单仅保留在当前会话。HTTP 测试会话最长 8 小时。

仅服务器控制台可运行账号维护命令。创建普通账号可用 `sudo docker compose exec clinical python -m alds.ops.accounts create operator01`。将 `create operator01` 换成 `reset operator01`、`disable operator01`、`enable operator01` 或 `revoke operator01` 分别重置口令、停用、启用或撤销全部登录。`roles operator01 --admin --maintain` 整体设置权限，省略的权限会移除。HTTPS 登录最长 8 小时，个人设备可选 7 天。重复部署保留 .env 的登录模式。由 HTTP 试验升至 HTTPS 时使用 `sudo bash deploy.sh "$SERVER_IP" https 1`，原会话全部失效，须在控制台逐一执行 `sudo docker compose exec clinical python -m alds.ops.accounts reset operator01` 并改用新口令。禁止降级。回退旧版必须恢复启用账号前的配套备份，禁止让旧版直接接管账号库。

从 HTTP 切换到 HTTPS 后撤销旧会话并重置测试口令。

### 独立测算执行器

`calculator` 共用临床卷，独立领取任务。默认每个任务最多使用两个装箱进程。在 .env 中设置 `ALDS_PACKING_WORKERS` 为 1 至 4 并重建 calculator 可调整上限和 CPU 配额。给 API 和商业化预留资源。

单独重启 API 不取消测算。执行器重启后保留排队任务，执行中的任务中断后由本人恢复。

## 4. 办公电脑访问

HTTPS 部署将下表的 http 改为 https，并将「服务器IP」替换为实际 IPv4。部署成功后终端也会打印实际地址。

| 入口 | 浏览器地址 |
| --- | --- |
| 首页 | http://服务器IP:8501/ |
| 临床 | http://服务器IP:8501/clinical/ |
| 商业化 | http://服务器IP:8501/commercial/ |

访问门户并登录一次，依次验证临床示例和商业化上传。返回门户退出后，重新访问商业化应跳回门户。若服务器自检通过但办公电脑无法打开，检查路由、访问控制、防火墙和代理。

## 5. 检查、备份和维护

在 alds-offline 目录执行自检。未登录访问商业化首页应返回 302，健康检查应返回 200。

```bash
sudo bash check.sh
sudo docker compose ps
sudo docker compose logs --tail 80
```

账号与临床数据在卷 alds-intranet_clinical-data-p8。停机前备份整库并在服务器外安全保存 .env、证书和 input_tables。

```bash
sudo docker compose exec -T clinical python -c 'from alds.ops.backup import main; main()'
sudo docker compose cp clinical:/var/lib/alds/backups ./clinical-backups
```

### 个人账号的每日维护

`maintenance` 与 API、`calculator` 共享临床卷，不开放端口。

本地目录为 `/var/lib/alds/backups/daily/alds-YYYY-MM-DD`，含整库、公开运行参数 `config.json` 和 SHA-256 清单。两份未过期报表逐份校验。口令和私钥不写入配置清单，数据库含账号和业务数据。另行保管安装包、部署配置、证书、私钥和商业化文件。

服务器外副本默认关闭。部署时先把独立存储挂到宿主机的专用空目录，确认 UID 10001 能读写，在部署目录 `.env` 添加 `ALDS_REPLICA_MOUNT=/mnt/alds-backups`。每次启动前核实挂载来源，避免远端断开后写入同名本地目录。页面的「已复制」只表示目标目录校验通过。启用后若当天已有成功记录，下一业务日才生成独立副本。配置后须验证目标上的文件并完成空卷恢复演练。

下列参数可在 `.env` 中覆盖，修改后重建受影响的服务。时间以北京时间计算，保留天数须为正整数。

| 参数 | 默认值与作用 |
| --- | --- |
| `ALDS_BACKUP_HOUR`、`ALDS_BACKUP_DAYS` | 2 时，保留最近 14 个成功备份日期。升级前及手动单文件备份独立存放 |
| `ALDS_REMIND_DAYS`、`ALDS_ENDED_DAYS` | 未确认方案 30 天提醒，明确结束 15 天后清除。未结束的方案不自动清理 |
| `ALDS_REPORT_DAYS`、`ALDS_FAILED_DAYS`、`ALDS_LOG_DAYS` | 确认后 90 天清理报表和方案明细，失败、取消、超时任务 7 天，已轮转临床日志 30 天 |
| `ALDS_WARN_MIB`、`ALDS_STOP_MIB` | 4096 MiB 预警，1024 MiB 暂停新增大写入、归档、提交和领取任务。查询及下载仍可用 |

备份、已配置副本或空间检查失败时暂停自动清理。容量须计入在线库、临时空间、所有副本及迁移备份。低水位时先扩容或安全转移已验证的独立备份，避免直接删除数据库、日志侧文件或原件。

### 验证并恢复每日备份

`--once` 会执行当日备份和到期清理，成功后当日重复调用跳过。只核验使用 `--verify`。恢复前停写并停维护与执行器，保全现库。用匹配镜像及独立空卷演练，以下命令在已加载镜像的隔离主机上执行，将 `COPY` 换成可信副本绝对路径。

```bash
COPY=/mnt/alds-backups/alds-YYYY-MM-DD
VOL=$(sudo docker volume create)
sudo docker run --rm --network none --mount "type=bind,src=$COPY,dst=/snapshot,readonly" --mount "type=volume,src=$VOL,dst=/var/lib/alds" -e ALDS_DATA_DIR=/var/lib/alds alds-clinical:offline-uat-p8 python -m alds.ops.maintenance --restore /snapshot
```

恢复命令先校验，再在空目录生成数据库，撤销会话并中断排队或执行中的任务。对照 `config.json` 核对部署配置，配置不会自动覆盖。记录卷名、恢复点和耗时。先仅启动隔离 API，核对账号、设置、主数据、审计、订单及两个原件，再切换挂载并启动调度。备份之后的变更须另行核对。

停机用 `sudo docker compose down`，勿加 -v。重新启动用 `sudo docker compose up -d --no-build --pull never --wait`。回滚时先备份并停止新版本，再回旧目录加载上一版兼容镜像及配置，必要时恢复配套数据库备份。多个版本可能复用同一标签，务必核对包摘要和运行镜像 ID。回滚后按旧版自检脚本复核访问，再验证临床导出和商业化登录。

商业化沿用 Streamlit。在 input_tables/ 补齐 detailer_config.yaml 等商业化路线、车型及箱型资料，保证容器 UID 10001 可读。
