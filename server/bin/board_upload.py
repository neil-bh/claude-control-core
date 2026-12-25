"""board_upload: resumable uploads into @@HOST@@ inbox (0.53.0, phase B of docs/plans/2026-11-18-shared-rework.md).

Files up to 4 GB (BOARD_FILES_MAX) reach @@HOST@@ over a link that drops (phone Wi-Fi, a DERP-relayed Tailscale
path): the file goes in 8 MB chunks, each written straight to disk, and a dropped chunk or a reloaded page carries on
from the last byte @@HOST@@ has. A small protocol of our own, tus-like:

  POST   /api/files/uploads        {name, size, sha256?, caption?, project?, mtime?}  -> 201 {id, offset: 0, chunk}
  GET    /api/files/uploads        the unfinished uploads (for a page that reloaded)
  GET    /api/files/uploads/<id>   (or HEAD) its offset: what @@HOST@@ already has (also the Upload-Offset header)
  PATCH  /api/files/uploads/<id>   headers Upload-Offset: <the server's offset>, Content-Length <= 16 MB; the body is
                                   the next bytes. A wrong offset is 409 with the right one. The chunk that completes
                                   the file may carry Upload-Sha256; @@HOST@@ checks it (and any sha256 given at
                                   create) against what it hashed while the bytes arrived: a mismatch is 422 and the
                                   partial is dropped. Done: the file becomes a received store item (From you) and a
                                   plain file in ~/Inbox/<date>/, and the answer carries the item.
  DELETE /api/files/uploads/<id>   cancel: the partial is removed

Every step: owner only (board_control.allowed: Tailscale-User-Login == owner) and same origin (X-Board: 1 and Origin
== Host). The server picks every name on disk (a random id in the spool; the store's sanitised name; ~/Inbox gets
board_store.display_name); the original name is only ever data. A create is refused (507) when the data disk would fall below
BOARD_FILES_MIN_FREE (20 GB) counting what the unfinished uploads still need. A partial nobody touched for 24 h
(BOARD_FILES_PARTIAL_TTL) is removed by sweep(), run at start, hourly and on every create.

The phone's Share sheet (POST /share-target) and the old one-request /api/control/receive stream into the same spool
with share_stream()/spool_body(): no upload is ever held in memory whole.

The inbox: <files_data()>/inbox (BOARD_FILES_DATA, else "files_dir" in board.json, else ~/.local/share/claude-board/files), linked as ~/Inbox, made by setup() when the board starts, only if missing, and said in
the board's log. BOARD_FILES_INBOX overrides it (tests); a throwaway board (BOARD_NO_PUSH, or HOME not the account's
own) never touches the real data folder or the real home.
"""
import hashlib
import json
import os
import pwd
import re
import secrets
import shutil
import socket
import threading
import time

import board_control
import board_store
import board_util

CHUNK = 8 * 1048576            # what the page sends per PATCH (Tailscale: a few seconds a chunk even when relayed)
CHUNK_MAX = 16 * 1048576       # the most one PATCH may carry
MAX_PARTIALS = 32
ID_RE = re.compile(r"^[A-Za-z0-9_-]{24}$")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_LOCKS, _LOCKS_GUARD = {}, threading.Lock()
_HASH = {}                     # id -> (offset, sha256 object): the running hash, so a chunk is never re-read
_INFLIGHT = threading.BoundedSemaphore(4)


def max_bytes():
    return int(os.environ.get("BOARD_FILES_MAX") or 4 * 1024 ** 3)


def min_free():
    """Free space the data disk always keeps: 20 GB on the real board; 64 MB on a throwaway one (its spool is a test
    folder, often on a / with less than 20 GB free)."""
    o = os.environ.get("BOARD_FILES_MIN_FREE")
    if o:
        return int(o)
    return 20 * 1024 ** 3 if _real_home() else 64 * 1048576


def ttl():
    return float(os.environ.get("BOARD_FILES_PARTIAL_TTL") or 24 * 3600)


