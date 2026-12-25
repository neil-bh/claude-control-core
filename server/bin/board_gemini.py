"""board_gemini: what Gemini is doing for the Claude sessions (the global `agy-worker`), read only.

Running tasks come from /proc (the worker writes nothing until it ends), finished ones from its run log
(~/.config/claude-gemini/logs/runs.jsonl), quota from `agy-worker status` (a background thread, at most every
QUOTA_EVERY seconds, only while a page is being built). A task's prompt is never read out.
read() is the Usage sheet's list of recent runs and one run's result (POST /api/control/gemini-runs, owner only),
with where a builder branch stands, asked of git without writing anything.
BOARD_GEMINI_DIR points at another worker home (tests); a redirected activity dir without it means "no Gemini"."""
import calendar, datetime, json, os, re, shutil, subprocess, threading, time

WORD = re.compile(r"^[a-z]{1,16}$")  # a task kind or tier: anything else is not shown (it could be prompt text)
_LOCK = threading.Lock()
COLAB = "~/.claude/skills/colab-gpu/colab-gpu"  # Google compute units: `stats --json` keeps its own cache
_CU = {"at": 0.0, "data": None, "busy": False}
TIERS = {"fast": "gemini-4-hydrogen", "balanced": "gemini-4-carbon", "deep": "gemini-4-neon"}  # agy-worker's tiers
SLUG = re.compile(r"^gemini-[a-z0-9.-]{1,40}$")

QUOTA_EVERY = 600
TAIL = 256 * 1024
_LOG = {"key": None, "rows": []}
_RUN = {"at": 0.0, "rows": []}
_Q = {"at": 0.0, "data": None, "busy": False}


def home():
    d = os.environ.get("BOARD_GEMINI_DIR")
    if d:
        return d
    return None if os.environ.get("CLAUDE_ACTIVITY_DIR") else os.path.expanduser("~/.config/claude-gemini")


AGY = "~/.local/bin/agy-worker"


def agy_present():
    """True when the Gemini worker is installed (BOARD_GEMINI_DIR counts: a test's stand-in worker home)."""
    return bool(os.environ.get("BOARD_GEMINI_DIR")) or os.path.exists(os.path.expanduser(AGY)) or bool(shutil.which("agy-worker"))


def colab_present():
    """True when the Colab helper is installed; without it there is no compute-unit reading and nothing to show."""
    return os.path.exists(os.path.expanduser(COLAB))


def _int(v):
    try:
        return max(0, int(float(v)))
    except (TypeError, ValueError, OverflowError):
        return 0


def _epoch(s):
    """'2026-12-10T12:12:06+00:00' (the log) or '2026-12-17 00:45 GMT' (quota) as unix seconds, else 0."""
    try:
        s = str(s).replace(" GMT", "+00:00").replace(" ", "T", 1)
        return calendar.timegm(datetime.datetime.fromisoformat(s).utctimetuple())
    except ValueError:
        return 0


def finished():
    """Finished runs, oldest first: {id, kind, model, ok, status, start, end, secs, tokens, dir}."""
    h = home()
    path = h and os.path.join(h, "logs", "runs.jsonl")
    try:
        st = os.stat(path)
    except (OSError, TypeError):
        return []
    key = (path, st.st_mtime_ns, st.st_size)
    if _LOG["key"] != key:
        rows = []
        try:
            with open(path, "rb") as f:
                f.seek(max(0, st.st_size - TAIL))
                lines = f.read().split(b"\n")
        except OSError:
            return _LOG["rows"]
        for raw in lines:
            try:
                r = json.loads(raw)
                end, secs = _epoch(r.get("ts")), _int(r.get("seconds"))
                if not end:
                    continue
                rows.append({"cwd": str(r.get("cwd") or ""), "id": str(r.get("task_id") or "")[:80], "kind": str(r.get("type") or "task")[:20],
                             "model": str(r.get("model") or "")[:40], "ok": r.get("status") == "OK",
                             "status": str(r.get("status") or "")[:24], "start": end - secs, "end": end,
                             "secs": secs, "tokens": _int(r.get("tokens")), "dir": str(r.get("caller_dir") or "")})
            except (ValueError, AttributeError):
                continue
        _LOG.update(key=key, rows=rows)
    return _LOG["rows"]


