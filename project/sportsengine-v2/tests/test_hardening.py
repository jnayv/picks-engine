"""Decision gate, damped backup credit, calibrated ranges and structured grading (new code paths only)."""
import json
import os
import sqlite3
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import calibration_log as CL  # noqa: E402
import db  # noqa: E402
import decision_gate as G  # noqa: E402
import picks  # noqa: E402
import projection_ranges as R  # noqa: E402


def game_sig(**kw):
    s = dict(sport="nfl", market="winner", p_lean=0.70, p_market_lean=0.60, qb_known={"KC": True, "BUF": True},
             unsettled={"KC": 0, "BUF": 0})
    s.update(kw)
    return s


class Gate(unittest.TestCase):
    def test_touchdown_and_other_unmodelled_markets_refused_without_a_number(self):
        for stat in ("anytime_td", "rushing_tds", "first_td_scorer", "longest_reception", "pass+rush yds", "fantasy_points"):
            g = G.gate_prop(dict(sport="nfl", stat=stat, proj=0.4, games=10))
            self.assertEqual(g["tier"], G.NO_BET, stat)
            self.assertIsNone(g["proj"])
            self.assertIn("unmodelled_market", g["flags"])
        self.assertEqual(G.gate_game(game_sig(market="spread"))["tier"], G.NO_BET)
        self.assertEqual(G.gate_prop(dict(sport="nba", stat="points", proj=20, games=10))["tier"], G.RESEARCH_ONLY)

    def test_thin_lean_close_to_market_is_research_only_never_qualified(self):
        g = G.gate_game(game_sig(p_lean=0.60, p_market_lean=0.58), validated=True)       # BUF 60% vs 58%
        self.assertEqual(g["tier"], G.RESEARCH_ONLY)
        self.assertIn("no_edge_vs_market", g["flags"])

    def test_large_gap_to_market_is_flagged(self):
        g = G.gate_game(game_sig(p_lean=0.62, p_market_lean=0.48), validated=True)          # DET 62% vs market 48%
        self.assertEqual(g["tier"], G.RESEARCH_ONLY)
        self.assertIn("large_market_gap", g["flags"])

    def test_questionable_cluster_is_no_bet(self):
        g = G.gate_game(game_sig(unsettled={"KC": 0, "BUF": 5}))
        self.assertEqual(g["tier"], G.NO_BET)
        self.assertIn("questionable_cluster", g["flags"])
        self.assertEqual(G.gate_game(game_sig(unsettled={"BUF": 2}))["tier"], G.RESEARCH_ONLY)

    def test_missing_starting_qb_is_no_bet_for_game_and_dependent_props(self):
        self.assertEqual(G.gate_game(game_sig(qb_known={"PHI": False, "DAL": True}))["tier"], G.NO_BET)
        rec = G.gate_prop(dict(sport="nfl", stat="receiving_yards", proj=60, games=10, team_qb_known=False))
        self.assertEqual(rec["tier"], G.NO_BET)
        rush = G.gate_prop(dict(sport="nfl", stat="rushing_yards", proj=60, games=10, team_qb_known=False))
        self.assertEqual(rush["tier"], G.RESEARCH_ONLY)                # rushing does not hinge on the QB

    def test_player_status_and_injury_boost(self):
        self.assertEqual(G.gate_prop(dict(sport="nfl", stat="receptions", proj=4, games=8, status="Questionable"))["tier"], G.NO_BET)
        b = G.gate_prop(dict(sport="nfl", stat="rushing_yards", proj=80, games=8, injury_boost=0.6))
        self.assertEqual(b["tier"], G.RESEARCH_ONLY)
        self.assertIn("injury_boosted", b["flags"])

    def test_qualified_only_with_validation_and_clean_inputs(self):
        self.assertEqual(G.gate_game(game_sig())["tier"], G.RESEARCH_ONLY)
        self.assertEqual(G.gate_game(game_sig(), validated=True)["tier"], G.QUALIFIED)

    def test_track_record_needs_credible_evidence(self):
        self.assertFalse(G.track_record([0.6] * 50, [0.55] * 50, [1] * 50)["qualified"])     # too few
        y = [i % 2 for i in range(400)]
        self.assertFalse(G.track_record([0.5] * 400, [0.5] * 400, y)["qualified"])            # no difference
        good = [0.8 if v else 0.2 for v in y]
        self.assertTrue(G.track_record(good, [0.5] * 400, y)["qualified"])


