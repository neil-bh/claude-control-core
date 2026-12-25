"""board_changelog: "What's new" for every app of the Claude Control family (0.57.0).

the owner, 18 Nov 2026: "a change log for all the apps would be a good addition". One contract for every app
(docs/specs/app-changelog.md):

    changelog.json = {"app": "<id>", "entries": [{"version": "1.2.0", "date": "YYYY-MM-DD", "title": "...",
                                                   "notes": ["plain-English line", ...]}, ...]}   newest first

Where each app's changelog comes from:

  claude_control  parsed from CHANGELOG.md's "## Changes" entries ("- **x.y.z (d Mon yyyy):** **Title** ..."): the title
                  and a short plain summary (markdown, code, routes and test lists left out), cached by mtime
  files           board_files.FILES_CHANGELOG, next to FILES_VERSION
  windows         changelog.json beside the published exe (windows/tools/publish copies windows/CHANGELOG.json there);
                  before a publish has copied one, the repo's windows/CHANGELOG.json up to the published version
  companion       the same, beside the published APK (android-auto/tools/publish, android-auto/CHANGELOG.json)
  tunnel, rbv     changelog.json beside their release file (their own projects publish it); until one exists, "No
                  changelog published yet" and the release's own notes, if it has any

An entry may say it changed only @@HOST@@'s side ("server_only": true, or a title ending "(server only)"): it is
shown, marked, with the suffix taken off the title.

GET /api/control/apps/changelog?app=<id>|all (owner only, X-Board, same origin): {ok, apps: {id: {app, name, entries,
problem, release_notes}}}. Standard library only.
"""
import json
import os
import re
import threading
import urllib.parse

import board_control

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
APPS = (("claude_control", "Claude Control"), ("files", "Files"), ("secrets", "Secrets"), ("companion", "Claude Control for Android"),
        ("windows", "Claude Control for Windows"), ("tunnel", "Tunnel Control"), ("rbv", "RBV Control"))
NAMES = dict(APPS)
MAX_ENTRIES, MAX_NOTES, TITLE_MAX, NOTE_MAX, FILE_MAX = 300, 6, 120, 400, 1 << 20
_VER = re.compile(r"\d{1,9}(\.\d{1,4}){0,3}")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_MON = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
_LOCK = threading.Lock()
_CACHE = {}   # path -> ((mtime_ns, size), parsed)


def baseline_md():
    """Claude Control's own CHANGELOG.md (BASELINE.md's "## Changes" until the 19 Nov 2026 split; same entry format)."""
    return os.environ.get("BOARD_CHANGELOG_MD") or os.environ.get("BOARD_BASELINE_MD") or os.path.join(REPO, "CHANGELOG.md")


def vkey(v):
    return tuple(int(x) for x in str(v).split(".")) if _VER.fullmatch(str(v or "")) else None


# ---------------------------------------------------------------------------------------------- BASELINE.md
_HEAD = re.compile(r"^- \*\*(\d{1,4}(?:\.\d{1,4}){1,3}) \((\d{1,2}) ([A-Za-z]{3})[a-z]* (\d{4})\):\*\*\s*(.*)$")
_NOISE = re.compile(r"^(tests?|proof|see section|to wire at merge|windows-side steps|not done|board side)\b", re.I)


def _plain(s):
    """Markdown to plain text: bold and italics dropped, code kept as words, links as their text."""
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
    s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"\1", s)
    s = s.replace("`", "")
    return re.sub(r"\s+", " ", s).strip()


def _cap(s, n):
    s = s.strip()
    if len(s) <= n:
        return s
    cut = s[:n - 1].rsplit(" ", 1)[0].rstrip(",;:(-–— ")
    return cut + "…"


def _codey(s):
    """A sentence for developers: code spans, routes, files, env names."""
    return (s.count("`") >= 4 or re.search(r"/api/|\w\.(py|js|go|json|kts|md|ps1|sh)\b|\bBOARD_[A-Z_]+|\bX-Board\b|\b[a-z_]+\.[A-Z_]{4,}\b|\bsha256\b|\bRSS\b|\(\)|`[^`]*/[^`]*`", s) is not None)


def _sentences(s):
    return [x for x in re.split(r"(?<=[.!?])\s+(?=[A-Z\"*`(])", s) if x.strip()]


def _strip_quote(s):
    """the owner's request, quoted at the start ('the owner: *"..."*' or 'the owner: "..."'), is left out; the sentence after it stays."""
    s = re.sub(r'^the owner(?:\'s [^.:"]{0,60})?:\s*\*?"[^"]*"\*?\.?\s*', "", s)
    s = re.sub(r'^the owner(?:\'s [^.:"]{0,60})?:\s*\*?“[^”]*”\*?\.?\s*', "", s)
    return s


def _no_code_parens(s):
    """Parentheses that hold code or routes are dropped; plain ones stay."""
    prev = None
    while prev != s:
        prev = s
        s = re.sub(r"\s*\((?:[^()]*?`[^()]*?|[^()]*?/api/[^()]*?)\)", "", s)
    return s


