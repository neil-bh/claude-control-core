"""board_auth.py: the auth core and, since 0.76.0, its enforcement and HTTP API (docs/plans/2026-11-20-auth.md, phases 1-2).

Python stdlib only. The flag `auth` is off | observe | on (default off), read on every request (so `claude-control auth
mode` takes effect without a restart). off: nothing here runs on any existing route. observe: decide() is logged
(would-deny / would-stepup), the answer never changes. on: enforce() applies decide() before the route runs. The
/api/auth/ routes (handle_http) work in every mode, always under decide() (they are how a device gets enrolled before
`on` is safe).

Parts: device records and signed revocable device tokens; a pending-approval flow with short single-use codes; RFC 6238
TOTP (30 s, 6 digits, +-1 step, replay-protected) with recovery codes (stored keyed-hashed, single use); a 15-minute
step-up; a rate limiter for code attempts; an append-only audit log (event names and ids, never values); a mode-600
token file for tools on @@HOST@@; decide(), the plan's rules as a pure function.

Where it keeps things (tests override with BOARD_CONFIG_DIR and BOARD_AUTH_DIR):
  config dir (default ~/.config/claude-board):     auth.key (HMAC key), local.token, board.json ({"auth": "off"})
  state dir  (default ~/.local/state/claude-board/auth): devices.json, requests.json, totp.json, recovery.json, audit.log
All of them mode 600. Secrets and tokens are never printed or logged.
"""
import base64
import contextlib
import fcntl
import hashlib
import hmac
import json
import board_util
import os
import re
import secrets
import struct
import sys
import threading
import time

MODES = ("off", "observe", "on")
STEPUP_SECS = 15 * 60
STEPUP_CHOICES = (300, 900, 3600, 14400, 43200)  # "Keep me confirmed for": 5 min, 15 min (default), 1 h, 4 h, 12 h
STEPUP_MAX = 12 * 3600
REQUEST_SECS = 10 * 60
TOTP_STEP = 30
TOTP_DIGITS = 6
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O/1/I/L
_LOCK = threading.RLock()
_TL = threading.local()
BOOT_SECS = 10 * 60
SLOW_SECS = 1.0  # the global ceiling only slows (this long per attempt); it never refuses anyone
FREEZE_AFTER = 10  # refused-while-locked attempts from one device inside an hour: the device is revoked
AUDIT_MAX = 512 * 1024
AUDIT_KEEP = 3  # audit.log plus this many older generations
CAP_ANON = 10  # pending approval requests per anonymous caller
CAP_DEVICE = 5  # ... per enrolled device
CAP_TOTAL = 60  # hard bound on requests.json


def config_dir():
    return os.environ.get("BOARD_CONFIG_DIR") or os.path.expanduser("~/.config/claude-board")


def state_dir():
    return os.environ.get("BOARD_AUTH_DIR") or os.path.expanduser("~/.local/state/claude-board/auth")


def _path(d, name):
    return os.path.join(d, name)


# ---------------------------------------------------------------- one lock for every read-modify-write (threads AND processes)

@contextlib.contextmanager
def _txn():
    """The in-process lock plus an fcntl.flock on <state dir>/.lock, so the CLI and the board never interleave a
    read-modify-write of devices.json / requests.json / totp.json (a CLI revoke can never be undone by a board write).
    Re-entrant within a thread."""
    with _LOCK:
        depth = getattr(_TL, "depth", 0)
        fd = None
        if depth == 0:
            _mkdir(state_dir())
            fd = os.open(_path(state_dir(), ".lock"), os.O_RDWR | os.O_CREAT, 0o600)
            fcntl.flock(fd, fcntl.LOCK_EX)
        _TL.depth = depth + 1
        try:
            yield
        finally:
            _TL.depth = depth
            if fd is not None:
                try:
                    fcntl.flock(fd, fcntl.LOCK_UN)
                finally:
                    os.close(fd)


# ---------------------------------------------------------------- files (always mode 600, atomic)

def _mkdir(d):
    os.makedirs(d, mode=0o700, exist_ok=True)


def _write(path, data):
    _mkdir(os.path.dirname(path))
    tmp = f"{path}.{os.getpid()}.{secrets.token_hex(4)}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode())
    os.replace(tmp, path)
    os.chmod(path, 0o600)


def _load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _save(path, obj):
    _write(path, json.dumps(obj, sort_keys=True, indent=1))


# ---------------------------------------------------------------- the flag

_MODE = {"good": None}  # the last mode read cleanly from the flag file (also kept in <state dir>/mode-last.json)


def _mode_file():
    return _path(state_dir(), "mode-last.json")


def _remember(v):
    if _MODE["good"] == v:
        return
    _MODE["good"] = v
    try:
        if v != "off" or os.path.exists(_mode_file()):  # a board that was never on writes nothing
            _save(_mode_file(), {"mode": v})
    except OSError:
        pass


def _last_good():
    if _MODE["good"] is None:
        d = _load(_mode_file(), {})
        v = d.get("mode") if isinstance(d, dict) else None
        _MODE["good"] = v if v in MODES else "off"
    return _MODE["good"]


def mode():
    """auth = off | observe | on. BOARD_AUTH (tests, a shell override) beats board.json. A missing board.json is off. A
    board.json that is unreadable, not valid JSON, not an object, or holds an unknown value is an ERROR: it fails closed
    (stays `on`) when the last good mode was on, and says so in the audit log; `claude-control auth mode off` repairs it.
    Never raises."""
    v = os.environ.get("BOARD_AUTH")
    if v is None:
        try:
            with open(_path(config_dir(), "board.json"), encoding="utf-8") as f:
                cfg = json.load(f)
            v = cfg.get("auth", "off") if isinstance(cfg, dict) else None
            if not isinstance(v, str) or v.strip().lower() not in MODES:
                raise ValueError("bad auth value")
        except FileNotFoundError:
            v = "off"
        except Exception:
            try:
                if _last_good() == "on":
                    audit("mode-fail-closed", outcome="on", reason="board.json unreadable or invalid")
                    return "on"
                audit("mode-unreadable", outcome="off", reason="board.json unreadable or invalid")
            except Exception:
                pass
            return "off"
        v = v.strip().lower()
        try:
            _remember(v)
        except Exception:
            pass
        return v
    v = str(v).strip().lower()
    return v if v in MODES else "off"


def set_mode(v):
    if v not in MODES:
        raise ValueError("auth must be off, observe or on")
    p = _path(config_dir(), "board.json")
    cfg = _load(p, {})
    if not isinstance(cfg, dict):
        cfg = {}  # repairs a flag file that is garbage or not an object
    cfg["auth"] = v
    _save(p, cfg)
    try:
        _remember(v)
    except OSError:
        pass
    audit("mode", outcome=v)


# ---------------------------------------------------------------- audit (append-only; ids and outcomes, never values)

_AUDIT_KEYS = ("device", "actor", "outcome", "action", "reason", "name", "where", "ua")
_NOISY = ("would-deny", "would-stepup", "denied", "mode-fail-closed", "mode-unreadable")  # one line per key per minute
_SEEN = {}


def _rotate(p):
    """audit.log over AUDIT_MAX: audit.log.1 .. .AUDIT_KEEP (oldest dropped), every file mode 600."""
    try:
        if os.path.getsize(p) < AUDIT_MAX:
            return
        for i in range(AUDIT_KEEP, 1, -1):
            if os.path.exists(f"{p}.{i - 1}"):
                os.replace(f"{p}.{i - 1}", f"{p}.{i}")
        os.replace(p, f"{p}.1")
    except OSError:
        pass


def audit(event, **fields):
    rec = {"t": time.strftime("%Y-%m-%d %H:%M:%S"), "event": str(event)[:40]}
    for k in _AUDIT_KEYS:
        if k in fields and fields[k] is not None:
            rec[k] = str(fields[k])[:80]
    if rec["event"] in _NOISY:  # a hammering client must not grow the log without bound
        key, minute = json.dumps({k: v for k, v in rec.items() if k != "t"}, sort_keys=True), int(time.time() // 60)
        if _SEEN.get(key) == minute:
            return
        if len(_SEEN) > 2000:
            _SEEN.clear()
        _SEEN[key] = minute
    try:
        p = _path(state_dir(), "audit.log")
        with _txn():
            _rotate(p)
            fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, sort_keys=True) + "\n")
            os.chmod(p, 0o600)
    except OSError:
        pass


def audit_tail(n=20):
    try:
        with open(_path(state_dir(), "audit.log"), encoding="utf-8") as f:
            return [json.loads(x) for x in f.read().splitlines()[-n:] if x.strip()]
    except (OSError, ValueError):
        return []


# ---------------------------------------------------------------- the signing key and the local token

def _key():
    p = _path(config_dir(), "auth.key")
    with _LOCK:
        try:
            with open(p, "rb") as f:
                k = f.read().strip()
            if len(k) >= 32:
                return k
        except OSError:
            pass
        k = secrets.token_hex(32).encode()
        _write(p, k)
        return k


def _mac(*parts):
    return hmac.new(_key(), ":".join(parts).encode(), hashlib.sha256).hexdigest()


def _h(s):
    return hashlib.sha256(s.encode()).hexdigest()


def local_token():
    """The mode-600 token file for tools on @@HOST@@ (created on first call). Returns its PATH, never the value."""
    p = _path(config_dir(), "local.token")
    with _LOCK:
        if not os.path.isfile(p) or os.path.getsize(p) < 32:
            _write(p, secrets.token_urlsafe(32))
        os.chmod(p, 0o600)
    return p


def verify_local(presented):
    try:
        with open(local_token(), encoding="utf-8") as f:
            want = f.read().strip()
    except OSError:
        return False
    return bool(presented) and hmac.compare_digest(str(presented).encode(), want.encode())


# ---------------------------------------------------------------- rate limiter

class RateLimiter:
    """At most `limit` attempts per `window` seconds per key. `reserve` checks the limit AND counts the attempt in one step
    under the lock (so concurrent requests cannot all pass the check before any is counted); a success calls `ok` to clear
    that key only. `blocked`/`fail` are the plain forms."""

    def __init__(self, limit=5, window=300):
        self.limit, self.window, self.fails, self.lock = limit, window, {}, threading.Lock()

    def _prune(self, key, now):
        self.fails[key] = [t for t in self.fails.get(key, []) if now - t < self.window]
        return self.fails[key]

    def blocked(self, key, now=None):
        now = time.time() if now is None else now
        with self.lock:
            return len(self._prune(key, now)) >= self.limit

    def reserve(self, key, now=None):
        now = time.time() if now is None else now
        with self.lock:
            v = self._prune(key, now)
            if len(v) >= self.limit:
                return False
            v.append(now)
            return True

    def fail(self, key, now=None):
        now = time.time() if now is None else now
        with self.lock:
            self._prune(key, now).append(now)

    def ok(self, key):
        with self.lock:
            self.fails.pop(key, None)


LIMITER = RateLimiter()  # attempts per (kind, device): one device cannot lock another out
GLOBAL = RateLimiter(30, 300)  # per kind, all devices: past it every attempt is delayed SLOW_SECS, nobody is refused
STRIKES = RateLimiter(FREEZE_AFTER, 3600)  # attempts refused while locked, per (kind, device)


KEEPALIVE_SECS = 15
KEEPALIVE = RateLimiter(1, KEEPALIVE_SECS)  # the page's keep-alive: refused with 429, never counted as a strike


def _k(kind, who):
    return f"{kind}:{who or '-'}"


