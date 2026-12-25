"""The board's data side: reading the activity logs, transcripts and live session registry; folding them into rows; the
snapshot the page and /events are built from; usage and progress history; the demo data.

Nothing here serves a request or draws a page. `board` imports it and re-exports every name, so tools that load `board`
as a module (`board.snapshot`, `board.fold`, `board._CACHE`) read the same objects."""
import datetime
import glob
import json
import os
import random
import re
import shutil
import subprocess
import threading
import time

import board_gemini
import board_control
import board_names
import board_pending
import board_shares

ORDER = {"needs-input": 0, "working": 1, "idle": 2, "ended": 3}
COLOUR = {"needs-input": "\033[1;31m", "working": "\033[1;32m", "idle": "\033[2m", "ended": "\033[2m"}
RESET = "\033[0m"
QUIET_HIDE = 24 * 3600
HELPER_STALE = 3 * 3600
HELPER_DEAD = 30 * 60   # a helper whose own transcript has had no new row this long is gone (its stop event never came)
HELPER_DEAD_ERR = 120   # ...or this long once its last row is an API error (a usage-limit 429 kills background helpers)
TIMELINE_HOURS = 6
BUCKET = 300            # token-activity buckets: 5 minutes
KEEP = 24 * 3600        # how much history the page gets
REFRESH = 2.0           # seconds between snapshots while somebody is watching
MAX_STREAMS = 16        # concurrent /events clients; more fall back to polling
# a logged session missing from the live registry for this long is over
GONE_GRACE = float(os.environ.get("CLAUDE_BOARD_GONE_GRACE", 120))
PROJECTS_DIR = os.path.expanduser("~/.claude/projects")
# The estate's helper commands (projid, usage-weekly-warn) live in ~/.local/bin, which a systemd user
# service does not have on PATH; without this the served page would quietly lose ids, ◆ marks and usage.
os.environ["PATH"] = os.path.expanduser("~/.local/bin") + os.pathsep + os.environ.get("PATH", "")

_BASELINE = {}
_USAGE = {}   # transcript path -> running totals (see usage())
_LOGS = {}    # activity log path -> incremental fold state (see load())
_TP = {}      # session id -> transcript path
_PROJ = {}    # cwd -> project id
_CACHE = {}   # name -> (time, value) for slow, rarely-changing reads
_BUSY = set()  # background refreshes in flight
_DONE_TOK = {}  # (transcript, helper id) -> tokens of a finished helper
HANDOFF_FROM = re.compile(r"\[handoff from ([A-Za-z0-9._-]+)\]|^\s*([A-Za-z0-9._-]{3,40})\s*->", re.I)
TOKENISH = re.compile(r"[A-Za-z0-9_\-+/=]{24,}")
DEMO_HMODEL = {"explorer": "claude-haiku-5-5", "implementer": "claude-sonnet-5", "reviewer": "claude-opus-5-5",
               "verifier": "claude-haiku-5-5", "general-purpose": "claude-fable-5-2"}


def cached(name, ttl, fn):
    hit = _CACHE.get(name)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    try:
        val = fn()
    except Exception:
        val = None
    _CACHE[name] = (time.time(), val)
    return val


def on_baseline(proj):
    """True when the project folder carries a .baseline marker (made from, or migrated to, the template)."""
    hit = _BASELINE.get(proj)
    if hit is None or time.time() - hit[0] > 300:
        try:
            path = project_path(proj)
            hit = (time.time(), bool(path) and os.path.exists(os.path.join(path, ".baseline")))
        except Exception:
            hit = (time.time(), False)
        _BASELINE[proj] = hit
    return hit[1]


def project_of(cwd):
    if cwd not in _PROJ:
        pid = ""
        try:
            out = subprocess.run(["projid", "id", cwd], capture_output=True, text=True, timeout=2)
            if out.returncode == 0:
                pid = out.stdout.strip()
        except Exception:
            pass
        _PROJ[cwd] = pid or os.path.basename(cwd.rstrip("/")) or "unknown"
    return _PROJ[cwd]


def log_dir():
    return os.environ.get("CLAUDE_ACTIVITY_DIR") or os.path.expanduser("~/.local/state/claude-activity")


