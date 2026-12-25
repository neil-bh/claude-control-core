#!/usr/bin/env python3
"""Auth core (server/bin/board_auth.py; 0.75.0, phase 1). Throwaway config and state dirs only (BOARD_CONFIG_DIR,
BOARD_AUTH_DIR); the real ~/.config/claude-board and ~/.local/state/claude-board are never touched.
Proves: token signing, tamper, revoke; TOTP against the RFC 6238 vectors, +-1 step, replay; rate limit; recovery codes
single use; approval single use and expiry; step-up 15 minutes; decide() rules; file modes 600; no value in the audit log
or the CLI output; auth off changes nothing (observe is a no-op, the flag defaults to off)."""
import os
import shutil
import stat
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
BIN = os.path.join(HERE, "..", "server", "bin")
sys.path.insert(0, BIN)
work = tempfile.mkdtemp(prefix="board-auth-")
CFG = os.path.join(work, "config")
ST = os.path.join(work, "state")
os.environ["BOARD_CONFIG_DIR"] = CFG
os.environ["BOARD_AUTH_DIR"] = ST
os.environ.pop("BOARD_AUTH", None)
os.environ["BOARD_NO_PUSH"] = "1"  # no notice from these tests may ever reach a real Telegram chat
import board_auth as A  # noqa: E402

fails = 0


def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1


def reset_state():
    for d in (CFG, ST):
        shutil.rmtree(d, ignore_errors=True)
    A.LIMITER.fails.clear()
    A.GLOBAL.fails.clear()
    A.STRIKES.fails.clear()
    A._SEEN.clear()
    A._MODE["good"] = None


def cli(*args):
    return subprocess.run([sys.executable, os.path.join(BIN, "claude-control"), "auth", *args],
                          capture_output=True, text=True, env=dict(os.environ))


