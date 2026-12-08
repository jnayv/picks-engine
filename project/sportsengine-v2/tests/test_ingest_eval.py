"""Tests for ingestion, data integrity, leakage controls and historical evaluation.
All data here is SYNTHETIC or hand-written fixtures. Passing proves the code behaves as specified;
it says nothing about real predictive skill."""
import csv, io, json, os, random, subprocess, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import db, ingest, integrity, metrics
from evaluation import coverage, evaluate
from models import EloModel, walk_forward

NFL_H = "game_id,season,game_type,week,gameday,gametime,away_team,away_score,home_team,home_score,location,home_moneyline,away_moneyline\n"
NFL_ROWS = (
    "2015_01_SD_OAK,2015,REG,1,2015-09-13,16:25,SD,20,OAK,17,Home,-150,130\n"
    "2015_02_XXX_KC,2015,REG,2,2015-09-20,13:00,XXX,10,KC,20,Home,,\n"
    "2015_03_KC_DEN,2015,REG,3,2015-09-27,13:00,KC,1,DEN,2,Home,,\n"
    "2015_03_KC_DEN,2015,REG,3,2015-09-27,13:00,KC,1,DEN,2,Home,,\n"
    "2015_04_NE_BUF,2015,REG,4,2015-10-04,,NE,10,BUF,10,Home,,\n"
    "2015_05_GB_DET,2015,REG,5,2015-10-11,13:00,GB,NA,DET,NA,Home,,\n"
    "2015_06_MIA_NYJ,2015,REG,6,2015-10-18,13:00,MIA,7,NYJ,NA,Home,,\n"
    "2015_07_CHI_MIN,2015,REG,7,2017-10-25,13:00,CHI,7,MIN,9,Home,,\n"
    "2015_08_PHI_DAL,2015,REG,8,2015-11-01,13:00,PHI,21,DAL,24,Neutral,,\n")
TEN_H = "tourney_id,tourney_name,surface,tourney_date,match_num,winner_id,winner_name,loser_id,loser_name,round,score,winner_rank,loser_rank\n"
TEN_ROWS = (
    "2019-001,A,Hard,20190101,1,100,P100,200,P200,R32,6-4 6-4,5,50\n"
    "2019-001,A,Hard,20190101,2,101,P101,201,P201,R32,6-4 RET,NA,60\n"
    "2019-001,A,Hard,20190101,3,102,P102,202,P202,R32,W/O,10,20\n"
    "2019-001,A,Hard,20190101,4,103,P103,203,P203,R99,6-4 6-4,10,20\n"
    "2019-001,A,Hard,20190101,5,104,P104,104,P104,R32,6-4 6-4,1,1\n"
    "2019-001,A,Hard,20190101,6,105,P105,205,P205,R32,,1,2\n"
    "2019-001,A,Hard,20190101,7,106,P106,206,P206,R16,6-4 6-4,3,4\n"
    "2019-001,A,,20190101,8,107,P107,207,P207,R32,6-0 6-0,NA,NA\n")


def american(p):
    return int(round(-100 * p / (1 - p))) if p >= .5 else int(round(100 * (1 - p) / p))


def nfl_csv(first=2010, last=2021, seed=5):
    rng, teams = random.Random(seed), sorted(ingest.NFL_TEAMS)
    st = {t: rng.gauss(0, 110) for t in teams}
    rows = [NFL_H.strip().split(",")]
    for season in range(first, last + 1):
        for wk in range(1, 17):
            order = teams[:]
            rng.shuffle(order)
            day = datetime(season, 9, 8) + timedelta(days=7 * (wk - 1))
            for i in range(0, 32, 2):
                h, a = order[i], order[i + 1]
                p = 1 / (1 + 10 ** (-(st[h] - st[a] + 48) / 400))
                hs, as_ = (24, 17) if rng.random() < p else (14, 21)
                rows.append([f"{season}_{wk:02d}_{a}_{h}", season, "REG", wk, day.strftime("%Y-%m-%d"), "13:00", a, as_,
                             h, hs, "Home", american(min(p * 1.045, .98)), american(min((1 - p) * 1.045, .98))])
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\n").writerows(rows)
    return buf.getvalue()