def _gb(n):
    return f"{n / 1024 ** 3:.1f} GB" if n >= 1024 ** 3 else f"{n / 1048576:.0f} MB"


# ---------------- where things go ----------------
def _real_home():
    """True only for the real board: its HOME is the account's own and it is not a throwaway (BOARD_NO_PUSH)."""
    try:
        own = pwd.getpwuid(os.getuid()).pw_dir
    except KeyError:
        return False
    return not os.environ.get("BOARD_NO_PUSH") and os.path.realpath(os.path.expanduser("~")) == os.path.realpath(own)


def files_data():
    """The folder that holds the inbox (<it>/inbox) and the upload spool (<it>/.partial): BOARD_FILES_DATA, else `files_dir`
    in board.json, else ~/.local/share/claude-board/files. Put it on the big disk where there is one."""
    o = os.environ.get("BOARD_FILES_DATA") or board_util.board_config().get("files_dir")
    if isinstance(o, str) and o.strip():
        return os.path.expanduser(o.strip())
    return os.path.expanduser("~/.local/share/claude-board/files")


def _fallback_inbox():
    """Beside the share store (<the shares folder>/../files/inbox), when files_data() cannot be made."""
    return os.path.join(os.path.dirname(board_store.root()), "files", "inbox")


def spool():
    """Where unfinished uploads live: beside the inbox (<files_data()>/.partial), never /tmp (that is on /)."""
    o = os.environ.get("BOARD_FILES_SPOOL")
    if o:
        return o
    ib = board_store.files_inbox()
    return os.path.join(os.path.dirname(os.path.realpath(ib)), ".partial") if ib else os.path.join(os.path.dirname(board_store.root()), "files", ".partial")


def _spool_dir():
    d = spool()
    os.makedirs(d, mode=0o700, exist_ok=True)
    return d


def setup(log=print):
    """Make @@HOST@@ inbox and its ~/Inbox link when missing (idempotent; says in the board's log what it made), then
    clear stale partials. Returns the inbox folder, or None for a throwaway board without BOARD_FILES_INBOX."""
    say = lambda m: log(f"files: {m}")
    o = os.environ.get("BOARD_FILES_INBOX")
    if o:
        if not os.path.isdir(o):
            os.makedirs(o, mode=0o750, exist_ok=True)
            say(f"made the inbox {o} (BOARD_FILES_INBOX)")
        target = os.path.realpath(o)
    elif not _real_home():
        sweep()
        return None
    else:
        target = os.path.join(files_data(), "inbox")
        if not os.path.isdir(target):
            try:
                os.makedirs(target, mode=0o750)
                say(f"made the inbox {target}")
            except OSError as e:
                fb = _fallback_inbox()
                if not os.path.isdir(fb):
                    os.makedirs(fb, mode=0o750, exist_ok=True)
                    say(f"made the inbox {fb}")
                say(f"cannot make {target} ({e.strerror}); using {fb}. To use {target}: "
                    f"sudo install -d -o {pwd.getpwuid(os.getuid()).pw_name} {os.path.dirname(target)}")
                target = fb
        link = os.path.expanduser("~/Inbox")
        if not os.path.lexists(link):
            os.symlink(target, link)
            say(f"linked ~/Inbox -> {target}")
        elif os.path.islink(link) and os.path.realpath(link) != os.path.realpath(target):
            if os.readlink(link) == _fallback_inbox():  # our own fallback link, and the real folder exists now
                tmp = link + ".tmp-" + secrets.token_hex(3)
                os.symlink(target, tmp)
                os.replace(tmp, link)
                say(f"re-linked ~/Inbox -> {target}")
            else:
                say(f"~/Inbox points at {os.readlink(link)}, not {target}: left alone")
        elif not os.path.islink(link) and os.path.realpath(link) != os.path.realpath(target):
            say(f"~/Inbox is a folder of its own, not a link to {target}: left alone")
    board_store.INBOX = target
    _spool_dir()
    sweep()
    return target


