#!/usr/bin/env python3
"""The share store (board_store.py, claude-control, /s/ routes; 0.34.0). Throwaway store and board (fake HOME,
BOARD_NO_PUSH, BOARD_OWNER_LOGIN); never touches real tmux or the real store.

Proves: put copies with modes 700/600 and atomic writes; a slug makes versions (at most 5 kept); the same bytes
within 60 s are one item; bad ids, slugs and escapes are refused; over 200 MB is refused; delete and caption work;
the CLI's exit codes; the routes are owner only (a visitor gets 403 and never sees store items in the shared state);
each type gets its safe headers (inline vs attachment, nosniff, the HTML sandbox without allow-same-origin);
Range gives 206 for video; /dl forces a download; a transcript file the store also holds is hidden (store wins)."""
import json, os, shutil, socket, subprocess, sys, tempfile, time, urllib.request, urllib.error

HERE = os.path.dirname(os.path.realpath(__file__))
BIN = os.path.join(HERE, "..", "server", "bin")
sys.path.insert(0, BIN)
fails = 0


def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1


work = tempfile.mkdtemp(prefix="board-store-")
home = os.path.join(work, "home")
os.makedirs(os.path.join(home, ".claude", "sessions"))
os.environ["HOME"] = home
os.environ["BOARD_SHARES_DIR"] = os.path.join(work, "unit-store")
import board_store as bs  # noqa: E402
_old = {k: os.environ.pop(k, None) for k in ("BOARD_URL", "BOARD_CONFIG_DIR")}
_cfg = tempfile.mkdtemp(prefix="burl-")
os.environ["BOARD_CONFIG_DIR"] = _cfg
_path = os.environ.get("PATH", "")
os.environ["PATH"] = "/nonexistent"  # no tailscale: the last fallback is the local port
check("board URL: with nothing set, the local port", bs.board_url() == "http://127.0.0.1:8787", bs.board_url())
open(os.path.join(_cfg, "board.json"), "w").write('{"url": "https://cc.example.test/"}')
check("board URL: `url` in board.json (a custom name fronting the board), slash trimmed", bs.board_url() == "https://cc.example.test", bs.board_url())
open(os.path.join(_cfg, "board.json"), "w").write('{"url": "javascript:x"}')
check("board URL: a url that is not http(s) is ignored", bs.board_url() == "http://127.0.0.1:8787", bs.board_url())
os.environ["BOARD_URL"] = "https://env.example.test/"
check("board URL: BOARD_URL beats board.json", bs.board_url() == "https://env.example.test", bs.board_url())
os.environ.pop("BOARD_URL")
os.environ["PATH"] = _path
for _k, _v in _old.items():
    if _v is not None: os.environ[_k] = _v
    else: os.environ.pop(_k, None)


def mk(name, data):
    p = os.path.join(work, "src", name)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode())
    return p


def mode(p):
    return oct(os.stat(p).st_mode & 0o777)


