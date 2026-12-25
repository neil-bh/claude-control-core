"""board_secrets_app: Claude Control **Secrets**, an app of its own, beside Files.

It sits beside Files on the header rather than inside Files, as an app like Files with its own version number.

The vault itself is board_secrets.py (single-use, encrypted, owner only; unchanged in what it guarantees). This module is
the app around it, in the same shape as Files (board_files.py): a page at /secrets/ served by the same board process to the
same owner, its own manifest and icons (installable on its own), its own version (SECRETS_VERSION, shown in the page, the
menu's Apps list and What's new), and a header button with a count of the secrets waiting for you.

Routes (GET):
  /secrets/                       the page (owner only; 403 otherwise). ?secret=<id> opens it at that card (a push's tap),
                                  ?tab=send|activity
  /secrets/manifest.webmanifest   /secrets/icon*.png|svg    the app's files (public, static)
  /api/secrets/badge              owner only: {waiting (sealed for you), pending (you sealed, not yet read)}
The vault's own routes stay where they were: POST /api/control/secrets[/new|/send|/reveal|/rm|/history] (board_control).

The page's client is board_secrets_client.js (read once, inlined). What it never does is in that file's header: a secret
value or token is never in markup, a URL, storage or a list payload; a revealed value clears itself after 30 s.
"""
import html
import json
import os

import board_appbar
import board_auth_ui
import board_icons
import board_settings
import board_control
import board_http
import board_store
import board_secrets

VERSION = None   # set by the board: fn() -> the board's version string
# Secrets is an app in its own right, built into Claude Control and versioned apart from it (like Files). Bump it when
# Secrets itself changes (the history is SECRETS_CHANGELOG below).
SECRETS_VERSION = "1.1.0"
# What changed in each version, newest first, for the menu's "What's new". A new SECRETS_VERSION needs its entry here:
# tools/test-board-changelog.py fails without one.
SECRETS_CHANGELOG = [
    {"version": "1.1.0", "date": "2026-11-24", "title": "Designed like Files",
     "notes": ["Each secret is a row like a file in Files: an icon tile, its name, a status chip (Sealed, Waiting, Handed over, Opened, Expired) and, on the right, a single-use mark and the time left.",
               "New secret and the sealed token open in the same sheet Files uses for uploads. Activity rows have icons.",
               "The footer line is gone (the version is beside the title), and the empty states are one short line.",
               "Secrets opens with its frame and placeholder rows, so the empty message no longer flashes before your secrets arrive."]},
    {"version": "1.0.3", "date": "2026-11-23", "title": "Looks like Files on a wide screen",
     "notes": ["On a wide screen Secrets has Files' side rail (New secret, the three lists with counts) and one rounded panel.",
               "Pages are sent compressed, so they open faster."]},
    {"version": "1.0.2", "date": "2026-11-21", "title": "The same header as every app",
     "notes": ["Secrets' header now matches Files: the same back arrow and icons, the version beside the title, and every button 44 px on a phone (they were 40).",
               "The New secret button is a round + on a phone and a labelled button on a wide screen."]},
    {"version": "1.0.1", "date": "2026-11-20", "title": "How it works moves behind a help button",
     "notes": ["The explanation of how Secrets works no longer sits inside For you, To Claude or Activity, so each tab holds only its own secrets.",
               "It now opens from a round ? button in the header (How Secrets works). The sheet closes with its X, a tap outside it or Esc, and "
               "focus goes back to the ? button."]},
    {"version": "1.0.0", "date": "2026-11-19", "title": "Secrets, an app of its own",
     "notes": ["Secrets moves out of Files: its own button in the header beside Files, its own page, its own place in the Apps list "
               "and its own version.",
               "Each secret shows its name, which way it is going (to you or to Claude), whether it is waiting or handed over, how old it is and a "
               "live countdown to when it destroys itself.",
               "Reveal once keeps the value hidden until you press Show, offers Copy, and clears itself after 30 seconds.",
               "New secret lets you pick how long it lives and hand it to a running session in one step; Generate makes a random value.",
               "An Activity tab lists every secret made, read, handed over, discarded or expired (names and times, never values)."]},
]
PWA = os.path.join(os.path.dirname(os.path.realpath(__file__)), "pwa")
STATIC = {"/secrets/manifest.webmanifest": ("secrets-manifest.webmanifest", "application/manifest+json"),
          "/secrets/icon.svg": ("secrets-icon.svg", "image/svg+xml"),
          **{f"/secrets/icon-{n}.png": (f"secrets-icon-{n}.png", "image/png") for n in (32, 96, 192, 512)},
          "/secrets/icon-maskable-512.png": ("secrets-icon-maskable-512.png", "image/png")}
CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src data: 'self'; "
       "font-src 'self'; manifest-src 'self'; base-uri 'self'; form-action 'none'")
_BAR = board_appbar.bar(
    "Secrets", back_label="Close Secrets", back_id="close", title_id="stitle", version="__APPVER__", version_id="appver", version_title="Secrets version",
    demo_id="demo", actions=board_appbar.secondary("help", "How Secrets works", id="helpbtn", data={"a": "help"}).replace(
        'title="How Secrets works"', 'title="How Secrets works" aria-haspopup="dialog"')
    + board_appbar.primary("plus", "New secret", text="New secret", id="newbtn", data={"a": "new"}))
_CC_ICON = ('<svg class="i" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
            + board_icons.G["cc"] + "</svg>")
# 0.122.0: the tab strip, the rail list and the list rows, in the markup the page's script draws, so the first paint is the finished frame
_RAILI = board_icons.elements(board_icons.SECRETS_RAIL)
_TABS = (("you", "For you", "You"), ("send", "To Claude", "Claude"), ("act", "Activity", "Log"))
_RNAV = "".join('<button type="button" role="tab" data-tab="%s" data-rail aria-selected="%s"><svg class="i" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">%s</svg><span>%s</span></button>'
                % (k, "true" if k == "you" else "false", _RAILI[k], lbl) for k, lbl, _ in _TABS)
_TABSH = "".join('<button type="button" role="tab" data-tab="%s" aria-selected="%s"><span class="tl">%s</span><span class="ts">%s</span></button>' % (k, "true" if k == "you" else "false", lbl, sh) for k, lbl, sh in _TABS)
_SK = '<div class="skl" aria-hidden="true">' + '<div class="row sk"><span class="th"></span><span class="nm"><i></i><i></i></span></div>' * 3 + "</div>"
_CLIENT = os.path.join(os.path.dirname(os.path.realpath(__file__)), "board_secrets_client.js")


def client_js():
    with open(_CLIENT, encoding="utf-8") as f:
        js = f.read()
    # its own icons from board_icons.py, the header's four as the shared header paints them; the label is the shared header's
    icons = dict(board_icons.painted(board_icons.SECRETS), **{n: board_appbar.inner(n) for n in ("back", "x", "plus", "help")})
    assert js.count("var IC = __ICONS__;") == 1
    js = js.replace("var IC = __ICONS__;", "var IC = " + json.dumps(icons) + ";")
    assert "ic('plus') + '<span>New secret</span>'" in js
    assert js.count("var RAILI = __RAIL__;") == 1
    js = js.replace("var RAILI = __RAIL__;", "var RAILI = " + json.dumps(_RAILI) + ";")
    return js.replace("ic('plus') + '<span>New secret</span>'", "ic('plus') + '<span class=\"ab-l\">New secret</span>'")


def badge():
    """The header's count: sealed for you (act on these), and the ones you made that no session has read yet."""
    its = board_secrets.entries()
    return {"ok": True, "waiting": sum(1 for m in its if m.get("dir") == board_secrets.TO_OWNER),
            "pending": sum(1 for m in its if m.get("dir") == board_secrets.TO_SESSION), "version": SECRETS_VERSION}