def start_sweeper():
    def run():
        while True:
            time.sleep(3600)
            try:
                sweep()
            except Exception:
                pass
    threading.Thread(target=run, name="files-sweep", daemon=True).start()


# ---------------- partial uploads ----------------
def _paths(uid):
    d = spool()
    return os.path.join(d, uid + ".json"), os.path.join(d, uid + ".part")


def _load(uid):
    if not isinstance(uid, str) or not ID_RE.match(uid):
        return None
    jp, pp = _paths(uid)
    try:
        with open(jp, encoding="utf-8") as f:
            rec = json.load(f)
        rec["offset"] = os.stat(pp).st_size
    except (OSError, ValueError):
        return None
    return rec if isinstance(rec, dict) and rec.get("id") == uid else None


def _save(rec):
    jp, _ = _paths(rec["id"])
    tmp = jp + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({k: v for k, v in rec.items() if k != "offset"}, f)
    os.chmod(tmp, 0o600)
    os.replace(tmp, jp)


def _drop(uid):
    for p in _paths(uid):
        board_store.unlink(p)
    _HASH.pop(uid, None)


def _lock(uid):
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(uid, threading.Lock())


def partials():
    try:
        names = os.listdir(spool())
    except OSError:
        return []
    out = []
    for n in names:
        if n.endswith(".json"):
            r = _load(n[:-5])
            if r:
                out.append(r)
    out.sort(key=lambda r: r.get("created") or 0)
    return out


def sweep(now=None):
    """Remove partial uploads untouched for ttl() and share-sheet temp files left by a crash. Returns how many went."""
    now, gone = now or time.time(), 0
    try:
        names = os.listdir(spool())
    except OSError:
        return 0
    for n in names:
        p = os.path.join(spool(), n)
        uid = n.split(".", 1)[0]
        try:
            age = now - os.lstat(p).st_mtime
        except OSError:
            continue
        if n.startswith(".share-") or n.startswith(".recv-"):
            if age > 3600:
                board_store.unlink(p)
                gone += 1
            continue
        if not ID_RE.match(uid) or age <= ttl():
            continue
        other = [q for q in _paths(uid) if q != p]
        try:
            fresh = any(now - os.stat(q).st_mtime <= ttl() for q in other if os.path.exists(q))
        except OSError:
            fresh = False
        lk = _lock(uid)
        if fresh or not lk.acquire(blocking=False):
            continue
        try:
            _drop(uid)
            gone += 1
        finally:
            lk.release()
    return gone


def _free():
    d = spool()
    while d and not os.path.isdir(d):
        d = os.path.dirname(d)
    try:
        return shutil.disk_usage(d or "/").free
    except OSError:
        return 0


def room_for(size, reserved=0):
    """None when `size` more bytes fit and leave min_free() spare, else the message that says why not."""
    free, keep = _free(), min_free()
    if free - reserved - size < keep:
        return (f"Not enough room on @@HOST@@ for {_gb(size)}: its data disk has {_gb(max(0, free - reserved))} free "
                f"and keeps at least {_gb(keep)} spare")
    return None


def _hasher(uid, offset):
    """The running sha256 of the first `offset` bytes: the cached one, else re-read from the partial (after a restart)."""
    hit = _HASH.get(uid)
    if hit and hit[0] == offset:
        return hit[1]
    h, left = hashlib.sha256(), offset
    with open(_paths(uid)[1], "rb") as f:
        while left:
            b = f.read(min(left, 1 << 20))
            if not b:
                break
            h.update(b)
            left -= len(b)
    return h


def _view(rec):
    return {"id": rec["id"], "name": rec.get("name") or "", "size": rec.get("size") or 0, "offset": rec.get("offset") or 0,
            "caption": rec.get("caption") or "", "project": rec.get("project") or "", "created": rec.get("created"),
            "updated": rec.get("updated"), "fp": rec.get("fp") or ""}


