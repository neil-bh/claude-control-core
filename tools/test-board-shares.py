#!/usr/bin/env python3
"""Proves 'Shared with you' lists only hand-offs the tools confirmed, and serves only what was handed over."""
import atexit, json, os, shutil, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "server", "bin"))
import board_shares as bs  # noqa: E402

fails = 0
def check(name, cond):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name); fails += 0 if cond else 1

d = tempfile.mkdtemp()
atexit.register(shutil.rmtree, d, ignore_errors=True)  # it leaked ~119 MB per run (6 GB over a day of selftests filled the disk, 23 Nov)
real = os.path.join(d, "shot.png"); open(real, "wb").write(b"x")
def use(i, name, inp): return {"cwd": d, "timestamp": "2026-11-16T01:00:00Z", "message": {"content": [{"type": "tool_use", "id": i, "name": name, "input": inp}]}}
def res(i, text, err=False): return {"cwd": d, "message": {"content": [{"type": "tool_result", "tool_use_id": i, "content": text, "is_error": err}]}}
rows = [
    use("a", "Bash", {"command": f"SP={d}; tell-owner $SP/shot.png \"the caption\" 2>&1 | tail -1"}), res("a", "DELIVERED: shot.png reached Telegram"),
    use("b", "Bash", {"command": f"tell-owner {d}/other.png \"not delivered\""}), res("b", "NOT DELIVERED: other.png"),
    use("c", "Bash", {"command": "python3 -c \"print('x'); tell-owner /etc/passwd 'sneaky'\""}), res("c", "x"),
    use("e", "Artifact", {"file_path": f"{d}/page.html", "description": "a page"}), res("e", "Published x at https://claude.ai/artifact/Abc123 (Version 1)"),
    use("f", "Artifact", {"file_path": f"{d}/page.html"}), res("f", "refused", True),
    use("g", "AskUserQuestion", {"questions": [{"question": "Pick one?", "options": [{"label": "A"}, {"label": "B"}]}]}),
]
tp = os.path.join(d, "11111111-test.jsonl")
open(tp, "w").write("\n".join(json.dumps(r) for r in rows) + "\n")
items = bs._scan(tp, lambda c: "proj")
files = [i for i in items if i["kind"] == "file"]
check("a confirmed tell-owner is listed, $VAR expanded, caption without redirections",
      len(files) == 1 and files[0]["file"] == real and files[0]["desc"] == "the caption")
check("NOT DELIVERED and mere mentions of tell-owner are not listed", not any("other" in i["file"] or "passwd" in i["file"] for i in files))
arts = [i for i in items if i["kind"] == "artifact"]
check("a published artifact is listed with its link; a refused publish is not", len(arts) == 1 and arts[0]["url"].endswith("Abc123"))
qs = [i for i in items if i["kind"] == "question"]
check("an unanswered question is open, with its options", len(qs) == 1 and not qs[0]["answered"] and qs[0]["questions"][0]["options"] == ["A", "B"])
check("only files under the allowed roots are servable", bs.servable(real) == real.startswith("/tmp/claude-1000") and not bs.servable("/etc/passwd"))