class Redistribution(unittest.TestCase):
    def rows(self):
        return [dict(team="KC", player="Kenneth Walker III", pos="RB", stat="rushing_yards", proj=86.0, sd=30.0, n=10),
                dict(team="KC", player="Emmett Johnson", pos="RB", stat="rushing_yards", proj=50.4, sd=25.0, n=10),
                dict(team="KC", player="Rashee Rice", pos="WR", stat="receiving_yards", proj=58.7, sd=25.0, n=10)]

    def test_backup_gets_damped_capped_credit_and_wider_sd(self):
        out = {r["player"]: r for r in R.redistribute(self.rows(), {"kenneth walker iii": "out"})}
        ej = out["Emmett Johnson"]
        old_full = 50.4 + 86.0                                         # legacy full transfer: 136.4
        self.assertLess(ej["proj"], old_full)
        self.assertLessEqual(ej["gain"], R.MAX_BOOST * 50.4 + 0.05)
        self.assertGreater(ej["sd"], 25.0)
        self.assertEqual(out["Kenneth Walker III"]["proj"], 86.0)        # conditional on playing (props void if DNP)
        self.assertAlmostEqual(out["Kenneth Walker III"]["proj_expected"], round(86.0 * R.load_p_plays()["out"], 1))
        self.assertEqual(out["Rashee Rice"]["proj"], 58.7)              # other group untouched
        self.assertEqual(out["Rashee Rice"]["gain"], 0.0)

    def test_no_report_changes_nothing(self):
        for r in R.redistribute(self.rows(), {}):
            self.assertEqual(r["proj"], r["proj_base"])
            self.assertEqual(r["injury_boost"], 0.0)

    def test_questionable_teammate_gives_partial_credit_and_no_credit_to_itself(self):
        out = {r["player"]: r for r in R.redistribute(self.rows(), {"kenneth walker iii": "questionable"})}
        self.assertEqual(out["Kenneth Walker III"]["proj"], 86.0)
        self.assertLess(out["Kenneth Walker III"]["proj_expected"], 86.0)
        self.assertEqual(out["Kenneth Walker III"]["gain"], 0.0)
        self.assertGreater(out["Emmett Johnson"]["gain"], 0.0)

    def test_available_listed_starter_not_cut(self):
        out = {r["player"]: r for r in R.redistribute(self.rows(), {"rashee rice": "available"})}
        self.assertEqual(out["Rashee Rice"]["proj"], 58.7)


class Ranges(unittest.TestCase):
    def test_interval_ordering_floor_and_widths(self):
        lo80, hi80 = R.interval(50, 30, "rushing_yards", "RB", 0.8)
        lo50, hi50 = R.interval(50, 30, "rushing_yards", "RB", 0.5)
        self.assertGreaterEqual(lo80, 0.0)
        self.assertLessEqual(lo80, lo50)
        self.assertLessEqual(hi50, hi80)
        self.assertLess(lo50, 50 + 1e-9 + 30)

    def test_p_over_monotone_and_bounded(self):
        ps = [R.p_over(60, 25, ln, "receiving_yards", "WR") for ln in range(0, 200, 10)]
        self.assertTrue(all(0 <= p <= 1 for p in ps))
        self.assertTrue(all(a >= b for a, b in zip(ps, ps[1:])))
        self.assertGreater(ps[0], 0.9)
        self.assertLess(ps[-1], 0.05)
        self.assertIsNone(R.p_over(60, 0, 50, "receiving_yards", "WR"))

    def test_quantile_tables_are_sorted(self):
        for k, q in R.Z_QUANTILES.items():
            self.assertEqual(len(q), 19, k)
            self.assertEqual(q, sorted(q), k)


