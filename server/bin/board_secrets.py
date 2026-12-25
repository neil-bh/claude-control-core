"""board_secrets: single-use, encrypted secrets between the owner and the sessions (phase 8 of
docs/plans/2026-11-17-shared-replaces-bridge.md). The board's own replacement for `bridge secret`.

Two directions, one store:
  * a session hands the owner a credential: `claude-control secret put <name> [--file p | stdin]`. the owner gets a push that
    names it (never the value) and a sealed card in the Secrets app (/secrets/); "Reveal once" shows the value in his
    browser and destroys the entry. He can also run the printed `claude-control secret get <token> --stdout` in his terminal.
  * the owner hands a session a credential: the Secrets app's "To Claude" tab. The page shows the
    token once with the line a session runs (`claude-control secret get <token> --out <path>`), and can type ONLY that
    line (never the value) into a running session through board_control.prompt.

Storage: BOARD_SECRETS_DIR, else ~/.local/state/claude-board/secrets (700). `key` (600) is a Fernet key made on
first use. An entry is <id>.enc (the Fernet token of the value, 600) + <id>.json (name, direction, times, the
SHA-256 of its retrieval token; never the token, never the value). A value is never written to disk unencrypted
by this module; plaintext travels only in memory, to the --out file (600) the caller named, or to the owner's page.

Single-use by deletion: the first get/reveal attempt with a live token claims the ciphertext by an atomic rename and
removes the entry whatever happens next (success, a bad key, a write error). Expired entries are removed on every
access and by the board's notifier thread (tick). The token is 128 random bits (hex); it is found by comparing
SHA-256 digests with hmac.compare_digest, so neither the token nor a timing difference sits in the store.

Trade-off, same as the bridge vault: one key for every entry, kept on the same host as the store under the same
user. Encryption at rest keeps values out of greps, backups and accidental cats; it does not stop a process running
as owner, which could read the key. The vault's real protections are single use, a short TTL and plaintext never
passing through chat, a log or a notification.

Board routes (owner only, same origin, via board_control.handle_post; every reply is Cache-Control: no-store):
  POST /api/control/secrets          the entries' public fields (no token, no value)
  POST /api/control/secrets/new      {name, value, ttl} -> {token, get} shown once (direction: to a session)
  POST /api/control/secrets/send     {token, session} types only the get line into that session's pane
  POST /api/control/secrets/reveal   {id} -> {name, value}, then the entry is gone (only one meant for the owner)
  POST /api/control/secrets/rm       {id}
The audit log names the entry id and the outcome, never a name's value, the token or the value.
"""
import fcntl
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import tempfile
import time

import board_util

MAX_VALUE = 64 * 1024        # CLI; the board's form is bounded by its 20 KB request body
DEFAULT_TTL = 15 * 60
MAX_TTL = 7 * 24 * 3600
NOTIFY_AGE = 15 * 60         # an entry older than this that was never notified is left alone (no flood on start)
ID_RE = re.compile(r"^[0-9a-f]{12}$")
TOKEN_RE = re.compile(r"^[0-9a-f]{32}$")
TO_OWNER, TO_SESSION = "to-owner", "to-session"
_BAD = board_util.BAD


class SecretError(Exception):
    """A get/reveal/put that cannot go ahead; str() is safe to show (it never holds a value)."""


class BadInput(SecretError):
    pass


def root():
    return os.environ.get("BOARD_SECRETS_DIR") or os.path.expanduser("~/.local/state/claude-board/secrets")


def _ensure():
    r = root()
    os.makedirs(r, mode=0o700, exist_ok=True)
    os.chmod(r, 0o700)
    return r


