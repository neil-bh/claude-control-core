#!/usr/bin/env python3
"""board_http.send: gzip chosen or not, headers, Content-Length. Pure unit test with a fake handler; no sockets, no board."""
import gzip, io, os, sys

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "server", "bin"))
import board_http
fails = 0


def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1


class H:
    def __init__(self, ae=None):
        self.headers = {"Accept-Encoding": ae} if ae is not None else {}
        self.sent = []
        self.code = None
        self.wfile = io.BytesIO()

    def send_response(self, c): self.code = c
    def send_header(self, k, v): self.sent.append((k, v))
    def end_headers(self): pass
    def hd(self): return {k.lower(): v for k, v in self.sent}


big = (b"<p>hello board</p>\n" * 400)
small = b'{"ok":true}'

h = H("gzip, deflate"); board_http.send(h, 200, "text/html; charset=utf-8", big)
d = h.hd()
check("big text + gzip accepted -> gzip", d.get("content-encoding") == "gzip" and gzip.decompress(h.wfile.getvalue()) == big)
check("Content-Length is the compressed length", d["content-length"] == str(len(h.wfile.getvalue())) and len(h.wfile.getvalue()) < len(big))
check("Vary: Accept-Encoding", d.get("vary") == "Accept-Encoding")
check("default headers", d["cache-control"] == "no-store" and d["x-content-type-options"] == "nosniff" and d["referrer-policy"] == "no-referrer" and d["content-type"].startswith("text/html"))

h = H(); board_http.send(h, 200, "text/html", big)
check("no Accept-Encoding -> identity", "content-encoding" not in h.hd() and h.wfile.getvalue() == big and h.hd()["content-length"] == str(len(big)))
h = H("gzip;q=0"); board_http.send(h, 200, "text/html", big)
check("gzip;q=0 refused", "content-encoding" not in h.hd())
h = H("gzip"); board_http.send(h, 200, "application/json", small)
check("small body not gzipped", "content-encoding" not in h.hd() and h.wfile.getvalue() == small)
h = H("gzip"); board_http.send(h, 200, "application/octet-stream", os.urandom(5000))
check("binary never gzipped, no Vary", "content-encoding" not in h.hd() and "vary" not in h.hd())
h = H("gzip"); board_http.send(h, 200, "text/html", big, gzip_ok=False)
check("gzip_ok=False honoured", "content-encoding" not in h.hd() and h.wfile.getvalue() == big)
h = H("gzip"); board_http.send(h, 200, "image/png", big)
check("png not gzipped", "content-encoding" not in h.hd())
h = H("gzip"); board_http.send(h, 200, "text/css", big, (("Cache-Control", "no-cache"), ("Content-Security-Policy", "x")))
names = [k.lower() for k, _ in h.sent]
check("extra overrides Cache-Control, no duplicates, CSP kept", h.hd()["cache-control"] == "no-cache" and names.count("cache-control") == 1 and h.hd()["content-security-policy"] == "x")
h = H("gzip"); board_http.send(h, 403, "text/plain", b"no")
check("status code passes through", h.code == 403)
# board_http.json and board_http.redirect (they replaced ten _json/_send wrappers and six hand-built redirects)
h = H("gzip"); board_http.json(h, 404, {"ok": False, "error": "x"})
check("json: the body is json.dumps(obj).encode(), application/json, status passes through",
      h.code == 404 and h.wfile.getvalue() == b'{"ok": false, "error": "x"}' and h.hd()["content-type"] == "application/json"
      and h.hd()["cache-control"] == "no-store" and h.hd()["x-content-type-options"] == "nosniff")
h = H(); board_http.json(h, 200, {}, (("X-A", "1"),))
check("json: extra headers pass through", h.hd().get("x-a") == "1")
h = H(); board_http.redirect(h, 302, "/x?y=1")
check("redirect: Location, Cache-Control no-store, Content-Length 0, in that order", h.code == 302
      and h.sent == [("Location", "/x?y=1"), ("Cache-Control", "no-store"), ("Content-Length", "0")] and h.wfile.getvalue() == b"")
h = H(); board_http.redirect(h, 301, "/files/", cache=None)
check("redirect: cache=None leaves Cache-Control out (the two permanent redirects)", h.code == 301
      and h.sent == [("Location", "/files/"), ("Content-Length", "0")])

