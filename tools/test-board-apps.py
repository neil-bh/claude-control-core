#!/usr/bin/env python3
"""Proves the menu's "is it installed, and where do I get it" (server/bin/board_apps.py, 0.50.0).

  * versions compare the way an app reports them (the Companion says "0.4" for 0.4.x: never a false "Update")
  * a Companion or Tray calling as the owner is noted per device (the Tailscale machine name, never its address),
    at most once a minute; a visitor with the same User-Agent, or a browser, is never noted
  * the apps API says installed / outdated / not seen / can't tell / running, from that record and this computer itself
  * RBV Control counts as running only while something listens on its tunnel port; Tunnel Control is always "can't tell"
  * a Windows app's report (POST /api/control/apps/report) is owner-only and same-origin, and turns "can't tell" into
    installed / outdated
  * downloads: owner only (a visitor gets 403 and no bytes), only from the board itself, the exact published bytes with
    the right headers, and nothing at all once a file stops matching its release (checksum, size, a link, missing)
Everything lives in a temporary folder (BOARD_APPS_SEEN, BOARD_TUNNEL_RELEASE, BOARD_RBV_RELEASE, BOARD_COMPANION_DIR,
BOARD_RBV_PORT); `tailscale` is a stub on PATH. Nothing real is read or written."""
import hashlib, io, json, os, socket, stat, sys, tempfile, time

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "server", "bin"))
tmp = tempfile.mkdtemp(prefix="apps-test-")
binp = os.path.join(tmp, "bin")
os.makedirs(binp)
# a stub tailscale: whois answers for one address, fails for every other
with open(os.path.join(binp, "tailscale"), "w") as f:
    f.write('#!/bin/sh\nif [ "$1" = whois ] && [ "$3" = 100.101.102.103 ]; then echo \'{"Node":{"Name":"pixel-8.tail0.ts.net.","Hostinfo":{"Hostname":"Pixel 8"}}}\'; exit 0; fi\n'
            'echo "$@" >> "' + tmp + '/whois-calls"; exit 1\n')
os.chmod(os.path.join(binp, "tailscale"), 0o755)
free = socket.socket(); free.bind(("127.0.0.1", 0)); PORT = free.getsockname()[1]; free.close()
os.environ.update(PATH=binp + ":" + os.environ["PATH"], BOARD_OWNER_LOGIN="owner@test", BOARD_APPS_SEEN=os.path.join(tmp, "state", "apps-seen.json"),
                  BOARD_TUNNEL_RELEASE=os.path.join(tmp, "tunnel", "release.json"), BOARD_RBV_RELEASE=os.path.join(tmp, "rbv", "RBVControl.json"),
                  BOARD_COMPANION_DIR=os.path.join(tmp, "companion"), BOARD_CONTROL_AUDIT=os.path.join(tmp, "audit.log"), BOARD_RBV_PORT=str(PORT),
                  BOARD_WINDOWS_DIR=os.path.join(tmp, "windows"))  # 0.58.0: the apps API reads the Windows store too
import board_apps as ba  # noqa: E402
import board_control  # noqa: E402
import board_menu  # noqa: E402
import board_usage  # noqa: E402
board_control.AUDIT = os.path.join(tmp, "audit.log")

fails = 0
def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1


class H:
    def __init__(self, path="/api/control/apps", login="owner@test", addr="127.0.0.1", extra=None):
        self.path, self.client_address = path, (addr, 1)
        self.headers = dict({"Tailscale-User-Login": login} if login else {}, **{"Host": "box.tail0.ts.net", **(extra or {})})
        self.code, self.out, self.wfile = None, {}, io.BytesIO()
    def send_response(self, c): self.code = c
    def send_header(self, k, v): self.out[k] = v
    def end_headers(self): pass
    def body(self): return self.wfile.getvalue()

def get(path="/api/control/apps", **kw):
    h = H(path, **kw)
    board_menu.handle_get(h, "0.50.0")
    return h

def api():
    h = get()
    return json.loads(h.body()) if h.code == 200 else {"code": h.code}

def note(ua, **kw):
    t = ba.note(H("/api/usage", extra=dict({"User-Agent": ua}, **kw.pop("extra", {})), **kw))
    if t:
        t.join(10)
    return t

