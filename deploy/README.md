# 部署与恢复

适用于单台 Linux 服务器、单应用实例、内网 HTTPS。数据库为本地 SQLite（WAL），前端构建产物由后端直接托管。

## 1. 准备

```bash
sudo useradd --system --create-home --shell /usr/sbin/nologin alds
sudo mkdir -p /opt/alds /var/lib/alds /var/backups/alds /etc/alds
sudo chown -R alds:alds /opt/alds /var/lib/alds /var/backups/alds
sudo chmod 750 /etc/alds
```

服务器需 Python 3.12、Node 20+（仅构建前端）、nginx。SQLite 运行时需 ≥ 3.7.16.1（WAL 修复）。

## 2. 安装

```bash
sudo -u alds git clone <repo> /opt/alds
cd /opt/alds
sudo -u alds python3.12 -m venv .venv
sudo -u alds .venv/bin/pip install .

sudo -u alds env ALDS_DB_URL=sqlite:////var/lib/alds/alds.db \
  ALDS_DATASETS_DIR=/var/lib/alds/datasets \
  .venv/bin/alembic upgrade head

sudo -u alds env ALDS_DB_URL=sqlite:////var/lib/alds/alds.db \
  .venv/bin/alds-admin create-admin --username admin
```

前端构建：

```bash
cd /opt/alds/web
sudo -u alds npm ci
sudo -u alds npm run build
```

## 3. 配置与启动

```bash
sudo cp deploy/alds.env.example /etc/alds/alds.env
sudo chown alds:alds /etc/alds/alds.env
sudo chmod 600 /etc/alds/alds.env
# 按需修改数据库路径、会话时长；HTTPS 下 ALDS_COOKIE_SECURE=1

sudo cp deploy/alds.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now alds
curl -fsS http://127.0.0.1:8000/healthz
```

**只允许一个应用实例**：SQLite 写者串行，`--workers 1` 是硬约束。不要同时起多个 uvicorn 进程。

## 4. nginx 与证书

```bash
sudo cp deploy/nginx.conf /etc/nginx/conf.d/alds.conf
# 放置证书到 /etc/ssl/alds/fullchain.pem 与 privkey.pem
sudo nginx -t && sudo systemctl reload nginx
```

Cookie 为 `Secure + HttpOnly + SameSite=Lax`，必须经 HTTPS 访问。

## 5. 每日备份

```bash
sudo cp deploy/alds-backup.service deploy/alds-backup.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now alds-backup.timer
```

手动执行：

```bash
sudo -u alds env $(cat /etc/alds/alds.env | xargs) \
  /opt/alds/.venv/bin/alds-backup backup \
  --out /var/backups/alds --retention 14 --datasets /var/lib/alds/datasets
```

备份包含数据库与 `state/datasets` 原始文件，默认保留 14 份。

## 6. 恢复演练（发布前至少执行一次，之后每季度）

```bash
sudo systemctl stop alds
sudo -u alds /opt/alds/.venv/bin/alds-backup verify --db /var/backups/alds/alds-YYYYmmdd-HHMMSS.db
sudo -u alds cp /var/backups/alds/alds-YYYYmmdd-HHMMSS.db /var/lib/alds/alds.db
sudo -u alds tar -xzf /var/backups/alds/datasets-YYYYmmdd-HHMMSS.tar.gz -C /var/lib/alds
sudo systemctl start alds
curl -fsS http://127.0.0.1:8000/healthz
# 登录后打开一个历史批次，按原修订导出，核对关键单元格
```

恢复后要验证：

1. `/healthz` 正常；
2. 历史批次仍能打开；
3. 按原修订重复导出，文件字节一致；
4. 审计可查。

## 7. 升级

```bash
sudo systemctl stop alds
cd /opt/alds && sudo -u alds git pull
sudo -u alds .venv/bin/pip install .
sudo -u alds env ALDS_DB_URL=sqlite:////var/lib/alds/alds.db .venv/bin/alembic upgrade head
cd web && sudo -u alds npm ci && sudo -u alds npm run build
sudo systemctl start alds
```

升级前先做一次手动备份；已生成的修订按快照渲染，不受新代码影响。

旧草稿（快照 schema 低于当前版本）不能直接放行：请用原数据新建批次，重新计算与校验后再放行。已放行的旧修订仍可查看和按原档导出。