# ---------------- the protocol ----------------
def _reply(h, code, body, headers=None, close=False):
    data = board_util.fill(json.dumps(body).encode())
    h.send_response(code)
    h.send_header("Content-Type", "application/json")
    h.send_header("Content-Length", str(len(data)))
    h.send_header("Cache-Control", "no-store")
    h.send_header("X-Content-Type-Options", "nosniff")
    for k, v in (headers or {}).items():
        h.send_header(k, str(v))
    if close:
        h.send_header("Connection", "close")
        h.close_connection = True
    h.end_headers()
    if h.command != "HEAD":
        try:
            h.wfile.write(data)
        except OSError:
            pass


def _gate(h):
    """None when the caller may upload, else (code, message)."""
    if not board_control.allowed(h):
        return 403, "uploads are for Claude Control's owner, through Tailscale"
    if not board_control.same_origin(h):
        return 403, "cross-site request refused"
    return None


def handle(h, method, path):
    """Every /api/files/uploads request. True when answered."""
    rest = path[len("/api/files/uploads"):].strip("/")
    no = _gate(h)
    if no:
        if method in ("POST", "PATCH", "DELETE"):
            board_control.audit(board_control.caller(h) or "-", "upload", f"refused {method}: {no[1]}")
        _reply(h, no[0], {"ok": False, "error": no[1]}, close=method in ("POST", "PATCH"))
        return True
    if not rest:
        if method == "POST":
            return create(h)
        if method == "GET":
            sweep()
            _reply(h, 200, {"ok": True, "uploads": [_view(r) for r in partials()], "chunk": CHUNK, "max": max_bytes()})
            return True
        _reply(h, 405, {"ok": False, "error": "method not allowed"})
        return True
    if not ID_RE.match(rest):
        _reply(h, 404, {"ok": False, "error": "no such upload"}, close=method == "PATCH")
        return True
    if method in ("GET", "HEAD"):
        rec = _load(rest)
        if not rec:
            _reply(h, 404, {"ok": False, "error": "no such upload (finished, cancelled or expired)"})
        else:
            _reply(h, 200, {"ok": True, **_view(rec), "busy": _lock(rest).locked()}, {"Upload-Offset": rec["offset"], "Upload-Length": rec["size"]})
        return True
    if method == "PATCH":
        return patch(h, rest)
    if method == "DELETE":
        lk = _lock(rest)
        got = lk.acquire(timeout=10)
        try:
            rec = _load(rest)
            if rec:
                _drop(rest)
        finally:
            if got:
                lk.release()
        board_control.audit(board_control.caller(h), "upload-cancel", f"{rest} {'removed' if rec else 'none'}")
        _reply(h, 200 if rec else 404, {"ok": bool(rec), **({} if rec else {"error": "no such upload"})})
        return True
    _reply(h, 405, {"ok": False, "error": "method not allowed"})
    return True


