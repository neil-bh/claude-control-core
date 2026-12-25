"""board_term: the web terminal behind the board's sign-in check (0.79.0, phase 5 of docs/plans/2026-11-20-auth.md; hardened 0.80.0).

ttyd stays on 127.0.0.1:7681 (BOARD_TTYD overrides, for tests) and `tailscale serve` sends /term to the BOARD instead of
to ttyd, so this module sees every terminal request. Stdlib only: a plain TCP relay, not an HTTP re-implementation.

  every mode      the caller must be the Tailscale owner (or hold the local token): anyone else gets 403 not_owner before a
                  relay slot is taken (0.80.0; before that, off and observe let any tailnet login through).
  auth = off      the request is relayed to ttyd as it arrived (same headers, WebSocket frames never parsed). Only the
                  board's own device cookie / local token headers, hop-by-hop headers and Sec-WebSocket-Extensions are removed.
  auth = observe  as off, plus `would-deny` / `would-stepup` lines in the auth audit log.
  auth = on       the caller must be the owner AND hold a good device token to VIEW (the page, the token route and the
                  WebSocket handshake). Typing is a separate matter: ttyd's client-to-server frames start with a command
                  byte ('0' = keystrokes, '1' resize, '2'/'3' pause/resume, '{' the first JSON message); this module
                  parses the (masked) client frames and DROPS every '0' frame unless the device's step-up is valid, so
                  a device with no step-up gets a read-only terminal. Once a second the open socket re-checks the
                  device: revoked or no longer owner -> the socket is closed; step-up lapsed -> input is dropped again.
                  The WebSocket upgrade must carry an Origin whose host equals Host (ttyd's -O does the same behind us).
No WebSocket extension is ever negotiated (Sec-WebSocket-Extensions is not forwarded, so ttyd never agrees to
permessage-deflate and browsers never set RSV1: the frame parser below rejects RSV bits). ttyd's response head gets
frame-ancestors 'self' and X-Frame-Options SAMEORIGIN. A forwarded keystroke message is cut off (close 1008) if typing stops
being allowed before it ends; one message across all its fragments is capped (1009); empty data frames are dropped.
The relay always sets Tailscale-User-Login to the verified caller (ttyd's -H check) and never forwards the device token.
Nothing here logs a path, header, cookie or frame: audit lines carry a device id and an outcome only.
Lock-out safety: the mode is read on every request, so `claude-control auth mode off` takes effect with no restart; a
socket opened while off is cut within a second of the mode turning on (the client reconnects and is then checked)."""
import os
import select
import socket
import struct
import threading
import time

import board_util
import board_auth
import board_control

TARGET = os.environ.get("BOARD_TTYD") or "127.0.0.1:7681"
MAX_HEAD = 16 * 1024            # an upstream response head
MAX_BODY = 8 * 1024 * 1024      # a non-WebSocket response (ttyd's page is ~0.5 MB)
MAX_FRAME = 1024 * 1024         # one client frame (a big paste arrives in pieces well under this)
MAX_MESSAGE = 4 * 1024 * 1024   # one client message, all fragments together
MAX_CONNS = 24                  # relays at once; more get 503 (threads and ttyd processes are finite)
CONNECT_SECS = 3
HEAD_SECS = 10
SEND_SECS = 30                  # a peer that will not read for this long is dropped
RECHECK_SECS = 1.0              # how often an open socket re-asks "is this device still good"
_SLOTS = threading.BoundedSemaphore(MAX_CONNS)
_DROP = ("x-board-device", "x-board-local", "connection", "keep-alive", "proxy-connection", "te", "trailer",
         "transfer-encoding", "content-length", "tailscale-user-login", "sec-websocket-extensions")


def is_term(path):
    p = path.partition("?")[0]
    return p == "/term" or p.startswith("/term/")


def _target():
    host, _, port = TARGET.rpartition(":")
    return host or "127.0.0.1", int(port)


def _strip_cookie(value):
    """The Cookie header without board_device (nobody downstream needs the token)."""
    kept = [c.strip() for c in value.split(";") if c.strip() and c.strip().partition("=")[0] != "board_device"]
    return "; ".join(kept)


