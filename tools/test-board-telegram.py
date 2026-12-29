#!/usr/bin/env python3
"""Telegram inbound (board_telegram.py, server/bin/claude-telegram, tools/install-telegram; 0.67.0, pass B).
Everything runs against a FAKE local Telegram HTTP server, a throwaway HOME / store / state dir / reconnect spool and a
temp config file. The real Bot API, the real token, the real tmux and the real store are never touched.

Proves: the chat-id lock (a foreign chat is dropped and counted, never answered, never stored); photo (largest size),
document, voice and caption saved as items from Nell with a sidecar (caption, telegram message id) and deduped by
file_unique_id on a replay; the 20 MB reply; a text note; /sessions, /reconnect and /help through a fake spool (a timeout
and an invalid project id included; Unknown commands get the help); setMyCommands at start; 409 backs off and shows in
health; 429 honours Retry-After; network errors back off exponentially; the offset is persisted and never replayed
(--skip-backlog starts after the newest waiting update, the default processes everything); the heartbeat is read by
`claude-control health`; the token and chat id never appear in logs, replies, the status file or health; the CLI refuses
to start unconfigured; install-telegram --dry-run changes nothing; the unit has no EnvironmentFile; tools/check and the
tests never start the unit."""
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.realpath(__file__))
BIN = os.path.join(HERE, "..", "server", "bin")
sys.path.insert(0, BIN)
fails = 0


def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1


TOKEN = "123456789:AAFakeTokenForTestsOnly_abcdefghijk"
CHAT = 424242424
FOREIGN = 777000111
work = tempfile.mkdtemp(prefix="board-telegram-")
home = os.path.join(work, "home")
os.makedirs(os.path.join(home, ".claude", "sessions"))
os.makedirs(os.path.join(home, ".config", "claude-board"))
STORE = os.path.join(home, ".local", "state", "claude-board", "shares")
STATE = os.path.join(home, ".local", "state", "claude-board")
SPOOL = os.path.join(work, "spool")
envfile = os.path.join(home, ".config", "claude-board", "telegram.env")
with open(envfile, "w") as f:
    f.write(f"BRIDGE_BOT_TOKEN={TOKEN}\nBRIDGE_ALLOWED_CHAT_ID={CHAT}\n")
os.chmod(envfile, 0o600)
os.environ.update(HOME=home, BOARD_SHARES_DIR=STORE, BOARD_NO_PUSH="1", BOARD_STATE_DIR=STATE, BOARD_RECONNECT_SPOOL=SPOOL,
                  BOARD_BRIDGE_INBOX=os.path.join(work, "no-bridge"), BOARD_FILES_INBOX=os.path.join(work, "no-inbox"))
for k in ("BOARD_TELEGRAM_ENV", "CLAUDE_CONTROL_LOG_FILE", "BOARD_URL"):
    os.environ.pop(k, None)


# ---------------------------------------------------------------- a fake Telegram
class Fake:
    updates = []        # every update the "server" holds
    queue = []          # scripted replies for the next getUpdates calls: (status, body, headers)
    files = {}          # file_id -> bytes
    sent = []           # sendMessage texts
    calls = []          # (method, params) without the token
    offsets = []        # the offset each getUpdates asked for (None when absent)
    commands = None


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, body, headers=None):
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if f"/file/bot{TOKEN}/" in self.path:
            data = Fake.files.get(self.path.rsplit("/", 1)[-1])
            if data is None:
                return self.reply(404, {"ok": False})
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        else:
            self.reply(404, {"ok": False})

    def do_POST(self):
        p = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if not self.path.startswith(f"/bot{TOKEN}/"):
            return self.reply(401, {"ok": False, "error_code": 401, "description": "Unauthorized"})
        m = self.path.rsplit("/", 1)[-1]
        Fake.calls.append((m, p))
        if m == "getUpdates":
            Fake.offsets.append(p.get("offset"))
            if Fake.queue:
                code, body, hd = Fake.queue.pop(0)
                return self.reply(code, body, hd)
            off = p.get("offset")
            ups = Fake.updates[-1:] if off == -1 else [u for u in Fake.updates if off is None or u["update_id"] >= off]
            return self.reply(200, {"ok": True, "result": ups})
        if m == "sendMessage":
            Fake.sent.append(p["text"])
            return self.reply(200, {"ok": True, "result": {}})
        if m == "setMyCommands":
            Fake.commands = p["commands"]
            return self.reply(200, {"ok": True, "result": True})
        if m == "getFile":
            fid = p["file_id"]
            if fid == "toobig":
                return self.reply(400, {"ok": False, "error_code": 400, "description": "Bad Request: file is too big"})
            return self.reply(200, {"ok": True, "result": {"file_id": fid, "file_path": fid}})
        self.reply(404, {"ok": False})


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["BOARD_TELEGRAM_API"] = f"http://127.0.0.1:{srv.server_address[1]}"

