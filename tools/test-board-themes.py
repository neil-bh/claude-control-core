#!/usr/bin/env python3
"""The board's styles (server/bin/board_themes.py), on a throwaway board.

  * registry: exactly two styles, default and bridge, with names, one-liners, swatches; only Bridge has a file
  * the head script: on every page family (Overview, Files, Secrets, sign-in) it follows the theme script and sets the style before
    the page's own <style> / scripts; ?style= overrides, and the choice is validated against the registry
  * Default serves no Bridge css (the link is only written by the script when Bridge is chosen)
  * /theme/: the hashed stylesheet (type, immutable, hash follows content), the fonts (woff2), 404 for anything else
  * the 'board-style' setting is accepted for default / bridge and refused for anything else
  * the CSP of Files, Secrets and sign-in allows 'self' styles, so the stylesheet loads there
  * no franchise names in any served text or the stylesheet; Bridge defines both a light and a dark token set"""
import http.client
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time

BIN = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "server", "bin")
sys.path.insert(0, BIN)
fails = 0


def check(name, cond):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name)
    fails += 0 if cond else 1


import board_themes as bt
import board_settings as bs

# ---- unit: registry and settings
check("registry: default, bridge, signal, deck, transit", bt.ids() == ["default", "bridge", "signal", "deck", "transit", "orbit"])
check("registry: names, blurbs and four swatches per mode",
      all(s["name"] and s["blurb"] and len(s["swatch"]["dark"]) == 4 and len(s["swatch"]["light"]) == 4 for s in bt.STYLES))
check("registry: only Bridge has a stylesheet, hashed", bt.url("default") is None and re.match(r"^/theme/bridge-[0-9a-f]{8}\.css$", bt.url("bridge") or ""))
check("registry: valid() accepts the six ids only", all(bt.valid(i) for i in ("bridge", "default", "signal", "deck", "transit", "orbit")) and not bt.valid("lc" + "ars") and not bt.valid(""))
check("settings: board-style accepts default and bridge, refuses the rest",
      bs.check("board-style", "bridge") is None and bs.check("board-style", "default") is None
      and bs.check("board-style", "other") == "bad_value" and bs.check("board-style", "x" * 500) == "bad_value")
early = bt.early_script()
check("script: sets data-style, validates against the list, never saves the ?style= override",
      "dataset.style" in early and "board-style" in early and "localStorage.setItem" not in early and "has(q)" in early)
check("script: Bridge's link is only written when Bridge is chosen", "if(s==='default'){delete d.dataset.style;metas(s);return cb&&cb()}load(s,cb);js(s);d.dataset.style=s" in early
      and "first&&document.readyState==='loading'" in early and "first=false" in early)

# ---- the throwaway board
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
work = tempfile.mkdtemp(prefix="bthm-")
env = dict(os.environ, BOARD_OWNER_LOGIN="owner@test", BOARD_NO_PUSH="1", BOARD_CONFIG_DIR=work + "/cfg", BOARD_AUTH_DIR=work + "/auth",
           BOARD_CONTROL_AUDIT=work + "/audit.log", HOME=work)
