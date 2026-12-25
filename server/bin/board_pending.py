"""board_pending: what has changed here that the owner cannot see yet (the header pill's amber state).

Three kinds, counts and short labels only (no secrets), carried in the board's state as
  pending: {restart: bool, unpushed: n, uncommitted: n, apps: [{name, repo, published}]}
  restart      the newest of the board's own files is newer than this board process: code on disk that is not being served
  unpushed     commits ahead of the upstream (0 when there is none), uncommitted = changed tracked files
  apps         an app whose version in this repo is newer than the newest build app-releases / the server publishes
Cached TTL seconds; a stale answer is returned at once while one thread refreshes it, git calls have a timeout, and
any failure means "no signal", never an error. BOARD_PENDING_FAKE='{json}' replaces the answer (tests only).
"""
import json
import os
import re
import subprocess
import threading
import time

TTL = 20
GIT_TIMEOUT = 3
STARTED = time.time()  # this board process
HERE = os.path.dirname(os.path.realpath(__file__))
_LOCK = threading.Lock()
_STATE = {"at": 0.0, "val": None, "busy": False}


def empty():
    return {"restart": False, "unpushed": 0, "uncommitted": 0, "apps": []}


def repo_dir():
    return os.environ.get("BOARD_PENDING_REPO") or os.path.dirname(os.path.dirname(HERE))


def _vkey(v):
    try:
        t = tuple(int(x) for x in str(v).split("."))
    except ValueError:
        return None
    return t + (0,) * (4 - len(t))


def newer(a, b):
    ka, kb = _vkey(a), _vkey(b)
    return ka is not None and kb is not None and ka > kb


def board_files(bin_dir):
    out = []
    try:
        for n in os.listdir(bin_dir):
            if n == "board" or n.endswith((".py", ".js")):
                out.append(os.path.join(bin_dir, n))
        pwa = os.path.join(bin_dir, "pwa")
        if os.path.isdir(pwa):
            out += [os.path.join(pwa, n) for n in os.listdir(pwa)]
    except OSError:
        pass
    return out


def restart_needed(bin_dir, started):
    newest = 0.0
    for p in board_files(bin_dir):
        try:
            newest = max(newest, os.stat(p).st_mtime)
        except OSError:
            pass
    return newest > started + 1


def _git(repo, *args):
    r = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, timeout=GIT_TIMEOUT)
    return r.stdout if r.returncode == 0 else None


def git_counts(repo):
    unpushed = uncommitted = 0
    try:
        o = _git(repo, "rev-list", "--count", "@{u}..HEAD")
        unpushed = int(o.strip()) if o and o.strip().isdigit() else 0
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    try:
        o = _git(repo, "status", "--porcelain", "--untracked-files=no")
        uncommitted = len([ln for ln in (o or "").splitlines() if ln.strip()])
    except (OSError, subprocess.SubprocessError):
        pass
    return unpushed, uncommitted


def _windows_source(repo):
    try:
        with open(os.path.join(repo, "windows", "VERSION"), encoding="utf-8") as f:
            v = f.read(64).strip()
        return v if re.fullmatch(r"\d{1,4}(\.\d{1,4}){1,3}", v) else None
    except OSError:
        return None


def apps_unpublished(repo):
    """Reuses what the Apps menu already knows: no new network call (GitHub's answer is read from board_releases' cache)."""
    out = []
    try:
        import board_companion
        import board_releases
        import board_windows
        gh = {k: (board_releases._CACHE.get(board_releases.IDS[k]) or (0, None, ""))[1] for k in ("companion", "windows")}

        def best(*vs):
            vs = [v for v in vs if v]
            return max(vs, key=lambda v: _vkey(v) or ()) if vs else None
        c = board_companion.info()
        src = board_companion.source_version()
        pub = best(c.get("latest_version"), (gh["companion"] or {}).get("version"))
        if src and pub and newer(src, pub):
            out.append({"name": "Android app", "repo": src, "published": pub})
        wsrc = _windows_source(repo)
        wpub = best(board_windows.latest().get("version"), (gh["windows"] or {}).get("version"))
        if wsrc and wpub and newer(wsrc, wpub):
            out.append({"name": "Windows app", "repo": wsrc, "published": wpub})
    except Exception:
        return []
    return out


def compute(repo=None, bin_dir=None, started=None, apps_fn=None):
    repo = repo or repo_dir()
    bin_dir = bin_dir or HERE
    try:
        un, dirty = git_counts(repo)
        return {"restart": restart_needed(bin_dir, STARTED if started is None else started), "unpushed": un,
                "uncommitted": dirty, "apps": (apps_fn or apps_unpublished)(repo)}
    except Exception:
        return empty()


def _refresh():
    try:
        v = compute()
    except Exception:
        v = empty()
    with _LOCK:
        _STATE.update(at=time.time(), val=v, busy=False)


def get(now=None):
    """The cached answer; the first call waits (bounded by the git timeouts), later ones never do."""
    fake = os.environ.get("BOARD_PENDING_FAKE")
    if fake:
        try:
            return json.loads(fake)
        except ValueError:
            return empty()
    now = time.time() if now is None else now
    with _LOCK:
        val, stale = _STATE["val"], now - _STATE["at"] >= TTL
        start = stale and not _STATE["busy"]
        if start:
            _STATE["busy"] = True
    if start:
        if val is None:
            _refresh()
            with _LOCK:
                val = _STATE["val"]
        else:
            threading.Thread(target=_refresh, daemon=True).start()
    return val if val is not None else empty()


def reset():
    with _LOCK:
        _STATE.update(at=0.0, val=None, busy=False)