# ---- versions
check("versions: older, same, newer", ba.vcmp("0.3.0", "0.4.0") == -1 and ba.vcmp("0.4.0", "0.4.0") == 0 and ba.vcmp("1.10", "1.9") == 1)
check("versions: '0.4' is as far as it says the same as 0.4.0 or 0.4.1 (no false Update)", ba.vcmp("0.4", "0.4.0") == 0 and ba.vcmp("0.4", "0.4.1") == 0)
check("versions: '0.3' is older than 0.4.0; '1' is older than 1.0.1? no, the same as far as it says", ba.vcmp("0.3", "0.4.0") == -1 and ba.vcmp("1", "1.0.1") == 0)
check("versions: anything unreadable compares as None", ba.vcmp("dev", "1.0") is None and ba.vcmp(None, "1.0") is None and ba.vcmp("1.0", "x") is None)

# ---- who called
check("the caller's address: only a tailnet one, the last hop", ba._tailnet_ip("100.101.102.103") == "100.101.102.103" and ba._tailnet_ip("8.8.8.8, 100.64.0.1") == "100.64.0.1"
      and ba._tailnet_ip("8.8.8.8") is None and ba._tailnet_ip("") is None and ba._tailnet_ip("fd7a:115c:a1e0::1") == "fd7a:115c:a1e0::1" and ba._tailnet_ip("x") is None)
check("nothing noted yet: the state file does not exist", not os.path.exists(os.environ["BOARD_APPS_SEEN"]))
check("a browser costs nothing and is never noted", ba.note(H("/api/usage", extra={"User-Agent": "Mozilla/5.0 Chrome/130"})) is None)
check("a visitor sending the Companion's User-Agent is not noted", note("ClaudeControlCompanion/0.4 (Android)", login="someone@else") is None
      and note("ClaudeControlCompanion/0.4 (Android)", addr="100.64.0.9") is None and not os.path.exists(os.environ["BOARD_APPS_SEEN"]))
j = api()
import board_files as _bf
check("Files is an app with its own version (Nell, 18 Nov), built in", j.get("files", {}).get("version") == _bf.FILES_VERSION
      and ba.vparse(_bf.FILES_VERSION) is not None and j["files"]["status"]["state"] == "builtin", str(j.get("files")))
check("nothing noted: Companion and Tray are 'not seen'", j["companion"]["status"]["state"] == "not_seen" and j["tray"]["status"]["state"] == "not_seen", j.get("tray"))
check("Tunnel Control: always 'can't tell', with the reason", j["tunnel"]["status"]["state"] == "unknown" and "SSH" in j["tunnel"]["status"]["why"])
check("RBV Control: nothing on its port: 'can't tell'", j["rbv"]["status"]["state"] == "unknown" and j["rbv"]["status"]["port"] == PORT, j["rbv"])
check("nothing published: no download offered for any exe", not j["tunnel"]["available"] and not j["rbv"]["available"] and j["tunnel"]["download"] is None and j["companion"]["download"] is None)

note(f"ClaudeControlTray/{board_usage.TRAY_VERSION}", extra={"X-Forwarded-For": "100.70.0.5"})
d = ba.load()
check("the Tray calling as the owner is noted; whois failing, it is 'Windows PC'", list(d.get("tray", {})) == ["Windows PC"] and d["tray"]["Windows PC"]["version"] == board_usage.TRAY_VERSION, d)
check("no address is written down", "100.70.0.5" not in open(os.environ["BOARD_APPS_SEEN"]).read())
check("the state file is private", stat.S_IMODE(os.stat(os.environ["BOARD_APPS_SEEN"]).st_mode) == 0o600)
j = api()["tray"]["status"]
check("the apps API: Tray installed, its version, device and when", j["state"] == "installed" and j["version"] == board_usage.TRAY_VERSION and j["device"] == "Windows PC" and time.time() - j["seen"] < 30, j)
check("a second call within the minute writes nothing (throttled)", note(f"ClaudeControlTray/{board_usage.TRAY_VERSION}", extra={"X-Forwarded-For": "100.70.0.5"}) is None)
note("ClaudeControlTray/0.9.0", extra={"X-Forwarded-For": "100.70.0.5"})
j = api()["tray"]["status"]
check("a different version is written at once, and an older Tray reads 'outdated'", j["state"] == "outdated" and j["version"] == "0.9.0", j)

note("ClaudeControlCompanion/0.3 (Android)", extra={"X-Forwarded-For": "100.101.102.103"})
d = ba.load()
check("the Companion is noted under its Tailscale machine name (whois), not its address", list(d.get("companion", {})) == ["pixel-8"] and d["companion"]["pixel-8"]["version"] == "0.3"
      and "100.101.102.103" not in open(os.environ["BOARD_APPS_SEEN"]).read(), d)
