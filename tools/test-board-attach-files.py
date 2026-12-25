#!/usr/bin/env python3
"""Board attachments through Files (0.56.0): the message box's paperclip, drops and pastes on the terminal and "Pick from
Files" all use the resumable /api/files/uploads protocol (board_upload.py) and its one client (board_upload_client.js).
Throwaway boards only (fake HOME, BOARD_NO_PUSH, BOARD_OWNER_LOGIN, the store, inbox and bridge inbox in a test
folder): nothing under the real /data or the real home is touched.

Proves: an attach upload's finished answer carries the file's server path (the ~/Inbox file), which the conversation
view recognises in "[attached: <path>]" as before; a plain Files upload's answer still carries no path; the item is
in Files' From you, tagged with the session's project and marked as an attachment; unattach deletes such an item with
its inbox and bridge copies, and refuses anything else (a plain upload, an unknown id, a visitor); Pick from Files'
path lookup answers for an item and refuses a visitor and an unknown id; the retired /api/control/upload is a thin
shim into the same store (old answer shape, owner + same origin only); no page of this version calls it (the
rendered board and Files pages, and a source grep); the shared client is in each page exactly once and Files keeps
no copy of its own; a 150 MB attachment streams through with the board's memory staying low and arrives intact."""
import hashlib, http.client, json, os, re, socket, subprocess, sys, tempfile, time, shutil

HERE = os.path.dirname(os.path.realpath(__file__))
BIN = os.path.join(HERE, "..", "server", "bin")
sys.path.insert(0, BIN)
fails = 0
MB = 1048576


def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""), flush=True)
    fails += 0 if cond else 1


work = tempfile.mkdtemp(prefix="board-attach-files-")
home = os.path.join(work, "home")
store = os.path.join(work, "store")
inbox = os.path.join(work, "files", "inbox")
bridge = os.path.join(work, "bridge-inbox")
for d in (os.path.join(home, ".claude", "sessions"), bridge):
    os.makedirs(d)
os.environ.update(HOME=home, BOARD_SHARES_DIR=store, BOARD_BRIDGE_INBOX=bridge, BOARD_FILES_INBOX=inbox, BOARD_NO_PUSH="1")
os.environ.pop("BOARD_FILES_MIN_FREE", None)
proc = None
OWNER = {"Tailscale-User-Login": "owner@test", "X-Board": "1"}


def call(port, method, path, body=None, headers=None, owner=True):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=120)
    h = dict(OWNER if owner else {}, **(headers or {}))
    if isinstance(body, dict):
        body, h["Content-Type"] = json.dumps(body).encode(), "application/json"
    try:
        c.request(method, path, body=body, headers=h)
        r = c.getresponse()
        data = r.read()
        try:
            j = json.loads(data) if data else {}
        except ValueError:
            j = {"_raw": data.decode("utf-8", "replace")}
        return r.status, j
    finally:
        c.close()


def upload(port, name, data, chunk=8 * MB, **kw):
    """The page's protocol: create, then PATCH chunks at the server's offset, the last one with the sha256."""
    c, j = call(port, "POST", "/api/files/uploads", dict(name=name, size=len(data), **kw))
    if c != 201:
        return c, j
    uid, off, r = j["id"], 0, None
    while off < len(data):
        piece = data[off:off + chunk]
        h = {"Upload-Offset": str(off), "Content-Type": "application/offset+octet-stream"}
        if off + len(piece) == len(data):
            h["Upload-Sha256"] = hashlib.sha256(data).hexdigest()
        r = call(port, "PATCH", f"/api/files/uploads/{uid}", piece, h)
        if r[0] != 200:
            return r
        off = r[1]["offset"]
    return r


def meta(sid):
    with open(os.path.join(store, sid, "meta.json"), encoding="utf-8") as f:
        return json.load(f)