def tennis_csv(first=2019, last=2021, seed=4):
    rng, n = random.Random(seed), 150
    st = {i: rng.gauss(0, 150) for i in range(1, n + 1)}
    rank = {pid: r for r, pid in enumerate(sorted(st, key=lambda k: -st[k]), 1)}
    rows = [TEN_H.strip().split(",")]
    for yr in range(first, last + 1):
        for t in range(25):
            date, draw, mn = datetime(yr, 1, 1) + timedelta(weeks=t), rng.sample(list(st), 32), 0
            for rnd in ["R32", "R16", "QF", "SF", "F"]:
                nxt = []
                for i in range(0, len(draw), 2):
                    a, b = draw[i], draw[i + 1]
                    w, l = (a, b) if rng.random() < 1 / (1 + 10 ** (-(st[a] - st[b]) / 400)) else (b, a)
                    mn += 1
                    rows.append([f"{yr}-{t:03d}", "T", ["Hard", "Clay", "Grass"][t % 3], date.strftime("%Y%m%d"), mn,
                                 w, f"P{w}", l, f"P{l}", rnd, "6-4 6-4", rank[w], rank[l]])
                    nxt.append(w)
                draw = nxt
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\n").writerows(rows)
    return buf.getvalue()


def league(n=600, teams=12, seed=2):
    rng = random.Random(seed)
    st = {f"T{i}": rng.gauss(0, 120) for i in range(teams)}
    t0, out = datetime(2026, 1, 1, tzinfo=timezone.utc), []
    for i in range(n):
        h, a = rng.sample(list(st), 2)
        p = 1 / (1 + 10 ** (-(st[h] - st[a] + 100) / 400))
        d = t0 + timedelta(hours=6 * i)
        out.append(dict(id=f"g{i}", date=d, avail=d + timedelta(hours=3), home=h, away=a,
                        home_won=int(rng.random() < p), season=1))
    return out


