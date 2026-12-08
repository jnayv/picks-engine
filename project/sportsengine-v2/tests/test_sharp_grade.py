import os, sqlite3, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import propline as PL
import sharp_grade as SG


def db(rows):
    d = tempfile.mkdtemp(); p = os.path.join(d, "s.db"); c = sqlite3.connect(p); c.executescript(PL.SCHEMA)
    for r in rows:
        c.execute("INSERT INTO captures(observed_utc,pl_event_id) VALUES(?, 'x')", (r[0],))
        c.execute("INSERT INTO sharp_lines VALUES(1,?,?,?,?,?,?,?,?,?,?,NULL,?,?)",
                  (r[0], "2026_13_KC_LA", "2026-12-04T01:15:00Z", r[1], "Joe A", "joe a", "rushing_yards", r[2], r[3], r[4], 1.0, 1.0))
    c.commit(); return p, d


class SharpGrade(unittest.TestCase):
    def stats(self, d, val):
        os.makedirs(os.path.join(d, "st"), exist_ok=True)
        with open(os.path.join(d, "st", "stats_player_week_2026.csv"), "w") as f:
            f.write("game_id,player_display_name,passing_yards,rushing_yards,receiving_yards,receptions\n")
            f.write(f"2026_13_KC_LA,Joe A,0,{val},0,0\n")
        return os.path.join(d, "st")

    def test_pick_at_first_clearing_capture_and_graded(self):
        p, d = db([("2026-12-03T20:00:00Z", "prizepicks", 10.5, None, None),
                   ("2026-12-03T20:00:00Z", "pinnacle", 10.5, -150, 120),      # over ~59% -> clears flex
                   ("2026-12-03T23:00:00Z", "pinnacle", 10.5, -110, -110)])    # later move to 50%
        rep = SG.run(p, self.stats(d, 14))
        self.assertEqual(rep["picks_logged"], 1)
        self.assertEqual(rep["graded"], 1)
        self.assertEqual(rep["hit_rate"], 1.0)
        self.assertLess(rep["mean_close_move"], 0)

    def test_no_pick_when_only_later_capture_clears(self):
        p, d = db([("2026-12-03T20:00:00Z", "prizepicks", 10.5, None, None),
                   ("2026-12-03T20:00:00Z", "pinnacle", 10.5, -110, -110),
                   ("2026-12-04T02:00:00Z", "pinnacle", 10.5, -200, 160)])    # after kickoff: ignored
        self.assertEqual(SG.run(p, self.stats(d, 14))["picks_logged"], 0)

    def test_whole_line_never_picked(self):
        p, d = db([("2026-12-03T20:00:00Z", "prizepicks", 10.0, None, None),
                   ("2026-12-03T20:00:00Z", "pinnacle", 10.0, -150, 120)])
        self.assertEqual(SG.run(p, self.stats(d, 14))["picks_logged"], 0)
