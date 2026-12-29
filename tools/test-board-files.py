#!/usr/bin/env python3
"""Files, pass A of retiring the legacy-bridge (0.66.0; board_store search/resolver, board_import, board_health, board_files).
Throwaway store and board (fake HOME, BOARD_NO_PUSH, BOARD_OWNER_LOGIN); never the real board, tmux or Files store.

Proves: search covers both directions at once; it matches the bridge's name with its `20260610T160742Z_` stamp, the
imported.src path and a pasted old bridge link; imported items show in project and group views; byte-duplicate files keep
their second name and caption as searchable aliases (once, also within one run); the stable-name pages get slugs and a
re-publish is a new version; the bridge's link pin is carried over as a pinned .url; the leaked-token file is never
imported; old bridge links (/in/ /out/ /raw/ /item/<box>/ /files/bridge/) redirect to the Files item for the owner only;
the import timer's unit files are valid and the installer's --dry-run writes nothing; .ps1/.bat/.cmd/.sh are served as
text; a <script> in a .md is never run (the page is rendered on this computer with a scriptless sandbox CSP);
`claude-control health` (exit 0 ok / 1 degraded, --json, names only, no secret value anywhere) and `logs`."""
import json, os, re, shutil, socket, subprocess, sys, tempfile, time, urllib.request, urllib.error

HERE = os.path.dirname(os.path.realpath(__file__))
BIN = os.path.join(HERE, "..", "server", "bin")
sys.path.insert(0, BIN)
fails = 0


def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1


work = tempfile.mkdtemp(prefix="board-files-")
home = os.path.join(work, "home")
os.makedirs(os.path.join(home, ".claude", "sessions"))
os.makedirs(os.path.join(home, ".config", "claude-board"))
ob, ib = os.path.join(work, "bridge", "outbox"), os.path.join(work, "bridge", "inbox")
os.makedirs(ob)
os.makedirs(ib)
STORE = os.path.join(home, ".local", "state", "claude-board", "shares")
os.environ.update(HOME=home, BOARD_SHARES_DIR=STORE, BOARD_NO_PUSH="1", BOARD_BRIDGE_OUTBOX=ob, BOARD_BRIDGE_INBOX=ib)
for k in ("BOARD_TELEGRAM_ENV", "CLAUDE_CONTROL_LOG_FILE"):
    os.environ.pop(k, None)
import board_store as bs  # noqa: E402
import board_import as bi  # noqa: E402

CLI = os.path.join(BIN, "claude-control")
SECRET_TOKEN = "123456789:AAFakeTokenValueForTestingOnly_abcdefghijk"
SECRET_CHAT = "424242424"


def cli(*args, env=None):
    r = subprocess.run([CLI, *args], capture_output=True, text=True, env=dict(os.environ, **(env or {})), timeout=120)
    return r.returncode, r.stdout + r.stderr


def put_bridge(d, name, data, side=None, mtime=None):
    p = os.path.join(d, name)
    with open(p, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode())
    if side is not None:
        with open(p + ".json", "w") as f:
            json.dump(side, f)
    if mtime:
        os.utime(p, (mtime, mtime))
    return p


def ids(items):
    return [m["id"] for m in items]