def _origin_ok(handler):
    o, host = handler.headers.get("Origin", ""), handler.headers.get("Host", "")
    return bool(o) and bool(host) and o.split("://", 1)[-1] == host


def _wants_ws(handler):
    return "websocket" in (handler.headers.get("Upgrade") or "").lower()


def _state(handler):
    """(state, device id) where state = deny | stepup | view | type. 'view' = the page and output; 'type' adds keystrokes."""
    f, dev = board_auth.facts_of(handler, "GET")
    view = board_auth.decide(dict(f, klass="owner"))
    if view != "allow":
        return "deny", None
    typ = board_auth.decide(dict(f, klass="sensitive"))
    return ("type" if typ == "allow" else "view"), (dev["id"] if dev else None)


def _head(handler, ws, login):
    """The request as sent to ttyd: same request line and headers, minus the board's own and hop-by-hop ones."""
    lines = [f"{handler.command} {handler.path} HTTP/1.1"]
    for k, v in handler.headers.items():
        kl = k.lower()
        if kl in _DROP:
            continue
        if kl == "cookie":
            v = _strip_cookie(v)
            if not v:
                continue
        lines.append(f"{k}: {v}")
    lines.append(f"Tailscale-User-Login: {login}")
    if ws:
        lines.append("Connection: Upgrade")
    else:
        lines.append("Connection: close")
    return ("\r\n".join(lines) + "\r\n\r\n").encode("latin-1")


def _frame_head(head):
    """ttyd's response head with Content-Security-Policy and X-Frame-Options replaced by ours (the terminal may only be framed
    by the board itself). Anything after the blank line (the first body bytes) is kept as is."""
    h, sep, rest = head.partition(b"\r\n\r\n")
    lines = h.split(b"\r\n")
    keep = [lines[0]] + [l for l in lines[1:] if l.split(b":", 1)[0].strip().lower() not in (b"content-security-policy", b"x-frame-options")]
    keep += [b"Content-Security-Policy: frame-ancestors 'self'", b"X-Frame-Options: SAMEORIGIN"]
    return b"\r\n".join(keep) + sep + rest


def _plain(handler, code, text):
    body = board_util.fill(text.encode())
    handler.close_connection = True
    handler.send_response(code)
    handler.send_header("Content-Type", "text/plain; charset=utf-8")
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("Referrer-Policy", "no-referrer")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def _close_frame(code=1008):
    return b"\x88\x02" + struct.pack(">H", code)


def _read_head(up):
    buf = b""
    end = time.time() + HEAD_SECS
    while b"\r\n\r\n" not in buf:
        left = end - time.time()
        if left <= 0 or len(buf) > MAX_HEAD:
            return None
        up.settimeout(left)
        chunk = up.recv(4096)
        if not chunk:
            return None
        buf += chunk
    return buf


def _bye(*socks):
    for s in socks:
        try:
            s.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            s.close()
        except OSError:
            pass


