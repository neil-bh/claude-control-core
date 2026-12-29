"""board_apps: is each app of the Claude Control family installed, and where to get it (0.50.0).

the owner, 18 Nov 2026: "The apps should indicate if they're installed and if not, an option to download/install them."
The menu's Apps rows and pages (board_menu.py) show what this module can honestly say, app by app:

  Claude Control (the PWA)   judged in the browser, on that device (board_menu.py OWNER_JS): standalone, the browser's
                             own getInstalledRelatedApps, or "opened as an app here before" and no install offer since
  Shared with you            built into Claude Control: nothing to install
  Claude Control for Android the Android app (formerly "CC Companion") sends `User-Agent: ClaudeControlCompanion/<ver> (Android)` on every call
                             (/api/usage for its notification, /api/state, ...): each one is noted here, per device
  Claude Control Tray        the Windows tray script sends `User-Agent: ClaudeControlTray/<ver>` (its /api/usage poll,
                             once a minute): noted the same way
  Tunnel Control             checks for updates with `ssh <server> cat .../release.json`: an ssh exec leaves nothing the
                             board can read (sshd logs no command, the app sends no version), so: "Can't tell from the
                             server", never a guess, until something reports it (POST /api/control/apps/report, below)
  RBV Control                its reverse tunnel listens on @@HOST@@ (localhost:9222) while it is connected: a listener
                             in /proc/net/tcp means it is running on the laptop now; the last time one was seen is kept.
                             Its version is never sent to @@HOST@@ (it runs `rbv client info`, an ssh exec), so none is shown

What is noted (apps-seen.json, ~/.local/state/claude-board/, BOARD_APPS_SEEN to test; 600, atomic): per app, per device,
the version it said, when it was first and last seen. The device is the Tailscale machine name of the caller (from
`tailscale whois` on the X-Forwarded-For address tailscale serve adds), or "Android phone" / "Windows PC" when that
cannot be had. No address is written down, and nothing is noted for a caller who is not the board's owner (a visitor
could otherwise forge a User-Agent and fake an install).

Downloads (owner only, GET, and only when started from Claude Control itself or a typed address: Sec-Fetch-Site same-origin
or none, like the Companion's APK). Fixed routes, no path parameters, and only the one file each release names, served
only if its bytes still match the release's SHA-256 (and size, where recorded):

  GET /api/control/apps/TunnelControl.exe             ~/.local/share/tunnel-control/release/   (BOARD_TUNNEL_RELEASE)
  GET /api/control/apps/RBVControl.exe                remote-browser-core/client/build/release/  (BOARD_RBV_RELEASE)

The PowerShell tray is not offered for install any more (the owner, 18 Nov: a native "Claude Control for Windows" app with the
tray built in replaces it); a tray still running is noted by its User-Agent as before, for its row's "older tray" line.

Reports (owner only, same-origin POST with X-Board: 1, like every control): POST /api/control/apps/report
{app: "tunnel" | "rbv" | "windows", version, path?} is where Claude Control for Windows (to be built) will say what it
found installed on its PC. The version is noted per device like a Companion's call, and from then on that app reads
installed / outdated instead of "can't tell". The path is checked for shape and then dropped: nothing needs it yet.

(The Companion's APK keeps its own route, /api/control/companion/apk, board_companion.py.)

Since 0.58.0 every app's newest build is offered from app-releases on GitHub (board_releases.py: its latest.json,
checked, cached 10 minutes); @@HOST@@'s copies above are the fallback and stay downloadable as server_download. Each
app's entry says source ('app-releases' | 'server'), readme (its apps/<id>/README.md on github.com) and github
({version, url, date, page} or {problem}). Standard library only.
"""
import hashlib
import ipaddress
import json
import os
import re
import subprocess
import threading
import time

import board_control
import board_http
import board_util

_VER_RE = board_util.VER_RE
_SEEN_UA = re.compile(r"\b(ClaudeControlCompanion|ClaudeControlTray)/(\d{1,4}(?:\.\d{1,4}){0,3})(?![\d.])")
APP_OF = {"ClaudeControlCompanion": "companion", "ClaudeControlTray": "tray"}
KIND = {"companion": "Android phone", "tray": "Windows PC"}
_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,62}")
EXE_MAX = 300 * 1048576
KEEP_DAYS = 180
RUN_FRESH = 12 * 60  # a report saying an app is running counts for this long (Claude Control for Windows says it again every 5 min)
EVERY = 60          # a device's entry is written at most once a minute (the tray polls every minute)
_LOCK = threading.Lock()
_LAST = {}          # (app, device or ip) -> (written at, version): the throttle, in memory
_NAMES = {}         # tailnet ip -> (name or "", at): `tailscale whois` once an hour per address, never written down
_SHA = {}           # (path, mtime_ns, size) -> sha256


