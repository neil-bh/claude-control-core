#!/usr/bin/env python3
"""Received (0.39.0, board_received.py, board_store.receive*, /api/control/receive, /share-target, claude-control inbox|get).
Throwaway store, bridge inbox and board (fake HOME, BOARD_NO_PUSH, BOARD_OWNER_LOGIN); `tmux` and `projid` are STUBS on
PATH that only log, so "Send to session" is proven against a stub pane and never reaches real tmux.

Proves: a received file is a store item (dir in, seen, never notified, 600) with a bridge-inbox copy named the bridge's
way plus its caption sidecar; the size cap; text and link shares become .txt / .url items; the upload route is owner
only and same origin, with the cap (413); the Share-sheet POST is owner only, refuses cross-site, makes items and
redirects to the Received tab; Send to session types one line into the (stub) pane and records it; the manifest has the
share_target; claude-control inbox lists a received item once (UNTRUSTED framing kept) and get copies it out."""
import json, os, re, shutil, socket, subprocess, sys, tempfile, time, urllib.request, urllib.error

HERE = os.path.dirname(os.path.realpath(__file__))
BIN = os.path.join(HERE, "..", "server", "bin")
sys.path.insert(0, BIN)
fails = 0


def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1


work = tempfile.mkdtemp(prefix="board-received-")
home = os.path.join(work, "home")
store = os.path.join(work, "store")
inbox = os.path.join(work, "bridge-inbox")
stub = os.path.join(work, "stub")
tlog = os.path.join(work, "tmux.log")
for d in (os.path.join(home, ".claude", "sessions"), inbox, stub):
    os.makedirs(d)
