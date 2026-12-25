#!/usr/bin/env python3
"""Proves the board's side of app-releases (server/bin/board_releases.py, 0.58.0) against a local stand-in for GitHub:

  * latest.json is checked the way the apps check it (right app, numbers-and-dots version, SHA-256, believable size,
    a url that is exactly that release's asset in app-releases); anything else counts as "nothing from GitHub"
  * GitHub is asked only when enabled: never by a throwaway or a test unless BOARD_APP_RELEASES_BASE points at a stand-in
  * answers are kept 10 minutes; all apps are asked in parallel and a slow GitHub costs at most about 3 seconds
  * the newer of GitHub's release and this computer's copy is offered (this computer's stays as dell_download), in the apps API
    and the Companion's info; a server copy that cannot be downloaded does not count
  * android-auto/tools/publish and windows/tools/publish --github hand the right arguments to app-releases' tools/publish
    (a stand-in here), and refuse a build with uncommitted changes
Nothing here reaches GitHub: the stand-in is an http.server on 127.0.0.1. Every file lives in a temporary folder."""
import hashlib, http.server, json, os, subprocess, sys, tempfile, threading, time

HERE = os.path.dirname(os.path.realpath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "server", "bin"))
tmp = tempfile.mkdtemp(prefix="app-releases-test-")

fails = 0
def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1


# ---- the stand-in for raw.githubusercontent.com: /apps/<id>/latest.json from ANSWERS, with an optional delay
ANSWERS, HITS, DELAY = {}, [], {"s": 0.0}
class Fake(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        HITS.append(self.path)
        time.sleep(DELAY["s"])
        app = self.path.split("/")[2] if self.path.startswith("/apps/") else ""
        code, body = ANSWERS.get(app, (404, b"404: Not Found"))
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass  # the slow case: the board stopped waiting, as it should
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_address[1]}"
DL = BASE + "/releases/download/"

os.environ.pop("BOARD_APP_RELEASES_BASE", None)
os.environ.update(BOARD_OWNER_LOGIN="owner@test", BOARD_NO_PUSH="1", BOARD_APPS_SEEN=os.path.join(tmp, "seen.json"),
                  BOARD_TUNNEL_RELEASE=os.path.join(tmp, "tunnel", "release.json"), BOARD_RBV_RELEASE=os.path.join(tmp, "rbv", "RBVControl.json"),
                  BOARD_COMPANION_DIR=os.path.join(tmp, "companion"), BOARD_WINDOWS_DIR=os.path.join(tmp, "windows"),
                  BOARD_CONTROL_AUDIT=os.path.join(tmp, "audit.log"), BOARD_RBV_PORT="1")
import board_releases as br  # noqa: E402
import board_apps  # noqa: E402
import board_companion  # noqa: E402


def rel(app_id, version, asset=None, mod=None, dl=DL):
    asset = asset or {"claude-control-windows": f"ClaudeControl-{version}.exe", "claude-control-android": f"ClaudeControlCompanion-{version}.apk",
                      "tunnel-control": f"TunnelControl-{version}.exe", "rbv-control": f"RBVControl-{version}.exe"}[app_id]
    tag = f"{app_id}-v{version}"
    r = {"app": app_id, "version": version, "tag": tag, "asset": asset, "url": dl + tag + "/" + asset, "sha256": "ab" * 32,
         "size": 1234, "date": "2026-11-18", "notes_title": "A test release"}
    if mod:
        mod(r)
    return json.dumps(r).encode()


# ---- parse: the contract's checks
good, why = br.parse(rel("tunnel-control", "1.8.0"), "tunnel-control", DL)
check("parse: the contract's shape is accepted, with its README and release page", good and good["version"] == "1.8.0" and good["url"] == DL + "tunnel-control-v1.8.0/TunnelControl-1.8.0.exe"
      and good["readme"] == "https://github.com/owner/app-releases/blob/main/apps/tunnel-control/README.md"
      and good["page"] == "https://github.com/owner/app-releases/releases/tag/tunnel-control-v1.8.0" and good["date"] == "2026-11-18", why)
bad = {
    "another app": lambda r: r.update(app="rbv-control"),
    "a version with letters": lambda r: r.update(version="1.8.0-beta"),
    "no SHA-256": lambda r: r.update(sha256="nope"),
    "a size of 0": lambda r: r.update(size=0),
    "a size that is text": lambda r: r.update(size="1234"),
    "a url outside app-releases": lambda r: r.update(url="https://evil.example/TunnelControl-1.8.0.exe"),
    "a url for another asset": lambda r: r.update(url=DL + r["tag"] + "/Other.exe"),
    "a tag with ..": lambda r: r.update(tag="..", url=DL + "../" + r["asset"]),
}
for name, mod in bad.items():
    rec, why = br.parse(rel("tunnel-control", "1.8.0", mod=mod), "tunnel-control", DL)
    check(f"parse: {name} is refused, with a reason", rec is None and why, why)
