"""NFL Phase A runner: reproduces the control exactly, guards the confirmation seasons, and builds its
factor values without looking ahead."""
import json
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
import nfl_experiments as X  # noqa: E402
import control_spec as C  # noqa: E402

T0 = datetime(2010, 9, 10, 17, 0, tzinfo=timezone.utc)


def synth_games(n_weeks=6, teams=("A", "B", "C", "D")):
    games, k = [], 0
    for wk in range(n_weeks):
        pairs = [(teams[0], teams[1]), (teams[2], teams[3])] if wk % 2 == 0 else [(teams[0], teams[2]), (teams[1], teams[3])]
        for h, a in pairs:
            t = T0 + timedelta(days=7 * wk, minutes=k)
            hs, as_ = 20 + (k % 7), 17 + (k % 5)
            games.append(dict(id=f"nfl:2010_{wk:02d}_{a}_{h}", date=t.isoformat(), avail=(t + timedelta(hours=4)).isoformat(),
                              home=h, away=a, home_won=int(hs > as_), season=2010, neutral=False, mkt=0.55,
                              close_spread=3.0, home_score=hs, away_score=as_,
                              details=dict(week=wk + 1, div_game=0, roof="outdoors")))
            k += 1
    return games


def synth_tgm(games, bump=None):
    out = {}
    for i, g in enumerate(games):
        gid = g["id"].split(":", 1)[1]
        for j, tm in enumerate((g["home"], g["away"])):
            v = 1.0 + 0.1 * i + 0.05 * j + (bump.get((gid, tm), 0.0) if bump else 0.0)
            out[(gid, tm)] = dict(pass_epa=v, rush_epa=v / 2, dropbacks=35.0, carries=25.0, turnovers=1.0 + j,
                                  qbs={f"qb_{tm}": 40.0}, players={f"qb_{tm}"})
    return out


class NoLookAhead(unittest.TestCase):
    def test_signals_ignore_games_not_yet_available(self):
        g = synth_games()
        base = X.signals(dict(games=g, tgm=synth_tgm(g), stats_dir=None))
        last = g[-1]["id"].split(":", 1)[1]
        changed = synth_tgm(g, bump={(last, g[-1]["home"]): 50.0, (last, g[-1]["away"]): -50.0})
        g2 = [dict(x) for x in g]
        g2[-1]["home_score"], g2[-1]["away_score"] = 60, 0
        new = X.signals(dict(games=g2, tgm=changed, stats_dir=None))
        for x in g[:-1]:                       # every earlier game: identical factor values
            self.assertEqual(base[x["id"]], new[x["id"]], x["id"])

    def test_signals_use_a_game_only_after_its_result_time(self):
        g = synth_games(n_weeks=2)
        # make game 0's result arrive after game 1's kickoff: game 1 must not see it
        g[0]["avail"] = (datetime.fromisoformat(g[1]["date"]) + timedelta(minutes=1)).isoformat()
        s = X.signals(dict(games=g, tgm=synth_tgm(g), stats_dir=None))
        self.assertEqual(s[g[1]["id"]]["off_epp"], 0.0)

    def test_spread_market_is_walk_forward(self):
        g = []
        for season in (2004, 2005, 2006):
            for i, x in enumerate(synth_games(n_weeks=4)):
                x = dict(x, season=season, id=f"{x['id']}_{season}", close_spread=float(i % 7 - 3),
                         home_won=int(i % 3 != 0))
                g.append(x)
        ctx = dict(games=g)
        p = X.spread_market(ctx)
        g2 = [dict(x, home_won=1 - x["home_won"]) if x["season"] == 2006 else x for x in g]
        p2 = X.spread_market(dict(games=g2))
        self.assertEqual({k: v for k, v in p.items()}, p2)   # 2006 outcomes never used for 2006


