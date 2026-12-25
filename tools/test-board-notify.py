#!/usr/bin/env python3
"""Share notifications and receipts (board_notify.py, claude-control --notify/--wait/status, the seen receipt; 0.35.0).
Throwaway store and board (fake HOME, BOARD_NO_PUSH for the board, BOARD_OWNER_LOGIN); every sender is mocked, so
nothing reaches a real phone or Telegram; never touches real tmux or the real store.

Proves: a file still changing is not notified until it has been the same for two polls >= 3 s apart; one ping per
version (a burst of versions is one ping, for the last); a restarted notifier never pings again (receipts persist);
old un-notified items are left alone; the push payload (title, body, tag, url /s/<id>) and its receipt; BOARD_NO_PUSH
and no subscriptions record failed receipts; Telegram always sends a document (pictures too), with title, caption
and board link, reads only the two env names, and never lets the token into a receipt; failures become receipts;
--wait prints DELIVERED (0) / NOT DELIVERED (1) / NOT DELIVERED on timeout (4); bad --notify and --wait with none are
exit 2; status prints receipts; the board runs the notifier; the seen route and /s/<id> are owner only and audited."""
import json, os, shutil, socket, subprocess, sys, tempfile, threading, time, urllib.request, urllib.error

HERE = os.path.dirname(os.path.realpath(__file__))
BIN = os.path.join(HERE, "..", "server", "bin")
sys.path.insert(0, BIN)
fails = 0


def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1


work = tempfile.mkdtemp(prefix="board-notify-")
home = os.path.join(work, "home")
os.makedirs(os.path.join(home, ".claude", "sessions"))
os.environ["HOME"] = home
os.environ["BOARD_SHARES_DIR"] = os.path.join(work, "store")
os.environ["BOARD_URL"] = "https://board.test"
os.environ["BOARD_TELEGRAM_ENV"] = os.path.join(work, "no-such.env")
os.environ.pop("BOARD_NO_PUSH", None)
import board_store as bs  # noqa: E402
import board_notify as bn  # noqa: E402
import board_push  # noqa: E402

# nothing may leave this machine: the real senders are replaced before anything runs
SENT = []
board_push.send_all = lambda msg: SENT.append(("push-real", msg)) or [201]
board_push.load_subs = lambda: [{"endpoint": "https://fcm.googleapis.com/x"}]
bn.tg_post = lambda *a, **k: (_ for _ in ()).throw(AssertionError("real Telegram sender called"))


def mk(name, data):
    p = os.path.join(work, "src", name)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode())
    return p


CALLS = []


def fake(name, ok=True, err=None):
    def send(m):
        CALLS.append((name, m["id"], m["versions"]))
        return {"ok": ok, "n": 1 if ok else 0, **({"err": err} if err else {})}
    return send


