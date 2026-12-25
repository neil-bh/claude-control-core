#!/usr/bin/env python3
"""Proves the board's side of Claude Control for Windows (server/bin/board_windows.py) hands the app's update
only to the owner, only as published, and only on its two fixed paths.

  * a stranger, nobody, or the owner's name from another machine gets 403 from both routes and no bytes
  * nothing published: latest.json says so plainly (available false) and the download is 404, not an empty file
  * windows/tools/publish writes the exe and windows.json privately, keeps one step back, prunes older builds,
    leaves other files alone, and refuses a file that is not a Windows program or a version that is not numbers
  * a published exe comes back byte for byte, as a download named for its version, with its version and SHA-256
    in headers, never cached or sniffed, and the download is audited
  * another site cannot start the download; the board's page, a typed address and the app (no header) can
  * a file changed after publishing, a different size, a record naming a file outside the folder, a link out of
    it, a version with a line break: refused
  * no path parameters: only the exact two paths answer; anything else under /api/windows/ is 404
  * through a real (throwaway) board: the same on the wire
Everything lives in a temporary folder; the throwaway board (android-auto/tools/e2e_board.py) has a fake HOME and a
spare port. Nothing real is read or served."""
import hashlib, io, json, os, shutil, socket, subprocess, sys, tempfile, time, urllib.error, urllib.request

HERE = os.path.dirname(os.path.realpath(__file__))
REPO = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(REPO, "server", "bin"))
tmp = tempfile.mkdtemp(prefix="ccw-test-")
store = os.path.join(tmp, "windows")
os.environ.update(BOARD_OWNER_LOGIN="owner@test", BOARD_WINDOWS_DIR=store, BOARD_CONTROL_AUDIT=os.path.join(tmp, "audit.log"))
import board_windows as bw  # noqa: E402
import board_control  # noqa: E402
board_control.AUDIT = os.path.join(tmp, "audit.log")

fails = 0
def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1


class H:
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
    bw.handle_get(h, path)
    return h

LATEST, EXE = "/api/windows/latest.json", "/api/windows/ClaudeControl.exe"
for who, kw in (("a stranger", {"login": "someone@else"}), ("nobody", {"login": None}), ("the owner's name from another machine", {"addr": "100.64.0.9"})):
    a, b = get(LATEST, **kw), get(EXE, **kw)
    check(f"{who}: latest.json refused (403)", a.code == 403 and b"sha256" not in a.body(), a.code)
    check(f"{who}: exe refused (403), no bytes", b.code == 403 and b.out.get("Content-Type") == "application/json" and b"MZ" not in b.body(), b.code)

h = get(LATEST)
j = json.loads(h.body())
check("nothing published: latest.json says so", h.code == 200 and j["available"] is False and "No Windows build" in j["problem"] and j["version"] == "", j)
check("latest.json names the one download path", j["url"] == EXE, j)
h = get(EXE)
check("nothing published: the download is 404 with a reason", h.code == 404 and "No Windows build" in json.loads(h.body())["error"], h.code)
for p in ("/api/windows/", "/api/windows/ClaudeControl-1.0.0.exe", "/api/windows/../../etc/passwd", "/api/windows/latest.json/x",
          "/api/windows/windows.json", "/api/windows/ClaudeControl.exe/", "/api/windows/claudecontrol.exe"):
    check(f"no path parameters: {p} is 404", get(p).code == 404)

payload = b"MZ" + os.urandom(7000)
exe = os.path.join(tmp, "in.exe")
with open(exe, "wb") as f:
    f.write(payload)
pub = os.path.join(REPO, "windows", "tools", "publish")
r = subprocess.run([pub, "--exe", exe, "--version", "1.0.0", "--commit", "abc123def456"], capture_output=True, text=True)
check("publish puts the exe and its record in the folder", r.returncode == 0 and sorted(os.listdir(store)) == ["ClaudeControl-1.0.0.exe", "changelog.json", "windows.json"],
      r.stderr or (os.listdir(store) if os.path.isdir(store) else ""))
