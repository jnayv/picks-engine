"""Opt-in injury candidate beside the unchanged control picks (stage 11). Paper research only.

Used only through `--with-injury-candidate` on `picks.py make` (NFL) and `nba.py picks` (NBA). The
control pick, its probability and everything the default commands print or log are untouched: this
module recomputes the same control probability with the same unchanged functions, adds the frozen
injury adjustment, logs it under the candidate's OWN model id (never in the picks table), and prints
every team whose injury report is missing or stale at the prediction time T. A missing report means
"injuries unknown, no adjustment", never "no injuries".
"""
import json
import os
from datetime import datetime, timedelta, timezone

import injury_candidates as C
import injury_features as F
import player_value as V
from db import add_prediction, register_model, utc

HERE = os.path.dirname(os.path.abspath(__file__))


def ensure_model(conn, model_id, sport, params, reason):
    if not conn.execute("SELECT 1 FROM models WHERE model_id=?", (model_id,)).fetchone():
        register_model(conn, model_id, sport, "c1", params, "experimental", reason)


def side_notes(feats, home, away):
    """Plain-language data-quality notes for one game; empty when both reports are fresh."""
    notes = []
    for side, team in (("home", home), ("away", away)):
        f = feats[side]
        if f.get("missing_info"):
            notes.append(f"{team}: no injury report visible at T (injuries unknown; no adjustment)")
        elif f.get("stale"):
            notes.append(f"{team}: latest injury list is stale ({f.get('report_age_h')} h old at T)")
        if f.get("unknown_status"):
            notes.append(f"{team}: {f['unknown_status']} listed player(s) with unreadable status (nothing subtracted)")
        if f.get("unmatched"):
            notes.append(f"{team}: {f['unmatched']} listed player(s) not matched to a valuation (nothing subtracted)")
    return notes


def log_and_print(conn, model_id, items, now, dry_run):
    """items: [dict(id, label, home, away, p_control, p_candidate, feats)]."""
    data_asof = utc(now)                       # created_utc comes from the clock at insert (db.add_prediction)
    print(f"\nInjury candidate {model_id} (experimental, paper only; the control pick above is unchanged)")
    print(f"{'game':<24}{'p_home control':>16}{'p_home candidate':>18}  data quality")
    new = 0
    for it in items:
        notes = side_notes(it["feats"], it["home"], it["away"])
        print(f"{it['label']:<24}{it['p_control']:>16.3f}{it['p_candidate']:>18.3f}  {'; '.join(notes) or 'reports fresh'}")
        if not dry_run:
            ev = dict(p_control=it["p_control"], T=it["feats"]["T"], diff=it["feats"]["diff"],
                      missing=[t for s, t in (("home", it["home"]), ("away", it["away"])) if it["feats"][s]["missing_info"]],
                      stale=[t for s, t in (("home", it["home"]), ("away", it["away"])) if it["feats"][s]["stale"]])
            new += add_prediction(conn, it["id"], model_id, min(max(it["p_candidate"], 0.001), 0.999), data_asof=data_asof,
                                  evidence=json.dumps(ev))
    missing = sorted({t for it in items for s, t in (("home", it["home"]), ("away", it["away"])) if it["feats"][s]["missing_info"]})
    print("Teams with NO injury report at T:", ", ".join(missing) if missing else "none")
    print(f"{new} candidate prediction(s) logged under {model_id}" + (" (dry run: none logged)" if dry_run else ""))
    return items


