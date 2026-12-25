#!/usr/bin/env python3
"""The owner's page and its hashed static files (server/bin/board_static.py), on a throwaway board.

  * the owner's page references /static/js-<sha8>.js and css-<sha8>.css, is far smaller than the old inline page, and the
    inline remainder has no large script left; a visitor never gets the page (403 since 0.111.0) or any file
  * every referenced file: 200 for the owner with `private, max-age=31536000, immutable`, gzip when accepted, the right
    type; 403 for a visitor (even for a name that does not exist), 404 for the owner on an unknown or non-hash name
  * the hash follows the content (unit: a changed block gets a new name, the same block the same name); the number of
    files is capped, past it a block stays inline
  * the page carries the retry-once guard for a stale page, and the CSP allows 'self' scripts next to the inline rule
  * warm vs cold bytes: a second load costs the page alone"""
import gzip
import hashlib
import http.client
import os
import re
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


s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
work = tempfile.mkdtemp(prefix="bstat-")
env = dict(os.environ, BOARD_OWNER_LOGIN="owner@test", BOARD_NO_PUSH="1", BOARD_CONFIG_DIR=work + "/cfg", BOARD_AUTH_DIR=work + "/auth",
           BOARD_CONTROL_AUDIT=work + "/audit.log", HOME=work)  # HOME: a throwaway state dir, never the real one
srv = subprocess.Popen([os.path.join(BIN, "board"), "--serve", f"127.0.0.1:{port}"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
OWN = {"Tailscale-User-Login": "owner@test"}
VIS = {"Tailscale-User-Login": "someone@else"}


def get(path, hdr=None, gz=False):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=90)
    h = dict(hdr or {})
    if gz:
        h["Accept-Encoding"] = "gzip"
    c.request("GET", path, headers=h)
    r = c.getresponse()
    raw = r.read()
    hd = {}
    for k, v in r.getheaders():  # a header sent twice (the CSP is) is kept whole, joined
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
    st, hd, raw = get("/?demo=1", OWN, gz=True)
    page = gzip.decompress(raw).decode() if hd.get("content-encoding") == "gzip" else raw.decode()
    refs = re.findall(r'(?:src|href)="(/static/(?:js|css)-[0-9a-f]{8}\.(?:js|css))"', page)
    check("owner page: 200 and references hashed files", st == 200 and len(refs) >= 5)
    check("owner page: references both scripts and styles", any(r.endswith(".js") for r in refs) and any(r.endswith(".css") for r in refs))
    big = [m.group(1) for m in re.finditer(r"<script>(.*?)</script>", page, re.S) if len(m.group(1)) > 12000]
    check("owner page: no large inline script is left (only the settings seed and small blocks)", not big)
    check("owner page: boot data and the settings seed stay inline (per request)", 'id="boot"' in page and "window.__BSET=" in page)
    check("owner page: much smaller than the old ~1.25 MB inline page", len(page) < 600000)
    check("owner page: the stale-page guard is there", "__ccAssetErr" in page and 'onerror="__ccAssetErr()"' in page)
    check("owner page: still no-store", "no-store" in hd.get("cache-control", ""))
    csp = hd.get("content-security-policy", "")
    check("CSP: scripts and styles from 'self' and inline, default none", "script-src 'self' 'unsafe-inline';" in csp
          and "style-src 'self' 'unsafe-inline';" in csp and "default-src 'none'" in csp)
    check("order: the settings/boardApi head script runs before every external file", page.index("window.__BSET=") < page.index(refs[0]))
    asset_bytes = 0
    all_ok = True
    for ref in dict.fromkeys(refs):
        st, h, body = get(ref, OWN, gz=True)
        plain = gzip.decompress(body) if h.get("content-encoding") == "gzip" else body
        asset_bytes += len(body)
        ctype_ok = ("javascript" in h.get("content-type", "")) if ref.endswith(".js") else ("text/css" in h.get("content-type", ""))
        ok = (st == 200 and h.get("cache-control") == "private, max-age=31536000, immutable" and h.get("content-encoding") == "gzip"
              and h.get("x-content-type-options") == "nosniff" and ctype_ok and len(plain) > 3000)
        all_ok = all_ok and ok and get(ref, VIS)[0] == 403
    check("every file: owner 200, immutable private cache, gzip, right type; visitor 403", all_ok)
    check("a visitor is refused an unknown name too (403, nothing to probe)", get("/static/js-00000000.js", VIS)[0] == 403)
    check("the owner gets 404 for an unknown hash and for a name that is not a hash",
          get("/static/js-00000000.js", OWN)[0] == 404 and get("/static/../board", OWN)[0] == 404 and get("/static/js-zz.js", OWN)[0] == 404)
    check("no sign-in header at all: refused", get(refs[0])[0] == 403)
    vst, vh, vraw = get("/?demo=1", VIS)
    check("a visitor's page (403 when sign-in is on; the read-only page when off) has no static reference and no owner code",
          vst in (200, 403) and b"/static/" not in vraw and b"boardControl=" not in vraw)
    whole = page
    for ref in dict.fromkeys(refs):
        whole += get(ref, OWN)[2].decode()
    check("page + files carry the app, the controls, the menu and the names sheet",
          all(x in whole for x in ("boardControl=", "boardApp", "secretsbtn", "ctl-toast", "namesheet")))
    page_gz = len(raw)
    print("  INFO cold = %d bytes (page %d + %d files %d); warm = %d bytes (page only)" % (
        page_gz + asset_bytes, page_gz, len(set(refs)), asset_bytes, page_gz))
    check("warm load is under a third of the cold load", page_gz * 3 < page_gz + asset_bytes)
    import board_static as bs
    a = bs._register("script", "var a=1;" * 1000)
    b = bs._register("script", "var a=1;" * 1000)
    c = bs._register("script", "var a=2;" * 1000)
    check("unit: same content, same name; changed content, a new name",
          a == b and a != c and a[3:11] == hashlib.sha256(("var a=1;" * 1000).encode()).hexdigest()[:8])
    chunk = "<p>x</p><script>" + "var q=1;" * 1000 + "</script><script>small()</script>"
    out = bs.externalize("<html>" + chunk + "</html>", [chunk])
    check("unit: a big block is replaced, a small one stays inline, an absent chunk changes nothing",
          "/static/js-" in out and "small()" in out and "var q=1;" not in out and bs.externalize("<html></html>", [chunk]) == "<html></html>")
    bs.MAX_ASSETS = len(bs._ASSETS)
    check("unit: past the cap, a new block stays inline (no unbounded files)", bs._register("script", "var z=9;" * 1000) is None)
finally:
    srv.terminate()
    try:
        srv.wait(timeout=5)
    except Exception:
        srv.kill()
print("OK" if not fails else "FAIL: %d check(s)" % fails)
sys.exit(1 if fails else 0)
