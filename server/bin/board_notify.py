"""board_notify: tell the owner when something lands in the share store, and keep the receipts (0.35.0, phase 2 of
docs/plans/2026-11-17-shared-replaces-bridge.md).

A thread in the board polls the store (board_store) every EVERY seconds. Each new item, and each new version of a
slugged one, is notified ONCE, and only after its file has stopped changing: the same (version, sha256, size, mtime)
seen on two polls at least STABLE seconds apart (claude-bridge's "settled" rule). A burst of versions put in quick
succession is one ping, for the last of them.

Backends, per item (meta `notify`, a list; default ["push"]):
- push: board_push.send_all to every subscribed phone/browser, "Shared: <title>", the caption, and a tap opens
  /s/<id> (the service worker opens it in its own window).
- telegram: the claude-bridge bot, as a document (pictures too, so they arrive at full resolution), caption =
  title, caption and board link. The bot token and chat id are read here, server side, from the bridge's own env file
  (BRIDGE_BOT_TOKEN, BRIDGE_ALLOWED_CHAT_ID in ~/.config/claude-board/telegram.env, or BOARD_TELEGRAM_ENV); they never
  reach a page, a log, a receipt or an error message.

0.70.0 fallback: when every chosen way failed (push with no subscribed phone is the usual one) and Telegram is
configured, the notice goes to the owner's Telegram chat as well (the file itself when it is up to 20 MB, else the link),
recorded under "telegram" with fallback: true. `claude-control put --wait` and `tell-owner` then see DELIVERED. An item
that asked for no way at all (--notify none) is left alone.

Receipts go into the item's meta.json (board_store.record_notified, under the store lock): notified = {v, sha256,
at, push: {at, ok, n, err?}, telegram: {...}}. Because they persist, a restarted board never pings again. Versions
older than MAX_AGE that were never notified (the board was down, or the item predates 0.35.0) are left alone, so
turning the notifier on never floods the phone.

BOARD_NO_PUSH (throwaway boards, tests): nothing leaves the server; each backend records a failed receipt saying so.
"""
import http.client
import json
import mimetypes
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.request
import uuid

import board_store

EVERY = float(os.environ.get("BOARD_NOTIFY_EVERY") or 3)
STABLE = 3.0
MAX_AGE = 15 * 60          # a version older than this with no receipt is never notified (no flood on first start)
TG_MAX = 50 * 1024 * 1024  # Telegram bots cannot send bigger files: a link is sent instead
FALLBACK_MAX = 20 * 1024 * 1024  # the fallback sends the file itself only up to this size (else the notice and link)
TG_API = "https://api.telegram.org"


def tg_env_file():
    """BOARD_TELEGRAM_ENV, else Claude Control's own ~/.config/claude-board/telegram.env (the bridge's token and chat
    id were copied there on 20 Nov, same key names; the bridge's own .env went with it on 3 Dec 2026)."""
    return os.environ.get("BOARD_TELEGRAM_ENV") or os.path.expanduser("~/.config/claude-board/telegram.env")


def telegram_config():
    """(token, chat_id, None) or (None, None, reason). Reads only the two names it needs from the env file."""
    path = tg_env_file()
    want = {"BRIDGE_BOT_TOKEN": "", "BRIDGE_ALLOWED_CHAT_ID": ""}
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                k, eq, v = line.strip().partition("=")
                k = k.strip().removeprefix("export ").strip()
                if eq and k in want:
                    want[k] = v.strip().strip('"').strip("'")
    except OSError:
        return None, None, "Telegram is not set up (no telegram.env)"
    tok, chat = want["BRIDGE_BOT_TOKEN"], want["BRIDGE_ALLOWED_CHAT_ID"]
    if not tok:
        return None, None, "Telegram is not set up (no bot token in telegram.env)"
    if not re.fullmatch(r"-?\d{1,20}", chat):
        return None, None, "Telegram is not set up (no chat id in telegram.env)"
    return tok, chat, None


def _scrub(text, token):
    t = str(text)
    if token:
        t = t.replace(token, "<token>")
    return re.sub(r"bot\d+:[A-Za-z0-9_-]{20,}", "bot<token>", t)[:200]


class _FastConn(http.client.HTTPSConnection):
    """Connect to the first address that answers within 10 s, IPv4 first. A half-working IPv6 route to Telegram used to
    hold the notifier (and its heartbeat) for the full two minutes."""

    def connect(self):
        last = None
        infos = sorted(socket.getaddrinfo(self.host, self.port, 0, socket.SOCK_STREAM), key=lambda i: i[0] != socket.AF_INET)
        for fam, typ, proto, _n, addr in infos:
            sock = socket.socket(fam, typ, proto)
            try:
                sock.settimeout(10)
                sock.connect(addr)
                sock.settimeout(self.timeout if isinstance(self.timeout, (int, float)) else None)
                self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
                return
            except OSError as e:
                last = e
                sock.close()
        raise last or OSError("no address for " + str(self.host))


