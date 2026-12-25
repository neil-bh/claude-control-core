"""The board's GET routes: the Overview and its feeds, the installable-app files, shared files, the owner's images and voice.

handle_get(h, ctx) runs after Handler.do_GET has passed the host, terminal and sign-in checks. `h` is the request handler;
`ctx` carries what serve() owns (the hub, the page builders and the snapshot helpers), see board.serve."""
import json
import os
import time
import urllib.parse

import board_apps
import board_auth
import board_auth_ui
import board_control
import board_http
import board_files
import board_intro
import board_menu
import board_push
import board_secrets_app
import board_settings
import board_shares
import board_static
import board_themes
import board_store
import board_util
import board_upload
import board_usage
import board_wall

# the one policy for a rendered Markdown page (a note, a shared .md): no script, no network but https images
MD_CSP = ("sandbox allow-popups allow-popups-to-escape-sandbox; default-src 'none'; "
          "style-src 'unsafe-inline'; img-src data: https:; base-uri 'none'; form-action 'none'")

SHARE_MAX = 30 * 1024 * 1024  # the most /api/share/<id> reads into memory for one file

PWA_FILES = {"/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
             "/sw.js": ("sw.js", "text/javascript; charset=utf-8"),
             "/pwa/icon-192.png": ("icon-192.png", "image/png"), "/pwa/icon-512.png": ("icon-512.png", "image/png"),
             "/pwa/icon.svg": ("icon.svg", "image/svg+xml"), "/pwa/badge-96.png": ("badge-96.png", "image/png"),
             **{f"/pwa/icon-{n}.png": (f"icon-{n}.png", "image/png") for n in (16, 32, 48, 96, 144, 256)},
             "/pwa/icon-maskable-512.png": ("icon-maskable-512.png", "image/png"),
             # CC, the robot (tools/make-brand): the apple-touch square, the tab drawing, and the whole figure for sign-in and empty states
             "/pwa/icon-180.png": ("icon-180.png", "image/png"), "/pwa/favicon.svg": ("favicon.svg", "image/svg+xml"),
             "/pwa/cc-idle.svg": ("cc-idle.svg", "image/svg+xml"), "/pwa/cc-wave.svg": ("cc-wave.svg", "image/svg+xml"),
             "/favicon.ico": ("favicon.ico", "image/x-icon"), "/pwa/favicon.ico": ("favicon.ico", "image/x-icon"),
             # Tower (the third map style): its numbers and Blender-rendered pictures, fetched only when it is chosen (board_tower.py)
             "/pwa/tower/tower.json": ("tower/tower.json", "application/json"),
             **{f"/pwa/tower/{n}.webp": (f"tower/{n}.webp", "image/webp") for n in (
                 "tower-wide-night", "tower-wide-day", "tower-tall-night", "tower-tall-day", "robots", "robots-glow", "robots-wear", "boss", "lift", "gemini", "gemini-glow")},
             **{f"/pwa/fonts/{n}.woff2": (f"fonts/{n}.woff2", "font/woff2") for n in (
                 "board-mono", "board-mono-bold", "board-mono-italic", "board-sym1", "board-sym2", "board-math", "board-punct")}, "/pwa/offline.html": ("offline.html", "text/html; charset=utf-8"),
             # the One Development badge, its poster and the 2-second intro clip (board_intro.py)
             **{f"/pwa/{n}": (n, "video/mp4" if n.endswith(".mp4") else "image/webp" if n.endswith(".webp") else "image/png") for n in board_intro.FILES}}