check("nothing published: a seen Companion reads 'installed' (nothing to compare with)", api()["companion"]["status"]["state"] == "installed")

# ---- a published Companion: compare against it
cdir = os.environ["BOARD_COMPANION_DIR"]
os.makedirs(cdir)
apk = b"PK\x03\x04" + os.urandom(3000)
open(os.path.join(cdir, "ClaudeControlCompanion-0.4.0.apk"), "wb").write(apk)
json.dump({"version": "0.4.0", "version_code": 4, "file": "ClaudeControlCompanion-0.4.0.apk", "size": len(apk), "sha256": hashlib.sha256(apk).hexdigest()},
          open(os.path.join(cdir, "companion.json"), "w"))
c = api()["companion"]
check("published 0.4.0, the phone has 0.3: 'outdated', and the APK is offered", c["status"]["state"] == "outdated" and c["version"] == "0.4.0"
      and c["download"] == "/api/control/companion/apk" and c["sha256"] == hashlib.sha256(apk).hexdigest() and c["size"] == len(apk), c)
ba._LAST.clear()
note("ClaudeControlCompanion/0.4 (Android)", extra={"X-Forwarded-For": "100.101.102.103"})
c = api()["companion"]["status"]
check("the phone updated (it now says 0.4): 'installed'", c["state"] == "installed" and c["version"] == "0.4" and c["device"] == "pixel-8", c)
note("ClaudeControlCompanion/0.2 (Android)")
c = api()["companion"]["status"]
check("a second phone (no address): listed apart, newest first, each with its own state",
      [x["device"] for x in c["devices"]] == ["Android phone", "pixel-8"] and c["devices"][0]["state"] == "outdated" and c["devices"][1]["state"] == "installed" and c["state"] == "outdated", c)
ba.record("companion", "old-phone", "0.1", time.time() - 181 * 86400)
check("a device not seen for 180 days is dropped at the next write", "old-phone" in ba.load()["companion"] and ba.record("companion", "pixel-8", "0.4") and "old-phone" not in ba.load()["companion"])
check("a device name or version that is not plain is refused", not ba.record("companion", "<b>x</b>", "0.4") and not ba.record("companion", "ok", "0.4\n") and "<b>x</b>" not in ba.load()["companion"])
open(os.environ["BOARD_APPS_SEEN"], "w").write("{broken")
check("an unreadable state file: everything reads 'not seen', nothing breaks", api()["companion"]["status"]["state"] == "not_seen")

# ---- RBV Control: running while its tunnel listens
s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind(("127.0.0.1", PORT)); s.listen(1)
r = api()["rbv"]["status"]
check("something listens on its tunnel port: 'running'", r["state"] == "running", r)
check("…and that is noted", "tunnel" in ba.load().get("rbv-tunnel", {}) and "rbv" not in ba.load())
s.close()
time.sleep(0.2)
r = api()["rbv"]["status"]
check("the tunnel gone: 'installed', with when it was last up", r["state"] == "installed" and time.time() - r["seen"] < 60, r)

# ---- Tunnel Control and RBV Control releases, and their downloads
def publish(where, name, data, **extra):
    os.makedirs(os.path.dirname(where), exist_ok=True)
    open(os.path.join(os.path.dirname(where), name), "wb").write(data)
    json.dump(dict({"version": "1.6.0", "sha256": hashlib.sha256(data).hexdigest()}, **extra), open(where, "w"))
tex, rex = b"MZ" + os.urandom(4000), b"MZ" + os.urandom(5000)
publish(os.environ["BOARD_TUNNEL_RELEASE"], "TunnelControl.exe", tex, notes="New look")
publish(os.environ["BOARD_RBV_RELEASE"], "RBVControl.exe", rex, size=len(rex), builtAt="2026-11-14T16:44:06Z")
j = api()
check("published: version, size, SHA-256 and the download route for each", j["tunnel"]["version"] == "1.6.0" and j["tunnel"]["size"] == len(tex) and j["tunnel"]["sha256"] == hashlib.sha256(tex).hexdigest()
      and j["tunnel"]["download"] == "/api/control/apps/TunnelControl.exe" and j["rbv"]["download"] == "/api/control/apps/RBVControl.exe" and j["rbv"]["built"].startswith("2026-11-14"), j["tunnel"])
