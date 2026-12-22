# ALDS 办公网离线部署 · Ubuntu 24.04 x86_64

办公电脑通过服务器内网 IPv4 和 TCP 8501 直接访问。只有 Nginx 绑定指定的服务器地址。无需 SSH 转发，堡垒机用于上传和维护。请确认办公网到该地址的 TCP 8501 已放通，访问来源限于获准的内网网段。建议预留 5 GB 磁盘空间。

**仅用于受控测试。** 包中 test-users.json 含 test01、test02、test03、admin 四个原有测试账号及明文弱密码。旧包默认 HTTP。支持协议选择的新包可用 HTTPS，临床共享模式仍无登录隔离，所有使用者会共享数据。请限制压缩包、解压目录和备份的读取权限，仅使用模拟订单和报价。正式使用前请换强密码并按公司要求配置传输保护。

## UAT-P1 版本边界

本包使用 `offline-uat-p1` 镜像标签。网关托管独立门户，`clinical` 镜像同时提供临床页面和 API，`commercial` 继续运行原 Streamlit 服务。临床和商业化沿用相同的外部地址。网关保留商业化的 WebSocket 连接设置。升级整包会重建相关容器，请安排维护窗口。

### 在联网构建机准备离线包

需要支持 Linux AMD64 的 Docker、Node.js 22、npm 和 uv。在仓库根目录执行。使用经批准的测试账号文件，包含本轮约定的四个测试账号。文件路径可通过 `ALDS_TEST_USERS_FILE` 指定，省略时使用本机的 `commercial-logistics/user_config.json`。该文件不在 Git 中。

```bash
uv sync --extra dev --locked
ALDS_TEST_USERS_FILE=/path/to/test-users.json bash packaging/offline/build.sh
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

首次从旧版升级前，先在独立测试主机上用临床库备份副本验证恢复、临床测算和导出，并验证商业化登录与上传。生产目录和测试目录仅靠路径不能隔离同名项目的数据卷。

若旧版已在运行，先按第 5 节导出会话并备份，在旧目录执行 `sudo docker compose down`。新旧版沿用项目名 `alds-intranet` 和卷 `alds-intranet_clinical-data`，请勿同时运行或删除卷。将旧版的 `.env`、`config/` 和 `input_tables/` 安全复制到新解压的 `alds-offline/` 中，保留原权限。若没有复制账号配置，部署脚本会按首次安装导入随包测试账号。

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
sudo bash deploy.sh "$SERVER_IP"
```

脚本验证 IP 已分配给本机，写入部署目录的 .env 并加载镜像。启动五个服务前会检查临床网页资源及已有数据库的完整性、结构版本和主数据标记。检查失败时请核对挂载和备份，保留原卷并暂停升级。首次部署自动复制测试账号到 config/user_config.json。重复执行 sudo bash deploy.sh 沿用已保存的 IP 和账号。变更地址时重新指定 IP。修改账号文件后，运行 sudo docker compose up -d --no-build --pull never --force-recreate commercial。

### 使用内网 IP 证书

IP 和端口可以保留。新包支持 `https://服务器IP:8501`。由公司 CA 签发服务器证书，SAN 中的 IP 地址项必须与访问的 IPv4 一致，端口不写入证书。由 IT 将签发 CA 配置为办公设备的受信任根。不要忽略浏览器警告。换 IP 时重新核验证书。

仅在部署主机的解压目录内准备 `tls/`（目录权限 700），放入 `fullchain.pem`（服务器证书在前，随后为中间证书）、`server.key`（匹配的无口令服务私钥，权限 600）和 `ca.pem`（信任根公钥证书）。不要上传 CA 私钥。不要把目录打进离线包或提交到仓库。主机需安装 openssl、curl。

首次切换执行 `sudo bash deploy.sh "$SERVER_IP" https`。脚本预检 IP、链和密钥，随后使用 HTTPS 自检。重复部署沿用 .env 中的协议，升级到新目录时一并安全迁移 .env 和 tls/。更新证书后重建 gateway 并重新执行 check.sh。没有证书的旧灰度环境只限模拟数据，维持单人轮用，默认 http。两个协议不能同时占用同一 IP 的 8501。

### 临床个人账号试验（仅限独立测试卷）

HTTP 和 HTTPS 默认均为共享模式。在原部署目录运行 `sudo bash /新包目录/baseline.sh /旧包路径/旧包.tar.gz` 可只读核对包摘要、实际镜像 ID、端口、挂载目标、协议和资源。未指定旧包时跳过包摘要。核对输出仅限内部保管。

暂时没有证书时，限受控私网 IPv4、模拟数据和专用测试口令。HTTP 口令、会话和业务内容均可能被截获或篡改。请勿复用公司口令。单次登录最多 1 小时，不支持保持登录。启用账号前先停写、导出结果并独立备份，确保新包及配置完整。以下命令仅适用于支持登录的新包。首位账号获得管理和主数据维护权限并接收旧偏好，口令交互输入，至少 12 个字符。商业化账号不变。

```bash
# 首次启用选择一种协议。有证书时将下一行改为 sudo bash deploy.sh "$SERVER_IP" https 1
sudo bash deploy.sh "$SERVER_IP" http http-test
sudo docker compose exec clinical python -m alds.ops.accounts create operator01
```

