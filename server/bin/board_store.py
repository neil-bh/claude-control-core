"""board_store: the board's own share store (0.34.0, phase 1 of docs/plans/2026-11-17-shared-replaces-bridge.md).

Anything a session or a script hands the owner with `claude-control put` is COPIED here, so a scratchpad clean-up never
loses it, and shows in "Shared with you" beside the items read from transcripts (board_shares.py).

Layout: <root>/<id>/meta.json and <root>/<id>/<name> (the sanitised original basename); earlier versions of a
slugged item stay beside it as <name>.v<n> (at most KEEP_VERSIONS). Root: BOARD_SHARES_DIR, else
~/.local/state/claude-board/shares. Directories 700, files 600, every write atomic (temp file + rename) under one
flock, so the CLI and the board can both write.

Serving (serve_info) is deliberately narrow: inline only for picture, video, audio, PDF and plain-text types, Markdown
through board_markdown, HTML only under a sandbox CSP with no allow-same-origin; everything else downloads.

0.38.0 adds, all owner only: /s/<id>/thumb (a cached small picture of a picture or a video's first frame), ?v=N for a
kept earlier version, and pins ("pinned" keeps an item at the top of the drawer; "pin" = {glob, dir} also follows the
newest file matching a pattern, see sync_pin).

Owner only, always: the items never go into /api/state or /events (a visitor's page reads those); the page fetches
them from POST /api/control/shares, and the files come from GET /s/<id-or-slug>[/dl], both behind
board_control.allowed.
"""
import fcntl
import hashlib
import json
import mimetypes
import os
import re
import secrets
import shutil
import stat
import tempfile
import threading
import time
import urllib.parse

import board_util

MAX_BYTES = 200 * 1024 * 1024
KEEP_VERSIONS = 5           # earlier versions kept beside the current one
DEDUP_SECONDS = 60          # the same bytes put again this soon return the item already made
ID_RE = re.compile(r"^[A-Za-z0-9_-]{12}$")


def script_json(obj, **kw):
    """JSON safe to embed inside a <script> block (0.70.0): < > & and U+2028/2029 become \\u escapes, so a caption
    holding "<!--" or "<script" can never change how the page parses. The one helper every embedded blob uses."""
    s = json.dumps(obj, **kw)
    return (s.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
            .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def content_disposition(kind, name):
    """A Content-Disposition value that is safe for any file name (0.70.0): a Latin-1-safe quoted fallback plus the
    RFC 5987 filename* for the real name, so a Unicode name never raises while the header is written."""
    name = str(name or "file").replace("\r", "").replace("\n", "")
    ascii_name = re.sub(r'[^\x20-\x7e]', "_", name).replace('"', "").replace("\\", "_") or "file"
    if ascii_name == name.replace('"', "").replace("\\", "_"):
        return f'{kind}; filename="{ascii_name}"'
    return f"{kind}; filename=\"{ascii_name}\"; filename*=UTF-8''{urllib.parse.quote(name, safe='')}"


def new_id():
    """A fresh 12-character id that never starts with "-" (claude-control pin/rm/get would read that as an option)."""
    while True:
        sid = secrets.token_urlsafe(9)[:12]
        if sid[0] != "-":
            return sid
SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
_BAD = board_util.BAD

# extension -> (Content-Type, how): inline picture/video/audio/pdf/text, md (formatted), html (sandboxed)
SAFE = {
    "png": ("image/png", "inline"), "jpg": ("image/jpeg", "inline"), "jpeg": ("image/jpeg", "inline"),
    "gif": ("image/gif", "inline"), "webp": ("image/webp", "inline"), "avif": ("image/avif", "inline"),
    "mp4": ("video/mp4", "media"), "webm": ("video/webm", "media"), "mov": ("video/quicktime", "media"),
    "mp3": ("audio/mpeg", "media"), "m4a": ("audio/mp4", "media"), "ogg": ("audio/ogg", "media"), "wav": ("audio/wav", "media"),
    "pdf": ("application/pdf", "inline"),
    "txt": ("text/plain; charset=utf-8", "inline"), "log": ("text/plain; charset=utf-8", "inline"),
    "url": ("text/plain; charset=utf-8", "inline"),  # 0.39.0: a link the owner shared from his phone, kept as a .url file
    "json": ("text/plain; charset=utf-8", "inline"), "csv": ("text/plain; charset=utf-8", "inline"),
    "md": ("text/markdown", "md"), "markdown": ("text/markdown", "md"),
    "html": ("text/html; charset=utf-8", "html"), "htm": ("text/html; charset=utf-8", "html"),
    # 0.38.0: an SVG is a picture in the viewer, but opened on its own it is a document that could run script: it is
    # served under the same sandbox CSP as HTML, so nothing in it reaches the board's origin
    "svg": ("image/svg+xml", "html"),
}
# 0.38.0: source code and config read as plain text in the viewer (text/plain + nosniff: nothing runs)
for _e in ("py", "js", "mjs", "ts", "tsx", "jsx", "sh", "bash", "ps1", "psm1", "bat", "cmd", "css", "yaml", "yml", "toml", "ini", "cfg", "conf", "xml",
           "diff", "patch", "lua", "luau", "go", "rs", "c", "h", "cpp", "hpp", "java", "kt", "rb", "sql", "tsv", "dart", "srt", "vtt"):
    SAFE.setdefault(_e, ("text/plain; charset=utf-8", "inline"))
HTML_CSP = ("sandbox allow-scripts allow-popups allow-forms allow-downloads; "
            "default-src 'self' data: blob: 'unsafe-inline' 'unsafe-eval' https:")


class StoreError(Exception):
    """Something went wrong in the store (CLI exit 3)."""


class BadInput(StoreError):
    """The caller's fault: no such file, too big, a bad slug (CLI exit 2)."""


def root():
    return os.path.realpath(os.environ.get("BOARD_SHARES_DIR") or os.path.expanduser("~/.local/state/claude-board/shares"))


def _ensure_root():
    r = root()
    os.makedirs(r, mode=0o700, exist_ok=True)
    os.chmod(r, 0o700)
    return r


def _inside(path):
    """The real path when it is strictly inside the store, else None."""
    r, rp = root(), os.path.realpath(path)
    return rp if rp.startswith(r + os.sep) else None


def _item_dir(sid):
    if not isinstance(sid, str) or not ID_RE.match(sid):
        return None
    return _inside(os.path.join(root(), sid))


class _Lock:
    def __enter__(self):
        self.f = open(os.path.join(_ensure_root(), ".lock"), "a")
        os.chmod(self.f.name, 0o600)
        fcntl.flock(self.f, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        fcntl.flock(self.f, fcntl.LOCK_UN)
        self.f.close()


def _write_atomic(dest, data):
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=os.path.dirname(dest))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.chmod(tmp, 0o600)
        os.replace(tmp, dest)
    except BaseException:
        _unlink(tmp)
        raise


def _copy_atomic(src, dest):
    """Copy src to dest (mode 600) and return (size, sha256) of what was copied."""
    h, n = hashlib.sha256(), 0
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=os.path.dirname(dest))
    try:
        with os.fdopen(fd, "wb") as out, open(src, "rb") as f:
            while True:
                b = f.read(1 << 20)
                if not b:
                    break
                n += len(b)
                if n > MAX_BYTES:
                    raise BadInput(f"file is over {MAX_BYTES // 1048576} MB")
                h.update(b)
                out.write(b)
        os.chmod(tmp, 0o600)
        os.replace(tmp, dest)
    except BaseException:
        _unlink(tmp)
        raise
    return n, h.hexdigest()


def _unlink(p):
    try:
        os.unlink(p)
    except OSError:
        pass

unlink = _unlink  # public name for other modules; the underscore name stays for tests


FICLONE = 0x40049409   # linux ioctl: make dest share src's blocks copy-on-write (btrfs, xfs, ...); writes never reach src


def clone_or_copy(src, dest, excl=True):
    """Give dest its OWN bytes from src (0.70.0): a reflink when the filesystem has them, else a plain copy; never a
    hard link, so nothing outside the store can change what the store holds. Returns (how, sha256 or None): how is
    "clone" or "copy"; the sha is of what was copied (None for a clone: the filesystem snapshots src itself).
    excl: refuse to overwrite dest. A failed copy leaves no dest behind."""
    fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | (os.O_EXCL if excl else os.O_TRUNC), 0o600)
    try:
        with open(src, "rb") as f:
            try:
                fcntl.ioctl(fd, FICLONE, f.fileno())
                return "clone", None
            except OSError:
                pass
            h = hashlib.sha256()
            with os.fdopen(os.dup(fd), "wb") as out:
                while True:
                    b = f.read(1 << 20)
                    if not b:
                        break
                    h.update(b)
                    out.write(b)
        return "copy", h.hexdigest()
    except BaseException:
        _unlink(dest)
        raise
    finally:
        os.close(fd)


# ---------------- import ledger (0.70.0) ----------------
# <root>/.import-ledger.jsonl is append-only and survives delete, prune and keep_days: every file the importer ever
# brought in from the bridge (and every alias) leaves one row {src, sha256, size, mtime_ns, ino, name, id, at}, and
# deleting an imported item writes its rows too (an item imported before the ledger existed). The importer skips any
# file the ledger knows, so a deleted item never comes back on the next 15-minute run; `import-bridge --reimport`
# is the owner's explicit way past it.
LEDGER = ".import-ledger.jsonl"


