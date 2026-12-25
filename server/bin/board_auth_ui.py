"""board_auth_ui: the sign-in layer's screens (0.78.0, phase 3 of docs/plans/2026-11-20-auth.md). Python stdlib only; the logic is
in board_auth.py, this module only serves what a person sees. Nothing here decides who may do what: every button calls /api/auth/
and the board's own checks (board_auth.decide) answer.

What it serves
  GET /signin          the sign-in / enrol page (public class: no data in it; it reads /api/auth/status once it is loaded). First device
                       (@@HOST@@'s one-time code, recovery codes shown once, the authenticator with a QR drawn in the page), another device
                       (a short code to approve, polled until approved, then claimed), or "already signed in".
  STEPUP_JS            on every owner page (Overview, Files, Secrets) and /signin: the fetch layer that answers 403 stepup_required with a
                       sheet and retries once, sends 401 device_required to /signin, gates the app-download links, and exposes
                       window.boardAuth. With sign-in off it shows nothing.
  OWNER_JS             on the Overview only: the Settings > Security > "Devices and sign-in" row and sheet (this device, every device with
                       rename and revoke, approve a waiting device, the authenticator, sign out everywhere) and the "Pending approval" banner.
The clients are plain files (board_auth_client.js, board_auth_owner.js, board_signin.js, board_qr.js) read once and inlined, so the page makes no
other request and loads nothing from anywhere else.
"""
import html
import os
import re

import board_http
import board_themes

HERE = os.path.dirname(os.path.realpath(__file__))
VERSION = None  # set by the board: fn() -> the board's version string


def _read(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return f.read().replace("</script", "<\\/script")


def _script(*names):
    return "<script>" + "\n".join(_read(n) for n in names) + "</script>"


QR_JS = _read("board_qr.js")
CLIENT_JS = _read("board_auth_client.js")
STEPUP_JS = _script("board_auth_client.js")  # Files and Secrets pages: the step-up layer only
OWNER_JS = _script("board_qr.js", "board_auth_client.js", "board_auth_owner.js")  # the Overview: the layer, the QR drawer, the Devices sheet and banner
SIGNIN_JS = _read("board_signin.js")

CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src data: 'self'; "
       "font-src 'self'; manifest-src 'self'; base-uri 'self'; form-action 'none'")


def handle_get(h, path):
    """True when the request was /signin (and has been answered). The page is public: it holds no data and every call it makes is
    answered by /api/auth/, which checks the caller."""
    if path != "/signin":
        return False
    ver = re.sub(r"^v", "", (VERSION() if VERSION else "")).split("·")[0].strip()
    page = PAGE.replace("__TOKENS__", _TOKENS).replace("__STYLE_JS__", board_themes.early_script()).replace("__VER__", html.escape(ver)).replace("__JS__", QR_JS + "\n" + CLIENT_JS + "\n</script><script>\n" + SIGNIN_JS)
    board_http.send(h, 200, "text/html; charset=utf-8", page.encode(), (("Content-Security-Policy", CSP), ("Referrer-Policy", "no-referrer")))
    return True


import os as _os
_TOKENS = open(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "board_tokens.css"), encoding="utf-8").read()

PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover,interactive-widget=resizes-content"><meta name="color-scheme" content="dark light">
<title>Sign in</title>
<link rel="icon" type="image/png" sizes="32x32" href="/pwa/icon-32.png"><link rel="icon" type="image/svg+xml" href="/pwa/favicon.svg"><link rel="apple-touch-icon" sizes="180x180" href="/pwa/icon-180.png">
<meta name="theme-color" content="#f3f4f8" media="(prefers-color-scheme: light)"><meta name="theme-color" content="#07090f" media="(prefers-color-scheme: dark)">
<script>/* the same theme as Claude Control on this device */
(function(){var d=document.documentElement;try{var q=new URLSearchParams(location.search).get('theme')||localStorage.getItem('board-theme');if(q==='dark'||q==='light')d.dataset.theme=q}catch(e){}})()</script>
__STYLE_JS__<style>
__TOKENS__
:root{--e3:0 18px 50px -18px rgba(16,19,28,.28);--r3:14px;--r4:20px;--rf:999px;--ease:cubic-bezier(.2,.8,.2,1);--spring:cubic-bezier(.3,1.3,.5,1);
--ui:ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;--mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--e3:0 18px 50px -18px rgba(0,0,0,.7)}}
:root[data-theme=dark]{--e3:0 18px 50px -18px rgba(0,0,0,.7)}
*{box-sizing:border-box}[hidden]{display:none!important}
html{-webkit-text-size-adjust:100%;background:var(--bg)}
body{margin:0;min-height:100vh;min-height:100dvh;background:radial-gradient(1100px 520px at 50% -10%,color-mix(in srgb,var(--brand) 11%,transparent),transparent 70%),var(--bg);color:var(--fg);font:14px/1.5 var(--ui);overflow-x:hidden;-webkit-font-smoothing:antialiased;-webkit-tap-highlight-color:transparent}
button,input{font:inherit;color:inherit}code{font-family:var(--mono)}a{color:var(--accent)}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px;border-radius:8px}
.si-wrap{width:100%;max-width:500px;margin:0 auto;padding:max(18px,env(safe-area-inset-top)) 16px calc(28px + env(safe-area-inset-bottom))}
.si-top{display:flex;align-items:center;gap:12px;padding:8px 2px 18px}
.si-mark{flex:none;width:44px;height:44px;border-radius:13px;display:block;box-shadow:0 6px 18px -8px var(--brand)}
.si-top h1{margin:0;font-size:20px;font-weight:650;letter-spacing:-.015em;line-height:1.2}.si-top p{margin:1px 0 0;font-size:12.5px;color:var(--mut)}
.si-top>div{min-width:0;flex:1}
.si-pill{flex:none;padding:3px 11px;border-radius:var(--rf);font-size:12px;font-weight:650;background:var(--panel);border:1px solid var(--line2);color:var(--fg2)}
.si-pill.on{border-color:color-mix(in srgb,var(--work) 55%,var(--line2));color:var(--work)}.si-pill.warn{border-color:color-mix(in srgb,var(--warn) 55%,var(--line2));color:var(--warn)}
.si-card{background:var(--panel);border:1px solid var(--line2);border-radius:24px;padding:22px 20px 20px;box-shadow:var(--e3)}
.si-card.in{animation:si-in .34s var(--spring)}@keyframes si-in{from{opacity:0;transform:translateY(12px) scale(.985)}}
.si-card h2{margin:0 0 6px;font-size:21px;font-weight:700;letter-spacing:-.015em;line-height:1.25;outline:0}
.si-card .au-p{font-size:14px}
.si-cc{display:flex;align-items:center;gap:12px;margin:18px 6px 0}.si-cc img{flex:none;width:84px;height:84px}
.si-cc p{margin:0;padding:10px 14px;border-radius:16px 16px 16px 4px;background:var(--panel);border:1px solid var(--line2);font-size:13.5px;line-height:1.4;color:var(--fg2);text-wrap:balance}.si-cc b{color:var(--fg)}
.si-foot{margin:18px 4px 0;text-align:center;font-size:12px;color:var(--mut)}
.si-ico{display:flex;align-items:center;justify-content:center;width:56px;height:56px;border-radius:18px;margin:0 0 14px;background:color-mix(in srgb,var(--accent) 16%,var(--panel));color:var(--accent)}
.si-ico.ok{background:color-mix(in srgb,var(--work) 17%,var(--panel));color:var(--work)}.si-ico.warn{background:color-mix(in srgb,var(--need) 14%,var(--panel));color:var(--need)}
.si-steps{display:flex;gap:6px;list-style:none;margin:0 0 18px;padding:0}
.si-steps li{flex:1 1 0;min-width:0;display:flex;flex-direction:column;align-items:center;gap:4px;font-size:11.5px;font-weight:600;color:var(--mut);text-align:center;position:relative}
.si-steps li::before{content:"";position:absolute;top:11px;left:-50%;width:100%;height:2px;background:var(--line2);z-index:0}.si-steps li:first-child::before{display:none}
.si-steps li.done::before,.si-steps li.on::before{background:var(--accent)}
.si-steps i{position:relative;z-index:1;width:24px;height:24px;border-radius:50%;display:flex;align-items:center;justify-content:center;font:700 12px var(--ui);font-style:normal;background:var(--panel);border:2px solid var(--line2);color:var(--mut)}
.si-steps li.on i{border-color:var(--accent);color:var(--accent)}.si-steps li.done i{background:var(--accent);border-color:var(--accent);color:#fff}.si-steps li.on,.si-steps li.done{color:var(--fg2)}
.si-steps span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:100%}
.si-codes{list-style:none;margin:12px 0 4px;padding:0;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
.si-codes li{padding:10px 8px;border-radius:12px;background:var(--panel2);border:1px solid var(--line);font:600 14px/1.2 var(--mono);letter-spacing:.06em;text-align:center;user-select:all;overflow-wrap:anywhere}
.si-check{display:flex;align-items:center;gap:10px;margin:16px 0 0;font-size:14px;font-weight:600;cursor:pointer;min-height:44px}
.si-check input{flex:none;width:22px;height:22px;accent-color:var(--brand);margin:0}
.si-big{margin:16px 0 10px;padding:16px 10px;border-radius:18px;background:var(--panel2);border:1px solid var(--line2);text-align:center;font:700 34px/1.1 var(--mono);letter-spacing:.14em;text-indent:.14em;user-select:all;overflow-wrap:anywhere}
.si-wait{display:flex;align-items:center;gap:10px;margin:14px 0 0;font-size:13px;color:var(--fg2);flex-wrap:wrap}.si-wait #si-left{margin-left:auto;font-variant-numeric:tabular-nums;color:var(--mut)}
.si-dot{flex:none;width:10px;height:10px;border-radius:50%;background:var(--brand);animation:si-pulse 1.4s ease-in-out infinite}@keyframes si-pulse{50%{transform:scale(.6);opacity:.45}}
@media (max-width:420px){.si-big{font-size:28px}.si-card{padding:20px 16px 18px;border-radius:22px}.si-card h2{font-size:19px}.si-steps span{font-size:10.5px}}
@media (min-width:700px){.si-wrap{padding-top:max(8vh,24px)}}
@media (prefers-reduced-motion:reduce){.si-card.in,.si-dot{animation:none!important}}
</style></head><body>
<main class="si-wrap">
  <header class="si-top"><img class="si-mark" src="/pwa/icon-96.png" width="44" height="44" alt=""><div><h1>Claude Control</h1><p>Sign in</p></div><span class="si-pill" id="si-mode"></span></header>
  <section class="si-card in" id="flow" aria-live="polite"><div class="au-skel"></div></section>
  <div class="si-cc"><img src="/pwa/cc-wave.svg" width="84" height="84" alt=""><p><b>Hi, I'm CC.</b> I keep an eye on every Claude session on @@HOST@@.</p></div>
  <p class="si-foot">Claude Control v__VER__ · Tailscale only</p>
</main>
<noscript><p style="padding:16px">Signing in needs JavaScript.</p></noscript>
<script>__JS__</script>
</body></html>"""
