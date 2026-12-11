// Live scores for today's picks from ESPN's public scoreboard (free, fetched by the Worker, cached ~20 s).
// Same live.json shape as visual/live.py. Prop stats and score history are carried over from the KV live.json.
const ESPN = { NBA: "basketball/nba", NFL: "football/nfl" };
const NFL_FIX = { LAR: "LA", WSH: "WAS" };  // picks use LA / WAS for the Rams and Commanders
const KINDS = ["game", "research", "prop"];

export function sportsDay(now = Date.now()) {  // sports day runs to 5 AM ET so late games are not dropped at midnight
  return new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date(now - 5 * 3600e3));
}
export function frac(sport, period, clock, status) {
  if (status === "final") return 1;
  if (!period) return 0;
  const P = String(period).toUpperCase();
  if (P === "HALF" || P === "HT") return 0.5;
  const q = { Q1: 1, Q2: 2, Q3: 3, Q4: 4, OT: 5 }[P] || 0;
  if (!q) return 0;
  if (q > 4) return 1;
  const qlen = sport === "NFL" ? 15 : 12;
  let left = qlen / 2;
  const m = /^(\d+):(\d+)/.exec(clock || "");
  if (m) left = +m[1] + +m[2] / 60; else if (/^\d+(\.\d+)?$/.test(clock || "")) left = +clock / 60;
  return Math.min(1, ((q - 1) * qlen + (qlen - left)) / (4 * qlen));
}
const abbr = (sp, a) => (sp === "NFL" ? NFL_FIX[a] || a : a);

export function toGame(sp, ev, rel) {
  const c = (ev.competitions || [])[0] || {}, st = (ev.status || c.status || {}), ty = st.type || {};
  const side = w => (c.competitors || []).find(t => t.homeAway === w) || {};
  const A = side("away"), H = side("home");
  const a = abbr(sp, (A.team || {}).abbreviation), h = abbr(sp, (H.team || {}).abbreviation);
  const status = ty.state === "in" ? "in_progress" : ty.state === "post" ? (ty.completed === false ? "postponed" : "final") : "upcoming";
  const half = /HALFTIME/.test(ty.name || "");
  const period = status === "in_progress" ? (half ? "HALF" : st.period > 4 ? "OT" : "Q" + st.period) : null;
  const clock = status === "in_progress" && !half ? st.displayClock || null : null;
  const num = s => (status === "upcoming" || s === undefined || s === "" ? null : Number(s));
  const sit = c.situation || {};
  return {
    id: "espn-" + ev.id, sport: sp, matchup: `${a} @ ${h}`, away: a, home: h,
    away_name: (A.team || {}).displayName || null, home_name: (H.team || {}).displayName || null,
    away_score: num(A.score), home_score: num(H.score), status, period, clock,
    situation: sit.downDistanceText || null, last_play: (sit.lastPlay || {}).text || null, start: ev.date || null,
    frac: Math.round(frac(sp, period, clock, status) * 1000) / 1000,
    away_logo: (A.team || {}).logo || null, home_logo: (H.team || {}).logo || null, picks: rel.map(p => p.id),
  };
}

// Live prop stats from ESPN's free game summary (box score). 2026-12-08: replaces the PropLine loop that needed Claude.
const STATKEY = {  // pick text stat -> [ESPN stat group, key, label]
  "passing yards": ["passing", "passingYards", "YDS"], "completions": ["passing", "completions", "C/ATT", 0],
  "passing attempts": ["passing", "passingAttempts", "C/ATT", 1], "passing tds": ["passing", "passingTouchdowns", "TD"],
  "rushing yards": ["rushing", "rushingYards", "YDS"], "rushing attempts": ["rushing", "rushingAttempts", "CAR"],
  "receiving yards": ["receiving", "receivingYards", "YDS"], "receptions": ["receiving", "receptions", "REC"],
  "points": [null, "points", "PTS"], "rebounds": [null, "rebounds", "REB"], "assists": [null, "assists", "AST"],
  "threes": [null, "threePointFieldGoalsMade", "3PT", 0], "steals": [null, "steals", "STL"], "blocks": [null, "blocks", "BLK"],
};
const nk = s => String(s || "").toLowerCase().replace(/\b(jr|sr|ii|iii|iv)\b\.?/g, "").replace(/[^a-z]/g, "");
export function boxIndex(summary) {  // {nameKey: {group: {key|label: value}}}
  const out = {};
  for (const team of ((summary || {}).boxscore || {}).players || []) {
    for (const grp of team.statistics || []) {
      const g = String(grp.name || "all").toLowerCase(), keys = grp.keys || [], labels = grp.labels || [];
      for (const a of grp.athletes || []) {
        const k = nk((a.athlete || {}).displayName); if (!k || !(a.stats || []).length) continue;
        const row = (out[k] = out[k] || {})[g] = {};
        (a.stats || []).forEach((v, i) => {
          for (const name of [keys[i], labels[i]]) {
            if (!name) continue;
            for (const [j, part] of String(name).split(/[\/-]/).entries()) {
              const vs = String(v).split(/[\/-]/); if (row[part] === undefined) row[part] = vs.length > 1 ? vs[j] : v;
            }
            row[name] = v;
          }
        });
      }
    }
  }
  return out;
}
export function statValue(idx, player, stat) {
  const m = STATKEY[String(stat || "").toLowerCase()], who = idx[nk(player)];
  if (!m || !who) return null;
  const groups = m[0] ? [m[0]] : Object.keys(who);
  for (const g of groups) {
    const row = who[g]; if (!row) continue;
    let v = row[m[1]]; if (v === undefined && m.length > 3) v = String(row[m[2]] || "").split(/[\/-]/)[m[3]];
    if (v === undefined) v = row[m[2]];
    const n = Number(v); if (v !== undefined && v !== "" && Number.isFinite(n)) return n;
  }
  return null;
}
const PICKRE = /^(.*?)\s(over|under)\s([\d.]+)\s(.*)$/i;

