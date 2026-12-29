#!/usr/bin/env python3
"""Files review fixes (0.70.0): the findings of ~/projects/legacy-bridge/docs/plans/2026-11-20-files-review-findings.md.
Throwaway HOME, store, bridge folders, inbox and board; a FAKE local Telegram server (the real API is never called).

Proves: 1 the import ledger (a deleted, pruned or touched imported item is not imported again; --reimport is the way
back; an item imported before the ledger existed is covered when it is deleted); 2 the store owns its bytes (import and
~/Inbox copies are copies, --link is opt-in, repair-links makes private copies of linked store files, dry run changes
nothing); 3 every response of the board carries frame-ancestors 'self' and X-Frame-Options SAMEORIGIN, its other policy
kept; 4 embedded JSON cannot close or open anything in a <script> (hostile captions and names); 5 delete removes the
~/Inbox mirror and our own bridge-inbox copy, never the bridge's own file nor an edited mirror, and max_gb really frees
space; 7 with push having no taker the item goes to Telegram (file up to 20 MB, else the link), `put --wait` sees
DELIVERED, --notify none stays silent, health reads it as ok; 8 `inbox` lists one file once; 12 a Unicode name never
breaks Content-Disposition. (6, Telegram files into ~/Inbox, is in test-board-telegram.py.)"""
import http.server, json, os, shutil, socket, stat, subprocess, sys, tempfile, threading, time, urllib.error, urllib.request

HERE = os.path.dirname(os.path.realpath(__file__))
BIN = os.path.join(HERE, "..", "server", "bin")
sys.path.insert(0, BIN)
fails = 0


def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1


work = tempfile.mkdtemp(prefix="board-review-")
home = os.path.join(work, "home")
os.makedirs(os.path.join(home, ".claude", "sessions"))
os.makedirs(os.path.join(home, ".config", "claude-board"))
OB, IB = os.path.join(work, "bridge", "outbox"), os.path.join(work, "bridge", "inbox")
INBOX = os.path.join(work, "server-inbox")
for d in (OB, IB, INBOX):
    os.makedirs(d)
CFG = os.path.join(work, "shares.json")
STORE = os.path.join(work, "store")
os.environ.update(HOME=home, BOARD_SHARES_DIR=STORE, BOARD_NO_PUSH="1", BOARD_BRIDGE_OUTBOX=OB, BOARD_BRIDGE_INBOX=IB,
                  BOARD_FILES_INBOX=INBOX, BOARD_SHARES_CONFIG=CFG)
os.environ.pop("BOARD_TELEGRAM_ENV", None)
import board_store as bs  # noqa: E402
import board_import as bi  # noqa: E402
import board_notify as bn  # noqa: E402
import board_health as bh  # noqa: E402

CLI = os.path.join(BIN, "claude-control")


def cli(*args, env=None):
    r = subprocess.run([CLI, *args], capture_output=True, text=True, env=dict(os.environ, **(env or {})), timeout=120)
    return r.returncode, r.stdout + r.stderr


def mk(path, data, mtime=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode())
    if mtime:
        os.utime(path, (mtime, mtime))
    return path


def import_all(**kw):
    p = bi.plan(**kw)
    return p, bi.run(p)