def seen_file():
    return os.environ.get("BOARD_APPS_SEEN") or os.path.expanduser("~/.local/state/claude-board/apps-seen.json")


def tunnel_release():
    """Tunnel Control (game-dev-lab EXP-008): its publish-release.sh writes this; the app updates itself from it."""
    return os.environ.get("BOARD_TUNNEL_RELEASE") or os.path.expanduser("~/.local/share/tunnel-control/release/release.json")


def rbv_release():
    """RBV Control (remote-browser-core/client): its scripts/build-windows.sh writes this, and `rbv client info` reads
    the same. The default is that project's own default folder in a checkout at ~/projects/remote-browser-core; a
    build delivered anywhere else (its RBV_CLIENT_RELEASE) is named here with BOARD_RBV_RELEASE."""
    return os.environ.get("BOARD_RBV_RELEASE") or os.path.expanduser("~/projects/remote-browser-core/client/build/release/RBVControl.json")


def rbv_port():
    try:
        p = int(os.environ.get("BOARD_RBV_PORT") or os.environ.get("RBV_PORT") or 9222)
    except ValueError:
        p = 9222
    return p if 0 < p < 65536 else 9222


# ---------------------------------------------------------------------------------------------- versions
def vparse(v):
    v = str(v or "")
    return tuple(int(x) for x in v.split(".")) if _VER_RE.fullmatch(v) else None


def vcmp(have, latest):
    """-1 older, 0 the same (as far as `have` says: the Companion says "0.4" for 0.4.x), 1 newer, None unreadable."""
    a, b = vparse(have), vparse(latest)
    if a is None or b is None:
        return None
    if len(a) < len(b) and b[:len(a)] == a:
        return 0
    n = max(len(a), len(b))
    a, b = a + (0,) * (n - len(a)), b + (0,) * (n - len(b))
    return (a > b) - (a < b)


# ---------------------------------------------------------------------------------------------- noting who called
def _tailnet_ip(xff):
    """The caller's tailnet address from tailscale serve's X-Forwarded-For (the last hop), or None."""
    last = str(xff or "").split(",")[-1].strip()
    try:
        ip = ipaddress.ip_address(last)
    except ValueError:
        return None
    ok = ip in ipaddress.ip_network("100.64.0.0/10") if ip.version == 4 else ip in ipaddress.ip_network("fd7a:115c:a1e0::/48")
    return str(ip) if ok else None


def _device_name(ip):
    """The Tailscale machine name for a tailnet address ('pixel-8'), or '' when it cannot be had. Cached for an hour."""
    if not ip:
        return ""
    got = _NAMES.get(ip)
    if got and time.time() - got[1] < 3600:
        return got[0]
    name = ""
    try:
        r = subprocess.run(["tailscale", "whois", "--json", ip], capture_output=True, text=True, timeout=4)
        node = (json.loads(r.stdout) or {}).get("Node") or {} if r.returncode == 0 else {}
        for cand in (str(node.get("Name") or "").split(".")[0], node.get("ComputedName"), (node.get("Hostinfo") or {}).get("Hostname")):
            cand = str(cand or "").strip()
            if cand and _NAME_RE.fullmatch(cand):
                name = cand
                break
    except (OSError, ValueError, subprocess.SubprocessError, AttributeError):
        name = ""
    _NAMES[ip] = (name, time.time())
    return name


