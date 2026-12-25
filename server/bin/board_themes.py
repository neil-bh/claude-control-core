"""board_themes: the board's STYLES (24 Nov 2026), a second appearance axis next to light / dark. Python stdlib only.

Mode and style are independent. Mode (System / Light / Dark) is html[data-theme] and the 'board-theme' setting, as before.
Style is html[data-style] and the 'board-style' setting. There are six styles (the flagship, id "orbit", is "Tactile" since 26 Nov 2026: Claude Control as a hardware instrument, a metal faceplate with keys that press and one dot-matrix display; the id is kept from the two looks it replaced so saved settings still work); the first five: (Default, Bridge, then Signal Board, Deck Signal and Transit, 26 Nov 2026: design mocks B, C and F as tokens + type, no frame script):

    default   today's look. The attribute is absent and no extra file is ever fetched, so a Default page behaves exactly as before.
    bridge    a colour-block console look: its own tokens (the existing custom properties, redefined per mode), condensed
              caps headings, capsule buttons, status as blocks. One real stylesheet (board_theme_bridge.css) and three
              OFL typefaces (server/fonts/), served from here.

How a page gets it (no flash, no markup per style):
  * every page head carries early_script() (board_page, board_appbar.page_head, board_auth_ui). It runs before first paint,
    reads ?style= (a test / link override, never saved) or localStorage 'board-style', sets html[data-style] and, only when a
    style that has a file is chosen, writes that stylesheet's <link> into the head (document.write while the head is still
    being parsed, so painting waits for it; a script-added <link> afterwards, e.g. when the picker or a settings sync changes the style live; board:style fires when it has loaded).
  * window.boardStyle = {list, get(), set(id)} is the page-side API; the Settings picker calls set() then stores the choice
    with the page's normal store() (board_menu.py), so it syncs across devices through board_settings like the theme does.
  * the stylesheet is content-hashed: /theme/<id>-<sha8>.css (immutable) and the fonts at /theme/fonts/<name>.woff2.
    They hold no data and are the same for everybody, and the sign-in page (which has no owner yet) needs them, so they are public.
Phase 2 (24 Nov 2026): the frame (elbow, rail, bottom nav) is CSS on html[data-style=bridge] plus ONE small element, <nav id="bzf">,
that board_theme_bridge.js writes into the page only while Bridge is on (it shares the stylesheet's hash: /theme/bridge-<sha8>.js, and
the early script below fetches it and runs it as an inline element, because the app pages' CSP allows only inline scripts). Default pages carry no extra markup, and the script is never fetched for them.
"""
import hashlib
import json
import os
import re

import board_http

HERE = os.path.dirname(os.path.realpath(__file__))
FONT_DIR = os.path.join(HERE, "..", "fonts")
PREFIX = "/theme/"
CACHE = "public, max-age=31536000, immutable"
FONT_CACHE = "public, max-age=86400"
FONTS = ("antonio", "inter-tight", "plex-mono-400", "plex-mono-500", "plex-mono-600", "barlow-condensed-700", "barlow-condensed-800", "archivo", "plex-sans", "doto")

