/* board_secrets_client.js: the page half of the Secrets app (/secrets/, board_secrets_app.py).
   Owner only: this script is only ever sent to the owner's browser, and every route it calls is owner + same origin.
   The rules this file keeps (tools/test-board-secrets-app-ui.js proves them):
     - a value or a token is never put into markup: lists are built from public fields (name, times, status) and the
       two places that hold a secret (the reveal field, the token's get line) are empty slots filled through
       .value / .textContent, so the page's HTML never contains one;
     - a revealed value lives in one JS variable and one read-only field, for REVEAL_MS (then it clears itself), and
       is dropped at once when the page is hidden or left; a new secret's token is dropped after two minutes;
     - nothing here is put in a URL, localStorage or the console. */
(function () {
  var BOOT = {}; try { BOOT = JSON.parse(document.getElementById('boot').textContent) } catch (e) {}
  var REVEAL_MS = 30000, REVEAL_MAX_MS = 300000, TOKEN_MS = 120000;
  var $ = function (id) { return document.getElementById(id) };
  var esc = window.boardEsc
  function api(p, b) { return window.boardApi(p, b, { cache: 1, throw: 1 }) }
  var IC = __ICONS__;   /* filled by board_secrets_app.client_js from board_icons.py */
  function ic(n, c) { return '<svg class="i' + (c ? ' ' + c : '') + '" viewBox="0 0 24 24" aria-hidden="true"' + (n === 'lock' ? ' fill="currentColor"' : '') + '>' + IC[n] + '</svg>' }

  /* ---------- state ---------- */
  var L = [], H = [], SK = 0, SIG = '', HSIG = '', TAB = 'you', ERR = {}, HIT = null, LOADED = false, HLOADED = false;
  var REV = {}, GONE = {};            /* revealed values (id -> {v, name, until, at}); cleared ones (id -> name) */
  var FORM = false, TOK = null, T0 = 0, SESS = null, PICK = false, SENT = '';
  function nowS() { return (Date.now() + SK) / 1000 }
  function clock(t) { return new Date(t * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) }
  function dayName(t) {
    var d = new Date(t * 1000), n = new Date(), y = new Date(n.getTime() - 864e5);
    if (d.toDateString() === n.toDateString()) return 'Today';
    if (d.toDateString() === y.toDateString()) return 'Yesterday';
    return d.toLocaleDateString([], { day: 'numeric', month: 'short' });
  }
  function span(s) {   /* 95 -> "1 min 35 s" */
    s = Math.max(0, Math.round(s));
    if (s < 60) return s + ' s';
    if (s < 3600) return Math.floor(s / 60) + ' min ' + (s % 60 < 10 ? '0' : '') + (s % 60) + ' s';
    if (s < 86400) return Math.floor(s / 3600) + ' h ' + Math.floor(s % 3600 / 60) + ' min';
    return Math.floor(s / 86400) + ' d ' + Math.floor(s % 86400 / 3600) + ' h';
  }
  function short(s) {   /* the expiry chip: 95 -> "1:35", an hour or more -> "5 h 20 min" */
    s = Math.max(0, Math.round(s));
    if (s < 3600) return Math.floor(s / 60) + ':' + (s % 60 < 10 ? '0' : '') + (s % 60);
    if (s < 86400) return Math.floor(s / 3600) + ' h ' + Math.floor(s % 3600 / 60) + ' min';
    return Math.floor(s / 86400) + ' d';
  }
  function ago(t) { var s = Math.max(0, nowS() - t); return s < 45 ? 'just now' : s < 5400 ? Math.round(s / 60) + ' min ago' : s < 129600 ? Math.round(s / 3600) + ' h ago' : Math.round(s / 86400) + ' d ago' }
  function forYou() { return L.filter(function (i) { return i.dir === 'to-owner' }) }
  function toClaude() { return L.filter(function (i) { return i.dir === 'to-session' }) }

  /* ---------- the empty-state "how it works" (the real commands; never a value) ---------- */
  function cmd(text, id) { return '<div class="cmd"><code>' + esc(text) + '</code><button class="chip sm" type="button" data-a="copycmd" data-c="' + esc(text) + '">Copy</button></div>' }
  function howTo() {
    return '<div class="how">' +
      '<p>Encrypted on @@HOST@@, read <b>once</b>, then destroyed. Never sent through chat.</p>' +
      '<h4>A session gives you one</h4><p>It runs this; you get an alert:</p>' +
      cmd('claude-control secret put GITHUB_TOKEN --file ./token.txt --ttl 15m') +
      '<h4>You give a session one</h4><p>Press <b>New secret</b>, then give the session this command:</p>' +
      cmd('claude-control secret get <token> --out ~/token') +
      '<h4>Read one in your own terminal</h4>' + cmd('claude-control secret get <token> --stdout') +
      '<p class="mut">Anyone with the token can read it once.</p></div>';
  }

  /* ---------- lists ---------- */
  function bar(from, to) { return '<span class="meter" aria-hidden="true"><i data-from="' + from + '" data-to="' + to + '"></i></span>' }
  function xp(exp) { return '<span class="once" title="Single-use" role="img" aria-label="Single-use">' + ic('once') + '</span><span class="xp" title="Destroys itself when it expires">' + ic('clock') + '<span class="exp" data-exp="' + (+exp) + '" data-short></span></span>' }
  function status(it) {
    var tm = xp(it.expires), when = '<span class="mt">' + (it.project ? esc(it.project) + ' · ' : '') + esc(ago(it.created)) + '</span>';
    if (it.dir === 'to-owner') {
      var n = it.notified;
      return '<span class="pill ok">Sealed</span>' + tm + when + (n && !n.ok ? '<span class="bad">alert not delivered</span>' : '');
    }
    var s = it.sentTo || [];
    if (!s.length) return '<span class="pill warn">Waiting</span>' + tm + when;
    return '<span class="pill ok">Handed over</span>' + tm + '<span class="mt">to <b>' + esc(s[s.length - 1].s) + '</b>, not read yet</span>';
  }
  function empty(i, t, btn, help) { return '<div class="empty"><img class="ecc" src="/pwa/cc-idle.svg" width="104" height="104" alt=""><b>' + t + '</b>' + (help ? '<span class="eh">' + help + '</span>' : '') + (btn || '') + '</div>' }   /* CC, the robot, in place of the icon tile (i is kept for the callers) */
  function newBtn() { return '<button class="btn" type="button" data-a="new">' + ic('plus') + 'New secret</button>' }   /* every empty list: one line of help and one action */
  function card(it) {
    var you = it.dir === 'to-owner', e = ERR[it.id] || '', nm = esc(it.name);
    return '<div class="row card' + (HIT === it.id ? ' hit' : '') + '" data-id="' + esc(it.id) + '"><div class="th ' + (you ? 'dn' : 'upc') + '" title="' + (you ? 'To you' : 'To Claude') + '">' + ic(you ? 'down' : 'up') + '</div><div class="nm">' +
      '<div class="t"><span class="st">' + nm + '</span></div>' +
      '<div class="m">' + status(it) + '</div>' + bar(it.created, it.expires) +
      (you ? '<div class="acts"><button class="btn pri sm" type="button" data-a="reveal">' + ic('eye') + 'Reveal once</button></div>' : '') +
      '<div class="err" role="status">' + esc(e) + '</div></div>' +
      '<div class="rt"><button class="ib" type="button" data-a="rm" aria-label="' + (you ? 'Discard ' : 'Cancel ') + nm + '" title="' + (you ? 'Discard' : 'Cancel it') + '">' + ic('trash') + '</button></div></div>';
  }
  function revCard(id) {
    var r = REV[id];
    return '<div class="row card open" data-id="' + esc(id) + '" data-rev="1"><div class="th dn">' + ic('eye') + '</div><div class="nm">' +
      '<div class="t"><span class="st">' + esc(r.name) + '</span></div>' +
      '<div class="m"><span class="pill acc">Opened</span><span class="xp" title="Clears itself">' + ic('clock') + '<span data-clear="1"></span></span></div>' +
      '<div class="valrow"><input type="password" readonly autocomplete="off" spellcheck="false" data-slot="rev" aria-label="Secret value for ' + esc(r.name) + '">' +
      '<button class="chip" type="button" data-a="showv">Show</button><button class="chip pri" type="button" data-a="copyv">Copy</button></div>' +
      '<span class="meter" aria-hidden="true"><i data-clear-bar="1"></i></span>' +
      '<div class="acts"><button class="btn sm" type="button" data-a="more">+30 s</button><button class="btn sm" type="button" data-a="hide">Hide now</button></div></div></div>';
  }
  function goneCard(id) {
    return '<div class="row card gone" data-id="' + esc(id) + '"><div class="th">' + ic('check') + '</div><div class="nm"><div class="t"><span class="st">' + esc(GONE[id]) + '</span></div>' +
      '<div class="m"><span class="pill">Cleared</span></div>' +
      '<div class="acts"><button class="btn sm" type="button" data-a="dismiss">Dismiss</button></div></div></div>';
  }
  function drawYou() {
    if (!LOADED) return;
    var h = '', a = forYou();
    Object.keys(REV).forEach(function (id) { h += revCard(id) });
    Object.keys(GONE).forEach(function (id) { h += goneCard(id) });
    h += a.map(card).join('');
    if (!a.length && !Object.keys(REV).length && !Object.keys(GONE).length) h += empty('lock', 'Nothing sealed for you', newBtn(), 'A secret Claude sends you appears here. You can reveal it once, then it is gone.');
    $('you-list').innerHTML = h; fill(); tickBars(); tickExp();
  }
  function drawSend() {
    if (!LOADED) return;
    var a = toClaude(), h = a.map(card).join('');
    if (!a.length) h = empty('up', 'Nothing waiting', '<button class="btn pri" type="button" data-a="new">' + ic('plus') + 'New secret</button>', 'Seal a key or password for Claude to pick up once. It is deleted when read.');
    $('send-list').innerHTML = (a.length ? '<div class="day">Waiting to be read</div>' : '') + h; tickBars(); tickExp();
  }
  var EVI = { made: 'lock', revealed: 'eye', fetched: 'down', sent: 'up', expired: 'clock', discarded: 'trash' };
  function drawAct() {
    if (!HLOADED) return;
    var by = {}, order = [];
    H.forEach(function (r) { var d = dayName(r.t); if (!by[d]) { by[d] = []; order.push(d) } by[d].push(r) });
    var h = order.map(function (d) { return '<div class="day">' + esc(d) + '</div>' + by[d].map(function (r) { return '<div class="ev ' + esc(r.ev) + '"><span class="th">' + ic(EVI[r.ev] || 'info') + '</span><span class="ex">' + evText(r) + '</span><span class="et">' + esc(clock(r.t)) + '</span></div>' }).join('') }).join('');
    $('act-list').innerHTML = h || empty('clock', 'No activity', newBtn(), 'Names and times only. A secret\u2019s value is never shown here.');
  }
  function evText(r) {
    var n = '<b>' + esc(r.name || 'a secret') + '</b>', you = r.dir === 'to-owner', who = (window.boardMe ? window.boardMe().name : 'You');
    switch (r.ev) {
      case 'made': return you ? 'A session sealed ' + n + ' for ' + esc(window.boardMe ? window.boardMe().lc : 'you') + '' : esc(who) + ' sealed ' + n + ' for a session';
      case 'revealed': return esc(who) + ' revealed ' + n + ' (destroyed)';
      case 'fetched': return (you ? n + ' was read from a terminal' : 'A session read ' + n) + ' (destroyed)';
      case 'sent': return 'The command for ' + n + ' was typed into <b>' + esc(r.to || 'a session') + '</b>';
      case 'expired': return n + ' expired unread (destroyed)';
      case 'discarded': return n + ' was discarded';
    }
    return n + ' ' + esc(r.ev);
  }
  /* the rail's icons, and the page title names the list on a wide screen (as Files does) */
  var RAILI = __RAIL__;
  function titleDraw() {
    var el = $('stitle'); if (!el) return;
    var wide = window.matchMedia && matchMedia('(min-width:900px)').matches;
    var nm = { you: 'For ' + (window.boardMe ? window.boardMe().lc : 'you'), send: 'To Claude', act: 'Activity' };
    el.textContent = wide ? (nm[TAB] || 'Secrets') : 'Secrets';
  }
  try { window.addEventListener('resize', titleDraw) } catch (e) {}
  function counts() {
    var a = forYou().length, b = toClaude().length;
    [['you', 'For ' + (window.boardMe ? window.boardMe().lc : 'you'), a, (window.boardMe ? window.boardMe().name : 'You')], ['send', 'To Claude', b, 'Claude'], ['act', 'Activity', 0, 'Log']].forEach(function (t) {
      [].forEach.call(document.querySelectorAll('[data-tab="' + t[0] + '"]'), function (el) {
        el.innerHTML = el.hasAttribute('data-rail') ? '<svg class="i" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + RAILI[t[0]] + '</svg><span>' + esc(t[1]) + '</span>' + (t[2] ? '<i class="n">' + t[2] + '</i>' : '')
          : '<span class="tl">' + esc(t[1]) + '</span><span class="ts">' + esc(t[3]) + '</span>' + (t[2] ? '<i class="n">' + t[2] + '</i>' : '');
      });
    });
    try { document.title = (a ? '(' + a + ') ' : '') + 'Secrets' } catch (e) {}
  }
  function setTab(t) {
    TAB = t;
    ['you', 'send', 'act'].forEach(function (k) { $('pane-' + k).hidden = k !== t; [].forEach.call(document.querySelectorAll('[data-tab="' + k + '"]'), function (b) { b.setAttribute('aria-selected', String(k === t)) }) });
    titleDraw();
    if (t === 'act') loadHist();
  }

  /* ---------- the sheet: the New secret form and the sealed token, in Files' sheet (bottom sheet on a phone, centred from 600 px) ---------- */
  var SHEET = null;
  function sheetSet(kind, title, body) {
    if (!SHEET) {
      var ov = document.createElement('div'); ov.id = 'hov';
      ov.innerHTML = '<div class="sheet" role="dialog" aria-modal="true" aria-labelledby="hovt"><div class="grab"></div>' +
        '<div class="pbar"><button class="pb-i" type="button" data-a="helpx" aria-label="Close" title="Close">' + ic('x') + '</button><div class="pb-t"><h3 id="hovt"></h3></div></div><div class="sbody"></div></div>';
      ov.back = document.activeElement; document.body.appendChild(ov); SHEET = { el: ov, kind: kind };
      ov.addEventListener('click', function (ev) { if (ev.target === ov && SHEET && SHEET.kind !== 'tok') sheetDismiss() });
      var x = ov.querySelector('[data-a=helpx]'); if (x) x.focus();
    }
    SHEET.kind = kind; $('hovt').textContent = title; SHEET.el.querySelector('.sbody').innerHTML = body;
  }
  function sheetClose() { if (!SHEET) return; var o = SHEET; SHEET = null; o.el.remove(); try { o.el.back.focus() } catch (e) {} }
  function sheetDismiss() {   /* X, scrim, Esc: closing the form cancels it, closing the token is Done */
    if (!SHEET) return;
    if (SHEET.kind === 'form') { FORM = false; var v = $('scval'); if (v) v.value = ''; drawForm() }
    else if (SHEET.kind === 'tok') { TOK = null; PICK = false; SENT = ''; ERR.tok = ''; drawForm() }
    else sheetClose();
  }
  var TTLS = [['5m', '5 minutes'], ['15m', '15 minutes'], ['1h', '1 hour'], ['6h', '6 hours'], ['24h', '24 hours']];
  function drawForm() {
    var h = '', title = '';
    if (TOK) {
      title = 'Sealed: ' + TOK.name;
      h = '<div class="tokb"><div class="chipsrow"><span class="xp">' + ic('once') + 'Single-use</span><span class="xp">' + ic('clock') + clock(TOK.expires) + ' · <span class="exp" data-exp="' + (+TOK.expires) + '" data-short></span></span></div>' +
        '<code class="get" data-slot="get"></code>' +
        '<div class="acts"><button class="btn sm pri" type="button" data-a="copyg">Copy the command</button><button class="btn sm" type="button" data-a="copyt">Copy the token</button><button class="btn sm" type="button" data-a="pick">Send to a session…</button><button class="btn sm" type="button" data-a="tokdone">Done</button></div>' +
        (PICK ? '<div class="pick">' + (SESS ? (SESS.length ? SESS.map(function (s) { return '<button class="chip" type="button" data-a="to" data-s="' + esc(s) + '">' + esc(s) + '</button>' }).join('') : '<span class="mut">No session is running.</span>') : '<span class="mut">Finding running sessions…</span>') + '<button class="chip" type="button" data-a="unpick">Cancel</button></div>' : '') +
        '<div class="note" data-slot="sent"></div><div class="err" role="status">' + esc(ERR.tok || '') + '</div></div>';
    } else if (FORM) {
      title = 'New secret';
      h = '<form class="form" id="scform" autocomplete="off" onsubmit="return false">' +
        '<label>Name<input id="scname" maxlength="80" autocomplete="off" spellcheck="false" autocapitalize="characters" placeholder="e.g. GITHUB_TOKEN"></label>' +
        '<label>Value<span class="valrow"><input id="scval" type="password" autocomplete="new-password" autocapitalize="off" spellcheck="false" maxlength="8000"><button class="chip" type="button" data-a="showf">Show</button><button class="chip" type="button" data-a="gen">Generate</button></span></label>' +
        '<label>Expires after<select id="scttl">' + TTLS.map(function (t) { return '<option value="' + t[0] + '"' + (t[0] === '15m' ? ' selected' : '') + '>' + t[1] + '</option>' }).join('') + '</select></label>' +
        '<label>Hand it to<select id="scto"><option value="">Nobody yet</option></select></label>' +
        '<div class="err" role="status">' + esc(ERR.form || '') + '</div>' +
        '<div class="acts"><button class="btn" type="button" data-a="cancel">Cancel</button><button class="btn pri" type="button" data-a="create">Seal it</button></div></form>';
    }
    if (!h) { if (SHEET && SHEET.kind !== 'help') sheetClose(); return }
    sheetSet(TOK ? 'tok' : 'form', title, h);
    var b = SHEET.el;
    var g = b.querySelector('[data-slot=get]'); if (g && TOK) g.textContent = TOK.get;
    var s = b.querySelector('[data-slot=sent]'); if (s && TOK) s.textContent = SENT ? 'Sent to ' + SENT + '.' : '';
    tickExp();
  }
  function fillSessions() {
    var sel = $('scto'); if (!sel) return;
    var go = function (list) { var cur = sel.value; sel.innerHTML = '<option value="">Nobody yet</option>' + list.map(function (s) { return '<option value="' + esc(s) + '">' + esc(s) + '</option>' }).join(''); sel.value = cur };
    if (SESS) return go(SESS);
    loadSessions().then(function () { go(SESS || []) });
  }
  function loadSessions() {
    return api('api/control/projects', {}).then(function (j) { SESS = ((j && j.projects) || []).filter(function (p) { return p.running && !p.helper }).map(function (p) { return p.id }) }).catch(function () { SESS = [] });
  }

  /* ---------- filling the secret slots (properties only) ---------- */
  function fill() {
    Object.keys(REV).forEach(function (id) {
      var i = document.querySelector('[data-rev][data-id="' + id + '"] [data-slot=rev]'); if (i && i.value !== REV[id].v) i.value = REV[id].v;
    });
    if (HIT) {
      var c = document.querySelector('.card[data-id="' + HIT + '"]');
      if (c) { c.classList.add('hit'); try { c.scrollIntoView({ block: 'center' }) } catch (e) {} var h = HIT; HIT = null; setTimeout(function () { c.classList.remove('hit') }, 6000) }
    }
  }
  function forget() { REV = {}; TOK = null; PICK = false; SENT = ''; if (FORM) { var v = $('scval'); if (v) v.value = '' } FORM = false }

  /* ---------- the one-second tick: countdowns, meters, the reveal's self-clear ---------- */
  function tickExp() {
    var n = nowS(), late = false;
    [].forEach.call(document.querySelectorAll('[data-exp]'), function (e) {
      var left = +e.dataset.exp - n; e.textContent = left > 0 ? (e.hasAttribute('data-short') ? short(left) : span(left)) : 'expired'; e.classList.toggle('low', left > 0 && left < 60);
      if (left <= 0) { late = true; var rw = e.closest('.card'), pl = rw && rw.querySelector('.pill'); if (pl && !rw.classList.contains('gone')) { pl.textContent = 'Expired'; pl.className = 'pill'; rw.classList.add('gone') } }
    });
    if (late && !tickExp.busy) { tickExp.busy = true; load().then(function () { setTimeout(function () { tickExp.busy = false }, 4000) }) }
  }
  function tickBars() {
    var n = nowS();
    [].forEach.call(document.querySelectorAll('.meter i[data-from]'), function (b) {
      var f = +b.dataset.from, t = +b.dataset.to, p = t > f ? Math.max(0, Math.min(1, (t - n) / (t - f))) : 0;
      b.style.width = (p * 100).toFixed(1) + '%'; b.parentNode.classList.toggle('low', t - n < 60);
    });
  }
  function tickRev() {
    var ch = false, n = Date.now();
    Object.keys(REV).forEach(function (id) {
      var r = REV[id], left = r.until - n;
      if (left <= 0) { GONE[id] = r.name; delete REV[id]; ch = true; return }
      var c = document.querySelector('[data-rev][data-id="' + id + '"]'); if (!c) return;
      var t = c.querySelector('[data-clear]'), b = c.querySelector('[data-clear-bar]');
      if (t) t.textContent = Math.ceil(left / 1000) + ' s';
      if (b) { b.style.width = Math.min(100, left / REVEAL_MS * 100).toFixed(1) + '%'; b.parentNode.classList.toggle('low', left < 10000) }
    });
    if (TOK && n - T0 > TOKEN_MS) { TOK = null; PICK = false; SENT = ''; drawForm(); }
    if (ch) drawYou();
  }
  setInterval(function () { tickExp(); tickBars(); tickRev() }, 1000);

  /* ---------- loading ---------- */
  function load() {
    return api('api/control/secrets', {}).then(function (j) {
      if (!j || !j.ok) { if (j && !LOADED) { LOADED = true; drawYou(); drawSend(); counts() } return }
      SK = j.now * 1000 - Date.now(); LOADED = true;
      var its = j.items || [], sig = JSON.stringify(its);
      if (sig !== SIG) { SIG = sig; L = its; drawYou(); drawSend(); counts(); if (TAB === 'act') loadHist() }
      else { counts() }
    }).catch(function () { if (!LOADED) { LOADED = true; drawYou(); drawSend() } });
  }
  function loadHist() {
    return api('api/control/secrets/history', {}).then(function (j) {
      if (!j || !j.ok) { if (j && !HLOADED) { HLOADED = true; drawAct() } return } var first = !HLOADED, sig = JSON.stringify(j.items || []); HLOADED = true; if (first || sig !== HSIG) { HSIG = sig; H = j.items || []; drawAct() }
    }).catch(function () { if (!HLOADED) { HLOADED = true; drawAct() } });
  }

  /* ---------- clipboard ---------- */
  function copy(text, btn) {
    var done = function () { var t = btn.textContent; btn.textContent = 'Copied'; setTimeout(function () { btn.textContent = t }, 1500) };
    if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(text).then(done, function () { fallback(text); done() }); else { fallback(text); done() }
  }
  function fallback(text) { var t = document.createElement('textarea'); t.value = text; t.setAttribute('readonly', ''); t.style.cssText = 'position:fixed;opacity:0'; document.body.appendChild(t); t.select(); try { document.execCommand('copy') } catch (e) {} t.value = ''; t.remove() }
  function rnd(n) {
    var cs = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789', a = new Uint32Array(n), o = '';
    crypto.getRandomValues(a); for (var i = 0; i < n; i++) o += cs[a[i] % cs.length]; return o;
  }

  /* ---------- actions ---------- */
  document.addEventListener('click', function (ev) {
    var tb = ev.target.closest('[data-tab]'); if (tb) { setTab(tb.dataset.tab); return }
    var b = ev.target.closest('[data-a]'); if (!b) return;
    var a = b.dataset.a, c = b.closest('[data-id]'), id = c && c.dataset.id;
    if (a === 'copycmd') return copy(b.dataset.c, b);
    if (a === 'help') return helpOpen();
    if (a === 'helpx') return sheetDismiss();
    if (a === 'new') { FORM = true; ERR.form = ''; drawForm(); fillSessions(); var n = $('scname'); if (n) n.focus(); return }
    if (a === 'cancel') { FORM = false; var v = $('scval'); if (v) v.value = ''; drawForm(); return }
    if (a === 'showf') { var f = $('scval'); f.type = f.type === 'password' ? 'text' : 'password'; b.textContent = f.type === 'password' ? 'Show' : 'Hide'; return }
    if (a === 'gen') { var f2 = $('scval'); f2.value = rnd(28); f2.type = 'text'; var s0 = document.querySelector('[data-a=showf]'); if (s0) s0.textContent = 'Hide'; return }
    if (a === 'create') return create(b);
    if (a === 'copyg' && TOK) return copy(TOK.get, b);
    if (a === 'copyt' && TOK) return copy(TOK.token, b);
    if (a === 'tokdone') { TOK = null; PICK = false; SENT = ''; ERR.tok = ''; drawForm(); return }
    if (a === 'unpick') { PICK = false; drawForm(); return }
    if (a === 'pick') { PICK = true; drawForm(); loadSessions().then(drawForm); return }
    if (a === 'to' && TOK) {
      b.disabled = true;
      api('api/control/secrets/send', { token: TOK.token, session: b.dataset.s }).then(function (j) {
        if (j.ok) { SENT = b.dataset.s; PICK = false; ERR.tok = ''; load() } else ERR.tok = 'Not sent: ' + (j.error || 'error');
        drawForm();
      }).catch(function () { ERR.tok = 'Not sent: network error'; drawForm() });
      return;
    }
    if (a === 'reveal' && id) {
      b.disabled = true; b.textContent = 'Revealing…';
      api('api/control/secrets/reveal', { id: id }).then(function (j) {
        var it = L.filter(function (i) { return i.id === id })[0] || {};
        if (j.ok && typeof j.value === 'string') { REV[id] = { v: j.value, name: j.name || it.name || 'secret', at: Date.now(), until: Date.now() + REVEAL_MS }; j.value = null; delete ERR[id] }
        else ERR[id] = j.error || ('error ' + j.status);
        SIG = ''; load().then(function () { drawYou() }); drawYou();
      }).catch(function () { ERR[id] = 'Network error: it may already be destroyed.'; drawYou() });
      return;
    }
    if (a === 'showv' && id && REV[id]) { var i = c.querySelector('[data-slot=rev]'); i.type = i.type === 'password' ? 'text' : 'password'; b.textContent = i.type === 'password' ? 'Show' : 'Hide'; return }
    if (a === 'copyv' && id && REV[id]) return copy(REV[id].v, b);
    if (a === 'more' && id && REV[id]) { REV[id].until = Math.min(REV[id].at + REVEAL_MAX_MS, Math.max(REV[id].until, Date.now()) + REVEAL_MS); return }
    if (a === 'hide' && id) { if (REV[id]) { GONE[id] = REV[id].name; delete REV[id] } drawYou(); return }
    if (a === 'dismiss' && id) { delete GONE[id]; drawYou(); return }
    if (a === 'rm' && id) { b.disabled = true; api('api/control/secrets/rm', { id: id }).then(function (j) { if (!j.ok) ERR[id] = j.error || 'error'; SIG = ''; load(); loadHist() }); return }
  });
  function create(b) {
    var n = $('scname'), v = $('scval'), t = $('scttl'), to = $('scto'), fe = document.querySelector('#scform .err');
    if (!n.value.trim()) { fe.textContent = 'Give it a name.'; n.focus(); return }
    if (!v.value) { fe.textContent = 'Type its value.'; v.focus(); return }
    var body = { name: n.value, value: v.value, ttl: t.value }, handTo = to ? to.value : '';
    v.value = ''; b.disabled = true;
    api('api/control/secrets/new', body).then(function (j) {
      body.value = ''; body = null;
      if (!j.ok) { ERR.form = j.error || ('error ' + j.status); b.disabled = false; drawForm(); fillSessions(); return }
      FORM = false; ERR.form = ''; T0 = Date.now(); SENT = ''; setTab('send');
      TOK = { token: j.token, get: j.get, name: j.item.name, expires: j.item.expires, id: j.item.id };
      var done = function () { drawForm(); load(); loadHist() };
      if (handTo) api('api/control/secrets/send', { token: TOK.token, session: handTo }).then(function (s) { if (s.ok) SENT = handTo; else ERR.tok = 'Sealed, but not sent to ' + handTo + ': ' + (s.error || 'error'); done() }).catch(function () { ERR.tok = 'Sealed, but not sent: network error'; done() });
      else done();
    }).catch(function () { ERR.form = 'Network error: nothing was stored.'; b.disabled = false; drawForm() });
  }
  document.addEventListener('keydown', function (ev) {
    if (ev.key === 'Enter' && ev.target && (ev.target.id === 'scname' || ev.target.id === 'scval')) { ev.preventDefault(); var b = document.querySelector('[data-a=create]'); if (b) b.click() }
  });
  document.addEventListener('visibilitychange', function () { if (document.hidden) { if (Object.keys(REV).length || TOK) { forget(); drawYou(); drawForm() } } else load() });
  window.addEventListener('pagehide', forget);

  /* ---------- leaving (the close button): back to the board when it opened this page, else close the window ---------- */
  var FROMB = (function () {
    var f = null; try { f = JSON.parse(sessionStorage.getItem('cc-secrets-from') || 'null') } catch (e) {}
    if (f && f.url) return f;
    try { var u = new URL(document.referrer || ''); if (u.origin === location.origin && !/^\/secrets\//.test(u.pathname)) return { url: u.pathname + u.search } } catch (e) {}
    return null;
  })();
  var ALONE = !FROMB && (!!(window.matchMedia && matchMedia('(display-mode: standalone)').matches) || navigator.standalone || history.length <= 1);
  $('close').addEventListener('click', function () {
    if (FROMB) { try { sessionStorage.removeItem('cc-secrets-from') } catch (e) {} location.href = FROMB.url || '/'; return }
    if (ALONE) { try { window.close() } catch (e) {} setTimeout(function () { location.href = '/' }, 300); return }
    location.href = '/';
  });
  $('close').innerHTML = ic(FROMB ? 'back' : 'x'); $('close').setAttribute('aria-label', FROMB ? 'Back to Claude Control' : 'Close Secrets'); $('close').title = FROMB ? 'Back to Claude Control' : 'Close Secrets';
  $('newbtn').innerHTML = ic('plus') + '<span>New secret</span>'; $('newbtn').setAttribute('aria-label', 'New secret'); $('newbtn').title = 'New secret';

  /* ---------- How Secrets works: the same sheet, behind the header's ? button (X, scrim click and Esc close; focus goes back) ---------- */
  function helpOpen() { if (!SHEET) sheetSet('help', 'How Secrets works', howTo()) }
  document.addEventListener('keydown', function (ev) {
    if (!SHEET) return;
    if (ev.key === 'Escape') { ev.preventDefault(); if (!SHEET || SHEET.kind !== 'tok') sheetDismiss(); return }
    if (ev.key === 'Tab') {   /* keep focus inside the sheet */
      var f = [].filter.call(SHEET.el.querySelectorAll('button,input,select'), function (b) { return !b.disabled && b.offsetParent }); if (!f.length) return;
      var i = f.indexOf(document.activeElement), n = ev.shiftKey ? (i <= 0 ? f.length - 1 : i - 1) : (i === f.length - 1 ? 0 : i + 1);
      ev.preventDefault(); f[n].focus();
    }
  });
  $('helpbtn').innerHTML = ic('help');

  /* ---------- start ---------- */
  var q = new URLSearchParams(location.search), want = q.get('secret'), t0 = q.get('tab');
  if (want && /^[0-9a-f]{12}$/.test(want)) { HIT = want; TAB = 'you' } else if (t0 === 'send' || t0 === 'activity') TAB = t0 === 'send' ? 'send' : 'act';
  setTab(TAB); drawYou(); drawSend(); drawAct(); drawForm();
  load().then(function () { if (!want && !forYou().length && toClaude().length && !t0) setTab('send') });
  setInterval(function () { if (!document.hidden) { load(); if (TAB === 'act') loadHist() } }, 10000);
  window.boardSecretsApp = { version: BOOT.appver, state: function () { return { forYou: forYou().length, toClaude: toClaude().length, revealing: Object.keys(REV).length, token: !!TOK } } };
})();
