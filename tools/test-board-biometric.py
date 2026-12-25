#!/usr/bin/env python3
"""Fingerprint step-up (server/bin/board_auth.py, "fingerprint step-up"; docs/plans/2026-11-21-fingerprint.md).
Throwaway config and state dirs only (BOARD_CONFIG_DIR, BOARD_AUTH_DIR). No board is started: the real handle_http() is driven
with a fake request object, so the route table, class checks, step-up facts, rate limits and replies are the production ones.
The phone's P-256 key is made here with `cryptography` and signs exactly what the Android app signs.
Proves: enrol -> challenge -> sign -> verify grants the same step-up as a code (its own length, idle sliding); replayed,
expired, other-device and mismatched nonces are refused; a bad signature or a signature over a different message is refused
and counted (5 bad then locked, then the device freezes); enrol needs a step-up and an enrolled authenticator; a revoked
device is refused and its key dropped; a replaced key invalidates the old one; the key never appears in a list, a log or the
audit trail; every new route has an explicit class."""
import base64
import io
import json
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.realpath(__file__))
BIN = os.path.join(HERE, "..", "server", "bin")
sys.path.insert(0, BIN)
work = tempfile.mkdtemp(prefix="board-bio-")
os.environ.update(BOARD_CONFIG_DIR=os.path.join(work, "config"), BOARD_AUTH_DIR=os.path.join(work, "state"),
                  BOARD_OWNER_LOGIN="owner@test", BOARD_NO_PUSH="1")
os.environ.pop("BOARD_AUTH", None)
import board_auth as A  # noqa: E402
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402

A.SLOW_SECS = 0  # the global ceiling's delay is not under test here
sent = []  # every Telegram notice the board would send (the sender is replaced: nothing leaves the machine)
A.TEXT_SENDER = lambda text: sent.append(text) or True


def wait_sent(n, secs=3.0):
    end = time.time() + secs
    while len(sent) < n and time.time() < end:
        time.sleep(0.02)
fails = 0


def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1


