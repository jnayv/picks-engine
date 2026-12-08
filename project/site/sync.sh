#!/usr/bin/env bash
# Keep the private site in step with the Claude page: redeploy if visual/index.html changed since the last deploy, then push picks.
D=/mnt/project-files/site; V=/mnt/project-files/visual
[ -n "${CLOUDFLARE_API_TOKEN:-}" ] && [ -f "$D/config.json" ] || { echo "site sync skipped (no token/config)"; exit 0; }
now=$(sha1sum "$V/index.html" | cut -d" " -f1)
if [ "$now" != "$(cat "$D/deployed.sha" 2>/dev/null)" ]; then bash "$D/deploy.sh" 2>&1 | grep -E "Deployed|https://|error|ERROR" ; else bash "$D/push.sh" picks; fi