def handle_get(h, ctx):
    path, _, query = h.path.partition("?")
    q = urllib.parse.parse_qs(query)
    demo = q.get("demo", [""])[0] == "1"
    ok = lambda s: bool(s) and len(s) <= 80 and all(c.isalnum() or c in "._-" for c in s)
    view = {"p": sorted({p for v in q.get("p", []) for p in v.split(",") if ok(p)})[:24],
            "g": next((g for g in q.get("g", []) if ok(g)), "")}
    view = view if view["p"] or view["g"] else None
    board_apps.note(h)  # a Companion or Tray calling as the owner is noted as installed (board_apps.py)
    if path in PWA_FILES:
        return pwa(h, path)
    if path.startswith("/theme/"):  # == board_themes.PREFIX; literal so the auth route-table scan sees it  # the styles' stylesheet and fonts: public, no data (board_themes.py)
        return board_themes.serve(h, path)
    if path.startswith(board_static.PREFIX):  # the owner's page, big static parts as hashed files (board_static.py)
        return board_static.serve(h, path, board_control.allowed(h))
    if path == "/signin" and board_auth_ui.handle_get(h, path):  # the sign-in / enrol page (public: no data in it)
        return None
    if path == "/api/files/uploads" or path.startswith("/api/files/uploads/"):  # resumable uploads (board_upload.py)
        return board_upload.handle(h, "GET", path)
    if (path == "/files" or path.startswith(("/files/", "/api/files/") + board_files.BRIDGE_PATHS[:4])) and board_files.handle_get(h, path, q):
        return None  # Files, its own page and app (board_files.py)
    if (path == "/secrets" or path.startswith("/secrets/") or path == "/api/secrets/badge") and board_secrets_app.handle_get(h, path, q):
        return None  # Secrets, its own page and app (board_secrets_app.py)
    if path in ("/", "/index.html"):
        go = board_files.legacy_redirect(q)  # old "Shared with you" links: /?shared=1…, /?received=…
        if go:
            return board_http.redirect(h, 302, go)
    if path.startswith("/s/"):  # the share store (board_store): owner only, safe serving
        return store_get(h, path[len("/s/"):], q.get("view", [""])[0], q.get("theme", [""])[0], q.get("v", [""])[0], q.get("style", [""])[0])
    if path.startswith("/api/share/"):
        return share(h, ctx, path[len("/api/share/"):], q.get("view", [""])[0], q.get("theme", [""])[0], q.get("style", [""])[0])
    if path == "/api/avatar":  # the owner's profile picture for "You" (board_auth.avatar: picture, initials, legacy file); owner only
        got = board_control.allowed(h) and board_auth.avatar()
        if not got:
            return h.send(404, "text/plain; charset=utf-8", b"no avatar\n")
        data, ctype, etag = got
        h.send_response(304 if h.headers.get("If-None-Match") == '"%s"' % etag else 200)
        h.send_header("Content-Type", ctype)
        h.send_header("ETag", '"%s"' % etag)
        h.send_header("Cache-Control", "private, no-cache")
        h.send_header("X-Content-Type-Options", "nosniff")
        h.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; sandbox")
        h.send_header("Content-Length", "0" if h.headers.get("If-None-Match") == '"%s"' % etag else str(len(data)))
        h.end_headers()
        return None if h.headers.get("If-None-Match") == '"%s"' % etag else h.wfile.write(data)
    if path == "/api/push/key":
        return h.send(200, "application/json", json.dumps({"key": board_push.public_key()}).encode())
    if path.startswith("/api/control/project-icon/"):  # a project's own icon for the Open picker; owner only
        if not board_control.allowed(h):
            return h.send(403, "text/plain; charset=utf-8", b"owner only\n")
        pid = path[len("/api/control/project-icon/"):]
        got = board_control.project_icon(pid) if board_control.SESSION_RE.match(pid) else None
        if not got:
            return h.send(404, "text/plain; charset=utf-8", b"not found\n")
        h.send_response(200)
        h.send_header("Content-Type", got[0])
        h.send_header("Cache-Control", "private, max-age=3600")
        h.send_header("X-Content-Type-Options", "nosniff")
        h.send_header("Content-Security-Policy", "sandbox; default-src 'none'; style-src 'unsafe-inline'")
        h.send_header("Referrer-Policy", "no-referrer")
        h.end_headers()
        return h.wfile.write(got[1])
    if path.startswith("/api/control/img/"):
        if not board_control.allowed(h):
            return h.send(403, "text/plain; charset=utf-8", b"owner only\n")
        got = board_control.img(path[len("/api/control/img/"):])
        if not got:
            return h.send(404, "text/plain; charset=utf-8", b"not found\n")
        h.send_response(200)
        h.send_header("Content-Type", got[0])
        h.send_header("Cache-Control", "private, max-age=86400")
        h.send_header("X-Content-Type-Options", "nosniff")
        h.send_header("Referrer-Policy", "no-referrer")
        h.end_headers()
        return h.wfile.write(got[1])
    if path.startswith("/api/control/tts/"):  # one piece of a reply, spoken (board_speech); owner only
        if not board_control.allowed(h):
            return h.send(403, "text/plain; charset=utf-8", b"owner only\n")
        import board_speech
        bits = path[len("/api/control/tts/"):].split("/")
        code, ctype, data = board_speech.audio(bits[0], bits[1] if len(bits) > 1 else -1,
                                               q.get("voice", ["af_heart"])[0], q.get("speed", ["1"])[0])
        h.send_response(code)
        h.send_header("Content-Type", ctype)
        h.send_header("Content-Length", str(len(data)))
        h.send_header("Cache-Control", "private, max-age=600" if code == 200 else "no-store")
        h.send_header("X-Content-Type-Options", "nosniff")
        h.send_header("Referrer-Policy", "no-referrer")
        h.end_headers()
        return h.wfile.write(data)
    if path.startswith("/api/control/companion"):  # CCCC hook: the car companion's info and APK, owner only (board_companion.py)
        import board_companion
        return board_companion.handle_get(h, path)
    if path.startswith("/api/windows/"):  # Claude Control for Windows: its latest build and the exe, owner only (board_windows.py)
        import board_windows
        return board_windows.handle_get(h, path)
    if path == "/api/usage" or path.startswith("/api/usage/"):  # usage in depth, the tray app; owner only (board_usage.py)
        return board_usage.handle_get(h, path, q, lambda d: ctx.hub.get(d)[0], ctx.project_of)
    if path == "/api/control/apps" or path.startswith("/api/control/apps/"):  # the menu's Apps: published, installed, downloads; owner only (board_menu.py, board_apps.py)
        return board_menu.handle_get(h, ctx.board_version())
    if path == "/flow-test":  # CC Conversation Flow phase-0 device tests (board_flow.py); owner only
        if not board_control.allowed(h):
            return h.send(404, "text/plain; charset=utf-8", b"not found\n")
        import board_flow
        return h.send(200, "text/html; charset=utf-8", board_flow.PAGE.encode())
    if path == "/api/control/whoami":
        return h.send(200, "application/json", json.dumps(
            {"allowed": board_control.allowed(h), "login": board_control.caller(h)}).encode())
    try:
        if path == "/events":
            return stream(h, ctx, demo, view)
        if path == "/wall":  # the Orbits alone, full window (board_wall.py); read-only, no owner layers; also ?view=sessions|feed, and ?p=<project> for one session's own
            snap, _sig = ctx.hub.get(demo, view)
            wp = board_wall.page(ctx.render_html(snap, 15, live=True))
            if board_control.allowed(h):
                wp = board_settings.inject(wp)  # the owner's name and colour (the wall is read class: signed-in devices only)
            return h.send(200, "text/html; charset=utf-8", wp.encode())
        snap, _sig = ctx.hub.get(demo, view)
        public = {k: v for k, v in snap.items() if not k.startswith("_")}
        if path == "/api/state":
            h.send(200, "application/json", json.dumps(public).encode())
        elif path in ("/api", "/api/"):
            drop = ("spans", "helpers", "work_start", "wait_start", "span_list", "spark", "demo", "tflows", "helper_list")
            h.send(200, "application/json", json.dumps([{k: v for k, v in r.items() if k not in drop}
                                                           for r in snap["_rows"]]).encode())
        elif path in ("/", "/index.html"):
            owner = board_control.allowed(h)
            page = ctx.compose_index(ctx.render_html(snap, ctx.history or 15, live=True), owner, h.headers.get("User-Agent", ""))
            if owner:
                page = board_static.externalize(page, ctx.static_chunks())
            h.send(200, "text/html; charset=utf-8", page.encode())
        else:
            h.send(404, "text/plain; charset=utf-8", b"not found\n")
    except (BrokenPipeError, ConnectionResetError):
        pass