def summarise(rest):
    """(title, notes) from an entry's text after its version and date."""
    rest = rest.strip()
    m = re.match(r"\*\*(.+?)\*\*\s*(.*)$", rest, re.S)
    if m:
        title, body = m.group(1), m.group(2)
        body = re.sub(r"^[,;:]\s*", "", body)
        if body[:1] and body[:1].islower() and not title.endswith((".", ":")):
            # "**End session** from Claude Control, one at a time ...": the bold words start a sentence
            first = _sentences(body)[0] if _sentences(body) else body
            body = body[len(first):].strip()
    else:
        sents = _sentences(rest)
        title, body = (sents[0], rest[len(sents[0]):].strip()) if sents else (rest, "")
        title = re.sub(r"\s*\([^()]*\)?", "", title)  # "(the owner: the ...", "(title, header, key": asides, even unclosed
        title = re.split(r"(?<=\w)[:;]\s", title, 1)[0] if len(title) > TITLE_MAX else title
    title = _plain(title).rstrip(".:; ")
    title = title[:1].upper() + title[1:]
    notes, used = [], 0
    for sent in _sentences(_strip_quote(body)):
        raw = sent.strip()
        if _NOISE.match(_plain(raw)) or raw.startswith("the owner"):
            continue
        raw = _no_code_parens(raw)
        if _codey(raw):
            continue
        p = re.sub(r"^\(\d\)\s*", "", _plain(raw))
        if len(p) < 12:
            continue
        p = _cap(p, 240)
        notes.append(p)
        used += len(p)
        if len(notes) >= 3 or used > 420:
            break
    return _cap(title, TITLE_MAX), notes


def parse_baseline(text):
    """CHANGELOG.md's '## Changes' list as changelog entries, in the file's order (newest first)."""
    lines = text.splitlines()
    try:
        start = next(i for i, l in enumerate(lines) if l.strip().lower() == "## changes")
    except StopIteration:
        return []
    entries, cur = [], None
    for line in lines[start + 1:]:
        if line.startswith("## "):
            break
        h = _HEAD.match(line)
        if h:
            if cur:
                entries.append(cur)
            ver, day, mon, year, rest = h.groups()
            mo = _MON.get(mon.lower())
            cur = {"version": ver, "date": f"{year}-{mo:02d}-{int(day):02d}" if mo else "", "_text": [rest]}
        elif cur is not None and (line.startswith("  ") or not line.strip()):
            if line.strip():
                cur["_text"].append(re.sub(r"^\s*-\s+", "", line.strip()) if line.lstrip().startswith("- ") else line.strip())
        elif cur is not None:
            entries.append(cur)
            cur = None
    if cur:
        entries.append(cur)
    out, seen = [], set()
    for e in entries:
        if e["version"] in seen:
            continue
        seen.add(e["version"])
        title, notes = summarise(" ".join(e.pop("_text")))
        out.append({"version": e["version"], "date": e["date"], "title": title or "Version " + e["version"], "notes": notes})
    return out


def _cached(path, build):
    try:
        st = os.stat(path)
    except OSError:
        return None
    key = (st.st_mtime_ns, st.st_size)
    with _LOCK:
        hit = _CACHE.get(path)
        if hit and hit[0] == key:
            return hit[1]
    val = build(path)
    with _LOCK:
        _CACHE[path] = (key, val)
    return val


def _read_baseline(path):
    try:
        with open(path, encoding="utf-8") as f:
            return parse_baseline(f.read(4 << 20))
    except (OSError, UnicodeDecodeError):
        return None


# ---------------------------------------------------------------------------------------------- the contract
def clean(doc, app=None):
    """(entries, problem) from a changelog document: only well-formed entries, newest first, sizes capped."""
    if isinstance(doc, list):
        doc = {"entries": doc}
    if not isinstance(doc, dict) or not isinstance(doc.get("entries"), list):
        return [], "The changelog is not in the expected form."
    if app and doc.get("app") not in (None, app):
        return [], "The changelog is for another app."
    out, seen = [], set()
    for e in doc["entries"][:MAX_ENTRIES]:
        if not isinstance(e, dict):
            continue
        ver, title = str(e.get("version") or ""), e.get("title")
        if not _VER.fullmatch(ver) or ver in seen or not isinstance(title, str) or not title.strip():
            continue
        seen.add(ver)
        date = str(e.get("date") or "")
        notes = e.get("notes") if isinstance(e.get("notes"), list) else []
        title = re.sub(r"\s+", " ", title).strip()
        server = e.get("server_only") is True
        m = re.search(r"\s*\((?:dell|server)[ -]only\)\s*$", title, re.I)
        if m:
            server, title = True, title[:m.start()]
        x = {"version": ver, "date": date if _DATE.fullmatch(date) else "", "title": _cap(title, TITLE_MAX),
             "notes": [_cap(re.sub(r"\s+", " ", n), NOTE_MAX) for n in notes if isinstance(n, str) and n.strip()][:MAX_NOTES]}
        if server:
            x["server_only"] = True
        out.append(x)
    out.sort(key=lambda x: vkey(x["version"]), reverse=True)
    return out, None if out else "The changelog has no entries."