try:
    # ---------------- unit ----------------
    a = mk("shot one.png", b"\x89PNG fake")
    m = bs.put(a, "the\ncaption‮", "proj-a", session="abcdef1234")
    d = os.path.join(bs.root(), m["id"])
    check("put copies the file under a sanitised name, with meta", os.path.isfile(os.path.join(d, "shot_one.png")) and m["name"] == "shot_one.png"
          and m["caption"] == "the caption" and m["project"] == "proj-a" and m["size"] == 9 and len(m["sha256"]) == 64 and m["versions"] == 1
          and m["slug"] is None and m["kind"] == "file" and m["mime"] == "image/png" and m["src"] == os.path.realpath(a), json.dumps(m))
    check("ids are 12 url-safe characters", bool(bs.ID_RE.match(m["id"])), m["id"])
    check("store, item dir 700; file and meta 600", mode(bs.root()) == "0o700" and mode(d) == "0o700"
          and mode(os.path.join(d, "shot_one.png")) == "0o600" and mode(os.path.join(d, "meta.json")) == "0o600")
    check("no temp files left behind", not [n for n in os.listdir(d) if n.startswith(".tmp-")])
    os.unlink(a)
    check("the copy survives the source being deleted", bs.get(m["id"]) and bs.file_of(bs.get(m["id"])))
    b = mk("b.txt", "same bytes")
    m1, m2 = bs.put(b, "first"), bs.put(b, "second")
    check("the same bytes within 60 s are one item", m1["id"] == m2["id"] and len([x for x in bs.list(99) if x["sha256"] == m1["sha256"]]) == 1)
    old = dict(m1, created=time.time() - 120)
    bs._save_meta(os.path.join(bs.root(), m1["id"]), old)
    check("…but not after 60 s", bs.put(b)["id"] != m1["id"])
    s = mk("editor.html", "<title>Editor v1</title>v1")
    v1 = bs.put(s, "cap", "proj-b", slug="editor")
    check("an HTML file's title comes from its <title>", v1["title"] == "Editor v1", v1["title"])
    for i in range(2, 9):
        mk("editor.html", f"<title>Editor v{i}</title>v{i}")
        vn = bs.put(s, slug="editor")
    sd = os.path.join(bs.root(), v1["id"])
    olds = sorted(n for n in os.listdir(sd) if ".v" in n)
    check("the same slug makes new versions of one item", vn["id"] == v1["id"] and vn["versions"] == 8 and vn["title"] == "Editor v8", json.dumps(vn)[:200])
    check("at most 5 earlier versions are kept", olds == [f"editor.html.v{i}" for i in range(3, 8)] and len(vn["history"]) == 5, str(olds))
    check("the caption carries over to a new version", vn["caption"] == "cap")
    check("by slug finds it; serving gives the newest", bs.by_slug("editor")["id"] == v1["id"] and open(bs.serve_info("editor")[0]).read().endswith("v8"))
    check("putting identical bytes under the slug adds no version", bs.put(s, slug="editor")["versions"] == 8)
    for bad in ("../x", ".hidden", "a/b", "", "x" * 81, "a..b"):
        try:
            bs.put(b, slug=bad)
            ok = False
        except bs.BadInput:
            ok = True
        check(f"a bad slug is refused: {bad[:12]!r}", ok)
    for ref in ("../../etc", "..", "/etc/passwd", "abc", "x" * 12 + "/..", "%2e%2e"):
        check(f"no escape by id: {ref!r}", bs.get(ref) is None and bs.serve_info(ref) is None and not bs.delete(ref) and bs.set_caption(ref, "x") is None)
    # an item whose meta points its file outside the item dir is not served
    evil = bs.put(mk("evil.txt", "e"))
    bs._save_meta(os.path.join(bs.root(), evil["id"]), dict(evil, name="../../../etc/passwd"))
    check("a meta.json naming a file outside its folder is not served", bs.serve_info(evil["id"]) is None or
          os.path.dirname(bs.serve_info(evil["id"])[0]) == os.path.join(bs.root(), evil["id"]))
    os.symlink("/etc/hostname", os.path.join(bs.root(), evil["id"], "link.txt"))
    bs._save_meta(os.path.join(bs.root(), evil["id"]), dict(evil, name="link.txt"))
    check("a symlink out of the store is not served", bs.serve_info(evil["id"]) is None)
    big = os.path.join(work, "src", "big.bin")
    with open(big, "wb") as f:
        f.truncate(bs.MAX_BYTES + 1)
    try:
        bs.put(big)
        ok = False
    except bs.BadInput:
        ok = True
    check("a file over 200 MB is refused, nothing left behind", ok and not any(x["name"] == "big.bin" for x in bs.list(99)))
    os.unlink(big)
    c = bs.set_caption(m["id"], "  new\tcaption ")
    check("caption is set (cleaned to one line)", c and c["caption"] == "new caption" and bs.get(m["id"])["caption"] == "new caption")
    check("delete removes the item and its folder", bs.delete(m["id"]) and not os.path.exists(d) and bs.get(m["id"]) is None and not bs.delete(m["id"]))
    ls = bs.list(99)
    check("list is newest first", all(ls[i]["updated"] >= ls[i + 1]["updated"] for i in range(len(ls) - 1)))
    check("list searches title, caption and project", [x["id"] for x in bs.list(99, q="proj-b")] == [v1["id"]])
    check("list pages with limit and offset", len(bs.list(2)) == 2 and bs.list(1, 1)[0]["id"] == ls[1]["id"])
    check("the page's form of an item has no local paths", "src" not in bs.public(vn) and bs.root() not in json.dumps(bs.public(vn)) and work not in json.dumps(bs.public(vn)))
    check("Range: bytes=0-3 / 10-  / -4 / beyond", bs.parse_range("bytes=0-3", 10) == (0, 3) and bs.parse_range("bytes=6-", 10) == (6, 9)
          and bs.parse_range("bytes=-4", 10) == (6, 9) and bs.parse_range("bytes=20-", 10) == "bad" and bs.parse_range("nonsense", 10) is None)

    # ---------------- CLI ----------------
    cli = os.path.join(BIN, "claude-control")
    env = dict(os.environ, BOARD_SHARES_DIR=os.path.join(work, "cli-store"), BOARD_URL="https://board.test", PATH="/usr/bin:/bin")

    def run(*args):
        r = subprocess.run([cli, *args], capture_output=True, text=True, env=env, cwd=os.path.join(work, "src"))
        return r.returncode, r.stdout + r.stderr

    f1 = mk("notes.md", "# Hi\n")
    code, out = run("put", f1, "a", "caption", "--title", "Notes", "--slug", "notes")
    sid = out.strip().rsplit("/", 1)[-1]
    check("put prints the board link, exit 0", code == 0 and out.startswith("shared: Notes -> https://board.test/s/") and bs.ID_RE.match(sid), out)
    env2 = dict(env)
    code, out = run("list", "--n", "5")
    check("list shows it, caption and slug", code == 0 and sid in out and "[notes]" in out and "a caption" in out, out)
    check("project defaults to the folder name without projid", "  src  " in out, out)
    u1, u2 = run("url", "notes"), run("url", sid)
    check("url by slug and by id", u1 == (0, "https://board.test/s/notes\n") and u2 == (0, f"https://board.test/s/{sid}\n"), repr((sid, u1, u2)))
    check("missing file: exit 2", run("put", os.path.join(work, "nope"))[0] == 2)
    check("no arguments / unknown verb / bad slug: exit 2", run()[0] == 2 and run("frob")[0] == 2 and run("put", f1, "--slug", "../x")[0] == 2)
    check("rm of an unknown or bad id: exit 2", run("rm", "AAAAAAAAAAAA")[0] == 2 and run("rm", "../etc")[0] == 2)
    check("url of an unknown item: exit 2", run("url", "nothing-here")[0] == 2)
    env["BOARD_SHARES_DIR"] = os.path.join(work, "src", "notes.md", "x")  # a file in the way: the store cannot be made
    check("a store that cannot be written: exit 3", run("put", f1)[0] == 3)
    env.update(env2)
    r1, r2 = run("rm", sid), run("url", sid)
    check("rm deletes, exit 0", r1 == (0, f"deleted: {sid}\n") and r2[0] == 2, repr((sid, r1, r2)))

    # ---------------- server ----------------
    sv_store = os.path.join(home, ".local", "state", "claude-board", "shares")  # the default root under the fake HOME
    senv = {k: v for k, v in os.environ.items() if k != "BOARD_SHARES_DIR"}
    senv.update(HOME=home, BOARD_OWNER_LOGIN="owner@test", BOARD_NO_PUSH="1", CLAUDE_ACTIVITY_DIR=os.path.join(home, "act"),
                BOARD_CONTROL_AUDIT=os.path.join(home, "audit.log"))
    os.environ["BOARD_SHARES_DIR"] = sv_store
    items = {}
    for name, data in (("pic.png", b"\x89PNG"), ("clip.mp4", bytes(range(256)) * 4), ("song.mp3", b"ID3" + b"x" * 97),
                       ("page.html", "<title>P</title><script>1</script>"), ("doc.pdf", b"%PDF-1"), ("log.json", '{"a":1}'),
                       ("readme.md", "# Title\n\n<script>alert(1)</script>\n"), ("app.apk", b"PK\x03\x04"), ("setup.exe", b"MZ"),
                       ("pack.zip", b"PK"), ("sheet.xlsx", b"PK"), ("thing.weird", b"??"), ("pic.svg", "<svg/>")):
        items[name] = bs.put(mk(name, data), f"cap {name}", "demo-proj")
    tsrc = mk("handed.txt", "handed over by tell-owner")
    handed = bs.put(tsrc, "kept copy", "demo-proj")
    # a transcript that hands the same file over: the board's own list must drop it in favour of the store copy
    tdir = os.path.join(home, ".claude", "projects", "-tmp-x")
    os.makedirs(tdir)
    rows = [{"cwd": work, "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
             "message": {"content": [{"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": f"tell-owner {tsrc} 'x'"}}]}},
            {"cwd": work, "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "content": "DELIVERED: handed.txt"}]}}]
    with open(os.path.join(tdir, "22222222-test.jsonl"), "w") as f:
        f.write("\n".join(json.dumps(r) for r in rows) + "\n")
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
        pid = items["pic.png"]["id"]
        check("a visitor gets 403 for /s/<id>", req(f"/s/{pid}")[0] == 403)
        check("another Tailscale user gets 403 too", req(f"/s/{pid}", {"Tailscale-User-Login": "x@y"})[0] == 403)
        check("…and for /s/<id>/dl", req(f"/s/{pid}/dl")[0] == 403)
        check("a visitor cannot list, delete or caption (403)", post("/api/control/shares", {}, {})[0] == 403
              and post("/api/control/shares/delete", {"id": pid}, {})[0] == 403 and post("/api/control/shares/caption", {"id": pid, "caption": "x"}, {})[0] == 403)
        check("a cross-site POST is refused (403)", req("/api/control/shares/delete", dict(OWNER, **{"Content-Type": "application/json"}), "POST", json.dumps({"id": pid}).encode())[0] == 403)
        c, h, body = req(f"/s/{pid}", OWNER)
        check("the owner gets a picture inline, nosniff, private", c == 200 and h["Content-Type"] == "image/png" and h["Content-Disposition"].startswith("inline")
              and h["X-Content-Type-Options"] == "nosniff" and body == b"\x89PNG", str((c, h)))
        for name, ctype in (("doc.pdf", "application/pdf"), ("log.json", "text/plain; charset=utf-8"), ("song.mp3", "audio/mpeg"), ("clip.mp4", "video/mp4")):
            c, h, _ = req(f"/s/{items[name]['id']}", OWNER)
            check(f"{name}: inline as {ctype}", c == 200 and h["Content-Type"] == ctype and h["Content-Disposition"].startswith("inline")
                  and h["X-Content-Type-Options"] == "nosniff", str((c, h.get("Content-Type"), h.get("Content-Disposition"))))
        for name in ("app.apk", "setup.exe", "pack.zip", "sheet.xlsx", "thing.weird"):
            c, h, _ = req(f"/s/{items[name]['id']}", OWNER)
            check(f"{name}: always a download", c == 200 and h["Content-Disposition"].startswith("attachment") and h["Content-Type"] == "application/octet-stream"
                  and h["X-Content-Type-Options"] == "nosniff", str((c, h.get("Content-Type"), h.get("Content-Disposition"))))
        c, h, body = req(f"/s/{items['page.html']['id']}", OWNER)
        csp = h.get("Content-Security-Policy", "")
        check("HTML runs only in a sandbox without allow-same-origin", c == 200 and h["Content-Type"].startswith("text/html")
              and csp.startswith("sandbox") and "allow-same-origin" not in csp, csp)
        c, h, body = req(f"/s/{items['pic.svg']['id']}", OWNER)  # 0.38.0: a picture in the viewer, but a document on its own
        csp = h.get("Content-Security-Policy", "")
        check("pic.svg: inline only under the same sandbox as HTML", c == 200 and h["Content-Type"] == "image/svg+xml"
              and csp.startswith("sandbox") and "allow-same-origin" not in csp and h["X-Content-Type-Options"] == "nosniff", str((c, h.get("Content-Type"), csp)))
        c, h, body = req(f"/s/{items['readme.md']['id']}", OWNER)
        check("Markdown opens formatted, scripts inert, no script-src", c == 200 and h["Content-Type"].startswith("text/html") and b"<h1" in body
              and b"<script>alert" not in body and "script-src" not in h.get("Content-Security-Policy", "x") and "sandbox" in h.get("Content-Security-Policy", ""), str((c, h.get("Content-Type"), h.get("Content-Security-Policy"), body[:300])))
        c, h, body = req(f"/s/{items['readme.md']['id']}?view=raw", OWNER)
        check("…and as written with ?view=raw (text/plain)", c == 200 and h["Content-Type"].startswith("text/plain") and body.startswith(b"# Title"))
        vid = items["clip.mp4"]["id"]
        c, h, body = req(f"/s/{vid}", dict(OWNER, Range="bytes=10-19"))
        check("Range on a video gives 206 with the right bytes", c == 206 and body == bytes(range(10, 20)) and h["Content-Range"] == "bytes 10-19/1024"
              and h["Accept-Ranges"] == "bytes" and h["Content-Length"] == "10", str((c, h.get("Content-Range"))))
        c, h, body = req(f"/s/{items['song.mp3']['id']}", dict(OWNER, Range="bytes=-3"))
        check("…and on audio (suffix range)", c == 206 and body == b"xxx" and h["Content-Range"] == "bytes 97-99/100")
        check("an unsatisfiable range is 416", req(f"/s/{vid}", dict(OWNER, Range="bytes=5000-"))[0] == 416)
        c, h, body = req(f"/s/{pid}", dict(OWNER, Range="bytes=0-1"))
        check("Range is ignored for a picture (whole file, 200)", c == 200 and body == b"\x89PNG")
        c, h, body = req(f"/s/{items['page.html']['id']}/dl", OWNER)
        check("/dl forces a download, even for HTML", c == 200 and h["Content-Disposition"] == 'attachment; filename="page.html"'
              and h["Content-Type"] == "application/octet-stream" and b"<script>" in body)
        sl = bs.put(mk("ed.html", "<title>E1</title>1"), slug="ed-page")
        bs.put(mk("ed.html", "<title>E2</title>2"), slug="ed-page")
        c, h, body = req("/s/ed-page", OWNER)
        check("/s/<slug> serves the newest version", c == 200 and body.endswith(b"2"))
        check("unknown ids, escapes and extra path parts are 404", all(req(p, OWNER)[0] == 404 for p in
              ("/s/AAAAAAAAAAAA", "/s/..%2F..%2Fetc%2Fpasswd", f"/s/{pid}/x", "/s/%2e%2e", f"/s/{pid}/dl/x")))
        # list (owner only), merged, de-duplicated
        st = req("/api/state", OWNER)[2].decode()
        check("store items are never in the shared state a visitor reads", "kept copy" not in st and items["pic.png"]["id"] not in st)
        hide = []
        for _ in range(60):  # the transcript list is read in the background
            c, j = post("/api/control/shares", {})
            hide = j.get("hide") or []
            if hide:
                break
            req("/api/state")
            time.sleep(0.5)
        tr = []
        for _ in range(40):  # the shared state is rebuilt every few seconds
            tr = json.loads(req("/api/state")[2]).get("shares", {}).get("items", [])
            if tr:
                break
            time.sleep(0.5)
        tid = next((i["id"] for i in tr if i.get("title") == "handed.txt"), None)
        check("the owner gets store items newest first, with sizes, no paths", c == 200 and j["ok"] and j["items"][0]["ts"] >= j["items"][-1]["ts"]
              and all("src" not in i for i in j["items"]) and any(i["id"] == handed["id"] and i["size"] == 25 and i["store"] for i in j["items"]), str(j)[:300])
        check("a transcript file the store also holds is hidden (the store copy wins)", tid is not None and tid in hide, f"tid={tid} hide={hide}")
        c, j = post("/api/control/shares", {"p": ["other-proj"]})
        check("a project page gets only its own store items", c == 200 and j["items"] == [], str(j)[:200])
        c, j = post("/api/control/shares/caption", {"id": pid, "caption": "Secret words here"})
        check("the owner edits a caption", c == 200 and j["ok"] and j["item"]["desc"] == "Secret words here" and bs.get(pid)["caption"] == "Secret words here")
        check("a caption that is not text is refused (400)", post("/api/control/shares/caption", {"id": pid, "caption": {"a": 1}})[0] == 400)
        c, j = post("/api/control/shares/delete", {"id": pid})
        check("the owner deletes an item", c == 200 and j["ok"] and bs.get(pid) is None and req(f"/s/{pid}", OWNER)[0] == 404)
        check("deleting it again, or a bad id, is 404", post("/api/control/shares/delete", {"id": pid})[0] == 404 and post("/api/control/shares/delete", {"id": "../x"})[0] == 404)
        audit = open(senv["BOARD_CONTROL_AUDIT"]).read()
        check("delete and caption are audited", f"share-delete\t{pid} -> 200" in audit and f"share-caption\t{pid}: 17 chars -> 200" in audit, audit[-300:])
        check("the audit never holds the caption's words", "Secret words" not in audit)
    finally:
        srv.kill()
finally:
    shutil.rmtree(work, ignore_errors=True)
print("FAIL: %d share store check(s)" % fails if fails else "OK: all share store checks passed")
sys.exit(1 if fails else 0)
