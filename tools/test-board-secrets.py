#!/usr/bin/env python3
"""Secrets (0.46.0, board_secrets.py, `claude-control secret`, /api/control/secrets*). Throwaway store and board (fake HOME,
BOARD_SECRETS_DIR, BOARD_NO_PUSH, BOARD_OWNER_LOGIN); `tmux` and `projid` are STUBS on PATH that only log, so "Send to
session" is proven against a stub pane and never reaches real tmux. The test value is made up for this run.

Proves: put/get round trip via --out (file 600, stdout only a byte count) and via --stdout; get without --out/--stdout,
a value on the command line, a malformed token are refused without touching the entry; single use (and a racing pair
gets it once); a failed attempt (undecryptable) still destroys; TTL expiry; list and the routes never show a value or
the token; files 600, dir 700, key 600; push text names it but holds no value, and BOARD_NO_PUSH records a receipt;
every route is owner only (visitor 403), cross-site and header-less requests are refused; Nell's sealed secret is
revealed once (no-store) then gone; one meant for a session cannot be revealed; "Send to session" types only the get
line into the stub pane; and a grep of the store, the audit log and the board's log finds neither value nor token."""
import json, os, re, secrets, socket, subprocess, sys, tempfile, threading, time, urllib.request, urllib.error

HERE = os.path.dirname(os.path.realpath(__file__))
BIN = os.path.join(HERE, "..", "server", "bin")
SHARE = os.path.join(BIN, "claude-control")
sys.path.insert(0, BIN)
fails = 0


def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1


work = tempfile.mkdtemp(prefix="board-secrets-")
home = os.path.join(work, "home")
store = os.path.join(work, "secrets")
stub = os.path.join(work, "stub")
tlog = os.path.join(work, "tmux.log")
audit = os.path.join(work, "audit.log")
blog = os.path.join(work, "board.log")
outd = os.path.join(work, "out")
for d in (os.path.join(home, ".claude", "sessions"), stub, outd):
    os.makedirs(d)