def parse(argv):
    """(kind, tier, model) when this command line is an agy-worker task, else None."""
    i = 1 if argv and os.path.basename(argv[0]).startswith("python") else 0  # the script, run by name or by python
    if len(argv) <= i or os.path.basename(argv[i]) != "agy-worker":
        return None
    rest = argv[i + 1:]
    rest = rest[:rest.index("--")] if "--" in rest else rest
    sub = rest[0] if rest and not rest[0].startswith("-") else "run"
    if sub in ("status", "log") or "-h" in rest or "--help" in rest:
        return None

    def opt(name):
        for j, a in enumerate(rest):
            if a == name and j + 1 < len(rest):
                return rest[j + 1][:48]
            if a.startswith(name + "="):
                return a[len(name) + 1:][:48]
        return ""
    kind = sub if sub in ("build", "batch") else (opt("--type") or "task")
    tier = opt("--tier")
    tier, model = tier if WORD.match(tier) else "", opt("--model")
    # not said: agy-worker's default tier is balanced
    return kind if WORD.match(kind) else "task", tier, model if SLUG.match(model) else "gemini" if kind == "batch" else TIERS.get(tier or "balanced", "gemini")


def running(now=None):
    """Tasks in flight: [{id, kind, tier, model, start, dir}]."""
    if not home() or os.environ.get("BOARD_GEMINI_DIR"):
        return []
    now = now or time.time()
    if now - _RUN["at"] < 2:
        return _RUN["rows"]
    rows = []
    try:
        pids = os.listdir("/proc")
    except OSError:
        pids = []
    for pid in pids:
        if not pid.isdigit():
            continue
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                raw = f.read(65536)
            if b"agy-worker" not in raw:
                continue
            got = parse([a.decode("utf-8", "replace") for a in raw.split(b"\0") if a])
            if got:
                rows.append({"id": "p" + pid, "kind": got[0], "tier": got[1], "model": got[2], "dir": os.readlink(f"/proc/{pid}/cwd"),
                             "start": int(os.stat(f"/proc/{pid}").st_mtime)})
        except OSError:
            continue
    _RUN.update(at=now, rows=rows)
    return rows


def _fetch_quota():
    try:
        out = subprocess.run([os.path.expanduser(AGY) if os.path.exists(os.path.expanduser(AGY)) else "agy-worker", "status"], capture_output=True,
                             text=True, timeout=60).stdout
        buckets = (json.loads(out).get("quota") or {}).get("Gemini Models") or []
        windows = [{"window": str(b.get("window")), "left_pct": round(100 * float(b.get("remaining_fraction"))),
                    "reset": _epoch(b.get("reset_time"))} for b in buckets if b.get("remaining_fraction") is not None]
        if windows:  # a hiccup keeps the last good reading
            _Q["data"] = {"at": int(time.time()), "windows": windows}
    except (OSError, ValueError, TypeError, AttributeError, OverflowError, subprocess.SubprocessError):
        pass
    finally:
        _Q["busy"] = False


def quota(now=None):
    h, now = home(), now or time.time()
    if not h:
        return None
    with _LOCK:  # one reading at a time, however many pages are open
        if not os.environ.get("BOARD_GEMINI_DIR") and not _Q["busy"] and now - _Q["at"] > QUOTA_EVERY:
            _Q.update(at=now, busy=True)
            threading.Thread(target=_fetch_quota, daemon=True).start()
    return _Q["data"]


def _fetch_compute():
    try:
        out = subprocess.run([os.path.expanduser(COLAB), "stats", "--json", "--max-age", str(QUOTA_EVERY)],
                             capture_output=True, text=True, timeout=90).stdout
        d = json.loads(out)
        if d.get("ok") is True:  # not signed in, or a hiccup: the last good reading stays
            _CU["data"] = {"balance": _num(d.get("balance")), "rate": _num(d.get("rate_per_hr")),
                           "active": _int(d.get("active_assignments")), "left_h": _num(d.get("hours_remaining")),
                           "at": _epoch(str(d.get("as_of") or "").replace("+0000", "+00:00"))}
    except (OSError, ValueError, TypeError, AttributeError, subprocess.SubprocessError):
        pass
    finally:
        _CU["busy"] = False


