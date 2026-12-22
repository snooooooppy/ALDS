#!/usr/bin/env bash
# Run from the existing deployment directory. Never read credentials or database contents.
set -euo pipefail
[[ -f compose.yaml ]] || { echo '请先进入现有离线部署目录'; exit 1; }
date -u +%FT%TZ
docker version --format 'docker={{.Server.Version}}'
docker compose version
docker info --format 'cpu={{.NCPU}} memory_bytes={{.MemTotal}}'
df -Pk .
if [[ -n ${1:-} ]]; then
    sha256sum -- "$1"
fi
for file in compose.yaml deploy.sh check.sh images.tar; do
    if [[ -f $file ]]; then sha256sum -- "$file"; fi
done
for service in gateway clinical commercial; do
    id=$(docker compose -f compose.yaml ps -q "$service")
    [[ -n $id && $id != *$'\n'* ]] || { echo "$service 未运行或实例数异常"; exit 1; }
    echo "service=$service"
    docker inspect --format '{{.Config.Image}} {{.Image}} {{.State.Status}}
{{range .Mounts}}{{.Type}} {{.Name}} -> {{.Destination}} rw={{.RW}}
{{end}}' "$id"
    if [[ $service == gateway ]]; then docker port "$id" 8080/tcp; fi
    if [[ $service == clinical ]]; then
        docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "$id" |
            awk '/^ALDS_PUBLIC_SCHEME=(http|https)$|^ALDS_REQUIRE_LOGIN=(0|1|http-test)$/{print}'
    fi
done