with open(os.path.join(stub, "tmux"), "w") as f:  # a stub: logs every call, knows one session, never runs tmux
    f.write(f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{tlog}"\ncase "$1" in list-sessions) echo demo-sess;; list-panes) case "$*" in *" -a "*) printf "demo-sess\\tclaude\\n";; esac;; esac\nexit 0\n')
with open(os.path.join(stub, "projid"), "w") as f:
    f.write('#!/bin/sh\n[ "$1" = list ] && echo "demo-sess other-proj"\nexit 0\n')
for n in ("tmux", "projid"):
    os.chmod(os.path.join(stub, n), 0o755)
with open(os.path.join(home, ".claude", "sessions", "1.json"), "w") as f:
    json.dump({"pid": os.getpid(), "tmux": "demo-sess:@1.%77"}, f)
os.environ.update(HOME=home, BOARD_SHARES_DIR=store, BOARD_BRIDGE_INBOX=inbox, BOARD_RECEIVE_MAX=str(64 * 1024), BOARD_FILES_MAX=str(64 * 1024),
                  PATH=stub + os.pathsep + os.environ["PATH"])
import board_store as bs  # noqa: E402

NAME = re.compile(r"^\d{8}T\d{6}Z_[A-Za-z0-9._-]+$")


def tmpf(data):
    t = bs.receive_tmp()
    with open(t, "wb") as f:
        f.write(data)
    return t


try:
    # ---------------- unit ----------------
    m = bs.receive(tmpf(b"\x89PNG one"), "My shot (1).png", "look\nat this", "proj-a", "phone", "upload")
    fp = bs.file_of(m)
    check("a received file is a store item marked in, from the phone, for its project", m["dir"] == "in" and m["from"] == "phone"
          and m["project"] == "proj-a" and m["caption"] == "look at this" and m["via"] == "upload" and fp and open(fp, "rb").read() == b"\x89PNG one", json.dumps(m)[:300])
    check("…seen from the start and never notified (Nell sent it)", m["seen"]["v"] == 1 and m["notify"] == [] and not bs.is_unseen(m))
    check("…file 600, no temp left in the store", oct(os.stat(fp).st_mode & 0o777) == "0o600" and not [n for n in os.listdir(store) if n.startswith(".tmp-")])
    b = m["bridge"]
    check("a copy lands in the bridge inbox, named the bridge's way", b and os.path.dirname(b) == inbox and NAME.match(os.path.basename(b))
          and b.endswith("_My_shot_1.png") and open(b, "rb").read() == b"\x89PNG one", b)
    side = json.load(open(b + ".json"))
    check("…with its caption sidecar (the keys bridge inbox reads)", side["caption"] == "look at this" and side["filename"] == os.path.basename(b)
          and side["saved_as"] == b and side["size_bytes"] == 8 and side["board_id"] == m["id"] and side["from"] == "claude-control-upload"
          and "received_at" in side, json.dumps(side))
    m2 = bs.receive(tmpf(b"\x89PNG two"), "My shot (1).png", "", "", "laptop")
    check("the same name in the same second gets the bridge's _1, never overwrites", m2["bridge"] != b and os.path.isfile(m2["bridge"]) and open(b, "rb").read() == b"\x89PNG one", m2["bridge"])
    check("public() says dir and device; no local paths", (lambda p: p["dir"] == "in" and p["from"] == "phone" and inbox not in json.dumps(p) and store not in json.dumps(p))(bs.public(m)))
    try:
        bs.receive(tmpf(b"x" * (64 * 1024 + 1)), "big.bin")
        ok = False
    except bs.BadInput:
        ok = True
    check("over the cap is refused (and its temp file removed)", ok and not [n for n in os.listdir(store) if n.startswith(".tmp-")])
    try:
        bs.receive(tmpf(b""), "empty.txt")
        ok = False
    except bs.BadInput:
        ok = True
    check("an empty file is refused", ok)
    u = bs.receive_text("A page", "", "https://example.com/x?y=1", "phone")
    body = open(bs.file_of(u)).read()
    check("a shared link becomes a .url item", u["name"].endswith(".url") and "URL=https://example.com/x?y=1" in body and u["caption"] == "A page" and u["via"] == "share", json.dumps(u)[:200])
    u2 = bs.receive_text("", "Read this https://example.org/a", "", "phone")
    check("…also when Android puts the link in the text", u2["name"].endswith(".url") and "URL=https://example.org/a" in open(bs.file_of(u2)).read() and u2["caption"] == "Read this", json.dumps(u2)[:200])
    t = bs.receive_text("Note", "line one\nline two", "", "phone")
    check("plain text becomes a .txt item", t["name"] == "Note.txt" and "line one\nline two" in open(bs.file_of(t)).read())
    for bad in (("", "", ""), ("", "", "javascript:alert(1)")):
        try:
            bs.receive_text(*bad)
            ok = False
        except bs.BadInput:
            ok = True
        check(f"text share refused: {bad!r}", ok)
    os.environ["BOARD_BRIDGE_INBOX"] = os.path.join(work, "nope")
    m3 = bs.receive(tmpf(b"no bridge"), "n.txt")
    os.environ["BOARD_BRIDGE_INBOX"] = inbox
    check("no bridge inbox: the store item still stands", m3["bridge"] == "" and bs.received_path(m3) == bs.file_of(m3))
    lst = bs.listing({"p": ["other"], "g": ""})
    ids = {i["id"] for i in lst["items"]}
    check("a project view still lists received items meant for no project, not another project's", m2["id"] in ids and m["id"] not in ids)
    O = bs.share_origin_ok
    check("share origin guard: cross-site and same-site refused", not O("", "cross-site", "h") and not O("https://h", "same-site", "h"))
    check("…another origin refused, this origin accepted", not O("https://evil", "", "h") and O("https://h", "same-origin", "h") and O("https://h", "", "h"))
    check("…a null/absent Origin only when the user started it", O("null", "none", "h") and O("", "none", "h") and not O("null", "", "h") and not O("", "", "h"))
    man = json.load(open(os.path.join(BIN, "pwa", "manifest.webmanifest")))
    st = man.get("share_target") or {}
    check("the manifest has a POST multipart share_target with files", st.get("action") == "/share-target" and st.get("method") == "POST"
          and st.get("enctype") == "multipart/form-data" and st["params"]["files"][0]["name"] == "files" and st["params"]["text"] == "text")
    fst = (json.load(open(os.path.join(BIN, "pwa", "files-manifest.webmanifest"))).get("share_target") or {})
    check("the Files app's manifest has the same share_target at /files/share-target", fst.get("action") == "/files/share-target" and fst.get("method") == "POST"
          and fst.get("enctype") == "multipart/form-data" and fst["params"]["files"][0]["name"] == "files")

    # ---------------- server ----------------
    senv = dict(os.environ, BOARD_OWNER_LOGIN="owner@test", BOARD_NO_PUSH="1", BOARD_USAGE_SAMPLER="0",
                CLAUDE_ACTIVITY_DIR=os.path.join(home, "act"), BOARD_CONTROL_AUDIT=os.path.join(home, "audit.log"))
    sk = socket.socket()
    sk.bind(("127.0.0.1", 0))
    port = sk.getsockname()[1]
    sk.close()
    srv = subprocess.Popen([os.path.join(BIN, "board"), "--serve", f"127.0.0.1:{port}"], env=senv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    OWNER = {"Tailscale-User-Login": "owner@test"}

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None
    opener = urllib.request.build_opener(NoRedirect)

    def req(path, headers=None, method="GET", body=None):
        r = urllib.request.Request(base + path, headers=headers or {}, method=method, data=body)
        try:
            with opener.open(r, timeout=30) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()

    def up(data, name="pic.png", caption="", project="", headers=None):
        h = {"X-Board": "1", "X-Filename": urllib.parse.quote(name), "X-Caption": urllib.parse.quote(caption),
             "X-Project": urllib.parse.quote(project), "Content-Type": "application/octet-stream", **OWNER, **(headers or {})}
        c, _, b = req("/api/control/receive", h, "POST", data)
        try:
            return c, json.loads(b)
        except ValueError:
            return c, {}

    def form(parts, boundary="BoUnDaRy42"):
        out = b""
        for name, fname, data in parts:
            out += f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"".encode()
            out += (f"; filename=\"{fname}\"\r\nContent-Type: application/octet-stream" if fname is not None else "").encode() + b"\r\n\r\n"
            out += (data if isinstance(data, bytes) else data.encode()) + b"\r\n"
        return out + f"--{boundary}--\r\n".encode(), f"multipart/form-data; boundary={boundary}"

    def share(parts, headers=None):
        body, ct = form(parts)
        h = {"Content-Type": ct, "Sec-Fetch-Site": "none", "User-Agent": "Mozilla/5.0 (Linux; Android 14) Mobile", **OWNER, **(headers or {})}
        return req("/share-target", h, "POST", body)

    def post(path, body, headers=OWNER):
        c, _, b = req(path, dict(headers, **{"X-Board": "1", "Content-Type": "application/json"}), "POST", json.dumps(body).encode())
        try:
            return c, json.loads(b)
        except ValueError:
            return c, {}

    import urllib.parse
    for _ in range(100):
        try:
            req("/api/control/whoami")
            break
        except OSError:
            time.sleep(0.2)
    try:
        c, j = up(b"\x89PNG upload", "board pic.png", "from the board", "demo-sess", {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"})
        it = j.get("item") or {}
        check("the owner sends a file from the Received tab", c == 200 and it.get("dir") == "in" and it.get("from") == "laptop"
              and it.get("project") == "demo-sess" and it.get("desc") == "from the board", json.dumps(j)[:300])
        bm = bs.get(it.get("id", "")) or {}
        check("…its caption sidecar is in the bridge inbox", bool(bm.get("bridge")) and json.load(open(bm["bridge"] + ".json"))["caption"] == "from the board")
        check("…and it opens from /s/<id> for the owner", req(f"/s/{it.get('id')}", OWNER)[2] == b"\x89PNG upload")
        n0 = len(bs.received(999))
        check("a visitor cannot send (403)", up(b"x", headers={"Tailscale-User-Login": "someone@else"})[0] == 403)
        h = {"X-Filename": "a.txt", "Content-Type": "application/octet-stream", **OWNER}
        check("without X-Board (a plain cross-site form) it is refused", req("/api/control/receive", h, "POST", b"x")[0] == 403)
        check("another Origin is refused", up(b"x", headers={"Origin": "https://evil.example"})[0] == 403)
        c, j = up(b"x" * (64 * 1024 + 1))
        check("over the size cap: 413", c == 413 and "MB" in j.get("error", ""), str(c))
        check("a bad project name: 400", up(b"x", project="../etc")[0] == 400)
        check("…and none of the refused ones made an item", len(bs.received(999)) == n0)

        c, hd, _ = share([("title", None, "From my phone"), ("text", None, "a caption"), ("files", "IMG 01.jpg", b"\xff\xd8 jpeg bytes")])
        loc = hd.get("Location", "")
        rid = urllib.parse.parse_qs(loc.partition("?")[2]).get("received", [""])[0]
        sm = bs.get(rid) or {}
        check("Share sheet POST: the file becomes a received item, then a redirect to Files › From you", c == 303 and loc.startswith("/files/from-you?received=")
              and sm.get("via") == "share" and sm.get("from") == "phone" and sm.get("caption") == "From my phone a caption"
              and open(bs.file_of(sm), "rb").read() == b"\xff\xd8 jpeg bytes", f"{c} {loc} {json.dumps(sm)[:200]}")
        c, hd, _ = share([("files", "a.png", b"one"), ("files", "b.png", b"two")])
        got = urllib.parse.parse_qs(hd.get("Location", "").partition("?")[2]).get("received", [""])[0].split(",")
        check("several files in one share: one item each", c == 303 and len(got) == 2 and all(bs.get(i) for i in got), str(got))
        c, hd, _ = share([("title", None, ""), ("text", None, "Look https://example.net/page"), ("url", None, ""), ("files", "", b"")])
        tid = urllib.parse.parse_qs(hd.get("Location", "").partition("?")[2]).get("received", [""])[0]
        tm = bs.get(tid) or {}
        check("a link share (no file) becomes a .url item", c == 303 and tm.get("name", "").endswith(".url") and "URL=https://example.net/page" in open(bs.file_of(tm)).read(), json.dumps(tm)[:200])
        c, hd, _ = share([("title", None, ""), ("text", None, "")])
        check("an empty share redirects with the reason, makes nothing", c == 303 and "rerr=" in hd.get("Location", "") and "received=&" in hd.get("Location", ""), hd.get("Location"))
        n1 = len(bs.received(999))
        check("Share sheet: cross-site POST refused (403)", share([("text", None, "x")], {"Sec-Fetch-Site": "cross-site"})[0] == 403)
        check("…another Origin refused (403)", share([("text", None, "x")], {"Origin": "https://evil.example", "Sec-Fetch-Site": ""})[0] == 403)
        check("…a visitor refused (403)", share([("text", None, "x")], {"Tailscale-User-Login": "someone@else"})[0] == 403)
        check("…over the cap: 413", share([("files", "big.bin", b"x" * (64 * 1024 + 1048576 + 10))])[0] == 413)
        check("…none of those made an item", len(bs.received(999)) == n1)

        open(tlog, "w").close()
        c, j = post("/api/control/received/send", {"id": it["id"], "session": "demo-sess"})
        calls = open(tlog).read()
        line = f"the owner sent you a file: {bm['bridge']} — from the board (for demo-sess)"
        check("Send to session types one line into the session's (stub) pane, then Enter", c == 200 and f"send-keys -t %77 -l -- {line}" in calls
              and "send-keys -t %77 Enter" in calls, f"{c} {json.dumps(j)[:200]} | {calls[-400:]}")
        check("…and records which session it went to", (j.get("item") or {}).get("sentTo", [{}])[-1].get("s") == "demo-sess" and bs.get(it["id"])["sent_to"][-1]["s"] == "demo-sess")
        open(tlog, "w").close()
        check("a visitor cannot send to a session (403), nothing typed", post("/api/control/received/send", {"id": it["id"], "session": "demo-sess"}, {})[0] == 403
              and "send-keys" not in open(tlog).read())
        out = bs.put(os.path.join(BIN, "board_car.py"), "", "x", notify=[])
        check("only a received item can be sent this way (404)", post("/api/control/received/send", {"id": out["id"], "session": "demo-sess"})[0] == 404)
        check("a bad session name: 400; a session not running: 404", post("/api/control/received/send", {"id": it["id"], "session": "a b"})[0] == 400
              and post("/api/control/received/send", {"id": it["id"], "session": "not-running"})[0] == 404 and "send-keys" not in open(tlog).read())
        c, j = post("/api/control/shares", {})
        dirs = {i["id"]: i.get("dir") for i in j.get("items", [])}
        check("the owner's store listing marks received items in, sent ones out", dirs.get(it["id"]) == "in" and dirs.get(out["id"]) == "out")
    finally:
        srv.kill()
        srv.wait()

    # ---------------- CLI ----------------
    cenv = dict(os.environ, BOARD_INBOX_DIRS=inbox)
    r = subprocess.run([os.path.join(BIN, "claude-control"), "inbox", "50"], capture_output=True, text=True, env=cenv)
    o = r.stdout
    check("claude-control inbox keeps the UNTRUSTED framing", r.returncode == 0 and o.startswith("== UNTRUSTED inbox") and "== end inbox ==" in o, o[:300])
    check("…lists a received item once, at its bridge copy, with device, project and id", o.count(os.path.basename(bm["bridge"])) == 1
          and f"id {it['id']}" in o and "from his laptop · for demo-sess" in o and 'note (untrusted): “from the board”' in o, o[:1200])
    check("…its .json sidecar is not listed as a file", f"{bm['bridge']}.json" not in o)
    plain = os.path.join(inbox, "20260101T000000Z_telegram.jpg")
    open(plain, "wb").write(b"tg")
    o = subprocess.run([os.path.join(BIN, "claude-control"), "inbox", "100"], capture_output=True, text=True, env=cenv).stdout
    check("…and still lists what arrived by Telegram", plain in o)
    dest = os.path.join(work, "out")
    os.makedirs(dest)
    r = subprocess.run([os.path.join(BIN, "claude-control"), "get", it["id"], "--out", dest], capture_output=True, text=True, env=cenv)
    check("claude-control get copies a received item out (UNTRUSTED note)", r.returncode == 0 and open(os.path.join(dest, "board_pic.png"), "rb").read() == b"\x89PNG upload"
          and "UNTRUSTED" in r.stdout and "saved: " in r.stdout, r.stdout + r.stderr)
    r = subprocess.run([os.path.join(BIN, "claude-control"), "get", it["id"], "--out", dest], capture_output=True, text=True, env=cenv)
    check("…never overwrites without --force (exit 2)", r.returncode == 2 and "already exists" in r.stderr)
    r = subprocess.run([os.path.join(BIN, "claude-control"), "get", it["id"], "--out", dest, "--force"], capture_output=True, text=True, env=cenv)
    check("…--force overwrites", r.returncode == 0)
    check("get of an unknown id: exit 2", subprocess.run([os.path.join(BIN, "claude-control"), "get", "nope"], capture_output=True, env=cenv).returncode == 2)
    r = subprocess.run([os.path.join(BIN, "claude-control"), "list", "--n", "50"], capture_output=True, text=True, env=cenv)
    check("claude-control list marks received items", f"{it['id']}" in r.stdout and "[received]" in r.stdout)
finally:
    shutil.rmtree(work, ignore_errors=True)

# the retired bridge's inbox is an archive: with no BOARD_BRIDGE_INBOX nothing is mirrored there and the CLI inbox ignores it
_old = os.environ.pop("BOARD_BRIDGE_INBOX", None)
try:
    check("no bridge inbox is mirrored into unless a test names one", bs.bridge_inbox() is None)
finally:
    if _old is not None:
        os.environ["BOARD_BRIDGE_INBOX"] = _old

print("FAIL: %d received check(s)" % fails if fails else "OK: all received checks passed")
sys.exit(1 if fails else 0)
