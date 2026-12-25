"""The board's POST routes: uploads and shares, dictation, Ask Claude Control, and the owner's controls.

handle_post(h, ctx) runs after Handler.do_POST has passed the host and sign-in checks. `h` is the request handler;
`ctx` carries what serve() owns (the hub), see board.serve."""
import json
import urllib.parse

import board_apps
import board_control
import board_http
import board_store
import board_upload

UPLOAD_MAX = 25 * 1048576  # a dictation recording (attachments go through board_upload, up to 4 GB)


def handle_post(h, ctx):
    path = h.path.partition("?")[0]
    if path == "/api/files/uploads" or path.startswith("/api/files/uploads/"):
        return board_upload.handle(h, "POST", path)
    if path == "/api/control/upload":
        return upload(h)
    if path == "/api/control/receive":  # the drawer's Received tab (board_received)
        return receive(h)
    if path in ("/share-target", "/files/share-target"):  # the phone's Share sheet (Claude Control's or Files' manifest)
        return share_target(h)
    if path == "/api/control/stt":
        return stt(h)
    if path == "/api/ask":  # Ask Claude Control: questions answered from the board, requests relayed after a confirm (board_ask.py)
        import board_ask
        return board_ask.handle(h, lambda d: ctx.hub.get(d)[0], h.send)
    if not path.startswith("/api/control/"):
        return h.send(404, "text/plain; charset=utf-8", b"not found\n")
    try:
        n = int(h.headers.get("Content-Length") or 0)
        body = json.loads(h.rfile.read(min(n, 20000)) or b"{}") if n <= 20000 else None
    except ValueError:
        body = None
    if not isinstance(body, dict):
        return h.send(400, "application/json", b'{"ok":false,"error":"bad request"}')
    if path == "/api/control/apps/report":  # an app on a PC says what is installed there (board_apps.py)
        code, out = board_apps.report(h, body)
    else:
        code, out = board_control.handle_post(h, path, body)
    h.send(code, "application/json", json.dumps(out).encode())


def upload(h):
    """The old one-request paperclip upload, now a thin shim into the Files store (board_upload.legacy_attach):
    only a page loaded before the update still calls it."""
    return board_upload.legacy_attach(h)


def receive(h):
    """One file in one request (0.39.0; the page now uses the chunked /api/files/uploads): streamed into the
    upload spool while hashed, then the same receive as a chunked upload. Owner only, same origin, RECEIVE_MAX."""
    if not board_control.allowed(h) or not board_control.same_origin(h):
        return h.send(403, "application/json", b'{"ok":false,"error":"sending files needs Claude Control opened by its owner"}')
    try:
        n = int(h.headers.get("Content-Length") or 0)
    except ValueError:
        n = 0
    if n <= 0 or n > board_store.RECEIVE_MAX:
        h.close_connection = True
        return h.send(413, "application/json", json.dumps({"ok": False, "error": f"a file must be 1 byte to {board_store.RECEIVE_MAX // 1048576} MB"}).encode())
    hdr = lambda k, dflt="": urllib.parse.unquote(h.headers.get(k) or dflt)
    name, cap, proj = hdr("X-Filename", "file"), hdr("X-Caption"), hdr("X-Project")
    if proj and not board_control.SESSION_RE.match(proj):
        h.close_connection = True
        return h.send(400, "application/json", b'{"ok":false,"error":"bad project"}')
    full = board_upload.room_for(n)
    if full:
        h.close_connection = True
        return h.send(507, "application/json", json.dumps({"ok": False, "error": full}).encode())
    tmp, digest = board_upload.spool_body(h.rfile, n)
    if not tmp:
        return h.send(400, "application/json", b'{"ok":false,"error":"upload cut short"}')
    try:
        m = board_store.receive(tmp, name, cap, proj, board_store.device_of(h.headers.get("User-Agent")), "upload",
                                digest=digest, spool=board_upload.spool())
    except board_store.BadInput as e:
        return h.send(400, "application/json", json.dumps({"ok": False, "error": str(e)}).encode())
    except board_store.StoreError as e:
        return h.send(500, "application/json", json.dumps({"ok": False, "error": str(e)[:200]}).encode())
    board_control.audit(board_control.caller(h), "receive", f"{m['id']} {m['name']} {m['size']} bytes ({m['from']})")
    h.send(200, "application/json", json.dumps({"ok": True, "item": board_store.public(m)}).encode())


