#!/usr/bin/env bash
# Build the gateway and clinical contexts after npm ci. No credentials or Docker required.
set -euo pipefail
tmp=${1:?Provide an absolute staging directory}
[[ $tmp == /* && -d $tmp ]] || exit 1
cd "$(dirname "$0")/../.."
clinical=$tmp/clinical/app
mkdir -p "$tmp/gateway" "$clinical/apps/clinical/backend" "$clinical/web/dist"
(
    cd web
    export VITE_ALDS_SERVER=1
    npm run build -w @alds/portal -- --outDir="$tmp/gateway/portal"
    npm run build -w @alds/clinical -- --outDir="$clinical/web/dist/clinical"
)
cp packaging/offline/gateway.conf "$tmp/gateway/"

# Keep the layout expected by resource_root(). Only external wheels go into lib/.
uv export --frozen --package alds --no-dev --no-emit-workspace --no-hashes -o "$tmp/clinical.txt" >/dev/null
cp -R apps/clinical/backend/src "$clinical/apps/clinical/backend/"
for package in packing spreadsheet; do
    mkdir -p "$clinical/packages/python/$package"
    cp -R "packages/python/$package/src" "$clinical/packages/python/$package/"
done
cp -R packaging/offline/listeners "$tmp/gateway/"