class _FastHTTPS(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_FastConn, req)


_TG_OPENER = urllib.request.build_opener(_FastHTTPS())


def tg_post(token, method, fields, file=None, timeout=120):
    """POST to the Bot API (multipart when a file goes along); returns its JSON reply. The one place that talks
    to Telegram, so tests replace it."""
    url = f"{TG_API}/bot{token}/{method}"
    if file:
        name, fp = file
        b = uuid.uuid4().hex
        head = b"".join(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items())
        ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
        safe = name.replace('"', "")
        with open(fp, "rb") as f:
            data = (head + f'--{b}\r\nContent-Disposition: form-data; name="document"; filename="{safe}"\r\n'
                    f"Content-Type: {ctype}\r\n\r\n".encode() + f.read() + f"\r\n--{b}--\r\n".encode())
        req = urllib.request.Request(url, data=data, method="POST", headers={"Content-Type": f"multipart/form-data; boundary={b}"})
    else:
        req = urllib.request.Request(url, data=json.dumps(fields).encode(), method="POST", headers={"Content-Type": "application/json"})
    try:
        with _TG_OPENER.open(req, timeout=timeout) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read() or b"{}") or {"ok": False, "description": f"HTTP {e.code}"}
        except ValueError:
            return {"ok": False, "description": f"HTTP {e.code}"}


def link_of(m):
    return f"{board_store.board_url()}/s/{m['id']}"


def tg_caption(m):
    """Title, caption and link, within Telegram's 1024 characters (the link always survives)."""
    link = link_of(m)
    text = "\n".join(x for x in (m.get("title") or m.get("name") or "", m.get("caption") or "") if x)
    room = 1024 - len(link) - 1
    if len(text) > room:
        text = text[:room - 1].rstrip() + "…"
    return f"{text}\n{link}" if text else link


def send_push(m):
    if os.environ.get("BOARD_NO_PUSH"):
        return {"ok": False, "n": 0, "err": "notifications are off here (BOARD_NO_PUSH)"}
    import board_push
    if not board_push.load_subs():
        return {"ok": False, "n": 0, "err": "no phone or browser has alerts switched on"}
    msg = {"title": f"Shared: {m.get('title') or m.get('name')}"[:140],
           "body": (m.get("caption") or m.get("project") or m.get("name") or "")[:300],
           "tag": f"share-{m['id']}", "url": f"/files/i/{m['id']}", "ts": int(time.time() * 1000)}
    codes = board_push.send_all(msg)
    n = sum(1 for c in codes if c in (200, 201))
    return {"ok": n > 0, "n": n, **({} if n else {"err": f"no push service accepted it ({codes})"})}


def send_telegram(m, post=None, limit=None):
    if os.environ.get("BOARD_NO_PUSH"):
        return {"ok": False, "n": 0, "err": "notifications are off here (BOARD_NO_PUSH)"}
    post = post or tg_post
    limit = TG_MAX if limit is None else limit
    tok, chat, why = telegram_config()
    if why:
        return {"ok": False, "n": 0, "err": why}
    fp = board_store.file_of(m)
    if not fp:
        return {"ok": False, "n": 0, "err": "the stored file is missing"}
    try:
        if os.path.getsize(fp) > limit:
            r = post(tok, "sendMessage", {"chat_id": chat, "text": tg_caption(m) + f"\n(over {limit // 1048576} MB: open it in Claude Control)",
                                           "disable_web_page_preview": True})
        else:
            r = post(tok, "sendDocument", {"chat_id": chat, "caption": tg_caption(m)}, (m.get("name") or "file", fp))
    except Exception as e:  # network, file: say why, never with the token
        return {"ok": False, "n": 0, "err": _scrub(f"{type(e).__name__}: {e}", tok)}
    if isinstance(r, dict) and r.get("ok"):
        return {"ok": True, "n": 1}
    return {"ok": False, "n": 0, "err": _scrub("Telegram said: " + str((r or {}).get("description") or r), tok)}


def send_text(text, post=None):
    """0.76.0: one plain message to the owner's Telegram chat (the auth notices: a device enrolled, wrong step-up codes).
    No parse mode, no link preview; BOARD_NO_PUSH sends nothing. Returns {ok, err?} and never raises or shows the token."""
    if os.environ.get("BOARD_NO_PUSH"):
        return {"ok": False, "err": "notifications are off here (BOARD_NO_PUSH)"}
    tok, chat, why = telegram_config()
    if why:
        return {"ok": False, "err": why}
    try:
        r = (post or tg_post)(tok, "sendMessage", {"chat_id": chat, "text": str(text)[:1000], "disable_web_page_preview": True})
    except Exception as e:
        return {"ok": False, "err": _scrub(f"{type(e).__name__}: {e}", tok)}
    if isinstance(r, dict) and r.get("ok"):
        return {"ok": True}
    return {"ok": False, "err": _scrub("Telegram said: " + str((r or {}).get("description") or r), tok)}