class NFLIngest(unittest.TestCase):
    def setUp(self):
        self.c = db.connect(":memory:")
        self.addCleanup(self.c.close)

    def test_validation_canonical_ids_and_flags(self):
        s = ingest.import_nfl(self.c, NFL_H + NFL_ROWS)
        self.assertEqual((s["rows_read"], s["added"], s["rejected"]), (9, 5, 4))
        self.assertEqual((s["skipped_ties"], s["skipped_unplayed"], s["results_added"]), (1, 1, 3))
        self.assertEqual(s["reject_reasons"], {"unknown_team": 1, "duplicate_in_file": 1, "partial_score": 1,
                                               "gameday_season_mismatch": 1})
        e = self.c.execute("SELECT * FROM events WHERE event_id='nfl:2015_01_SD_OAK'").fetchone()
        self.assertEqual((e["home"], e["away"]), ("LV", "LAC"))                # franchise continuity
        self.assertEqual(self.c.execute("SELECT home_won FROM results WHERE event_id='nfl:2015_01_SD_OAK'").fetchone()[0], 0)
        ctx = json.loads(self.c.execute("SELECT context FROM events WHERE event_id='nfl:2015_04_NE_BUF'").fetchone()[0])
        self.assertTrue(ctx["time_assumed"])
        self.assertIsNone(self.c.execute("SELECT 1 FROM results WHERE event_id='nfl:2015_04_NE_BUF'").fetchone())  # tie
        ctx = json.loads(self.c.execute("SELECT context FROM events WHERE event_id='nfl:2015_01_SD_OAK'").fetchone()[0])
        self.assertAlmostEqual(ctx["mkt_home_p"], 0.6 / (0.6 + 100 / 230), places=4)
        self.assertEqual(integrity.check(self.c), [])

    def test_missing_columns_fail_loudly_and_leave_nothing(self):
        bad = "game_id,home_team\nx,KC\n"
        with self.assertRaises(ingest.SchemaError):
            ingest.import_nfl(self.c, bad)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM import_batches").fetchone()[0], 0)

    def test_idempotent_and_overlap(self):
        text = NFL_H + NFL_ROWS
        ingest.import_nfl(self.c, text)
        n_ev = self.c.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        n_res = self.c.execute("SELECT COUNT(*) FROM results").fetchone()[0]
        self.assertEqual(ingest.import_nfl(self.c, text)["status"], "already_imported")
        newer = text + "2015_09_ARI_SEA,2015,REG,9,2015-11-08,13:00,ARI,3,SEA,6,Home,,\n"   # different file, overlapping rows
        s = ingest.import_nfl(self.c, newer)
        self.assertEqual((s["added"], s["duplicate"]), (1, 5))
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM events").fetchone()[0], n_ev + 1)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM results").fetchone()[0], n_res + 1)

    def test_conflicts_are_logged_not_applied(self):
        ingest.import_nfl(self.c, NFL_H + NFL_ROWS)
        changed = (NFL_H + NFL_ROWS).replace("PHI,21,DAL,24", "PHI,24,DAL,21") \
                                    .replace("2015_03_KC_DEN,2015,REG,3,2015-09-27,13:00", "2015_03_KC_DEN,2015,REG,3,2015-09-27,16:25", 1)
        s = ingest.import_nfl(self.c, changed)
        self.assertEqual(s["conflicts"], 2)
        self.assertEqual(self.c.execute("SELECT home_won FROM results WHERE event_id='nfl:2015_08_PHI_DAL'").fetchone()[0], 1)
        reasons = {r[0] for r in self.c.execute("SELECT reason FROM rejected_rows")}
        self.assertTrue({"result_conflict", "event_changed"} <= reasons)

    def test_evaluation_uses_closing_odds_not_early_odds(self):
        from evaluation import load_games
        early = NFL_H + "2015_10_DAL_TB,2015,REG,10,2015-11-15,13:00,DAL,NA,TB,NA,Home,-120,100\n"
        final = NFL_H + "2015_10_DAL_TB,2015,REG,10,2015-11-15,13:00,DAL,6,TB,10,Home,-200,170\n"
        ingest.import_nfl(self.c, early, observed="2015-11-10T12:00:00+00:00")   # a week before kickoff
        g = [x for x in load_games(self.c, "nfl")]
        self.assertEqual(g, [])                                                   # no result yet
        s = ingest.import_nfl(self.c, final, observed="2015-11-20T12:00:00+00:00")  # after the game
        self.assertEqual(s["odds_snapshots"], 1)
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM market_odds").fetchone()[0], 2)  # both kept
        g = load_games(self.c, "nfl")[0]
        self.assertAlmostEqual(g["mkt"], ingest.devig_ml(-200, 170), places=5)    # closing, not -120/100
        self.assertEqual((g["home_score"], g["away_score"]), (10, 6))

    def test_pre_kickoff_snapshot_is_never_called_closing(self):
        from evaluation import load_games
        played = NFL_H + "2015_10_DAL_TB,2015,REG,10,2015-11-15,13:00,DAL,6,TB,10,Home,-120,100\n"
        ingest.import_nfl(self.c, played, observed="2015-11-15T10:00:00+00:00")  # odd: observed pre-kickoff
        self.assertIsNone(load_games(self.c, "nfl")[0]["mkt"])
        self.assertIsNone(db.closing_odds(self.c, "nfl:2015_10_DAL_TB"))

    def test_flexed_unplayed_game_keeps_its_result(self):
        # Week 10 is imported while unplayed, then flexed from Sunday 13:00 to Sunday Night 20:20.
        sched = NFL_H + "2015_10_DAL_TB,2015,REG,10,2015-11-15,13:00,DAL,NA,TB,NA,Home,-120,100\n"
        played = NFL_H + "2015_10_DAL_TB,2015,REG,10,2015-11-15,20:20,DAL,6,TB,10,Home,-150,130\n"
        ingest.import_nfl(self.c, sched)
        s = ingest.import_nfl(self.c, played)
        self.assertEqual((s["rescheduled"], s["conflicts"], s["results_added"]), (1, 0, 1))
        e = self.c.execute("SELECT * FROM events WHERE event_id='nfl:2015_10_DAL_TB'").fetchone()
        self.assertEqual(e["commence_utc"], "2015-11-16T01:20:00+00:00")         # 20:20 ET
        self.assertAlmostEqual(json.loads(e["context"])["mkt_home_p"], 0.6 / (0.6 + 100 / 230), places=4)
        r = self.c.execute("SELECT home_won, recorded_utc FROM results WHERE event_id='nfl:2015_10_DAL_TB'").fetchone()
        self.assertEqual((r["home_won"], r["recorded_utc"]), (1, "2015-11-16T05:20:00+00:00"))  # new kickoff + 4h
        self.assertIn("event_rescheduled", {x[0] for x in self.c.execute("SELECT reason FROM rejected_rows")})
        self.assertEqual(integrity.check(self.c), [])

    def test_reschedule_never_changes_matchup_or_existing_prediction(self):
        sched = NFL_H + "2015_10_DAL_TB,2015,REG,10,2015-11-15,20:20,DAL,NA,TB,NA,Home,,\n"
        ingest.import_nfl(self.c, sched)
        db.register_model(self.c, "m", "nfl", "1", {}, "production", "t")
        # a historical prediction (C1: add_prediction always uses the real clock, so it is written directly,
        # as rows logged before C1 were; this database has no C1 triggers)
        self.c.execute("INSERT INTO predictions(event_id,model_id,created_utc,data_asof_utc,p_home) VALUES (?,?,?,?,?)",
                       ("nfl:2015_10_DAL_TB", "m", "2015-11-15T19:00:00+00:00", "2015-11-15T19:00:00+00:00", 0.6))
        swapped = NFL_H + "2015_10_DAL_TB,2015,REG,10,2015-11-15,13:00,TB,10,DAL,6,Home,,\n"
        s = ingest.import_nfl(self.c, swapped)                                    # home/away changed: refused
        self.assertEqual((s["conflicts"], s["rescheduled"], s["results_added"]), (1, 0, 0))
        moved = NFL_H + "2015_10_DAL_TB,2015,REG,10,2015-11-15,13:00,DAL,6,TB,10,Home,,\n"
        s = ingest.import_nfl(self.c, moved)                                      # moved EARLIER than the prediction
        self.assertEqual((s["rescheduled"], s["results_added"]), (1, 1))
        p = self.c.execute("SELECT p_home, created_utc FROM predictions").fetchone()
        self.assertEqual((p["p_home"], p["created_utc"]), (0.6, "2015-11-15T19:00:00+00:00"))  # untouched
        self.assertIn("prediction_after_start", {code for _, code, _ in integrity.check(self.c)})

    def test_audit_rows_immutable(self):
        ingest.import_nfl(self.c, NFL_H + NFL_ROWS)
        for sql in ("DELETE FROM rejected_rows", "UPDATE rejected_rows SET reason='x'", "DELETE FROM import_batches"):
            with self.assertRaises(Exception):
                self.c.execute(sql)

    def test_canon_team_and_devig(self):
        self.assertEqual([ingest.canon_team(x) for x in ("OAK", "sd", "STL", "LAR", "WSH", "ZZZ")],
                         ["LV", "LAC", "LA", "LA", "WAS", None])
        self.assertAlmostEqual(ingest.devig_ml(-110, -110), 0.5)


