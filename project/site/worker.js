// Private Picks Engine site: password login, then serves the page plus picks/live data from KV.
import { liveJson } from "./espn.js";
const COOKIE = "pe_session", DAYS = 30;
const enc = new TextEncoder();
async function sign(secret, msg) {
  const key = await crypto.subtle.importKey("raw", enc.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sig = await crypto.subtle.sign("HMAC", key, enc.encode(msg));
  return btoa(String.fromCharCode(...new Uint8Array(sig))).replace(/[+/=]/g, c => ({ "+": "-", "/": "_", "=": "" }[c]));
}
function eq(a, b) { if (a.length !== b.length) return false; let r = 0; for (let i = 0; i < a.length; i++) r |= a.charCodeAt(i) ^ b.charCodeAt(i); return r === 0; }
async function authed(req, env) {
  const m = (req.headers.get("Cookie") || "").match(new RegExp(COOKIE + "=([^;]+)"));
  if (!m) return false;
  const [exp, sig] = decodeURIComponent(m[1]).split(".");
  if (!exp || !sig || Date.now() > +exp) return false;
  return eq(sig, await sign(env.SITE_SECRET, "ok." + exp));
}
const loginPage = (err) => new Response(`<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Picks Engine</title>
<style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:radial-gradient(900px 500px at 70% -10%,#1a1626,transparent 60%),#050507;color:#ecebf3;font:16px Inter,system-ui,sans-serif}
form{width:min(340px,90vw);padding:28px;background:#0e0e13;border:1px solid #25252f;clip-path:polygon(14px 0,100% 0,100% calc(100% - 14px),calc(100% - 14px) 100%,0 100%,0 14px)}
h1{margin:0 0 6px;font-size:26px;background:linear-gradient(135deg,#fff,#c9b8ff 45%,#9db4ff);-webkit-background-clip:text;background-clip:text;color:transparent}
p{margin:0 0 18px;color:#8d8b9c;font-size:14px}input{width:100%;box-sizing:border-box;padding:12px;font-size:16px;background:#08080b;color:#fff;border:1px solid #33333f;margin-bottom:12px}
button{width:100%;padding:12px;font-weight:700;border:0;background:linear-gradient(90deg,#c9b8ff,#9db4ff);color:#08080b;cursor:pointer}.e{color:#ff4d5e}</style></head>
<body><form method="post" action="/login"><h1>Picks Engine</h1><p class="${err ? "e" : ""}">${err ? "Wrong password. Try again." : "Private. Enter your password."}</p>
<input type="password" name="password" autocomplete="current-password" autofocus required aria-label="Password"><button>Enter</button></form></body></html>`,
  { status: err ? 401 : 200, headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" } });

export default {
  async fetch(req, env, ctx) {
    const url = new URL(req.url);
    if (url.pathname === "/login") {
      if (req.method === "POST") {
        const pw = String((await req.formData()).get("password") || "");
        if (env.SITE_PASSWORD && eq(pw, env.SITE_PASSWORD)) {
          const exp = Date.now() + DAYS * 864e5, sig = await sign(env.SITE_SECRET, "ok." + exp);
          return new Response(null, { status: 303, headers: { Location: "/", "Set-Cookie": `${COOKIE}=${encodeURIComponent(exp + "." + sig)}; Path=/; Max-Age=${DAYS * 86400}; HttpOnly; Secure; SameSite=Lax` } });
        }
        await new Promise(r => setTimeout(r, 800));
        return loginPage(true);
      }
      return loginPage(false);
    }
    if (url.pathname === "/logout") return new Response(null, { status: 303, headers: { Location: "/login", "Set-Cookie": `${COOKIE}=; Path=/; Max-Age=0` } });
    if (!(await authed(req, env))) return Response.redirect(url.origin + "/login", 302);
    if (url.pathname === "/api/slips") {
      if (req.method === "PUT") {
        const body = await req.text();
        if (body.length > 200000) return new Response("too large", { status: 413 });
        let v; try { v = JSON.parse(body); } catch { return new Response("bad json", { status: 400 }); }
        if (!Array.isArray(v)) return new Response("bad json", { status: 400 });
        await env.PICKS.put("slips", JSON.stringify(v));
        return new Response("ok", { headers: { "cache-control": "no-store" } });
      }
      return new Response((await env.PICKS.get("slips")) || "[]", { headers: { "content-type": "application/json", "cache-control": "no-store" } });
    }
    if (url.pathname === "/live.json") {
      const v = await liveJson(env, ctx);
      if (v) return new Response(v, { headers: { "content-type": "application/json", "cache-control": "no-store" } });
    }
    if (url.pathname === "/picks.json") {
      const v = await env.PICKS.get(url.pathname.slice(1));
      if (v) return new Response(v, { headers: { "content-type": "application/json", "cache-control": "no-store" } });
    }
    const res = await env.ASSETS.fetch(req);
    const h = new Headers(res.headers); h.set("cache-control", "no-store"); h.set("X-Robots-Tag", "noindex");
    return new Response(res.body, { status: res.status, headers: h });
  }
};
