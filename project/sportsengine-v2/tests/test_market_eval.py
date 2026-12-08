"""PrizePicks/Underdog slip pricing and Kalshi contract pricing (advisory only; no execution code exists)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import decision_gate as G  # noqa: E402
import market_eval as M  # noqa: E402

RO = dict(tier=G.RESEARCH_ONLY, reasons=["no graded record"], flags=["unvalidated"])
QU = dict(tier=G.QUALIFIED, reasons=[], flags=[])
GOOD_EVIDENCE = dict(calibration=dict(qualified=True, reason="credible improvement"),
                     clv=dict(n=300, mean=0.01, ci95=(0.004, 0.016)))


def leg(player, p, game="g1", team="A", stat="receiving_yards", pos="WR", **kw):
    d = dict(sport="nfl", game=game, team=team, player=player, pos=pos, stat=stat, side="over", line=50.5,
             proj=50, sd=25, p_side=p, gate=RO)
    d.update(kw)
    return d


class Advisory(unittest.TestCase):
    def test_no_execution_or_network_code_exists(self):
        import ast
        self.assertTrue(M.ADVISORY_ONLY)
        self.assertFalse(hasattr(M, "place_order"))
        for mod in ("market_eval.py", "decision_gate.py", "projection_ranges.py", "calibration_log.py", "hardened_cli.py"):
            with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), mod), encoding="utf-8") as fh:
                src = fh.read()
            names = {n.name.split(".")[0] for node in ast.walk(ast.parse(src)) if isinstance(node, (ast.Import, ast.ImportFrom))
                     for n in node.names} | {node.module.split(".")[0] for node in ast.walk(ast.parse(src))
                                            if isinstance(node, ast.ImportFrom) and node.module}
            self.assertFalse(names & {"urllib", "http", "requests", "socket", "ssl", "websocket", "aiohttp", "httpx"}, mod)

    def test_qualified_confidence_needs_qualified_inputs_calibration_and_clv(self):
        legs = [leg("a", 0.7, game="g1", gate=QU), leg("b", 0.7, game="g2", gate=QU)]
        r = M.evaluate_slip(legs, "prizepicks", evidence=GOOD_EVIDENCE)
        self.assertEqual((r["verdict"], r["confidence"]), (M.CLEARS, G.QUALIFIED))
        r = M.evaluate_slip(legs, "prizepicks", evidence={})
        self.assertEqual((r["verdict"], r["confidence"]), (M.CLEARS, G.RESEARCH_ONLY))
        ro = [leg("a", 0.7, game="g1"), leg("b", 0.7, game="g2")]
        self.assertEqual(M.evaluate_slip(ro, "prizepicks", evidence=GOOD_EVIDENCE)["confidence"], G.RESEARCH_ONLY)

    def test_missing_data_and_unmodelled_markets_are_labelled(self):
        nb = dict(tier=G.NO_BET, reasons=["player's own status unsettled"], flags=["player_unsettled"])
        r = M.evaluate_slip([leg("a", 0.7, gate=nb), leg("b", 0.7, game="g2")], "underdog")
        self.assertEqual(r["verdict"], M.MISSING)
        r = M.evaluate_slip([leg("a", 0.7, stat="anytime_td"), leg("b", 0.7, game="g2")], "underdog")
        self.assertEqual(r["verdict"], M.NOT_MODELLED)

    def test_leg_board_against_break_even(self):
        nb = dict(tier=G.NO_BET, reasons=["team's starting QB not projected"], flags=["qb_missing"])
        board = M.leg_board([leg("a", 0.62), leg("b", 0.56), leg("c", 0.7, gate=nb), leg("d", 0.7, stat="rushing_tds")],
                            "prizepicks", "power", n=2)
        self.assertEqual([r["label"] for r in board], [M.CLEARS, M.WEAK, M.MISSING, M.NOT_MODELLED])
        self.assertAlmostEqual(board[0]["break_even"], 0.5774, places=3)


class PickEm(unittest.TestCase):
    def test_power_two_pick_exact_ev_and_break_even(self):
        r = M.evaluate_slip([leg("a", 0.6, game="g1", status=None), leg("b", 0.6, game="g2")], "prizepicks", "power")
        p = 0.6 * (1 - M.LATE_SCRATCH)
        v = M.LATE_SCRATCH
        # both win 3x; one voided -> refund; both voided -> refund
        ev = p * p * 3 + (2 * v * (1 - v) + v * v) * 1 - 1
        self.assertEqual(r["method"], "exact")
        self.assertAlmostEqual(r["ev_per_unit"], round(ev, 4), places=4)
        self.assertAlmostEqual(M.break_even_leg("prizepicks", "power", 2), (1 / 3) ** 0.5, places=3)

    def test_projection_equal_to_line_is_not_an_edge(self):
        # line at the projection: skewed yards mean the over hits well under 50%
        p = M.leg_probs(dict(sport="nfl", stat="rushing_yards", side="over", line=50.4, proj=50.4, sd=25, pos="RB"))
        self.assertLess(p["p_side"], 0.47)
        r = M.evaluate_slip([leg("a", None, stat="rushing_yards", pos="RB", line=50.4, proj=50.4),
                             leg("b", None, game="g2", stat="rushing_yards", pos="RB", line=50.4, proj=50.4)],
                            "prizepicks", "power")
        self.assertEqual(r["verdict"], M.WEAK)
        self.assertLess(r["ev_per_unit"], 0)

    def test_dnp_voids_and_reverts(self):
        self.assertEqual(M.payout("prizepicks", "power", 2, 2), 3.0)
        self.assertEqual(M.payout("prizepicks", "power", 1, 1), 1.0)            # 2-pick with a DNP: refund
        self.assertEqual(M.payout("prizepicks", "power", 3, 3), 5.0)            # 4-pick with a DNP plays as a 3-pick
        self.assertEqual(M.payout("prizepicks", "flex", 3, 2), 1.25)
        p = M.leg_probs(dict(sport="nfl", stat="receptions", side="over", line=4.5, proj=5, sd=2, pos="WR",
                             status="questionable"))
        self.assertGreater(p["void"], 0.3)
        self.assertAlmostEqual(p["win"] + p["lose"] + p["void"], 1.0)

    def test_whole_number_line_has_push_probability(self):
        p = M.leg_probs(dict(sport="nfl", stat="receptions", side="over", line=5.0, proj=5, sd=2, pos="WR"))
        self.assertGreater(p["p_push"], 0.05)
        q = M.leg_probs(dict(sport="nfl", stat="receptions", side="over", line=5.5, proj=5, sd=2, pos="WR"))
        self.assertEqual(q["p_push"], 0.0)

    def test_correlation_changes_all_or_nothing_slips(self):
        ind = [leg("qb", 0.6, game="g1", stat="passing_yards", pos="QB"), leg("wr", 0.6, game="g2")]
        cor = [leg("qb", 0.6, game="g1", stat="passing_yards", pos="QB"), leg("wr", 0.6, game="g1")]
        a = M.evaluate_slip(ind, "prizepicks", "power")
        b = M.evaluate_slip(cor, "prizepicks", "power")
        self.assertTrue(b["method"].startswith("monte carlo"))
        self.assertGreater(b["ev_per_unit"], a["ev_per_unit"] + 0.03)            # positively correlated legs hit together
        self.assertAlmostEqual(M.leg_rho(cor[0], cor[1]), M.RHO["qb_and_own_receiver"])
        same = [leg("w1", 0.6), leg("w2", 0.6)]
        self.assertAlmostEqual(M.leg_rho(*same), M.RHO["same_team_same_group"])

    def test_stake_is_capped(self):
        r = M.evaluate_slip([leg("a", 0.9, game="g1"), leg("b", 0.9, game="g2")], "underdog", "power")
        self.assertLessEqual(r["reference_stake_frac"], 0.02 + 1e-9)
        self.assertGreater(r["ev_per_unit"], 1.0)


class Kalshi(unittest.TestCase):
    BOOK = dict(yes_bids=[(0.55, 200), (0.54, 500)], yes_asks=[(0.57, 100), (0.58, 400)])

    def test_fee_formula_rounds_up_to_cent(self):
        self.assertEqual(M.kalshi_fee(0.5, 100), 1.75)                          # 0.07*100*0.25
        self.assertEqual(M.kalshi_fee(0.5, 1), 0.02)                            # 0.0175 -> 0.02
        self.assertEqual(M.kalshi_fee(0.5, 100, maker=True), 0.44)

    def test_walk_book_slippage_and_ev_net_of_fees(self):
        r = M.evaluate_kalshi(0.66, self.BOOK, 300, side="yes")
        b = r["best"]
        self.assertEqual(b["contracts_filled"], 300)
        self.assertAlmostEqual(b["avg_price"], (100 * 0.57 + 200 * 0.58) / 300, places=4)
        self.assertGreater(b["slippage"], 0)
        self.assertAlmostEqual(b["ev_per_contract"], round(0.66 - b["cost_per_contract"], 4))
        self.assertEqual((r["verdict"], r["confidence"]), (M.CLEARS, G.RESEARCH_ONLY))   # math clears; no track record

    def test_small_edge_eaten_by_fees_is_no_bet(self):
        r = M.evaluate_kalshi(0.58, self.BOOK, 50, side="yes")
        self.assertEqual(r["verdict"], M.WEAK)
        self.assertLess(r["best"]["ev_per_contract"], 0)

    def test_no_side_priced_off_yes_bids(self):
        r = M.evaluate_kalshi(0.35, self.BOOK, 100, side="no")
        self.assertAlmostEqual(r["best"]["avg_price"], 0.45)

    def test_wide_spread_and_thin_book_refused(self):
        wide = dict(yes_bids=[(0.40, 500)], yes_asks=[(0.50, 500)])
        w = M.evaluate_kalshi(0.7, wide, 10)
        self.assertEqual(w["verdict"], M.ILLIQUID)
        self.assertIn("spread", w["why"][0])
        thin = dict(yes_bids=[(0.55, 5)], yes_asks=[(0.56, 5)])
        r = M.evaluate_kalshi(0.8, thin, 100, side="yes")
        self.assertEqual(r["verdict"], M.ILLIQUID)
        self.assertTrue(any("thin" in b for b in r["why"]))

    def test_confidence_and_missing_data(self):
        r = M.evaluate_kalshi(0.70, self.BOOK, 100, side="yes", gate=QU, evidence=GOOD_EVIDENCE)
        self.assertEqual((r["verdict"], r["confidence"]), (M.CLEARS, G.QUALIFIED))
        self.assertLessEqual(r["reference_stake_frac"], 0.02)
        r = M.evaluate_kalshi(0.70, self.BOOK, 100, side="yes", gate=dict(tier=G.NO_BET, reasons=["qb missing"], flags=[]))
        self.assertEqual(r["verdict"], M.MISSING)


if __name__ == "__main__":
    unittest.main()
