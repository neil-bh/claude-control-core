#!/usr/bin/env python3
"""Proves "End session" (board_end.py, 0.29.0) only ever types /exit into a Claude that is idle at an empty input
box, and says "ended" only when the process has really gone.

Nothing here touches a real session: every pane lives on a throwaway tmux server (`tmux -L bend-<pid>`, reached
through BOARD_TMUX_SOCKET), Claude's session registry is a temp folder (CLAUDE_SESSIONS_DIR), and each "Claude" is a
small fake that draws the screen shapes the check must tell apart and exits when it reads /exit. The refusal checks
must be able to say NO: the last section removes the idle checks and shows the same panes then DO get ended."""
import json, os, shutil, socket, subprocess, sys, tempfile, time, urllib.request

for k in ("TMUX", "TMUX_PANE"):  # never fall back to the tmux server this test was started from
    os.environ.pop(k, None)
HERE = os.path.dirname(os.path.realpath(__file__))
BIN = os.path.join(HERE, "..", "server", "bin")
SOCK = f"bend-{os.getpid()}"
WORK = tempfile.mkdtemp(prefix="board-end-")
REG = os.path.join(WORK, "sessions")
os.makedirs(REG)
os.environ.update(BOARD_TMUX_SOCKET=SOCK, CLAUDE_SESSIONS_DIR=REG, BOARD_END_WAIT="5")
sys.path.insert(0, BIN)
import board_end as be  # noqa: E402

fails = 0
def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1

FAKE = r'''
import os, sys, time
mode, pidf, log = sys.argv[1], sys.argv[2], sys.argv[3]
open(pidf, "w").write(str(os.getpid()))
R = "\x1b[38;5;110m" + "─" * 60 + "\x1b[39m"
top = ["", "⏺ Done. The widget is built and its tests pass.", ""]
if mode == "busy":            # a turn running, no input box drawn
    body = top + ["✻ Building… (12s · ↓ 3.1k tokens)", "  ⎿  Running tests…"]
elif mode == "dialog":        # a permission dialog: ❯ 1. Yes, no rule directly above it
    body = top + [" Do you want to proceed?", "❯ 1. Yes", "  2. Yes, and don't ask again", "  3. No", "", R, "  Esc to cancel"]
elif mode == "spinner":       # the box is drawn while a turn runs (type-ahead), with the spinner line above
    body = top + ["✻ Thinking… (esc to interrupt)", "", R, "❯ ", R, "  ⏵⏵ auto mode on"]
elif mode == "typed":         # Nell has typed half a thought and not sent it
    body = top + [R, "❯ half a thought", R, "  ⏵⏵ auto mode on"]
elif mode == "truecolor":     # a coloured ❯ (truecolor 38;2;…) with a draft after it
    body = top + [R, "\x1b[38;2;153;153;153m❯\x1b[39m\u00a0hello world", R, "  ⏵⏵ auto mode on"]
elif mode == "c256":          # a draft drawn partly in 256-colour index 2 (38;5;2)
    body = top + [R, "❯\u00a0\x1b[38;5;2mhello\x1b[39m world", R, "  ⏵⏵ auto mode on"]
elif mode == "bg":            # idle box, but helpers still running under it
    body = top + [R, "❯\u00a0", R, "  ⏵⏵ auto mode on", "  ● main", "  ◯ general-purpose  Reading… 44s"]
elif mode == "suggest":       # Claude's own greyed suggestion: not typed text
    body = top + [R, "\x1b[39m❯ \x1b[2mcommit it\x1b[0m", R, "  ⏵⏵ auto mode on"]
else:                         # idle at an empty box
    body = top + [R, "❯ ", R, "  ⏵⏵ auto mode on"]
sys.stdout.write("\x1b[2J\x1b[H" + "\r\n".join(body))
if "❯ " in body[-3] or mode == "suggest":
    sys.stdout.write("\x1b[2A\r\x1b[2C" + ("\x1b[14C" if mode == "typed" else ""))   # cursor into the box
sys.stdout.flush()
for line in sys.stdin:
    open(log, "a").write(line)
    if line.strip() == "/exit" or line.strip().endswith("/exit"):
        sys.exit(0)
'''
fake = os.path.join(WORK, "fake_claude.py")
open(fake, "w").write(FAKE)


def t(*a, **k):
    return subprocess.run(["tmux", "-L", SOCK] + list(a), capture_output=True, text=True, timeout=5, **k)