def ledger_add(recs, item_id=""):
    """Append rows (dicts with at least src) to the ledger. No store lock is taken (an O_APPEND write of one short
    line is atomic), so it is safe inside delete()'s lock too."""
    rows = []
    for r in recs:
        if isinstance(r, dict) and r.get("src"):
            rows.append(json.dumps({"src": r["src"], "sha256": r.get("sha256"), "size": r.get("size"), "mtime_ns": r.get("mtime_ns"),
                                    "ino": r.get("ino"), "name": r.get("name") or os.path.basename(str(r["src"])),
                                    "id": r.get("id") or item_id, "at": r.get("at") or time.time()}, ensure_ascii=False))
    if not rows:
        return 0
    fd = os.open(os.path.join(_ensure_root(), LEDGER), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        os.write(fd, ("\n".join(rows) + "\n").encode())
    finally:
        os.close(fd)
    return len(rows)


def ledger_load():
    """Every ledger row, as a list of dicts (a damaged line is skipped, never fatal)."""
    out = []
    try:
        with open(os.path.join(root(), LEDGER), encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if isinstance(r, dict) and r.get("src"):
                    out.append(r)
    except OSError:
        pass
    return out


def _ledger_rows_of(m):
    rows = []
    imp = m.get("imported")
    if isinstance(imp, dict) and imp.get("src"):
        rows.append(dict(imp, id=m.get("id"), name=m.get("name")))
    for a in m.get("aliases") or []:
        if isinstance(a, dict) and a.get("src"):
            rows.append(dict(a, id=m.get("id")))
    return rows


def repair_links(dry_run=False):
    """One-off migration (0.70.0, `claude-control repair-links`): a store file whose link count is above 1 shares its
    bytes with something outside the store (an outbox file, a ~/Inbox link), so a writer there changes the item. Each
    is replaced by a private copy: temp file in the same folder, sha256 checked equal to the original, then an atomic
    rename. Returns {"found": n, "fixed": n, "bytes": n, "drifted": [ids whose bytes no longer match meta], "failed": [...]}."""
    got = {"found": 0, "fixed": 0, "bytes": 0, "drifted": [], "failed": []}
    r = root()
    try:
        names = [n for n in os.listdir(r) if ID_RE.match(n)]
    except OSError:
        return got
    with _Lock():
        for n in sorted(names):
            d = os.path.join(r, n)
            meta = _load_meta(d) or {}
            try:
                files = os.listdir(d)
            except OSError:
                continue
            for fn in files:
                p = os.path.join(d, fn)
                if fn == "meta.json" or fn.startswith(".tmp"):
                    continue
                try:
                    st = os.lstat(p)
                except OSError:
                    continue
                if not stat.S_ISREG(st.st_mode) or st.st_nlink < 2:
                    continue
                got["found"] += 1
                if dry_run:
                    continue
                tmp = os.path.join(d, ".tmp-repair-" + secrets.token_hex(4))
                try:
                    clone_or_copy(p, tmp)
                    want = sha256_of(p, limit=1 << 60)
                    if sha256_of(tmp, limit=1 << 60) != want or os.path.getsize(tmp) != st.st_size:
                        raise OSError("copy did not match")
                    if fn == meta.get("name") and meta.get("sha256") and meta["sha256"] != want:
                        got["drifted"].append(n)
                    os.chmod(tmp, 0o600)
                    os.replace(tmp, p)
                    got["fixed"] += 1
                    got["bytes"] += st.st_size
                except OSError as e:
                    _unlink(tmp)
                    got["failed"].append(f"{n}/{fn}: {type(e).__name__}")
    return got


def _save_meta(d, meta):
    _write_atomic(os.path.join(d, "meta.json"), json.dumps(meta, ensure_ascii=False, indent=1, sort_keys=True).encode())
    _all_drop()


def _load_meta(d):
    try:
        with open(os.path.join(d, "meta.json"), encoding="utf-8") as f:
            m = json.load(f)
    except (OSError, ValueError):
        return None
    return m if isinstance(m, dict) and m.get("id") == os.path.basename(d) else None


def sha256_of(path, limit=MAX_BYTES):
    h, n = hashlib.sha256(), 0
    with open(path, "rb") as f:
        while True:
            b = f.read(1 << 20)
            if not b:
                return h.hexdigest()
            n += len(b)
            if n > limit:
                return None
            h.update(b)


def clean_text(text, n):
    """One line of plain text (control and bidi characters removed), at most n characters."""
    t = _BAD.sub(lambda m: " " if m.group(0) in "\r\n\t" else "", str(text if text is not None else ""))
    return re.sub(r" {2,}", " ", t).strip()[:n].rstrip()


def safe_name(path):
    base = os.path.basename(str(path)) or "file"
    n = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._")
    if len(n) > 100:  # 0.53.0: a very long name keeps its extension (so it still opens as what it is)
        stem, ext = os.path.splitext(n)
        n = (stem[:100 - len(ext)] + ext) if 0 < len(ext) <= 12 else n[:100]
    return n if n and n != "meta.json" and not n.startswith(".tmp-") else "file"


def _html_title(path):
    if not path.lower().endswith((".html", ".htm")):
        return ""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            m = re.search(r"<title[^>]*>(.*?)</title>", f.read(65536), re.S | re.I)
    except OSError:
        return ""
    import html
    return clean_text(html.unescape(m.group(1)), 120) if m else ""


def _ext(name):
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def _mime(name):
    s = SAFE.get(_ext(name))
    return s[0].split(";")[0] if s else (mimetypes.guess_type(name)[0] or "application/octet-stream")


NOTIFIERS = ("push", "telegram")
DEFAULT_NOTIFY = ["push"]
def board_url():
    """Where this board is reached, for the links the CLI prints: BOARD_URL, else `url` in board.json (set it when a custom
    name fronts the board), else this machine's Tailscale name from `tailscale status`, else the local port."""
    env = os.environ.get("BOARD_URL")
    if env:
        return env.rstrip("/")
    try:
        cfg = os.environ.get("BOARD_CONFIG_DIR") or os.path.expanduser("~/.config/claude-board")
        with open(os.path.join(cfg, "board.json"), encoding="utf-8") as f:
            u = json.load(f).get("url")
        if isinstance(u, str) and u.startswith(("http://", "https://")):
            return u.rstrip("/")
    except (OSError, ValueError, AttributeError):
        pass
    try:
        import subprocess
        me = json.loads(subprocess.run(["tailscale", "status", "--json"], capture_output=True, text=True, timeout=5).stdout)["Self"]
        name = (me.get("DNSName") or "").rstrip(".")
        if name:
            return "https://" + name
    except Exception:
        pass
    return "http://127.0.0.1:8787"


def parse_notify(text):
    """'push,telegram' / 'none' -> a list of backends; BadInput for anything else."""
    t = str(text or "").strip().lower()
    if t in ("none", "off", ""):
        return []
    out = []
    for b in t.split(","):
        b = b.strip()
        if b not in NOTIFIERS:
            raise BadInput(f"--notify takes push, telegram or none (not {b!r})")
        if b not in out:
            out.append(b)
    return out


def put(path, caption="", project="", title="", slug=None, session="", notify=None):
    """Copy a file into the store and return its meta. A slug already in use makes a new version of that item; the
    same bytes put within DEDUP_SECONDS of an item's creation return that item. `notify` (a list of NOTIFIERS, None
    for the default, or the previous version's choice) says how board_notify tells the owner about it."""
    if notify is not None and (not isinstance(notify, (tuple, type([]))) or any(b not in NOTIFIERS for b in notify)):
        raise BadInput("notify is a list of push / telegram")
    src = os.path.realpath(os.path.expanduser(str(path)))
    if not os.path.isfile(src):
        raise BadInput(f"no such file: {path}")
    try:
        size = os.path.getsize(src)
    except OSError as e:
        raise BadInput(f"cannot read {path}: {e}")
    if size > MAX_BYTES:
        raise BadInput(f"file is over {MAX_BYTES // 1048576} MB")
    if slug is not None and (not isinstance(slug, str) or not SLUG_RE.match(slug) or ".." in slug):
        raise BadInput("a slug is 1-80 of A-Z a-z 0-9 . _ - and starts with a letter or digit")
    caption = clean_text(caption, 500)
    project = clean_text(project, 80)
    name = safe_name(src)
    title = clean_text(title, 120) or _html_title(src) or os.path.basename(src)[:120]
    try:
        digest = sha256_of(src)
    except OSError as e:
        raise BadInput(f"cannot read {path}: {e}")
    now = time.time()
    try:
        with _Lock():
            items = _all()
            if slug:
                prev = next((m for m in items if m.get("slug") == slug), None)
                if prev:
                    return _new_version(prev, src, name, digest, caption, title, project, session, now, notify)
            else:
                for m in items:
                    if m.get("sha256") == digest and now - float(m.get("created") or 0) <= DEDUP_SECONDS:
                        return _widen_notify(m, notify)
            r = _ensure_root()
            while True:
                sid = new_id()
                d = os.path.join(r, sid)
                try:
                    os.mkdir(d, 0o700)
                    break
                except FileExistsError:
                    continue
            os.chmod(d, 0o700)
            try:
                n, digest = _copy_atomic(src, os.path.join(d, name))
                meta = {"id": sid, "title": title, "caption": caption, "project": project, "session": clean_text(session, 40),
                        "kind": "file", "name": name, "mime": _mime(name), "size": n, "sha256": digest,
                        "created": now, "updated": now, "versions": 1, "slug": slug or None, "src": src, "history": [],
                        "notify": [*(DEFAULT_NOTIFY if notify is None else notify)]}
                _save_meta(d, meta)
            except BaseException:
                shutil.rmtree(d, ignore_errors=True)
                raise
            return meta
    except StoreError:
        raise
    except OSError as e:
        raise StoreError(f"store write failed: {e}")


def _widen_notify(m, notify):
    """The same bytes put twice in a row (`bridge send` then `bridge show`, 0.36.0): a later put that asks for a way
    to tell the owner the first did not (the first said none) adds it, as long as this version has not been notified yet.
    So the pair is one item and one ping, never zero."""
    want = [b for b in (notify or []) if b not in (m.get("notify") or [])]
    if not want or int((m.get("notified") or {}).get("v") or 0) == int(m.get("versions") or 1):
        return m
    d = _item_dir(m["id"])
    if not d:
        return m
    m = dict(m, notify=[*(m.get("notify") or []), *want])
    _save_meta(d, m)
    return m


HEARTBEAT = ".notifier-alive"
ALIVE_SECS = 30


def beat(now=None):
    """The running board's notifier says it is alive (every poll). Wrappers ask notifier_alive() before waiting
    for a receipt that only a running board can write."""
    r = _ensure_root()
    p = os.path.join(r, HEARTBEAT)
    tmp = f"{p}.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(f"{time.time() if now is None else now:.3f}\n")
    os.replace(tmp, p)


def notifier_alive(now=None, within=ALIVE_SECS):
    """(True, age) when the board's notifier beat within `within` seconds, else (False, age or None)."""
    try:
        with open(os.path.join(root(), HEARTBEAT), encoding="utf-8") as f:
            t = float(f.read().strip() or 0)
    except (OSError, ValueError):
        return False, None
    age = (time.time() if now is None else now) - t
    return -5 <= age <= within, age


def _new_version(prev, src, name, digest, caption, title, project, session, now, notify=None):
    d = _item_dir(prev["id"])
    if not d:
        raise StoreError("store item is damaged")
    if digest == prev.get("sha256") and name == prev.get("name"):
        return prev  # nothing changed
    v = int(prev.get("versions") or 1)
    incoming = os.path.join(d, ".tmp-incoming")
    n, digest = _copy_atomic(src, incoming)  # the new bytes first: a failed copy leaves the item as it was
    cur = os.path.join(d, os.path.basename(str(prev.get("name") or "")))
    hist = [*(prev.get("history") or [])]
    if prev.get("name") and os.path.isfile(cur):
        old = f"{os.path.basename(prev['name'])}.v{v}"
        os.replace(cur, os.path.join(d, old))
        hist.append({"v": v, "file": old, "size": prev.get("size"), "sha256": prev.get("sha256"), "at": prev.get("updated")})
    os.replace(incoming, os.path.join(d, name))
    while len(hist) > KEEP_VERSIONS:
        gone = hist.pop(0)
        _unlink(os.path.join(d, os.path.basename(str(gone.get("file") or ""))))
    meta = dict(prev, name=name, mime=_mime(name), size=n, sha256=digest, updated=now, versions=v + 1, src=src, history=hist,
                title=title or prev.get("title"), caption=caption or prev.get("caption", ""),
                project=project or prev.get("project", ""), session=clean_text(session, 40) or prev.get("session", ""),
                notify=[*(prev.get("notify", DEFAULT_NOTIFY) if notify is None else notify)])
    _save_meta(d, meta)
    return meta


_META_CACHE = {}  # id -> ((ino, mtime_ns, size) of meta.json, meta): 0.40.0, a store of thousands stays cheap to list
_META_LOCK = threading.Lock()  # 0.70.0: the board's threads (notifier, requests) all call _all()


_ALL_TTL = 1.5  # seconds a listing is reused: the badge/drawer polls ask again and again
_ALL_CACHE = {"at": 0.0, "root": None, "gen": None, "scan": None, "out": None}
GEN_FILE = ".generation"  # replaced by every write of this module, in whichever process: the listing's change signal


def _gen():
    try:
        st = os.stat(os.path.join(root(), GEN_FILE))
        return (st.st_ino, st.st_mtime_ns)
    except OSError:
        return None


def _all_drop():
    """A write happened: forget this process's listing and tell the other processes (the CLI writes the same store)."""
    _ALL_CACHE["out"] = _ALL_CACHE["scan"] = None
    try:
        p = os.path.join(root(), GEN_FILE)
        tmp = f"{p}.{os.getpid()}.{threading.get_ident()}"
        with open(tmp, "w") as f:
            f.write(f"{time.time_ns()}\n")
        os.replace(tmp, p)
    except OSError:
        pass


SCAN_INDEX = ".scan-index.json"  # 0.124.0: the parsed metas of the last scan, so a cold process skips opening every meta.json
SCAN_INDEX_V = 1


def _index_load(r):
    """{id: (sig, meta)} from the persisted index, or {} when it is missing, corrupt or from another version."""
    try:
        with open(os.path.join(r, SCAN_INDEX), encoding="utf-8") as f:
            d = json.load(f)
        if not isinstance(d, dict) or d.get("v") != SCAN_INDEX_V or d.get("root") != r:
            return {}
        out = {}
        for n, e in d["items"].items():
            sig, m = tuple(e[0]), e[1]
            if len(sig) == 3 and isinstance(m, dict) and m.get("id") == n:
                out[n] = (sig, m)
        return out
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError):
        return {}


def _index_save(r, fresh):
    try:
        p = os.path.join(r, SCAN_INDEX)
        tmp = f"{p}.{os.getpid()}.{threading.get_ident()}"
        with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            json.dump({"v": SCAN_INDEX_V, "root": r, "items": {n: [[*h[0]], h[1]] for n, h in fresh.items()}}, f,
                      ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, p)
    except OSError:
        pass


def _scan_meta():
    """[(meta, meta.json mtime)] for every item, one listdir and one stat each. A meta.json is parsed again only
    when it changed (every write replaces it, so its inode changes): ~2,400 items stay cheap. A cold process starts
    from the persisted index (SCAN_INDEX), checked by the same per-file stat, so it opens only what changed."""
    r = root()
    try:
        names = os.listdir(r)
    except OSError:
        return []
    with _META_LOCK:
        cache = _META_CACHE.copy()
    cold = not cache
    if cold:
        cache = _index_load(r)
    out, fresh, stat_, lstat_, join = [], {}, os.stat, os.lstat, os.path.join
    reparsed = 0
    for n in names:
        if not ID_RE.match(n):
            continue
        d = join(r, n)
        try:
            if not stat.S_ISDIR(lstat_(d).st_mode):  # a symlinked item folder is never followed (what _inside refused)
                continue
            st = stat_(join(d, "meta.json"))
        except OSError:
            continue
        sig = (st.st_ino, st.st_mtime_ns, st.st_size)
        hit = cache.get(n)
        if hit and hit[0] == sig:
            m = hit[1]
        else:
            m = _load_meta(d)
            if not m:
                continue
            hit = (sig, m)
            reparsed += 1
        fresh[n] = hit
        out.append((m, st.st_mtime))
    with _META_LOCK:
        _META_CACHE.clear()  # also forgets the items that are gone
        _META_CACHE.update(fresh)
    if reparsed or len(fresh) != len(cache):
        _index_save(r, fresh)
    return out


def _sorted_metas(scan):
    out = [m for m, _ in scan]
    out.sort(key=_order, reverse=True)
    return out


def _all():
    """Every item's meta, newest first (updated, then id). Reused for _ALL_TTL seconds (and dropped by every write
    of this module, in any process); the drawer polls this, and an imported bridge gallery is ~2,400 items."""
    now, r, gen = time.monotonic(), root(), _gen()
    c = _ALL_CACHE
    if c["out"] is None and c["scan"] is not None and c["root"] == r and c["gen"] == gen and now - c["at"] < _ALL_TTL:
        c["out"] = _sorted_metas(c["scan"])  # a notifier pass left it unsorted; sort once, on demand
    if c["out"] is not None and c["root"] == r and c["gen"] == gen and now - c["at"] < _ALL_TTL:
        return c["out"][:]
    scan = _scan_meta()
    out = _sorted_metas(scan)
    c.update(at=now, root=r, gen=gen, scan=scan, out=out)
    return out[:]

all_items = _all  # public name (not `all`: that is the builtin); the underscore name stays for tests


def recent(max_age, now=None):
    """The items whose meta.json changed within max_age seconds, from one fresh pass (the notifier's poll). The same
    pass refreshes the short-lived listing, so the next _all() does not walk the store again."""
    now = time.time() if now is None else now
    gen = _gen()
    scan = _scan_meta()
    _ALL_CACHE.update(at=time.monotonic(), root=root(), gen=gen, scan=scan, out=None)
    return [m for m, mt in scan if now - mt <= max_age]


def _order(m):
    return (float(m.get("updated") or 0), str(m.get("id") or ""))


def list(limit=50, offset=0, q=""):  # noqa: A001  (the CLI's verb)
    items = _all()
    if q:
        items = [m for m in items if _matches_text(m, _words(q))]
    return items[max(0, int(offset)):max(0, int(offset)) + max(0, int(limit))]


# ---------------- history: kinds, search, paging, storage use (0.40.0, phase 6) ----------------
KINDS = ("image", "video", "audio", "doc", "page", "app", "other")
_KIND_EXT = {
    "image": {"png", "jpg", "jpeg", "gif", "webp", "avif", "bmp", "svg", "psd", "heic", "tif", "tiff", "ico"},
    "video": {"mp4", "webm", "mov", "m4v", "mkv", "avi", "ogv"},
    "audio": {"mp3", "m4a", "ogg", "oga", "opus", "wav", "flac", "aac"},
    "page": {"html", "htm"},
    "app": {"apk", "aab", "exe", "msi", "msix", "appx", "zip", "7z", "rar", "dmg", "deb", "rbxl", "rbxlx", "rbxm", "jar"},
    "doc": {"md", "markdown", "pdf", "txt", "log", "url", "json", "jsonl", "csv", "tsv", "docx", "doc", "xlsx", "xls",
            "pptx", "odt", "ods", "rtf", "srt", "vtt", "yaml", "yml", "toml", "ini", "xml", "diff", "patch",
            "py", "js", "mjs", "ts", "tsx", "jsx", "sh", "bash", "css", "lua", "luau", "go", "rs", "c", "h", "cpp", "hpp",
            "java", "kt", "rb", "sql", "dart", "cfg", "conf", "ps1", "psm1", "bat", "cmd"},
}


def kind_of(name):
    """image, video, audio, doc, page, app or other: the drawer's kind filter, from the file name."""
    e = _ext(str(name or ""))
    return next((k for k, exts in _KIND_EXT.items() if e in exts), "other")


def _words(q):
    """The search's words, lower case. A pasted old bridge link or path (/in/<name>, https://…/#<name>, inbox/<name>)
    becomes its last part: the file name the store still knows (0.66.0)."""
    out = []
    for w in str(q or "").lower().split():
        w = urllib.parse.unquote(w.split("?", 1)[0])
        if "/" in w:
            w = w.rstrip("/").rsplit("/", 1)[-1]
        w = w.lstrip("#")
        if w:
            out.append(w)
    return out[:12]


def _base(path):
    return os.path.basename(str(path or ""))


def _hay(m):
    """Everything an item can be found by: title, caption, file name, project, slug, the name the old bridge gave it
    (with its `20260610T160742Z_` stamp, from imported.src or the bridge copy's path) and the other names and
    captions of the byte-identical files that were folded into it (aliases)."""
    parts = [m.get(k) or "" for k in ("title", "caption", "name", "project", "slug")]
    imp = m.get("imported") or {}
    for src in (imp.get("src"), m.get("bridge")):
        if src:
            parts.append(_base(src))
            parts.append(os.path.join(os.path.basename(os.path.dirname(str(src))), _base(src)))
    for a in m.get("aliases") or []:
        if isinstance(a, dict):
            parts += [a.get("name") or "", a.get("orig") or _base(a.get("src")), a.get("caption") or "", a.get("title") or ""]
    return " ".join(str(x) for x in parts).lower()


def _matches_text(m, words):
    """Every word of the search appears in the item's haystack (_hay), any case."""
    if not words:
        return True
    hay = _hay(m)
    return all(w in hay for w in words)


def resolve_bridge(box, name):
    """The item an old claude-bridge link points at (0.66.0). box: "in" / "inbox" (what the owner sent), "out" / "outbox"
    (what sessions published) or "" (any: /raw/ and /#name links). name: the file name as in the old URL, with or
    without its UTC stamp. Newest match wins; None when nothing in the store has that name."""
    name = urllib.parse.unquote(str(name or "")).strip().lstrip("#")
    if not name or "/" in name or "\x00" in name:
        return None
    d = {"in": "in", "inbox": "in", "out": "out", "outbox": "out"}.get(str(box or "").lower(), "")
    exact, plain = [], []
    for m in _all():
        if d and ("in" if m.get("dir") == "in" else "out") != d:
            continue
        imp = m.get("imported") or {}
        origs = [_base(imp.get("src")), _base(m.get("bridge"))] + [str(a.get("orig") or _base(a.get("src"))) for a in m.get("aliases") or [] if isinstance(a, dict)]
        if name in origs:
            exact.append(m)
        elif name == m.get("name") or name == m.get("slug") or any(
                name == str(a.get("name") or "") for a in m.get("aliases") or [] if isinstance(a, dict)):
            plain.append(m)
    pick = exact or plain
    return max(pick, key=_order) if pick else None


def _pinned(m):
    return bool(m.get("pinned") or m.get("pin"))


def _in_view(m, view):
    """An item belongs to a project or group page when it is that project's; a received item meant for no project in
    particular shows in every view (0.39.0). So does anything imported from the old bridge, sent or received (0.66.0:
    they were left out in 0.40.0 and a project's Files showed none of the 2,360)."""
    if not view:
        return True
    ps, g = set(view.get("p") or []), view.get("g") or ""
    p = str(m.get("project") or "")
    return (p in ps or bool(g and (p == g or p.startswith(g + "--")))
            or (not p and (m.get("dir") == "in" or bool(m.get("imported")))))


def cursor_of(m):
    """The paging cursor after an item: '<updated>:<id>' (the list's own order, so nothing is skipped or repeated)."""
    return f"{float(m.get('updated') or 0)!r}:{m.get('id')}"


def parse_cursor(c):
    t, _, i = str(c or "").partition(":")
    try:
        return (float(t), i) if ID_RE.match(i) else None
    except ValueError:
        return None


def query(view=None, q="", kind="", project="", direction="", pinned=False, unseen=False, before=None, limit=60):
    """(items, next cursor or None, total matching) for the owner's history: newest first, every filter applied
    (q: words in title/caption/name/project; kind: one of KINDS; project: exact; direction: out | in; pinned; unseen),
    then the page after `before` (a cursor_of)."""
    words, cur = _words(q), parse_cursor(before) if before else None
    kind = kind if kind in KINDS else ""
    direction = direction if direction in ("out", "in") else ""
    hits = []
    for m in _all():
        if not _in_view(m, view):
            continue
        if direction and ("in" if m.get("dir") == "in" else "out") != direction:
            continue
        if project and str(m.get("project") or "") != project:
            continue
        if kind and kind_of(m.get("name")) != kind:
            continue
        if pinned and not _pinned(m):
            continue
        if unseen and not is_unseen(m):
            continue
        if words and not _matches_text(m, words):
            continue
        hits.append(m)
    total = len(hits)
    if cur:
        hits = [m for m in hits if _order(m) < cur]
    limit = max(1, min(int(limit or 60), 200))
    page = hits[:limit]
    return page, (cursor_of(page[-1]) if len(hits) > limit else None), total


def item_bytes(m):
    """What an item takes on disk: its file and the earlier versions it keeps."""
    return int(m.get("size") or 0) + sum(int(h.get("size") or 0) for h in (m.get("history") or []) if isinstance(h, dict))


def usage(items=None):
    """{bytes, n, projects: [{p, bytes, n}] (largest first)} over the whole store (or `items`)."""
    per, tot, n = {}, 0, 0
    for m in _all() if items is None else items:
        b = item_bytes(m)
        tot, n = tot + b, n + 1
        p = str(m.get("project") or "") or ("(from the bridge)" if m.get("imported") else "(no project)")
        x = per.setdefault(p, [0, 0])
        x[0] += b
        x[1] += 1
    projects = [{"p": p, "bytes": v[0], "n": v[1]} for p, v in per.items()]
    projects.sort(key=lambda x: (-x["bytes"], x["p"]))
    return {"bytes": tot, "n": n, "projects": projects}


def get(sid):
    d = _item_dir(sid)
    return _load_meta(d) if d else None


def by_slug(slug):
    if not isinstance(slug, str) or not SLUG_RE.match(slug):
        return None
    return next((m for m in _all() if m.get("slug") == slug), None)


def resolve(ref):
    """An item by id, else by slug."""
    return get(ref) or by_slug(ref)


def delete(sid):
    d = _item_dir(sid)
    if not d:
        return False
    with _Lock():
        m = _load_meta(d)
        if not m:
            return False
        try:
            ledger_add(_ledger_rows_of(m), m.get("id"))   # an imported item stays deleted: the importer reads these rows
        except OSError:
            pass
        _remove_mirrors(m, d)
        shutil.rmtree(d)
        _all_drop()
    return True


def _same_bytes(path, m):
    try:
        return sha256_of(path, limit=1 << 60) == m.get("sha256")
    except OSError:
        return False


def _remove_mirrors(m, d):
    """Delete takes with it the copies the store made outside itself (0.70.0): the ~/Inbox mirror, and the copy (with
    its caption sidecar) that receive() put in the bridge inbox. Only files this store made: inside the inbox folder, and
    the same bytes as the item (or the same inode: a pre-0.70.0 hard link); the bridge's own files, which an import
    points at, are never touched."""
    store_file = os.path.join(d, os.path.basename(str(m.get("name") or "")))
    try:
        sst = os.stat(store_file)
    except OSError:
        sst = None
    ib = files_inbox()
    p = m.get("inbox")
    if p and ib and not m.get("imported"):
        rp = os.path.realpath(p)
        if rp.startswith(os.path.realpath(ib) + os.sep) and os.path.isfile(rp) and (
                (sst and os.stat(rp).st_ino == sst.st_ino and os.stat(rp).st_dev == sst.st_dev) or _same_bytes(rp, m)):
            _unlink(rp)
            try:
                os.rmdir(os.path.dirname(rp))   # the day folder, when that was its last file
            except OSError:
                pass
    p = m.get("bridge")
    bi = bridge_inbox()
    if p and bi and not m.get("imported"):
        rp = os.path.realpath(p)
        try:
            with open(rp + ".json", encoding="utf-8") as f:
                side = json.load(f)
        except (OSError, ValueError):
            side = {}
        if rp.startswith(os.path.realpath(bi) + os.sep) and os.path.isfile(rp) and isinstance(side, dict) \
                and side.get("board_id") == m.get("id") and _same_bytes(rp, m):
            _unlink(rp)
            _unlink(rp + ".json")


def set_caption(sid, text):
    d = _item_dir(sid)
    if not d:
        return None
    with _Lock():
        m = _load_meta(d)
        if not m:
            return None
        m["caption"] = clean_text(text, 500)
        _save_meta(d, m)
    return m


def update(sid, fn):
    """Re-read an item's meta under the store lock, let fn change it in place (fn returns False to leave it as it
    was) and save it atomically: the CLI and the board's notifier never overwrite each other's fields."""
    d = _item_dir(sid)
    if not d:
        return None
    with _Lock():
        m = _load_meta(d)
        if not m or fn(m) is False:
            return None
        _save_meta(d, m)
        return m


def record_notified(sid, version, sha, results, now=None):
    """Store the receipts of notifying one version: notified = {v, sha256, at, <backend>: {at, ok, n, err?}}. Nothing
    is written when a newer version arrived meanwhile (that one gets its own notification)."""
    def fn(m):
        if int(m.get("versions") or 1) != int(version) or m.get("sha256") != sha:
            return False
        m["notified"] = {"v": int(version), "sha256": sha, "at": now or time.time(), **results}
    return update(sid, fn)


def is_unseen(m):
    seen = m.get("seen") or {}
    return int(seen.get("v") or 0) < int(m.get("versions") or 1)


def mark_seen(sid, now=None):
    """The owner has looked at the current version. Returns the meta when this changed something, else None."""
    def fn(m):
        if not is_unseen(m):
            return False
        m["seen"] = {"at": now or time.time(), "v": int(m.get("versions") or 1)}
    return update(sid, fn)


def receipt_text(m):
    """One line for the CLI: what happened to the current version."""
    v = int(m.get("versions") or 1)
    rc = m.get("notified") or {}
    when = lambda t: time.strftime("%H:%M:%S", time.localtime(float(t)))
    lines = []
    if int(rc.get("v") or 0) != v:
        lines.append("notified: not yet" if m.get("notify", DEFAULT_NOTIFY) else "notified: off (--notify none)")
    else:
        for b in NOTIFIERS:
            r = rc.get(b)
            if isinstance(r, dict):
                lines.append(f"{b}: {'ok' if r.get('ok') else 'FAILED'} {when(r.get('at') or rc.get('at') or 0)}"
                             + (f" ({r['n']} device{'s' if r['n'] != 1 else ''})" if b == "push" and r.get("ok") else "")
                             + (f" ({r['err']})" if r.get("err") else ""))
    seen = m.get("seen") or {}
    lines.append(f"seen: {when(seen['at'])}" + ("" if int(seen.get("v") or 0) >= v else f" (version {seen.get('v')})")
                 if seen.get("at") else "seen: not yet")
    return lines


def file_of(meta):
    d = _item_dir(meta.get("id"))
    fp = _inside(os.path.join(d, os.path.basename(str(meta.get("name") or "")))) if d else None
    return fp if fp and os.path.isfile(fp) and os.path.dirname(fp) == d else None


def version_file(meta, v):
    """(path, name) of version v of an item (the current one, or one kept in its history), or (None, None)."""
    if not meta:
        return None, None
    cur = int(meta.get("versions") or 1)
    if v is None or int(v) == cur:
        fp = file_of(meta)
        return (fp, meta.get("name") or os.path.basename(fp)) if fp else (None, None)
    d = _item_dir(meta.get("id"))
    for h in meta.get("history") or []:
        if int(h.get("v") or 0) == int(v):
            f = os.path.basename(str(h.get("file") or ""))
            fp = _inside(os.path.join(d, f)) if d and f else None
            if fp and os.path.isfile(fp) and os.path.dirname(fp) == d:
                return fp, re.sub(r"\.v\d+$", "", f)
    return None, None


def serve_info(ref, download=False, version=None):
    """(path, mime, disposition, headers, how) for an item's latest version (or `version`, one kept in its history),
    or None. `how` is inline, media (Range allowed), md (format with board_markdown), html (sandboxed) or download."""
    m = resolve(ref)
    if m and m.get("pin") and version is None:
        m = sync_pin(m) or m  # a "latest matching" pin serves the newest file it follows
    fp, name = version_file(m, version)
    if not fp:
        return None
    ctype, how = SAFE.get(_ext(name), (mimetypes.guess_type(name)[0] or "application/octet-stream", "download"))
    if ctype.startswith("text/markdown"):
        ctype = "text/plain; charset=utf-8"
    if download:
        how = "download"
    headers = {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "private, no-store"}
    if how == "html":
        headers["Content-Security-Policy"] = HTML_CSP
    if how == "download":
        disp = content_disposition("attachment", name)
        ctype = "application/octet-stream"
    else:
        disp = content_disposition("inline", name)
    if how == "media":
        headers["Accept-Ranges"] = "bytes"
    return fp, ctype, disp, headers, how


def parse_range(header, size):
    """(start, end) inclusive for a single 'bytes=' range, None for no/ignorable header, 'bad' when unsatisfiable."""
    if not header:
        return None
    m = re.match(r"^bytes=(\d*)-(\d*)$", header.strip())
    if not m or (not m.group(1) and not m.group(2)):
        return None
    if m.group(1):
        start = int(m.group(1))
        end = int(m.group(2)) if m.group(2) else size - 1
    else:
        n = int(m.group(2))
        if n == 0:
            return "bad"
        start, end = max(0, size - n), size - 1
    end = min(end, size - 1)
    if start >= size or start > end:
        return "bad"
    return start, end


def public(meta):
    """What the owner's page receives for one item: no local paths."""
    name = meta.get("name") or ""
    how = SAFE.get(_ext(name), ("", "download"))[1]
    return {"id": meta["id"], "store": True, "kind": "file", "title": meta.get("title") or name, "name": name,
            "desc": meta.get("caption") or "", "project": meta.get("project") or "", "sid": (meta.get("session") or "")[:8],
            "ts": meta.get("updated") or meta.get("created") or 0, "first": meta.get("created") or 0,
            "versions": meta.get("versions") or 1, "size": meta.get("size") or 0, "mime": meta.get("mime") or "",
            "slug": meta.get("slug"), "inline": how != "download", "available": True,
            "notify": [*meta.get("notify", DEFAULT_NOTIFY)], "rc": _page_receipt(meta), "unseen": is_unseen(meta),
            "seenAt": (meta.get("seen") or {}).get("at"),
            # 0.38.0: pinned to the top of the drawer; a "latest matching" pin shows its pattern (never its folder);
            # the versions still kept (for the viewer's picker); whether /s/<id>/thumb can draw a picture of it
            "pinned": bool(meta.get("pinned") or meta.get("pin")), "follows": (meta.get("pin") or {}).get("glob") or None,
            "kept": sorted([int(meta.get("versions") or 1)] + [int(h.get("v") or 0) for h in meta.get("history") or [] if h.get("v")], reverse=True),
            "vat": {str(h.get("v")): h.get("at") for h in meta.get("history") or [] if h.get("v")},
            "thumb": thumb_kind(name) is not None,
            # 0.39.0: "in" for what the owner sent (the drawer's Received tab), from which device, and which sessions it went to
            "dir": "in" if meta.get("dir") == "in" else "out", "from": meta.get("from") or "",
            "sentTo": [{"s": str(x.get("s") or "")[:80], "at": x.get("at")} for x in (meta.get("sent_to") or [])[-5:] if isinstance(x, dict)],
            # 0.40.0: the kind filter's word for it, and whether it came over from the old claude-bridge gallery
            "fkind": kind_of(name), "imported": bool(meta.get("imported")),
            # 0.66.0: the other names of byte-identical files folded into this item (searchable), for the viewer
            "aka": [str(a.get("name") or "")[:120] for a in (meta.get("aliases") or [])[:8] if isinstance(a, dict) and a.get("name")]}


def _page_receipt(meta):
    """The current version's notification receipts for the page (no local paths, no secrets), or None."""
    rc = meta.get("notified") or {}
    if int(rc.get("v") or 0) != int(meta.get("versions") or 1):
        return None
    out = {"at": rc.get("at")}
    for b in NOTIFIERS:
        r = rc.get(b)
        if isinstance(r, dict):
            out[b] = {"ok": bool(r.get("ok")), "at": r.get("at"), "n": r.get("n"), "err": str(r.get("err") or "")[:160]}
    return out


_HASHES = {}  # realpath -> (mtime, size, sha256)


def _hash_cached(fp):
    try:
        st = os.stat(fp)
    except OSError:
        return None
    hit = _HASHES.get(fp)
    if hit and hit[0] == st.st_mtime and hit[1] == st.st_size:
        return hit[2]
    try:
        h = sha256_of(fp)
    except OSError:
        return None
    _HASHES[fp] = (st.st_mtime, st.st_size, h)
    return h


# ---------------- retention (0.40.0) ----------------
# ~/.config/claude-board/shares.json (BOARD_SHARES_CONFIG overrides): {"keep_days": null|N, "max_gb": null|N,
# "keep_pinned": true}. The default keeps everything forever, as the claude-bridge gallery did. When either limit is
# set the board's notifier applies it once a day; `claude-control prune` shows (--dry-run) or applies it by hand. A
# config that cannot be read is treated as "keep everything": a misread never deletes anything.
RETENTION_EVERY = 24 * 3600
RETENTION_MARK = ".retention-at"


def config_path():
    return os.environ.get("BOARD_SHARES_CONFIG") or os.path.expanduser("~/.config/claude-board/shares.json")


def retention_config():
    """(config, error or None). config = {keep_days, max_gb, keep_pinned}; anything unreadable keeps everything."""
    cfg = {"keep_days": None, "max_gb": None, "keep_pinned": True}
    try:
        with open(config_path(), encoding="utf-8") as f:
            raw = json.load(f)
    except FileNotFoundError:
        return cfg, None
    except (OSError, ValueError) as e:
        return cfg, f"{config_path()} is not readable JSON ({type(e).__name__}); keeping everything"
    if not isinstance(raw, dict):
        return cfg, f"{config_path()} is not a JSON object; keeping everything"
    for k in ("keep_days", "max_gb"):
        v = raw.get(k)
        if v is None:
            continue
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
            return {"keep_days": None, "max_gb": None, "keep_pinned": True}, f"{k} must be null or a number above 0; keeping everything"
        cfg[k] = float(v)
    if raw.get("keep_pinned") is False:
        cfg["keep_pinned"] = False
    return cfg, None


def prune_plan(older_than=None, project=None, kind=None, cfg=None, now=None):
    """[(meta, reason)] of what pruning would remove, oldest first. With older_than (days), project or kind it is
    exactly the items matching all of them; otherwise the retention config (keep_days, then max_gb, oldest first).
    Pinned items (and "latest matching" pins) are never in it, except under a config that says keep_pinned: false."""
    now = time.time() if now is None else now
    items = sorted(_all(), key=_order)  # oldest first
    if older_than is not None or project or kind:
        if kind and kind not in KINDS:
            raise BadInput(f"--kind is one of {', '.join(KINDS)}")
        if older_than is not None and (isinstance(older_than, bool) or float(older_than) < 0):
            raise BadInput("--older-than takes a number of days, 0 or more")
        out = []
        for m in items:
            if _pinned(m):
                continue
            if older_than is not None and now - float(m.get("updated") or 0) < float(older_than) * 86400:
                continue
            if project and str(m.get("project") or "") != project:
                continue
            if kind and kind_of(m.get("name")) != kind:
                continue
            why = [f"older than {float(older_than):g} days" if older_than is not None else "", f"project {project}" if project else "",
                   f"kind {kind}" if kind else ""]
            out.append((m, ", ".join(w for w in why if w)))
        return out
    cfg = cfg or retention_config()[0]
    keep = (lambda m: _pinned(m)) if cfg.get("keep_pinned", True) else (lambda m: False)
    out, gone = [], set()
    if cfg.get("keep_days"):
        for m in items:
            if not keep(m) and now - float(m.get("updated") or 0) > cfg["keep_days"] * 86400:
                out.append((m, f"older than {cfg['keep_days']:g} days"))
                gone.add(m["id"])
    if cfg.get("max_gb"):
        cap = cfg["max_gb"] * 1024 ** 3
        total = sum(item_bytes(m) for m in items if m["id"] not in gone)
        for m in items:
            if total <= cap:
                break
            if m["id"] in gone or keep(m):
                continue
            out.append((m, f"over {cfg['max_gb']:g} GB"))
            gone.add(m["id"])
            total -= item_bytes(m)
    return out


def prune(plan):
    """Delete what prune_plan chose. Returns (items removed, bytes freed)."""
    n = b = 0
    for m, _ in plan:
        if delete(m["id"]):
            n, b = n + 1, b + item_bytes(m)
    return n, b


def retention_due(now=None):
    """The daily prune, when the config sets a limit and the last one was over a day ago. Returns (removed, bytes,
    error) when it ran, else None."""
    cfg, err = retention_config()
    if err or not (cfg["keep_days"] or cfg["max_gb"]):
        return None
    now = time.time() if now is None else now
    mark = os.path.join(_ensure_root(), RETENTION_MARK)
    try:
        with open(mark, encoding="utf-8") as f:
            if now - float(f.read().strip() or 0) < RETENTION_EVERY:
                return None
    except (OSError, ValueError):
        pass
    n, b = prune(prune_plan(cfg=cfg, now=now))
    _write_atomic(mark, f"{now:.3f}\n".encode())
    return n, b, None


FIRST_OUT, FIRST_IN = 60, 30   # 0.40.0: the drawer's first window; older items come a page at a time ("Load more")


def listing(view=None, transcript_items=(), opts=None):
    """The owner's store items for this view and the ids of transcript-derived file items they replace (same bytes
    or same source path: the store copy wins).

    0.40.0: without search options, the first window: the newest FIRST_OUT sent and FIRST_IN received items, every
    pinned one, a paging cursor per direction (`next`), the totals, the storage use and the retention rule. With any
    of q / kind / project / dir / pinned / unseen / before, one page of query() instead (`next` a single cursor)."""
    o = opts or {}
    if any(o.get(k) for k in ("q", "kind", "project", "dir", "pinned", "unseen", "before")):
        page, nxt, total = query(view, o.get("q") or "", o.get("kind") or "", o.get("project") or "", o.get("dir") or "",
                                 bool(o.get("pinned")), bool(o.get("unseen")), o.get("before"), o.get("limit") or 60)
        return {"ok": True, "search": True, "items": [public(m) for m in page], "next": nxt, "total": total}
    out, nout, tout = query(view, direction="out", limit=FIRST_OUT)
    inn, nin, tin = query(view, direction="in", limit=FIRST_IN)
    have = {m["id"] for m in out + inn}
    pins = [m for m in _all() if _pinned(m) and _in_view(m, view) and m["id"] not in have]
    items = out + inn + pins
    every = _all()
    srcs = {m.get("src") for m in every if m.get("src")}
    shas = {m.get("sha256") for m in every if m.get("sha256")}
    hide = []
    for it in transcript_items or ():
        if it.get("kind") != "file" or not it.get("file"):
            continue
        fp = os.path.realpath(it["file"])
        if fp in srcs or (it.get("available") and _hash_cached(fp) in shas):
            hide.append(it.get("id"))
    cfg, err = retention_config()
    return {"ok": True, "items": [public(m) for m in items], "hide": hide, "next": {"out": nout, "in": nin},
            "total": {"out": tout, "in": tin}, "usage": usage(every if not view else [m for m in every if _in_view(m, view)]),
            # 0.52.0: Files shows the storage of the tab it is on (From Claude / From you), not the whole store
            "split": {d: usage([m for m in every if (m.get("dir") == "in") == (d == "in") and (not view or _in_view(m, view))])
                      for d in ("out", "in")},
            "keep": {"days": cfg["keep_days"], "gb": cfg["max_gb"], "err": err or ""}}


# ---------------- pins (0.38.0) ----------------
# A pin keeps an item at the top of the drawer. A "latest matching" pin also follows a pattern in a folder: the newest
# file matching it is copied in as a new version of the item once it has settled (unchanged for SETTLE seconds), so
# /s/<slug> always serves the newest build or editor, whatever it is called (claude-bridge's B12 "latest" pins and
# publish_editors.sh's fixed outbox names, in one).
SETTLE = 2.0


def set_pinned(sid, on):
    """Pin or unpin an item; unpinning a "latest matching" pin also stops it following its pattern."""
    def fn(m):
        if on:
            m["pinned"] = True
        else:
            m.pop("pinned", None)
            m.pop("pin", None)
    return update(sid, fn)


def newest_match(directory, pattern):
    """(path, stat) of the newest regular file matching the glob `pattern` inside `directory`, or (None, None)."""
    import glob as _glob
    best = (None, None)
    base = os.path.realpath(directory)
    for f in _glob.glob(os.path.join(glob_escape(base), pattern)):
        try:
            st = os.stat(f)
        except OSError:
            continue
        if not os.path.isfile(f) or os.path.basename(f).startswith(".") or st.st_size > MAX_BYTES:
            continue
        if best[1] is None or st.st_mtime > best[1].st_mtime:
            best = (f, st)
    return best


def glob_escape(p):
    import glob as _glob
    return _glob.escape(p)


def pin_latest(slug, pattern, directory, caption="", project="", title="", notify=None, session=""):
    """Make (or re-point) the item `slug` a "latest matching" pin: newest file matching `pattern` in `directory`.
    BadInput when the pattern is unusable or nothing matches yet."""
    if not isinstance(slug, str) or not SLUG_RE.match(slug) or ".." in slug:
        raise BadInput("a slug is 1-80 of A-Z a-z 0-9 . _ - and starts with a letter or digit")
    pattern = str(pattern or "")
    if not pattern or pattern.startswith("/") or ".." in pattern.split("/") or "\x00" in pattern:
        raise BadInput("--latest takes a pattern inside --dir, such as 'level-editor*.html'")
    directory = os.path.realpath(os.path.expanduser(str(directory or ".")))
    if not os.path.isdir(directory):
        raise BadInput(f"no such folder: {directory}")
    fp, _ = newest_match(directory, pattern)
    if not fp:
        raise BadInput(f"nothing matches {pattern!r} in {directory} yet")
    m = put(fp, caption, project, title, slug, session, notify)
    pin = {"glob": pattern, "dir": directory, "title": clean_text(title, 120)}
    return update(m["id"], lambda x: x.update(pinned=True, pin=pin)) or m


def sync_pin(m, now=None):
    """Bring one "latest matching" pin up to date. Returns the (possibly new) meta, or None when nothing changed."""
    pin = m.get("pin") or {}
    if not pin.get("glob") or not pin.get("dir"):
        return None
    fp, st = newest_match(pin["dir"], pin["glob"])
    if not fp:
        return None
    now = time.time() if now is None else now
    sig = [os.path.realpath(fp), st.st_size, st.st_mtime_ns]
    if pin.get("last") == sig or now - st.st_mtime < SETTLE:
        return None  # nothing new, or still being written
    try:
        got = put(fp, "", m.get("project") or "", pin.get("title") or "", m.get("slug"), "", None) if m.get("slug") else None
    except StoreError:
        return None
    if not got:
        return None
    return update(got["id"], lambda x: x.setdefault("pin", {}).update(last=sig) if x.get("pin") else False) or got


def sync_pins(now=None):
    """Every "latest matching" pin, brought up to date (the board's notifier runs this each poll)."""
    out = []
    for m in _all():
        if m.get("pin"):
            got = sync_pin(m, now)
            if got:
                out.append(got)
    return out


# ---------------- thumbnails (0.38.0) ----------------
# /s/<id>/thumb: a picture's or a video's first frame, at most THUMB_PX on its long side, cached in the item's folder
# as .thumb-<sha>.<ext> (a new version has a new sha, so the old thumbnail is simply replaced). Pillow when it is
# there, else ffmpeg; one decode at a time; pictures over MAX_PIXELS are not decoded (the drawer shows an icon).
THUMB_PX = 480
MAX_PIXELS = 60_000_000
IMAGE_EXT = {"png", "jpg", "jpeg", "gif", "webp", "avif", "bmp"}
VIDEO_EXT = {"mp4", "webm", "mov", "m4v"}
_THUMB_LOCK = __import__("threading").Lock()


def thumb_kind(name):
    e = _ext(str(name or ""))
    return "image" if e in IMAGE_EXT else "video" if e in VIDEO_EXT else None


def _thumb_pil(src, out):
    try:
        from PIL import Image, ImageOps, features
    except ImportError:
        return None
    try:
        with Image.open(src) as im:
            if im.width * im.height > MAX_PIXELS:
                return False
            im.draft("RGB", (THUMB_PX * 2, THUMB_PX * 2))
            im = ImageOps.exif_transpose(im)
            im.thumbnail((THUMB_PX, THUMB_PX))
            webp = features.check("webp")
            if not webp or im.mode not in ("RGB", "RGBA"):
                im = im.convert("RGBA" if webp and ("A" in im.mode or "transparency" in im.info) else "RGB")
            im.save(out, "WEBP" if webp else "JPEG", quality=78)
            return "image/webp" if webp else "image/jpeg"
    except Exception:  # a damaged or unknown picture is an icon in the drawer, never a crash
        return False


def _thumb_ffmpeg(src, out):
    ff = shutil.which("ffmpeg")
    if not ff:
        return None
    import subprocess
    try:
        r = subprocess.run([ff, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", src, "-frames:v", "1",
                            "-vf", f"scale='min({THUMB_PX},iw)':'min({THUMB_PX},ih)':force_original_aspect_ratio=decrease",
                            "-f", "image2", "-c:v", "mjpeg", "-q:v", "5", out],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    return "image/jpeg" if r.returncode == 0 and os.path.isfile(out) and os.path.getsize(out) > 0 else False


THUMB_TYPES = {"webp": "image/webp", "jpg": "image/jpeg"}


def thumb(ref):
    """(path, content type) of an item's cached thumbnail, made on first ask; (original, type) for a picture when
    neither Pillow nor ffmpeg is installed (the page scales it); None when there is no thumbnail to be had."""
    m = resolve(ref)
    fp = file_of(m) if m else None
    kind = thumb_kind(m.get("name")) if fp else None
    if not kind:
        return None
    d = os.path.dirname(fp)
    key = re.sub(r"[^0-9a-f]", "", str(m.get("sha256") or ""))[:16] or "x"

    def cached():
        for e, ct in THUMB_TYPES.items():
            p = os.path.join(d, f".thumb-{key}.{e}")
            if os.path.isfile(p):
                return p, ct
        return "none" if os.path.isfile(os.path.join(d, f".thumb-{key}.none")) else None

    hit = cached()
    if hit:
        return None if hit == "none" else hit
    with _THUMB_LOCK:  # one decode at a time
        hit = cached()
        if hit:
            return None if hit == "none" else hit
        tmp = os.path.join(d, f".tmp-thumb-{os.getpid()}")
        got = None
        try:
            if kind == "image":
                got = _thumb_pil(fp, tmp + ".img")
                if got is None:
                    got = _thumb_ffmpeg(fp, tmp + ".img")
                    if got is None:  # no tool at all: the original, scaled by the page
                        return fp, _mime(m.get("name") or "")
            else:
                got = _thumb_ffmpeg(fp, tmp + ".img")
            for n in os.listdir(d):  # the thumbnails of earlier versions
                if n.startswith(".thumb-"):
                    _unlink(os.path.join(d, n))
            if not got:
                with open(os.path.join(d, f".thumb-{key}.none"), "w"):
                    pass
                return None
            e = "webp" if got == "image/webp" else "jpg"
            dest = os.path.join(d, f".thumb-{key}.{e}")
            os.chmod(tmp + ".img", 0o600)
            os.replace(tmp + ".img", dest)
            return dest, got
        except OSError:
            return None
        finally:
            _unlink(tmp + ".img")



# ---------------- received (0.39.0, phase 5) ----------------
# What the owner sends IN (the drawer's Received tab, the phone's Share sheet) is kept in the same store, marked dir "in",
# with his caption, the device it came from and an optional project it is meant for. It is never notified (he sent
# it) and counts as seen from the start. A copy also goes into the claude-bridge inbox under the bridge's own naming
# (<UTC stamp>_<safe stem><.ext> plus a <name>.json caption sidecar), so `bridge inbox` and the scripts that read that
# folder directly (suno_intake.py, a game's blend.py: they sort on the stamp) keep working unchanged.
RECEIVE_MAX = int(os.environ.get("BOARD_RECEIVE_MAX") or 100 * 1024 * 1024)
_BRIDGE_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


def bridge_inbox():
    """The claude-bridge inbox folder to mirror received files into: only when BOARD_BRIDGE_INBOX names one (tests).
    The bridge is retired (20 Nov 2026): its old inbox is a read-only archive and nothing new is copied there."""
    d = os.environ.get("BOARD_BRIDGE_INBOX")
    return d if d and os.path.isdir(d) else None


def device_of(user_agent):
    """phone or laptop, from the browser's User-Agent."""
    return "phone" if re.search(r"Android|iPhone|iPad|iPod|Mobile", str(user_agent or "")) else "laptop"


def receive_tmp():
    """A fresh temp file inside the store (so the item is made by a rename); the caller writes it, then receive()."""
    fd, tmp = tempfile.mkstemp(prefix=".tmp-recv-", dir=_ensure_root())
    os.close(fd)
    os.chmod(tmp, 0o600)
    return tmp


def _bridge_copy(src, filename, meta):
    """Copy a received file into the bridge inbox as the bridge names it, with its caption sidecar. Returns the path,
    or "" when there is no bridge inbox (or the copy failed: the store item stands either way)."""
    d = bridge_inbox()
    if not d:
        return ""
    stem = (_BRIDGE_SAFE.sub("_", os.path.splitext(os.path.basename(filename))[0]).strip("._") or "file")[:120]
    ext = _BRIDGE_SAFE.sub("", os.path.splitext(filename)[1].lstrip("."))[:10]
    ext = "." + ext if ext else ""
    base = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(meta["created"])) + "_" + stem
    try:
        n = 0
        while True:
            cand = os.path.join(d, f"{base}{'_' + str(n) if n else ''}{ext}")
            if not os.path.exists(cand) and not os.path.exists(cand + ".json"):
                try:
                    fd = os.open(cand, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
                    break
                except FileExistsError:
                    pass
            n += 1
        with os.fdopen(fd, "wb") as out, open(src, "rb") as f:
            shutil.copyfileobj(f, out, 1 << 20)
        import datetime
        side = {"saved_as": cand, "filename": os.path.basename(cand), "caption": meta.get("caption") or "",
                "from": "claude-control-" + (meta.get("via") or "upload"), "device": meta.get("from") or "",
                "project": meta.get("project") or "", "board_id": meta["id"],
                "received_at": datetime.datetime.fromtimestamp(meta["created"], datetime.timezone.utc).isoformat(),
                "size_bytes": meta.get("size") or 0}
        with open(cand + ".json", "w", encoding="utf-8") as f:
            json.dump(side, f, indent=2, ensure_ascii=False)
        return cand
    except OSError:
        return ""


INBOX = None  # 0.53.0: the server inbox folder (~/Inbox), set by board_upload.setup() when the board starts


AUTO_INBOX = False  # 0.70.0: set by claude-telegram (its own process, which never ran board_upload.setup)


def default_inbox():
    """~/Inbox, but only for a real run: the account's own HOME, not a throwaway (BOARD_NO_PUSH), and the folder
    (board_upload.setup makes it, as a link to the data disk) must already exist. Else None."""
    try:
        import pwd
        own = pwd.getpwuid(os.getuid()).pw_dir
    except (ImportError, KeyError):
        return None
    if os.environ.get("BOARD_NO_PUSH") or os.path.realpath(os.path.expanduser("~")) != os.path.realpath(own):
        return None
    d = os.path.expanduser("~/Inbox")
    return d if os.path.isdir(d) else None


def files_inbox():
    """The server inbox every received file is also materialised in (BOARD_FILES_INBOX overrides, for tests), or None
    when there is none (the CLI, a throwaway board): the store item stands either way. The Telegram poller (its own
    process) sets AUTO_INBOX and gets ~/Inbox like an upload does."""
    d = os.environ.get("BOARD_FILES_INBOX") or INBOX or (default_inbox() if AUTO_INBOX else None)
    return d if d and os.path.isdir(d) else None


def display_name(raw, limit=150):
    """A received file's name as the owner sees it and as it lands in ~/Inbox: the basename only (either slash), Unicode
    kept (NFC), no control, NUL or bidi characters, none of <>:"|?* , no leading dot (never hidden, never "..") and
    at most `limit` UTF-8 bytes with its extension kept."""
    import unicodedata
    s = unicodedata.normalize("NFC", str(raw or "")).replace("\\", "/").rsplit("/", 1)[-1]
    s = re.sub(r"\s+", " ", re.sub(r'[<>:"|?*]', "_", _BAD.sub("", s))).strip().lstrip(".").strip()
    if not s:
        return "file"
    stem, ext = os.path.splitext(s)
    if len(ext.encode()) > 20 or not stem:
        stem, ext = s, ""
    while stem and len((stem + ext).encode()) > limit:
        stem = stem[:-1]
    return (stem.rstrip() or "file") + ext


def _inbox_copy(src, filename, meta):
    """Materialise a received file as ~/Inbox/<YYYY-MM-DD>/<name> (London date; "name (2).ext" on a collision): its own
    copy (a reflink where the disk has them), never a hard link (0.70.0: an editor in ~/Inbox must not change the
    store's bytes). Returns the path, or "" when there is no inbox or it failed (the store item stands either way)."""
    d = files_inbox()
    if not d:
        return ""
    try:
        day = os.path.join(d, time.strftime("%Y-%m-%d", time.localtime(meta["created"])))
        os.makedirs(day, mode=0o750, exist_ok=True)
        stem, ext = os.path.splitext(display_name(filename))
        for n in range(1, 1000):
            cand = os.path.join(day, stem + (f" ({n})" if n > 1 else "") + ext)
            try:
                clone_or_copy(src, cand)
                return cand
            except FileExistsError:
                continue
    except OSError:
        pass
    return ""


def receive(tmp, filename, caption="", project="", device="", via="upload", digest=None, max_bytes=None, spool=None):
    """Make a received item from `tmp` (a receive_tmp() file the caller has written, or a finished upload in the
    board_upload spool; it is moved, never copied when on the same disk), drop its copy into the bridge inbox (files up
    to RECEIVE_MAX: the bridge folder is on /) and materialise it in ~/Inbox. Returns the meta. BadInput when it is
    empty or over the cap (RECEIVE_MAX, or `max_bytes` for the chunked upload). `digest`: its sha256 when the caller
    hashed it while it arrived (a 4 GB file is not read twice)."""
    limit = int(max_bytes or RECEIVE_MAX)
    try:
        size = os.path.getsize(tmp)
        rp = os.path.realpath(tmp)
        if not (_inside(tmp) or (spool and rp.startswith(os.path.realpath(spool) + os.sep))):
            raise BadInput("not a store temp file")
        if size <= 0 or size > limit:
            raise BadInput(f"a file must be 1 byte to {limit // 1048576} MB")
        name = safe_name(filename)
        digest = digest or sha256_of(tmp, limit)
        now = time.time()
        with _Lock():
            r = _ensure_root()
            while True:
                sid = new_id()
                d = os.path.join(r, sid)
                try:
                    os.mkdir(d, 0o700)
                    break
                except FileExistsError:
                    continue
            try:
                dest = os.path.join(d, name)
                try:
                    os.replace(tmp, dest)
                except OSError:  # another disk (a spool elsewhere): copy, then the temp goes in `finally`
                    with open(tmp, "rb") as f, open(dest, "wb") as out:
                        shutil.copyfileobj(f, out, 1 << 20)
                os.chmod(dest, 0o600)
                meta = {"id": sid, "title": clean_text(display_name(filename), 120) or name, "caption": clean_text(caption, 500),
                        "project": clean_text(project, 80), "session": "", "kind": "file", "name": name, "mime": _mime(name),
                        "size": size, "sha256": digest, "created": now, "updated": now, "versions": 1, "slug": None, "src": "",
                        "history": [], "notify": [], "dir": "in", "from": device if device in ("phone", "laptop") else "",
                        "via": via if via in ("upload", "share") else "upload", "seen": {"at": now, "v": 1}}
                meta["bridge"] = _bridge_copy(dest, str(filename), meta) if size <= RECEIVE_MAX else ""
                meta["inbox"] = _inbox_copy(dest, str(filename), meta)
                _save_meta(d, meta)
            except BaseException:
                shutil.rmtree(d, ignore_errors=True)
                raise
        return meta
    except StoreError:
        raise
    except OSError as e:
        raise StoreError(f"store write failed: {e}")
    finally:
        _unlink(tmp)


def receive_text(title="", text="", url="", device="", project=""):
    """A Share of text or a link (no file) becomes an item: a .url file for a link, else a .txt. Returns the meta."""
    title, text, url = (clean_text(title, 200), str(text or "")[:100_000].strip(), clean_text(url, 2000))
    if not url:  # Android often puts the shared link in `text`
        m = re.fullmatch(r"(?s)(.*?)\s*(https?://\S+)\s*", text)
        if m and len(m.group(2)) <= 2000:
            text, url = m.group(1).strip(), m.group(2)
    if not (title or text or url):
        raise BadInput("nothing was shared")
    if url and not re.match(r"^https?://", url, re.I):
        raise BadInput("a shared link must start with http:// or https://")
    stem = (re.sub(r"[^A-Za-z0-9._-]+", "-", title or (re.sub(r"^https?://(www\.)?", "", url) if url else text[:40])).strip("-._") or "shared")[:60]
    if url:
        body, name = f"[InternetShortcut]\r\nURL={url}\r\n", stem + ".url"
        caption = " ".join(x for x in (title, clean_text(text, 400)) if x) or url
    else:
        body, name = (title + "\n\n" if title else "") + text + "\n", stem + ".txt"
        caption = title or clean_text(text, 200)
    tmp = receive_tmp()
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(body)
    return receive(tmp, name, caption, project, device, "share")


def share_origin_ok(origin, fetch_site, host):
    """The cross-site guard for the Share sheet's POST, which cannot carry X-Board: refused when the browser says it
    came from another site, or names another origin; a missing or "null" Origin is accepted only when the browser
    says the user started it (Sec-Fetch-Site none: the Share sheet) or it came from this origin."""
    fetch_site, origin = str(fetch_site or "").lower(), str(origin or "")
    if fetch_site in ("cross-site", "same-site"):
        return False
    if origin and origin != "null":
        return origin.split("://", 1)[-1] == str(host or "")
    return fetch_site in ("same-origin", "none")


def received_path(meta):
    """The path a session should read: the ~/Inbox file (0.53.0), else the bridge inbox copy, while still there; else
    the store's own file."""
    for k in ("inbox", "bridge"):
        b = meta.get(k) or ""
        if b and os.path.isfile(b):
            return b
    return file_of(meta)


def mark_sent(sid, session, now=None):
    """Record that a received item was handed to a session (the newest five are kept)."""
    def fn(m):
        m["sent_to"] = [*(m.get("sent_to") or []), {"s": str(session)[:80], "at": now or time.time()}][-5:]
    return update(sid, fn)


def received(limit=50):
    return [m for m in _all() if m.get("dir") == "in"][:max(0, int(limit))]

# 0.52.0: the drawer half that lived here (STORE_JS) is gone: Files (board_files.py) draws the store itself.
