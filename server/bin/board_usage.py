"""board_usage: usage limits in depth (0.37.0). The 5-hour and weekly rings on the board open a detail sheet, the
installed app shows the 5-hour reading on its taskbar badge, title and icon, and a small Windows tray app (server/tray/)
keeps the same reading in the notification area while the board is closed or minimised.

Idea taken from SlavomirDurej/claude-usage-widget (an Electron tray widget that logs in to claude.ai and polls its
usage API): session and weekly rings, threshold colours, a usage-history chart, tray icons that show the live
percentage, desktop alerts at a warn and a danger level. Here nothing logs in anywhere: the readings are the ones
Claude Code itself reports to every status line (claude-statusline's cache, read through `usage-weekly-warn --json`),
and everything else the sheet shows is derived on the server.

  GET /api/usage[?detail=1][&demo=1] -> JSON, owner only (board_control.allowed; anyone else gets 403):
        fh, sd: {pct, reset, start, span, rate_h (%/hour, least squares over the recent samples), eta (when 100% is
                 reached at that rate, or null), at_reset (the projected % at the reset when it is not), hist}
        age, stale, sessions {needs, working, idle, total}, needs [first few], busiest (context), tray {version, sha256},
        plan (0.102.0: 'Max 5x', 'Pro' ... from the local `claude auth status`, or null; see docs/board.md)
        detail=1 adds: ctx (every session's context against its window) and tokens (output tokens per project and
        per model in the 5-hour window and the last 24 h, and per 5 minutes for the chart), from the transcripts
  GET /api/usage/tray.ps1    -> the tray app, with this board's address written in (owner only)
  GET /api/usage/install.ps1 -> 410 since 0.54.0: the PowerShell tray is no longer offered for install (Claude Control
                                for Windows has the tray built in); a tray already installed still updates from tray.ps1

Samples: a thread records each new reading (at most one unchanged row per 10 minutes, timed by the reading's own
age, so a stale cache adds nothing) to ~/.local/state/claude-board/usage-samples.jsonl (BOARD_USAGE_SAMPLES to
test), trimmed to 8 days. That file is what the history chart and the burn rate are made from.

Visitors see exactly what they saw before: the rings in the page snapshot. The sheet, the badge and the tray read
the owner-only endpoint. Standard library only."""
import glob
import hashlib
import json
import os
import re
import threading
import time
import datetime

import shutil
import subprocess

import board_control
import board_http
import board_end

TRAY_VERSION = "1.0.0"   # raise with any change to server/tray/*.ps1: an installed tray updates itself to it
FH_SPAN, SD_SPAN = 5 * 3600, 7 * 86400
KEEP = 8 * 86400          # samples kept
SAME = 600                # an unchanged reading is written at most once per this many seconds
BUCKET = 300              # token buckets, as the board's own
SCAN_KEEP = 24 * 3600     # how far back the token scan looks
SCAN_EVERY = 30           # seconds between transcript scans
TRAY_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "tray")


# ------------------------------------------------------------------------------------------------ samples
def samples_path():
    return os.environ.get("BOARD_USAGE_SAMPLES") or os.path.expanduser("~/.local/state/claude-board/usage-samples.jsonl")


_LOCK = threading.Lock()
_LAST = {"path": None, "row": None, "added": 0}


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _tail(path):
    """The newest row in the file (read once per path; kept in memory after that)."""
    if _LAST["path"] != path:
        _LAST.update(path=path, row=None, added=0)
        rows = load(0, path)
        _LAST["row"] = rows[-1] if rows else None
    return _LAST["row"]


