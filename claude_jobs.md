# The two small Claude check-ins (optional; everything else runs on GitHub)

Both read files GitHub Actions writes to `handoff/` in the repo, so Claude always sees the latest data without
re-running anything. Neither one runs a GitHub job, logs picks, or touches the databases.

## 1. Game-day news check (Thu, Fri, Sat, Sun, Mon at 9:35 AM ET; about 5-10 tool calls)
Fresh session each run. Prompt:
> Game-day news check for the picks engine (research only, never bets). Keep it short.
> 1) `gh api repos/jnayv/picks-engine/contents/handoff/research_candidates.json -H "Accept: application/vnd.github.raw"`.
>    If its "date" is not today (UTC) or no game in it kicks off after 10:30 AM ET, stop with no reply.
> 2) For the players in each game's "auto" list, do ONE or TWO broad web searches for today's NFL inactives,
>    injuries, role or snap changes and weather.
> 3) Only where the news clearly undercuts an auto pick, choose a replacement from that game's "options"
>    (same rules: pick and runner-up from different teams; never add an under that is not in options) or "skip".
> 4) If you changed anything, write `handoff/research_override.json` = {"date": "<today UTC>", "games": {"<game_id>":
>    [{"player":..,"stat":..,"side":..}, ...] or "skip"}} with `gh api -X PUT repos/jnayv/picks-engine/contents/handoff/research_override.json`
>    (message "news check", content base64, include the current file's sha if it exists). Post one line saying what changed.
>    If nothing changed, write nothing and end with no reply.
GitHub logs the research picks at 10:15 AM ET, using this file when it is from today, otherwise the rule-based picks.

## 2. Weekly review (Tuesday 1:17 PM ET; replaces the current weekly task's prompt)
> Weekly review (open with "Weekly run, Tue 1:17 PM ET"). Read only `handoff/status.md` from jnayv/picks-engine
> (gh api ... -H "Accept: application/vnd.github.raw"). Propose at most 1-2 model changes and at most 1 website
> idea, each with the evidence from that file and a pre-registered test, on one decision card. If nothing is worth
> changing, say so in one line. Do not build anything until james approves; approved changes are made in the repo.
