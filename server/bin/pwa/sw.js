// Claude Control's service worker: makes the board installable and shows a friendly page when @@HOST@@ is
// unreachable. It deliberately caches nothing live: the board, its stream (/events), the API and terminals
// (/term) always come from the network, so an installed app never shows stale state as current.
const CACHE = 'claude-control-v5';
const OFFLINE = '/pwa/offline.html';
self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll([OFFLINE, '/pwa/icon-192.png'])));
  self.skipWaiting();
});
self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener('fetch', (e) => {
  if (e.request.mode !== 'navigate') return;          // only page loads; everything else goes straight through
  e.respondWith(fetch(e.request).catch(() => caches.match(OFFLINE)));
});

// A session needs the owner: the board's server sends an encrypted push; this shows it as Claude Control's own
// notification (its name and mark, not the browser's), even when the app is closed. Tapping it opens that
// session's page, reusing an open window when there is one.
self.addEventListener('push', (e) => {
  let m = {};
  try { m = e.data ? e.data.json() : {}; } catch (x) { m = { body: e.data && e.data.text() }; }
  if (m.close) {  // the session got its answer: the alert is no longer needed
    e.waitUntil(self.registration.getNotifications({ tag: m.close }).then((ns) => ns.forEach((n) => n.close())));
    return;
  }
  e.waitUntil(self.registration.showNotification(m.title || 'Claude Control', {
    body: m.body || 'A session needs you', icon: '/pwa/icon-192.png', badge: '/pwa/badge-96.png',
    tag: m.tag || 'claude-control', renotify: true, timestamp: m.ts || Date.now(),
    vibrate: [120, 60, 120], data: { url: m.url || '/' },
  }));
});
self.addEventListener('notificationclick', (e) => {
  e.notification.close();
  const url = new URL((e.notification.data && e.notification.data.url) || '/', self.location.origin).href;
  // a shared file (/s/<id>): open it in a window of its own, so the board behind it stays where it was
  if (new URL(url).pathname.startsWith('/s/')) { e.waitUntil(self.clients.openWindow(url)); return; }
  // Files (0.52.0, /files/…): reuse a Files window when one is open, else open Files on its own; the board stays put
  if (new URL(url).pathname.startsWith('/files/')) {
    e.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((cs) => {
      for (const c of cs) { if (new URL(c.url).pathname.startsWith('/files/') && 'focus' in c) return c.navigate(url).then((w) => (w || c).focus()).catch(() => c.focus()); }
      return self.clients.openWindow(url);
    }));
    return;
  }
  e.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((cs) => {
    for (const c of cs) { if ('focus' in c) return c.navigate(url).then((w) => (w || c).focus()).catch(() => c.focus()); }
    return self.clients.openWindow(url);
  }));
});