check("publish keeps both private", all(os.stat(os.path.join(store, f)).st_mode & 0o077 == 0 for f in os.listdir(store)))
check("0.57.0: publish copies windows/CHANGELOG.json beside the exe as changelog.json, as it is",
      json.load(open(os.path.join(store, "changelog.json"))) == json.load(open(os.path.join(REPO, "windows", "CHANGELOG.json"))))
j = json.loads(get(LATEST).body())
check("published: version, size, SHA-256 and commit are reported", j["available"] and j["version"] == "1.0.0" and j["size"] == len(payload)
      and j["sha256"] == hashlib.sha256(payload).hexdigest() and j["commit"] == "abc123def456" and j["built"], j)
h = get(EXE)
check("the owner gets the exe byte for byte", h.code == 200 and h.body() == payload, h.code)
check("as a Windows program, as a download, never sniffed or cached", h.out.get("Content-Type") == "application/vnd.microsoft.portable-executable"
      and h.out.get("Content-Disposition") == 'attachment; filename="ClaudeControl-1.0.0.exe"' and h.out.get("X-Content-Type-Options") == "nosniff"
      and h.out.get("Cache-Control") == "no-store" and h.out.get("Content-Length") == str(len(payload)), h.out)
check("with its version and SHA-256 in headers", h.out.get("X-App-Version") == "1.0.0" and h.out.get("X-Content-SHA256") == hashlib.sha256(payload).hexdigest(), h.out)
check("the download is audited", "windows-exe" in open(board_control.AUDIT).read())
n_audit = open(board_control.AUDIT).read().count("windows-exe")
for site in ("cross-site", "same-site"):
    h = get(EXE, extra={"Sec-Fetch-Site": site})
    check(f"another page cannot start the download ({site}): 403, no bytes", h.code == 403 and payload not in h.body())
check("and that leaves no audit line", open(board_control.AUDIT).read().count("windows-exe") == n_audit)
check("the board's page, a typed address and the app can", get(EXE, extra={"Sec-Fetch-Site": "same-origin"}).body() == payload
      and get(EXE, extra={"Sec-Fetch-Site": "none"}).body() == payload and get(EXE).body() == payload)

other = os.path.join(store, "notes.tmp")
open(other, "w").write("someone else's")
notexe = os.path.join(tmp, "x.bin")
open(notexe, "wb").write(b"PK" + os.urandom(100))
check("publish refuses a file that is not a Windows program", subprocess.run([pub, "--exe", notexe, "--version", "1.1.0"], capture_output=True).returncode != 0
      and json.loads(get(LATEST).body())["version"] == "1.0.0")
check("publish refuses a version that is not numbers", subprocess.run([pub, "--exe", exe, "--version", "../x"], capture_output=True).returncode != 0)
check("publish refuses a commit that is not a short sha", subprocess.run([pub, "--exe", exe, "--version", "1.1.0", "--commit", "a b"], capture_output=True).returncode != 0)
payload2 = b"MZ" + os.urandom(8000)
with open(exe, "wb") as f:
    f.write(payload2)
subprocess.run([pub, "--exe", exe, "--version", "1.1.0"], capture_output=True)
rec = json.load(open(os.path.join(store, "windows.json")))
check("a newer publish replaces it and keeps the one before", json.loads(get(LATEST).body())["version"] == "1.1.0" and get(EXE).body() == payload2
      and rec["previous"] == "ClaudeControl-1.0.0.exe"
      and sorted(os.listdir(store)) == ["ClaudeControl-1.0.0.exe", "ClaudeControl-1.1.0.exe", "changelog.json", "notes.tmp", "windows.json"], os.listdir(store))
subprocess.run([pub, "--exe", exe, "--version", "1.2.0"], capture_output=True)
check("the next publish prunes the oldest, leaves other files alone",
      sorted(os.listdir(store)) == ["ClaudeControl-1.1.0.exe", "ClaudeControl-1.2.0.exe", "changelog.json", "notes.tmp", "windows.json"], os.listdir(store))
subprocess.run([pub, "--exe", exe, "--version", "1.2.0"], capture_output=True)
check("publishing the same version again keeps the real step back", json.load(open(os.path.join(store, "windows.json")))["previous"] == "ClaudeControl-1.1.0.exe")
os.remove(other)

