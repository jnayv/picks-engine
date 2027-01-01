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
<style>*{box-sizing:border-box}body{margin:0;min-height:100vh;display:grid;place-items:center;background:radial-gradient(60% 50% at 82% 0,#fff,transparent),radial-gradient(120% 42% at 20% 112%,#6fd043 0 60%,transparent 60.4%),radial-gradient(120% 40% at 90% 112%,#27a53a 0 60%,transparent 60.4%),linear-gradient(#4fc0fb,#c9f1ff 70%,#effcff);color:#08294a;font:16px Inter,-apple-system,"Segoe UI",system-ui,sans-serif;color-scheme:light}
form{width:min(380px,90vw);padding:30px;border-radius:26px;background:linear-gradient(#fffffff2,#ffffffc7 30%,#def7ffe0);box-shadow:inset 0 0 0 1.5px #fff,0 24px 50px -14px #06528c80}h1{margin:0 0 6px;font-size:34px;letter-spacing:-.03em}p{margin:0 0 22px;color:#305877}
input,button{width:100%;height:50px;border:0;font:inherit}input{padding:0 16px;border-radius:14px;background:#fff;color:#08294a;margin-bottom:12px;box-shadow:inset 0 1px 3px #084c8247}input:focus{outline:2px solid #0066c0}
button{border-radius:99px;background:linear-gradient(#58cdfb,#1795e4 49%,#0677cd 50%,#0f96e2 82%,#55d6ff);color:#fff;text-shadow:0 1px 2px #00326ea6;box-shadow:inset 0 1.5px 0 #ffffffe6,0 8px 18px -5px #006ec8a6;font-weight:600;cursor:pointer}button:active{transform:scale(.98)}.e{color:#cc271f}</style></head>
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
    const h = new Headers(res.headers); h.set("cache-control", res.ok && /^\/(logos|fonts)\//.test(url.pathname) ? "private, max-age=2592000" : "no-store"); // logos and the font never change, so the browser keeps them
     h.set("X-Robots-Tag", "noindex");
    return new Response(res.body, { status: res.status, headers: h });
  }
};