def start(name, mode, status="idle", cwd=None, stale=False):
    """A tmux session on the throwaway server with a fake Claude inside a shell, and its registry entry."""
    pidf, log = os.path.join(WORK, name + ".pid"), os.path.join(WORK, name + ".log")
    cmd = f"bash --norc --noprofile -c 'python3 {fake} {mode} {pidf} {log}; exec sleep 600'"
    t("-f", "/dev/null", "new-session", "-d", "-s", name, "-x", "100", "-y", "24", cmd)
    for _ in range(50):
        if os.path.exists(pidf) and open(pidf).read().strip():
            break
        time.sleep(0.1)
    time.sleep(0.4)
    pid = int(open(pidf).read())
    pane = t("list-panes", "-s", "-t", "=" + name, "-F", "#{pane_id}").stdout.split()[0]
    born = be._start_time(pid)
    json.dump({"pid": pid, "sessionId": f"{name}-0000", "cwd": cwd or WORK, "kind": "interactive", "status": status,
               "procStart": str(int(born) + 7) if stale else born,
               "tmux": f"{name}:@1.{pane}"}, open(os.path.join(REG, f"{pid}.json"), "w"))
    return {"pid": pid, "pane": pane, "log": log}


def alive(pid):
    return os.path.exists(f"/proc/{pid}") and "zombie" not in open(f"/proc/{pid}/status").read().lower()


def got(f):
    return open(f["log"]).read() if os.path.exists(f["log"]) else ""