class TennisIngest(unittest.TestCase):
    def setUp(self):
        self.c = db.connect(":memory:")
        self.addCleanup(self.c.close)

    def test_validation_ids_orientation_and_timing(self):
        s = ingest.import_tennis(self.c, TEN_H + TEN_ROWS)
        self.assertEqual((s["added"], s["skipped_walkover"], s["rejected"]), (4, 1, 3))
        self.assertEqual(s["reject_reasons"], {"unknown_round": 1, "same_player": 1, "missing_score": 1})
        e = {r["event_id"]: r for r in self.c.execute("SELECT * FROM events")}
        m1 = e["atp:2019-001:1"]
        self.assertEqual({m1["home"], m1["away"]}, {"atp:100", "atp:200"})
        ctx = json.loads(m1["context"])
        self.assertEqual(ctx["rank_home"], 5.0 if m1["home"] == "atp:100" else 50.0)   # ranks follow orientation
        self.assertEqual(self.c.execute("SELECT home_won FROM results WHERE event_id='atp:2019-001:1'").fetchone()[0],
                         int(m1["home"] == "atp:100"))
        self.assertTrue(json.loads(e["atp:2019-001:2"]["context"])["retired"])
        self.assertIsNone(json.loads(e["atp:2019-001:8"]["context"])["surface"])
        self.assertEqual(e["atp:2019-001:1"]["commence_utc"], e["atp:2019-001:8"]["commence_utc"])  # same round = simultaneous
        d = datetime.fromisoformat(e["atp:2019-001:7"]["commence_utc"]) - datetime.fromisoformat(e["atp:2019-001:1"]["commence_utc"])
        self.assertEqual(d, timedelta(days=1))                                                      # R16 after R32
        self.assertEqual(integrity.check(self.c), [])

    def test_orientation_independent_of_outcome_and_deterministic(self):
        self.assertEqual(ingest.orient_home("x", 1), ingest.orient_home("x", 1))
        rows = [TEN_H.strip()] + [f"2019-{i // 50:03d},A,Hard,20190101,{i},{1000 + i},P,{3000 + i},Q,R32,6-4 6-4,1,2" for i in range(600)]
        ingest.import_tennis(self.c, "\n".join(rows))
        share = self.c.execute("SELECT AVG(home_won) FROM results").fetchone()[0]
        self.assertTrue(0.43 < share < 0.57, share)

    def test_schema_error(self):
        with self.assertRaises(ingest.SchemaError):
            ingest.import_tennis(self.c, "tourney_id,match_num\n1,1\n")

    def test_idempotent(self):
        ingest.import_tennis(self.c, TEN_H + TEN_ROWS)
        self.assertEqual(ingest.import_tennis(self.c, TEN_H + TEN_ROWS)["status"], "already_imported")
        s = ingest.import_tennis(self.c, TEN_H + TEN_ROWS + "2019-001,A,Hard,20190101,9,108,P108,208,P208,R32,6-4 6-4,9,9\n")
        self.assertEqual((s["added"], s["duplicate"]), (1, 4))


