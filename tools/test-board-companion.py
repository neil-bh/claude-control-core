#!/usr/bin/env python3
"""Proves the board's side of Claude Control Companion (server/bin/board_companion.py; Claude Control Car
Companion, CCCC, until 0.43.0) offers the app only where it belongs and hands the APK only to the owner.

  * the entry is for an Android phone: a desktop, an iPhone, an Android tablet, a car's browser get nothing
  * a stranger gets 403 from both routes and not one byte of the APK
  * nothing published: the info says so plainly and the download is 404, not an empty file
  * a published APK comes back byte for byte, as an Android package, as a download, and the download is audited
  * a store published before the rename (CCCC-<version>.apk) is still served, kept as the step back, and pruned
  * a file that no longer matches its recorded SHA-256, a record naming a file outside the folder, or a link
    out of it, is refused
  * through a real (throwaway) board: the same gate holds on the wire, and the owner's page carries the entry
    only for an Android phone
Everything lives in a temporary folder; the throwaway board (android-auto/tools/e2e_board.py) has a fake HOME
and a spare port. Nothing real is read, typed into or served."""
import hashlib, io, json, os, shutil, socket, subprocess, sys, tempfile, time, urllib.error, urllib.request

HERE = os.path.dirname(os.path.realpath(__file__))
REPO = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(REPO, "server", "bin"))
tmp = tempfile.mkdtemp(prefix="cccc-test-")
store = os.path.join(tmp, "companion")
os.environ.update(BOARD_OWNER_LOGIN="owner@test", BOARD_COMPANION_DIR=store, BOARD_CONTROL_AUDIT=os.path.join(tmp, "audit.log"))
import board_companion as bc  # noqa: E402
import board_control  # noqa: E402
board_control.AUDIT = os.path.join(tmp, "audit.log")

fails = 0
def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1

PHONE = "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Mobile Safari/537.36"
DESK = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
TABLET = "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
CARUA = "Mozilla/5.0 (Linux; Android 12; Android Automotive) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36"
WINPH = "Mozilla/5.0 (Windows Phone 10.0; Android 6.0.1; Microsoft; Lumia 950) AppleWebKit/537.36 Chrome/52.0 Mobile Safari/537.36 Edge/15"

check("offered to an Android phone", bc.wanted(PHONE))
check("not to a desktop", not bc.wanted(DESK))
check("not to an iPhone", not bc.wanted(IPHONE))
check("not to an Android tablet", not bc.wanted(TABLET))
check("not to a car's own browser", not bc.wanted(CARUA))
check("not to a Windows phone that says Android", not bc.wanted(WINPH))
check("not to a browser that says nothing", not bc.wanted("") and not bc.wanted(None))
check("the page gets nothing off a phone", bc.page_js(DESK) == "" and bc.page_js(IPHONE) == "")
js = bc.page_js(PHONE)
check("a phone's page gets the entry (window.boardCompanion, for the menu and the palette), the sheet and the setup link", "window.boardCompanion=" in js and "cccc://setup?board=" in js
      and "Claude Control for Android" in js and "/api/control/companion/apk" in js)
check("the entry is the general Android app, not the car alone", "Car Companion</" not in js and "Install '+NAME" in js
      and "Android Auto" in js and "Usage notification and widgets" in js and "CC Companion" not in js and "Claude Control Companion" not in js)
check("the entry hides itself on a car-sized screen", "(min-width:1500px) and (max-height:800px)" in js and "fits()" in js)
check("the inline mark cannot close the script early", "</svg>" not in js.split("<script>", 1)[1])
check("the setup link carries only this page's own origin", "encodeURIComponent(location.origin)" in js)
if shutil.which("node"):
    src = os.path.join(tmp, "page.js")
    with open(src, "w") as f:
        f.write(js.split("<script>", 1)[1].rsplit("</script>", 1)[0])
    check("the entry's script parses", subprocess.run(["node", "--check", src], capture_output=True).returncode == 0)
check("the sheet's copy of the mark has its own mask id", "GLYPH2=GLYPH.replace(/cccc-m/g,'cccc-m2')" in js and "+GLYPH2+" in js)


class H:
    """What board_companion needs of a request handler."""
    def __init__(self, login="owner@test", addr="127.0.0.1", extra=None):
        self.client_address = (addr, 1)
        self.headers = dict({"Tailscale-User-Login": login} if login else {}, **(extra or {}))
        self.code, self.out, self.wfile = None, {}, io.BytesIO()
    def send_response(self, c): self.code = c
    def send_header(self, k, v): self.out[k] = v
    def end_headers(self): pass
    def body(self): return self.wfile.getvalue()

