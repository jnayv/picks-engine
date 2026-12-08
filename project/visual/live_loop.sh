#!/bin/bash
# Refresh visual/live.json every 2 min until all of today's pick games are final (max 7h). PropLine budget ~3 req/refresh.
# 2026-12-08: once the GitHub Actions scheduler takes over, this marker stops the old Claude-run tasks (never both)
[ -f /mnt/project-files/.scheduler_github ] && [ -z "${GITHUB_ACTIONS:-}" ] && { echo "scheduler moved to GitHub Actions (.scheduler_github); Claude run skipped"; exit 0; }
L=/mnt/project-files/visual/live_loop.lock
if [ -f $L ] && [ $(( $(date +%s) - $(stat -c %Y $L) )) -lt 400 ]; then echo "another live loop is running; exiting"; exit 0; fi
python3 /mnt/project-files/visual/build_picks.py >/dev/null 2>&1; bash /mnt/project-files/site/sync.sh >/dev/null 2>&1  # redeploys site if the page design changed
end=$(( $(date +%s) + 7*3600 )); fails=0
while [ $(date +%s) -lt $end ]; do
  touch $L
  out=$(python3 /mnt/project-files/visual/live.py 2>&1 | tail -1); echo "$(date -u +%H:%M:%SZ) $out"
  bash /mnt/project-files/site/push.sh live >/dev/null 2>&1  # private Cloudflare site (no-op without token)
  echo "$out" | grep -q 'PROPLINE_API_KEY not set' && echo "PROPLINE_API_KEY not set, stopping" && break
  if echo "$out" | grep -q '"retry": true'; then  # feed error: retry with backoff (4, 8, then every 10 min), never "final"
    fails=$((fails+1)); [ $fails -ge 30 ] && echo "feed failing repeatedly (30x), stopping" && break
    w=$((120 * 2**fails)); [ $w -gt 600 ] && w=600; sleep $w; continue
  fi
  fails=0
  echo "$out" | grep -q '"not_final": 0' && echo "all final, stopping" && break
  echo "$out" | grep -q '"games": 0' && sleep 600 && continue
  sleep 120
done
rm -f $L