def _num(v):
    return round(float(v), 2) if isinstance(v, (int, float)) and abs(v) < 1e12 else None


def compute(now):
    """The last reading of the Colab compute units, asking again in the background when it is old."""
    if not colab_present():
        return None
    with _LOCK:
        if not os.environ.get("BOARD_GEMINI_DIR") and not _CU["busy"] and now - _CU["at"] > QUOTA_EVERY:
            _CU.update(at=now, busy=True)
            threading.Thread(target=_fetch_compute, daemon=True).start()
    return _CU["data"]


def family(model):
    e = re.search(r"hydrogen|carbon|neon|argon", model or "")
    return e.group(0).title() if e else "Other"


# ---------------------------------------------------------------- recent runs and their results (read only)

TASK_ID = re.compile(r"[A-Za-z0-9_-]{1,80}")
SHA = re.compile(r"[0-9a-f]{40}([0-9a-f]{24})?")
FETCH = re.compile(r"git -C (.+?) fetch -q ")  # the source project, in the worker's review_command
LISTED, WAITING_MAX = 8, 12
RESULT_MAX = 2 * 1048576  # a bigger result.json is not read
LONG, ITEMS = 20000, 40


def _result(h, tid):
    """runs/<tid>/result.json as a dict, else None. The id is checked and the file must really be inside runs/."""
    if not h or not TASK_ID.fullmatch(tid):
        return None
    base = os.path.realpath(os.path.join(h, "runs"))
    path = os.path.realpath(os.path.join(base, tid, "result.json"))
    if path != os.path.join(base, tid, "result.json"):
        return None
    try:
        if not os.path.isfile(path) or os.path.getsize(path) > RESULT_MAX:
            return None
        with open(path, "rb") as f:
            d = json.loads(f.read(RESULT_MAX))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError, RecursionError):
        return None