def get(path, **kw):
    h = H(**kw)
    bc.handle_get(h, path)
    return h

for who, kw in (("a stranger", {"login": "someone@else"}), ("nobody", {"login": None}), ("the owner's name from another machine", {"addr": "100.64.0.9"})):
    a, b = get("/api/control/companion", **kw), get("/api/control/companion/apk", **kw)
    check(f"{who}: info refused (403)", a.code == 403 and b"latest_version" not in a.body(), a.code)
    check(f"{who}: APK refused (403), no bytes", b.code == 403 and b.out.get("Content-Type") == "application/json" and b"PK" not in b.body(), b.code)

h = get("/api/control/companion")
j = json.loads(h.body())
check("nothing published: the info says so", h.code == 200 and j["available"] is False and "No build" in j["problem"] and j["latest_version"] is None, j)
check("the info carries what the app checks against", j["api"] == bc.API and j["min_app_version"] == bc.MIN_APP_VERSION and "board_version" in j, j)
h = get("/api/control/companion/apk")
check("nothing published: the download is 404 with a reason", h.code == 404 and "No build" in json.loads(h.body())["error"], h.code)
check("an unknown companion path is 404", get("/api/control/companion/../../etc/passwd").code == 404 and get("/api/control/companionx").code == 404)

apk = os.path.join(tmp, "in.apk")
payload = b"PK\x03\x04" + os.urandom(5000)
with open(apk, "wb") as f:
    f.write(payload)
pub = os.path.join(REPO, "android-auto", "tools", "publish")
r = subprocess.run([pub, "--apk", apk, "--version", "0.2.0", "--code", "2"], capture_output=True, text=True)
check("publish puts the file and its record in the folder", r.returncode == 0 and sorted(os.listdir(store)) == ["ClaudeControlCompanion-0.2.0.apk", "changelog.json", "companion.json"], r.stderr or os.listdir(store) if os.path.isdir(store) else r.stderr)
check("publish keeps both private", all(os.stat(os.path.join(store, f)).st_mode & 0o077 == 0 for f in os.listdir(store)))
check("0.57.0: publish copies android-auto/CHANGELOG.json beside the APK as changelog.json, as it is",
      json.load(open(os.path.join(store, "changelog.json"))) == json.load(open(os.path.join(REPO, "android-auto", "CHANGELOG.json"))))
j = json.loads(get("/api/control/companion").body())
check("published: version, code, size and SHA-256 are reported", j["available"] and j["latest_version"] == "0.2.0" and j["latest_code"] == 2
      and j["apk_size"] == len(payload) and j["apk_sha256"] == hashlib.sha256(payload).hexdigest(), j)
h = get("/api/control/companion/apk")
check("the owner gets the APK byte for byte", h.code == 200 and h.body() == payload, h.code)
check("as an Android package, as a download, never sniffed or cached", h.out.get("Content-Type") == "application/vnd.android.package-archive"
      and h.out.get("Content-Disposition") == 'attachment; filename="ClaudeControlCompanion-0.2.0.apk"' and h.out.get("X-Content-Type-Options") == "nosniff"
      and h.out.get("Cache-Control") == "no-store" and h.out.get("Content-Length") == str(len(payload)), h.out)
check("the download is audited", "companion-apk" in open(board_control.AUDIT).read())
n_audit = open(board_control.AUDIT).read().count("companion-apk")
for site in ("cross-site", "same-site"):
    h = get("/api/control/companion/apk", extra={"Sec-Fetch-Site": site})
    check(f"another page cannot start the download ({site}): 403, no bytes", h.code == 403 and payload not in h.body())
check("and that leaves no audit line", open(board_control.AUDIT).read().count("companion-apk") == n_audit)
check("the board's own page and a typed address can", get("/api/control/companion/apk", extra={"Sec-Fetch-Site": "same-origin"}).body() == payload
      and get("/api/control/companion/apk", extra={"Sec-Fetch-Site": "none"}).body() == payload)
other = os.path.join(store, "notes.tmp")
open(other, "w").write("someone else's")
check("publish refuses a file that is not an APK", subprocess.run([pub, "--apk", pub, "--version", "0.3.0"], capture_output=True).returncode != 0
      and json.loads(get("/api/control/companion").body())["latest_version"] == "0.2.0")
