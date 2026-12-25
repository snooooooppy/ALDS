#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
ip=$(sed -n 's/^ALDS_SERVER_IP=//p' .env)
[[ $ip =~ ^[0-9]+(\.[0-9]+){3}$ ]] || { echo '请先运行 deploy.sh 配置服务器 IP'; exit 1; }
scheme=$(sed -n 's/^ALDS_PUBLIC_SCHEME=//p' .env)
scheme=${scheme:-http}
[[ $scheme == http || $scheme == https ]] || exit 1
for uri in / /clinical/ /clinical/master-data /clinical/favicon.svg /clinical/api/v1/health /clinical/api/v1/session /commercial/ /commercial/_stcore/health; do
    expected=200
    if grep -Eq '^ALDS_REQUIRE_LOGIN=(1|http-test)$' .env; then
        case "$uri" in
            /clinical/api/v1/session) expected=401 ;;
            /commercial/) expected=302 ;;
        esac
    fi
    if [[ $scheme == https ]]; then
        code=$(curl --noproxy '*' --cacert tls/ca.pem --max-time 12 -sS -o /dev/null \
            -w '%{http_code}' "https://$ip:8501$uri")
        echo "https://$ip:8501$uri  $code"
        [[ $code == "$expected" ]]
        continue
    fi
    exec 3<>"/dev/tcp/$ip/8501"
    printf 'GET %s HTTP/1.1\r\nHost: %s:8501\r\nConnection: close\r\n\r\n' "$uri" "$ip" >&3
    read -rt 12 -r proto code desc <&3
    exec 3>&-
    echo "http://$ip:8501$uri  $code"
    [[ $code == "$expected" ]]
done
