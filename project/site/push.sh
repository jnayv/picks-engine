#!/usr/bin/env bash
# Push picks.json / live.json to the private site's KV store. Free (KV writes, ~1000/day limit; live loop uses ~210 max).
# Usage: bash push.sh picks|live|both   (no-op if CLOUDFLARE_API_TOKEN or config.json is missing)
set -u
D=/mnt/project-files/site; V=/mnt/project-files/visual
[ -n "${CLOUDFLARE_API_TOKEN:-}" ] && [ -f "$D/config.json" ] || { echo "site push skipped (no token/config)"; exit 0; }
ACC=$(python3 -c "import json;print(json.load(open('$D/config.json'))['account_id'])")
KV=$(python3 -c "import json;print(json.load(open('$D/config.json'))['kv_id'])")
put(){ curl -s -o /dev/null -w "$1 %{http_code}\n" -X PUT -H "Authorization: Bearer $CLOUDFLARE_API_TOKEN" -H "Content-Type: application/json" \
  --data-binary @"$V/$1" "https://api.cloudflare.com/client/v4/accounts/$ACC/storage/kv/namespaces/$KV/values/$1"; }
case "${1:-both}" in picks) put picks.json;; live) put live.json;; *) put picks.json; put live.json;; esac