check("parse: not JSON / not an object", br.parse(b"<html>", "tunnel-control", DL)[0] is None and br.parse(b"[1]", "tunnel-control", DL)[0] is None)
check("parse: the real downloads prefix is GitHub's app-releases", br.DOWNLOADS == "https://github.com/owner/app-releases/releases/download/"
      and br.RAW == "https://raw.githubusercontent.com/owner/app-releases/main")

# ---- gating: off unless the real board (LIVE) or a stand-in
br.reset(); HITS.clear(); br.LIVE = False
out = br.latest()
check("a throwaway board (LIVE off, no override) never asks GitHub", not br.enabled() and not HITS and all(v == (None, "") for v in out.values()), str(HITS))
os.environ["BOARD_APP_RELEASES_BASE"] = "off"; br.LIVE = True
check("BOARD_APP_RELEASES_BASE=off turns it off even on the real board", not br.enabled() and br.latest()["tunnel"] == (None, "") and not HITS)
br.LIVE = False
check("the real board is judged as board_upload judges it: a throwaway (BOARD_NO_PUSH) is never it", br.real_home() is False)
os.environ["BOARD_APP_RELEASES_BASE"] = BASE

# ---- fetch, cache, TTL
ANSWERS.update({"tunnel-control": (200, rel("tunnel-control", "1.8.0")), "rbv-control": (200, rel("rbv-control", "1.3.0", mod=lambda r: r.update(app="x"))),
                "claude-control-windows": (503, b"busy")})
RF = os.path.join(tempfile.mkdtemp(), "releases-refresh"); os.environ["BOARD_RELEASES_REFRESH"] = RF
br.reset(); HITS.clear()
out = br.latest(now=1000.0)
check("the stand-in is asked once per app, for apps/<id>/latest.json", sorted(HITS) == sorted(f"/apps/{i}/latest.json" for i in br.IDS.values()), str(HITS))
check("a good answer is a record; a wrong one, a 404 and a 503 are 'nothing from GitHub', each with its reason",
      out["tunnel"][0] and out["tunnel"][0]["version"] == "1.8.0" and out["rbv"][0] is None and "another app" in out["rbv"][1]
      and out["companion"] == (None, "nothing published there yet") and out["windows"] == (None, "GitHub answered 503"), json.dumps({k: v[1] for k, v in out.items()}))
HITS.clear()
br.latest(now=1000.0 + br.TTL - 1)
check("answers are kept for 10 minutes: nothing is fetched again inside that", not HITS, str(HITS))
br.latest(["tunnel"], now=time.time() + br.TTL + 1)
check("after 10 minutes the asked app is fetched again (and only it)", HITS == ["/apps/tunnel-control/latest.json"], str(HITS))
HITS.clear(); br.latest(["tunnel"])
check("still cached before anyone publishes", not HITS, str(HITS))
time.sleep(0.05); open(RF, "a").close(); os.utime(RF, None)
br.latest(["tunnel"])
check("a publish tool touching the refresh file makes the next ask fetch again at once (the update bar sees the new build)", HITS == ["/apps/tunnel-control/latest.json"], str(HITS))
HITS.clear(); br.latest(["tunnel"])
check("...and only once per publish", not HITS, str(HITS))

br.reset(); HITS.clear(); DELAY["s"] = 6.0
t0 = time.time(); out = br.latest(); took = time.time() - t0
check("a slow GitHub costs about 3 seconds in all, not per app, and is answered as 'not yet'", took < br.TIMEOUT + 1.5 and all(v[0] is None for v in out.values()), f"{took:.1f}s")
DELAY["s"] = 0.0
time.sleep(4)  # let the slow fetches land, so they do not answer the next part
br.reset()

# ---- choose / merge
g = {"version": "1.8.0", "sha256": "ab" * 32, "size": 1234, "url": DL + "t/a.exe", "date": "2026-11-18", "title": "T", "page": "p", "readme": "r"}
check("choose: GitHub's when it is as new or newer, or this computer has none; this computer's when GitHub is older or absent",
      br.choose(g, "1.7.1") == "github" and br.choose(g, "1.8.0") == "github" and br.choose(g, None) == "github"
      and br.choose(g, "1.9.0") == "dell" and br.choose(None, "1.0") == "dell" and br.choose(g, "1.10.0") == "dell")
