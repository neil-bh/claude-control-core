#!/usr/bin/env python3
"""The web terminal behind the sign-in check (server/bin/board_term.py; 0.79.0, phase 5 of docs/plans/2026-11-20-auth.md).
Throwaway everything: a FAKE ttyd (a threaded TCP server that speaks just enough HTTP and WebSocket and records what it
receives), a board on 127.0.0.1 pointed at it with BOARD_TTYD, its own HOME, config dir (BOARD_CONFIG_DIR) and auth state
(BOARD_AUTH_DIR), BOARD_NO_PUSH. The real board, ttyd, tmux, ~/.config/claude-board and ~/.local/state/claude-board are never
touched. The flag is flipped through the shared config dir, so one board covers off, observe and on.
Proves: off = the same bytes reach ttyd as a direct request and the same bytes come back; observe only logs; on: no device,
a stranger and a tampered token are refused, a device without step-up views but its keystrokes are dropped (resize and
the JSON hello still pass), with step-up bytes flow both ways, fragmented keystrokes obey the same rule, a bad or missing
Origin is refused, an oversized frame ends the socket, revoke cuts a live socket within a bound, a lapsed step-up
turns input off again, switching to off restores direct passthrough with no restart, a socket opened while off is cut
when on is switched on, the device token never reaches ttyd and no token appears in any log.
0.80.0 (review fixes): the fake ttyd negotiates permessage-deflate like ttyd 1.7.4 and the relay must never let it (finding 1);
401 device_required / device_invalid vs 403 not_owner (2); ttyd's response head gets frame-ancestors and X-Frame-Options (3);
the owner or the local token is needed in EVERY mode (4); a forwarded keystroke message is cut when step-up lapses mid-message
and a message has a total size cap (6); empty data frames are not forwarded (7)."""
import base64
import hashlib
import http.client
import json
import os
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.realpath(__file__))
BIN = os.path.join(HERE, "..", "server", "bin")
sys.path.insert(0, BIN)
work = tempfile.mkdtemp(prefix="board-term-")
CFG, ST, HOME = os.path.join(work, "config"), os.path.join(work, "state"), os.path.join(work, "home")
os.makedirs(HOME)
os.environ.update(BOARD_CONFIG_DIR=CFG, BOARD_AUTH_DIR=ST, BOARD_OWNER_LOGIN="owner@test", HOME=HOME, BOARD_NO_PUSH="1")
os.environ.pop("BOARD_AUTH", None)
import board_auth as A  # noqa: E402

fails = 0


def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1


GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


# ------------------------------------------------------------------ the fake ttyd
class Fake:
    def __init__(self):
        self.srv = socket.socket()
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(16)
        self.port = self.srv.getsockname()[1]
        self.heads = []      # every request head received (bytes)
        self.frames = []     # every client frame payload received on a WebSocket (unmasked bytes)
        self.lock = threading.Lock()
        threading.Thread(target=self.loop, daemon=True).start()

    def loop(self):
        while True:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            threading.Thread(target=self.one, args=(c,), daemon=True).start()

    def one(self, c):
        try:
            buf = b""
            while b"\r\n\r\n" not in buf:
                d = c.recv(4096)
                if not d:
                    return
                buf += d
            head, _, rest = buf.partition(b"\r\n\r\n")
            with self.lock:
                self.heads.append(head)
            hd = {l.split(b":", 1)[0].strip().lower().decode(): l.split(b":", 1)[1].strip().decode()
                  for l in head.split(b"\r\n")[1:] if b":" in l}
            if "tailscale-user-login" not in hd:
                c.sendall(b"HTTP/1.1 407 Proxy Authentication Required\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                return
            if hd.get("upgrade", "").lower() == "websocket":
                acc = base64.b64encode(hashlib.sha1((hd["sec-websocket-key"] + GUID).encode()).digest()).decode()
                ext = ""
                if "permessage-deflate" in hd.get("sec-websocket-extensions", ""):  # ttyd 1.7.4 (libwebsockets) accepts it
                    ext = "Sec-WebSocket-Extensions: permessage-deflate\r\n"
                c.sendall(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                           f"{ext}Sec-WebSocket-Accept: {acc}\r\n\r\n").encode())
                c.sendall(srv_frame(b"0hello from ttyd"))
                buf = rest
                while True:
                    while True:
                        fr = parse_client(buf)
                        if fr is None:
                            break
                        op, payload, buf = fr
                        if op == 8:
                            return
                        with self.lock:
                            self.frames.append(payload)
                        c.sendall(srv_frame(b"0echo:" + payload))
                    d = c.recv(65536)
                    if not d:
                        return
                    buf += d
            body = b"<html>fake ttyd page</html>"
            c.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nX-Frame-Options: ALLOWALL\r\nContent-Security-Policy: frame-ancestors *\r\nContent-Length: %d\r\nConnection: close\r\n\r\n" % len(body) + body)
        except OSError:
            pass
        finally:
            try:
                c.close()
            except OSError:
                pass