srv = None
try:
    # ---------- the parser, on its own ----------
    check("dim (suggested) text is not typed text", be._typed("\x1b[39m❯ \x1b[2mcommit it\x1b[0m") == "❯ ")
    check("normal text after the dim span is typed text", be._typed("❯ \x1b[2mx\x1b[22mabc") == "❯ abc")
    check("a 2 inside a colour (38;2;r;g;b, 38;5;2) is not dim", be._typed("\x1b[38;2;2;2;2m❯\x1b[39m hi \x1b[38;5;2mthere") == "❯ hi there" and be._sgr_attrs("1;38;5;2;2") == ["1", "2"])

    # ---------- a throwaway git repo for the dirty count ----------
    repo = os.path.join(WORK, "proj")
    g = lambda *a: subprocess.run(["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@t"] + list(a), capture_output=True, text=True)
    os.makedirs(repo)
    g("init", "-q", "-b", "main")
    for f in ("a.txt", "b.txt"):
        open(os.path.join(repo, f), "w").write("1\n")
    g("add", "-A"); g("commit", "-qm", "init")
    open(os.path.join(repo, "a.txt"), "w").write("2\n")
    open(os.path.join(repo, "b.txt"), "w").write("2\n")
    open(os.path.join(repo, "new.txt"), "w").write("x\n")
    g("worktree", "add", "-q", os.path.join(repo, ".claude", "worktrees", "h"), "-b", "h")
    open(os.path.join(repo, ".claude", "worktrees", "h", "a.txt"), "w").write("3\n")
    open(os.path.join(repo, ".git", "info", "exclude"), "a").write(".claude/\n")

    F = {"idle": start("bend-idle", "idle", cwd=repo), "busy": start("bend-busy", "busy"), "dialog": start("bend-dialog", "dialog"),
         "spinner": start("bend-spin", "spinner"), "typed": start("bend-typed", "typed"), "suggest": start("bend-sugg", "suggest"),
         "regbusy": start("bend-regbusy", "idle", status="busy"), "copy": start("bend-copy", "idle"),
         "stale": start("bend-stale", "idle", stale=True), "truecolor": start("bend-tc", "truecolor"), "c256": start("bend-c256", "c256"),
         "bg": start("bend-bg", "bg"), "sync": start("bend-sync", "idle"), "race": start("bend-race", "idle")}
    t("split-window", "-t", "=bend-sync", "sleep 600")
    t("set-window-option", "-t", "=bend-sync", "synchronize-panes", "on")
    t("copy-mode", "-t", F["copy"]["pane"])

    # ---------- the read-only check ----------
    code, out = be.end_check(["bend-idle", "bend-busy", "bend-dialog", "bend-spin", "bend-typed", "bend-sugg", "bend-regbusy", "bend-copy", "no-such-zz", "a;b"])
    r = out["sessions"]
    check("end-check: the idle box is idle", r["bend-idle"]["idle"] is True, r["bend-idle"])
    check("end-check: a turn with no input box is not idle", not r["bend-busy"]["idle"] and "input box" in r["bend-busy"]["reason"], r["bend-busy"])
    check("end-check: a dialog's ❯ 1. Yes (no rule above) is not idle", not r["bend-dialog"]["idle"], r["bend-dialog"])
    check("end-check: box drawn while a turn runs (esc to interrupt) is not idle", not r["bend-spin"]["idle"] and "turn" in r["bend-spin"]["reason"], r["bend-spin"])
    check("end-check: unsent text in the box is not idle", not r["bend-typed"]["idle"] and "unsent" in r["bend-typed"]["reason"], r["bend-typed"])
    check("end-check: Claude's greyed suggestion still counts as an empty box", r["bend-sugg"]["idle"] is True, r["bend-sugg"])
    check("end-check: registry says busy, not idle", not r["bend-regbusy"]["idle"] and r["bend-regbusy"]["state"] == "working", r["bend-regbusy"])
    check("end-check: a pane in copy mode is not idle", not r["bend-copy"]["idle"] and "copy mode" in r["bend-copy"]["reason"], r["bend-copy"])
    check("end-check: an unknown session is gone; a bad name is skipped", r["no-such-zz"]["state"] == "gone" and "a;b" not in r)
    check("end-check: 3 uncommitted changes, 1 in a helper worktree", r["bend-idle"]["dirty"] == 3 and r["bend-idle"]["worktrees"] == [{"path": ".claude/worktrees/h", "dirty": 1}], r["bend-idle"])
    check("end-check: a folder that is not a git repo reads as no git, 0 dirty", r["bend-busy"]["git"] is False and r["bend-busy"]["dirty"] == 0)
    check("end-check: more than 60 names refused", be.end_check(["x"] * 61)[0] == 400)
    for key, name, label in (("truecolor", "bend-tc", "a draft after a truecolor ❯"), ("c256", "bend-c256", "a draft in 256-colour index 2"),
                             ("bg", "bend-bg", "an idle box with helpers running under it"), ("sync", "bend-sync", "a window with synchronize-panes on")):
        code, st = be.end(name)
        check(f"end refuses {label} (409), nothing typed", code == 409 and got(F[key]) == "" and alive(F[key]["pid"]), f"{code} {st}")
    # a turn that starts (a handoff note, a wake-up) between typing /exit and Enter: no Enter, and /exit taken back
    real_tmux = be.tmux
    def flip(*a):
        r = real_tmux(*a)
        if "-l" in a:
            f = os.path.join(REG, f"{F['race']['pid']}.json")
            e = json.load(open(f)); e["status"] = "busy"; json.dump(e, open(f, "w"))
        return r
    be.tmux = flip
    try:
        code, st = be.end("bend-race")
    finally:
        be.tmux = real_tmux
    time.sleep(0.3)
    box = t("capture-pane", "-p", "-t", F["race"]["pane"]).stdout
    check("end: a turn starting after /exit was typed stops it before Enter, and /exit is taken back", code == 409 and got(F["race"]) == "" and alive(F["race"]["pid"]) and "/exit" not in box, f"{code} {st}")
    code, st = be.end("bend-stale")
    check("end: a registry entry whose pid was reused (start time differs) is not trusted", code == 404 and got(F["stale"]) == "" and alive(F["stale"]["pid"]), f"{code} {st}")

    # ---------- the routes, through a throwaway board (owner gate, same origin, audit) ----------
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    audit = os.path.join(WORK, "audit.log")
    env = dict(os.environ, BOARD_OWNER_LOGIN="owner@test", BOARD_CONTROL_AUDIT=audit, HOME=WORK, BOARD_NO_PUSH="1",
               CLAUDE_ACTIVITY_DIR=os.path.join(WORK, "act"))
    srv = subprocess.Popen([os.path.join(BIN, "board"), "--serve", f"127.0.0.1:{port}"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def req(path, headers=None, body=None):
        rq = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=None if body is None else json.dumps(body).encode(),
                                    headers=headers or {}, method="GET" if body is None else "POST")
        try:
            with urllib.request.urlopen(rq, timeout=60) as resp:
                return resp.status, json.loads(resp.read().decode() or "{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode() or "{}")
    for _ in range(100):
        try:
            req("/api/control/whoami"); break
        except OSError:
            time.sleep(0.2)
    OWN = {"Tailscale-User-Login": "owner@test", "X-Board": "1"}
    check("end: a stranger is refused (403)", req("/api/control/end", {"Tailscale-User-Login": "x@y", "X-Board": "1"}, {"session": "bend-idle"})[0] == 403)
    check("end: anonymous is refused (403)", req("/api/control/end", {"X-Board": "1"}, {"session": "bend-idle"})[0] == 403)
    check("end: another site is refused (403)", req("/api/control/end", dict(OWN, Origin="https://evil.example"), {"session": "bend-idle"})[0] == 403)
    check("end-check: a stranger is refused (403)", req("/api/control/end-check", {"Tailscale-User-Login": "x@y", "X-Board": "1"}, {"sessions": ["bend-idle"]})[0] == 403)
    check("end: a shell-ish name is refused (400)", req("/api/control/end", OWN, {"session": "bend-idle;kill"})[0] == 400)
    check("end: no such session (404)", req("/api/control/end", OWN, {"session": "no-such-zz"})[0] == 404)
    for key, label in (("busy", "a busy pane (no input box)"), ("dialog", "a dialog-shaped ❯ 1. Yes"), ("spinner", "a running turn with the box drawn"),
                       ("typed", "unsent text in the box"), ("regbusy", "a session the registry calls busy"), ("copy", "a pane in copy mode")):
        name = {"busy": "bend-busy", "dialog": "bend-dialog", "spinner": "bend-spin", "typed": "bend-typed", "regbusy": "bend-regbusy", "copy": "bend-copy"}[key]
        code, out = req("/api/control/end", OWN, {"session": name})
        time.sleep(0.2)
        check(f"end refuses {label} (409), nothing typed, still running", code == 409 and got(F[key]) == "" and alive(F[key]["pid"]), f"{code} {out}")
    scr = t("capture-pane", "-p", "-t", F["typed"]["pane"]).stdout
    check("end: the unsent text is left exactly as it was", "❯ half a thought" in scr and "/exit" not in scr)
    code, out = req("/api/control/end-check", OWN, {"sessions": ["bend-idle", "bend-typed"]})
    check("end-check over HTTP: idle and typed told apart", code == 200 and out["sessions"]["bend-idle"]["idle"] and not out["sessions"]["bend-typed"]["idle"], out)
    t0 = time.time()
    code, out = req("/api/control/end", OWN, {"session": "bend-idle"})
    check("end: the idle Claude is ended and the board says so", code == 200 and out.get("ended") is True and not alive(F["idle"]["pid"]), f"{code} {out}")
    check("end: what reached it was exactly /exit", got(F["idle"]).strip() == "/exit", repr(got(F["idle"])))
    check("end: the tmux session and its shell stay (as /exit leaves them)", t("has-session", "-t", "=bend-idle").returncode == 0)
    check("end: confirmed within a few seconds", time.time() - t0 < 5, f"{time.time() - t0:.1f}s")
    log = open(audit).read() if os.path.exists(audit) else ""
    check("audit: the end and its outcome are logged", "\tend\tbend-idle -> 200 ended" in log and "\tend\tbend-typed -> 409" in log, log[-400:])
    check("end: a session already ended is 404, not a second /exit", req("/api/control/end", OWN, {"session": "bend-idle"})[0] == 404)

    # ---------- a Claude that ignores /exit: the board says so instead of claiming it ended ----------
    stub = start("bend-stuck", "idle")
    os.kill(stub["pid"], 19)  # SIGSTOP: it cannot read /exit
    be.EXIT_WAIT = 1.0
    code, out = be.end("bend-stuck")
    # a stopped process cannot echo the typed text, so the read-back refuses before Enter, or the wait times out
    check("end: never claims ended while the process lives", code in (409, 504) and not out.get("ended") and alive(stub["pid"]), f"{code} {out}")
    os.kill(stub["pid"], 9)

    # ---------- the checks can say NO: take them away and the same panes are ended ----------
    keep = (be.check, be._box_text)
    def no_check(session, expect=""):
        e, err = be.find(session)
        return {"idle": True, "reason": "check removed", "state": "idle", "pid": e["pid"], "pane": e["pane"], "cwd": ""} if e else {"idle": False, "reason": err, "state": "gone"}
    try:
        be.check = no_check
        code, out = be.end("bend-spin")
        check("mutation: with the idle check removed, a running turn IS ended (so its test can fail)", code == 200 and got(F["spinner"]).strip() == "/exit", f"{code} {out}")
        code1, _ = be.end("bend-dialog")
        code2, _ = be.end("bend-typed")
        check("mutation: the same goes for the dialog and the unsent text: they ARE hit", code1 == 200 and code2 == 200 and "/exit" in got(F["dialog"]) and "/exit" in got(F["typed"]))
    finally:
        be.check, be._box_text = keep
except Exception as e:  # a crash must read as a FAIL in tools/selftest, not as fewer passes
    import traceback
    check(f"the test ran to the end (crashed: {type(e).__name__}: {e})", False, traceback.format_exc().splitlines()[-3:])
finally:
    if srv:
        srv.terminate()
        try:
            srv.wait(5)
        except Exception:
            srv.kill()
    subprocess.run(["tmux", "-L", SOCK, "kill-server"], capture_output=True)
    shutil.rmtree(WORK, ignore_errors=True)
sys.exit(1 if fails else 0)
