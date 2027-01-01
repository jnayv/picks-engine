#!/usr/bin/env bash
# Deploy (or redeploy) the private Picks Engine site to Cloudflare Workers, free plan.
# Needs CLOUDFLARE_API_TOKEN (env var). First run creates the KV store, sets the login password and prints it ONCE.
set -euo pipefail
D=/mnt/project-files/site; V=/mnt/project-files/visual; W="npx -y wrangler@4.162.0"
: "${CLOUDFLARE_API_TOKEN:?set CLOUDFLARE_API_TOKEN}"
API=https://api.cloudflare.com/client/v4; H=(-H "Authorization: Bearer $CLOUDFLARE_API_TOKEN" -H "Content-Type: application/json")
B=/tmp/pe_site; rm -rf "$B"; mkdir -p "$B/public"; cp "$D/worker.js" "$D/espn.js" "$B/"; cp "$V/index.html" "$B/public/index.html"; cp -r "$D"/static/* "$B/public/"
FIRST=0
if [ ! -f "$D/config.json" ]; then
  FIRST=1
  ACC=${CLOUDFLARE_ACCOUNT_ID:-$(curl -s "${H[@]}" "$API/accounts" | python3 -c "import json,sys;print(json.load(sys.stdin)['result'][0]['id'])")}
  KV=$(curl -s "${H[@]}" -X POST "$API/accounts/$ACC/storage/kv/namespaces" -d '{"title":"picks-engine"}' | python3 -c "import json,sys;r=json.load(sys.stdin);print(r['result']['id'] if r.get('success') else '')")
  [ -n "$KV" ] || KV=$(curl -s "${H[@]}" "$API/accounts/$ACC/storage/kv/namespaces?per_page=100" | python3 -c "import json,sys;print([n['id'] for n in json.load(sys.stdin)['result'] if n['title']=='picks-engine'][0])")
  SUB=$(curl -s "${H[@]}" "$API/accounts/$ACC/workers/subdomain" | python3 -c "import json,sys;r=json.load(sys.stdin);print((r.get('result') or {}).get('subdomain') or '')")
  [ -n "$SUB" ] || curl -s -o /dev/null "${H[@]}" -X PUT "$API/accounts/$ACC/workers/subdomain" -d "{\"subdomain\":\"picks-$(python3 -c 'import secrets;print(secrets.token_hex(3))')\"}"
  printf '{"account_id":"%s","kv_id":"%s"}\n' "$ACC" "$KV" > "$D/config.json"
fi
ACC=$(python3 -c "import json;print(json.load(open('$D/config.json'))['account_id'])"); KV=$(python3 -c "import json;print(json.load(open('$D/config.json'))['kv_id'])")
sed "s/KV_ID_PLACEHOLDER/$KV/" "$D/wrangler.toml" > "$B/wrangler.toml"
cd "$B"; export CLOUDFLARE_ACCOUNT_ID=$ACC
$W deploy 2>&1 | tail -n 8
if [ "$FIRST" = 1 ]; then
  PW=${SITE_PASSWORD:-$(python3 -c "import secrets;print('-'.join(secrets.choice(['obsidian','orb','lock','sweat','galaxy','slip','edge','prism','volt','comet','ember','nova']) for _ in range(3))+'-'+str(secrets.randbelow(90)+10))")}
  printf '%s' "$PW" | $W secret put SITE_PASSWORD >/dev/null
  python3 -c "import secrets;print(secrets.token_urlsafe(32),end='')" | $W secret put SITE_SECRET >/dev/null
  echo "SITE PASSWORD (shown once, not saved): $PW"
fi
sha1sum "$V/index.html" | cut -d" " -f1 > "$D/deployed.sha"
[ -n "${PAGE_ONLY:-}" ] || bash "$D/push.sh" picks   # live.json is kept by the Worker (ESPN); never overwrite it with an old file