def b64u(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def unb64u(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


class Req:
    """Just enough of a BaseHTTPRequestHandler for handle_http()."""

    def __init__(self, path, token=None, body=None, owner=True, method="POST"):
        self.path, self.client_address, self.close_connection = path, ("127.0.0.1", 1), False
        raw = json.dumps(body if body is not None else {}).encode() if method == "POST" else b""
        self.headers = {"X-Board": "1", "Host": "x"}
        if owner:
            self.headers["Tailscale-User-Login"] = "owner@test"
        if token:
            self.headers["X-Board-Device"] = token
        self.headers["Content-Length"] = str(len(raw))
        self.headers = type("H", (dict,), {"get": lambda s, k, d=None: dict.get(s, k, d)})(self.headers)
        self.rfile, self.wfile, self.status, self.out = io.BytesIO(raw), io.BytesIO(), None, {}

    def send_response(self, c):
        self.status = c

    def send_header(self, k, v):
        pass

    def end_headers(self):
        pass


def call(path, token=None, body=None, **kw):
    h = Req(path, token, body, **kw)
    A.handle_http(h, kw.get("method", "POST"))
    raw = h.wfile.getvalue()
    return h.status, (json.loads(raw) if raw else {})


def reset():
    shutil.rmtree(os.environ["BOARD_AUTH_DIR"], ignore_errors=True)
    for lim in (A.LIMITER, A.GLOBAL, A.STRIKES, A.CHALLENGES, A.ENROLS, A.KEEPALIVE):
        lim.fails.clear()
    A._BIO_NONCE.clear()
    A._SEEN.clear()


def enrol_totp():
    b32, _uri = A.totp_begin()
    raw = base64.b32decode(b32 + "=" * (-len(b32) % 8))
    assert A.totp_confirm(A.totp(raw, time.time()))
    return raw


def new_phone(name="Pixel"):
    did, tok = A.create_device(name)
    key = ec.generate_private_key(ec.SECP256R1())
    pub = b64u(key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo))
    return did, tok, key, pub


def sign(key, did, nonce_b64):
    return b64u(key.sign(A.BIO_PREFIX + did.encode() + b"|" + unb64u(nonce_b64), ec.ECDSA(hashes.SHA256())))


def with_stepup(did):
    assert A._grant(did, time.time())


def enrolled_phone(name="Pixel"):
    if not A.totp_enrolled():
        enrol_totp()
    did, tok, key, pub = new_phone(name)
    with_stepup(did)
    s, o = call("/api/auth/biometric/enrol", tok, {"pub": pub})
    assert s == 200, (s, o)
    return did, tok, key, pub


def lapse(did):
    devs = A._devices()
    devs[did]["stepup_until"] = 0
    A._save_devices(devs)
    A._SLIDE.pop(did, None)


try:
    # ---- the route table
    C = A.classify
    check("challenge and verify are owner routes (a device token, no step-up: it is how one is earned)",
          C("POST", "/api/auth/biometric/challenge") == "owner" and C("POST", "/api/auth/biometric/verify") == "owner")
    check("enrol and remove are sensitive (device token AND a step-up)",
          C("POST", "/api/auth/biometric/enrol") == "sensitive" and C("POST", "/api/auth/biometric/remove") == "sensitive")
    check("all four are explicit rules, not the catch-all",
          all(A.explicit(f"/api/auth/biometric/{n}") for n in ("challenge", "verify", "enrol", "remove")))
    check("every one has a handler", all(("POST", f"/api/auth/biometric/{n}") in A.HTTP_ROUTES for n in ("challenge", "verify", "enrol", "remove")))

    # ---- enrolment needs proof of presence and an authenticator
    reset()
    did, tok, key, pub = new_phone()
    s, o = call("/api/auth/biometric/enrol", tok, {"pub": pub})
    check("enrol with no step-up -> 403 stepup_required", s == 403 and o.get("error") == "stepup_required", f"{s} {o}")
    check("... and nothing was stored", not A._devices()[did].get("bio_pub"))
    with_stepup(did)
    s, o = call("/api/auth/biometric/enrol", tok, {"pub": pub})
    check("enrol with a step-up but no authenticator enrolled -> 403 totp_required", s == 403 and o.get("error") == "totp_required", f"{s} {o}")
    enrol_totp()
    s, o = call("/api/auth/biometric/enrol", None, {"pub": pub})
    check("enrol with no device token -> 401", s == 401, f"{s} {o}")
    s, o = call("/api/auth/biometric/enrol", tok, {"pub": pub}, owner=False)
    check("a caller who is not the owner is refused (403 not_owner)", s == 403 and o.get("error") == "not_owner")
    for bad in ("", "AAAA", b64u(b"x" * 91), "!!!"):
        s, o = call("/api/auth/biometric/enrol", tok, {"pub": bad})
        check(f"a malformed key is refused ({bad[:6]!r})", s == 400 and o.get("error") == "bad_key", f"{s} {o}")
    other = ec.generate_private_key(ec.SECP384R1()).public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    s, o = call("/api/auth/biometric/enrol", tok, {"pub": b64u(other)})
    check("a key on another curve (P-384) is refused: only P-256", s == 400 and o.get("error") == "bad_key")
    s, o = call("/api/auth/biometric/enrol", tok, {"pub": pub})
    check("the enrol attempts are rate limited per device (5 in 5 minutes)", s == 429 and o.get("error") == "rate_limited", f"{s} {o}")
    A.ENROLS.fails.clear()
    s, o = call("/api/auth/biometric/enrol", tok, {"pub": pub})
    check("enrol with a step-up and an authenticator -> 200", s == 200 and o.get("ok"), f"{s} {o}")
    check("the key is stored on THAT device's record only", A._devices()[did].get("bio_pub") and A._devices()[did].get("bio_at"))
    did2, tok2, _k2, _p2 = new_phone("Laptop")
    check("another device has no key", not A._devices()[did2].get("bio_pub") and not A.bio_enrolled(did2))
    check("the key is not shown by list_devices or the token check (only the fact)",
          all("bio_pub" not in d for d in A.list_devices()) and A.list_devices()[0]["bio"] is True and "bio_pub" not in A.verify_token(tok))
    s, o = call("/api/auth/status", tok, method="GET", body=None)
    check("status says this device has a fingerprint key", s == 200 and o.get("bio") is True, f"{s} {o}")
    s, o = call("/api/auth/status", tok2, method="GET", body=None)
    check("... and the other device does not", s == 200 and o.get("bio") is False)

    # ---- the happy path
    lapse(did)
    check("no step-up before", not A.stepup_valid(did))
    s, o = call("/api/auth/biometric/challenge", tok, {})
    check("challenge works WITHOUT a step-up (device token only) and gives a 32-byte nonce", s == 200 and len(unb64u(o["nonce"])) == 32 and o["device"] == did and o["secs"] == 60, f"{s} {o}")
    nonce = o["nonce"]
    sig = sign(key, did, nonce)
    s, o = call("/api/auth/biometric/verify", tok, {"nonce": nonce, "sig": sig})
    check("a good signature -> 200 and the step-up is granted", s == 200 and o.get("ok") and A.stepup_valid(did), f"{s} {o}")
    check("the grant is the same as a code's: the device's own length", abs((A._devices()[did]["stepup_until"] - time.time()) - A.stepup_len(did)) < 5)
    A.set_stepup_len(did, 3600)
    lapse(did)
    s, o = call("/api/auth/biometric/challenge", tok, {})
    s, o = call("/api/auth/biometric/verify", tok, {"nonce": o["nonce"], "sig": sign(key, did, o["nonce"])})
    check("a longer per-device length applies (1 h)", s == 200 and 3500 < A._devices()[did]["stepup_until"] - time.time() <= 3600)
    d = A._devices()[did]
    t0 = time.time()
    left = A.stepup_touch(did, t0 + 1800)
    check("the idle window slides after a fingerprint grant (same _grant)", left >= 3590 and d.get("stepup_granted"), str(left))
    check("the ceiling still bounds it (12 h after the grant)", A.stepup_touch(did, t0 + 13 * 3600) == 0)
    check("a fingerprint-granted step-up opens a sensitive route (Devices: 200)", call("/api/auth/devices", tok, method="GET")[0] == 200)

    # ---- replay, expiry, mismatch
    reset()
    did, tok, key, pub = enrolled_phone()
    lapse(did)
    _s, o = call("/api/auth/biometric/challenge", tok, {})
    nonce = o["nonce"]
    sig = sign(key, did, nonce)
    check("first use of the nonce is fine", call("/api/auth/biometric/verify", tok, {"nonce": nonce, "sig": sig})[0] == 200)
    lapse(did)
    s, o = call("/api/auth/biometric/verify", tok, {"nonce": nonce, "sig": sig})
    check("the SAME nonce and signature again (replay) is refused, generically", s == 400 and o == {"ok": False, "error": "bad_request"} and not A.stepup_valid(did), f"{s} {o}")
    _s, o = call("/api/auth/biometric/challenge", tok, {})
    n2 = o["nonce"]
    s, o = call("/api/auth/biometric/verify", tok, {"nonce": n2, "sig": ""})
    check("a bad try burns the nonce: the right signature after it is refused too", s == 400 and call("/api/auth/biometric/verify", tok, {"nonce": n2, "sig": sign(key, did, n2)})[0] == 400)
    # expiry
    reset()
    did, tok, key, pub = enrolled_phone()
    lapse(did)
    n, _secs = A.bio_challenge(did, 1000.0)
    sg = sign(key, did, b64u(n))
    check("an expired nonce (61 s old) is refused", A.bio_check(did, b64u(n), sg, 1061.0) == "bad" and not A.stepup_valid(did))
    n, _secs = A.bio_challenge(did, 2000.0)
    check("a nonce at 59 s is still good", A.bio_check(did, b64u(n), sign(key, did, b64u(n)), 2059.0) == "ok")
    # a nonce is bound to its device
    reset()
    didA, tokA, keyA, _p = enrolled_phone("A")
    didB, tokB, keyB, pubB = new_phone("B")
    with_stepup(didB)
    check("B enrols its own key", call("/api/auth/biometric/enrol", tokB, {"pub": pubB})[0] == 200)
    lapse(didA)
    lapse(didB)
    _s, oa = call("/api/auth/biometric/challenge", tokA, {})
    s, o = call("/api/auth/biometric/verify", tokB, {"nonce": oa["nonce"], "sig": sign(keyB, didB, oa["nonce"])})
    check("A's nonce presented by B (B's own valid key) is refused", s == 400 and not A.stepup_valid(didB))
    s, o = call("/api/auth/biometric/verify", tokB, {"nonce": oa["nonce"], "sig": sign(keyA, didA, oa["nonce"])})
    check("... and A's signature sent by B is refused", s == 400 and not A.stepup_valid(didB) and not A.stepup_valid(didA))
    _s, oa = call("/api/auth/biometric/challenge", tokA, {})
    s, o = call("/api/auth/biometric/verify", tokA, {"nonce": oa["nonce"], "sig": sign(keyB, didA, oa["nonce"])})
    check("a signature from another key (B's) on A's nonce is refused", s == 400 and not A.stepup_valid(didA))
    _s, oa = call("/api/auth/biometric/challenge", tokA, {})
    wrong = b64u(keyA.sign(A.BIO_PREFIX + didB.encode() + b"|" + unb64u(oa["nonce"]), ec.ECDSA(hashes.SHA256())))
    check("a signature over a different device id in the message is refused", call("/api/auth/biometric/verify", tokA, {"nonce": oa["nonce"], "sig": wrong})[0] == 400)
    _s, oa = call("/api/auth/biometric/challenge", tokA, {})
    wrong = b64u(keyA.sign(b"cc-stepup-v2|" + didA.encode() + b"|" + unb64u(oa["nonce"]), ec.ECDSA(hashes.SHA256())))
    check("a signature over a different prefix is refused", call("/api/auth/biometric/verify", tokA, {"nonce": oa["nonce"], "sig": wrong})[0] == 400)
    _s, oa = call("/api/auth/biometric/challenge", tokA, {})
    wrong = b64u(keyA.sign(unb64u(oa["nonce"]), ec.ECDSA(hashes.SHA256())))
    check("a signature over the bare nonce is refused", call("/api/auth/biometric/verify", tokA, {"nonce": oa["nonce"], "sig": wrong})[0] == 400)
    _s, oa = call("/api/auth/biometric/challenge", tokA, {})
    wrong = b64u(keyA.sign(A.BIO_PREFIX + didA.encode() + b"|" + os.urandom(32), ec.ECDSA(hashes.SHA256())))
    check("a signature over a different nonce is refused", call("/api/auth/biometric/verify", tokA, {"nonce": oa["nonce"], "sig": wrong})[0] == 400)
    A.LIMITER.fails.clear(), A.CHALLENGES.fails.clear()  # the group above spent A's five tries: start the next check clean
    _s, oa = call("/api/auth/biometric/challenge", tokA, {})
    wrong = b64u(keyA.sign(A.BIO_PREFIX + didA.encode() + b"|" + unb64u(oa["nonce"]), ec.ECDSA(hashes.SHA256())))
    other_nonce = b64u(os.urandom(32))
    check("a good signature with the wrong nonce sent alongside is refused", call("/api/auth/biometric/verify", tokA, {"nonce": other_nonce, "sig": wrong})[0] == 400)
    garbage = []
    for g in ("zz", "A" * 300, "!!", 123, None, []):
        A.LIMITER.fails.clear(), A.CHALLENGES.fails.clear()
        _s, oa = call("/api/auth/biometric/challenge", tokA, {})
        garbage.append(call("/api/auth/biometric/verify", tokA, {"nonce": oa["nonce"], "sig": g})[0])
    check("garbage and oversized values are refused, not crashed on", garbage == [400] * 6, str(garbage))

    # ---- no key, no device, revoked
    reset()
    did, tok, key, pub = new_phone()
    s, o = call("/api/auth/biometric/challenge", tok, {})
    check("challenge for a device with no key -> a plain 400", s == 400 and o.get("error") == "bad_request")
    s, o = call("/api/auth/biometric/verify", tok, {"nonce": b64u(os.urandom(32)), "sig": b64u(os.urandom(70))})
    check("verify for a device with no key -> the same plain 400, and no step-up", s == 400 and o.get("error") == "bad_request" and not A.stepup_valid(did))
    check("challenge with no device token -> 401 (not the owner's open door)", call("/api/auth/biometric/challenge", None, {})[0] == 401)
    check("verify with no device token -> 401", call("/api/auth/biometric/verify", None, {})[0] == 401)
    check("a stranger (not the owner) -> 403", call("/api/auth/biometric/challenge", tok, {}, owner=False)[0] == 403)

    reset()
    did, tok, key, pub = enrolled_phone()
    lapse(did)
    _s, o = call("/api/auth/biometric/challenge", tok, {})
    nonce = o["nonce"]
    sg = sign(key, did, nonce)
    A.revoke(did, actor="test")
    check("revoking the device drops its key", not A._devices()[did].get("bio_pub"))
    s, o = call("/api/auth/biometric/verify", tok, {"nonce": nonce, "sig": sg})
    check("a revoked device's good signature is refused (401: the token is dead)", s == 401 and not A.stepup_valid(did), f"{s} {o}")
    check("... even straight into the core", A.bio_check(did, nonce, sg) in ("bad", "gone") and not A.stepup_valid(did))
    did, tok, key, pub = enrolled_phone()
    A.revoke_all()
    check("... (revoke_all)", all(not d.get("bio_pub") for d in A._devices().values()))

    # ---- replacing, removing
    reset()
    enrol_totp()
    did, tok, key, pub = new_phone()
    with_stepup(did)
    call("/api/auth/biometric/enrol", tok, {"pub": pub})
    new_key = ec.generate_private_key(ec.SECP256R1())
    new_pub = b64u(new_key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo))
    lapse(did)
    s, o = call("/api/auth/biometric/enrol", tok, {"pub": new_pub})
    check("replacing the key needs a step-up too", s == 403 and o.get("error") == "stepup_required")
    with_stepup(did)
    check("replacing with a step-up works", call("/api/auth/biometric/enrol", tok, {"pub": new_pub})[0] == 200)
    lapse(did)
    _s, o = call("/api/auth/biometric/challenge", tok, {})
    check("the OLD key no longer works", call("/api/auth/biometric/verify", tok, {"nonce": o["nonce"], "sig": sign(key, did, o["nonce"])})[0] == 400)
    _s, o = call("/api/auth/biometric/challenge", tok, {})
    check("the new key works", call("/api/auth/biometric/verify", tok, {"nonce": o["nonce"], "sig": sign(new_key, did, o["nonce"])})[0] == 200)
    check("only one key is kept per device", len([k for k in A._devices()[did] if k == "bio_pub"]) == 1)
    check("the step-up the fingerprint just gave does NOT allow turning it off (403: the code is needed)",
          call("/api/auth/biometric/remove", tok, {})[0] == 403 and A.bio_enrolled(did) and A.stepup_valid(did))
    check("... nor replacing the key", call("/api/auth/biometric/enrol", tok, {"pub": pub})[0] == 403 and A._devices()[did]["bio_pub"] != pub)
    with_stepup(did)
    sent.clear()
    s, o = call("/api/auth/biometric/remove", tok, {})
    check("turning it off works right after a code", s == 200 and not A._devices()[did].get("bio_pub"))
    wait_sent(1)
    check("... and a notice went out, naming the device and the time, nothing secret", len(sent) == 1 and "turned off" in sent[0] and "Pixel" in sent[0] and pub not in sent[0], str(sent))
    lapse(did)
    check("turning it off needs a step-up", call("/api/auth/biometric/remove", tok, {})[0] in (403, 404))
    s, o = call("/api/auth/biometric/challenge", tok, {})
    check("after removal no challenge is given", s == 400)

    # ---- enrol, replace and remove need a CODE-earned step-up from the last 5 minutes
    reset()
    enrol_totp()
    did, tok, key, pub = new_phone()
    with_stepup(did)
    sent.clear()
    check("enrol right after a code works", call("/api/auth/biometric/enrol", tok, {"pub": pub})[0] == 200)
    wait_sent(1)
    check("... and a notice went out (turned on)", len(sent) == 1 and "turned on" in sent[0] and pub not in sent[0], str(sent))
    A.ENROLS.fails.clear()
    lapse(did)
    _s, o = call("/api/auth/biometric/challenge", tok, {})
    call("/api/auth/biometric/verify", tok, {"nonce": o["nonce"], "sig": sign(key, did, o["nonce"])})
    d = A._devices()[did]
    check("a fingerprint grant is recorded as such and does not refresh the code time", d["stepup_how"] == "bio" and d["stepup_code_at"] < time.time() - 0.0001 and A.stepup_valid(did))
    other_pub = b64u(ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo))
    s, o = call("/api/auth/biometric/enrol", tok, {"pub": other_pub})
    check("a fingerprint-earned step-up cannot replace the key (403 stepup_required)", s == 403 and o.get("error") == "stepup_required" and A._devices()[did]["bio_pub"] == pub, f"{s} {o}")
    with_stepup(did)
    devs = A._devices()
    devs[did]["stepup_code_at"] = time.time() - 301  # the code was typed over five minutes ago; the window has slid on and is still valid
    A._save_devices(devs)
    check("... still a valid step-up", A.stepup_valid(did))
    s, o = call("/api/auth/biometric/enrol", tok, {"pub": other_pub})
    check("a code-earned step-up older than 5 minutes cannot enrol or replace either", s == 403 and A._devices()[did]["bio_pub"] == pub, f"{s} {o}")
    check("... nor remove", call("/api/auth/biometric/remove", tok, {})[0] == 403 and A.bio_enrolled(did))
    devs = A._devices()
    devs[did]["stepup_code_at"] = time.time() - 290
    A._save_devices(devs)
    sent.clear()
    check("a code 290 s old still works", call("/api/auth/biometric/enrol", tok, {"pub": other_pub})[0] == 200 and A._devices()[did]["bio_pub"] != pub)
    wait_sent(1)
    check("replacing also sends a notice", len(sent) == 1 and "turned on" in sent[0], str(sent))
    A.ENROLS.fails.clear()
    A.ENROLS.fails.clear()
    lapse(did)
    rc = A.recovery_generate()[0]
    check("a recovery code counts as a code (fresh)", A.stepup_recovery(did, rc) and A.code_fresh(did))
    for _ in range(5):
        call("/api/auth/biometric/remove", tok, {})
        with_stepup(did)
        call("/api/auth/biometric/enrol", tok, {"pub": other_pub})
    check("remove and enrol share one attempt limit (5 per 5 minutes)", call("/api/auth/biometric/remove", tok, {})[0] == 429)

    # ---- a locked device is refused a nonce without a strike
    reset()
    did, tok, key, pub = enrolled_phone()
    for _ in range(5):
        A.LIMITER.fail(A._k("bio", did))
    strikes_before = len(A.STRIKES.fails.get(A._k("bio", did), []))
    got = [call("/api/auth/biometric/challenge", tok, {})[0] for _ in range(3)]
    check("while locked, challenge is a 429 and no nonce is issued", got == [429] * 3 and did not in A._BIO_NONCE, str(got))
    check("... and it adds no strike (it cannot freeze the device)", len(A.STRIKES.fails.get(A._k("bio", did), [])) == strikes_before and not A._devices()[did]["revoked"])

    # ---- the burst alert is neutral
    reset()
    did, tok, key, pub = enrolled_phone()
    lapse(did)
    A._BURST["at"] = 0.0
    sent.clear()
    for _ in range(5):
        _s, o = call("/api/auth/biometric/challenge", tok, {})
        call("/api/auth/biometric/verify", tok, {"nonce": o["nonce"], "sig": "AAAA"})
    wait_sent(1)
    check("five bad fingerprints raise one neutral notice (no mention of codes)", len(sent) == 1 and "confirmation attempts" in sent[0] and "code" not in sent[0].lower(), str(sent))

    # ---- rate limit and freeze
    reset()
    did, tok, key, pub = enrolled_phone()
    lapse(did)
    codes = []
    for _ in range(5):
        _s, o = call("/api/auth/biometric/challenge", tok, {})
        s, o = call("/api/auth/biometric/verify", tok, {"nonce": o["nonce"], "sig": sign(ec.generate_private_key(ec.SECP256R1()), did, o["nonce"])})
        codes.append(s)
    check("five bad signatures are each a plain 400", codes == [400] * 5, str(codes))
    check("a locked device is refused a new nonce over HTTP (429)", call("/api/auth/biometric/challenge", tok, {})[0] == 429)
    n6, _secs = A.bio_challenge(did)  # one issued some other way (before the lock, say)
    o = {"nonce": b64u(n6)}
    s, o = call("/api/auth/biometric/verify", tok, {"nonce": o["nonce"], "sig": sign(key, did, o["nonce"])})
    check("the sixth, even with the RIGHT key, is locked out (429)", s == 429 and not A.stepup_valid(did), f"{s} {o}")
    check("the authenticator code path for the same device is a separate count", A.LIMITER.blocked(A._k("bio", did)) and not A.LIMITER.blocked(A._k("totp", did)))
    other_did, other_tok, other_key, other_pub = new_phone("Other")
    with_stepup(other_did)
    call("/api/auth/biometric/enrol", other_tok, {"pub": other_pub})
    lapse(other_did)
    _s, o = call("/api/auth/biometric/challenge", other_tok, {})
    check("one device's lock does not lock another", call("/api/auth/biometric/verify", other_tok, {"nonce": o["nonce"], "sig": sign(other_key, other_did, o["nonce"])})[0] == 200)
    for _ in range(A.FREEZE_AFTER + 2):
        call("/api/auth/biometric/challenge", tok, {})
        call("/api/auth/biometric/verify", tok, {"nonce": "x", "sig": "y"})
    check("hammering while locked freezes (revokes) the device, as for wrong codes", A._devices()[did]["revoked"] is True)
    # the challenge limiter
    reset()
    did, tok, key, pub = enrolled_phone()
    got = [call("/api/auth/biometric/challenge", tok, {})[0] for _ in range(12)]
    check("challenges are rate limited per device (10 a minute, then 429)", got[:10] == [200] * 10 and got[10:] == [429, 429], str(got))

    # ---- audit and logs
    reset()
    did, tok, key, pub = enrolled_phone()
    lapse(did)
    _s, o = call("/api/auth/biometric/challenge", tok, {})
    sg = sign(key, did, o["nonce"])
    call("/api/auth/biometric/verify", tok, {"nonce": o["nonce"], "sig": sg})
    _s, o2 = call("/api/auth/biometric/challenge", tok, {})
    call("/api/auth/biometric/verify", tok, {"nonce": o2["nonce"], "sig": "AAAA"})
    log = open(os.path.join(os.environ["BOARD_AUTH_DIR"], "audit.log")).read()
    check("the audit trail records enrolled, granted and denied", "biometric-enrolled" in log and '"biometric-stepup"' in log
          and '"outcome": "granted"' in log and '"outcome": "denied"' in log)
    check("... and no key, nonce or signature is in it", pub not in log and sg not in log and o["nonce"] not in log and o2["nonce"] not in log and tok not in log)
    check("the nonce is held in memory only: nothing of it on disk",
          not any(o["nonce"] in open(os.path.join(dp, f), errors="ignore").read() for dp, _d, fs in os.walk(work) for f in fs))
    st = os.stat(os.path.join(os.environ["BOARD_AUTH_DIR"], "devices.json")).st_mode & 0o777
    check("devices.json stays mode 600", st == 0o600, oct(st))
finally:
    shutil.rmtree(work, ignore_errors=True)

print(f"\n{'FAILED: ' + str(fails) if fails else 'all passed'}")
sys.exit(1 if fails else 0)
