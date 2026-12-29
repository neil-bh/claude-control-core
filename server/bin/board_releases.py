"""board_releases: what app-releases on GitHub says each Claude Control family app's latest build is (0.58.0).

the owner, 18 Nov 2026: "I have a repo called app-releases which may be a better location to store the releases and allow
for all the apps to check and update from ... update all the apps to use this as the source." The repo is public
(https://github.com/owner/app-releases, contract: its docs/RELEASES.md); each app has apps/<id>/latest.json:

  {app, version, tag, asset, url, sha256, size, date, notes_title, min_os?}

The board reads it from raw.githubusercontent.com (a CDN, no API rate limit), at most once every 10 minutes per app,
3 seconds at most (all apps at once, in parallel), and offers the release's public download URL on the menu. The
server's own copies (board_windows.py, board_companion.py, board_apps.py's release files) stay as the fallback: when
GitHub cannot be reached, has nothing, or has an older version than @@HOST@@, @@HOST@@'s is offered as before.
Every answer is checked as the apps check it: the right app, numbers-and-dots version, 64-hex SHA-256, a believable
size, and a url that is exactly that release's asset in app-releases. Anything else counts as "nothing from GitHub".

Only the real board asks GitHub (serve() sets LIVE on the account's own HOME without BOARD_NO_PUSH): a throwaway or a
test never does, unless BOARD_APP_RELEASES_BASE points it at a local stand-in (http://127.0.0.1:<port>: latest.json
at <base>/apps/<id>/latest.json, downloads under <base>/releases/download/). BOARD_APP_RELEASES_BASE=off turns it off.
Standard library only.
"""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request

REPO = "owner/app-releases"
RAW = f"https://raw.githubusercontent.com/{REPO}/main"
DOWNLOADS = f"https://github.com/{REPO}/releases/download/"
# THE one table of the family's published apps (0.62.0): (the menu's key, the app's folder in app-releases, its name, the platform it runs on).
# The Android app is `claude-control-android` in app-releases (28 Nov 2026; it was `cc-companion`, which stays a legacy mirror feed for
# installed old copies). Everything else maps through this table.
APPS = (("windows", "claude-control-windows", "Claude Control for Windows", "Windows"),
        ("companion", "claude-control-android", "Claude Control for Android", "Android"),
        ("tunnel", "tunnel-control", "Tunnel Control", "Windows"),
        ("rbv", "rbv-control", "RBV Control", "Windows"))
IDS = {k: i for k, i, _n, _p in APPS}
TTL = 600          # seconds an answer (or the lack of one) is kept
TIMEOUT = 3.0      # seconds, for all of them together
MAX_SIZE = 500 * 1048576
LIVE = False       # set by board serve() on the real board
_VER = re.compile(r"\d{1,9}(\.\d{1,6}){0,3}")
_SHA = re.compile(r"[0-9a-f]{64}")
_PLAIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,120}")
_LOCK = threading.Lock()
_CACHE = {}        # app id -> (fetched at, record or None, why not)
_BUSY = set()


def refresh_file():
    """0.109.2: the publish tools touch this file when a new build goes up; an answer fetched before that is stale, so the
    update bar sees the new build at once instead of after TTL."""
    return os.environ.get("BOARD_RELEASES_REFRESH") or os.path.join(os.path.expanduser("~"), ".local", "state", "claude-board", "releases-refresh")


def _stamp():
    try:
        return os.stat(refresh_file()).st_mtime
    except OSError:
        return 0.0


def real_home():
    """The real board: HOME is the account's own and it is not a throwaway (BOARD_NO_PUSH), as board_upload judges it."""
    import pwd
    try:
        own = pwd.getpwuid(os.getuid()).pw_dir
    except KeyError:
        return False
    return not os.environ.get("BOARD_NO_PUSH") and os.path.realpath(os.path.expanduser("~")) == os.path.realpath(own)


def _override():
    return (os.environ.get("BOARD_APP_RELEASES_BASE") or "").strip().rstrip("/")


def enabled():
    o = _override()
    if o == "off":
        return False
    return bool(o) or LIVE


def bases():
    """(raw base, downloads prefix)."""
    o = _override()
    if o and o != "off":
        return o, o + "/releases/download/"
    return RAW, DOWNLOADS


def readme(app_id):
    return f"https://github.com/{REPO}/blob/main/apps/{app_id}/README.md"


def release_page(tag):
    return f"https://github.com/{REPO}/releases/tag/{tag}"


