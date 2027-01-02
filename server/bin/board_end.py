"""board_end: end a Claude session from the board, gracefully (0.29.0, owner only).

Ending a session means typing `/exit` + Enter into its Claude pane, exactly as the owner would at the keyboard: the
conversation is saved, the tmux session and its shell stay, and opening the project again (`claude-session ensure`,
its launcher, the board's Open picker) picks the conversation back up with --continue.

It is only ever typed into a Claude that is idle at its empty input box. Every one of these must hold, checked
again immediately before the keys go in, and the typed text is read back before Enter is pressed:

  * exactly one live Claude process in Claude's session registry belongs to this tmux session, its pane is one of
    that session's panes (asked of tmux, not taken from the registry's own spelling), and the process runs inside
    that pane (its parent chain reaches the pane's shell);
  * the registry says "idle" (not busy, waiting on the owner, or running a shell command);
  * the pane is not in copy mode (keys would go to tmux's scroll-back, not to Claude);
  * the screen's bottom shows the input box: a `❯` line with the box's `─` rule directly above it and another
    rule below (a trust, permission or choice dialog also draws `❯ 1. Yes`, but not inside the rules);
  * no turn is running ("esc to interrupt" is not on screen);
  * the box is empty: anything typed and not yet sent refuses. Claude's own greyed suggestion (drawn dim) is not
    typed text and does not count.

Routes (dispatched by board_control.handle_post, behind its owner gate, same-origin check and audit):
  POST /api/control/end        {session}           -> 200 {ok, ended:true} | 409 refused | 504 sent, not confirmed
  POST /api/control/end-check  {sessions:[...]}    -> {ok, sessions:{name: {idle, reason, state, dirty, ...}}}
"""
import glob
import json
import os
import re
import subprocess
import threading
import time

import board_util

SESSION_RE = board_util.SESSION_RE
EXIT_WAIT = float(os.environ.get("BOARD_END_WAIT", 12))   # seconds to wait for the Claude process to go
_LOCKS = {}
_LOCKS_GUARD = threading.Lock()
SGR = re.compile(r"\x1b\[([0-9;:]*)m")
ANY_ESC = re.compile(r"\x1b(\[[0-9;:?]*[ -/]*[@-~]|\][^\x07\x1b]*(\x07|\x1b\\)|[@-Z\\-_])")
BLANK = " \t "


def tmux(*args):
    """tmux, on the board's server; BOARD_TMUX_SOCKET points tests at a throwaway server (`tmux -L <name>`)."""
    sock = os.environ.get("BOARD_TMUX_SOCKET")
    cmd = ["tmux"] + (["-L", sock] if sock else []) + list(args)
    return subprocess.run(cmd, capture_output=True, text=True, timeout=5)


def _registry_dir():
    return os.environ.get("CLAUDE_SESSIONS_DIR") or os.path.expanduser("~/.claude/sessions")


def _alive(pid):
    return pid > 0 and os.path.exists(f"/proc/{pid}")


def _ppid(pid):
    try:
        with open(f"/proc/{pid}/stat") as f:
            return int(f.read().rsplit(")", 1)[1].split()[1])
    except (OSError, ValueError, IndexError):
        return 0


def _start_time(pid):
    """The process's start time in clock ticks (/proc/<pid>/stat field 22), which the registry records as procStart."""
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().rsplit(")", 1)[1].split()[19]
    except (OSError, IndexError):
        return ""


def _inside(pid, pane_pid):
    """True when process `pid` is the pane's own process or runs under it."""
    for _ in range(40):
        if pid == pane_pid:
            return True
        if pid <= 1:
            return False
        pid = _ppid(pid)
    return False


def _session_panes(session):
    r = tmux("list-panes", "-s", "-t", "=" + session, "-F", "#{pane_id}\t#{pane_pid}\t#{pane_in_mode}\t#{synchronize-panes}")
    if r.returncode:
        return None
    out = {}
    for line in r.stdout.splitlines():
        bits = line.split("\t")
        if len(bits) == 4 and bits[0].startswith("%"):
            out[bits[0]] = {"pane_pid": int(bits[1] or 0), "in_mode": bits[2] == "1", "sync": bits[3] == "1"}
    return out


def find(session):
    """(entry, error) for the one live Claude of this tmux session. entry: pid, pane, status, cwd."""
    panes = _session_panes(session)
    if panes is None:
        return None, "no tmux session called that"
    hits = []
    for f in glob.glob(os.path.join(_registry_dir(), "*.json")):
        try:
            with open(f) as fh:
                e = json.load(fh)
            pid = int(e.get("pid") or 0)
        except (OSError, ValueError, TypeError):
            continue
        t = str(e.get("tmux") or "")
        if "%" not in t or not _alive(pid) or (e.get("kind") and e.get("kind") != "interactive"):
            continue
        if e.get("procStart") and str(e["procStart"]) != _start_time(pid):
            continue  # a stale entry whose pid now belongs to another process
        pane = "%" + t.rsplit("%", 1)[1]
        if pane in panes:
            hits.append({"pid": pid, "pane": pane, "status": str(e.get("status") or ""), "cwd": str(e.get("cwd") or ""),
                         "pane_pid": panes[pane]["pane_pid"], "in_mode": panes[pane]["in_mode"], "sync": panes[pane]["sync"]})
    if not hits:
        return None, "no running Claude in that tmux session"
    if len(hits) > 1:
        return None, "more than one Claude runs in that tmux session; end it from its terminal"
    return hits[0], None


def _plain(line):
    return ANY_ESC.sub("", line)

plain = _plain  # public name for other modules; the underscore name stays for tests


