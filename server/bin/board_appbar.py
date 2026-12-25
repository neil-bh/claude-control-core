"""board_appbar (0.90.0): ONE page header for every Claude Control app page (Files, Secrets, and the file viewer).

the owner, 21 Nov 2026: Secrets had a chevron back, the title, "v1.0.1", then ? and +; Files had a different arrow, no
version, and search + a 3-dots menu. They now share this pattern:

    [back or close]  Title  v1.4.0  [DEMO]  ................  [?]  [search]  [+ primary]  [3 dots, only where needed]

* the left button is the SAME arrow everywhere (ICONS["back"]) when the page was opened from Claude Control, and the
  same X (ICONS["x"]) when it stands alone;
* the app's own version is a small chip next to the title (never hidden in a menu); the Claude Control version lives in
  the app's footer or its 3-dots menu;
* actions sit on the right, in the order help, secondary icons, primary, overflow; the primary action is the one
  accent-coloured button (a round + on a phone, a labelled pill from 640 px up);
* the bar is 56 px high (64 px from 900 px up), every button is 44 x 44 on every width (a hit target on a phone), the
  title is 21 px / 600, focus is the same 2 px accent ring, and nothing in it is ever wider than the screen
  (the title truncates, the version and the DEMO flag never wrap).

Importers: board_files.py and board_secrets_app.py (page headers); board_viewer.py aligns its own header by CSS only.
Only the CSS is shared by name (`.abar`, `.ab-*`); the page keeps its own ids so its script can find the buttons.
The page must define --bar, --seg, --fg, --fg2, --hover, --press, --accent, --warn, --ui (all the apps do).
"""
import html as _html

import board_icons
import board_themes

# The icon set every app header draws from: one stroke (2 px, round caps), one 24 x 24 grid.
ICONS = board_icons.elements(board_icons.APPBAR)
_SVG_ATTR = 'viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"'


def svg(name):
    """The icon as an <svg class="i"> (the page defines svg.i{width:22px;height:22px})."""
    return '<svg class="i" ' + _SVG_ATTR + ">" + ICONS[name] + "</svg>"


def inner(name):
    """The icon's paths with their own stroke attributes, for an app whose script builds <svg> itself (Secrets)."""
    p = ICONS[name]
    attrs = 'fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"' + ("" if "stroke-width" in p else ' stroke-width="2"')
    return p.replace("<path ", "<path " + attrs + " ")


PBAR_CSS = r"""/* 0.111.0: ONE pane title bar for every popup, the hamburger menu's own: a bare round icon button at the left (X on a popup, back arrow in a sub-page), the title, an optional second line, a divider under it. Same height and padding everywhere. */
.pbar{flex:none;display:flex;align-items:center;gap:4px;min-height:56px;box-sizing:border-box;padding:8px 8px 8px 6px;border-bottom:1px solid var(--line)}
.pbar .pb-i{flex:none;width:40px;height:40px;padding:0;border:0;border-radius:50%;background:none;color:var(--fg2);display:grid;place-items:center;cursor:pointer;-webkit-tap-highlight-color:transparent}
.pbar .pb-i:hover{background:var(--hover);color:var(--fg)}.pbar .pb-i:active{transform:scale(.96)}.pbar .pb-i:focus-visible{outline:2px solid var(--accent,currentColor);outline-offset:-2px}
.pbar .pb-i svg{width:22px;height:22px}
@media (pointer:coarse){.pbar .pb-i{width:44px;height:44px}}
.pbar .pb-t{flex:1 1 auto;min-width:0;display:flex;flex-direction:column;line-height:1.25;padding-left:2px}
.pbar .pb-t b,.pbar .pb-t h2,.pbar .pb-t h3{margin:0;font:650 16px/1.25 var(--ui);color:var(--fg);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pbar .pb-t span.sub,.pbar .pb-t .sub{font-size:12px;color:var(--mut);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pbar .pb-a{flex:none;display:flex;align-items:center;gap:4px;margin-left:auto}
"""

