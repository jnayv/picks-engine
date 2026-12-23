import csv, os, sqlite3, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import propline as PL
import sharp_check as SC


class SharpCheck(unittest.TestCase):
    def test_under_kept_only_when_sharp_agrees(self):
        d = tempfile.mkdtemp(); db = os.path.join(d, "s.db"); c = sqlite3.connect(db); c.executescript(PL.SCHEMA)
        c.execute("INSERT INTO captures(observed_utc,pl_event_id) VALUES('2026-12-06T16:00:00Z','x')")
        for player, o, u in (("A One", 120, -150), ("B Two", -150, 120)):     # A: sharp favours under; B: over
            c.execute("INSERT INTO sharp_lines VALUES(1,'2026-12-06T16:00:00Z','2026_14_X_Y','2026-12-06T18:00:00Z','pinnacle',?,?,"
                      "'receiving_yards',50.5,?,?,NULL,NULL,NULL)", (player, PL.key(player), o, u))
        c.commit()
        inp = os.path.join(d, "in.csv")
        with open(inp, "w", newline="") as f:
            w = csv.writer(f); w.writerow(["game_id", "player", "stat", "line", "p_over"])
            w.writerow(["2026_14_X_Y", "A One", "receiving_yards", "50.5", "0.3"])
            w.writerow(["2026_14_X_Y", "B Two", "receiving_yards", "50.5", "0.3"])
            w.writerow(["2026_14_X_Y", "C Three", "receiving_yards", "50.5", "0.3"])
            w.writerow(["2026_14_X_Y", "D Four", "receiving_yards", "50.5", "0.7"])
        out = os.path.join(d, "out.csv")
        SC.PAUSE_UNDERS = False
        self.assertEqual(SC.annotate(db, inp, out)["unders_removed"], 2)
        lean = {r["player"]: r["final_lean"] for r in csv.DictReader(open(out))}
        self.assertEqual(lean["A One"], "under")
        self.assertTrue(lean["B Two"].startswith("none"))
        self.assertTrue(lean["C Three"].startswith("none"))
        self.assertEqual(lean["D Four"], "over")

    def test_unders_paused(self):
        d = tempfile.mkdtemp(); inp = os.path.join(d, "in.csv"); out = os.path.join(d, "out.csv")
        with open(inp, "w", newline="") as f:
            w = csv.writer(f); w.writerow(["game_id", "player", "stat", "line", "p_over"])
            w.writerow(["g", "U", "receiving_yards", "50.5", "0.3"]); w.writerow(["g", "O", "receiving_yards", "50.5", "0.7"])
        SC.PAUSE_UNDERS = True
        SC.annotate(os.path.join(d, "none.db"), inp, out)
        r = {x["player"]: x for x in csv.DictReader(open(out))}
        self.assertEqual(r["U"]["final_lean"], "none (unders paused)"); self.assertEqual(r["U"]["shadow_under"], "blocked")
        self.assertEqual(r["O"]["final_lean"], "over"); self.assertEqual(r["O"]["shadow_under"], "")

    def test_honest_odds_column(self):
        import json
        d = tempfile.mkdtemp(); inp = os.path.join(d, "in.csv"); out = os.path.join(d, "out.csv")
        with open(inp, "w", newline="") as f:
            w = csv.writer(f); w.writerow(["game_id", "player", "stat", "line", "p_over"])
            w.writerow(["g", "O", "receiving_yards", "50.5", "0.8"])
        SC.annotate(os.path.join(d, "none.db"), inp, out, recalib_dir=d)          # no fit file -> blank
        self.assertEqual(next(csv.DictReader(open(out)))["p_over_honest"], "")
        json.dump({"report": {"nfl_prop": {"latest_fit": {"a": 0.2, "b": 0.25, "n_fit": 150}}}}, open(os.path.join(d, "recalib_20261201T0000Z.json"), "w"))
        SC.annotate(os.path.join(d, "none.db"), inp, out, recalib_dir=d)          # fit too small -> blank
        self.assertEqual(next(csv.DictReader(open(out)))["p_over_honest"], "")
        json.dump({"report": {"nfl_prop": {"latest_fit": {"a": 0.2, "b": 0.25, "n_fit": 621}}}}, open(os.path.join(d, "recalib_20261215T0000Z.json"), "w"))
        SC.annotate(os.path.join(d, "none.db"), inp, out, recalib_dir=d)
        ph = float(next(csv.DictReader(open(out)))["p_over_honest"])
        self.assertAlmostEqual(ph, SC.apply_fit((0.2, 0.25), 0.8), places=4)
        self.assertTrue(0.5 < ph < 0.8)                                            # pulled toward 50%

    def test_sharp_plus_a_adopted(self):
        import json
        d = tempfile.mkdtemp(); db = os.path.join(d, "s.db"); c = sqlite3.connect(db); c.executescript(PL.SCHEMA)
        c.execute("INSERT INTO captures(observed_utc,pl_event_id) VALUES('2026-12-27T16:00:00Z','x')")
        for player, o, u in (("A One", -110, -110), ("B Two", 120, -150)):     # A: 50/50 sharp; B: sharp favours under
            c.execute("INSERT INTO sharp_lines VALUES(1,'2026-12-27T16:00:00Z','2026_17_X_Y','2026-12-27T18:00:00Z','pinnacle',?,?,"
                      "'receiving_yards',50.5,?,?,NULL,NULL,NULL)", (player, PL.key(player), o, u))
        c.commit()
        inp = os.path.join(d, "in.csv"); out = os.path.join(d, "out.csv")
        with open(inp, "w", newline="") as f:
            w = csv.writer(f); w.writerow(["game_id", "player", "stat", "line", "p_over", "status"])
            w.writerow(["2026_17_X_Y", "A One", "receiving_yards", "50.5", "0.3", ""])          # model under, sharp 50/50
            w.writerow(["2026_17_X_Y", "B Two", "receiving_yards", "50.5", "0.7", ""])          # model over, sharp under
            w.writerow(["2026_17_X_Y", "C Three", "receiving_yards", "50.5", "0.7", ""])        # no sharp price
        json.dump({"weights_by_week": {"2026_15": [0.25, 0.0, 0.2], "2026_16": [0.0, 0.0, 0.0]}},
                  open(os.path.join(d, "sharp_plus_20261222T1043Z.json"), "w"))
        SC.PAUSE_UNDERS = True
        SC.annotate(db, inp, out, recalib_dir=d, now="2026-12-27T16:30:00Z")
        r = {x["player"]: x for x in csv.DictReader(open(out))}
        pa = float(r["A One"]["p_over_a"])
        self.assertAlmostEqual(pa, 1 / (1 + __import__("math").exp(-(0.25 * __import__("math").log(0.3 / 0.7)))), places=3)
        self.assertEqual(r["A One"]["final_lean"], "none (A says under)")       # weights use latest non-zero week
        self.assertEqual(r["A One"]["shadow_under"], "blocked")                 # under tracking unchanged
        self.assertEqual(r["B Two"]["sharp_plus"], "1"); self.assertEqual(r["B Two"]["final_lean"], "none (A says under)")
        self.assertEqual(r["C Three"]["sharp_plus"], ""); self.assertEqual(r["C Three"]["final_lean"], "over")