def srv_frame(payload, op=2):
    n = len(payload)
    h = bytes([0x80 | op]) + (bytes([n]) if n < 126 else b"\x7e" + struct.pack(">H", n))
    return h + payload


def parse_client(b):
    """(opcode, payload, rest) of the first complete masked frame in b, or None. Continuation frames come back with opcode 0."""
    if len(b) < 2:
        return None
    op, n, pos = b[0] & 15, b[1] & 127, 2
    if n == 126:
        if len(b) < 4:
            return None
        n, pos = struct.unpack(">H", b[2:4])[0], 4
    elif n == 127:
        if len(b) < 10:
            return None
        n, pos = struct.unpack(">Q", b[2:10])[0], 10
    if len(b) < pos + 4 + n:
        return None
    m = b[pos:pos + 4]
    p = bytes(x ^ m[i % 4] for i, x in enumerate(b[pos + 4:pos + 4 + n]))
    return op, p, b[pos + 4 + n:]


def cframe(payload, op=2, fin=True, key=b"\x01\x02\x03\x04"):
    n = len(payload)
    h = bytes([(0x80 if fin else 0) | op])
    h += bytes([0x80 | n]) if n < 126 else b"\xfe" + struct.pack(">H", n) if n < 65536 else b"\xff" + struct.pack(">Q", n)
    return h + key + bytes(x ^ key[i % 4] for i, x in enumerate(payload))


fake = Fake()

# ------------------------------------------------------------------ a throwaway board
s_ = socket.socket()
s_.bind(("127.0.0.1", 0))
port = s_.getsockname()[1]
s_.close()
TPL = os.path.join(work, "tpl")
os.makedirs(os.path.join(TPL, "profiles", "python"))
json.dump({"description": "Python."}, open(os.path.join(TPL, "profiles", "python", "profile.json"), "w"))
LOGS = (os.path.join(work, "board.out"), os.path.join(work, "board.err"))
env = dict(os.environ, BOARD_TEMPLATE_DIR=TPL, BOARD_CONTROL_AUDIT=os.path.join(work, "control-audit.log"),
           BOARD_USAGE_SAMPLER="0", BOARD_TTYD=f"127.0.0.1:{fake.port}")
srv = subprocess.Popen([os.path.join(BIN, "board"), "--serve", f"127.0.0.1:{port}"], env=env,
                       stdout=open(LOGS[0], "w"), stderr=open(LOGS[1], "w"))
OWN = {"Tailscale-User-Login": "owner@test"}
STRANGER = {"Tailscale-User-Login": "x@y"}


def get(path, headers):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    c.request("GET", path, headers=headers)
    r = c.getresponse()
    out = (r.status, r.read())
    c.close()
    return out


def get_full(path, headers):
    """(status, body, headers as a list of (lower-case name, value))."""
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    c.request("GET", path, headers=headers)
    r = c.getresponse()
    out = (r.status, r.read(), [(k.lower(), v) for k, v in r.getheaders()])
    c.close()
    return out


LAST_WS = {"head": ""}


