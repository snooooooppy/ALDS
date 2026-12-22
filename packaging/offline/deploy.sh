#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
sha256sum --check --quiet SHA256SUMS
if ! docker info >/dev/null 2>&1 || ! docker compose version; then
    echo "请确认 Docker 已启动并使用 sudo。未安装时先运行 sudo bash install-docker.sh。"
    exit 1
fi
ip=${1:-}
if [[ -z $ip && -f .env ]]; then ip=$(sed -n 's/^ALDS_SERVER_IP=//p' .env); fi
if [[ ! $ip =~ ^[0-9]+(\.[0-9]+){3}$ || $ip == 127.* ]] ||
   ! ip -o -4 addr show scope global | awk '{split($4,a,"/");print a[1]}' | grep -Fx "$ip" >/dev/null; then
    echo "请运行 ip -br -4 addr 查看地址，再执行 sudo bash deploy.sh 服务器内网IPv4"
    exit 1
fi
export ALDS_SERVER_IP="$ip"
printf 'ALDS_SERVER_IP=%s\n' "$ip" > .env
mkdir -p config input_tables
chmod 700 config
chmod 755 input_tables
if [[ ! -e config/user_config.json ]]; then
    install -m 600 test-users.json config/user_config.json
    echo "已导入随包的商业化测试账号。"
else
    echo "保留现有账号，未覆盖 config/user_config.json。"
fi
[[ -f config/user_config.json && ! -L config/user_config.json ]] || { echo "账号文件异常"; exit 1; }
# 目录限制宿主机访问，容器只挂载其中的单个只读文件。
chmod 644 config/user_config.json
docker image load -i images.tar
for service in gateway clinical commercial; do
    [[ $(docker image inspect "alds-$service:offline-uat-p1" --format '{{.Os}}/{{.Architecture}}') == linux/amd64 ]]
done
# Validate the clinical image and the existing volume before launching any service.
docker compose -f compose.yaml run --rm --no-deps --pull never -T clinical python -c '
from alds.adapters.persistence.db import check_server_database
from alds.config.runtime_paths import resource_root
from alds.config.settings import Settings
if not (resource_root() / "web/dist/clinical/index.html").is_file():
    raise SystemExit("缺少临床前端资源")
check_server_database(Settings.from_env().paths.database_path)'
docker compose -f compose.yaml run --rm --no-deps --pull never -T commercial python -c '
import json
with open("user_config.json", encoding="utf-8") as f:
    users = json.load(f)["users"]
if not users or not all(n and isinstance(u.get("password"),str) and u["password"] for n,u in users.items()):
    raise SystemExit("请检查 config/user_config.json 中的账号和密码")'
docker compose -f compose.yaml up -d --no-build --pull never --wait --wait-timeout 180
docker compose -f compose.yaml ps
bash check.sh
