"""board_push: phone notifications from Claude Control when a session needs the owner (Web Push, RFC 8030/8291/8292).

When a session starts waiting on a person (a permission prompt, a question), each subscribed device gets one
notification, shown by the app's own service worker with its own name and mark, so it arrives even when the
board is closed or in the background. Tapping it opens that session's page.

- VAPID key: generated once, kept at ~/.config/claude-board/vapid.pem (mode 600); only its public half leaves.
- Subscriptions: ~/.config/claude-board/push-subs.json (mode 600), added and removed by the owner only
  (the /api/control/ fence), and only for the browsers' own push services (no other host is ever contacted).
- The payload (project name, what it waits on) is encrypted end to end for the device (aes128gcm): the push
  service carries it but cannot read it.
"""
import base64
import json
import os
import struct
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

DIR = os.path.expanduser("~/.config/claude-board")
KEY_FILE = os.path.join(DIR, "vapid.pem")
SUBS_FILE = os.path.join(DIR, "push-subs.json")
PUSH_HOSTS = ("fcm.googleapis.com", "updates.push.services.mozilla.com", "web.push.apple.com",
              "wns2-par02p.notify.windows.com")
PUSH_SUFFIXES = (".push.apple.com", ".notify.windows.com", ".push.services.mozilla.com")
CONTACT = "mailto:claude-control@localhost"
_lock = threading.Lock()


def b64u(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def unb64u(s):
    s = str(s)
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _private():
    os.makedirs(DIR, mode=0o700, exist_ok=True)
    try:
        with open(KEY_FILE, "rb") as f:
            return serialization.load_pem_private_key(f.read(), None)
    except (OSError, ValueError):
        k = ec.generate_private_key(ec.SECP256R1())
        fd = os.open(KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                    serialization.NoEncryption()))
        return k


def _raw(pub):
    return pub.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def public_key():
    return b64u(_raw(_private().public_key()))


def endpoint_ok(url):
    try:
        u = urllib.parse.urlsplit(str(url))
    except ValueError:
        return False
    h = (u.hostname or "").lower()
    return u.scheme == "https" and (h in PUSH_HOSTS or h.endswith(PUSH_SUFFIXES)) and len(str(url)) < 1000


def load_subs():
    try:
        with open(SUBS_FILE) as f:
            v = json.load(f)
        return v if isinstance(v, list) else []
    except (OSError, ValueError):
        return []


def _save_subs(subs):
    os.makedirs(DIR, mode=0o700, exist_ok=True)
    tmp = SUBS_FILE + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(subs, f)
    os.replace(tmp, SUBS_FILE)


def subscribe(sub, on=True, who=""):
    """Add (on) or remove a browser's subscription. Returns (code, payload)."""
    if not isinstance(sub, dict):
        return 400, {"ok": False, "error": "no subscription"}
    ep, keys = sub.get("endpoint"), sub.get("keys") or {}
    if not endpoint_ok(ep):
        return 400, {"ok": False, "error": "not a browser push service"}
    with _lock:
        subs = [s for s in load_subs() if s.get("endpoint") != ep]
        if on:
            try:
                if len(unb64u(keys.get("p256dh"))) != 65 or len(unb64u(keys.get("auth"))) != 16:
                    raise ValueError
            except (ValueError, TypeError):
                return 400, {"ok": False, "error": "bad subscription keys"}
            subs.append({"endpoint": ep, "p256dh": keys["p256dh"], "auth": keys["auth"], "added": int(time.time()),
                         "who": str(who)[:80]})
        _save_subs(subs)
    return 200, {"ok": True, "on": bool(on), "devices": len(subs)}


def _encrypt(sub, payload):
    ua_pub = unb64u(sub["p256dh"])
    auth = unb64u(sub["auth"])
    as_key = ec.generate_private_key(ec.SECP256R1())
    as_pub = _raw(as_key.public_key())
    shared = as_key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_pub))
    ikm = HKDF(hashes.SHA256(), 32, auth, b"WebPush: info\x00" + ua_pub + as_pub).derive(shared)
    salt = os.urandom(16)
    cek = HKDF(hashes.SHA256(), 16, salt, b"Content-Encoding: aes128gcm\x00").derive(ikm)
    nonce = HKDF(hashes.SHA256(), 12, salt, b"Content-Encoding: nonce\x00").derive(ikm)
    ct = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)
    return salt + struct.pack("!IB", 4096, len(as_pub)) + as_pub + ct