with open(os.path.join(stub, "tmux"), "w") as f:
    f.write(f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{tlog}"\ncase "$1" in list-sessions) echo demo-sess;; list-panes) case "$*" in *" -a "*) printf "demo-sess\\tclaude\\n";; esac;; esac\nexit 0\n')
with open(os.path.join(stub, "projid"), "w") as f:
    f.write('#!/bin/sh\n[ "$1" = list ] && echo "demo-sess"\n[ "$1" = id ] && echo "demo-proj"\nexit 0\n')
for n in ("tmux", "projid"):
    os.chmod(os.path.join(stub, n), 0o755)
with open(os.path.join(home, ".claude", "sessions", "1.json"), "w") as f:
    json.dump({"pid": os.getpid(), "tmux": "demo-sess:@1.%77"}, f)
os.environ.update(HOME=home, BOARD_SECRETS_DIR=store, BOARD_NO_PUSH="1", BOARD_CONTROL_AUDIT=audit,
                  BOARD_SHARES_DIR=os.path.join(work, "shares"), PATH=stub + os.pathsep + os.environ["PATH"])
import board_secrets as bs  # noqa: E402

VALUES = []


def val():
    v = "tv-" + secrets.token_hex(12)  # a made-up value, unique per use, so a leak is unambiguous
    VALUES.append(v)
    return v


TOKENS = []


def sh(args, stdin=None):
    p = subprocess.run([SHARE, "secret", *args], input=stdin, capture_output=True, cwd=work)
    return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


def put(v, *extra):
    c, o, e = sh(["put", "TEST_KEY", "--notify", "none", *extra], v.encode())
    m = re.search(r"token: ([0-9a-f]{32})", o)
    if m:
        TOKENS.append(m.group(1))
    return c, o, e, m.group(1) if m else None


mode = lambda p: oct(os.stat(p).st_mode & 0o777)

try:
    # ---------------- CLI ----------------
    v = val()
    c, o, e, tok = put(v)
    check("put from stdin: exit 0, prints the token and the get command", c == 0 and tok and f"claude-control secret get {tok}" in o, o + e)
    check("…and never the value", v not in o + e)
    check("store dir 700, key and entry files 600", mode(store) == "0o700" and mode(os.path.join(store, "key")) == "0o600"
          and all(mode(os.path.join(store, n)) == "0o600" for n in os.listdir(store) if not n.startswith(".") or n == ".lock"),
          " ".join(f"{n}:{mode(os.path.join(store, n))}" for n in os.listdir(store)))
    meta = [json.load(open(os.path.join(store, n))) for n in os.listdir(store) if n.endswith(".json")]
    check("the entry's .json has the token's digest, not the token", len(meta) == 1 and tok not in json.dumps(meta) and len(meta[0]["token_sha256"]) == 64)
    c, o, e = sh(["get", tok])
    check("get without --out or --stdout is refused (exit 2)", c == 2 and "--out" in e and v not in o + e, e)
    c, o, e = sh(["get", tok, "--out", "x", "--stdout"])
    check("get with both is refused too", c == 2 and v not in o + e)
    c, o, e = sh(["get", "nothex", "--stdout"])
    check("a malformed token is refused (exit 2)", c == 2)
    c, o, e = sh(["get", tok, "--out", os.path.join(work, "no-such-dir", "f")])
    check("an --out in a missing folder is refused before the entry is touched", c == 2 and "not touched" in e, e)
    c, o, e = sh(["list"])
    check("list shows the name, direction and expiry, never the value or token", c == 0 and "TEST_KEY" in o and "for the owner" in o
          and "expires" in o and v not in o and tok not in o, o)
    dest = os.path.join(outd, "k1")
    c, o, e = sh(["get", tok, "--out", dest])
    check("get --out: exit 0, file holds exactly the value", c == 0 and open(dest).read() == v, o + e)
    check("…written mode 600", mode(dest) == "0o600")
    check("…stdout says only where and how many bytes", v not in o + e and f"({len(v)} bytes" in o, o)
    v1b = val()
    c, o, e, tok1b = put(v1b)
    c, o, e = sh(["get", tok1b, "--out", dest])
    check("get --out onto an existing file is refused, the file and the entry untouched", c == 2 and "already exists" in e
          and open(dest).read() == v and bs._find_token(tok1b) is not None, e)
    c, o, e = sh(["get", tok1b, "--out", dest, "--force"])
    check("…--force replaces it (still 600)", c == 0 and open(dest).read() == v1b and mode(dest) == "0o600", o + e)
    v1c = val()
    m1c, t1c = bs.put("OLD_ENTRY", v1c, 600, notify=[], now=time.time() - 90)
    TOKENS.append(t1c)
    os.utime(os.path.join(store, m1c["id"] + ".enc"), (time.time() - 90, time.time() - 90))
    check("an entry made over a minute ago still reads (its claim is not purged as a leftover)", bs.get(t1c)[1] == v1c.encode())
    c, o, e = sh(["get", tok, "--out", os.path.join(outd, "k1b")])
    check("single use: a second get fails (exit 1)", c == 1 and not os.path.exists(os.path.join(outd, "k1b")), o + e)
    v2 = val()
    c, o, e, tok2 = put(v2)
    c, o, e = sh(["get", tok2, "--stdout"])
    check("get --stdout prints the value (Nell's terminal)", c == 0 and o == v2, repr(o))
    c, o, e = sh(["put", "TEST_KEY", "the-value-inline"])
    check("a value on the command line is refused (exit 2)", c == 2 and "never goes on the command line" in e, e)
    fv = val()
    fp = os.path.join(work, "val.txt")
    with open(fp, "w") as f:
        f.write(fv + "\n")
    c, o, e = sh(["put", "FROM_FILE", "--file", fp, "--notify", "none"])
    tf = re.search(r"token: ([0-9a-f]{32})", o).group(1)
    TOKENS.append(tf)
    os.remove(fp)
    c, o, e = sh(["get", tf, "--out", os.path.join(outd, "k2")])
    check("put --file keeps the file's bytes exactly", c == 0 and open(os.path.join(outd, "k2")).read() == fv + "\n")
    v3 = val()
    c, o, e, tok3 = put(v3, "--ttl", "1")
    time.sleep(1.3)
    c, o, e = sh(["get", tok3, "--stdout"])
    check("TTL: an expired secret is refused (exit 1) and gone", c == 1 and v3 not in o and not [n for n in os.listdir(store) if n.endswith(".json")], o + e)
    c, o, e = sh(["put", "X", "--ttl", "9y"], b"x")
    check("a bad --ttl is refused", c == 2)
    v4 = val()
    c, o, e, tok4 = put(v4)
    sid4 = [n[:-4] for n in os.listdir(store) if n.endswith(".enc")][0]
    with open(os.path.join(store, sid4 + ".enc"), "r+b") as f:  # damage the ciphertext: decrypting must fail
        f.seek(20)
        f.write(b"AAAA")
    c, o, e = sh(["get", tok4, "--stdout"])
    check("a failed attempt (cannot decrypt) still destroys the entry", c == 1 and
          not [n for n in os.listdir(store) if n.startswith(sid4)], o + e)
    v5 = val()
    m5, t5 = bs.put("RACE", v5, 60, notify=[])
    TOKENS.append(t5)
    got = []

    def grab():
        try:
            got.append(bs.get(t5)[1])
        except bs.SecretError:
            got.append(None)
    th = [threading.Thread(target=grab) for _ in range(6)]
    [t.start() for t in th]
    [t.join() for t in th]
    check("six racing gets: exactly one gets it", sum(1 for g in got if g) == 1 and v5.encode() in got, str([bool(g) for g in got]))
    v6 = val()
    m6, t6 = bs.put("RM_ME", v6, 60, notify=[])
    TOKENS.append(t6)
    c, o, e = sh(["rm", m6["id"]])
    c2, o2, e2 = sh(["get", t6, "--stdout"])
    check("rm destroys an entry; its token then fails", c == 0 and c2 == 1 and v6 not in o2)
    m7, t7 = bs.put("OLD", "x", 60, notify=[])
    TOKENS.append(t7)
    check("tokens are 128-bit hex, different each time", re.match(r"^[0-9a-f]{32}$", t7) and len(set(TOKENS)) == len(TOKENS))
    bs.remove(m7["id"])

    # push (the notifier's tick): the name, never the value; once
    v8 = val()
    m8, t8 = bs.put("PUSHED_KEY", v8, 600, project="demo-proj")
    TOKENS.append(t8)
    sent = []
    bs.tick(sender=lambda m: (sent.append(bs.push_message(m)), {"ok": True})[1])
    bs.tick(sender=lambda m: (sent.append(bs.push_message(m)), {"ok": True})[1])
    check("push: one message for a new secret for Nell, naming it, opening the drawer at it", len(sent) == 1 and "PUSHED_KEY" in sent[0]["title"]
          and sent[0]["url"] == f"/secrets/?secret={m8['id']}", json.dumps(sent))
    check("…the push holds neither the value nor the token", v8 not in json.dumps(sent) and t8 not in json.dumps(sent))
    check("…and a receipt is kept", (bs._load(m8["id"]) or {}).get("notified", {}).get("ok") is True)
    pub = bs.public(bs._load(m8["id"]))
    check("public() has no token digest and no value", "token_sha256" not in pub and v8 not in json.dumps(pub) and t8 not in json.dumps(pub))

    # ---------------- server ----------------
    senv = dict(os.environ, BOARD_OWNER_LOGIN="owner@test", BOARD_USAGE_SAMPLER="0", BOARD_NOTIFY_EVERY="0.5",
                CLAUDE_ACTIVITY_DIR=os.path.join(home, "act"))
    sk = socket.socket()
    sk.bind(("127.0.0.1", 0))
    port = sk.getsockname()[1]
    sk.close()
    blogf = open(blog, "wb")
    srv = subprocess.Popen([os.path.join(BIN, "board"), "--serve", f"127.0.0.1:{port}"], env=senv, stdout=blogf, stderr=blogf)
    base = f"http://127.0.0.1:{port}"
    OWNER = {"Tailscale-User-Login": "owner@test"}

    def req(path, headers=None, method="GET", body=None):
        r = urllib.request.Request(base + path, headers=headers or {}, method=method, data=body)
        try:
            with urllib.request.urlopen(r, timeout=30) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()

    def post(path, body, headers=None, board=True):
        h = {"Content-Type": "application/json", **({"X-Board": "1"} if board else {}), **(OWNER if headers is None else headers)}
        c, hd, b = req(path, h, "POST", json.dumps(body).encode())
        try:
            return c, hd, json.loads(b)
        except ValueError:
            return c, hd, {}

    for _ in range(100):
        try:
            req("/api/control/whoami")
            break
        except OSError:
            time.sleep(0.2)
    try:
        routes = ["/api/control/secrets", "/api/control/secrets/new", "/api/control/secrets/send", "/api/control/secrets/reveal", "/api/control/secrets/rm"]
        check("every secrets route is 403 for a visitor", all(post(r, {"id": m8["id"]}, headers={})[0] == 403 for r in routes))
        check("…and for another Tailscale login", all(post(r, {"id": m8["id"]}, headers={"Tailscale-User-Login": "eve@test"})[0] == 403 for r in routes))
        check("cross-site (another Origin) is refused", all(post(r, {"id": m8["id"]}, headers=dict(OWNER, Origin="https://evil.example"))[0] == 403 for r in routes))
        check("a request without the X-Board header (a plain form post) is refused", all(post(r, {"id": m8["id"]}, board=False)[0] == 403 for r in routes))
        check("…none of those destroyed the sealed secret", bs._load(m8["id"]) is not None)
        c, hd, j = post("/api/control/secrets", {})
        mine = [i for i in j.get("items", []) if i["id"] == m8["id"]]
        check("the owner's list has the sealed card's name and expiry", c == 200 and mine and mine[0]["name"] == "PUSHED_KEY" and mine[0]["dir"] == "to-owner")
        check("…and no value, token or digest anywhere in it", v8 not in json.dumps(j) and t8 not in json.dumps(j) and "token_sha256" not in json.dumps(j))
        check("…Cache-Control: no-store", "no-store" in hd.get("Cache-Control", ""))
        c, hd, j = post("/api/control/secrets/reveal", {"id": m8["id"]})
        check("Reveal once: the owner gets the value", c == 200 and j.get("value") == v8 and j.get("name") == "PUSHED_KEY", json.dumps(j)[:200])
        check("…with Cache-Control: no-store", "no-store" in hd.get("Cache-Control", ""))
        check("…and the entry is destroyed on this computer", bs._load(m8["id"]) is None and not [n for n in os.listdir(store) if n.startswith(m8["id"])])
        c, hd, j = post("/api/control/secrets/reveal", {"id": m8["id"]})
        check("a second Reveal is 404", c == 404 and v8 not in json.dumps(j))
        c2, o2, e2 = sh(["get", t8, "--stdout"])
        check("…and its CLI token no longer works", c2 == 1 and v8 not in o2)
        # board-side: Nell -> a session
        nv = val()
        c, hd, j = post("/api/control/secrets/new", {"name": "FOR_SESSION", "value": nv, "ttl": "15m"})
        nt = j.get("token") or ""
        TOKENS.append(nt)
        check("Send a secret: the owner gets a token and the get line, shown once", c == 200 and re.match(r"^[0-9a-f]{32}$", nt)
              and j.get("get") == f"claude-control secret get {nt} --out <path>", json.dumps(j)[:200])
        check("…the reply does not echo the value", nv not in json.dumps(j))
        check("…an empty value or name is refused", post("/api/control/secrets/new", {"name": "N", "value": ""})[0] == 400
              and post("/api/control/secrets/new", {"name": " ", "value": "x"})[0] == 400)
        sid = j["item"]["id"]
        c, hd, j = post("/api/control/secrets/reveal", {"id": sid})
        check("one meant for a session cannot be revealed in the browser", c == 404 and nv not in json.dumps(j) and bs._load(sid) is not None)
        c, hd, j = post("/api/control/secrets/send", {"token": "0" * 32, "session": "demo-sess"})
        check("Send to session with a wrong token is 404, nothing typed", c == 404 and not os.path.exists(tlog))
        c, hd, j = post("/api/control/secrets/send", {"token": nt, "session": "demo-sess"})
        typed = open(tlog).read() if os.path.exists(tlog) else ""
        check("Send to session types the get line into the (stub) pane", c == 200 and f"claude-control secret get {nt} --out <path>" in typed and "%77" in typed, typed[-300:])
        check("…and never the value", nv not in typed)
        check("…the entry records where it went", (bs._load(sid) or {}).get("sentTo", [{}])[-1].get("s") == "demo-sess")
        c, o, e = sh(["get", nt, "--out", os.path.join(outd, "s1")])
        check("the session's get --out reads what Nell typed", c == 0 and open(os.path.join(outd, "s1")).read() == nv and nv not in o + e)
        c, hd, j = post("/api/control/secrets/send", {"token": nt, "session": "demo-sess"})
        check("once read, Send to session is 404", c == 404)
        # rm from the board
        rv = val()
        mr, tr = bs.put("RM_BOARD", rv, 60, notify=[])
        TOKENS.append(tr)
        c, hd, j = post("/api/control/secrets/rm", {"id": mr["id"]})
        check("Discard from the board destroys it", c == 200 and bs._load(mr["id"]) is None)
        # the running notifier: BOARD_NO_PUSH records an 'off' receipt; expired entries are purged by the thread
        pv = val()
        mp, tp = bs.put("NOTIFIED", pv, 2)
        TOKENS.append(tp)
        end = time.time() + 8
        rec = None
        while time.time() < end and not rec:
            rec = (bs._load(mp["id"]) or {}).get("notified")
            time.sleep(0.2)
        check("the board's notifier records a receipt (off under BOARD_NO_PUSH)", rec and rec.get("ok") is False and "BOARD_NO_PUSH" in rec.get("err", ""), str(rec))
        end = time.time() + 8
        while time.time() < end and os.path.exists(os.path.join(store, mp["id"] + ".json")):
            time.sleep(0.2)
        check("…and removes it once expired, with nobody asking", not os.path.exists(os.path.join(store, mp["id"] + ".json")))
        page = req("/secrets/", OWNER)[2].decode("utf-8", "replace")
        check("the owner's Secrets page (0.62.9) has its client", "boardSecretsApp" in page)
        check("a visitor gets neither the Secrets page nor its header button", req("/secrets/")[0] == 403 and "secretsbtn" not in req("/")[2].decode("utf-8", "replace"))
        aud = open(audit).read() if os.path.exists(audit) else ""
        check("the audit log records the actions by id", "secret-new" in aud and "secret-reveal" in aud and "secret-send" in aud, aud[-400:])
    finally:
        srv.terminate()
        srv.wait(10)
        blogf.close()

    # ---------------- nothing in plaintext anywhere ----------------
    hay = []
    for d in (store, work):
        for dp, _, fs in os.walk(d):
            for n in fs:
                p = os.path.join(dp, n)
                if p.startswith(outd) or p == os.path.join(work, "val.txt"):
                    continue  # the --out files are where the values are meant to be
                try:
                    hay.append((p, open(p, "rb").read()))
                except OSError:
                    pass
    leaks = [(p, x) for p, data in hay for x in VALUES if x.encode() in data]
    check("a grep of the store, the audit log, the board's log and the test tree finds no value", not leaks, str(leaks[:3]))
    tleaks = [p for p, data in hay for t in TOKENS if t and t.encode() in data and (p in (audit, blog) or p.startswith(store))]
    check("…and no token in the store, the audit log or the board's log", not tleaks, str(tleaks[:3]))
finally:
    pass

# ---- the Telegram fallback when no push reached anyone (name and where to reveal it; never a value)
try:
    import board_notify as _bn, board_push as _bp
    _sent = []
    _save = (_bn.telegram_config, _bn.tg_post, _bp.load_subs)
    _bn.telegram_config = lambda: ("0:faketoken", "123", None)
    _bn.tg_post = lambda tok, method, fields, file=None, timeout=120: (_sent.append((method, fields)), {"ok": True})[1]
    _bp.load_subs = lambda: []
    os.environ.pop("BOARD_NO_PUSH", None)
    _m = {"id": "abc123def456", "name": "MY_KEY", "project": "demo", "expires": time.time() + 600}
    _r = bs.send_push(_m)
    check("a secret with no push subscribers goes to Telegram instead", _r.get("ok") is True and _r.get("via") == "telegram", _r)
    _t = json.dumps(_sent)
    check("…it names the secret and says where to reveal it, with no value and no token", "MY_KEY" in _t and "Secrets" in _t and "faketoken" not in _t and len(_sent) == 1, _t)
    _bn.tg_post = lambda *a, **k: {"ok": False, "description": "boom"}
    _r = bs.send_push(_m)
    check("…a Telegram failure is a receipt with both reasons, not an exception", _r.get("ok") is False and "no phone" in _r.get("err", "") and "telegram" in _r.get("err", ""), _r)
    os.environ["BOARD_NO_PUSH"] = "1"
    check("…BOARD_NO_PUSH still means nothing is sent", bs.send_push(_m).get("ok") is False and len(_sent) == 1)
finally:
    _bn.telegram_config, _bn.tg_post, _bp.load_subs = _save
    os.environ["BOARD_NO_PUSH"] = "1"

print("OK: secrets" if not fails else f"FAIL: secrets ({fails} failed)")
sys.exit(1 if fails else 0)