for route, data, name in (("/api/control/apps/TunnelControl.exe", tex, "TunnelControl.exe"), ("/api/control/apps/RBVControl.exe", rex, "RBVControl.exe")):
    h = get(route)
    check(f"{name}: the owner gets the exact bytes", h.code == 200 and h.body() == data, h.code)
    check(f"{name}: as a download, never sniffed or cached, with its version and checksum", h.out.get("Content-Type") == "application/octet-stream"
          and h.out.get("Content-Disposition") == f'attachment; filename="{name}"' and h.out.get("Cache-Control") == "no-store" and h.out.get("X-Content-Type-Options") == "nosniff"
          and h.out.get("Content-Length") == str(len(data)) and h.out.get("X-App-SHA256") == hashlib.sha256(data).hexdigest() and h.out.get("X-App-Version") == "1.6.0", h.out)
    for who, kw in (("a stranger", {"login": "someone@else"}), ("nobody", {"login": None}), ("the owner's name from another machine", {"addr": "100.64.0.9"})):
        h = get(route, **kw)
        check(f"{name}: {who} gets 403 and no bytes", h.code == 403 and data not in h.body() and h.out.get("Content-Type") == "application/json", h.code)
    for site in ("cross-site", "same-site"):
        h = get(route, extra={"Sec-Fetch-Site": site})
        check(f"{name}: another page cannot start it ({site})", h.code == 403 and data not in h.body())
    check(f"{name}: the board's page and a typed address can", get(route, extra={"Sec-Fetch-Site": "same-origin"}).body() == data and get(route, extra={"Sec-Fetch-Site": "none"}).body() == data)
check("downloads are audited", open(board_control.AUDIT).read().count("apps-download") >= 4)
check("a visitor cannot read the apps list either", get(login="someone@else").code == 403)
for bad in ("/api/control/apps/../../etc/passwd", "/api/control/apps/release.json", "/api/control/apps/TunnelControl.exe/", "/api/control/apps/x"):
    h = get(bad)
    check(f"no other path is served ({bad})", h.code == 404 and tex not in h.body() and rex not in h.body(), h.code)

check("the old tray installer .cmd is not served (Claude Control for Windows replaces the PowerShell tray)", get("/api/control/apps/ClaudeControlTray-install.cmd").code == 404)

# ---- reports from a Windows app (Claude Control for Windows, to be built): owner only, same origin, then installed
def post(body, login="owner@test", xboard=True, origin=None, xff=None):
    extra = {"X-Board": "1"} if xboard else {}
    if origin: extra["Origin"] = origin
    if xff: extra["X-Forwarded-For"] = xff
    return ba.report(H("/api/control/apps/report", login=login, extra=extra), body)
check("a report from a visitor: 403, nothing noted", post({"app": "tunnel", "version": "1.6.0"}, login="someone@else")[0] == 403 and "tunnel" not in ba.load())
check("a report without X-Board, or from another site: 403", post({"app": "tunnel", "version": "1.6.0"}, xboard=False)[0] == 403
      and post({"app": "tunnel", "version": "1.6.0"}, origin="https://evil.example")[0] == 403 and "tunnel" not in ba.load())
check("a report for an unknown app, a bad version or a bad path: 400", post({"app": "../x", "version": "1"})[0] == 400 and post({"app": "rbv", "version": "1.0\n"})[0] == 400
      and post({"app": "rbv", "version": "1.0", "path": "C:\\x\n"})[0] == 400 and post({"app": "rbv", "version": "1.0", "path": 5})[0] == 400)