class ConfirmationGuard(unittest.TestCase):
    def ctx(self):
        g = synth_games(n_weeks=10)
        for i, x in enumerate(g):
            x["season"] = 2020 + (i % 6)
        return dict(games=g, by={x["id"]: x for x in g}, ctrl={x["id"]: 0.55 for x in g}, manifest={"synthetic": True})

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)

    def test_refused_without_preregistration(self):
        with self.assertRaises(RuntimeError):
            X.confirm(self.ctx(), "e_test", {"h": 4}, lambda c: {i: 0.6 for i in c["ctrl"]}, out_dir=self.d)

    def test_refused_if_preregistration_differs(self):
        os.makedirs(os.path.join(self.d, "prereg"))
        with open(os.path.join(self.d, "prereg", "e_test.json"), "w") as f:
            json.dump({"h": 4}, f)
        with self.assertRaises(RuntimeError):
            X.confirm(self.ctx(), "e_test", {"h": 6}, lambda c: {i: 0.6 for i in c["ctrl"]}, out_dir=self.d)

    def test_runs_once_records_hash_and_never_again(self):
        os.makedirs(os.path.join(self.d, "prereg"))
        with open(os.path.join(self.d, "prereg", "e_test.json"), "w") as f:
            json.dump({"h": 4}, f)
        r = X.confirm(self.ctx(), "e_test", {"h": 4}, lambda c: {i: 0.6 for i in c["ctrl"]}, out_dir=self.d)
        self.assertEqual(len(r["prereg_sha256"]), 64)
        self.assertTrue(os.path.exists(os.path.join(self.d, "confirm", "e_test.json")))
        self.assertGreater(r["vs_control"]["candidate"]["n"], 0)
        with self.assertRaises(RuntimeError):
            X.confirm(self.ctx(), "e_test", {"h": 4}, lambda c: {i: 0.6 for i in c["ctrl"]}, out_dir=self.d)

    def test_dev_compare_never_includes_confirmation_seasons(self):
        ctx = self.ctx()
        for x in ctx["games"][:8]:
            x["season"] = 2012
        r = X.dev_compare(ctx, {i: 0.6 for i in ctx["ctrl"]})
        self.assertEqual(r["candidate"]["n"], 8)


class StatsCheck(unittest.TestCase):
    def test_modified_stats_file_is_refused(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        p = os.path.join(d, "stats_player_week_1999.csv")
        with open(p, "w") as f:
            f.write("x\n")
        lst = os.path.join(d, "hashes.txt")
        with open(lst, "w") as f:
            f.write(f"{'0' * 64}  stats_player_week_1999.csv\n")
        old, X.STATS_HASHES = X.STATS_HASHES, lst
        try:
            with self.assertRaises(RuntimeError):
                X.check_stats(d)
            with open(lst, "w") as f:
                f.write(f"{X._sha(p)}  stats_player_week_1999.csv\n")
            self.assertEqual(list(X.check_stats(d)), ["stats_player_week_1999.csv"])
        finally:
            X.STATS_HASHES = old


@unittest.skipUnless(C.real_data_available(), "real-data fixture or data folder not present (set SPORTSENGINE_DATA)")
class RealData(unittest.TestCase):
    def test_control_reproduced_exactly_and_identical_to_edge_report(self):
        import edge_report as E
        w = C.build_workdir()
        try:
            import db
            c = db.connect(os.path.join(w, "engine.db"))
            try:
                _, _, by, v2, _ = E.walk_forward_probs(c, os.path.join(w, "stats"))
            finally:
                c.close()
        finally:
            shutil.rmtree(w, ignore_errors=True)
        with X.open_inputs(stats_dir=C.data_dir()) as ctx:
            ctrl = X.control_predictions(ctx)
            ref = {i: p for i, p in v2.items() if by[i]["season"] <= X.LAST_SEASON}
            self.assertEqual(set(ctrl), set(ref))
            self.assertEqual(max(abs(ctrl[i] - ref[i]) for i in ref), 0.0)
            self.assertEqual(len(ctx["manifest"]["stats_sha256"]), 27)
            self.assertEqual(len(X.split_ids(ctx, X.CONF)), 1688)


if __name__ == "__main__":
    unittest.main()