# --- the streaming scan must give exactly what the old whole-file scan gave ---
import time  # noqa: E402
_OLD_CACHE = {}
_share_cmd = bs._share_cmd
URL_RE, _qs, _result_text, _title_of, _open_questions = bs.URL_RE, bs._qs, bs._result_text, bs._title_of, bs._open_questions
SHARE_CMDS = ("tell-owner", "bridge")  # the old prefilter, kept in the reference copy
def _old_scan(tp, project_of):
    """All share items in one transcript. Incremental: a growing transcript is read from where the last scan
    stopped (complete lines only), so a live session costs only its new lines."""
    try:
        size = os.path.getsize(tp)
    except OSError:
        return []
    st = _OLD_CACHE.get(tp)
    if st is None or size < st["off"]:
        st = _OLD_CACHE[tp] = {"off": 0, "pending": {}, "items": [], "cwd": "", "sid": os.path.basename(tp)[:8]}
    if size == st["off"]:
        return st["items"] + _open_questions(st, project_of)
    try:
        with open(tp, "rb") as fh:
            fh.seek(st["off"])
            data = fh.read(size - st["off"])
    except OSError:
        return st["items"]
    end = data.rfind(b"\n") + 1
    st["off"] += end
    pending, items = st["pending"], st["items"]
    for raw in data[:end].split(b"\n"):
        if b'"tool_use"' not in raw and b'"tool_result"' not in raw:
            continue
        try:
            r = json.loads(raw)
        except ValueError:
            continue
        st["cwd"] = r.get("cwd") or st["cwd"]
        cwd = st["cwd"]
        content = (r.get("message") or {}).get("content")
        if not isinstance(content, list):
            continue
        ts = r.get("timestamp")
        try:
            ts = time.mktime(time.strptime(ts[:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone if ts else 0
        except (TypeError, ValueError):
            ts = 0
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
                elif name == "Bash" and any(c in str(inp.get("command", "")) for c in SHARE_CMDS):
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
    return items + _open_questions(st, project_of)

def pair(i, name, inp, ts="2026-11-16T01:00:00Z", cwd=None):
    r = use(i, name, inp); r["timestamp"] = ts
    if cwd: r["cwd"] = cwd
    return r
d2 = os.path.join(d, "sub"); os.makedirs(d2, exist_ok=True)
open(os.path.join(d2, "rel.png"), "wb").write(b"y")
big = [
    pair("a1", "Bash", {"command": f"tell-owner {d}/shot.png cap"}), res("a1", "DELIVERED: shot.png"),
    pair("a2", "Bash", {"command": "cd /x && bridge send rel.png 'rel cap'"}, cwd=d2), res("a2", "sent: rel.png"),
    {"cwd": d2, "message": {"content": [{"type": "tool_use", "id": "n1", "name": "Read", "input": {}}]}},
    {"cwd": d, "message": {"content": [{"type": "tool_result", "tool_use_id": "n1", "content": "bridge legacy-bridge"}]}},
    pair("a9", "Bash", {"command": f"echo hi\ntell-owner {d}/shot.png 'nl'\n\"bridge\" show {d}/sub/rel.png q"}), res("a9", "DELIVERED: shot.png\nsent: rel.png"),
    pair("a3", "Bash", {"command": "ls ~/projects/legacy-bridge/outbox | grep bridge"}), res("a3", "x"),
    pair("a4", "Artifact", {"file_path": f"{d}/p.html", "title": "T", "action": "publish"}, ts="bad"), res("a4", "Published x at https://claude.ai/artifact/Zed9"),
    pair("a5", "Artifact", {"action": "read", "url": "u"}), res("a5", "Published x at https://claude.ai/artifact/Nope"),
    pair("a6", "SendUserFile", {"files": [f"{d}/shot.png"], "caption": "sf"}), res("a6", "delivered"),
    pair("a7", "AskUserQuestion", {"questions": [{"question": "Q1", "options": [{"label": "A"}]}]}), res("a7", "yes"),
    pair("a8", "AskUserQuestion", {"questions": [{"question": "Q2", "options": [{"label": "B"}]}]}),
    {"message": {"content": "plain text, no tools"}},
]
for i in range(300):
    big.append({"cwd": d, "message": {"content": [{"type": "tool_use", "id": f"f{i}", "name": "Bash", "input": {"command": "echo " + "x" * 200}}]}})
    big.append({"cwd": d, "message": {"content": [{"type": "tool_result", "tool_use_id": f"f{i}", "content": "x" * 500}]}})
blob = ("\n".join(json.dumps(r) for r in big) + "\n").encode()
tp2 = os.path.join(d, "22222222-cmp.jsonl")
open(tp2, "wb").write(blob + b'{"cwd": "/p", "message": {"content": [{"type": "tool_use", "id": "zz", "na')  # partial last line
pof = lambda c: os.path.basename(c.rstrip("/")) if c else ""
new, old = bs._scan(tp2, pof), _old_scan(tp2, pof)
check("streaming scan == whole-file scan (every item kind, partial last line)",
      json.dumps(new, sort_keys=True) == json.dumps(old, sort_keys=True) and len(new) >= 6)
check("offset stops before the partial line", bs._CACHE[tp2]["off"] == len(blob) == _OLD_CACHE[tp2]["off"])
with open(tp2, "ab") as f: f.write(b'me": "Bash", "input": {}}]}}\n')
check("the completed line is picked up on the next scan, still equal",
      json.dumps(bs._scan(tp2, pof), sort_keys=True) == json.dumps(_old_scan(tp2, pof), sort_keys=True))

# size / memory sanity: a generated ~120 MB transcript is read line by line, not held in memory
import subprocess  # noqa: E402
tp3 = os.path.join(d, "33333333-big.jsonl")
line = (json.dumps({"cwd": d, "message": {"content": [{"type": "tool_result", "tool_use_id": "q", "content": "y" * 4000}]}}) + "\n").encode()
with open(tp3, "wb") as f:
    for _ in range(30000): f.write(line)
    f.write((json.dumps(pair("z1", "Artifact", {"file_path": "/x.html"})) + "\n").encode())
    f.write((json.dumps(res("z1", "Published x at https://claude.ai/artifact/Big1")) + "\n").encode())
code = ("import sys,resource;sys.path.insert(0,%r);import board_shares as b;"
        "r=b._scan(%r,lambda c:'p');print(len(r),resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)"
        % (os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "server", "bin"), tp3))
n, rss = subprocess.check_output([sys.executable, "-c", code], text=True).split()
check(f"120 MB transcript scanned with a small peak RSS ({int(rss)//1024} MB) and the item found", int(n) == 1 and int(rss) < 60 * 1024)
sys.exit(1 if fails else 0)
