"""E4 candidate: identical to the control when the QB records are right, corrects only wrong records, never
uses a game's own stats for that game's pre-game input, and never looks ahead."""
import csv
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(HERE, "golden"))
import nfl_e4 as E  # noqa: E402
import nfl_model as M  # noqa: E402
import control_spec as C  # noqa: E402

T0 = datetime(2010, 9, 10, 17, 0, tzinfo=timezone.utc)
A, B, Cc, D = "KC", "BUF", "DEN", "MIA"     # real codes: stats rows with unknown teams are dropped
COLS = ["player_id", "player_display_name", "position", "game_id", "team", "attempts", "sacks_suffered",
        "carries", "passing_epa", "rushing_epa"]


def make(n_weeks=6, starter_override=None, played_override=None, labels=None):
    """Four teams; team X's QB is qb_X. starter_override[(wk, team)] = id named in games.csv;
    played_override[(wk, team)] = id who actually took the QB plays; labels[pid] = position label."""
    games, stats, k = [], [], 0
    for wk in range(n_weeks):
        pairs = [(A, B), (Cc, D)] if wk % 2 == 0 else [(A, Cc), (B, D)]
        for h, a in pairs:
            t = T0 + timedelta(days=7 * wk, minutes=k)
            gid = f"2010_{wk + 1:02d}_{a}_{h}"
            hs, as_ = 20 + (k % 7), 17 + (k % 5)
            det = dict(week=wk + 1, home_rest=7, away_rest=7)
            for side, tm in (("home", h), ("away", a)):
                det[f"{side}_qb_id"] = (starter_override or {}).get((wk, tm), f"qb_{tm}")
                det[f"{side}_qb_name"] = det[f"{side}_qb_id"]
                who = (played_override or {}).get((wk, tm), f"qb_{tm}")
                stats.append(dict(player_id=who, player_display_name=who, position=(labels or {}).get(who, "QB"),
                                  game_id=gid, team=tm, attempts=30, sacks_suffered=2, carries=3,
                                  passing_epa=round(2.0 + 0.7 * k + (5 if tm in (A, Cc) else -3), 3), rushing_epa=0.5))
            games.append(dict(id=f"nfl:{gid}", date=t.isoformat(), avail=(t + timedelta(hours=4)).isoformat(),
                              home=h, away=a, season=2010, neutral=False, home_won=int(hs > as_),
                              home_score=hs, away_score=as_, details=det))
            k += 1
    return games, stats


