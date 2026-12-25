"""board_shares: what Claude sessions have put in front of the owner, gathered for the board and Files.

Read from the session transcripts (never from the pages themselves), it finds:
  artifact  an Artifact publish: the claude.ai link, the page's own <title> (read from the local file when it
            still exists), its one-line description, how many versions were published
  file      a file handed over with SendUserFile, `tell-owner`, `bridge send` or `bridge show`, with its caption
  question  an AskUserQuestion: the questions and their option labels, and whether it has been answered

Nothing is invented: an item exists only when the transcript holds both the call and a successful result.
File bodies are never copied into the board; a file is served (to the owner only, see board_control) only
when it was handed over by one of these calls, still exists, and sits under an allowed root.
"""
import glob
import hashlib
import html
import json
import os
import re
import shlex
import threading
import time

PROJECTS_DIR = os.path.expanduser("~/.claude/projects")
WINDOW_DAYS = 14
MAX_FILES = 400
ALLOWED_ROOTS = tuple(os.path.realpath(p) for p in (
    os.path.expanduser("~/projects"), f"/tmp/claude-{os.getuid()}"))
URL_RE = re.compile(r"https://claude\.ai/(?:code/)?artifact/[A-Za-z0-9-]+")
SHARE_CMDS = ("tell-owner", "bridge")
# a raw transcript line worth parsing: names a tool we track or a share command (legacy-bridge does not match)
# no \b before the word: in raw JSON a newline is the two characters \n, so "\ntell-owner" has no word break
_RELEVANT = re.compile(rb'tell-owner|bridge(?:\\"|"|\')?(?:\s|\\t)+(?:\\"|"|\')?(?:send|show)')
_SHARE_WORD = re.compile(r"tell-owner|(?<![\w-])bridge(?![\w-])")  # not legacy-bridge: no shlex for those
_CWD_RAW = re.compile(rb'"cwd"\s*:\s*"((?:[^"\\]|\\.)*)"')
_CACHE = {}  # transcript path -> (mtime, size, items)
_TITLES = {}


def _title_of(path):
    """The <title> of a local HTML file (cached by mtime), else ''."""
    try:
        st = os.stat(path)
    except OSError:
        return ""
    hit = _TITLES.get(path)
    if hit and hit[0] == st.st_mtime:
        return hit[1]
    t = ""
    if path.lower().endswith((".html", ".htm")):
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                m = re.search(r"<title[^>]*>(.*?)</title>", f.read(65536), re.S | re.I)
            t = html.unescape(re.sub(r"\s+", " ", m.group(1))).strip()[:90] if m else ""
        except OSError:
            pass
    _TITLES[path] = (st.st_mtime, t)
    return t


def _result_text(block):
    c = block.get("content")
    if isinstance(c, list):
        c = " ".join(x.get("text", "") for x in c if isinstance(x, dict))
    return str(c or "")


def _share_cmd(cmd):
    """[(file, caption), ...] for every tell-owner / bridge send|show call in a command line.
    Plain NAME=value assignments earlier in the same command are substituted ($NAME, ${NAME}), since a session
    usually writes `SP=<scratchpad>; tell-owner $SP/x.png "..."`."""
    env = {}
    for m in re.finditer(r"(?:^|[;&\n]\s*)([A-Za-z_][A-Za-z0-9_]*)=((?:'[^']*'|\"[^\"]*\"|[^\s;&]+))", cmd):
        env[m.group(1)] = m.group(2).strip("'\"")
    sub = lambda x: re.sub(r"\$\{?([A-Za-z_][A-Za-z0-9_]*)\}?", lambda m: env.get(m.group(1), m.group(0)), x)
    out = []
    for part in re.split(r"&&|\|\||;|\n", cmd):
        try:
            w = shlex.split(part.strip())
        except ValueError:
            continue
        if "|" in w:
            w = w[:w.index("|")]
        w = [x for x in w if not re.match(r"^\d*[<>]", x)]  # drop redirections such as 2>&1
        if not w:
            continue
        base = os.path.basename(w[0])
        if base == "tell-owner" and len(w) >= 2 and not w[1].startswith("-"):
            out.append((sub(w[1]), sub(" ".join(w[2:]))))
        elif base == "bridge" and len(w) >= 3 and w[1] in ("send", "show"):
            rest = [x for x in w[2:] if x != "--doc"]
            if rest and not rest[0].startswith("-"):
                out.append((sub(rest[0]), sub(" ".join(rest[1:]))))
    return out


def _qs(inp):
    """The questions as the drawer shows them (0.44.0: with multi, and labels long enough to match the dialog's)."""
    return [{"q": str(q.get("question", ""))[:400],
             "options": [str(o.get("label", ""))[:200] for o in (q.get("options") or []) if isinstance(o, dict)][:6],
             "multi": bool(q.get("multiSelect"))}
            for q in (inp.get("questions") or [])[:4] if isinstance(q, dict)]