# 0.114.x: the routes that wrote their own headers all say nosniff and no-referrer (fake handler, no sockets)
import board_auth, board_control, board_routes_pages, board_term


class RH(H):
    def __init__(self, path="/"):
        super().__init__()
        self.path, self.close_connection, self.client_address = path, False, ("127.0.0.1", 1)

    def send(self, code, ctype, data):  # the board handler's own send(): it already sets both headers
        self.code = code


def both(h):
    d = h.hd()
    return d.get("x-content-type-options") == "nosniff" and d.get("referrer-policy") == "no-referrer"


h = RH(); board_auth.reply(h, 200, {"ok": True}, cookies=("a=b; Path=/",))
check("auth.reply: nosniff + no-referrer, body unchanged, cookies kept",
      both(h) and h.wfile.getvalue() == b'{"ok": true}' and h.hd()["set-cookie"] == "a=b; Path=/" and h.hd()["cache-control"] == "no-store")
h = RH(); board_term._plain(h, 407, "no Tailscale login")
check("term._plain: nosniff + no-referrer, body unchanged", both(h) and h.wfile.getvalue() == b"no Tailscale login" and h.code == 407)

board_control.allowed = lambda h: True
img_id = board_control.keep_img("image/png", b"\x89PNGfake")
h = RH("/api/control/img/" + img_id); board_routes_pages.handle_get(h, None)
check("img: nosniff + no-referrer, body unchanged", h.code == 200 and both(h) and h.wfile.getvalue() == b"\x89PNGfake")
h = RH("/api/control/tts/nope/0"); board_routes_pages.handle_get(h, None)
check("tts: nosniff + no-referrer (also on the 404 for an unknown piece)", h.code == 404 and both(h))
h = RH("/manifest.webmanifest"); board_routes_pages.handle_get(h, None)
check("pwa: nosniff + no-referrer, and the file is served", h.code == 200 and both(h) and len(h.wfile.getvalue()) > 50)


class Hub:
    streams = 0

    def get(self, demo, view):
        raise BrokenPipeError()  # the client went away: the stream ends after its headers


class Ctx:
    hub, max_streams = Hub(), 5


h = RH("/events"); board_routes_pages.handle_get(h, Ctx())
check("event-stream: nosniff added (no Content-Length, still no-store)", h.hd().get("content-type") == "text/event-stream"
      and h.hd().get("x-content-type-options") == "nosniff" and h.hd().get("cache-control") == "no-store" and "content-length" not in h.hd())

import glob, re
# every CSP string in the board sources uses only valid quoted sources (a rename once turned 'self' into 'h' inside one)
_ok = {"'self'", "'none'", "'unsafe-inline'", "'unsafe-eval'", "'strict-dynamic'", "'wasm-unsafe-eval'"}
_bad = []
for _f in glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "server", "bin", "*.py")):
    for _m in re.finditer(r"(?:default|script|style|img|font|connect|frame|media|object|form|base)-(?:src|ancestors|action|uri)[^\"\n]*", open(_f).read()):
        for _t in re.findall(r"'[^']*'", _m.group(0)):
            if _t not in _ok and not _t.startswith("'sha") and not _t.startswith("'nonce-"):
                _bad.append((os.path.basename(_f), _t))
check("CSP sources are all valid keywords", not _bad, str(_bad[:5]))
# every test that starts a board gives it a throwaway HOME (two did not, and their leaked boards ate Nell's real push receipts)
_nohome = [os.path.basename(f) for f in glob.glob(os.path.join(HERE, "test-*")) if "--serve" in open(f, errors="replace").read() and "HOME" not in open(f, errors="replace").read()]
check("every test that starts a board sets HOME", not _nohome, str(_nohome))
# the board's CSS is served from /static/, so a relative url(...) in it resolves under /static/ (the header picture broke that way)
_rel = []
for _f in glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "server", "bin", "*.css")):
    for _m in re.finditer(r"url\(\s*[\"']?([^)\"']+)", open(_f).read()):
        if not _m.group(1).startswith(("/", "data:", "#")):
            _rel.append((os.path.basename(_f), _m.group(1)))
check("no stylesheet uses a relative url()", not _rel, str(_rel[:5]))
print("OK" if not fails else f"FAIL: {fails}")
sys.exit(1 if fails else 0)
