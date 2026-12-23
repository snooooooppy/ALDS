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
# Preserve HTTPS across upgrades. Never silently downgrade a configured deployment.
scheme=${2:-}
if [[ -z $scheme && -f .env ]]; then scheme=$(sed -n 's/^ALDS_PUBLIC_SCHEME=//p' .env); fi
scheme=${scheme:-http}
login=${3:-}
if [[ -z $login && $scheme == http && -f .env ]]; then login=$(sed -n 's/^ALDS_REQUIRE_LOGIN=//p' .env); fi
if [[ -z $login && $scheme == https ]]; then login=1; fi
case "$scheme/$login" in
    https/1) ;;
    http/http-test)
        if [[ ! $ip =~ ^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.) ]]; then
            echo 'HTTP 测试只允许私网 IPv4'; exit 1
        fi
        echo 'HTTP 连接未加密，仅可使用专用测试口令和模拟数据'
        ;;
    *) echo '个人账号请使用 https 1 或受控内网 http http-test'; exit 1 ;;
esac
if [[ -f .env ]]; then
    if [[ $scheme == http ]] && grep -qx 'ALDS_PUBLIC_SCHEME=https' .env; then
        echo '禁止将 HTTPS 部署降级到 HTTP'; exit 1
    fi
fi
case "$scheme" in
    https)
        command -v curl >/dev/null
        command -v openssl >/dev/null
        for file in tls/{fullchain.pem,server.key,ca.pem}; do
            [[ -s "$file" && ! -L "$file" ]] || { echo "缺少证书文件或文件异常 $file"; exit 1; }
        done
        chmod 600 tls/server.key
        openssl verify -purpose sslserver -verify_ip "$ip" -CAfile tls/ca.pem \
            -untrusted tls/fullchain.pem tls/fullchain.pem
        cert_pub=$(openssl x509 -in tls/fullchain.pem -pubkey -noout)
        key_pub=$(openssl pkey -in tls/server.key -passin pass: -pubout)
        [[ $key_pub == "$cert_pub" ]] || { echo "证书与私钥不匹配"; exit 1; }
        ;;
    http) ;;
    *) echo "访问协议必须为 http 或 https"; exit 1 ;;
esac
export ALDS_SERVER_IP="$ip" ALDS_PUBLIC_SCHEME="$scheme" ALDS_REQUIRE_LOGIN="$login"
retention=""
if [[ -f .env ]]; then
    retention=$(grep -E '^ALDS_(PACKING_WORKERS|(STOP|WARN)_MIB|(BACKUP|FAILED|REMIND|REPORT|LOG|ENDED)_DAYS|BACKUP_HOUR|REPLICA_MOUNT)=' .env || true)
fi
replica=$(sed -n 's/^ALDS_REPLICA_MOUNT=//p' <<< "$retention")
replica=${ALDS_REPLICA_MOUNT:-$replica}
if [[ -n $replica && ( $replica != /* || ! -d $replica ) ]]; then
    echo "请先挂载独立备份目录并使用绝对路径"
    exit 1
fi
printf 'ALDS_SERVER_IP=%s\nALDS_PUBLIC_SCHEME=%s\nALDS_REQUIRE_LOGIN=%s\n' "$ip" "$scheme" "$login" > .env
if [[ -n $retention ]]; then printf '%s\n' "$retention" >> .env; fi
mkdir -p input_tables
chmod 755 input_tables
docker image load -i images.tar
for service in gateway clinical commercial; do
    [[ $(docker image inspect "alds-$service:offline-uat-p8" --format '{{.Os}}/{{.Architecture}}') == linux/amd64 ]]
done
# Validate the clinical image and the existing volume before launching any service.
docker compose -f compose.yaml run --rm --no-deps --pull never -T clinical python -c '
from alds.adapters.persistence.db import check_server_database
from alds.config.runtime_paths import resource_root
from alds.config.settings import Settings
if not (resource_root() / "web/dist/clinical/index.html").is_file():
    raise SystemExit("缺少临床前端资源")
check_server_database(Settings.from_env().paths.database_path)'
docker compose -f compose.yaml up -d --no-build --pull never --wait --wait-timeout 180
docker compose -f compose.yaml ps
bash check.sh