def _scan(tp, project_of):
    """All share items in one transcript. Incremental: a growing transcript is read from where the last scan
    stopped (complete lines only), so a live session costs only its new lines."""
    try:
        size = os.path.getsize(tp)
    except OSError:
        return []
    st = _CACHE.get(tp)
    if st is None or size < st["off"]:
        st = _CACHE[tp] = {"off": 0, "pending": {}, "items": [], "cwd": "", "sid": os.path.basename(tp)[:8]}
    if size == st["off"]:
        return st["items"] + _open_questions(st, project_of)
    pending, items = st["pending"], st["items"]
    try:
        fh = open(tp, "rb")
    except OSError:
        return st["items"]
    with fh:
        fh.seek(st["off"])
        while True:
            raw = fh.readline()  # one line at a time: a gigabyte transcript never sits in memory
            if not raw.endswith(b"\n"):
                break  # EOF or a line still being written: the next scan resumes at its start
            st["off"] += len(raw)
            if b'"tool_use"' not in raw and b'"tool_result"' not in raw:
                continue
            if not (_relevant(raw) or _answers_pending(raw, pending)):
                # nothing here to record; keep only the working directory current (a changed one needs a parse)
                pos = raw.rfind(b'"cwd"')
                m = _CWD_RAW.match(raw, pos) if pos >= 0 else None
                if m is None or m.group(1) == st["cwd"].encode():
                    continue
            try:
                r = json.loads(raw)
            except ValueError:
                continue
            st["cwd"] = r.get("cwd") or st["cwd"]
            cwd = st["cwd"]
            _scan_row(r, st, cwd, pending, items, project_of)
    return items + _open_questions(st, project_of)


def _relevant(raw):
    """Plain substring tests first (memchr-fast on a huge line); the regex only for a possible share command."""
    if (b"Artifact" in raw or b"SendUserFile" in raw or b"AskUserQuestion" in raw) and _TOOLNAME.search(raw):
        return True
    return (b"tell-owner" in raw or b"bridge" in raw) and _RELEVANT.search(raw) is not None


_TOOLNAME = re.compile(rb'"name"\s*:\s*"(?:Artifact|SendUserFile|AskUserQuestion)"')
_TUID = re.compile(rb'"tool_use_id"\s*:\s*"([^"\\]*)"')


def _answers_pending(raw, pending):
    """True when a tool_result in this line answers a call still waiting for its result."""
    return bool(pending) and any(m.decode("utf-8", "replace") in pending for m in _TUID.findall(raw))