try:
    env = dict(os.environ, BOARD_OWNER_LOGIN="owner@test", BOARD_USAGE_SAMPLER="0", BOARD_FILES_MAX=str(300 * MB),
               CLAUDE_ACTIVITY_DIR=os.path.join(home, "act"), BOARD_CONTROL_AUDIT=os.path.join(home, "audit.log"),
               TMUX_TMPDIR=os.path.join(work, "tmux"))
    env.pop("TMUX", None)
    os.makedirs(os.path.join(work, "tmux"))
    sk = socket.socket()
    sk.bind(("127.0.0.1", 0))
    port = sk.getsockname()[1]
    sk.close()
    proc = subprocess.Popen([os.path.join(BIN, "board"), "--serve", f"127.0.0.1:{port}"], env=env, cwd=work,
                            stdout=open(os.path.join(work, "board.log"), "w"), stderr=subprocess.STDOUT)
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), 0.5).close()
            break
        except OSError:
            time.sleep(0.1)

    import base64
    PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
    # ---- an attach upload: the answer names this computer path; the item is From you, for the session's project ----
    c, j = upload(port, "screen shot.png", PNG, attach=True, project="zz-attach-proj")
    path = j.get("path", "")
    check("attach upload: finishes (200, done) and the answer carries the file's server path", c == 200 and j.get("done") and bool(path), f"{c} {j}")
    check("attach upload: the path is the ~/Inbox file (inbox/<date>/<name>), holding the bytes sent",
          path.startswith(os.path.realpath(inbox) + os.sep) and os.path.basename(path) == "screen shot.png"
          and open(path, "rb").read() == PNG, path)
    item = j.get("item") or {}
    check("attach upload: the item is in From you (dir in), tagged with the session's project",
          item.get("dir") == "in" and item.get("project") == "zz-attach-proj", json.dumps(item)[:300])
    check("attach upload: the store marks it as an attachment", meta(item["id"]).get("attach") is True)
    c, lst = call(port, "POST", "/api/control/shares", {"dir": "in", "project": "zz-attach-proj"})
    check("attach upload: Files' From you list (filtered by that project) shows it",
          c == 200 and any(i.get("id") == item["id"] for i in lst.get("items", [])), f"{c}")
    check("attach upload: the public item itself still carries no local path", path not in json.dumps(item))
    # the message format is unchanged, and the conversation view still finds the picture from it
    import board_control  # noqa: E402  (in-process: the same env as the board, so it sees the same inbox)
    ids = board_control._attached(f"look at this [attached: {path}]")
    check("message format: '[attached: <path>]' still names a picture the conversation view can show", len(ids) == 1, str(ids))
    check("message format: a path outside the attach folders is still not read", board_control._attached("[attached: /etc/passwd.png]") == [])

    # ---- a plain Files upload: no path in its answer, not an attachment ----
    c, j2 = upload(port, "plain.txt", b"hello from Files\n", project="zz-attach-proj")
    check("plain Files upload: no path in the answer (only attach uploads get one)", c == 200 and "path" not in j2, f"{c} {j2}")
    plain = (j2.get("item") or {}).get("id", "")
    check("plain Files upload: not marked as an attachment", plain and not meta(plain).get("attach"))

    # ---- unattach: removed from the message before sending ----
    c, u = call(port, "POST", "/api/control/unattach", {"id": plain})
    check("unattach refuses an item that is not a board attachment (400), and leaves it", c == 400 and os.path.isdir(os.path.join(store, plain)), f"{c} {u}")
    c, u = call(port, "POST", "/api/control/unattach", {"id": item["id"]}, owner=False)
    check("unattach refuses a visitor (403)", c == 403, f"{c}")
    c, u = call(port, "POST", "/api/control/unattach", {"id": "../../etc"})
    check("unattach refuses a made-up id (400)", c == 400, f"{c}")
    br = meta(item["id"]).get("bridge") or ""
    c, u = call(port, "POST", "/api/control/unattach", {"id": item["id"]})
    check("unattach deletes the attachment: the store item, its ~/Inbox file and its bridge copy",
          c == 200 and not os.path.exists(os.path.join(store, item["id"])) and not os.path.exists(path)
          and (not br or (not os.path.exists(br) and not os.path.exists(br + ".json"))), f"{c} {u} {br}")

    # ---- Pick from Files: an item's server path ----
    c, pj = call(port, "POST", "/api/control/files/path", {"id": plain})
    check("Pick from Files: the path of a Files item", c == 200 and pj.get("path", "").startswith(os.path.realpath(inbox))
          and open(pj["path"], "rb").read() == b"hello from Files\n", f"{c} {pj}")
    c, pj = call(port, "POST", "/api/control/files/path", {"id": plain}, owner=False)
    check("Pick from Files: a visitor is refused (403)", c == 403, f"{c}")
    c, pj = call(port, "POST", "/api/control/files/path", {"id": "nope"})
    check("Pick from Files: an unknown item is 404", c == 404, f"{c}")
    c, pj = call(port, "POST", "/api/control/files/path", {"id": plain}, headers={"Origin": "https://evil.example"})
    check("Pick from Files: cross-site is refused (403)", c == 403, f"{c}")

    # ---- the retired one-request route: a thin shim into the same store ----
    c, lg = call(port, "POST", "/api/control/upload", PNG, {"X-Filename": "old%20page.png", "Content-Type": "application/octet-stream"})
    check("legacy /api/control/upload: still answers {ok, path, bytes} for a page loaded before the update",
          c == 200 and lg.get("ok") and lg.get("bytes") == len(PNG) and os.path.isfile(lg.get("path", "")), f"{c} {lg}")
    check("legacy /api/control/upload: lands in the Files store and ~/Inbox, not the old bridge-only file",
          lg.get("path", "").startswith(os.path.realpath(inbox)) and (lg.get("item") or {}).get("dir") == "in"
          and meta(lg["item"]["id"]).get("attach") is True, f"{lg}")
    c, _ = call(port, "POST", "/api/control/upload", PNG, {"X-Filename": "x.png"}, owner=False)
    check("legacy /api/control/upload: a visitor is refused (403)", c == 403, f"{c}")
    c, _ = call(port, "POST", "/api/control/upload", PNG, {"X-Filename": "x.png", "Origin": "https://evil.example"})
    check("legacy /api/control/upload: cross-site is refused (403)", c == 403, f"{c}")

    # ---- no page of this version calls the old route; one shared client, in each page once ----
    c, _ = call(port, "GET", "/api/control/whoami")
    hc = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    pages = {}
    for p in ("/", "/files/", "/files/from-you"):
        hc.request("GET", p, headers={"Tailscale-User-Login": "owner@test"})
        r = hc.getresponse()
        pages[p] = r.read().decode("utf-8", "replace")
    for p in list(pages):  # the Overview's big scripts are hashed /static/ files (board_static.py): count them as part of the page
        for ref in re.findall(r'(?:src|href)="(/static/[^"]+)"', pages[p]):
            hc.request("GET", ref, headers={"Tailscale-User-Login": "owner@test"})
            pages[p] += hc.getresponse().read().decode("utf-8", "replace")
    hc.close()
    check("the board page (owner) has the attach controls", "ctl-term-compose" in pages["/"] and "attachEngine" in pages["/"])
    check("no page calls /api/control/upload (the board, Files)", all("/api/control/upload" not in v for v in pages.values()),
          " ".join(k for k, v in pages.items() if "/api/control/upload" in v))
    check("the shared upload client is in each page exactly once (no second copy)",
          all(v.count("window.BoardUpload={engine:engine") == 1 and v.count("function Sha(){") == 1 for v in pages.values()),
          str({k: v.count("function Sha(){") for k, v in pages.items()}))
    src = {}
    for n in os.listdir(BIN):
        fp = os.path.join(BIN, n)
        if os.path.isfile(fp) and (n.endswith((".py", ".js")) or n == "board"):
            src[n] = open(fp, encoding="utf-8", errors="replace").read()
    for n in os.listdir(os.path.join(BIN, "pwa")):
        if n.endswith(".js"):
            src["pwa/" + n] = open(os.path.join(BIN, "pwa", n), encoding="utf-8").read()
    # the only places allowed to name the old route: the server's dispatch line and the shim's own docstring/comment
    uses = [(n, ln.strip()) for n, t in src.items() for ln in t.split("\n") if "/api/control/upload" in ln]
    allowed = lambda n, ln: (n == "board_routes_api.py" and ln.startswith('if path == "/api/control/upload"')) or (n == "board_upload.py" and not re.search(r"fetch|XMLHttpRequest", ln))
    bad = [u for u in uses if not allowed(*u)]
    check("source grep: nothing in the board's code calls /api/control/upload (only the server route and the shim)", not bad, str(bad)[:400])
    check("source grep: Files keeps no engine of its own (board_files.py has no sha256 or PATCH code)",
          "function Sha(" not in src["board_files.py"] and "'PATCH'" not in src["board_files.py"])
    check("source grep: the board's attach code uses the shared engine with attach: true",
          re.search(r"BoardUpload\.engine\(\{tag:'attach',attach:true", src["board_control.py"]) is not None)

    # ---- a big file: 150 MB through the attach protocol, streamed, memory bounded ----
    def hwm(pid):
        for line in open(f"/proc/{pid}/status"):
            if line.startswith("VmHWM:"):
                return int(line.split()[1]) * 1024
        return 0
    before = hwm(proc.pid)
    big = os.urandom(MB) * 150
    c, bj = upload(port, "big backup.tar", big, attach=True, project="zz-attach-proj")
    after = hwm(proc.pid)
    bp = bj.get("path", "")
    check("150 MB attachment: finishes, with a server path", c == 200 and bj.get("done") and os.path.isfile(bp), f"{c} {str(bj)[:200]}")
    if os.path.isfile(bp):
        h = hashlib.sha256()
        with open(bp, "rb") as f:
            for b in iter(lambda: f.read(MB), b""):
                h.update(b)
        check("150 MB attachment: arrives intact (sha256) at that path", h.hexdigest() == hashlib.sha256(big).hexdigest())
    check("150 MB attachment: the board's peak memory grew by under 64 MB (chunks streamed to disk)", after - before < 64 * MB,
          f"{(after - before) // MB} MB")
    check("150 MB attachment: in From you with its project", (bj.get("item") or {}).get("project") == "zz-attach-proj")
    del big
finally:
    if proc:
        proc.kill()
        proc.wait()
    shutil.rmtree(work, ignore_errors=True)
print(f"FAIL: {fails} check(s)" if fails else "OK: all attach-files checks passed")
sys.exit(1 if fails else 0)
