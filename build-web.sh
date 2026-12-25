#!/usr/bin/env bash
# Build our patched FreeFrame web image: Next.js build on the laptop (no Docker there), image assembled on the server.
# Usage: ./build-web.sh [tag] [image suffix]   (default 1.24.1 claude3; a new suffix keeps the old image for rollback)
set -euo pipefail
TAG=${1:-1.24.1}; SUF=${2:-claude3}
HERE=$(cd "$(dirname "$0")" && pwd)
SRC=$(mktemp -d)
git clone -q --depth 1 -b "v$TAG" https://github.com/Techiebutler/freeframe.git "$SRC"
git -C "$SRC" apply "$HERE/patches/web-claude.patch"
rsync -a --delete --exclude node_modules --exclude .next "$SRC/apps/web/" laptop:~/ffweb/
ssh laptop 'export PATH=~/opt/node-v24/bin:$PATH NEXT_PUBLIC_API_URL=/api NEXT_PUBLIC_BASE_PATH= NEXT_TELEMETRY_DISABLED=1
  cd ~/ffweb && pnpm install --frozen-lockfile >/dev/null && pnpm build >/tmp/ffweb-build.log 2>&1 || { tail -30 /tmp/ffweb-build.log; exit 1; }'
OUT=$SRC/out; mkdir -p "$OUT/.next"
rsync -a laptop:~/ffweb/.next/standalone/ "$OUT/"
rsync -a laptop:~/ffweb/.next/static "$OUT/.next/"
rsync -a laptop:~/ffweb/public "$OUT/"
cp "$SRC/apps/web/docker-entrypoint.sh" "$OUT/"
cp "$HERE/web-runner.Dockerfile" "$OUT/Dockerfile"
docker build -q -t "freeframe-web:$TAG-$SUF" "$OUT"
rm -rf "$SRC"
echo "built freeframe-web:$TAG-$SUF"