def send_telegram_fallback(m):
    return send_telegram(m, limit=FALLBACK_MAX)


SENDERS = {"push": send_push, "telegram": send_telegram}


PINS_EVERY = 6  # seconds between "latest matching" pin sweeps (the store walk is cached, so this is cheap)


class Notifier:
    def __init__(self, senders=None, log=None, every=None, stable=STABLE, max_age=MAX_AGE, fallback=None):
        self.fallback = fallback if fallback is not None else (send_telegram_fallback if senders is None else None)
        self.senders = senders or SENDERS
        self.log = log or (lambda m: None)
        self.every = EVERY if every is None else every
        self.stable, self.max_age = stable, max_age
        self.obs = {}  # id -> (signature, first time it was seen like this)

    def _candidates(self, now):
        """Items whose meta.json changed within max_age: one listdir and one stat each (shared with _all())."""
        return board_store.recent(self.max_age + 60, now)

    def tick(self, now=None):
        now = time.time() if now is None else now
        live = set()
        for m in self._candidates(now):
            sid, v, sha = m["id"], int(m.get("versions") or 1), m.get("sha256")
            live.add(sid)
            backends = [b for b in (m.get("notify", board_store.DEFAULT_NOTIFY) or []) if b in self.senders]
            if not backends or int((m.get("notified") or {}).get("v") or 0) == v:
                self.obs.pop(sid, None)
                continue
            if now - float(m.get("updated") or 0) > self.max_age:
                continue
            fp = board_store.file_of(m)
            try:
                st = os.stat(fp) if fp else None
            except OSError:
                st = None
            if not st:
                continue
            sig = (v, sha, st.st_size, st.st_mtime_ns)
            seen = self.obs.get(sid)
            if not seen or seen[0] != sig:
                self.obs[sid] = (sig, now)
                continue
            if now - seen[1] < self.stable:
                continue
            results = {}
            for b in backends:
                try:
                    r = dict(self.senders[b](m))
                except Exception as e:  # a backend's bug is a failed receipt, not a dead thread
                    r = {"ok": False, "n": 0, "err": f"{type(e).__name__}"}
                r.setdefault("at", time.time())
                results[b] = r
            if self.fallback and "telegram" not in results and not any(r.get("ok") for r in results.values()):
                try:
                    r = dict(self.fallback(m))
                except Exception as e:
                    r = {"ok": False, "n": 0, "err": f"{type(e).__name__}"}
                r.setdefault("at", time.time())
                r["fallback"] = True
                results["telegram"] = r
            saved = board_store.record_notified(sid, v, sha, results, now)
            self.obs.pop(sid, None)
            self.log(f"notify: {sid} v{v} -> " + ", ".join(f"{b} {'ok' if r.get('ok') else 'failed'}{' (fallback)' if r.get('fallback') else ''}" for b, r in results.items())
                     + ("" if saved else " (a newer version arrived; not recorded)"))
        for sid in [k for k in self.obs if k not in live]:
            del self.obs[sid]

    def run(self):
        pins_at = 0.0  # the pin sweep is a full store walk: every PINS_EVERY seconds keeps a new pinned build live within a few seconds
        while True:
            try:
                board_store.beat()
            except OSError as e:
                self.log(f"notifier: heartbeat: {e}")
            if time.monotonic() - pins_at >= PINS_EVERY:
                pins_at = time.monotonic()
                try:
                    for m in board_store.sync_pins():  # 0.38.0: "latest matching" pins pick up a newer file
                        self.log(f"pin: {m['id']} [{m.get('slug')}] now v{m.get('versions')} ({m.get('name')})")
                except Exception as e:
                    self.log(f"notifier: pins: {type(e).__name__}: {e}")
            try:  # 0.40.0: the retention rule in ~/.config/claude-board/shares.json, once a day, only when one is set
                got = board_store.retention_due()
                if got:
                    self.log(f"retention: removed {got[0]} item(s), {got[1] / 1048576:.1f} MB")
            except Exception as e:
                self.log(f"notifier: retention: {type(e).__name__}: {e}")
            try:  # 0.46.0: the secret vault: expired entries go, a new one for the owner gets one push (name only)
                import board_secrets
                board_secrets.tick(log=self.log)
            except Exception as e:
                self.log(f"notifier: secrets: {type(e).__name__}")
            try:
                self.tick()
            except Exception as e:  # never let the notifier die; say why
                self.log(f"notifier: {type(e).__name__}: {e}")
            time.sleep(self.every)

    def start(self):
        threading.Thread(target=self.run, daemon=True, name="share-notifier").start()
        return self