def _freeze(who):
    """A device that keeps hammering a locked check is revoked (the feature stays up for everyone else)."""
    if who and who not in ("-", "local", "owner") and revoke(who, actor="auto-freeze"):
        audit("device-frozen", device=who, reason="repeated attempts while rate limited")
        notify("frozen", f"Claude Control: a device was signed out after repeated wrong codes at {_stamp()}")


def limited(kind, who, now=None):
    """Non-reserving check, for use BEFORE a request body is read. Counts a strike when refused; enough strikes freeze the
    device."""
    now = time.time() if now is None else now
    if not LIMITER.blocked(_k(kind, who), now):
        return False
    STRIKES.fail(_k(kind, who), now)
    if STRIKES.blocked(_k(kind, who), now):
        STRIKES.ok(_k(kind, who))
        _freeze(who)
    return True


def _reserve(kind, who, now):
    """Atomic check-and-count for one attempt: the key, or None when this (kind, device) is locked."""
    if GLOBAL.blocked(kind, now) and SLOW_SECS > 0:
        time.sleep(SLOW_SECS)
    key = _k(kind, who)
    if LIMITER.reserve(key, now):
        return key
    limited(kind, who, now)  # counts the strike
    return None


def _bad(kind, now):
    GLOBAL.fail(kind, now)  # the reservation already counted the device's own failure


# ---------------------------------------------------------------- devices and tokens

def _devices():
    return _load(_path(state_dir(), "devices.json"), {})


def _save_devices(d):
    _save(_path(state_dir(), "devices.json"), d)


def create_device(name, now=None):
    """Enrol a device. Returns (device id, token). The token is shown once; only its hash is kept."""
    now = time.time() if now is None else now
    did = "d" + secrets.token_hex(6)
    part = secrets.token_urlsafe(24)
    sig = _mac("dev", did, part)
    token = f"{did}.{part}.{sig}"
    with _txn():
        devs = _devices()
        devs[did] = {"id": did, "name": str(name or "device")[:60], "created": now, "last_seen": now, "revoked": False,
                     "secret_hash": _h(part), "stepup_until": 0}
        _save_devices(devs)
    audit("device-enrolled", device=did, name=name)
    return did, token


def verify_token(token, now=None):
    """The device record (without secret_hash) for a good, unrevoked token, else None. Constant-time compares."""
    now = time.time() if now is None else now
    try:
        did, part, sig = str(token).split(".")
    except ValueError:
        return None
    if not hmac.compare_digest(sig.encode(), _mac("dev", did, part).encode()):
        return None
    d = _devices().get(did)
    if not d or d.get("revoked") or not hmac.compare_digest(d.get("secret_hash", "").encode(), _h(part).encode()):
        return None
    if now - d.get("last_seen", 0) >= 60:  # one write a minute per device, not one per request
        with _txn():  # re-read under the lock: a revoke that landed meanwhile (the CLI's) must win
            devs = _devices()
            d = devs.get(did)
            if not d or d.get("revoked"):
                return None
            d["last_seen"] = now
            _save_devices(devs)
    return _public(d)


def _public(d):
    """A device record for callers: no secret_hash, and the fingerprint key is shown only as the fact that one exists."""
    out = {k: v for k, v in d.items() if k not in ("secret_hash", "bio_pub")}
    out["bio"] = bool(d.get("bio_pub"))
    return out


def list_devices():
    return sorted((_public(d) for d in _devices().values()), key=lambda d: d["created"])


def revoke(device_id, actor="local"):
    with _txn():
        devs = _devices()
        d = devs.get(device_id)
        if not d:
            return False
        d["revoked"], d["stepup_until"] = True, 0
        d.pop("bio_pub", None), d.pop("bio_at", None)
        _save_devices(devs)
    _BIO_NONCE.pop(device_id, None)
    audit("device-revoked", device=device_id, actor=actor)
    return True


def revoke_all(actor="local"):
    with _txn():
        devs = _devices()
        for d in devs.values():
            d["revoked"], d["stepup_until"] = True, 0
            d.pop("bio_pub", None), d.pop("bio_at", None)
        _save_devices(devs)
    _BIO_NONCE.clear()
    audit("revoke-all", actor=actor)


def rename(device_id, name):
    with _txn():
        devs = _devices()
        if device_id not in devs:
            return False
        devs[device_id]["name"] = str(name)[:60]
        _save_devices(devs)
    return True


# ---------------------------------------------------------------- pending approval (new device -> approved from a trusted one)

def _requests():
    return _load(_path(state_dir(), "requests.json"), {})


def create_request(name, now=None, caller="anon", cap=None):
    """A new device asks to be trusted. Returns (request id the device polls with, short code the approver sees, expiry), or
    None when `caller` already has `cap` requests waiting (counted and created under one lock, so racing callers cannot
    overshoot). The cap is per caller (an enrolled device, or the anonymous bucket), so one caller cannot block the rest."""
    now = time.time() if now is None else now
    rid = secrets.token_urlsafe(16)
    code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
    with _txn():
        reqs = {k: v for k, v in _requests().items() if v["expires"] > now}
        if cap is not None and (sum(1 for v in reqs.values() if not v["approved"] and v.get("caller", "anon") == caller) >= cap
                                or len(reqs) >= CAP_TOTAL):
            return None
        reqs[rid] = {"name": str(name or "device")[:60], "code_hash": _mac("code", code), "expires": now + REQUEST_SECS,
                     "approved": False, "caller": caller}
        _save(_path(state_dir(), "requests.json"), reqs)
    audit("approval-requested", name=name)
    return rid, code, now + REQUEST_SECS


def approve_check(code, actor="owner", now=None):
    """ok | bad | limited. The attempt is counted before it is checked (per approving device)."""
    now = time.time() if now is None else now
    key = _reserve("approve", actor, now)
    if key is None:
        audit("approval-attempt", outcome="rate-limited", actor=actor)
        return "limited"
    want = _mac("code", str(code).strip().upper())
    with _txn():
        reqs = _requests()
        for rid, r in reqs.items():
            if hmac.compare_digest(r["code_hash"].encode(), want.encode()) and not r["approved"] and r["expires"] > now:
                r["approved"] = True
                _save(_path(state_dir(), "requests.json"), reqs)
                LIMITER.ok(key)
                audit("approval-granted", actor=actor, name=r["name"])
                return "ok"
    _bad("approve", now)
    audit("approval-attempt", outcome="bad-code", actor=actor)
    return "bad"


def approve(code, actor="owner", now=None):
    """The approver types the code. True once (the code is single use), and only inside the expiry and the rate limit."""
    return approve_check(code, actor, now) == "ok"


def claim(request_id, now=None):
    """The waiting device collects its token once the request is approved. (device id, token) or None."""
    now = time.time() if now is None else now
    with _txn():
        reqs = _requests()
        r = reqs.get(request_id)
        if not r or r["expires"] <= now or not r["approved"]:
            return None
        del reqs[request_id]
        _save(_path(state_dir(), "requests.json"), reqs)
        return create_device(r["name"], now)


def requests_summary(now=None):
    """(waiting, approved-not-claimed) counts: never ids or codes."""
    now = time.time() if now is None else now
    live = [r for r in _requests().values() if r["expires"] > now]
    return sum(1 for r in live if not r["approved"]), sum(1 for r in live if r["approved"])


def clear_requests():
    with _txn():
        n = len(_requests())
        _save(_path(state_dir(), "requests.json"), {})
    audit("requests-cleared", actor="local")
    return n


# ---------------------------------------------------------------- TOTP (RFC 6238 over RFC 4226)

def hotp(secret, counter, digits=TOTP_DIGITS, algo=hashlib.sha1):
    mac = hmac.new(secret, struct.pack(">Q", counter), algo).digest()
    off = mac[-1] & 0x0F
    n = (struct.unpack(">I", mac[off:off + 4])[0] & 0x7FFFFFFF) % (10 ** digits)
    return str(n).zfill(digits)


