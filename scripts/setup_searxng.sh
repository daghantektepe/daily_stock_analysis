#!/usr/bin/env bash
set -euo pipefail

# One-command self-hosted SearXNG setup for Daily Stock Analysis.
# Binds strictly to 127.0.0.1:8888 with JSON output enabled and a 256 MB RAM cap.
# Recommended host memory: >= 2 GB RAM (avoid running Docker daemon on <= 1 GB VMs).

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
SEARX_DIR="$REPO_ROOT/deploy/searxng"
SETTINGS_FILE="$SEARX_DIR/settings.yml"

if ! command -v docker >/dev/null 2>&1; then
  echo "Docker not found. Install Docker first (e.g. curl -fsSL https://get.docker.com | sh) and re-run."
  exit 1
fi

if grep -q "__CHANGE_ME_WITH_SETUP_SCRIPT__" "$SETTINGS_FILE"; then
  SECRET="$(openssl rand -hex 32 2>/dev/null || python3 -c 'import secrets; print(secrets.token_hex(32))')"
  sed -i.bak "s|__CHANGE_ME_WITH_SETUP_SCRIPT__|${SECRET}|g" "$SETTINGS_FILE"
  rm -f "${SETTINGS_FILE}.bak"
  echo "Generated random SearXNG secret_key in $SETTINGS_FILE"
fi

cd "$SEARX_DIR"
docker compose up -d

echo "Waiting for SearXNG JSON API on http://127.0.0.1:8888 ..."
ok=0
for _ in $(seq 1 25); do
  if curl -fsS "http://127.0.0.1:8888/search?q=NVDA+stock&format=json" | grep -q '"results"'; then
    ok=1
    break
  fi
  sleep 1
done

if [ "$ok" -ne 1 ]; then
  echo "SearXNG did not respond with JSON results in time. Check: docker logs dsa-searxng"
  exit 1
fi

echo "SEARXNG_OK: http://127.0.0.1:8888"
echo "Add to .env:"
echo "  SEARXNG_BASE_URLS=http://127.0.0.1:8888"
echo "  SEARXNG_PUBLIC_INSTANCES_ENABLED=false"