def _git(*args):
    """(exit code, stdout) of a git question; (None, "") when it could not be asked. Only ever rev-parse,
    cat-file, merge-base and cherry: no hooks, no pager, no optional writes (a partial clone on git below 2.44
    could still fetch a missing object)."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0")
    try:
        p = subprocess.run(["git", "--no-pager", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", *args],
                           capture_output=True, text=True, errors="replace", timeout=5, stdin=subprocess.DEVNULL, env=env)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None, ""
    return p.returncode, p.stdout.strip()


def branch_state(h, tid, res):
    """Where a builder branch stands in its source project: (state, pruned). State is waiting | fetched | looked |
    merged | pruned (the build copy is gone and the project has no such branch) | unknown; None without a branch."""
    if not res or not res.get("branch"):
        return None, False
    ref = "refs/heads/gemini/" + tid
    repo = os.path.join(h, "builds", tid, "repo.git")
    pruned = not os.path.isdir(repo)
    m = FETCH.match(str(res.get("review_command") or ""))
    src = m.group(1) if m else ""
    if not os.path.isabs(src) or not os.path.exists(os.path.join(src, ".git")):
        return "unknown", pruned
    rc, tip = _git("-C", src, "rev-parse", "--verify", "-q", ref) if pruned else \
        _git("--git-dir=" + repo, "rev-parse", "--verify", "-q", ref)
    if rc != 0 or not SHA.fullmatch(tip):
        return "pruned" if pruned and rc == 1 else "unknown", pruned
    rc, _ = _git("-C", src, "cat-file", "-e", tip)
    if rc != 0:
        return "waiting" if rc == 1 else "unknown", pruned
    if _git("-C", src, "merge-base", "--is-ancestor", tip, "HEAD")[0] == 0:
        return "merged", pruned
    rc, out = _git("-C", src, "cherry", "HEAD", tip)  # a squash or cherry-pick: every change is already in HEAD
    if rc == 0 and out and all(line.startswith("-") for line in out.splitlines()):
        return "merged", pruned
    rc, _ = _git("-C", src, "rev-parse", "--verify", "-q", ref)
    return {0: "fetched", 1: "looked"}.get(rc, "unknown"), pruned


def _project(row):
    """The folder a run was about: --cwd (which may be relative to the caller), else where it was called from."""
    p = os.path.normpath(os.path.join(row.get("dir") or "/", row.get("cwd") or ""))
    p = p.split("/.claude/worktrees/")[0]
    top = os.path.expanduser("~/projects") + os.sep
    if p.startswith(top):  # the project id, as projid gives it: the folder, or group--child
        a, *rest = p[len(top):].split(os.sep)
        return (a + "--" + rest[0] if rest and os.path.exists(os.path.join(top, a, ".project-group")) else a)[:60]
    return os.path.basename(p)[:60]


def _brief(row):
    return {"id": row["id"], "kind": row["kind"], "project": _project(row), "family": family(row["model"]),
            "end": row["end"], "secs": row["secs"], "ok": row["ok"], "status": row["status"]}


def recent():
    """{runs, waiting}: the newest runs, builder branches waiting for review first (however old)."""
    h, seen, waiting, rest = home(), set(), [], []
    for row in reversed(finished() if h else []):
        tid = row["id"]
        if tid in seen or not TASK_ID.fullmatch(tid):
            continue
        seen.add(tid)
        kept = row["kind"] == "build" and os.path.isdir(os.path.join(h, "builds", tid, "repo.git"))
        if not kept and len(rest) >= LISTED:
            continue
        item = _brief(row)
        if row["kind"] == "build":
            state = branch_state(h, tid, _result(h, tid))[0]
            if state:
                item["state"] = state
        (waiting if item.get("state") == "waiting" else rest).append(item)
    return {"runs": waiting[:WAITING_MAX] + rest[:max(0, LISTED - len(waiting))], "waiting": len(waiting)}


def detail(tid):
    """One run's result, capped, or None when there is no such run. Only the named fields are ever copied out."""
    h = home()
    row = next((r for r in reversed(finished() if h else []) if r["id"] == tid), None)
    res = _result(h, tid)
    if not row and not res:
        return None
    cut = []

    def text(v, cap=LONG):
        if v is None:
            return ""
        if isinstance(v, dict):
            v = " · ".join(str(x) for x in v.values() if isinstance(x, (str, int, float)))
        v = v if isinstance(v, str) else str(v) if isinstance(v, (int, float)) else ""
        if len(v) > cap:
            cut.append(1)
        return v[:cap]

    def items(v, cap=2000):
        v = v if isinstance(v, list) else []
        if len(v) > ITEMS:
            cut.append(1)
        return [t for t in (text(x, cap) for x in v[:ITEMS]) if t]

    out = _brief(row) if row else {"id": tid, "kind": text((res or {}).get("task_type"), 20), "project": "",
                                    "family": family(text((res or {}).get("model"), 40)), "end": 0, "secs": 0,
                                    "ok": (res or {}).get("status") == "OK", "status": text((res or {}).get("status"), 24)}
    if res is None:
        out["gone"] = True
        return out
    r = res.get("result") if isinstance(res.get("result"), dict) else {}
    found = r.get("findings") if isinstance(r.get("findings"), list) else []
    if len(found) > ITEMS:
        cut.append(1)
    out.update({
        "model": text(res.get("model"), 48), "error": text(res.get("error"), 1000),
        "summary": text(r.get("summary"), 4000), "confidence": text(r.get("confidence"), 40),
        "findings": [{"title": text(f.get("title"), 200), "detail": text(f.get("detail"), 2000),
                      "severity": text(f.get("severity"), 20), "evidence": text(f.get("evidence"), 1000)}
                     if isinstance(f, dict) else {"title": "", "detail": text(f, 2000), "severity": "", "evidence": ""}
                     for f in found[:ITEMS]],
        "recommendations": items(r.get("recommendations")), "risks": items(r.get("risks")),
        "open_questions": items(r.get("open_questions")), "notes": text(r.get("notes"), 4000), "patch": text(r.get("patch")),
        "response": text(res.get("response")), "report": text(res.get("report"))})
    if res.get("branch"):
        state, pruned = branch_state(h, tid, res)
        out.update({"state": state, "pruned": pruned, "branch": text(res.get("branch"), 100),
                    "base": text(res.get("base"), 64), "diffstat": text(res.get("diffstat"), 300),
                    "review_flags": items(res.get("review_flags"), 300),
                    "review_command": text(res.get("review_command"), 1000)})
    out["cut"] = bool(cut)
    return out