check("Tunnel Control before any report: can't tell", api()["tunnel"]["status"]["state"] == "unknown")
code, out = post({"app": "tunnel", "version": "1.5.0", "path": "C:\\Users\\nell\\AppData\\Local\\Programs\\Tunnel Control\\TunnelControl.exe"}, xff="100.101.102.103")
t = api()["tunnel"]["status"]
check("a report of 1.5.0 while 1.6.0 is published: Tunnel Control reads outdated, on that PC, reported", code == 200 and t["state"] == "outdated" and t["device"] == "pixel-8" and t.get("reported"), (code, out, t))
check("the path is not written down", "Programs" not in open(os.environ["BOARD_APPS_SEEN"]).read())
post({"app": "tunnel", "version": "1.6.0"}, xff="100.101.102.103")
check("…then 1.6.0: installed", api()["tunnel"]["status"]["state"] == "installed")
post({"app": "rbv", "version": "1.6.0"})
r = api()["rbv"]["status"]
check("RBV Control reported, tunnel down: installed with its version, from the report", r["state"] == "installed" and r["version"] == "1.6.0" and r.get("reported"), r)
s2 = socket.socket(); s2.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s2.bind(("127.0.0.1", PORT)); s2.listen(1)
r = api()["rbv"]["status"]
check("RBV Control reported and its tunnel up: running, with the reported version", r["state"] == "running" and r["version"] == "1.6.0", r)
s2.close()
# 0.58.2: Nell, 18 Nov: RBV showed running (its tunnel) but Tunnel Control never did. Claude Control for Windows now
# says whether each app's process runs; "running" counts for RUN_FRESH after the report, then the PC reads as asleep
check("a report with running not a bool: 400", post({"app": "tunnel", "version": "1.6.0", "running": "yes"})[0] == 400)
post({"app": "tunnel", "version": "1.6.0", "running": True}, xff="100.101.102.103")
t = api()["tunnel"]["status"]
check("Tunnel Control reported running: running, on that PC, with its version", t["state"] == "running" and t["device"] == "pixel-8" and t["version"] == "1.6.0" and not t.get("outdated"), t)
dd = ba.load(); dd["tunnel"]["pixel-8"]["seen"] -= ba.RUN_FRESH + 1; ba._save(dd)
check("…a running report older than RUN_FRESH: installed, not running", api()["tunnel"]["status"]["state"] == "installed")
post({"app": "tunnel", "version": "1.6.0", "running": False}, xff="100.101.102.103")
check("…closed: installed", api()["tunnel"]["status"]["state"] == "installed")
post({"app": "rbv", "version": "1.6.0", "running": True})
r = api()["rbv"]["status"]
check("RBV Control reported running, tunnel down: running, tunnel not up", r["state"] == "running" and r.get("tunnel") is False and r["version"] == "1.6.0", r)
post({"app": "rbv", "version": "1.6.0", "running": False})

tdir = os.path.dirname(os.environ["BOARD_TUNNEL_RELEASE"])
with open(os.path.join(tdir, "TunnelControl.exe"), "r+b") as f:
    f.seek(100); f.write(b"evil")
h, j = get("/api/control/apps/TunnelControl.exe"), api()["tunnel"]
check("a file that no longer matches its checksum: 404, not offered, the reason said", h.code == 404 and b"evil" not in h.body() and not j["available"] and j["download"] is None and "checksum" in j["problem"], j)
check("…but its version is still shown", j["version"] == "1.6.0")
publish(os.environ["BOARD_RBV_RELEASE"], "RBVControl.exe", rex, size=len(rex) + 1)
check("a file of a different size than recorded: 404", get("/api/control/apps/RBVControl.exe").code == 404 and "size" in api()["rbv"]["problem"])
secret = os.path.join(tmp, "secret.exe"); open(secret, "wb").write(rex)
rdir = os.path.dirname(os.environ["BOARD_RBV_RELEASE"])
os.remove(os.path.join(rdir, "RBVControl.exe")); os.symlink(secret, os.path.join(rdir, "RBVControl.exe"))
json.dump({"version": "1.6.0", "sha256": hashlib.sha256(rex).hexdigest(), "size": len(rex)}, open(os.environ["BOARD_RBV_RELEASE"], "w"))
check("a link out of the release folder: 404", get("/api/control/apps/RBVControl.exe").code == 404 and "ordinary" in api()["rbv"]["problem"])
os.remove(os.path.join(rdir, "RBVControl.exe"))
check("a missing file: 404, the reason said", get("/api/control/apps/RBVControl.exe").code == 404 and "missing" in api()["rbv"]["problem"])
json.dump({"version": "1.6.0"}, open(os.environ["BOARD_RBV_RELEASE"], "w"))
check("a release with no checksum offers no file", get("/api/control/apps/RBVControl.exe").code == 404 and not api()["rbv"]["available"])
json.dump({"version": "1.6.0\n", "sha256": "0" * 64}, open(os.environ["BOARD_RBV_RELEASE"], "w"))
check("a version that is not numbers: nothing published", api()["rbv"].get("version") is None and get("/api/control/apps/RBVControl.exe").code == 404)

import shutil
shutil.rmtree(tmp, ignore_errors=True)
print("  " + (f"{fails} FAILED" if fails else "all passed"))
sys.exit(1 if fails else 0)
