#!/usr/bin/env bash
# Run on a connected build machine with linux/amd64 Docker support.
set -euo pipefail
cd "$(dirname "$0")/../.."
src=$PWD/packaging/offline
mkdir -p dist
tmp=$(mktemp -d "$PWD/dist/build.XXXXXXXX")
trap 'rm -rf "$tmp"' EXIT
out=$tmp/alds-offline
archive=alds-office-ubuntu24.04-amd64.tar.gz
mkdir -p "$out/docker-debs" "$tmp/gateway"
cp "$src"/{README.md,compose.yaml,deploy.sh,install-docker.sh,check.sh} "$out/"
# Only the explicitly requested test accounts may enter this internal archive.
install -m 600 commercial-logistics/user_config.json "$out/test-users.json"
uv run --no-sync python - "$out/test-users.json" <<'PYTHON'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as f:
    config = json.load(f)
if set(config) != {"users"} or set(config["users"]) != {"test01", "test02", "test03", "admin"}:
    raise SystemExit("账号配置变化，请先核对离线包的测试账号范围")
PYTHON
while read -r hash url; do
    file=docker-debs/${url##*/}
    curl --retry 3 -fsSL "$url" -o "$out/$file"
    printf '%s  %s\n' "$hash" "$file" >> "$out/docker-debs.sha256"
done < "$src/debs.lock"
(cd "$out" && shasum -a 256 -c docker-debs.sha256)

(cd web && npm ci && npm run build -- --base=/clinical/ --outDir="$tmp/gateway/clinical")
cp "$src/gateway.conf" "$tmp/gateway/"
docker build --platform linux/amd64 -f "$src/Gateway.Dockerfile" -t alds-gateway:offline-ip-v1 "$tmp/gateway"

uv export --frozen --no-dev --no-emit-project --no-hashes -o "$tmp/clinical.txt" >/dev/null
for app in clinical commercial; do
    source_dir=src
    req=(-r "$tmp/clinical.txt")
    if [[ $app == commercial ]]; then
        source_dir=commercial-logistics/src
        req=(-r commercial-logistics/pyproject.toml --extra web)
    fi
    uv pip install "${req[@]}" --python-version 3.12 --python-platform x86_64-manylinux_2_28 \
        --only-binary :all: --target "$tmp/$app/lib"
    cp -R "$source_dir" "$tmp/$app/src"
    find "$tmp/$app/src" -name __pycache__ -type d -prune -exec rm -rf {} +
    docker build --platform linux/amd64 -f "$src/Python.Dockerfile" -t "alds-$app:offline-ip-v1" "$tmp/$app"
done
docker image save -o "$out/images.tar" alds-{gateway,commercial,clinical}:offline-ip-v1
(cd "$out" && shasum -a 256 images.tar test-users.json docker-debs.sha256 install-docker.sh deploy.sh check.sh compose.yaml README.md > SHA256SUMS)
umask 077
COPYFILE_DISABLE=1 tar -C "$tmp" -czf "$tmp/$archive" alds-offline
(cd "$tmp" && shasum -a 256 "$archive" > "$archive.sha256")
mv "$tmp/$archive" "$tmp/$archive.sha256" dist/