def share_target(h):
    """The phone's Share sheet (manifest share_target, POST multipart/form-data: files + title/text/url). Each
    file, or the text or link when there is no file, becomes a received item; the answer is a redirect to the
    board, which opens the Received tab with "Send to session…". Owner only. A browser cannot add X-Board to
    this POST, so the cross-site guard is Sec-Fetch-Site / Origin instead (board_store.share_origin_ok)."""
    if not board_control.allowed(h):
        return h.send(403, "text/plain; charset=utf-8", b"sharing to Claude Control needs Claude Control opened by its owner, through Tailscale\n")
    if not board_store.share_origin_ok(h.headers.get("Origin", ""), h.headers.get("Sec-Fetch-Site", ""), h.headers.get("Host", "")):
        board_control.audit(board_control.caller(h), "share-target", "refused: cross-site")
        return h.send(403, "text/plain; charset=utf-8", b"cross-site request refused\n")
    try:
        n = int(h.headers.get("Content-Length") or 0)
    except ValueError:
        n = 0
    cap_b = board_upload.max_bytes()  # streamed to the spool, so the same cap as a chunked upload
    ctype = h.headers.get("Content-Type", "")
    if n <= 0 or n > cap_b + 1048576:
        h.close_connection = True
        return h.send(413, "text/plain; charset=utf-8", f"a share must be under {cap_b // 1048576} MB\n".encode())
    if not ctype.lower().startswith(("multipart/form-data", "application/x-www-form-urlencoded")):
        h.close_connection = True
        return h.send(400, "text/plain; charset=utf-8", b"expected a form\n")
    full = board_upload.room_for(n)
    if full:
        h.close_connection = True
        board_control.audit(board_control.caller(h), "share-target", "refused: disk")
        return h.send(507, "text/plain; charset=utf-8", (full + "\n").encode())
    try:
        fields, files = board_upload.share_stream(h.rfile, n, ctype)
    except board_upload.FormError as e:
        h.close_connection = True
        return h.send(400, "text/plain; charset=utf-8", f"{e}\n".encode())
    dev = board_store.device_of(h.headers.get("User-Agent"))
    title, text, url = (fields.get(k, "") for k in ("title", "text", "url"))
    ids, err = [], ""
    try:
        cap = " ".join(x for x in (title, text, url) if x)
        for fname, tmp, size, digest in files:
            if not size:  # an empty file part (no file chosen) is not a file
                continue
            try:
                ids.append(board_store.receive(tmp, fname or "shared", cap, "", dev, "share", digest=digest,
                                               max_bytes=cap_b, spool=board_upload.spool())["id"])
            except board_store.BadInput as e:
                err = f"{board_store.display_name(fname)}: {e}"
        if not any(f[2] for f in files) and (title or text or url):
            ids.append(board_store.receive_text(title, text, url, dev)["id"])
    except board_store.StoreError as e:
        err = str(e)[:200]
    finally:
        for f in files:
            board_store.unlink(f[1])
    if not ids and not err:
        err = "nothing was shared"
    board_control.audit(board_control.caller(h), "share-target", f"{len(ids)} item(s) {' '.join(ids)} ({dev}){' err: ' + err if err else ''}")
    q = urllib.parse.urlencode({"received": ",".join(ids), **({"rerr": err} if err else {})})
    board_http.redirect(h, 303, "/files/from-you?" + q)  # Files' From you tab


def stt(h):
    """A recording from the board's microphone button, turned into text on @@HOST@@ (board_speech ->
    claude-speech). The audio is never stored. Owner only, same origin, 25 MB at most."""
    if not board_control.allowed(h) or not board_control.same_origin(h):
        return h.send(403, "application/json", b'{"ok":false,"error":"dictation needs Claude Control opened by its owner"}')
    try:
        n = int(h.headers.get("Content-Length") or 0)
    except ValueError:
        return h.send(400, "application/json", b'{"ok":false,"error":"bad request"}')
    if n <= 0 or n > UPLOAD_MAX:
        return h.send(413, "application/json", b'{"ok":false,"error":"recording too long"}')
    raw = h.rfile.read(n)
    import board_speech
    code, out = board_speech.stt(raw)
    board_control.audit(board_control.caller(h), "stt", f"{n} bytes -> {code} {len(str(out.get('text', '')))} chars")
    h.send(code, "application/json", json.dumps(out).encode())