try:
    # --- the flag
    check("auth defaults to off", A.mode() == "off")
    os.environ["BOARD_AUTH"] = "banana"
    check("an unknown flag value is off", A.mode() == "off")
    os.environ["BOARD_AUTH"] = "observe"
    check("observe is read", A.mode() == "observe")
    del os.environ["BOARD_AUTH"]
    A.set_mode("on")
    check("the flag is read from board.json", A.mode() == "on")
    A.set_mode("off")
    reset_state()

    # --- tokens
    did, tok = A.create_device("laptop", now=1000)
    d = A.verify_token(tok, now=1100)
    check("a good token verifies", bool(d) and d["id"] == did and d["name"] == "laptop")
    check("last seen is updated", A.list_devices()[0]["last_seen"] == 1100)
    check("the token secret is not stored", tok.split(".")[1] not in open(os.path.join(ST, "devices.json")).read())
    i, s, g = tok.split(".")
    check("a tampered signature fails", A.verify_token(f"{i}.{s}.{'0' * len(g)}") is None)
    check("a tampered secret fails", A.verify_token(f"{i}.{s}x.{g}") is None)
    check("a tampered id fails", A.verify_token(f"dxxxxxxxxxxxx.{s}.{g}") is None)
    check("garbage fails", A.verify_token("nope") is None and A.verify_token("") is None and A.verify_token(None) is None)
    k = A._key()
    os.remove(os.path.join(CFG, "auth.key"))
    check("a token signed with another key fails", A.verify_token(tok) is None)
    with open(os.path.join(CFG, "auth.key"), "wb") as f:
        f.write(k)
    check("restoring the key restores it", A.verify_token(tok) is not None)
    check("revoke works", A.revoke(did) and A.verify_token(tok) is None)
    check("revoking an unknown id is false", not A.revoke("dnope"))
    d2, t2 = A.create_device("phone")
    A.revoke_all()
    check("revoke_all kills every device", A.verify_token(t2) is None)

    # --- RFC 6238 vectors (SHA1, secret "12345678901234567890", 8 digits) and our 6-digit form
    sec = b"12345678901234567890"
    vec = {59: "94287082", 1111111109: "07081804", 1111111111: "14050471", 1234567890: "89005924",
           2000000000: "69279037", 20000000000: "65353130"}
    check("RFC 6238 test vectors", all(A.totp(sec, t, digits=8) == v for t, v in vec.items()))
    check("six-digit code is the last six", A.totp(sec, 59) == "287082")
    check("RFC 4226 vector", A.hotp(sec, 0) == "755224" and A.hotp(sec, 9) == "520489")

    # --- enrolment, +-1 step, replay
    reset_state()
    b32, uri = A.totp_begin()
    raw = A._b32(b32)
    t0 = 1_700_000_010
    check("enrolment URI names the app", uri.startswith("otpauth://totp/") and "secret=" in uri and "Claude" in uri)
    check("not enrolled before a confirm", not A.totp_enrolled())
    check("a wrong confirm fails", not A.totp_confirm("000000", t0))
    A.LIMITER.fails.clear()
    check("confirm with a right code enrols", A.totp_confirm(A.totp(raw, t0), t0) and A.totp_enrolled())
    check("replay of the same code fails", not A.totp_verify(A.totp(raw, t0), t0 + 1))
    check("next step code passes", A.totp_verify(A.totp(raw, t0 + 30), t0 + 30))
    check("an older step code fails (replay guard)", not A.totp_verify(A.totp(raw, t0), t0 + 30))
    check("a +1 step code is accepted", A.totp_verify(A.totp(raw, t0 + 90), t0 + 60))
    check("a +2 step code is refused", not A.totp_verify(A.totp(raw, t0 + 180), t0 + 90))
    check("a -1 step code is accepted when newer than the last", A.totp_verify(A.totp(raw, t0 + 150), t0 + 180))
    check("non-numeric and short codes refused", not A.totp_verify("abcdef", t0 + 300) and not A.totp_verify("12345", t0 + 300))

    # --- rate limit
    reset_state()
    A.totp_begin()
    st = A._totp_state()
    st["secret"], st["last"] = st.pop("pending"), -1
    A._save(os.path.join(ST, "totp.json"), st)
    raw = A._b32(st["secret"])
    now = 5_000_000
    for i in range(5):
        A.totp_verify("000000", now + i)
    check("five wrong codes lock the next attempt", A.LIMITER.blocked(A._k("totp", "-"), now + 6))
    check("even a right code is refused while locked", not A.totp_verify(A.totp(raw, now + 6), now + 6))
    check("the lock ages out", A.totp_verify(A.totp(raw, now + 400), now + 400))
    rl = A.RateLimiter(2, 10)
    rl.fail("x", 0)
    rl.fail("x", 1)
    check("limiter blocks then frees", rl.blocked("x", 2) and not rl.blocked("x", 20))

    # --- recovery codes
    reset_state()
    codes = A.recovery_generate()
    rtext = open(os.path.join(ST, "recovery.json")).read()
    check("ten recovery codes", len(codes) == 10 and A.recovery_left() == 10)
    check("codes are not stored in clear", all(c not in rtext for c in codes))
    check("a recovery code works once", A.recovery_use(codes[0]) and not A.recovery_use(codes[0]) and A.recovery_left() == 9)
    check("a wrong recovery code fails", not A.recovery_use("AAAAA-AAAAA"))

    # --- approval flow
    reset_state()
    rid, code, exp = A.create_request("tablet", now=100)
    check("code is short and plain", len(code) == 8 and all(c in A.CODE_ALPHABET for c in code))
    check("claim before approval gives nothing", A.claim(rid, now=101) is None)
    check("a wrong code is refused", not A.approve("ZZZZZZZZ", now=102))
    check("the right code approves", A.approve(code.lower(), now=103))
    check("the code is single use", not A.approve(code, now=104))
    got = A.claim(rid, now=105)
    check("the device claims its token once", bool(got) and A.verify_token(got[1]) is not None and A.claim(rid, now=106) is None)
    rid, code, exp = A.create_request("late", now=1000)
    check("an expired request cannot be approved", not A.approve(code, now=1000 + A.REQUEST_SECS + 1))
    rid, code, exp = A.create_request("late2", now=5000)
    A.approve(code, now=5001)
    check("an expired approved request cannot be claimed", A.claim(rid, now=5000 + A.REQUEST_SECS + 1) is None)
    A.LIMITER.fails.clear()
    for i in range(5):
        A.approve("BADBADBA", now=9000 + i)
    rid, code, exp = A.create_request("x", now=9005)
    check("approval attempts are rate limited", not A.approve(code, now=9006))

    # --- step-up
    reset_state()
    b32, _ = A.totp_begin()
    raw = A._b32(b32)
    n = 7_000_000
    A.totp_confirm(A.totp(raw, n), n)
    did, tok = A.create_device("pc", now=n)
    check("no step-up at first", not A.stepup_valid(did, n))
    check("a wrong code gives none", not A.stepup(did, "111111", n + 1))
    check("a right code grants it", A.stepup(did, A.totp(raw, n + 30), n + 30))
    check("valid just inside 15 minutes", A.stepup_valid(did, n + 30 + A.STEPUP_SECS - 1))
    check("expired after 15 minutes", not A.stepup_valid(did, n + 30 + A.STEPUP_SECS + 1))
    check("default length is 900 for a device that never chose", A.stepup_len(did) == 900 and A.STEPUP_SECS == 900)
    check("only the five choices are accepted", all(A.set_stepup_len(did, v) for v in (300, 900, 3600, 14400, 43200)))
    check("anything else is rejected and changes nothing", not any(A.set_stepup_len(did, v) for v in (0, -1, 60, 1000, 86400, "3600", None, True, 3600.0)) and A.stepup_len(did) == 43200)
    A.set_stepup_len(did, 3600)
    A.stepup(did, A.totp(raw, n + 60), n + 60)
    check("the grant uses the device's own length (1 h: valid at 59 min, gone at 61)", A.stepup_valid(did, n + 60 + 3599) and not A.stepup_valid(did, n + 60 + 3601))
    check("one device's length does not touch another's", (lambda o: A.stepup_len(o) == 900)(A.create_device("other", now=n)[0]))
    dv = A._devices(); dv[did]["stepup_secs"] = 10 ** 9; A._save_devices(dv)
    check("a tampered stored value falls back to 15 minutes", A.stepup_len(did) == 900)
    dv = A._devices(); dv[did]["stepup_secs"] = 43200; A._save_devices(dv)
    check("the 12 h maximum is honoured and is the ceiling", A.stepup_len(did) == 43200 <= A.STEPUP_MAX)
    check("stepup-length is audited with the seconds and no secret", '"stepup-length"' in open(A._path(A.state_dir(), "audit.log")).read())
    A.set_stepup_len(did, 900)
    A.stepup(did, A.totp(raw, n + 90), n + 90)
    A.revoke(did)
    check("revoking drops the step-up", not A.stepup_valid(did, n + 61))

    # --- idle-based window (0.80.6): activity slides it, the 12 h ceiling and expiry hold
    A.revoke(did)
    d2, _t = A.create_device("slide", now=n)
    A.set_stepup_len(d2, 900)
    g = n + 200
    A.stepup(d2, A.totp(raw, g), g)
    check("slide: the grant is stamped for the ceiling", A._devices()[d2].get("stepup_granted") == g)
    check("slide: a touch at +10 min moves the end to +25 min", A.stepup_touch(d2, g + 600) == 900 and A.stepup_valid(d2, g + 600 + 899) and not A.stepup_valid(d2, g + 600 + 901))
    check("slide: the in-memory view is exact (status end)", A._eff_until(dict(A._devices()[d2], id=d2)) == g + 600 + 900)
    w0 = A._devices()[d2]["stepup_until"]
    A.stepup_touch(d2, g + 605)
    check("slide: a second touch 5 s later does not write the disk (throttled)", A._devices()[d2]["stepup_until"] == w0 and A.stepup_valid(d2, g + 605 + 899))
    A.stepup_touch(d2, g + 700)
    check("slide: a touch 20 s+ after the last write does", A._devices()[d2]["stepup_until"] == g + 700 + 900)
    check("slide: no extension once expired, and it stays expired", A.stepup_touch(d2, g + 700 + 901) == 0 and not A.stepup_valid(d2, g + 700 + 902))
    d3, _t = A.create_device("never", now=n)
    check("slide: activity never creates a step-up", A.stepup_touch(d3, n + 5) == 0 and not A.stepup_valid(d3, n + 6))
    A.set_stepup_len(d2, 43200)
    g2 = n + 100_000
    A.stepup(d2, A.totp(raw, g2), g2)
    t = g2
    for _i in range(30):  # a person active for 15 h: a touch every 30 minutes
        t += 1800
        A.stepup_touch(d2, t)
    check("slide: the ceiling is 12 h after the grant", A._eff_until(dict(A._devices()[d2], id=d2)) == g2 + A.STEPUP_MAX and A.stepup_touch(d2, g2 + A.STEPUP_MAX - 1) >= 0)
    check("slide: past the ceiling it has lapsed whatever the activity", not A.stepup_valid(d2, g2 + A.STEPUP_MAX + 1) and A.stepup_touch(d2, g2 + A.STEPUP_MAX + 1) == 0)
    A.set_stepup_len(d2, 900)
    g3 = n + 200_000
    A.stepup(d2, A.totp(raw, g3), g3)
    A.stepup_touch(d2, g3 + 100)
    A.revoke(d2)
    check("slide: revoking drops a slid step-up (the in-memory view cannot revive it)", not A.stepup_valid(d2, g3 + 101) and A.stepup_touch(d2, g3 + 101) == 0)

    # --- decide() table
    def F(**k):
        return dict({"klass": "read", "local": False, "owner": True, "device": True, "stepup": False}, **k)
    table = [
        (F(klass="public", owner=False, device=False), "allow"),
        (F(klass="sensitive", local=True, owner=False, device=False), "allow"),
        (F(klass="read", owner=False, device=False), "deny"),  # 0.111.0: visitors read nothing
        (F(klass="owner", owner=False, device=False), "deny"),
        (F(klass="sensitive", owner=False), "deny"),
        (F(klass="enrol", device=False), "allow"),
        (F(klass="read", device=False), "allow"),  # the owner reads the Overview on Tailscale identity alone (0.77.0)
        (F(klass="owner", device=False), "deny"),
        (F(klass="read"), "allow"),
        (F(klass="owner"), "allow"),
        (F(klass="sensitive"), "stepup"),
        (F(klass="sensitive", stepup=True), "allow"),
        (F(klass="nonsense"), "deny"),
    ]
    for f, want in table:
        got = A.decide(f)
        check(f"decide {f['klass']} owner={f['owner']} dev={f['device']} step={f['stepup']} local={f['local']} -> {want}", got == want, got)
    C = A.classify
    check("classify: terminal, Secrets, End, install are sensitive",
          all(C(m, p) == "sensitive" for m, p in [("GET", "/term/"), ("POST", "/api/control/secrets/reveal"),
                                                   ("POST", "/api/control/end"), ("POST", "/api/control/apps/install")]))
    check("classify: overview reads are read, files are owner",
          C("GET", "/") == "read" and C("GET", "/api/state") == "read" and C("GET", "/files/") == "owner")

    # --- observe: no-op off, logs on, never raises
    class H:  # a stand-in handler
        path = "/api/control/end"
        client_address = ("127.0.0.1", 1)
        headers = {"Tailscale-User-Login": "nell@x"}

    class Bad:
        path = None
        headers = None

    os.environ["BOARD_OWNER_LOGIN"] = "nell@x"
    reset_state()
    A.observe(H(), "POST")
    check("observe with auth off writes nothing and creates nothing", not os.path.exists(ST) and not os.path.exists(CFG))
    os.environ["BOARD_AUTH"] = "observe"
    A.observe(H(), "POST")
    log = A.audit_tail()
    check("observe logs what it would deny", any(e["event"] == "would-deny" for e in log), str(log))
    A.observe(Bad(), "GET")
    check("observe never raises", True)
    del os.environ["BOARD_AUTH"]

    # --- local token, modes, no secrets in logs or CLI output
    reset_state()
    p = A.local_token()
    with open(p) as f:
        val = f.read().strip()
    check("the local token verifies", A.verify_local(val) and not A.verify_local("wrong") and not A.verify_local(None))
    did, tok = A.create_device("dev")
    b32, _ = A.totp_begin()
    codes = A.recovery_generate()
    A.create_request("r")
    out = os.path.join(work, "codes.txt")
    res = cli("reset", "--out", out)
    with open(out) as f:
        written = f.read().split()
    check("reset exits 0 and writes ten codes", res.returncode == 0 and len(written) == 10, res.stderr)
    check("reset never prints a code", not any(c in res.stdout + res.stderr for c in written))
    check("reset revoked devices and cleared TOTP", A.verify_token(tok) is None and not A.totp_enrolled())
    res2 = cli("status")
    check("status prints counts", res2.returncode == 0 and "auth: off" in res2.stdout and "recovery codes left: 10" in res2.stdout, res2.stdout)
    d3, t3 = A.create_device("again")
    res3 = cli("devices")
    check("devices lists ids and never tokens", d3 in res3.stdout and t3 not in res3.stdout and t3.split(".")[1] not in res3.stdout)
    res4 = cli("revoke", d3)
    check("revoke by id via the CLI", res4.returncode == 0 and A.verify_token(t3) is None)
    check("revoke of an unknown id exits 1", cli("revoke", "dnope").returncode == 1)
    with open(os.path.join(ST, "audit.log")) as f:
        audit_text = f.read()
    leaks = [tok, t3, val, b32] + codes + written
    check("the audit log holds no token, secret or code", not any(x in audit_text for x in leaks))
    check("the audit log has the events", all(e in audit_text for e in ("device-enrolled", "device-revoked", "reset")))
    bad = []
    for root in (CFG, ST):
        for dp, dn, fn in os.walk(root):
            for f in fn:
                if stat.S_IMODE(os.stat(os.path.join(dp, f)).st_mode) != 0o600:
                    bad.append(f)
    check("every auth file is mode 600", not bad and os.path.isfile(os.path.join(ST, "devices.json")), str(bad))
    check("the codes file is mode 600", stat.S_IMODE(os.stat(out).st_mode) == 0o600)

    # =================================================================== 0.77.0 review fixes (one regression test per finding)
    import contextlib
    import io
    import json
    import threading
    import time

    A.SLOW_SECS = 0  # the global ceiling is tested on its own below
    PY = [sys.executable, "-I", "-c"]

    def totp_setup():
        b32, _ = A.totp_begin()
        st = A._totp_state()
        st["secret"], st["last"] = st.pop("pending"), -1
        A._save(os.path.join(ST, "totp.json"), st)
        return A._b32(b32)

    # --- 1. the limiter counts the attempt atomically, so concurrent requests cannot all slip through
    rl = A.RateLimiter(5, 300)
    got = []
    ths = [threading.Thread(target=lambda: got.append(rl.reserve("k", 100.0))) for _ in range(60)]
    [t.start() for t in ths]
    [t.join() for t in ths]
    check("1: 60 concurrent reserves: exactly 5 pass", got.count(True) == 5 and got.count(False) == 55, str(got.count(True)))
    reset_state()
    totp_setup()
    res = []
    ths = [threading.Thread(target=lambda: res.append(A.totp_check("000000", 5_000_000, "dconc"))) for _ in range(40)]
    [t.start() for t in ths]
    [t.join() for t in ths]
    check("1: 40 concurrent wrong codes: exactly 5 are checked, the rest refused as limited", res.count("bad") == 5 and res.count("limited") == 35, str((res.count("bad"), res.count("limited"))))

    # --- 2. per-device keys: a thief cannot lock the owner out; a success clears only its own device; hammering freezes the thief
    reset_state()
    raw = totp_setup()
    da, ta = A.create_device("owner-phone", now=7_000_000)
    db, tb = A.create_device("thief", now=7_000_000)
    n = 7_000_000
    for i in range(5):
        A.stepup_check(db, "000000", n + i)
    check("2: the thief's device is locked after five wrong codes", A.stepup_check(db, A.totp(raw, n), n + 6) == "limited")
    check("2: the owner's device is NOT locked by the thief's failures", A.stepup_check(da, A.totp(raw, n + 30), n + 30) == "ok")
    check("2: the owner's success did not clear the thief's count", A.LIMITER.blocked(A._k("totp", db), n + 31))
    for i in range(A.FREEZE_AFTER + 2):
        A.limited("totp", db, n + 40 + i)
    check("2: a device that keeps hammering is frozen (revoked)", A.verify_token(tb, now=n + 60) is None)
    check("2: ... while the owner's device still works and can revoke the thief", A.verify_token(ta, now=n + 60) is not None and A.revoke(db, actor="owner-phone") is True)
    A.SLOW_SECS = 0.2
    for i in range(31):
        A.GLOBAL.fail("totp", n + 100)
    t0_ = time.time()
    r_ = A.totp_check(A.totp(raw, n + 100), n + 100, da)
    el = time.time() - t0_
    check("2: past the global ceiling attempts are only slowed (still accepted when right)", r_ == "ok" and el >= 0.18, f"{r_} {el:.2f}")
    A.SLOW_SECS = 0

    # --- 3. bootstrap needs a one-time code minted on this computer
    reset_state()
    check("3: no code minted: a bootstrap attempt is refused", A.bootstrap("laptop", "ABCD-EFGH-JKMN", now=100) == ("none",))
    code = A.bootstrap_mint(now=100)
    check("3: the minted code is 12 plain characters", len(code.replace("-", "")) == 12 and all(c in A.CODE_ALPHABET + "-" for c in code))
    check("3: only a keyed hash is stored", code.replace("-", "") not in open(os.path.join(ST, "bootstrap.json")).read())
    check("3: a wrong code is refused", A.bootstrap("laptop", "ZZZZ-ZZZZ-ZZZZ", now=101) == ("bad",))
    check("3: no device was made by the refusals", not A.list_devices())
    got = A.bootstrap("laptop", code.lower().replace("-", " "), now=102)
    check("3: the right code enrols the first device with recovery codes", got[0] == "ok" and len(got[3]) == 10)
    check("3: the code is one-shot", not os.path.exists(os.path.join(ST, "bootstrap.json")) and A.bootstrap("x", code, now=103) == ("exists",))
    reset_state()
    code = A.bootstrap_mint(now=1000)
    check("3: an expired code is refused", A.bootstrap("l", code, now=1000 + A.BOOT_SECS + 1) == ("none",))
    reset_state()
    code = A.bootstrap_mint(now=2000)
    for i in range(5):
        A.bootstrap("l", "ZZZZ-ZZZZ-ZZZZ", now=2001 + i)
    check("3: five wrong codes rate limit it, even the right code", A.bootstrap("l", code, now=2010) == ("limited",))
    code = A.bootstrap_mint(now=2011)
    check("3: minting a fresh code frees it", A.bootstrap("l", code, now=2012)[0] == "ok")
    r = cli("bootstrap")
    check("3: the CLI refuses to mint with nowhere to put the code (never printed)", r.returncode == 2 and "--out" in r.stderr)
    reset_state()
    bout = os.path.join(work, "boot.txt")
    r = cli("bootstrap", "--out", bout)
    bcode = open(bout).read().strip()
    check("3: the CLI writes the code to a mode-600 file and never prints it",
          r.returncode == 0 and len(bcode) == 14 and stat.S_IMODE(os.stat(bout).st_mode) == 0o600 and bcode not in r.stdout + r.stderr, r.stderr)
    check("3: the code is not in the audit log", bcode not in open(os.path.join(ST, "audit.log")).read() and bcode.replace("-", "") not in open(os.path.join(ST, "audit.log")).read())
    check("3: that CLI code opens the bootstrap", A.bootstrap("l", bcode)[0] == "ok")
    import board_notify
    sent_ = []
    real_send = board_notify.send_text
    board_notify.send_text = lambda text, post=None: sent_.append(text) or {"ok": True}
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = A.cli(["bootstrap", "--telegram"])
    board_notify.send_text = real_send
    tcode = sent_[0].split(": ")[-1] if sent_ else ""
    check("3: --telegram sends the code to the chat, never to stdout or the audit",
          rc == 0 and len(tcode) == 14 and tcode not in buf.getvalue() and tcode not in open(os.path.join(ST, "audit.log")).read(), buf.getvalue())
    r = cli("bootstrap", "--telegram")  # BOARD_NO_PUSH is set: nothing is sent, and it must fail cleanly
    check("3: a failed Telegram send exits 1 and prints no code", r.returncode == 1 and "Telegram" in r.stderr and not tcode in r.stdout + r.stderr)

    # --- 4. the cross-process lock: no lost update between processes, a CLI revoke cannot be undone
    reset_state()
    prog = ("import sys; sys.path.insert(0, %r); import board_auth as A\n"
            "for i in range(15): A.create_device('p', now=1.0 + i)\n") % BIN
    procs = [subprocess.Popen(PY + [prog], env=dict(os.environ)) for _ in range(4)]
    [pr.wait() for pr in procs]
    check("4: four processes each enrolling 15 devices lose none (60 in devices.json)", len(A.list_devices()) == 60, str(len(A.list_devices())))
    holder = subprocess.Popen(PY + [("import sys,time; sys.path.insert(0, %r); import board_auth as A\n"
                                     "with A._txn():\n print('held', flush=True); time.sleep(1.2)\n") % BIN],
                              env=dict(os.environ), stdout=subprocess.PIPE, text=True)
    holder.stdout.readline()
    t0_ = time.time()
    A.revoke("dnone")
    waited = time.time() - t0_
    holder.wait()
    check("4: a write blocks while another process holds the lock", waited >= 0.8, f"{waited:.2f}")
    reset_state()
    d1, tk1 = A.create_device("stale", now=10)
    stop = []

    def churn():  # the board's last_seen write, over and over, with the CLI revoking in between
        i = 0
        while not stop:
            i += 1
            A.verify_token(tk1, now=1e9 + i * 100)

    th = threading.Thread(target=churn)
    th.start()
    r = cli("revoke", d1)
    stop.append(1)
    th.join()
    check("4: a CLI revoke is never undone by a last_seen write", r.returncode == 0 and A._devices()[d1]["revoked"] is True and A.verify_token(tk1) is None)

    # --- 5. a broken flag file: not an object, bad JSON, unreadable; fail closed when it was on; `mode off` repairs it
    reset_state()
    A.set_mode("on")
    bj = os.path.join(CFG, "board.json")
    open(bj, "w").write("[1, 2]")
    check("5: valid JSON that is not an object does not crash, and fails closed (still on)", A.mode() == "on")
    open(bj, "w").write('{"auth": "on"')
    check("5: a JSON syntax error does not turn on into off", A.mode() == "on")
    open(bj, "w").write('{"auth": "onn"}')
    check("5: an unknown value in the file fails closed too", A.mode() == "on")
    A._MODE["good"] = None  # a restarted board: the last good mode comes from the small state file
    check("5: ... and after a restart (memory empty) the state file still says on", A.mode() == "on" and os.path.isfile(os.path.join(ST, "mode-last.json")))
    check("5: the fail-closed is audited", any(e["event"] == "mode-fail-closed" for e in A.audit_tail(50)))
    r = cli("mode", "off")
    check("5: `mode off` repairs a garbage flag file", r.returncode == 0 and A.mode() == "off" and isinstance(json.load(open(bj)), dict), r.stderr)
    open(bj, "w").write("[]")
    check("5: when it was last off, a broken file stays off (and does not crash)", A.mode() == "off")
    r = cli("mode", "off")
    check("5: and `mode off` repairs that too", r.returncode == 0 and json.load(open(bj)) == {"auth": "off"})

    # --- 7. the confirm code cannot be replayed (the matched counter is stored, not the current one)
    reset_state()
    b32, _ = A.totp_begin()
    raw = A._b32(b32)
    n = 8_000_010
    check("7: confirm with a +1 step code", A.totp_confirm(A.totp(raw, n + 30), n))
    check("7: the stored counter is the one that matched", A._totp_state()["last"] == (n + 30) // 30)
    check("7: replaying that very code at step-up is refused", not A.totp_verify(A.totp(raw, n + 30), n))

    # --- 8. pending requests: a global flood cannot block everyone; the cap is atomic; reset clears; the CLI lists and clears
    reset_state()
    T = time.time()
    out_ = []
    ths = [threading.Thread(target=lambda: out_.append(A.create_request("flood", now=T, caller="anon", cap=A.CAP_ANON))) for _ in range(40)]
    [t.start() for t in ths]
    [t.join() for t in ths]
    check("8: 40 racing anonymous requests: exactly the cap (10) are made", sum(1 for x in out_ if x) == A.CAP_ANON, str(sum(1 for x in out_ if x)))
    check("8: a flooded anonymous bucket does not block an enrolled device's request", A.create_request("mine", now=T, caller="dev:dabc", cap=A.CAP_DEVICE) is not None)
    r = cli("requests")
    check("8: `auth requests` shows counts only", r.returncode == 0 and "11 waiting" in r.stdout, r.stdout)
    r = cli("requests", "--clear")
    check("8: `auth requests --clear` empties it", r.returncode == 0 and A.requests_summary()[0] == 0 and "11" in r.stdout, r.stdout)
    A.create_request("x", now=time.time())
    cli("reset", "--out", os.path.join(work, "c2.txt"))
    check("8: reset clears requests.json", A._load(os.path.join(ST, "requests.json"), None) == {})

    # --- 9. the audit log: noisy lines once per key per minute; rotation at a size cap, mode 600
    reset_state()
    for i in range(30):
        A.audit("denied", action="GET owner", outcome="deny")
        A.audit("would-deny", device="d1", action="GET owner")
    A.audit("denied", action="POST sensitive", outcome="stepup")
    txt = open(os.path.join(ST, "audit.log")).read()
    check("9: 30 identical denied lines in a minute are one line (a different key is its own)", txt.count('"event": "denied"') == 2 and txt.count('"event": "would-deny"') == 1, txt)
    reset_state()
    old_max = A.AUDIT_MAX
    A.AUDIT_MAX = 1500
    for i in range(120):
        A.audit("device-enrolled", device=f"d{i:04d}", name="x" * 40)
    A.AUDIT_MAX = old_max
    gens = sorted(f for f in os.listdir(ST) if f.startswith("audit.log"))
    check("9: the audit log rotates and keeps a few generations", gens == ["audit.log"] + [f"audit.log.{i}" for i in range(1, A.AUDIT_KEEP + 1)], str(gens))
    check("9: every generation is mode 600", all(stat.S_IMODE(os.stat(os.path.join(ST, f)).st_mode) == 0o600 for f in gens))
    check("9: the current file is under the cap", os.path.getsize(os.path.join(ST, "audit.log")) < 1500 + 400)
    reset_state()

    # --- auth off changes nothing: the board's handler only calls observe(), which is a no-op while off
    with open(os.path.join(BIN, "board")) as f:
        src = f.read()
    check("the board only calls observe (never decide) in its handler", "board_auth.observe(self" in src and "board_auth.decide" not in src)
finally:
    shutil.rmtree(work, ignore_errors=True)

print("OK" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