check("publish refuses a version that is not numbers", subprocess.run([pub, "--apk", apk, "--version", "../x"], capture_output=True).returncode != 0)

payload2 = b"PK\x03\x04" + os.urandom(6000)
with open(apk, "wb") as f:
    f.write(payload2)
subprocess.run([pub, "--apk", apk, "--version", "0.3.0", "--code", "3"], capture_output=True)
check("a newer publish replaces it and keeps the one before", json.loads(get("/api/control/companion").body())["latest_version"] == "0.3.0"
      and get("/api/control/companion/apk").body() == payload2 and sorted(os.listdir(store)) == ["ClaudeControlCompanion-0.2.0.apk", "ClaudeControlCompanion-0.3.0.apk", "changelog.json", "companion.json", "notes.tmp"], os.listdir(store))
check("publish leaves files that are not its own alone", os.path.exists(other))
os.remove(other)

# a store published before the rename: its CCCC-<version>.apk is served, then kept as the step back, then pruned
for f in os.listdir(store):
    os.remove(os.path.join(store, f))
with open(apk, "wb") as f:
    f.write(payload)
legacy = os.path.join(store, "CCCC-0.3.0.apk")
shutil.copyfile(apk, legacy)
os.chmod(legacy, 0o600)
with open(os.path.join(store, "companion.json"), "w") as f:
    json.dump({"version": "0.3.0", "version_code": 3, "file": "CCCC-0.3.0.apk", "size": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}, f)
h = get("/api/control/companion/apk")
check("an old CCCC-<version>.apk record is still served, under the new download name", h.code == 200 and h.body() == payload
      and h.out.get("Content-Disposition") == 'attachment; filename="ClaudeControlCompanion-0.3.0.apk"', (h.code, h.out))
with open(apk, "wb") as f:
    f.write(payload2)
subprocess.run([pub, "--apk", apk, "--version", "0.4.0", "--code", "4"], capture_output=True)
rec = json.load(open(os.path.join(store, "companion.json")))
check("publishing over it writes the new name and keeps the old file as the step back",
      sorted(os.listdir(store)) == ["CCCC-0.3.0.apk", "ClaudeControlCompanion-0.4.0.apk", "changelog.json", "companion.json"]
      and rec["file"] == "ClaudeControlCompanion-0.4.0.apk" and rec["previous"] == "CCCC-0.3.0.apk", (os.listdir(store), rec))
subprocess.run([pub, "--apk", apk, "--version", "0.4.1", "--code", "5"], capture_output=True)
check("and the next publish prunes it as its own", sorted(os.listdir(store)) == ["ClaudeControlCompanion-0.4.0.apk", "ClaudeControlCompanion-0.4.1.apk", "changelog.json", "companion.json"], os.listdir(store))
for f in os.listdir(store):
    os.remove(os.path.join(store, f))
subprocess.run([pub, "--apk", apk, "--version", "0.3.0", "--code", "3"], capture_output=True)

# a file that changed after it was published
with open(os.path.join(store, "ClaudeControlCompanion-0.3.0.apk"), "r+b") as f:
    f.seek(100); f.write(b"evil")
h, j = get("/api/control/companion/apk"), json.loads(get("/api/control/companion").body())
check("a file that no longer matches its SHA-256 is not served", h.code == 404 and b"evil" not in h.body() and not j["available"] and "checksum" in j["problem"], (h.code, j))
with open(os.path.join(store, "ClaudeControlCompanion-0.3.0.apk"), "ab") as f:
    f.write(b"more")
check("nor one of a different size", get("/api/control/companion/apk").code == 404 and "size" in json.loads(get("/api/control/companion").body())["problem"])

def record(**o):
    base = {"version": "0.3.0", "version_code": 3, "file": "ClaudeControlCompanion-0.3.0.apk", "size": len(payload2), "sha256": hashlib.sha256(payload2).hexdigest()}
    base.update(o)
    with open(os.path.join(store, "companion.json"), "w") as f:
        json.dump(base, f)

secret = os.path.join(tmp, "secret.apk")
with open(secret, "wb") as f:
    f.write(payload2)
