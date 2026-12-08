# Data sources and licences

## Tennis: Jeff Sackmann / Tennis Abstract
https://github.com/JeffSackmann/tennis_atp and https://github.com/JeffSackmann/tennis_wta
Licence: Creative Commons Attribution-NonCommercial-ShareAlike 4.0 (CC BY-NC-SA 4.0).
- Non-commercial use only. Do not use this data (or models/outputs that embed it) in a paid product.
- Attribution required: "Tennis data by Jeff Sackmann / Tennis Abstract" with a link to the repository.
- Share-alike: if you distribute a database or dataset derived from it, do so under the same licence.
  The generated `engine.db` and `data_cache/` contain this data: do not publish them under another licence.
- `ingest_cli.py tennis` refuses to run unless you pass `--noncommercial` to confirm your use qualifies.
- Always check the repository for the current licence text before relying on this summary.

## NFL: nflverse
https://github.com/nflverse/nfldata (games.csv)
Licence: NOT verified in the build environment (no network). Check the repository before redistributing
any derived data. The batch record stores this caveat in `import_batches.license`.

## Closing-market probabilities
nflverse game rows may include closing moneylines. They are stored as `mkt_home_p` and used ONLY as an
evaluation baseline (evaluation.py). The Elo model never reads them (a test enforces this).

## Injury, depth-chart and snap-count data (added 2026-11-25)
- nflverse `nflverse-data` releases: `injuries_YYYY.csv`, `depth_charts_YYYY.csv`, `snap_counts_YYYY.csv`
  (https://github.com/nflverse/nflverse-data). Licence: not verified here; nflverse states its data is
  for research use and some underlying sources (e.g. Pro Football Reference snap counts) carry their own
  terms. Check before redistributing derived data. Historical injury timestamps are INFERRED (see RESULTS.md).
- ESPN injuries JSON (site.api.espn.com, unofficial, undocumented). Collected for personal research on your
  own PC only; ESPN's terms of use apply; do not redistribute the raw snapshots. Its format can change
  without notice; the parser records unparsed pages instead of guessing.
- sportsdataverse `hoopR` / ESPN NBA player box scores (`player_box_YYYY.csv`). Licence: not verified here;
  the box scores originate from ESPN. Research use only.
