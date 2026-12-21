# ALDS 办公网离线部署 · Ubuntu 24.04 x86_64

办公电脑通过服务器内网 IPv4 和 TCP 8501 直接访问。只有 Nginx 绑定指定的服务器地址。无需 SSH 转发，堡垒机用于上传和维护。请确认办公网到该地址的 TCP 8501 已放通，访问来源限于获准的内网网段。建议预留 5 GB 磁盘空间。

**仅用于受控测试。** 包中 test-users.json 含 test01、test02、test03、admin 四个原有测试账号及明文弱密码。使用 HTTP，临床工作区无登录隔离，所有使用者会共享数据。请限制压缩包、解压目录和备份的读取权限，仅使用模拟订单和报价。正式使用前请换强密码并按公司要求配置传输保护。

## 1. 上传和解压

将 alds-office-ubuntu24.04-amd64.tar.gz 及同名 .sha256 上传至服务器同一个新目录。以下命令在该目录内执行，校验失败请停止。

```bash
umask 077
sha256sum -c alds-office-ubuntu24.04-amd64.tar.gz.sha256 &&
tar -xzf alds-office-ubuntu24.04-amd64.tar.gz &&
cd alds-offline &&
sha256sum -c SHA256SUMS
```

若旧版已在运行，先按第 5 节备份，并在旧目录执行 sudo docker compose down。新旧版共用临床命名卷，请勿同时运行或删除卷。将所需的 input_tables 资料复制到新目录。使用新目录可导入此次随包账号，旧版账号文件仍留在原目录。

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

脚本验证 IP 已分配给本机，写入部署目录的 .env，加载镜像并启动三个容器。首次部署自动复制测试账号到 config/user_config.json。重复执行 sudo bash deploy.sh 沿用已保存的 IP 和账号。变更地址时重新指定 IP。修改账号文件后，运行 sudo docker compose up -d --no-build --pull never --force-recreate commercial。

## 4. 办公电脑访问

将下表中的「服务器IP」替换为上一步输入的 IPv4。部署成功后终端也会打印实际地址。

| 入口 | 浏览器地址 |
| --- | --- |
| 首页 | http://服务器IP:8501/ |
| 临床 | http://服务器IP:8501/clinical/ |
| 商业化 | http://服务器IP:8501/commercial/ |

商业化使用原测试账号密码。核对临床示例导入和商业化登录后的文件上传页。若服务器自检通过但办公电脑无法打开，检查办公网路由、访问控制、服务器防火墙和浏览器代理。Windows 可在 PowerShell 执行 `Test-NetConnection 服务器IP -Port 8501`。若商业化持续重连，检查中间代理是否支持 WebSocket。

## 5. 检查、备份和维护

在 alds-offline 目录执行自检，应得到五个 200。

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

停机用 `sudo docker compose down`，勿加 -v。重新启动用 `sudo docker compose up -d --no-build --pull never --wait`。回滚时先备份并停止新版本，再回旧目录加载上一版兼容镜像及配置，必要时恢复配套数据库备份。

商业化沿用 Streamlit 和文件配置。包内不含业务订单、报价及完整优化主数据。请在 input_tables/ 补齐旧项目要求的 detailer_config.yaml 等路线、车型及箱型资料，保证容器 UID 10001 可读。