import board_store as bs  # noqa: E402
import board_telegram as bt  # noqa: E402
import board_health as bh  # noqa: E402

LOG = []
SLEEPS = []


def poller(**kw):
    return bt.Poller(TOKEN, CHAT, spool=SPOOL, sleep=lambda s: SLEEPS.append(s), log=LOG.append, **kw)


def reset():
    Fake.updates, Fake.queue, Fake.sent, Fake.calls, Fake.offsets = [], [], [], [], []
    try:
        os.unlink(os.path.join(STATE, "telegram-offset"))
    except OSError:
        pass


def msg(uid, chat=CHAT, **kw):
    return {"update_id": uid, "message": {"message_id": uid * 10, "date": 1790000000, "chat": {"id": chat}, **kw}}


def items_in():
    return [m for m in bs._all() if m.get("dir") == "in"]


def cli(*args):
    r = subprocess.run([os.path.join(BIN, "claude-control"), *args], capture_output=True, text=True, env=dict(os.environ), timeout=120)
    return r.returncode, r.stdout + r.stderr


class Spool(threading.Thread):
    """Plays the reconnect service: answers every request dropped in req/ with a canned result in res/."""
    def __init__(self):
        super().__init__(daemon=True)
        self.stop, self.seen = False, []

    def run(self):
        reqd, resd = os.path.join(SPOOL, "req"), os.path.join(SPOOL, "res")
        os.makedirs(resd, exist_ok=True)
        while not self.stop:
            try:
                names = [n for n in os.listdir(reqd) if n.endswith(".json") and not n.startswith(".")]
            except OSError:
                names = []
            for n in names:
                with open(os.path.join(reqd, n)) as f:
                    r = json.load(f)
                os.unlink(os.path.join(reqd, n))
                self.seen.append(r)
                if r["action"] == "sessions":
                    out = {"ok": True, "projects": [{"project": "alpha", "alive": True, "exists": True}, {"project": "beta--x", "alive": False, "exists": True},
                                                    {"project": "gamma", "alive": False, "exists": False}]}
                else:
                    out = {"ok": True, "action": "spawned", "alive": False}
                tmp = os.path.join(resd, "." + r["id"] + ".tmp")
                with open(tmp, "w") as f:
                    json.dump(out, f)
                os.replace(tmp, os.path.join(resd, r["id"] + ".json"))
            time.sleep(0.05)