e = br.merge({"version": "1.7.1", "download": "/api/control/apps/TunnelControl.exe", "available": True}, "tunnel", g, "")
check("merge: GitHub newer: its URL, SHA-256 and size are offered, this computer's download kept as dell_download",
      e["source"] == "app-releases" and e["download"] == g["url"] and e["dell_download"] == "/api/control/apps/TunnelControl.exe"
      and e["version"] == "1.8.0" and e["sha256"] == "ab" * 32 and e["released"] == "2026-11-18"
      and e["readme"].endswith("/apps/tunnel-control/README.md"), json.dumps(e))
e = br.merge({"version": "1.9.0", "download": "/api/control/apps/TunnelControl.exe"}, "tunnel", g, "")
check("merge: this computer newer: this computer's is offered, GitHub's noted", e["source"] == "dell" and e["download"] == "/api/control/apps/TunnelControl.exe" and e["github"]["version"] == "1.8.0")
e = br.merge({"version": "1.9.0", "download": None, "available": False}, "tunnel", g, "")
check("merge: a server copy that cannot be downloaded does not count", e["source"] == "app-releases" and e["download"] == g["url"])
e = br.merge({"version": "1.7.1", "download": "/x"}, "tunnel", None, "GitHub could not be reached")
check("merge: nothing from GitHub: this computer's, with the reason", e["source"] == "dell" and e["github"] == {"problem": "GitHub could not be reached"})

# ---- the apps API and the Companion's info, end to end against the stand-in
def sha(b): return hashlib.sha256(b).hexdigest()
os.makedirs(os.path.join(tmp, "tunnel")); os.makedirs(os.path.join(tmp, "rbv")); os.makedirs(os.path.join(tmp, "companion"))
TEX = b"MZ" + os.urandom(3000); APK = b"PK\x03\x04" + os.urandom(2000)
open(os.path.join(tmp, "tunnel", "TunnelControl.exe"), "wb").write(TEX)
json.dump({"version": "1.7.1", "sha256": sha(TEX)}, open(os.environ["BOARD_TUNNEL_RELEASE"], "w"))
open(os.path.join(tmp, "companion", "ClaudeControlCompanion-0.4.0.apk"), "wb").write(APK)
json.dump({"version": "0.4.0", "version_code": 4, "file": "ClaudeControlCompanion-0.4.0.apk", "size": len(APK), "sha256": sha(APK)},
          open(os.path.join(tmp, "companion", "companion.json"), "w"))
ANSWERS.clear()
ANSWERS.update({"tunnel-control": (200, rel("tunnel-control", "1.8.0")), "claude-control-android": (200, rel("claude-control-android", "0.5.0"))})
br.reset()
a = board_apps.info("0.58.0")
check("apps API: Tunnel Control offers GitHub's 1.8.0 over this computer's 1.7.1, server kept as the fallback",
      a["tunnel"]["source"] == "app-releases" and a["tunnel"]["version"] == "1.8.0" and a["tunnel"]["download"].startswith(DL)
      and a["tunnel"]["dell_download"] == "/api/control/apps/TunnelControl.exe", json.dumps(a["tunnel"]))
check("apps API: RBV Control with nothing on GitHub or this computer says so, from this computer",
      a["rbv"]["source"] == "dell" and a["rbv"]["github"]["problem"] == "nothing published there yet")
check("apps API: Claude Control for Windows with nothing on either has no download", a["windows"]["source"] == "dell" and not a["windows"]["download"])
check("apps API: the Companion offers GitHub's 0.5.0, its status judged against 0.5.0",
      a["companion"]["source"] == "app-releases" and a["companion"]["version"] == "0.5.0" and a["companion"]["dell_download"] == "/api/control/companion/apk"
      and a["companion"]["status"]["state"] in ("not_seen", "unknown"), json.dumps(a["companion"]))
c = board_companion.info()
check("Companion info: this computer's own fields stay (older apps judge by them), and release names GitHub's build",
      c["latest_version"] == "0.4.0" and c["apk_sha256"] == sha(APK) and c["release"]["version"] == "0.5.0"
      and c["release"]["url"] == DL + "claude-control-android-v0.5.0/ClaudeControlCompanion-0.5.0.apk" and c["release"]["readme"].endswith("/apps/claude-control-android/README.md"), json.dumps(c.get("release")))
ANSWERS["claude-control-android"] = (200, rel("claude-control-android", "0.3.0")); br.reset()
check("Companion info: an older GitHub build is not offered over this computer's", "release" not in board_companion.info())
os.environ["BOARD_APP_RELEASES_BASE"] = "off"; br.reset()
check("with GitHub off the apps API is this computer's, as before 0.58.0", board_apps.info("0.58.0")["tunnel"]["download"] == "/api/control/apps/TunnelControl.exe")
os.environ["BOARD_APP_RELEASES_BASE"] = BASE