CSS = PBAR_CSS + r"""
/* ---- the shared app header (board_appbar.py) ---- */
.abar{--ab-h:56px;display:flex;align-items:center;gap:2px;height:var(--ab-h);padding:0 8px 0 6px;min-width:0;box-sizing:border-box;border-bottom:1px solid var(--line)}
.abar .ab-i{flex:none;display:inline-flex;align-items:center;justify-content:center;width:44px;height:44px;padding:0;border:0;border-radius:50%;background:none;color:var(--fg2);cursor:pointer;text-decoration:none}
@media (hover:hover){.abar .ab-i:hover{background:var(--hover);color:var(--fg)}}
.abar .ab-i:active{background:var(--press)}
.abar .ab-i:focus-visible,.abar .ab-pri:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.abar .ab-t{flex:1 1 auto;min-width:0;display:flex;align-items:center;gap:8px;margin:0 0 0 4px;font:600 21px/1.2 var(--ui);letter-spacing:-.01em}
.abar .ab-name{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.abar .ab-ver{flex:none;font:600 11px/1.3 var(--ui);letter-spacing:.02em;padding:2px 7px;border-radius:999px;background:var(--seg);color:var(--fg2);white-space:nowrap}
.abar .ab-demo{flex:none;font:700 10px/1.3 var(--ui);letter-spacing:.06em;padding:2px 6px;border-radius:6px;background:var(--warn);color:#111}
.abar .ab-pri{flex:none;display:inline-flex;align-items:center;justify-content:center;gap:8px;width:44px;height:44px;padding:0;border:0;border-radius:50%;background:var(--accent);color:var(--bg,#fff);font:600 14px var(--ui);cursor:pointer;white-space:nowrap}
@media (hover:hover){.abar .ab-pri:hover{filter:brightness(1.06)}}
.abar .ab-pri:active{filter:brightness(.94)}
.abar .ab-pri[disabled]{opacity:.5;cursor:default}
.abar .ab-l{display:none}
.abar svg.i{width:22px;height:22px}
@media (min-width:640px){.abar .ab-pri.lab{width:auto;min-height:40px;padding:0 16px 0 12px;border-radius:999px;margin-left:4px}.abar .ab-pri.lab .ab-l{display:inline}.abar .ab-pri.lab svg.i{width:20px;height:20px}}
/* 0.105.0: the title keeps its words and the version chip gives way first (it ellipsizes), so a narrow bar never shows "F..." beside a whole "v1.5.0" */
.abar .ab-name{flex:0 0 auto;max-width:100%}.abar .ab-ver{flex:0 1 auto;min-width:0;overflow:hidden;text-overflow:ellipsis}
/* 0.110.0: on a phone the chip would only ever read "v..." beside DEMO and the buttons, so it is hidden (the full version is in the app's footer / About); the filled round action keeps the 12 px page gutter instead of sitting 4 px from the edge */
@media (max-width:520px){.abar .ab-ver{display:none}}
.abar>.ab-pri:last-child{margin-right:8px}
@media (min-width:640px){.abar>.ab-pri.lab:last-child{margin-right:8px}}
@media (max-width:340px){.abar{padding:0 2px;gap:0}.abar .ab-i,.abar .ab-pri{width:44px;height:44px}.abar .ab-t{margin-left:2px}}
@media (max-width:340px){.abar>.ab-pri:last-child{margin-right:10px}}
@media (max-width:300px){.abar .ab-t{font-size:17px;gap:4px}.abar .ab-ver{padding:2px 5px;font-size:10px}.abar .ab-demo{display:none}}
@media (prefers-reduced-motion:reduce){.abar *{transition:none!important}}
/* ---- 0.113.0: the shared app page parts (moved here from board_files.py unchanged, so Secrets uses the same ones): buttons, chips, tab strip, list rows with an icon tile, empty state, footer ---- */
.ib{flex:none;display:inline-flex;align-items:center;justify-content:center;width:44px;height:44px;padding:0;border:0;border-radius:50%;background:none;color:var(--fg2)}
@media (hover:hover){.ib:hover{background:var(--hover);color:var(--fg)}}
.ib:active{background:var(--press)}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;min-height:40px;padding:0 18px;border-radius:999px;border:1px solid var(--line2);background:var(--panel);color:var(--fg);font-weight:600;font-size:14px;white-space:nowrap}
.btn svg.i{width:20px;height:20px}.btn.pri{background:var(--accent);border-color:transparent;color:#fff}.btn.dz{color:var(--need);border-color:color-mix(in srgb,var(--need) 50%,transparent)}
.btn.pri.dz{background:var(--need);color:#fff}.btn[disabled]{opacity:.5;cursor:default}
/* the one button set (0.139.1): primary (.pri), secondary (plain), ghost (.ghost) and danger (.dz); .sm is the compact size; a touch screen always gets a 44 px target */
.btn.sm{min-height:34px;padding:0 12px;font-size:13px}.btn.ghost{background:none;border-color:transparent;color:var(--fg2)}
@media (pointer:coarse){.btn,.btn.sm{min-height:44px}}
@media (hover:hover){.btn:hover{filter:brightness(1.04)}}
.chip{display:inline-flex;align-items:center;gap:6px;min-height:34px;padding:0 12px;border-radius:999px;border:1px solid var(--line2);background:var(--panel);color:var(--fg2);font-size:13px;font-weight:500;white-space:nowrap}
.tabs{display:flex;gap:0;margin:0 12px 8px;padding:3px;border-radius:999px;background:var(--seg)}
.tabs button{position:relative;flex:1 1 auto;min-width:0;height:36px;border:0;border-radius:999px;background:none;color:var(--fg2);font-weight:600;font-size:13px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;padding:0 6px}
.tabs button[aria-selected=true]{background:var(--accent);color:var(--bg);box-shadow:var(--e1)}
@media (max-width:340px){.tabs{margin:0 12px 8px}.tabs button{font-size:12px;padding:0 4px}.tabs .n{margin-left:3px}}
.day{padding:16px 16px 6px;font-size:13px;font-weight:600;color:var(--fg2)}
.row{position:relative;display:flex;align-items:center;gap:14px;min-height:68px;padding:8px 4px 8px 16px;cursor:pointer;user-select:none;-webkit-user-select:none;outline-offset:-2px}
@media (hover:hover){.row:hover{background:var(--hover)}}
.row:active{background:var(--press)}
.th{position:relative;flex:none;width:48px;height:48px;border-radius:12px;overflow:hidden;display:flex;align-items:center;justify-content:center;color:var(--k,var(--mut));background:color-mix(in srgb,var(--k,var(--mut)) 15%,var(--panel))}
.th svg.i{width:24px;height:24px}
.nm{flex:1 1 auto;min-width:0}
.t{display:flex;min-width:0;font-size:15px;font-weight:500;color:var(--fg);line-height:1.3}
.t .st{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.t .ex{flex:none;white-space:nowrap}
.m{display:flex;align-items:center;gap:5px;margin-top:2px;font-size:12.5px;color:var(--mut);white-space:nowrap;overflow:hidden}
.m span{overflow:hidden;text-overflow:ellipsis}.m svg.i{width:14px;height:14px}
.m .pn{color:var(--accent)}.m .bad{color:var(--need)}
.row .ib{color:var(--mut)}
.empty{display:flex;flex-direction:column;align-items:center;gap:10px;padding:56px 24px;text-align:center;color:var(--mut)}
.empty .big{display:flex;align-items:center;justify-content:center;width:72px;height:72px;border-radius:22px;background:var(--panel2);color:var(--fg2)}
.empty .big svg.i{width:34px;height:34px}.empty .ecc{width:104px;height:104px;margin-bottom:-4px}.empty b{color:var(--fg);font-size:16px}.empty .eh{max-width:34ch;font-size:13px;line-height:1.45}
.foot{margin:18px 16px 0;padding-top:12px;border-top:1px solid var(--line);font-size:12.5px;color:var(--mut)}
.foot b{color:var(--fg2);font-weight:600}
/* ---- 0.122.0: the loading skeleton every app page paints with its first bytes: the page's own rows (same tile, same height) as shimmering blocks, so nothing moves when the content arrives. Tokens only; the shimmer stops for reduced motion. ---- */
.sk{pointer-events:none;cursor:default}
.sk .th,.sk i{background:linear-gradient(90deg,var(--panel2) 30%,var(--line) 50%,var(--panel2) 70%) 0 0/300% 100%;animation:skm 1.4s linear infinite}
.sk .th{color:transparent}
.sk i{display:block;height:12px;border-radius:6px}
.sk i+i{height:10px;margin-top:9px;width:42%}
.sk .nm i:first-child{width:56%}
.skl{overflow:hidden;max-height:calc(100vh - 150px)}
.skl .day.sk{padding-bottom:10px}.skl .day.sk i{width:64px;height:11px}
@keyframes skm{to{background-position:-300% 0}}
@media (prefers-reduced-motion:reduce){.sk .th,.sk i{animation:none}}
"""


