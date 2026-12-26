"""board_telegram: Telegram inbound for Claude Control (0.67.0, pass B of retiring the legacy-bridge).

The poller (`claude-telegram`) long-polls the Bot API for messages from ONE chat, saves what the owner sends (photo,
document, video, audio, voice, with caption; plain text as a note) into Files as items "from you", and answers a few
commands (/sessions, /reconnect <project>, /help) through the server-reconnect file spool. Ported from legacy-bridge
bridge/daemon.py (read only); what is different on purpose:

- the token and chat id come from board_notify.tg_env_file() (~/.config/claude-board/telegram.env), never from chat;
- strictly locked: an update from any other chat is dropped and COUNTED, never answered, never stored, its id never logged;
- the offset is persisted atomically; a file already in Files (same Telegram file_unique_id) is never saved twice;
- a 409 (another poller on the same bot) backs off and shows in `claude-control health`, never a hot loop;
- the token never reaches a log line, the health file or a reply (every message passes scrub).

State: <state dir>/telegram-offset (state dir = BOARD_STATE_DIR or ~/.local/state/claude-board); the heartbeat
<store root>/.telegram-inbound (a unix time, what board_health.inbound_state reads) and its details beside it in
<store root>/.telegram-inbound.json (last update, dropped-foreign count, last error CLASS, never a message or a token).
"""
import json
import os
import re
import secrets
import time
import urllib.error
import urllib.request

import board_notify
import board_store as bs

API = os.environ.get("BOARD_TELEGRAM_API") or "https://api.telegram.org"
MAX_DOWNLOAD = 20 * 1024 * 1024          # Telegram's getFile cap for bots
POLL_TIMEOUT = 50
BEAT_EVERY = 30                          # seconds: the heartbeat is rewritten at least this often, even in a back-off
PROJECT_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*(--[a-z0-9_-]+)?$")
HELP = ("Claude Control:\n"
        "Send me a photo, file, voice note or text and it lands in Files.\n"
        "/sessions - list projects and whether each is alive\n"
        "/reconnect <project> - (re)start that project's session\n"
        "/help - this message")
COMMANDS = [{"command": "sessions", "description": "List Claude sessions and their state"},
            {"command": "reconnect", "description": "Restart a session: /reconnect <project>"},
            {"command": "help", "description": "What I can do"}]
MEDIA = ("document", "video", "audio", "voice", "animation", "video_note")


class ApiError(Exception):
    def __init__(self, code, desc="", retry_after=None):
        super().__init__(f"HTTP {code}: {desc}")
        self.code, self.desc, self.retry_after = code, desc, retry_after


class NetError(Exception):
    pass


def api_base():
    """The Bot API base (BOARD_TELEGRAM_API overrides it, for tests), read at call time."""
    return (os.environ.get("BOARD_TELEGRAM_API") or API).rstrip("/")


def state_dir():
    return os.environ.get("BOARD_STATE_DIR") or os.path.expanduser("~/.local/state/claude-board")


def spool_dir():
    return os.environ.get("BOARD_RECONNECT_SPOOL") or os.path.expanduser("~/.local/state/claude-board/reconnect-spool")


def _atomic(path, text):
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    tmp = f"{path}.tmp{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


class Stopped(BaseException):
    """Raised by Poller.interrupt() to leave an idle long poll. Not an Exception, so no handler in between swallows it."""