def _ts_of(r):
    ts = r.get("timestamp")
    try:
        return time.mktime(time.strptime(ts[:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone if ts else 0
    except (TypeError, ValueError):
        return 0


def _scan_row(r, st, cwd, pending, items, project_of):
    content = (r.get("message") or {}).get("content")
    if not isinstance(content, list):
        return
    ts = _ts_of(r)  # a number only for a row that holds a call or a result we act on
    for b in content:
        if not isinstance(b, dict):
            continue
        if b.get("type") == "tool_use":
            name, inp = b.get("name"), b.get("input") or {}
            if name == "Artifact" and (inp.get("action") or "publish") == "publish" and not inp.get("asset"):
                pending[b.get("id")] = ("artifact", inp, ts)
            elif name == "SendUserFile":
                pending[b.get("id")] = ("sendfile", inp, ts)
            elif name == "AskUserQuestion":
                pending[b.get("id")] = ("question", inp, ts)
            elif name == "Bash" and _SHARE_WORD.search(str(inp.get("command", ""))):
                sc = _share_cmd(str(inp.get("command", "")))
                if sc:
                    pending[b.get("id")] = ("bridge", {"calls": sc}, ts)
        elif b.get("type") == "tool_result" and b.get("tool_use_id") in pending:
            kind, inp, t0 = pending.pop(b.get("tool_use_id"))
            text, err = _result_text(b), bool(b.get("is_error"))
            base = {"project": project_of(cwd) if cwd else "", "sid": st["sid"], "ts": t0 or ts}
            if kind == "artifact":
                m = URL_RE.search(text)
                if err or not m or not text.startswith("Published"):
                    continue
                fp = str(inp.get("file_path") or "")
                items.append(dict(base, kind="artifact", url=m.group(0), file=fp,
                                  title=_title_of(fp) or str(inp.get("title") or "") or os.path.basename(fp),
                                  desc=str(inp.get("description") or inp.get("label") or "")[:160]))
            elif kind == "sendfile":
                if err or "delivered" not in text:
                    continue
                for fp in inp.get("files") or []:
                    items.append(dict(base, kind="file", file=str(fp), title=os.path.basename(str(fp)),
                                      desc=str(inp.get("caption") or "")[:200]))
            elif kind == "bridge":
                if err:
                    continue
                for f0, cap in inp["calls"]:
                    fp = os.path.expanduser(f0)
                    if not os.path.isabs(fp):
                        fp = os.path.normpath(os.path.join(cwd or "/", fp))
                    bn = os.path.basename(fp)
                    # only a hand-off the tool itself confirmed (this also ignores commands that merely
                    # mention tell-owner inside another program's text)
                    if f"NOT DELIVERED: {bn}" in text or not (f"DELIVERED: {bn}" in text or f"sent: {bn}" in text
                                                              or ("published to gallery:" in text and bn in text)):
                        continue
                    items.append(dict(base, kind="file", file=fp, title=_title_of(fp) or os.path.basename(fp),
                                      desc=cap[:200]))
            elif kind == "question":
                items.append(dict(base, kind="question", questions=_qs(inp), answered=not err,
                                  answer=text[:200] if not err else ""))


def _open_questions(st, project_of):
    """A question whose result has not arrived is open right now."""
    return [{"project": project_of(st["cwd"]) if st["cwd"] else "", "sid": st["sid"], "ts": t0, "kind": "question",
             "questions": _qs(inp), "answered": False, "answer": ""}
            for kind, inp, t0 in st["pending"].values() if kind == "question"]


def item_id(it):
    key = it.get("url") or it.get("file") or json.dumps(it.get("questions"), sort_keys=True)
    return hashlib.sha1(f"{it['kind']}|{it['project']}|{key}".encode()).hexdigest()[:12]


_SERVABLE = {}  # path -> (st_mtime_ns, st_ino, answer): realpath is a syscall per path component


def servable(path):
    """True when a handed-over file may be served: it exists, is a regular file, and is under an allowed root.
    Remembered by the file's own (mtime, inode), so a replaced, moved or deleted file is looked at again."""
    try:
        st = os.stat(path)
    except (OSError, ValueError):
        return False
    key = (st.st_mtime_ns, st.st_ino)
    hit = _SERVABLE.get(path)
    if hit and hit[0] == key:
        return hit[1]
    try:
        rp = os.path.realpath(path)
    except (OSError, ValueError):
        return False
    ok = os.path.isfile(rp) and any(rp == r or rp.startswith(r + os.sep) for r in ALLOWED_ROOTS)
    if len(_SERVABLE) > 20000:
        _SERVABLE.clear()
    _SERVABLE[path] = (key, ok)
    return ok


_COLLECT = threading.Lock()  # the board's background refresh and the question watcher share _CACHE (0.44.0)


def collect(project_of, days=WINDOW_DAYS):
    """Newest first; artifacts merged by link (latest version wins, versions counted), files by path."""
    with _COLLECT:
        return _collect(project_of, days)


def _collect(project_of, days):
    cutoff = time.time() - days * 86400
    mt = {}
    for p in glob.glob(os.path.join(PROJECTS_DIR, "*", "*.jsonl")):
        try:
            m = os.path.getmtime(p)  # once per file: it is both the filter and the sort key
        except OSError:
            continue
        if m >= cutoff:
            mt[p] = m
    tps = sorted(mt, key=mt.__getitem__)[-MAX_FILES:]
    merged = {}
    for tp in tps:
        for it in _scan(tp, project_of):
            if it["ts"] and it["ts"] < cutoff:
                continue
            k = item_id(it)
            prev = merged.get(k)
            if prev is None or it["ts"] >= prev["ts"]:
                it = dict(it, id=k, versions=(prev["versions"] + 1) if prev else 1,
                          first=prev["first"] if prev else it["ts"])
                if it["kind"] == "file":
                    it["available"] = servable(it["file"])
                merged[k] = it
            else:
                prev["versions"] += 1
                prev["first"] = min(prev["first"], it["ts"])
    out = sorted(merged.values(), key=lambda x: x["ts"], reverse=True)
    for it in out:  # the board never needs local paths of artifacts; files keep theirs only server-side
        it.pop("file", None) if it["kind"] == "artifact" else None
    return out


def public(items):
    """What the page receives: no local paths."""
    return [{k: v for k, v in it.items() if k != "file"} for it in items]


if __name__ == "__main__":
    import sys
    pid = lambda cwd: os.path.basename(cwd.rstrip("/"))
    items = collect(pid, int(sys.argv[1]) if len(sys.argv) > 1 else WINDOW_DAYS)
    from collections import Counter
    print(Counter(i["kind"] for i in items))
    for i in items[:12]:
        print(time.strftime("%d %b %H:%M", time.localtime(i["ts"])), i["kind"], i["project"], "|",
              i.get("title") or (i.get("questions") or [{}])[0].get("q", ""), "|", (i.get("desc") or "")[:60],
              "| v", i["versions"], "| avail", i.get("available"))