# id, display name, one line for the picker, swatch colours (card paint: field, 3 accents) per mode, theme-color per mode, css file
STYLES = (
    {"id": "default", "name": "Default", "blurb": "The familiar look: soft panels, blue accent",
     "swatch": {"dark": ["#07090f", "#6ba4ff", "#3fcf8e", "#ec8a63"], "light": ["#f3f4f8", "#2a78d6", "#08793f", "#cb5a32"]},
     "color": None, "css": None},
    {"id": "bridge", "name": "Bridge", "blurb": "Colour-block console, condensed caps",
     "swatch": {"dark": ["#000000", "#ff9900", "#9999ff", "#cc99cc"], "light": ["#f8f1e7", "#f29100", "#9c9cf2", "#c698c8"]},
     "color": {"dark": "#000000", "light": "#f8f1e7"}, "css": "board_theme_bridge.css", "js": "board_theme_bridge.js"},
    {"id": "signal", "name": "Signal Board", "blurb": "Black, off-white and signal yellow; flat blocks",
     "swatch": {"dark": ["#0a0a0a", "#ffd400", "#f4f4ef", "#a8a8a0"], "light": ["#f4f4ef", "#ffd400", "#0a0a0a", "#505050"]},
     "color": {"dark": "#0a0a0a", "light": "#f4f4ef"}, "css": "board_theme_signal.css"},
    {"id": "deck", "name": "Deck Signal", "blurb": "Paper and ink; orange only when you are needed",
     "swatch": {"dark": ["#15130f", "#ff6b24", "#4cc882", "#a39c8b"], "light": ["#f3eee3", "#f04e0a", "#17703f", "#5a5448"]},
     "color": {"dark": "#15130f", "light": "#f3eee3"}, "css": "board_theme_deck.css"},
    {"id": "transit", "name": "Transit", "blurb": "Station signage: white or black, one signal red",
     "swatch": {"dark": ["#000000", "#ff4d40", "#ffffff", "#b4b4b0"], "light": ["#ffffff", "#c8102e", "#111111", "#565652"]},
     "color": {"dark": "#000000", "light": "#ffffff"}, "css": "board_theme_transit.css"},
    {"id": "orbit", "name": "Tactile", "blurb": "A hardware instrument: one dot-matrix display, keys that press, lamps",
     "swatch": {"dark": ["#1a1c1d", "#7af7df", "#ffb52e", "#ff6a52"], "light": ["#d6d7d2", "#161d12", "#00705f", "#e2361c"]},
     "color": {"dark": "#1a1c1d", "light": "#d6d7d2"}, "css": "board_theme_orbit.css", "js": "board_theme_orbit.js"},
)
_BY_ID = {s["id"]: s for s in STYLES}
_FILES = {}   # "bridge-1a2b3c4d.css" -> bytes
_URL = {}     # "bridge" -> "/theme/bridge-1a2b3c4d.css"
_NAME = re.compile(r"^[a-z]+-[0-9a-f]{8}\.(css|js)$")


def ids():
    return [s["id"] for s in STYLES]


def valid(style_id):
    return style_id in _BY_ID


def get(style_id):
    return _BY_ID.get(style_id)


def _load():
    for s in STYLES:
        if not s["css"]:
            continue
        with open(os.path.join(HERE, s["css"]), "rb") as f:
            data = f.read()
        sha = hashlib.sha256(data)
        js = None
        if s.get("js"):  # phase 2: the frame's few lines of script share the stylesheet's hash, so one URL stem names both
            with open(os.path.join(HERE, s["js"]), "rb") as f:
                js = f.read()
            sha.update(js)
        stem = "%s-%s" % (s["id"], sha.hexdigest()[:8])
        _FILES[stem + ".css"] = data
        if js is not None:
            _FILES[stem + ".js"] = js
        _URL[s["id"]] = PREFIX + stem + ".css"


_load()


def url(style_id):
    """The hashed stylesheet URL of a style, or None (Default has no file)."""
    return _URL.get(style_id)


def public_list():
    """What the page needs to draw the picker: id, name, blurb, swatches, and whether it has a file."""
    return [{"id": s["id"], "name": s["name"], "blurb": s["blurb"], "swatch": s["swatch"]} for s in STYLES]


