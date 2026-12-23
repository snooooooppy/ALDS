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
revision=${ALDS_RELEASE_COMMIT:-$(git rev-parse HEAD)}
[[ $revision =~ ^[0-9a-f]{40}$ ]] || exit 1
tag=offline-uat-p8
mkdir -p "$out/docker-debs" "$tmp/commercial/app"
cp "$src"/{README.md,compose.yaml,deploy.sh,baseline.sh,install-docker.sh,check.sh} "$out/"
while read -r hash url; do
    file=docker-debs/${url##*/}
    if [[ -n ${ALDS_DEB_CACHE:-} && -f "$ALDS_DEB_CACHE/${url##*/}" ]]; then
        cp "$ALDS_DEB_CACHE/${url##*/}" "$out/$file"
    else
        curl --retry 3 -fsSL "$url" -o "$out/$file"
    fi
    printf '%s  %s\n' "$hash" "$file" >> "$out/docker-debs.sha256"
done < "$src/debs.lock"
(cd "$out" && shasum -a 256 -c docker-debs.sha256)

(cd web && npm ci)
bash "$src/prepare-clinical.sh" "$tmp"
docker build --platform linux/amd64 -f "$src/Gateway.Dockerfile" -t "alds-gateway:$tag" "$tmp/gateway"

cp -R commercial-logistics/src "$tmp/commercial/app/"
for app in clinical commercial; do
    req=(-r "$tmp/clinical.txt")
    if [[ $app == commercial ]]; then
        req=(-r commercial-logistics/pyproject.toml --extra web)
    fi
    uv pip install "${req[@]}" --python-version 3.12 --python-platform x86_64-manylinux_2_28 \
        --only-binary :all: --target "$tmp/$app/lib"
    find "$tmp/$app/app" -name __pycache__ -type d -prune -exec rm -rf {} +
    docker build --platform linux/amd64 -f "$src/Python.Dockerfile" -t "alds-$app:$tag" "$tmp/$app"
done
printf 'ALDS UAT P8  %s  linux/amd64\n' "$revision" > "$out/RELEASE.txt"
for service in gateway clinical commercial; do
    docker image inspect "alds-$service:$tag" --format '{{index .RepoTags 0}} {{.Id}} {{.Os}}/{{.Architecture}}' >> "$out/RELEASE.txt"
done
docker image save -o "$out/images.tar" alds-{gateway,commercial,clinical}:"$tag"
(cd "$out" && shasum -a 256 RELEASE.txt images.tar docker-debs.sha256 install-docker.sh deploy.sh baseline.sh check.sh compose.yaml README.md > SHA256SUMS)
umask 077
# Avoid macOS extended attribute records that GNU tar warns about on Ubuntu.
COPYFILE_DISABLE=1 tar --format=ustar -C "$tmp" -czf "$tmp/$archive" alds-offline
(cd "$tmp" && shasum -a 256 "$archive" > "$archive.sha256")
mv "$tmp/$archive" "$tmp/$archive.sha256" dist/