try:
    # ---------------- stable-file gating, one ping per version ----------------
    N = bn.Notifier(senders={"push": fake("push"), "telegram": fake("telegram")}, stable=3)
    t0 = time.time()
    m = bs.put(mk("grow.log", "line 1\n"), "growing", "proj-n")
    fp = bs.file_of(m)
    N.tick(t0)
    check("a new item is not sent on the first look", CALLS == [])
    with open(fp, "a") as f:  # still being written
        f.write("line 2\n")
    N.tick(t0 + 3.1)
    check("a file that changed since the last poll is not sent", CALLS == [])
    N.tick(t0 + 4)
    check("…nor one stable for less than 3 s", CALLS == [])
    N.tick(t0 + 6.2)
    check("once stable for 3 s across two polls it is sent, once, by its backend (push by default)", CALLS == [("push", m["id"], 1)], str(CALLS))
    rc = bs.get(m["id"]).get("notified") or {}
    check("the receipt is kept in meta.json for that version", rc.get("v") == 1 and rc.get("sha256") == m["sha256"] and rc["push"]["ok"] is True
          and rc["push"]["n"] == 1 and rc["push"]["at"] > 0 and "telegram" not in rc, json.dumps(rc))
    for k in range(5):
        N.tick(t0 + 10 + 4 * k)
    check("it is never sent again", len(CALLS) == 1, str(CALLS))
    N2 = bn.Notifier(senders={"push": fake("push"), "telegram": fake("telegram")}, stable=3)
    for k in range(3):
        N2.tick(t0 + 40 + 4 * k)
    check("a restarted notifier does not ping again (the receipt persists)", len(CALLS) == 1, str(CALLS))
    CALLS.clear()
    s = bs.put(mk("page.html", "<title>Page</title>1"), "v1", "proj-n", slug="pg", notify=["push", "telegram"])
    N.tick(t0)
    N.tick(t0 + 3.5)
    check("an item asked for push and telegram goes to both", sorted(c[0] for c in CALLS) == ["push", "telegram"], str(CALLS))
    CALLS.clear()
    for i in (2, 3, 4):  # a burst of versions between polls
        mk("page.html", f"<title>Page</title>{i}")
        s = bs.put(os.path.join(work, "src", "page.html"), slug="pg")
        N.tick(t0 + 5 + i * 0.5)
    check("a new version keeps the item's backends", s["notify"] == ["push", "telegram"] and s["versions"] == 4)
    N.tick(t0 + 12)
    check("a burst of versions is one ping per backend, for the last", sorted(CALLS) == [("push", s["id"], 4), ("telegram", s["id"], 4)], str(CALLS))
    CALLS.clear()
    mk("page.html", "<title>Page</title>5")
    s5 = bs.put(os.path.join(work, "src", "page.html"), slug="pg")
    N.tick(t0 + 20)
    N.tick(t0 + 23.5)
    check("…and the next version is pinged again", len(CALLS) == 2 and all(c[2] == 5 for c in CALLS), str(CALLS))
    CALLS.clear()
    q = bs.put(mk("quiet.txt", "q"), notify=[])
    N.tick(t0)
    N.tick(t0 + 4)
    check("--notify none: never sent, no receipt", not any(c[1] == q["id"] for c in CALLS) and "notified" not in bs.get(q["id"]))
    old = bs.put(mk("old.txt", "o"))
    bs.update(old["id"], lambda mm: mm.update(updated=time.time() - 3600, created=time.time() - 3600))
    N.tick()
    N.tick(time.time() + 4)
    check("an old item never notified (board down, or older than 0.35.0) is left alone", not any(c[1] == old["id"] for c in CALLS), str(CALLS))
    CALLS.clear()
    boom = bn.Notifier(senders={"push": lambda m: 1 / 0}, stable=3)
    b = bs.put(mk("boom.txt", "b"))
    boom.tick(t0)
    boom.tick(t0 + 3.5)
    r = bs.get(b["id"])["notified"]["push"]
    check("a backend that crashes becomes a failed receipt, not a dead thread", r["ok"] is False and r["err"] == "ZeroDivisionError", str(r))
    # a newer version arriving while the old one is being sent: the old receipt is not written over it
    raced = bs.put(mk("race.txt", "r1"), slug="race")
    def slow(m):
        mk("race.txt", "r2")
        bs.put(os.path.join(work, "src", "race.txt"), slug="race")
        return {"ok": True, "n": 1}
    rn = bn.Notifier(senders={"push": slow}, stable=3)
    rn.tick(t0)
    rn.tick(t0 + 3.5)
    check("a receipt is never recorded against a newer version", "notified" not in bs.get(raced["id"]) and bs.get(raced["id"])["versions"] == 2)

    # ---------------- the push backend ----------------
    SENT.clear()
    pm = bs.put(mk("shot.png", b"\x89PNG push"), "look at this", "proj-n", title="A capture")
    r = bn.send_push(pm)
    msg = SENT[-1][1] if SENT else {}
    check("push: title, body, tag and a url that opens the item", msg.get("title") == "Shared: A capture" and msg.get("body") == "look at this"
          and msg.get("url") == f"/files/i/{pm['id']}" and msg.get("tag") == f"share-{pm['id']}" and msg.get("ts", 0) > 0, json.dumps(msg))
    check("push: the receipt counts the devices that accepted it", r == {"ok": True, "n": 1}, str(r))
    board_push.send_all = lambda msg: [410, 0]
    r = bn.send_push(pm)
    check("push: no device accepted it -> a failed receipt with the codes", r["ok"] is False and r["n"] == 0 and "[410, 0]" in r["err"], str(r))
    board_push.load_subs = lambda: []
    r = bn.send_push(pm)
    check("push: no subscribed device -> a failed receipt saying so", r["ok"] is False and "alerts" in r["err"], str(r))
    board_push.load_subs = lambda: [{"endpoint": "https://fcm.googleapis.com/x"}]
    board_push.send_all = lambda msg: SENT.append(("push-real", msg)) or [201]
    SENT.clear()
    os.environ["BOARD_NO_PUSH"] = "1"
    r1, r2 = bn.send_push(pm), bn.send_telegram(pm)
    os.environ.pop("BOARD_NO_PUSH")
    check("BOARD_NO_PUSH: nothing is sent, both backends record why", SENT == [] and not r1["ok"] and not r2["ok"]
          and "BOARD_NO_PUSH" in r1["err"] and "BOARD_NO_PUSH" in r2["err"], str((r1, r2)))
    sw = open(os.path.join(BIN, "pwa", "sw.js")).read()
    check("the service worker opens a /s/ notification in its own window", "startsWith('/s/')" in sw and "openWindow(url)" in sw)
    check("…and a /files/ one in a Files window (reused when open)", "startsWith('/files/')" in sw and "c.navigate(url)" in sw)

    # ---------------- the Telegram backend ----------------
    TOKEN = "123456789:FAKEfakeFAKEfakeFAKEfakeFAKEfake00"
    r = bn.send_telegram(pm, post=lambda *a, **k: {"ok": True})
    check("telegram: not set up (no env file) -> a failed receipt saying so", r["ok"] is False and "not set up" in r["err"], str(r))
    envf = os.path.join(work, "bridge.env")
    with open(envf, "w") as f:
        f.write(f"BRIDGE_BOT_TOKEN={TOKEN}\nBRIDGE_ALLOWED_CHAT_ID=4242\nBRIDGE_AUTH_SECRET=unrelated\n")
    os.environ["BOARD_TELEGRAM_ENV"] = envf
    TG = []

    def tgok(tok, method, fields, file=None, timeout=0):
        TG.append((tok, method, dict(fields), file))
        return {"ok": True, "result": {}}
    r = bn.send_telegram(pm, post=tgok)
    tok, method, fields, file = TG[-1]
    check("telegram: a picture goes as a document (full resolution), to the bridge's chat", r == {"ok": True, "n": 1} and method == "sendDocument"
          and fields["chat_id"] == "4242" and file and file[0] == "shot.png" and file[1] == bs.file_of(pm) and tok == TOKEN, str((method, fields, file)))
    check("telegram: caption = title, caption and the board link", fields["caption"] == f"A capture\nlook at this\nhttps://board.test/s/{pm['id']}", fields["caption"])
    other = bs.put(mk("notes.md", "# n"), "x" * 500, title="T" * 120)
    bn.send_telegram(other, post=tgok)
    cap = TG[-1][2]["caption"]
    check("telegram: any other file is a document too; a long caption is cut, the link kept", TG[-1][1] == "sendDocument" and len(cap) <= 1024
          and cap.endswith(f"/s/{other['id']}"), str(len(cap)))
    small, bn.TG_MAX = bn.TG_MAX, 3
    bn.send_telegram(pm, post=tgok)
    bn.TG_MAX = small
    check("telegram: over 50 MB sends the link instead", TG[-1][1] == "sendMessage" and f"/s/{pm['id']}" in TG[-1][2]["text"] and TG[-1][3] is None)
    r = bn.send_telegram(pm, post=lambda *a, **k: {"ok": False, "description": "Bad Request: chat not found"})
    check("telegram: a refusal is a failed receipt with Telegram's reason", r["ok"] is False and r["err"] == "Telegram said: Bad Request: chat not found", str(r))

    def leaky(tok, *a, **k):
        raise OSError(f"cannot reach https://api.telegram.org/bot{tok}/sendDocument")
    r = bn.send_telegram(pm, post=leaky)
    check("telegram: an error never carries the token", r["ok"] is False and TOKEN not in r["err"] and "OSError" in r["err"], r["err"])
    tn = bn.Notifier(senders={"telegram": lambda m: bn.send_telegram(m, post=leaky)}, stable=3)
    tm = bs.put(mk("tg.txt", "t"), notify=["telegram"])
    tn.tick(t0)
    tn.tick(t0 + 3.5)
    raw = open(os.path.join(bs.root(), tm["id"], "meta.json")).read()
    check("telegram: the failed receipt is stored, without the token", '"telegram"' in raw and TOKEN not in raw and '"ok": false' in raw, raw[:300])
    with open(envf, "w") as f:
        f.write(f"BRIDGE_BOT_TOKEN={TOKEN}\n")
    check("telegram: no chat id -> not set up", "chat id" in bn.send_telegram(pm, post=tgok)["err"])
    check("the page's receipt has no local paths or token", TOKEN not in json.dumps(bs.public(bs.get(tm["id"]))) and work not in json.dumps(bs.public(bs.get(tm["id"]))))
    os.environ["BOARD_TELEGRAM_ENV"] = os.path.join(work, "no-such.env")

    # ---------------- the CLI: --notify, --wait, status ----------------
    cli = os.path.join(BIN, "claude-control")
    cstore = os.path.join(work, "cli-store")
    env = dict(os.environ, BOARD_SHARES_DIR=cstore, BOARD_URL="https://board.test", PATH="/usr/bin:/bin")

    def run(*args, timeout=30):
        r = subprocess.run([cli, *args], capture_output=True, text=True, env=env, cwd=os.path.join(work, "src"), timeout=timeout)
        return r.returncode, r.stdout, r.stderr

    os.environ["BOARD_SHARES_DIR"] = cstore
    MODE = {"ok": True}

    def cli_sender(name):
        def send(m):
            return {"ok": True, "n": 2} if MODE[name] else {"ok": False, "n": 0, "err": f"{name} is down"}
        return send
    MODE.update(push=True, telegram=True)
    stop = threading.Event()
    live = bn.Notifier(senders={"push": cli_sender("push"), "telegram": cli_sender("telegram")}, stable=0.4)

    def loop():
        while not stop.is_set():
            live.tick()
            time.sleep(0.15)
    th = threading.Thread(target=loop, daemon=True)
    th.start()
    code, out, err = run("put", mk("w1.txt", "w1"), "a", "caption", "--title", "Build notes", "--wait", "20")
    lines = out.strip().splitlines()
    check("--wait: DELIVERED: <title>, exit 0", code == 0 and lines[-1] == "DELIVERED: Build notes" and lines[0].startswith("shared: Build notes -> https://board.test/s/"), out + err)
    MODE.update(push=False, telegram=True)
    code, out, err = run("put", mk("w2.txt", "w2"), "--title", "Half", "--notify", "push,telegram", "--wait", "20")
    check("--wait: delivered when at least one backend got it", code == 0 and out.strip().endswith("DELIVERED: Half"), out + err)
    MODE.update(push=False, telegram=False)
    code, out, err = run("put", mk("w3.txt", "w3"), "--title", "Lost", "--notify", "push,telegram", "--wait", "20")
    check("--wait: every backend failed -> NOT DELIVERED (reasons), exit 1", code == 1
          and out.strip().splitlines()[-1] == "NOT DELIVERED: Lost (push: push is down; telegram: telegram is down)", out + err)
    sid3 = out.split("/s/")[1].split()[0]
    code, out, err = run("status", sid3)
    check("status prints each backend's receipt and seen", code == 0 and "push: FAILED" in out and "telegram: FAILED" in out and "(push is down)" in out
          and "seen: not yet" in out and "notify via: push, telegram" in out, out + err)
    code, out, err = run("put", mk("w1.txt", "w1"), "--title", "Build notes", "--wait", "5")
    check("--wait on bytes just shared (the same item) answers from its receipt at once", code == 0 and out.strip().endswith("DELIVERED: Build notes"), out + err)
    stop.set()
    th.join(2)
    t = time.time()
    code, out, err = run("put", mk("w4.txt", "w4"), "--title", "Nobody", "--wait", "1.5")
    check("--wait with no board running: NOT DELIVERED (no receipt …), exit 4, after the wait", code == 4 and time.time() - t >= 1.4
          and out.strip().splitlines()[-1].startswith("NOT DELIVERED: Nobody (no receipt in 1.5 s"), out + err)
    check("--notify none with --wait: exit 2", run("put", mk("w5.txt", "w5"), "--notify", "none", "--wait")[0] == 2)
    check("a bad --notify: exit 2", run("put", mk("w6.txt", "w6"), "--notify", "pigeon")[0] == 2)
    check("--wait 0 or a negative wait: exit 2", run("put", mk("w7.txt", "w7"), "--wait", "0")[0] == 2)
    code, out, err = run("put", mk("w8.txt", "w8"), "--notify", "none")
    sid8 = out.split("/s/")[1].split()[0]
    check("--notify none is kept on the item", code == 0 and bs.get(sid8)["notify"] == [] and "notified: off" in run("status", sid8)[1])
    check("status of an unknown item: exit 2", run("status", "AAAAAAAAAAAA")[0] == 2)
    check("put without --wait prints one line and does not wait", run("put", mk("w9.txt", "w9"))[1].count("\n") == 1)

    # ---------------- the board: notifier running, seen receipts ----------------
    sv_store = os.path.join(home, ".local", "state", "claude-board", "shares")
    os.environ["BOARD_SHARES_DIR"] = sv_store
    senv = {k: v for k, v in os.environ.items() if k not in ("BOARD_SHARES_DIR", "BOARD_TELEGRAM_ENV")}
    senv.update(HOME=home, BOARD_OWNER_LOGIN="owner@test", BOARD_NO_PUSH="1", CLAUDE_ACTIVITY_DIR=os.path.join(home, "act"),
                BOARD_CONTROL_AUDIT=os.path.join(home, "audit.log"), BOARD_NOTIFY_EVERY="0.5")
    a1 = bs.put(mk("seen1.txt", "s1"), "first", "demo-proj", notify=["push", "telegram"])
    a2 = bs.put(mk("seen2.txt", "s2"), "second", "demo-proj")
    sk = socket.socket()
    sk.bind(("127.0.0.1", 0))
    port = sk.getsockname()[1]
    sk.close()
    srv = subprocess.Popen([os.path.join(BIN, "board"), "--serve", f"127.0.0.1:{port}"], env=senv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    OWNER = {"Tailscale-User-Login": "owner@test"}

    def req(path, headers=None, method="GET", body=None):
        r = urllib.request.Request(base + path, headers=headers or {}, method=method, data=body)
        try:
            with urllib.request.urlopen(r, timeout=20) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()

    def post(path, body, headers=OWNER):
        h = dict(headers, **{"X-Board": "1", "Content-Type": "application/json"})
        c, _, b = req(path, h, "POST", json.dumps(body).encode())
        try:
            return c, json.loads(b)
        except ValueError:
            return c, {}

    for _ in range(100):
        try:
            req("/api/control/whoami")
            break
        except OSError:
            time.sleep(0.2)
    try:
        rc = {}
        for _ in range(60):
            rc = (bs.get(a1["id"]) or {}).get("notified") or {}
            if rc:
                break
            time.sleep(0.25)
        check("the board runs the notifier; under BOARD_NO_PUSH it sends nothing and records why", rc.get("v") == 1
              and rc["push"]["ok"] is False and rc["telegram"]["ok"] is False and "BOARD_NO_PUSH" in rc["telegram"]["err"], json.dumps(rc))
        c, j = post("/api/control/shares", {})
        it = {i["id"]: i for i in j.get("items", [])}
        check("the owner's list carries receipts and unseen", c == 200 and it[a1["id"]]["unseen"] is True and it[a1["id"]]["rc"]["push"]["ok"] is False
              and it[a1["id"]]["notify"] == ["push", "telegram"], json.dumps(it.get(a1["id"]))[:300])
        check("a visitor cannot mark anything seen (403)", post("/api/control/shares/seen", {"ids": [a1["id"]]}, {})[0] == 403
              and "seen" not in bs.get(a1["id"]))
        check("…nor another Tailscale user", post("/api/control/shares/seen", {"ids": [a1["id"]]}, {"Tailscale-User-Login": "x@y"})[0] == 403)
        c, j = post("/api/control/shares/seen", {"ids": [a1["id"], "../etc", 7, "AAAAAAAAAAAA"]})
        check("the owner's drawer marks items seen (bad ids ignored)", c == 200 and j["marked"] == [a1["id"]] and bs.get(a1["id"])["seen"]["v"] == 1)
        c, j = post("/api/control/shares/seen", {"ids": [a1["id"]]})
        check("seen twice changes nothing", c == 200 and j["marked"] == [])
        c, j = post("/api/control/shares", {})
        check("…and the list says so", not {i["id"]: i for i in j["items"]}[a1["id"]]["unseen"] and {i["id"]: i for i in j["items"]}[a1["id"]]["seenAt"])
        check("a visitor opening /s/<id> is refused and marks nothing", req(f"/s/{a2['id']}")[0] == 403 and "seen" not in bs.get(a2["id"]))
        check("the owner opening /s/<id> marks it seen", req(f"/s/{a2['id']}", OWNER)[0] == 200 and bs.get(a2["id"]).get("seen", {}).get("v") == 1)
        v2 = bs.put(mk("sl.txt", "1"), slug="sl")
        req("/s/sl", OWNER)
        mk("sl.txt", "2")
        bs.put(os.path.join(work, "src", "sl.txt"), slug="sl")
        check("a new version is unseen again until opened", bs.is_unseen(bs.get(v2["id"])))
        req(f"/s/{v2['id']}/dl", OWNER)
        check("/dl marks it seen too", not bs.is_unseen(bs.get(v2["id"])))
        audit = open(senv["BOARD_CONTROL_AUDIT"]).read()
        check("seen is audited (drawer and opened)", f"share-seen\t1 shown in the drawer: {a1['id']}" in audit and f"share-seen\t{a2['id']} (opened)" in audit
              and f"share-seen\t{v2['id']} (opened /dl)" in audit, audit[-400:])
    finally:
        srv.kill()
finally:
    shutil.rmtree(work, ignore_errors=True)
print("FAIL: %d share notify check(s)" % fails if fails else "OK: all share notify checks passed")
sys.exit(1 if fails else 0)