def demo_runs(now):
    """(list, details) for ?demo=1: a builder branch waiting for review, a review result, a failed run."""
    def brief(tid, kind, project, fam, ago, secs, ok=True, status="OK", **more):
        return dict(id=tid, kind=kind, project=project, family=fam, end=int(now - ago), secs=secs, ok=ok, status=status, **more)
    build = brief("gm-demo6", "build", "card-game", "Carbon", 5400, 412, state="waiting")
    review = brief("gm-demo2", "review", "my-app", "Neon", 1276, 224)
    failed = brief("gm-demo3", "build", "card-game", "Carbon", 3000, 900, False, "TIMEOUT")
    cmd = ("git -C /home/demo/projects/card-game fetch -q /home/demo/builds/gm-demo6/repo.git "
           "gemini/gm-demo6:gemini/gm-demo6 && git -C /home/demo/projects/card-game diff 1a2b3c4...gemini/gm-demo6")
    full = {
        "gm-demo6": dict(build, model="gemini-4-carbon-medium", branch="gemini/gm-demo6", base="1a2b3c4",
                         diffstat="4 files changed, 96 insertions(+), 12 deletions(-)",
                         review_flags=["build, hook or tooling file touched: tools/check"], review_command=cmd,
                         report="Added the turn timer and two tests. Both pass in the container."),
        "gm-demo2": dict(review, model="gemini-4-neon-high", confidence="medium",
                         summary="The save path loses a purchase if the server shuts down during the retry.",
                         findings=[{"title": "Purchase lost on shutdown", "severity": "high",
                                    "detail": "The retry loop is not awaited when the game closes.", "evidence": "src/Save.luau:88"},
                                   {"title": "Unbounded retry delay", "severity": "low",
                                    "detail": "The delay doubles with no ceiling.", "evidence": "src/Save.luau:102"}],
                         recommendations=["Await pending saves in BindToClose."], risks=["Not run in Studio."],
                         open_questions=[]),
        "gm-demo3": dict(failed, model="gemini-4-carbon-medium",
                         error="no result after 900s; container killed. Partial changes, if any, are on the branch"),
    }
    return {"runs": [build, review, failed], "waiting": 1}, full


def read(tid="", demo=False, now=None):
    """(status, payload) for the route: the list, or one run when `tid` is given."""
    if tid is None or tid == "":
        out = demo_runs(now or time.time())[0] if demo else recent()
        return 200, dict(out, ok=True)
    if not isinstance(tid, str) or not TASK_ID.fullmatch(tid):
        return 400, {"ok": False, "error": "not a task id"}
    run = demo_runs(now or time.time())[1].get(tid) if demo else detail(tid)
    if not run:
        return 404, {"ok": False, "error": "no such run"}
    return 200, {"ok": True, "run": run}


def by_model(rows):
    out = {}
    for r in rows:
        m = out.setdefault(family(r.get("model")), {"runs": 0, "tokens": 0})
        m["runs"] += 1
        m["tokens"] += r["tokens"]
    return out


def summary(now):
    """For the Usage sheet: quota left and today's runs. None when this host has no Gemini worker."""
    h = home()
    if not h:
        return None
    gem, col = os.path.isdir(h) or agy_present(), colab_present()
    if not gem and not col:
        return None
    midnight = time.mktime(time.localtime(now)[:3] + (0, 0, 0, 0, 0, -1))
    today = [r for r in finished() if r["end"] >= midnight]
    return {"quota": quota(now), "running": len(running(now)), "runs": len(today),
            "failed": sum(not r["ok"] for r in today), "tokens": sum(r["tokens"] for r in today),
            "models": by_model(today), "compute": compute(now), "gemini": gem, "colab": col}