def record(lim, now=None):
    """Append one reading when it is new. True when a row was written."""
    now = now or time.time()
    if not isinstance(lim, dict) or (_num(lim.get("fh_pct")) is None and _num(lim.get("sd_pct")) is None):
        return False
    t = (_num(lim.get("at")) or now) - (_num(lim.get("record_age_sec")) or 0)  # when the reading was taken
    row = {"t": round(t), "fh": _num(lim.get("fh_pct")), "fhr": _num(lim.get("fh_reset")),
           "sd": _num(lim.get("sd_pct")), "sdr": _num(lim.get("sd_reset"))}
    path = samples_path()
    with _LOCK:
        last = _tail(path)
        if last and row["t"] <= last["t"]:
            return False
        key = lambda r: (r.get("fh"), r.get("sd"), round((r.get("fhr") or 0) / 600), round((r.get("sdr") or 0) / 600))
        if last and key(last) == key(row) and row["t"] - last["t"] < SAME:
            return False
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
        except OSError:
            return False
        _LAST["row"] = row
        _LAST["added"] += 1
        if _LAST["added"] >= 400:
            _LAST["added"] = 0
            _trim(path, now)
    return True


def _trim(path, now):
    rows = [r for r in load(now - KEEP, path)]
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.writelines(json.dumps(r) + "\n" for r in rows)
        os.replace(tmp, path)
    except OSError:
        pass