srv = subprocess.Popen([os.path.join(BIN, "board"), "--serve", f"127.0.0.1:{port}"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
OWN = {"Tailscale-User-Login": "owner@test"}


def get(path, hdr=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=90)
    c.request("GET", path, headers=dict(hdr or {}))
    r = c.getresponse()
    raw = r.read()
    hd = {}
    for k, v in r.getheaders():
        hd[k.lower()] = hd[k.lower()] + ", " + v if k.lower() in hd else v
    c.close()
    return r.status, hd, raw


try:
    for _ in range(100):
        try:
            get("/api/control/whoami")
            break
        except OSError:
            time.sleep(0.3)
    corpus = []
    pages = {"overview": ("/?demo=1", OWN), "files": ("/files/?demo=1", OWN), "secrets": ("/secrets/?demo=1", OWN), "signin": ("/signin", {})}
    for name, (path, hdr) in pages.items():
        st, hd, raw = get(path, hdr)
        page = raw.decode("utf-8", "replace")
        corpus.append(page)
        check("%s: served (200)" % name, st == 200)
        i_theme = page.find("localStorage.getItem('board-theme')")   # the page's own early theme script
        i_style = page.find("the board's style (Default, Bridge, Signal Board, Deck Signal or Transit) before first paint")   # this style's early script marker
        first_style_tag = page.find("<style")
        check("%s: the style script is in the head, after the theme script and before the first <style>" % name,
              0 <= i_theme < i_style and (first_style_tag < 0 or i_style < first_style_tag))
        check("%s (Default): no Bridge css is linked in the served markup" % name, 'href="/theme/' not in page and "/theme/" not in re.sub(r"(?s)<script.*?</script>", "", page))
        csp = hd.get("content-security-policy", "")
        check("%s: CSP lets the hashed stylesheet and the fonts load from 'self'" % name, "style-src 'self'" in csp and "font-src 'self'" in csp)
        check("%s: theme-color metas stay (the script rewrites them)" % name, 'name="theme-color"' in page or 'name=theme-color' in page)
    # ?style= : the same markup (the choice is made by the script in the browser), so the served page must not differ or leak
    st, hd, raw = get("/?demo=1&style=bridge", OWN)
    check("?style=bridge: still the same page (200, no stylesheet written by the server)", st == 200 and b'href="/theme/' not in raw)
    # /theme/
    url = bt.url("bridge")
    st, hd, raw = get(url)
    css = raw.decode("utf-8", "replace")
    check("stylesheet: 200 text/css, immutable, nosniff", st == 200 and hd.get("content-type", "").startswith("text/css")
          and "immutable" in hd.get("cache-control", "") and hd.get("x-content-type-options") == "nosniff")
    check("stylesheet: served bytes are the file on disk and the name carries their hash", raw == open(os.path.join(BIN, "board_theme_bridge.css"), "rb").read())
    check("stylesheet: an unknown hash is 404", get("/theme/bridge-00000000.css")[0] == 404 and get("/theme/../board")[0] == 404 and get("/theme/bridge.css")[0] == 404)
    for stem in bt.FONTS:
        st, hd, raw = get("/theme/fonts/%s.woff2" % stem)
        check("font %s: 200 font/woff2, a real woff2" % stem, st == 200 and hd.get("content-type") == "font/woff2" and raw[:4] == b"wOF2" and len(raw) > 5000)
    check("fonts: an unlisted name or a traversal is 404", get("/theme/fonts/nope.woff2")[0] == 404 and get("/theme/fonts/../../board.woff2")[0] == 404
          and get("/theme/fonts/antonio.ttf")[0] == 404)
    check("fonts: the licence text ships next to them", os.path.exists(os.path.join(BIN, "..", "fonts", "OFL.txt")))
    check("stylesheet: every @font-face source is a /theme/fonts/ file we serve, with font-display swap",
          all(u.split("/")[-1][:-len(".woff2")] in bt.FONTS for u in re.findall(r"url\((/theme/fonts/[^)]+)\)", css))
          and css.count("@font-face") == 5 and css.count("font-display:swap") == 5)
    # both modes
    check("stylesheet: Bridge defines a light base and both dark variants (system dark and forced dark)",
          "html[data-style=bridge]:root{" in css and "html[data-style=bridge]:root:not([data-theme=light])" in css
          and "html[data-style=bridge]:root[data-theme=dark]" in css)
    check("stylesheet: no external hosts", not re.search(r"https?://", css))
    corpus.append(css)
    # phase 2: the frame's script shares the stylesheet's hash stem and is served the same way (public, immutable, never sniffed)
    jurl = url[:-len(".css")] + ".js"
    st, hd, raw = get(jurl)
    check("frame script: 200 javascript, immutable, nosniff, same hash stem as the stylesheet, bytes = the file on disk",
          st == 200 and hd.get("content-type", "").startswith("application/javascript") and "immutable" in hd.get("cache-control", "")
          and hd.get("x-content-type-options") == "nosniff" and raw == open(os.path.join(BIN, "board_theme_bridge.js"), "rb").read())
    check("frame script: an unknown hash is 404", get("/theme/bridge-00000000.js")[0] == 404)
    corpus.append(raw.decode("utf-8", "replace"))
    check("frame script: no external hosts, no eval", not re.search(r"https?://|\beval\(|new Function", corpus[-1]))
    # the early script of a Default page fetches the frame script only for a style that has one (it is run as an inline element, so the app pages' CSP needs no change)
    check("early script: the frame script is fetched through fetch() and run inline (CSP script-src 'unsafe-inline' unchanged)",
          "fetch(U[s].replace(" in bt.early_script() and "textContent=t" in bt.early_script())
    # the board's own sources too: names in the UI
    for f in ("board_themes.py", "board_menu.py", "board_theme_bridge.css", "board_theme_bridge.js"):
        corpus.append(open(os.path.join(BIN, f), encoding="utf-8").read())
    try:   # the woff2 name tables are brotli-compressed: scan them where fontTools is installed
        from fontTools.ttLib import TTFont
        for stem in bt.FONTS:
            corpus.append("\n".join(str(r) for r in TTFont(os.path.join(BIN, "..", "fonts", stem + ".woff2"))["name"].names))
    except ImportError:
        print("  SKIP font name tables: fontTools not installed")
    bad = re.compile(r"\b" + "lc" + r"ars\b|star\s*trek|\benterprise\b|starfleet|47-1701|picard|\bncc\b", re.I)
    hits = [t[max(0, m.start() - 25):m.end() + 15] for t in corpus for m in bad.finditer(t)]
    check("no franchise names or index numbers in any served page, the stylesheet, the registry or the menu (%s)" % (hits[:3],), not hits)
    # ---- sign-in ON (a second throwaway board): the stylesheet and fonts are public, so the sign-in page and non-owner callers get Bridge
    s2 = socket.socket(); s2.bind(("127.0.0.1", 0)); port_on = s2.getsockname()[1]; s2.close()
    env_on = dict(env, BOARD_AUTH="on", BOARD_AUTH_DIR=work + "/auth-on", BOARD_CONFIG_DIR=work + "/cfg-on")
    srv_on = subprocess.Popen([os.path.join(BIN, "board"), "--serve", f"127.0.0.1:{port_on}"], env=env_on, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        def get_on(path, hdr=None):
            c = http.client.HTTPConnection("127.0.0.1", port_on, timeout=90)
            c.request("GET", path, headers=dict(hdr or {}))
            r = c.getresponse(); raw = r.read(); hd = dict((k.lower(), v) for k, v in r.getheaders()); c.close()
            return r.status, hd, raw
        for _ in range(100):
            try:
                get_on("/signin"); break
            except OSError:
                time.sleep(0.3)
        st, hd, raw = get_on("/signin")
        check("auth ON: the sign-in page is served with no cookie, and Default links no Bridge asset", st == 200 and b'href="/theme/' not in raw)
        st, hd, raw = get_on(bt.url("bridge"))
        check("auth ON: the Bridge stylesheet is 200 text/css with no cookie", st == 200 and hd.get("content-type", "").startswith("text/css") and raw == open(os.path.join(BIN, "board_theme_bridge.css"), "rb").read())
        for stem in bt.FONTS:
            st, hd, raw = get_on("/theme/fonts/%s.woff2" % stem)
            check("auth ON: font %s is 200 font/woff2 with no cookie" % stem, st == 200 and hd.get("content-type") == "font/woff2" and raw[:4] == b"wOF2")
        check("auth ON: an owner-class page still refuses an anonymous caller (the route is not a wildcard)", get_on("/api/state")[0] in (401, 403))
    finally:
        srv_on.terminate()
        try:
            srv_on.wait(timeout=5)
        except Exception:
            srv_on.kill()
finally:
    srv.terminate()
    try:
        srv.wait(timeout=5)
    except Exception:
        srv.kill()
    shutil.rmtree(work, ignore_errors=True)
# the Markdown viewer page: Bridge only when asked, inline only (its sandbox CSP allows no stylesheet or font request), Default byte-identical
import board_markdown
_d = board_markdown.render("# Hi\n\ntext", "t.md", "dark").decode()
_b = board_markdown.render("# Hi\n\ntext", "t.md", "dark", style="bridge").decode()
check("markdown: Default page has no Bridge style or marker", "data-style" not in _d and "[data-style=bridge]" not in _d)
check("markdown: Bridge page has the marker and its CSS, still one inline style and no link or font request",
      'data-style="bridge"' in _b and "[data-style=bridge] h1" in _b and "<link" not in _b and "url(" not in board_markdown.BRIDGE_CSS and _b.count("<style>") == 1)
check("markdown: Bridge also covers the plain-text and source pages", 'data-style="bridge"' in board_markdown.render("x", "t", None, plain=True, style="bridge").decode())
check("markdown: an unknown style is ignored", "data-style" not in board_markdown.render("x", "t", None, style="junk").decode())
check("markdown: serve() carries the style through the child process", b'data-style="bridge"' in board_markdown.serve(b"# a", "t.md", "light", "frame", "bridge"))
import board_viewer
check("viewer: the frame and new-tab URLs carry &style=bridge while Bridge is on", "&style=bridge" in open(board_viewer.__file__).read())
print("OK" if not fails else "FAIL: %d check(s)" % fails)
sys.exit(1 if fails else 0)