_EARLY = r"""<script data-inline>/* the board's style (Default, Bridge, Signal Board, Deck Signal or Transit) before first paint; the mode (light / dark) is set by the script above or below */
(function(){var d=document.documentElement,L=__LIST__,U=__URLS__,C=__COLORS__;
  function has(s){for(var i=0;i<L.length;i++)if(L[i].id===s)return true;return false}
  function pick(){var q=null;try{q=new URLSearchParams(location.search).get('style')||localStorage.getItem('board-style')}catch(e){}return q&&has(q)?q:'default'}
  function dark(){var t=d.dataset.theme;return t?t==='dark':!!(window.matchMedia&&matchMedia('(prefers-color-scheme:dark)').matches)}
  var first=true;/* true only while this script's first apply() runs: the only moment document.write is safe */
  function fire(){try{document.dispatchEvent(new CustomEvent('board:style',{detail:{style:window.boardStyle.get()}}))}catch(e){}}
  function bad(){try{var k='board-style-retry',t=+sessionStorage.getItem(k)||0;if(Date.now()-t<60000)return;sessionStorage.setItem(k,String(Date.now()))}catch(e){return}
    try{location.reload()}catch(e){}}/* a stale hash after a board restart: fetch the page again, once a minute at most */
  function load(s,cb){var u=U[s];if(!u)return cb&&cb();var l=document.querySelector('link[data-bstyle="'+s+'"]');
    if(l){if(!cb||l.sheet||l.getAttribute('data-ok'))return cb&&cb();l.addEventListener('load',cb);l.addEventListener('error',cb);return}
    if(first&&document.readyState==='loading'){try{document.write('<link rel="stylesheet" data-bstyle="'+s+'" href="'+u+'" onload="this.setAttribute(\'data-ok\',1)" onerror="window.boardStyle&&boardStyle.bad()">');return}catch(e){}}
    l=document.createElement('link');l.rel='stylesheet';l.href=u;l.setAttribute('data-bstyle',s);
    l.addEventListener('load',function(){l.setAttribute('data-ok','1');cb&&cb()});l.addEventListener('error',function(){bad();cb&&cb()});(document.head||d).appendChild(l)}
  function metas(s){var ms=document.querySelectorAll('meta[name=theme-color]');
    for(var i=0;i<ms.length;i++){var m=ms[i];if(!m.hasAttribute('data-orig'))m.setAttribute('data-orig',m.content);
      var c=C[s];if(!c){m.content=m.getAttribute('data-orig');continue}
      var med=m.media||'';m.content=/dark/.test(med)?c.dark:/light/.test(med)?c.light:(dark()?c.dark:c.light)}}
  var jl={};function js(s){if(jl[s]||!U[s])return;jl[s]=1;try{fetch(U[s].replace(/css$/,'js')).then(function(r){if(!r.ok){bad();return ''}return r.text()}).then(function(t){if(t){var e=document.createElement('script');e.textContent=t;(document.head||d).appendChild(e)}}).catch(function(){})}catch(e){}}/* the frame's script, run as an inline element so the app pages' script-src 'unsafe-inline' CSP needs no change */
  function apply(s,cb){if(!has(s))s='default';if(s==='default'){delete d.dataset.style;metas(s);return cb&&cb()}load(s,cb);js(s);d.dataset.style=s;metas(s)}
  window.boardStyle={list:L,get:function(){return d.dataset.style||'default'},
    bad:bad,set:function(s){apply(s,fire)}};/* board:style fires once the stylesheet is in (or at once for Default), so colour caches read the new palette */
  apply(pick());first=false;
  document.addEventListener('DOMContentLoaded',function(){metas(window.boardStyle.get())});
  document.addEventListener('board:theme',function(){metas(window.boardStyle.get())});
})()</script>"""

_EARLY_CACHE = []


def early_script():
    """The head script every page carries (after the theme script, so the mode is known). Built once; the stylesheet URL carries its hash."""
    if not _EARLY_CACHE:
        urls = {k: v for k, v in _URL.items()}
        colors = {s["id"]: s["color"] for s in STYLES if s["color"]}
        _EARLY_CACHE.append(_EARLY.replace("__LIST__", json.dumps(public_list(), separators=(",", ":")))
                            .replace("__URLS__", json.dumps(urls, separators=(",", ":")))
                            .replace("__COLORS__", json.dumps(colors, separators=(",", ":"))))
    return _EARLY_CACHE[0]


def serve(h, path):
    """GET /theme/...: the stylesheet for a hash this server holds, or a font. Public (no data in either)."""
    name = path[len(PREFIX):]
    if name.startswith("fonts/"):
        base = name[len("fonts/"):]
        stem = base[:-len(".woff2")] if base.endswith(".woff2") else ""
        if stem in FONTS:
            try:
                with open(os.path.join(FONT_DIR, stem + ".woff2"), "rb") as f:
                    return board_http.send(h, 200, "font/woff2", f.read(), (("Cache-Control", FONT_CACHE),))
            except OSError:
                pass
        return board_http.send(h, 404, "text/plain; charset=utf-8", b"not found\n")
    data = _FILES.get(name) if _NAME.match(name) else None
    if data is None:
        return board_http.send(h, 404, "text/plain; charset=utf-8", b"not found\n")
    ctype = "application/javascript; charset=utf-8" if name.endswith(".js") else "text/css; charset=utf-8"
    return board_http.send(h, 200, ctype, data, (("Cache-Control", CACHE),))