def load(since, path=None):
    out = []
    try:
        with open(path or samples_path(), encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if isinstance(r, dict) and _num(r.get("t")) is not None and r["t"] >= since:
                    out.append(r)
    except OSError:
        pass
    out.sort(key=lambda r: r["t"])
    return out


class Sampler(threading.Thread):
    """Reads the limits every minute (through the board's own 60-second cache) and records what is new."""

    def __init__(self, limits, every=60):
        super().__init__(daemon=True, name="usage-sampler")
        self.limits, self.every = limits, every

    def run(self):
        while True:
            try:
                record(self.limits())
            except Exception:
                pass
            time.sleep(self.every)


# ------------------------------------------------------------------------------------------------ the windows
def _slope(pts):
    """Least-squares slope of [(t, pct)], in % per hour."""
    n = len(pts)
    mt = sum(p[0] for p in pts) / n
    mp = sum(p[1] for p in pts) / n
    den = sum((p[0] - mt) ** 2 for p in pts)
    return sum((p[0] - mt) * (p[1] - mp) for p in pts) / den * 3600 if den else 0.0


def window(rows, pct, reset, span, now, lookback, min_span):
    """One limit window: where it stands, how fast it is moving, and where that leads."""
    pct, reset = _num(pct), _num(reset)
    if pct is None:
        return None
    start = reset - span if reset else None
    pk, rk = ("fh", "fhr") if span == FH_SPAN else ("sd", "sdr")
    same = [r for r in rows if _num(r.get(pk)) is not None and reset and _num(r.get(rk)) and abs(r[rk] - reset) < 900]
    hist = [[int(r["t"]), r[pk]] for r in same]
    # a banked reset (claude.ai, the owner 18 Nov) lowers the % inside the same window: the rate is taken from after the
    # last drop only, or a slope across 98 -> 67 reads as "not moving" for hours
    cut = 0
    for a, b in zip(same, same[1:]):
        if b[pk] < a[pk] - 1:
            cut = b["t"]
    recent = [(r["t"], r[pk]) for r in same if r["t"] >= max(now - lookback, cut)]
    rate = None
    if len(recent) >= 2 and recent[-1][0] - recent[0][0] >= min_span:
        rate = max(0.0, _slope(recent))
    elif start is not None and now - start >= min_span:
        rate = max(0.0, pct / ((now - start) / 3600))  # too few samples yet: the window's average so far
    eta = at_reset = None
    if rate and rate > 0 and pct < 100:
        eta = now + (100 - pct) / rate * 3600
        if reset and eta >= reset:
            at_reset, eta = min(100.0, pct + rate * (reset - now) / 3600), None
    elif rate == 0 and reset:
        at_reset = pct
    return {"pct": pct, "reset": reset, "start": start, "span": span, "rate_h": None if rate is None else round(rate, 3),
            "eta": eta, "at_reset": None if at_reset is None else round(at_reset, 1), "hist": hist,
            "rate_from": "samples" if len(recent) >= 2 and recent[-1][0] - recent[0][0] >= min_span else "average"}


# ------------------------------------------------------------------------------------------------ token scan
_TS = re.compile(rb'"timestamp"\s*:\s*"([^"]{10,40})"')
_CWD = re.compile(rb'"cwd"\s*:\s*"((?:[^"\\]|\\.){1,400})"')
_FILES = {}
_SCAN = {"at": 0, "lock": threading.Lock()}


def _epoch(stamp):
    try:
        return datetime.datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
    except (ValueError, AttributeError, TypeError):
        return 0.0


def _ts_after(f, off):
    """The timestamp of the first whole line that starts after byte `off` (a few lines are tried)."""
    f.seek(off)
    if off:
        f.readline()
    for _ in range(6):
        raw = f.readline()
        if not raw:
            return None
        m = _TS.search(raw)
        if m:
            return _epoch(m.group(1).decode("ascii", "replace"))
    return None


def _start(f, size, since):
    """Where in a transcript the lines from `since` on begin (bisected on the timestamps; never reads it all)."""
    lo, hi = 0, size
    while hi - lo > 262144:
        mid = (lo + hi) // 2
        ts = _ts_after(f, mid)
        if ts is None or ts >= since:  # no timestamp found: read from here rather than risk skipping lines
            hi = mid
        else:
            lo = mid
    f.seek(lo)
    if lo:
        f.readline()
    return f.tell()


def _scan_file(path, since, project_of):
    st = _FILES.get(path)
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            if st is None or size < st["off"]:
                st = _FILES[path] = {"off": _start(f, size, since), "proj": "", "last": "", "b": {}}
            if size == st["off"]:
                return st
            f.seek(st["off"])
            for raw in f:
                if not raw.endswith(b"\n"):
                    break
                st["off"] += len(raw)
                if not st["proj"] and b'"cwd"' in raw:
                    m = _CWD.search(raw)
                    if m:
                        try:
                            st["proj"] = project_of(json.loads(b'"' + m.group(1) + b'"'))
                        except ValueError:
                            pass
                if b'"output_tokens"' not in raw:
                    continue
                try:
                    rec = json.loads(raw)
                    msg = rec.get("message") or {}
                    us = msg.get("usage") or {}
                except (ValueError, AttributeError):
                    continue
                if not isinstance(us, dict) or msg.get("id") == st["last"]:
                    continue
                st["last"] = msg.get("id") or ""
                model = msg.get("model") if isinstance(msg.get("model"), str) else ""
                if not model or model.startswith("<"):
                    continue
                ts = _epoch(rec.get("timestamp"))
                if ts < since:
                    continue
                key = (int(ts // BUCKET), model)
                st["b"][key] = st["b"].get(key, 0) + int(us.get("output_tokens") or 0)
    except OSError:
        pass
    return st


def family(model):
    m = (model or "").lower()
    for name in ("fable", "opus", "sonnet", "haiku"):
        if name in m:
            ver = re.search(name + r"-(\d+)(?:-(\d))?", m)
            return name.capitalize() + (f" {ver.group(1)}" + (f".{ver.group(2)}" if ver.group(2) else "") if ver else "")
    return model or "other"


def scan(project_of, now=None):
    """Output tokens per (5-minute bucket, model, project) over the last day, from every transcript that changed."""
    now = now or time.time()
    since = now - SCAN_KEEP
    with _SCAN["lock"]:
        if now - _SCAN["at"] >= SCAN_EVERY:
            _SCAN["at"] = now
            root = os.path.expanduser("~/.claude/projects")
            paths = glob.glob(os.path.join(root, "*", "*.jsonl")) + glob.glob(os.path.join(root, "*", "*", "subagents", "*.jsonl"))
            for p in paths:
                try:
                    if os.path.getmtime(p) < since:
                        continue
                except OSError:
                    continue
                _scan_file(p, since, project_of)
            floor = int(since // BUCKET)
            for p in list(_FILES):
                st = _FILES[p]
                st["b"] = {k: v for k, v in st["b"].items() if k[0] >= floor}
                if not st["b"] and not os.path.exists(p):
                    del _FILES[p]
        out = {}
        for st in _FILES.values():
            proj = st["proj"] or "unknown"
            for (b, model), v in st["b"].items():
                k = (b, model, proj)
                out[k] = out.get(k, 0) + v
        return out


def shares(buckets, since):
    by_p, by_m, total = {}, {}, 0
    for (b, model, proj), v in buckets.items():
        if b * BUCKET + BUCKET <= since or not v:
            continue
        by_p[proj] = by_p.get(proj, 0) + v
        fam = family(model)
        by_m[fam] = by_m.get(fam, 0) + v
        total += v
    rank = lambda d: [{"name": k, "out": v, "share": round(v / total, 4) if total else 0}
                      for k, v in sorted(d.items(), key=lambda kv: -kv[1])]
    return {"total": total, "projects": rank(by_p)[:12], "models": rank(by_m), "nprojects": len(by_p)}


def series(buckets, since):
    per = {}
    for (b, _m, _p), v in buckets.items():
        if b * BUCKET >= since:
            per[b] = per.get(b, 0) + v
    return [[b * BUCKET, v] for b, v in sorted(per.items())]


# ------------------------------------------------------------------------------------------------ the payload
_HDR = re.compile(r"^\s*(Bash command|Bash|Edit file|Edit|Create file|Write file|Write|Update file|Update|Read file|Read|Delete file|Fetch|Web Fetch|Task|Run command)\s*$", re.I)
_ASK = re.compile(r"Do you want|Would you like|\u276f\s*1\.|^\s*1\.\s*Yes", re.I)
_SECRET = re.compile(r"(\b[A-Za-z0-9_]*(?:KEY|TOKEN|PASSWORD|PASSWD|SECRET)[A-Za-z0-9_]*\s*[=:]\s*)(?:\"[^\"]*\"|'[^']*'|\S+)", re.I)
_BEARER = re.compile(r"(Bearer\s+)\S+", re.I)


_RULE = re.compile(r"^\s*[\u254c\u254d\u2504\u2505\u2508\u2509]{8,}\s*$")
_QUESTION = re.compile(r"Do you want|Would you like", re.I)
_NOT_CMD = re.compile(r"^(Tip:|Esc to|Enter to|Tab to|Do you want|Would you like|\u276f|\d+\.\s)", re.I)


def _clean(t):
    t = _BEARER.sub(r"\1***", _SECRET.sub(r"\1***", t))
    return t if len(t) <= 200 else t[:199].rstrip() + "\u2026"   # a cut command ends in an ellipsis: the car refuses it


def permission_command(lines):
    """The command (or file) of the permission dialog showing in a pane's text, one line, secrets redacted, <=200
    chars. By structure: the text between the two dashed rules above the question is the command; failing that the
    lines under a tool header (Bash command / Edit file ...), never a hint, option or footer. None when unsure.
    Read-only: the caller captured the text."""
    plain = [board_end.plain(l).replace("\u00a0", " ").rstrip() for l in (lines or [])][-60:]
    q = next((i for i in range(len(plain) - 1, -1, -1) if _QUESTION.search(plain[i])), None)
    if q is not None:
        rules = [i for i in range(q) if _RULE.match(plain[i])]
        if len(rules) >= 3 and rules[-2] - rules[-3] <= 30:
            return None   # a third dashed rule close above: the "command" may contain one, so the parse cannot be trusted
        if len(rules) >= 2:
            body = [l.strip(" \u2502|") for l in plain[rules[-2] + 1:rules[-1]]]
            body = [l for l in body if l]
            if body and not any(_NOT_CMD.match(l) for l in body):
                return _clean(" \u21b5 ".join(body))   # a multi-line command shows the line break mark
            return None
    for i in range(len(plain) - 1, -1, -1):
        if not _HDR.match(plain[i]):
            continue
        if not any(_ASK.search(l) for l in plain[i + 1:i + 14]):
            continue
        if any(_RULE.match(l) for l in plain[i + 1:i + 14]):
            return None   # a dashed line inside the dialog text: do not guess which part is the command
        rest = [l.strip(" \u2502|") for l in plain[i + 1:i + 8]]
        for k, t in enumerate(rest):
            if _ASK.search(t):
                break
            if t and _NOT_CMD.match(t):
                return None
            if t:
                nxt = next((m for m in rest[k + 1:] if m), "")
                if _RULE.match(nxt) or re.match(r"^[\u254c\u2500]{4,}", nxt):
                    nxt = ""
                return _clean(t + (" \u21b5 " + nxt if nxt and not _ASK.search(nxt) else ""))
        return None
    return None


def pane_command(tmux_name):
    """permission_command of a session's own pane (capture-pane only, never keys); None on any failure."""
    if not tmux_name or not board_control.SESSION_RE.match(str(tmux_name)):
        return None
    try:
        r = board_end.tmux("capture-pane", "-p", "-J", "-t", f"={tmux_name}:")
    except Exception:
        return None
    return None if r.returncode else permission_command(r.stdout.rstrip("\n").split("\n"))


def _sessions(snap):
    ss = (snap or {}).get("sessions") or []
    th = (snap or {}).get("thresholds") or {}
    ctx = []
    for s in ss:
        n, w = int(s.get("ctx_n") or 0), int(s.get("ctx_window") or 0) or int(th.get("ctx_window") or 0) or 1
        if n:
            red = min(300000, w * 4 // 5)
            ctx.append({"id": s.get("id"), "project": s.get("project"), "who": s.get("who"), "name": s.get("name") or "",
                        "state": s.get("state"), "ctx": n, "window": w, "left": max(0, w - n),
                        "band": "red" if n >= red else "amber" if n >= min(150000, red) else "green", "model": s.get("model") or ""})
    ctx.sort(key=lambda c: -c["ctx"])
    # id and since (1.1.0 of the Android app): tell one wait from the next, as board_push.Watcher does, so the app's
    # native "needs you" alerts fire once per wait (the WebView gets no Web Push)
    needs = [{"project": s.get("project"), "who": s.get("who"), "what": (s.get("wait_what") or "")[:80],
              "id": s.get("id"), "since": int(s.get("since") or 0), "tmux": s.get("tmux") or "", "command": None}
             for s in ss if s.get("state") == "needs-input"]
    for n in needs[:5]:  # the real dialog from the pane, so the car can show what Approve would allow
        n["command"] = pane_command(n["tmux"])
    k = (snap or {}).get("kpi") or {}
    return ({"needs": k.get("needs", len(needs)), "working": k.get("working", 0), "idle": k.get("idle", 0), "total": len(ss)},
            needs[:5], ctx)


# ---------- which subscription plan (0.102.0) ----------
# The ONLY source is the local Claude Code on this machine: `claude auth status` prints JSON with "subscriptionType"
# and "planTier". Nothing is read from ~/.claude/.credentials.json and nothing goes over the network (Anthropic does
# not allow third-party use of Claude.ai credentials). The command's other fields (email, orgId, orgName ...) are
# never read into the result, stored or logged: only the display string leaves this function.
PLAN_TTL = 600            # seconds a reading (or a failure) is kept
PLAN_TIMEOUT = 5          # seconds the command may take
_PLAN = {"at": 0.0, "val": None, "lock": threading.Lock()}
_PLAN_NAMES = {"max_5x": "Max 5x", "max_20x": "Max 20x", "max": "Max", "pro": "Pro", "team": "Team",
               "enterprise": "Enterprise", "free": "Free"}


def plan_label(status):
    """Display plan from the parsed `claude auth status` JSON, or None. Reads only planTier and subscriptionType."""
    if not isinstance(status, dict):
        return None
    for key in ("planTier", "subscriptionType"):
        v = status.get(key)
        if not isinstance(v, str):
            continue
        raw = v.strip().lower()
        if not raw or len(raw) > 40:
            continue
        if raw in _PLAN_NAMES:
            return _PLAN_NAMES[raw]
        # an unknown value: capitalised, plain words only (never a free-form string)
        words = re.sub(r"[^a-z0-9]+", " ", raw).strip()
        if words:
            return words[:1].upper() + words[1:]
    return None


def _plan_command():
    return os.environ.get("BOARD_CLAUDE_BIN") or shutil.which("claude") or ""


def plan_read():
    """Run `claude auth status` (no shell, short timeout) and map it; None on any failure."""
    exe = _plan_command()
    if not exe:
        return None
    try:
        r = subprocess.run([exe, "auth", "status"], capture_output=True, text=True, timeout=PLAN_TIMEOUT,
                           stdin=subprocess.DEVNULL, shell=False)
        if r.returncode != 0:
            return None
        return plan_label(json.loads(r.stdout))
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def plan(now=None):
    """The plan to show, cached for PLAN_TTL seconds. BOARD_USAGE_PLAN: "off" hides it, any other text replaces it
    (nothing is run). Returns a short string or None (no login, no CLI, failure)."""
    ov = os.environ.get("BOARD_USAGE_PLAN")
    if ov is not None and ov.strip():
        return None if ov.strip().lower() in ("off", "none", "hide", "0") else ov.strip()[:40]
    now = time.time() if now is None else now
    with _PLAN["lock"]:
        if _PLAN["at"] and 0 <= now - _PLAN["at"] < PLAN_TTL:
            return _PLAN["val"]
        _PLAN["at"] = now  # a failure is cached too, so a missing CLI is not retried on every poll
        _PLAN["val"] = plan_read()
        return _PLAN["val"]


def payload(snap, project_of, now=None, detail=False, rows=None, buckets=None):
    now = now or time.time()
    lim = (snap or {}).get("limits") or {}
    rows = load(now - KEEP) if rows is None else rows
    age = None
    if _num(lim.get("record_age_sec")) is not None:
        age = lim["record_age_sec"] + max(0, now - (_num(lim.get("at")) or now))
    counts, needs, ctx = _sessions(snap)
    out = {"ok": True, "now": now, "tz": "Europe/London", "demo": bool((snap or {}).get("demo")),
           "fh": window(rows, lim.get("fh_pct"), lim.get("fh_reset"), FH_SPAN, now, 3600, 600),
           "sd": window(rows, lim.get("sd_pct"), lim.get("sd_reset"), SD_SPAN, now, 86400, 3 * 3600),
           "age": age, "stale": age is not None and age > 1800, "verdict": lim.get("verdict"),
           "sessions": counts, "needs": needs, "busiest": ctx[0] if ctx else None,
           "tray": tray_info(None), "plan": plan()}
    if not detail:
        for k in ("fh", "sd"):
            if out[k]:
                out[k] = {kk: vv for kk, vv in out[k].items() if kk != "hist"}
        return out
    buckets = scan(project_of, now) if buckets is None else buckets
    fh_start = (out["fh"] or {}).get("start") or now - FH_SPAN
    out["ctx"] = ctx[:12]
    out["tokens"] = {"fh": shares(buckets, fh_start), "day": shares(buckets, now - SCAN_KEEP),
                     "series": series(buckets, now - SCAN_KEEP), "bucket": BUCKET}
    return out


def demo_payload(snap, now=None):
    """The same shape from the demo snapshot, with a made-up history: for the demo page and its tests."""
    now = now or time.time()
    lim = (snap or {}).get("limits") or {}
    rows = []
    fr, sr = lim.get("fh_reset") or now + 3400, lim.get("sd_reset") or now + 4.7 * 86400
    fs, ss = fr - FH_SPAN, sr - SD_SPAN
    fp, sp = float(lim.get("fh_pct") or 0), float(lim.get("sd_pct") or 0)
    for i in range(0, int((now - ss) // 3600) + 1):  # the week: hourly, busier by day than by night
        tt = ss + i * 3600
        if tt > now:
            break
        rows.append({"t": tt, "sd": round(sp * ((tt - ss) / (now - ss)) ** 1.15, 1), "sdr": sr})
    for i in range(0, int((now - fs) // 600) + 1):  # this 5-hour window: every 10 minutes, a burst near the end
        tt = fs + i * 600
        x = (tt - fs) / max(1, now - fs)
        rows.append({"t": tt, "fh": round(fp * (0.55 * x + 0.45 * x ** 3), 1), "fhr": fr})
    rows.sort(key=lambda r: r["t"])
    buckets = {}
    names = [s.get("project") for s in (snap or {}).get("sessions") or [] if s.get("project")] or ["demo"]
    models = ["claude-opus-5-5", "claude-sonnet-5", "claude-haiku-4-5"]
    for b in range(int((now - SCAN_KEEP) // BUCKET), int(now // BUCKET) + 1):
        for j, p in enumerate(sorted(set(names))):
            v = int((1 + ((b * 7 + j * 13) % 11)) * 900 / (j + 1) * (1.6 if (b * BUCKET) > now - 3 * 3600 else 1))
            if (b + j) % 3:
                buckets[(b, models[j % 3], p)] = v
    out = payload(snap, None, now, True, rows, buckets)
    if not (os.environ.get("BOARD_USAGE_PLAN") or "").strip():
        out["plan"] = "Max 5x"  # made-up, like the rest of the demo: the demo never runs the real command
    return out


def tray_info(origin):
    """The tray app's version and, for a given board address, the SHA-256 of the script as served there."""
    info = {"version": TRAY_VERSION}
    if origin:
        info["sha256"] = hashlib.sha256(tray_script(origin)).hexdigest()
    return info


def _read(name):
    with open(os.path.join(TRAY_DIR, name), encoding="utf-8") as f:
        return f.read()


def tray_script(origin):
    return _read("ClaudeControlTray.ps1").replace("__BOARD__", origin).replace("__TRAY_VERSION__", TRAY_VERSION).encode("utf-8-sig")


_HOST = re.compile(r"[A-Za-z0-9.-]{1,200}(:\d{1,5})?")


def origin_of(handler):
    """This board's address as the caller reached it: https through tailscale serve (a *.ts.net name)."""
    host = handler.headers.get("Host", "")
    if not _HOST.fullmatch(host):
        return ""
    name = host.split(":")[0]
    return ("https://" if name.endswith(".ts.net") and ":" not in host else "http://") + host


def handle_get(handler, path, query, state, project_of):
    """The routes above. `state(demo)` is the board's snapshot; `project_of(cwd)` names a transcript's project."""
    if not board_control.allowed(handler):
        return board_http.send(handler, 403, "application/json", b'{"ok":false,"error":"owner only"}')
    origin = origin_of(handler)
    if path == "/api/usage":
        demo = query.get("demo", [""])[0] == "1"
        detail = query.get("detail", [""])[0] == "1"
        snap = state(demo)
        body = demo_payload(snap) if demo else payload(snap, project_of, detail=detail)
        if demo and not detail:  # the light shape, as the tray asks for it
            body = {k: v for k, v in body.items() if k not in ("ctx", "tokens")}
            for k in ("fh", "sd"):
                if body[k]:
                    body[k] = {kk: vv for kk, vv in body[k].items() if kk != "hist"}
        body["tray"] = tray_info(origin) if origin else body["tray"]
        return board_http.send(handler, 200, "application/json", json.dumps(body).encode())
    if not origin:
        return board_http.send(handler, 400, "text/plain; charset=utf-8", b"unrecognised Host\n")
    if path == "/api/usage/tray.ps1":
        board_control.audit(board_control.caller(handler), "usage-tray", "script " + TRAY_VERSION)
        return board_http.send(handler, 200, "text/plain; charset=utf-8", tray_script(origin),
                               (("Content-Disposition", 'attachment; filename="ClaudeControlTray.ps1"'),))
    if path == "/api/usage/install.ps1":
        return board_http.send(handler, 410, "text/plain; charset=utf-8",
                               b"Retired: the PowerShell tray is no longer offered. Install Claude Control for Windows from Claude Control's menu.\n")
    return board_http.send(handler, 404, "application/json", b'{"ok":false,"error":"unknown usage route"}')


def page_js():
    with open(os.path.join(os.path.dirname(os.path.realpath(__file__)), "board_usage_page.js"), encoding="utf-8") as f:
        return "<script>\n" + f.read() + "\n</script>"