class Integrity(unittest.TestCase):
    def test_detects_injected_problems(self):
        c = db.connect(":memory:")
        self.addCleanup(c.close)
        ingest.import_nfl(c, NFL_H + NFL_ROWS)
        e = c.execute("SELECT * FROM events WHERE event_id='nfl:2015_01_SD_OAK'").fetchone()
        c.execute("INSERT INTO events VALUES ('dup','nfl',?,?,?,?)", (e["home"], e["away"], e["commence_utc"], e["context"]))
        c.execute("INSERT INTO events VALUES ('bad','nfl','KC','KC','2015-09-13T20:00:00+00:00','{\"season\":2015}')")
        c.execute("INSERT INTO events VALUES ('old','nfl','KC','DEN','1980-01-01T00:00:00+00:00','{\"season\":1980}')")
        c.execute("INSERT INTO events VALUES ('tz','nfl','KC','DEN','2016-01-01T20:00:00+00:00','{\"season\":2015}')")
        c.execute("INSERT INTO results VALUES ('tz',1,'2016-01-01T19:00:00+00:00')")          # recorded before start
        codes = {i[1] for i in integrity.check(c)}
        self.assertTrue({"duplicate_matchup", "same_participant", "commence_out_of_range", "result_not_after_start"} <= codes, codes)