def pwa(h, path):
    """The installable-app files: manifest, service worker, icons, offline page. Public, static."""
    name, ctype = PWA_FILES[path]
    try:
        with open(os.path.join(os.path.dirname(os.path.realpath(__file__)), "pwa", name), "rb") as f:
            data = f.read()
    except OSError:
        return h.send(404, "text/plain; charset=utf-8", b"not found\n")
    if ctype.startswith(("text/", "application/")):
        data = board_util.fill(data)  # the host name in the offline page, service workers and manifests
    rng = board_store.parse_range(h.headers.get("Range"), len(data)) if ctype == "video/mp4" else None  # Safari plays a video only with Range
    if rng == "bad":
        h.send_response(416)
        h.send_header("Content-Range", f"bytes */{len(data)}")
        h.send_header("Content-Length", "0")
        return h.end_headers()
    total = len(data)
    h.send_response(206 if rng else 200)
    h.send_header("Content-Type", ctype)
    # fonts never change under the same name (a new build gets a new version stamp in the page), so keep them a day
    h.send_header("Cache-Control", "public, max-age=86400" if name.startswith(("fonts/", "one-development")) or (name.startswith("tower/") and name.endswith(".webp")) else "no-cache")
    h.send_header("X-Content-Type-Options", "nosniff")
    h.send_header("Referrer-Policy", "no-referrer")
    if ctype == "video/mp4":
        h.send_header("Accept-Ranges", "bytes")
    if rng:
        data = data[rng[0]:rng[1] + 1]
        h.send_header("Content-Range", f"bytes {rng[0]}-{rng[1]}/{total}")
    if name == "sw.js":
        h.send_header("Service-Worker-Allowed", "/")
    h.send_header("Content-Length", str(len(data)))
    h.end_headers()
    h.wfile.write(data)