class Fixture(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)

    def run_both(self, games, stats):
        with open(os.path.join(self.d, "stats_player_week_2010.csv"), "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=COLS)
            w.writeheader()
            w.writerows(stats)
        tg, qg = M.load_player_stats(self.d)
        qg4, tp, _, rel = E.load_passers(self.d)
        ctrl = M.build_features([dict(g) for g in games], tg, qg)
        e4, log = E.build_features([dict(g) for g in games], tg, qg4, tp, rel)
        return {g["id"]: f for g, f, _ in ctrl}, {g["id"]: f for g, f, _ in e4}, log


class SameWhenRecordsAreRight(Fixture):
    def test_identical_features_when_every_named_starter_played(self):
        c, e, log = self.run_both(*make())
        self.assertEqual(len(c), 12)
        self.assertEqual(c, e)
        self.assertEqual(log, [])


class Corrections(Fixture):
    def test_wrong_starter_credits_actual_passer_but_not_for_that_game(self):
        g, s = make(n_weeks=4, starter_override={(1, A): "qb_old"})   # week 2: games.csv names qb_old; qb_A played
        c, e, log = self.run_both(g, s)
        self.assertEqual(len(log), 1)
        self.assertEqual(log[0]["listed_id"], "qb_old")
        self.assertEqual([q for q, _ in log[0]["credited"]], [f"qb_{A}"])
        wk2 = [x["id"] for x in g if x["details"]["week"] == 2 and A in (x["home"], x["away"])][0]
        self.assertEqual(c[wk2], e[wk2])                 # pre-game input of the wrong game itself: unchanged
        wk3 = [x["id"] for x in g if x["details"]["week"] == 3 and A in (x["home"], x["away"])][0]
        self.assertNotEqual(c[wk3]["qb"], e[wk3]["qb"])  # later game: qb_A now has credit for week 2

    def test_passer_labelled_with_another_position_is_credited(self):
        g, s = make(n_weeks=4, starter_override={(w, A): "te_A" for w in range(4)},
                    played_override={(w, A): "te_A" for w in range(4)}, labels={"te_A": "TE"})
        c, e, log = self.run_both(g, s)
        self.assertEqual({r["kind"] for r in log}, {"label"})   # named starter who passed but is labelled TE
        last = [x["id"] for x in g if x["details"]["week"] == 4 and A in (x["home"], x["away"])][0]
        self.assertNotEqual(c[last]["qb"], e[last]["qb"])  # control never credits him; E4 does

    def test_game_own_stats_never_change_its_own_pregame_features(self):
        g, s = make(n_weeks=4, starter_override={(3, A): "qb_old"})
        _, e1, _ = self.run_both(g, s)
        gid = [x["id"] for x in g if x["details"]["week"] == 4 and A in (x["home"], x["away"])][0].split(":")[1]
        s2 = [dict(r, passing_epa=r["passing_epa"] + 40) if r["game_id"] == gid else r for r in s]
        _, e2, _ = self.run_both(g, s2)
        self.assertEqual(e1, e2)                         # last week: its own stats change nothing before kickoff

    def test_no_look_ahead(self):
        g, s = make(n_weeks=5, starter_override={(1, B): "qb_old", (4, B): "qb_old"})
        _, e1, _ = self.run_both(g, s)
        last = g[-1]["id"].split(":")[1]
        s2 = [dict(r, player_id="qb_new", player_display_name="qb_new") if r["game_id"] == last else r for r in s]
        _, e2, _ = self.run_both(g, s2)
        for x in g:
            self.assertEqual(e1[x["id"]], e2[x["id"]])


class Verdict(unittest.TestCase):
    def test_decision_rule(self):
        self.assertEqual(E.verdict({"brier_ci95_week_blocks": [-0.002, -0.0001], "logloss_ci95": [-0.004, 0.0]}), "improved")
        self.assertEqual(E.verdict({"brier_ci95_week_blocks": [-0.002, 0.0003], "logloss_ci95": [-0.004, -0.001]}), "inconclusive")
        self.assertEqual(E.verdict({"brier_ci95_week_blocks": [-0.002, -0.0001], "logloss_ci95": [-0.004, 0.001]}), "inconclusive")
        self.assertEqual(E.verdict({"brier_ci95_week_blocks": [0.0001, 0.002], "logloss_ci95": [0.0, 0.004]}), "worse")


class StarterSource(unittest.TestCase):
    def test_depth_snapshot_after_kickoff_is_never_used(self):
        import nfl_starter_source as S
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        with open(os.path.join(d, "depth_charts_2025.csv"), "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["dt", "team", "player_name", "gsis_id", "pos_abb", "pos_rank"])
            w.writerow(["2025-09-07T12:00:00Z", "KC", "Before", "qb_before", "QB", 1])
            w.writerow(["2025-09-07T18:00:00Z", "KC", "After", "qb_after", "QB", 1])   # after the 1 pm ET kickoff
        with open(os.path.join(d, "stats_player_week_2025.csv"), "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=COLS)
            w.writeheader()
            for pid, tm in (("qb_after", "KC"), ("qb_x", "BUF")):
                w.writerow(dict(player_id=pid, player_display_name=pid, position="QB", game_id="2025_01_BUF_KC",
                                team=tm, attempts=30, sacks_suffered=1, carries=2, passing_epa=1, rushing_epa=0))
        g = os.path.join(d, "games.csv")
        with open(g, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["game_id", "season", "game_type", "gameday", "gametime", "home_team", "away_team",
                        "home_qb_id", "away_qb_id"])
            w.writerow(["2025_01_BUF_KC", 2025, "REG", "2025-09-07", "13:00", "KC", "BUF", "qb_after", "qb_x"])
        r = S.check(g, d, depth_dir=d, seasons=(2025,))["2025"]
        self.assertEqual(r["depth_snapshot_before_kickoff"], 1)       # KC only; BUF has no snapshot
        self.assertEqual(r["depth_took_qb_plays"], 0)                 # the pre-kickoff QB1 did not play
        self.assertEqual(r["games_csv_took_qb_plays"], 2)


@unittest.skipUnless(C.real_data_available(), "real-data fixture or data folder not present (set SPORTSENGINE_DATA)")
class RealData(unittest.TestCase):
    def test_e4_equals_control_until_first_correction_and_control_untouched(self):
        import nfl_experiments as X
        with X.open_inputs(stats_dir=C.data_dir()) as ctx:
            ctrl_before = dict(X.control_predictions(ctx))
            run = E.e4_run(ctx)
            self.assertEqual(ctrl_before, X.control_predictions(ctx))
            first = min(run["log"], key=lambda r: [g["date"] for g in ctx["games"] if g["id"].endswith(r["game"])][0])["game"]
            first_t = [g["date"] for g in ctx["games"] if g["id"].endswith(first)][0]
            cf = {g["id"]: f for g, f, _ in ctx["rows"]}
            for g, f, _ in run["rows"]:
                if g["date"] <= first_t:
                    self.assertEqual(cf[g["id"]], f, g["id"])
            self.assertEqual(set(run["p"]), set(ctrl_before))


if __name__ == "__main__":
    unittest.main()