class Leakage(unittest.TestCase):
    def test_future_result_cannot_change_earlier_predictions(self):
        g = league()
        base = {o[4]: o[1] for o in walk_forward(g, EloModel("nba"))}
        k = 300
        flipped = [dict(x, home_won=1 - x["home_won"]) if x["id"] == f"g{k}" else x for x in g]
        alt = {o[4]: o[1] for o in walk_forward(flipped, EloModel("nba"))}
        for x in g:
            if x["date"] <= g[k]["avail"]:
                self.assertEqual(base[x["id"]], alt[x["id"]], x["id"])
        self.assertTrue(any(base[x["id"]] != alt[x["id"]] for x in g if x["date"] > g[k]["avail"]))  # flip does matter later

    def test_simultaneous_games_do_not_see_each_other(self):
        t = datetime(2026, 1, 1, tzinfo=timezone.utc)
        mk = lambda i, h, a, avail: dict(id=f"g{i}", date=t, avail=avail, home=h, away=a, home_won=1, season=1)
        iso = walk_forward([mk(0, "A", "B", t + timedelta(hours=3)), mk(1, "A", "C", t + timedelta(hours=3))], EloModel("nba"))
        self.assertAlmostEqual(iso[1][1], EloModel("nba").predict("A", "C"))
        naive = walk_forward([mk(0, "A", "B", None), mk(1, "A", "C", None)], EloModel("nba"))
        self.assertNotAlmostEqual(naive[1][1], EloModel("nba").predict("A", "C"))   # without avail the leak would exist

    def test_result_unavailable_until_it_is_available(self):
        t = datetime(2026, 1, 1, tzinfo=timezone.utc)
        g = [dict(id="g0", date=t, avail=t + timedelta(hours=3), home="A", away="B", home_won=1, season=1),
             dict(id="g1", date=t + timedelta(hours=1), avail=t + timedelta(hours=4), home="A", away="B", home_won=1, season=1),
             dict(id="g2", date=t + timedelta(hours=5), avail=t + timedelta(hours=8), home="A", away="B", home_won=1, season=1)]
        o = walk_forward(g, EloModel("nba"))
        fresh = EloModel("nba").predict("A", "B")
        self.assertAlmostEqual(o[1][1], fresh)       # g0 not finished yet
        self.assertGreater(o[2][1], fresh)           # g0 and g1 finished by now

    def test_market_and_rank_fields_never_reach_the_model(self):
        g = league(300)
        for i, x in enumerate(g):
            x.update(mkt=0.5, rank_home=10, rank_away=20)
        a = [o[1] for o in walk_forward(g, EloModel("nba"))]
        for x in g:
            x.update(mkt=0.99, rank_home=1, rank_away=300)
        self.assertEqual(a, [o[1] for o in walk_forward(g, EloModel("nba"))])


class Evaluation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.n = db.connect(":memory:")
        ingest.import_nfl(cls.n, nfl_csv())
        cls.t = db.connect(":memory:")
        ingest.import_tennis(cls.t, tennis_csv(), "atp")

    @classmethod
    def tearDownClass(cls):
        cls.n.close()
        cls.t.close()

    def test_nfl_walk_forward_and_baselines(self):
        r = evaluate(self.n, "nfl", 2016)
        self.assertGreater(r["n_test"], 1200)
        self.assertLess(r["model"]["brier"], r["baseline_50_50"]["brier"])
        self.assertLess(r["model"]["brier"], r["baseline_train_home_rate"]["brier"])
        v = r["vs_closing_market"]
        self.assertLess(v["market"]["brier"], v["model"]["brier"])      # market embeds the true p: harness must show it winning
        self.assertFalse(v["gate"]["passed"])
        self.assertEqual(len(r["per_season"]), 6)
        self.assertTrue(all("reliable" in c for c in r["calibration"]))
        json.dumps(r, default=str)

    def test_single_season_can_never_pass_the_gate(self):
        r = evaluate(self.n, "nfl", 2021)
        self.assertFalse(r["gate_vs_home_rate"]["passed"])
        self.assertIn("season", r["gate_vs_home_rate"]["reason"])

    def test_tennis_walk_forward_and_ranking_baseline(self):
        r = evaluate(self.t, "tennis", 2021)
        self.assertGreater(r["n_test"], 300)
        self.assertLess(r["model"]["brier"], r["baseline_50_50"]["brier"])
        self.assertGreater(r["vs_ranking_baseline"]["fitted_b"], 0)
        json.dumps(r, default=str)

    def test_evaluation_is_read_only_and_never_promotes(self):
        c = db.connect(":memory:")
        self.addCleanup(c.close)
        ingest.import_nfl(c, nfl_csv(2010, 2014))
        db.register_model(c, "prod", "nfl", "1", {}, "production", "x")
        db.register_model(c, "exp", "nfl", "2", {"k": 30}, "experimental", "x")
        before = (c.total_changes, [tuple(r) for r in c.execute("SELECT model_id,status FROM models ORDER BY 1")],
                  c.execute("SELECT COUNT(*) FROM model_history").fetchone()[0])
        evaluate(c, "nfl", 2012)
        after = (c.total_changes, [tuple(r) for r in c.execute("SELECT model_id,status FROM models ORDER BY 1")],
                 c.execute("SELECT COUNT(*) FROM model_history").fetchone()[0])
        self.assertEqual(before, after)

    def test_burn_in_is_not_scored_and_params_untuned(self):
        r = evaluate(self.n, "nfl", 2016)
        self.assertEqual(r["test_seasons"][0], 2016)
        self.assertFalse(r["params_tuned_on_test_data"])
        self.assertGreater(r["n_train_games"], 1500)

    def test_coverage_report(self):
        cov = coverage(self.n)
        self.assertEqual(cov["nfl"]["events"], 12 * 16 * 16)
        self.assertEqual(len(cov["nfl"]["seasons"]), 12)
        self.assertEqual(cov["import_batches"][0]["kind"], "nfl")


