#!/usr/bin/env python3
"""Reopening a session closed from the board (Nell, 18 Nov: "sometimes I'm left at this computer prompt rather than taken
into the resumed claude cli session"). End types /exit: Claude quits but its tmux session and shell stay. The Open
picker used to call that "running" (its tmux session exists) and attach straight to the bare shell.

Proves, with subprocess stubbed (no tmux, no claude-session is ever run):
- "running" means Claude runs in a pane of that tmux session (pane_current_command claude/node), not that the tmux
  session exists; a tmux session with only a shell left reads "ended"; no tmux session reads neither;
- a tmux failure reads "not running", never "running";
- ensure() reports claude-session's action, and an error (not a crash) when claude-session is missing or hangs."""
import os, subprocess, sys

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "server", "bin"))
import board_control as bc  # noqa: E402

fails = 0
def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1

class R:
    def __init__(self, rc=0, out="", err=""):
        self.returncode, self.stdout, self.stderr = rc, out, err

PANES = ("zz-ended\tbash\n"            # End typed /exit: the shell is left
         "zz-live\tclaude\n"
         "zz-node\tbash\nzz-node\tnode\n"  # Claude in a second pane counts
         "zz-other\tvim\n")
calls = []
def fake(panes=PANES, tmux_rc=0, ensure=None):
    def run(cmd, *a, **k):
        calls.append(cmd)
        if cmd[0] == "projid":
            return R(0, "zz-ended zz-live zz-node zz-other zz-off\n")
        if cmd[0] == "tmux":
            if cmd[1:3] == ["list-panes", "-a"]:
                return R(tmux_rc, panes if tmux_rc == 0 else "", "no server running" if tmux_rc else "")
            raise AssertionError("unexpected tmux call: %r" % (cmd,))
        if os.path.basename(cmd[0]) == "claude-session":
            return ensure(cmd)
        raise AssertionError("unexpected command: %r" % (cmd,))
    return run

real_run, real_meta = bc.subprocess.run, bc.PROJECT_META
real_home = os.environ.get("HOME")
try:
    bc.PROJECT_META = None
    bc.subprocess.run = fake()
    rows = {r["id"]: r for r in bc.projects()[1]["projects"]}
    st = lambda i: (rows[i]["running"], rows[i]["ended"])
    check("an ended session (tmux + shell left, no Claude) is not running, it is ended", st("zz-ended") == (False, True), rows["zz-ended"])
    check("Claude at work in its session reads running", st("zz-live") == (True, False), rows["zz-live"])
    check("Claude in any pane of the session counts (node)", st("zz-node") == (True, False), rows["zz-node"])
    check("a session running something else is ended, not running", st("zz-other") == (False, True), rows["zz-other"])
    check("no tmux session: neither running nor ended", st("zz-off") == (False, False), rows["zz-off"])
    check("ad-hoc is still listed", "ad-hoc" in rows)
    check("one tmux call for every project", sum(1 for c in calls if c[0] == "tmux") == 1, calls)

    bc.subprocess.run = fake(tmux_rc=1)
    rows = {r["id"]: r for r in bc.projects()[1]["projects"]}
    check("tmux has no server: nothing reads running", not any(r["running"] or r["ended"] for r in rows.values()), rows)

    def gone(cmd):
        raise FileNotFoundError(2, "No such file or directory", "claude-session")
    bc.subprocess.run = fake(ensure=gone)
    code, out = bc.ensure("zz-ended")
    check("ensure: claude-session missing is an error answer, not a crash", code == 500 and not out["ok"] and "not installed" in out["error"], (code, out))

    def hang(cmd):
        raise subprocess.TimeoutExpired(cmd, 60)
    bc.subprocess.run = fake(ensure=hang)
    code, out = bc.ensure("zz-ended")
    check("ensure: claude-session hanging is an error answer, not a crash", code == 500 and not out["ok"], (code, out))

    bc.subprocess.run = fake(ensure=lambda cmd: R(0, '{"project": "zz-ended", "ok": true, "action": "relaunched", "alive": true}\n'))
    code, out = bc.ensure("zz-ended")
    check("ensure: an ended session is relaunched and says so", code == 200 and out == {"ok": True, "session": "zz-ended", "action": "relaunched"}, (code, out))
    bc.subprocess.run = fake(ensure=lambda cmd: R(0, '{"project": "zz-live", "ok": true, "action": "alive", "alive": true}\n'))
    check("ensure: a running session answers alive", bc.ensure("zz-live")[1].get("action") == "alive")
    bc.subprocess.run = fake(ensure=lambda cmd: R(1, '{"ok": false, "error": "unknown project"}\n'))
    code, out = bc.ensure("plain-tmux")
    check("ensure: not a project is refused (the terminal still opens, as before)", code == 500 and not out["ok"], (code, out))
    check("ensure: a bad name never reaches claude-session", bc.ensure("a;b")[0] == 400)

    # a board with a throwaway HOME (every test board) never runs the real claude-session, which drives real tmux
    import tempfile
    fake_home = tempfile.mkdtemp(prefix="reopen-home-")
    os.environ["HOME"] = fake_home
    calls.clear()
    bc.subprocess.run = fake(ensure=lambda cmd: R(0, '{"ok": true, "action": "relaunched"}\n'))
    code, out = bc.ensure("my-app")
    check("throwaway HOME: the real claude-session is never run", code == 500 and not out["ok"] and not calls, (code, out, calls))
    os.makedirs(os.path.join(fake_home, ".local", "bin"))
    stub = os.path.join(fake_home, ".local", "bin", "claude-session")
    open(stub, "w").write("#!/bin/sh\n"); os.chmod(stub, 0o755)
    code, out = bc.ensure("zz-ended")
    check("throwaway HOME: its own stub claude-session is used", code == 200 and calls and calls[-1][0] == stub, (code, calls))
    import shutil
    shutil.rmtree(fake_home, ignore_errors=True)
finally:
    bc.subprocess.run, bc.PROJECT_META = real_run, real_meta
    if real_home is not None:
        os.environ["HOME"] = real_home
print("FAIL: %d check(s)" % fails if fails else "OK: all reopen checks passed")
sys.exit(1 if fails else 0)
