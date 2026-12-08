> UPDATE 2026-12-04 (v20): the Claude page now reads visual/picks.json straight from project files (like live.json).
> After new picks/results you only need: `python3 /mnt/project-files/visual/build_picks.py` then `bash /mnt/project-files/site/sync.sh`.
> NO artifact republish is needed for data. Only the thread "Redesign the picks engine visual" republishes the page (design changes).

# Picks Engine visual: refresh step (run after every pick or grading run)
Artifact: https://claude.ai/code/artifact/272da914-9b4b-480b-a76a-c5ad15b71d1f
Page source: /mnt/project-files/visual/index.html (edit only via the "Redesign the picks engine visual" thread).

1. Build (read-only on all sources, ~10 s):
   python3 /mnt/project-files/visual/build_picks.py
   -> writes /mnt/project-files/visual/picks.json from NBA engine.db picks, NFL engine.db game picks,
      daily_grading/reports/grade_*.csv props, newest cloud_nfl_2026/runs/*/props_checked.csv (final_lean),
      cloud_nfl_2026/notes.db research picks, and visual/manual_picks.json (pre-cloud picks).
2. Copy into your working dir (the Artifact tool can't read /mnt/project-files directly):
   mkdir -p /home/user/picks_visual && cp /mnt/project-files/visual/index.html /mnt/project-files/visual/picks.json /home/user/picks_visual/
3. Publish (same artifact, not a new one). Read it once first if your session never has (action "read", url above), then:
   Artifact publish: url=<above>, file_path=/home/user/picks_visual/index.html, files={"picks.json": "/home/user/picks_visual/picks.json"}, label "Daily picks refresh"
If the build fails, skip the publish; never block picks or grading on it.

## Live tracker (added 2026-12-04)
- live.py -> visual/live.json (PropLine free API: /sports/{nba|nfl}/scores + /events/{id}/stats; env PROPLINE_API_KEY; ~3 req/refresh).
- live_loop.sh refreshes every 2 min until today's pick games are final (max 7h, lock file prevents duplicates). Log: live_loop.log.
- Scheduled tasks (fresh session each): "Live score feed for picks visual" daily 6:47 PM ET (trig_01BTxPwkSHEZyEYPFpyk3H5h),
  "... (Sunday early games)" Sun 12:47 PM ET (trig_01Xi1nstSmCgjfDkGopCko9S).
- The page reads visual/live.json live through the artifact's `files` capability (project chan_01HhfC9zNRLWFbc8n2qKrTus); no publish
  needed. Daily publishes must OMIT `capabilities` so the stored files grant is kept.

## Private website (Cloudflare Workers, free plan) — added 2026-12-04
- Code: /mnt/project-files/site (worker.js = password login + serves page; picks.json/live.json come from Workers KV).
- Needs env var CLOUDFLARE_API_TOKEN (james's free Cloudflare account; "Edit Cloudflare Workers" token). Without it every site step is a silent no-op.
- After rebuilding picks.json OR publishing a design change: `bash /mnt/project-files/site/sync.sh` (redeploys the page if index.html changed, else just pushes picks; free). live_loop.sh already pushes live.json each refresh.
- After changing index.html (design changes): `bash /mnt/project-files/site/deploy.sh` (redeploys page; never prints/changes the password after first run).
- Free limits: KV 1000 writes/day (live loop uses at most ~210), Workers 100k requests/day.
