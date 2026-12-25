"""The owner's Overview, with its large static scripts and styles moved out of the page into content-hashed files.

The page was ~1.25 MB of inline HTML/CSS/JS, sent no-store on every load. Its big <script> and <style> blocks never change
between requests, so for the owner (and only the owner) externalize() swaps each of them for a reference to
/static/<kind>-<sha8>.js|css, a file served owner-only with `Cache-Control: private, max-age=31536000, immutable`. A repeat
load then costs the dynamic remainder only (the head script with the settings, the boot JSON, the markup).

Safety, by construction:
  * Only blocks found inside the explicit static chunks the caller names are moved, and only when that exact text is found
    in the page: a block with a per-request part (the head settings script, the Android entry) is never in a chunk, so it
    stays inline and no per-request file can ever be minted. At most MAX_ASSETS files exist; past that, blocks stay inline.
  * The URL carries the sha-256 of the content, so a new build is a new URL (nothing stale is ever served for a hash) and
    the page itself stays no-store. An old page (back button, another tab) whose hash this server no longer has gets a 404
    and reloads itself once a minute at most (__ccAssetErr), which fetches the new page.
  * Served only to the owner (the same check as the page): a visitor gets 403 and the visitor's page stays fully inline.
  * Execution order is the document order of the original: classic blocking scripts, same positions, same 'use strict' scope.
The Content-Security-Policy is unchanged for inline code; script-src and style-src each gain 'self' (the files are same-origin
and owner-only; inline code was already allowed, so no new way to run attacker text is opened)."""
import hashlib
import re

import board_http

MIN_BLOCK = 4000   # smaller blocks stay inline: a request would cost more than the bytes
MAX_ASSETS = 64
PREFIX = "/static/"
CACHE = "private, max-age=31536000, immutable"
_BLOCK = re.compile(r"<(script|style)>(.*?)</\1>", re.S)
_ASSETS = {}       # "js-1a2b3c4d.js" -> (content type, bytes)
_MEMO = {}         # chunk text -> [(block text, replacement tag)]
_ERR = ("<script>window.__ccAssetErr=function(){try{var k='cc-asset-retry',t=+sessionStorage.getItem(k)||0;"
        "if(Date.now()-t>60000){sessionStorage.setItem(k,String(Date.now()));location.reload()}}catch(e){}}</script>")
_NAME = re.compile(r"^(js|css)-[0-9a-f]{8}\.\1$")


def _register(kind, body):
    ext = "js" if kind == "script" else "css"
    data = body.encode("utf-8")
    name = "%s-%s.%s" % (ext, hashlib.sha256(data).hexdigest()[:8], ext)
    if name not in _ASSETS:
        if len(_ASSETS) >= MAX_ASSETS:
            return None
        _ASSETS[name] = ("text/javascript; charset=utf-8" if ext == "js" else "text/css; charset=utf-8", data)
    return name


def _blocks(chunk):
    out = _MEMO.get(chunk)
    if out is None:
        out = []
        for m in _BLOCK.finditer(chunk):
            kind, body = m.group(1), m.group(2)
            if len(body) < MIN_BLOCK:
                continue
            name = _register(kind, body)
            if not name:
                continue
            tag = ('<script src="%s%s" onerror="__ccAssetErr()"></script>' if kind == "script"
                   else '<link rel="stylesheet" href="%s%s" onerror="__ccAssetErr()">') % (PREFIX, name)
            out.append((m.group(0), tag))
        if len(_MEMO) < 16:
            _MEMO[chunk] = out
    return out


def externalize(page, chunks):
    """`page` with every large static block of `chunks` replaced by a reference to its hashed file (the owner's page only)."""
    first = True
    for chunk in chunks:
        for text, tag in _blocks(chunk):
            at = page.find(text)
            if at < 0:
                continue
            if first:
                tag, first = _ERR + tag, False
            page = page[:at] + tag + page[at + len(text):]
    return page


def serve(h, path, allowed):
    """GET /static/<name>: owner only; the exact bytes for a hash this server holds, 404 otherwise."""
    if not allowed:
        return board_http.send(h, 403, "text/plain; charset=utf-8", b"owner only\n")
    name = path[len(PREFIX):]
    got = _ASSETS.get(name) if _NAME.match(name) else None
    if not got:
        return board_http.send(h, 404, "text/plain; charset=utf-8", b"not found\n")
    return board_http.send(h, 200, got[0], got[1], (("Cache-Control", CACHE),))
