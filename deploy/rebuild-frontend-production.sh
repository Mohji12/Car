#!/usr/bin/env bash
# Run on the EC2 server from repo root after git pull.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
FRONTEND="$REPO_ROOT/artifacts/carwebs-motors"
NGINX_ROOT="${NGINX_ROOT:-/var/www/carwebs/dist/public}"

cd "$FRONTEND"
# Do not set VITE_API_BASE_URL in production — build uses same-origin /api.
rm -f .env.production .env

if command -v pnpm >/dev/null 2>&1; then
  pnpm install
  pnpm run build
else
  npm install
  npm run build
fi

sudo mkdir -p "$NGINX_ROOT"
sudo rsync -a --delete "$FRONTEND/dist/public/" "$NGINX_ROOT/"
sudo nginx -t
sudo systemctl reload nginx

echo "Frontend deployed to $NGINX_ROOT"