def handle_get(h, path, q):
    """True when the request was a Secrets route (and has been answered)."""
    if path == "/secrets":
        board_http.redirect(h, 301, "/secrets/" + ("?" + h.path.partition("?")[2] if "?" in h.path else ""), cache=None)
        return True
    if path in STATIC:
        name, ctype = STATIC[path]
        try:
            with open(os.path.join(PWA, name), "rb") as f:
                data = f.read()
        except OSError:
            board_http.send(h, 404, "text/plain; charset=utf-8", b"not found\n")
            return True
        board_http.send(h, 200, ctype, data)
        return True
    if path == "/api/secrets/badge":
        if board_control.allowed(h):
            board_http.send(h, 200, "application/json", json.dumps(badge()).encode())
        else:
            board_http.send(h, 403, "application/json", b'{"ok": false, "error": "owner only"}')
        return True
    if path != "/secrets/":
        return False
    if not board_control.allowed(h):
        board_http.send(h, 403, "text/html; charset=utf-8", DENIED.encode(), (("Content-Security-Policy", CSP), ("Referrer-Policy", "no-referrer")))
        return True
    boot = {"appver": SECRETS_VERSION, "ver": VERSION() if VERSION else "", "demo": (q.get("demo") or [""])[0] == "1"}
    blob = board_store.script_json(boot, separators=(",", ":"))
    page = (board_appbar.page_css(PAGE.replace("__SBAR__", _BAR), board_appbar.page_head("Secrets", "secrets")).replace("__RNAV__", _RNAV).replace("__TABS__", _TABSH).replace("__SK__", _SK).replace("__I_plus__", board_appbar.svg("plus")).replace("__I_cc__", _CC_ICON).replace("__BOOT__", blob).replace("__APPVER__", html.escape(SECRETS_VERSION))
            .replace("__CLIENT__", client_js().replace("</script", "<\\/script"))
            .replace("</style></head><body>", "</style>" + board_auth_ui.STEPUP_JS + "</head><body>", 1))  # the step-up layer (board_auth_ui.py)
    page = board_settings.inject(page)  # the owner's settings and name, before any other script
    board_http.send(h, 200, "text/html; charset=utf-8", page.encode(), (("Content-Security-Policy", CSP), ("Referrer-Policy", "no-referrer")))
    return True