def _sgr_attrs(params):
    """The attribute codes of one SGR sequence, without the colour values that follow 38/48/58: a `2` inside
    `38;2;r;g;b` or `38;5;2` is a colour, not dim. Colon forms (`38:2::r:g:b`) are one parameter each."""
    ps = params.split(";") if params else ["0"]
    out, i = [], 0
    while i < len(ps):
        c = ps[i].split(":")[0] or "0"
        if c in ("38", "48", "58") and ":" not in ps[i]:
            i += 3 if i + 1 < len(ps) and ps[i + 1] == "5" else 5 if i + 1 < len(ps) and ps[i + 1] == "2" else 1
            continue
        if c not in ("38", "48", "58"):
            out.append(c)
        i += 1
    return out


def _typed(line):
    """The text on a line that is drawn normally: dim spans (Claude's greyed suggestion) are dropped."""
    out, dim, pos = [], False, 0
    for m in SGR.finditer(line):
        if not dim:
            out.append(line[pos:m.start()])
        for c in _sgr_attrs(m.group(1)):
            if c == "2":
                dim = True
            elif c in ("0", "22"):
                dim = False
        pos = m.end()
    if not dim:
        out.append(line[pos:])
    return _plain("".join(out))


BACKGROUND = re.compile(r"\bbackground\b|\b\d+ (shells?|tasks?|agents?|monitors?)\b|^\s*[◯◉●]\s+\S", re.I)


def _box(raw, plain):
    """(first line, closing rule line) of the input box at the bottom of the screen, or (None, None)."""
    box = None
    for i in range(len(raw) - 1, max(0, len(raw) - 14) - 1, -1):
        if plain[i].startswith("❯") and i > 0 and plain[i - 1].strip().startswith("─"):
            box = i
            break
    if box is None:
        return None, None
    for j in range(box + 1, min(len(raw), box + 12)):
        if plain[j].strip().startswith("─"):
            return box, j
    return box, None


def screen(pane, expect=""):
    """(ok, reason, typed) from what the pane shows: ok only for Claude's idle input box holding exactly `expect`
    (empty: nothing typed; Claude's greyed suggestion does not count). With `expect`, the box must hold that text
    and nothing else, dim or not."""
    r = tmux("capture-pane", "-p", "-e", "-t", pane)
    if r.returncode:
        return False, "could not read its screen", ""
    raw = r.stdout.rstrip("\n").split("\n")
    plain = [_plain(l) for l in raw]
    if any("esc to interrupt" in l for l in plain[-30:]):
        return False, "a turn is running", ""
    box, end = _box(raw, plain)
    if box is None:
        return False, "its input box is not on screen (a dialog, a menu or a question is showing)", ""
    if end is None:
        return False, "its input box is not on screen (no closing rule)", ""
    if any(BACKGROUND.search(l) for l in plain[end + 1:]):
        return False, "it has background work running (helpers, shells or tasks under its input box)", ""
    if expect:
        whole = " ".join(x.strip(BLANK) for x in [plain[box][1:]] + plain[box + 1:end]).strip(BLANK)
        if whole != expect:
            return False, "its input box does not hold exactly " + expect, whole
        return True, "holds " + expect, ""
    first = _typed(raw[box])[1:]  # past the ❯
    typed = " ".join(x.strip(BLANK) for x in [first] + [_typed(l) for l in raw[box + 1:end]]).strip(BLANK)
    if typed:
        return False, "it has unsent text in its input box", typed
    return True, "idle at its input box", ""


STATUS_SAYS = {"busy": "it is working", "waiting": "it is waiting on you", "shell": "it is running a shell command"}


def check(session, expect=""):
    """Read-only: is this session safe to end right now? -> dict(idle, reason, state, entry). With `expect`, the
    same test with that text (and only it) in the box: the last look before Enter."""
    if not SESSION_RE.match(session or ""):
        return {"idle": False, "reason": "bad session name", "state": "bad"}
    e, err = find(session)
    if not e:
        return {"idle": False, "reason": err, "state": "gone"}
    st = e["status"]
    out = {"idle": False, "state": st or "unknown", "pid": e["pid"], "pane": e["pane"], "cwd": e["cwd"]}
    if st and st != "idle":
        out["reason"] = STATUS_SAYS.get(st, "it is " + st)
        out["state"] = {"busy": "working", "waiting": "needs-input", "shell": "working"}.get(st, st)
        return out
    if not _inside(e["pid"], e["pane_pid"]):
        out["reason"] = "its Claude process is not running in that pane"
        return out
    if e["in_mode"]:
        out["reason"] = "its terminal is scrolled back (copy mode); press q there first"
        return out
    if e["sync"]:
        out["reason"] = "its tmux window has synchronize-panes on, so keys would reach other panes too"
        return out
    ok, why, typed = screen(e["pane"], expect)
    out["reason"] = why
    if typed:
        out["state"] = "typed"
    elif not ok:
        out["state"] = "needs-input" if "dialog" in why else "working" if ("turn" in why or "background" in why) else out["state"]
    out["idle"] = ok
    if ok:
        out["state"] = "idle"
    return out