record(file="../secret.apk")
check("a record naming a file outside the folder is refused", get("/api/control/companion/apk").code == 404 and not json.loads(get("/api/control/companion").body())["available"])
os.remove(os.path.join(store, "ClaudeControlCompanion-0.3.0.apk"))
os.symlink(secret, os.path.join(store, "ClaudeControlCompanion-0.3.0.apk"))
record()
check("a link out of the folder is refused", get("/api/control/companion/apk").code == 404)
os.remove(os.path.join(store, "ClaudeControlCompanion-0.3.0.apk"))
record()
check("a record whose file is gone: 404, and the info says missing", get("/api/control/companion/apk").code == 404 and "missing" in json.loads(get("/api/control/companion").body())["problem"])
with open(os.path.join(store, "companion.json"), "w") as f:
    f.write("{not json")
check("an unreadable record: 404, the info still answers", get("/api/control/companion/apk").code == 404 and get("/api/control/companion").code == 200)
record(version="<b>1</b>")
check("a record with a version that is not numbers is refused", not json.loads(get("/api/control/companion").body())["available"])
with open(os.path.join(store, "ClaudeControlCompanion-0.3.0.apk"), "wb") as f:
    f.write(payload2)
record()
check("(the record is good again)", get("/api/control/companion/apk").code == 200)
record(version="0.3.0\n")
h = get("/api/control/companion/apk")
check("a version with a line break in it never reaches a header", h.code == 404 and "\n" not in h.out.get("Content-Disposition", ""), h.out)

# ---- on the wire, through a throwaway board: the hook lines in `board` and board_next.py ----
with open(apk, "wb") as f:
    f.write(payload)
for f in os.listdir(store):
    os.remove(os.path.join(store, f))
subprocess.run([pub, "--apk", apk, "--version", "0.2.0", "--code", "2"], capture_output=True)
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
srv = subprocess.Popen([sys.executable, os.path.join(REPO, "android-auto", "tools", "e2e_board.py"), str(port), os.path.join(tmp, "board")],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
base = f"http://127.0.0.1:{port}"

def req(path, headers=None):
    try:
        with urllib.request.urlopen(urllib.request.Request(base + path, headers=headers or {}), timeout=90) as resp:
            return resp.status, resp.read(), dict(resp.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)

try:
    up = False
    for _ in range(100):
        try:
            req("/api/control/whoami"); up = True; break
        except OSError:
            time.sleep(0.2)
    check("the throwaway board started", up)
    OWN = {"Tailscale-User-Login": "owner@test"}
    c, body, hd = req("/api/control/companion", OWN)
    check("board: the owner reads the companion info", c == 200 and json.loads(body)["latest_version"] == "0.2.0", c)
    check("board: a stranger is refused (403)", req("/api/control/companion", {"Tailscale-User-Login": "x@y"})[0] == 403 and req("/api/control/companion")[0] == 403)
    c, body, hd = req("/api/control/companion/apk", OWN)
    check("board: the owner downloads the APK byte for byte", c == 200 and body == payload and hd.get("Content-Type") == "application/vnd.android.package-archive", c)
    c, body, hd = req("/api/control/companion/apk", {"Tailscale-User-Login": "x@y"})
    check("board: another site cannot start the download (403)", req("/api/control/companion/apk", dict(OWN, **{"Sec-Fetch-Site": "cross-site"}))[0] == 403)
    check("board: a stranger gets no APK (403)", c == 403 and body != payload and req("/api/control/companion/apk")[0] == 403, c)
    page = lambda h: req("/", h)[1].decode()
    check("board: the owner's page on an Android phone carries the entry", "cccc://setup" in page(dict(OWN, **{"User-Agent": PHONE})) and "window.boardCompanion=" in page(dict(OWN, **{"User-Agent": PHONE})))
    check("board: not on a desktop or an iPhone", "window.boardCompanion=" not in page(dict(OWN, **{"User-Agent": DESK})) and "cccc://setup" not in page(dict(OWN, **{"User-Agent": DESK})) and "cccc://setup" not in page(dict(OWN, **{"User-Agent": IPHONE})))
    check("board: not for a stranger, even on an Android phone", "cccc://setup" not in page({"User-Agent": PHONE, "Tailscale-User-Login": "x@y"}) and "cccc://setup" not in page({"User-Agent": PHONE}))
    check("board: the palette asks later layers for their commands", "window.boardCommands" in page({"User-Agent": DESK}))
finally:
    srv.terminate()
    try:
        srv.wait(5)
    except subprocess.TimeoutExpired:
        srv.kill()

shutil.rmtree(tmp, ignore_errors=True)
print(f"{'all passed' if not fails else str(fails) + ' FAILED'}")
sys.exit(1 if fails else 0)
