// Files' service worker (0.52.0, scope /files/): makes Files installable on its own and shows a friendly page when
// @@HOST@@ is unreachable. Like Claude Control's, it caches nothing live: the page, the API and every file always
// come from the network, so Files never shows a stale list as current.
const CACHE = 'claude-files-v2';
const OFFLINE = '/files/offline';
self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.put(OFFLINE, new Response(
    '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">' +
    '<title>Files · offline</title><style>body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;' +
    'background:#0b0e16;color:#eef0f6;font:15px/1.5 system-ui,sans-serif;text-align:center;padding:24px}p{color:#bcc2d3}' +
    'button{font:600 15px system-ui;padding:10px 22px;border-radius:999px;border:0;background:#7aaeff;color:#08101e}</style></head>' +
    '<body><main><h1>@@Host@@ is not reachable</h1><p>Files lives on @@HOST@@. Check Tailscale is on, and that @@HOST@@ is switched on.</p>' +
    '<button onclick="location.reload()">Try again</button></main></body></html>',
    { headers: { 'Content-Type': 'text/html; charset=utf-8' } }))));
  self.skipWaiting();
});
self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k.startsWith('claude-files-') && k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener('fetch', (e) => {
  if (e.request.mode !== 'navigate') return;
  e.respondWith(fetch(e.request).catch(() => caches.match(OFFLINE)));
});