class SeasonGate(unittest.TestCase):
    def data(self, seasons=4, n=200, seed=1):
        rng = random.Random(seed)
        P, B, Y, S = [], [], [], []
        for s in range(seasons):
            for _ in range(n):
                p = rng.uniform(0.3, 0.7)
                y = int(rng.random() < p)
                P.append(p); B.append(0.5); Y.append(y); S.append(2020 + s)
        return P, B, Y, S

    def test_real_improvement_passes_and_noise_fails(self):
        P, B, Y, S = self.data()
        self.assertTrue(metrics.season_gate(P, B, Y, S)["passed"])          # P is the true p, B is flat
        P2 = [0.5 + random.Random(i).uniform(-.2, .2) for i in range(len(P))]   # pure noise vs flat 0.5
        self.assertFalse(metrics.season_gate(P2, B, Y, S)["passed"])

    def test_too_few_seasons(self):
        P, B, Y, S = self.data(seasons=2)
        self.assertFalse(metrics.season_gate(P, B, Y, S)["passed"])


class CLI(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable] + list(args), cwd=ROOT, capture_output=True, text=True, timeout=300)

    def test_end_to_end_cli(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        d = td.name
        dbp, nfl, tdir = os.path.join(d, "e.db"), os.path.join(d, "games.csv"), os.path.join(d, "t")
        os.makedirs(tdir)
        with open(nfl, "w") as f:
            f.write(nfl_csv(2012, 2021))
        text = tennis_csv()
        for y in (2019, 2020, 2021):
            lines = text.splitlines()
            with open(os.path.join(tdir, f"atp_matches_{y}.csv"), "w") as f:
                f.write("\n".join([lines[0]] + [l for l in lines[1:] if l.startswith(f"{y}-")]) + "\n")
        self.assertEqual(self.run_cli("ingest_cli.py", "tennis", "--db", dbp, "--from-dir", tdir, "--years", "2019-2021").returncode, 1)  # licence gate
        r = self.run_cli("ingest_cli.py", "nfl", "--db", dbp, "--from-file", nfl)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = self.run_cli("ingest_cli.py", "tennis", "--db", dbp, "--from-dir", tdir, "--years", "2019-2021", "--noncommercial")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("already_imported", self.run_cli("ingest_cli.py", "nfl", "--db", dbp, "--from-file", nfl).stdout)
        self.assertEqual(self.run_cli("ingest_cli.py", "check", "--db", dbp).returncode, 0)
        self.assertIn("nfl", json.loads(self.run_cli("ingest_cli.py", "coverage", "--db", dbp).stdout))
        out = os.path.join(d, "r.json")
        r = self.run_cli("backtest.py", dbp, "nfl", "2016", "--out", out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(out) as f:
            rep = json.load(f)
        self.assertIn("data_coverage", rep)
        self.assertIn("No model was promoted", rep["result"]["status"])
        self.assertEqual(self.run_cli("backtest.py", dbp, "tennis", "2021").returncode, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