# 0.117.0: the pieces Files and Secrets had copy-pasted, kept here once. Each page puts them where its own copy used to be
# (__BASE_CSS__ / __SHELL_CSS__ at the top of its <style>, __RAIL_CSS__ inside its own @media (min-width:900px) block), so the cascade
# order is unchanged; what is genuinely the app's (Files' storage meter, Secrets' count badges) stays in the app.
import os as _os
_TOKENS = open(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "board_tokens.css"), encoding="utf-8").read()
BASE_CSS = r"""__TOKENS__
:root{--bar:var(--bg);--seg:#e6e9f1;--accent2:#d9e6fb;--sel:#dce8fc;--press:rgba(16,19,28,.09);
--e1:0 1px 2px rgba(16,19,28,.08);--e2:0 2px 6px rgba(16,19,28,.08),0 12px 28px rgba(16,19,28,.12);--e3:0 4px 12px rgba(16,19,28,.12),0 28px 64px rgba(16,19,28,.24);
--ui:ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;--mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--seg:var(--panel2);--accent2:#1f3355;--sel:#1d2d4b;--press:rgba(255,255,255,.09);--e1:0 1px 2px rgba(0,0,0,.5);--e2:0 10px 28px rgba(0,0,0,.5);--e3:0 0 0 1px rgba(255,255,255,.06),0 30px 80px rgba(0,0,0,.66)}}
:root[data-theme=dark]{--seg:var(--panel2);--accent2:#1f3355;--sel:#1d2d4b;--press:rgba(255,255,255,.09);--e1:0 1px 2px rgba(0,0,0,.5);--e2:0 10px 28px rgba(0,0,0,.5);--e3:0 0 0 1px rgba(255,255,255,.06),0 30px 80px rgba(0,0,0,.66)}
*{box-sizing:border-box}[hidden]{display:none!important}
html{-webkit-text-size-adjust:100%;background:var(--bg)}
body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.45 var(--ui);overflow-x:hidden;-webkit-font-smoothing:antialiased;-webkit-tap-highlight-color:transparent}
button,input,select,textarea{font:inherit;color:inherit}button{cursor:pointer;touch-action:manipulation}
a{color:inherit;text-decoration:none}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px;border-radius:8px}
svg.i{width:22px;height:22px;flex:none;display:block}
"""
SHELL_CSS = r""".rail{display:none}
.main{flex:1 1 auto;min-width:0;display:flex;flex-direction:column}
.top{position:sticky;top:0;z-index:20;background:var(--bar);padding-top:env(safe-area-inset-top)}
"""
RAIL_CSS = r""".rail{display:flex;flex-direction:column;gap:6px;flex:none;width:256px;position:sticky;top:0;height:100vh;padding:14px 12px 12px;background:var(--bar)}
  .brand{display:flex;align-items:center;gap:12px;padding:4px 8px 10px}
  .brand .ab-ver{display:inline-block;vertical-align:middle;margin-left:6px;font:600 11px/1.3 var(--ui);letter-spacing:.02em;padding:2px 7px;border-radius:999px;background:var(--seg);color:var(--fg2)}
  .brand .lg{width:40px;height:40px;flex:none}.brand b{display:block;font-size:20px;line-height:1.1}.brand span{font-size:12px;color:var(--mut)}
  .rail .new{align-self:flex-start;margin:4px 0 10px 4px;height:52px;padding:0 22px 0 16px;border-radius:16px;box-shadow:var(--e1);background:var(--panel);border:1px solid var(--line);color:var(--fg);font-size:15px}
  .rnav{display:flex;flex-direction:column;gap:2px}
  .rnav button{display:flex;align-items:center;gap:14px;height:44px;padding:0 14px;border:0;border-radius:999px;background:none;color:var(--fg2);font-size:14.5px;font-weight:500;text-align:left}
  .rnav button span{flex:1}.rnav button[aria-selected=true]{background:var(--accent2);color:var(--fg);font-weight:600}
  @media (hover:hover){.rnav button:hover{background:var(--hover)}.rnav button[aria-selected=true]:hover{background:var(--accent2)}}
  .rstore{padding:12px 14px;font-size:12.5px;color:var(--mut);border-top:1px solid var(--line)}
  .rlink{display:flex;align-items:center;gap:12px;height:40px;padding:0 14px;border-radius:999px;color:var(--fg2);font-size:13.5px}
  @media (hover:hover){.rlink:hover{background:var(--hover)}}
  .rlink svg.i{width:20px;height:20px}"""


