import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import auto_research as A


def row(player, team, side, p, book="prizepicks", caution=""):
    return dict(game_id="2026_14_KC_BUF", commence_utc="2099-01-01T18:00:00Z", team=team, player=player, stat="receiving_yards",
                book=book, line="40.5", side=side, p_side=str(p), projection="50", season_median="45", last5="1,2", caution=caution)


class AutoResearch(unittest.TestCase):
    def test_rules(self):
        rows = [row("Hurt Guy", "KC", "over", .95, caution="injury status Questionable"),
                row("Under No Sharp", "KC", "under", .90),
                row("Best Over", "KC", "over", .80), row("Teammate", "KC", "over", .79),
                row("Opp Under", "BUF", "under", .70), row("Opp Over", "BUF", "over", .60)]
        sharp = {"Opp Under": 0.45}
        A.SC.PAUSE_UNDERS = False   # rule as built; the pause is tested below
        got = A.choose(rows, lambda r: sharp.get(r["player"]))
        self.assertEqual([r["player"] for r in got], ["Best Over", "Opp Under"])   # caution out, unsharp under out, 2 teams
        self.assertIn("OVER 40.5", A.text(got[0], 0)); self.assertIn("UNDER 40.5", A.text(got[1], 1))

    def test_unders_paused(self):
        A.SC.PAUSE_UNDERS = True
        got = A.choose([row("U", "KC", "under", .9), row("O", "BUF", "over", .6)], lambda r: 0.30)
        self.assertEqual([r["player"] for r in got], ["O"])

    def test_one_team_only_gives_single_pick(self):
        got = A.choose([row("A", "KC", "over", .8), row("B", "KC", "over", .7)], lambda r: None)
        self.assertEqual([r["player"] for r in got], ["A"])
