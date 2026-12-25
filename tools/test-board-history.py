#!/usr/bin/env python3
"""History (0.40.0, phase 6: board_store.query/usage/retention, board_import, claude-control prune|import-bridge,
/api/control/shares search + paging, /api/control/shares/delete-many). Throwaway store, bridge folders and board
(fake HOME, BOARD_NO_PUSH, BOARD_OWNER_LOGIN); the real legacy-bridge folders and the real store are never touched.

Proves: kinds by extension; search matches every word over title/caption/name/project; filters (kind, project,
direction, pinned, unseen) and paging (no item skipped or repeated, ties included); the drawer's first window,
cursors, totals and storage use; the retention config (missing or bad = keep everything), prune by hand and by the
config (keep_days, max_gb oldest first), pinned never pruned (unless keep_pinned false), --dry-run removes nothing,
the daily run only when a limit is set and at most once a day; import-bridge reads the outbox and inbox the gallery's
way (stamped names, caption sidecars, orphans, a real .json upload, scratch and dot files skipped, board copies
skipped), keeps original times and captions, marks items seen and notified (the notifier pings nothing), copies (the
store owns its bytes since 0.70.0; the bridge file's mode untouched) and only hard-links on --link, which refuses across filesystems, --since filters, a
second run imports nothing, a dry run writes nothing, no thumbnail is made at import; the routes are owner only."""
import json, os, shutil, socket, stat, subprocess, sys, tempfile, time, urllib.request, urllib.error

HERE = os.path.dirname(os.path.realpath(__file__))
BIN = os.path.join(HERE, "..", "server", "bin")
sys.path.insert(0, BIN)
fails = 0


def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1


work = tempfile.mkdtemp(prefix="board-history-")
home = os.path.join(work, "home")
os.makedirs(os.path.join(home, ".claude", "sessions"))
os.makedirs(os.path.join(home, ".config", "claude-board"))
CFG = os.path.join(home, ".config", "claude-board", "shares.json")
os.environ.update(HOME=home, BOARD_SHARES_DIR=os.path.join(work, "unit-store"), BOARD_NO_PUSH="1")
for k in ("BOARD_SHARES_CONFIG", "BOARD_BRIDGE_OUTBOX", "BOARD_BRIDGE_INBOX"):
    os.environ.pop(k, None)
import board_store as bs  # noqa: E402
import board_import as bi  # noqa: E402
import board_notify as bn  # noqa: E402

CLI = os.path.join(BIN, "claude-control")


def mk(name, data, sub="src"):
    p = os.path.join(work, sub, name)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode())
    return p


def set_meta(sid, **kw):
    bs.update(sid, lambda m: m.update(kw))


def cli(*args, env=None):
    r = subprocess.run([CLI, *args], capture_output=True, text=True, env=dict(os.environ, **(env or {})), timeout=120)
    return r.returncode, r.stdout + r.stderr


def ids(items):
    return [m["id"] for m in items]


