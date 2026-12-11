#!/usr/bin/env python3
"""Map the cron line that fired (github.event.schedule) to the tasks it runs. Times are UTC, set for US Eastern
STANDARD time (Nov-Mar). One table, so every job has exactly one owner and one time.
usage: python3 ci/slots.py "<cron>"   -> prints space-separated task names"""
import sys
SLOTS = {
    # 2026-12-11: GitHub starts scheduled runs 1-2 h late, so the morning run is queued at 5:04 AM ET to land by ~7 AM; 7:04 is a safety catch-up
    "4 10 * * *":               "daily prelim",     # 5:04 AM ET: grade everything + NFL game-day picks/props + early NBA preliminary picks + site (james: new day shows in the morning)
    "4 12 * * *":               "catchup",          # 7:04 AM ET: safety catch-up (grades anything still open, refreshes the site)
    "37 13 * * *":              "nba prelim",       # 8:37 AM ET: NBA results/grades + morning preliminary picks
    "52 13 * * *":              "catchup",          # 8:52 AM ET: late NBA results backfill
    "37 22 * * *":              "nba",              # 5:37 PM ET: final NBA picks (1 credit, NBA budget)
    "47 23 * * *":              "nba_close",        # 6:47 PM ET: NBA closing moneylines
    "40 16,19,23 * * 0,5,6":    "sharp",            # Fri-Sun pre-kickoff PropLine pulls (free)
    "40 23 * * 1,4":            "sharp",            # Mon/Thu evening pull
    "25 17,20 * * 0,5,6":       "sharp nfl_close",  # 12:25 / 3:25 PM ET: closing prop lines for 1 PM / 4 PM kickoffs
    "45 17,20 * * 0,5,6":       "nfl_close",        # retry 20 min later (free if already captured)
    "30 0 * * 0,1,2,5,6":       "sharp nfl_close",  # 7:30 PM ET: night games (Thu/Fri/Sat/Sun/Mon)
    "50 0 * * 0,1,2,5,6":       "nfl_close",        # retry
    "15 15 * * 0,1,4,5,6":      "research_log",     # 10:15 AM ET: log research picks (uses today's news check if present)
}
if __name__ == "__main__":
    print(SLOTS.get(" ".join(sys.argv[1].split()), "catchup") if len(sys.argv) > 1 and sys.argv[1] else "catchup")