try:
    # ---- the lock
    reset()
    p = poller()
    Fake.updates = [msg(1, FOREIGN, photo=[{"file_id": "p1", "file_unique_id": "u1", "file_size": 10}], caption="mine now"),
                    msg(2, FOREIGN, text="/sessions"), msg(3, FOREIGN, text="hello")]
    Fake.files["p1"] = b"x"
    p.cycle()
    check("1 updates from another chat are dropped and counted, never answered, never stored",
          p.dropped == 3 and Fake.sent == [] and items_in() == [] and not any(c[0] == "getFile" for c in Fake.calls))
    check("…the offset still moves past them, and the log holds no chat id", p.read_offset() == 4 and not any(str(FOREIGN) in x or str(CHAT) in x for x in LOG), str(LOG))

    # ---- photo, document, voice, video with captions
    reset()
    Fake.files.update(a1=b"small", a2=b"LARGE photo bytes", d1=b"%PDF-1.4 doc", v1=b"OggS voice", m1=b"mp4 video")
    Fake.updates = [
        msg(10, photo=[{"file_id": "a1", "file_unique_id": "ua1", "file_size": 5, "width": 90, "height": 90},
                       {"file_id": "a2", "file_unique_id": "ua2", "file_size": 17, "width": 1280, "height": 960}], caption="the front \x07view"),
        msg(11, document={"file_id": "d1", "file_unique_id": "ud1", "file_name": "Report 1.pdf", "file_size": 12}, caption="for Alex"),
        msg(12, voice={"file_id": "v1", "file_unique_id": "uv1", "file_size": 10}),
        msg(13, video={"file_id": "m1", "file_unique_id": "um1", "file_size": 9}, caption="clip")]
    p = poller()
    p.cycle()
    ins = {m["name"]: m for m in items_in()}
    ph = next((m for n, m in ins.items() if n.startswith("photo_")), None)
    check("2 photo (largest size), document, voice and video are saved as items from Nell", len(ins) == 4 and ph and open(bs.file_of(ph), "rb").read() == b"LARGE photo bytes"
          and ("Report 1.pdf" in ins or "Report_1.pdf" in ins) and any(n.startswith("voice_") and n.endswith(".ogg") for n in ins) and any(n.startswith("video_") for n in ins), str(list(ins)))
    check("…caption kept (control characters stripped), seen, not notified, sidecar holds the telegram message id and unique id",
          ph["caption"] == "the front view" and ph["tg"] == {"unique": "ua2", "message_id": 100, "update_id": 10} and ph["via"] == "telegram" and ph["notify"] == []
          and not bs.is_unseen(ph) and next(m for m in items_in() if m["caption"] == "for Alex")["tg"]["message_id"] == 110)
    check("…one-line receipts, 'Saved to Files: <name>', and no link when no base URL is set", len(Fake.sent) == 4 and all(s.startswith("Saved to Files: ") and "http" not in s for s in Fake.sent), str(Fake.sent))
    before = len(bs._all())
    Fake.sent.clear()
    p2 = poller()
    p2.write_offset(0)   # force a replay of every update
    p2.cycle()
    check("3 a replayed update never makes a duplicate (dedupe by file_unique_id)", len(bs._all()) == before and all(s.startswith("Already in Files:") for s in Fake.sent) and len(Fake.sent) == 4, str(Fake.sent))
    check("…the offset is persisted (last update + 1) and read by a new poller", poller().read_offset() == 14)

    # ---- base URL in the receipt only when given
    reset()
    Fake.files["l1"] = b"linked"
    Fake.updates = [msg(20, document={"file_id": "l1", "file_unique_id": "ul1", "file_name": "l.txt", "file_size": 6})]
    poller(base_url="https://files.test/").cycle()
    check("4 a Files link is added only when a base URL is configured", Fake.sent and Fake.sent[0].startswith("Saved to Files: l.txt\nhttps://files.test/s/"), str(Fake.sent))

    # ---- 0.70.0 (review finding 6): a file from Telegram is also in ~/Inbox, like an upload
    reset()
    ibx = tempfile.mkdtemp(prefix="tg-inbox-", dir=work)
    saved_env, saved_def = os.environ.pop("BOARD_FILES_INBOX"), bs.default_inbox
    check("6a the poller's process has no inbox until it asks for one (the cause of the bug)", bs.files_inbox() is None)
    bs.AUTO_INBOX, bs.default_inbox = True, (lambda: ibx)
    try:
        Fake.files["i1"] = b"inbox bytes"
        Fake.updates = [msg(25, document={"file_id": "i1", "file_unique_id": "ui1", "file_name": "from phone.txt", "file_size": 11}, caption="c")]
        poller().cycle()
        mi = next((m for m in items_in() if m["name"].startswith("from")), None)
        got_in = mi and mi.get("inbox")
        check("6b with AUTO_INBOX (claude-telegram sets it) the file is also a plain file in the inbox, its own copy",
              got_in and got_in.startswith(os.path.realpath(ibx)) and open(got_in, "rb").read() == b"inbox bytes"
              and os.stat(got_in).st_nlink == 1 and not os.path.samefile(got_in, bs.file_of(mi)), str(mi and mi.get("inbox")))
        check("6c deleting the item takes the inbox copy with it", bs.delete(mi["id"]) and not os.path.exists(got_in))
    finally:
        bs.AUTO_INBOX, bs.default_inbox = False, saved_def
        os.environ["BOARD_FILES_INBOX"] = saved_env
    src_cli = open(os.path.join(BIN, "claude-telegram"), encoding="utf-8").read()
    check("6d claude-telegram itself turns AUTO_INBOX on", "board_store.AUTO_INBOX = True" in src_cli)

    # ---- oversize
    reset()
    n_before = len(bs._all())
    Fake.updates = [msg(30, document={"file_id": "big", "file_unique_id": "ubig", "file_name": "huge.mov", "file_size": 25 * 1024 * 1024}),
                    msg(31, document={"file_id": "toobig", "file_unique_id": "utb", "file_name": "mystery.bin"})]
    poller().cycle()
    check("5 a file over Telegram's 20 MB gets a short reply and no item (size known or only learned from getFile)",
          len(Fake.sent) == 2 and "25 MB" in Fake.sent[0] and "20 MB" in Fake.sent[0] and "20 MB" in Fake.sent[1] and len(bs._all()) == n_before and sum(1 for c in Fake.calls if c[0] == "getFile") == 1, str(Fake.sent))

    # ---- text note
    reset()
    Fake.updates = [msg(40, text="remember the milk, and the bread"), msg(41, text="/nosuch")]
    poller().cycle()
    note = next((m for m in items_in() if m["name"].endswith(".txt") and "milk" in open(bs.file_of(m)).read()), None)
    check("6 plain text that is not a command becomes a .txt note item from Nell", note is not None and note["tg"]["unique"] == "msg400" and Fake.sent[0].startswith("Saved to Files: "), str(Fake.sent))
    check("…an unknown command gets the help text and is not saved", Fake.sent[1].startswith("Unknown command.") and "/reconnect" in Fake.sent[1])

    # ---- commands through the fake spool
    reset()
    sp = Spool()
    sp.start()
    Fake.updates = [msg(50, text="/sessions"), msg(51, text="/reconnect alpha"), msg(52, text="/reconnect Bad;rm"), msg(53, text="/reconnect"),
                    msg(54, text="/help"), msg(55, text="/reconnect beta--x@MyBot")]
    poller().cycle()
    sp.stop = True
    check("7 /sessions lists projects with their state", any("alpha - alive" in s and "beta--x - dead (bare shell)" in s and "gamma - no session" in s for s in Fake.sent), str(Fake.sent))
    check("…/reconnect <project> sends it through the spool and reports", sp.seen[1] == {"id": sp.seen[1]["id"], "action": "reconnect", "project": "alpha"} and any(s.startswith("alpha: spawned") for s in Fake.sent), str(sp.seen))
    check("…an invalid project id is refused before anything reaches the spool", len(sp.seen) == 2 + 0 and not any(r.get("project") == "Bad;rm" for r in sp.seen)
          and any(s.startswith("That is not a project id") for s in Fake.sent) and any(s.startswith("usage: /reconnect") for s in Fake.sent), str(sp.seen))
    check("…/help prints the help text", any(s.startswith("Claude Control:") and "/sessions" in s for s in Fake.sent))
    reset()
    Fake.updates = [msg(60, text="/sessions")]
    shutil.rmtree(os.path.join(SPOOL, "res"), ignore_errors=True)
    t0 = time.time()
    poller(spool_timeout=1.0).cycle()
    check("8 a spool nobody answers times out with a plain message, not a hang", time.time() - t0 < 5 and any("timed out" in s for s in Fake.sent), str(Fake.sent))
    reset()
    check("9 setMyCommands registers the three commands at start", (poller().start(), Fake.commands)[1] and [c["command"] for c in Fake.commands] == ["sessions", "reconnect", "help"])

    # ---- errors
    reset()
    p = poller()
    Fake.queue = [(409, {"ok": False, "error_code": 409, "description": "Conflict: terminated by other getUpdates request"}, {})]
    d1 = p.cycle()
    Fake.queue = [(409, {"ok": False, "error_code": 409, "description": "Conflict"}, {})]
    d2 = p.cycle()
    inb = bh.inbound_state()
    check("10 HTTP 409 backs off (growing, never a hot loop) and shows in the status as a class", d1 >= 30 and d2 > d1 and p.last_error == "Conflict409" and inb["last_error"] == "Conflict409", f"{d1} {d2} {inb}")
    Fake.queue = [(429, {"ok": False, "error_code": 429, "description": "Too Many Requests", "parameters": {"retry_after": 7}}, {})]
    check("11 HTTP 429 honours Retry-After (body)", p.cycle() == 7)
    Fake.queue = [(429, {"ok": False, "error_code": 429}, {"Retry-After": "11"})]
    check("…and the Retry-After header", p.cycle() == 11)
    p.cycle()
    check("12 the next good round clears the error", p.last_error == "" and p.fail == 0)
    os.environ["BOARD_TELEGRAM_API"] = "http://127.0.0.1:1"
    p = poller()
    ds = [p.cycle(), p.cycle(), p.cycle()]
    os.environ["BOARD_TELEGRAM_API"] = f"http://127.0.0.1:{srv.server_address[1]}"
    check("13 network errors back off exponentially and are recorded by class", ds == [2, 4, 8] and p.last_error in ("URLError", "ConnectionRefusedError"), str(ds) + p.last_error)
    SLEEPS.clear()
    p = poller()
    Fake.queue = [(409, {"ok": False, "error_code": 409}, {})]
    p.run(stop=lambda: sum(SLEEPS) >= 30)
    check("…run() waits out the back-off through sleep (not a hot loop)", SLEEPS and sum(SLEEPS) >= 30, str(SLEEPS))
    SLEEPS.clear()
    p = poller()
    p.stopped = lambda: True
    p.wait(300)
    check("11 (review) a stop request ends a back-off wait at once, not after up to 300 s", SLEEPS == [], str(SLEEPS))
    # a stop signal during the long poll: a handler that only sets a flag is resumed by Python and waits the poll out
    import signal
    p, flag, seen = poller(), [], []
    p.write_offset(7)

    def slow_poll(method, params=None, timeout=30):
        seen.append(method)
        if method == "getUpdates":
            os.kill(os.getpid(), signal.SIGUSR1)
            time.sleep(5)
        return []
    p.call = slow_poll
    old = signal.signal(signal.SIGUSR1, lambda *_: (flag.append(1), p.interrupt()))
    t0 = time.time()
    try:
        p.run(stop=lambda: bool(flag))
    finally:
        signal.signal(signal.SIGUSR1, old)
    took = time.time() - t0
    check("11b a stop signal ends an idle long poll at once and leaves the offset alone",
          took < 2 and seen.count("getUpdates") == 1 and p.read_offset() == 7 and not p.idle, f"{took:.1f}s {seen} {p.read_offset()}")
    p = poller()
    try:
        p.interrupt()
        quiet = True
    except BaseException:  # noqa: BLE001
        quiet = False
    check("11c outside the long poll a stop never cuts in (an update being handled is finished)", quiet)

    # ---- offsets
    reset()
    Fake.updates = [msg(70, text="old one"), msg(71, text="old two")]
    p = poller()
    p.run(once=True)
    check("14 first start with no offset and no flag processes everything Telegram still holds (first poll has no offset)", Fake.offsets[0] is None and p.read_offset() == 72
          and sum(1 for m in items_in() if "old" in (m.get("title") or m.get("caption") or "")) >= 2, str(Fake.offsets))
    Fake.offsets.clear()
    poller().run(once=True)
    check("…a restart resumes at the saved offset and replays nothing", Fake.offsets == [72] and sum(1 for s in Fake.sent if s.startswith("Saved")) == 2, str(Fake.offsets))
    reset()
    Fake.updates = [msg(80, text="stale backlog")]
    n_notes = len(items_in())
    poller().run(skip_backlog=True, once=True)
    check("15 --skip-backlog starts after the newest waiting update: nothing saved, offset = last + 1", len(items_in()) == n_notes and Fake.offsets[0] == -1 and Fake.offsets[1] == 81, str(Fake.offsets))

    # ---- token and chat id never leak
    blob = json.dumps(LOG) + json.dumps(Fake.sent) + open(os.path.join(STORE, ".telegram-inbound.json")).read() + open(os.path.join(STORE, ".telegram-inbound")).read()
    check("16 the token and chat id are in no log line, reply, status file or heartbeat", TOKEN not in blob and str(CHAT) not in blob and "bot" + TOKEN not in blob)
    pp = poller()
    check("…and scrub removes a token-shaped string from an error", TOKEN not in pp.scrub(f"failed https://x/bot{TOKEN}/getUpdates") and "bot<token>" in pp.scrub("https://x/bot123456789:ABCDEFGHIJKLMNOPQRSTUV/getUpdates"))

    # ---- heartbeat and health
    code, out = cli("health")
    check("17 claude-control health shows inbound polling: running, with the last message, dropped count and last error class", "telegram inbound: running" in out and "dropped from other chats" in out and "last error:" in out, out)
    check("…the disk line names the server, with no unfilled placeholder", f"free on {bh.board_util.server_name()}" in out and "@@" not in out, out)
    check("…no token, no chat id anywhere in health (text and --json)", TOKEN not in out and str(CHAT) not in out and TOKEN not in cli("health", "--json")[1] and str(CHAT) not in cli("health", "--json")[1])
    j = json.loads(cli("health", "--json")[1])
    check("…--json carries running, dropped_foreign and last_error", j["telegram"]["inbound"]["running"] is True and j["telegram"]["inbound"]["dropped_foreign"] == 3 and "last_error" in j["telegram"]["inbound"], str(j["telegram"]["inbound"]))
    os.utime(os.path.join(STORE, ".telegram-inbound"), None)
    with open(os.path.join(STORE, ".telegram-inbound"), "w") as f:
        f.write(f"{time.time() - 600}\n")
    check("…a stale heartbeat reads as not running", bh.inbound_state()["state"] == "not running" and "telegram inbound: not running" in cli("health")[1])

    # ---- the program itself
    reset()
    Fake.files["c1"] = b"cli bytes"
    Fake.updates = [msg(90, document={"file_id": "c1", "file_unique_id": "uc1", "file_name": "cli.txt", "file_size": 9})]
    r = subprocess.run([os.path.join(BIN, "claude-telegram"), "--once"], capture_output=True, text=True, env=dict(os.environ), timeout=60)
    check("18 claude-telegram --once reads the config file, saves the file and prints no secret", r.returncode == 0 and any(m["name"] == "cli.txt" for m in items_in())
          and TOKEN not in r.stdout + r.stderr and str(CHAT) not in r.stdout + r.stderr, r.stdout + r.stderr)
    os.environ["BOARD_TELEGRAM_ENV"] = os.path.join(work, "absent.env")
    r = subprocess.run([os.path.join(BIN, "claude-telegram"), "--once"], capture_output=True, text=True, env=dict(os.environ), timeout=60)
    check("19 without a token and chat id it refuses to start (never unlocked)", r.returncode == 2 and "not set up" in r.stderr, r.stderr)
    with open(os.path.join(work, "nochat.env"), "w") as f:
        f.write(f"BRIDGE_BOT_TOKEN={TOKEN}\n")
    os.environ["BOARD_TELEGRAM_ENV"] = os.path.join(work, "nochat.env")
    r = subprocess.run([os.path.join(BIN, "claude-telegram"), "--once"], capture_output=True, text=True, env=dict(os.environ), timeout=60)
    check("…a token without a chat id refuses too, without printing the token", r.returncode == 2 and TOKEN not in r.stdout + r.stderr, r.stderr)
    os.environ.pop("BOARD_TELEGRAM_ENV")

    # ---- install and unit
    env2 = dict(os.environ, XDG_CONFIG_HOME=os.path.join(work, "xdg"))
    r = subprocess.run([os.path.join(HERE, "install-telegram"), "--dry-run"], capture_output=True, text=True, env=env2, timeout=30)
    check("20 install-telegram --dry-run changes nothing and names the config keys (not values)", r.returncode == 0 and "would write" in r.stdout and not os.path.exists(os.path.join(work, "xdg"))
          and "BRIDGE_BOT_TOKEN set" in r.stdout and TOKEN not in r.stdout, r.stdout + r.stderr)
    unit = open(os.path.join(HERE, "..", "systemd", "claude-telegram.service")).read()
    check("21 the unit restarts on failure, uses no EnvironmentFile and runs claude-telegram", "Restart=on-failure" in unit and not any(l.startswith("EnvironmentFile") for l in unit.splitlines()) and "bin/claude-telegram" in unit)
    chk = open(os.path.join(HERE, "check")).read() + open(os.path.join(HERE, "selftest-board")).read()
    check("22 neither the gate nor the selftest starts the unit", "systemctl" not in chk.replace("systemctl --user is-active", ""))
finally:
    srv.shutdown()
    shutil.rmtree(work, ignore_errors=True)

print(f"FAIL: {fails} telegram check(s)" if fails else "OK: all telegram checks passed")
sys.exit(1 if fails else 0)