def dur(seconds):
    s = int(max(0, seconds))
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m{s % 60:02d}s" if s < 600 else f"{s // 60}m"
    if s < 86400:
        return f"{s // 3600}h{(s % 3600) // 60:02d}m"
    return f"{s // 86400}d{(s % 86400) // 3600}h"


def ktok(n):
    if not n:
        return "-"
    return f"{n / 1_000_000:.1f}M" if n >= 1_000_000 else f"{n / 1000:.0f}k" if n >= 1000 else str(n)


def _epoch(stamp):
    try:
        return datetime.datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
    except (ValueError, AttributeError, TypeError):
        return 0.0


def usage(path):
    """Incrementally sum token usage from a transcript JSONL (cached by file offset).

    Also keeps the last model id seen and output tokens per 5-minute bucket for the last day, which is
    what the page draws as token activity. Reads only the usage block, the model id and the timestamp,
    plus each compaction boundary's time, trigger and token counts (never the summary)."""
    u = _USAGE.setdefault(path, {"off": 0, "out": 0, "ctx": 0, "total": 0, "last_id": "", "model": "", "b": {}, "c": {},
                                 "compacts": [], "ncompact": 0})
    try:
        size = os.path.getsize(path)
        if size < u["off"]:
            u.update(off=0, out=0, ctx=0, total=0, last_id="", model="", b={}, c={}, recent=[], compacts=[], ncompact=0, seen=0.0)
        if size == u["off"]:
            return u
        newest = b""
        with open(path, "rb") as f:
            f.seek(u["off"])
            for raw in f:
                if not raw.endswith(b"\n"):
                    break
                u["off"] += len(raw)
                if b'"compact_boundary"' in raw:
                    note_compact(u, raw)
                at = raw.rfind(b'"timestamp":"')  # when anything last happened here (tells an idle compaction apart)
                if at >= 0:
                    stamp = raw[at + 13:at + 50].split(b'"', 1)[0]  # ISO stamps sort as text: parsed once, after the loop
                    if stamp > newest:
                        newest = stamp
                if b'"usage"' not in raw:
                    if b'"tool_result"' in raw:  # a tool came back: only the count is kept, never its output
                        u["open"] = max(0, u.get("open", 0) - max(1, raw.count(b'"type":"tool_result"')))
                    continue
                try:
                    rec = json.loads(raw)
                    msg = rec.get("message") or {}
                except ValueError:
                    continue
                us = msg.get("usage")
                if not isinstance(us, dict):
                    continue
                ts = _epoch(rec.get("timestamp"))
                for blk in msg.get("content") if isinstance(msg.get("content"), list) else ():
                    kind = blk.get("type") if isinstance(blk, dict) else None
                    if kind == "text" and str(blk.get("text") or "").strip():  # what it last said (never its thinking)
                        u["say"] = {"ts": ts, "raw": blk["text"]}  # only the last one is kept; say_of() reads it when asked
                    elif kind == "tool_use":
                        name, ti = str(blk.get("name") or "")[:60], blk.get("input")
                        u["doing"] = {"ts": ts, "tool": name, "what": tool_label(name, ti)}
                        if msg.get("id") != u.get("tu_id"):  # calls of one message run together; a new one starts over
                            u["tu_id"], u["open"] = msg.get("id"), 0
                        u["open"] = u.get("open", 0) + 1
                        if name in ("SendMessage", "Agent", "Task") and isinstance(ti, dict):
                            u.setdefault("flows", []).append(
                                {"ts": ts, "kind": "msg" if name == "SendMessage" else "spawn",
                                 "to": str(ti.get("to") or "")[:300] if name == "SendMessage" else "",
                                 "what": u["doing"]["what"]})
                            del u["flows"][:-25]
                if msg.get("id") == u["last_id"]:
                    continue
                u["last_id"] = msg.get("id", "")
                inp = sum(int(us.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
                out = int(us.get("output_tokens") or 0)
                u["ctx"] = inp + out
                u["out"] += out
                u["total"] += inp + out
                model = msg.get("model")
                if isinstance(model, str) and model and not model.startswith("<"):
                    recent = u.setdefault("recent", [])  # side calls use other models: show the usual one
                    recent.append(model)
                    del recent[:-40]
                    u["model"] = max(set(recent), key=recent.count)
                if ts:
                    b = int(ts // BUCKET)
                    u["b"][b] = u["b"].get(b, 0) + out
                    u["c"][b] = inp + out
        if newest:
            u["seen"] = max(u.get("seen", 0.0), _epoch(newest.decode("ascii", "replace")))
        floor = int((time.time() - KEEP - 2 * 3600) // BUCKET)
        if len(u["b"]) > 400:
            u["b"] = {b: v for b, v in u["b"].items() if b >= floor}
            u["c"] = {b: v for b, v in u["c"].items() if b >= floor}
    except OSError:
        pass
    return u


def say_of(u):
    """What the session last said, {"ts", "text", "ask"}: the text shortened and checked for an ask once, when first needed."""
    say = u.get("say")
    if say and "raw" in say:
        say = u["say"] = {"ts": say["ts"], "text": snippet(say["raw"], 120), "ask": asks(say["raw"])}
    return say


# ------------------------------------------------------------------------------- context and compaction
# The policy, in absolute tokens (project-improver research notes "Context compaction sweet spot"):
# under CTX_AMBER work freely; from there, compact at the next natural break; from CTX_RED, checkpoint now;
# auto-compact (the backstop) fires at about the effective window, which is a setting, not a model fact.
CTX_AMBER, CTX_RED = 150_000, 300_000
DEFAULT_WINDOW = 1_000_000   # nothing set anywhere: auto-compact waits for the model's own window
IDLE_QUIET = 45 * 60         # an "auto" compaction after this much silence was the idle one (see note_compact)
STATE_FRESH = 30 * 60        # a state file written this long before a compaction counts as "written first"


def ctx_band(n, window=DEFAULT_WINDOW):
    """0 fine · 1 compact at the next break · 2 checkpoint now · 3 at or past the auto-compact point."""
    return 3 if n >= window else 2 if n >= ctx_red(window) else 1 if n >= min(CTX_AMBER, ctx_red(window)) else 0


def ctx_red(window):
    """Where "checkpoint now" starts: 300k, or four fifths of the auto-compact point when that is lower
    (a fixed 300k alone left no red band when the compact point is also 300k, so the window sets the limit)."""
    return min(CTX_RED, int(window * 0.8))


def note_compact(u, raw):
    """One transcript row that mentions a compaction boundary: keep its time, trigger and token counts."""
    try:
        rec = json.loads(raw)
    except ValueError:
        return
    if not isinstance(rec, dict) or rec.get("type") != "system" or rec.get("subtype") != "compact_boundary":
        return
    m = rec.get("compactMetadata") if isinstance(rec.get("compactMetadata"), dict) else {}

    def num(k):
        try:
            return max(0, int(m.get(k) or 0))
        except (TypeError, ValueError):
            return 0
    ts, trigger = _epoch(rec.get("timestamp")), _trigger(m.get("trigger"))
    # Claude Code records an idle compaction (a parked session summarised to save quota) as "auto" too. What
    # tells them apart is the quiet before it: every idle one on record began about 54 minutes after the
    # session's last row, every other within a few minutes of it.
    quiet = ts - num("durationMs") / 1000.0 - u.get("seen", 0.0)
    if trigger == "auto" and u.get("seen") and quiet >= IDLE_QUIET:
        trigger = "idle"
    u["ncompact"] = u.get("ncompact", 0) + 1
    u.setdefault("compacts", []).append({"ts": ts, "trigger": trigger, "pre": num("preTokens"), "post": num("postTokens")})
    del u["compacts"][:-30]


def _trigger(v):
    return re.sub(r"[^a-z]", "", str(v or "").lower())[:12]


def _tok(v):
    try:
        n = int(str(v).strip())
    except (TypeError, ValueError):
        return None
    return n if 20_000 <= n <= 5_000_000 else None


def real_tmux(name):
    """The tmux session a pane belongs to. A pane a browser also views sits in a grouped viewer session
    (webview_<session>_<pid>, made by term-attach) as well, and a hook can record that name instead; it
    dies with the browser tab, so the board must never offer it as the session's terminal."""
    m = re.match(r"^webview_(.+)_\d+$", str(name or ""))
    if not m:
        return name
    real = m.group(1)
    if "_" in real:  # term-attach writes "." as "_"; prefer whichever spelling is a live session
        dotted = real.replace("_", ".")
        if subprocess.run(["tmux", "has-session", "-t", "=" + dotted], capture_output=True).returncode == 0:
            return dotted
    return real


def _model_key(name, model):
    """Claude Code matches a modelSettings key by its canonical name, also covering dated and [1m] spellings."""
    m = str(model or "").lower().split("[")[0]
    k = str(name).lower().split("[")[0]
    return bool(m) and (m == k or m.startswith(k + "-2") or m.startswith(k + "@"))


def _window_values(d, model=""):
    if not isinstance(d, dict):
        return None, None
    env = d.get("env") if isinstance(d.get("env"), dict) else {}
    win = _tok(d.get("autoCompactWindow"))
    ms = d.get("modelSettings") if isinstance(d.get("modelSettings"), dict) else {}
    for name, v in ms.items():
        if isinstance(v, dict) and _model_key(name, model) and _tok(v.get("autoCompactWindow")):
            win = _tok(v.get("autoCompactWindow"))
    return _tok(env.get("CLAUDE_CODE_AUTO_COMPACT_WINDOW")), win


def project_path(proj):
    def read():
        out = subprocess.run(["projid", "path", proj], capture_output=True, text=True, timeout=2)
        path = out.stdout.strip() if out.returncode == 0 else ""
        return path if path and os.path.isdir(path) else ""
    return cached(f"path:{proj}", 300, read) or ""


def compact_window(proj=None, model=""):
    """Where auto-compact fires for a project's sessions: {"n": tokens, "src": where that came from}.
    The board's own CLAUDE_CODE_AUTO_COMPACT_WINDOW wins, then the project's settings.local.json and
    settings.json, then the user's settings.json; with nothing set it is the model's window."""
    def read():
        n = _tok(os.environ.get("CLAUDE_CODE_AUTO_COMPACT_WINDOW"))
        if n:
            return {"n": n, "src": "CLAUDE_CODE_AUTO_COMPACT_WINDOW"}
        files = []
        path = project_path(proj) if proj else ""
        if path:
            files += [(os.path.join(path, ".claude", "settings.local.json"), "the project's settings.local.json"),
                      (os.path.join(path, ".claude", "settings.json"), "the project's settings.json")]
        files.append((os.path.expanduser("~/.claude/settings.json"), "your settings.json"))
        found = []
        for fp, label in files:  # each file is read once
            try:
                with open(fp, encoding="utf-8") as f:
                    d = json.load(f)
            except (OSError, ValueError):
                d = None
            with_model = _window_values(d, model) if d is not None else (None, None)
            plain = _window_values(d) if d is not None and model else with_model
            found.append((with_model, label + (f" for {model}" if model and with_model[1] != plain[1] else "")))
        for (env, _w), label in found:
            if env:
                return {"n": env, "src": label + " (env)"}
        for (_e, w), label in found:
            if w:
                return {"n": w, "src": label}
        return {"n": DEFAULT_WINDOW, "src": "nothing set: the model's window"}
    return cached(f"win:{proj or ''}:{model or ''}", 60, read) or {"n": DEFAULT_WINDOW, "src": "nothing set: the model's window"}


def state_mtime(proj, tp):
    """When the project's state was last written down: the newer of docs/STATUS.md and the newest memory
    resume-*.md. 0 when it has neither; None when the project's folder cannot be found (cannot tell)."""
    def read():
        path = project_path(proj)
        files = glob.glob(os.path.join(os.path.dirname(tp), "memory", "resume-*.md")) if tp else []
        if path:
            files.append(os.path.join(path, "docs", "STATUS.md"))
        elif not files:
            return -1.0
        times = []
        for fp in files:
            try:
                times.append(os.path.getmtime(fp))
            except OSError:
                pass
        return max(times, default=0.0)
    got = cached(f"state:{proj}:{tp}", 60, read)
    return None if got is None or got < 0 else got


def compact_info(u, s, now, tp):
    """What is known about a session's compactions, from its transcript (the boundary rows) and the
    plugin's PreCompact/Compact log lines (which also say whether the summary was saved). Counts and
    times only. Returns (the page's summary, the feed events of the last day)."""
    merged = [dict(c) for c in u.get("compacts") or []]
    extra = 0
    for l in s.get("clog") or []:
        hit = min(merged, key=lambda c: abs(c["ts"] - l["ts"]), default=None)
        if hit is None or abs(hit["ts"] - l["ts"]) > 300:
            hit = {"ts": l["ts"], "trigger": l["what"], "pre": 0, "post": 0}
            merged.append(hit)
            extra += 1
        elif l["what"] and l["what"] not in ("auto", "manual"):
            hit["trigger"] = l["what"]  # the hook may name a kind the transcript folds into "auto"
        hit["saved"] = bool(l["saved"])
    merged.sort(key=lambda c: c["ts"])
    n = max(u.get("ncompact", 0), len(u.get("compacts") or [])) + extra
    busy = bool(s.get("precompact")) and now - s["precompact"] < 240
    info = {"n": n, "last": None, "since": None, "nostate": None, "busy": busy}
    if merged:
        last = merged[-1]
        info["last"] = {"ts": last["ts"], "trigger": last["trigger"], "pre": last["pre"], "post": last["post"],
                        "saved": last.get("saved")}
        if last["post"]:
            info["since"] = max(0, u.get("ctx", 0) - last["post"])
        if s.get("demo"):
            info["nostate"] = last.get("nostate")
        elif last["trigger"] != "manual" and now - last["ts"] < KEEP:
            mt = state_mtime(s["project"], tp)
            # written in the half hour before: fine. Older than that: flagged. Written since: cannot tell, not flagged.
            info["nostate"] = None if mt is None else mt < last["ts"] - STATE_FRESH
    events = [{"ts": c["ts"], "project": s["project"], "sid": s["sid"], "kind": "compact", "trigger": c["trigger"],
               "label": str(int(c["ts"])), "pre": c.get("pre") or 0, "post": c.get("post") or 0,
               "text": "compacted (" + " · ".join(x for x in (c["trigger"], f"{ktok(c['pre'])} → summary" if c["pre"] else "→ summary") if x)
                       + ")" + (" · summary saved" if c.get("saved") else "")}
              for c in merged if now - c["ts"] < KEEP and c["ts"] <= now]
    return info, events


def transcript(sid, tp=None):
    if tp and os.path.exists(tp):
        return tp
    hit = _TP.get(sid)
    if hit and os.path.exists(hit):
        return hit
    hits = glob.glob(os.path.join(PROJECTS_DIR, "*", f"{sid}*.jsonl"))
    _TP[sid] = max(hits, key=os.path.getmtime) if hits else None
    return _TP[sid]


_SUBDIR = {}   # transcript path -> (subagents/ folder mtime_ns, [(agent id, path)], {agent id: path})


def _subagents(main_tp):
    """The subagent transcripts of one session as ([(agent id, path)], {agent id: path}), from one os.scandir kept
    until the folder changes (a file added or removed moves its mtime), so the per-snapshot lookups never glob."""
    if not main_tp:
        return [], {}
    folder = os.path.join(main_tp[: -len(".jsonl")], "subagents")
    try:
        mt = os.stat(folder).st_mtime_ns
    except OSError:
        _SUBDIR.pop(main_tp, None)
        return [], {}
    hit = _SUBDIR.get(main_tp)
    # an mtime inside one filesystem tick of now can still gain a file: rescan until it is a second old
    if hit and hit[0] == mt and time.time() - mt / 1e9 > 1.5:
        return hit[1], hit[2]
    items = []
    try:
        with os.scandir(folder) as it:
            for e in it:
                n = e.name
                if n.startswith("agent-") and n.endswith(".jsonl"):
                    items.append((n[len("agent-"):-len(".jsonl")], e.path))
    except OSError:
        pass
    items.sort()
    if len(_SUBDIR) > 400:
        _SUBDIR.clear()
    _SUBDIR[main_tp] = (mt, items, dict(items))
    return items, _SUBDIR[main_tp][2]


def helper_dead(hp, now):
    """True when helper transcript `hp` shows the helper can no longer be running: no new row for HELPER_DEAD
    seconds, or its last row is an API error (rate_limit 429 and the like) and quiet for HELPER_DEAD_ERR.
    A missing transcript proves nothing, so it is never dead here."""
    try:
        st = os.stat(hp)
    except OSError:
        return False
    quiet = now - st.st_mtime
    if quiet > HELPER_DEAD:
        return True
    if quiet <= HELPER_DEAD_ERR:
        return False
    try:
        with open(hp, "rb") as f:
            f.seek(max(0, st.st_size - 20000))
            tail = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return False
    for line in reversed(tail):
        if '"type":"user"' not in line and '"type":"assistant"' not in line and '"error"' not in line:
            continue  # bookkeeping rows (snapshots, titles) say nothing about how the run ended
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row.get("type") not in ("user", "assistant"):
            continue
        return bool(row.get("isApiErrorMessage") or row.get("error"))
    return False


def helper_path(main_tp, aid):
    """The transcript of helper `aid` (its id may be a prefix of the file's), or None."""
    if not main_tp or not aid:
        return None
    items, by = _subagents(main_tp)
    return by.get(aid) or next((p for a, p in items if a.startswith(aid)), None)


_HB = {}   # transcript path -> (tuple of the helper transcripts' offsets, their merged token buckets)


def merged_buckets(tp, own):
    """`own` plus every helper's output-token buckets. The merge is kept until some helper transcript has grown."""
    us = [usage(hp) for hp in helper_files(tp)]
    sig = tuple((id(u), u["off"]) for u in us)
    hit = _HB.get(tp)
    if not hit or hit[0] != sig:
        m = {}
        for u in us:
            for b, v in u["b"].items():
                m[b] = m.get(b, 0) + v
        hit = _HB[tp] = (sig, m)
    out = dict(own)
    for b, v in hit[1].items():
        out[b] = out.get(b, 0) + v
    return out


def helper_files(main_tp):
    return [p for _a, p in _subagents(main_tp)[0]]


def helper_tokens(main_tp, aid):
    hp = helper_path(main_tp, aid)
    return usage(hp)["total"] if hp else 0


ASK_RES = [re.compile(p, re.I) for p in (
    r"\b(reply|say|type|answer)\s+[\"“'*]*(go|yes|ok|okay)\b",
    r"\b(go-ahead|go ahead|approval|confirmation|sign-off|decision|answer|say-so)\s+from you\b",
    r"\b(still|I'?m|I am|we'?re|we are)\s+waiting (on|for) (you|your)\b",  # not "when a session is waiting on you"
    r"\b(need|needs) (a |an |your )?(go|go-ahead|decision|answer|approval|confirmation|call)\b",
    r"\bhaven'?t (started|done|changed) (it|anything|this)?\b.*\b(because|until)\b")]
ASK_ELSEWHERE = re.compile(r"\b(in (its|that|the other|their) (window|session|pane)|(the|that|this|other|another) session|it wants|they want)\b", re.I)  # relaying another session's ask
ASK_TAIL = re.compile(r"\b(do you want me to|would you like me to|shall i|should i|which (one|option|do you))\b", re.I)


def asks(text):
    """When a reply ends a turn by asking the owner for something (a question, "reply go", "needs your
    approval"), the sentence that asks; else "". Only the closing part of the reply counts: a question
    quoted earlier on is not a request. Offers ("I can also ...") are not requests and do not count."""
    t = re.sub(r"[*_`]", "", str(text or "")).strip()
    # quoted words are someone else's (an example, a report of what another session said), except a quoted
    # one-word answer such as "go"
    t = re.sub(r'"[^"\n]{0,240}?"|“[^”\n]{0,240}?”', lambda m: m.group(0) if " " not in m.group(0).strip('"“”').strip() else "…", t)
    if not t:
        return ""
    paras = [p.strip() for p in re.split(r"\n\s*\n", t) if p.strip()]
    tail = "\n".join(paras[-2:])[-700:]
    sents = [x.strip() for x in re.split(r"(?<=[.?!])\s+|\n", tail) if x.strip()]
    if sents and sents[-1].endswith("?"):
        return snippet(sents[-1], 140)
    for x in reversed(sents):
        if ASK_TAIL.search(x):
            return snippet(x, 140)
    # a plain request for a go-ahead counts wherever it is in the reply (a session often asks first and then
    # reports other things below it)
    for x in reversed([x.strip() for x in re.split(r"(?<=[.?!])\s+|\n", t) if x.strip()]):
        if any(r.search(x) for r in ASK_RES) and not ASK_ELSEWHERE.search(x):
            return snippet(x, 140)
    return ""


def snippet(text, n=120):
    text = TOKENISH.sub("[masked]", " ".join(str(text or "").split()))
    return text if len(text) <= n else text[: n - 1] + "…"


def tool_label(name, ti):
    """The same safe label the hook writes: a Bash call's own description (never its command), a file's
    basename, a helper's type and description, a message's summary, a skill's name; otherwise nothing."""
    ti = ti if isinstance(ti, dict) else {}
    if name == "Bash":
        return snippet(ti.get("description"), 80)
    if name in ("Edit", "Write", "Read", "NotebookEdit", "MultiEdit"):
        return snippet(os.path.basename(str(ti.get("file_path") or ti.get("notebook_path") or "")), 60)
    if name in ("Agent", "Task"):
        return snippet(f"{ti.get('subagent_type') or 'agent'}: {ti.get('description') or ''}", 80)
    if name == "SendMessage":
        return snippet(ti.get("summary"), 80)
    if name == "Skill":
        return snippet(ti.get("skill"), 40)
    return ""


def needs_input(rec):
    nt = rec.get("ntype", "")
    msg = rec.get("what", "").lower()
    return nt in ("permission_prompt", "elicitation_dialog", "agent_needs_input") or "permission" in msg or "needs your" in msg


def short(atype):
    return str(atype or "agent").replace("baseline:", "")


def fold(st, proj, r):
    """Apply one activity-log record to a project's running state: sessions, finished helpers, event feed."""
    sessions, finished, events = st["sessions"], st["finished"], st["events"]
    ts = r["ts"]
    key = (proj, r.get("sid", "?"))
    s = sessions.setdefault(key, {"project": proj, "sid": key[1], "tmux": "", "state": "idle", "tp": None,
                                  "since": ts, "task": "", "helpers": {}, "last": ts,
                                  "spans": [], "work_start": None, "wait_start": None, "wait_what": "", "doing": None})
    s["last"] = ts
    if r.get("tmux"):
        s["tmux"] = real_tmux(r["tmux"])
    if r.get("tp"):
        s["tp"] = r["tp"]
    ev = r.get("ev")

    def say(kind, text, **extra):
        events.append({"ts": ts, "project": proj, "sid": s["sid"], "kind": kind, "text": text, **extra})

    def stop_work():
        if s["work_start"] is not None:
            s["spans"].append((s["work_start"], ts, "work", s["task"]))
            s["work_start"] = None

    def state(new):
        if s["wait_start"] is not None and new != "needs-input":
            s["spans"].append((s["wait_start"], ts, "wait", s["wait_what"]))
            s["wait_start"] = None
        s.update(state=new, since=ts)

    if ev == "SessionStart":
        stop_work()
        state("idle")
        say("start", "session started" + (f" ({r['what']})" if r.get("what") else ""))
    elif ev == "UserPromptSubmit":
        if s["work_start"] is None:
            s["work_start"] = ts
        if r.get("sys"):
            if s["state"] != "working":
                state("working")
            say("inject", f"{r.get('what') or 'message'} arrived")
        else:
            state("working")
            s["task"] = r.get("what", "")
            say("ask", s["task"] or "new request")
    elif ev == "Stop" and not r.get("aid"):
        ran = ts - s["work_start"] if s["work_start"] is not None else None
        stop_work()
        state("idle")
        say("stop", "turn finished" + (f" after {dur(ran)}" if ran is not None else ""))
    elif ev == "Notification":
        if needs_input(r):
            if s["wait_start"] is None:
                s["wait_start"], s["wait_what"] = ts, r.get("what", "")
            state("needs-input")
            say("need", r.get("what") or "needs input")
        elif s["state"] != "idle":
            stop_work()
            state("idle")
    elif ev == "SubagentStart" and r.get("aid"):
        s["helpers"][r["aid"]] = {"type": r.get("atype", "agent"), "start": ts, "what": r.get("what", "")}
        say("hstart", f"{short(r.get('atype'))} started" + (f": {r['what']}" if r.get("what") else ""),
            aid=r["aid"], atype=short(r.get("atype")), label=r.get("what", ""))
    elif ev == "SubagentStop" and r.get("aid"):
        h = s["helpers"].pop(r["aid"], None)
        if h:
            s["spans"].append((h["start"], ts, "helper", h["type"]))
            finished.append({"project": proj, "sid": s["sid"], "who": s["tmux"] or s["sid"], "type": h["type"],
                             "aid": r["aid"], "start": h["start"], "secs": ts - h["start"]})
            say("hstop", f"{short(h['type'])} finished in {dur(ts - h['start'])}", aid=r["aid"], atype=short(h["type"]))
    elif ev == "Tool":  # what it is doing right now (a tool name and a short safe label)
        doing = {"ts": ts, "tool": r.get("tool", ""), "what": r.get("what", "")}
        if r.get("aid"):
            if r["aid"] in s["helpers"]:
                s["helpers"][r["aid"]]["doing"] = doing
        else:
            s["doing"] = doing
    elif ev == "Msg":  # a message to another agent: an edge for the flow view
        say("msg", f"to {r.get('to') or '?'}: {r.get('what') or 'message'}" + ("" if r.get("ok", 1) else " (failed)"),
            to=r.get("to", ""), label=r.get("what", ""), ok=r.get("ok", 1))
    elif ev == "AgentDone":  # a helper handed its result back
        say("result", f"{short(r.get('atype'))} returned: {r.get('what') or 'result'}" + ("" if r.get("ok", 1) else " (failed)"),
            atype=short(r.get("atype")), label=r.get("what", ""), ok=r.get("ok", 1))
    elif ev == "PreCompact" and not r.get("aid"):  # a compaction has begun (the trigger is in `what`)
        s["precompact"] = ts
    elif ev == "Compact" and not r.get("aid"):  # ...and finished: was the summary saved, and how long was it
        try:
            chars = int(r.get("chars") or 0)
        except (TypeError, ValueError):
            chars = 0
        s.setdefault("clog", []).append({"ts": ts, "what": _trigger(r.get("what")), "chars": chars,
                                         "saved": bool(r.get("file")) and chars > 0})
        del s["clog"][:-40]
        s["precompact"] = None
    elif ev == "SessionEnd":
        stop_work()
        for aid, h in s["helpers"].items():
            s["spans"].append((h["start"], ts, "helper", h["type"]))
        state("ended")
        s["helpers"] = {}
        say("end", "session ended")
    if len(s["spans"]) > 1500:
        del s["spans"][:500]
    if len(events) > 400:
        del events[:200]
    if len(finished) > 400:
        del finished[:200]


def load(project=None):
    """Fold every activity log into sessions, finished helper runs and an event feed.

    Incremental: each log keeps its fold state and file offset, so a watching page costs a stat per log
    per refresh, not a re-parse. A rotated or truncated log starts again from the top."""
    sessions, finished, events = [], [], []
    seen = set()
    for path in sorted(glob.glob(os.path.join(log_dir(), "*.jsonl"))):
        proj = os.path.basename(path)[: -len(".jsonl")]
        if project and proj != project:
            continue
        seen.add(path)
        try:
            stat = os.stat(path)
        except OSError:
            continue
        st = _LOGS.get(path)
        if st is None or st["ino"] != stat.st_ino or stat.st_size < st["off"]:
            st = _LOGS[path] = {"ino": stat.st_ino, "off": 0, "sessions": {}, "finished": [], "events": []}
        if stat.st_size > st["off"]:
            try:
                with open(path, "rb") as f:
                    f.seek(st["off"])
                    for raw in f:
                        if not raw.endswith(b"\n"):
                            break
                        st["off"] += len(raw)
                        try:
                            r = json.loads(raw.decode("utf-8", "replace"))
                            if not isinstance(r.get("ts"), (int, float)):
                                continue
                        except (ValueError, AttributeError):
                            continue
                        fold(st, proj, r)
            except OSError:
                pass
        sessions += st["sessions"].values()
        finished += st["finished"]
        events += st["events"]
    for path in [p for p in _LOGS if p not in seen and (not project)]:
        del _LOGS[path]
    return sessions, finished, events


def registry():
    """Claude Code's own live-session registry: sid (8 chars) -> entry, for processes that are alive.

    Returns None when there is nothing to go on (directory missing or unreadable, no live entry, or an
    isolated test run), so callers never treat "could not tell" as "nothing is running"."""
    d = os.environ.get("CLAUDE_SESSIONS_DIR")
    if not d:
        if os.environ.get("CLAUDE_ACTIVITY_DIR"):
            return None  # a redirected activity dir is a test or a sandbox: do not mix in the real estate
        d = os.path.expanduser("~/.claude/sessions")
    live = {}
    for path in glob.glob(os.path.join(d, "*.json")):
        try:
            with open(path, encoding="utf-8") as f:
                e = json.load(f)
            pid, sid = int(e["pid"]), str(e["sessionId"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if not os.path.exists(f"/proc/{pid}"):
            continue
        live[sid[:8]] = {"pid": pid, "sid": sid, "cwd": str(e.get("cwd") or ""), "name": str(e.get("name") or ""),
                         "kind": str(e.get("kind") or ""), "status": str(e.get("status") or ""),
                         "status_at": (e.get("statusUpdatedAt") or 0) / 1000.0,
                         "started": (e.get("startedAt") or 0) / 1000.0,
                         "tmux": real_tmux(str(e.get("tmux") or "").split(":")[0]),
                         "sock": str(e.get("messagingSocketPath") or "")}
    return live or None


REG_STATE = {"busy": "working", "shell": "working", "waiting": "needs-input", "idle": "idle"}


def merge_registry(sessions, reg, now, project=None):
    """Combine the hook logs with the live registry. Returns new session dicts; never mutates the fold state.

    - a logged session whose process is gone (and has been quiet past the grace period) is over;
    - a logged session the registry says is waiting on a person reads needs-input; one it says went back
      to work after a prompt was answered stops reading needs-input;
    - a live session with no log yet (started before the plugin) still gets a row, from the registry."""
    out, have = [], set()
    for s in sessions:
        s = dict(s)
        e = reg.get(s["sid"])
        if e:
            have.add(s["sid"])
            s.update(live=True, name=e["name"], reg=e["status"], tmux=s["tmux"] or e["tmux"], full_sid=e["sid"])
            if e["status"] == "waiting" and s["state"] != "needs-input":
                s.update(state="needs-input", since=max(s["since"], e["status_at"] or s["since"]))
            elif e["status"] == "busy" and s["state"] == "needs-input" and e["status_at"] > s["since"] + 1:
                s.update(state="working", since=e["status_at"])
            elif e["status"] == "shell" and s["state"] == "idle":
                # the turn has ended but a shell Claude started in the background is still running (a gate,
                # a build): that session is busy for the owner, so it reads working, marked as background
                s.update(state="working", bg=True, since=e["status_at"] or s["since"])
        elif s["state"] != "ended" and now - s["last"] > GONE_GRACE:
            s.update(state="ended", gone=True)
        out.append(s)
    # 0.136.2: a background copy of a session (kind "bg": a fork or a fleet job, same name, no terminal) is not a second robot:
    # while the project has any other live session it folds into it. Taken last, so the order of the registry never matters.
    for sid, e in sorted(reg.items(), key=lambda kv: kv[1].get("kind") in ("bg", "background")):
        if sid in have or any(s["sid"] == sid for s in out):
            continue
        proj = project_of(e["cwd"]) if e["cwd"] else "unknown"
        if project and proj != project:
            continue
        if e.get("kind") in ("bg", "background") and any(o["project"] == proj and o.get("state") != "ended" for o in out):
            continue
        since = e["status_at"] or e["started"] or now
        out.append({"project": proj, "sid": sid, "tmux": e["tmux"], "state": REG_STATE.get(e["status"], "idle"),
                    "tp": None, "since": since, "task": "", "helpers": {}, "last": max(since, now - 60),
                    "spans": [], "work_start": None, "wait_start": None, "wait_what": "", "doing": None,
                    "live": True, "name": e["name"], "reg": e["status"], "full_sid": e["sid"], "src": "registry"})
    return out


def progress_lines():
    """The `progress` tool's per-tmux-session line: {session: {set, kind, eta, step, text}} (fresh ones only)."""
    d = os.environ.get("PROGRESS_DIR") or os.path.expanduser("~/.claude/progress")
    out, now = {}, time.time()
    for path in glob.glob(os.path.join(d, "*.txt")):
        try:
            if now - os.stat(path).st_mtime > 120 * 60:  # written long ago: its line would be dropped below (a line's own time is never later than its write)
                continue
            with open(path, encoding="utf-8", errors="replace") as f:
                t, kind, eta, step, text = f.readline().rstrip("\n").split("|", 4)
            t = float(t)
        except (OSError, ValueError):
            continue
        if now - t > (15 * 60 if kind == "done" else 120 * 60):
            continue
        name = os.path.basename(path)[:-4]
        # a line set from a pane that a web terminal is also showing lands under the viewer's grouped session
        # (webview_<session>_<pid>): it belongs to <session>; the newest line wins
        m = re.match(r"^webview_(.+)_\d+$", name)
        name = m.group(1) if m else name
        if name in out and out[name]["set"] >= t:
            continue
        out[name] = {"set": t, "kind": kind, "eta": float(eta) if eta.strip().isdigit() else None,
                                            "step": step, "text": text[:120]}
    return out


def handoffs():
    """Pending cross-project notes: {project: {n, newest}} (count and newest time only, never the text)."""
    d = os.environ.get("HANDOFF_DIR") or os.path.expanduser("~/projects/_handoff")
    out = {}
    for path in glob.glob(os.path.join(d, "*.md")):
        try:
            n, tail = 0, []
            with open(path, "rb") as f:
                for raw in f:
                    if raw.startswith(b"- ["):
                        n += 1
                        tail = (tail + [raw[:200]])[-3:]
            edges = []
            for raw in tail:  # when, and who from when the line says so; the note itself is never read out
                line = raw.decode("utf-8", "replace")
                try:
                    ts = time.mktime(time.strptime(line[3:19], "%Y-%m-%d %H:%M"))
                except ValueError:
                    continue
                m = HANDOFF_FROM.search(line[20:])
                edges.append({"ts": ts, "frm": (m.group(1) or m.group(2)) if m else ""})
            if n:
                out[os.path.basename(path)[:-3]] = {"n": n, "newest": os.path.getmtime(path), "edges": edges}
        except OSError:
            continue
    return out


def limits():
    """Weekly and 5-hour usage from `usage-weekly-warn --json` (percentages and reset times only).
    BOARD_LIMITS_FILE (tests) names a JSON file of the same shape to read instead."""
    if os.environ.get("BOARD_LIMITS_FILE"):
        with open(os.environ["BOARD_LIMITS_FILE"], encoding="utf-8") as f:
            d = json.load(f)
    else:
        out = subprocess.run(["usage-weekly-warn", "--json"], capture_output=True, text=True, timeout=6)
        d = json.loads(out.stdout)
    return {k: d.get(k) for k in ("sd_pct", "sd_reset", "fh_pct", "fh_reset", "record_age_sec", "verdict")} | {"at": time.time()}


def power():
    """server power state from the snapshot autosleepd publishes world-readable in /run (no sudo needed)."""
    d = os.environ.get("BOARD_POWER_DIR") or "/run/server-autosleep"
    out = {}
    # Holds are one file per owner in holds/<owner> (content: expiry epoch, 0 = none) since 23 Dec 2026; the old single
    # file keepawake is still honoured. Any live hold counts; "until" is the latest expiry, or None if one never expires.
    ends, now = [], time.time()
    paths = [os.path.join(d, "keepawake")]
    try:
        paths += [os.path.join(d, "holds", n) for n in sorted(os.listdir(os.path.join(d, "holds")))]
    except OSError:
        pass
    for hp in paths:
        try:
            with open(hp) as f:
                raw = f.read().strip()
        except OSError:
            continue
        e = float(raw) if raw.isdigit() else 0.0
        if e == 0 or e > now:
            ends.append(e)
    out["hold"] = bool(ends)
    out["until"] = None if (not ends or 0 in ends) else max(ends)
    try:
        with open(os.path.join(d, "status")) as f:
            p = f.read().strip().split("|")
        out.update(verdict=p[0], why=p[1], idle=int(p[2]), suspend_idle=int(p[4]), at=float(p[7]))
    except (OSError, ValueError, IndexError):
        if not out["hold"]:
            return None
    return out


def rows(sessions, now, all_time, tokens=True, extra=None):
    """One row per visible session: the terminal columns plus everything the page draws."""
    extra = extra or {}
    prog, hand = extra.get("progress", {}), extra.get("handoffs", {})
    out = []
    for s in sessions:
        if not all_time and (s["state"] == "ended" or (now - s["last"] > QUIET_HIDE and not s.get("live"))):
            continue
        demo = s.get("demo")
        tp = transcript(s.get("full_sid") or s["sid"], s["tp"]) if tokens and not demo else None
        u = demo or (usage(tp) if tp else {"ctx": 0, "out": 0, "model": "", "b": {}, "c": {}})
        comp, comp_events = compact_info(u, s, now, tp)
        buckets = dict(u.get("b") or {})
        helpers, hrich = [], []
        for aid, h in sorted(s["helpers"].items(), key=lambda kv: kv[1]["start"]):
            age = now - h["start"]
            hp0 = helper_path(tp, aid) if tp and not demo else None
            if hp0 and helper_dead(hp0, now):
                continue  # cut off (usage limit, compaction) before its stop event: not running, whatever the log says
            ht = int(age * 160) % 90000 if demo else (helper_tokens(tp, aid) if tokens else 0)
            helpers.append(f"{short(h['type'])} {dur(age)}" + ("?" if age > HELPER_STALE else "")
                           + (f" {ktok(ht)}" if ht else ""))
            hdo = h.get("doing")
            hu = {}
            if tp:
                hp = helper_path(tp, aid)
                hu = usage(hp) if hp else {}
            hrich.append({"aid": aid, "type": short(h["type"]), "start": h["start"], "tokens": ht,
                          "what": h.get("what", ""), "stale": age > HELPER_STALE, "doing": hdo or hu.get("doing"),
                          "model": DEMO_HMODEL.get(short(h["type"]), "") if demo else hu.get("model", "")})
        if tp:
            buckets = merged_buckets(tp, buckets)
        floor = int((now - KEEP) // BUCKET)
        midnight = time.mktime(time.localtime(now)[:3] + (0, 0, 0, 0, 0, -1))
        ctxs = u.get("c") or {}
        spark = sorted([b * BUCKET, v, ctxs.get(b, 0)] for b, v in buckets.items() if b >= floor)
        spans = [[int(a), int(b), k, short(w) if k == "helper" else w] for a, b, k, w in s["spans"] if b >= now - KEEP][-400:]
        turns = turn_stats(s, now)
        say = say_of(u)
        ask = (say or {}).get("ask") if not demo else ""
        if ask and s["state"] == "idle" and (say["ts"] or 0) >= s["since"] - 30:
            # the turn ended by asking the owner for something: that session waits on him, as much as a permission
            # prompt does
            s = dict(s, state="needs-input", wait_what="asked: " + ask, wait_start=s["since"], asked=True)
        who = (s["sid"] if s["tmux"] in ("", s["project"]) else f"{s['tmux']}·{s['sid'][:4]}")
        base = on_baseline(s["project"]) if not demo else s["project"] not in ("web-shop-storefront", "legacy-bridge")
        dname, renamed = board_names.display(s["tmux"], s["project"])  # the owner's rename, else the tmux session name
        out.append({**s, "label": ("◆ " if base else "· ") + dname, "display": dname, "renamed": renamed,
                    "default_name": board_names.default_name(s["tmux"], s["project"]), "who": who,
                    "for": dur(now - s["since"]), "helper_text": ", ".join(helpers) or "-",
                    "ctx": ktok(u["ctx"]), "out": ktok(u["out"]),
                    "id": f"{s['project']}/{s['sid']}", "baseline": base, "ctx_n": u["ctx"], "out_n": u["out"],
                    "model": u.get("model", ""), "helper_list": hrich, "span_list": spans, "spark": spark,
                    "compact": comp, "compact_events": comp_events, "turns": turns,
                    "ctx_window": demo["window"] if demo else compact_window(s["project"], u.get("model", ""))["n"],
                    "out_today": sum(v for t, v, _c in spark if t + BUCKET > midnight),
                    "progress": prog.get(s["tmux"] or s["project"]), "handoff": hand.get(s["project"]),
                    "doing": bg_doing(tp, s) if s.get("bg") else doing_now(s.get("doing"), u), "bg": bool(s.get("bg")),
                    "say": say, "tflows": u.get("flows") or [],
                    "src": s.get("src", "log"), "live": bool(s.get("live")), "name": s.get("name", ""),
                    "reg": s.get("reg", "")})
    out.sort(key=lambda r: (ORDER.get(r["state"], 9), r["project"], -r["since"]))
    return out


_BGDO = {}   # transcript path -> (size, description found in its last 600 KB)


def bg_doing(tp, s):
    """What a background shell is doing: the description of the newest run_in_background Bash call."""
    what = ""
    try:
        size = os.path.getsize(tp)
        hit = _BGDO.get(tp)
        if hit and hit[0] == size:  # the transcript has not grown: same answer, no 600 KB re-read
            what = hit[1]
            return {"ts": s["since"], "tool": "Bash", "what": "in the background: " + (what or "a shell command"), "open": True}
        with open(tp, "rb") as f:
            f.seek(max(0, size - 600_000))
            for raw in f.read().split(b"\n"):
                if b"run_in_background" not in raw:
                    continue
                try:
                    for b in (json.loads(raw).get("message") or {}).get("content") or []:
                        inp = isinstance(b, dict) and b.get("type") == "tool_use" and b.get("input") or {}
                        if inp.get("run_in_background"):
                            what = str(inp.get("description") or inp.get("command") or "")[:120]
                except ValueError:
                    continue
        if len(_BGDO) > 200:
            _BGDO.clear()
        _BGDO[tp] = (size, what)
    except (OSError, TypeError):
        pass
    return {"ts": s["since"], "tool": "Bash", "what": "in the background: " + (what or "a shell command"), "open": True}


def doing_now(hook, u):
    """The newest tool call, plus `open`: False once the transcript shows its result has come back
    (so a long-running step can be told from a finished one); absent when there is no transcript to ask."""
    d = max((d for d in (hook, u.get("doing")) if d), key=lambda d: d["ts"], default=None)
    if d and "open" in u:
        d = dict(d, open=u["open"] > 0)
    return d


PAGE_KEYS = ("id", "project", "label", "display", "renamed", "default_name", "baseline", "sid", "who", "name", "tmux", "state", "since", "last", "task",
             "ctx_n", "out_n", "out_today", "model", "live", "src", "reg", "work_start", "wait_start", "wait_what",
             "progress", "handoff", "spark", "doing", "say", "compact", "ctx_window", "turns", "bg")


_TURNS = {}   # (project, sid) -> (key, stats, newest work span end); spans only ever grow at the end


def turn_stats(s, now):
    """turn_stats_calc, kept until the session's spans, work start or request change. A wait still running counts
    against a span only if that span ends after the wait began, which a closed span never does: then the kept
    answer stands and nothing is recomputed."""
    spans, ws = s["spans"], s.get("wait_start")
    key = (len(spans), spans[-1] if spans else None, s.get("work_start"), s.get("task"))
    ck = (s["project"], s["sid"])
    hit = _TURNS.get(ck)
    if not hit or hit[0] != key:
        if len(_TURNS) > 600:
            _TURNS.clear()
        hit = _TURNS[ck] = (key, turn_stats_calc(dict(s, wait_start=None), now),
                            max((b for a, b, k, _w in spans if k == "work"), default=0))
    if ws is None or hit[2] <= ws:
        return hit[1]
    return turn_stats_calc(s, now)


def turn_stats_calc(s, now):
    """How long this session's requests take: the last finished one (when it started, how long Claude worked
    on it), the typical (median) time over its recent finished ones, and when the running one started.
    A request is a run of work spans with the same request text (a background helper finishing wakes the same
    request again); the time counted is Claude working, not time spent waiting on the owner or sitting idle."""
    waits = [(a, b) for a, b, k, _w in s["spans"] if k == "wait"]
    if s.get("wait_start") is not None:
        waits.append((s["wait_start"], now))
    def busy(a, b):
        return max(0, (b - a) - sum(max(0, min(b, wb) - max(a, wa)) for wa, wb in waits))
    req = []
    for a, b, k, w in s["spans"]:
        if k != "work":
            continue
        if req and req[-1][2] == w and a - req[-1][1] < 6 * 3600:
            req[-1][1] = b
            req[-1][3] += busy(a, b)
        else:
            req.append([a, b, w, busy(a, b)])
    cur = s.get("work_start")
    if cur is not None and req and req[-1][2] == s.get("task") and cur - req[-1][1] < 6 * 3600:
        cur = req.pop()[0]  # the running request began before its last pause
    done = [r for r in req if r[3] > 0][-30:]
    durs = sorted(r[3] for r in done)
    out = {"n": len(durs)}
    if done:
        out.update(last_start=int(done[-1][0]), last_dur=int(done[-1][3]))
    if len(durs) >= 3:
        out["median"] = int(durs[len(durs) // 2])
    if cur is not None:
        out["now_start"] = int(cur)
    return out


def resolve_to(to, reg, sessions):
    """Who a SendMessage went to, as something safe to show: (label, project id or ""). A peer session is
    addressed by its socket path, which is matched against the live registry and never displayed."""
    to = str(to or "")
    if to.startswith("uds:"):
        for e in (reg or {}).values():
            if e.get("sock") and e["sock"] == to[4:]:
                proj = next((s["project"] for s in sessions if s["sid"] == e["sid"][:8]), "")
                return proj or e["name"] or "another session", proj
        return "another session", ""
    if re.fullmatch(r"[0-9a-f]{12,40}", to):
        return f"helper {to[:8]}", ""  # an agent id: one of its own helpers
    return " ".join(to.split())[:60], ""  # a recipient is a name (often a long project id), not a secret


def chosen(proj, view):
    """Is this project in the page's view? view = {"p": [ids], "g": group}; a group is <g> and <g>--*."""
    g = view.get("g")
    return proj in view.get("p", ()) or bool(g) and (proj == g or proj.startswith(g + "--"))


def clean_line(text, n=170):
    text = TOKENISH.sub("[masked]", " ".join(text.replace("*", "").replace("`", "").split()))
    return text if len(text) <= n else text[: n - 1] + "…"


_EMPH = re.compile(r"(?<![^\s(])([*_])(?=\S)(.+?)(?<=\S)\1(?![^\s.,;:)!?])")


def _secretish(m):
    """A long run is shown only when it is path- or date-shaped: every piece between / - _ + = is a plain
    word (lower, UPPER or Capitalised, 20 letters at most) or a number, as in docs/experiment-register or
    2026-11-17-plan. Anything else that long (mixed letters and digits, mixed case, a UUID) is masked."""
    for piece in re.split(r"[/\-_+=]", m.group(0)):
        if piece and not (piece.isdigit() or (piece.isalpha() and len(piece) <= 20 and (piece.islower() or piece.isupper() or piece.istitle()))):
            return "[masked]"
    return m.group(0)


def status_line(text, n=170):
    """One line of a project's own docs/STATUS.md for its page: Markdown emphasis and code marks dropped
    (_italic_, **bold**, `code`), a glob's asterisk kept, and only key-shaped strings masked (so paths such as
    docs/experiment-register.md are not shown as "[masked].md", and _italic_ loses its underscores)."""
    text = _EMPH.sub(r"\2", text.replace("**", "").replace("`", ""))
    # emphasis that opens on this line and closes on a later one (or the reverse) leaves one mark behind
    text = re.sub(r"(?<=[\w.)!?])_$|(?<=[.)!?])\*$", "", re.sub(r"^[_*](?=\w)", "", text.strip()))
    text = TOKENISH.sub(_secretish, " ".join(text.split()))
    return text if len(text) <= n else text[: n - 1] + "…"


def baseline_gaps(path):
    """What `baseline-check` says is missing, as short lines (None when the tool is not to be found)."""
    tool = shutil.which("baseline-check") or os.path.join(board_control.TEMPLATE_DIR, "tools", "baseline-check")
    if not os.path.exists(tool):
        return None
    out = subprocess.run([tool, path], capture_output=True, text=True, timeout=20,
                         env={**os.environ, "BASELINE_CHECK_SKIP_PLUGIN": "1"}).stdout
    return [clean_line(line.split("✗", 1)[1].split("→")[0], 90) for line in out.splitlines() if "✗" in line][:12]


def project_meta(proj):
    """A project's standing facts for its own page: folder, baseline marker, the head of docs/STATUS.md.
    Slow parts (the baseline gap check) run off the request path; until they land the page says so."""
    def read():
        path = project_path(proj)
        m = {"path": path, "exists": bool(path), "baseline": None, "status": [], "status_at": None}
        if not m["exists"]:
            return m
        try:
            with open(os.path.join(path, ".baseline"), encoding="utf-8") as f:
                mk = json.load(f)
            m["baseline"] = {"version": str(mk.get("version", "?"))[:20], "profile": str(mk.get("profile", ""))[:30],
                             "created": str(mk.get("created", ""))[:20]}
        except (OSError, ValueError, AttributeError):
            pass
        try:
            sp = os.path.join(path, "docs", "STATUS.md")
            with open(sp, encoding="utf-8", errors="replace") as f:
                head = f.read(3000).splitlines()
            m["status"] = [status_line(l.lstrip("#> -")) for l in head if l.strip() and not l.lstrip().startswith("# ")][:3]
            m["status_at"] = os.path.getmtime(sp)
        except OSError:
            pass
        return m
    m = dict(cached(f"meta:{proj}", 60, read) or {"path": "", "exists": False, "baseline": None, "status": [], "status_at": None})
    if not m.get("exists"):
        m["gaps"], m["gaps_known"] = None, False
        return m
    # The gap check is redone as soon as a file it reads changes (a just-migrated project would otherwise show its
    # ".baseline marker" gap for up to five minutes), not only when its five minutes are up.
    sig = gaps_sig(m["path"])
    if _GAPSIG.get(proj) != sig:
        _GAPSIG[proj] = sig
        _CACHE.pop(f"gaps:{proj}", None)
        _CACHE.pop(f"meta:{proj}", None)
        m = dict(cached(f"meta:{proj}", 60, read) or m)
    m["gaps"] = background(f"gaps:{proj}", 300, lambda: baseline_gaps(m["path"]))
    m["gaps_known"] = f"gaps:{proj}" in _CACHE
    return m


_GAPSIG = {}  # project -> mtimes of the files baseline-check reads
_GAP_FILES = (".baseline", "CLAUDE.md", ".claude/settings.json", ".gitattributes", ".gitignore", "tools/check",
              "docs/STATUS.md", "docs/DECISIONS.md", ".git/HEAD")


def gaps_sig(path):
    files = [os.path.join(path, f) for f in _GAP_FILES] + [os.path.join(board_control.TEMPLATE_DIR, "PROJECT_FILES_VERSION")]
    out = []
    for f in files:
        try:
            out.append(os.stat(f).st_mtime_ns)
        except OSError:
            out.append(0)
    return tuple(out)




def demo_shares(now):
    return [
        {"id": "d1", "kind": "question", "project": "my-game--visual", "sid": "65ddffdc", "ts": now - 95, "versions": 1,
         "questions": [{"q": "Which lobby backdrop should ship first?", "options": ["Night market", "Rooftop stage", "Practice room"]}],
         "answered": False, "answer": ""},
        {"id": "d2", "kind": "artifact", "project": "my-game--director", "sid": "63a1cabc", "ts": now - 1800, "versions": 24,
         "url": "https://claude.ai/artifact/demo", "title": "My Game Queue", "desc": "What is queued, in flight and done, with decisions waiting for you"},
        {"id": "d3", "kind": "file", "project": "my-app", "sid": "b7a1c0de", "ts": now - 3600, "versions": 1,
         "title": "lobby-capture.png", "desc": "Lobby music fade: before and after, staging v77", "available": False},
        {"id": "d4", "kind": "file", "project": "card-game", "sid": "f00dbabe", "ts": now - 7200, "versions": 1,
         "title": "Rules draft.md", "desc": "First pass at the scoring rules for you to check", "available": False},
    ]


def shares_for(view, demo, now):
    """'Shared with you' items for this view (all projects on the overview), newest first, no local paths."""
    items = demo_shares(now) if demo else (background("shares", 60, lambda: board_shares.collect(project_of)) or [])
    if view:
        ps, g = set(view.get("p") or []), view.get("g") or ""
        items = [i for i in items if i["project"] in ps or (g and (i["project"] == g or i["project"].startswith(g + "--")))]
    return {"ready": demo or "shares" in _CACHE, "items": board_shares.public(items[:80])}


def background(name, ttl, fn):
    """Like cached(), but never makes the caller wait: returns what is known and refreshes in a thread."""
    hit = _CACHE.get(name)
    if (not hit or time.time() - hit[0] > ttl) and name not in _BUSY:
        _BUSY.add(name)

        def work():
            try:
                val = fn()
            except Exception:
                val = None
            _CACHE[name] = (time.time(), val)
            _BUSY.discard(name)
        threading.Thread(target=work, daemon=True).start()
    return hit[1] if hit else None


def snapshot(project=None, all_time=False, demo=False, now=None, view=None):
    """Everything the page shows, as one JSON-ready dict. The same rows feed the terminal board.
    With a view ({"p": [...], "g": "..."}) it is narrowed to those projects and carries their detail."""
    now = now or time.time()
    view = view if view and (view.get("p") or view.get("g")) else None
    reg = None
    win = compact_window(project)
    if demo:
        sessions, finished, events, extra = demo_data(now)
    else:
        sessions, finished, events = load(project)
        reg = registry()
        if reg is not None:
            sessions = merge_registry(sessions, reg, now, project)
        extra = {"progress": progress_lines(), "handoffs": cached("handoffs", 10, handoffs) or {},
                 "limits": cached("limits", 60, limits), "power": cached("power", 10, power)}
        events = list(events)  # one copy, then appended to in place (never the fold state's own list)
        for line in progress_history():
            if not project or line["project"] == project:
                events.append(line)
        for proj, h in extra["handoffs"].items():
            if project and proj != project:
                continue
            for e in h.get("edges", []):
                if now - e["ts"] < KEEP:
                    events.append({"ts": e["ts"], "project": proj, "sid": "", "kind": "handoff", "frm": e["frm"],
                                   "text": "handoff note" + (f" from {e['frm']}" if e["frm"] else " arrived")
                                           + f" ({h['n']} in its file)"})
    table = rows(sessions, now, all_time, extra=extra)
    events = list(events)
    finished = list(finished)
    g_run, g_past, g_sum = (board_gemini.demo(now) if demo else
                            (board_gemini.running(now), board_gemini.finished(), board_gemini.summary(now)))
    board_gemini.merge(table, events, finished, now, KEEP, project_of, g_run, g_past, only=project)
    for r in table:
        events.extend(r["compact_events"])
    for r in table:  # sessions that predate the hooks still show their messages and helper launches
        if r["src"] == "registry":
            for f in r["tflows"]:
                if now - f["ts"] < KEEP:
                    events.append({"ts": f["ts"], "project": r["project"], "sid": r["sid"], "kind": f["kind"],
                                   "to": f["to"], "label": f["what"],
                                   "text": (f"to {f['to'] or '?'}: {f['what'] or 'message'}" if f["kind"] == "msg"
                                            else f"started {f['what'] or 'a helper'}")})
    groups = {}
    for r in table:
        if "--" in r["project"]:
            groups.setdefault(r["project"].split("--")[0], set()).add(r["project"])
    detail = None
    if view:
        table = [r for r in table if chosen(r["project"], view)]
        events = [e for e in events if chosen(e["project"], view)]
        finished = [f for f in finished if chosen(f["project"], view)]
        tps = {(r["project"], r["sid"]): (transcript(r.get("full_sid") or r["sid"], r["tp"]) if not r.get("demo") else None)
               for r in table}
        runs = []
        for f in sorted(finished, key=lambda f: f["start"])[-80:][::-1]:
            tp = tps.get((f["project"], f["sid"]))
            tok = f["tokens"] if "tokens" in f else int(f["secs"] * 160) % 90000 if demo else finished_tokens(tp, f["aid"])
            runs.append({"project": f["project"], "sid": f["sid"], "type": short(f["type"]), "aid": f["aid"],
                         "start": int(f["start"]), "secs": int(f["secs"]), "tokens": tok})
        names = sorted(set(view.get("p", ())) | {r["project"] for r in table})
        detail = {"runs": runs, "projects": {p: (demo_meta(p) if demo else project_meta(p)) for p in names[:24]}}
    shown = {r["project"] for r in table}
    feed = sorted((e for e in events if now - e["ts"] < KEEP and (e["kind"] != "handoff" or e["project"] in shown)),
                  key=lambda e: e["ts"])[-(150 if view else 60):]
    for i, e in enumerate(feed):
        if e["kind"] == "msg":  # name the recipient safely; the stored address may be a socket path
            who, to_proj = resolve_to(e.get("to"), reg, table)
            e = feed[i] = {**e, "to": who, "to_project": to_proj,
                           "text": f"to {who or '?'}: {e.get('label') or 'message'}" + ("" if e.get("ok", 1) else " (failed)")}
        e.setdefault("id", f"{e['ts']}:{e['project']}:{e['kind']}:{e.get('aid', '')}:{e.get('label', '')[:12]}")
    return {
        "now": now, "demo": bool(demo), "project": project or "", "tz": "Europe/London", "ver": board_version(),
        "pending": board_pending.get() if (not demo or os.environ.get("BOARD_PENDING_FAKE")) else board_pending.empty(), "view": view, "detail": detail, "groups": {g: len(v) for g, v in sorted(groups.items()) if len(v) > 1},
        "kpi": {"needs": sum(r["state"] == "needs-input" for r in table),
                "working": sum(r["state"] == "working" for r in table),
                "idle": sum(r["state"] == "idle" for r in table),
                "helpers": sum(len(r["helper_list"]) for r in table),
                "out_today": sum(r["out_today"] for r in table)},
        "sessions": [{**{k: r.get(k) for k in PAGE_KEYS}, "helpers": r["helper_list"], "spans": r["span_list"]}
                     for r in table],
        "events": feed[::-1],
        "limits": extra.get("limits"), "power": extra.get("power"), "gemini": g_sum,
        "shares": shares_for(view, demo, now),
        "thresholds": {"ctx_amber": min(CTX_AMBER, ctx_red(500000 if demo else win["n"])), "ctx_red": ctx_red(500000 if demo else win["n"]), "helper_stale": HELPER_STALE, "state_fresh": STATE_FRESH,
                       "ctx_window": 500000 if demo else win["n"], "ctx_window_src": "demo data" if demo else win["src"]},
        "_rows": table, "_finished": finished,
    }


def finished_tokens(tp, aid):
    key = (tp, aid)
    if key not in _DONE_TOK:
        if len(_DONE_TOK) > 2000:
            _DONE_TOK.clear()
        _DONE_TOK[key] = helper_tokens(tp, aid)
    return _DONE_TOK[key]


def demo_meta(proj):
    base = proj not in ("web-shop-storefront", "legacy-bridge")
    return {"path": f"~/projects/{proj.replace('--', '/')}", "exists": True, "gaps_known": True,
            "baseline": {"version": "0.6.0", "profile": "game" if "game" in proj else "python",
                         "created": "2026-11-15"} if base else None,
            "gaps": [] if base else ["docs/DECISIONS.md", "tools/check gate", ".baseline marker"],
            "status": ["Phase: release candidate. Fast gate green; full check runs before publish.",
                       "Next: publish, read back the build stamp, keep the previous build for rollback."],
            "status_at": time.time() - 5400}


def progress_history():
    """Recent lines of the progress tool's history log, as feed events (it already holds only status text)."""
    def read():
        d = os.environ.get("PROGRESS_DIR") or os.path.expanduser("~/.claude/progress")
        out = []
        try:
            with open(os.path.join(d, "history.log"), encoding="utf-8", errors="replace") as f:
                lines = f.readlines()[-40:]
        except OSError:
            return out
        for line in lines:
            try:
                day, clock, sess, kind, text = line.rstrip("\n").split(" ", 4)
                ts = time.mktime(time.strptime(f"{day} {clock}", "%Y-%m-%d %H:%M"))
            except ValueError:
                continue
            sess = re.sub(r"^webview_(.+)_\d+$", r"\1", sess)  # set from a pane a web terminal also shows
            out.append({"ts": ts, "project": sess, "sid": "", "kind": "done" if kind == "[done]" else "progress",
                        "text": text[:140]})
        return out
    return cached("progress_history", 15, read) or []


# ---------------------------------------------------------------------------------------------- demo
DEMO = [  # project, sid, cycle seconds, chance a cycle has work, model, base context
    ("my-app", "b7a1c0de", 540, 0.80, "claude-opus-5-5", 86000),
    ("my-game--integrator", "4e6dd144", 660, 0.85, "claude-opus-5-5", 176000),
    ("my-game--visual", "65ddffdc", 480, 0.70, "claude-sonnet-5", 58000),
    ("my-game--director", "63a1cabc", 900, 0.35, "claude-sonnet-5", 31000),
    ("card-game", "f00dbabe", 600, 1.0, "claude-fable-5-2", 322000),
    ("web-shop-storefront", "0ddba11c", 780, 1.0, "claude-opus-5-5", 214000),
    ("legacy-bridge", "c1a0b21d", 1200, 0.15, "claude-haiku-5-5", 12000),
]
DEMO_TASKS = ["Add the daily-reward streak and its save migration", "Why does the stage light flicker on respawn?",
              "Review the diff before release", "Tidy the dashboard cards for the phone", "Port the score screen to the new layout",
              "Find where the idle timer is reset", "Write the release note and bump the version",
              "Make the lobby music fade between zones", "Check the automation that turns the porch light off"]
DEMO_TYPES = ["baseline:implementer", "baseline:explorer", "baseline:reviewer", "baseline:verifier", "general-purpose"]


STORY = 48  # seconds per turn of the scripted relay: director -> integrator -> helpers -> result -> report
DEMO_STORY = [
    {"who": "director", "at": 0, "ev": "UserPromptSubmit", "what": "Ship the daily-reward streak today"},
    {"who": "director", "at": 2, "ev": "Tool", "tool": "Read", "what": "STATUS.md"},
    {"who": "director", "at": 3.5, "ev": "Tool", "tool": "Skill", "what": "plan"},
    {"who": "director", "at": 5, "ev": "Msg", "to": "my-game--integrator", "what": "Ship TASK-412: daily-reward streak", "ok": 1},
    {"who": "director", "at": 7, "ev": "Stop"},
    {"who": "integrator", "at": 6.5, "ev": "UserPromptSubmit", "sys": 1, "what": "cross-session-message"},
    {"who": "integrator", "at": 7.5, "ev": "Tool", "tool": "Read", "what": "DECISIONS.md"},
    {"who": "integrator", "at": 10, "ev": "SubagentStart", "h": "a", "atype": "baseline:implementer", "what": "Build RewardStreak and its save migration"},
    {"who": "integrator", "at": 12, "ev": "Tool", "h": "a", "tool": "Edit", "what": "RewardStreak.luau"},
    {"who": "integrator", "at": 13, "ev": "SubagentStart", "h": "b", "atype": "baseline:verifier", "what": "Run the fast gate on the branch"},
    {"who": "integrator", "at": 15, "ev": "Tool", "h": "b", "tool": "Bash", "what": "Run the fast gate"},
    {"who": "integrator", "at": 16, "ev": "Tool", "tool": "Bash", "what": "Check the build stamp"},
    {"who": "integrator", "at": 18, "ev": "Tool", "h": "a", "tool": "Edit", "what": "SaveMigration.luau"},
    {"who": "integrator", "at": 24, "ev": "SubagentStop", "h": "a", "atype": "baseline:implementer"},
    {"who": "integrator", "at": 24.2, "ev": "AgentDone", "atype": "baseline:implementer", "what": "RewardStreak built, 2 files changed", "ok": 1},
    {"who": "integrator", "at": 29, "ev": "SubagentStop", "h": "b", "atype": "baseline:verifier"},
    {"who": "integrator", "at": 29.2, "ev": "AgentDone", "atype": "baseline:verifier", "what": "fast gate green, 212 checks", "ok": 1},
    {"who": "integrator", "at": 31, "ev": "Tool", "tool": "Bash", "what": "Merge to master and publish"},
    {"who": "integrator", "at": 34, "ev": "Msg", "to": "my-game--director", "what": "TASK-412 merged, gate green, published", "ok": 1},
    {"who": "integrator", "at": 39, "ev": "Stop"},
    {"who": "director", "at": 34.5, "ev": "UserPromptSubmit", "sys": 1, "what": "cross-session-message"},
    {"who": "director", "at": 36, "ev": "Tool", "tool": "Edit", "what": "DECISIONS.md"},
    {"who": "director", "at": 38.5, "ev": "Stop"},
]
DEMO_SAY = {
    "director": [(7, "The reward streak is today's priority. Sending it to the integrator with the acceptance checks."),
                 (34, "Waiting for the integrator's report before choosing the next item."),
                 (99, "Published and read back. Logging the decision, then picking the next item.")],
    "integrator": [(7, "Published. The build stamp read back matches."),
                   (10, "Reading the decision log, then splitting this into a build helper and a verify helper."),
                   (30, "Two helpers running: the implementer on the streak, the verifier on the fast gate."),
                   (99, "Both helpers are back green. Merging, publishing, then reporting to the director.")],
}
DEMO_DOING = {"Bash": ["Run the fast gate", "Check git status", "Build the place file"], "Edit": ["LobbyMusic.luau", "board", "ScoreScreen.dart"],
              "Read": ["STATUS.md", "DECISIONS.md"], "Grep": [""], "Skill": ["debug", "plan"]}
DEMO_SAYS = ["The fade works between two zones; checking the third, where the tracks overlap.",
             "Found it: the timer is reset in two places. Removing the older one and adding a test.",
             "The diff is small and the gate is green. Writing the release note next.",
             "Two cards overflow on a narrow phone. Tightening the grid, then re-checking."]


def demo_data(now):
    """Synthetic but plausible activity, generated as hook records and run through the same fold as real
    logs. Deterministic per time slot, so a watching page sees helpers start and finish as time passes."""
    sessions, finished, events = [], [], []
    story_from = (now - 1800) // STORY * STORY
    for proj, sid, cycle, p_work, model, base_ctx in DEMO:
        st = {"sessions": {}, "finished": [], "events": []}
        recs = [{"ts": now - KEEP - 60, "ev": "SessionStart", "sid": sid, "tmux": proj, "what": "resume"}]
        scripted = proj in ("my-game--director", "my-game--integrator")
        if scripted:  # the last half hour of these two is the scripted relay, so the flow is always on show
            k = int(story_from // STORY)
            while k * STORY <= now:
                recs += [dict(r, ts=k * STORY + r["at"], sid=sid, tmux=proj,
                              **({"aid": f"s{k % 100000}{r['h']}"} if r.get("h") else {}))
                         for r in DEMO_STORY if r["who"] == proj.split("--")[1]]
                k += 1
        for k in range(int((now - KEEP) // cycle), int(now // cycle) + 1):
            if scripted and (k + 1) * cycle > story_from - 60:
                continue
            rng = random.Random(f"{proj}:{k}")
            t0 = k * cycle
            if rng.random() > p_work:
                continue
            ask = t0 + rng.uniform(5, 40)
            recs.append({"ts": ask, "ev": "UserPromptSubmit", "sid": sid, "tmux": proj, "what": rng.choice(DEMO_TASKS)})
            end = ask + rng.uniform(0.25, 0.7) * cycle
            for i in range(rng.choice([0, 1, 1, 2, 2, 3])):
                a = ask + rng.uniform(8, 70)
                b = min(a + rng.uniform(0.2, 0.65) * cycle, t0 + cycle - 30)
                aid = f"h{k % 1000:03d}{i}"
                atype = rng.choice(DEMO_TYPES)
                recs.append({"ts": a, "ev": "SubagentStart", "sid": sid, "tmux": proj, "aid": aid, "atype": atype})
                recs.append({"ts": b, "ev": "SubagentStop", "sid": sid, "tmux": proj, "aid": aid, "atype": atype})
                bad = rng.random() < 0.3
                recs.append({"ts": b + 0.5, "ev": "AgentDone", "sid": sid, "tmux": proj, "atype": atype, "ok": 0 if bad else 1,
                             "what": "stopped: 3 of 41 tests fail" if bad else "done, summary attached"})
                recs.append({"ts": b + 1, "ev": "UserPromptSubmit", "sid": sid, "tmux": proj, "sys": 1, "what": "task-notification"})
                end = max(end, b + rng.uniform(10, 25))
            end = min(end, t0 + cycle - 4)
            if proj == "card-game":  # the long step: one tool call that runs for most of the cycle
                end = t0 + cycle - 20
            if proj == "web-shop-storefront":
                wait = ask + (end - ask) * 0.35
                recs.append({"ts": wait, "ev": "Notification", "sid": sid, "tmux": proj, "ntype": "permission_prompt",
                             "what": "Claude needs your permission to use Bash"})
                end = max(end, t0 + cycle * 0.93)
            elif rng.random() < (0.5 if proj == "my-game--visual" else 0.05):  # a question, not a permission
                wait = ask + (end - ask) * 0.4
                recs.append({"ts": wait, "ev": "Notification", "sid": sid, "tmux": proj, "ntype": "elicitation_dialog",
                             "what": "Claude has a question: which track plays in the lobby?"})
                end = max(end, t0 + cycle * 0.8)
            recs.append({"ts": end, "ev": "Stop", "sid": sid, "tmux": proj})
        for r in sorted(recs, key=lambda r: r["ts"]):
            if r["ts"] <= now:
                fold(st, proj, {k: v for k, v in r.items() if k not in ("who", "at", "h")})
        s = dict(st["sessions"][(proj, sid)])
        buckets = {}
        spans = list(s["spans"]) + ([(s["work_start"], now, "work", "")] if s["work_start"] is not None else [])
        for a, b, kind, _ in spans:
            if kind != "work":
                continue
            for bk in range(int(a // BUCKET), int(b // BUCKET) + 1):
                over = min(b, (bk + 1) * BUCKET) - max(a, bk * BUCKET)
                rate = 14 + random.Random(f"{proj}:b{bk}").random() * 38
                buckets[bk] = buckets.get(bk, 0) + int(max(0, over) * rate)
        saw = lambda t: int(base_ctx + (t % 9000) / 9000 * 52000)  # grows, then a compaction drops it
        pick = random.Random(f"{proj}:{int(now // 7)}")
        doing = s.get("doing") if scripted else {"ts": now - 2, "tool": (tool := pick.choice(list(DEMO_DOING))),
                                                 "what": pick.choice(DEMO_DOING[tool])}
        if proj == "card-game" and s["work_start"] is not None:
            doing = {"ts": s["work_start"] + 6, "tool": "Bash", "what": "Run the full test suite"}
        phase = now % STORY
        say = (next(t for a, t in DEMO_SAY[proj.split("--")[1]] if phase < a) if scripted
               else random.Random(f"{proj}:{int(now // 40)}").choice(DEMO_SAYS))
        drop = now - now % 9000  # where the sawtooth last fell: that was a compaction
        compacts = {  # the bands, a third compaction, a summary that was saved and one with no state file before it
            "card-game": [{"ts": drop - 9000 * k, "trigger": "auto", "pre": 471000 + 2400 * k, "post": 21000,
                                   "saved": True} for k in (2, 1, 0)],
            "my-game--integrator": [{"ts": drop, "trigger": "manual", "pre": 228000, "post": 17000, "saved": True}],
            "web-shop-storefront": [{"ts": drop - 9000, "trigger": "auto", "pre": 468000, "post": 24000, "saved": True},
                               {"ts": drop, "trigger": "idle", "pre": 266000, "post": 23000, "nostate": True}],
            "legacy-bridge": [{"ts": now - now % 60 - 4, "trigger": "auto", "pre": 244000, "post": 12000, "saved": True}],
        }.get(proj, [])
        s["demo"] = {"ctx": saw(now), "out": sum(buckets.values()), "model": model, "b": buckets,
                     "c": {bk: saw(bk * BUCKET) for bk in buckets}, "doing": doing, "say": {"ts": now - 5, "text": say},
                     "compacts": compacts, "ncompact": len(compacts), "window": 250000 if "haiku" in model else 500000}
        s.update(live=True, name=proj.replace("--", " ").replace("-", " ").title())
        sessions.append(s)
        finished += st["finished"]
        events += st["events"]
    extra = {
        "progress": {"my-game--integrator": {"set": now - 240, "kind": "run", "eta": now + 1080, "step": "3/5",
                                                  "text": "verify-offline on the release candidate"},
                     "my-app": {"set": now - 95, "kind": "run", "eta": now + 420, "step": "2/4",
                                         "text": "./dev all, then publish"}},
        "handoffs": {"my-game--visual": {"n": 2, "newest": now - now % 1800 - 240},
                     "card-game": {"n": 1, "newest": now - now % 1800 - 4000}},
        "limits": {"sd_pct": 43, "sd_reset": now + 4.7 * 86400, "fh_pct": 59, "fh_reset": now + 3400,
                   "record_age_sec": 2, "verdict": "ok", "at": now},
        "power": {"hold": True, "until": now + 3 * 3600 + 51 * 60, "verdict": "BUSY", "why": "keepawake", "idle": 60},
    }
    k = int(story_from // STORY)
    while k * STORY + 37 <= now:  # the integrator's handoff to the visual lane, once per relay
        events.append({"ts": k * STORY + 37, "project": "my-game--visual", "sid": "", "kind": "handoff",
                       "frm": "my-game--integrator", "text": "handoff note from my-game--integrator (2 in its file)"})
        k += 1
    return sessions, finished, events, extra


# ------------------------------------------------------------------------------------------ terminal


_VER = {"at": 0, "v": ""}


def board_version():
    """'v1.2.3·264e7f0' from the claude-control repo this board runs from: its VERSION file (cached for a minute)."""
    if time.time() - _VER["at"] > 60:
        repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
        try:
            v = open(os.path.join(repo, "VERSION")).read().strip()
        except OSError:
            v = "?"
        sha = subprocess.run(["git", "-C", repo, "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
        dirty = subprocess.run(["git", "-C", repo, "status", "--porcelain", "--untracked-files=no"], capture_output=True, text=True).stdout.strip()
        _VER.update(at=time.time(), v=f"v{v}" + (f"·{sha}" if sha else "") + ("+" if dirty else ""))
    return _VER["v"]