def dirty(cwd):
    """Uncommitted changes where the session works (git status --porcelain), and in the repo's other worktrees
    that live inside that folder (a session's helper worktrees, .claude/worktrees/*). None when not a git repo."""
    if not cwd or not os.path.isdir(cwd):
        return None

    def count(path):
        r = subprocess.run(["git", "--no-optional-locks", "-C", path, "status", "--porcelain"], capture_output=True, text=True, timeout=8)
        return len([l for l in r.stdout.splitlines() if l.strip()]) if r.returncode == 0 else None
    try:
        n = count(cwd)
        if n is None:
            return None
        top = subprocess.run(["git", "-C", cwd, "rev-parse", "--show-toplevel"], capture_output=True, text=True, timeout=5).stdout.strip()
        wl = subprocess.run(["git", "-C", cwd, "worktree", "list", "--porcelain"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    top = os.path.realpath(top or cwd)
    trees = []
    for line in wl.splitlines():
        if not line.startswith("worktree "):
            continue
        p = os.path.realpath(line[9:])
        if p == top or not p.startswith(top + os.sep) or not os.path.isdir(p) or len(trees) >= 12:
            continue
        try:
            k = count(p)
        except (OSError, subprocess.SubprocessError):
            k = None
        if k:
            trees.append({"path": os.path.relpath(p, top), "dirty": k})
    return {"dirty": n, "worktrees": trees, "path": cwd.replace(os.path.expanduser("~"), "~", 1)}


def end_check(sessions):
    if not isinstance(sessions, list) or len(sessions) > 60:
        return 400, {"ok": False, "error": "sessions must be a list of up to 60 names"}
    out = {}
    for s in sessions:
        s = str(s or "")
        if not SESSION_RE.match(s):
            continue
        c = check(s)
        d = dirty(c.pop("cwd", "")) if c.get("pid") else None
        c.pop("pid", None)
        c.pop("pane", None)
        c["dirty"] = d["dirty"] if d else 0
        c["worktrees"] = d["worktrees"] if d else []
        c["path"] = d["path"] if d else ""
        c["git"] = d is not None
        out[s] = c
    return 200, {"ok": True, "sessions": out}


def _lock(session):
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(session, threading.Lock())


def end(session):
    """Type /exit + Enter into the session's Claude, if (and only if) it is idle at an empty input box."""
    if not SESSION_RE.match(session or ""):
        return 400, {"ok": False, "error": "bad session name"}
    lk = _lock(session)
    if not lk.acquire(blocking=False):
        return 409, {"ok": False, "error": "already being ended"}
    try:
        c = check(session)
        if c.get("state") == "gone":
            return 404, {"ok": False, "error": c["reason"]}
        if not c["idle"]:
            return 409, {"ok": False, "error": "not ended: " + c["reason"], "state": c.get("state")}
        pane, pid = c["pane"], c["pid"]
        # the race between checking and typing: look once more, as close to the keys as possible
        again = check(session)
        if not again["idle"] or again.get("pane") != pane or again.get("pid") != pid:
            return 409, {"ok": False, "error": "not ended: " + (again.get("reason") or "it changed while checking")}
        a = tmux("send-keys", "-t", pane, "-l", "--", "/exit")
        if a.returncode:
            return 500, {"ok": False, "error": a.stderr.strip()[:200]}
        # The last look before Enter: the whole idle test again (registry idle, no turn started meanwhile by a
        # handoff or a wake-up, no dialog, no background work), with exactly "/exit" in the box and nothing else.
        last = {"idle": False, "reason": "no answer"}
        for _ in range(10):
            time.sleep(0.12)
            last = check(session, expect="/exit")
            if last["idle"] and last.get("pane") == pane and last.get("pid") == pid:
                break
        if not (last["idle"] and last.get("pane") == pane and last.get("pid") == pid):
            seen = _box_text(pane)
            if seen.endswith("/exit"):
                tmux("send-keys", "-t", pane, *(["BSpace"] * 5))  # take back only what this typed
                left = ""
            else:
                left = "; /exit may still be in its input box, look at its terminal" if "/exit" in seen else ""
            return 409, {"ok": False, "error": "not ended: " + last.get("reason", "it changed") + " after typing /exit, so Enter was not pressed" + left}
        b = tmux("send-keys", "-t", pane, "Enter")
        if b.returncode:
            return 500, {"ok": False, "error": b.stderr.strip()[:200]}
        deadline = time.time() + EXIT_WAIT
        while time.time() < deadline:
            if not _alive(pid):
                return 200, {"ok": True, "ended": True, "session": session}
            time.sleep(0.2)
        return 504, {"ok": False, "ended": False, "sent": True,
                     "error": f"/exit was sent but Claude was still running after {int(EXIT_WAIT)} s; look at its terminal"}
    finally:
        lk.release()


def _box_text(pane):
    r = tmux("capture-pane", "-p", "-e", "-t", pane)
    if r.returncode:
        return ""
    raw = r.stdout.rstrip("\n").split("\n")
    plain = [_plain(l) for l in raw]
    for i in range(len(raw) - 1, max(0, len(raw) - 16) - 1, -1):
        if plain[i].startswith("❯") and i > 0 and plain[i - 1].strip().startswith("─"):
            return plain[i][1:].strip(BLANK)
    return ""


# ---------------------------------------------------------------------------------------------------------------
# The page's half: served only to the owner, after board_control's script (board_control.CONTROL_JS ends with it).
# It adds window.boardControl.end(tmux) and .endIdle(), the confirm sheet, the bulk sheet, the row menu
# (right-click, or a long press on a touch screen) and an End button on full session cards. It never says "ended"
# before @@HOST@@ confirmed the Claude process exited.
END_JS = r"""<style>
.es-ovl{position:fixed;inset:0;z-index:var(--z-dialog,99500);display:flex;justify-content:center;align-items:center;padding:16px;background:var(--scrim,rgba(0,0,0,.5));-webkit-backdrop-filter:blur(3px);backdrop-filter:blur(3px);animation:ovlin var(--d2,.2s) ease-out}
.es-ovl[hidden]{display:none}
.es-dlg:focus{outline:0}.es-dlg{width:min(560px,100%);max-height:min(640px,100%);display:flex;flex-direction:column;background:var(--panel,#111827);color:var(--fg,#e5ecf5);border:1px solid var(--line2,#2a3550);border-radius:var(--r4,16px);box-shadow:var(--e3,0 20px 50px rgba(0,0,0,.5));overflow:hidden;animation:dlgin var(--d2,.2s) var(--spring,ease)}
.es-dlg .es-ic{flex:none;display:flex;color:var(--need,#f43f5e);padding-right:8px}
.es-bd{padding:12px 18px 10px;overflow-y:auto;overscroll-behavior:contain;font-size:14px;line-height:1.45;color:var(--fg2,#c4cede)}
.es-bd p{margin:6px 0}
.es-st{display:flex;align-items:center;gap:8px;margin:10px 0 4px;padding:9px 12px;border-radius:var(--r3,12px);border:1px solid var(--line,#1f2a3d);background:var(--panel2,#0f172a);font-weight:600;color:var(--fg,#e5ecf5)}
.es-st i{flex:none;width:9px;height:9px;border-radius:50%;background:var(--mut,#8b9bb4)}
.es-st.ok i{background:var(--work,#22c55e)}.es-st.no{border-color:var(--need,#f43f5e)}.es-st.no i{background:var(--need,#f43f5e)}
.es-st.wait i{background:none;width:12px;height:12px;border:2px solid var(--line2,#2a3550);border-top-color:var(--fg,#fff);animation:spin .7s linear infinite}
.es-warn{margin:8px 0 2px;padding:8px 12px;border-radius:var(--r3,12px);background:color-mix(in srgb,var(--warn,#f59e0b) 14%,transparent);color:var(--fg,#e5ecf5);font-size:13px}
.es-warn b{color:var(--warn,#f59e0b)}
.es-ft{display:flex;gap:10px;align-items:center;padding:12px 18px calc(14px + env(safe-area-inset-bottom));border-top:1px solid var(--line,#1f2a3d)}
.es-ft .es-sp{flex:1}
.es-b{min-height:44px;padding:0 18px;border-radius:var(--rf,999px);border:1px solid var(--line2,#2a3550);background:var(--panel2,#0f172a);color:var(--fg,#e5ecf5);font:650 14px var(--ui,system-ui,sans-serif);cursor:pointer}
.es-b:hover{border-color:var(--accent,#38bdf8)}.es-b:focus-visible{outline:2px solid var(--accent,#38bdf8);outline-offset:2px}
.es-b.go{background:var(--need,#e11d48);border-color:transparent;color:#fff}
.es-b[disabled]{opacity:.45;cursor:default}
.es-b.ln{min-height:34px;padding:0 12px;font-size:12.5px}
.es-tools{display:flex;gap:8px;align-items:center;margin:4px 0 8px;font-size:12.5px;color:var(--mut,#8b9bb4)}
.es-tools span{flex:1}
.es-list{display:flex;flex-direction:column;gap:2px}
.es-row{display:flex;align-items:center;gap:12px;padding:8px 10px;min-height:52px;border-radius:var(--r2,10px);cursor:pointer}
.es-row:hover{background:var(--hover,rgba(255,255,255,.04))}
.es-row.off{cursor:default;opacity:.6}
.es-row input{flex:none;width:22px;height:22px;margin:0;accent-color:var(--need,#e11d48);cursor:inherit}
.es-row .es-n{min-width:0;flex:1;display:flex;flex-direction:column}
.es-row .es-n b{font-weight:620;font-size:14px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:var(--fg,#e5ecf5)}
.es-row .es-n span{font-size:12px;color:var(--mut,#8b9bb4);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.es-row .es-n span.dt{color:var(--warn,#f59e0b)}
.es-row .es-r{flex:none;font-size:12px;font-weight:650;color:var(--mut,#8b9bb4);text-align:right;max-width:46%;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.es-r.idle{color:var(--work,#22c55e)}.es-r.working{color:var(--work,#22c55e)}.es-r.needs-input,.es-r.typed,.es-r.no{color:var(--need,#f43f5e)}.es-r.done{color:var(--fg,#e5ecf5)}
.es-r.run::before{content:"";display:inline-block;vertical-align:-2px;width:11px;height:11px;margin-right:6px;border-radius:50%;border:2px solid var(--line2,#2a3550);border-top-color:var(--fg,#fff);animation:spin .7s linear infinite}
.es-menu{position:fixed;z-index:99400;min-width:210px;padding:6px;background:var(--panel,#111827);border:1px solid var(--line2,#2a3550);border-radius:var(--r3,12px);box-shadow:var(--e3,0 20px 50px rgba(0,0,0,.5));animation:dlgin var(--d1,.12s) ease-out}
.es-menu[hidden]{display:none}
.es-menu .es-mh{padding:6px 10px 8px;margin-bottom:4px;border-bottom:1px solid var(--line,#1f2a3d);font-size:12px;font-weight:650;color:var(--mut,#8b9bb4);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.es-menu button{display:flex;align-items:center;gap:10px;width:100%;min-height:38px;padding:0 10px;border:0;border-radius:var(--r2,8px);background:none;color:var(--fg,#e5ecf5);font:500 14px var(--ui,system-ui,sans-serif);text-align:left;cursor:pointer}
.es-menu button:hover,.es-menu button:focus-visible{background:color-mix(in srgb,var(--accent,#38bdf8) 16%,transparent);outline:0}
.es-menu .es-hr{height:1px;margin:5px 10px;background:var(--line,#1f2a3d)}.es-menu button.ask{font-weight:650;color:var(--accent,#38bdf8)}
.es-menu button.bad{color:var(--need,#f43f5e)}
.srow.es-gone,.card.es-gone{opacity:.42;filter:grayscale(1);pointer-events:none;transition:opacity var(--d2,.2s)}
.ctl-row .es-cb{color:var(--need,#f43f5e)}
@media (max-width:699px),(pointer:coarse){
 .es-ovl{align-items:flex-end;padding:0}
 .es-dlg{width:100%;max-height:88vh;border-radius:var(--r4,18px) var(--r4,18px) 0 0;border-bottom:0;animation:esup var(--d2,.22s) var(--spring,ease)}
 .es-b{min-height:50px;font-size:15px;flex:1}.es-ft .es-sp{display:none}.es-b.ln{flex:none;min-height:40px}
 .es-row{min-height:58px;gap:10px;padding:8px 4px}.es-row input{width:26px;height:26px}.es-row .es-r{max-width:30%;font-size:11.5px}.es-b.go{white-space:nowrap}.es-tools .es-cnt{min-width:0}
 .es-menu{left:0!important;right:0;top:auto!important;bottom:0;border-radius:var(--r4,18px) var(--r4,18px) 0 0;padding:8px 8px calc(10px + env(safe-area-inset-bottom))}
 .es-menu button{min-height:50px;font-size:15.5px}
}
@media (max-width:359px){.es-ft{flex-direction:column-reverse;align-items:stretch;padding-left:14px;padding-right:14px}.es-ft .es-b{flex:none;width:100%;min-width:0;padding:0 12px}.es-bd{padding-left:14px;padding-right:14px}.es-dlg{min-width:0;overflow-x:hidden}}
@keyframes esup{from{transform:translateY(30px);opacity:0}}
</style>
<script>
(function(){
'use strict';
var A=window.boardApp;if(!A)return;
var esc=A.esc,PWR='<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" aria-hidden="true"><path d="M12 3.5v8M7.2 6.6a7 7 0 1 0 9.6 0"/></svg>';
function api(p,b){return window.boardApi(p,b,{err:'HTTP '})}
var toast=window.boardSafeToast;
function buzz(p){try{window.boardBuzz&&window.boardBuzz(p)}catch(e){}}
function tmuxOf(s){return String(s&&s.tmux||'').split(':')[0]}
function okName(t){return /^[A-Za-z0-9._-]{1,80}$/.test(t||'')}
function list(){var seen={},o=[];A.state().sessions.forEach(function(s){var t=tmuxOf(s);if(okName(t)&&!seen[t]){seen[t]=1;o.push(s)}});return o}
function byTmux(t){var hit=null;A.state().sessions.forEach(function(s){if(!hit&&tmuxOf(s)===t)hit=s});return hit}
function nameOf(s,t){return s?(A.nm?A.nm(s):String(s.label||s.project).replace(/^[^ ]+ /,'')):t}
function plural(n,w){return n+' '+w+(n===1?'':'s')}
function dirtyText(r){var n=r.dirty||0,w=(r.worktrees||[]).reduce(function(a,x){return a+(x.dirty||0)},0);if(!n&&!w)return '';
  return (n?plural(n,'uncommitted change'):'')+(n&&w?', ':'')+(w?plural(w,'change')+' in '+plural((r.worktrees||[]).length,'helper worktree'):'')}
/* sessions @@HOST@@ confirmed ended, by the board's session id (not the tmux name: reopening the project reuses
   that name for a new, live session): greyed until the live stream drops them, then forgotten */
var gone={};
function markGone(){var live={};A.state().sessions.forEach(function(s){live[s.id]=1});Object.keys(gone).forEach(function(id){if(!live[id])delete gone[id]});
  Array.prototype.forEach.call(document.querySelectorAll('.srow,.card'),function(e){var on=!!gone[e.dataset.id];if(e.classList.contains('es-gone')!==on)e.classList.toggle('es-gone',on)})}
A.on(function(){setTimeout(markGone,0)});
function helpers(s){return s&&s.helpers?s.helpers.filter(function(h){return !h.stale}).length:0}
function ended(t){var s=byTmux(t);if(s)gone[s.id]=Date.now();markGone();try{document.dispatchEvent(new CustomEvent('board:session-ended',{detail:{session:t}}))}catch(e){}}
function why(j){var e=String(j&&j.error||'refused');return e.replace(/^not ended: /,'')}

/* ---------- the sheet: one at a time; Enter confirms, Esc (or Back) cancels ---------- */
var ovl=document.createElement('div');ovl.className='es-ovl';ovl.id='endsheet';ovl.hidden=true;
ovl.innerHTML='<div class="es-dlg" tabindex="-1" role="dialog" aria-modal="true" aria-labelledby="es-h"><div class="pbar"><button class="pb-i es-x" type="button" data-bm-x aria-label="Close"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button><div class="pb-t"><h3 id="es-h"></h3></div><div class="pb-a"><span class="es-ic">'+PWR+'</span></div></div><div class="es-bd"></div>'+
  '<div class="es-ft"><button type="button" class="es-b" data-es="cancel">Cancel</button><span class="es-sp"></span><button type="button" class="es-b go" data-es="go" disabled>End session</button></div></div>';
document.body.appendChild(ovl);
var DLG=ovl.querySelector('.es-dlg'),H=ovl.querySelector('#es-h'),B=ovl.querySelector('.es-bd'),GO=ovl.querySelector('[data-es=go]'),CANCEL=ovl.querySelector('[data-es=cancel]'),cur=null;
function foot(m){CANCEL.hidden=m!=='ask';GO.hidden=m==='done'}  /* 0.69.0: a confirm is Cancel + a named action; once it runs or has run, the way out is the X */
function show(){if(!ovl.hidden)return;ovl.hidden=false;try{window.boardModal.open(ovl,{close:close,scrim:false})}catch(e){}}  /* a click outside does not dismiss it: it names a destructive action */
function hide(){ovl.hidden=true;if(cur&&cur.onclose)try{cur.onclose()}catch(e){}cur=null}
function close(){if(ovl.hidden)return;hide();try{window.boardModal.shut(ovl)}catch(e){}}
ovl.addEventListener('click',function(ev){var b=ev.target.closest('[data-es]');if(!b||b.disabled)return;var a=b.dataset.es;
  if(a==='cancel')close();else if(cur&&cur.act)cur.act(a,b)});
ovl.addEventListener('change',function(ev){if(cur&&cur.change)cur.change(ev)});
document.addEventListener('keydown',function(ev){if(ovl.hidden)return;
  if(ev.key==='Escape'){ev.preventDefault();ev.stopImmediatePropagation();close();return}
  /* Enter confirms wherever the focus is (Space still presses a focused All, None or Cancel); on "Check again" it checks */
  if(ev.key==='Enter'&&!ev.isComposing&&!ev.shiftKey&&!ev.ctrlKey&&!ev.altKey&&!ev.metaKey){var f=document.activeElement;
    ev.preventDefault();ev.stopImmediatePropagation();if(f&&f.dataset&&f.dataset.es==='again'){f.click();return}if(!GO.disabled)GO.click();return}
  ev.stopImmediatePropagation()},true);  /* the board's own single-letter keys stay off while the sheet is up */

/* ---------- one session ---------- */
function one(t){if(!okName(t))return;closeMenu();var s=byTmux(t),nm=nameOf(s,t),busy=false,ok=false;
  var me=cur={act:function(a){if(a==='go'&&ok&&!busy)go();else if(a==='again')check()}};
  H.textContent='End '+nm+'?';GO.textContent='End session';GO.disabled=true;CANCEL.textContent='Cancel';foot('ask');
  B.innerHTML='<p>Types <b>/exit</b> into its terminal, as if you had. The conversation is kept: opening the project again picks it up where it left off.</p><div class="es-st wait"><i></i><span>Checking it is idle…</span></div><div class="es-more"></div>';
  show();DLG.focus();
  var st=B.querySelector('.es-st'),more=B.querySelector('.es-more');
  function say(cls,tx){st.className='es-st '+cls;st.lastChild.textContent=tx}
  function check(){ok=false;GO.disabled=true;say('wait','Checking it is idle…');more.innerHTML='';
    api('/api/control/end-check',{sessions:[t]}).then(function(j){if(cur!==me)return;
      var r=j.ok&&j.sessions&&j.sessions[t];if(!r){say('no','Could not check: '+(j.error||'no answer'));return}
      var dt=dirtyText(r),hn=helpers(byTmux(t));if(dt)more.innerHTML='<div class="es-warn"><b>'+esc(dt)+'</b> in '+esc(r.path||'its folder')+'. They stay on disk; nothing is lost.</div>';
      if(hn)more.insertAdjacentHTML('beforeend','<div class="es-warn"><b>'+plural(hn,'helper')+' still running</b>: ending the session stops '+(hn===1?'it':'them')+'.</div>');
      if(r.idle){ok=true;say('ok','Idle at its input box: safe to end.');GO.disabled=false;GO.focus()}
      else{say('no','Not now: '+r.reason+'.');more.insertAdjacentHTML('beforeend','<p style="margin-top:10px"><button type="button" class="es-b ln" data-es="again">Check again</button></p>')}
    },function(){say('no','Could not check: Claude Control unreachable')})}
  function go(){busy=true;GO.disabled=true;GO.textContent='Ending…';say('wait','Typing /exit, then waiting for it to close…');buzz(12);
    api('/api/control/end',{session:t}).then(function(j){busy=false;
      if(j.ok&&j.ended){ended(t);if(cur===me)close();buzz([12,40,12]);toast('Ended '+nm+'. Its conversation is saved.',{kind:'ok'});return}
      if(cur!==me){toast(j.sent?nm+': /exit sent but it has not closed yet; look at its terminal':'Not ended: '+nm+': '+why(j),{kind:'err'});return}
      GO.textContent='End session';
      if(j.sent){say('no',why(j));toast(nm+': /exit sent but it has not closed yet; look at its terminal',{kind:'err'});return}
      say('no','Not ended: '+why(j)+'.');toast('Not ended: '+nm+': '+why(j),{kind:'err'});
      more.insertAdjacentHTML('beforeend','<p style="margin-top:10px"><button type="button" class="es-b ln" data-es="again">Check again</button></p>')},
      function(){busy=false;if(cur!==me){toast('Claude Control unreachable: '+nm+' not confirmed ended',{kind:'err'});return}GO.textContent='End session';say('no','Claude Control unreachable: nothing was confirmed');GO.disabled=false})}
  check()}

/* ---------- several: every session, the idle ones ticked ---------- */
function bulk(){closeMenu();var L=list(),res={},state={},running=false,done=false;
  var me=cur={act:function(a){if(a==='go'){if(done){close();return}if(!running)run()}else if(a==='all')setAll(true);else if(a==='none')setAll(false)},
    change:function(){count()}};
  H.textContent='End idle sessions';CANCEL.textContent='Cancel';GO.disabled=true;GO.textContent='End sessions';foot('ask');
  if(!L.length){B.innerHTML='<p>No session with a terminal is running.</p>';show();return}
  B.innerHTML='<p>Ticked sessions get <b>/exit</b>, one after another. Busy ones and ones waiting on you are left alone; conversations are kept.</p>'+
    '<div class="es-tools"><span class="es-cnt">Checking '+plural(L.length,'session')+'…</span><button type="button" class="es-b ln" data-es="all">All idle</button><button type="button" class="es-b ln" data-es="none">None</button></div><div class="es-list" role="group" aria-label="Sessions"></div>';
  var box=B.querySelector('.es-list'),cnt=B.querySelector('.es-cnt');
  L.forEach(function(s){var t=tmuxOf(s),r=document.createElement('label');r.className='es-row off';r.dataset.t=t;
    r.innerHTML='<input type="checkbox" disabled><span class="es-n"><b></b><span>checking…</span></span><span class="es-r run"></span>';
    r.querySelector('b').textContent=nameOf(s,t);box.appendChild(r)});
  show();DLG.focus();
  function row(t){return box.querySelector('.es-row[data-t="'+t+'"]')}
  function boxes(){return Array.prototype.slice.call(box.querySelectorAll('.es-row'))}
  function picked(){return boxes().filter(function(r){var i=r.querySelector('input');return i.checked&&!i.disabled}).map(function(r){return r.dataset.t})}
  function count(){if(running||done)return;var n=picked().length;GO.disabled=!n;GO.textContent=n?'End '+plural(n,'session'):'End sessions'}
  function setAll(on){if(running||done)return;boxes().forEach(function(r){var i=r.querySelector('input');if(!i.disabled)i.checked=on});count()}
  function setRow(t,cls,tx){var r=row(t);if(!r)return;var e=r.querySelector('.es-r');e.className='es-r '+cls;e.textContent=tx;e.title=tx}
  api('/api/control/end-check',{sessions:L.map(tmuxOf)}).then(function(j){if(cur!==me)return;if(!j.ok){cnt.textContent='Could not check: '+(j.error||'no answer');return}
    var idle=0;L.forEach(function(s){var t=tmuxOf(s),r=(j.sessions||{})[t]||{idle:false,reason:'no answer',state:'no'},el=row(t),i=el.querySelector('input'),sub=el.querySelector('.es-n span');res[t]=r;
      var hn=helpers(s);if(r.idle&&hn){r.reason=plural(hn,'helper')+' running: not ticked, ending stops '+(hn===1?'it':'them')}
      if(r.idle){idle++;i.disabled=false;i.checked=!hn;el.classList.remove('off');setRow(t,'idle',hn?'idle, helpers':'idle')}
      else{setRow(t,r.state==='working'?'working':r.state==='needs-input'?'needs-input':'no',r.state==='working'?'working':r.state==='needs-input'?'waiting on you':r.state==='typed'?'unsent text':'can’t end')}
      var dt=dirtyText(r);sub.className=dt?'dt':'';sub.textContent=r.idle&&!hn?(dt?dt+' (kept on disk)':'nothing uncommitted'):r.reason+(dt?' · '+dt:'');if(hn)sub.className='dt'});
    cnt.textContent=idle+' of '+plural(L.length,'session')+' idle';count();if(!GO.disabled)GO.focus()},
    function(){cnt.textContent='Could not check: Claude Control unreachable'});
  function run(){var todo=picked();if(!todo.length)return;running=true;GO.disabled=true;GO.textContent='Ending…';foot('run');buzz(12);
    boxes().forEach(function(r){r.querySelector('input').disabled=true});
    var n=0,bad=0;
    (function next(k){if(k>=todo.length){running=false;done=true;cnt.textContent=plural(n,'session')+' ended'+(bad?', '+bad+' not':'');
        if(cur===me){foot('done');ovl.querySelector('.es-x').focus()}
        toast(n?('Ended '+plural(n,'session')+(bad?'; '+bad+' not (see the list)':'')):'No session was ended',{kind:bad?'err':'ok'});return}
      var t=todo[k];setRow(t,'run','ending…');
      api('/api/control/end',{session:t}).then(function(j){
        if(j.ok&&j.ended){n++;ended(t);setRow(t,'done','ended')}
        else if(j.sent){bad++;setRow(t,'no','sent, not closed yet')}
        else{bad++;setRow(t,'no','refused: '+why(j))}
        next(k+1)},function(){bad++;setRow(t,'no','Claude Control unreachable');next(k+1)})})(0)}}

/* ---------- the row menu: right-click a session row or card, or a long press on a touch screen ---------- */
var menu=document.createElement('div');menu.className='es-menu';menu.hidden=true;menu.setAttribute('role','menu');document.body.appendChild(menu);
var menuS=null,menuBack=null;
function closeMenu(){if(menu.hidden)return;menu.hidden=true;menuS=null;if(menuBack){var f=menuBack;menuBack=null;try{window.boardBack.drop(f)}catch(e){}}}
function openMenu(s,x,y){var c=window.boardControl,t=tmuxOf(s);if(!c||!okName(t))return;menuS=s;
  var I=function(d){return '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+d+'"/></svg>'};
  var HR='<div class="es-hr" role="separator"></div>',ask=s.state==='needs-input';
  menu.innerHTML='<div class="es-mh"></div>'+(A.SOLO?'':'<button type="button" role="menuitem" data-m="open"'+(ask?' class="ask"':'')+'>'+I('M5 12h14M13 6l6 6-6 6')+(ask?'Open and answer':'Open')+'</button>')+
    '<button type="button" role="menuitem" data-m="term">'+I('M4.5 4.5h15a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2h-15a2 2 0 0 1-2-2v-11a2 2 0 0 1 2-2zM6.6 9.6l3 2.4-3 2.4M12 14.6h5')+'Open terminal</button>'+
    '<button type="button" role="menuitem" data-m="msg">'+I('M5 5h14a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-6l-4.5 3.5V17H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2z')+'Send a message…</button>'+HR+
    (window.boardNames?'<button type="button" role="menuitem" data-m="rename">'+I('M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16z')+'Rename…</button>':'')+
    (window.boardNotes?'<button type="button" role="menuitem" data-m="note">'+I('M6 3.5h12a1.5 1.5 0 0 1 1.5 1.5v9.5L14 20.5H6A1.5 1.5 0 0 1 4.5 19V5A1.5 1.5 0 0 1 6 3.5zM14 20v-5.5h5.5M8 8.5h8M8 12h5')+(window.boardNotes.text(t)?'Edit note…':'Add a note…')+'</button>':'')+
    '<button type="button" role="menuitem" data-m="focus">'+I('M4 9V6a2 2 0 0 1 2-2h3M15 4h3a2 2 0 0 1 2 2v3M20 15v3a2 2 0 0 1-2 2h-3M9 20H6a2 2 0 0 1-2-2v-3')+'Focus mode</button>'+
    (document.querySelector('#listb [data-id="'+String(s.id).replace(/"/g,'')+'"]')&&A.selStart?'<button type="button" role="menuitem" data-m="sel">'+I('M4.5 12.5l4.5 4.5L19.5 6.5')+(A.selected(s.project)?'Deselect':'Select')+'</button>':'')+HR+
    '<button type="button" role="menuitem" data-m="end" class="bad">'+I('M12 3.5v8M7.2 6.6a7 7 0 1 0 9.6 0')+'End session…</button>';
  menu.firstChild.textContent=nameOf(s,t)+(ask?' · needs you':s.state==='working'?' · working':s.state==='idle'?' · idle':'');menu.hidden=false;
  var w=menu.offsetWidth,h=menu.offsetHeight;menu.style.left=Math.max(8,Math.min(x,innerWidth-w-8))+'px';menu.style.top=Math.max(8,Math.min(y,innerHeight-h-8))+'px';
  menuBack=function(){menuBack=null;menu.hidden=true;menuS=null};try{window.boardBack.push(menuBack)}catch(e){}
  var f=menu.querySelector('button');if(f&&!(window.matchMedia&&matchMedia('(pointer:coarse)').matches))f.focus()}
menu.addEventListener('click',function(ev){var b=ev.target.closest('[data-m]');if(!b||!menuS)return;var s=menuS,t=tmuxOf(s),c=window.boardControl,m=b.dataset.m;closeMenu();
  setTimeout(function(){if(m==='open')A.go({p:[s.project]});else if(m==='term')c.term(t);else if(m==='msg'){if(window.boardPalette)window.boardPalette.message(s)}
    else if(m==='focus'){if(window.boardFocus)window.boardFocus.open(s.id)}else if(m==='end')one(t);else if(m==='sel'){if(A.selMode())A.selToggle(s.project);else A.selStart(s.project)}else if(m==='rename'){if(window.boardNames)window.boardNames.edit(t)}else if(m==='note'){if(window.boardNotes)window.boardNotes.edit(t)}},420)});  /* after the menu's own Back entry is gone: a sheet pushed sooner loses its entry to that pending history.back() */
menu.addEventListener('keydown',function(ev){var b=Array.prototype.slice.call(menu.querySelectorAll('button')),i=b.indexOf(document.activeElement);
  if(ev.key==='Escape'){ev.preventDefault();ev.stopPropagation();closeMenu()}
  else if(ev.key==='ArrowDown'){ev.preventDefault();b[(i+1)%b.length].focus()}else if(ev.key==='ArrowUp'){ev.preventDefault();b[(i-1+b.length)%b.length].focus()}});
document.addEventListener('mousedown',function(ev){if(!menu.hidden&&!menu.contains(ev.target))closeMenu()},true);
function sessOf(el){var r=el&&el.closest&&el.closest('#listb .srow,#listb .card,#cards .card');if(!r||!r.dataset.id)return null;var hit=null;A.state().sessions.forEach(function(s){if(s.id===r.dataset.id)hit=s});return hit}
document.addEventListener('contextmenu',function(ev){if(!window.boardControl||ev.target.closest('input,textarea,a,.slot'))return;var s=sessOf(ev.target);if(!s||!okName(tmuxOf(s)))return;
  ev.preventDefault();openMenu(s,ev.clientX,ev.clientY)});
/* iOS has no contextmenu event: a still press of half a second opens the menu; the tap it ends with is swallowed */
(function(){var tm=0,x0=0,y0=0,fired=false;
  document.addEventListener('touchstart',function(ev){fired=false;if(ev.touches.length!==1||!window.boardControl)return;var s=sessOf(ev.target);if(!s||ev.target.closest('input,textarea,.slot'))return;
    x0=ev.touches[0].clientX;y0=ev.touches[0].clientY;clearTimeout(tm);tm=setTimeout(function(){if(!menu.hidden)return;fired=true;buzz(14);openMenu(s,x0,y0)},520)},{passive:true});
  document.addEventListener('touchmove',function(ev){var t=ev.touches[0];if(t&&(Math.abs(t.clientX-x0)>10||Math.abs(t.clientY-y0)>10))clearTimeout(tm)},{passive:true});
  document.addEventListener('touchend',function(ev){clearTimeout(tm);if(fired){ev.preventDefault();fired=false}},{passive:false});
  document.addEventListener('touchcancel',function(){clearTimeout(tm)},{passive:true})})();

/* ---------- full session cards: an End button beside Terminal ---------- */
function card(slot){var row=slot&&slot.querySelector('.ctl-row'),t=(slot&&slot.dataset.tmux||'').split(':')[0];if(!row||!okName(t)||row.querySelector('.es-cb'))return;
  var b=document.createElement('button');b.className='ctl-btn es-cb';b.type='button';b.title='End this session: types /exit after a check (X)';b.setAttribute('aria-label','End');b.innerHTML=PWR.replace(/20/g,'14')+'<span class="ctl-lbl">End</span>';
  b.addEventListener('click',function(){one(t)});row.appendChild(b)}
function cards(){Array.prototype.forEach.call(document.querySelectorAll('.slot[data-slot=session-actions]'),card)}
document.addEventListener('board:session-card',function(e){setTimeout(function(){card(e.detail&&e.detail.slot)},0)});
function ready(){var c=window.boardControl;if(!c||c.end)return;c.end=one;c.endIdle=bulk;setTimeout(cards,0)}
document.addEventListener('board:control-ready',ready);ready();
window.boardEnd={one:one,bulk:bulk,close:close,isOpen:function(){return !ovl.hidden},menu:function(s,x,y){openMenu(s,x||40,y||40)}};
})();
</script>
"""