def demo(now):
    """(running, finished, summary) for ?demo=1: three tasks in flight, one finished and one failed earlier."""
    run = [{"id": "gm-demo1", "kind": "review", "tier": "deep", "model": "gemini-4-neon-high", "start": int(now - 74), "project": "my-game--integrator"},
           {"id": "gm-demo4", "kind": "multimodal", "tier": "fast", "model": "gemini-4-hydrogen-medium", "start": int(now - 31), "project": "my-app"},
           {"id": "gm-demo5", "kind": "build", "tier": "balanced", "model": "gemini-4-carbon-medium", "start": int(now - 190), "project": "card-game"}]
    fin = [{"id": "gm-demo2", "kind": "multimodal", "model": "gemini-4-carbon-medium", "ok": True, "status": "OK",
            "start": int(now - 1500), "end": int(now - 1276), "secs": 224, "tokens": 39875, "project": "my-app"},
           {"id": "gm-demo3", "kind": "build", "model": "gemini-4-carbon-medium", "ok": False, "status": "TIMEOUT",
            "start": int(now - 3900), "end": int(now - 3000), "secs": 900, "tokens": 0, "project": "card-game"}]
    summ = {"quota": {"at": int(now), "windows": [{"window": "5h", "left_pct": 82, "reset": int(now + 7200)},
                                                  {"window": "weekly", "left_pct": 93, "reset": int(now + 5 * 86400)}]},
            "running": 3, "runs": 7, "failed": 1, "tokens": 214000,
            "models": {"Carbon": {"runs": 4, "tokens": 96000}, "Neon": {"runs": 2, "tokens": 104000}, "Hydrogen": {"runs": 1, "tokens": 14000}},
            "compute": {"balance": 342.5, "rate": 0.0, "active": 0, "left_h": None, "at": int(now - 240)}, "gemini": True, "colab": True}
    return run, fin, summ


def merge(table, events, done, now, keep, project_of, runs, past, only=None):
    """Show Gemini tasks as helpers of the session that sent them: `runs` in flight go on the row's helper list,
    `past` (finished) become its timeline spans and the helper history, both go in the feed."""
    def home_row(proj):
        """The session of that folder: one mid-turn first (it is the one waiting on Gemini), else the latest. A
        folder with no session on this page is not shown at all (someone's own run elsewhere)."""
        rows = [r for r in table if r["project"] == proj and (not only or proj == only)]
        rank = {"working": 3, "needs-input": 2, "idle": 1}
        return max(rows, key=lambda r: (rank.get(r["state"], 0), r.get("since") or 0)) if rows else None

    def put(x, ts, kind, text, row, proj, name):
        events.append({"ts": ts, "project": proj, "sid": row["sid"], "kind": kind, "aid": x["id"],
                       "model": x.get("model") or "gemini", "atype": name, "label": "", "text": text})

    for x in past:
        if x["end"] < now - keep:
            continue
        proj = x.get("project") or project_of(x.get("dir") or "")
        row, name = home_row(proj), "Gemini " + x["kind"]
        if not row:
            continue
        took = f"{x['secs'] // 60}m{x['secs'] % 60:02d}s" if x["secs"] >= 60 else f"{x['secs']}s"
        put(x, x["start"], "hstart", f"{name} started", row, proj, name)
        put(x, x["end"], "hstop", f"{name} finished in {took}" if x["ok"]
            else f"{name} failed ({x['status'].lower().replace('_', ' ') or 'error'}) after {took}", row, proj, name)
        if row:
            row["span_list"].append([x["start"], x["end"], "helper", name])
            done.append({"project": proj, "sid": row["sid"], "who": row["who"], "type": name, "aid": x["id"],
                         "start": x["start"], "secs": x["secs"], "tokens": x["tokens"]})
    for x in runs:
        proj = x.get("project") or project_of(x.get("dir") or "")
        row, name = home_row(proj), "Gemini " + x["kind"]
        if row:
            put(x, x["start"], "hstart", f"{name} started", row, proj, name)
            row["helper_list"].append({"aid": x["id"], "type": name, "start": x["start"], "tokens": 0,
                                       "what": x["tier"] and x["tier"] + " tier", "stale": False, "doing": None,
                                       "model": x.get("model") or "gemini"})
