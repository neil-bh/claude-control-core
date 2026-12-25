/* board_api_client.js: the owner pages' one POST helper, HTML escaper and null-guarded toast. Shipped in board_settings.head_script
   (every owner page, Overview, Files, Secrets, before any other script); a visitor's board never gets it.
   boardApi(path, body, o) -> Promise of the parsed JSON reply with .status set. Options (each caller keeps its old contract):
     throw: true   a reply that is not JSON rejects (the original SyntaxError) instead of resolving {ok:false,status,error}
     err: 'HTTP '  the prefix of that fallback error text (default '@@HOST@@ answered ')
     cache: true   fetch with cache:'no-store' (Files, Secrets)
     plain: true   resolve r.json() untouched: no .status, rejects when not JSON (Conversation Flow) */
(function () {
  window.boardApi = function (p, b, o) {
    o = o || {};
    var init = { method: 'POST', headers: { 'X-Board': '1', 'Content-Type': 'application/json' }, body: JSON.stringify(b || {}) };
    if (o.cache) init.cache = 'no-store';
    return fetch(p, init).then(function (r) {
      if (o.plain) return r.json();
      return r.json().then(function (j) { j.status = r.status; return j }, function (e) {
        if (o.throw) throw e;
        return { ok: false, status: r.status, error: (o.err || '@@HOST@@ answered ') + r.status };
      });
    });
  };
  window.boardEsc = function (s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c] }) };
  window.boardSafeToast = function (t, o) { return window.boardToast ? window.boardToast(t, o) : null };
})();