def _vapid(endpoint):
    u = urllib.parse.urlsplit(endpoint)
    k = _private()
    head = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    body = b64u(json.dumps({"aud": f"{u.scheme}://{u.netloc}", "exp": int(time.time()) + 12 * 3600, "sub": CONTACT},
                           separators=(",", ":")).encode())
    r, s = decode_dss_signature(k.sign(f"{head}.{body}".encode(), ec.ECDSA(hashes.SHA256())))
    sig = b64u(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
    return f"vapid t={head}.{body}.{sig}, k={b64u(_raw(k.public_key()))}"


def send_one(sub, msg, ttl=3600):
    """Returns the push service's HTTP status (201 = accepted), or 0 when it could not be reached."""
    if not endpoint_ok(sub.get("endpoint")):
        return 0
    data = _encrypt(sub, json.dumps(msg, separators=(",", ":")).encode()[:3000])
    req = urllib.request.Request(sub["endpoint"], data=data, method="POST", headers={
        "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream", "TTL": str(ttl),
        "Urgency": "high", "Topic": b64u(str(msg.get("tag", ""))[:20].encode())[:32] or "claude",
        "Authorization": _vapid(sub["endpoint"])})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except (urllib.error.URLError, OSError):
        return 0


def send_all(msg):
    """Send to every device; drop subscriptions the push service says are gone (404/410)."""
    subs = load_subs()
    codes, gone = [], set()
    for s in subs:
        c = send_one(s, msg)
        codes.append(c)
        if c in (404, 410):
            gone.add(s["endpoint"])
    if gone:
        with _lock:
            _save_subs([s for s in load_subs() if s.get("endpoint") not in gone])
    return codes


class Watcher:
    """Watches the board's snapshot and sends one notification each time a session starts waiting on the owner."""

    def __init__(self, get_snapshot, log=None, every=8):
        self.get, self.every, self.log = get_snapshot, every, log or (lambda m: None)
        self.seen = None
        self.alerted = {}  # tag -> the wait it alerted about, so the alert can be taken back once answered

    def tick(self):
        if not load_subs():
            self.seen = None
            return
        snap = self.get()
        waiting = {}
        for s in snap.get("sessions") or []:
            if s.get("state") == "needs-input":
                waiting[f"{s.get('id')}@{int(s.get('since') or 0)}"] = s
        if self.seen is None:  # first look (or alerts just switched on): what already waits is not news
            self.seen = set(waiting)
            return
        for key, s in waiting.items():
            if key in self.seen:
                continue
            what = str(s.get("wait_what") or "").strip()
            msg = {"title": f"{s.get('project')} needs you",
                   "body": what or "Claude is waiting for your answer",
                   "tag": str(s.get("id")), "url": "/?p=" + urllib.parse.quote(str(s.get("project") or "")),
                   "ts": int(time.time() * 1000)}
            codes = send_all(msg)
            self.alerted[msg["tag"]] = key
            self.log(f"push: {s.get('project')} needs-input -> {codes}")
        # answered (or gone): take the alert back off the phone. The service worker closes it on arrival.
        for tag, key in list(self.alerted.items()):
            if key not in waiting:
                del self.alerted[tag]
                if not any(k.startswith(tag + "@") for k in waiting):
                    codes = send_all({"close": tag})
                    self.log(f"push: {tag} answered, alert withdrawn -> {codes}")
        self.seen = set(waiting)

    def run(self):
        while True:
            try:
                self.tick()
            except Exception as e:  # never let the watcher die; say why
                self.log(f"push watcher: {type(e).__name__}: {e}")
            time.sleep(self.every)

    def start(self):
        threading.Thread(target=self.run, daemon=True, name="push-watcher").start()