class _Lock:
    def __enter__(self):
        self.f = os.fdopen(os.open(os.path.join(_ensure(), ".lock"), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), "a")
        fcntl.flock(self.f, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        fcntl.flock(self.f, fcntl.LOCK_UN)
        self.f.close()


def _fernet():
    from cryptography.fernet import Fernet
    r = _ensure()
    kp = os.path.join(r, "key")
    if not os.path.exists(kp):  # made once: written to a temp file, then linked in (a racing maker keeps the first)
        fd, tmp = tempfile.mkstemp(dir=r, prefix=".key-")
        try:
            os.write(fd, Fernet.generate_key())
            os.fsync(fd)
            os.close(fd)
            try:
                os.link(tmp, kp)
            except FileExistsError:
                pass
        finally:
            os.unlink(tmp)
    os.chmod(kp, 0o600)
    with open(kp, "rb") as f:
        return Fernet(f.read().strip())


def _write_new(path, data, mode=0o600):
    """Atomic: a temp file (600 from the start) renamed into place."""
    d = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-")
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.rename(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _paths(sid):
    r = root()
    return os.path.join(r, sid + ".enc"), os.path.join(r, sid + ".json")


def _load(sid):
    try:
        with open(_paths(sid)[1], encoding="utf-8") as f:
            m = json.load(f)
        return m if isinstance(m, dict) and m.get("id") == sid else None
    except (OSError, ValueError):
        return None


def _save(m):
    _write_new(_paths(m["id"])[1], json.dumps(m).encode())


def _burn(sid):
    for p in _paths(sid):
        try:
            os.remove(p)
        except FileNotFoundError:
            pass


HISTORY_MAX = 200


def _hist(ev, m, **kw):
    """One line in the audit trail (history.jsonl, 600): when, which entry, what happened. Names and ids only, never a
    value or a token. Appended with O_APPEND (a short line is atomic) so it is safe inside or outside the lock."""
    try:
        rec = {"t": time.time(), "id": m.get("id"), "name": m.get("name"), "dir": m.get("dir"), "ev": ev}
        rec.update({k: clean_text(v, 80) for k, v in kw.items() if v})
        fd = os.open(os.path.join(_ensure(), "history.jsonl"), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")
    except OSError:
        pass


def history(limit=60):
    """The newest `limit` trail lines, newest first (no values, no tokens: _hist never holds one)."""
    try:
        with open(os.path.join(root(), "history.jsonl"), encoding="utf-8") as f:
            lines = f.readlines()[-HISTORY_MAX:]
    except OSError:
        return []
    out = []
    for ln in reversed(lines):
        try:
            r = json.loads(ln)
            if isinstance(r, dict) and r.get("ev"):
                out.append({k: r.get(k) for k in ("t", "id", "name", "dir", "ev", "to")})
        except ValueError:
            continue
        if len(out) >= limit:
            break
    return out


def _trim_history():
    p = os.path.join(root(), "history.jsonl")
    try:
        with open(p, encoding="utf-8") as f:
            lines = f.readlines()
        if len(lines) > HISTORY_MAX * 2:
            _write_new(p, "".join(lines[-HISTORY_MAX:]).encode())
    except OSError:
        pass


def _ids():
    try:
        names = os.listdir(root())
    except OSError:
        return []
    return sorted(n[:-5] for n in names if n.endswith(".json") and ID_RE.match(n[:-5]))


def _digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def clean_name(name):
    n = " ".join(_BAD.sub("", str(name or "")).split())[:80]
    if not n:
        raise BadInput("a secret needs a name (what it is, e.g. GITHUB_TOKEN); never the value itself")
    return n


def parse_ttl(text):
    """'15m', '900', '2h', '1d', '30s' -> seconds (1 s .. 7 days)."""
    if isinstance(text, (int, float)) and not isinstance(text, bool):
        n = int(text)
    else:
        m = re.match(r"^\s*(\d{1,7})\s*([smhd]?)\s*$", str(text or ""))
        if not m:
            raise BadInput("--ttl takes a number of seconds or 30s / 15m / 2h / 1d")
        n = int(m.group(1)) * {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}[m.group(2)]
    if not 1 <= n <= MAX_TTL:
        raise BadInput("--ttl must be between 1 second and 7 days")
    return n


def _purge_locked(now):
    """Remove expired entries, and the leftovers of a write or claim that died half way."""
    gone = 0
    r = root()
    try:
        names = os.listdir(r)
    except OSError:
        return 0
    have = set(names)
    for n in names:
        p = os.path.join(r, n)
        try:
            age = now - os.stat(p).st_mtime
        except OSError:
            continue
        if n.endswith(".json") and ID_RE.match(n[:-5]):
            m = _load(n[:-5])
            if not m or now >= float(m.get("expires") or 0) or n[:-5] + ".enc" not in have:
                if m and now >= float(m.get("expires") or 0):
                    _hist("expired", m)
                _burn(n[:-5])
                gone += 1
        elif (n.endswith(".enc") and n[:-4] + ".json" not in have) or ".claim-" in n or n.startswith(".tmp-"):
            if age > 60:  # a put writes .enc before .json; give it a minute
                try:
                    os.remove(p)
                except OSError:
                    pass
    _trim_history()
    return gone


def purge(now=None):
    with _Lock():
        return _purge_locked(time.time() if now is None else now)


def put(name, value, ttl=DEFAULT_TTL, direction=TO_OWNER, project="", session="", notify=None, now=None):
    """Store a value encrypted. Returns (meta, token); the token is not kept, only its digest."""
    if direction not in (TO_OWNER, TO_SESSION):
        raise BadInput("bad direction")
    name = clean_name(name)
    if isinstance(value, str):
        value = value.encode("utf-8")
    if not value:
        raise BadInput("no value given (it comes from --file or stdin, never the command line)")
    if len(value) > MAX_VALUE:
        raise BadInput(f"a secret is at most {MAX_VALUE // 1024} KB")
    ttl = parse_ttl(ttl)
    now = time.time() if now is None else now
    ct = _fernet().encrypt(value)
    token = secrets.token_hex(16)
    with _Lock():
        _purge_locked(now)
        while True:
            sid = secrets.token_hex(6)
            if not os.path.exists(_paths(sid)[1]):
                break
        m = {"id": sid, "name": name, "dir": direction, "created": now, "expires": now + ttl, "ttl": ttl,
             "token_sha256": _digest(token), "project": clean_text(project, 80), "session": clean_text(session, 80),
             "notify": list(notify if notify is not None else (["push"] if direction == TO_OWNER else [])),
             "notified": None, "sentTo": []}
        _write_new(_paths(sid)[0], ct)  # ciphertext first: an entry exists only once its .json is there
        _save(m)
        _hist("made", m)
    return m, token


def clean_text(t, n):
    return " ".join(_BAD.sub("", str(t or "")).split())[:n]


def _find_token(token):
    if not isinstance(token, str) or not TOKEN_RE.match(token):
        return None
    want, hit = _digest(token), None
    for sid in _ids():  # every entry is compared, in constant time each
        m = _load(sid)
        if m and hmac.compare_digest(str(m.get("token_sha256") or ""), want):
            hit = m
    return hit


def _take(m, now, how="fetched"):
    """Claim the entry (atomic rename), drop it, and decrypt outside the lock. Burned on every outcome."""
    sid = m["id"]
    enc = _paths(sid)[0]
    claim = enc + f".claim-{os.getpid()}-{secrets.token_hex(4)}"
    with _Lock():
        try:
            os.rename(enc, claim)
        except FileNotFoundError:
            _burn(sid)
            raise SecretError("no such secret (unknown token, already read once, or expired)")
        _burn(sid)
        expired = now >= float(m.get("expires") or 0)
        _hist("expired" if expired else how, m)
        try:  # read while the lock is held: a purge (which ages a claim by its kept mtime) cannot remove it first
            with open(claim, "rb") as f:
                ct = f.read()
        except FileNotFoundError:
            raise SecretError("no such secret (unknown token, already read once, or expired)")
    try:
        if expired:
            raise SecretError("this secret expired; ask for a fresh one")
        from cryptography.fernet import InvalidToken
        try:
            # the ciphertext's own timestamp bounds it too: a tampered expiry in the .json cannot stretch its life
            return _fernet().decrypt(ct, ttl=int(float(m.get("ttl") or MAX_TTL)) + 120)
        except InvalidToken:
            raise SecretError("could not decrypt it (the key changed, or it is older than its TTL)")
    finally:
        try:
            os.remove(claim)
        except FileNotFoundError:
            pass


def get(token, now=None):
    """The value for a retrieval token; the entry is destroyed by this call whatever the outcome."""
    now = time.time() if now is None else now
    m = _find_token(token)
    if not m:
        purge(now)
        raise SecretError("no such secret (unknown token, already read once, or expired)")
    return m, _take(m, now, "fetched")


def reveal(sid, now=None):
    """The owner's Reveal once: only an entry meant for the owner; destroyed by this call."""
    now = time.time() if now is None else now
    m = _load(sid) if isinstance(sid, str) and ID_RE.match(sid) else None
    if not m or m.get("dir") != TO_OWNER:
        purge(now)
        raise SecretError("no such secret (already revealed, discarded or expired)")
    return m, _take(m, now, "revealed")


def remove(sid):
    if not (isinstance(sid, str) and ID_RE.match(sid)):
        return False
    with _Lock():
        m = _load(sid)
        here = os.path.exists(_paths(sid)[1])
        _burn(sid)
        if here and m:
            _hist("discarded", m)
    return here


def entries(now=None):
    now = time.time() if now is None else now
    purge(now)
    out = [m for m in (_load(s) for s in _ids()) if m]
    out.sort(key=lambda m: -float(m.get("created") or 0))
    return out


def public(m):
    """What a page or `list` may see: never the token's digest, never the value."""
    n = m.get("notified") or {}
    return {"id": m["id"], "name": m.get("name"), "dir": m.get("dir"), "created": m.get("created"),
            "expires": m.get("expires"), "ttl": m.get("ttl"), "project": m.get("project") or "", "sentTo": m.get("sentTo") or [],
            "notified": {"ok": bool(n.get("ok")), "at": n.get("at"), "err": n.get("err")} if n else None}


def mark_sent(sid, session, now=None):
    with _Lock():
        m = _load(sid)
        if not m or not os.path.exists(_paths(sid)[0]):
            return None
        m["sentTo"] = (m.get("sentTo") or [])[-9:] + [{"s": session, "at": time.time() if now is None else now}]
        _save(m)
        _hist("sent", m, to=session)
        return m


def hm(t):
    return time.strftime("%H:%M", time.localtime(float(t)))


def send_line(m, token):
    """The one line typed into a session: the name and how to fetch it, never the value."""
    return (f'the owner sent you a secret "{m.get("name")}" (single-use, expires {hm(m.get("expires"))}). '
            f"Fetch it with: claude-control secret get {token} --out <path>  (choose a mode-600 file; never print or echo the value)")


# ---------------- push (the board's notifier thread) ----------------

def send_push(m):
    if os.environ.get("BOARD_NO_PUSH"):
        return {"ok": False, "err": "notifications are off here (BOARD_NO_PUSH)"}
    import board_push
    if not board_push.load_subs():
        return send_telegram_notice(m, "no phone or browser has alerts switched on")
    codes = board_push.send_all(push_message(m))
    n = sum(1 for c in codes if c in (200, 201))
    if n:
        return {"ok": True}
    return send_telegram_notice(m, f"no push service accepted it ({codes})")


def send_telegram_notice(m, why):
    """The fallback when no push reached anyone: a Telegram message with the NAME and where to reveal it, never the
    value (the value is not in this process's hands here at all). Needs the owner's telegram.env; else the push error."""
    if os.environ.get("BOARD_NO_PUSH"):
        return {"ok": False, "err": why}
    try:
        import board_notify
        tok, chat, reason = board_notify.telegram_config()
        if not tok:
            return {"ok": False, "err": why}
        who = f" from {m['project']}" if m.get("project") else ""
        text = (f"A secret for you: {m.get('name')}\nSealed{who}. Reveal it once in Claude Control > Secrets "
                f"before {hm(m.get('expires'))}.")
        r = board_notify.tg_post(tok, "sendMessage", {"chat_id": chat, "text": text[:500]}, timeout=20)
        if r.get("ok"):
            return {"ok": True, "via": "telegram"}
        return {"ok": False, "err": f"{why}; telegram: {str(r.get('description') or 'failed')[:80]}"}
    except Exception as e:
        return {"ok": False, "err": f"{why}; telegram: {type(e).__name__}"}


def push_message(m):
    who = f" from {m['project']}" if m.get("project") else ""
    return {"title": f"A secret for you: {m.get('name')}"[:140],
            "body": f"Sealed{who}. Reveal it once in Claude Control before {hm(m.get('expires'))}.",
            "tag": f"secret-{m['id']}", "url": f"/secrets/?secret={m['id']}", "ts": int(time.time() * 1000)}


def tick(sender=None, log=None, now=None):
    """Purge expired entries; push once for each new entry meant for the owner. Called by board_notify's thread."""
    now = time.time() if now is None else now
    sender = sender or send_push
    for m in entries(now):
        if m.get("dir") != TO_OWNER or m.get("notified") or "push" not in (m.get("notify") or []):
            continue
        if now - float(m.get("created") or 0) > NOTIFY_AGE:
            continue
        try:
            r = dict(sender(m))
        except Exception as e:  # a push failure is a receipt, never a dead thread
            r = {"ok": False, "err": type(e).__name__}
        r["at"] = now
        with _Lock():
            cur = _load(m["id"])
            if cur and os.path.exists(_paths(m["id"])[0]):
                cur["notified"] = {"ok": bool(r.get("ok")), "at": now, "err": str(r.get("err") or "")[:200]}
                _save(cur)
        if log:
            log(f"secret: {m['id']} push {'ok' if r.get('ok') else 'failed'}")


# ---------------- board routes ----------------

def handle(path, body, who, prompt=None, audit=None):
    """(status, payload) for /api/control/secrets*. The caller has checked owner and same origin."""
    audit = audit or (lambda *a: None)
    sid = str(body.get("id", ""))
    sid_log = sid if ID_RE.match(sid) else "?"
    try:
        if path == "/api/control/secrets":
            return 200, {"ok": True, "items": [public(m) for m in entries()], "now": time.time()}
        if path == "/api/control/secrets/history":
            return 200, {"ok": True, "items": history(), "now": time.time()}
        if path == "/api/control/secrets/new":
            value = body.get("value")
            if not isinstance(value, str) or not value:
                raise BadInput("type the secret's value")
            m, token = put(body.get("name", ""), value, body.get("ttl") or DEFAULT_TTL, TO_SESSION,
                           project=str(body.get("project") or ""))
            value = None
            audit(who, "secret-new", f"{m['id']} ttl={m['ttl']} -> 200")
            return 200, {"ok": True, "item": public(m), "token": token,
                         "get": f"claude-control secret get {token} --out <path>"}
        if path == "/api/control/secrets/send":
            token, session = body.get("token"), str(body.get("session", ""))
            m = _find_token(token) if isinstance(token, str) else None
            if not m or m.get("dir") != TO_SESSION or time.time() >= float(m.get("expires") or 0):
                audit(who, "secret-send", "? -> 404")
                return 404, {"ok": False, "error": "that secret is no longer waiting (read, cancelled or expired)"}
            code, out = prompt(session, send_line(m, token))
            if code == 200:
                m = mark_sent(m["id"], session) or m
                out = {"ok": True, "item": public(m)}
            name = "".join(c if c.isalnum() or c in "._-" else "?" for c in session)[:80]
            audit(who, "secret-send", f"{m['id']} -> {name}: {code}")
            return code, out
        if path == "/api/control/secrets/reveal":
            try:
                m, value = reveal(sid)
            except SecretError as e:
                audit(who, "secret-reveal", f"{sid_log} -> 404")
                return 404, {"ok": False, "error": str(e)}
            audit(who, "secret-reveal", f"{m['id']} -> 200 (destroyed)")
            try:
                text = value.decode("utf-8")
            except UnicodeDecodeError:
                return 200, {"ok": True, "name": m.get("name"), "binary": True,
                             "error": "it is not text; it was destroyed. Ask for it again and fetch it with claude-control secret get"}
            return 200, {"ok": True, "name": m.get("name"), "value": text}
        if path == "/api/control/secrets/rm":
            gone = remove(sid)
            audit(who, "secret-rm", f"{sid_log} -> {200 if gone else 404}")
            return (200, {"ok": True}) if gone else (404, {"ok": False, "error": "no such secret"})
    except BadInput as e:
        audit(who, path.rsplit("/", 1)[-1], f"{sid_log} -> 400")
        return 400, {"ok": False, "error": str(e)}
    except (SecretError, OSError) as e:
        return 500, {"ok": False, "error": f"the secret store failed: {type(e).__name__}"}
    return 404, {"ok": False, "error": "unknown control"}


# ---------------- CLI: claude-control secret ... ----------------

USAGE = """usage: claude-control secret put <name> [--file PATH] [--ttl 15m] [--notify push|none]
       claude-control secret get <token> (--out PATH [--force] | --stdout)
       claude-control secret list
       claude-control secret rm <id>
       claude-control secret gc"""


def _ago(sec):
    sec = max(0, int(sec))
    return f"{sec} s" if sec < 90 else f"{sec // 60} min" if sec < 5400 else f"{sec // 3600} h {sec % 3600 // 60} min"


def cli(argv, project=""):
    """Exit codes: 0 done · 1 no such secret / expired / could not decrypt · 2 bad arguments · 3 store error."""
    def err(msg, code=2):
        print(f"claude-control secret: {msg}", file=sys.stderr)
        return code
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(USAGE, file=sys.stderr if not argv else sys.stdout)
        return 2 if not argv else 0
    cmd, rest = argv[0], argv[1:]
    opts, pos = {}, []
    flags = {"put": {"--file": 1, "--ttl": 1, "--notify": 1, "--project": 1},
             "get": {"--out": 1, "--stdout": 0, "--force": 0}, "list": {}, "rm": {}, "gc": {}}
    if cmd not in flags:
        return err(f"unknown command {cmd!r}\n{USAGE}")
    i = 0
    while i < len(rest):
        a = rest[i]
        if a in flags[cmd]:
            if flags[cmd][a]:
                if i + 1 >= len(rest):
                    return err(f"{a} needs a value")
                opts[a] = rest[i + 1]
                i += 2
            else:
                opts[a] = True
                i += 1
        elif a.startswith("--"):
            return err(f"unknown option {a}\n{USAGE}")
        else:
            pos.append(a)
            i += 1
    try:
        if cmd == "put":
            if len(pos) != 1:
                return err("put takes one name. The value never goes on the command line: give --file PATH or pipe it on stdin")
            notify = opts.get("--notify", "push")
            if notify not in ("push", "none"):
                return err("--notify takes push or none")
            if "--file" in opts:
                fp = os.path.expanduser(opts["--file"])
                if not os.path.isfile(fp):
                    return err(f"no such file: {opts['--file']}")
                with open(fp, "rb") as f:
                    value = f.read(MAX_VALUE + 1)
            else:
                tty = sys.stdin.isatty()
                if tty:
                    print(f"type the value for '{pos[0]}', then Ctrl-D (it is not shown back):", file=sys.stderr)
                value = sys.stdin.buffer.read(MAX_VALUE + 1)
                if tty and value.endswith(b"\n"):  # the Enter before Ctrl-D is not part of it
                    value = value[:-2] if value.endswith(b"\r\n") else value[:-1]
            m, token = put(pos[0], value, opts.get("--ttl", DEFAULT_TTL), TO_OWNER,
                           project=opts.get("--project", project), session=os.environ.get("CLAUDE_CODE_SESSION_ID", ""),
                           notify=[] if notify == "none" else ["push"])
            value = None
            print(f"stored: {m['name']} (single-use, expires {hm(m['expires'])}, in {_ago(m['ttl'])}); token: {token}")
            print(f"get it with: claude-control secret get {token} --stdout   (or Reveal it once in Claude Control; a session uses --out <path>)")
            return 0
        if cmd == "get":
            if len(pos) != 1:
                return err("get takes one token")
            if ("--out" in opts) == bool(opts.get("--stdout")):
                return err("get needs exactly one of --out <path> (written mode 600, only a byte count printed) "
                           "or --stdout (for the owner's own terminal; a session always uses --out)")
            token = pos[0]
            if not TOKEN_RE.match(token):
                return err("that is not a secret token (32 hex characters)")
            out = None
            if "--out" in opts:
                out = os.path.abspath(os.path.expanduser(opts["--out"]))
                parent = os.path.dirname(out)
                if os.path.isdir(out):
                    return err(f"--out is a folder; name the file: {out}/<name>")
                if not os.path.isdir(parent) or not os.access(parent, os.W_OK):
                    return err(f"cannot write in {parent} (the secret was not touched)")
                if os.path.lexists(out) and not opts.get("--force"):
                    return err(f"{out} already exists; pick a new file or add --force to replace it (the secret was not touched)")
            try:
                m, value = get(token)
            except SecretError as e:
                return err(str(e), 1)
            if out:
                try:
                    _write_new(out, value)
                except OSError as e:
                    return err(f"read and destroyed, but writing {out} failed: {type(e).__name__}; ask for it again", 3)
                print(f"written to {out} ({len(value)} bytes, mode 600) — not printed; the secret is now destroyed")
            else:
                sys.stdout.buffer.write(value)
                if sys.stdout.isatty():
                    sys.stdout.write("\n")
                sys.stdout.flush()
            return 0
        if cmd == "list":
            items = entries()
            if not items:
                print("no secrets waiting")
                return 0
            now = time.time()
            for m in items:
                to = "for the owner" if m.get("dir") == TO_OWNER else "for a session"
                sent = " · sent to " + ", ".join(s["s"] for s in m.get("sentTo") or []) if m.get("sentTo") else ""
                print(f"{m['id']}  {to:13}  {m.get('name')}  · made {_ago(now - m['created'])} ago · expires {hm(m['expires'])} "
                      f"(in {_ago(m['expires'] - now)}){sent}")
            return 0
        if cmd == "rm":
            if len(pos) != 1 or not ID_RE.match(pos[0]):
                return err("rm takes an entry id (from claude-control secret list)")
            if not remove(pos[0]):
                return err(f"no such secret: {pos[0]}", 1)
            print(f"destroyed: {pos[0]}")
            return 0
        if cmd == "gc":
            print(f"gc: removed {purge()} expired or unfinished entries")
            return 0
    except BadInput as e:
        return err(str(e))
    except SecretError as e:
        return err(str(e), 1)
    except OSError as e:
        return err(f"store error: {type(e).__name__}: {e.strerror or ''}", 3)
    return 2