DENIED = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Secrets</title><meta name="color-scheme" content="dark light"><style>body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
font:15px/1.5 system-ui,sans-serif;text-align:center;padding:24px;background:#07090f;color:#eef0f6}p{color:#bcc2d3;max-width:420px}a{color:#6ba4ff}</style></head>
<body><main><h1>Secrets is for Claude Control's owner</h1><p>Open it through Tailscale on your own device.</p>
<p><a href="/">Back to Claude Control</a></p></main></body></html>"""


# --------------------------------------------------------------------------------------------------------------
# The board's half (owner only, appended to the board page after Files'): the header's Secrets button, beside Files, and
# its count (secrets sealed for you); the menu's entry is in board_menu.py's OWNER_JS (it needs the menu's helpers).
BOARD_JS = r"""<script>
(function(){var f=document.getElementById('sharesbtn');if(!f||document.getElementById('secretsbtn'))return;
  var b=document.createElement('a');b.className='chip shbtn';b.id='secretsbtn';b.href='/secrets/';b.title='Secrets: single-use credentials between you and your sessions';b.setAttribute('aria-label','Secrets');
  b.innerHTML='<svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 10.5h12v9.5H6zM8.5 10.5V8a3.5 3.5 0 0 1 7 0v2.5M12 14.5v2"/></svg><span class="shl">Secrets</span><b id="secretsn" hidden></b>';
  f.insertAdjacentElement('afterend',b);
  b.addEventListener('click',function(){try{sessionStorage.setItem('cc-secrets-from',JSON.stringify({url:location.pathname+location.search,at:Date.now()}))}catch(e){}});
  var N=0;function draw(n){N=n;var c=document.getElementById('secretsn');c.hidden=!n;c.textContent=n>99?'99+':n;b.setAttribute('aria-label','Secrets'+(n?', '+n+' waiting for you':''));
    try{if(window.boardMenu)window.boardMenu.redraw()}catch(e){}}
  function poll(){if(document.hidden)return;fetch('/api/secrets/badge',{cache:'no-store'}).then(function(r){return r.ok?r.json():null}).then(function(j){if(j&&j.ok)draw(+j.waiting||0)}).catch(function(){})}
  poll();setInterval(poll,15000);document.addEventListener('visibilitychange',function(){if(!document.hidden)poll()});window.addEventListener('pageshow',poll);
  window.boardSecretsBadge={count:function(){return N},open:function(){try{sessionStorage.setItem('cc-secrets-from',JSON.stringify({url:location.pathname+location.search,at:Date.now()}))}catch(e){}location.href='/secrets/'}};
})();
</script>"""


PAGE = r"""__HEAD__
<style>
__BASE_CSS__
/* ---------- the shell (Files': #sapp > .main > .top + list) ---------- */
#sapp{display:flex;min-height:100vh;min-height:100dvh}
__SHELL_CSS__
__APPBAR_CSS__
.sp{flex:1 1 auto}
.btn.sm{min-height:36px;padding:0 14px;font-size:13px}.chip.sm{min-height:28px;padding:0 10px;font-size:12px}.chip.pri{background:var(--accent);border-color:transparent;color:#fff}
@media (pointer:coarse){.btn,.btn.sm,.chip,.chip.sm,input,select{min-height:44px}}
.tabs .n{font-style:normal;display:inline-block;min-width:18px;height:18px;margin-left:5px;padding:0 5px;border-radius:999px;background:var(--accent);color:#fff;font:700 11px/18px var(--ui);text-align:center}
.tabs [aria-selected=true] .n{background:var(--bg);color:var(--fg)}
/* ---------- the list: Files' rows (icon tile, name, meta) with the secret's own parts: a status chip, and a single-use / time-left chip on the right ---------- */
#slist{flex:1 1 auto;padding:0 0 calc(40px + env(safe-area-inset-bottom))}
.row.card{align-items:flex-start;cursor:default;padding:12px 8px 12px 16px;user-select:text;-webkit-user-select:text}
.row.card+.row.card::before{content:"";position:absolute;top:0;left:78px;right:16px;border-top:1px solid var(--line)}
.row.card.hit{background:var(--sel)}.row.card.open{background:var(--sel)}.row.card.gone{opacity:.62}
.th.dn{--k:var(--work)}.th.upc{--k:var(--accent)}
.row .t .st{overflow-wrap:anywhere;white-space:normal}
.row .m{flex-wrap:wrap;gap:4px 8px;margin-top:4px;white-space:normal;overflow:visible;overflow-wrap:anywhere}
.m .mt{color:var(--mut);min-width:0}.m .xp{height:22px;padding:0 8px 0 6px;font-size:11.5px}.m .xp svg.i{width:13px;height:13px}.m .once{margin-right:-4px}.m .mt b{color:var(--fg2);font-weight:600}
.rt{flex:none;display:flex;align-items:center;gap:6px;margin-left:auto;min-height:48px}
.once{display:inline-flex;color:var(--mut)}.once svg.i{width:18px;height:18px}
.xp{display:inline-flex;align-items:center;gap:5px;height:26px;padding:0 10px 0 8px;border-radius:999px;background:var(--panel2);color:var(--fg2);font-size:12px;font-weight:600;white-space:nowrap}
.xp svg.i{width:14px;height:14px}
.exp{font-variant-numeric:tabular-nums}.exp.low{color:var(--need)}
.pill{display:inline-block;padding:1px 9px;border-radius:999px;font-size:11.5px;font-weight:700;background:var(--panel2);color:var(--fg2)}
.pill.ok{background:color-mix(in srgb,var(--work) 18%,var(--panel));color:var(--work)}.pill.warn{background:color-mix(in srgb,var(--warn) 20%,var(--panel));color:var(--warn)}.pill.acc{background:var(--accent2);color:var(--accent)}
.meter{display:block;height:3px;border-radius:2px;background:var(--seg);margin-top:8px;overflow:hidden}.meter i{display:block;height:100%;width:100%;background:var(--accent);transition:width 1s linear}
.meter.low i{background:var(--need)}
.acts{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}
.err{font-size:12.5px;color:var(--need);margin-top:6px}.err:empty{display:none}
.mut,.note{font-size:12.5px;color:var(--mut)}
.valrow{display:flex;gap:6px;align-items:center;flex-wrap:wrap;margin-top:8px}
input,select{box-sizing:border-box;min-height:40px;padding:6px 10px;border-radius:10px;border:1px solid var(--line2);background:var(--panel);color:var(--fg);font-size:14px;max-width:100%}
.valrow input{flex:1 1 150px;min-width:0;font-family:var(--mono)}
.get,.cmd code{display:block;padding:8px 10px;border-radius:10px;background:var(--panel2);font:12px/1.45 var(--mono);overflow-wrap:anywhere;user-select:all}
.pick{display:flex;gap:6px;flex-wrap:wrap;align-items:center}
.empty .btn{margin-top:6px}
.how{padding:4px 20px 8px}.how h4{margin:14px 0 4px;font-size:13px;color:var(--fg2)}.how p{margin:4px 0;font-size:13px;color:var(--fg2)}
.cmd{display:flex;gap:8px;align-items:flex-start;margin:6px 0}.cmd code{flex:1 1 auto;min-width:0}.cmd .chip{flex:none}
/* the sheet: Files' own (bottom sheet on a phone, centred from 600 px) for New secret, the sealed token and How Secrets works */
#hov{position:fixed;inset:0;z-index:60;display:flex;align-items:flex-end;justify-content:center;background:var(--scrim);animation:fd .15s ease}
@keyframes fd{from{opacity:0}}@keyframes su{from{transform:translateY(40px);opacity:.4}}@keyframes pop{from{transform:scale(.96);opacity:0}}
#hov .sheet{width:100%;max-height:88vh;max-height:88dvh;overflow:auto;overscroll-behavior:contain;background:var(--panel);color:var(--fg);border-radius:22px 22px 0 0;padding:0 0 calc(12px + env(safe-area-inset-bottom));box-shadow:var(--e3);animation:su .2s cubic-bezier(.2,.8,.2,1)}
#hov .grab{width:36px;height:4px;border-radius:2px;background:var(--line2);margin:6px auto 0}
#hov .pbar{position:sticky;top:0;background:var(--panel);z-index:1;margin-bottom:12px}
@media (min-width:600px){#hov{align-items:center;padding:24px}#hov .sheet{width:min(480px,100%);border-radius:22px;padding-bottom:14px;animation:pop .16s ease}#hov .grab{display:none}}
.form{display:flex;flex-direction:column;gap:12px;padding:0 20px 8px}
.form label{display:flex;flex-direction:column;gap:5px;font-size:13px;font-weight:500;color:var(--fg2)}
.form label>input,.form label>select{width:100%;min-height:44px;padding:10px 12px;border-radius:12px;background:var(--bg);font-size:15px}
.form .valrow{margin-top:0}.form .valrow input{width:auto;min-height:44px;padding:10px 12px;border-radius:12px;background:var(--bg);font-size:15px}
.form .acts,.tokb .acts{justify-content:flex-end;margin-top:2px}
.tokb{display:flex;flex-direction:column;gap:12px;padding:0 20px 8px}.tokb .acts{margin:0;justify-content:flex-start}
.chipsrow{display:flex;gap:8px;flex-wrap:wrap}
.chipsrow .xp{height:30px;padding:0 12px 0 10px;font-size:12.5px}.chipsrow .xp svg.i{width:16px;height:16px}
.ev{display:flex;align-items:center;gap:14px;min-height:60px;padding:8px 16px}
.ev .th{width:40px;height:40px;border-radius:10px}.ev .th svg.i{width:20px;height:20px}
.ev .ex{flex:1 1 auto;min-width:0;overflow-wrap:anywhere;font-size:14px}.ev .et{flex:none;color:var(--mut);font-size:12.5px;font-variant-numeric:tabular-nums}
.ev.made{--k:var(--accent)}.ev.revealed,.ev.fetched{--k:var(--work)}.ev.sent{--k:var(--h3)}.ev.expired,.ev.discarded{--k:var(--need)}
@media (min-width:340px) and (max-width:520px){.abar .ab-ver{display:inline-block}}
.ts{display:none}
@media (max-width:300px){.tl{display:none}.ts{display:inline}.tabs .n{margin-left:3px;padding:0 4px}.btn{padding:0 11px}.cmd{flex-direction:column}.ev{gap:10px;padding:8px 10px}.row.card{padding:10px 4px 10px 10px;gap:10px}.row .th{width:40px;height:40px}.row.card+.row.card::before{left:10px;right:10px}.xp{padding:0 7px 0 6px}.form,.tokb{padding-left:12px;padding-right:12px}}
/* a laptop / the Windows app gets Files' own layout: a left rail (brand, New secret, the three lists, Open Claude Control) and one rounded panel filling the rest, with the page title naming the list (the tab strip and the round + give way to the rail) */
@media (min-width:900px){
  #sapp{align-items:flex-start}
  __RAIL_CSS__
  .brand .lg{border-radius:11px}
  .rnav button .n{margin:0}
  .main{flex:1 1 auto;background:var(--panel);margin:10px 10px 10px 0;border-radius:20px;box-shadow:var(--e1);min-height:calc(100vh - 20px);height:calc(100vh - 20px);overflow:auto}
  .top{background:var(--panel);border-radius:20px 20px 0 0}
  .top>.tabs,.abar .ab-pri,.abar .ab-ver{display:none!important}
  .abar{padding:0 12px 0 8px;gap:8px}
  .abar .ab-t{flex:0 1 auto;margin:0 8px 0 4px;min-width:120px}
  #slist{padding-bottom:40px}
  .row.card{padding-left:20px;padding-right:20px}.row .th{width:40px;height:40px;border-radius:10px}.row .th svg.i{width:22px;height:22px}
  .row.card+.row.card::before{left:80px;right:20px}
  .day{padding:18px 20px 6px}.ev{padding-left:20px;padding-right:20px}
}
@media (prefers-reduced-motion:reduce){*{transition:none!important}}
</style></head><body>
<div id="sapp">
<aside class="rail" aria-label="Secrets">
  <div class="brand"><img class="lg" src="/secrets/icon.svg" alt="" width="40" height="40"><div><b>Secrets <em class="ab-ver" id="appver2" title="Secrets version" style="font-style:normal">v__APPVER__</em></b><span>Claude Control</span></div></div>
  <button class="btn new" type="button" data-a="new">__I_plus__<span>New secret</span></button>
  <nav class="rnav" role="tablist" aria-label="Secrets">__RNAV__</nav>
  <div class="sp"></div>
  <a class="rlink" href="/" id="shome">__I_cc__<span>Open Claude Control</span></a>
</aside>
<div class="main">
<div class="top">
  __SBAR__
  <div class="tabs" role="tablist" aria-label="Secrets">__TABS__</div>
</div>
<main id="slist">
  <div id="pane-you"><div id="you-list">__SK__</div></div>
  <div id="pane-send" hidden><div id="send-list">__SK__</div></div>
  <div id="pane-act" hidden><div id="act-list">__SK__</div></div>
</main>
</div></div>
<script type="application/json" id="boot">__BOOT__</script>
<script>if((function(){try{return JSON.parse(document.getElementById('boot').textContent).demo}catch(e){return false}})())document.getElementById('demo').hidden=false</script>
<script>__CLIENT__</script>
</body></html>"""