仅服务器控制台可运行账号维护命令。将 `create operator01` 换成 `reset operator01`、`disable operator01`、`enable operator01` 或 `revoke operator01` 分别重置口令、停用、启用或撤销全部登录。`roles operator01 --admin --maintain` 整体设置权限，省略的权限会移除。HTTPS 登录最长 8 小时，个人设备可选 7 天。重复部署保留 .env 的登录模式。由 HTTP 试验升至 HTTPS 时使用 `sudo bash deploy.sh "$SERVER_IP" https 1`，原会话全部失效，须在控制台逐一执行 `sudo docker compose exec clinical python -m alds.ops.accounts reset operator01` 并改用新口令。禁止降级。回退旧版必须恢复启用账号前的配套备份，禁止让旧版直接接管账号库。

个人账号首次启用协作表前，系统在备份目录的 `before-collaboration` 下备份。回退到仅有账号的版本须恢复该升级前备份。回退会丢失升级后的变更，先另存当前库。正式工作区的订单批次、临时尺寸和已同步草稿可跨重启恢复，数据库与备份均包含业务数据，须限制访问。共享模式和示例订单仍在内存中。个人账号正式测算的原始推荐、调整、勾选和报表原件可跨重启恢复。当前仍不开放多人灰度。

从 P4–P6 升级到 P7 时先停写并另存整库。方案库首次升级另存 `before-ticket-keys`，从历次确认记录补齐跨批查重键。回退须恢复旧镜像和配套升级前备份，旧版不能直接打开新版方案库。

从 P3 升级前导出旧版内存中的调整结果和报表。停止执行器和 API 后备份再升级，首次迁移自动另存 `before-plans`。回退 P3 使用配套升级前备份。正式归档的两份 Excel 与数据库一同备份，容量估算须包含备份副本。下载校验失败时保全现库，从可信备份在隔离卷核对原件。

### 独立测算执行器

`calculator` 复用临床镜像和数据卷，不开放端口。个人登录模式自动处理队列，共享模式待机。源码调试时需在 API 初始化完成后，以相同的 `ALDS_DATA_DIR` 和 `ALDS_REQUIRE_LOGIN` 运行 `uv run --frozen python -m alds.ops.calculator`（Linux 或 macOS）。用 `sudo docker compose ps clinical calculator` 核对两项服务。若任务一直排队，检查执行器状态和挂载，避免重复提交。

单独重启 API 不取消测算。正常重启执行器保留排队任务，正在执行的任务中断后由本人恢复。异常退出由重新启动的执行器在心跳超过 30 秒后识别。回退到 P2 先停执行器和 API，使用 `before-calculations` 中的配套备份。整库恢复后重新登录，逐项核对中断任务再恢复。

## 4. 办公电脑访问

HTTPS 部署将下表的 http 改为 https，并将「服务器IP」替换为实际 IPv4。部署成功后终端也会打印实际地址。

| 入口 | 浏览器地址 |
| --- | --- |
| 首页 | http://服务器IP:8501/ |
| 临床 | http://服务器IP:8501/clinical/ |
| 商业化 | http://服务器IP:8501/commercial/ |

商业化使用原测试账号密码。核对临床示例导入和商业化登录后的文件上传页。若服务器自检通过但办公电脑无法打开，检查办公网路由、访问控制、服务器防火墙和浏览器代理。Windows 可在 PowerShell 执行 `Test-NetConnection 服务器IP -Port 8501`。若商业化持续重连，检查中间代理是否支持 WebSocket。

## 5. 检查、备份和维护

在 alds-offline 目录执行自检，应得到七个 200，覆盖门户、临床首页、临床深链接、临床静态资源、临床 API、商业化首页和商业化健康接口。

```bash
sudo bash check.sh
sudo docker compose ps
sudo docker compose logs --tail 80
```

临床 SQLite 和备份保存在命名卷 alds-intranet_clinical-data。停机前先导出需要的会话结果并备份，另行安全保存 .env、config 和 input_tables。

```bash
sudo docker compose exec -T clinical python -c 'from alds.ops.backup import main; main()'
sudo docker compose cp clinical:/var/lib/alds/backups ./clinical-backups
```

### 个人账号的每日维护

`maintenance` 与 API、`calculator` 共享临床卷，不开放端口，共享登录模式下待机。首次升级 P5 前会另存 `before-governance`。回退 P4 必须使用升级前的配套库。每天北京时间 02 时后检查当日备份，启动补做，失败每 5 分钟重试。管理员在「我的测算」查看最近成功时间、复制状态及可用空间。超过 36 小时未成功时检查 `sudo docker compose logs --tail 80 maintenance`。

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
sudo docker run --rm --network none --mount "type=bind,src=$COPY,dst=/snapshot,readonly" --mount "type=volume,src=$VOL,dst=/var/lib/alds" -e ALDS_DATA_DIR=/var/lib/alds alds-clinical:offline-uat-p1 python -m alds.ops.maintenance --restore /snapshot
```

恢复命令先校验，再在空目录生成数据库，撤销会话并中断排队或执行中的任务。对照 `config.json` 核对部署配置，配置不会自动覆盖。记录卷名、恢复点和耗时。先仅启动隔离 API，核对账号、设置、主数据、审计、订单及两个原件，再切换挂载并启动调度。备份之后的变更须另行核对。

停机用 `sudo docker compose down`，勿加 -v。重新启动用 `sudo docker compose up -d --no-build --pull never --wait`。回滚时先备份并停止新版本，再回旧目录加载上一版兼容镜像及配置，必要时恢复配套数据库备份。多个版本可能复用同一标签，务必核对包摘要和运行镜像 ID。回滚后按旧版自检脚本复核访问，再验证临床导出和商业化登录。

商业化沿用 Streamlit 和文件配置。包内不含业务订单、报价及完整优化主数据。请在 input_tables/ 补齐旧项目要求的 detailer_config.yaml 等路线、车型及箱型资料，保证容器 UID 10001 可读。