try:
    now = time.time()
    # ---------------- kinds ----------------
    want = {"a.png": "image", "b.JPG": "image", "c.mp4": "video", "d.mp3": "audio", "e.md": "doc", "f.pdf": "doc", "g.html": "page",
            "h.apk": "app", "i.exe": "app", "j.zip": "app", "k.weird": "other", "noext": "other", "l.py": "doc", "m.svg": "image"}
    got = {n: bs.kind_of(n) for n in want}
    check("kind_of: pictures, video, audio, docs, pages, apps, other", got == want, json.dumps(got))

    # ---------------- search, filters, paging ----------------
    a = bs.put(mk("Sunset beach.png", b"\x89PNG a"), "holiday picture for Alex", "my-game--visual")
    b = bs.put(mk("level-editor.html", "<title>Level Editor</title>x"), "the editor", "my-app")
    c = bs.put(mk("notes.md", "# notes"), "night report", "my-game--integrator")
    d = bs.put(mk("build.apk", b"PK apk"), "", "my-app")
    r = bs.receive((lambda t: (open(t, "wb").write(b"from phone"), t)[1])(bs.receive_tmp()), "phone photo.jpg", "kitchen", "", "phone")
    for i, m in enumerate((a, b, c, d, r)):
        set_meta(m["id"], updated=now - 100 * (i + 1))
    q = lambda **kw: ids(bs.query(**kw)[0])
    check("search: one word in a caption", q(q="holiday") == [a["id"]])
    check("search: every word must match, any case, across fields", q(q="SUNSET alex") == [a["id"]] and q(q="sunset my-app") == [])
    check("search: file name and project match too", q(q="level-editor") == [b["id"]] and q(q="integrator") == [c["id"]])
    check("filter kind", q(kind="image") == [a["id"], r["id"]] and q(kind="app") == [d["id"]] and q(kind="page") == [b["id"]], str(q(kind="image")))
    check("filter project (exact)", q(project="my-app") == [b["id"], d["id"]] and q(project="my-app") == [])
    check("filter direction", q(direction="in") == [r["id"]] and r["id"] not in q(direction="out"))
    bs.set_pinned(c["id"], True)
    check("filter pinned", q(pinned=True) == [c["id"]])
    set_meta(a["id"], seen={"at": now, "v": 1})
    check("filter unseen", a["id"] not in q(unseen=True) and b["id"] in q(unseen=True) and r["id"] not in q(unseen=True))
    check("filters combine", q(kind="image", direction="out") == [a["id"]] and q(q="editor", project="my-app") == [b["id"]])
    check("a project view keeps its own items (and Nell's unassigned received ones)",
          set(ids(bs.query(view={"p": ["my-app"], "g": ""})[0])) == {b["id"], d["id"], r["id"]})
    check("a group view includes its lanes", set(ids(bs.query(view={"p": [], "g": "my-game"})[0])) == {a["id"], c["id"], r["id"]})
    # paging over many items, ties included
    os.environ["BOARD_SHARES_DIR"] = os.path.join(work, "page-store")
    many = [bs.put(mk(f"p{i:03d}.txt", f"page item {i}"), f"cap {i}", "proj-p") for i in range(130)]
    for i, m in enumerate(many):
        set_meta(m["id"], updated=now - (i // 10))  # ten items share each second
    seen_ids, cur, pages = [], None, 0
    while True:
        page, cur, total = bs.query(limit=45, before=cur)
        seen_ids += ids(page)
        pages += 1
        if not cur:
            break
    check("paging: every item once, in order, ties broken by id", len(seen_ids) == 130 and len(set(seen_ids)) == 130 and pages == 3
          and total == 130 and seen_ids == ids(bs._all()), f"{len(seen_ids)} {len(set(seen_ids))} {pages}")
    check("a bad cursor is ignored (first page)", ids(bs.query(limit=5, before="nonsense")[0]) == seen_ids[:5])
    L = bs.listing(None, (), None)
    check("the drawer's first window: 60 newest, a cursor, the totals", len([i for i in L["items"] if i["dir"] == "out"]) == 60
          and L["next"]["out"] and L["next"]["in"] is None and L["total"] == {"out": 130, "in": 0}, json.dumps({k: L[k] for k in ("next", "total")}))
    old_pin = many[-1]["id"]
    bs.set_pinned(old_pin, True)
    L = bs.listing(None, (), None)
    check("…and every pinned item even when older", old_pin in [i["id"] for i in L["items"]])
    check("storage use: total and per project", L["usage"]["n"] == 130 and L["usage"]["bytes"] == sum(m["size"] for m in many)
          and L["usage"]["projects"][0]["p"] == "proj-p" and L["keep"] == {"days": None, "gb": None, "err": ""}, json.dumps(L["usage"])[:200])
    S = bs.listing(None, (), {"q": "cap 12", "limit": 5})
    check("listing with a query is one page of results", S.get("search") and S["total"] == 12 and len(S["items"]) == 5 and S["next"], str(S.get("total")))
    check("public items carry their kind and an imported flag", L["items"][0]["fkind"] == "doc" and L["items"][0]["imported"] is False)

    # ---------------- retention ----------------
    os.environ["BOARD_SHARES_DIR"] = os.path.join(work, "ret-store")
    rs = []
    for i, (name, proj) in enumerate((("old1.png", "pa"), ("old2.mp4", "pb"), ("old3.txt", "pa"), ("mid.png", "pa"), ("new.png", "pb"))):
        m = bs.put(mk("ret/" + name, os.urandom(1000 * (i + 1))), "", proj)
        set_meta(m["id"], updated=now - [40, 35, 31, 10, 0][i] * 86400)
        rs.append(m)
    bs.set_pinned(rs[0]["id"], True)
    check("no config: keep everything", bs.retention_config() == ({"keep_days": None, "max_gb": None, "keep_pinned": True}, None)
          and bs.prune_plan() == [] and bs.retention_due() is None)
    with open(CFG, "w") as f:
        f.write("{not json")
    cfg, err = bs.retention_config()
    check("an unreadable config keeps everything and says so", cfg["keep_days"] is None and err and bs.retention_due() is None)
    with open(CFG, "w") as f:
        json.dump({"keep_days": -3}, f)
    check("a bad value keeps everything and says so", bs.retention_config()[1] and bs.prune_plan(cfg=bs.retention_config()[0]) == [])
    plan = bs.prune_plan(older_than=30)
    check("--older-than: older items, never the pinned one", ids([m for m, _ in plan]) == [rs[1]["id"], rs[2]["id"]], str([(m["name"], w) for m, w in plan]))
    check("--project and --kind narrow it", ids([m for m, _ in bs.prune_plan(project="pa")]) == [rs[2]["id"], rs[3]["id"]]
          and ids([m for m, _ in bs.prune_plan(kind="video")]) == [rs[1]["id"]])
    try:
        bs.prune_plan(kind="nope")
        ok = False
    except bs.BadInput:
        ok = True
    check("an unknown kind is refused", ok)
    with open(CFG, "w") as f:
        json.dump({"keep_days": 30, "max_gb": None, "keep_pinned": True}, f)
    check("config keep_days: older ones go, pinned stays", ids([m for m, _ in bs.prune_plan(cfg=bs.retention_config()[0])]) == [rs[1]["id"], rs[2]["id"]])
    cap_gb = (4000 + 5000) / 1024 ** 3  # room for the newest two only
    check("config max_gb: oldest unpinned first until under the cap", ids([m for m, _ in bs.prune_plan(cfg={"keep_days": None, "max_gb": cap_gb + 1000 / 1024 ** 3, "keep_pinned": True})])
          == [rs[1]["id"], rs[2]["id"]])
    check("keep_pinned false lets the config prune a pinned item", rs[0]["id"] in ids([m for m, _ in bs.prune_plan(cfg={"keep_days": 30, "max_gb": None, "keep_pinned": False})]))
    code, out = cli("prune", "--dry-run")
    check("CLI prune --dry-run lists, removes nothing", code == 0 and out.count("would remove:") == 2 and "nothing was changed" in out and len(bs._all()) == 5, out)
    code, out = cli("prune", "--older-than", "33", "--dry-run")
    check("CLI prune --older-than --dry-run", code == 0 and out.count("would remove:") == 1 and "old2.mp4" in out, out)
    code, out = cli("prune")
    check("CLI prune applies the config", code == 0 and "pruned: 2 item(s)" in out and set(ids(bs._all())) == {rs[0]["id"], rs[3]["id"], rs[4]["id"]}, out)
    os.unlink(CFG)
    code, out = cli("prune")
    check("CLI prune with no config says it keeps everything", code == 0 and "keeps everything" in out and len(bs._all()) == 3, out)
    with open(CFG, "w") as f:
        json.dump({"keep_days": 5}, f)
    first = bs.retention_due(now)
    second = bs.retention_due(now + 3600)
    third = bs.retention_due(now + 90000)
    check("the daily run: once a day, only with a limit, never the pinned one", first == (1, 4000, None) and second is None and third == (0, 0, None)
          and set(ids(bs._all())) == {rs[0]["id"], rs[4]["id"]}, str((first, second, third)))
    os.unlink(CFG)

    # ---------------- import-bridge ----------------
    ob, ib = os.path.join(work, "bridge", "outbox"), os.path.join(work, "bridge", "inbox")
    os.makedirs(ob)
    os.makedirs(ib)
    t1 = time.mktime((2026, 6, 12, 1, 12, 36, 0, 0, -1))

    def put_bridge(d, name, data, side=None, mtime=None):
        p = os.path.join(d, name)
        with open(p, "wb") as f:
            f.write(data if isinstance(data, bytes) else data.encode())
        os.chmod(p, 0o664)
        if side is not None:
            with open(p + ".json", "w") as f:
                json.dump(side, f)
        if mtime:
            os.utime(p, (mtime, mtime))
        return p

    o1 = put_bridge(ob, "20260612T001236Z_NIGHT-REPORT.md", "# night", {"caption": "Night report"}, t1)
    o2 = put_bridge(ob, "20260701T080000Z_shot.png", b"\x89PNG bridge", {"caption": "a shot"}, t1 + 86400 * 19)
    o3 = put_bridge(ob, "20260702T080000Z_page.html", "<title>A Page</title><p>x", None, t1 + 86400 * 20)
    o4 = put_bridge(ob, "level-editor.html", "<title>Editor</title>stable", {"caption": "stable name"}, t1 + 86400 * 30)
    o5 = put_bridge(ob, "20260703T080000Z_dup.png", b"\x89PNG bridge", {"caption": "same bytes as shot"}, t1 + 86400 * 21)
    put_bridge(ob, "20260704T080000Z_part.png.part", b"partial")
    put_bridge(ob, ".pins.json", "[]")
    put_bridge(ob, "20260705T080000Z_gone.png.json", json.dumps({"caption": "orphan sidecar"}))
    o6 = put_bridge(ob, "picks.json", '{"real": "upload"}', None, t1 + 86400 * 22)
    os.makedirs(os.path.join(ob, ".notified"))
    i1 = put_bridge(ib, "20260801T090000Z_from_phone.jpg", b"JPEG phone", {"saved_as": "x", "filename": "from_phone.jpg", "caption": "for Sam",
                                                                         "from": "telegram", "received_at": "2026-08-01T09:00:00+00:00", "size_bytes": 10}, t1 + 86400 * 52)
    put_bridge(ib, "20261117T090000Z_board.png", b"board copy", {"caption": "", "board_id": "abcdefghijkl", "from": "claude-control-upload"}, now)
    env = {"BOARD_BRIDGE_OUTBOX": ob, "BOARD_BRIDGE_INBOX": ib, "BOARD_SHARES_DIR": os.path.join(work, "imp-store")}
    os.environ.update(env)
    code, out = cli("import-bridge", "--dry-run")
    check("dry run: says what it would import, writes nothing", code == 0 and "would import: 5 sent" in out and "and 1 received" in out
          and "skip: 1 put there by Claude Control" in out and "also: 1 file(s) with the same bytes as one already kept" in out
          and "dry run: nothing was written" in out and not os.path.exists(env["BOARD_SHARES_DIR"]), out)
    check("dry run: copies by default (0.70.0), nothing hard-linked", "6 copied" in out and "0 hard-linked" in out, out)
    code, out = cli("import-bridge")
    items = bs._all()
    by = {os.path.basename((m.get("imported") or {}).get("src", "")): m for m in items}
    check("import: 5 sent and 1 received", code == 0 and "imported: 5 sent and 1 received" in out and len(items) == 6, out)
    m1 = by.get("20260612T001236Z_NIGHT-REPORT.md") or {}
    check("…original time, caption, title without the stamp", m1.get("updated") == os.stat(o1).st_mtime and abs(m1.get("created", 0) - (t1 - time.timezone - (3600 if time.localtime(t1).tm_isdst else 0) + time.timezone)) < 86400
          and m1.get("caption") == "Night report" and m1.get("title") == "NIGHT-REPORT.md" and m1.get("name") == "NIGHT-REPORT.md", json.dumps(m1)[:400])
    check("…created from the UTC stamp in the name", m1.get("created") == bi._stamp_time("20260612T001236Z_x"))
    check("…an HTML page's <title>; a stable name kept whole", (by.get("20260702T080000Z_page.html") or {}).get("title") == "A Page"
          and (by.get("level-editor.html") or {}).get("caption") == "stable name")
    check("…a real .json upload imported; scratch, dot files and an orphan sidecar not", "picks.json" in by and not any("part" in k or "gone" in k or "pins" in k for k in by), str(sorted(by)))
    check("…the same bytes twice in the outbox become one item", ("20260701T080000Z_shot.png" in by) != ("20260703T080000Z_dup.png" in by))
    check("…seen, notified, no way to notify, no project", all(m.get("seen", {}).get("v") == 1 and m.get("notified", {}).get("v") == 1 and m.get("notify") == []
                                                               and m.get("project") == "" and not bs.is_unseen(m) for m in items))
    mi = by.get("20260801T090000Z_from_phone.jpg") or {}
    check("…the inbox as received items: caption, time from received_at, via telegram, path kept", mi.get("dir") == "in" and mi.get("caption") == "for Sam"
          and mi.get("via") == "telegram" and mi.get("created") == bi._iso_time("2026-08-01T09:00:00+00:00") and mi.get("bridge") == os.path.realpath(i1), json.dumps(mi)[:300])
    fp = bs.file_of(m1)
    check("…the store's own bytes (another inode, link count 1), the bridge file's mode left alone", fp and os.stat(fp).st_ino != os.stat(o1).st_ino
          and os.stat(fp).st_nlink == 1 and os.stat(o1).st_nlink == 1 and stat.S_IMODE(os.stat(o1).st_mode) == 0o664
          and m1["imported"]["how"] in ("copy", "clone") and open(fp, "rb").read() == open(o1, "rb").read(), str(fp))
    o1_stat, o1_bytes = os.stat(o1), open(o1, "rb").read()
    with open(o1, "ab") as fh:
        fh.write(b" edited outside")
    check("…so a writer on the bridge side cannot change the stored item", open(fp, "rb").read() == o1_bytes and bs._same_bytes(fp, m1))
    with open(o1, "wb") as fh:   # put the fixture back exactly as it was
        fh.write(o1_bytes)
    os.utime(o1, ns=(o1_stat.st_atime_ns, o1_stat.st_mtime_ns))
    check("…no thumbnail made at import (made on first view)", not any(n.startswith(".thumb-") for m in items for n in os.listdir(os.path.join(bs.root(), m["id"]))))
    calls = []
    N = bn.Notifier(senders={"push": lambda m: calls.append(m) or {"ok": True}, "telegram": lambda m: calls.append(m) or {"ok": True}}, stable=0)
    N.tick(time.time())
    N.tick(time.time() + 5)
    check("…the notifier pings nothing for imported items", calls == [])
    code, out = cli("inbox", "5", env={"BOARD_INBOX_DIRS": ib})
    check("…claude-control inbox lists the imported received file once", code == 0 and out.count("from_phone.jpg") == 1, out)
    code, out = cli("import-bridge")
    check("a second run imports nothing new", code == 0 and "would import: 0 sent" in out and "nothing new to import" in out and len(bs._all()) == 6, out)
    with open(o4, "w") as f:
        f.write("<title>Editor</title>stable v2")
    code, out = cli("import-bridge")
    ed = bs.by_slug("level-editor")
    check("a changed file under a stable name (level-editor.html) is a new version of the slugged item, not a new item",
          code == 0 and "imported: 1 sent" in out and len(bs._all()) == 6 and ed and ed["versions"] == 2 and ed["name"] == "level-editor.html", out)
    # --since and --copy into a fresh store
    os.environ["BOARD_SHARES_DIR"] = os.path.join(work, "imp-store2")
    code, out = cli("import-bridge", "--copy", "--since", "2026-07-03")
    items = bs._all()
    check("--since takes only newer files; --copy copies (another inode, mode 600)", code == 0 and len(items) == 4 and all(m["imported"]["how"] == "copy" for m in items)
          and all(os.stat(bs.file_of(m)).st_ino != os.stat(m["imported"]["src"]).st_ino and stat.S_IMODE(os.stat(bs.file_of(m)).st_mode) == 0o600 for m in items),
          out + str([m["name"] for m in items]))
    code, out = cli("import-bridge", "--since", "17/11/2026")
    check("a bad --since is refused (exit 2)", code == 2)
    # another filesystem: /dev/shm when there is one
    shm = "/dev/shm" if os.path.isdir("/dev/shm") and os.access("/dev/shm", os.W_OK) and os.stat("/dev/shm").st_dev != os.stat(work).st_dev else None
    if shm:
        far = tempfile.mkdtemp(prefix="board-history-", dir=shm)
        try:
            os.environ["BOARD_SHARES_DIR"] = os.path.join(far, "store")
            code, out = cli("import-bridge", "--link")
            check("--link across filesystems refuses before writing (exit 2)", code == 2 and "another filesystem" in out and not os.listdir(far) or
                  (os.path.isdir(os.path.join(far, "store")) and not [n for n in os.listdir(os.path.join(far, "store")) if bs.ID_RE.match(n)]), out)
            code, out = cli("import-bridge", "--dry-run")
            check("across filesystems the default copies, and says so", code == 0 and "0 hard-linked" in out and "on another filesystem" in out, out)
        finally:
            shutil.rmtree(far, ignore_errors=True)
    else:
        print("  SKIP no second filesystem (/dev/shm) to test --link refusing")
    plan = bi.plan(None, "auto")
    plan["room"] = False
    try:
        bi.run(plan)
        ok = False
    except bs.StoreError:
        ok = True
    check("a run without room for its copies refuses", ok)

    # ---------------- server ----------------
    sv_store = os.path.join(home, ".local", "state", "claude-board", "shares")
    os.environ["BOARD_SHARES_DIR"] = sv_store
    srvd = [bs.put(mk(f"sv/s{i}.{'png' if i % 2 else 'txt'}", f"server item {i}"), f"server {i}", "proj-s" if i < 5 else "proj-t") for i in range(12)]
    for i, m in enumerate(srvd):
        set_meta(m["id"], updated=now - i)
    senv = {k: v for k, v in os.environ.items() if k not in ("BOARD_SHARES_DIR", "BOARD_BRIDGE_OUTBOX", "BOARD_BRIDGE_INBOX")}
    senv.update(HOME=home, BOARD_OWNER_LOGIN="owner@test", BOARD_NO_PUSH="1", CLAUDE_ACTIVITY_DIR=os.path.join(home, "act"),
                BOARD_CONTROL_AUDIT=os.path.join(home, "audit.log"), BOARD_USAGE_SAMPLER="0")
    sk = socket.socket()
    sk.bind(("127.0.0.1", 0))
    port = sk.getsockname()[1]
    sk.close()
    srv = subprocess.Popen([os.path.join(BIN, "board"), "--serve", f"127.0.0.1:{port}"], env=senv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    OWNER = {"Tailscale-User-Login": "owner@test"}

    def post(path, body, headers=OWNER):
        h = dict(headers, **{"X-Board": "1", "Content-Type": "application/json"})
        rq = urllib.request.Request(base + path, headers=h, method="POST", data=json.dumps(body).encode())
        try:
            with urllib.request.urlopen(rq, timeout=20) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read())
            except ValueError:
                return e.code, {}

    for _ in range(100):
        try:
            urllib.request.urlopen(base + "/api/control/whoami", timeout=2)
            break
        except OSError:
            time.sleep(0.2)
    try:
        check("a visitor cannot search (403)", post("/api/control/shares", {"q": "server"}, {})[0] == 403)
        check("a visitor cannot bulk delete (403)", post("/api/control/shares/delete-many", {"ids": [srvd[0]["id"]]}, {})[0] == 403)
        check("another Tailscale user cannot either", post("/api/control/shares/delete-many", {"ids": [srvd[0]["id"]]}, {"Tailscale-User-Login": "x@y"})[0] == 403)
        rq = urllib.request.Request(base + "/api/control/shares/delete-many", headers=dict(OWNER, **{"Content-Type": "application/json"}), method="POST",
                                    data=json.dumps({"ids": [srvd[0]["id"]]}).encode())
        try:
            urllib.request.urlopen(rq, timeout=10)
            cs = 200
        except urllib.error.HTTPError as e:
            cs = e.code
        check("a cross-site bulk delete is refused (403)", cs == 403)
        c, j = post("/api/control/shares", {})
        check("the owner's first window has paging, totals, usage, keep", c == 200 and j["total"]["out"] == 12 and j["next"]["out"] is None
              and j["usage"]["n"] == 12 and j["keep"]["days"] is None, str(j.get("total")))
        c, j = post("/api/control/shares", {"q": "server", "kind": "image", "project": "proj-s"})
        check("search + kind + project through the route", c == 200 and j["search"] and sorted(i["id"] for i in j["items"]) == sorted(srvd[i]["id"] for i in (1, 3)), str(j)[:300])
        c, j = post("/api/control/shares", {"dir": "out", "limit": 5})
        c2, j2 = post("/api/control/shares", {"dir": "out", "limit": 5, "before": j["next"]})
        check("paging through the route", [i["id"] for i in j["items"] + j2["items"]] == [m["id"] for m in srvd[:10]] and j2["next"])
        c, j = post("/api/control/shares", {"q": 5, "kind": "nope", "project": "../x", "before": "junk", "limit": "x"})
        check("bad search values are ignored, not errors", c == 200 and len(j["items"]) == 12, str(c))
        gone = [srvd[0]["id"], srvd[1]["id"]]
        c, j = post("/api/control/shares/delete-many", {"ids": gone + ["../etc/pass", "nosuchitem12", 7]})
        check("bulk delete removes the chosen items, ignores bad ids", c == 200 and j["deleted"] == gone and j["missing"] == ["nosuchitem12"]
              and not any(bs.get(i) for i in gone) and len(bs._all()) == 10, str(j))
        check("bulk delete with nothing chosen is a 400", post("/api/control/shares/delete-many", {"ids": []})[0] == 400)
        audit = open(senv["BOARD_CONTROL_AUDIT"]).read()
        check("the bulk delete is in the audit log", "share-delete-many" in audit and "2 of 3 deleted" in audit, audit[-300:])
    finally:
        srv.terminate()
        srv.wait(10)
finally:
    shutil.rmtree(work, ignore_errors=True)

print(f"FAIL: {fails} history check(s)" if fails else "OK: all history checks passed")
sys.exit(1 if fails else 0)