class _Frames:
    """Parses a browser's (masked) WebSocket frames and says, per frame, whether to forward it. Keystroke messages
    (ttyd command '0') are dropped while `typing` is False. Anything malformed or oversized ends the socket."""

    def __init__(self):
        self.buf = b""
        self.dropping = False   # the message in progress is being dropped (all its fragments are)
        self.open = False       # a message is in progress (FIN not yet seen)
        self.typed = False      # the message in progress is a keystroke message that WAS forwarded (its first fragment)
        self.size = 0           # bytes of the message in progress, all fragments
        self.keys = 0           # keystroke messages forwarded so far (the relay slides the step-up window on a change)

    def midtyping(self):
        """A forwarded keystroke message is still open (the caller closes the socket if typing is no longer allowed)."""
        return self.open and self.typed

    def feed(self, data, typing):
        """-> (bytes to forward upstream, close code or None, number of input frames dropped)."""
        self.buf += data
        out, dropped = [], 0
        if self.midtyping() and not typing:
            return b"", 1008, 0
        while True:
            b = self.buf
            if len(b) < 2:
                break
            fin, opcode, masked, n = b[0] & 0x80, b[0] & 0x0F, b[1] & 0x80, b[1] & 0x7F
            if b[0] & 0x70 or not masked:   # RSV bits (no extension was negotiated) / unmasked client frame
                return b"".join(out), 1002, dropped
            pos = 2
            if n == 126:
                if len(b) < 4:
                    break
                n, pos = struct.unpack(">H", b[2:4])[0], 4
            elif n == 127:
                if len(b) < 10:
                    break
                n, pos = struct.unpack(">Q", b[2:10])[0], 10
            if n > MAX_FRAME:
                return b"".join(out), 1009, dropped
            if len(b) < pos + 4 + n:
                break
            mask = b[pos:pos + 4]
            payload = b[pos + 4:pos + 4 + n]
            frame = b[:pos + 4 + n]
            self.buf = b[pos + 4 + n:]
            if opcode >= 8:  # control frames: close, ping, pong
                if n > 125 or not fin:
                    return b"".join(out), 1002, dropped
                out.append(frame)
                continue
            if opcode in (1, 2):
                if self.open:
                    return b"".join(out), 1002, dropped
                if n == 0:
                    if not fin:
                        return b"".join(out), 1002, dropped
                    continue  # an empty data frame carries nothing: dropped, never forwarded
                cmd = payload[0] ^ mask[0]
                self.dropping = (cmd == 0x30) and not typing   # '0' = keystrokes
                self.typed = (cmd == 0x30) and typing
                if self.typed:
                    self.keys += 1
                self.size = n
                self.open = not fin
            elif opcode == 0:
                if not self.open:
                    return b"".join(out), 1002, dropped
                if self.typed and not typing:
                    return b"".join(out), 1008, dropped  # typing stopped being allowed while this message was open
                self.size += n
                if fin:
                    self.open = False
            else:
                return b"".join(out), 1002, dropped
            if self.size > MAX_MESSAGE:
                return b"".join(out), 1009, dropped
            if self.dropping:
                if not self.open or opcode in (1, 2):
                    dropped += 1
            else:
                out.append(frame)
        return b"".join(out), None, dropped


def _pipe(handler, up, filtered, tok_state, on_keys=None):
    """Relay both directions until either side closes. `tok_state()` -> deny | view | type (re-asked every second)."""
    cli = handler.connection
    frames = _Frames() if filtered else None
    stamp = 0.0
    state = "type"
    noted = False
    # bytes the board's request reader already took from the client socket
    cli.setblocking(False)
    try:
        pre = handler.rfile.peek(1)
        pre = handler.rfile.read(len(pre)) if pre else b""
    except (BlockingIOError, OSError, ValueError):
        pre = b""
    cli.settimeout(SEND_SECS)
    up.settimeout(SEND_SECS)
    pending = pre
    try:
        while True:
            now = time.time()
            if now - stamp >= RECHECK_SECS:
                stamp = now
                state = tok_state()
                if state != "type" and state != "deny" and frames is not None and frames.midtyping():
                    state = "deny"  # step-up lapsed in the middle of a forwarded keystroke message
                if state == "deny":
                    try:
                        cli.sendall(_close_frame(1008))
                    except OSError:
                        pass
                    return "cut"
            if pending:
                data, pending = pending, b""
                if frames is not None:
                    seen = frames.keys
                    data, code, dropped = frames.feed(data, state == "type")
                    if on_keys and frames.keys != seen:
                        on_keys()  # typing is activity: slide the idle window (board_auth throttles its disk write)
                    if dropped and not noted:
                        noted = True
                        board_auth.audit("term-input-dropped", outcome="stepup")
                    if data:
                        up.sendall(data)
                    if code:
                        cli.sendall(_close_frame(code))
                        return "bad-frame"
                else:
                    up.sendall(data)
                continue
            r, _, _ = select.select([cli, up], [], [], RECHECK_SECS)
            for s in r:
                data = s.recv(65536)
                if not data:
                    return "eof"
                if s is up:
                    cli.sendall(data)
                else:
                    pending = data
    except OSError:
        return "error"