_HEAD = r"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover,interactive-widget=resizes-content"><meta name="color-scheme" content="dark light">
<base href="/"><title>__TITLE__</title>
<link rel="manifest" href="/__P__/manifest.webmanifest"><meta name="theme-color" content="#f6f7fb" media="(prefers-color-scheme: light)"><meta name="theme-color" content="#10141f" media="(prefers-color-scheme: dark)">
<meta name="mobile-web-app-capable" content="yes"><link rel="apple-touch-icon" href="/__P__/icon-192.png"><link rel="icon" type="image/png" sizes="32x32" href="/__P__/icon-32.png"><link rel="icon" type="image/svg+xml" href="/__P__/icon.svg">
<script>/* the same text size and theme as Claude Control on this device */
(function(){var d=document.documentElement,m=document.querySelector('meta[name=viewport]'),coarse=window.matchMedia&&matchMedia('(pointer:coarse)').matches;
  var z=1;try{z=+localStorage.getItem('board-zoom')||z}catch(e){}
  if(coarse&&m){z=Math.round(Math.max(.8,Math.min(2,z))*20)/20;m.setAttribute('content','initial-scale='+z+',minimum-scale='+z+',maximum-scale='+z+',user-scalable=no,viewport-fit=cover,interactive-widget=resizes-content')}
  d.classList.add('js');try{var q=new URLSearchParams(location.search).get('theme')||localStorage.getItem('board-theme');if(q==='dark'||q==='light')d.dataset.theme=q}catch(e){}})()</script>__STYLE_JS__"""


def page_head(title, prefix):
    """The <head> every app page shares (zoom and theme like Claude Control, PWA meta); the title and the /<prefix>/ manifest and icons differ."""
    return _HEAD.replace("__STYLE_JS__", board_themes.early_script()).replace("__TITLE__", title).replace("__P__", prefix)


def page_css(page, head=""):
    """Fill the shared placeholders of an app page (Files, Secrets)."""
    return (page.replace("__HEAD__", head).replace("__BASE_CSS__", BASE_CSS.rstrip("\n").replace("__TOKENS__", _TOKENS)).replace("__SHELL_CSS__", SHELL_CSS.rstrip("\n"))
            .replace("__RAIL_CSS__", RAIL_CSS.rstrip("\n")).replace("__APPBAR_CSS__", CSS))


def _a(s):
    return _html.escape(str(s), quote=True)


def button(icon, label, *, id=None, data=None, cls="", hidden=False, text=None):
    """One header button: an icon, an accessible name that is also its tooltip, optionally a visible label from 640 px up.
    data = {"f": "search"} adds data-f="search" (the page's own click routing)."""
    attrs = (' id="%s"' % _a(id) if id else "") + "".join(' data-%s="%s"' % (_a(k), _a(v)) for k, v in (data or {}).items())
    return ('<button class="%s" type="button"%s aria-label="%s" title="%s"%s>%s%s</button>'
            % (_a(cls), attrs, _a(label), _a(label), " hidden" if hidden else "", svg(icon) if icon else "",
               '<span class="ab-l">%s</span>' % _a(text) if text else ""))


def secondary(icon, label, **kw):
    return button(icon, label, cls=("ab-i " + kw.pop("cls", "")).strip(), **kw)


def primary(icon, label, *, text=None, **kw):
    """The page's one accent-coloured action (Upload, New secret). `text` makes it a pill from 640 px up."""
    return button(icon, label, cls=("ab-pri lab " if text else "ab-pri ") + kw.pop("cls", ""), text=text, **kw)


def bar(title, *, back_label, back_icon="back", back_data=None, back_id=None, back_cls="", title_id=None,
        version=None, version_id=None, version_title=None, demo_id=None, lead="", actions="", bar_id=None, bar_cls="", tag="header"):
    """The whole header. `lead` is raw HTML placed after the back button (Files' search-mode back), `actions` the buttons
    already built with secondary()/primary(), in the order help, secondary icons, primary, overflow."""
    ver = ('<span class="ab-ver"%s%s>v%s</span>' % (' id="%s"' % _a(version_id) if version_id else "",
                                                    ' title="%s"' % _a(version_title) if version_title else "", _a(version))) if version else ""
    demo = '<span class="ab-demo"%s hidden>DEMO</span>' % (' id="%s"' % _a(demo_id) if demo_id else "") if demo_id else ""
    return ('<%s class="abar %s"%s>%s%s<h1 class="ab-t"><span class="ab-name"%s>%s</span>%s%s</h1>%s</%s>'
            % (tag, _a(bar_cls), ' id="%s"' % _a(bar_id) if bar_id else "",
               button(back_icon, back_label, id=back_id, data=back_data, cls=("ab-i " + back_cls).strip()), lead,
               ' id="%s"' % _a(title_id) if title_id else "", _a(title), ver, demo, actions, tag))
