// Picks Engine offline cache: always try the network first, fall back to the last good copy.
// Logos and the font never change: use the saved copy first.
const C = "pe-v2", KEEP = ["/", "/picks.json", "/live.json", "/manifest.json", "/icon-192.png"];
self.addEventListener("install", e => self.skipWaiting());
self.addEventListener("activate", e => e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== C).map(k => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener("fetch", e => {
  const r = e.request, u = new URL(r.url);
  if (r.method !== "GET" || u.origin !== location.origin) return;
  if (/^\/(logos|fonts)\//.test(u.pathname)) {
    e.respondWith(caches.open(C).then(c => c.match(u.pathname).then(m => m || fetch(r).then(res => {
      if (res.ok && !res.redirected) c.put(u.pathname, res.clone());
      return res;
    }))));
    return;
  }
  const key = r.mode === "navigate" ? "/" : u.pathname;
  if (!KEEP.includes(key)) return;
  e.respondWith(fetch(r).then(res => {
    if (res.ok && !res.redirected) { const cp = res.clone(); caches.open(C).then(c => c.put(key, cp)); }
    return res;
  }).catch(() => caches.open(C).then(c => c.match(key)).then(m => m || Response.error())));
});