// Build live.json from picks + ESPN scoreboards. base = the current KV live.json (props, hist carried over).
export async function buildLive(picks, base, fetchJson, now = Date.now()) {
  // 2026-12-11: until today's picks are posted, keep last night's slate (finals + box scores = unofficial results on the site)
  let day = sportsDay(now);
  if (!picks.some(p => p.date === day && KINDS.includes(p.kind) && ESPN[p.sport])) {
    const y = sportsDay(now - 24 * 3600e3);
    if (picks.some(p => p.date === y && KINDS.includes(p.kind) && ESPN[p.sport])) day = y;
  }
  const ymd = day.replace(/-/g, "");
  const mine = picks.filter(p => p.date === day && KINDS.includes(p.kind) && ESPN[p.sport]);
  const prev = {};
  for (const g of (base && base.games) || []) prev[g.sport + "|" + g.matchup + "|" + (g.picks || []).join(",")] = g;
  const games = [], fresh = [];
  for (const sp of [...new Set(mine.map(p => p.sport))].sort()) {
    const sb = await fetchJson(`https://site.api.espn.com/apis/site/v2/sports/${ESPN[sp]}/scoreboard?dates=${ymd}`);
    for (const ev of sb.events || []) {
      const g0 = toGame(sp, ev, []);
      const rel = mine.filter(p => p.sport === sp && p.matchup === g0.matchup);
      if (!rel.length) continue;
      const g = toGame(sp, ev, rel);
      const old = prev[sp + "|" + g.matchup + "|" + g.picks.join(",")];
      const hist = (old && old.hist) ? old.hist.slice() : [];
      if ((g.status === "in_progress" || g.status === "final") && g.away_score !== null) {
        const pt = [g.frac, g.away_score, g.home_score], last = hist[hist.length - 1];
        if (!last || last.join() !== pt.join()) hist.push(pt);
      }
      g.hist = hist.slice(-400);
      games.push(g);
      const pr = rel.filter(p => p.kind === "prop" || p.kind === "research");
      if (pr.length && (g.status === "in_progress" || g.status === "final")) {
        try {
          const idx = boxIndex(await fetchJson(`https://site.api.espn.com/apis/site/v2/sports/${ESPN[sp]}/summary?event=${ev.id}`));
          for (const p of pr) {
            const m = PICKRE.exec(p.pick || ""); if (!m) continue;
            const cur = statValue(idx, m[1], m[4]);
            if (cur === null && !Object.keys(idx).length) continue;   // box score not out yet: keep the saved value
            fresh.push({ pick: p.id, player: m[1], side: m[2].toLowerCase(), line: +m[3], stat: m[4].toLowerCase().replace(/ /g, "_"),
                         label: m[4], current: cur === null ? 0 : cur, game: g.id, frac: g.frac, status: g.status, kind: p.kind });
          }
        } catch (e) { /* summary failed: saved prop values stay */ }
      }
    }
  }
  const ids = new Set(mine.map(p => p.id));
  const got = new Set(fresh.map(p => p.pick));
  const props = fresh.concat(((base && base.props) || []).filter(p => ids.has(p.pick) && !got.has(p.pick)));
  return { updated: new Date(now).toISOString().replace(/\.\d+Z$/, "+00:00"), source: "ESPN", games, props };
}

// Worker entry: cached ~20 s at the edge; saves to KV at most every 2 min while a game is live (keeps the history line).
export async function liveJson(env, ctx) {
  const cache = caches.default, key = new Request("https://pe.internal/live-espn");
  const hit = await cache.match(key);
  if (hit) return hit.text();
  const baseTxt = await env.PICKS.get("live.json");
  let base = null; try { base = JSON.parse(baseTxt || "null"); } catch {}
  try {
    const picks = JSON.parse((await env.PICKS.get("picks.json")) || '{"picks":[]}').picks || [];
    const fetchJson = async u => {
      const r = await fetch(u, { headers: { "User-Agent": "Mozilla/5.0 (picks-engine)", Accept: "application/json" }, cf: { cacheTtl: 15 } });
      if (!r.ok) throw new Error("ESPN " + r.status);
      return r.json();
    };
    const out = await buildLive(picks, base, fetchJson);
    if (!out.games.length && base && base.games && base.games.length && sportsDay(Date.parse(base.updated) || 0) === sportsDay()) throw new Error("ESPN had no pick games");
    const txt = JSON.stringify(out);
    const age = base ? Date.now() - (Date.parse(base.updated) || 0) : 1e9;
    const sig = o => JSON.stringify([(o.games || []).map(g => [g.status, g.away_score, g.home_score]), (o.props || []).map(p => [p.pick, p.current])]);
    const changed = !base || sig(out) !== sig(base);
    if (changed && age > 115e3) ctx.waitUntil(env.PICKS.put("live.json", txt));
    ctx.waitUntil(cache.put(key, new Response(txt, { headers: { "cache-control": "max-age=20" } })));
    return txt;
  } catch (e) {
    return baseTxt;  // ESPN unreachable: fall back to the last saved live.json
  }
}