def serve(handler):
    """Handle one /term request on the board's handler. Always answers; the caller must not touch the socket after."""
    mode = board_auth.mode()
    ws = _wants_ws(handler)
    if handler.command != "GET":
        return _plain(handler, 405, "method not allowed")
    if int(handler.headers.get("Content-Length") or 0) > 0:
        return _plain(handler, 400, "no request body here")
    login = handler.headers.get("Tailscale-User-Login") or ""
    local = False
    try:
        local = bool(handler.headers.get("X-Board-Local")) and board_auth.verify_local(handler.headers.get("X-Board-Local"))
        owner = board_control.allowed(handler)
    except Exception:
        owner = False
    if not (owner or local):  # 0.80.0: the owner (or a tool on @@HOST@@) in EVERY mode, before a relay slot is taken
        board_auth.audit("denied", action="GET term", outcome="not_owner")
        handler.close_connection = True
        return board_auth.reply(handler, 403, {"error": "not_owner"})
    if local and not login:
        login = board_control.owner_login() or ""
    if mode == "on":
        try:
            st, did = _state(handler)
        except Exception:
            st, did = "deny", None  # fails closed
        if st == "deny":
            board_auth.audit("denied", action="GET term", outcome="deny")
            handler.close_connection = True
            return board_auth.reply(handler, 401, {"error": board_auth.no_device_error(handler)})
        if ws and not _origin_ok(handler):
            board_auth.audit("denied", device=did, action="GET term-ws", outcome="origin")
            return _plain(handler, 403, "bad origin")
    elif mode == "observe":
        try:
            f, dev = board_auth.facts_of(handler, "GET")
            did = dev["id"] if dev else None
            for kl, name in (("owner", "term-view"), ("sensitive", "term-type")):
                v = board_auth.decide(dict(f, klass=kl))
                if v != "allow":
                    board_auth.audit("would-" + v, device=did, action=f"GET {name}")
        except Exception:
            pass
    if not login:
        return _plain(handler, 407, "no Tailscale login")  # what ttyd itself says to a request without the header
    if not _SLOTS.acquire(blocking=False):
        return _plain(handler, 503, "too many terminals open")
    up = None
    try:
        try:
            up = socket.create_connection(_target(), timeout=CONNECT_SECS)
            up.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
            up.sendall(_head(handler, ws, login))
        except OSError:
            if up:
                _bye(up)
            return _plain(handler, 502, "the terminal service is not running")
        handler.close_connection = True
        cli = handler.connection
        cli.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        head = _read_head(up)
        if head is None:
            return _plain(handler, 502, "the terminal service did not answer")
        cli.settimeout(SEND_SECS)
        head = _frame_head(head)
        cli.sendall(head)
        status = head.split(b"\r\n", 1)[0].split(b" ")[1:2]
        if ws and status == [b"101"]:
            started_on = mode == "on"

            def watch():
                if board_auth.mode() != "on":
                    return "type"  # off / observe: no checks (the flag is re-read every second)
                if not started_on:
                    return "deny"  # opened unchecked while off/observe: cut, the client reconnects through the check
                try:
                    return _state(handler)[0]
                except Exception:
                    return "deny"

            def keys():
                try:
                    if did:
                        board_auth.stepup_touch(did)
                except Exception:
                    pass

            why = _pipe(handler, up, filtered=started_on, tok_state=watch, on_keys=keys if started_on else None)
            if why == "cut":
                board_auth.audit("term-cut", outcome="closed")
            return None
        # a plain HTTP answer: relay it to the end (bounded), then close
        total = len(head)
        up.settimeout(SEND_SECS)
        while total < MAX_BODY:
            chunk = up.recv(65536)
            if not chunk:
                break
            total += len(chunk)
            cli.sendall(chunk)
        return None
    except OSError:
        return None
    finally:
        _SLOTS.release()
        if up:
            _bye(up)