srv = None
tg = None
try:
    now = time.time()
    # ---------------- 1. the import ledger ----------------
    a = mk(os.path.join(OB, "20261101T100000Z_alpha.txt"), "alpha bytes", now - 5000)
    b = mk(os.path.join(OB, "20261101T110000Z_beta.txt"), "beta bytes", now - 4000)
    c = mk(os.path.join(OB, "20261101T120000Z_gamma.txt"), "gamma bytes", now - 3000)
    p, got = import_all()
    by = {os.path.basename(m["imported"]["src"]): m for m in bs._all()}
    check("1a three files imported, each leaves a ledger row", len(by) == 3 and len(bs.ledger_load()) == 3, str(got))
    ida, idb = by[os.path.basename(a)]["id"], by[os.path.basename(b)]["id"]
    check("1b deleting an imported item does not bring it back on the next import", bs.delete(ida) and not bi.plan()["items"]
          and bi.plan()["skips"].get("already imported") == 3, str(bi.plan()["skips"]))
    os.utime(a, (now, now))
    check("1c …nor does a touch of the bridge file (the inode and size still match)", not bi.plan()["items"])
    keep = [r for r in bs.ledger_load() if r["src"] == os.path.realpath(a)]   # as if only a's import had been ledgered: b and c predate it
    with open(os.path.join(STORE, bs.LEDGER), "w") as f:
        f.write("".join(json.dumps(r) + "\n" for r in keep))
    check("1d an item imported before the ledger existed: deleting it writes its rows", bs.delete(idb) and any(r["src"] == os.path.realpath(b) for r in bs.ledger_load())
          and not [x for x in bi.plan()["items"] if x[0]["src"] == os.path.realpath(b)])
    with open(CFG, "w") as f:
        json.dump({"keep_days": 1}, f)
    idc = by[os.path.basename(c)]["id"]
    bs.update(idc, lambda m: m.update(updated=now - 10 * 86400))
    n, freed = bs.prune(bs.prune_plan(now=now))
    check("1e keep_days pruning removes it, and it does not come back either", n == 1 and bs.get(idc) is None and not bi.plan()["items"]
          and bi.plan()["skips"].get("already imported") == 3)
    os.unlink(CFG)
    rp = bi.plan(reimport=True)
    check("1f --reimport sees all three again", len(rp["items"]) == 3, str(rp["skips"]))
    code, out = cli("import-bridge", "--reimport")
    check("1g …and brings them back, once (a second --reimport finds the live items and imports nothing)", code == 0 and "imported: 3 sent" in out
          and len(bs._all()) == 3 and not bi.plan(reimport=True)["items"], out)
    code, out = cli("import-bridge")
    check("1h the plain run after that still imports nothing", code == 0 and "nothing new to import" in out, out)

    # ---------------- 2. the store owns its bytes ----------------
    for m in bs._all():
        f = bs.file_of(m)
        check(f"2a import copied (not linked): {m['name']}", os.stat(f).st_nlink == 1 and m["imported"]["how"] in ("copy", "clone"))
        break
    extra = mk(os.path.join(OB, "20261102T100000Z_delta.txt"), "delta bytes")
    p, got = import_all(mode="link")
    md = next(m for m in bs._all() if m["imported"]["src"] == os.path.realpath(extra))
    fd = bs.file_of(md)
    check("2b --link is the explicit opt-in: same inode, link count 2", md["imported"]["how"] == "link" and os.stat(fd).st_nlink == 2)
    outside = mk(os.path.join(work, "inbox-user", "edit.txt"), "inbox original")
    mi = bs.put(outside, "x")
    fmi = bs.file_of(mi)
    os.unlink(fmi)
    os.link(outside, fmi)                # the pre-0.70.0 ~/Inbox arrangement
    with open(outside, "ab") as fh:      # a session edits its ~/Inbox file
        fh.write(b" EDITED")
    code, out = cli("repair-links", "--dry-run")
    check("2c repair-links --dry-run counts the two linked files and changes nothing", code == 0 and "2 store file(s)" in out
          and os.stat(fd).st_nlink == 2 and os.stat(bs.file_of(mi)).st_nlink == 2, out)
    code, out = cli("repair-links")
    check("2d repair-links gives each its own bytes, atomically, content intact; a changed one is reported", code == 0 and "repaired: 2 of 2" in out
          and "had been changed from outside" in out and os.stat(fd).st_nlink == 1 and os.stat(bs.file_of(mi)).st_nlink == 1
          and open(fd, "rb").read() == b"delta bytes" and open(bs.file_of(mi), "rb").read() == b"inbox original EDITED"
          and stat.S_IMODE(os.stat(fd).st_mode) == 0o600
          and not [n for n in os.listdir(os.path.join(STORE, md["id"])) if n.startswith(".tmp")], out)
    with open(extra, "ab") as fh:
        fh.write(b" and later edits")
    check("2e …and a writer outside no longer changes the stored bytes", open(fd, "rb").read() == b"delta bytes")
    code, out = cli("repair-links")
    check("2f a second run finds nothing", code == 0 and "repaired: 0 of 0" in out, out)

    # ---------------- 5. delete takes the mirrors; prune frees space ----------------
    def receive(name, data, caption=""):
        t = bs.receive_tmp()
        open(t, "wb").write(data)
        return bs.receive(t, name, caption, "", "phone")
    r1 = receive("holiday.txt", b"holiday bytes")
    ib1, br1 = r1["inbox"], r1["bridge"]
    check("5a a received file has its own ~/Inbox copy and its own bridge-inbox copy (with sidecar)", os.path.isfile(ib1) and os.path.isfile(br1)
          and os.path.isfile(br1 + ".json") and os.stat(ib1).st_nlink == 1 and not os.path.samefile(ib1, bs.file_of(r1)), f"{ib1} {br1}")
    check("5b delete removes the item, the inbox copy, the bridge-inbox copy and its sidecar, and the empty day folder",
          bs.delete(r1["id"]) and not os.path.exists(ib1) and not os.path.exists(br1) and not os.path.exists(br1 + ".json")
          and not os.path.exists(os.path.dirname(ib1)))
    r2 = receive("edited.txt", b"first version")
    open(r2["inbox"], "ab").write(b" then Nell's session edited it")
    bs.delete(r2["id"])
    check("5c an inbox file that was edited since is left alone (it is not our bytes any more)", os.path.isfile(r2["inbox"]))
    theirs = mk(os.path.join(IB, "20261103T100000Z_phone.jpg"), b"jpeg from telegram", now - 100)
    with open(theirs + ".json", "w") as f:
        json.dump({"caption": "c", "from": "telegram", "chat_id": 1, "received_at": "2026-11-03T10:00:00+00:00"}, f)
    import_all()
    mt = next(m for m in bs._all() if m.get("bridge") == os.path.realpath(theirs))
    bs.delete(mt["id"])
    check("5d delete of an imported received item never touches the bridge's own file", os.path.isfile(theirs) and os.path.isfile(theirs + ".json"))
    for m in list(bs._all()):
        bs.delete(m["id"])
    for i in range(3):
        receive(f"big{i}.bin", os.urandom(1024 * 1024))
    du = lambda d: sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(d) for f in fs)
    before = du(STORE) + du(INBOX)
    n, freed = bs.prune(bs.prune_plan(cfg={"keep_days": None, "max_gb": 1.5 / 1024, "keep_pinned": True}))
    after = du(STORE) + du(INBOX)
    left = [f for r, _, fs in os.walk(INBOX) for f in fs if f.startswith("big")]
    check("5e max_gb pruning removes items AND their inbox copies: the disk really shrinks", n >= 1 and before - after >= 1024 * 1024 * 2 * 0.9
          and len(left) == 3 - n and freed >= n * 1024 * 1024, f"n={n} before={before} after={after} left={left}")

    # ---------------- 4. embedded JSON ----------------
    hostile = '<!--<script>alert(1)</script>'
    s = bs.script_json({"c": hostile + "&  >", "n": "</script><script>x"})
    check("4a script_json escapes < > & U+2028 U+2029 (and round-trips)", not any(ch in s for ch in "<>&  ")
          and json.loads(s) == {"c": hostile + "&  >", "n": "</script><script>x"}, s)
    stale = [f for f in os.listdir(BIN) if os.path.isfile(os.path.join(BIN, f)) and not f.endswith((".js", ".pyc")) and f != "board_settings.py"
             and 'replace("</", "<\\\\/")' in open(os.path.join(BIN, f), encoding="utf-8", errors="replace").read()]
    check("4b no embedded blob still uses the old </ only escape", not stale, str(stale))

    # ---------------- the board: 3 headers, 4 hostile page, 12 names ----------------
    hs = bs.put(mk(os.path.join(work, "src", "<!--<script>x.txt"), "hostile file"), hostile, "proj<!--<script>", title="</script><script>alert(2)")
    sk = socket.socket()
    sk.bind(("127.0.0.1", 0))
    port = sk.getsockname()[1]
    sk.close()
    senv = {k: v for k, v in os.environ.items()}
    senv.update(HOME=home, BOARD_OWNER_LOGIN="owner@test", BOARD_NO_PUSH="1", CLAUDE_ACTIVITY_DIR=os.path.join(home, "act"),
                BOARD_CONTROL_AUDIT=os.path.join(home, "audit.log"), BOARD_USAGE_SAMPLER="0")
    srv = subprocess.Popen([os.path.join(BIN, "board"), "--serve", f"127.0.0.1:{port}"], env=senv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    OWNER = {"Tailscale-User-Login": "owner@test"}

    def get(path, headers=OWNER):
        rq = urllib.request.Request(base + path, headers=headers)
        try:
            with urllib.request.urlopen(rq, timeout=20) as r:
                return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    for _ in range(100):
        try:
            urllib.request.urlopen(base + "/api/control/whoami", timeout=2)
            break
        except OSError:
            time.sleep(0.2)
    pages = {"/": get("/"), "/files/": get("/files/"), f"/files/i/{hs['id']}": get(f"/files/i/{hs['id']}"), f"/s/{hs['id']}": get(f"/s/{hs['id']}"),
             "/secrets/": get("/secrets/"), "/files/ as a visitor (403)": get("/files/", {}), "/api/state": get("/api/state"), "/nope": get("/nope")}
    bad = {k: (v[0], v[1].get_all("Content-Security-Policy"), v[1].get("X-Frame-Options")) for k, v in pages.items()
           if not (any("frame-ancestors 'self'" in x for x in (v[1].get_all("Content-Security-Policy") or [])) and v[1].get("X-Frame-Options") == "SAMEORIGIN")}
    check("3a every response (pages, a 403, JSON, a 404, a served file) says frame-ancestors 'self' and X-Frame-Options SAMEORIGIN", not bad, str(bad))
    check("3b …the pages' own policies are kept beside it (page CSP, the sandbox on a served HTML/other file)",
          any("default-src 'none'" in x for x in pages["/"][1].get_all("Content-Security-Policy"))
          and any("frame-src 'self'" in x for x in pages["/"][1].get_all("Content-Security-Policy")))
    hh = bs.put(mk(os.path.join(work, "src", "page.html"), "<title>p</title><script>1</script>"), "page", "p")
    st, hd, _ = get(f"/s/{hh['id']}")
    check("3c …a user's HTML page keeps its sandbox policy and can still be framed by our own viewer (same origin)", st == 200
          and any(x.startswith("sandbox allow-scripts") for x in hd.get_all("Content-Security-Policy"))
          and any("frame-ancestors 'self'" in x for x in hd.get_all("Content-Security-Policy")), str(hd.get_all("Content-Security-Policy")))
    st, hd, body = get("/files/")
    page = body.decode()
    check("4c hostile caption, title and project do not appear raw in the Files page, and the page boot still parses",
          st == 200 and "<!--<script" not in page and "alert(2)" in page and "\\u003c!--\\u003cscript" in page, page[:100])
    blob = page.split('<script id="fboot" type="application/json">', 1)[1].split("</script>", 1)[0]
    boot = json.loads(blob)
    check("4d …and the boot data carries the original text unharmed", hostile in json.dumps(boot) and "</script><script>alert(2)" in json.dumps(boot))
    check("4e the Files page for that one item opens (focus) with the same escaping", get(f"/files/i/{hs['id']}")[0] == 200 and b"<!--<script" not in get(f"/files/i/{hs['id']}")[2])
    uni = bs.put(mk(os.path.join(work, "src", "café ☕.txt"), "uni"), "", "p")
    check("12a content_disposition: a Unicode name gets an ASCII fallback and filename*, and fits a header", all(
        v.encode("latin-1") and "filename*=UTF-8''" in v for v in [bs.content_disposition("attachment", "café ☕.txt")])
        and 'filename="cafe' not in bs.content_disposition("inline", "plain.txt") and bs.content_disposition("inline", 'a"b.txt') == 'inline; filename="ab.txt"',
        bs.content_disposition("attachment", "café ☕.txt"))
    st, hd, _ = get(f"/s/{uni['id']}/dl")
    check("12b …and the board serves such a file (its stored name is ASCII; the header is valid)", st == 200 and hd.get("Content-Disposition", "").startswith("attachment"))
    status, hd, _ = get("/api/share/..%2fx")
    check("12c …(the transcript-file route answers a bad path without a 500)", status < 500)

    # ---------------- 7. Telegram fallback ----------------
    class Fake:
        seen = []
        ok = True

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            Fake.seen.append((self.path.rsplit("/", 1)[-1], self.headers.get("Content-Type", ""), body))
            raw = json.dumps({"ok": Fake.ok, "result": {}, **({} if Fake.ok else {"description": "Bad Request: nope"})}).encode()
            self.send_response(200 if Fake.ok else 400)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    tg = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=tg.serve_forever, daemon=True).start()
    bn.TG_API = f"http://127.0.0.1:{tg.server_address[1]}"
    envf = os.path.join(work, "telegram.env")
    open(envf, "w").write("BRIDGE_BOT_TOKEN=123456:FAKEfakeFAKEfakeFAKEfakeFAKEfake1\nBRIDGE_ALLOWED_CHAT_ID=4242\n")
    os.chmod(envf, 0o600)
    os.environ["BOARD_TELEGRAM_ENV"] = envf
    os.environ.pop("BOARD_NO_PUSH")
    nopush = lambda m: {"ok": False, "n": 0, "err": "no phone or browser has alerts switched on"}
    pushed = []
    senders = {"push": nopush, "telegram": bn.send_telegram}
    N = bn.Notifier(senders=senders, fallback=bn.send_telegram_fallback, every=0.2, stable=0.3)
    N.start()

    def put_wait(path, *extra, secs="15"):
        return cli("put", path, "a caption", "--project", "t", "--wait", secs, *extra)

    code, out = put_wait(mk(os.path.join(work, "src", "report.txt"), "REPORT-BYTES"))
    sent = [s for s in Fake.seen if s[0] == "sendDocument" and b"REPORT-BYTES" in s[2]]   # (items put earlier in this run are notified too)
    check("7a push has no taker, Telegram is set up: the file goes to the owner chat and put --wait says DELIVERED", code == 0 and "DELIVERED" in out
          and len(sent) == 1 and b'name="chat_id"' in sent[0][2], out + str([s[0] for s in Fake.seen]))
    rp = [m for m in bs._all() if m.get("name") == "report.txt"][0]
    rc = rp["notified"]
    check("7b the receipt records both ways: push failed, telegram ok with fallback: true", rc["push"]["ok"] is False and rc["telegram"]["ok"] is True
          and rc["telegram"].get("fallback") is True, json.dumps(rc))
    h = bh.collect()
    check("7c health reads a delivery by fallback as ok (degraded only when every channel failed)", h["last_delivery"]["ok"] is True
          and not any("failed in every way" in x for x in h["problems"]) and any("fallback" in x for x in bh.lines(h)), str(h["problems"]))
    Fake.seen.clear()
    saved, bn.FALLBACK_MAX = bn.FALLBACK_MAX, 8
    code, out = put_wait(mk(os.path.join(work, "src", "large.txt"), "x" * 100))
    bn.FALLBACK_MAX = saved
    check("7d a file over the fallback size sends the notice and link, not the file", code == 0 and [s[0] for s in Fake.seen] == ["sendMessage"]
          and b"/s/" in Fake.seen[0][2], str([s[0] for s in Fake.seen]) + out)
    Fake.seen.clear()
    code, out = cli("put", mk(os.path.join(work, "src", "quiet.txt"), "shh"), "--notify", "none")
    time.sleep(2.5)
    check("7e --notify none stays silent (no fallback)", code == 0 and not Fake.seen, out)
    senders["push"] = lambda m: {"ok": True, "n": 1}
    code, out = put_wait(mk(os.path.join(work, "src", "pushed.txt"), "pushed"))
    check("7f when push works Telegram is not used", code == 0 and "DELIVERED" in out and not Fake.seen, out)
    senders["push"] = nopush
    Fake.ok = False
    code, out = put_wait(mk(os.path.join(work, "src", "fails.txt"), "fails"))
    check("7g every channel failing is NOT DELIVERED (exit 1) with both reasons", code == 1 and "NOT DELIVERED" in out and "push:" in out and "telegram:" in out
          and "FAKEfake" not in out, out)
    h = bh.collect()
    check("7h …and health is degraded for it", h["last_delivery"]["ok"] is False and any("failed in every way" in x for x in h["problems"]))
    Fake.ok = True
    open(envf, "w").write("")
    code, out = put_wait(mk(os.path.join(work, "src", "nocfg.txt"), "nocfg"), secs="10")
    check("7i Telegram not configured: nothing to fall back on, NOT DELIVERED", code == 1 and "NOT DELIVERED" in out, out)

    # ---------------- 8. inbox lists a file once ----------------
    real = os.path.join(work, "inbox-real")
    os.makedirs(real)
    os.symlink(real, os.path.join(work, "inbox-alias"))
    mk(os.path.join(real, "one-file.txt"), "listed once")
    code, out = cli("inbox", "10", env={"BOARD_INBOX_DIRS": f"{real}:{os.path.join(work, 'inbox-alias')}"})
    check("8 the same file reached through two inbox folders is listed once", code == 0 and out.count("one-file.txt") == 1, out)
finally:
    if srv:
        srv.terminate()
        try:
            srv.wait(10)
        except subprocess.TimeoutExpired:
            srv.kill()
    if tg:
        tg.shutdown()
    shutil.rmtree(work, ignore_errors=True)
print(f"\n{'FAIL' if fails else 'OK'}: {fails} failure(s)")
sys.exit(1 if fails else 0)