def ws_open(headers, path="/term/ws", origin="same", timeout=5):
    """(status line, socket, leftover bytes). origin: same | none | evil."""
    s = socket.create_connection(("127.0.0.1", port), timeout=timeout)
    h = {"Host": f"127.0.0.1:{port}", "Upgrade": "websocket", "Connection": "Upgrade",
         "Sec-WebSocket-Key": base64.b64encode(os.urandom(16)).decode(), "Sec-WebSocket-Version": "13",
         "Sec-WebSocket-Protocol": "tty", "Sec-WebSocket-Extensions": "permessage-deflate; client_max_window_bits"}
    if origin == "same":
        h["Origin"] = f"http://127.0.0.1:{port}"
    elif origin == "evil":
        h["Origin"] = "http://evil.example"
    h.update(headers)
    s.sendall((f"GET {path} HTTP/1.1\r\n" + "".join(f"{k}: {v}\r\n" for k, v in h.items()) + "\r\n").encode())
    buf = b""
    while b"\r\n\r\n" not in buf:
        d = s.recv(4096)
        if not d:
            break
        buf += d
    head, _, rest = buf.partition(b"\r\n\r\n")
    LAST_WS["head"] = head.decode("latin-1")
    return head.split(b"\r\n")[0].decode(), s, rest


def read_srv_frame(s, rest=b"", timeout=3):
    """One unmasked server frame's payload (or None on close / timeout)."""
    buf = rest
    s.settimeout(timeout)
    try:
        while True:
            if len(buf) >= 2:
                n, pos = buf[1] & 127, 2
                if n == 126 and len(buf) >= 4:
                    n, pos = struct.unpack(">H", buf[2:4])[0], 4
                if (buf[1] & 127) != 126 or len(buf) >= 4:
                    if len(buf) >= pos + n:
                        return buf[0] & 15, buf[pos:pos + n], buf[pos + n:]
            d = s.recv(4096)
            if not d:
                return None
            buf += d
    except (socket.timeout, OSError):
        return None


def wait_up():
    end = time.time() + 120
    while time.time() < end:
        try:
            if get("/signin", {})[0] == 200:
                return True
        except OSError:
            time.sleep(0.5)
    return False


def frames_have(payload):
    with fake.lock:
        return payload in fake.frames


def wait_for(pred, secs=4):
    end = time.time() + secs
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.05)
    return pred()