open(os.path.join(work, "x.txt"), "w").write("plain")
try:
    t0 = time.mktime((2026, 6, 10, 16, 7, 42, 0, 0, -1))
    # a bridge with: a Nell-sent logo (inbox), a sent picture and a byte-identical second copy with another name and
    # caption, the two editors, a leaked-token sidecar pair, a link pin
    logo = put_bridge(ib, "20260610T160742Z_N1_Logo_NoText_2026.png", b"PNG logo bytes", {"caption": "the logo", "from": "telegram", "received_at": "2026-06-10T16:07:42+00:00"}, t0)
    after = put_bridge(ob, "20260701T080000Z_05-dae-front.jpg", b"JPEG same bytes", {"caption": "front"}, t0 + 86400)
    dup = put_bridge(ob, "20260702T080000Z_after-hud-and-overlay.jpg", b"JPEG same bytes", {"caption": "TASK-098 after"}, t0 + 86400 * 2)
    lev = put_bridge(ob, "level-editor.html", "<title>Level editor</title>v1", {"caption": "editor"}, t0 + 86400 * 3)
    put_bridge(ob, "chart-editor.html", "<title>Chart editor</title>v1", None, t0 + 86400 * 3)
    put_bridge(ib, "20260713T090129Z_HOMEPAGE_VAR_HASS_TOKEN.txt.json", json.dumps({"caption": "x"}), None, t0)
    put_bridge(ib, "20260713T090130Z_HASS_TOKEN_notes.txt", "never import me", {"caption": "x"}, t0)
    put_bridge(ob, ".pins.json", json.dumps([{"id": "b2e1d4c3f6", "kind": "link", "label": "HA Test Report", "icon": "x",
                                              "url": "https://hass-lab.example.test/local/test-report/ha-build-test-report.html"},
                                             {"id": "zz", "kind": "link", "label": "bad", "url": "javascript:alert(1)"}]))

    code, out = cli("import-bridge")
    items = bs._all()
    by = {os.path.basename((m.get("imported") or {}).get("src", "")): m for m in items}
    check("import ran; the token file and its sidecar are not in Files", code == 0 and not any("HASS" in k for k in by) and not any("never import" in open(bs.file_of(m)).read(errors="ignore") for m in items if m["name"].endswith(".txt")), out)
    check("the aliasing line is printed", "second name(s) kept as aliases" in out and "1 link pin(s) carried over" in out, out)

    # ---- 1a: both directions at once
    both, _, total = bs.query(q="logo")
    check("1a search with no direction finds a received item and a sent one together", bs.query(q="front")[2] >= 1 and total >= 1
          and bs.query(q="logo", direction="out")[2] == 0 and bs.query(q="logo", direction="in")[2] == 1)
    ids_both = {m["id"] for m in bs.query(q="editor")[0]}
    check("…the editors (sent) and the logo (received) answer one query each", len(ids_both) == 2)

    # ---- 1b: stamp prefix, imported.src, pasted link
    check("1b the stamp-prefixed bridge name finds it", ids(bs.query(q="20260610T160742Z_N1_Logo_NoText_2026.png")[0]) == ids(bs.query(q="N1_Logo")[0]) != [])
    check("…the bridge file name with its stamp, found through imported.src", bs.query(q="20260610T160742Z")[2] == 1)
    check("…a pasted old link /in/<name> and the inbox/<name> form", bs.query(q="/in/20260610T160742Z_N1_Logo_NoText_2026.png")[2] == 1
          and bs.query(q="https://x.example/item/in/20260610T160742Z_N1_Logo_NoText_2026.png?x=1")[2] == 1 and bs.query(q="inbox/20260610T160742Z_N1_Logo_NoText_2026.png")[2] == 1)
    check("…and #name from the bridge's gallery URL", bs.query(q="https://legacy-bridge.example/#20260610T160742Z_N1_Logo_NoText_2026.png")[2] == 1)
    check("…a word that is nowhere still finds nothing", bs.query(q="nosuchthingatall")[2] == 0)

    # ---- 1c: resolver
    r = bs.resolve_bridge("in", "20260610T160742Z_N1_Logo_NoText_2026.png")
    check("1c resolve_bridge: the stamped name, the plain name, any box", r and r["name"] == "N1_Logo_NoText_2026.png"
          and bs.resolve_bridge("", "N1_Logo_NoText_2026.png")["id"] == r["id"] and bs.resolve_bridge("out", "N1_Logo_NoText_2026.png") is None
          and bs.resolve_bridge("in", "%2320260610T160742Z_N1_Logo_NoText_2026.png")["id"] == r["id"] and bs.resolve_bridge("in", "../x") is None)

    # ---- 1d: project and group views
    for view in ({"p": ["my-app"], "g": ""}, {"p": [], "g": "my-game"}):
        got = {m["id"] for m in bs.query(view=view, limit=200)[0]}
        check(f"1d imported items show in the view {view}", r["id"] in got and bs.by_slug("level-editor")["id"] in got)
    check("…the listing for a view carries them too", any(i["id"] == r["id"] for i in bs.listing({"p": ["x"], "g": ""})["items"]))
    mine = bs.put(os.path.join(work, "x.txt"), "", "other-proj")
    check("…another project's own item still stays out of a view that is not its own", mine["id"] not in {m["id"] for m in bs.query(view={"p": ["my-app"], "g": ""}, limit=200)[0]})

    # ---- 1e: aliases
    front = by["20260701T080000Z_05-dae-front.jpg"]
    check("1e the second name and caption of a byte-duplicate are kept on the item", [a["name"] for a in front["aliases"]] == ["after-hud-and-overlay.jpg"]
          and front["aliases"][0]["caption"] == "TASK-098 after")
    check("…searchable by that name, its caption, and its stamped bridge name", all(front["id"] in ids(bs.query(q=q)[0]) for q in
          ("after-hud-and-overlay", "TASK-098", "20260702T080000Z_after-hud")))
    check("…the public item lists it", bs.public(front)["aka"] == ["after-hud-and-overlay.jpg"])
    n_now = len(bs._all())
    code, out = cli("import-bridge")
    check("…a second run adds nothing (aliases and pins are idempotent)", code == 0 and "nothing new" in out and len(bs.get(front["id"])["aliases"]) == 1 and len(bs._all()) == n_now, out)
    # the same file reached through another path (the bridge dirs are bind mounts): still "already imported", never an alias of itself
    def _repath(m):
        imp = m.get("imported") or {}
        if imp.get("src") and not imp["src"].startswith("pin:"):
            imp["src"] = "/elsewhere/bind-mount" + imp["src"]
        return m
    for m in bs._all():
        if (m.get("imported") or {}).get("src"):
            bs.update(m["id"], _repath)
    code, out = cli("import-bridge", "--dry-run")
    check("…the same files seen through another path are not aliased to themselves", code == 0 and "also:" not in out and "would import: 0 sent" in out, out)
    code, out = cli("import-bridge", "--dry-run")
    check("…and plans nothing", "also:" not in out and "would import: 0 sent (0 B) and 0 received (0 B)" in out, out)
    # a twin arriving in the same run as its first copy
    put_bridge(ob, "20260810T080000Z_twin-a.png", b"twin bytes", {"caption": "A"}, t0 + 86400 * 40)
    put_bridge(ob, "20260810T080001Z_twin-b.png", b"twin bytes", {"caption": "B"}, t0 + 86400 * 40 + 1)
    code, out = cli("import-bridge")
    twin = next(m for m in bs._all() if m["name"] == "twin-a.png")
    check("…twins in one run: one item, the second name an alias", code == 0 and [a["name"] for a in twin.get("aliases", [])] == ["twin-b.png"] and not any(m["name"] == "twin-b.png" for m in bs._all()), out)

    # ---- 1f: slugs
    check("1f level-editor.html and chart-editor.html have readable slugs", bs.by_slug("level-editor") and bs.by_slug("level-editor")["name"] == "level-editor.html"
          and bs.by_slug("chart-editor") and bs.by_slug("chart-editor")["name"] == "chart-editor.html")
    with open(lev, "w") as f:
        f.write("<title>Level editor</title>v2 changed")
    os.utime(lev, (t0 + 86400 * 50, t0 + 86400 * 50))
    n_before = len(bs._all())
    code, out = cli("import-bridge")
    ed = bs.by_slug("level-editor")
    check("…a re-publish in place is a new version of the same item", code == 0 and len(bs._all()) == n_before and ed["versions"] == 2 and "v2 changed" in open(bs.file_of(ed)).read(), out)
    # an editor imported before this release has no slug: the backfill gives it one
    bs.update(bs.by_slug("chart-editor")["id"], lambda m: m.update(slug=None))
    check("…an editor imported without a slug gets it on the next run", bs.by_slug("chart-editor") is None and cli("import-bridge")[0] == 0 and bs.by_slug("chart-editor") is not None)
    # a changed file with a normal name still comes in as a new item
    ph = put_bridge(ob, "20260820T080000Z_plain.txt", "one", None, t0 + 86400 * 60)
    cli("import-bridge")
    with open(ph, "w") as f:
        f.write("two two")
    os.utime(ph, (t0 + 86400 * 61, t0 + 86400 * 61))
    n1 = len(bs._all())
    check("…while a changed file under an ordinary name is still imported as its own item", cli("import-bridge")[0] == 0 and len(bs._all()) == n1 + 1)

    # ---- 1g: the link pin
    pin = next((m for m in bs._all() if (m.get("imported") or {}).get("src") == "pin:b2e1d4c3f6"), None)
    check("1g the bridge's link pin is a pinned .url item that opens its link", pin and pin["pinned"] and pin["title"] == "HA Test Report" and pin["name"].endswith(".url")
          and "URL=https://hass-lab.example.test/local/test-report/ha-build-test-report.html" in open(bs.file_of(pin)).read()
          and pin["slug"] == "ha-test-report" and not any((m.get("imported") or {}).get("src") == "pin:zz" for m in bs._all()))
    check("…and it is searchable", pin["id"] in ids(bs.query(q="HA Test Report")[0]) and pin["id"] in ids(bs.query(pinned=True)[0]))

    # ---- health and logs
    envfile = os.path.join(home, ".config", "claude-board", "telegram.env")
    h_env = {"HOME": home}
    code, out = cli("health", env=h_env)
    check("3 health with nothing set up is degraded (exit 1) and says what", code == 1 and "DEGRADED" in out and "notifier: NOT running" in out and "telegram send: NOT configured" in out
          and "telegram inbound: not running" in out and "files:" in out, out)
    bs.beat()
    with open(envfile, "w") as f:
        f.write(f"BRIDGE_BOT_TOKEN={SECRET_TOKEN}\nBRIDGE_ALLOWED_CHAT_ID={SECRET_CHAT}\nUNRELATED_KEY=should-not-be-listed\n")
    os.chmod(envfile, 0o600)
    m1 = bs.put(os.path.join(work, "x.txt"), "receipt test", "proj")
    bs.record_notified(m1["id"], 1, m1["sha256"], {"push": {"ok": True, "n": 1}, "telegram": {"ok": True}})
    code, out = cli("health", env=h_env)
    check("…with a beating notifier, Telegram set and a delivery it is ok (exit 0)", code == 0 and "health: OK" in out and "notifier: running" in out and "telegram send: configured" in out
          and "BRIDGE_BOT_TOKEN set" in out and "BRIDGE_ALLOWED_CHAT_ID set" in out and "last delivery:" in out and "push ok, telegram ok" in out, out)
    check("…no secret value (token, chat id) and no unrelated key name is printed", SECRET_TOKEN not in out and SECRET_CHAT not in out and "UNRELATED" not in out and "should-not" not in out and "AAFake" not in out, out)
    code, out = cli("health", "--json", env=h_env)
    j = json.loads(out)
    check("…--json: the same facts, still no value", code == 0 and j["ok"] and j["notifier"]["alive"] and j["telegram"]["send"]["configured"] and j["telegram"]["send"]["keys"] == {"BRIDGE_ALLOWED_CHAT_ID": "set", "BRIDGE_BOT_TOKEN": "set"}
          and j["telegram"]["inbound"]["running"] is False and j["store"]["imported"] >= 5 and j["last_delivery"]["title"] == "x.txt" and SECRET_TOKEN not in out and SECRET_CHAT not in out, out[:400])
    bs.record_notified(m1["id"], 1, m1["sha256"], {"push": {"ok": False, "err": "no device"}, "telegram": {"ok": False, "err": "HTTP 400"}}, now=time.time() + 5)
    code, out = cli("health", env=h_env)
    check("…a delivery that failed every way is degraded (exit 1)", code == 1 and "FAILED" in out and "last delivery failed in every way" in out, out)
    with open(envfile, "w") as f:
        f.write("BRIDGE_BOT_TOKEN=\nBRIDGE_ALLOWED_CHAT_ID=" + SECRET_CHAT + "\n")
    code, out = cli("health", env=h_env)
    check("…a token left empty is reported as missing, by name", "BRIDGE_BOT_TOKEN missing" in out and "BRIDGE_ALLOWED_CHAT_ID set" in out and SECRET_CHAT not in out, out)
    lf = os.path.join(work, "notifier.log")
    with open(lf, "w") as f:
        f.write("random unrelated line\nnotify: abcdefghijkl v1 -> push ok, telegram failed (https://api.telegram.org/bot" + SECRET_TOKEN + "/sendDocument)\npin: abcdefghijkl [level-editor] now v3\nsomething else\n")
    code, out = cli("logs", "5", env={"CLAUDE_CONTROL_LOG_FILE": lf})
    check("logs shows the notifier lines, only those, with any bot token scrubbed", code == 0 and "notify: abcdefghijkl v1" in out and "pin: abcdefghijkl" in out
          and "unrelated" not in out and "something else" not in out and SECRET_TOKEN not in out and "bot<token>" in out, out)
    code, out = cli("logs", "1", env={"CLAUDE_CONTROL_LOG_FILE": lf})
    check("…n limits it to the newest", code == 0 and "pin: abcdefghijkl" in out and "notify: abcdefghijkl" not in out, out)
    code, out = cli("logs", env={"CLAUDE_CONTROL_LOG_FILE": os.path.join(work, "nope.log")})
    check("…a missing log file is exit 1 with a plain line", code == 1 and "no recent" in out, out)
    code, out = cli("status", m1["id"])
    check("the existing per-item status still works", code == 0 and "x.txt" in out and "FAILED" in out, out)

    # ---- served: ps1 bat cmd sh as text, markdown without script; old links through the real route
    srcd = os.path.join(work, "srcs")
    os.makedirs(srcd)
    served = {}
    for name, body in (("run.ps1", "Get-Date\n"), ("run.bat", "@echo off\n"), ("run.cmd", "echo hi\n"), ("run.sh", "echo hi\n"), ("evil.md", "# Title\n\n<script>alert('x')</script>\n\n<img src=x onerror=alert(1)>\n\n[a](javascript:alert(1))\n")):
        p = os.path.join(srcd, name)
        open(p, "w").write(body)
        served[name] = bs.put(p, "", "proj")["id"]
    senv = {k: v for k, v in os.environ.items() if k not in ("BOARD_BRIDGE_OUTBOX", "BOARD_BRIDGE_INBOX")}
    senv.update(HOME=home, BOARD_OWNER_LOGIN="owner@test", BOARD_NO_PUSH="1", CLAUDE_ACTIVITY_DIR=os.path.join(home, "act"),
                BOARD_CONTROL_AUDIT=os.path.join(home, "audit.log"), BOARD_USAGE_SAMPLER="0")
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

    def get(path, headers=OWNER):
        try:
            with opener.open(urllib.request.Request(base + path, headers=headers), timeout=20) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()

    for _ in range(100):
        try:
            urllib.request.urlopen(base + "/api/control/whoami", timeout=2)
            break
        except OSError:
            time.sleep(0.2)
    try:
        for name in ("run.ps1", "run.bat", "run.cmd", "run.sh"):
            c, h, b = get("/s/" + served[name])
            check(f"2 {name} is served inline as plain text (never run)", c == 200 and h["Content-Type"].startswith("text/plain") and h.get("X-Content-Type-Options") == "nosniff"
                  and h["Content-Disposition"].startswith("inline"), str((c, h.get("Content-Type"))))
        check("2 the Files kind of .ps1 .bat .cmd is Docs", all(bs.kind_of(n) == "doc" for n in ("a.ps1", "a.bat", "a.cmd", "a.psm1")))
        c, h, b = get("/s/" + served["evil.md"] + "?view=frame")
        body = b.decode()
        csp = h.get("Content-Security-Policy", "")
        check("2 a <script> in a .md never runs: no script element, no handler attribute, no javascript: link, a scriptless sandbox CSP",
              c == 200 and "<script" not in body.lower() and "onerror" not in body.lower() and 'href="javascript' not in body.lower() and "<img" not in body.lower()
              and "sandbox" in csp and "allow-scripts" not in csp and "default-src 'none'" in csp, body[body.find("<body"):][:500] + " | " + csp)
        check("…the page itself still renders (heading shown, the link marked as not followed)", "<h1" in body and "link not followed" in body)
        # old bridge links
        want = "/files/i/" + r["id"]
        for path in ("/in/20260610T160742Z_N1_Logo_NoText_2026.png", "/in/N1_Logo_NoText_2026.png", "/raw/20260610T160742Z_N1_Logo_NoText_2026.png",
                     "/item/inbox/20260610T160742Z_N1_Logo_NoText_2026.png", "/files/bridge/in/20260610T160742Z_N1_Logo_NoText_2026.png", "/files/bridge/any/N1_Logo_NoText_2026.png",
                     "/in/20260610T160742Z_N1_Logo_NoText_2026.png?x=1"):
            c, h, b = get(path)
            check(f"1c old link {path[:46]} lands on the Files item", c == 302 and h.get("Location") == want, str((c, h.get("Location"))))
        c, h, b = get("/out/level-editor.html")
        check("1c /out/<stable name> lands on the slugged item", c == 302 and h.get("Location") == "/files/i/" + bs.by_slug("level-editor")["id"], str((c, h.get("Location"))))
        eid = bs.by_slug("level-editor")["id"]
        for ref in (eid, "level-editor"):
            c, h, b = get("/files/i/" + ref)
            boot = b.decode()
            check(f"/files/i/<{'id' if ref == eid else 'slug'}> opens Files on that item", c == 200 and re.search(r'"focus":\s*\{[^}]*"id":\s*"' + re.escape(eid), boot) is not None, str(c))
        c, h, b = get("/files/i/no-such-item")
        check("…an unknown name opens Files with no item, and says the file is gone", c == 200 and '"focus":' not in b.decode() and re.search(r'"gone":\s*true', b.decode()) is not None, str(c))
        c, h, b = get("/files/i/level-editor", {})
        check("…and a visitor gets 403", c == 403, str(c))
        c, h, b = get("/in/level-editor.html")
        check("…the wrong box does not find it: Files opens searching for the name", c == 302 and h.get("Location") == "/files/?q=level-editor.html", str((c, h.get("Location"))))
        c, h, b = get("/in/20260610T160742Z_N1_Logo_NoText_2026.png", {})
        check("…a visitor gets 403, not the redirect", c == 403 and "Location" not in h)
        c, h, b = get("/in/a/b")
        check("…a path that is no bridge link is not claimed (404)", c == 404, str(c))
        c, h, b = get("/files/?q=N1_Logo")
        check("the Files page itself opens for the search link", c == 200 and b"id=\"fq\"" in b)
        # search through the owner's route: both directions
        rq = urllib.request.Request(base + "/api/control/shares", headers=dict(OWNER, **{"X-Board": "1", "Content-Type": "application/json"}), method="POST",
                                    data=json.dumps({"q": "20260610T160742Z N1_Logo", "dir": ""}).encode())
        with urllib.request.urlopen(rq, timeout=20) as resp:
            j = json.loads(resp.read())
        check("1a/1b the route searches both directions and the stamped name", j["search"] and [i["id"] for i in j["items"]] == [r["id"]], str(j)[:300])
        rq = urllib.request.Request(base + "/api/control/shares", headers=dict(OWNER, **{"X-Board": "1", "Content-Type": "application/json"}), method="POST",
                                    data=json.dumps({"p": ["some-project"], "limit": 200}).encode())
        with urllib.request.urlopen(rq, timeout=20) as resp:
            j = json.loads(resp.read())
        check("1d a project view through the route lists the imported items", r["id"] in {i["id"] for i in j["items"]}, str(j)[:200])
    finally:
        srv.terminate()
        srv.wait(10)
finally:
    shutil.rmtree(work, ignore_errors=True)

print(f"FAIL: {fails} files check(s)" if fails else "OK: all files checks passed")
sys.exit(1 if fails else 0)