def load():
    try:
        with open(seen_file(), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _save(d):
    fp = seen_file()
    os.makedirs(os.path.dirname(fp), mode=0o700, exist_ok=True)
    tmp = f"{fp}.{os.getpid()}.{threading.get_ident()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1, sort_keys=True)
    os.replace(tmp, fp)


def record(app, device, version=None, now=None, running=None):
    """Note that `app` on `device` (a plain name) was seen now, saying `version` (and, from a Windows report since 0.58.2,
    whether its process runs: `running`). Keeps 180 days, 12 devices an app."""
    now = time.time() if now is None else now
    if not _NAME_RE.fullmatch(str(device or "")) or (version is not None and not _VER_RE.fullmatch(str(version))):
        return False
    with _LOCK:
        d = load()
        apps = d.get(app) if isinstance(d.get(app), dict) else {}
        e = apps.get(device) if isinstance(apps.get(device), dict) else {}
        e = {"version": version if version is not None else e.get("version"), "seen": round(now), "first": e.get("first") or round(now)}
        if e["version"] is None:
            e.pop("version")
        if running is not None:
            e["running"] = bool(running)
        apps[device] = e
        keep = sorted(((k, v) for k, v in apps.items() if isinstance(v, dict) and now - float(v.get("seen") or 0) < KEEP_DAYS * 86400),
                      key=lambda kv: -float(kv[1].get("seen") or 0))[:12]
        d[app] = dict(keep)
        try:
            _save(d)
        except OSError:
            return False
    return True


def note(handler):
    """Called for each GET the board answers: a Companion or Tray calling as the owner is noted (in the background,
    at most once a minute per device), and anything else costs one substring test."""
    ua = handler.headers.get("User-Agent", "") or ""
    if "ClaudeControl" not in ua:
        return None
    m = _SEEN_UA.search(ua)
    if not m or not board_control.allowed(handler):
        return None
    app, ver = APP_OF[m.group(1)], m.group(2)
    ip = _tailnet_ip(handler.headers.get("X-Forwarded-For"))
    key, now = (app, ip or KIND[app]), time.time()
    last = _LAST.get(key)
    if last and now - last[0] < EVERY and last[1] == ver:
        return None
    _LAST[key] = (now, ver)

    def run():
        record(app, _device_name(ip) or KIND[app], ver, now)
    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t


# ---------------------------------------------------------------------------------------------- what each app's state is
def devices(app, latest=None, d=None, now=None):
    """[{device, version, seen, first, state, running}] newest first; state 'outdated' when its version is plainly older;
    running only while a report saying so is under RUN_FRESH old (a PC that sleeps stops showing as running)."""
    d = load() if d is None else d
    now = time.time() if now is None else now
    apps = d.get(app) if isinstance(d.get(app), dict) else {}
    out = []
    for name, e in apps.items():
        if not isinstance(e, dict) or not _NAME_RE.fullmatch(str(name)):
            continue
        ver = str(e.get("version") or "") or None
        if ver and not _VER_RE.fullmatch(ver):
            ver = None
        c = vcmp(ver, latest) if ver and latest else None
        out.append({"device": name, "version": ver, "seen": float(e.get("seen") or 0), "first": float(e.get("first") or 0),
                    "state": "outdated" if c == -1 else "installed",
                    "running": e.get("running") is True and now - float(e.get("seen") or 0) < RUN_FRESH})
    return sorted(out, key=lambda x: -x["seen"])[:12]


def status(app, latest=None, d=None):
    """{state: installed | outdated | not_seen, version, device, seen, devices} for an app that says who it is."""
    L = devices(app, latest, d)
    if not L:
        return {"state": "not_seen", "devices": []}
    top = L[0]
    return {"state": top["state"], "version": top["version"], "device": top["device"], "seen": top["seen"], "devices": L,
            "running": top["running"]}


def listening(port):
    """Is anything listening on this TCP port on @@HOST@@ (any address)? From /proc/net/tcp{,6}; no process is run."""
    hexport = "%04X" % port
    for name in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            with open(name, encoding="ascii") as f:
                next(f, None)
                for line in f:
                    p = line.split()
                    if len(p) > 3 and p[3] == "0A" and p[1].rsplit(":", 1)[-1].upper() == hexport:
                        return True
        except OSError:
            continue
    return False


def rbv_status(d=None):
    """RBV Control: 'running' while its tunnel listens here, else 'installed' (seen before, no version) or 'unknown'."""
    port = rbv_port()
    if listening(port):
        now = time.time()
        last = _LAST.get(("rbv", "tunnel"))
        if not last or now - last[0] >= EVERY:
            _LAST[("rbv", "tunnel")] = (now, "")
            record("rbv-tunnel", "tunnel", None, now)
        return {"state": "running", "seen": now, "port": port}
    d = load() if d is None else d
    e = (d.get("rbv-tunnel") or {}).get("tunnel") if isinstance(d.get("rbv-tunnel"), dict) else None
    if isinstance(e, dict) and e.get("seen"):
        return {"state": "installed", "seen": float(e["seen"]), "port": port}
    return {"state": "unknown", "port": port}


# ---------------------------------------------------------------------------------------------- releases and downloads
def _sha256(path, st):
    key = (path, st.st_mtime_ns, st.st_size)
    got = _SHA.get(key)
    if got is None:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        got = h.hexdigest()
        if len(_SHA) > 8:
            _SHA.clear()
        _SHA[key] = got
    return got


def release(json_path, exe_name):
    """(meta, exe path, problem): meta {version, sha256, size, built, notes} from a release file a server build script
    writes; the exe beside it is offered only when it is an ordinary file in that folder whose bytes match."""
    try:
        with open(json_path, encoding="utf-8") as f:
            m = json.load(f)
    except FileNotFoundError:
        return None, None, "Nothing has been published on @@HOST@@ yet."
    except (OSError, ValueError):
        return None, None, "The published release's details cannot be read."
    if not isinstance(m, dict) or not re.fullmatch(r"\d{1,4}(\.\d{1,4}){1,3}", str(m.get("version", ""))):
        return None, None, "The published release's details are not in the expected form."
    meta = {"version": str(m["version"]), "built": str(m.get("builtAt") or m.get("built") or "")[:40] or None,
            "notes": str(m.get("notes") or "")[:200] or None, "sha256": None, "size": None}
    sha = str(m.get("sha256", "")).lower()
    if not re.fullmatch(r"[0-9a-f]{64}", sha):
        return meta, None, "The release names no checksum, so its file is not offered."
    d = os.path.dirname(os.path.abspath(json_path))
    path = os.path.join(d, exe_name)
    try:
        st = os.lstat(path)
    except OSError:
        return meta, None, "The release's file is missing."
    if not os.path.isfile(path) or os.path.islink(path) or os.path.dirname(os.path.realpath(path)) != os.path.realpath(d):
        return meta, None, "The release's file is not an ordinary file."
    want = m.get("size")
    if st.st_size > EXE_MAX or st.st_size < 2 or (isinstance(want, int) and want != st.st_size):
        return meta, None, "The release's file is not the size that was recorded."
    try:
        if _sha256(path, st) != sha:
            return meta, None, "The release's file does not match its recorded checksum."
    except OSError:
        return meta, None, "The release's file cannot be read."
    meta.update(sha256=sha, size=st.st_size)
    return meta, path, ""


EXES = {"/api/control/apps/TunnelControl.exe": ("tunnel", tunnel_release, "TunnelControl.exe"),
        "/api/control/apps/RBVControl.exe": ("rbv", rbv_release, "RBVControl.exe")}
REPORTABLE = ("tunnel", "rbv", "windows")


def report(handler, body):
    """POST /api/control/apps/report (owner only, same origin): (code, reply). See the module's docstring."""
    if not board_control.allowed(handler) or not board_control.same_origin(handler):
        return 403, {"ok": False, "error": "reports are for Claude Control's owner, from its own apps"}
    app, ver, path, running = body.get("app"), str(body.get("version") or ""), body.get("path"), body.get("running")
    if app not in REPORTABLE:
        return 400, {"ok": False, "error": "app must be one of " + ", ".join(REPORTABLE)}
    if not re.fullmatch(r"\d{1,4}(\.\d{1,4}){0,3}", ver):
        return 400, {"ok": False, "error": "version must be numbers and dots"}
    if path is not None and (not isinstance(path, str) or len(path) > 400 or any(ord(c) < 32 for c in path)):
        return 400, {"ok": False, "error": "path must be a plain string"}
    if running is not None and not isinstance(running, bool):
        return 400, {"ok": False, "error": "running must be true or false"}
    device = _device_name(_tailnet_ip(handler.headers.get("X-Forwarded-For"))) or "Windows PC"
    if not record(app, device, ver, running=running):
        return 500, {"ok": False, "error": "could not note it"}
    return 200, {"ok": True, "app": app, "device": device, "version": ver}


def handle_download(handler, path):
    """The fixed download routes above. Owner only (checked first), then started from Claude Control itself only."""
    if not board_control.allowed(handler):
        return board_http.json(handler, 403, {"ok": False, "error": "the apps are for Claude Control's owner, through Tailscale"})
    if handler.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
        return board_http.json(handler, 403, {"ok": False, "error": "the download must be started from Claude Control itself"})
    if path not in EXES:
        return board_http.json(handler, 404, {"ok": False, "error": "unknown download"})
    app, where, name = EXES[path]
    m, fp, problem = release(where(), name)
    if not fp:
        return board_http.json(handler, 404, {"ok": False, "error": problem})
    try:
        with open(fp, "rb") as f:
            data = f.read(EXE_MAX + 1)
    except OSError:
        return board_http.json(handler, 404, {"ok": False, "error": "The release's file cannot be read."})
    # the bytes about to leave are the bytes that were published (the file could change after the check above)
    if hashlib.sha256(data).hexdigest() != m["sha256"]:
        return board_http.json(handler, 404, {"ok": False, "error": "The release's file does not match its recorded checksum."})
    board_control.audit(board_control.caller(handler), "apps-download", f"{name} {m['version']} {len(data)} bytes")
    return board_http.send(handler, 200, "application/octet-stream", data,
                           (("Content-Disposition", f'attachment; filename="{name}"'), ("X-App-Version", m["version"]), ("X-App-SHA256", m["sha256"])))


def info(board_version):
    """The body of GET /api/control/apps: each app's published release, where to get it and whether it is installed."""
    import board_companion
    import board_usage
    d, now = load(), time.time()
    c = board_companion.info()
    comp = {"version": c.get("latest_version"), "available": c.get("available"), "problem": c.get("problem") or None,
            "built": c.get("built"), "sha256": c.get("apk_sha256"), "size": c.get("apk_size"),
            "download": "/api/control/companion/apk" if c.get("available") else None,
            "status": status("companion", c.get("latest_version"), d), "source_version": c.get("source_version")}
    tray = {"version": board_usage.TRAY_VERSION, "status": status("tray", board_usage.TRAY_VERSION, d)}
    out = {"ok": True, "by": "One Development", "now": now, "claude_control": {"version": board_version},
           "companion": comp, "tray": tray}
    import board_files
    out["files"] = {"version": board_files.FILES_VERSION, "status": {"state": "builtin"}}
    import board_secrets_app
    out["secrets"] = {"version": board_secrets_app.SECRETS_VERSION, "status": {"state": "builtin"}}
    for app, where, name in (("tunnel", tunnel_release, "TunnelControl.exe"), ("rbv", rbv_release, "RBVControl.exe")):
        m, fp, problem = release(where(), name)
        e = dict(m or {})
        e.update(available=bool(fp), problem=problem or None, file=name, download=("/api/control/apps/" + name) if fp else None)
        out[app] = e
    import board_windows
    w = board_windows.latest()
    out["windows"] = {"version": w["version"] or None, "available": w["available"], "problem": w["problem"] or None,
                      "sha256": w["sha256"] or None, "size": w["size"] or None, "built": w["built"] or None,
                      "download": board_windows.EXE if w["available"] else None}
    # 0.58.0: app-releases on GitHub is where each app's newest build is offered from (board_releases.py); @@HOST@@'s
    # copies above stay as the fallback, and the newer of the two wins
    import board_releases
    for k, (gh, why) in board_releases.latest().items():
        board_releases.merge(out[k], k, gh, why)
    # what Claude Control for Windows reports, once it exists, wins over "can't tell"
    # 0.58.2: and whether it runs now (the owner: RBV showed running, from its tunnel, but Tunnel Control never did)
    t = status("tunnel", out["tunnel"].get("version"), d)
    out["tunnel"]["status"] = dict(t, reported=True) if t["state"] != "not_seen" else \
        {"state": "unknown", "why": "It checks for updates over SSH, which leaves nothing Claude Control can read."}
    if t.get("running"):
        out["tunnel"]["status"].update(state="running", outdated=t["state"] == "outdated")
    r, rep = rbv_status(d), status("rbv", out["rbv"].get("version"), d)
    if rep["state"] != "not_seen" and r["state"] != "running":
        r = dict(rep, reported=True, port=r["port"])
        if rep.get("running"):  # the app runs on the laptop, its tunnel is not up
            r.update(state="running", outdated=rep["state"] == "outdated", tunnel=False)
    elif rep["state"] != "not_seen":
        r.update(version=rep["version"], device=rep["device"], reported=True, outdated=rep["state"] == "outdated")
    out["rbv"]["status"] = r
    # what the Windows app reports about itself: judged against the version actually offered
    out["windows"]["status"] = status("windows", out["windows"].get("version"), d)
    out["companion"]["status"] = status("companion", out["companion"].get("version"), d)
    import board_changelog  # 0.57.0: each app's newest "What's new" entry, for its row in the menu
    for app in ("claude_control", "files", "secrets", "companion", "windows", "tunnel", "rbv"):
        out[app]["changelog_latest"] = board_changelog.latest(app)
    return out