def share(h, ctx, sid, view="", theme="", style=""):
    """A file a session handed over, served to the owner only, and only while it still exists under an
    allowed root. HTML runs sandboxed (no access to the board's origin); everything else is inert.
    ?view=1 on a .md file returns it formatted (board_markdown, in a time-limited child process): no scripts at
    all, sandboxed, raw HTML inert; view=frame the same for the viewer; view=src the source as text in that page
    (a text/plain frame can paint blank on a phone)."""
    if not board_control.allowed(h):
        return h.send(403, "text/plain; charset=utf-8", b"files open only for Claude Control's owner, through Tailscale\n")
    hit = ctx.cache.get("shares")
    it = next((i for i in (hit[1] if hit and hit[1] else []) if i.get("id") == sid and i["kind"] == "file"), None)
    if not it or not board_shares.servable(it.get("file", "")):
        return h.send(404, "text/plain; charset=utf-8", b"that file is no longer on @@HOST@@\n")
    import mimetypes
    fp = os.path.realpath(it["file"])
    if view in ("1", "frame", "src") and fp.lower().endswith((".md", ".markdown")):
        import board_markdown
        try:
            with open(fp, "rb") as f:
                data = f.read(board_markdown.MAX_RENDER + 1)
        except OSError:
            return h.send(404, "text/plain; charset=utf-8", b"unreadable\n")
        page = board_markdown.serve(data, os.path.basename(fp), theme, view, style)
        h.send_response(200)
        h.send_header("Content-Type", "text/html; charset=utf-8")
        h.send_header("Cache-Control", "no-store")
        h.send_header("X-Content-Type-Options", "nosniff")
        h.send_header("Referrer-Policy", "no-referrer")
        h.send_header("Content-Security-Policy", MD_CSP)
        h.send_header("Content-Length", str(len(page)))
        h.end_headers()
        return h.wfile.write(page)
    ctype = mimetypes.guess_type(fp)[0] or "application/octet-stream"
    if fp.endswith(".md") or ctype.startswith("text/") and not ctype.startswith("text/html"):
        ctype = "text/plain"
    try:
        with open(fp, "rb") as f:
            data = f.read(SHARE_MAX + 1)
    except OSError:
        return h.send(404, "text/plain; charset=utf-8", b"unreadable\n")
    if len(data) > SHARE_MAX:  # it used to be cut at the cap and sent as a 200: a silently truncated file
        return h.send(413, "text/plain; charset=utf-8", f"too big to open here (over {SHARE_MAX // 1048576} MB)\n".encode())
    h.send_response(200)
    h.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text/") else ""))
    h.send_header("Cache-Control", "no-store")
    h.send_header("X-Content-Type-Options", "nosniff")
    h.send_header("Referrer-Policy", "no-referrer")
    h.send_header("Content-Security-Policy", "sandbox allow-scripts allow-popups allow-forms; default-src 'self' data: blob: 'unsafe-inline' 'unsafe-eval' https:")
    inline = ctype.startswith(("image/", "text/", "application/pdf", "video/", "audio/"))
    h.send_header("Content-Disposition", board_store.content_disposition("inline" if inline else "attachment", os.path.basename(fp)))
    h.end_headers()
    h.wfile.write(data)