def parse(data, app_id, downloads=None):
    """A checked record from latest.json's bytes, or (None, why)."""
    downloads = downloads or bases()[1]
    try:
        r = json.loads(data)
    except ValueError:
        return None, "its latest.json is not JSON"
    if not isinstance(r, dict):
        return None, "its latest.json is not an object"
    ver, sha, size = str(r.get("version", "")), str(r.get("sha256", "")).lower(), r.get("size")
    tag, asset = str(r.get("tag", "")), str(r.get("asset", ""))
    if r.get("app") != app_id:
        return None, "its latest.json is for another app"
    if not _VER.fullmatch(ver) or not _SHA.fullmatch(sha):
        return None, "its latest.json has no usable version or SHA-256"
    if not isinstance(size, int) or isinstance(size, bool) or not 0 < size <= MAX_SIZE:
        return None, "its latest.json has no believable size"
    if not _PLAIN.fullmatch(tag) or not _PLAIN.fullmatch(asset) or ".." in tag + asset:
        return None, "its latest.json names a file that is not plain"
    if r.get("url") != downloads + tag + "/" + asset:
        return None, "its latest.json names a download outside app-releases"
    date = str(r.get("date", ""))[:10]
    min_os = str(r.get("min_os") or "")
    return {"min_os": min_os if re.fullmatch(r"[A-Za-z0-9 ._+-]{1,40}", min_os) else None, "version": ver, "sha256": sha, "size": size, "tag": tag, "asset": asset, "url": r["url"],
            "date": date if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date) else None,
            "title": str(r.get("notes_title") or "")[:200] or None, "readme": readme(app_id),
            "page": release_page(tag), "id": app_id}, ""


def _fetch(app_id):
    raw, downloads = bases()
    url = f"{raw}/apps/{app_id}/latest.json"
    rec, why = None, ""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "ClaudeControlBoard (+app-releases)", "Cache-Control": "no-cache"})
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            data = resp.read(64 * 1024 + 1)
        if len(data) > 64 * 1024:
            why = "its latest.json is too large"
        else:
            rec, why = parse(data, app_id, downloads)
    except urllib.error.HTTPError as e:
        why = "nothing published there yet" if e.code == 404 else f"GitHub answered {e.code}"
    except (urllib.error.URLError, OSError, ValueError):
        why = "GitHub could not be reached"
    with _LOCK:
        _CACHE[app_id] = (time.time(), rec, why)
        _BUSY.discard(app_id)


def latest(keys=None, now=None):
    """{menu key: (record or None, why not)} for the asked apps. Stale ones are fetched (in parallel, 3 s at most in
    all); one still being fetched by another request is answered from what is cached."""
    keys = list(keys or IDS)
    if not enabled():
        return {k: (None, "") for k in keys}
    now = time.time() if now is None else now
    threads = []
    stamp = _stamp()
    with _LOCK:
        for k in keys:
            i = IDS[k]
            got = _CACHE.get(i)
            if (got is None or now - got[0] >= TTL or got[0] < stamp) and i not in _BUSY:
                _BUSY.add(i)
                t = threading.Thread(target=_fetch, args=(i,), daemon=True)
                threads.append(t)
    for t in threads:
        t.start()
    end = time.time() + TIMEOUT + 0.5
    for t in threads:
        t.join(max(0.0, end - time.time()))
    out = {}
    with _LOCK:
        for k in keys:
            got = _CACHE.get(IDS[k])
            out[k] = (got[1], got[2]) if got else (None, "GitHub has not answered yet")
    return out


def vkey(v):
    try:
        t = tuple(int(x) for x in str(v).split("."))
    except ValueError:
        return None
    return t + (0,) * (4 - len(t))


def choose(gh, server_version):
    """'github' when GitHub's release is at least as new as @@HOST@@'s copy (or @@HOST@@ has none), else 'server'."""
    if not gh:
        return "server"
    if not server_version:
        return "github"
    a, b = vkey(gh["version"]), vkey(server_version)
    return "github" if a is not None and (b is None or a >= b) else "server"


def merge(entry, key, gh, why):
    """Fold GitHub's record into one app's entry of /api/control/apps (in place, and returned): the newer of the two
    is what the menu offers (a server copy that cannot be downloaded does not count). Adds source ('app-releases' |
    'server'), readme and github, and keeps @@HOST@@'s own download as server_download whenever GitHub's is offered."""
    entry["readme"] = readme(IDS[key])
    entry["github"] = ({"version": gh["version"], "url": gh["url"], "date": gh["date"], "page": gh["page"]} if gh else
                       {"problem": why or None})
    server_version = entry.get("version") if entry.get("download") else None
    if gh and choose(gh, server_version) == "github":
        entry["server_download"] = entry.get("download")
        entry.update(version=gh["version"], sha256=gh["sha256"], size=gh["size"], download=gh["url"], available=True,
                     problem=None, source="app-releases", released=gh["date"], title=gh["title"], min_os=gh.get("min_os"))
    else:
        entry["source"] = "server"
    return entry


def reset():
    """Forget every answer (tests)."""
    with _LOCK:
        _CACHE.clear()
        _BUSY.clear()
