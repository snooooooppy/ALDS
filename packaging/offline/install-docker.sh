#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
[[ $EUID == 0 ]] || { echo "请用 sudo bash install-docker.sh"; exit 1; }
. /etc/os-release
[[ $ID == ubuntu && $VERSION_ID == 24.04 && $(dpkg --print-architecture) == amd64 ]] || { echo "仅适用于 Ubuntu 24.04 amd64"; exit 1; }
sha256sum --check --quiet docker-debs.sha256
installed() { [[ $(dpkg-query -W -f='${Status}' "$1" 2>/dev/null) == 'install ok installed' ]]; }
if command -v docker >/dev/null; then
    if docker compose version; then
        echo "Docker 与 Compose 已存在，未修改系统。"
        exit 0
    fi
    echo "已有 Docker，仅安装 Compose 插件。"
    packages=(./docker-debs/docker-compose-plugin_*.deb)
else
    for pkg in containerd runc docker.io docker-ce podman-docker moby-engine; do
        if installed "$pkg"; then echo "检测到 $pkg，请联系管理员确认容器运行时，未卸载任何软件。"; exit 1; fi
    done
    packages=()
    for file in ./docker-debs/*.deb; do
        name=$(basename "$file")
        installed "${name%%_*}" || packages+=("$file")
    done
fi
apt-get -o Dir::Etc::sourcelist=/dev/null -o Dir::Etc::sourceparts=- --no-remove --no-install-recommends -y install "${packages[@]}"
systemctl enable --now docker
docker version
docker compose version