class Grading(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(":memory:")
        self.conn.executescript(picks.PICKS_SCHEMA)
        CL.ensure(self.conn)
        soon = datetime.now(timezone.utc) + timedelta(hours=3)
        db.add_event(self.conn, "nfl:2026_12_KC_BUF", "nfl", "BUF", "KC", soon.isoformat(), {"season": 2026})
        self.addCleanup(self.conn.close)

    def test_prop_forecast_is_immutable_and_must_be_pregame(self):
        rows = [dict(team="KC", player="Emmett Johnson", stat="rushing_yards", proj=80.0, sd=40.0, low80=30.0,
                     high80=140.0, tier="RESEARCH_ONLY", flags=["injury_boosted"])]
        self.assertEqual(CL.log_props(self.conn, "nfl:2026_12_KC_BUF", "nfl", "m", rows, datetime.now(timezone.utc)), 1)
        self.assertEqual(CL.log_props(self.conn, "nfl:2026_12_KC_BUF", "nfl", "m", rows, datetime.now(timezone.utc)), 0)
        with self.assertRaises(sqlite3.DatabaseError):
            self.conn.execute("UPDATE prop_forecasts SET proj=1")
        with self.assertRaises(sqlite3.DatabaseError):
            self.conn.execute("DELETE FROM prop_forecasts")
        past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        db.add_event(self.conn, "nfl:2026_12_PHI_DAL", "nfl", "DAL", "PHI", past, {"season": 2026})
        with self.assertRaises(sqlite3.DatabaseError):          # after kickoff by the database clock
            CL.log_props(self.conn, "nfl:2026_12_PHI_DAL", "nfl", "m", rows, datetime.now(timezone.utc))
        with self.assertRaises(sqlite3.DatabaseError):          # backdated created_utc
            self.conn.execute("INSERT INTO prop_forecasts(event_id,model_id,created_utc,data_asof_utc,sport,player,stat,tier,flags) "
                              "VALUES ('nfl:2026_12_KC_BUF','m2','2026-01-01T00:00:00+00:00','2026-01-01T00:00:00+00:00','nfl','x','receptions','NO_BET','[]')")
        with self.assertRaises(ValueError):
            CL.log_props(self.conn, "nfl:2026_12_KC_BUF", "nfl", "m3", rows, datetime.now(timezone.utc) + timedelta(hours=1))

    def test_prop_grading_flags_backup_overcredit_and_range_miss(self):
        rows = [dict(team="KC", player="Emmett Johnson", stat="rushing_yards", proj=80.0, sd=40.0, low80=30.0,
                     high80=140.0, tier="RESEARCH_ONLY", flags=["injury_boosted"])]
        CL.log_props(self.conn, "nfl:2026_12_KC_BUF", "nfl", "m", rows, datetime.now(timezone.utc))
        CL.record_prop_result(self.conn, "nfl:2026_12_KC_BUF", "Emmett Johnson", "rushing_yards", 22.0)
        self.assertEqual(CL.grade_props(self.conn), 1)
        self.assertEqual(CL.grade_props(self.conn), 0)                  # grading twice is a no-op
        g = self.conn.execute("SELECT * FROM forecast_grades").fetchone()
        self.assertEqual(json.loads(g["mistakes"]), ["below_range", "backup_overcredit"])
        self.assertAlmostEqual(g["residual"], -58.0)
        self.assertEqual(g["in_range80"], 0)
        self.assertEqual(g["verified_pregame"], 1)
        rep = CL.report(self.conn)
        self.assertIn("nfl", rep["sports"])
        self.assertIn("0/1", rep["sports"]["nfl"]["prop:projection"]["overall"]["in_range80"])

    def test_whole_number_line_hit_exactly_is_a_push_not_an_under_win(self):
        # 2026-12-08 (james): Rashee Rice under 4.0 receptions, actual 4 = push
        rows = [dict(team="KC", player="Rashee Rice", stat="receptions", proj=3.1, sd=1.3, low80=1.0, high80=5.0,
                     line=4.0, p_over=0.239, tier="RESEARCH_ONLY", flags=[])]
        CL.log_props(self.conn, "nfl:2026_12_KC_BUF", "nfl", "m", rows, datetime.now(timezone.utc))
        CL.record_prop_result(self.conn, "nfl:2026_12_KC_BUF", "Rashee Rice", "receptions", 4.0)
        self.assertEqual(CL.grade_props(self.conn), 1)
        g = self.conn.execute("SELECT p, outcome, brier FROM forecast_grades").fetchone()
        self.assertIsNone(g["p"]); self.assertIsNone(g["brier"])

    def test_on_field_without_stats_is_played_zero_not_dnp(self):
        import tempfile, hardened_cli as H
        d = tempfile.mkdtemp(); os.makedirs(os.path.join(d, "nfl_stats")); os.makedirs(os.path.join(d, "nfl_snaps"))
        hdr = "player_id,player_display_name,position,season,week,season_type,game_id,team,opponent_team,receptions,receiving_yards\n"
        open(os.path.join(d, "nfl_stats", "stats_player_week_2026.csv"), "w").write(
            hdr + "1,Josh Allen,QB,2026,12,REG,2026_12_KC_BUF,BUF,KC,0,0\n")
        open(os.path.join(d, "nfl_snaps", "snap_counts_2026.csv"), "w").write(
            "game_id,player,team,offense_snaps,st_snaps\n2026_12_KC_BUF,Courtland Sutton,KC,39,0\n2026_12_KC_BUF,Benched Guy,KC,0,3\n")
        rows = [dict(team="KC", player=p, stat="receiving_yards", proj=30.0, sd=20.0, low80=5.0, high80=60.0, line=24.5,
                     p_over=0.36, tier="RESEARCH_ONLY", flags=[]) for p in ("Courtland Sutton", "Benched Guy")]
        CL.log_props(self.conn, "nfl:2026_12_KC_BUF", "nfl", "m", rows, datetime.now(timezone.utc))
        self.assertEqual(H.record_prop_results_from_stats(self.conn, os.path.join(d, "nfl_stats")), 2)
        got = {r[0]: (r[1], r[2]) for r in self.conn.execute("SELECT player, played, actual FROM prop_results")}
        self.assertEqual(got["Courtland Sutton"], (1, 0.0))
        self.assertEqual(got["Benched Guy"], (0, None))

    def test_game_grading_variants_clv_and_clock(self):
        c = self.conn
        import forecast_clock as FC
        c.executescript(FC.BASE_DDL + FC._ddl("picks", "pick_id", "pick"))
        det = dict(p_lean_after_patterns=0.56, patterns_applied="confidence=60-65% (-6% vs expected over 900 picks)",
                   week=12, div_game=0, game_type="REG")
        c.execute("INSERT INTO picks(event_id,created_utc,lean,p_model,p_blend,p_market,stake,details) VALUES (?,?,?,?,?,?,0,?)",
                  ("nfl:2026_12_KC_BUF", db.forecast_time(), "home", 0.60, None, 0.58, json.dumps(det)))
        CL.log_gate(c, "nfl:2026_12_KC_BUF", "winner", G.gate_game(game_sig(p_lean=0.60, p_market_lean=0.58,
                                                                               unsettled={"BUF": 5})))
        c.execute("INSERT INTO results VALUES ('nfl:2026_12_KC_BUF', 0, ?)", (db.utc(),))
        kick = c.execute("SELECT commence_utc FROM events").fetchone()[0]
        c.execute("INSERT INTO market_odds(event_id,batch_id,observed_utc,home_ml,away_ml,home_p) VALUES (?,?,?,?,?,?)",
                  ("nfl:2026_12_KC_BUF", 1, kick, -150, 130, 0.585))
        self.assertEqual(CL.grade_games(c), 2)                          # model + after_patterns
        rows = {r["variant"]: r for r in c.execute("SELECT * FROM forecast_grades WHERE kind='game'")}
        m = rows["model"]
        self.assertEqual(m["verified_pregame"], 1)
        self.assertAlmostEqual(m["brier"], 0.36)
        self.assertAlmostEqual(m["market_delta"], 0.02)
        mis = json.loads(m["mistakes"])
        self.assertIn("miss_with_no_edge_vs_market", mis)
        self.assertIn("miss_with_questionable_cluster", mis)
        self.assertEqual(json.loads(m["cohort"])["tier"], "NO_BET")
        self.assertAlmostEqual(rows["after_patterns"]["p"], 0.56)
        self.assertAlmostEqual(m["clv"], 0.005)                         # de-vigged close minus de-vigged at pick

    def test_pre_c1_picks_are_unverified_and_left_out_of_headlines(self):
        c = self.conn
        c.execute("INSERT INTO picks(event_id,created_utc,lean,p_model,stake,details) VALUES (?,?,?,?,0,'{}')",
                  ("nfl:2026_12_KC_BUF", db.forecast_time(), "away", 0.45))
        c.execute("INSERT INTO results VALUES ('nfl:2026_12_KC_BUF', 0, ?)", (db.utc(),))
        CL.grade_games(c)
        self.assertEqual(c.execute("SELECT verified_pregame FROM forecast_grades").fetchone()[0], 0)
        self.assertEqual(CL.report(c)["sports"], {})
        self.assertIn("nfl", CL.report(c, include_unverified=True)["sports"])


class SheetGate(unittest.TestCase):
    def test_tonights_failure_modes_on_a_sheet(self):
        import hardened_cli as H
        rows = [
            {"type": "winner", "game": "2026_12_KC_BUF", "pick_or_player": "BUF", "stat": "",
             "prediction (before injuries)": "BUF 60%", "prediction (with 9:30 AM report)": "BUF 60% (market BUF 58%)"},
            {"type": "winner", "game": "2026_12_PHI_DAL", "pick_or_player": "DAL", "stat": "",
             "prediction (before injuries)": "DAL 78%", "prediction (with 9:30 AM report)": "DAL 78% (market DAL 78%)"},
            {"type": "prop", "game": "2026_12_KC_BUF", "pick_or_player": "Emmett Johnson", "stat": "rushing_yards",
             "prediction (before injuries)": "50.4", "prediction (with 9:30 AM report)": "136.4"},
            {"type": "prop", "game": "2026_12_KC_BUF", "pick_or_player": "Travis Kelce", "stat": "anytime_td",
             "prediction (before injuries)": "0.4", "prediction (with 9:30 AM report)": "0.4"},
        ]
        ctx = {"2026_12_KC_BUF": {"unsettled": {"BUF": 5}, "player_team": {"emmett johnson": "KC", "travis kelce": "KC"}},
               "2026_12_PHI_DAL": {"qb_known": {"PHI": False}}}
        out = H.gate_sheet_rows(rows, ctx)
        self.assertEqual([r["tier"] for r in out], [G.NO_BET, G.NO_BET, G.RESEARCH_ONLY, G.NO_BET])
        ej = float(out[2]["prediction (damped backup credit)"])
        self.assertLess(ej, 136.4)
        self.assertLessEqual(ej, 50.4 * (1 + R.MAX_BOOST) + 0.05)
        self.assertEqual(out[3]["prediction (damped backup credit)"], "")


class DailyAdvisory(unittest.TestCase):
    """End to end on the frozen 2026 fixture: one future game, a pick already made, gated props logged."""

    def test_advisory_run_logs_gated_props_and_leans(self):
        import csv
        import gzip
        import io
        import shutil
        import tempfile
        import hardened_cli as H
        import ingest
        fx = os.path.join(os.path.dirname(os.path.abspath(__file__)), "golden", "fixture")
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        stats = os.path.join(d, "stats")
        os.makedirs(stats)
        with gzip.open(os.path.join(fx, "stats_player_week_2026.csv.gz"), "rb") as a, \
                open(os.path.join(stats, "stats_player_week_2026.csv"), "wb") as b:
            shutil.copyfileobj(a, b)
        with gzip.open(os.path.join(fx, "games.csv.gz"), "rt", encoding="utf-8") as f:
            text = f.read()
        row = next(r for r in csv.DictReader(io.StringIO(text)) if r["game_id"] == "2026_12_KC_BUF")
        cache = os.path.join(d, "cache")
        os.makedirs(cache)
        name = __import__("re").sub(r"[^A-Za-z0-9_.-]", "_", ingest.NFL_URL.split("//", 1)[-1])
        with open(os.path.join(cache, name), "w", encoding="utf-8") as f:
            f.write(text)
        dbp = os.path.join(d, "engine.db")
        c = db.connect(dbp)
        c.executescript(picks.PICKS_SCHEMA)
        kick = datetime.now(timezone.utc) + timedelta(hours=5)
        db.add_event(c, "nfl:2026_12_KC_BUF", "nfl", "BUF", "KC", kick.isoformat(), {"season": 2026})
        c.execute("INSERT INTO picks(event_id,created_utc,lean,p_model,p_market,stake,details) VALUES (?,?,?,?,?,0,?)",
                  ("nfl:2026_12_KC_BUF", db.forecast_time(), "home", 0.60, 0.58,
                   json.dumps(dict(lean="BUF", p_lean_after_patterns=0.60, patterns_applied="none"))))
        c.commit()
        c.close()
        status = os.path.join(d, "status.csv")
        with open(status, "w", encoding="utf-8") as f:
            f.write("team,player,status\nKC,Kenneth Walker III,out\n")
        out = os.path.join(d, "out")
        H.main(["advisory", "--db", dbp, "--stats-dir", stats, "--cache-dir", cache, "--status", status,
                "--unsettled", "BUF=5", "--out-dir", out, "--days", "1"])
        run = os.path.join(out, os.listdir(out)[0])
        with open(os.path.join(run, "leans_gated.csv"), encoding="utf-8") as f:
            leans = list(csv.DictReader(f))
        self.assertEqual(leans[0]["tier"], G.NO_BET)
        self.assertIn("questionable_cluster", leans[0]["flags"])
        with open(os.path.join(run, "props_gated.csv"), encoding="utf-8") as f:
            props_rows = list(csv.DictReader(f))
        ej = next(r for r in props_rows if r["player"] == "Emmett Johnson" and r["stat"] == "rushing_yards")
        self.assertLess(float(ej["proj"]), 50.4 + 86.0)
        c = db.connect(dbp)
        self.addCleanup(c.close)
        self.assertGreater(c.execute("SELECT COUNT(*) FROM prop_forecasts").fetchone()[0], 10)
        self.assertEqual(c.execute("SELECT tier FROM gate_log").fetchone()[0], G.NO_BET)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM prop_forecasts WHERE created_utc >= ?",
                                   (kick.isoformat(),)).fetchone()[0], 0)
        self.assertEqual(row["home_team"], "BUF")


if __name__ == "__main__":
    unittest.main()