try:
    check("the throwaway board is up", wait_up())
    did1, TOK1 = A.create_device("laptop")
    did2, TOK2 = A.create_device("phone")
    D1 = {"Cookie": f"board_device={TOK1}", **OWN}
    D2 = {"Cookie": f"board_device={TOK2}", **OWN}

    # ------------------------------------------------------------ off: passthrough
    A.set_mode("off")
    st, body = get("/term/?arg=demo", {**OWN, "X-Test": "a"})
    check("off: the page comes from ttyd, untouched", st == 200 and body == b"<html>fake ttyd page</html>")
    off_head = fake.heads[-1].decode()
    check("off: ttyd sees the request line, Host and the Tailscale login as sent",
          off_head.startswith("GET /term/?arg=demo HTTP/1.1") and "Tailscale-User-Login: owner@test" in off_head and f"Host: 127.0.0.1:{port}" in off_head and "X-Test: a" in off_head)
    st, body = get("/term/?arg=demo", {})
    check("off: no Tailscale login -> 403 not_owner, nothing reaches ttyd (0.80.0: owner only in every mode)", st == 403 and json.loads(body) == {"error": "not_owner"}, str(body))
    n0 = len(fake.heads)
    st, body = get("/term/?arg=demo", STRANGER)
    check("off: another tailnet login -> 403 not_owner and nothing reaches ttyd (0.80.0, finding 4)", st == 403 and json.loads(body) == {"error": "not_owner"} and len(fake.heads) == n0, str(body))
    line, s, _r = ws_open(STRANGER)
    check("off: a stranger's WebSocket upgrade is refused (403) before ttyd", line.split(" ")[1] == "403" and len(fake.heads) == n0, line)
    s.close()
    with open(A.local_token()) as f:
        LOCAL = {"X-Board-Local": f.read().strip()}
    st, body = get("/term/?arg=demo", LOCAL)
    check("off: a tool on this computer (local token, no Tailscale login) still reaches the terminal, as the owner", st == 200 and b"fake ttyd" in body, str(st))
    check("off: ... and ttyd got the owner's login, never the local token", "Tailscale-User-Login: owner@test" in fake.heads[-1].decode() and LOCAL["X-Board-Local"] not in fake.heads[-1].decode())
    st, _ = get("/term/?arg=demo", {"X-Board-Local": "wrong"})
    check("off: a wrong local token is not an owner (403)", st == 403)
    line, s, rest = ws_open({**OWN, **{"Cookie": f"board_device={TOK1}"}})
    check("off: the WebSocket upgrade is relayed (101)", line.split(" ")[1] == "101", line)
    fr = read_srv_frame(s, rest)
    check("off: ttyd's first frame arrives byte for byte", fr is not None and fr[1] == b"0hello from ttyd", str(fr))
    s.sendall(cframe(b"0typed-off"))
    fr = read_srv_frame(s, fr[2] if fr else b"")
    check("off: keystrokes reach ttyd and its echo comes back", fr is not None and fr[1] == b"0echo:0typed-off", str(fr))
    ws_head = fake.heads[-1].decode()
    check("off: the device token never reaches ttyd", TOK1 not in ws_head and "board_device" not in ws_head)
    s.close()
    # an ordinary (non-browser) client with no Origin passes while off: ttyd's own -O is the check there
    line, s, _ = ws_open(OWN, origin="none")
    check("off: no Origin is relayed untouched (ttyd's -O decides)", line.split(" ")[1] == "101", line)
    s.close()

    # ------------------------------------------------------------ observe: log only
    A.set_mode("observe")
    st, _ = get("/term/?arg=demo", OWN)
    check("observe: the page still comes through for an owner with no device", st == 200)
    st, _ = get("/term/?arg=demo", STRANGER)
    check("observe: a stranger is refused too (403, finding 4)", st == 403)
    audit = open(os.path.join(ST, "audit.log")).read()
    check("observe: would-deny and would-stepup are logged", "would-deny" in audit and "term-view" in audit)

    # ------------------------------------------------------------ on: the gate
    A.set_mode("on")
    st, body = get("/term/?arg=demo", OWN)
    check("on: owner, no device -> 401 and no byte from ttyd", st == 401 and b"fake ttyd" not in body)
    st, body = get("/term/?arg=demo", OWN)
    check("on: owner, no device token presented -> exactly device_required", st == 401 and json.loads(body) == {"error": "device_required"}, str(body))
    st, body = get("/term/?arg=demo", {"Cookie": f"board_device={TOK1}", **STRANGER})
    check("on: a stranger holding a real device cookie -> 403 not_owner (never device_required)", st == 403 and json.loads(body) == {"error": "not_owner"}, str(body))
    st, body = get("/term/?arg=demo", {"Cookie": f"board_device={TOK1}x", **OWN})
    check("on: a tampered token -> 401 device_invalid", st == 401 and json.loads(body) == {"error": "device_invalid"}, str(body))
    st, body = get("/term/?arg=demo", {"X-Board-Device": "junk", **OWN})
    check("on: a junk X-Board-Device token -> 401 device_invalid", st == 401 and json.loads(body) == {"error": "device_invalid"}, str(body))
    st, body = get("/term/?arg=demo", {"Cookie": f"board_device={TOK1}"})
    check("on: no Tailscale login at all -> 403 not_owner", st == 403 and json.loads(body) == {"error": "not_owner"}, str(body))
    n_before = len(fake.heads)
    line, s, _ = ws_open(OWN)
    check("on: WebSocket with no device -> refused (401)", line.split(" ")[1] == "401", line)
    s.close()
    line, s, _ = ws_open(STRANGER)
    check("on: WebSocket from a stranger -> refused (403)", line.split(" ")[1] == "403", line)
    s.close()
    line, s, _ = ws_open({**D1}, origin="evil")
    check("on: a bad Origin on the upgrade is refused (403)", line.split(" ")[1] == "403", line)
    s.close()
    line, s, _ = ws_open({**D1}, origin="none")
    check("on: a missing Origin on the upgrade is refused (403)", line.split(" ")[1] == "403", line)
    s.close()
    check("on: refused requests never reached ttyd", len(fake.heads) == n_before)

    st, body = get("/term/?arg=demo", D1)
    check("on: a device with no step-up may view (page 200)", st == 200 and body == b"<html>fake ttyd page</html>")
    st, _b, hdrs = get_full("/term/?arg=demo", D1)
    csp = [v for k, v in hdrs if k == "content-security-policy"]
    xfo = [v for k, v in hdrs if k == "x-frame-options"]
    check("on: ttyd's page is served with frame-ancestors 'self' (its own, looser CSP replaced, not duplicated)", csp == ["frame-ancestors 'self'"], str(csp))
    check("on: ... and X-Frame-Options SAMEORIGIN (its own replaced)", xfo == ["SAMEORIGIN"], str(xfo))
    on_head = fake.heads[-1].decode()
    check("on: ttyd got the verified login and never the device token", "Tailscale-User-Login: owner@test" in on_head and TOK1 not in on_head and "board_device" not in on_head)

    # view-only socket
    line, s, rest = ws_open(D1)
    check("on: device without step-up: WebSocket opens", line.split(" ")[1] == "101", line)
    check("on: the browser's permessage-deflate offer is not forwarded to ttyd (finding 1: no RSV1 frames can ever follow)",
          "sec-websocket-extensions" not in fake.heads[-1].decode().lower(), fake.heads[-1].decode())
    check("on: ... so the 101 the browser gets negotiates no extension", "sec-websocket-extensions" not in LAST_WS["head"].lower(), LAST_WS["head"])
    fr = read_srv_frame(s, rest)
    check("on: ... and ttyd's output flows to it", fr is not None and fr[1] == b"0hello from ttyd")
    rest = fr[2] if fr else b""
    nf = len(fake.frames)
    s.sendall(cframe(b"0rm -rf /\n"))
    s.sendall(cframe(b'{"AuthToken":"","columns":80,"rows":24}', op=1))
    s.sendall(cframe(b"1" + b'{"columns":100,"rows":30}'))
    check("on: ... its resize and JSON hello reach ttyd", wait_for(lambda: frames_have(b'{"AuthToken":"","columns":80,"rows":24}') and frames_have(b'1{"columns":100,"rows":30}')))
    check("on: ... but its keystrokes are dropped", not frames_have(b"0rm -rf /\n"))
    # fragmented keystroke message: all fragments dropped, the next message is judged afresh
    s.sendall(cframe(b"0par", op=2, fin=False))
    s.sendall(cframe(b"t-two", op=0, fin=True))
    s.sendall(cframe(b"1" + b'{"columns":90,"rows":30}'))
    check("on: a keystroke message split in fragments is dropped as a whole, framing stays intact",
          wait_for(lambda: frames_have(b'1{"columns":90,"rows":30}')) and not frames_have(b"0part-two"))
    s.close()

    # step-up: typing both ways
    A._grant(did1, time.time())
    line, s, rest = ws_open(D1)
    fr = read_srv_frame(s, rest)
    rest = fr[2] if fr else b""
    s.sendall(cframe(b"0ls\n"))
    fr = read_srv_frame(s, rest)
    check("on: with step-up, keystrokes reach ttyd and the echo returns", fr is not None and fr[1] == b"0echo:0ls\n" and frames_have(b"0ls\n"), str(fr))
    rest = fr[2] if fr else b""
    big = b"0" + b"x" * 5000
    s.sendall(cframe(big, op=2) if len(big) < 65536 else b"")
    s.sendall(cframe(b"0frag", op=2, fin=False))
    s.sendall(cframe(b"ment", op=0, fin=True))
    check("on: with step-up, a 5 KB frame and a fragmented message pass whole", wait_for(lambda: frames_have(big) and frames_have(b"0frag") and frames_have(b"ment")))
    s.close()

    # step-up lapses mid-socket: input goes dead again within the recheck bound
    line, s, rest = ws_open(D1)
    fr = read_srv_frame(s, rest)
    s.sendall(cframe(b"0still-typing"))
    check("on: step-up still valid: typing works", wait_for(lambda: frames_have(b"0still-typing")))
    A._grant(did1, time.time() - 20 * 60)  # expired a few minutes ago
    time.sleep(1.6)
    s.sendall(cframe(b"0after-lapse"))
    time.sleep(0.6)
    check("on: when step-up lapses, input is dropped on the open socket", not frames_have(b"0after-lapse"))
    s.close()

    # idle-based window (0.80.6): a forwarded keystroke slides it; a lapsed one is never revived by typing
    A._grant(did1, time.time() - 14 * 60)  # one minute left
    left0 = A._devices()[did1]["stepup_until"] - time.time()
    line, s, rest = ws_open(D1)
    read_srv_frame(s, rest)
    s.sendall(cframe(b"0slide-me"))
    check("on: typing with a valid step-up reaches ttyd", wait_for(lambda: frames_have(b"0slide-me")))
    left1 = A._eff_until(dict(A._devices()[did1], id=did1)) - time.time()
    check("on: a keystroke message slid the window (about a minute left -> about 15)", left0 < 70 and left1 > 850, f"{left0:.0f} -> {left1:.0f}")
    s.close()
    A._grant(did1, time.time() - 20 * 60)  # lapsed
    line, s, rest = ws_open(D1)
    read_srv_frame(s, rest)
    s.sendall(cframe(b"0typed-while-lapsed"))
    time.sleep(0.8)
    check("on: a lapsed step-up still drops keystrokes", not frames_have(b"0typed-while-lapsed"))
    check("on: ... and typing never revives it", not A.stepup_valid(did1))
    s.close()

    # finding 7: empty data frames are dropped, not forwarded
    A._grant(did1, time.time())
    line, s, rest = ws_open(D1)
    read_srv_frame(s, rest)
    s.sendall(cframe(b"", op=2))
    s.sendall(cframe(b"", op=1))
    s.sendall(cframe(b"0after-empty"))
    check("on: empty data frames never reach ttyd, the next message does", wait_for(lambda: frames_have(b"0after-empty")) and not frames_have(b""))
    s.close()

    # finding 6a: a forwarded keystroke message is cut off when step-up lapses before it ends
    line, s, rest = ws_open(D1)
    read_srv_frame(s, rest)
    s.sendall(cframe(b"0mid-", op=2, fin=False))
    check("on: first fragment of a keystroke message is forwarded while step-up is valid", wait_for(lambda: frames_have(b"0mid-")))
    A._grant(did1, time.time() - 20 * 60)
    got, deadline = None, time.time() + 5
    while time.time() < deadline:
        fr = read_srv_frame(s, timeout=2)
        if fr is None or fr[0] == 8:
            got = fr
            break
    s.sendall(cframe(b"rest-of-it", op=0, fin=True))
    time.sleep(0.4)
    check("on: step-up lapsing mid-message closes the socket (1008)", got is not None and got[0] == 8 and got[1][:2] == struct.pack(">H", 1008), str(got))
    check("on: ... and the rest of that message never reaches ttyd", not frames_have(b"rest-of-it"))
    s.close()

    # finding 6b: a message across fragments has a total size cap (1009), even for a dropped (view-only) message
    did3, TOK3 = A.create_device("tablet")
    line, s, rest = ws_open({"Cookie": f"board_device={TOK3}", **OWN})
    read_srv_frame(s, rest)
    chunk = b"0" + b"y" * (900 * 1024)
    try:
        for _ in range(6):
            s.sendall(cframe(chunk, op=2 if _ == 0 else 0, fin=False))
    except OSError:
        pass
    end = None
    for _ in range(5):
        end = read_srv_frame(s, timeout=3)
        if end is None or end[0] == 8:
            break
    check("on: a message over the total size cap across fragments gets close 1009", end is not None and end[0] == 8 and end[1][:2] == struct.pack(">H", 1009), str(end))
    s.close()

    # oversized frame ends the socket
    A._grant(did1, time.time())
    line, s, rest = ws_open(D1)
    read_srv_frame(s, rest)
    s.sendall(b"\x82\xff" + struct.pack(">Q", 50 * 1024 * 1024) + b"\x00\x00\x00\x00")
    end = read_srv_frame(s)
    check("on: a frame over the size limit gets a close (1009) and the socket ends", end is not None and end[0] == 8 and end[1][:2] == struct.pack(">H", 1009), str(end))
    s.close()
    line, s, rest = ws_open(D1)
    read_srv_frame(s, rest)
    s.sendall(b"\x82\x05hello")  # an unmasked client frame
    end = read_srv_frame(s)
    check("on: an unmasked client frame is a protocol error (1002)", end is not None and end[0] == 8 and end[1][:2] == struct.pack(">H", 1002), str(end))
    s.close()

    # revoke cuts a live socket, with no traffic at all
    line, s, rest = ws_open(D2)
    fr = read_srv_frame(s, rest)
    check("on: a second device is connected", fr is not None and fr[1] == b"0hello from ttyd")
    t0 = time.time()
    A.revoke(did2)
    cut = read_srv_frame(s, fr[2], timeout=5)
    dt = time.time() - t0
    check("on: revoking the device closes its live socket within 3 s (close frame 1008)", cut is not None and cut[0] == 8 and dt < 3.0, f"{cut} {dt:.1f}s")
    s.close()
    st, _ = get("/term/?arg=demo", D2)
    check("on: and its next page request is refused", st == 401)

    # ------------------------------------------------------------ mode changes with no restart
    line, s, rest = ws_open(D1)  # D1 still has step-up
    read_srv_frame(s, rest)
    A.set_mode("off")
    s.sendall(cframe(b"0typed-after-off"))
    check("off again: no restart, the open socket keeps working", wait_for(lambda: frames_have(b"0typed-after-off")))
    st, _ = get("/term/?arg=demo", OWN)
    check("off again: a device-less owner reaches the terminal directly, as before", st == 200)
    s.close()
    line, s, rest = ws_open(OWN)  # opened while off, no device
    check("off again: a socket opens with no device", line.split(" ")[1] == "101")
    t0 = time.time()
    A.set_mode("on")
    cut = read_srv_frame(s, rest, timeout=5)
    cut = cut if cut and cut[0] == 8 else read_srv_frame(s, cut[2] if cut else b"", timeout=5)
    check("on again: a socket opened unchecked while off is cut within 3 s", cut is not None and cut[0] == 8 and time.time() - t0 < 3.5, str(cut))
    s.close()
    A.set_mode("off")

    # ------------------------------------------------------------ limits
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    c.request("POST", "/term/x", body=b"abc", headers={**OWN, "X-Board": "1"})
    r = c.getresponse()
    check("a POST to /term is not relayed to ttyd", r.status in (400, 401, 403, 404, 405), str(r.status))
    c.close()
    holders = []
    A.set_mode("off")
    try:
        for _ in range(26):
            line, s, _r = ws_open(OWN)
            holders.append((line, s))
    except OSError:
        pass
    codes = [l.split(" ")[1] for l, _s in holders if l]
    check("more than 24 terminals at once: the extra ones get 503", "503" in codes and codes.count("101") <= 24, str(codes.count("101")))
    for _l, s in holders:
        s.close()

    # ------------------------------------------------------------ nothing secret in any log
    time.sleep(0.3)
    blobs = {"board stdout": open(LOGS[0]).read(), "board stderr": open(LOGS[1]).read(), "auth audit": open(os.path.join(ST, "audit.log")).read()}
    for nm, text in blobs.items():
        check(f"no device token in the {nm}", TOK1 not in text and TOK2 not in text and TOK1.split(".")[1] not in text)
    check("the audit names the cut and the dropped input", "term-cut" in blobs["auth audit"] and "term-input-dropped" in blobs["auth audit"])
    check("the real config and state were never used", not os.path.exists(os.path.join(HOME, ".config", "claude-board", "board.json")))
finally:
    srv.terminate()
    try:
        srv.wait(10)
    except subprocess.TimeoutExpired:
        srv.kill()

print(("OK: all checks passed" if not fails else f"FAIL: {fails} check(s) failed"))
sys.exit(1 if fails else 0)
