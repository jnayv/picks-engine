#!/bin/bash
# Check the three keys work, without spending Odds API credits (the /sports list is free). Prints status codes only.
c() { curl -s -o /dev/null -w "%{http_code}" "$@"; }
echo "ODDS_API_KEY: $( [ -n "$ODDS_API_KEY" ] && c "https://api.the-odds-api.com/v4/sports?apiKey=$ODDS_API_KEY" || echo missing)"
echo "PROPLINE_API_KEY: $( [ -n "$PROPLINE_API_KEY" ] && c -H "X-API-Key: $PROPLINE_API_KEY" https://api.prop-line.com/v1/sports/football_nfl/scores || echo missing)"
if [ -n "$CLOUDFLARE_API_TOKEN" ]; then
  ACC=$(python3 -c "import json;print(json.load(open('/mnt/project-files/site/config.json'))['account_id'])")
  KV=$(python3 -c "import json;print(json.load(open('/mnt/project-files/site/config.json'))['kv_id'])")
  echo "CLOUDFLARE_API_TOKEN verify: $(c -H "Authorization: Bearer $CLOUDFLARE_API_TOKEN" https://api.cloudflare.com/client/v4/user/tokens/verify)"
  echo "CLOUDFLARE KV read: $(c -H "Authorization: Bearer $CLOUDFLARE_API_TOKEN" https://api.cloudflare.com/client/v4/accounts/$ACC/storage/kv/namespaces/$KV/values/picks.json)"
  echo "CLOUDFLARE workers access: $(c -H "Authorization: Bearer $CLOUDFLARE_API_TOKEN" https://api.cloudflare.com/client/v4/accounts/$ACC/workers/scripts)"
else echo "CLOUDFLARE_API_TOKEN: missing"; fi