def totp(secret, now=None, step=TOTP_STEP, digits=TOTP_DIGITS, algo=hashlib.sha1):
    return hotp(secret, int((time.time() if now is None else now) // step), digits, algo)


def _totp_state():
    return _load(_path(state_dir(), "totp.json"), {})


def totp_begin():
    """Generate an enrolment secret (kept pending until a code from the app confirms it). Returns (base32 secret, otpauth URI)."""
    raw = secrets.token_bytes(20)
    b32 = base64.b32encode(raw).decode().rstrip("=")
    with _txn():
        st = _totp_state()
        st["pending"] = b32
        _save(_path(state_dir(), "totp.json"), st)
    audit("totp-begin")
    return b32, f"otpauth://totp/Claude%20Control?secret={b32}&issuer=Claude%20Control&digits=6&period=30"


def _b32(s):
    return base64.b32decode(s + "=" * (-len(s) % 8))


def _check_code(secret, code, last, now):
    """The matching counter inside +-1 step that is newer than the last one used (replay), else None."""
    code = str(code).strip().replace(" ", "")
    if not (code.isdigit() and len(code) == TOTP_DIGITS):
        return None
    cur = int(now // TOTP_STEP)
    hit = None
    for c in (cur - 1, cur, cur + 1):  # compare all three: no early exit on timing
        if hmac.compare_digest(hotp(secret, c).encode(), code.encode()) and c > last:
            hit = c if hit is None else max(hit, c)
    return hit


def totp_confirm_check(code, now=None, who="-"):
    """ok | bad | limited. Stores the counter that MATCHED as the last used one, so the confirm code cannot be replayed."""
    now = time.time() if now is None else now
    key = _reserve("totp", who, now)
    if key is None:
        return "limited"
    with _txn():
        st = _totp_state()
        hit = _check_code(_b32(st["pending"]), code, -1, now) if st.get("pending") else None
        if hit is not None:
            st["secret"], st["last"] = st.pop("pending"), hit
            _save(_path(state_dir(), "totp.json"), st)
            LIMITER.ok(key)
            audit("totp-enrolled")
            return "ok"
    _bad("totp", now)
    audit("totp-confirm", outcome="bad-code")
    return "bad"


def totp_confirm(code, now=None, who="-"):
    return totp_confirm_check(code, now, who) == "ok"


def totp_enrolled():
    return bool(_totp_state().get("secret"))


def totp_check(code, now=None, who="-"):
    """ok | bad | limited: a code inside +-1 step, never one counter twice. The attempt is counted before it is checked."""
    now = time.time() if now is None else now
    key = _reserve("totp", who, now)
    if key is None:
        audit("totp-verify", outcome="rate-limited", device=None if who == "-" else who)
        return "limited"
    with _txn():
        st = _totp_state()
        if st.get("secret"):
            hit = _check_code(_b32(st["secret"]), code, int(st.get("last", -1)), now)
            if hit is not None:
                st["last"] = hit
                _save(_path(state_dir(), "totp.json"), st)
                LIMITER.ok(key)  # clears this device's count only
                return "ok"
    _bad("totp", now)
    audit("totp-verify", outcome="bad-code", device=None if who == "-" else who)
    return "bad"


def totp_verify(code, now=None, who="-"):
    return totp_check(code, now, who) == "ok"


# ---------------------------------------------------------------- recovery codes (shown once, stored keyed-hashed, single use)

def recovery_generate(n=10):
    """Replace the recovery codes; returns the plain codes ONCE (the caller writes them to a mode-600 file)."""
    codes = ["-".join("".join(secrets.choice(CODE_ALPHABET) for _ in range(5)) for _ in range(2)) for _ in range(n)]
    with _txn():
        _save(_path(state_dir(), "recovery.json"), {"hashes": [_mac("rec", c) for c in codes]})
    audit("recovery-generated")
    return codes


def recovery_check(code, now=None, who="-"):
    now = time.time() if now is None else now
    key = _reserve("recovery", who, now)
    if key is None:
        audit("recovery-use", outcome="rate-limited", device=None if who == "-" else who)
        return "limited"
    want = _mac("rec", str(code).strip().upper())
    with _txn():
        st = _load(_path(state_dir(), "recovery.json"), {"hashes": []})
        for h in st["hashes"]:
            if hmac.compare_digest(h.encode(), want.encode()):
                st["hashes"].remove(h)
                _save(_path(state_dir(), "recovery.json"), st)
                LIMITER.ok(key)
                audit("recovery-used")
                return "ok"
    _bad("recovery", now)
    audit("recovery-use", outcome="bad-code", device=None if who == "-" else who)
    return "bad"


def recovery_use(code, now=None, who="-"):
    return recovery_check(code, now, who) == "ok"


def recovery_left():
    return len(_load(_path(state_dir(), "recovery.json"), {"hashes": []})["hashes"])


# ---------------------------------------------------------------- step-up (15 minutes of proof of presence, per device)

def stepup_check(device_id, code, now=None, recovery=False):
    """ok | bad | limited | gone (the device is revoked or unknown). Counted per device."""
    now = time.time() if now is None else now
    r = (recovery_check if recovery else totp_check)(code, now, device_id)
    if r != "ok":
        audit("stepup", device=device_id, outcome="denied")
        return r
    return "ok" if _grant(device_id, now) else "gone"


def stepup(device_id, code, now=None):
    return stepup_check(device_id, code, now) == "ok"


def stepup_recovery(device_id, code, now=None):
    """A recovery code is also proof of presence (it is how a lost authenticator is replaced). Single use, rate limited."""
    return stepup_check(device_id, code, now, recovery=True) == "ok"


def _grant(device_id, now, how="code"):
    """how: "code" (an authenticator or recovery code) or "bio" (a fingerprint). A code stamps stepup_code_at; a fingerprint
    never does, so what the fingerprint itself asks for (turning it on, replacing, removing) can tell the two apart."""
    with _txn():
        devs = _devices()
        d = devs.get(device_id)
        if not d or d.get("revoked"):
            return False
        d["stepup_until"] = now + stepup_len_of(d)
        d["stepup_granted"] = now  # the idle window slides, but never past STEPUP_MAX after this moment
        d["stepup_how"] = how
        if how == "code":
            d["stepup_code_at"] = now
        _save_devices(devs)
        _SLIDE.pop(device_id, None)
    audit("stepup", device=device_id, outcome="granted")
    return True


# ---------------------------------------------------------------- fingerprint step-up (a second way to "confirm it's you")
# A phone enrols a P-256 public key (the private half stays in its Android Keystore behind a fingerprint). To confirm, it asks
# for a nonce, signs b"cc-stepup-v1|" + device id + b"|" + the 32 nonce bytes with a fingerprint, and sends the signature. A good
# one grants the SAME step-up as a TOTP code (_grant: the device's own length, the same idle sliding). The authenticator code
# stays as the fallback and for recovery. The nonce is single use (consumed by the first verify, good or bad), lives 60 s, is
# bound to one device, and is kept in memory only: a board restart just makes the phone ask again. Nothing here logs a key,
# nonce or signature.

BIO_PREFIX = b"cc-stepup-v1|"
BIO_NONCE_SECS = 60
BIO_NONCE_BYTES = 32
BIO_PUB_MAX = 200  # an X.509 P-256 key is 91 bytes
BIO_SIG_MAX = 80  # a DER ECDSA P-256 signature is 70-72 bytes
_BIO_NONCE = {}  # device id -> (nonce bytes, expiry); one outstanding nonce per device
CHALLENGES = RateLimiter(10, 60)  # nonce requests per device (counted, success or not)
ENROLS = RateLimiter(5, 300)  # enrol/remove attempts per device


def _b64u_decode(s):
    try:
        s = str(s)
        if not s or len(s) > 400 or not re.fullmatch(r"[A-Za-z0-9_-]+={0,2}", s):
            return None
        return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
    except (ValueError, TypeError):
        return None


def _b64u(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def bio_message(device_id, nonce):
    """The exact bytes the phone signs."""
    return BIO_PREFIX + str(device_id).encode() + b"|" + nonce


def _bio_pub_obj(raw):
    """The public key object for X.509 DER bytes, or None unless it is a P-256 key (nothing else is accepted)."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    try:
        if not raw or len(raw) > BIO_PUB_MAX:
            return None
        k = serialization.load_der_public_key(raw)
    except Exception:
        return None
    return k if isinstance(k, ec.EllipticCurvePublicKey) and isinstance(k.curve, ec.SECP256R1) else None


BIO_CODE_FRESH_SECS = 300


def code_fresh(device_id, now=None):
    """True only while the device's CURRENT step-up was earned with a code, within the last 5 minutes. A fingerprint-earned one,
    or a code-earned one that has slid on for hours, does not count: turning the fingerprint on, replacing or removing it
    needs the code again, so a phone that is merely unlocked and fingerprinted cannot enrol a new key."""
    now = time.time() if now is None else now
    d = _devices().get(device_id)
    return bool(d and not d.get("revoked") and d.get("stepup_how") == "code" and stepup_valid(device_id, now)
                and 0 <= now - (d.get("stepup_code_at") or 0) <= BIO_CODE_FRESH_SECS)


def bio_enrolled(device_id):
    d = _devices().get(device_id)
    return bool(d and not d.get("revoked") and d.get("bio_pub"))


def bio_enrol(device_id, pub_b64, now=None):
    """ok | bad | gone. Stores (or replaces: one key per device) the public key on THAT device's record only."""
    now = time.time() if now is None else now
    raw = _b64u_decode(pub_b64)
    if _bio_pub_obj(raw) is None:
        audit("biometric-enrol", device=device_id, outcome="bad-key")
        return "bad"
    with _txn():
        devs = _devices()
        d = devs.get(device_id)
        if not d or d.get("revoked"):
            return "gone"
        replaced = bool(d.get("bio_pub"))
        d["bio_pub"], d["bio_at"] = _b64u(raw), now
        _save_devices(devs)
    _BIO_NONCE.pop(device_id, None)
    audit("biometric-enrolled", device=device_id, outcome="replaced" if replaced else "new")
    return "ok"


def bio_remove(device_id):
    with _txn():
        devs = _devices()
        d = devs.get(device_id)
        if not d or d.get("revoked") or not d.get("bio_pub"):
            return False
        d.pop("bio_pub", None), d.pop("bio_at", None)
        _save_devices(devs)
    _BIO_NONCE.pop(device_id, None)
    audit("biometric-removed", device=device_id)
    return True


def bio_challenge(device_id, now=None):
    """(nonce bytes, seconds of life) for a device with a key, else None. A new nonce replaces any older one for the device."""
    now = time.time() if now is None else now
    if not bio_enrolled(device_id):
        return None
    with _LOCK:
        for k in [k for k, v in _BIO_NONCE.items() if v[1] <= now]:
            _BIO_NONCE.pop(k, None)
        if len(_BIO_NONCE) > 200 and device_id not in _BIO_NONCE:
            return None  # a hard bound; real use is a handful of phones
        nonce = secrets.token_bytes(BIO_NONCE_BYTES)
        _BIO_NONCE[device_id] = (nonce, now + BIO_NONCE_SECS)
    return nonce, BIO_NONCE_SECS


def bio_check(device_id, nonce_b64, sig_b64, now=None):
    """ok | bad | limited | gone. The attempt is counted before anything is checked; the nonce is consumed whether or not the
    signature is good; every failure looks the same to the caller. A good one grants the step-up (_grant)."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    now = time.time() if now is None else now
    key = _reserve("bio", device_id, now)
    if key is None:
        audit("biometric-stepup", device=device_id, outcome="rate-limited")
        return "limited"
    with _LOCK:
        held = _BIO_NONCE.pop(device_id, None)  # consumed here: a replay, or a second guess, finds nothing
    nonce, sig = _b64u_decode(nonce_b64), _b64u_decode(sig_b64)
    good = False
    d = _devices().get(device_id)
    pub = _bio_pub_obj(_b64u_decode(d.get("bio_pub"))) if d and not d.get("revoked") and d.get("bio_pub") else None
    fresh = bool(held) and held[1] > now
    same = bool(held) and nonce is not None and hmac.compare_digest(held[0], nonce)
    if pub is not None and fresh and same and sig is not None and 8 <= len(sig) <= BIO_SIG_MAX:
        try:
            pub.verify(sig, bio_message(device_id, held[0]), ec.ECDSA(hashes.SHA256()))
            good = True
        except (InvalidSignature, ValueError):
            good = False
    if not good:
        _bad("bio", now)
        audit("biometric-stepup", device=device_id, outcome="denied")
        return "bad"
    if not _grant(device_id, now, "bio"):
        return "gone"
    LIMITER.ok(key)
    audit("biometric-stepup", device=device_id, outcome="granted")
    return "ok"


def stepup_len_of(d):
    """This device's step-up length in seconds: its own choice if valid, else 15 minutes; never above 12 hours."""
    v = d.get("stepup_secs") if d else None
    if isinstance(v, bool) or not isinstance(v, int) or v not in STEPUP_CHOICES:
        v = STEPUP_SECS
    return min(v, STEPUP_MAX)


def stepup_len(device_id):
    return stepup_len_of(_devices().get(device_id))


def set_stepup_len(device_id, secs):
    """Store one device's step-up length. False when the value is not one of the five choices or the device is gone."""
    if isinstance(secs, bool) or not isinstance(secs, int) or secs not in STEPUP_CHOICES:
        return False
    with _txn():
        devs = _devices()
        d = devs.get(device_id)
        if not d or d.get("revoked"):
            return False
        d["stepup_secs"] = min(secs, STEPUP_MAX)
        _save_devices(devs)
    audit("stepup-length", device=device_id, outcome=str(secs))
    return True


# Idle-based window (0.80.6): the step-up lapses only after the device's chosen time with NO activity. Activity (a sensitive
# request that was allowed, a terminal keystroke message, a page keep-alive) slides stepup_until to now + the device's length,
# never beyond STEPUP_MAX after the grant, never on an already-lapsed step-up. The in-memory view is exact; the disk write
# is at most once per SLIDE_WRITE_SECS per device (so typing is not a disk write per key).
SLIDE_WRITE_SECS = 20
_SLIDE = {}  # device id -> {"until", "granted", "wrote"}


def _eff_until(d):
    """The step-up's real end for a device record: the disk value, or the newer in-memory one while it belongs to this grant."""
    u = d.get("stepup_until", 0) or 0
    s = _SLIDE.get(d.get("id"))
    if s and u > 0 and s["granted"] == d.get("stepup_granted"):
        u = max(u, s["until"])
    return u


def stepup_valid(device_id, now=None):
    now = time.time() if now is None else now
    d = _devices().get(device_id)
    return bool(d and not d.get("revoked") and _eff_until(dict(d, id=device_id)) > now)


def stepup_touch(device_id, now=None):
    """Activity from a device: slide a CURRENTLY VALID step-up to now + its length, capped at STEPUP_MAX after the grant.
    Returns the seconds left (0 when there is no valid step-up: nothing is ever created or revived here)."""
    now = time.time() if now is None else now
    d = _devices().get(device_id)
    if not d or d.get("revoked"):
        return 0
    d = dict(d, id=device_id)
    cur = _eff_until(d)
    if cur <= now:
        _SLIDE.pop(device_id, None)
        return 0
    granted = d.get("stepup_granted")
    base = granted if isinstance(granted, (int, float)) else cur - stepup_len_of(d)
    new = max(cur, min(now + stepup_len_of(d), base + STEPUP_MAX))
    s = _SLIDE.setdefault(device_id, {"until": cur, "granted": granted, "wrote": 0.0})
    if s["granted"] != granted:
        s.update(until=cur, granted=granted, wrote=0.0)
    s["until"] = new
    if new > d.get("stepup_until", 0) and now - s["wrote"] >= SLIDE_WRITE_SECS:
        s["wrote"] = now
        with _txn():
            devs = _devices()
            r = devs.get(device_id)
            if r and not r.get("revoked") and r.get("stepup_until", 0) > now and r.get("stepup_granted") == granted:
                r["stepup_until"] = new
                _save_devices(devs)
    return max(0, int(new - now))


def _slide_on_allow(f, dev):
    """Called when a request was allowed: a sensitive one with a valid step-up counts as activity."""
    if dev and f.get("klass") == "sensitive" and f.get("stepup") and not f.get("local"):
        try:
            stepup_touch(dev["id"])
        except Exception:
            pass


# ---------------------------------------------------------------- the plan's rules, as a pure function

# The route table. First match wins. (kind, pattern, class): "x" = this exact path, "p" = this path and everything under
# it. Classes: public (static, no data) | enrol (reachable by an owner device that has no token yet) | read (the Overview's
# reads; visitors keep them) | owner (needs a device token) | sensitive (device token AND a valid step-up).
# A path no rule names is "owner" at run time (never public, never silently open) and not "explicit": the route-table
# test in tools/test-board-auth-http.py walks every route literal in the board's source and fails on any that is not.
ROUTES = (
    # public: icons, manifests, the service worker, fonts: files with no data in them
    ("x", "/manifest.webmanifest", "public"), ("x", "/sw.js", "public"), ("x", "/favicon.ico", "public"),
    ("p", "/icons/", "public"), ("p", "/pwa/", "public"),
    ("p", "/theme/", "public"),  # 24 Nov 2026: the styles' hashed stylesheet and fonts (board_themes.py); the sign-in page needs them with no owner
    ("x", "/signin", "public"),  # 0.78.0: the sign-in page itself (no data in it; everything it shows comes from /api/auth/)
    *[("x", f"/{app}/{n}", "public") for app in ("files", "secrets") for n in (
        "manifest.webmanifest", "sw.js", "icon.svg", "icon-32.png", "icon-96.png", "icon-192.png", "icon-512.png",
        "icon-maskable-512.png")],
    # the auth API itself (0.76.0). Longest rules first; anything else under /api/auth/ is sensitive.
    ("x", "/api/auth/local", "public"),
    ("x", "/api/auth/status", "enrol"), ("x", "/api/auth/enrol", "enrol"), ("x", "/api/auth/claim", "enrol"),
    ("x", "/api/auth/stepup", "owner"), ("x", "/api/auth/keepalive", "owner"), ("x", "/api/auth/totp/begin", "owner"), ("x", "/api/auth/totp/confirm", "owner"),
    ("x", "/api/auth/biometric/challenge", "owner"), ("x", "/api/auth/biometric/verify", "owner"),  # how a fingerprint earns a step-up
    ("x", "/api/auth/biometric/enrol", "sensitive"), ("x", "/api/auth/biometric/remove", "sensitive"),
    ("x", "/api/auth/approve", "sensitive"), ("x", "/api/auth/devices", "sensitive"),
    ("x", "/api/auth/devices/rename", "sensitive"), ("x", "/api/auth/devices/revoke", "sensitive"),
    ("x", "/api/auth/devices/signout-all", "sensitive"), ("x", "/api/auth/devices/stepup-length", "sensitive"),
    ("x", "/api/auth/settings", "read"), ("x", "/api/auth/settings/save", "owner"),  # 0.99.0: settings saved with the profile (board_settings.py)
    ("x", "/api/auth/profile", "sensitive"), ("x", "/api/auth/profile/picture", "sensitive"), ("x", "/api/auth/profile/picture/remove", "sensitive"),
    ("p", "/api/auth/", "sensitive"),
    ("x", "/api/control/whoami", "enrol"),
    # the terminal: relayed by the board since 0.79.0 (board_term.py applies owner for viewing and this class for typing itself)
    ("p", "/term", "sensitive"),
    # sensitive: typing into a session, Secrets reveal/send/remove, End session, app and companion downloads (installs)
    ("x", "/api/control/prompt", "sensitive"), ("x", "/api/control/answer", "sensitive"),
    ("x", "/api/control/session-name", "sensitive"), ("x", "/api/control/session-names/reset", "sensitive"),  # 0.99.0: rename is a display name only
    ("x", "/api/control/end", "sensitive"), ("x", "/api/control/received/send", "sensitive"),
    ("x", "/api/ask", "sensitive"),  # Ask can relay a typed request to a session after its confirm
    ("x", "/api/control/secrets/reveal", "sensitive"), ("x", "/api/control/secrets/send", "sensitive"),
    ("x", "/api/control/secrets/rm", "sensitive"),
    ("x", "/api/control/companion/apk", "sensitive"), ("x", "/api/windows/ClaudeControl.exe", "sensitive"),
    ("x", "/api/usage/tray.ps1", "sensitive"), ("x", "/api/usage/install.ps1", "sensitive"),
    ("x", "/api/control/apps/changelog", "owner"), ("x", "/api/control/apps/wake", "owner"), ("x", "/api/control/apps/report", "enrol"), ("x", "/api/control/apps", "owner"),
    ("p", "/api/control/apps/", "sensitive"),  # the .exe downloads
    ("x", "/api/push/key", "public"),  # the push public key is not a secret
    # read: the Overview and its feeds (owner or local token only since 0.111.0)
    ("x", "/", "read"), ("x", "/index.html", "read"), ("x", "/api", "read"), ("x", "/api/", "read"),
    ("p", "/static/", "read"),  # the Overview's big scripts and styles as hashed files (board_static.py); owner only, like the page
    ("x", "/wall", "read"), ("x", "/api/state", "read"), ("x", "/events", "read"), ("x", "/api/avatar", "read"),
    # owner: every other control, Files, Secrets (list, badge, new, history), voice, usage detail, the app feeds
    *[("x", "/api/control/" + n, "owner") for n in (
        "new", "history", "gemini-runs", "unattach", "files/path", "push", "push-test", "projects", "profiles", "speak", "say", "flow-sample",
        "flow-ping", "flow-result", "speech", "car-reply", "ensure", "end-check", "notes", "note", "shares", "shares/delete-many",
        "shares/delete", "shares/seen", "shares/caption", "shares/pin", "upload", "receive", "stt", "companion",
        "secrets", "secrets/history", "secrets/new", "session-names")],
    ("p", "/api/control/img/", "owner"), ("p", "/api/control/project-icon/", "owner"), ("p", "/api/control/tts/", "owner"),
    ("x", "/flow-test", "owner"), ("x", "/share-target", "owner"), ("x", "/files/share-target", "owner"),
    ("x", "/files", "owner"), ("p", "/files/", "owner"), ("p", "/api/files/", "owner"), ("p", "/in/", "owner"), ("p", "/out/", "owner"),
    ("p", "/raw/", "owner"), ("p", "/item/", "owner"), ("p", "/s/", "owner"), ("p", "/api/share/", "owner"),
    ("x", "/secrets", "owner"), ("p", "/secrets/", "owner"), ("p", "/api/secrets/", "owner"),
    ("x", "/api/usage", "owner"), ("p", "/api/usage/", "owner"), ("p", "/api/windows/", "owner"), ("p", "/api/car", "owner"),
)


def _rule(path):
    p = path.partition("?")[0]
    for kind, pat, klass in ROUTES:
        if (kind == "x" and p == pat) or (kind == "p" and (p.startswith(pat) if pat.endswith("/") else p == pat or p.startswith(pat + "/"))):
            return klass, True
    return "owner", False


def classify(method, path):
    """The route's class (see ROUTES). An unlisted path is owner: closed, never public."""
    return _rule(path)[0]


def explicit(path):
    """True when a ROUTES rule names this path (the route-table test's question)."""
    return _rule(path)[1]


def decide(f):
    """allow | deny | stepup. `f` is a dict of facts:
       klass     public | enrol | read | owner | sensitive
       local     True when the caller presented a valid local token (a tool on @@HOST@@)
       owner     True when Tailscale says the caller is @@HOST@@'s owner
       device    True when the request carries a good, unrevoked device token
       stepup    True when that device's step-up is still valid
    Rules (plan, "Recommended default"): local tools and public routes pass; visitors keep today's read-only page and
    nothing else; the owner without a device token may enrol and READ the Overview (Tailscale identity alone, which the
    apps and the car companion rely on until phase 4) but nothing else; a trusted device reads freely, uses owner
    routes, and needs a valid step-up for the sensitive ones."""
    k = f.get("klass", "owner")
    if f.get("local"):
        return "allow"
    if k == "public":
        return "allow"
    if not f.get("owner"):
        return "deny"  # 0.111.0: visitors read nothing but public routes (the Overview, /events and /api/state were open to them before)
    if k in ("enrol", "read"):
        return "allow"
    if not f.get("device"):
        return "deny"
    if k == "owner":
        return "allow"
    if k == "sensitive":
        return "allow" if f.get("stepup") else "stepup"
    return "deny"


# ---------------------------------------------------------------- the owner's profile (0.93.0)
# One profile, not accounts: a display name, an optional picture and an optional colour, stored beside the auth state and
# shown as "You" on every device that is signed in as the owner. Writes are sensitive (step-up); the picture is served at
# /api/avatar (class read, owner only) and falls back to an initials badge, then to the legacy <config>/avatar.png.

PIC_MAX = 1024 * 1024  # bytes accepted
PIC_PX = 4096  # longest side accepted
PIC_OUT = 512  # stored size (re-encode path)
NAME_MAX = 40
try:
    from PIL import Image as _PIL  # optional: re-encodes; without it metadata is stripped structurally
except Exception:  # pragma: no cover
    _PIL = None


def _profile():
    p = _load(_path(state_dir(), "profile.json"), {})
    return p if isinstance(p, dict) else {}


def _name_clean(v):
    return re.sub(r"\s+", " ", "".join(c if c.isprintable() else " " for c in str(v or ""))).strip()[:NAME_MAX]


def _colour_clean(v):
    v = str(v or "").strip().lower()
    return v if re.fullmatch(r"#[0-9a-f]{6}", v) else ""


def initials(name):
    w = re.findall(r"[^\W_]+", name or "", re.UNICODE)
    if not w:
        return ""
    return (w[0][0] + w[1][0] if len(w) > 1 else w[0][:2]).upper()


def owner_login():
    """The Tailscale login the board treats as the owner (read-only here), or ''."""
    try:
        import board_control
        return str(board_control.owner_login() or "")[:120]
    except Exception:
        return ""


def first_name(login):
    """A friendly first name from a sign-in login: 'owner.smith@example.com' -> 'the owner'. '' when there is nothing usable."""
    w = re.findall(r"[^\W_]+", (login or "").split("@")[0], re.UNICODE)
    return w[0][:NAME_MAX].capitalize() if w else ""


def display_name(name=None, login=None):
    """What the page calls the owner: the profile name, else the login's first name part, else 'You' (0.99.0)."""
    return _name_clean(name) or first_name(login) or "You"


def profile_public():
    p = _profile()
    pic = p.get("pic") or {}
    has = bool(pic.get("v")) and os.path.isfile(_path(state_dir(), "profile-picture.bin"))
    login = owner_login()
    disp = display_name(p.get("name"), login)
    return {"name": p.get("name") or "", "initials": initials(p.get("name")) or initials(disp if disp != "You" else ""),
            "colour": p.get("colour") or "", "picture": has, "v": pic.get("v") if has else "",
            "login": login, "display": disp, "set": bool(p.get("name"))}


def profile_set(name, colour, actor="owner"):
    with _txn():
        p = _profile()
        p["name"], p["colour"] = _name_clean(name), _colour_clean(colour)
        _save(_path(state_dir(), "profile.json"), p)
    audit("profile_set", actor=actor)
    return profile_public()


def _png_strip(d):
    if d[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("bad_image")
    out, i, wh, last = [d[:8]], 8, None, b""
    while i + 12 <= len(d):
        n = struct.unpack(">I", d[i:i + 4])[0]
        t = d[i + 4:i + 8]
        if i + 12 + n > len(d):
            raise ValueError("bad_image")
        if t == b"IHDR" and n == 13:
            wh = struct.unpack(">II", d[i + 8:i + 16])
        if t in (b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND"):
            out.append(d[i:i + 12 + n])
        i += 12 + n
        last = t
        if t == b"IEND":
            break
    if not wh or last != b"IEND":
        raise ValueError("bad_image")
    return b"".join(out), "image/png", wh


def _jpeg_strip(d):
    if d[:3] != b"\xff\xd8\xff":
        raise ValueError("bad_image")
    out, i, wh = [b"\xff\xd8"], 2, None
    while i + 4 <= len(d):
        if d[i] != 0xFF:
            raise ValueError("bad_image")
        m = d[i + 1]
        if m == 0xFF:
            i += 1
            continue
        n = struct.unpack(">H", d[i + 2:i + 4])[0]
        if n < 2 or i + 2 + n > len(d):
            raise ValueError("bad_image")
        if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC) and n >= 7:
            wh = (struct.unpack(">H", d[i + 7:i + 9])[0], struct.unpack(">H", d[i + 5:i + 7])[0])
        if not (0xE0 <= m <= 0xEF or m == 0xFE):  # drop APPn (EXIF, XMP, ICC) and comments
            out.append(d[i:i + 2 + n])
        i += 2 + n
        if m == 0xDA:  # start of scan: the rest is entropy data up to EOI
            out.append(d[i:])
            break
    if not wh or d[-2:] != b"\xff\xd9":
        raise ValueError("bad_image")
    return b"".join(out), "image/jpeg", wh


def _webp_strip(d):
    if d[:4] != b"RIFF" or d[8:12] != b"WEBP" or struct.unpack("<I", d[4:8])[0] + 8 != len(d):
        raise ValueError("bad_image")
    out, i, wh = [], 12, None
    while i + 8 <= len(d):
        t, n = d[i:i + 4], struct.unpack("<I", d[i + 4:i + 8])[0]
        end = i + 8 + n + (n & 1)
        if end > len(d):
            raise ValueError("bad_image")
        c = d[i:end]
        if t == b"VP8X" and n >= 10:
            c = c[:8] + bytes([c[8] & 0x12]) + c[9:]  # keep only the alpha and animation flags: no ICC/EXIF/XMP
            wh = (int.from_bytes(d[i + 12:i + 15], "little") + 1, int.from_bytes(d[i + 15:i + 18], "little") + 1)
        elif t == b"VP8 " and n >= 10 and d[i + 11:i + 14] == b"\x9d\x01\x2a":
            wh = (struct.unpack("<H", d[i + 14:i + 16])[0] & 0x3FFF, struct.unpack("<H", d[i + 16:i + 18])[0] & 0x3FFF)
        elif t == b"VP8L" and n >= 5 and d[i + 8] == 0x2F:
            b = int.from_bytes(d[i + 9:i + 13], "little")
            wh = ((b & 0x3FFF) + 1, ((b >> 14) & 0x3FFF) + 1)
        if t in (b"VP8X", b"VP8 ", b"VP8L", b"ALPH", b"ANIM", b"ANMF"):
            out.append(c)
        i = end
    if not wh or i != len(d):
        raise ValueError("bad_image")
    body = b"WEBP" + b"".join(out)
    return b"RIFF" + struct.pack("<I", len(body)) + body, "image/webp", wh


def picture_clean(data):
    """Validate an uploaded picture and return (bytes, content type) with all metadata gone, or raise ValueError(reason):
    too_big | bad_image | bad_type | too_large_px. PNG, JPEG and WebP only; the type is what the bytes say, never the
    client's claim. With Pillow the image is decoded and re-encoded as a square PNG; without it the file is parsed and
    rewritten without any metadata chunk."""
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise ValueError("bad_image")
    if len(data) > PIC_MAX:
        raise ValueError("too_big")
    d = bytes(data)
    strip = _png_strip if d[:8] == b"\x89PNG\r\n\x1a\n" else _jpeg_strip if d[:3] == b"\xff\xd8\xff" else \
        _webp_strip if d[:4] == b"RIFF" and d[8:12] == b"WEBP" else None
    if not strip:
        raise ValueError("bad_type")
    out, ctype, wh = strip(d)  # structure and size are checked here either way (a bomb is refused before any decode)
    if max(wh) > PIC_PX or min(wh) < 1:
        raise ValueError("too_large_px")
    if _PIL is None:
        return out, ctype
    try:
        import io
        im = _PIL.open(io.BytesIO(d))
        im.load()
        im = im.convert("RGBA")
        s = min(im.size)
        left, top = (im.size[0] - s) // 2, (im.size[1] - s) // 2
        im = im.crop((left, top, left + s, top + s)).resize((min(s, PIC_OUT),) * 2)
        buf = io.BytesIO()
        im.save(buf, "PNG")
        return buf.getvalue(), "image/png"
    except Exception:
        raise ValueError("bad_image")


def picture_set(data, actor="owner"):
    out, ctype = picture_clean(data)
    with _txn():
        _write(_path(state_dir(), "profile-picture.bin"), out)
        p = _profile()
        p["pic"] = {"type": ctype, "v": hashlib.sha256(out).hexdigest()[:16]}
        _save(_path(state_dir(), "profile.json"), p)
    audit("profile_picture_set", actor=actor, size=len(out))
    return profile_public()


def picture_remove(actor="owner"):
    with _txn():
        p = _profile()
        p.pop("pic", None)
        _save(_path(state_dir(), "profile.json"), p)
        try:
            os.unlink(_path(state_dir(), "profile-picture.bin"))
        except OSError:
            pass
    audit("profile_picture_remove", actor=actor)
    return profile_public()


def avatar():
    """(body, content type, etag) for /api/avatar, or None: the stored picture; else an initials badge when a name is set;
    else the legacy <config dir>/avatar.png (what the board served before profiles)."""
    p = _profile()
    pic = p.get("pic") or {}
    try:
        with open(_path(state_dir(), "profile-picture.bin"), "rb") as f:
            return f.read(), pic.get("type") or "image/png", pic.get("v") or "p"
    except OSError:
        pass
    ini = initials(p.get("name"))
    if ini:
        col = p.get("colour") or "#ec8a63"
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" fill="%s"/>'
               '<text x="32" y="33" font-family="sans-serif" font-size="26" font-weight="700" fill="#fff" text-anchor="middle" '
               'dominant-baseline="central">%s</text></svg>') % (col, ini.replace("&", "").replace("<", ""))
        return svg.encode(), "image/svg+xml", "i" + hashlib.sha256(svg.encode()).hexdigest()[:12]
    try:
        with open(os.path.join(config_dir(), "avatar.png"), "rb") as f:
            b = f.read()
        return b, "image/png", "l" + hashlib.sha256(b).hexdigest()[:12]
    except OSError:
        pass
    ini = initials(first_name(owner_login()))  # 0.99.0: no picture, no name, no legacy file: the sign-in name's initial
    if ini:
        col = p.get("colour") or "#ec8a63"
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" fill="%s"/>'
               '<text x="32" y="33" font-family="sans-serif" font-size="26" font-weight="700" fill="#fff" text-anchor="middle" '
               'dominant-baseline="central">%s</text></svg>') % (col, ini.replace("&", "").replace("<", ""))
        return svg.encode(), "image/svg+xml", "n" + hashlib.sha256(svg.encode()).hexdigest()[:12]
    return None


# ---------------------------------------------------------------- observe mode: log only, never change the answer

def _where(path):
    """A log-safe place for a would-deny line: /api/<area> or the first segment only, never a token in a later segment."""
    seg = path.split("?")[0].split("/")
    return "/".join(seg[:3] if len(seg) > 2 and seg[1] == "api" else seg[:2])[:40]


def observe(handler, method):
    """No-op unless auth = observe. Logs what decide() would have done for this request; never raises, never blocks."""
    try:
        if mode() != "observe":
            return
        import board_control
        path = handler.path
        did, stp = None, False
        tok = handler.headers.get("X-Board-Device") or ""
        if not tok:
            for part in (handler.headers.get("Cookie") or "").split(";"):
                k, _, v = part.strip().partition("=")
                if k == "board_device":
                    tok = v
        dev = verify_token(tok) if tok else None
        if dev:
            did, stp = dev["id"], stepup_valid(dev["id"])
        klass = classify(method, path)
        facts = {"klass": klass, "local": verify_local(handler.headers.get("X-Board-Local")),
                 "owner": board_control.allowed(handler), "device": bool(dev), "stepup": stp}
        verdict = decide(facts)
        if verdict != "allow":
            audit("would-" + verdict, device=did, action=f"{method} {klass}", where=_where(path), ua=(handler.headers.get("User-Agent") or "")[:50])
    except Exception:
        pass


# ---------------------------------------------------------------- first-run bootstrap and request helpers (0.76.0)

def no_devices():
    """True only while devices.json has never held a device (a revoked one still counts: bootstrap is one-shot)."""
    return not _devices()


def _boot_path():
    return _path(state_dir(), "bootstrap.json")


def bootstrap_mint(now=None):
    """A single-use bootstrap code, valid BOOT_SECS (10 minutes), replacing any earlier one. server-local only (the CLI);
    there is no HTTP route that mints one. Returns the code ONCE; only a keyed hash is stored."""
    now = time.time() if now is None else now
    raw = "".join(secrets.choice(CODE_ALPHABET) for _ in range(12))
    with _txn():
        _save(_boot_path(), {"hash": _mac("boot", raw), "expires": now + BOOT_SECS})
        LIMITER.ok(_k("bootstrap", "-"))
    audit("bootstrap-code-minted")
    return "-".join(raw[i:i + 4] for i in range(0, 12, 4))


def bootstrap_check(code, now=None, consume=False):
    """ok | bad | limited | none (no code was minted or it has expired). Constant-time compare, rate limited, one-shot when
    `consume`. The attempt is counted before it is checked."""
    now = time.time() if now is None else now
    key = _reserve("bootstrap", "-", now)
    if key is None:
        audit("bootstrap-attempt", outcome="rate-limited")
        return "limited"
    want = _mac("boot", "".join(c for c in str(code).upper() if c.isalnum()))
    with _txn():
        st = _load(_boot_path(), {})
        if not isinstance(st, dict) or not st.get("hash") or st.get("expires", 0) <= now:
            _bad("bootstrap", now)
            audit("bootstrap-attempt", outcome="no-code")
            return "none"
        if hmac.compare_digest(st["hash"].encode(), want.encode()):
            if consume:
                try:
                    os.remove(_boot_path())
                except OSError:
                    pass
            LIMITER.ok(key)
            return "ok"
    _bad("bootstrap", now)
    audit("bootstrap-attempt", outcome="bad-code")
    return "bad"


def bootstrap_consume():
    with _txn():
        try:
            os.remove(_boot_path())
        except OSError:
            pass


def bootstrap(name, code, now=None):
    """The first device ever, gated by a bootstrap code minted on @@HOST@@: ("ok", device id, token, recovery codes),
    ("exists",) when any device exists, or ("bad" | "none" | "limited",). Atomic under the lock, so two racing callers cannot
    both win; the code is consumed here. The recovery codes are returned ONCE, here."""
    with _txn():
        if _devices():
            return ("exists",)
        r = bootstrap_check(code, now, consume=True)
        if r != "ok":
            return (r,)
        did, tok = create_device(name, now)
        codes = recovery_generate()
    audit("bootstrap", device=did, name=name)
    return ("ok", did, tok, codes)


def request_state(request_id, now=None):
    """pending | approved | expired (also for an id the board does not know: nothing is revealed about it)."""
    now = time.time() if now is None else now
    r = _requests().get(str(request_id))
    if not r or r["expires"] <= now:
        return "expired"
    return "approved" if r["approved"] else "pending"


def waiting(now=None):
    """The requests waiting for approval, newest first, as [{name, secs}]: never an id or a code (0.78.0: the Overview's banner)."""
    now = time.time() if now is None else now
    live = [r for r in _requests().values() if r["expires"] > now and not r["approved"]]
    return [{"name": _clean(r["name"]), "secs": int(r["expires"] - now)} for r in sorted(live, key=lambda r: -r["expires"])][:5]


# ---------------------------------------------------------------- Telegram notices (name and time only, never a code)

TEXT_SENDER = None  # tests replace it; the default is board_notify.send_text (which sends nothing under BOARD_NO_PUSH)
_BURST = {"at": 0.0}


def _clean(text, n=60):
    return "".join(c if c.isprintable() else " " for c in str(text))[:n].strip()


def notify(kind, text):
    """Tell the owner on Telegram, from a thread (a slow network never holds a request). The audit log records that a notice
    was attempted and its outcome, never its text. Under BOARD_NO_PUSH nothing is sent (outcome "off")."""
    def run():
        out = "failed"
        try:
            if TEXT_SENDER:
                out = "sent" if TEXT_SENDER(text) else "failed"
            elif os.environ.get("BOARD_NO_PUSH"):
                out = "off"
            else:
                import board_notify
                out = "sent" if board_notify.send_text(text).get("ok") else "failed"
        except Exception:
            out = "failed"
        audit("notice", action=kind, outcome=out)
    if TEXT_SENDER or not os.environ.get("BOARD_NO_PUSH"):
        threading.Thread(target=run, daemon=True).start()
    else:
        run()


def _stamp():
    return time.strftime("%H:%M on %d %b")  # @@HOST@@'s own (Europe/London) clock


# ---------------------------------------------------------------- who is calling: the facts decide() needs

def _token_of(handler):
    tok = handler.headers.get("X-Board-Device") or ""
    if not tok:
        for part in (handler.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "board_device":
                tok = v
    return tok


def facts_of(handler, method):
    """(facts for decide(), the device record or None) for this request."""
    import board_control
    dev = None
    tok = _token_of(handler)
    if tok:
        dev = verify_token(tok)
    presented = handler.headers.get("X-Board-Local")
    return ({"klass": classify(method, handler.path), "local": bool(presented) and verify_local(presented),
             "owner": board_control.allowed(handler), "device": bool(dev),
             "stepup": bool(dev) and stepup_valid(dev["id"])}, dev)


COOKIE_AGE = 365 * 24 * 3600


def cookie(token):
    """board_device: HttpOnly (a page's script cannot read it), Secure, SameSite=Strict (no cross-site request carries it)."""
    return f"board_device={token}; Path=/; Max-Age={COOKIE_AGE if token else 0}; HttpOnly; Secure; SameSite=Strict"


def reply(handler, code, obj, cookies=()):
    data = board_util.fill(json.dumps(obj).encode())
    handler.send_response(code)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("Referrer-Policy", "no-referrer")
    handler.send_header("Content-Length", str(len(data)))
    for c in cookies:
        handler.send_header("Set-Cookie", c)
    handler.end_headers()
    handler.wfile.write(data)


def no_device_error(handler):
    """device_required when no device token was presented at all, device_invalid when one was but it does not verify (bad,
    tampered, revoked or unknown). Never used for a caller who is not the owner (that is not_owner)."""
    return "device_invalid" if _token_of(handler) else "device_required"


def _refuse(handler, verdict):
    """401 device_required | 401 device_invalid | 403 not_owner | 403 stepup_required (0.80.0 contract; the apps rely on it)."""
    import board_control
    handler.close_connection = True  # an unread request body must not be taken for the next request
    if verdict == "stepup":
        return reply(handler, 403, {"error": "stepup_required"})
    try:
        owner = board_control.allowed(handler)
    except Exception:
        owner = False  # an owner lookup that fails is "not the owner", never "sign in"
    if not owner:
        return reply(handler, 403, {"error": "not_owner"})
    if _is_navigation(handler):  # a link opened in a browser (e.g. a share sent to Telegram): sign in, then come back to it
        import urllib.parse
        import board_http
        return board_http.redirect(handler, 302, "/signin?next=" + urllib.parse.quote(getattr(handler, "path", "/") or "/", safe="/"))
    return reply(handler, 401, {"error": no_device_error(handler)})


def _is_navigation(handler):
    """A top-level GET that wants a page: Sec-Fetch-Mode navigate, else an Accept that prefers text/html. Never a fetch()/API call."""
    try:
        if (getattr(handler, "command", "GET") or "GET") != "GET":
            return False
        path = getattr(handler, "path", "") or ""
        if path.startswith("/api/") or not path.startswith("/"):
            return False
        mode_ = handler.headers.get("Sec-Fetch-Mode")
        if mode_:
            return mode_ == "navigate"
        return "text/html" in (handler.headers.get("Accept") or "")
    except Exception:
        return False


def enforce(handler, method):
    """True when the request has been refused (and answered). Only auth = on acts; off and observe return False at once.
    Fails closed: if working out the answer raises, the request is refused. Auth adds to the board's own owner, X-Board
    and same-origin checks; it never replaces them."""
    if mode() != "on":
        return False
    try:
        f, _dev = facts_of(handler, method)
        verdict = decide(f)
    except Exception:
        verdict = "deny"
    if verdict == "allow":
        _slide_on_allow(f, _dev)
        return False
    audit("denied", action=f"{method} {classify(method, getattr(handler, 'path', '') or '')}", outcome=verdict)
    _refuse(handler, verdict)
    return True


# ---------------------------------------------------------------- /api/auth/ (works in every mode, always under decide())

def _body(handler, limit=4000):
    try:
        n = int(handler.headers.get("Content-Length") or 0)
        if n > limit:
            return None
        b = json.loads(handler.rfile.read(n) or b"{}") if n else {}
    except (ValueError, OSError):
        return None
    return b if isinstance(b, dict) else None


def _http_status(h, f, dev, b):
    st = {"ok": True, "mode": mode(), "device": dev["id"] if dev else None, "name": dev["name"] if dev else None,
          "stepup": f["stepup"], "stepup_secs": max(0, int(_eff_until(dev) - time.time())) if f["stepup"] else 0,
          "stepup_len": stepup_len_of(dev) if dev else STEPUP_SECS,
          "totp": totp_enrolled(), "bio": bool(dev and dev.get("bio")), "bootstrap_code_needed": no_devices(), "pending": waiting(), "profile": profile_public()}
    if b.get("id"):
        st["request"] = request_state(b["id"])
    return 200, st, ()


def _http_enrol(h, f, dev, b):
    name = _clean(b.get("name") or "device")
    if no_devices():
        code = str(b.get("bootstrap_code") or "")
        if not code:
            return 403, {"ok": False, "error": "bootstrap_code_required"}, ()  # nothing is counted for a missing code
        got = bootstrap(name, code)
        if got[0] == "ok":
            _ok, did, tok, codes = got
            notify("enrolled", f"Claude Control: first device enrolled: {name} at {_stamp()}")
            return 200, {"ok": True, "bootstrap": True, "device": did, "token": tok, "recovery_codes": codes}, (cookie(tok),)
        if got[0] == "limited":
            return 429, {"ok": False, "error": "rate_limited"}, ()
        if got[0] != "exists":
            return 403, {"ok": False, "error": "bad_bootstrap_code"}, ()
    caller, cap = (f"dev:{dev['id']}", CAP_DEVICE) if dev else ("anon", CAP_ANON)
    made = create_request(name, caller=caller, cap=cap)
    if not made:
        return 429, {"ok": False, "error": "too_many_requests"}, ()
    rid, code, exp = made
    notify("requested", f"Claude Control: a new device is asking to sign in: {name} at {_stamp()}")
    return 200, {"ok": True, "bootstrap": False, "id": rid, "code": code, "expires": int(exp)}, ()


def _http_claim(h, f, dev, b):
    rid = str(b.get("id") or "")
    state = request_state(rid)
    if state != "approved":
        return (409, {"ok": False, "error": "pending"}, ()) if state == "pending" else (404, {"ok": False, "error": "expired"}, ())
    got = claim(rid)
    if not got:
        return 404, {"ok": False, "error": "expired"}, ()
    did, tok = got
    nm = next((d["name"] for d in list_devices() if d["id"] == did), "device")
    notify("enrolled", f"Claude Control: new device enrolled: {nm} at {_stamp()}")
    return 200, {"ok": True, "device": did, "token": tok}, (cookie(tok),)


def _http_approve(h, f, dev, b):
    r = approve_check(b.get("code") or "", actor=dev["id"] if dev else "local")
    if r == "ok":
        return 200, {"ok": True}, ()
    if r == "limited":
        return 429, {"ok": False, "error": "rate_limited"}, ()
    return 400, {"ok": False, "error": "bad_code"}, ()


def _burst_notice(dev):
    now = time.time()
    if (LIMITER.blocked(_k("totp", dev["id"]), now) or LIMITER.blocked(_k("recovery", dev["id"]), now) or LIMITER.blocked(_k("bio", dev["id"]), now)) and now - _BURST["at"] > LIMITER.window:
        _BURST["at"] = now
        notify("burst", f"Claude Control: several wrong confirmation attempts from {_clean(dev['name'])} at {_stamp()}")


def _http_stepup(h, f, dev, b):
    if not dev:
        return 401, {"ok": False, "error": no_device_error(h)}, ()
    rec = str(b.get("recovery") or "")
    r = stepup_check(dev["id"], rec or str(b.get("code") or ""), recovery=bool(rec))
    if r == "ok":
        return 200, {"ok": True, "stepup_secs": stepup_len(dev["id"])}, ()
    if r == "limited":
        return 429, {"ok": False, "error": "rate_limited"}, ()
    _burst_notice(dev)
    return 400, {"ok": False, "error": "bad_code"}, ()


def _http_bio_enrol(h, f, dev, b):
    """Needs a device token AND a current step-up (the route class) and an enrolled authenticator. Replaces any earlier key."""
    if not dev:
        return 401, {"ok": False, "error": no_device_error(h)}, ()
    if not totp_enrolled():
        return 403, {"ok": False, "error": "totp_required"}, ()
    if not code_fresh(dev["id"]):
        return 403, {"ok": False, "error": "stepup_required"}, ()  # the apps and the page read this as "ask for the code"
    if not ENROLS.reserve(_k("bioenrol", dev["id"])):
        return 429, {"ok": False, "error": "rate_limited"}, ()
    r = bio_enrol(dev["id"], b.get("pub"))
    if r == "ok":
        notify("bio-enrolled", f"Claude Control: fingerprint turned on for {_clean(dev['name'])} at {_stamp()}")
        return 200, {"ok": True}, ()
    return (404, {"ok": False, "error": "gone"}, ()) if r == "gone" else (400, {"ok": False, "error": "bad_key"}, ())


def _http_bio_remove(h, f, dev, b):
    if not dev:
        return 401, {"ok": False, "error": no_device_error(h)}, ()
    if not code_fresh(dev["id"]):
        return 403, {"ok": False, "error": "stepup_required"}, ()
    if not ENROLS.reserve(_k("bioenrol", dev["id"])):
        return 429, {"ok": False, "error": "rate_limited"}, ()
    if not bio_remove(dev["id"]):
        return 404, {"ok": False, "error": "no_key"}, ()
    notify("bio-removed", f"Claude Control: fingerprint turned off for {_clean(dev['name'])} at {_stamp()}")
    return 200, {"ok": True}, ()


def _http_bio_challenge(h, f, dev, b):
    if not dev:
        return 401, {"ok": False, "error": no_device_error(h)}, ()
    got = bio_challenge(dev["id"])
    if not got:
        return 400, {"ok": False, "error": "bad_request"}, ()  # no key on this device: the same plain failure
    return 200, {"ok": True, "device": dev["id"], "nonce": _b64u(got[0]), "secs": got[1]}, ()


def _http_bio_verify(h, f, dev, b):
    if not dev:
        return 401, {"ok": False, "error": no_device_error(h)}, ()
    r = bio_check(dev["id"], b.get("nonce"), b.get("sig"))
    if r == "ok":
        return 200, {"ok": True, "stepup_secs": stepup_len(dev["id"])}, ()
    if r == "limited":
        return 429, {"ok": False, "error": "rate_limited"}, ()
    _burst_notice(dev)
    return 400, {"ok": False, "error": "bad_request"}, ()  # wrong, expired, replayed, no key, bad signature: all alike


def _boot_gate(b):
    """The first TOTP enrolment (none confirmed yet) needs a live bootstrap code from @@HOST@@. None = fine, else the answer."""
    if totp_enrolled():
        return None
    code = str(b.get("bootstrap_code") or "")
    if not code:
        return 403, {"ok": False, "error": "bootstrap_code_required"}, ()
    r = bootstrap_check(code)
    if r == "ok":
        return None
    return (429, {"ok": False, "error": "rate_limited"}, ()) if r == "limited" else (403, {"ok": False, "error": "bad_bootstrap_code"}, ())


def _http_totp_begin(h, f, dev, b):
    if totp_enrolled() and not f["stepup"]:
        return 403, {"ok": False, "error": "stepup_required"}, ()  # replacing a working authenticator needs proof of presence
    gate = _boot_gate(b)
    if gate:
        return gate
    secret, uri = totp_begin()
    return 200, {"ok": True, "secret": secret, "uri": uri}, ()


def _http_totp_confirm(h, f, dev, b):
    if totp_enrolled() and not f["stepup"]:
        return 403, {"ok": False, "error": "stepup_required"}, ()
    first = not totp_enrolled()
    gate = _boot_gate(b)
    if gate:
        return gate
    r = totp_confirm_check(str(b.get("code") or ""), who=dev["id"] if dev else "-")
    if r == "ok":
        if first:
            bootstrap_consume()  # one-shot: the code that allowed the first enrolment is spent
        return 200, {"ok": True}, ()
    if r == "limited":
        return 429, {"ok": False, "error": "rate_limited"}, ()
    return 400, {"ok": False, "error": "bad_code"}, ()


def _http_devices(h, f, dev, b):
    me = dev["id"] if dev else None
    return 200, {"ok": True, "devices": [dict(d, current=d["id"] == me) for d in list_devices()]}, ()


def _http_rename(h, f, dev, b):
    ok = rename(str(b.get("id") or ""), _clean(b.get("name") or "device"))
    return (200, {"ok": True}, ()) if ok else (404, {"ok": False, "error": "no_such_device"}, ())


def _http_keepalive(h, f, dev, b):
    """The page says the person is active: slide a valid step-up. Never creates one; no valid step-up is a quiet ok:false."""
    secs = stepup_touch(dev["id"]) if dev else 0
    return 200, {"ok": bool(secs), "stepup_secs": secs}, ()


def _http_stepup_len(h, f, dev, b):
    if not dev:
        return 401, {"ok": False, "error": no_device_error(h)}, ()
    if not set_stepup_len(dev["id"], b.get("secs")):
        return 400, {"ok": False, "error": "bad_secs"}, ()
    return 200, {"ok": True, "stepup_len": stepup_len(dev["id"])}, ()


def _http_revoke(h, f, dev, b):
    did = str(b.get("id") or "")
    if not revoke(did, actor=dev["id"] if dev else "local"):
        return 404, {"ok": False, "error": "no_such_device"}, ()
    return 200, {"ok": True}, ((cookie(""),) if dev and dev["id"] == did else ())


def _http_signout_all(h, f, dev, b):
    revoke_all(actor=dev["id"] if dev else "local")
    return 200, {"ok": True}, (cookie(""),)


def _http_profile(h, f, dev, b):
    return 200, {"ok": True, "profile": profile_set(b.get("name"), b.get("colour"), actor=dev["id"] if dev else "local")}, ()


def _http_picture(h, f, dev, b):
    try:
        pr = picture_set(b.get("raw") or b"", actor=dev["id"] if dev else "local")
    except ValueError as e:
        return (413 if str(e) == "too_big" else 400), {"ok": False, "error": str(e)}, ()
    return 200, {"ok": True, "profile": pr}, ()


def _http_picture_rm(h, f, dev, b):
    return 200, {"ok": True, "profile": picture_remove(actor=dev["id"] if dev else "local")}, ()


def _http_settings_get(h, f, dev, b):
    import board_settings
    return board_settings.http_get(h, f, dev, b)


def _http_settings_save(h, f, dev, b):
    import board_settings
    return board_settings.http_save(h, f, dev, b)


def _http_local(h, f, dev, b):
    return 200, {"ok": True, "local": f["local"]}, ()


HTTP_ROUTES = {
    ("GET", "/api/auth/status"): _http_status, ("POST", "/api/auth/status"): _http_status,
    ("POST", "/api/auth/enrol"): _http_enrol, ("POST", "/api/auth/claim"): _http_claim,
    ("POST", "/api/auth/approve"): _http_approve, ("POST", "/api/auth/stepup"): _http_stepup,
    ("POST", "/api/auth/totp/begin"): _http_totp_begin, ("POST", "/api/auth/totp/confirm"): _http_totp_confirm,
    ("GET", "/api/auth/devices"): _http_devices, ("POST", "/api/auth/devices/rename"): _http_rename,
    ("POST", "/api/auth/devices/revoke"): _http_revoke,
    ("POST", "/api/auth/keepalive"): _http_keepalive,
    ("POST", "/api/auth/devices/stepup-length"): _http_stepup_len, ("POST", "/api/auth/devices/signout-all"): _http_signout_all,
    ("GET", "/api/auth/local"): _http_local,
    ("GET", "/api/auth/settings"): _http_settings_get, ("POST", "/api/auth/settings/save"): _http_settings_save,
    ("POST", "/api/auth/profile"): _http_profile, ("POST", "/api/auth/profile/picture"): _http_picture,
    ("POST", "/api/auth/profile/picture/remove"): _http_picture_rm,
    ("POST", "/api/auth/biometric/enrol"): _http_bio_enrol, ("POST", "/api/auth/biometric/remove"): _http_bio_remove,
    ("POST", "/api/auth/biometric/challenge"): _http_bio_challenge, ("POST", "/api/auth/biometric/verify"): _http_bio_verify,
}


def _precheck(path, dev):
    """True when this caller is already rate limited for what the route checks (cheap, no body needed)."""
    if path == "/api/auth/stepup":
        return bool(dev) and (limited("totp", dev["id"]) or limited("recovery", dev["id"]))
    if path == "/api/auth/biometric/verify":
        return bool(dev) and limited("bio", dev["id"])
    if path == "/api/auth/biometric/challenge":
        # while the device's fingerprint tries are locked, a nonce is refused outright and this is not counted as a strike
        return bool(dev) and (LIMITER.blocked(_k("bio", dev["id"])) or not CHALLENGES.reserve(_k("biochal", dev["id"])))
    if path == "/api/auth/keepalive":
        return bool(dev) and not KEEPALIVE.reserve(_k("keepalive", dev["id"]))  # one call per KEEPALIVE_SECS per device
    if path == "/api/auth/approve":
        return limited("approve", dev["id"] if dev else "local")
    if path == "/api/auth/totp/begin":
        return not totp_enrolled() and limited("bootstrap", "-")
    if path == "/api/auth/totp/confirm":
        return (not totp_enrolled() and limited("bootstrap", "-")) or (bool(dev) and limited("totp", dev["id"]))
    if path == "/api/auth/enrol":
        return no_devices() and limited("bootstrap", "-")
    return False


def handle_http(handler, method):
    """Answers every /api/auth/ request (the board calls this in any mode). Owner only (or a local-token caller), POSTs
    same-origin, then decide() for the route's class: so a device that is not enrolled yet can reach enrol/status/claim
    and nothing else, and Settings > Devices and approvals need a step-up."""
    import board_control
    path = handler.path.partition("?")[0]
    fn = HTTP_ROUTES.get((method, path))
    if not fn:
        return reply(handler, 404, {"ok": False, "error": "unknown_route"})
    f, dev = facts_of(handler, method)
    if f["klass"] != "public" and not f["owner"] and not f["local"]:
        return reply(handler, 403, {"ok": False, "error": "not_owner"})
    if method == "POST" and not board_control.same_origin(handler):
        return reply(handler, 403, {"ok": False, "error": "cross_origin"})
    verdict = decide(f)
    if verdict != "allow" and path == "/api/auth/settings/save" and f["owner"] and mode() != "on":
        verdict = "allow"  # 0.99.0: preferences are not a sensitive control: with sign-in off (no devices) the Tailscale owner still saves them
    if verdict != "allow":
        return _refuse(handler, verdict)
    if method == "POST" and _precheck(path, dev):  # the limit is checked BEFORE the body is read
        handler.close_connection = True
        return reply(handler, 429, {"ok": False, "error": "rate_limited"})
    if path == "/api/auth/profile/picture":  # the one raw (binary) body, up to PIC_MAX; the length is checked before reading
        try:
            n = int(handler.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if n <= 0 or n > PIC_MAX:
            handler.close_connection = True
            return reply(handler, 413 if n > 0 else 400, {"ok": False, "error": "too_big" if n > 0 else "bad_request"})
        b = {"raw": handler.rfile.read(n)}
    else:
        b = _body(handler, 65536 if path == "/api/auth/settings/save" else 4000) if method == "POST" else {}
    if b is None:
        return reply(handler, 400, {"ok": False, "error": "bad_request"})
    code, out, cookies = fn(handler, f, dev, b)
    if code == 200:
        _slide_on_allow(f, dev)
    return reply(handler, code, out, cookies)


# ---------------------------------------------------------------- Host allowlist (0.80.0, finding 9 of the sign-in review)
# A page on another site that rebinds its DNS name to @@HOST@@ reaches the board with ITS Host. The board answers 421 to a Host
# that is not one of ours, for /api/auth/, /term and every state-changing route. Ours: loopback, the tailnet name and
# short host name and the tailnet IPs (from `tailscale status`), and the `hosts` list in board.json. If the tailnet cannot be
# read the check allows everything (an owner is never locked out by a missing tailscale) and says so once in the audit log.

_HOSTS = {"at": 0.0, "names": None, "warned": False}
LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1")


def _host_only(value):
    v = (value or "").strip().lower()
    if v.startswith("["):  # [::1]:8787
        return v[1:].partition("]")[0]
    if v.count(":") == 1:
        v = v.partition(":")[0]
    return v.rstrip(".")


def _tailnet_names():
    """The names/IPs `tailscale status` reports for this machine, or None when they cannot be read. Successes are kept 10
    minutes, a failure 10 seconds."""
    env = os.environ.get("BOARD_TAILNET_NAME")
    if env:
        return {_host_only(x) for x in env.split(",") if x.strip()}
    ttl = 600 if _HOSTS["names"] is not None else 10
    if time.time() - _HOSTS["at"] > ttl:
        names = None
        try:
            import subprocess
            d = json.loads(subprocess.run(["tailscale", "status", "--json"], capture_output=True, text=True, timeout=5).stdout)
            me = d["Self"]
            names = {_host_only(me.get("DNSName")), _host_only(me.get("HostName"))} | {_host_only(i) for i in me.get("TailscaleIPs") or []}
            names.discard("")
            names = names or None
        except Exception:
            names = None
        _HOSTS["names"], _HOSTS["at"] = names, time.time()
    return _HOSTS["names"]


def host_ok(handler):
    h = _host_only(handler.headers.get("Host"))
    if not h:
        return True  # no Host header: not a browser, and nothing to rebind
    if h in LOOPBACK_HOSTS:
        return True
    try:
        extra = _load(_path(config_dir(), "board.json"), {}).get("hosts") or []
        if h in {_host_only(x) for x in extra if isinstance(x, str)}:
            return True
    except Exception:
        pass
    names = _tailnet_names()
    if names is None:
        if not _HOSTS["warned"]:
            _HOSTS["warned"] = True
            audit("host-allowlist-off", reason="tailnet name unknown: any Host allowed")
        return True
    return h in names


def host_refused(handler, method):
    """True when the request has been answered 421 (a Host that is not ours, on a route the check covers)."""
    path = handler.path.partition("?")[0]
    covered = (method not in ("GET", "HEAD", "OPTIONS") or path.startswith("/api/auth/")
               or path == "/term" or path.startswith("/term/"))
    if not covered or host_ok(handler):
        return False
    audit("denied", action=f"{method} host", outcome="host")
    handler.close_connection = True
    reply(handler, 421, {"error": "misdirected_host"})
    return True


# ---------------------------------------------------------------- server-side callers: the local token, sent automatically

def local_request(path, method="GET", body=None, base=None, timeout=10):
    """(status, parsed JSON or text) for a call from a tool on @@HOST@@ to the running board, carrying X-Board-Local
    (the mode-600 token file) and X-Board. Base: BOARD_LOCAL_URL, else http://127.0.0.1:8787 (loopback, never the
    public name). The token goes only in that header."""
    import urllib.error
    import urllib.request
    with open(local_token(), encoding="utf-8") as f:
        tok = f.read().strip()
    url = (base or os.environ.get("BOARD_LOCAL_URL") or "http://127.0.0.1:8787").rstrip("/") + path
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), method=method,
                                 headers={"X-Board-Local": tok, "X-Board": "1", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            code, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        code, raw = e.code, e.read()
    try:
        return code, json.loads(raw)
    except ValueError:
        return code, raw.decode("utf-8", "replace")


# ---------------------------------------------------------------- server-local reset

def reset(out_path):
    """Lock-out recovery (a shell on the server as its owner only): revoke every device, drop TOTP, issue new recovery codes into the
    mode-600 file `out_path`. The codes are never returned for printing."""
    revoke_all("local-reset")
    with _txn():
        _save(_path(state_dir(), "totp.json"), {})
        _save(_path(state_dir(), "requests.json"), {})  # a stuck or flooded request list must not survive a reset
        try:
            os.remove(_boot_path())
        except OSError:
            pass
        codes = recovery_generate()
    fd = os.open(out_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("\n".join(codes) + "\n")
    os.chmod(out_path, 0o600)
    audit("reset", actor="local")
    return len(codes)


def status():
    devs = list_devices()
    return {"mode": mode(), "devices": len(devs), "active": sum(1 for d in devs if not d["revoked"]),
            "totp": totp_enrolled(), "recovery_codes": recovery_left()}


# ---------------------------------------------------------------- claude-control auth ...

def cli(argv, prog="claude-control auth"):
    import argparse
    ap = argparse.ArgumentParser(prog=prog, description="Claude Control's sign-in layer (off by default).")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("status", help="the flag, device and recovery counts")
    m = sub.add_parser("mode", help="set the flag: off | observe | on (read by the running board on its next request)")
    m.add_argument("value", choices=MODES)
    m.add_argument("--force", action="store_true", help="allow `on` with no enrolled device or no confirmed TOTP (can lock you out)")
    ap_ = sub.add_parser("approve", help="approve a waiting device by its 8-character code (server shell as owner)")
    ap_.add_argument("code")
    c = sub.add_parser("check", help="does the running board accept this machine's local token? (calls /api/auth/local)")
    c.add_argument("--url", default=None, help="board base URL (default BOARD_LOCAL_URL or http://127.0.0.1:8787)")
    sub.add_parser("token-file", help="print the PATH of the mode-600 local token file (never its value)")
    sub.add_parser("devices", help="every device: id, name, last seen, revoked")
    r = sub.add_parser("revoke", help="revoke one device by id")
    r.add_argument("id")
    bt = sub.add_parser("bootstrap", help="mint a single-use bootstrap code (10 minutes) that the first device enrolment and the "
                                          "first TOTP enrolment need; a shell on the server as its owner only. Never printed.")
    bt.add_argument("--out", default=None, help="write the code to this mode-600 file")
    bt.add_argument("--telegram", action="store_true", help="send the code to the owner's Telegram chat")
    rq = sub.add_parser("requests", help="how many device requests are waiting (counts only, never codes)")
    rq.add_argument("--clear", action="store_true", help="drop every pending request (a flooded list can block enrolment)")
    z = sub.add_parser("reset", help="Server-local lock-out recovery: revoke all, drop TOTP, clear requests, new recovery codes")
    z.add_argument("--out", required=True, help="mode-600 file the new recovery codes are written to (never printed)")
    a = ap.parse_args(argv)
    if a.cmd == "status":
        s = status()
        print(f"auth: {s['mode']}  devices: {s['active']} active of {s['devices']}  totp: "
              f"{'enrolled' if s['totp'] else 'not enrolled'}  recovery codes left: {s['recovery_codes']}")
        return 0
    if a.cmd == "mode":
        if a.value == "on" and not a.force:
            s_ = status()
            if not s_["active"] or not s_["totp"]:
                print(f"{prog}: refusing `on`: {s_['active']} device(s) enrolled, TOTP "
                      f"{'confirmed' if s_['totp'] else 'NOT confirmed'}. Enrol a device and confirm TOTP first "
                      f"(/api/auth/), or use --force (you can lock yourself out; `{prog} mode off` undoes it).", file=sys.stderr)
                return 1
        set_mode(a.value)
        print(f"auth: {a.value} (the running board picks it up on its next request; BOARD_AUTH, if set in its environment, wins)")
        if a.value == "on":
            print("note: the owner (Tailscale identity) can still READ the Overview without a device; everything above reading "
                  "needs a device token, and typing in a terminal, Secrets, End, apps and Devices also need a code from the "
                  "authenticator app (15 minutes). Lock-out: claude-control auth mode off.")
        return 0
    if a.cmd == "bootstrap":
        if not a.out and not a.telegram:
            print(f"{prog}: choose where the code goes: --out FILE (mode 600) and/or --telegram (it is never printed)", file=sys.stderr)
            return 2
        code = bootstrap_mint()
        sent = []
        if a.out:
            fd = os.open(a.out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(code + "\n")
            os.chmod(a.out, 0o600)
            sent.append(f"written to {a.out} (mode 600)")
        failed = False
        if a.telegram:
            try:
                import board_notify
                res = board_notify.send_text(f"Claude Control bootstrap code (valid 10 minutes, single use): {code}")
            except Exception:
                res = {"ok": False}
            audit("bootstrap-code-delivery", outcome="telegram-sent" if res.get("ok") else "telegram-failed")
            if res.get("ok"):
                sent.append("sent to your Telegram chat")
            else:
                failed = True
                print(f"{prog}: Telegram did not take it ({res.get('err') or 'unknown error'})", file=sys.stderr)
        if sent:
            print("bootstrap code minted, valid 10 minutes, single use: " + "; ".join(sent))
        return 1 if failed and not a.out else 0
    if a.cmd == "requests":
        if a.clear:
            print(f"cleared {clear_requests()} pending request(s)")
            return 0
        w, ap = requests_summary()
        print(f"pending device requests: {w} waiting, {ap} approved and not yet claimed")
        return 0
    if a.cmd == "approve":
        if approve(a.code, actor="local"):
            print("approved: the waiting device can now claim its token")
            return 0
        print(f"{prog}: no such code, expired, or too many wrong tries", file=sys.stderr)
        return 1
    if a.cmd == "check":
        try:
            code, out = local_request("/api/auth/local", base=a.url)
        except OSError as e:
            print(f"{prog}: board not reachable ({type(e).__name__})", file=sys.stderr)
            return 1
        ok = code == 200 and isinstance(out, dict) and out.get("local") is True
        print("local token accepted by the board" if ok else f"local token NOT accepted (HTTP {code})")
        return 0 if ok else 1
    if a.cmd == "token-file":
        print(local_token())
        return 0
    if a.cmd == "devices":
        fmt = lambda t: time.strftime("%Y-%m-%d %H:%M", time.localtime(t)) if t else "-"
        for d in list_devices():
            print(f"{d['id']}  {d['name']}  seen {fmt(d['last_seen'])}  {'REVOKED' if d['revoked'] else 'ok'}")
        return 0
    if a.cmd == "revoke":
        if revoke(a.id):
            print(f"revoked {a.id}")
            return 0
        print(f"{prog}: no such device", file=__import__("sys").stderr)
        return 1
    if a.cmd == "reset":
        n = reset(a.out)
        print(f"reset: every device revoked, TOTP and pending requests cleared, {n} new recovery codes written to {a.out} (mode 600)")
        return 0
    ap.print_usage(__import__("sys").stderr)
    return 2
