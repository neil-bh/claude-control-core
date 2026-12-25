"""GitHub status of a project folder, for the Open picker: private / public / local (a git repo with no remote) /
none (not a repo) / remote (a non-GitHub remote) / github (a GitHub remote whose visibility is not known).
git and gh are both optional (Claude Control is meant to run on machines without them). Owners come from the
remotes seen, never from a built-in name. Visibility is one `gh repo list <owner>` per distinct owner, cached, and
fetched off the request path (stale-while-revalidate); a slug missing from that list gets a few cached `gh repo view`."""
import json, os, re, subprocess, threading, time

TTL = 600          # seconds a visibility answer is trusted
GIT_TIMEOUT = 5    # seconds for one git call
GH_TIMEOUT = 20    # seconds for one gh call (always off the request path)
MAX_VIEWS = 5      # gh repo view lookups per refresh, for slugs the owner list did not contain
LIST_LIMIT = 300

_REMOTE = {}       # dir -> (at, remote url or None, is_repo)
_DATES = {}        # dir -> (at, {started, active})
_VIS = {}          # "owner/repo" lower -> (at, "private"|"public"|None)
_OWNER_AT = {}     # owner lower -> when its list was last tried
_SEEN = {}         # owner lower -> set of slugs wanted
_BUSY = set()
_TRIED = {}        # slug lower -> when a lookup for it last ran, so a missing slug is not retried every request
_LOCK = threading.Lock()
_URL = re.compile(r"^(?:git@github\.com:|ssh://git@github\.com/|https?://(?:[^@/]+@)?github\.com/)([^/\s]+)/([^/\s]+?)(?:\.git)?/?$", re.I)


def parse(url):
    """(owner, repo) for a github.com remote URL, else None."""
    m = _URL.match((url or "").strip())
    return (m.group(1), m.group(2)) if m else None


def _remote(path):
    now = time.time()
    c = _REMOTE.get(path)
    if c and now - c[0] < TTL:
        return c[1], c[2]
    is_repo, url = os.path.exists(os.path.join(path, ".git")), None
    if is_repo:
        try:
            r = subprocess.run(["git", "-C", path, "remote", "get-url", "origin"], capture_output=True, text=True, timeout=GIT_TIMEOUT)
            url = r.stdout.strip() or None if r.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            url = None
    _REMOTE[path] = (now, url, is_repo)
    return url, is_repo


def _gh(args):
    try:
        r = subprocess.run(["gh"] + args, capture_output=True, text=True, timeout=GH_TIMEOUT)
        return json.loads(r.stdout) if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def _refresh(owner):
    try:
        now = time.time()
        rows = _gh(["repo", "list", owner, "--json", "nameWithOwner,visibility", "--limit", str(LIST_LIMIT)])
        listed = set()
        if isinstance(rows, list):
            for x in rows:
                if isinstance(x, dict) and x.get("nameWithOwner"):
                    k = x["nameWithOwner"].lower()
                    listed.add(k)
                    _VIS[k] = (now, str(x.get("visibility") or "").lower() or None)
        n = 0
        for slug in sorted(_SEEN.get(owner, ())):
            k = slug.lower()
            if k in listed or time.time() - _TRIED.get(k, 0) < TTL or n >= MAX_VIEWS:
                continue
            n += 1
            _TRIED[k] = time.time()
            v = _gh(["repo", "view", slug, "--json", "visibility"])
            _VIS[k] = (time.time(), str(v.get("visibility") or "").lower() or None if isinstance(v, dict) else None)
        _OWNER_AT[owner] = time.time()
    finally:
        _BUSY.discard(owner)


def _visibility(owner, repo, wait):
    o, k = owner.lower(), "%s/%s" % (owner, repo)
    _SEEN.setdefault(o, set()).add(k)
    c = _VIS.get(k.lower())
    fresh = time.time() - _OWNER_AT.get(o, 0) < TTL and (c is not None or time.time() - _TRIED.get(k.lower(), 0) < TTL)
    if not fresh:
        with _LOCK:
            start = o not in _BUSY
            if start:
                _BUSY.add(o)
        if start:
            if wait:
                _refresh(o)
            else:
                threading.Thread(target=_refresh, args=(o,), daemon=True).start()
        c = _VIS.get(k.lower())
    return c[1] if c else None


def info(path, wait=False):
    """{"state": ..., "owner", "repo"} for one project folder; never raises, never blocks on gh unless wait=True."""
    try:
        if not path or not os.path.isdir(path):
            return {}
        url, is_repo = _remote(path)
        if not is_repo:
            return {"state": "none"}
        if not url:
            return {"state": "local"}
        p = parse(url)
        if not p:
            return {"state": "remote"}
        v = _visibility(p[0], p[1], wait)
        return {"state": v if v in ("private", "public") else "github", "owner": p[0], "repo": p[1]}
    except Exception:
        return {}


def _git_time(path, args):
    try:
        r = subprocess.run(["git", "-C", path] + args, capture_output=True, text=True, timeout=GIT_TIMEOUT)
        v = [int(x) for x in r.stdout.split() if x.isdigit()] if r.returncode == 0 else []
        return v
    except (OSError, subprocess.SubprocessError, ValueError):
        return []


def dates(path):
    """{"started", "active"} epoch seconds for a project folder: first commit and last commit; the folder's own
    modified time when it is not a repository. Cached for TTL; never raises."""
    now = time.time()
    c = _DATES.get(path)
    if c and now - c[0] < TTL:
        return c[1]
    out = {}
    try:
        if os.path.exists(os.path.join(path, ".git")):
            first = _git_time(path, ["log", "--max-parents=0", "--format=%ct"])
            last = _git_time(path, ["log", "-1", "--format=%ct"])
            if first:
                out["started"] = min(first)
            if last:
                out["active"] = last[0]
        elif os.path.isdir(path):
            out["active"] = int(os.path.getmtime(path))
    except Exception:
        out = {}
    _DATES[path] = (now, out)
    return out


def reset():
    _DATES.clear()
    for d in (_REMOTE, _VIS, _OWNER_AT, _SEEN, _TRIED):
        d.clear()
    _BUSY.clear()