def create(h):
    try:
        n = int(h.headers.get("Content-Length") or 0)
        body = json.loads(h.rfile.read(n) or b"{}") if 0 <= n <= 20000 else None
    except ValueError:
        body = None
    if not isinstance(body, dict):
        _reply(h, 400, {"ok": False, "error": "bad request"}, close=True)
        return True
    try:
        size = int(body.get("size"))
    except (TypeError, ValueError):
        size = -1
    cap = max_bytes()
    if size <= 0 or size > cap:
        _reply(h, 413, {"ok": False, "error": f"a file must be 1 byte to {_gb(cap)}", "max": cap})
        return True
    sha = str(body.get("sha256") or "").lower()
    if sha and not SHA_RE.match(sha):
        _reply(h, 400, {"ok": False, "error": "sha256 must be 64 hex digits"})
        return True
    proj = str(body.get("project") or "")
    if proj and not board_control.SESSION_RE.match(proj):
        _reply(h, 400, {"ok": False, "error": "bad project"})
        return True
    sweep()
    parts = partials()
    if len(parts) >= MAX_PARTIALS:
        _reply(h, 429, {"ok": False, "error": f"{len(parts)} uploads are unfinished: finish or cancel some first"})
        return True
    full = room_for(size, sum(max(0, (r.get("size") or 0) - r["offset"]) for r in parts))
    if full:
        board_control.audit(board_control.caller(h), "upload", f"refused {size} bytes: disk")
        _reply(h, 507, {"ok": False, "error": full})
        return True
    name = board_store.display_name(body.get("name"))
    uid = secrets.token_urlsafe(18)
    now = time.time()
    rec = {"id": uid, "name": name, "size": size, "sha256": sha, "caption": board_store.clean_text(body.get("caption") or "", 500),
           "project": proj, "device": board_store.device_of(h.headers.get("User-Agent")),
           "via": "share" if body.get("via") == "share" else "upload", "created": now, "updated": now,
           "fp": board_store.clean_text(body.get("fp") or "", 200), "attach": body.get("attach") is True}
    try:
        _spool_dir()
        fd = os.open(_paths(uid)[1], os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        os.close(fd)
        _save(rec)
    except OSError as e:
        _drop(uid)
        _reply(h, 500, {"ok": False, "error": f"cannot start the upload: {e.strerror}"})
        return True
    _HASH[uid] = (0, hashlib.sha256())
    board_control.audit(board_control.caller(h), "upload-start", f"{uid} {size} bytes ({rec['device']})")
    _reply(h, 201, {"ok": True, "id": uid, "offset": 0, "size": size, "chunk": CHUNK, "chunkMax": CHUNK_MAX},
           {"Location": "/api/files/uploads/" + uid, "Upload-Offset": 0})
    return True


def _drain(h, n):
    """Read and drop a refused chunk's body (up to CHUNK_MAX), so the page gets the answer instead of a broken pipe."""
    try:
        h.connection.settimeout(30)
        while n > 0:
            b = h.rfile.read(min(n, 1 << 20))
            if not b:
                break
            n -= len(b)
    except OSError:
        h.close_connection = True


def patch(h, uid):
    if (h.headers.get("Transfer-Encoding") or "").lower() not in ("", "identity"):
        _reply(h, 411, {"ok": False, "error": "send each chunk with a Content-Length"}, close=True)
        return True
    try:
        n = int(h.headers.get("Content-Length") or -1)
        off = int(h.headers.get("Upload-Offset") or -1)
    except ValueError:
        n = off = -1
    if n <= 0 or n > CHUNK_MAX:
        if 0 < n <= 4 * CHUNK_MAX:
            _drain(h, n)
        _reply(h, 413, {"ok": False, "error": f"a chunk must be 1 byte to {CHUNK_MAX // 1048576} MB"}, close=n > 4 * CHUNK_MAX or n <= 0)
        return True
    lk = _lock(uid)
    if not lk.acquire(blocking=False):
        _drain(h, n)
        rec = _load(uid)
        _reply(h, 409, {"ok": False, "error": "busy: another chunk of this upload is still arriving", "busy": True,
                        "offset": rec["offset"] if rec else None})
        return True
    if not _INFLIGHT.acquire(blocking=False):
        lk.release()
        _drain(h, n)
        _reply(h, 429, {"ok": False, "error": "too many uploads at once"}, {"Retry-After": 2})
        return True
    try:
        rec = _load(uid)
        if not rec:
            _drain(h, n)
            _reply(h, 404, {"ok": False, "error": "no such upload (finished, cancelled or expired)"})
            return True
        cur, size = rec["offset"], rec["size"]
        if off != cur:
            _drain(h, n)
            _reply(h, 409, {"ok": False, "error": "wrong offset", "offset": cur}, {"Upload-Offset": cur})
            return True
        if cur + n > size:
            _drain(h, n)
            _reply(h, 413, {"ok": False, "error": "that chunk runs past the end of the file", "offset": cur})
            return True
        if _free() - n < min_free() // 2:
            _drain(h, n)
            _reply(h, 507, {"ok": False, "error": room_for(n) or "@@HOST@@'s data disk is full", "offset": cur})
            return True
        hs = _hasher(uid, cur)
        left, cut = n, False
        try:
            h.connection.settimeout(60)  # a stalled link frees the upload for the retry
        except OSError:
            pass
        fd = os.open(_paths(uid)[1], os.O_WRONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "wb") as f:
            f.seek(cur)
            try:
                while left:
                    b = h.rfile.read(min(left, 1 << 20))
                    if not b:
                        cut = True
                        break
                    f.write(b)
                    hs.update(b)
                    left -= len(b)
            except (socket.timeout, OSError):
                cut = True
            f.flush()
            os.fsync(f.fileno())
        now_off = os.stat(_paths(uid)[1]).st_size
        _HASH[uid] = (cur + n - left, hs)
        if now_off != cur + n - left:  # a write went wrong: the hash is re-read from disk next time
            _HASH.pop(uid, None)
        rec["updated"] = time.time()
        _save(rec)
        if cut:
            _reply(h, 400, {"ok": False, "error": "chunk cut short", "offset": now_off}, {"Upload-Offset": now_off}, close=True)
            return True
        if now_off < size:
            _reply(h, 200, {"ok": True, "offset": now_off, "size": size, "done": False}, {"Upload-Offset": now_off})
            return True
        return _finish(h, rec, hs.hexdigest())
    finally:
        _INFLIGHT.release()
        lk.release()


def _finish(h, rec, digest):
    uid = rec["id"]
    want = [x for x in (rec.get("sha256"), (h.headers.get("Upload-Sha256") or "").strip().lower()) if x]
    if any(x != digest for x in want):
        _drop(uid)
        board_control.audit(board_control.caller(h), "upload", f"{uid} refused: sha256 mismatch")
        _reply(h, 422, {"ok": False, "error": "The file arrived different from the one sent (checksum mismatch). Send it again.",
                        "restart": True})
        return True
    try:
        m = board_store.receive(_paths(uid)[1], rec.get("name") or "file", rec.get("caption") or "", rec.get("project") or "",
                                rec.get("device") or "", rec.get("via") or "upload", digest=digest, max_bytes=max_bytes(), spool=spool())
    except board_store.StoreError as e:
        _reply(h, 500, {"ok": False, "error": str(e)[:200], "offset": rec.get("size")})
        return True
    _drop(uid)
    board_control.audit(board_control.caller(h), "receive", f"{m['id']} {m['name']} {m['size']} bytes ({m['from']}, chunked)")
    out = {"ok": True, "done": True, "offset": rec["size"], "size": rec["size"], "item": board_store.public(m)}
    if rec.get("attach"):  # 0.56.0: the board's message box / terminal attach: it needs the path to put in the message
        m = _mark_attach(m)
        out["path"] = board_store.received_path(m)
    _reply(h, 200, out, {"Upload-Offset": rec["size"]})
    return True


# ---------------- attachments: the board's message box and terminal panel (0.56.0) ----------------
# A file attached to a message goes up through the same protocol (the page's create carries attach: true) and becomes
# an ordinary received item (From you, tagged with the session's project). The finished upload's answer also carries
# its server path (board_store.received_path: the ~/Inbox file), which the page puts in the message as
# "[attached: <path>]", exactly as the old one-request /api/control/upload did. The item is marked "attach", so a
# file removed from the message before it was sent can be deleted again (unattach), and only such a file.
ATTACH_UNDO_SECS = 24 * 3600


def _mark_attach(m):
    def fn(x):
        x["attach"] = True
    return board_store.update(m["id"], fn) or m


def unattach(sid):
    """Delete a file attached to a message that was then removed before sending: the store item and its ~/Inbox and
    bridge copies. Only an item made by an attach upload in the last day. (status, payload)."""
    m = board_store.get(sid) if isinstance(sid, str) and board_store.ID_RE.match(sid) else None
    if not m or m.get("dir") != "in" or not m.get("attach") or time.time() - (m.get("created") or 0) > ATTACH_UNDO_SECS:
        return 400, {"ok": False, "error": "not a file attached from Claude Control"}
    for k in ("inbox", "bridge"):
        p = m.get(k) or ""
        if p and os.path.isfile(p) and not os.path.islink(p):
            board_store.unlink(p)
            if k == "bridge":
                board_store.unlink(p + ".json")
    board_store.delete(sid)
    return 200, {"ok": True}


def item_path(sid):
    """@@Host@@ path of a Files item, for "Pick from Files" in the board's attach menus (owner only, via
    board_control.handle_post). (status, payload)."""
    m = board_store.get(sid) if isinstance(sid, str) and board_store.ID_RE.match(sid) else None
    p = board_store.received_path(m) if m else ""
    if not p or not os.path.isfile(p):
        return 404, {"ok": False, "error": "that file is no longer on @@HOST@@"}
    return 200, {"ok": True, "path": p, "name": m.get("title") or m.get("name") or ""}


def legacy_attach(h):
    """POST /api/control/upload, the one-request upload the board's paperclip used before 0.56.0. Kept only as a thin
    shim for a page loaded before the update (a phone tab left open): the body is streamed into the spool and becomes
    a received item exactly as a chunked attach upload does; the answer keeps its old shape {ok, path, bytes}. No page
    of this version calls it (tools/test-board-attach-files.py checks)."""
    no = _gate(h)
    if no:
        _reply(h, no[0], {"ok": False, "error": "uploads need Claude Control opened by its owner"}, close=True)
        return True
    try:
        n = int(h.headers.get("Content-Length") or 0)
    except ValueError:
        n = 0
    cap = max_bytes()
    if n <= 0 or n > cap:
        _reply(h, 413, {"ok": False, "error": f"file must be 1 byte to {_gb(cap)}"}, close=True)
        return True
    full = room_for(n)
    if full:
        _reply(h, 507, {"ok": False, "error": full}, close=True)
        return True
    import urllib.parse
    name = urllib.parse.unquote(h.headers.get("X-Filename") or "upload")
    tmp, digest = spool_body(h.rfile, n)
    if not tmp:
        _reply(h, 400, {"ok": False, "error": "upload cut short"}, close=True)
        return True
    try:
        m = board_store.receive(tmp, name, "", "", board_store.device_of(h.headers.get("User-Agent")), "upload",
                                digest=digest, max_bytes=cap, spool=spool())
    except board_store.BadInput as e:
        _reply(h, 400, {"ok": False, "error": str(e)})
        return True
    except board_store.StoreError as e:
        _reply(h, 500, {"ok": False, "error": str(e)[:200]})
        return True
    m = _mark_attach(m)
    path = board_store.received_path(m)
    board_control.audit(board_control.caller(h), "upload", f"{m['id']} {n} bytes (legacy route) -> {path}")
    _reply(h, 200, {"ok": True, "path": path, "bytes": n, "item": board_store.public(m)})
    return True


# ---------------- one-request bodies: the Share sheet and the old route, streamed to the spool ----------------
def spool_body(rfile, n, prefix=".recv-"):
    """Read n bytes into a spool temp file, hashing as they come. (path, sha256 hex), or (None, None) when cut short."""
    fd, tmp = _mkstemp(prefix)
    h, left = hashlib.sha256(), n
    with os.fdopen(fd, "wb") as f:
        while left:
            b = rfile.read(min(left, 1 << 20))
            if not b:
                break
            f.write(b)
            h.update(b)
            left -= len(b)
    if left:
        board_store.unlink(tmp)
        return None, None
    return tmp, h.hexdigest()


def _mkstemp(prefix):
    import tempfile
    fd, tmp = tempfile.mkstemp(prefix=prefix, dir=_spool_dir())
    os.fchmod(fd, 0o600)
    return fd, tmp


class FormError(Exception):
    pass


def share_stream(rfile, n, ctype, field_cap=100_000, max_parts=50):
    """Parse a multipart/form-data body of n bytes from rfile without holding it: each file part goes to a spool
    temp file as it arrives. Returns ({field: text}, [(filename, path, size, sha256)]). The caller removes the files.
    An urlencoded body (a text-only share) is at most 1 MB and read whole. FormError on a malformed body."""
    fields, files = {}, []
    if ctype.lower().startswith("application/x-www-form-urlencoded"):
        if n > 1048576:
            raise FormError("a text share must be under 1 MB")
        import urllib.parse
        for k, v in urllib.parse.parse_qsl(rfile.read(n).decode("utf-8", "replace"), keep_blank_values=True)[:20]:
            fields.setdefault(k, v[:field_cap])
        return fields, files
    m = re.search(r'boundary="?([^";]{1,200})"?', ctype, re.I)
    if not m:
        raise FormError("no multipart boundary")
    delim = b"\r\n--" + m.group(1).encode("latin-1")
    left = [n]

    def more():
        if left[0] <= 0:
            return b""
        b = rfile.read(min(left[0], 1 << 20))
        left[0] -= len(b)
        if not b:
            raise FormError("share cut short")
        return b

    buf = b"\r\n"  # so the first boundary looks like every other one
    try:
        while True:  # find the first boundary
            i = buf.find(delim)
            if i >= 0:
                buf = buf[i + len(delim):]
                break
            if len(buf) > 4096:
                raise FormError("no first boundary")
            b = more()
            if not b:
                raise FormError("no first boundary")
            buf += b
        for _ in range(max_parts + 1):
            while len(buf) < 2:
                b = more()
                if not b:
                    raise FormError("share cut short")
                buf += b
            if buf[:2] == b"--":
                return fields, files  # the closing boundary
            if buf[:2] != b"\r\n":
                raise FormError("bad boundary")
            buf = buf[2:]
            while b"\r\n\r\n" not in buf:  # the part's headers
                if len(buf) > 16384:
                    raise FormError("part headers too long")
                b = more()
                if not b:
                    raise FormError("share cut short")
                buf += b
            head, buf = buf.split(b"\r\n\r\n", 1)
            disp = ""
            for line in head.decode("utf-8", "replace").split("\r\n"):
                if line.lower().startswith("content-disposition:"):
                    disp = line.split(":", 1)[1]
            name = _param(disp, "name")
            fname = _param(disp, "filename")
            if len(files) + len(fields) >= max_parts:
                raise FormError("too many parts")
            if fname is not None:
                fd, tmp = _mkstemp(".share-")
                out, hs, size = os.fdopen(fd, "wb"), hashlib.sha256(), 0
                files.append([os.path.basename(fname.replace("\\", "/")) or "shared", tmp, 0, ""])
            else:
                out, hs, size, text = None, None, 0, bytearray()
            try:
                while True:
                    i = buf.find(delim)
                    take = buf[:i] if i >= 0 else buf[:max(0, len(buf) - len(delim) + 1)]
                    if out:
                        out.write(take)
                        hs.update(take)
                        size += len(take)
                    elif len(text) < field_cap * 4:
                        text += take[:field_cap * 4 - len(text)]
                    buf = buf[len(take):]
                    if i >= 0:
                        buf = buf[len(delim):]
                        break
                    b = more()
                    if not b:
                        raise FormError("share cut short")
                    buf += b
            finally:
                if out:
                    out.close()
            if out:
                files[-1][2], files[-1][3] = size, hs.hexdigest()
            elif name and name not in fields:
                fields[name] = bytes(text).decode("utf-8", "replace")[:field_cap]
        raise FormError("too many parts")
    except BaseException:
        for f in files:
            board_store.unlink(f[1])
        raise


def _param(disp, key):
    """A Content-Disposition parameter (quoted or bare; filename* in UTF-8 wins), or None when absent."""
    m = re.search(r"(?:^|;)\s*" + key + r"\*\s*=\s*(?:UTF-8|utf-8)''([^;]*)", disp)
    if m:
        import urllib.parse
        return urllib.parse.unquote(m.group(1).strip())
    m = re.search(r'(?:^|;)\s*' + key + r'\s*=\s*"((?:[^"\\]|\\.)*)"', disp) or re.search(r"(?:^|;)\s*" + key + r"\s*=\s*([^;\s]*)", disp)
    return m.group(1).replace('\\"', '"') if m else None