fp = os.path.join(store, "ClaudeControl-1.2.0.exe")
with open(fp, "r+b") as f:
    f.seek(100); f.write(b"evil")
h, j = get(EXE), json.loads(get(LATEST).body())
check("a file that no longer matches its SHA-256 is not served", h.code == 404 and b"evil" not in h.body() and not j["available"] and "checksum" in j["problem"], (h.code, j))
with open(fp, "ab") as f:
    f.write(b"more")
check("nor one of a different size", get(EXE).code == 404 and "size" in json.loads(get(LATEST).body())["problem"])

def record(**o):
    base = {"version": "1.2.0", "file": "ClaudeControl-1.2.0.exe", "size": len(payload2), "sha256": hashlib.sha256(payload2).hexdigest()}
    base.update(o)
    with open(os.path.join(store, "windows.json"), "w") as f:
        json.dump(base, f)

secret = os.path.join(tmp, "ClaudeControl-9.9.9.exe")
with open(secret, "wb") as f:
    f.write(payload2)
record(file="../ClaudeControl-9.9.9.exe")
check("a record naming a file outside the folder is refused", get(EXE).code == 404 and not json.loads(get(LATEST).body())["available"])
os.remove(fp)
os.symlink(secret, fp)
record()
check("a link out of the folder is refused", get(EXE).code == 404)
os.remove(fp)
record()
check("a record whose file is gone: 404, and latest.json says missing", get(EXE).code == 404 and "missing" in json.loads(get(LATEST).body())["problem"])
with open(os.path.join(store, "windows.json"), "w") as f:
    f.write("{not json")
check("an unreadable record: 404, latest.json still answers", get(EXE).code == 404 and get(LATEST).code == 200)
with open(fp, "wb") as f:
    f.write(payload2)
record()
check("(the record is good again)", get(EXE).code == 200)
record(version="1.2.0\n")
h = get(EXE)
check("a version with a line break never reaches a header", h.code == 404 and "\n" not in h.out.get("X-App-Version", ""), h.out)
record(file="other.exe")
check("a record naming a file that is not a ClaudeControl build is refused", get(EXE).code == 404)
notmz = b"PK" + payload2[2:]
with open(fp, "wb") as f:
    f.write(notmz)
record(size=len(notmz), sha256=hashlib.sha256(notmz).hexdigest())
check("a recorded file that is not a Windows program is not served", get(EXE).code == 404)

# ---- on the wire, through a throwaway board: the hook line in `board` ----
for f in os.listdir(store):
    os.remove(os.path.join(store, f))
with open(exe, "wb") as f:
    f.write(payload)
subprocess.run([pub, "--exe", exe, "--version", "1.0.0"], capture_output=True)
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
    c, body, _hd = req(LATEST, OWN)
    check("board: the owner reads latest.json", c == 200 and json.loads(body)["version"] == "1.0.0", c)
    check("board: a stranger is refused (403)", req(LATEST, {"Tailscale-User-Login": "x@y"})[0] == 403 and req(LATEST)[0] == 403)
    c, body, hd = req(EXE, OWN)
    check("board: the owner downloads the exe byte for byte", c == 200 and body == payload and hd.get("Content-Type") == "application/vnd.microsoft.portable-executable", c)
    check("board: another site cannot start the download (403)", req(EXE, dict(OWN, **{"Sec-Fetch-Site": "cross-site"}))[0] == 403)
    c, body, _hd = req(EXE, {"Tailscale-User-Login": "x@y"})
    check("board: a stranger gets no exe (403)", c == 403 and body != payload and req(EXE)[0] == 403, c)
    check("board: a query picks nothing", req(EXE + "?file=../../x", OWN)[1] == payload and req("/api/windows/x?f=latest.json", OWN)[0] == 404)
finally:
    srv.terminate()
    try:
        srv.wait(5)
    except subprocess.TimeoutExpired:
        srv.kill()

shutil.rmtree(tmp, ignore_errors=True)
print(f"{'all passed' if not fails else str(fails) + ' FAILED'}")
sys.exit(1 if fails else 0)