# ------------------------------------------------------------------ NFL
def nfl(conn, a, now=None):
    import picks as PK
    now = now or datetime.now(timezone.utc)
    w = V.load_params(os.path.join(HERE, "params", "nfl_injury_candidate.json"), V.NFL_TEST_FROM)
    q = V.load_params(os.path.join(HERE, "params", "nfl_player_value.json"), V.NFL_TEST_FROM)["params"]
    up = PK.upcoming_from_csv(PK.games_text(a, False), conn, now, a.days)
    if not up:
        print("\nInjury candidate: no upcoming NFL games.")
        return []
    import nfl_model as M
    wc, _, feats_c, _ = PK.fit_state(conn, a.stats_dir, up, PK.load_params())
    seasons = sorted({int(u["id"].split(":", 1)[1].split("_")[0]) for u in up})
    inj_dir = getattr(a, "inj_dir", None) or os.path.join(a.cache_dir, "nfl_inj")
    stats = V.load_nfl_stats(a.stats_dir, range(seasons[0] - 2, seasons[-1] + 1))
    depth = V.load_depth_charts(inj_dir, range(seasons[0] - 1, seasons[-1] + 1))
    pp = {k: v["p"] for k, v in q["p_plays_given_status"].items()}
    feats = F.nfl_features(conn, [dict(id=u["id"], date=u["date"], home=u["home"], away=u["away"], season=u["season"])
                                  for u in up], V.NFLValuer(q, stats, depth), pp, mode="strict")
    ensure_model(conn, C.NFL_MODEL_ID, "nfl", w["params"],
                 "NFL v2 + frozen injury adjustment (dev 2009-2013, inferred timestamps); opt-in, experimental")
    items = []
    for u in up:
        pc = M.predict_with(wc, feats_c[u["id"]][0])
        fx = feats[u["id"]]
        items.append(dict(id=u["id"], label=u["source_game_id"], home=u["home"], away=u["away"], p_control=pc,
                          p_candidate=C.predict(w["params"]["w"], pc, C.nfl_x(fx["diff"])), feats=fx))
    return log_and_print(conn, C.NFL_MODEL_ID, items, now, a.dry_run)


# ------------------------------------------------------------------ NBA
def nba(conn, days=1, now=None, dry_run=False, box_dir="data_cache/nfl_stats/nba"):
    import nba as N
    import nfl_model as M
    now = now or datetime.now(timezone.utc)
    end = utc(now + timedelta(days=days))
    games = N.load_nba(conn, include_upcoming_after=utc(now))
    games = [g for g in games if g["home_won"] is not None or g["date"] <= end]
    rows = N.build_features([dict(g) for g in games])
    wc = M.fit_current(rows, train_from=2004, features=N.FEATURES)          # same call as nba.make_picks
    up = [(g, f) for g, f, n in rows if g["home_won"] is None and g["date"] > utc(now)]
    if not up:
        print("\nInjury candidate: no upcoming NBA games.")
        return []
    with open(os.path.join(HERE, "nba_injury_priors.json")) as fh:
        priors = json.load(fh)
    q = V.load_params(os.path.join(HERE, "params", "nba_player_value.json"), V.NBA_TEST_FROM)["params"]
    y = int(now.year) + (1 if now.month >= 8 else 0)
    paths = [os.path.join(box_dir, f"player_box_{s}.csv") for s in range(y - 2, y + 1)
             if os.path.exists(os.path.join(box_dir, f"player_box_{s}.csv"))]
    valuer = V.NBAValuer(q, V.load_nba_boxes(paths))
    feats = F.nba_features(conn, [g for g, _ in up], valuer, priors["p_plays_given_status"])
    wv = C.nba_prior_weights(priors)
    ensure_model(conn, C.NBA_PRIOR_ID, "nba", dict(features=list(C.NBA_X), w=wv),
                 "NBA v1 + injury adjustment from priors written before any data; opt-in, experimental")
    items = []
    for g, f in up:
        pc = M.predict_with(wc, f, N.FEATURES)
        fx = feats[g["id"]]
        items.append(dict(id=g["id"], label=g["id"].split(":", 1)[1], home=g["home_abbr"], away=g["away_abbr"],
                          p_control=pc, p_candidate=C.predict(wv, pc, C.nba_x(fx["diff"])), feats=fx))
    print("\n(The data-fitted NBA candidate is not used yet: it needs 300 graded prospective games first.)")
    return log_and_print(conn, C.NBA_PRIOR_ID, items, now, dry_run)