def store_get(h, rest, view="", theme="", ver="", style=""):
    """A share-store item, owner only (the same gate as /api/share/): /s/<id-or-slug> the newest version,
    /s/<id-or-slug>/dl forced download, ?v=N an earlier version still kept, /s/<id>/thumb its cached
    thumbnail (0.38.0). Inline only for safe types (board_store.serve_info); Markdown opens formatted
    (?view=src as written, ?view=raw plain text); HTML sandboxed; Range for video and audio."""
    if not board_control.allowed(h):
        return h.send(403, "text/plain; charset=utf-8", b"shared files open only for Claude Control's owner, through Tailscale\n")
    ref, _, tail = rest.partition("/")
    if tail not in ("", "dl", "thumb"):
        return h.send(404, "text/plain; charset=utf-8", b"not found\n")
    if tail == "thumb":
        got = board_store.thumb(urllib.parse.unquote(ref))
        if not got:
            return h.send(404, "text/plain; charset=utf-8", b"no thumbnail\n")
        try:
            with open(got[0], "rb") as f:
                data = f.read(board_store.MAX_BYTES)
        except OSError:
            return h.send(404, "text/plain; charset=utf-8", b"no thumbnail\n")
        h.send_response(200)
        h.send_header("Content-Type", got[1])
        h.send_header("Content-Length", str(len(data)))
        h.send_header("X-Content-Type-Options", "nosniff")
        h.send_header("Referrer-Policy", "no-referrer")
        h.send_header("Content-Security-Policy", "sandbox; default-src 'none'")
        h.send_header("Cache-Control", "private, max-age=86400")  # the page asks for ?v=<version>
        h.end_headers()
        return h.wfile.write(data)
    if ver and not (ver.isdigit() and 0 < int(ver) < 100000):
        return h.send(404, "text/plain; charset=utf-8", b"no such version\n")
    got = board_store.serve_info(urllib.parse.unquote(ref), download=tail == "dl", version=int(ver) if ver else None)
    if not got:
        return h.send(404, "text/plain; charset=utf-8", b"no such shared file\n")
    fp, ctype, disp, headers, how = got
    if not ver and (not h.headers.get("Range") or h.headers.get("Range", "").startswith("bytes=0-")):
        sid = os.path.basename(os.path.dirname(fp))  # the owner opened it: the "seen" receipt
        if board_store.mark_seen(sid):
            board_control.audit(board_control.caller(h), "share-seen", f"{sid} (opened{' /dl' if tail == 'dl' else ''})")
    if how == "md" and view != "raw":
        import board_markdown
        try:
            with open(fp, "rb") as f:
                data = f.read(board_markdown.MAX_RENDER + 1)
        except OSError:
            return h.send(404, "text/plain; charset=utf-8", b"unreadable\n")
        page = board_markdown.serve(data, os.path.basename(fp), theme, view if view in ("frame", "src") else "1", style)
        h.send_response(200)
        h.send_header("Content-Type", "text/html; charset=utf-8")
        for k, v in headers.items():
            h.send_header(k, v)
        h.send_header("Content-Security-Policy", MD_CSP)
        h.send_header("Content-Length", str(len(page)))
        h.end_headers()
        return h.wfile.write(page)
    try:
        size = os.path.getsize(fp)
        f = open(fp, "rb")
    except OSError:
        return h.send(404, "text/plain; charset=utf-8", b"unreadable\n")
    with f:
        rng = board_store.parse_range(h.headers.get("Range"), size) if how == "media" else None
        if rng == "bad":
            h.send_response(416)
            h.send_header("Content-Range", f"bytes */{size}")
            h.send_header("Content-Length", "0")
            for k, v in headers.items():
                h.send_header(k, v)
            return h.end_headers()
        start, end = rng or (0, size - 1)
        h.send_response(206 if rng else 200)
        h.send_header("Content-Type", ctype)
        h.send_header("Content-Disposition", disp)
        for k, v in headers.items():
            h.send_header(k, v)
        if rng:
            h.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        h.send_header("Content-Length", str(max(0, end - start + 1)))
        h.end_headers()
        f.seek(start)
        left = end - start + 1
        try:
            while left > 0:
                b = f.read(min(left, 1 << 20))
                if not b:
                    break
                h.wfile.write(b)
                left -= len(b)
        except (BrokenPipeError, ConnectionResetError):
            pass


def stream(h, ctx, demo, view):
    if ctx.hub.streams >= ctx.max_streams:
        return h.send(503, "text/plain; charset=utf-8", b"too many live viewers; the page polls instead\n")
    ctx.hub.streams += 1
    try:
        h.send_response(200)
        h.send_header("Content-Type", "text/event-stream")
        h.send_header("Cache-Control", "no-store")
        h.send_header("X-Content-Type-Options", "nosniff")
        h.send_header("X-Accel-Buffering", "no")
        h.end_headers()
        last, started, sent, seen = None, time.time(), {}, {}
        while time.time() - started < 3600:  # the browser reconnects by itself; no thread lives for ever
            snap, sig = ctx.hub.get(demo, view)
            if sig != last:
                public = {k: v for k, v in snap.items() if not k.startswith("_")}
                h.wfile.write(b"data: " + board_util.fill(json.dumps(ctx.stream_message(sent, seen, public), separators=(",", ":")).encode()) + b"\n\n")
                last = sig
            else:
                h.wfile.write(b"event: hb\ndata: %.1f\n\n" % time.time())
            h.wfile.flush()
            time.sleep(ctx.refresh)
    except (BrokenPipeError, ConnectionResetError, OSError):
        pass
    finally:
        ctx.hub.streams -= 1