class Poller:
    def __init__(self, token, chat_id, spool=None, base_url="", sleep=time.sleep, log=None, spool_timeout=20.0):
        self.token, self.chat_id = token, int(chat_id)
        self.spool, self.base_url = spool or spool_dir(), base_url.rstrip("/")
        self.sleep, self.spool_timeout = sleep, spool_timeout
        self._log = log or (lambda s: print(s, flush=True))
        self.offset_file = os.path.join(state_dir(), "telegram-offset")
        self.beat_file = os.path.join(bs.root(), ".telegram-inbound")
        self.status_file = self.beat_file + ".json"
        st = self._read_status()
        self.dropped = int(st.get("dropped_foreign") or 0)
        self.handled = int(st.get("handled") or 0)
        self.last_update = st.get("last_update")
        self.last_error, self.last_error_at = st.get("last_error") or "", st.get("last_error_at")
        self.fail = 0

    # ---- plumbing
    def scrub(self, text):
        t = str(text).replace(self.token, "<token>")
        return re.sub(r"bot\d+:[A-Za-z0-9_-]{20,}", "bot<token>", t)[:300]

    def log(self, msg):
        self._log("telegram: " + self.scrub(msg))

    def call(self, method, params=None, timeout=30):
        req = urllib.request.Request(f"{api_base()}/bot{self.token}/{method}", data=json.dumps(params or {}).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            with board_notify._TG_OPENER.open(req, timeout=timeout) as r:
                body = json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                body = json.loads(e.read() or b"{}")
            except ValueError:
                body = {}
            ra = (body.get("parameters") or {}).get("retry_after") or e.headers.get("Retry-After")
            try:
                ra = float(ra) if ra is not None else None
            except ValueError:
                ra = None
            raise ApiError(e.code, str(body.get("description") or ""), ra)
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise NetError(type(e).__name__)
        if not body.get("ok"):
            raise ApiError(int(body.get("error_code") or 400), str(body.get("description") or ""), (body.get("parameters") or {}).get("retry_after"))
        return body.get("result")

    def download(self, remote_path, dest):
        req = urllib.request.Request(f"{api_base()}/file/bot{self.token}/{remote_path}")
        try:
            with board_notify._TG_OPENER.open(req, timeout=120) as r, open(dest, "wb") as out:
                n = 0
                while True:
                    b = r.read(1 << 20)
                    if not b:
                        return n
                    n += len(b)
                    if n > MAX_DOWNLOAD + 1024:
                        raise ApiError(413, "too big")
                    out.write(b)
        except urllib.error.HTTPError as e:
            raise ApiError(e.code, "download")
        except (urllib.error.URLError, OSError) as e:
            raise NetError(type(e).__name__)

    def say(self, text):
        try:
            self.call("sendMessage", {"chat_id": self.chat_id, "text": text[:4000]})
        except (ApiError, NetError) as e:
            self.log(f"reply failed (non-fatal): {type(e).__name__}")

    # ---- state
    def _read_status(self):
        try:
            with open(self.status_file, encoding="utf-8") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def beat(self):
        try:
            _atomic(self.status_file, json.dumps({"at": time.time(), "last_update": self.last_update, "dropped_foreign": self.dropped,
                                                  "handled": self.handled, "last_error": self.last_error, "last_error_at": self.last_error_at}))
            _atomic(self.beat_file, f"{time.time():.3f}\n")
        except OSError as e:
            self.log(f"heartbeat write failed: {type(e).__name__}")

    def error(self, cls):
        self.last_error, self.last_error_at = cls, time.time()
        self.beat()

    stopped = staticmethod(lambda: False)   # run() points this at its stop(), so SIGTERM ends a back-off wait at once
    idle = False                            # True only while the long poll is waiting: the one place a stop may cut in

    def interrupt(self):
        """For the signal handler, after it has set its stop flag. A handler that only sets a flag does not end the long
        poll (Python resumes the read), so a stop took up to POLL_TIMEOUT seconds. Raising here ends it at once: nothing
        was taken from the queue, so nothing is lost. An update being handled is never cut short: run() sees the flag."""
        if self.idle:
            raise Stopped()

    def wait(self, secs):
        end = time.time() + secs
        while not self.stopped():
            self.beat()
            left = end - time.time()
            if left <= 0:
                return
            self.sleep(min(left, BEAT_EVERY))

    def read_offset(self):
        try:
            with open(self.offset_file, encoding="utf-8") as f:
                return int(f.read().strip())
        except (OSError, ValueError):
            return None

    def write_offset(self, n):
        try:
            _atomic(self.offset_file, str(n))
        except OSError as e:
            self.log(f"could not persist offset: {type(e).__name__}")

    # ---- commands
    def spool_call(self, action, project=None):
        reqd, resd = os.path.join(self.spool, "req"), os.path.join(self.spool, "res")
        try:
            os.makedirs(reqd, exist_ok=True)
        except OSError as e:
            return {"ok": False, "error": f"spool unavailable: {type(e).__name__}"}
        rid = secrets.token_hex(8)
        body = {"id": rid, "action": action}
        if project is not None:
            body["project"] = project
        try:
            tmp = os.path.join(reqd, f".{rid}.tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(body, f)
            os.replace(tmp, os.path.join(reqd, f"{rid}.json"))
        except OSError as e:
            return {"ok": False, "error": f"spool unavailable: {type(e).__name__}"}
        res = os.path.join(resd, f"{rid}.json")
        end = time.time() + self.spool_timeout
        while time.time() < end:
            if os.path.exists(res):
                try:
                    with open(res, encoding="utf-8") as f:
                        out = json.load(f)
                except (OSError, ValueError):
                    out = None
                try:
                    os.unlink(res)
                except OSError:
                    pass
                return out
            time.sleep(0.3)
        return {"ok": False, "error": "timed out waiting for the reconnect service (is it running?)"}

    @staticmethod
    def fmt_sessions(res):
        if not res or not res.get("ok"):
            return f"Could not list sessions: {(res or {}).get('error', 'no response')}"
        lines = ["Claude sessions:"]
        for p in res.get("projects", []):
            dot = "🟢" if p.get("alive") else ("🟠" if p.get("exists") else "⚪")
            state = "alive" if p.get("alive") else ("dead (bare shell)" if p.get("exists") else "no session")
            lines.append(f"{dot} {p.get('project')} - {state}")
        return "\n".join(lines)

    def command(self, text):
        parts = text.split()
        cmd = parts[0].lower().lstrip("/").split("@")[0]
        if cmd in ("help", "start"):
            self.say(HELP)
        elif cmd == "sessions":
            self.say(self.fmt_sessions(self.spool_call("sessions")))
        elif cmd == "reconnect":
            if len(parts) < 2:
                self.say("usage: /reconnect <project>   (see /sessions for names)")
            elif not PROJECT_RE.match(parts[1]):
                self.say("That is not a project id (lower-case letters, digits, - and _ only; see /sessions).")
            else:
                proj = parts[1]
                self.say(f"Reconnecting {proj}...")
                res = self.spool_call("reconnect", proj)
                if res and res.get("ok"):
                    self.say(f"{proj}: {res.get('action')}" + (" - alive" if res.get("alive") else " - starting..."))
                else:
                    self.say(f"{proj}: {(res or {}).get('error', 'failed')}")
        else:
            self.say("Unknown command.\n" + HELP)

    # ---- inbound items
    @staticmethod
    def extract(msg):
        """(file_id, unique_id, suggested name, size) of the message's media (the largest photo size), or None."""
        stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(msg.get("date") or time.time()))
        if msg.get("photo"):
            p = max(msg["photo"], key=lambda x: x.get("file_size") or x.get("width", 0) * x.get("height", 0))
            return p["file_id"], p.get("file_unique_id") or p["file_id"], f"photo_{stamp}.jpg", p.get("file_size") or 0
        defaults = {"video": "mp4", "audio": "mp3", "voice": "ogg", "animation": "mp4", "video_note": "mp4", "document": "bin"}
        for kind in MEDIA:
            o = msg.get(kind)
            if isinstance(o, dict) and o.get("file_id"):
                return o["file_id"], o.get("file_unique_id") or o["file_id"], o.get("file_name") or f"{kind}_{stamp}.{defaults[kind]}", o.get("file_size") or 0
        return None

    def have(self, key):
        for m in bs.all_items():
            if m.get("dir") == "in" and (m.get("tg") or {}).get("unique") == key:
                return m
        return None

    def tag(self, m, key, msg, upd_id):
        bs.update(m["id"], lambda x: x.update(via="telegram", tg={"unique": key, "message_id": msg.get("message_id"), "update_id": upd_id}))

    def receipt(self, m):
        t = f"Saved to Files: {m.get('name')}"
        return t + (f"\n{self.base_url}/s/{m['id']}" if self.base_url else "")

    def message(self, upd):
        msg = upd["message"]
        chat = (msg.get("chat") or {}).get("id")
        if chat != self.chat_id:
            self.dropped += 1
            self.log("dropped an update from another chat")
            return
        self.last_update = time.time()
        self.handled += 1
        text = (msg.get("text") or "").strip()
        if text.startswith("/"):
            return self.command(text)
        caption = bs.clean_text(msg.get("caption") or "", 500)
        media = self.extract(msg)
        if media is None:
            if not text:
                return
            key = f"msg{msg.get('message_id')}"
            if self.have(key):
                return
            m = bs.receive_text(text=text, device="")
            self.tag(m, key, msg, upd["update_id"])
            self.say(self.receipt(m))
            return
        file_id, key, name, size = media
        dup = self.have(key)
        if dup:
            self.say(f"Already in Files: {dup.get('name')}")
            return
        if size and size > MAX_DOWNLOAD:
            self.say(f"That file is {size // (1024 * 1024)} MB. Telegram only lets bots download files up to 20 MB, so send a smaller one.")
            return
        try:
            info = self.call("getFile", {"file_id": file_id})
        except ApiError as e:
            if e.code == 400:
                self.say("I could not fetch that file from Telegram (too big, over 20 MB, or expired).")
                return
            raise
        remote = (info or {}).get("file_path")
        if not remote:
            self.say("I could not fetch that file from Telegram.")
            return
        if name.endswith(".bin"):
            ext = os.path.splitext(remote)[1]
            if ext:
                name = os.path.splitext(name)[0] + ext
        tmp = bs.receive_tmp()
        try:
            self.download(remote, tmp)
            m = bs.receive(tmp, name, caption, "", "", "share")
        except ApiError as e:
            bs.unlink(tmp)
            if e.code in (400, 404, 413):
                self.say("I could not download that file from Telegram.")
                return
            raise
        except NetError:
            bs.unlink(tmp)
            raise
        except bs.BadInput as e:
            self.say(f"Files did not take that: {e}")
            return
        except bs.StoreError as e:
            self.log(f"store error: {type(e).__name__}")
            self.say("Files could not save that (the store failed). I will not retry it.")
            return
        self.tag(m, key, msg, upd["update_id"])
        self.say(self.receipt(m))
        self.log(f"saved item {m['id']} ({m.get('size')} bytes)")

    # ---- the loop
    def start(self, skip_backlog=False):
        try:
            self.call("setMyCommands", {"commands": COMMANDS})
        except (ApiError, NetError) as e:
            self.log(f"setMyCommands failed (non-fatal): {type(e).__name__}")
        if self.read_offset() is None and skip_backlog:
            try:
                last = self.call("getUpdates", {"offset": -1, "timeout": 0, "allowed_updates": ["message"]})
                if last:
                    self.write_offset(last[-1]["update_id"] + 1)
                    self.log("--skip-backlog: started after the newest waiting update")
            except (ApiError, NetError) as e:
                self.log(f"--skip-backlog failed: {type(e).__name__}")

    def cycle(self):
        """One getUpdates round. Returns the seconds to back off before the next one (0 = none)."""
        self.beat()
        off = self.read_offset()
        params = {"timeout": POLL_TIMEOUT, "allowed_updates": ["message"]}
        if off is not None:
            params["offset"] = off
        try:
            self.idle = True
            try:
                updates = self.call("getUpdates", params, timeout=POLL_TIMEOUT + 8)
            finally:
                self.idle = False
        except ApiError as e:
            self.fail += 1
            if e.code == 409:
                self.error("Conflict409")
                self.log("another poller is using this bot (HTTP 409); backing off")
                return min(300, 30 * self.fail)
            if e.code == 429:
                self.error("RateLimited429")
                return min(300, float(e.retry_after or 30))
            self.error(f"HTTP{e.code}")
            self.log(f"getUpdates failed: HTTP {e.code}")
            return min(60, 2 ** self.fail)
        except NetError as e:
            self.fail += 1
            self.error(str(e))
            self.log(f"getUpdates network error ({e}); backing off")
            return min(60, 2 ** self.fail)
        self.fail = 0
        self.last_error = ""
        delay = 0
        for upd in updates or []:
            try:
                if upd.get("message"):
                    self.message(upd)
            except (ApiError, NetError) as e:
                # the same update is tried again next round; the offset does not move
                self.error(type(e).__name__ if isinstance(e, NetError) else f"HTTP{e.code}")
                self.log(f"update could not be finished ({type(e).__name__}); will retry")
                delay = 5
                break
            except Exception as e:  # noqa: BLE001: one bad update never stops the poller
                self.error(type(e).__name__)
                self.log(f"dropped one update after {type(e).__name__}")
            self.write_offset(upd["update_id"] + 1)
        self.beat()
        return delay

    def run(self, skip_backlog=False, once=False, stop=lambda: False):
        self.start(skip_backlog)
        self.stopped = stop
        try:
            while not stop():
                delay = self.cycle()
                if once:
                    return
                if delay:
                    self.wait(delay)
        except Stopped:
            pass