def _read_json(path):
    def build(p):
        try:
            if os.path.getsize(p) > FILE_MAX:
                return ("big", None)
            with open(p, encoding="utf-8") as f:
                return ("ok", json.load(f))
        except (OSError, ValueError, UnicodeDecodeError):
            return ("bad", None)
    return _cached(path, build)


def from_file(path, app):
    """(entries, problem) from a changelog.json; problem None when it was read."""
    got = _read_json(path)
    if got is None:
        return [], "No changelog published yet."
    if got[0] != "ok":
        return [], "The changelog cannot be read."
    return clean(got[1], app)


def _published_version(json_path):
    try:
        with open(json_path, encoding="utf-8") as f:
            v = str((json.load(f) or {}).get("version") or "")
        return v if _VER.fullmatch(v) else None
    except (OSError, ValueError, AttributeError):
        return None


def _store_or_repo(store, record, repo_file, app):
    """A published app: the changelog.json its publish copied beside it; else the repo's, up to what is published."""
    pub = os.path.join(store, "changelog.json")
    if os.path.exists(pub):
        return from_file(pub, app)
    entries, problem = from_file(repo_file, app)
    have = vkey(_published_version(os.path.join(store, record)) or "")
    if have and entries:
        entries = [e for e in entries if vkey(e["version"]) <= have]
    return entries, (problem if not entries else None)


def _release_notes(json_path):
    try:
        with open(json_path, encoding="utf-8") as f:
            m = json.load(f)
        v, n = str(m.get("version") or ""), m.get("notes")
        if _VER.fullmatch(v) and isinstance(n, str) and n.strip():
            return {"version": v, "notes": _cap(re.sub(r"\s+", " ", n), NOTE_MAX)}
    except (OSError, ValueError, AttributeError):
        pass
    return None


def changelog(app):
    """{app, name, entries, problem, release_notes} for one app id."""
    import board_apps
    import board_companion
    import board_files
    import board_windows
    out = {"app": app, "name": NAMES.get(app, app), "entries": [], "problem": None, "release_notes": None}
    if app == "claude_control":
        got = _cached(baseline_md(), _read_baseline)
        out["entries"], out["problem"] = (got or []), (None if got else "The changelog cannot be read.")
    elif app == "files":
        out["entries"], out["problem"] = clean({"entries": board_files.FILES_CHANGELOG}, "files")
    elif app == "secrets":
        import board_secrets_app
        out["entries"], out["problem"] = clean({"entries": board_secrets_app.SECRETS_CHANGELOG}, "secrets")
    elif app == "windows":
        out["entries"], out["problem"] = _store_or_repo(board_windows.store_dir(), "windows.json", os.path.join(REPO, "windows", "CHANGELOG.json"), "windows")
    elif app == "companion":
        out["entries"], out["problem"] = _store_or_repo(board_companion.store_dir(), "companion.json", os.path.join(REPO, "android-auto", "CHANGELOG.json"), "companion")
    elif app in ("tunnel", "rbv"):
        rel = board_apps.tunnel_release() if app == "tunnel" else board_apps.rbv_release()
        out["entries"], out["problem"] = from_file(os.path.join(os.path.dirname(os.path.abspath(rel)), "changelog.json"), app)
        if not out["entries"]:
            out["release_notes"] = _release_notes(rel)
    else:
        out["problem"] = "Unknown app."
    return out


def latest(app):
    """{version, title} of an app's newest entry, or None (for /api/control/apps' changelog_latest)."""
    try:
        e = changelog(app)["entries"]
    except Exception:  # noqa: BLE001  a broken changelog must never break the apps list
        return None
    return {"version": e[0]["version"], "title": e[0]["title"]} if e else None


def handle(handler):
    """GET /api/control/apps/changelog?app=<id>|all: owner only, from the board's own page (X-Board, same origin)."""
    if not board_control.allowed(handler):
        return 403, {"ok": False, "error": "the changelogs are for Claude Control's owner, through Tailscale"}
    if not board_control.same_origin(handler):
        return 403, {"ok": False, "error": "ask from Claude Control's own page"}
    q = urllib.parse.parse_qs(handler.path.partition("?")[2])
    app = (q.get("app") or [""])[0]
    if app == "all":
        return 200, {"ok": True, "apps": {a: changelog(a) for a, _n in APPS}}
    if app not in NAMES:
        return 400, {"ok": False, "error": "app must be one of all, " + ", ".join(NAMES)}
    return 200, {"ok": True, "apps": {app: changelog(app)}}