# ---- the apps' publish tools hand over to app-releases' tools/publish (a stand-in that records its arguments)
fake_repo = os.path.join(tmp, "app-releases")
os.makedirs(os.path.join(fake_repo, "tools"))
args_file = os.path.join(tmp, "publish-args")
with open(os.path.join(fake_repo, "tools", "publish"), "w") as f:
    f.write(f"#!/bin/sh\nprintf '%s\\n' \"$@\" > '{args_file}'\nexit 0\n")
os.chmod(os.path.join(fake_repo, "tools", "publish"), 0o755)
env = dict(os.environ, APP_RELEASES_DIR=fake_repo, BOARD_COMPANION_DIR=os.path.join(tmp, "pub-companion"))
apk = os.path.join(tmp, "x.apk"); open(apk, "wb").write(b"PK\x03\x04" + os.urandom(100))
r = subprocess.run([os.path.join(ROOT, "android-auto", "tools", "publish"), "--apk", apk, "--version", "0.5.0", "--code", "5", "--github-dry-run"],
                   env=env, capture_output=True, text=True, timeout=60)
got = open(args_file).read().split("\n") if os.path.exists(args_file) else []
check("Companion publish --github-dry-run: this computer copy, then app-releases' publish claude-control-android 0.5.0 <apk> with its changelog, dry",
      r.returncode == 0 and got[:2] == ["claude-control-android", "0.5.0"] and got[2].endswith("/pub-companion/ClaudeControlCompanion-0.5.0.apk")
      and got[3:5] == ["--changelog", os.path.join(ROOT, "android-auto", "CHANGELOG.json")] and "--notes-from-changelog" in got and "--dry-run" in got
      and os.path.exists(os.path.join(tmp, "pub-companion", "companion.json")), r.stdout + r.stderr + repr(got))
os.remove(args_file)
r = subprocess.run([os.path.join(ROOT, "android-auto", "tools", "publish"), "--apk", apk, "--version", "0.5.0", "--code", "5", "--github"],
                   env=dict(env, GIT_DIR=os.path.join(tmp, "no-such-git")), capture_output=True, text=True, timeout=60)
check("Companion publish --github: refused when git cannot say the build is committed; this computer copy stands, app-releases is not called",
      r.returncode == 1 and "not published to GitHub" in r.stdout and not os.path.exists(args_file), r.stdout + r.stderr)
check("Companion: its CHANGELOG.json's newest entry is the app's version (app-releases refuses otherwise)",
      json.load(open(os.path.join(ROOT, "android-auto", "CHANGELOG.json")))["entries"][0]["version"]
      in open(os.path.join(ROOT, "android-auto", "app", "build.gradle.kts")).read())
wv = open(os.path.join(ROOT, "windows", "VERSION")).read().strip()
check("Windows: its CHANGELOG.json's newest entry is windows/VERSION", json.load(open(os.path.join(ROOT, "windows", "CHANGELOG.json")))["entries"][0]["version"] == wv, wv)
sys.path.insert(0, os.path.join(ROOT, "windows", "tools"))
import importlib.machinery, importlib.util  # noqa: E402
ldr = importlib.machinery.SourceFileLoader("winpublish", os.path.join(ROOT, "windows", "tools", "publish"))
wp = importlib.util.module_from_spec(importlib.util.spec_from_loader("winpublish", ldr)); ldr.exec_module(wp)
os.environ["APP_RELEASES_DIR"] = fake_repo
exe = os.path.join(tmp, "ClaudeControl-1.2.0.exe"); open(exe, "wb").write(b"MZ" + os.urandom(100))
rc_dirty = wp.to_github(exe, "1.2.0", "abc1234-dirty", False)
check("Windows publish --github: a -dirty build is refused, app-releases not called", rc_dirty == 1 and not os.path.exists(args_file))
rc = wp.to_github(exe, "1.2.0", "abc1234", True)
got = open(args_file).read().split("\n") if os.path.exists(args_file) else []
check("Windows publish --github-dry-run: app-releases' publish claude-control-windows 1.2.0 <exe> with its changelog, dry",
      rc == 0 and got[:3] == ["claude-control-windows", "1.2.0", exe] and "--dry-run" in got and os.path.join(ROOT, "windows", "CHANGELOG.json") in got, repr(got))

srv.shutdown()
print(f"{'FAIL' if fails else 'ok'}: board app-releases ({fails} failing)")
sys.exit(1 if fails else 0)
