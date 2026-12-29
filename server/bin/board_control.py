"""board_control: the board's write side — type into a session, open its terminal, start projects.

Everything here changes something on @@HOST@@, so it is fenced three ways:
  1. It only runs when the board is served through `tailscale serve` (the board binds 127.0.0.1 and
     Tailscale is the only way in), and Tailscale stamps each request with the caller's login.
  2. The caller's `Tailscale-User-Login` must equal @@HOST@@'s own owner login, read at run time from
     `tailscale status` (never written into the repo), or BOARD_OWNER_LOGIN if set.
  3. Every write is a POST with the custom header `X-Board: 1` and a same-origin `Origin`, so a page on
     another site cannot drive it from the owner's browser (custom headers force a CORS preflight we never answer).
Prompts are typed into the session's own tmux pane as the owner's keystrokes (not a cross-session message), so
the session's permission prompts still come to the owner exactly as if he had typed at the terminal.
"""
import base64
import calendar
import collections
import hashlib
import glob
import json
import os
import re
import subprocess
import time

import board_gemini
import board_icons
import board_store
import board_util

SESSION_RE = board_util.SESSION_RE
ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
# Profiles come from the template's own profiles/<name>/profile.json (17 Nov: a folder added there shows in the New
# project sheet with no code change). This order first, any others after it alphabetically, custom always last.
PROFILE_ORDER = ("python", "web", "game", "game", "flutter", "ops-config", "docs")
# The project template lives in its own project (19 Nov 2026 split): profiles, PROJECT_FILES_VERSION and the
# baseline-check fallback are read from it, never from this repo.
TEMPLATE_DIR = os.path.realpath(os.environ.get("BOARD_TEMPLATE_DIR") or os.path.expanduser("~/.local/share/claude-control/template"))


def profiles():
    """[(name, one-line description)] from the template's profiles folder, read fresh each time."""
    out = {}
    for f in glob.glob(os.path.join(TEMPLATE_DIR, "profiles", "*", "profile.json")):
        name = os.path.basename(os.path.dirname(f))
        if not ID_RE.match(name):
            continue
        try:
            with open(f) as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            continue
        out[name] = str(d.get("description") or "")[:300] if isinstance(d, dict) else ""
    rank = lambda n: (n == "custom", PROFILE_ORDER.index(n) if n in PROFILE_ORDER else len(PROFILE_ORDER), n)
    return [(n, out[n]) for n in sorted(out, key=rank)]
COLOURS = ("cyan", "blue", "green", "yellow", "purple", "orange", "pink", "red")
_OWNER = {"at": 0, "login": None}
AUDIT = os.environ.get("BOARD_CONTROL_AUDIT") or os.path.expanduser("~/.local/state/claude-activity/control-audit.log")


def owner_login():
    if os.environ.get("BOARD_OWNER_LOGIN"):
        return os.environ["BOARD_OWNER_LOGIN"]
    if time.time() - _OWNER["at"] > (600 if _OWNER["login"] else 10):  # a failed lookup is retried in 10 s, not cached for 10 min
        try:
            d = json.loads(subprocess.run(["tailscale", "status", "--json"], capture_output=True, text=True, timeout=5).stdout)
            _OWNER["login"] = d["User"][str(d["Self"]["UserID"])]["LoginName"]
        except Exception:
            _OWNER["login"] = None
        _OWNER["at"] = time.time()
    return _OWNER["login"]


def caller(handler):
    """The Tailscale login of whoever made this request, or None when it did not come through tailscale serve."""
    if handler.client_address[0] not in ("127.0.0.1", "::1"):
        return None
    return handler.headers.get("Tailscale-User-Login") or None


def allowed(handler):
    who, owner = caller(handler), owner_login()
    return bool(who and owner and who == owner)


def same_origin(handler):
    origin, host = handler.headers.get("Origin", ""), handler.headers.get("Host", "")
    return handler.headers.get("X-Board") == "1" and (not origin or origin.split("://", 1)[-1] == host)


def audit(who, action, detail):
    try:
        os.makedirs(os.path.dirname(AUDIT), exist_ok=True)
        with open(AUDIT, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}\t{who}\t{action}\t{detail[:120]}\n")
    except OSError:
        pass


def tmux_sessions():
    out = subprocess.run(["tmux", "list-sessions", "-F", "#{session_name}"], capture_output=True, text=True, timeout=5)
    return set(out.stdout.split()) if out.returncode == 0 else set()


def claude_pane(session):
    """The tmux pane a Claude session for this tmux session runs in, from Claude's own registry (…:@41.%41)."""
    panes = _session_panes(session)
    for f in glob.glob(os.path.expanduser("~/.claude/sessions/*.json")):
        try:
            with open(f) as fh:
                e = json.load(fh)
        except (OSError, ValueError):
            continue
        t = str(e.get("tmux") or "")
        if _in_session(t, session, panes) and os.path.exists(f"/proc/{e.get('pid')}") and "%" in t:
            return "%" + t.rsplit("%", 1)[1]
    return None


def prompt(session, text, enter=True):
    """Types `text` into the session's pane, then Enter. enter=False types the keys only: a permission menu
    takes the digit alone, and a trailing Enter could confirm the default of a prompt queued behind it."""
    if not SESSION_RE.match(session or ""):
        return 400, {"ok": False, "error": "bad session name"}
    text = " ".join(str(text or "").split())  # one line: a newline would submit half a prompt
    if not text or len(text) > 4000:
        return 400, {"ok": False, "error": "empty or too long (4000 characters max)"}
    pane = claude_pane(session)
    if not pane:
        return 404, {"ok": False, "error": f"no running Claude session in tmux session '{session}'"}
    a = subprocess.run(["tmux", "send-keys", "-t", pane, "-l", "--", text], capture_output=True, text=True, timeout=5)
    if not enter:
        if a.returncode:
            return 500, {"ok": False, "error": a.stderr.strip()[:200]}
        return 200, {"ok": True, "pane": pane, "enter": False}
    time.sleep(0.15)
    b = subprocess.run(["tmux", "send-keys", "-t", pane, "Enter"], capture_output=True, text=True, timeout=5)
    if a.returncode or b.returncode:
        return 500, {"ok": False, "error": (a.stderr or b.stderr).strip()[:200]}
    return 200, {"ok": True, "pane": pane}


def new_project(pid, title, profile, description=""):
    if not ID_RE.match(pid or "") or len(pid) > 40:
        return 400, {"ok": False, "error": "id must be lowercase words joined by single hyphens"}
    if profile not in dict(profiles()):
        return 400, {"ok": False, "error": "unknown profile"}
    if os.path.exists(os.path.expanduser(f"~/projects/{pid}")):
        return 409, {"ok": False, "error": f"~/projects/{pid} already exists"}
    title = (title or "").strip()[:60] or " ".join(w.capitalize() for w in pid.split("-"))
    launcher = pid.replace("-", "")[:20]
    colour = COLOURS[sum(map(ord, pid)) % len(COLOURS)]
    cmd = ["new-project", "add", pid, "--title", title, "--launcher", launcher, "--colour", colour,
           "--profile", profile, "--no-laptop"]
    if description:
        cmd += ["--description", description[:200]]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    tail = (r.stdout + r.stderr).strip().splitlines()[-6:]
    if r.returncode:
        return 500, {"ok": False, "error": "new-project failed", "log": tail}
    return 200, {"ok": True, "session": pid, "launcher": launcher, "log": tail}


# A group's standing roles; any other child of the group is a short-lived helper worktree (made for one piece of
# work, then merged and dropped), which the Open picker tucks under "Helpers" unless it is running.
def standing_roles(group):
    """The standing roles of a project group named under `groups` in board.json, or None (see board_util.board_config)."""
    g = board_util.group_cfg(group)
    return g["roles"] if g and g["roles"] else None


def is_helper(pid):
    group, sep, child = pid.partition("--")
    roles = standing_roles(group) if sep else None
    return bool(roles) and child not in roles


ALIVE_CMDS = ("claude", "node")  # what a pane running Claude reports as its command (as claude-session ensure judges it)


def claude_up():
    """(tmux sessions that exist, tmux sessions with Claude running in a pane), from one `tmux list-panes -a`.
    A session ended from the board (End types /exit) keeps its tmux session and shell: it exists, Claude does not
    run in it, and opening it must resume Claude, not attach to the bare shell (the owner, 18 Nov)."""
    try:
        r = subprocess.run(["tmux", "list-panes", "-a", "-F", "#{session_name}\t#{pane_current_command}"],
                           capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return set(), set()
    exists, up = set(), set()
    if r.returncode == 0:
        for line in r.stdout.splitlines():
            name, _, cmd = line.partition("\t")
            exists.add(name)
            if cmd.strip() in ALIVE_CMDS:
                up.add(name)
    return exists, up


def projects():
    """Every project id (projid list) for the Open picker, with whether Claude is running in its tmux session
    ("running") and whether that session is there without Claude ("ended": closed by /exit, its shell left)."""
    try:
        r = subprocess.run(["projid", "list"], capture_output=True, text=True, timeout=10)
        ids = [x for x in r.stdout.split() if SESSION_RE.match(x)] if r.returncode == 0 else []
    except (OSError, subprocess.SubprocessError):  # no projid on this machine: the picker lists only the running sessions
        ids = []
    exists, up = claude_up()
    if "ad-hoc" not in ids:
        ids.insert(0, "ad-hoc")
    rows = [{"id": i, "running": i in up, "ended": i in exists and i not in up, "helper": is_helper(i)} for i in ids]
    try:
        import board_names
        for r in rows:  # the owner's rename (Rename on a session), so the picker shows the name the Overview does
            nm, renamed = board_names.display(r["id"])
            if renamed:
                r["name"] = nm
    except Exception:
        pass
    for r in rows:
        ic = project_icon(r["id"])
        if ic:
            r["icon"] = ic[2]  # a genuine icon or logo: the picker shows it instead of the initials tile
    for r in rows:
        if not r["helper"]:  # ad-hoc included: it is on the template like any other project (17 Nov)
            r["template"] = template(r["id"])
            r["github"] = github(r["id"])
            r.update(dates(r["id"]))
    return 200, {"ok": True, "projects": rows}


# A project's own icon or logo for the Open picker (the owner, 25 Dec 2026: use the real branding where there is some, the
# initials tile otherwise). A file the owner names wins (`.project-icon.<ext>` in the project folder); else the first of
# these well-known places that exists. Served only as a picture, only from inside the project folder, owner only.
ICON_NAMES = (".project-icon", "project-icon")
ICON_EXTS = {"svg": "image/svg+xml", "png": "image/png", "webp": "image/webp", "jpg": "image/jpeg", "jpeg": "image/jpeg", "ico": "image/x-icon"}
ICON_PLACES = (
    "logo.svg", "logo.png", "icon.svg", "icon.png", "assets/logo.svg", "assets/logo.png", "assets/icon.svg", "assets/icon.png",
    "assets/branding/logo.png", "assets/branding/icon.png", "assets/branding/icon.svg", "docs/asset-sources/branding-pack/branding_icon_crown_square.png",
    "web/icons/icon-192.png", "web/icons/icon.svg", "web/favicon.svg", "web/favicon.png", "public/favicon.svg", "public/icon.png",
    "public/logo.svg", "static/favicon.png", "static/logo.svg", "site/dist/favicon.svg", "game/icon.png", "game/assets/icons/icon_192.png",
    "apps/game_app/web/favicon.png", "client/frontend/app-icon-256.png", "frontend/brand-256.png", "internal/brand/brand-256.png",
    "server/bin/pwa/icon-180.png", "assets/branding/icon-draft-512.png")
ICON_MAX = 600 * 1024
_ICON_CACHE = {}


def project_icon(pid):
    """(mime, bytes, version) of a project's own icon, or None. Cached by file time; never raises."""
    try:
        m = PROJECT_META(pid) if PROJECT_META else {}
        root = os.path.realpath(m.get("path") or "") if m.get("exists") else ""
        if not root or not os.path.isdir(root):
            return None
        cands = [n + "." + e for n in ICON_NAMES for e in ICON_EXTS] + list(ICON_PLACES)
        for rel in cands:
            p = os.path.realpath(os.path.join(root, rel))
            if os.path.commonpath([root, p]) != root or not os.path.isfile(p):  # a link out of the project is not served
                continue
            st = os.stat(p)
            if not 0 < st.st_size <= ICON_MAX:
                continue
            key = (p, st.st_mtime_ns, st.st_size)
            hit = _ICON_CACHE.get(p)
            if not hit or hit[0] != key:
                with open(p, "rb") as fh:
                    data = fh.read()
                hit = (key, ICON_EXTS[p.rsplit(".", 1)[-1].lower()], data, "%x" % (st.st_mtime_ns // 1000000000))
                _ICON_CACHE[p] = hit
            return hit[1], hit[2], hit[3]
    except Exception:  # a broken project folder must not break the picker
        return None
    return None


SHARES_FRESH = None  # set by the board: the transcript share items read now (board_shares.collect), for answers
PROJECT_META = None  # set by the board: its cached project facts (folder, .baseline marker, baseline-check gaps)


def template(pid):
    """Whether a project uses the project template, for the Open picker (the owner, 16 Nov): "on" (its .baseline marker,
    and baseline-check passes or has not run yet), "gaps" (marker, but checks fail), "off" (no marker), or "" when
    unknown. The gap check is the board's own cached, off-request one; the picker never waits on it."""
    if not PROJECT_META:
        return {}
    try:
        m = PROJECT_META(pid)
    except Exception:  # a broken project folder must not break the picker
        return {}
    if not m.get("exists"):
        return {}
    b = m.get("baseline")
    if os.path.realpath(m.get("path") or "") == TEMPLATE_DIR:
        return {"state": "self"}  # the template repo itself
    if not b:
        return {"state": "off"}
    gaps = m.get("gaps") if m.get("gaps_known") else None
    return {"state": "gaps" if gaps else "on", "version": b.get("version", ""), "profile": b.get("profile", ""),
            "gaps": len(gaps or []), "checked": bool(m.get("gaps_known")) and gaps is not None}


def dates(pid):
    """When the project began and when Claude last worked in it, for the Open picker (epoch seconds, or absent):
    "started" is its first commit (else its .baseline marker date), "active" the newer of its last commit and its
    activity log. Both are cheap and cached by board_github."""
    out = {}
    try:
        m = PROJECT_META(pid) if PROJECT_META else {}
        if m.get("exists") and m.get("path"):
            import board_github
            d = board_github.dates(m["path"])
            out.update({k: d[k] for k in ("started", "active") if d.get(k)})
    except Exception:
        pass
    try:
        import board_snapshot
        t = os.path.getmtime(os.path.join(board_snapshot.log_dir(), pid + ".jsonl"))
        out["active"] = max(out.get("active", 0), int(t))
    except Exception:
        pass
    return out


def github(pid):
    """The project's GitHub state for the Open picker (private / public / local / none / remote / github), or {}.
    Visibility is filled in off the request path; the first picker open may show a neutral GitHub pill."""
    if not PROJECT_META:
        return {}
    try:
        m = PROJECT_META(pid)
        if not m.get("exists") or not m.get("path"):
            return {}
        import board_github
        return board_github.info(m["path"])
    except Exception:
        return {}


def _claude_session():
    """The claude-session to run, or None. It drives the REAL tmux server and knows the real ~/projects whatever HOME
    says, so a board with a throwaway HOME (every test board) must never reach it: since 0.48.0 opening any terminal
    runs ensure, and a test opening a demo session (named after a real project) would otherwise relaunch Claude in
    the owner's own session. Such a board uses only a stub at $HOME/.local/bin/claude-session, or none."""
    import pwd
    home = os.path.expanduser("~")
    try:
        real = pwd.getpwuid(os.getuid()).pw_dir
    except KeyError:
        real = None
    if real and os.path.realpath(home) == os.path.realpath(real):
        return "claude-session"
    stub = os.path.join(home, ".local", "bin", "claude-session")
    return stub if os.access(stub, os.X_OK) else None


def ensure(session):
    if not SESSION_RE.match(session or ""):
        return 400, {"ok": False, "error": "bad session name"}
    cs = _claude_session()
    if not cs:
        return 500, {"ok": False, "error": "no claude-session for a throwaway Claude Control"}
    try:
        r = subprocess.run([cs, "ensure", session], capture_output=True, text=True, timeout=60)
    except FileNotFoundError:
        return 500, {"ok": False, "error": "claude-session is not installed"}
    except (OSError, subprocess.SubprocessError) as e:
        return 500, {"ok": False, "error": f"claude-session ensure failed: {type(e).__name__}"}
    if r.returncode:
        return 500, {"ok": False, "error": (r.stdout + r.stderr).strip()[-300:]}
    try:
        j = json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        j = {}
    # action: created | relaunched | alive (the terminal shows a resume only when Claude had to be started)
    return 200, {"ok": True, "session": session, "action": str(j.get("action") or "")}


def _session_panes(session):
    """The pane ids (%N) of every window of tmux session `session`, or an empty set."""
    try:
        r = subprocess.run(["tmux", "list-panes", "-s", "-t", f"={session}", "-F", "#{pane_id}"],
                           capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return set()
    return set(r.stdout.split()) if r.returncode == 0 else set()


def _in_session(reg_tmux, session, panes):
    """Whether a registry entry's tmux field ("name:@win.%pane") is tmux session `session`. By the pane, not the
    name: a pane a browser has open also sits in the grouped viewer session term-attach makes
    (webview_<session>_<pid>), and Claude can record that name instead (17 Nov: History lost the conversation
    and replies from the board got 404 for every session opened in the browser first)."""
    t = str(reg_tmux or "")
    if t.split(":")[0] == session:
        return True
    return "%" in t and ("%" + t.rsplit("%", 1)[1]) in panes


def _session_transcript(session):
    """The transcript of the live Claude session running in tmux session `session` (from the session registry
    ~/.claude/sessions/<pid>.json, only entries whose process is alive), or None."""
    best, panes = None, _session_panes(session)
    for f in glob.glob(os.path.expanduser("~/.claude/sessions/*.json")):
        try:
            with open(f) as fh:
                e = json.load(fh)
            pid, sid = int(e.get("pid") or 0), str(e.get("sessionId") or "")
        except (OSError, ValueError, TypeError):
            continue
        if not _in_session(e.get("tmux"), session, panes) or not sid or not os.path.exists(f"/proc/{pid}"):
            continue
        if re.match(r"^[0-9a-f-]{8,64}$", sid):
            hits = glob.glob(os.path.join(os.path.expanduser("~/.claude/projects"), "*", sid + ".jsonl"))
            if hits and (best is None or os.path.getmtime(hits[0]) > os.path.getmtime(best)):
                best = hits[0]
    return best


def _short(v, n):
    v = re.sub(r"\s+", " ", str(v)).strip()
    return v if len(v) <= n else v[: n - 1] + "\u2026"

short = _short  # public name for other modules; the underscore name stays for tests


def _dur(sec):
    sec = int(max(0, sec))
    return f"{sec}s" if sec < 60 else f"{sec // 60}m {sec % 60:02d}s" if sec < 3600 else f"{sec // 3600}h {sec % 3600 // 60:02d}m"


def _hms(t):
    return time.strftime("%H:%M:%S", time.localtime(t)) if t else "?"


def _ts(r):
    try:
        return calendar.timegm(time.strptime(str(r.get("timestamp"))[:19], "%Y-%m-%dT%H:%M:%S"))
    except (TypeError, ValueError):
        return 0


# Pictures seen in a conversation (screenshots Claude read, files the owner attached), kept in memory so the
# Conversation view can show them as thumbnails: GET /api/control/img/<id>, owner only.
IMGS = collections.OrderedDict()
IMG_MIME = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif", "webp": "image/webp"}
ATTACH_DIRS = (os.path.expanduser("~/.local/state/claude-board/uploads"),)


def keep_img(mime, data):
    if mime not in IMG_MIME.values() or not data or len(data) > 25 * 1048576:
        return ""
    i = hashlib.sha256(data).hexdigest()[:20]
    IMGS[i] = (mime, data)
    IMGS.move_to_end(i)
    while len(IMGS) > 400:
        IMGS.popitem(last=False)
    return i


def img(i):
    return IMGS.get(str(i))


def _attached_roots():
    """0.56.0: where the board's attachments now land: @@HOST@@ inbox (~/Inbox) and the share store (Files)."""
    import board_store
    out = []
    for d in (board_store.files_inbox(), board_store.root()):
        if d:
            out.append(os.path.realpath(d))
    return out


def _attach_dirs():
    return tuple(ATTACH_DIRS) + tuple(_attached_roots())


def _attached(txt):
    """Ids for pictures attached with the board's paperclip ("[attached: <path>]"), from the upload folders only."""
    ids = []
    for pth in re.findall(r"\[attached: (.+?)\](?=\s|$)", txt):
        rp = os.path.realpath(pth.strip())
        ext = rp.rsplit(".", 1)[-1].lower()
        if ext in IMG_MIME and any(rp.startswith(d + os.sep) for d in _attach_dirs()):
            try:
                if os.path.getsize(rp) > 25 * 1048576:  # attachments can be 4 GB now: never read a big one into memory
                    continue
                with open(rp, "rb") as f:
                    ids.append(keep_img(IMG_MIME[ext], f.read()))
            except OSError:
                pass
    return [i for i in ids if i]


def _md(lines):
    """Claude's markdown drawn the way its terminal does: **bold**, `code` and code blocks coloured,
    headings bold, the fences themselves hidden."""
    E, out, code = "\x1b[", [], False
    for ln in lines:
        if re.match(r"^\s*```", ln):
            code = not code
            continue
        if code:
            out.append(f"{E}38;2;153;170;255m{ln}{E}0m")
            continue
        h = re.match(r"^(#{1,6})\s+(.*)$", ln)
        if h:
            ln = f"{E}1m{h.group(2)}{E}22m"
        parts = ln.split("`")
        for k in range(len(parts)):
            if k % 2 and k < len(parts) - 1:
                parts[k] = f"{E}38;2;153;170;255m{parts[k]}{E}39m"
            else:
                parts[k] = re.sub(r"\*\*(.+?)\*\*", lambda m: f"{E}1m{m.group(1)}{E}22m", parts[k])
        out.append("".join(parts) if len(parts) % 2 else "`".join(parts))
    return out


# The instruction Conversation Flow adds to a spoken prompt (board_flow.py SUFFIX): not the owner's words, so views drop it
FLOW_MARK = re.compile(r"\s*\[Spoken via Conversation Flow:[^\]]*\]\s*$")


def conversation(tp, max_bytes=20_000_000, max_out=1_500_000):
    """A Claude session's recent conversation as terminal-style text with colour escapes, read from the
    transcript's tail: what the owner asked, what Claude said, each tool call with the start of its result and how
    long it ran, and how long each request took overall. Lines that start a moment in time carry an invisible
    time marker (OSC 7770;<epoch>) so the page can show the time of whatever is at the top while scrolling."""
    E, R = "\x1b[", "\x1b[0m"
    M = lambda t: f"\x1b]7770;{int(t)}\x07" if t else ""
    try:
        size = os.path.getsize(tp)
        with open(tp, "rb") as fh:
            fh.seek(max(0, size - max_bytes))
            data = fh.read()
    except OSError:
        return ""
    if size > max_bytes:
        data = data[data.find(b"\n") + 1:]
    out, started = [], {}
    turn = {"t0": 0, "last": 0}

    def end_turn(final=False):
        if turn["t0"] and turn["last"] > turn["t0"]:
            d, st = _dur(turn["last"] - turn["t0"]), _hms(turn["t0"])
            # "so far" only while the session is still at it (its last step under 2 minutes ago)
            final = final and time.time() - turn["last"] < 120
            out.append(f"  {E}2;38;2;120;200;150m\u2713 " + (f"working since {st} \u00b7 {d} so far" if final
                       else f"took {d} \u00b7 {st} \u2192 {_hms(turn['last'])}") + R)
        turn.update(t0=0, last=0)

    for raw in data.split(b"\n"):
        try:
            r = json.loads(raw)
        except ValueError:
            continue
        peer = (r.get("origin") or {}).get("kind") == "peer"  # a message another session posted into this one
        if r.get("isSidechain") or (r.get("isMeta") and not peer) or r.get("type") not in ("user", "assistant"):
            continue
        ts = _ts(r)
        if r.get("isCompactSummary"):
            out.append(f"{M(ts)}{E}2m\u2500\u2500 conversation compacted \u2500\u2500{R}")
            continue
        c = (r.get("message") or {}).get("content")
        if isinstance(c, str):
            c = [{"type": "text", "text": c}]
        if not isinstance(c, list):
            continue
        for b in c:
            if not isinstance(b, dict):
                continue
            t = b.get("type")
            if r["type"] == "user" and t == "text":
                txt = str(b.get("text") or "").strip()
                if not txt or txt.startswith("<") and re.match(r"^<(command-|local-command|system-reminder|task-notification)", txt):
                    continue
                end_turn()
                turn.update(t0=ts, last=ts)
                out.append("")
                if peer:  # not the owner: shown as a note from another session, never with his picture
                    txt = re.sub(r"^Another Claude session sent a message:\s*", "", txt)
                    out.extend(f"{M(ts) if i == 0 else ''}{E}38;2;139;155;180m{'\u2709 ' if i == 0 else '  '}{ln}{R}"
                               for i, ln in enumerate(txt.splitlines()[:30]))
                    continue
                txt, spoken = FLOW_MARK.subn("", txt)
                out.extend(f"{M(ts) if i == 0 else ''}{E}1;38;2;236;138;99m{'\u276f ' if i == 0 else '  '}{R}{E}1m{ln}{R}"
                           for i, ln in enumerate(txt.splitlines()[:60]))
                if spoken:
                    out[-1] += f" {E}2m\U0001f399 spoken{R}"

                ids = _attached(txt)
                if ids:
                    out.append("  " + "".join(f"\x1b]7771;{i}\x07" for i in ids))
                continue
            if t == "image":
                i = keep_img((b.get("source") or {}).get("media_type"), _b64((b.get("source") or {}).get("data")))
                if i:
                    out.append(f"  \x1b]7771;{i}\x07")
                continue
            turn["last"] = max(turn["last"], ts)
            if r["type"] == "assistant" and t == "text":
                txt = str(b.get("text") or "").strip()
                if txt:
                    out.append("")
                    out.extend((M(ts) + "\u23fa " if i == 0 else "  ") + ln for i, ln in enumerate(_md(txt.splitlines())))
            elif t == "tool_use":
                inp = b.get("input") or {}
                arg = inp.get("description") or inp.get("command") or inp.get("file_path") or inp.get("pattern") \
                    or inp.get("prompt") or inp.get("url") or inp.get("query") or ""
                started[b.get("id")] = ts
                out.append(f"{M(ts)}{E}32m\u23fa{R} {E}1m{b.get('name')}{R}({_short(arg, 160)})")
            elif t == "tool_result":
                rc = b.get("content")
                pics = [keep_img((x.get("source") or {}).get("media_type"), _b64((x.get("source") or {}).get("data")))
                        for x in rc if isinstance(x, dict) and x.get("type") == "image"] if isinstance(rc, list) else []
                pics = "".join(f"\x1b]7771;{i}\x07" for i in pics if i)
                if isinstance(rc, list):
                    rc = " ".join(x.get("text", "") for x in rc if isinstance(x, dict) and x.get("type") == "text")
                lines = [ln for ln in str(rc or "").splitlines() if ln.strip()]
                t0 = started.pop(b.get("tool_use_id"), 0)
                if pics:
                    out.append(f"  {E}2m\u23bf{R}  {pics}")
                took = f" {E}2;3m({_dur(ts - t0)} from {_hms(t0)}){R}" if t0 and ts - t0 >= 2 else ""
                col = "31" if b.get("is_error") else "2"
                if lines:
                    out.append(f"  {E}{col}m\u23bf  {_short(lines[0], 200)}{R}{took}")
                    if len(lines) > 1:
                        out.append(f"     {E}2m\u2026 +{len(lines) - 1} lines{R}")
                elif took:
                    out.append(f"  {E}2m\u23bf  done{R}{took}")
    end_turn(final=True)
    text = "\n".join(out).strip("\n")
    if len(text) > max_out:
        text = text[-max_out:]
        text = text[text.find("\n") + 1:]
    return text


def _b64(s):
    try:
        return base64.b64decode(s or "", validate=False)
    except (ValueError, TypeError):
        return b""

b64 = _b64  # public name for other modules; the underscore name stays for tests


def history(session, lines=3000, chat=False, have=""):
    """The session's scrollback (tmux capture-pane, wrapped lines re-joined, colour escapes kept: the page turns
    them into coloured text, never into markup), for the phone's native-scrolling history view: scrolling a tmux
    pane remotely costs a round trip per step, this costs one."""
    if not SESSION_RE.match(session or ""):
        return 400, {"ok": False, "error": "bad session name"}
    # A full-screen program (Claude Code itself) draws on tmux's alternate screen: tmux keeps no history for it,
    # the program scrolls its own. Say so, and the page sends it scroll-wheel steps instead.
    a = subprocess.run(["tmux", "display-message", "-p", "-t", f"={session}:", "#{alternate_on}"],
                       capture_output=True, text=True, timeout=5)
    if a.returncode == 0 and a.stdout.strip() == "1":
        # Claude Code: its conversation, from its own transcript (instant), else scroll the program itself
        tp = _session_transcript(session)
        if tp and chat:  # 0.42.0: the chat view (board_chat), and "anything new?" answered from the transcript's key
            import board_chat
            k = board_chat.key(tp)
            if have and have == k:
                return 200, {"ok": True, "same": True, "src": "conversation", "key": k, "at": int(time.time())}
            its = board_chat.items(tp)
            if its:
                return 200, {"ok": True, "items": its, "key": k, "src": "conversation", "at": int(time.time())}
        text = conversation(tp) if tp else ""
        if text:
            return 200, {"ok": True, "text": text, "src": "conversation", "at": int(time.time())}
        return 200, {"ok": True, "alt": True, "at": int(time.time())}
    r = subprocess.run(["tmux", "capture-pane", "-p", "-e", "-J", "-S", f"-{int(lines)}", "-t", f"={session}:"],
                       capture_output=True, text=True, errors="replace", timeout=10)
    if r.returncode:
        return 404, {"ok": False, "error": r.stderr.strip()[:200] or "no such session"}
    text = r.stdout.rstrip("\n")
    if len(text) > 2_000_000:  # cut at a line start, so no colour escape is split
        text = text[-2_000_000:]
        text = text[text.find("\n") + 1:]
    return 200, {"ok": True, "text": text, "at": int(time.time())}


def unattach(path):
    """Delete a file the board uploaded, when the owner removes it from a message before sending. Only a
    board upload (timestamp-named, directly in an upload folder) can be deleted this way."""
    rp = os.path.realpath(str(path or ""))
    if os.path.dirname(rp) not in ATTACH_DIRS or not re.match(r"^\d{8}T\d{6}Z_[A-Za-z0-9._-]+$", os.path.basename(rp)):
        return 400, {"ok": False, "error": "not a Claude Control upload"}
    try:
        os.unlink(rp)
    except FileNotFoundError:
        return 200, {"ok": True, "gone": True}
    except OSError as e:
        return 500, {"ok": False, "error": str(e)}
    return 200, {"ok": True}


def handle_post(handler, path, body):
    """Returns (status, payload) for /api/control/* POSTs."""
    if not allowed(handler):
        return 403, {"ok": False, "error": "controls need Claude Control opened through Tailscale HTTPS by its owner"}
    if not same_origin(handler):
        return 403, {"ok": False, "error": "cross-origin request refused"}
    who = caller(handler)
    if path == "/api/control/prompt":
        enter = body.get("enter") is not False  # only a literal false types the keys without Enter
        code, out = prompt(body.get("session", ""), body.get("text", ""), enter=enter)
        audit(who, "prompt", f"{body.get('session')}: {len(str(body.get('text', '')))} chars{'' if enter else ' (no Enter)'} -> {code}")
    elif path == "/api/control/new":
        code, out = new_project(body.get("id", ""), body.get("title", ""), body.get("profile", "python"), body.get("description", ""))
        audit(who, "new-project", f"{body.get('id')} ({body.get('profile')}) -> {code}")
    elif path == "/api/control/history":
        code, out = history(body.get("session", ""), chat=bool(body.get("chat")), have=str(body.get("have") or "")[:40])
        audit(who, "history", f"{body.get('session')} -> {code}")
    elif path == "/api/control/gemini-runs":  # the Usage sheet: recent Gemini runs, and one run's result (board_gemini, read only)
        code, out = board_gemini.read(body.get("id"), demo=body.get("demo") is True)
        if body.get("id"):  # a result opened is a read worth noting; the list is asked for every 30 s
            audit(who, "gemini-run", f"{re.sub(r'[^A-Za-z0-9_-]', '?', str(body.get('id')))[:80]} -> {code}")
    elif path == "/api/control/unattach":
        if body.get("id"):  # 0.56.0: a Files item made by an attach upload (board_upload.unattach)
            import board_upload
            code, out = board_upload.unattach(str(body.get("id")))
            audit(who, "unattach", f"{re.sub(r'[^A-Za-z0-9_-]', '?', str(body.get('id')))[:40]} -> {code}")
        else:
            code, out = unattach(body.get("path", ""))
            audit(who, "unattach", f"{body.get('path')} -> {code}")
    elif path == "/api/control/files/path":  # 0.56.0: "Pick from Files" in the attach menus: an item's server path
        import board_upload
        code, out = board_upload.item_path(str(body.get("id", "")))
    elif path == "/api/control/push":
        import board_push
        code, out = board_push.subscribe(body.get("sub"), bool(body.get("on")), who)
        audit(who, "push", f"{'on' if body.get('on') else 'off'} -> {code}")
    elif path == "/api/control/push-test":
        import board_push
        codes = board_push.send_all({"title": "Claude Control", "body": "Alerts are on: you will hear from sessions that need you.",
                                     "tag": "test", "url": "/", "ts": int(time.time() * 1000)})
        code, out = 200, {"ok": any(c in (200, 201) for c in codes), "codes": codes}
        audit(who, "push-test", str(codes))
    elif path == "/api/control/projects":
        code, out = projects()
    elif path == "/api/control/profiles":  # the New project sheet's list (read-only)
        code, out = 200, {"ok": True, "profiles": [{"name": n, "description": d} for n, d in profiles()]}
    elif path == "/api/control/speak":  # a session's latest reply, made ready to read aloud (board_speech)
        import board_speech
        peek = bool(body.get("peek"))
        if peek and body.get("wait"):  # long-poll: answer the moment a finished reply other than `since` exists
            code, out = board_speech.wait_reply(body.get("session", ""), _session_transcript, str(body.get("since") or ""),
                                                min(25.0, max(0.0, float(body.get("wait") or 0))))
        else:
            code, out = board_speech.prepare(body.get("session", ""), _session_transcript, peek=peek, text=bool(body.get("text")),
                                             part=str(body.get("part") or ""))
        if not peek:
            audit(who, "speak", f"{body.get('session')}: {out.get('parts', 0)} parts -> {code}")
    elif path == "/api/control/say":  # a Conversation Flow board-voice line, made ready for /tts
        import board_speech
        code, out = board_speech.say(body.get("text", ""))
    elif path in ("/api/control/flow-sample", "/api/control/flow-ping", "/api/control/flow-result"):  # board_flow
        import board_flow
        code, out = board_flow.handle_post(path, body)
        if path == "/api/control/flow-result":
            audit(who, "flow-test", f"{body.get('kind')}: {out.get('file')}")
    elif path == "/api/control/speech":
        import board_speech
        code, out = board_speech.status()
    elif path == "/api/control/car-reply":  # the Android Auto app's reply text (board_car)
        import board_car
        code, out = board_car.reply(body.get("session", ""), _session_transcript)
    elif path == "/api/control/ensure":
        code, out = ensure(body.get("session", ""))
        audit(who, "ensure", f"{body.get('session')} -> {code}")
    elif path == "/api/control/end":  # /exit into an idle session's Claude (board_end)
        import board_end
        code, out = board_end.end(str(body.get("session", "")))
        name = re.sub(r"[^A-Za-z0-9._-]", "?", str(body.get("session", "")))[:80]
        audit(who, "end", f"{name} -> {code} {'ended' if out.get('ended') else out.get('error', '')}")
    elif path == "/api/control/answer":  # 0.44.0: answer an open question in its session's live dialog (board_answer)
        import board_answer
        qid = str(body.get("id", ""))
        item = None
        if board_answer.ID_RE.match(qid) and SHARES_FRESH:
            item = next((i for i in SHARES_FRESH() if i.get("id") == qid and i.get("kind") == "question"), None)
        code, out = board_answer.answer(item, body.get("answers"))
        # the item and the outcome only: the answer itself never reaches the audit log
        audit(who, "answer", f"{qid if board_answer.ID_RE.match(qid) else '?'} -> {code} {'answered' if out.get('ok') else out.get('error', '')}")
    elif path == "/api/control/end-check":
        import board_end
        code, out = board_end.end_check(body.get("sessions"))
    elif path == "/api/control/session-names":  # the owner's display names for sessions (board_names)
        import board_names
        code, out = board_names.all_names()
    elif path == "/api/control/session-name":  # rename one session's DISPLAY name only (never tmux, the folder or a reference)
        import board_names
        code, out = board_names.set_name(body.get("session", ""), body.get("name", ""))
    elif path == "/api/control/session-names/reset":  # every session back to its tmux name
        import board_names
        code, out = board_names.reset_all()
    elif path == "/api/control/notes":  # every session's note (board_notes)
        import board_notes
        code, out = board_notes.all_notes()
    elif path == "/api/control/note":  # set or clear one session's note (board_notes)
        import board_notes
        code, out = board_notes.set_note(body.get("session", ""), body.get("text", ""), body.get("base"), bool(body.get("force")))
        name = re.sub(r"[^A-Za-z0-9._-]", "?", str(body.get("session", "")))[:80]
        note = out.get("note") if isinstance(out, dict) else None
        audit(who, "note", f"{name}: {len(note['text']) if note else 0} chars{' (cleared)' if code == 200 and not note else ''} -> {code}")
    elif path == "/api/control/shares":  # the owner's share store items for this view (board_store)
        import board_store
        ok = lambda s: isinstance(s, str) and 0 < len(s) <= 80 and all(c.isalnum() or c in "._-" for c in s)
        ps = body.get("p") if isinstance(body.get("p"), list) else []
        view = {"p": sorted({p for p in ps if ok(p)})[:24], "g": body.get("g") if ok(body.get("g")) else ""}
        # 0.40.0: search, filters and paging (board_store.query); every value checked here, the rest ignored
        o = {"q": body.get("q")[:200] if isinstance(body.get("q"), str) else "",
             "kind": body.get("kind") if body.get("kind") in board_store.KINDS else "",
             "project": body.get("project") if ok(body.get("project")) else "",
             "dir": body.get("dir") if body.get("dir") in ("out", "in") else "",
             "pinned": body.get("pinned") is True, "unseen": body.get("unseen") is True,
             "before": body.get("before") if isinstance(body.get("before"), str) and board_store.parse_cursor(body.get("before")) else None,
             "limit": body.get("limit") if isinstance(body.get("limit"), int) and not isinstance(body.get("limit"), bool) else 60}
        code, out = 200, board_store.listing(view if view["p"] or view["g"] else None, SHARES_TRANSCRIPT() if SHARES_TRANSCRIPT else (), o)
    elif path == "/api/control/shares/delete-many":  # 0.40.0: the drawer's bulk select
        import board_store
        ids = body.get("ids") if isinstance(body.get("ids"), list) else []
        ids = [i for i in dict.fromkeys(i for i in ids if isinstance(i, str) and board_store.ID_RE.match(i))][:500]
        gone = [i for i in ids if board_store.delete(i)]
        code, out = (200, {"ok": True, "deleted": gone, "missing": [i for i in ids if i not in gone]}) if ids else (400, {"ok": False, "error": "no items chosen"})
        audit(who, "share-delete-many", f"{len(gone)} of {len(ids)} deleted: {' '.join(gone)[:2000]}")
    elif path == "/api/control/shares/delete":
        import board_store
        sid = str(body.get("id", ""))
        gone = bool(board_store.ID_RE.match(sid)) and board_store.delete(sid)
        code, out = (200, {"ok": True}) if gone else (404, {"ok": False, "error": "no such item"})
        audit(who, "share-delete", f"{sid if board_store.ID_RE.match(sid) else '?'} -> {code}")
    elif path == "/api/control/shares/seen":  # the owner's drawer showed these items: the "seen" receipt
        import board_store
        ids = body.get("ids") if isinstance(body.get("ids"), list) else []
        ids = [i for i in ids if isinstance(i, str) and board_store.ID_RE.match(i)][:200]
        marked = [i for i in ids if board_store.mark_seen(i)]
        code, out = 200, {"ok": True, "marked": marked}
        if marked:
            audit(who, "share-seen", f"{len(marked)} shown in the drawer: {' '.join(marked)}")
    elif path == "/api/control/shares/caption":
        import board_store
        sid, cap = str(body.get("id", "")), body.get("caption", "")
        if not isinstance(cap, str) or len(cap) > 2000:
            code, out = 400, {"ok": False, "error": "a caption is text, at most 500 characters"}
        else:
            m = board_store.set_caption(sid, cap) if board_store.ID_RE.match(sid) else None
            code, out = (200, {"ok": True, "item": board_store.public(m)}) if m else (404, {"ok": False, "error": "no such item"})
        audit(who, "share-caption", f"{sid if board_store.ID_RE.match(sid) else '?'}: {len(cap) if isinstance(cap, str) else 0} chars -> {code}")
    elif path == "/api/control/shares/pin":  # 0.38.0: keep an item at the top of the drawer (or stop)
        import board_store
        sid, on = str(body.get("id", "")), bool(body.get("on"))
        m = board_store.set_pinned(sid, on) if board_store.ID_RE.match(sid) else None
        code, out = (200, {"ok": True, "item": board_store.public(m)}) if m else (404, {"ok": False, "error": "no such item"})
        audit(who, "share-pin", f"{sid if board_store.ID_RE.match(sid) else '?'} {'on' if on else 'off'} -> {code}")
    elif path == "/api/control/secrets" or path.startswith("/api/control/secrets/"):  # 0.46.0: the vault (board_secrets)
        import board_secrets
        code, out = board_secrets.handle(path, body, who, prompt=prompt, audit=audit)
    elif path.startswith("/api/control/received/"):  # 0.39.0: Received tab actions (board_received)
        import board_received
        code, out = board_received.handle(path, body, who)
    else:
        code, out = 404, {"ok": False, "error": "unknown control"}
    return code, out


SHARES_TRANSCRIPT = None  # set by the board: its cached transcript-derived share items (local paths stay server side)


# The terminal's font: DejaVu Sans Mono (wide symbol coverage) plus symbol fonts for what it lacks, so Claude
# Code's marks (⏺ ⎿ ⏵⏵ ⏸ ※ ⧉ …) draw instead of empty boxes; the browser fetches a symbol font only when a
# character in its range appears. The history and conversation views use the same faces. Built by tools/build-fonts.
FONT_CSS = """
@font-face{font-family:'Board Mono';src:url(/pwa/fonts/board-mono.woff2) format('woff2');font-weight:400;font-style:normal;font-display:block}
@font-face{font-family:'Board Mono';src:url(/pwa/fonts/board-mono-bold.woff2) format('woff2');font-weight:700;font-style:normal;font-display:block}
@font-face{font-family:'Board Mono';src:url(/pwa/fonts/board-mono-italic.woff2) format('woff2');font-weight:400;font-style:italic;font-display:block}
@font-face{font-family:'Board Symbols';src:url(/pwa/fonts/board-sym2.woff2) format('woff2');unicode-range:U+2190-2BFF}
@font-face{font-family:'Board Symbols 2';src:url(/pwa/fonts/board-sym1.woff2) format('woff2');unicode-range:U+2190-2BFF}
@font-face{font-family:'Board Symbols 3';src:url(/pwa/fonts/board-math.woff2) format('woff2');unicode-range:U+2190-2BFF}
@font-face{font-family:'Board Punct';src:url(/pwa/fonts/board-punct.woff2) format('woff2');unicode-range:U+2000-206F,U+2100-214F}
"""
BOARD_FONT = "'Board Mono','Board Symbols','Board Symbols 2','Board Symbols 3','Board Punct',monospace"

CONTROL_JS = r"""
<style>
__FONT_CSS__
.ctl-btn{display:inline-flex;align-items:center;gap:6px;border:1px solid var(--line,#1f2a3d);background:var(--panel2,#16213a);color:var(--fg,#e5ecf5);border-radius:10px;padding:6px 11px;font:inherit;cursor:pointer;white-space:nowrap}
.ctl-btn svg{flex:none;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
.ctl-btn:hover{border-color:var(--accent,#38bdf8)}.ctl-btn.primary{background:linear-gradient(135deg,var(--accent,#2563eb),var(--h3,#7c3aed));border:0;font-weight:600;color:#fff}
.ctl-row{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
.ctl-row input{flex:1 1 150px;min-width:0;background:var(--bg2,#0b1220);border:1px solid var(--line,#1f2a3d);border-radius:9px;color:var(--fg,#e5ecf5);padding:7px 9px;font:inherit}
.ctl-row input::placeholder{color:var(--mut,#8b9bb4)}
@media (max-width:700px){.ctl-card{flex-wrap:nowrap;gap:6px}
 .ctl-card .ctl-btn{padding:8px 10px;min-width:40px;min-height:40px;justify-content:center}.ctl-card .ctl-lbl,.ctl-card .ctl-flow .fl{display:none}}
/* 0.112.0: a session's own page has no pinned quick-prompt row any more: its name row (board: .pn) carries Terminal, Conversation Flow and End; 0.113.0: and the card has no prompt box either */
html.solo .ctl-card{display:none!important}
.ctl-row input:focus{outline:none;border-color:var(--accent,#38bdf8);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent,#38bdf8) 25%,transparent)}
.ctl-toast{position:fixed;bottom:16px;left:50%;transform:translateX(-50%);background:var(--fg,#0f172a);border:1px solid var(--line,#1f2a3d);color:var(--bg,#e5ecf5);padding:9px 16px;border-radius:999px;z-index:var(--z-toast,100000);font-size:13px;width:max-content;max-width:calc(100vw - 32px);box-sizing:border-box;text-align:center}
html.ctl-has-term .ctl-toast{bottom:auto;top:58px;box-shadow:0 6px 24px rgba(0,0,0,.45)}
.ctl-toast button{margin-left:10px;border:0;border-radius:999px;padding:5px 12px;background:var(--brand,#ec8a63);color:#111;font:700 13px system-ui,sans-serif;cursor:pointer}
.ctl-modal{position:fixed;inset:0;background:#000a;display:flex;align-items:center;justify-content:center;z-index:var(--z-dialog,99500)}
.ctl-box{width:min(460px,92vw);background:var(--panel,#0f172a);color:var(--fg,#e5ecf5);border:1px solid var(--line,#1f2a3d);border-radius:16px;padding:0;overflow:hidden}
.ctl-bd{padding:12px 18px 18px}
.ctl-box label{display:block;font-size:12px;color:var(--mut,#8b9bb4);margin:10px 0 4px}
.ctl-box input,.ctl-box select{width:100%;background:var(--bg2,#0b1220);border:1px solid var(--line,#1f2a3d);border-radius:9px;color:var(--fg,#e5ecf5);padding:8px;font:inherit}
.ctl-pick{display:flex;flex-direction:column;max-height:80vh;max-height:80dvh}.ctl-pick .ctl-bd{display:flex;flex-direction:column;gap:10px;min-height:0;flex:1 1 auto}
.ctl-pick .ctl-q{background:var(--bg2,#0b1220);border:1px solid var(--line,#1f2a3d);border-radius:10px;color:var(--fg,#e5ecf5);padding:10px;font:inherit;font-size:16px}
.ctl-list{overflow-y:auto;display:flex;flex-direction:column;gap:6px;min-height:0}
.ctl-pick{width:min(800px,96vw)}
.ctl-pick .ctl-tools{display:flex}.ctl-pick .ctl-tools .ctl-q{flex:1;min-width:0}
.ctl-pick .ctl-sort{display:none;gap:6px;overflow-x:auto;flex:none;padding-bottom:2px}.ctl-pick .ctl-sort button{flex:none;white-space:nowrap}.ctl-pick .ctl-sort button{border:1px solid var(--line,#1f2a3d);background:none;color:var(--mut,#8b9bb4);border-radius:999px;padding:6px 12px;font:600 12.5px system-ui,sans-serif;cursor:pointer}
.ctl-pick .ctl-sort button[aria-pressed=true]{background:var(--brand,#ec8a63);border-color:transparent;color:#111}
.ctl-pick .ctl-count{color:var(--mut,#8b9bb4);font-size:12px;padding:0 2px}
.ctl-th,.ctl-proj{display:grid;grid-template-columns:40px minmax(0,1fr) 160px 108px 92px 92px;align-items:center;column-gap:12px}
.ctl-th{padding:0 13px;color:var(--mut,#8b9bb4);font:600 11px system-ui,sans-serif;text-transform:uppercase;letter-spacing:.06em}.ctl-th button{border:0;background:none;color:inherit;font:inherit;text-transform:inherit;letter-spacing:inherit;text-align:left;padding:6px 0;cursor:pointer;white-space:nowrap}.ctl-th button:hover,.ctl-th button[aria-pressed=true]{color:var(--fg,#e5ecf5)}
.ctl-proj{width:100%;text-align:left;border:1px solid var(--line,#1f2a3d);background:var(--panel2,#16213a);color:var(--fg,#e5ecf5);border-radius:12px;padding:10px 12px;font:inherit;font-size:15px;cursor:pointer}
.ctl-proj:hover,.ctl-proj:focus-visible{border-color:var(--brand,#ec8a63);outline:none}.ctl-proj:disabled{opacity:.6;cursor:default}
.ctl-proj>span{min-width:0;display:flex;flex-direction:column;gap:2px;font-weight:600;overflow-wrap:anywhere}.ctl-proj small{color:var(--mut,#8b9bb4);font-size:12px;font-weight:500}
.ctl-proj .pm{display:contents}.ctl-proj .pc{min-width:0;font-size:12.5px;color:var(--mut,#8b9bb4);white-space:nowrap}.ctl-proj .pc:empty{display:block}
.ctl-proj .pc time{display:block}.ctl-proj .pc .lb{display:none;font-weight:600}
.ctl-modal:has(.ctl-pick){align-items:flex-start;padding-top:max(16px,6vh)}
.ctl-hhead{border:0;background:none;color:var(--mut,#8b9bb4);font:600 13px system-ui,sans-serif;text-align:left;padding:12px 4px 6px;cursor:pointer}
.ctl-proj em.tpl{display:inline-flex;align-items:center;flex:none;font-style:normal;font-size:11.5px;font-weight:600;border-radius:999px;padding:2px 8px;border:1px solid var(--line,#1f2a3d);color:var(--mut,#8b9bb4);white-space:nowrap;justify-self:start}
.ctl-proj em.tpl.gh{gap:4px}.ctl-proj em.tpl.gh .gi{width:12px;height:12px}.ctl-proj em.tpl.gh.private{color:var(--warn,#d97706);border-color:var(--warn,#d97706)}.ctl-proj em.tpl.gh.public{color:var(--work,#0a8f4a);border-color:var(--work,#0a8f4a)}
.ctl-proj em.tpl.on{color:var(--work,#0a8f4a);border-color:var(--work,#0a8f4a)}.ctl-proj em.tpl.gaps{color:var(--warn,#d97706);border-color:var(--warn,#d97706)}
.ctl-proj .tm{width:11px;height:11px;margin-right:5px;flex:none}
.ctl-proj i.pic{position:relative;width:40px;height:40px;border-radius:10px;display:flex;align-items:center;justify-content:center;font:700 13px system-ui,sans-serif;font-style:normal;letter-spacing:.02em;color:hsl(var(--h,210) 70% 78%);background:hsl(var(--h,210) 35% 22%);flex:none}
.ctl-proj i.pic.has{background-color:color-mix(in srgb,var(--fg,#e5ecf5) 10%,transparent);background-repeat:no-repeat;background-position:center;background-size:contain;background-origin:content-box;padding:4px;box-sizing:border-box}
.ctl-proj i.pic::after{content:"";position:absolute;right:-3px;bottom:-3px;width:11px;height:11px;border-radius:50%;background:var(--mut,#8b9bb4);border:2px solid var(--panel2,#16213a)}
.ctl-proj.up i.pic::after{background:var(--work,#0a8f4a)}
@media (max-width:640px){
  .ctl-th{display:none}.ctl-pick .ctl-sort{display:flex}
  .ctl-proj{grid-template-columns:40px minmax(0,1fr);row-gap:8px}
  .ctl-proj .pm{display:flex;flex-wrap:wrap;align-items:center;gap:6px 8px;grid-column:2}
  .ctl-proj .pc:empty{display:none}.ctl-proj .pc time{display:inline}
  .ctl-proj .pc .lb{display:inline}
}
.ctl-fly{position:fixed;z-index:97;pointer-events:none;color:var(--accent,#38bdf8);transition:transform .9s cubic-bezier(.3,.7,.2,1),opacity .9s}
.ctl-term{position:fixed;display:flex;flex-direction:column;background:#07090f;border:1px solid var(--accent,#1f2a3d);border-radius:12px;overflow:hidden;box-shadow:0 18px 50px #0008,0 0 0 1px #0003;min-width:320px;min-height:36px}
.ctl-term.max{left:8px!important;top:calc(8px + env(titlebar-area-height, 0px))!important;width:calc(100vw - 16px)!important;height:calc(100vh - 16px - env(titlebar-area-height, 0px))!important;height:calc(100dvh - 16px - env(titlebar-area-height, 0px))!important}
@media (max-width:699px),(max-width:899px) and (pointer:coarse){.ctl-term.max{left:0!important;top:0!important;width:100vw!important;height:100vh!important;height:100dvh!important;border-radius:0}}
.ctl-term.min{height:36px!important;min-height:0;width:280px!important}
.ctl-term.min iframe,.ctl-term.min .ctl-term-grip{display:none}
.ctl-term-bar{display:flex;align-items:center;gap:7px;height:36px;flex:none;padding:0 6px 0 11px;background:var(--panel2,#16213a);color:var(--fg,#e5ecf5);cursor:move;user-select:none;touch-action:none;font-size:13px}
.ctl-term-bar svg{fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round;flex:none}
.ctl-term-bar b{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-weight:600;min-width:3em;flex:0 1 auto}
.ctl-term-sp{flex:1}
.ctl-term-bar button{display:inline-flex;align-items:center;justify-content:center;width:28px;height:26px;border:0;border-radius:7px;background:transparent;color:inherit;font:inherit;font-size:14px;cursor:pointer;flex:none}
.ctl-term-bar button:hover{background:color-mix(in srgb,var(--fg,#e5ecf5) 14%,transparent)}
.ctl-term-bar button[data-a=x]:hover{background:#dc2626;color:#fff}
.ctl-term iframe{flex:1;width:100%;border:0;background:#07090f;display:block;transition:opacity .22s ease-out}
/* 20 Nov: a new terminal stays laid out at its final size but invisible (opacity only) until the frame has fitted, switched
   fonts and flushed its first output, so the text is never seen being drawn into place; a calm skeleton shows meanwhile */
.ctl-term.booting iframe{opacity:0;pointer-events:none}
/* the panel slides and fades in (no scale: scaling a panel with live text in it re-rasterises the glyphs and reads as jitter) */
html .ctl-term{animation:ctlin .24s cubic-bezier(.2,.8,.2,1) both}
@keyframes ctlin{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
@media (prefers-reduced-motion:reduce){html .ctl-term{animation:none}}
.ctl-tboot{display:none;position:absolute;left:0;right:0;top:36px;bottom:0;padding:16px 14px;background:#111;pointer-events:none;z-index:2;flex-direction:column;gap:11px;transition:opacity .22s ease-out}
.ctl-term.booting .ctl-tboot{display:flex}.ctl-term.booted .ctl-tboot{display:flex;opacity:0}
.ctl-term.min .ctl-tboot{display:none}
.ctl-tboot s{display:block;height:9px;border-radius:5px;background:linear-gradient(90deg,#ffffff0d,#ffffff1c,#ffffff0d);background-size:240% 100%;animation:ctlsk 1.6s ease-in-out infinite}
.ctl-tboot em{font:12.5px system-ui,sans-serif;font-style:normal;color:var(--mut,#8b9bb4);margin-top:4px}
@keyframes ctlsk{from{background-position:120% 0}to{background-position:-120% 0}}
@media (prefers-reduced-motion:reduce){.ctl-term iframe,.ctl-tboot{transition:none}.ctl-tboot s{animation:none}}
.ctl-rpend{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);z-index:5;display:none;align-items:center;gap:8px;padding:8px 16px;border-radius:999px;background:#10141fee;color:#eef0f6;border:1px solid #232a3e;font:600 13px system-ui,sans-serif;box-shadow:0 6px 20px #0006;pointer-events:none}
.ctl-tfail{position:absolute;left:0;right:0;top:36px;bottom:0;z-index:6;display:none;flex-direction:column;align-items:center;justify-content:center;gap:10px;padding:20px;text-align:center;background:#111;color:#eef0f6;font:14px/1.4 system-ui,sans-serif}
.ctl-term.failed .ctl-tfail{display:flex}.ctl-term.failed .ctl-tboot{display:none}
.ctl-tfail b{font-size:15px}.ctl-tfail span{color:#b4bccd;font-size:13px;max-width:30em}
.ctl-tfail button{appearance:none;min-height:40px;padding:0 20px;border-radius:10px;border:1px solid #ec8a63;background:#ec8a63;color:#1a1008;font:650 14px system-ui,sans-serif;cursor:pointer}
.ctl-rpend i{width:14px;height:14px;border-radius:50%;border:2px solid #eef0f640;border-top-color:#ec8a63;animation:ctlrspin .8s linear infinite}
@keyframes ctlrspin{to{transform:rotate(360deg)}}
.ctl-term.resuming .ctl-rpend{display:inline-flex}
.ctl-term-grip{position:absolute;right:0;bottom:0;width:18px;height:18px;cursor:nwse-resize;touch-action:none;background:linear-gradient(135deg,transparent 50%,var(--mut,#8b9bb4) 50%,var(--mut,#8b9bb4) 58%,transparent 58%,transparent 70%,var(--mut,#8b9bb4) 70%,var(--mut,#8b9bb4) 78%,transparent 78%)}
@media (max-width:1300px){#slot-header .ctl-lbl{display:none}#slot-header .ctl-btn{padding:6px 9px}}
.ctl-term.pinned{border-radius:0;border-width:0 0 1px 1px;box-shadow:none}
.ctl-term.pinned .ctl-term-grip{display:none}
/* the bar carries History, Pin, Maximise and Own window itself, so the menu does not repeat them */
.ctl-term-bar .ctl-term-menu [data-a=hist],.ctl-term-bar .ctl-term-menu [data-a=pin],.ctl-term-bar .ctl-term-menu [data-a=det],.ctl-term-bar .ctl-term-menu [data-a=max]{display:none}
.ctl-term-bar .tg .i-on{display:none}.ctl-term.pinned .ctl-term-bar .ctl-pin .i-on,.ctl-term.max .ctl-term-bar [data-a=max] .i-on{display:inline-flex}.ctl-term.pinned .ctl-term-bar .ctl-pin .i-off,.ctl-term.max .ctl-term-bar [data-a=max] .i-off{display:none}.ctl-term-bar .tg span{display:inline-flex}
.ctl-term.pinned .ctl-pin{color:var(--accent,#38bdf8);background:color-mix(in srgb,var(--accent,#38bdf8) 18%,transparent)}
.ctl-term.pinned.min{width:var(--ctl-dockw)!important}
html.ctl-nodock .ctl-pin{display:none}
.ctl-dock-edge{position:fixed;top:0;bottom:0;width:8px;cursor:ew-resize;z-index:150;touch-action:none}
.ctl-dock-edge:hover,.ctl-dock-edge:active{background:color-mix(in srgb,var(--accent,#38bdf8) 45%,transparent)}
.ctl-snap{position:fixed;top:0;bottom:0;z-index:149;background:color-mix(in srgb,var(--accent,#38bdf8) 16%,transparent);border-left:3px solid var(--accent,#38bdf8);pointer-events:none}
/* touch and small screens: big targets, a font-size control and a row of keys a phone keyboard lacks */
.ctl-term-keys .cap{display:inline-flex;flex-direction:column;align-items:center;justify-content:center;gap:1px;padding:0 5px}.ctl-term-keys .cap span{font-size:19px;line-height:1;display:flex}.ctl-term-keys .cap svg{width:19px;height:19px}.ctl-term-keys small{font:600 9.5px/1 system-ui,sans-serif;color:var(--mut,#8b9bb4);letter-spacing:.02em}
.ctl-term-hist{position:absolute;left:0;right:0;z-index:3;display:flex;flex-direction:column;background:#07090f;
  visibility:hidden;opacity:0;pointer-events:none;transition:opacity .16s ease,visibility 0s linear .16s}
/* 0.42.0: the history fades in over the live terminal and out again (it was display:none, then a blank "loading" page) */
.ctl-term-hist.on{visibility:visible;opacity:1;pointer-events:auto;transition:opacity .16s ease,visibility 0s}
@media (prefers-reduced-motion:reduce){.ctl-term-hist,.ctl-term-hist.on{transition:none}}
.ctl-term-hist>pre{flex:1;margin:0;overflow-y:auto;overscroll-behavior:contain;-webkit-overflow-scrolling:touch;touch-action:pan-y;padding:6px 5px 64px;
  white-space:break-spaces;word-break:break-all;line-break:anywhere;font-family:ui-monospace,'DejaVu Sans Mono',Menlo,monospace;line-height:1.25;color:#d8dee9}
.ctl-term-hist .live{position:absolute;right:12px;bottom:12px;border:0;border-radius:999px;padding:11px 18px;background:var(--brand,#ec8a63);color:#111;font:700 15px system-ui,sans-serif;box-shadow:0 6px 20px #0008}
.ctl-term-hist>pre{position:relative}
.ctl-term-hist .hbar{flex:none;display:flex;align-items:center;gap:8px;padding:7px 10px;background:color-mix(in srgb,var(--brand,#ec8a63) 22%,#111);border-bottom:2px solid var(--brand,#ec8a63);color:#fff;font:600 13px system-ui,sans-serif}
.ctl-term-hist .hk{background:var(--brand,#ec8a63);color:#111;border-radius:6px;padding:2px 8px;font-size:12px;letter-spacing:.05em;text-transform:uppercase}
.ctl-term-hist .ht{flex:1;font-variant-numeric:tabular-nums;font-size:14px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.ctl-term-hist .hn{color:#fffa;font-size:11.5px;font-weight:500}
.ctl-term-hist .hload{position:absolute;inset:0;display:none;flex-direction:column;align-items:center;justify-content:center;gap:14px;color:#fff;font:600 16px system-ui,sans-serif;text-align:center;padding:20px;pointer-events:none}
.ctl-term-hist.loading .hload{display:flex}.ctl-term-hist .hload i{width:38px;height:38px;border-radius:50%;border:4px solid #fff3;border-top-color:var(--brand,#ec8a63);animation:ctlspin .8s linear infinite}
.ctl-term-hist .hload.err i{display:none}
@keyframes ctlspin{to{transform:rotate(360deg)}}@media (prefers-reduced-motion:reduce){.ctl-term-hist .hload i{animation-duration:2.4s}}
.ctl-term-hist i.tsm{display:inline}
.ctl-term-hist .ln{display:block}
/* the owner's own messages: his picture at a readable size, and the message in a tinted block so it stands out from Claude's replies (17 Nov) */
.ctl-term-hist .me{display:inline-block;width:26px;height:26px;margin-right:8px;vertical-align:middle;border-radius:50%;
  background:url(/api/avatar) center/cover;box-shadow:0 0 0 2px var(--me,#ec8a63);text-indent:0}
.ctl-term-hist .ln.mine{background:rgba(236,138,99,.13);border-left:3px solid #ec8a63;padding:6px 10px 0 44px;text-indent:-34px;margin-top:8px;border-radius:8px 8px 0 0}
.ctl-term-hist .ln.mine.more{margin-top:0;padding-top:0;border-radius:0;text-indent:calc(var(--cw,1ch) * -2)}
.ctl-term-hist .ln.mine.end{padding-bottom:6px;margin-bottom:6px;border-radius:0 0 8px 8px}
.ctl-term-hist .ln.mine.end:not(.more){border-radius:8px}
.ctl-term-hist .thumb{display:inline-block;vertical-align:top;width:120px;height:90px;margin:4px 6px 4px 0;border-radius:8px;border:1px solid rgba(255,255,255,.18);
  background:#111 center/cover no-repeat;cursor:zoom-in;text-indent:0}.ctl-term-hist .ln::after{content:'\200b'}
.ctl-term-hist .c1{display:inline-block;width:var(--cw,1ch);overflow:visible;white-space:pre;letter-spacing:0;text-indent:0}
.ctl-term-hist.conv>pre{white-space:pre-wrap;word-break:normal;line-break:auto;overflow-wrap:anywhere}
.ctl-term-size{font-size:12px;color:var(--mut,#8b9bb4);white-space:nowrap;flex:none;min-width:7.5em;text-align:center}
.ctl-term-menu{position:absolute;right:6px;top:calc(100% + 4px);z-index:20;display:flex;flex-direction:column;min-width:220px;padding:6px;cursor:default;
  background:var(--panel2,#16213a);border:1px solid var(--line,#2a3550);border-radius:12px;box-shadow:0 12px 32px #0009}
.ctl-term-menu[hidden]{display:none}
.ctl-term-bar{position:relative;min-width:0;align-self:stretch}  /* never wider than its window: on a narrow phone the title gives way, so the buttons stay at the right edge with Close last (17 Nov) */
.ctl-term-bar .ctl-term-menu>button{width:auto!important;height:40px!important;justify-content:flex-start;gap:12px;padding:0 12px;font:500 14px system-ui,sans-serif;border-radius:8px}
/* 0.110.0: a narrow panel (a phone, a narrow float or dock) gives the title its room: the terminal glyph and the pencil leave the bar (the note is the first line of the menu), so the session name fits */
.ctl-term{container-type:inline-size}
.ctl-term-menu .nar{display:none!important}
@container (max-width:459px){.ctl-term-bar>svg:first-child,.ctl-term-bar .ctl-term-note{display:none!important}.ctl-term-menu .nar{display:flex!important}.ctl-term-bar b{min-width:5em}}
.ctl-term-menu .mrow{display:flex;align-items:center;gap:6px;padding:4px 6px 8px 12px;margin-bottom:4px;border-bottom:1px solid var(--line,#2a3550);font:500 14px system-ui,sans-serif}
.ctl-term-menu .mrow>span:first-child{flex:1}
.ctl-term-bar .ctl-term-menu .fs{min-width:40px;height:34px;border:1px solid var(--line,#2a3550);border-radius:8px}
@media (max-width:699px){.ctl-term-menu .wide{display:none!important}}
html.ctl-has-term,html.ctl-has-term body{overscroll-behavior:none}
.ctl-term iframe{touch-action:none}
.ctl-term.max .ctl-term-grip{display:none}
.ctl-term-keys{display:none;gap:5px;padding:6px 8px;background:var(--panel2,#16213a);border-top:1px solid var(--line,#1f2a3d);overflow-x:auto;flex:none;scrollbar-width:none}
.ctl-term.keys .ctl-term-keys{display:flex}.ctl-term.min .ctl-term-keys{display:none}
.ctl-term-compose{display:none;gap:6px;padding:6px 8px 0;background:var(--panel2,#16213a);flex:none;margin:0}
.ctl-term.keys .ctl-term-compose,.ctl-term.compose .ctl-term-compose,.ctl-term.cbox .ctl-term-compose{display:flex}
.ctl-term.cbox:not(.keys) .ctl-term-compose{padding-bottom:6px}
/* the message box carries Dictate and Attach, so the menu offers Attach only while the box is hidden */
.ctl-term.cbox .ctl-term-bar .ctl-term-menu [data-a=att]{display:none}
.ctl-term.compose:not(.keys) .ctl-term-compose{padding-bottom:6px}
@media (pointer:coarse),(max-width:699px){.ctl-term-bar .dsk{display:none}}
.ctl-term.dropping::after{content:'Drop to attach';position:absolute;inset:34px 0 0;display:flex;align-items:center;justify-content:center;background:rgba(236,138,99,.18);border:2px dashed var(--brand,#ec8a63);color:#fff;font:700 18px system-ui,sans-serif;pointer-events:none;z-index:9}.ctl-term.min .ctl-term-compose{display:none}
.ctl-term-compose textarea{flex:1;min-width:0;min-height:40px;max-height:120px;resize:none;border:1px solid var(--line,#1f2a3d);border-radius:10px;background:var(--panel,#0f172a);color:var(--fg,#e5ecf5);font:16px/1.35 system-ui,sans-serif;padding:9px 10px}
.ctl-term-compose .pr{display:none}
.ctl-term-compose{position:relative}
.ctl-term-compose .tray{position:absolute;left:0;right:0;bottom:100%;display:flex;gap:8px;padding:8px 10px 6px;overflow-x:auto;background:var(--ctl-tbg,#07090f);border-top:1px solid color-mix(in srgb,var(--fg,#e5ecf5) 16%,transparent);z-index:3}
.ctl-term-compose .tray[hidden]{display:none}
.ctl-term-compose .tray .hint{display:none;align-self:center;font-size:12px;opacity:.7;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}.ctl-term-compose .tray.tf .hint{display:block}
.ctl-term-compose .tn{flex:none;align-self:center;white-space:pre;font:600 12px/1.3 system-ui,sans-serif;color:var(--mut,#8b9bb4);padding:0 4px}
.ctl-term-compose .ti{position:relative;flex:none;width:58px;height:58px;border-radius:10px;border:1px solid color-mix(in srgb,var(--fg,#e5ecf5) 20%,transparent);background:#2a2f3a center/cover no-repeat;display:flex;flex-direction:column;align-items:center;justify-content:flex-end;gap:1px;padding-bottom:6px;box-sizing:border-box;overflow:hidden}
.ctl-term-compose .ti i{font:700 12px system-ui,sans-serif;font-style:normal;color:var(--brand,#ec8a63)}
.ctl-term-compose .ti small{font:10px system-ui,sans-serif;color:var(--mut,#8b9bb4);max-width:52px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
/* 0.56.0: each chip carries its upload: a bar along the bottom and the % (or Queued, Retrying, Failed) over it */
.ctl-term-compose .ti .pc{position:absolute;left:0;right:0;top:50%;transform:translateY(-62%);text-align:center;font:700 12px/1 system-ui,sans-serif;font-style:normal;color:#fff;text-shadow:0 1px 3px #000c;pointer-events:none}
.ctl-term-compose .ti .pc:empty{display:none}
.ctl-term-compose .ti .pg{position:absolute;left:5px;right:5px;bottom:4px;height:4px;border-radius:2px;background:#0008;overflow:hidden;display:none}
.ctl-term-compose .ti.up .pg,.ctl-term-compose .ti.bad .pg{display:block}
.ctl-term-compose .ti .pg s{display:block;height:100%;width:0;background:var(--brand,#ec8a63);transition:width .25s linear}
.ctl-term-compose .ti.up::before{content:'';position:absolute;inset:0;background:#0007;pointer-events:none}
.ctl-term-compose .ti.up:not(.pic) i,.ctl-term-compose .ti.bad:not(.pic) i{visibility:hidden}
.ctl-term-compose .ti.up small,.ctl-term-compose .ti.bad small{position:relative;margin-bottom:5px;color:#fff;text-shadow:0 1px 2px #000}
.ctl-term-compose .ti.wt .pg s{background:#d6a23a}
.ctl-term-compose .ti.bad{border-color:#e5484d}.ctl-term-compose .ti.bad::before{content:'';position:absolute;inset:0;background:#e5484d33;pointer-events:none}
.ctl-term-compose .ti.bad .pg s{background:#e5484d}.ctl-term-compose .ti.bad .pc,.ctl-term-compose .ti.wt .pc{font-size:10px;top:auto;bottom:10px;transform:none}
.ctl-term-compose .ti.bad small,.ctl-term-compose .ti.wt small{visibility:hidden}
.ctl-term-compose .ti .tr{position:absolute;left:3px;top:3px;width:22px;height:22px;padding:0;border:0;border-radius:50%;background:var(--brand,#ec8a63);color:#111;font:700 14px/22px system-ui,sans-serif;min-width:0;cursor:pointer}
.ctl-term-compose .ti .tr[hidden]{display:none}
.ctl-term-compose .ti.fl{border-style:dashed}.ctl-term-compose .ti.fl i{color:var(--accent,#38bdf8)}
@media (pointer:coarse){.ctl-term-compose .ti .tx{width:24px;height:24px;line-height:24px;font-size:14px}.ctl-term-compose .ti .tr{width:26px;height:26px;line-height:26px}}
.ctl-term-compose .snd.wait{opacity:.5}
.ctl-term-compose .tray.hold .hint{display:block;opacity:1;color:var(--brand,#ec8a63);font-weight:600;white-space:normal;line-height:1.25}
.ctl-attm{position:absolute;right:52px;bottom:calc(100% + 6px);z-index:6;display:flex;flex-direction:column;min-width:220px;padding:6px;background:var(--panel2,#16213a);border:1px solid var(--line,#2a3550);border-radius:12px;box-shadow:0 12px 32px #0009}
.ctl-attm button{display:flex;align-items:center;gap:12px;height:42px;padding:0 12px;border:0;border-radius:8px;background:none;color:var(--fg,#e5ecf5);font:500 14px system-ui,sans-serif;cursor:pointer;text-align:left;white-space:nowrap}
.ctl-attm button:hover,.ctl-attm button:focus-visible{background:color-mix(in srgb,var(--fg,#e5ecf5) 10%,transparent);outline:none}
.ctl-attm svg{flex:none;fill:none;stroke:currentColor;stroke-width:1.9;stroke-linecap:round;stroke-linejoin:round;color:var(--brand,#ec8a63)}
.ctl-pickf{position:fixed;inset:0;z-index:2147483000;display:flex;align-items:center;justify-content:center;background:#0009;padding:16px}
.ctl-pickf>div{display:flex;flex-direction:column;width:min(560px,100%);max-height:min(640px,calc(100vh - 32px));background:var(--panel,#10141f);color:var(--fg,#e5ecf5);border:1px solid var(--line,#232a3e);border-radius:16px;box-shadow:0 20px 50px #000a;overflow:hidden;font:14px/1.35 system-ui,sans-serif}
.ctl-pickf .pbar{margin-bottom:8px}
.ctl-pickf input{box-sizing:border-box;width:auto;min-width:0;height:44px;margin:0 12px 8px;padding:10px 12px;border:1px solid var(--line,#232a3e);border-radius:10px;background:var(--bg2,#0b0e17);color:var(--fg,#e5ecf5);font:16px system-ui,sans-serif}
.ctl-pickf .pft{display:flex;gap:6px;padding:0 12px 8px}.ctl-pickf .pft button{flex:none;width:auto;min-width:0;height:34px;padding:0 12px;border:1px solid var(--line,#232a3e);border-radius:16px;background:none;color:var(--fg2,#bcc2d3);font:500 13px system-ui,sans-serif;cursor:pointer}
.ctl-pickf .pft button[aria-pressed=true]{background:var(--brand,#ec8a63);border-color:transparent;color:#111}
.ctl-pickf ul{list-style:none;margin:0;padding:0 6px 8px;overflow-y:auto;flex:1;min-height:120px}
.ctl-pickf li button{display:flex;align-items:center;gap:12px;width:100%;min-height:56px;padding:6px 10px;border:0;border-radius:10px;background:none;color:inherit;font:inherit;text-align:left;cursor:pointer}
.ctl-pickf li button:hover,.ctl-pickf li button:focus-visible{background:color-mix(in srgb,var(--fg,#e5ecf5) 8%,transparent);outline:none}
.ctl-pickf .th{position:relative;flex:none;width:44px;height:44px;border-radius:8px;background:var(--panel2,#171c2b);display:flex;align-items:center;justify-content:center;font:700 10px system-ui,sans-serif;color:var(--brand,#ec8a63);overflow:hidden}
.ctl-pickf .th img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}
.ctl-pickf .nm{flex:1;min-width:0}.ctl-pickf .nm b{display:block;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.ctl-pickf .nm small{display:block;color:var(--mut,#8a92a8);font-size:12px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.ctl-pickf .em{padding:24px 16px;color:var(--mut,#8a92a8);text-align:center}
@media (max-width:599px){.ctl-pickf{align-items:flex-end;padding:0}.ctl-pickf>div{width:100%;max-height:85vh;border-radius:16px 16px 0 0}}
.ctl-term-compose .ti .tx{position:absolute;top:3px;right:3px;width:18px;height:18px;padding:0;border:0;border-radius:50%;background:rgba(0,0,0,.7);color:#fff;font:700 12px/18px system-ui,sans-serif;min-width:0;cursor:pointer}
.ctl-term-compose .att,.ctl-term-compose .snd{flex:none;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:1px;width:40px;height:40px;min-width:0;padding:0;
  border:1px solid color-mix(in srgb,var(--fg,#e5ecf5) 14%,transparent);border-radius:10px;background:color-mix(in srgb,var(--fg,#e5ecf5) 7%,transparent);color:var(--mut,#8b9bb4);cursor:pointer;box-sizing:border-box}
.ctl-term-compose .att{margin-right:-4px}  /* the two buttons sit together */
.ctl-term-compose .att:active,.ctl-term-compose .snd:active{background:color-mix(in srgb,var(--fg,#e5ecf5) 18%,transparent)}
.ctl-term-compose .snd svg{width:20px;height:20px}.ctl-term-compose .att svg{width:19px;height:19px}
.ctl-term-compose .snd small{font:700 8.5px/1 system-ui,sans-serif;color:var(--brand,#ec8a63);letter-spacing:.04em;text-transform:lowercase}
.ctl-term.keys.ovl .ctl-term-compose{position:absolute;left:0;right:0;z-index:2;margin:0;padding:2px 6px 2px 8px;align-items:center;gap:8px;box-sizing:border-box;
  background:var(--ctl-tbg,#07090f);border-top:1px solid #8b9bb488;border-bottom:1px solid #8b9bb488}
.ctl-term.keys.ovl .ctl-term-compose.off{display:none}
.ctl-term.keys.ovl .ctl-term-compose .pr{display:block;color:var(--ctl-tfg,#d2d2d2);font:600 18px ui-monospace,monospace;flex:none}
.ctl-term.keys.ovl .ctl-term-compose textarea{background:transparent;border:0;padding:6px 0;color:var(--ctl-tfg,#d2d2d2);font-family:var(--ctl-tff,ui-monospace,monospace);font-size:var(--ctl-tfs,14px);line-height:1.3;min-height:0;padding:4px 0}
.ctl-term.keys.ovl .ctl-term-compose textarea:focus{outline:none}
.ctl-term.keys.ovl .ctl-term-compose .snd{min-height:40px}
.ctl-term-compose .snd:disabled{opacity:.5}
/* voice (board_speech): the mic in the message row, the speaker in the title bar */
.ctl-term-compose .mic{flex:none;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:1px;width:40px;height:40px;min-width:0;padding:0;margin-right:-4px;
  border:1px solid color-mix(in srgb,var(--fg,#e5ecf5) 14%,transparent);border-radius:10px;background:color-mix(in srgb,var(--fg,#e5ecf5) 7%,transparent);color:var(--mut,#8b9bb4);cursor:pointer;box-sizing:border-box;position:relative}
.ctl-term-compose .mic svg{width:20px;height:20px}.ctl-term-compose .mic small{display:none;font:700 9px/1 system-ui,sans-serif;font-variant-numeric:tabular-nums}
.ctl-term-compose .mic.rec{background:#dc2626;border-color:#dc2626;color:#fff;box-shadow:0 0 0 calc(var(--lvl,0) * 9px) #dc262655;transition:box-shadow .08s}
.ctl-term-compose .mic.rec small,.ctl-term-compose .mic.busy small{display:block}.ctl-term-compose .mic.rec svg{width:16px;height:16px}
.ctl-term-compose .mic.busy{color:var(--brand,#ec8a63)}.ctl-term-compose .mic.busy svg{animation:ctlspin 1s linear infinite;width:16px;height:16px}
.ctl-term-compose .mic:active{background:color-mix(in srgb,var(--fg,#e5ecf5) 18%,transparent)}
/* the voice sheet: Tap to talk / Listen to replies / Conversation as three rows with a switch, one state line on top */
.ctl-term-vmenu{min-width:272px;max-width:min(330px,calc(100vw - 20px))}
.ctl-term-vmenu .vstate{display:flex;align-items:center;gap:9px;padding:7px 12px 9px;margin-bottom:4px;border-bottom:1px solid var(--line,#2a3550);font:600 13px system-ui,sans-serif;color:var(--fg,#e5ecf5)}
.ctl-term-vmenu .vstate i{flex:none;width:9px;height:9px;border-radius:50%;background:var(--mut,#8b9bb4)}
.ctl-term-vmenu[data-vs=listening] .vstate i{background:var(--work,#22c55e)}.ctl-term-vmenu[data-vs=thinking] .vstate i{background:var(--accent,#38bdf8)}
.ctl-term-vmenu[data-vs=speaking] .vstate i,.ctl-term-vmenu[data-vs=armed] .vstate i{background:var(--brand,#ec8a63)}.ctl-term-vmenu[data-vs=paused] .vstate i{background:var(--warn,#f59e0b)}
.ctl-term-vmenu[data-vs]:not([data-vs='']) .vstate i{animation:ctlvdot 1.4s ease-in-out infinite}
@keyframes ctlvdot{50%{transform:scale(.6);opacity:.55}}
.ctl-term-bar .ctl-term-vmenu>button{height:auto!important;min-height:48px;padding:6px 12px;align-items:center;text-align:left}
.ctl-term-vmenu .si{flex:none;display:inline-flex;width:20px;justify-content:center}
.ctl-term-vmenu .vt{flex:1;min-width:0;display:flex;flex-direction:column;gap:1px;line-height:1.25}.ctl-term-vmenu .vt b{font-weight:650;font-size:14px;min-width:0;white-space:normal}.ctl-term-vmenu .vt small{font-size:11.5px;color:var(--mut,#8b9bb4);font-weight:400}
.ctl-term-vmenu .vsw{flex:none;position:relative;width:34px;height:20px;border-radius:999px;background:color-mix(in srgb,var(--fg,#e5ecf5) 20%,transparent);transition:background .18s}
.ctl-term-vmenu .vsw::after{content:"";position:absolute;left:2px;top:2px;width:16px;height:16px;border-radius:50%;background:#fff;transition:transform .18s cubic-bezier(.2,.8,.2,1)}
.ctl-term-vmenu .say.on .vsw,.ctl-term-vmenu .flow.on .vsw{background:var(--brand,#ec8a63)}.ctl-term-vmenu .flow.on .vsw{background:var(--work,#22c55e)}
.ctl-term-vmenu .say.on .vsw::after,.ctl-term-vmenu .flow.on .vsw::after{transform:translateX(14px)}
.ctl-term-vmenu .say.lock{opacity:.55}.ctl-term-vmenu .say.lock .vsw{background:var(--work,#22c55e)}.ctl-term-vmenu .say.lock .vsw::after{transform:translateX(14px)}
.ctl-term-vmenu .say.lock.lockoth .vsw{background:color-mix(in srgb,var(--fg,#e5ecf5) 20%,transparent)}.ctl-term-vmenu .say.lock.lockoth .vsw::after{transform:none}.ctl-term-vmenu .say.lock.lockoth.on .vsw{background:var(--brand,#ec8a63)}.ctl-term-vmenu .say.lock.lockoth.on .vsw::after{transform:translateX(14px)}
.ctl-term-vmenu .say.load .si svg{animation:ctlsay 1s ease-in-out infinite}.ctl-term-vmenu .say.play .si{color:var(--brand,#ec8a63)}
.ctl-term-vmenu .vtalk.rec .si{color:#dc2626}
/* the voice button: quiet when off, a soft ring (transform/opacity only) breathing in the state's colour when not */
.ctl-term-bar .voice{position:relative;overflow:visible}
.ctl-term-bar .voice::after{content:"";position:absolute;inset:2px;border-radius:inherit;border:1.5px solid currentColor;opacity:0;pointer-events:none}
.ctl-term-bar .voice[data-vs=armed]{color:var(--brand,#ec8a63);background:color-mix(in srgb,var(--brand,#ec8a63) 18%,transparent)}
.ctl-term-bar .voice[data-vs=listening]{color:var(--work,#22c55e);background:color-mix(in srgb,var(--work,#22c55e) 20%,transparent)}
.ctl-term-bar .voice[data-vs=thinking]{color:var(--accent,#38bdf8);background:color-mix(in srgb,var(--accent,#38bdf8) 18%,transparent)}
.ctl-term-bar .voice[data-vs=speaking]{color:#fff;background:var(--brand,#ec8a63)}
.ctl-term-bar .voice[data-vs=paused]{color:var(--warn,#f59e0b);background:color-mix(in srgb,var(--warn,#f59e0b) 18%,transparent)}
.ctl-term-bar .voice[data-vs=listening]::after,.ctl-term-bar .voice[data-vs=speaking]::after{animation:ctlvring 1.8s ease-out infinite}
.ctl-term-bar .voice[data-vs=thinking]::after{animation:ctlvring 1.1s ease-in-out infinite}
@keyframes ctlvring{from{transform:scale(.85);opacity:.8}to{transform:scale(1.5);opacity:0}}
.ctl-term-bar .mic.rec{color:#fff;background:#dc2626}
/* Conversation Flow in one tap (0.58.6): the headset in a session's card and its terminal's title bar; lit while Flow is on for that session */
.ctl-btn.ctl-flow.on{color:var(--work,#22c55e);border-color:var(--work,#22c55e);background:color-mix(in srgb,var(--work,#22c55e) 16%,transparent)}
html.solo .slot[data-term] .ctl-btn.ctl-flow{display:inline-flex}  /* the Terminal button goes once its terminal is open; Flow stays */
@media (max-width:480px){.ctl-btn.ctl-flow .fl{display:none}.ctl-btn.ctl-flow{padding:6px 9px}}
@keyframes ctlsay{50%{opacity:.35}}
.ctl-term-menu .vrow{display:flex;align-items:center;gap:6px;padding:2px 6px 2px 12px;font:500 14px system-ui,sans-serif}.ctl-term-menu .vrow>span:first-child{flex:1}
.ctl-term-bar .ctl-term-menu .vrow button{width:auto;min-width:40px;height:34px;padding:0 8px;border:1px solid var(--line,#2a3550);border-radius:8px;font:600 13px system-ui,sans-serif}
.ctl-term-menu .vsetl{width:100%;text-align:left;border-top:1px solid var(--line,#2a3550);margin-top:6px;padding-top:9px;color:var(--accent,#38bdf8)}
.ctl-term-menu .vsep{border-top:1px solid var(--line,#2a3550);margin:6px 0 4px;padding:6px 12px 2px;font:700 11px system-ui,sans-serif;letter-spacing:.06em;text-transform:uppercase;color:var(--mut,#8b9bb4)}
.ctl-term-keys button{flex:none;min-width:40px;height:42px;padding:0 7px;border:1px solid var(--line,#1f2a3d);border-radius:9px;background:var(--panel,#0f172a);color:var(--fg,#e5ecf5);font:600 14px/1 ui-monospace,monospace;touch-action:manipulation}
.ctl-term-keys button:active{background:var(--accent,#38bdf8);color:#fff}
.ctl-term-bar .fs{font:700 12px/1 system-ui,sans-serif;width:auto;padding:0 6px}
@media (pointer:coarse),(max-width:699px){
 .ctl-term-bar{height:46px;gap:4px;font-size:15px;padding-left:12px}
 .ctl-term-bar button{width:42px;height:38px;border-radius:9px}
 .ctl-term-bar button svg{width:19px;height:19px}
 .ctl-term-bar .fs{font-size:14px;width:auto;min-width:40px}
 .ctl-term.min{height:46px!important}
 .ctl-term-grip{width:28px;height:28px}
}
@media (max-width:699px){.ctl-term-bar [data-a=min],.ctl-term-bar [data-a=max]{display:none}}
@media (max-width:699px){.ctl-term:not(.min):not(.max){left:6px!important;width:calc(100vw - 12px)!important}}
@media (max-width:699px){.ctl-term{min-width:0}}
@media (max-width:360px){.ctl-term-bar>button{width:38px!important}}  /* a phone at 140% is under 320px wide: the panel must not overflow it */
@media (max-width:300px){.ctl-term-bar{gap:2px;padding-left:8px}.ctl-term-bar>svg{display:none}.ctl-term-bar b{min-width:1.5em}.ctl-term-bar>button{width:29px!important}}  /* a small phone at large text: Close must still fit (29px since the Flow headset joined the bar, 0.58.6) */
</style>
<script>
(function(){
  var me=null;
  /* the board's own drawings: a terminal window and the request bubble (the same shapes as the page's key) */
  var SESS='<svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true">@IC_NEWTERM@</svg>'; /* the New project button (board_icons.py) */
  var OPENF='<svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true"><path d="@IC_OPEN@"/></svg>'; /* OPEN a project’s session */
  var TERM='<svg width="15" height="15" viewBox="0 0 24 24" aria-hidden="true"><rect x="2.5" y="4.5" width="19" height="15" rx="2.6"/><path d="M6.6 9.6l3 2.4-3 2.4M12 14.6h5"/></svg>';
  var HEADSET='<svg width="15" height="15" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 15v-3a8 8 0 0 1 16 0v3"/><path d="M4 14.5h3.2v5.5H5.6A1.6 1.6 0 0 1 4 18.4zM20 14.5h-3.2v5.5h1.6a1.6 1.6 0 0 0 1.6-1.6z"/></svg>';
  /* Conversation Flow in one tap (the owner, 18 Nov): every headset button names its session in data-flow; lit while Flow is on for it */
  function flowMark(){var on=window.boardFlow&&window.boardFlow.state().session;
    document.querySelectorAll('[data-flow]').forEach(function(b){var o=!!on&&b.dataset.flow===on;b.classList.toggle('on',o);b.setAttribute('aria-pressed',o?'true':'false')});
    Object.keys(panels).forEach(vUI)}
  var VOICEI='<svg width="15" height="15" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 10v4M8 7v10M12 4v16M16 8v8M20 10.5v3" stroke-width="2"/></svg>';
  /* the one voice control's face: every panel redraws it when Flow, the reader or the mic changes state */
  function vUI(s){var p=panels[s];if(p&&p.__vui)p.__vui()}
  function flowOn(){return !!(window.boardFlow&&window.boardFlow.state().session)}
  function flowTap(s){if(!window.boardFlow){toast('Not ready: try again');return}window.boardFlow.toggle(s);flowMark()}
  /* Conversation locks Listen to replies in every session's sheet, so every panel redraws when it starts or stops */
  document.addEventListener('board:flow',function(){flowMark();Object.keys(panels).forEach(vUI)});
  var ASK='<svg width="26" height="26" viewBox="0 0 24 24" aria-hidden="true" fill="currentColor" fill-opacity=".2" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M7 3.5h10a4 4 0 0 1 4 4v5a4 4 0 0 1-4 4h-5.5L7 21v-4.5a4 4 0 0 1-4-4v-5a4 4 0 0 1 4-4z"/><path fill="none" d="M8.5 7.6l3 2.4-3 2.4M13.5 12.6h3"/></svg>';
  function api(path,body){return window.boardApi(path,body,{throw:1})}
  function buzz(x){try{window.boardBuzz&&window.boardBuzz(x)}catch(e){}}
  function toast(t,o){if(window.boardToast)return window.boardToast(t,o);[].forEach.call(document.querySelectorAll('.ctl-toast'),function(o){o.remove()});var d=document.createElement('div');d.className='ctl-toast';d.textContent=t;document.body.appendChild(d);setTimeout(function(){d.remove()},3800)}
  function fly(from){try{var r=from.getBoundingClientRect(),e=document.createElement('div');e.className='ctl-fly';e.innerHTML=ASK;e.style.left=r.left+'px';e.style.top=r.top+'px';document.body.appendChild(e);
    requestAnimationFrame(function(){e.style.transform='translate(0,-120px) scale(1.6)';e.style.opacity='0'});setTimeout(function(){e.remove()},1000)}catch(x){}}
  /* Web terminals open as panels on this page: drag by the title bar, resize from the corner, maximise,
     minimise, close, or detach into a window of their own that survives leaving this page. A panel can be
     PINNED to the right edge (where every new terminal opens, when there is room; the pin button or a drag
     against the edge pins one again): pinned panels share one dock,
     stacked top to bottom, and the board shrinks to the space left, reflowing as if the window were that
     narrow. Drag the dock's left edge to widen it; drag a pinned panel's title bar off to float it again.
     Open panels (and the dock) come back, reconnected, when this tab moves to another board view. */
  var KEY='board-term-panels', z=200, panels={}, dock=[], dockW=0, MINDOCK=360;
  function minPage(){/* 900px of page beside the dock, plus whatever the style keeps for itself on the left (Bridge's rail) */var p=0;try{p=parseFloat(getComputedStyle(document.documentElement).paddingLeft)||0}catch(x){}return p?Math.max(900+p,1040):900}/* with a rail the page must stay at or above Bridge's 1040px rail breakpoint, or docking flips it to the phone bottom nav */
  /* 0.56.0: attachments go up through Files' resumable uploads (board_upload_client.js, the one client both pages
     use). One engine for the whole board; each job remembers its session (ctx) so its chip lands in that panel, also
     after a reload (a small file carries on by itself, a big one asks to be chosen again). */
  function attachEngine(){if(window.boardAttach)return window.boardAttach;if(!window.BoardUpload)return null;
    var E=window.boardAttach=BoardUpload.engine({tag:'attach',attach:true,onPaint:function(){Object.keys(panels).forEach(function(k){if(panels[k].__attPaint)panels[k].__attPaint()})}});
    E.restore().then(function(got){got.forEach(function(j){var p=panels[j.ctx];if(p&&p.__adopt)p.__adopt(j)})});return E}
  if(window.BoardUpload)setTimeout(attachEngine,0);
  /* Pick from Files: an item already in Files (From you or From Claude), by its server path */
  function pickFromFiles(cb){var old=document.querySelector('.ctl-pickf');if(old)old.remove();
    var ov=document.createElement('div');ov.className='ctl-pickf';ov.setAttribute('role','dialog');ov.setAttribute('aria-modal','true');ov.setAttribute('aria-label','Pick from Files');
    ov.innerHTML='<div><div class="pbar">'+XBTN+'<div class="pb-t"><h3>Pick from Files</h3></div></div><input type="search" placeholder="Search Files" aria-label="Search Files">'+
      '<div class="pft" role="group" aria-label="Which files"><button type="button" data-d="" aria-pressed="true">All</button><button type="button" data-d="in" aria-pressed="false">From you</button><button type="button" data-d="out" aria-pressed="false">From Claude</button></div><ul></ul></div>';
    document.body.appendChild(ov);var q=ov.querySelector('input'),ul=ov.querySelector('ul'),dir='',seq=0,tm=null,prevFocus=document.activeElement;
    function close(){ov.remove();mshut(ov)}
    mopen(ov,{close:close,opener:prevFocus});
    var esc=window.boardEsc;
    function sz(n){n=+n||0;return n<1024?n+' B':n<1048576?Math.round(n/1024)+' KB':n<1073741824?(n/1048576).toFixed(n<10485760?1:0)+' MB':(n/1073741824).toFixed(1)+' GB'}
    function when(ts){try{return new Intl.DateTimeFormat('en-GB',{timeZone:'Europe/London',day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'}).format(new Date(ts*1000))}catch(x){return ''}}
    function load(){var my=++seq;ul.innerHTML='<li class="em">Loading…</li>';var b={limit:40};if(q.value.trim())b.q=q.value.trim();if(dir)b.dir=dir;
      api('/api/control/shares',b).then(function(j){if(my!==seq)return;var its=(j&&j.items||[]).filter(function(i){return i.store&&i.kind==='file'});
        if(!its.length){ul.innerHTML='<li class="em">'+(q.value.trim()?'Nothing in Files matches that':'Nothing in Files yet')+'</li>';return}
        ul.innerHTML=its.map(function(i){var ext=(String(i.name||'').split('.').pop()||'file').slice(0,4).toUpperCase();
          return '<li><button type="button" data-id="'+esc(i.id)+'" data-n="'+esc(i.title||i.name)+'"><span class="th">'+esc(ext)+(i.thumb?'<img alt="" loading="lazy" src="/s/'+encodeURIComponent(i.id)+'/thumb?v='+(i.versions||1)+'">':'')+'</span>'+
            '<span class="nm"><b>'+esc(i.title||i.name)+'</b><small>'+(i.dir==='in'?'From '+esc(window.boardMe?window.boardMe().lc:'you'):'From Claude')+(i.project?' · '+esc(i.project):'')+' · '+sz(i.size)+' · '+when(i.ts)+'</small></span></button></li>'}).join('')})
        .catch(function(){if(my===seq)ul.innerHTML='<li class="em">Files did not answer: try again</li>'})}
    ul.addEventListener('error',function(e){if(e.target&&e.target.tagName==='IMG')e.target.remove()},true);  /* no picture of it: its type shows */
    q.addEventListener('input',function(){clearTimeout(tm);tm=setTimeout(load,250)});
    ov.addEventListener('click',function(e){
      var t=e.target.closest('[data-d]');if(t){dir=t.dataset.d;[].forEach.call(ov.querySelectorAll('[data-d]'),function(x){x.setAttribute('aria-pressed',String(x===t))});load();return}
      var it=e.target.closest('[data-id]');if(!it)return;it.disabled=true;
      api('/api/control/files/path',{id:it.dataset.id}).then(function(j){if(!j.ok){it.disabled=false;toast('Not attached: '+(j.error||'error'));return}close();cb(j.path,j.name||it.dataset.n)})
        .catch(function(){it.disabled=false;toast('Not attached: Files did not answer')})});
    load();if(!touchy())setTimeout(function(){q.focus()},0)}
  window.boardPickFromFiles=pickFromFiles;
  function vw(){return document.documentElement.clientWidth}
  function canDock(){return vw()-MINDOCK>=minPage()}
  try{dockW=+localStorage.getItem('board-dock-w')||0}catch(x){}
  function dockOff(){return dock.length?dockW:0}
  /* The board sizes itself from innerWidth and width media queries. While the dock is open, both are made
     to report the space the board actually has, so it reflows exactly as it would in a narrower window. */
  try{Object.defineProperty(window,'innerWidth',{configurable:true,get:function(){return vw()-dockOff()}})}catch(x){}
  var MQ=[];
  function collectMQ(){if(MQ.length)return;try{[].forEach.call(document.styleSheets,function(sh){[].forEach.call(sh.cssRules||[],function(r){
    if(r.media&&/(max|min)-width/.test(r.media.mediaText)&&!/prefers|print/.test(r.media.mediaText))MQ.push({r:r,t:r.media.mediaText})})})}catch(x){}}
  function applyMQ(){collectMQ();var w=vw()-dockOff();MQ.forEach(function(m){var t=m.t;if(!dockOff()){m.w='';if(m.r.media.mediaText!==t)m.r.media.mediaText=t;return}
    var want=t.replace(/\((max|min)-width:\s*(\d+)px\)/g,function(_,k,n){n=+n;return (k==='max'?w>n:w<n)?'(max-width:0px)':'(min-width:0px)'});
    if(m.w!==want){m.w=want;m.r.media.mediaText=want}})}
  var tsAt=0;
  /* With sign-in on the relay ignores keystrokes until a code from the authenticator app was given (15 minutes). Ask for it when a terminal opens or is clicked, at most every 15 seconds. A click INTO a terminal never reaches this page, so the window losing focus to a terminal frame counts as that click. */
  function termStep(){var A=window.boardAuth;if(!A||!A.status||Date.now()-tsAt<15000)return;
    if(A.closedAt&&Date.now()-A.closedAt()<1500)return;  /* closing the code sheet gives the terminal its focus back: that is no click */
    tsAt=Date.now();
    A.status(true).then(function(s){if(s&&s.ok&&s.mode==='on'&&s.device&&s.totp&&!s.stepup)A.stepup('Confirm to type in the terminal. Until then it is view only.')})}
  window.addEventListener('blur',function(){setTimeout(function(){var f=document.activeElement;if(f&&f.tagName==='IFRAME'&&/^Terminal:/.test(f.title||''))termStep()},0)});
  function turl(s){return '/term/?arg='+encodeURIComponent(s)}
  function save(){try{var a=[];Object.keys(panels).forEach(function(s){var p=panels[s];a.push({s:s,x:p.offsetLeft,y:p.offsetTop,w:p.offsetWidth,h:p.offsetHeight,min:p.classList.contains('min'),max:p.classList.contains('max'),keys:p.classList.contains('keys'),pin:dock.indexOf(s)})});
    a.sort(function(x,y){return x.pin-y.pin});sessionStorage.setItem(KEY,JSON.stringify(a));localStorage.setItem('board-dock-w',String(dockW))}catch(x){}}
  /* 0.54.0: panels stack in --z-term (200 up), renumbered before they reach 10000, so every sheet, drawer and
     dialog (board_next.py's scale) stays above an open or docked terminal */
  function front(p){if(z>=9000){z=200;Object.keys(panels).map(function(k){return panels[k]}).sort(function(a,b){return (+a.style.zIndex||0)-(+b.style.zIndex||0)}).forEach(function(q){q.style.zIndex=++z})}p.style.zIndex=++z}
  var edge=null;
  /* an installed app drawn into its title bar: the system's own buttons sit along the top, so docked panels
     start below them (0 everywhere else) */
  function topInset(){var o=navigator.windowControlsOverlay;try{if(o&&o.visible)return Math.ceil(o.getTitlebarAreaRect().height)}catch(x){}return 0}
  try{navigator.windowControlsOverlay&&navigator.windowControlsOverlay.addEventListener('geometrychange',function(){if(dock.length)reflow()})}catch(x){}
  function layoutDock(){
    if(dock.length&&!canDock())dock.slice().forEach(function(s){unpin(s,true)});
    var W=vw();dockW=Math.max(MINDOCK,Math.min(dockW||Math.round(Math.min(620,W*0.36)),W-minPage()));
    document.documentElement.style.marginRight=dock.length?dockW+'px':'';document.documentElement.style.setProperty('--ctl-dockw',dockW+'px');
    document.documentElement.classList.toggle('ctl-nodock',!canDock());
    var ti=topInset(),H=document.documentElement.clientHeight-ti,mins=dock.filter(function(s){return panels[s].classList.contains('min')}).length,
        open=dock.length-mins,each=open?(H-mins*36)/open:0,y=ti;
    dock.forEach(function(s){var p=panels[s],hh=p.classList.contains('min')?36:each;
      p.style.left=(W-dockW)+'px';p.style.top=y+'px';p.style.width=dockW+'px';p.style.height=hh+'px';y+=hh});
    if(dock.length&&!edge){edge=document.createElement('div');edge.className='ctl-dock-edge';edge.title='Drag to widen or narrow the terminal dock';document.body.appendChild(edge);
      edge.addEventListener('pointerdown',function(e){e.preventDefault();edge.setPointerCapture(e.pointerId);frames(false);
        function mv(ev){dockW=vw()-ev.clientX;layoutDock()}
        function up(){edge.removeEventListener('pointermove',mv);edge.removeEventListener('pointerup',up);frames(true);save();window.dispatchEvent(new Event('resize'))}
        edge.addEventListener('pointermove',mv);edge.addEventListener('pointerup',up)})}
    if(edge){edge.style.display=dock.length?'':'none';edge.style.right=(dockW-4)+'px'}
    applyMQ();
  }
  function frames(on){Object.keys(panels).forEach(function(s){panels[s].querySelector('iframe').style.pointerEvents=on?'':'none'})}
  function reflow(){layoutDock();save();window.dispatchEvent(new Event('resize'))}
  /* 0.149.0: whenever a terminal is opened, clicked open again, pinned, unpinned, maximised, restored, moved or resized, the cursor goes into it, so the
     next keystroke is typed there and never reaches the page's one-key shortcuts. It retries for about a second (the frame may still be loading) and
     gives up the moment focus has gone somewhere a person put it (another box, another terminal). Touch screens are left alone: focus would raise the keyboard. */
  function focusTerm(s){var p=panels[s];if(!p||touchy())return;var n=0,at=[0,120,400,900];
    (function go(){var q=panels[s];if(q!==p||!p.isConnected)return;var a=document.activeElement,mine=!a||a===document.body||a.tagName==='BUTTON'||a.tagName==='IFRAME'||p.contains(a);
      if(!mine&&!(a.closest&&a.closest('.ctl-term-menu')))return;
      var fr=p.querySelector('iframe'),ct=p.querySelector('.ctl-term-compose textarea');
      try{if(p.classList.contains('compose')&&!p.classList.contains('cbox')&&ct&&ct.offsetParent){ct.focus();return}}catch(x){}
      var t=xterm(fr);try{fr.focus();if(t){t.focus();return}}catch(x){}
      if(++n<at.length)setTimeout(go,at[n]-at[n-1])})()}
  function pin(s){var p=panels[s];if(!p||dock.indexOf(s)>=0)return;if(!canDock()){toast('Too narrow to pin: Claude Control needs '+minPage()+'px beside the dock');return}
    if(p.classList.contains('max')){delete p.dataset.fx;delete p.dataset.fy;delete p.dataset.fw;delete p.dataset.fh}  /* a maximised window's box is the whole page: not a size to come back to */
    else{p.dataset.fx=p.offsetLeft;p.dataset.fy=p.offsetTop;p.dataset.fw=p.offsetWidth;p.dataset.fh=p.offsetHeight}
    p.classList.add('pinned');p.classList.remove('max');dock.push(s);reflow();focusTerm(s)}
  function unpin(s,quiet,at){var p=panels[s],i=dock.indexOf(s);if(!p||i<0)return;dock.splice(i,1);p.classList.remove('pinned');
    /* 0.140.7: unpinning always gives a floating window of a reasonable size, never a maximised one: a remembered size that was really the
       maximised (or near full-screen) one is not used, and the window sits at the right of the page */
    var fw=+p.dataset.fw,fh=+p.dataset.fh,big=!fw||!fh||fw>vw()*0.85||fh>innerHeight*0.8;
    var w=big?Math.min(900,vw()*0.55):fw,h=big?Math.min(560,innerHeight*0.6):fh,fx=big?vw()-w-24:+p.dataset.fx,fy=big?60:+p.dataset.fy;
    p.classList.remove('max');
    p.style.width=w+'px';p.style.height=h+'px';
    p.style.left=(at?Math.max(0,at.x-w/2):Math.max(0,Math.min(vw()-w-24,fx||0)))+'px';p.style.top=(at?Math.max(0,at.y-14):Math.max(0,fy||40))+'px';
    if(!quiet){reflow();focusTerm(s)}}
  /* 0.140.7: Maximise on a pinned terminal unpins it first (the rest of the dock closes up), so it is a floating maximised window and the
     Pin button offers to dock it back to the edge. Restore returns the floating window. */
  function toggleMax(s){var p=panels[s];if(!p)return;var on=!p.classList.contains('max');
    if(on&&dock.indexOf(s)>=0){unpin(s,true);p.classList.add('max');p.classList.remove('min');reflow();focusTerm(s);return}
    p.classList.toggle('max',on);p.classList.remove('min');focusTerm(s)}
  function detach(s){var w=window.open(turl(s),'term-'+s,'popup,width=1000,height=640');if(!w){toast('Pop-ups blocked: allow them to detach');return}close(s)}
  /* Back (gesture or button) on a touch screen: closes the history view if it is open, else the terminal,
     revealing the page under it. Each terminal opened by a tap adds one history entry; closing it with X
     takes that entry back off, so Back never lands on a dead step. (Before this, Back stepped through the
     terminal frame's own reconnect loads, or reopened it on the previous page.) */
  /* uses the page's one Back stack (window.boardBack, shared with the drawers and viewers on the page) */
  var BB=window.boardBack||{push:function(){},drop:function(){}};
  /* 0.69.0: sheets and dialogs register with the page's one modal manager (board_next.py window.boardModal): Back entry, inert page behind, Esc, scrim, Tab trap, focus return */
  var XBTN='<button class="pb-i" type="button" data-bm-x aria-label="Close"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button>';
  function mopen(el,o){try{window.boardModal.open(el,o)}catch(e){}}function mshut(el){try{window.boardModal.shut(el)}catch(e){}}
  function navPush(s){if(!touchy()||autoing)return;var p=panels[s];if(!p)return;
    p.__back=function(){var q=panels[s];if(!q)return;if(q.querySelector('.ctl-term-hist.on')){histClose(q);BB.push(q.__back);return}q.__back=null;closeP(s)};
    BB.push(p.__back)}
  function close(s){var p=panels[s],f=p&&p.__back;closeP(s);if(f)BB.drop(f)}
  /* 0.109.1: a terminal the person closed stays closed on that project's page (autoOpen skips it) until they open it again */
  function shutMark(s,on){try{var o=JSON.parse(localStorage.getItem('board-term-shut')||'{}')||{};if(on)o[s]=Date.now();else delete o[s];localStorage.setItem('board-term-shut',JSON.stringify(o))}catch(x){}}
  function wasShut(s){try{return !!(JSON.parse(localStorage.getItem('board-term-shut')||'{}')||{})[s]}catch(x){return false}}
  function closeP(s){var p=panels[s];if(!p)return;shutMark(s,true);try{VOX.closed(s);p.__stopRec&&p.__stopRec()}catch(x){}var d=dock.indexOf(s)>=0;if(d)dock.splice(dock.indexOf(s),1);if(window.mxClose)window.mxClose(p);else p.remove();delete panels[s];if(!Object.keys(panels).length)document.documentElement.classList.remove('ctl-has-term');markCards();vvFit();if(d)reflow();else save()}
  var snap=null;
  function showSnap(on){if(on&&!snap){snap=document.createElement('div');snap.className='ctl-snap';document.body.appendChild(snap)}
    if(snap){snap.style.display=on?'':'none';if(on){var W=vw(),dw=Math.max(MINDOCK,Math.min(dockW||Math.round(Math.min(620,W*0.36)),W-minPage()));snap.style.left=(W-dw)+'px';snap.style.width=dw+'px'}}}
  var PIN='<svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true"><path d="M14 3.5l6.5 6.5-3 1-3.5 3.5-.5 4-2.5 2.5-4-4L4 21l-.5-.5L7 17l-4-4 2.5-2.5 4-.5L13 6.5z"/></svg>';
  /* keys a phone keyboard cannot type, sent into the terminal as if typed there */
  /* a screen with an arrow: page back / page on through the history */
  function SCR(up){return '<svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="2.5" width="16" height="19" rx="2.5"/><path d="'+(up?'M8.5 13.5L12 10l3.5 3.5M12 10v7':'M8.5 10.5L12 14l3.5-3.5M12 14V7')+'"/></svg>'}
  /* most-used first (the owner, 16 Nov): arrows, Tab, Enter; then a screen back / a screen on through the history */
  var KEYS=[['&#8593;','\x1b[A','Up','up'],['&#8595;','\x1b[B','Down','down'],['&#8677;','\t','Tab','tab'],['&#8629;','\r','Enter','enter'],
    [SCR(1),'WHEEL-UP','A screen back through the history','pg up'],[SCR(0),'WHEEL-DOWN','A screen on (at the bottom it goes back to live)','pg dn'],
    ['Esc','\x1b','Escape (interrupt Claude)'],['&#8676;','\x1b[Z','Shift+Tab (cycle mode)','s-tab'],
    ['&#8592;','\x1b[D','Left','left'],['&#8594;','\x1b[C','Right','right'],['^C','\x03','Ctrl+C'],['^R','\x12','Ctrl+R'],['/','/','Slash (commands)'],
    [CLIP(0),'PASTE','Paste from the clipboard (text into the message box; a picture is attached)','paste'],[CLIP(1),'COPY','Copy: opens the history, where you can long-press to select text (copies a selection there at once)','copy']];
  /* a clipboard; with lines on it for copy */
  function CLIP(c){return '<svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M9 4.5H6.5a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2v-13a2 2 0 0 0-2-2H15"/><rect x="9" y="2.5" width="6" height="4" rx="1.2"/>'+(c?'<path d="M8.5 11.5h7M8.5 15h7M8.5 18.5h4"/>':'<path d="M12 10v8M8.8 14.8L12 18l3.2-3.2"/>')+'</svg>'}
  /* Copy and paste (the owner, 16 Nov: "full copy and paste, phone and laptop").
     Copy: a mouse drag is taken by tmux (copy mode) or by Claude Code (its own selection); both then ask the
     terminal to set the clipboard with an OSC 52 escape, which the web terminal used to ignore. It now puts
     that text on the device's clipboard. Shift+drag selects in the browser instead, and copies on release;
     Ctrl+C (or Ctrl+Shift+C) copies such a selection rather than interrupting. On a phone, the history view is
     plain text: long-press to select, or the copy key copies what is selected there.
     Paste: Ctrl+V pastes the device's clipboard (it used to send a raw ^V that did nothing); a copied picture
     becomes an attachment; the paste key does the same on a phone. */
  function copyText(txt,quiet){if(!txt)return;var n=txt.length,ok=function(){if(!quiet)toast('Copied '+n+' character'+(n===1?'':'s'))};
    function viaCmd(){var a=document.createElement('textarea');a.value=txt;a.setAttribute('readonly','');a.style.cssText='position:fixed;top:0;left:0;opacity:0';
      document.body.appendChild(a);a.select();var r=false;try{r=document.execCommand('copy')}catch(x){}a.remove();return r}
    /* no click to copy with (the escape arrives after the mouse is let go): a browser that wants one gets a button */
    function ask(){if(window.boardToast){window.boardToast('Selection ready ('+n+' characters)',{ms:12000,action:{label:'Copy',fn:function(){var w=navigator.clipboard&&navigator.clipboard.writeText?navigator.clipboard.writeText(txt):Promise.reject();w.then(ok,function(){if(viaCmd())ok();else toast('Copy failed',{kind:'err'})})}}});return}
      [].forEach.call(document.querySelectorAll('.ctl-toast'),function(o){o.remove()});var d=document.createElement('div');d.className='ctl-toast';d.textContent='Selection ready ('+n+' characters)';var b=document.createElement('button');b.textContent='Copy';d.appendChild(b);
      b.onclick=function(){var w=navigator.clipboard&&navigator.clipboard.writeText?navigator.clipboard.writeText(txt):Promise.reject();w.then(function(){d.remove();ok()},function(){if(viaCmd()){d.remove();ok()}else b.textContent='Failed'})};
      document.body.appendChild(d);setTimeout(function(){d.remove()},12000)}
    try{if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(txt).then(ok,function(){viaCmd()?ok():ask()});return}}catch(x){}
    viaCmd()?ok():ask()}
  function openLink(uri){var u;try{u=new URL(uri)}catch(x){return}
    if(u.protocol==='http:'||u.protocol==='https:'){var w=window.open('','_blank');if(!w){toast('Pop-ups blocked: allow them to open links');return}
      try{w.opener=null}catch(x){}w.location.href=u.href;return}
    if(u.protocol==='file:'){var fp=decodeURIComponent(u.pathname);copyText(fp,true);toast('A file on @@HOST@@, path copied: '+fp)}}
  function b64text(b){try{var s=atob(b),u=new Uint8Array(s.length);for(var i=0;i<s.length;i++)u[i]=s.charCodeAt(i);return new TextDecoder().decode(u)}catch(x){return ''}}
  function clipHook(fr,n){var t=xterm(fr),d;try{d=fr.contentDocument}catch(x){return}
    if(!t||!t.parser||!d||!d.body){if((n||0)<25)setTimeout(function(){clipHook(fr,(n||0)+1)},200);return}
    if(d.__boardClip)return;d.__boardClip=1;
    try{t.parser.registerOscHandler(52,function(data){var i=data.indexOf(';'),b=i<0?'':data.slice(i+1);if(b&&b!=='?')copyText(b64text(b));return true})}catch(x){}
    /* Links (the owner, 17 Nov: "look like links but clicking does nothing"): under tmux 3.4 Claude Code draws a link
       as an OSC 8 hyperlink (the label shows, the address does not). term-attach has tmux pass those on; a click
       opens a web address in a new tab, without xterm's own "do you want to navigate" box. A file link is a path
       on @@HOST@@, which no laptop browser can open, so its path is copied instead. */
    try{t.options.linkHandler={allowNonHttpProtocols:true,activate:function(e,uri){openLink(uri)}}}catch(x){}
    function sel(){try{return t.hasSelection()?t.getSelection():''}catch(x){return ''}}
    d.addEventListener('keydown',function(e){if(!e.ctrlKey||e.altKey||e.metaKey)return;var k=(e.key||'').toLowerCase();
      /* Ctrl+V: let the browser paste (xterm would send ^V); xterm's own paste handling then sends it bracketed */
      if(k==='v'&&!e.shiftKey){e.stopImmediatePropagation();return}
      if(k==='c'){var s=sel();if(s){e.preventDefault();e.stopImmediatePropagation();copyText(s);try{t.clearSelection()}catch(x){}}}},true);
    /* xterm then reports that release to tmux as a click, which counts as typing and wipes the selection it
       just made: copy it first, then put the highlight back so Ctrl+C still works on it */
    var forced=false;d.addEventListener('mousedown',function(e){forced=e.button===0&&e.shiftKey},true);
    d.addEventListener('mouseup',function(){if(!forced)return;forced=false;var s=sel(),pos=null;if(!s)return;try{pos=t.getSelectionPosition()}catch(x){}
      copyText(s);setTimeout(function(){if(pos&&!t.hasSelection())try{t.select(pos.start.x,pos.start.y,(pos.end.y-pos.start.y)*t.cols+pos.end.x-pos.start.x)}catch(x){}},30)},true)}
  /* colour escapes (SGR) from the captured history into coloured text nodes: never parsed as markup */
  var PAL=['#000000','#cd3131','#0dbc79','#e5e510','#2472c8','#bc3fbc','#11a8cd','#e5e5e5','#666666','#f14c4c','#23d18b','#f5f543','#3b8eea','#d670d6','#29b8db','#ffffff'];
  var P256=null,TFG='#eef0f6',TBG='#07090f';
  /* the history and conversation views copy the live terminal's look: its font, cell height, colours and palette */
  function termLook(fr,pre,h){var t=xterm(fr);if(!t)return;var o=t.options||{},th=o.theme||{};
    try{var c=t._core._themeService.colors;TFG=c.foreground.css;TBG=c.background.css;P256=c.ansi.map(function(x){return x.css});PAL=P256.slice(0,16)}
    catch(x){TFG=th.foreground||TFG;TBG=th.background||TBG;var nm=['black','red','green','yellow','blue','magenta','cyan','white'];
      PAL=PAL.map(function(v,i){return th[(i>7?'bright'+nm[i-8].replace(/^./,function(a){return a.toUpperCase()}):nm[i])]||v})}
    pre.style.fontFamily=o.fontFamily||'';pre.style.fontSize=(o.fontSize||15)+'px';pre.style.color=TFG;pre.style.background=TBG;h.style.background=TBG;
    pre.style.letterSpacing=(o.letterSpacing||0)+'px';pre.style.fontWeight=o.fontWeight||'';
    try{var cell=t._core._renderService.dimensions.css.cell;pre.style.lineHeight=cell.height?cell.height+'px':'';
      /* the terminal puts every character in a cell of one fixed width; text here does the same: letters get the
         same spacing, and symbols (which come from wider fallback fonts) are held to one cell each */
      if(cell.width){pre.style.setProperty('--cw',cell.width+'px');var sp=document.createElement('span');sp.textContent='MMMMMMMMMMMMMMMMMMMM';pre.appendChild(sp);
        var nat=sp.getBoundingClientRect().width/20;sp.remove();if(nat)pre.style.letterSpacing=(cell.width-nat).toFixed(3)+'px';
        /* lines break at the same column as the terminal: the text area is exactly its width in cells */
        pre.style.paddingRight='';var pl=parseFloat(getComputedStyle(pre).paddingLeft)||0;
        if(t.cols&&pre.clientWidth)pre.style.paddingRight=Math.max(0,pre.clientWidth-pl-t.cols*cell.width-0.5).toFixed(2)+'px'}}
    catch(x){pre.style.lineHeight=String(o.lineHeight||1.2)}}
  function c256(n){if(P256&&P256[n])return P256[n];if(n<16)return PAL[n];if(n>=232){var g=8+(n-232)*10;return 'rgb('+g+','+g+','+g+')'}n-=16;
    var v=function(x){return x?x*40+55:0};return 'rgb('+v(Math.floor(n/36))+','+v(Math.floor(n/6)%6)+','+v(n%6)+')'}
  function ansi(text,lines){var f=document.createDocumentFragment(),cur=f,st={},re=/\x1b\[([0-9;:]*)m|\x1b\]([^\x07\x1b]*)(?:\x07|\x1b\\)|\x1b[\[(][0-9;?]*[A-Za-z]?/g,last=0,m;
    /* symbols outside the main font each take exactly one cell, as in the terminal */
    function cells(parent,s){var re2=/[\u2190-\u2bff\u2000-\u206f\u2100-\u214f]/g,l=0,mm;
      while((mm=re2.exec(s))){if(mm.index>l)parent.appendChild(document.createTextNode(s.slice(l,mm.index)));
        if(/[\u2500-\u259f\u2010-\u2027]/.test(mm[0]))parent.appendChild(document.createTextNode(mm[0]));  /* lines and dashes are in the main font already */
        else{var c=document.createElement('span');c.className='c1';c.textContent=mm[0];parent.appendChild(c)}l=re2.lastIndex}
      if(l<s.length)parent.appendChild(document.createTextNode(s.slice(l)))}
    /* lines mode (history): each line is its own block, so a long line can wrap under its own text (below) */
    function nl(){if(lines){cur=document.createElement('div');cur.className='ln';f.appendChild(cur)}else cur.appendChild(document.createTextNode('\n'))}
    if(lines)nl();
    function put(s){if(!s)return;var parts=s.split('\n');for(var k=0;k<parts.length;k++){if(k)nl();put1(parts[k])}}
    function put1(s){if(!s)return;if(!st.fg&&!st.bg&&!st.b&&!st.d&&!st.i&&!st.u&&!st.r){cells(cur,s);return}
      var e=document.createElement('span'),fg=st.b&&st.fi!=null?PAL[st.fi+8]:st.fg,bg=st.bg;  /* bold basic colours draw bright, as xterm does */
      if(st.r){var t=fg;fg=bg||TBG;bg=t||TFG}
      if(fg)e.style.color=fg;if(bg)e.style.backgroundColor=bg;if(st.b)e.style.fontWeight='700';if(st.d)e.style.opacity='.6';
      if(st.i)e.style.fontStyle='italic';if(st.u)e.style.textDecoration='underline';cells(e,s);cur.appendChild(e)}
    while((m=re.exec(text))){put(text.slice(last,m.index));last=re.lastIndex;
      if(m[2]&&/^7770;\d+$/.test(m[2])){var an=document.createElement('i');an.className='tsm';an.dataset.t=m[2].slice(5);cur.appendChild(an)}
      if(m[2]&&/^7771;[0-9a-f]{8,40}$/.test(m[2])){var th=document.createElement('span');th.className='thumb';th.dataset.img=m[2].slice(5);
        th.style.backgroundImage='url("/api/control/img/'+m[2].slice(5)+'")';th.setAttribute('role','button');th.title='Open picture';cur.appendChild(th)}
      if(m[1]===undefined)continue;
      var a=(m[1]||'0').split(/[;:]/).map(Number);
      for(var i=0;i<a.length;i++){var c=a[i];
        if(c===0)st={};else if(c===1)st.b=1;else if(c===2)st.d=1;else if(c===3)st.i=1;else if(c===4)st.u=1;else if(c===7)st.r=1;
        else if(c===22){st.b=0;st.d=0}else if(c===23)st.i=0;else if(c===24)st.u=0;else if(c===27)st.r=0;
        else if(c>=30&&c<=37){st.fg=PAL[c-30];st.fi=c-30}else if(c>=90&&c<=97){st.fg=PAL[c-82];st.fi=null}else if(c===39){st.fg=0;st.fi=null}
        else if(c>=40&&c<=47)st.bg=PAL[c-40];else if(c>=100&&c<=107)st.bg=PAL[c-92];else if(c===49)st.bg=0;
        else if(c===38||c===48){var col=0,ix=null;if(a[i+1]===5){ix=a[i+2]|0;col=c256(ix);i+=2}else if(a[i+1]===2){col='rgb('+(a[i+2]|0)+','+(a[i+3]|0)+','+(a[i+4]|0)+')';i+=4}
          if(c===38){st.fg=col;st.fi=ix!==null&&ix<8?ix:null}else st.bg=col}}}
    put(text.slice(last));
    /* Claude keeps a left alley for its marks (⏺ text, ⎿ results, list numbers, indents): when a line wraps,
       the rest lines up under the text, not under the mark, as on the live screen */
    if(lines&&ME.ok)[].forEach.call(f.childNodes,function(d){var e=d.firstElementChild;while(e&&e.tagName==='I')e=e.nextElementSibling;
      if(e&&e.tagName==='SPAN'&&e.style.fontWeight==='700'&&/236, 138, 99/.test(e.style.color)){
        if(e.textContent==='\u276f '){var m=document.createElement('span');m.className='me';var wm=window.boardMe?window.boardMe():null;m.title=wm?wm.name:'You';m.setAttribute('role','img');m.setAttribute('aria-label',m.title);if(wm)m.style.backgroundImage='url('+wm.img+')';e.replaceWith(m);d.__me=1}
        else if(e.textContent==='  ')d.__me=2}  /* the rest of a message that runs over several lines */
      else if(e&&e.className==='thumb')d.__me=2});  /* its attached pictures */
    if(lines)[].forEach.call(f.childNodes,function(d){var t=d.textContent,m=/^( *)(?:(?:[\u23fa\u25cf\u23bf\u203b\u273b\u2733\u2736\u2722\u273d\u00b7\u276f\u2022\u2713\u2717\u26a0>*-]|\d{1,2}[.)]) +)?/.exec(t),n=m?m[0].length:0;
      if(n&&n<t.length&&n<=24){d.style.paddingLeft='calc(var(--cw,1ch) * '+n+')';d.style.textIndent='calc(var(--cw,1ch) * -'+n+')'}});
    /* each of the owner's messages becomes one tinted block: first line, its other lines, its pictures */
    if(lines&&ME.ok){var prev=null;[].forEach.call(f.childNodes,function(d){var k=d.__me;
      if(k===1&&prev){prev.classList.add('end');prev=null}
      if(k===1||(k===2&&prev)){d.classList.add('mine');if(k===2)d.classList.add('more');d.style.paddingLeft='';d.style.textIndent='';prev=d}
      else if(prev){prev.classList.add('end');prev=null}});if(prev)prev.classList.add('end')}
    return f}
  var ME=new Image();ME.onload=function(){ME.ok=ME.naturalWidth>0};ME.src='/api/avatar';
  function touchy(){return (window.matchMedia&&matchMedia('(pointer:coarse)').matches)||vw()<700}
  /* Text size follows the screen: a phone opens at 14px (the owner's chosen size once the board shipped its own font, 16 Nov; 20px before), a tablet-width screen aims for ~52 columns, a laptop or larger stays at 14px. A−/A+ overrides it, and is
     remembered separately for each of those three screen classes. */
  function sizeCls(){var w=vw();return w<500?'phone':w<900?'tablet':'wide'}
  var TARGET_COLS={tablet:52}, DEFAULT_PX={phone:14,wide:14};
  function fontSize(){var n=0;try{n=+localStorage.getItem('board-term-font-'+sizeCls())}catch(x){}return n>=9&&n<=40?n:0}
  function curFont(){var k=Object.keys(panels);for(var i=0;i<k.length;i++){var t=xterm(panels[k[i]].querySelector('iframe'));if(t&&t.options)return t.options.fontSize}return 15}
  function xterm(fr){try{return fr.contentWindow&&fr.contentWindow.term}catch(x){return null}}
  function refit(fr){try{fr.contentWindow.dispatchEvent(new Event('resize'))}catch(x){}}
  /* the board's terminal font goes into the terminal frame too; xterm is switched to it once the faces have
     loaded (it measures the cell size from the font, so switching before would leave the grid wrong) */
  var FONT_CSS=__FONT_CSS_JS__,BOARD_FONT=__BOARD_FONT_JS__;
  function useBoardFont(fr,t){var d;try{d=fr.contentDocument}catch(x){return}if(!d||d.__boardFont){fr.__fontOk=true;return}d.__boardFont=1;
    try{var st=d.createElement('style');st.textContent=FONT_CSS;d.head.appendChild(st)}catch(x){fr.__fontOk=true;return}
    var px=(t.options.fontSize||15)+'px ';
    Promise.all(["'Board Mono'","bold "+px+"'Board Mono'","italic "+px+"'Board Mono'"].map(function(f,i){return d.fonts.load(i?f:px+f,'Ab\u2500')})
      .concat([d.fonts.load(px+"'Board Symbols'",'\u23fa\u23f5'),d.fonts.load(px+"'Board Symbols 2'",'\u23bf'),d.fonts.load(px+"'Board Symbols 3'",'\u29c9'),d.fonts.load(px+"'Board Punct'",'\u203b')]))
      .then(function(){dropGL(fr);t.options.fontFamily=BOARD_FONT;refit(fr);
        try{var pp=fr.closest('.ctl-term');pp.style.setProperty('--ctl-tff',BOARD_FONT);pp.style.setProperty('--ctl-tfs',t.options.fontSize+'px')}catch(x){}setTimeout(function(){redraw(fr);readout(fr);fr.__fontOk=true},120)}).catch(function(){fr.__fontOk=true})}
  /* Reveal: the panel's frame is hidden (opacity only, so its size is final from the start) until it has fitted, its font
     is in, and its first output has flushed and gone quiet; capped at 1500 ms after load (a phone can take that long to load the font and step the size). It also waits for the size
     (columns, rows, font, frame) to hold still for 2 polls in a row. Nothing is resized after that. */
  function reveal(p){if(!p||!p.classList.contains('booting'))return;p.classList.remove('booting');p.classList.add('booted');setTimeout(function(){p.classList.remove('booted')},320)}
  function bootWatch(p,fr){var t0=Date.now(),last=Date.now(),hooked=false,sig='',same=0;
    (function poll(){if(!p.classList.contains('booting')||!p.isConnected)return;
      var t=xterm(fr),age=Date.now()-t0;
      if(t&&!hooked&&t.options){hooked=true;try{var h=t.onWriteParsed||t.onRender;if(h)h.call(t,function(){last=Date.now()})}catch(x){}}
      var has=false;try{var b=t&&t.buffer&&t.buffer.active;has=!!b&&(b.length>t.rows||b.baseY>0||!!(b.getLine(0)&&b.getLine(0).translateToString(true).trim()))}catch(x){}
      var sg='';try{sg=(t?t.cols+'x'+t.rows+'@'+(t.options&&t.options.fontSize):'')+':'+fr.clientWidth+'x'+fr.clientHeight}catch(x){}
      same=sg&&sg===sig?same+1:0;sig=sg;
      if(age>=1500||(hooked&&fr.__fontOk&&fr.__fitDone&&same>=2&&has&&Date.now()-last>=120&&age>=150)){reveal(p);return}
      setTimeout(poll,40)})()}
  /* Failure state (0.88.0): a refused or silent connection (e.g. 403 on /term/ws) used to leave a blank pane forever. If the
     terminal has drawn nothing 12 s after the frame loaded, say so, with Retry. Output arriving later clears it. */
  function failWatch(p,fr){var t0=Date.now();fr.__fw=1;p.classList.remove('failed');
    (function poll(){if(!p.isConnected||p.classList.contains('failed'))return;
      var t=xterm(fr),has=false;try{var b=t&&t.buffer&&t.buffer.active;has=!!b&&(b.baseY>0||!!(b.getLine(0)&&b.getLine(0).translateToString(true).trim()))}catch(x){}
      if(has){p.__cs=0;return}
      /* 0.106.0: ttyd's own "Press Enter to Reconnect" / "Connection Closed" overlay means the socket closed before anything was
         drawn. The first sight of it starts a clock that survives the automatic reconnects (each reload restarts this watch);
         after 4 s of it the friendly panel replaces it. A slow but healthy connection has no such overlay, so it is not hit. */
      var o=overlay(fr);if(o&&/Press .* Reconnect|Connection Closed/.test(o.textContent)){if(!p.__cs)p.__cs=Date.now();
        if(Date.now()-p.__cs>=4000){try{o.style.display='none'}catch(x){}p.classList.add('failed');reveal(p);return}}
      if(Date.now()-t0>12000){p.classList.add('failed');reveal(p);return}
      setTimeout(poll,500)})()}
  function applyFont(fr,tries){var t=xterm(fr);if(!t||!t.options){if((tries||0)<25)setTimeout(function(){applyFont(fr,(tries||0)+1)},200);return}
    touchScroll(fr);useBoardFont(fr,t);
    if(touchy())try{var ta=fr.contentDocument.querySelector('.xterm-helper-textarea');ta&&ta.setAttribute('inputmode','none')}catch(x){}
    var n=fontSize(),goal=TARGET_COLS[sizeCls()];
    if(goal||(n||DEFAULT_PX[sizeCls()]||14)!==t.options.fontSize)dropGL(fr);
    if(n||!goal){n=n||DEFAULT_PX[sizeCls()]||14;if(t.options.fontSize!==n){t.options.fontSize=n;refit(fr);setTimeout(function(){redraw(fr)},90)}setTimeout(function(){readout(fr);fr.__fitDone=true},200);return}
    /* auto: step the size until the terminal is about `goal` columns wide */
    /* the font is in (document.fonts, via useBoardFont) BEFORE the first step, so the sizes are measured with the final face */
    var step=0,fw=Date.now();(function fit(){if(!fr.__fontOk&&Date.now()-fw<1300){setTimeout(fit,40);return}
      var c=t.cols,f=t.options.fontSize;if(!c||step++>8){readout(fr);fr.__fitDone=true;return}
      var want=Math.max(11,Math.min(30,Math.round(f*c/goal)));if(c>goal+1&&want===f)want=f+1;else if(c<goal-1&&want===f)want=f-1;
      if(want===f){redraw(fr);readout(fr);fr.__fitDone=true;return}t.options.fontSize=want;refit(fr);setTimeout(fit,90)})()}
  /* xterm's WebGL renderer keeps glyphs drawn for the old size after a font change, so on a high-density
     screen the text came out twice as big and cropped; clearing its glyph cache and redrawing fixes it */
  function readout(fr){var t=xterm(fr),p=fr.closest('.ctl-term');if(!t||!p)return;fr.__fitOk=true;var r=p.querySelector('.ctl-term-size');
    if(r)r.textContent=t.cols+'\u00d7'+t.rows+' \u00b7 '+t.options.fontSize+'px'}
  function redraw(fr){var t=xterm(fr);if(!t)return;try{refit(fr);t.refresh(0,t.rows-1)}catch(x){}}
  /* ...and clearing its cache was not enough at a phone's 2.6x density, so before changing the size the WebGL
     renderer is dropped and xterm falls back to its DOM renderer, which resizes correctly (and is plenty fast) */
  function dropGL(fr){var t=xterm(fr);try{var a=t._addonManager._addons.filter(function(a){return a.instance&&'onChangeTextureAtlas' in a.instance})[0];
    if(a){a.instance.dispose();refit(fr)}}catch(x){}}
  /* A finger drag on the terminal scrolls tmux's history: each ~18px of drag is sent as one mouse-wheel
     notch (tmux has mouse on, so a wheel-up enters copy mode and scrolling back to the bottom leaves it).
     A short tap is left alone, so tapping still focuses the terminal and brings up the keyboard. */
  function touchScroll(fr){var d;try{d=fr.contentDocument}catch(x){return}if(!d||d.__boardTouch)return;d.__boardTouch=1;
    /* the browser must never claim the drag for itself (page scroll, or pull-to-refresh): on a real phone it
       does so before the first touchmove, after which preventDefault is ignored. touch-action:none says so up front */
    try{var st=d.createElement('style');st.textContent='html,body,.xterm,.xterm *{touch-action:none!important;overscroll-behavior:none!important}';d.head.appendChild(st)}catch(x){}
    var y0=null,acc=0,moved=false,pend=0,raf=0,vel=0,lt=0,fling=0,STEP=40;
    function flush(){raf=0;if(!pend)return;var up=pend>0,n=Math.min(Math.abs(pend),12);pend=0;
      sendKey(fr,new Array(n+1).join('\x1b[<'+(up?64:65)+';2;2M'),true)}
    function add(px){acc+=px;while(Math.abs(acc)>=STEP){var up=acc>0;acc+=up?-STEP:STEP;pend+=up?1:-1}
      if(pend&&!raf)raf=requestAnimationFrame(flush)}
    /* two fingers on the terminal: pinch sets the terminal's text size (A−/A+ by gesture) */
    var pd=0,pf=0,pn=0;function pdist(t){return Math.hypot(t[0].clientX-t[1].clientX,t[0].clientY-t[1].clientY)}
    d.addEventListener('touchstart',function(e){if(e.touches.length===2){pd=pdist(e.touches);pf=pn=curFont();y0=null;moved=true}},{capture:true,passive:true});
    d.addEventListener('touchmove',function(e){if(e.touches.length!==2||!pd)return;if(e.cancelable)e.preventDefault();e.stopPropagation();
      pn=Math.max(9,Math.min(40,Math.round(pf*pdist(e.touches)/pd)));var r=fr.closest('.ctl-term').querySelector('.ctl-term-size');if(r)r.textContent='→ '+pn+'px'},{capture:true,passive:false});
    d.addEventListener('touchend',function(e){if(!pd||e.touches.length)return;pd=0;y0=null;if(pn&&pn!==pf)setFont(pn);else readout(fr)},{capture:true});
    d.addEventListener('touchstart',function(e){if(e.touches.length!==1)return;cancelAnimationFrame(fling);fling=0;
      y0=e.touches[0].clientY;acc=0;moved=false;vel=0;lt=e.timeStamp;if(fr.__ahead)fr.__ahead()},{capture:true,passive:true});
    d.addEventListener('touchmove',function(e){if(y0===null||e.touches.length!==1)return;var y=e.touches[0].clientY;acc+=y-y0;y0=y;
      if(e.cancelable)e.preventDefault();var dy=acc;acc=0;var dt=Math.max(1,e.timeStamp-lt);lt=e.timeStamp;vel=0.7*vel+0.3*(dy/dt);
      if(!moved&&Math.abs(dy)<8){acc=dy;return}e.stopPropagation();
      if(!moved&&dy>0&&fr.__hist&&!(fr.__alt&&Date.now()-fr.__alt<600000)){moved=true;y0=null;fr.__hist(dy);return}
      moved=true;add(dy)},{capture:true,passive:false});
    /* a plain tap on the terminal (no drag) puts the cursor in the compose box, so the phone keyboard opens:
       the terminal itself is set not to raise a keyboard (typing into it directly duplicated text) */
    d.addEventListener('touchend',function(e){if(!moved&&y0!==null&&!e.touches.length){var p=fr.closest('.ctl-term'),ct=p&&p.querySelector('.ctl-term-compose textarea');
      if(ct&&touchy()&&p.classList.contains('keys')){ct.closest('form').classList.remove('off');e.preventDefault();ct.focus()}}},{capture:true,passive:false});
    d.addEventListener('touchend',function(e){if(moved&&y0!==null){e.preventDefault();e.stopPropagation();
        /* a flick keeps scrolling and slows down, like a normal page */
        var v=vel*16,last=performance.now();if(Math.abs(v)>4)(function go(now){var k=Math.min(3,(now-last)/16);last=now;add(v*k);v*=Math.pow(0.94,k);
          fling=Math.abs(v)>1.5?requestAnimationFrame(go):0})(last)}y0=null},{capture:true,passive:false})}
  /* On a touch screen, scrolling back opens a history view: one fetch of the scrollback, then the phone's own
     native scrolling (smooth, with momentum). Scrolling tmux itself needs a round trip to @@HOST@@ per step,
     which the owner found very slow (16 Nov). Live returns to the terminal. */
  function fmtWhen(t){var d=new Date(t*1000),n=new Date(),hm=d.toLocaleTimeString([],{hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false});
    return d.toDateString()===n.toDateString()?hm:d.toLocaleDateString([],{weekday:'short',day:'numeric',month:'short'})+' '+hm}
  /* 0.42.0: the switch is smooth. The page keeps the last copy of each session's history (fetched ahead when the
     panel is touched or the History button hovered, and after each look), so History shows at once from it and then
     asks @@HOST@@ "anything new?" (the transcript's key); with no copy yet the live terminal stays in view, with a
     small "Loading history…" pill on it, until the history is ready. It then fades in over the terminal (no blank
     loading page), anchored at the newest message, and fades out again for Live. */
  var HC={};
  function histGet(s,have){return api('/api/control/history',{session:s,chat:1,have:have||''})}
  function histAhead(p,s){var c=HC[s];if(p.__hpf||(c&&Date.now()-c.at<15000)||p.querySelector('.ctl-term-hist.on'))return;p.__hpf=1;
    histGet(s,c&&c.j.key).then(function(j){p.__hpf=0;if(!j||!j.ok||j.alt)return;if(j.same&&c)c.at=Date.now();else if(!j.same)HC[s]={j:j,at:Date.now()}}).catch(function(){p.__hpf=0})}
  function histShow(p,h,pre,fr,j,dy,keep){var chat=!!(j.items&&window.boardChat),conv=j.src==='conversation';
    h.classList.toggle('conv',conv);h.classList.toggle('chat',chat);h.querySelector('.hk').textContent=conv?'Conversation':'History';
    pre.textContent='';
    if(chat){pre.removeAttribute('style');h.style.background='';if(window.boardChat.sysPref()){h.classList.add('showsys');h.querySelector('.hsys').setAttribute('aria-pressed','true')}
      h.__marks=window.boardChat.render(pre,j.items,h)}
    else{h.querySelector('.hsys').hidden=true;termLook(fr,pre,h);pre.appendChild(ansi(j.text||'',true));
      h.__marks=[].map.call(pre.querySelectorAll('i.tsm'),function(e){return {e:e,t:+e.dataset.t}})}
    h.__snap=conv?'':'snapshot '+fmtWhen(j.at);
    var bottom=pre.scrollHeight-pre.clientHeight;
    var at=h.__at;if(at&&keep==null){h.__at=0;histAnchor(h,pre,at);return}  /* 0.92.0: opened from a feed item: the moment it refers to, not the end */
    var back=keep!=null?keep:Math.min(Math.abs(dy||0)*2,pre.clientHeight*0.4);pre.scrollTop=Math.max(0,bottom-back);histWhen(h);
    /* late layout (fonts, the fade) can still move the end: hold the same distance from it for a few frames */
    var k=0,set=pre.scrollTop;(function hold(){if(k++>12||Math.abs(pre.scrollTop-set)>1)return;  /* stops as soon as the owner scrolls */
      var b=Math.max(0,pre.scrollHeight-pre.clientHeight-back);if(Math.abs(b-pre.scrollTop)>1){pre.scrollTop=b}set=pre.scrollTop;requestAnimationFrame(hold)})()}
  /* 0.92.0: scroll the open history to the moment `ts` (epoch seconds): the newest message at or before it, else the oldest
     there is (the history only reaches back as far as the transcript's tail), else the end. That spot is highlighted for
     ~2.5 s (.hlat). h.__land records how it landed: 'exact' (a message within 90 s), 'near', 'before' (older than the
     history kept) or 'after' (newer than everything shown). Holds the spot for a few frames while fonts and images settle. */
  function histAnchor(h,pre,ts){var m=(h.__marks||[]).filter(function(x){return x.t&&x.e&&x.e.isConnected});h.__land='';
    if(!m.length){pre.scrollTop=pre.scrollHeight;histWhen(h);h.__land='none';return 'none'}
    var best=null,i;for(i=0;i<m.length;i++){if(m[i].t<=ts)best=m[i];else break}
    var land='exact',el;if(!best){best=m[0];land='before'}else if(best===m[m.length-1]&&ts-best.t>90){land='after'}else{
      var nx=m[m.indexOf(best)+1];var d=Math.min(ts-best.t,nx?nx.t-ts:1e9);if(d>90)land='near'}
    el=best.e;h.__land=land;
    function put(){var y=Math.max(0,el.offsetTop-Math.round(pre.clientHeight*0.3));pre.scrollTop=y;return y}
    var set=put(),k=0;histWhen(h);(function hold(){if(k++>14||Math.abs(pre.scrollTop-set)>2)return;put();set=pre.scrollTop;requestAnimationFrame(hold)})();
    [].forEach.call(pre.querySelectorAll('.hlat'),function(x){x.classList.remove('hlat')});el.classList.add('hlat');setTimeout(function(){el.classList.remove('hlat')},2600);
    if(land==='before')toast('That moment is older than the history kept: showing the oldest');
    return land}
  function histOpen(p,s,dy){var h=p.querySelector('.ctl-term-hist'),pre=h.querySelector('pre'),fr=p.querySelector('iframe'),ld=h.querySelector('.hload');
    if(h.classList.contains('on')){if(!h.classList.contains('loading'))pre.scrollBy({top:dy||-pre.clientHeight*0.85,behavior:'smooth'});return}
    if(p.classList.contains('hwait'))return;
    h.style.top=fr.offsetTop+'px';h.style.height=fr.offsetHeight+'px';
    var pend=p.querySelector('.ctl-hpend');if(pend)pend.style.top=(fr.offsetTop+14)+'px';
    ld.classList.remove('err');h.classList.remove('loading');
    var seq=p.__hseq=(p.__hseq||0)+1,c=HC[s];
    function fail(msg){if(seq!==p.__hseq)return;p.classList.remove('hwait');if(h.classList.contains('on')&&!c)return;
      if(c){toast(msg);return}pre.textContent='';h.__marks=[];h.querySelector('.hk').textContent='History';h.querySelector('.ht').textContent='';
      ld.classList.add('err');ld.querySelector('span').textContent=msg;h.classList.add('on','loading')}
    if(c){histShow(p,h,pre,fr,c.j,dy);h.classList.add('on')}else p.classList.add('hwait');
    histGet(s,c&&c.j.key).then(function(j){if(seq!==p.__hseq)return;p.classList.remove('hwait');
      if(!j.ok){fail('No history: '+(j.error||'failed'));return}
      if(j.alt){fr.__alt=Date.now();if(h.classList.contains('on'))histClose(p);wheel(fr,true,dy?Math.max(6,Math.round(dy/20)):8);return}
      if(j.same){if(c)c.at=Date.now();return}
      HC[s]={j:j,at:Date.now()};
      if(h.classList.contains('on')){var from=pre.scrollHeight-pre.clientHeight-pre.scrollTop;histShow(p,h,pre,fr,j,dy,from)}
      else{histShow(p,h,pre,fr,j,dy);h.classList.add('on')}})
      .catch(function(){fail('No history: Claude Control unreachable')})}
  /* the time of whatever is at the top of the view, updated as it scrolls */
  function histWhen(h){var pre=h.querySelector('pre'),m=h.__marks||[],el=h.querySelector('.ht');
    if(!m.length){el.textContent=h.__snap||'';return}
    var y=pre.scrollTop+8,lo=0,hi=m.length-1,best=0;while(lo<=hi){var mid=(lo+hi)>>1;if(m[mid].e.offsetTop<=y){best=mid;lo=mid+1}else hi=mid-1}
    if(!m[best].t){el.textContent=h.__snap||'';return}
    el.textContent=fmtWhen(m[best].t)}
  document.addEventListener('click',function(ev){var th=ev.target.closest&&ev.target.closest('.ctl-term-hist .thumb');if(!th)return;
    ev.preventDefault();if(window.openViewer)openViewer('', 'picture.png','/api/control/img/'+th.dataset.img)});
  document.addEventListener('click',function(e){if(e.target.closest&&e.target.closest('.ctl-term-menu,[data-a=more],[data-a=voice]'))return;
    [].forEach.call(document.querySelectorAll('.ctl-term-menu'),function(m){m.hidden=true})});
  /* back to live: the history fades out over the terminal; its content stays until the next look replaces it (no blank frame) */
  function histClose(p){var h=p.querySelector('.ctl-term-hist');h.__at=0;p.__hseq=(p.__hseq||0)+1;p.classList.remove('hwait');h.classList.remove('on','loading');
    try{xterm(p.querySelector('iframe')).focus()}catch(x){}}
  /* A dropped connection used to wait on "Press Enter to Reconnect" (ttyd asks that when the server end closed
     cleanly). The panel now reconnects by itself: at once when the page is in view, else as soon as it comes
     back into view (a phone waking up). At most 4 automatic tries a minute, so a session that has gone away
     does not loop; the reconnect button in the title bar always works. */
  function reconnect(fr){var p=fr.closest('.ctl-term');if(p){var h=p.querySelector('.ctl-term-hist');if(h&&h.classList.contains('on'))histClose(p)}
    try{fr.contentWindow.location.replace(fr.src)}catch(x){fr.src=fr.src}}  /* replace: a reconnect adds no Back step */
  function overlay(fr){try{var a=xterm(fr)._addonManager._addons.map(function(a){return a.instance}).filter(function(i){return i&&i.overlayNode})[0],o=a&&a.overlayNode;
    return o&&o.parentNode?o:null}catch(x){return null}}
  /* ttyd's own "Reconnecting..." can sit there for ever after the phone has slept (its socket is dead and it
     never retries): if it is still showing after 4s, or the owner taps it, the panel reconnects itself */
  function dropped(fr){var o=overlay(fr);if(!o)return false;if(/Press .* Reconnect|Connection Closed/.test(o.textContent))return true;
    if(/Reconnecting/i.test(o.textContent)){if(!o.__tap){o.__tap=1;o.style.pointerEvents='auto';o.style.cursor='pointer';var go=function(e){e.preventDefault();e.stopPropagation();reconnect(fr)};o.addEventListener('click',go);o.addEventListener('touchend',go,{capture:true})}
      if(!fr.__rcSince)fr.__rcSince=Date.now();if(Date.now()-fr.__rcSince>4000)return true;
      clearTimeout(fr.__rct);fr.__rct=setTimeout(function(){autoRe(fr)},4200);return false}
    fr.__rcSince=0;return false}
  function autoRe(fr){var pp=fr.closest('.ctl-term');if(document.hidden||(pp&&pp.classList.contains('failed'))||!dropped(fr))return;fr.__rcSince=0;var now=Date.now();fr.__re=(fr.__re||[]).filter(function(t){return now-t<60000});
    if(fr.__re.length>=4)return;fr.__re.push(now);reconnect(fr)}
  function watchDrop(fr){var d;try{d=fr.contentDocument}catch(x){return}if(!d||!d.body)return;
    new MutationObserver(function(){clearTimeout(fr.__rt);fr.__rt=setTimeout(function(){autoRe(fr)},700)}).observe(d.body,{childList:true,subtree:true,characterData:true})}
  document.addEventListener('visibilitychange',function(){if(!document.hidden)Object.keys(panels).forEach(function(k){var fr=panels[k].querySelector('iframe');setTimeout(function(){autoRe(fr)},300)})});
  function wheel(fr,up,n){for(var i=0;i<n;i++)sendKey(fr,'\x1b[<'+(up?64:65)+';2;2M',true)}
  function setFont(n){n=Math.max(9,Math.min(40,n));Object.keys(panels).forEach(function(k){dropGL(panels[k].querySelector('iframe'))});try{localStorage.setItem('board-term-font-'+sizeCls(),String(n))}catch(x){}
    Object.keys(panels).forEach(function(k){applyFont(panels[k].querySelector('iframe'))});toast('Terminal text '+n+'px')}
  function sendKey(fr,seq,nofocus){var t=xterm(fr);if(!t)return;try{if(typeof t.input==='function')t.input(seq,true);else t._core.coreService.triggerDataEvent(seq,true);if(!nofocus)t.focus()}catch(x){}}
  /* VOICE (board_speech -> claude-speech on @@HOST@@; nothing leaves it). The mic records in the browser,
     @@HOST@@ turns it into text (Parakeet) and it lands in the message box to check before sending. The
     speaker reads a session's latest reply aloud (Kokoro), a piece at a time so it starts within seconds;
     code, paths and links are skipped or shortened. Settings live in the panel's menu, in this browser. */
  var MIC='<svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="2.5" width="6" height="12" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5v4M8.5 21.5h7"/></svg>';
  var SPK='<svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9.5h3.5L12.5 5v14l-5-4.5H4z"/><path d="M16 9a4.2 4.2 0 0 1 0 6M18.6 6.4a8 8 0 0 1 0 11.2"/></svg>';
  var STOPI='<svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true"><rect x="6.5" y="6.5" width="11" height="11" rx="1.5" fill="currentColor"/></svg>';
  var SPIN='<svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M12 3a9 9 0 1 0 9 9"/></svg>';
  var VOX=(function(){
    var NAMES={af_heart:'Heart · US',af_bella:'Bella · US',af_nicole:'Nicole · US, soft',am_michael:'Michael · US',am_fenrir:'Fenrir · US',
      bf_emma:'Emma · UK',bf_isabella:'Isabella · UK',bm_george:'George · UK',bm_fable:'Fable · UK'}, ORDER=Object.keys(NAMES);
    function pref(k,d){try{var v=localStorage.getItem('board-voice-'+k);return v===null?d:v}catch(x){return d}}
    function setPref(k,v){try{localStorage.setItem('board-voice-'+k,String(v))}catch(x){}}
    var ctx=null,play=null,seen={},busy=false;
    function actx(){var C=window.AudioContext||window.webkitAudioContext;if(!ctx&&C){try{ctx=new C()}catch(x){}}if(ctx&&ctx.state==='suspended')ctx.resume();return ctx}
    function btn(s){var p=panels[s];return p&&p.querySelector('.ctl-term-bar .say')}
    function state(s,m){var b=btn(s);if(!b)return;b.classList.toggle('load',m==='load');b.classList.toggle('play',m==='play');
      var i=b.querySelector('.si');if(i)i.innerHTML=m==='play'?STOPI:SPK;mark(s)}
    /* the speaker is a latch (the owner, 17 Nov): pressed, it stays lit and reads each reply as it lands, from the one
       Claude is writing now onwards; pressed again, it goes off (and stops any reading) */
    function mark(s){var b=btn(s);if(!b)return;var on=auto(s);b.classList.toggle('on',on);b.setAttribute('aria-pressed',on?'true':'false');
      b.title=on?'Reading replies aloud as they land · tap to turn off':'Read replies aloud: the last one now, and each new one as it lands';vUI(s)}
    /* from now on, read the next finished reply that differs from this one ('' = whatever finishes next) */
    function arm(s,then){api('/api/control/speak',{session:s,peek:true}).then(function(j){seen[s]=j.ok?j.sig:'';if(then)then(j)})
      .catch(function(){seen[s]='';if(then)then({})})}
    function latch(s){if(flowOn()){toast('Turn Conversation off to change this');return}
      var on=!auto(s);setPref('auto-'+s,on?'1':'0');mark(s);
      if(!on){stop(true);toast('Read-aloud off for '+s);return}
      actx();
      arm(s,function(j){if(!auto(s))return;
        if(j.ok&&j.done&&!play){speak(s,true);toast('Reading each reply · tap the speaker to stop')}
        else toast('Will read each reply · tap the speaker to stop')})}
    function stop(quiet){if(!play)return;var p=play;play=null;p.dead=true;p.srcs.forEach(function(x){try{x.onended=null;x.stop()}catch(e){}});state(p.s,'');if(!quiet)toast('Stopped reading')}
    function speak(s,auto){
      if(flowOn()&&!auto){toast('Stop Conversation first');return}
      if(play&&play.s===s&&!auto){stop();return}
      stop(true);var c=actx();if(!c){toast('This browser cannot play audio');return}
      var p={s:s,srcs:[],dead:false,at:0};play=p;state(s,'load');
      function end(){if(play===p){play=null;state(s,'')}}
      api('/api/control/speak',{session:s}).then(function(j){
        if(p.dead)return;
        if(!j.ok){end();if(!auto)toast(j.error||'Nothing to read');return}
        seen[s]=j.sig;
        if(!auto)toast('Reading the '+(j.done?'last':'latest')+' reply'+(j.parts>1?' ('+j.parts+' parts)':'')+' · tap the speaker again to stop');
        var v=pref('name','af_heart'),sp=pref('speed','1');
        function get(n){return fetch('/api/control/tts/'+j.id+'/'+n+'?voice='+encodeURIComponent(v)+'&speed='+encodeURIComponent(sp))
          .then(function(r){if(!r.ok)return r.json().catch(function(){return {}}).then(function(e){throw new Error(e.error||('error '+r.status))});return r.arrayBuffer()})
          .then(function(b){return new Promise(function(ok,no){c.decodeAudioData(b,ok,no)})})}
        function queue(buf,n){var src=c.createBufferSource();src.buffer=buf;src.connect(c.destination);var at=Math.max(c.currentTime+0.05,p.at);
          src.start(at);p.at=at+buf.duration+0.15;p.srcs.push(src);if(n===0)state(s,'play');if(n===j.parts-1)src.onended=end}
        /* one piece at a time: the next is being made while this one plays (about three times faster than speech) */
        function pump(n){if(n>=j.parts||p.dead)return Promise.resolve();return get(n).then(function(buf){if(p.dead)return;queue(buf,n);return pump(n+1)})}
        pump(0).catch(function(e){if(p.dead)return;toast('Read-aloud stopped: '+(e&&e.message||e));
          /* end now unless a piece is still playing (one that has already finished would never call end) */
          var last=p.srcs[p.srcs.length-1];if(last&&c.currentTime<p.at-0.15)last.onended=end;else end()});
      }).catch(function(){if(p.dead)return;end();toast('Read-aloud failed: Claude Control unreachable')});
    }
    /* "Read new replies aloud": while on for a panel, a reply that has just finished is read without a tap */
    function auto(s){return pref('auto-'+s,'0')==='1'}
    /* each latched panel long-polls the board, which answers the moment a new reply has finished (about 0.25 s
       after Claude's turn ends, where a 3 s poll averaged 1.5 s late); the timer only starts and restarts them */
    var watching={};
    function watch(s){if(watching[s])return;watching[s]=1;
      function again(ms){setTimeout(loop,ms)}
      function loop(){if(!auto(s)||!panels[s]){delete watching[s];return}
        if(document.hidden){again(3000);return}
        api('/api/control/speak',{session:s,peek:true,wait:s in seen?25:0,since:seen[s]||''}).then(function(j){
          if(!auto(s)||!panels[s]){delete watching[s];return}  /* turned off while this answer was on its way */
          if(!(s in seen)){seen[s]=j.ok&&j.done?j.sig:'';return again(j.ok?50:3000)}  /* '' = whatever finishes next */
          if(!j.ok||!j.done)return again(j.ok?50:3000);
          if(seen[s]===j.sig)return again(50);
          if(play||busy)return again(1000);
          /* a browser only plays sound after a tap on the page (always after a reload): until then say so, and keep
             the reply unread so it is spoken once sound is allowed */
          var c=actx();if(!c||c.state!=='running'){if(!nagged){nagged=true;toast('Tap the page to allow read-aloud')}return again(1000)}
          seen[s]=j.sig;speak(s,true);again(1000)}).catch(function(){again(3000)})}
      loop()}
    setInterval(function(){Object.keys(panels).forEach(function(s){if(auto(s))watch(s)})},1000);
    var nagged=false;
    document.addEventListener('pointerdown',function(){if(Object.keys(panels).some(auto)){actx();nagged=false}},true);
    return {speak:speak,stop:stop,pref:pref,setPref:setPref,names:NAMES,order:ORDER,actx:actx,auto:auto,
      playing:function(s){return !!(play&&play.s===s)},recording:function(on){busy=on;if(on)stop(true)},
      closed:function(s){if(play&&play.s===s)stop(true);delete seen[s]},
      arm:function(s){arm(s)},latch:latch,mark:mark};
  })();
  /* Opening a NEW terminal panel first makes sure Claude runs in that tmux session (claude-session ensure): a
     session closed from here (End types /exit) keeps its tmux session and shell, and attaching straight to it left
     the owner at @@HOST@@ prompt instead of the resumed conversation (18 Nov). ensure answers "alive" at once when
     Claude is up; the panel says "Resuming…" while it relaunches. If ensure fails (not a project, e.g. a plain
     tmux session) the terminal still opens, as before. A restored panel (geo, after a reload) attaches as it is;
     o.ensured: the caller has just run ensure itself (the Open picker). */
  var autoing=false;
  function term(s,geo,o){
    if(!autoing)shutMark(s,false);
    if(panels[s]){var q=panels[s];q.classList.remove('min');front(q);if(dock.indexOf(s)>=0)reflow();else save();focusTerm(s);return}
    var small=vw()<700||(vw()<900&&touchy()), p=document.createElement('div');p.className='ctl-term booting';
    var w=geo&&geo.w||(small?vw()-16:Math.min(980,vw()*0.62)), h=geo&&geo.h||(small?innerHeight*0.62:Math.min(600,innerHeight*0.6));
    var n=Object.keys(panels).length*28;
    p.style.width=w+'px';p.style.height=h+'px';
    p.style.left=Math.max(0,Math.min(vw()-120,geo&&geo.x!=null?geo.x:(small?8:vw()-dockOff()-w-24-n)))+'px';
    p.style.top=Math.max(0,Math.min(innerHeight-40,geo&&geo.y!=null?geo.y:(small?innerHeight-h-8:innerHeight-h-24-n)))+'px';
    /* The title bar keeps only what is used all the time: the name; on the right the menu (far left of the buttons), Voice (one control for dictating and listening), History, Pin/Unpin, Maximise/Restore, Own window and
       Close (0.140.0: History, Pin, Maximise and Own window moved up from the menu; Pin and Maximise change with the window's state). Text size, reconnect, the key row, pin and detach live in the menu (the owner, 16 Nov:
       too many icons to fit on a phone). */
    p.innerHTML='<div class="ctl-term-bar">'+TERM+'<b></b><button data-a="note" class="ctl-term-note" title="Add a note"></button><span class="ctl-term-sp"></span>'+
      '<button data-a="more" class="more" title="More: History, attach, text size, reconnect, key row, pin, own window" aria-haspopup="true" aria-label="More"><svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true"><path d="M5.5 12h.01M12 12h.01M18.5 12h.01" stroke-width="3.2"/></svg></button>'+
      '<button data-a="voice" class="voice" aria-haspopup="true" aria-expanded="false" aria-label="Voice" title="Voice: read replies aloud, or talk hands-free">'+VOICEI+'</button>'+
      '<button data-a="hist" class="hb" title="History: scroll back through this session (for Claude, the conversation with its pictures)" aria-label="History"><svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true"><path d="M3.5 12a8.5 8.5 0 1 0 2.5-6M3.5 4v4.5H8M12 7.5V12l3 2"/></svg></button>'+
      '<button data-a="pin" class="ctl-pin dsk tg" title="Pin to the side" aria-label="Pin to the side"><span class="i-off">'+PIN+'</span><span class="i-on"><svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true"><path d="M14 3.5l6.5 6.5-3 1-3.5 3.5-.5 4-2.5 2.5-4-4L4 21l-.5-.5L7 17l-4-4 2.5-.5 4-.5 3.5-3.5zM3.5 3.5l17 17"/></svg></span></button>'+
      '<button data-a="max" class="dsk tg" title="Maximise" aria-label="Maximise"><span class="i-off"><svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true"><path d="M5.5 5.5h13v13h-13z"/></svg></span><span class="i-on"><svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true"><path d="M8.5 8.5h10v10h-10zM5.5 15.5v-10h10"/></svg></span></button>'+
      '<button data-a="det" class="dsk" title="Open in its own window" aria-label="Open in its own window"><svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true"><path d="M13 4h7v7M20 4l-8.5 8.5M10 6H5.5v12.5H18V14"/></svg></button>'+
      '<div class="ctl-term-menu" hidden role="menu"><div class="mrow"><span>Text</span><button data-a="fs-" class="fs" title="Smaller text">A&#8722;</button><span class="ctl-term-size"></span><button data-a="fs+" class="fs" title="Larger text">A+</button></div>'+
      '<button data-a="note" class="nar" role="menuitem" title="Add or edit a note on this session"><svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20l1-4L16.5 4.5a2 2 0 0 1 3 3L8 19z"/></svg>Note</button>'+
      '<button data-a="hist" role="menuitem" title="History: scroll back through this session (for Claude, the conversation with its pictures)"><svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true"><path d="M3.5 12a8.5 8.5 0 1 0 2.5-6M3.5 4v4.5H8M12 7.5V12l3 2"/></svg>History</button>'+
      '<button data-a="att" class="dsk" role="menuitem" title="Attach files (or drop them on the terminal, or paste a picture)"><svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true"><path d="M20.5 11.5l-8.2 8.2a5 5 0 0 1-7.1-7.1l8.6-8.6a3.4 3.4 0 0 1 4.8 4.8l-8.6 8.6a1.7 1.7 0 0 1-2.4-2.4l7.9-7.9"/></svg>Attach files</button>'+
      '<button data-a="rc" role="menuitem"><svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 12a8 8 0 1 1-2.6-5.9M20 4v5h-5"/></svg>Reconnect</button>'+
      '<button data-a="keys" role="menuitem"><svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true"><rect x="2.5" y="6" width="19" height="12" rx="2.4"/><path d="M6 10h.01M9.5 10h.01M13 10h.01M16.5 10h.01M7.5 14h9"/></svg><span class="kl">Key row</span></button>'+
      '<button data-a="cbox" class="dsk" role="menuitem"><svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="14" width="18" height="6.5" rx="2"/><path d="M3 5.5h18M3 9.5h11"/></svg><span class="cbl">Message box</span></button>'+
      '<button data-a="pin" class="ctl-pin wide" role="menuitem">'+PIN+'<span class="pl">Pin to the side</span></button>'+
      '<button data-a="det" class="wide" role="menuitem"><svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true"><path d="M13 4h7v7M20 4l-8.5 8.5M10 6H5.5v12.5H18V14"/></svg>Open in its own window</button>'+
      '<button data-a="min" role="menuitem"><svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 18h12"/></svg>Minimise</button>'+
      '<button data-a="max" role="menuitem"><svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true"><path d="M5.5 5.5h13v13h-13z"/></svg>Maximise / restore</button></div>'+
      /* ONE voice control (19 Nov): Tap to talk (the mic), Listen to replies, Conversation. Conversation takes over the
         other two while it is on and hands them back when it ends; the first line says what the voice is doing now. */
      '<div class="ctl-term-menu ctl-term-vmenu" hidden role="menu"><div class="vstate" role="status" aria-live="polite"><i></i><span></span></div>'+
      '<button data-a="mic" class="vtalk" role="menuitem"><span class="si">'+MIC.replace(/20/g,'16')+'</span><span class="vt"><b>Tap to talk</b><small>Speak, tap again; the words go in the message box</small></span></button>'+
      '<button data-a="say" class="say'+(VOX.auto(s)?' on':'')+'" role="menuitemcheckbox" aria-pressed="'+VOX.auto(s)+'"><span class="si">'+SPK+'</span><span class="vt"><b>Listen to replies</b><small>Reads the last reply, then each new one</small></span><em class="vsw" aria-hidden="true"></em></button>'+
      '<button data-a="flow" class="flow" role="menuitemcheckbox" aria-pressed="false"><span class="si">'+HEADSET+'</span><span class="vt"><b>Conversation</b><small>Hands-free: talk, it sends, reads the reply, listens again</small></span><em class="vsw" aria-hidden="true"></em></button>'+
      '<div class="vsep">Settings</div><div class="vrow"><span>Reader</span><button data-a="vv" class="vv"></button></div>'+
      '<div class="vrow"><span>Reading speed</span><button data-a="vs-" title="Slower">&#8722;</button><span class="vsp"></span><button data-a="vs+" title="Faster">+</button></div>'+
      '<div class="vrow"><span>Send straight after dictating</span><button data-a="vsend" class="vsend"></button></div>'+
      '<div class="vrow"><span>Interrupt by voice</span><button data-a="vbarge" class="vbarge" title="Conversation: talking over a reply stops it. On keeps the microphone open while it speaks, which phones and Windows play at the quieter call volume. Off (louder): tap or space bar to stop it"></button></div>'+
      '<div class="vrow"><span>In the car</span><button data-a="vcar" class="vcar" title="Conversation: keeps the microphone open while replies are read, so they play through the car speakers over Bluetooth. Quieter on the phone itself"></button></div>'+
      '<div class="vrow"><span>Spoken progress lines</span><button data-a="vprog" class="vprog" title="Conversation: short spoken updates while Claude works"></button></div>'+
      '<button data-a="vset" class="vsetl" role="menuitem">Voice settings\u2026</button></div>'+
      '<button data-a="x" title="Close (the session keeps running)"><svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true"><path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/></svg></button></div>'+
      '<iframe'+(geo||o&&o.ensured?' src="'+turl(s)+'"':'')+' title="Terminal: '+s+'"></iframe><div class="ctl-tboot" aria-hidden="true"><s style="width:62%"></s><s style="width:84%"></s><s style="width:47%"></s><s style="width:71%"></s><em>Connecting\u2026</em></div><div class="ctl-rpend" role="status"><i></i><span>Resuming\u2026</span></div>'+
      '<div class="ctl-tfail" role="alert"><b>Can\u2019t connect to the terminal</b><span>The connection was refused or nothing answered. The session itself is still running.</span><button type="button" data-a="retry">Retry</button></div>'+
      '<div class="ctl-term-hist"><div class="hbar"><b class="hk">History</b><span class="ht"></span><button class="hsys" type="button" aria-pressed="false" hidden>Show system messages</button><span class="hn">read-only</span></div><pre></pre>'+
      '<div class="hload"><i></i><span>Loading history\u2026</span></div><button class="live" type="button">&#8595; Live</button></div>'+
      '<div class="ctl-hpend" role="status"><i></i>Loading history\u2026</div>'+
      '<form class="ctl-term-compose"><span class="pr">&#10095;</span><textarea rows="1" enterkeyhint="send" autocapitalize="sentences" placeholder="Type here · Enter sends"></textarea>'+
      '<button type="button" class="mic" title="Dictate: tap, speak, tap again. The words go into the box to check before sending." aria-label="Dictate">'+MIC+'<small></small></button>'+
      '<input type="file" class="att-in" multiple hidden><button type="button" class="att" aria-haspopup="menu" aria-label="Attach" title="Attach a photo or file (from this device, or one already in Files): it is kept on @@HOST@@ and its path goes into your message">'+
      '<svg width="21" height="21" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M20.5 11.5l-8.2 8.2a5 5 0 0 1-7.1-7.1l8.6-8.6a3.4 3.4 0 0 1 4.8 4.8l-8.6 8.6a1.7 1.7 0 0 1-2.4-2.4l7.9-7.9"/></svg></button><button type="submit" class="snd" title="Send" aria-label="Send"><svg width="24" height="24" viewBox="0 0 24 24" aria-hidden="true"><g fill="none" stroke-linecap="round"><path stroke="#e8794f" stroke-width="2.5" d="M12 1.7v4.5M12 17.8v4.5M1.7 12h4.5M17.8 12h4.5"/><path stroke="#f0a868" stroke-width="2.2" d="M5.5 5.5l2.5 2.5M16 16l2.5 2.5M18.5 5.5L16 8M8 16l-2.5 2.5"/></g><circle cx="12" cy="12" r="3.3" fill="#e8794f"/></svg><small>send</small></button></form>'+
      '<div class="ctl-term-keys">'+KEYS.map(function(k,i){return '<button data-k="'+i+'" title="'+k[2]+'"'+(k[3]?' class="cap"':'')+'><span>'+k[0]+'</span>'+(k[3]?'<small>'+k[3]+'</small>':'')+'</button>'}).join('')+'</div><div class="ctl-term-grip" title="Resize"></div>';
    p.querySelector('b').textContent=s;p.dataset.s=s;p.querySelector('.ctl-term-bar [data-a=flow]').dataset.flow=s;flowMark();
    if(geo&&geo.min)p.classList.add('min'); if(geo&&geo.max||!geo&&small)p.classList.add('max');
    if(geo?geo.keys:touchy())p.classList.add('keys');
    /* a wide window gets the message box (Dictate + Attach) by default, as a phone does; the menu's Message box item turns it off */
    var cbv='1';try{cbv=localStorage.getItem('board-cbox')||'1'}catch(x){}
    if(!touchy()&&cbv!=='0')p.classList.add('cbox');
    setTimeout(vvFit,0);
    var syncTg=function(){var pb=p.querySelector('.ctl-term-bar .ctl-pin'),mb=p.querySelector('.ctl-term-bar [data-a=max]'),pn=p.classList.contains('pinned'),mx=p.classList.contains('max');
      if(pb){pb.title=pn?'Unpin (back to a floating window)':'Pin to the side';pb.setAttribute('aria-label',pb.title)}if(mb){mb.title=mx?'Restore':'Maximise';mb.setAttribute('aria-label',mb.title)}};
    syncTg();new MutationObserver(syncTg).observe(p,{attributes:true,attributeFilter:['class']});
    document.body.appendChild(p);panels[s]=p;front(p);document.documentElement.classList.add('ctl-has-term');
    if(!geo)navPush(s);
    /* a new terminal opens pinned to the right (the owner, 16 Nov); restored ones keep where they were left */
    if((geo?geo.pin>=0:true)&&canDock())pin(s);else save();
    var fr=p.querySelector('iframe');
    fr.addEventListener('load',function(){if(!fr.getAttribute('src'))return;bootWatch(p,fr);failWatch(p,fr);applyFont(fr);watchDrop(fr);hookCompose(p,fr);clipHook(fr);termStep();focusTerm(s)});
    p.querySelector('.ctl-tfail button').addEventListener('click',function(){p.__cs=0;p.classList.remove('failed');p.classList.add('booting');fr.src=turl(s)});
    p.addEventListener('pointerdown',function(){termStep()},true);  /* typing is dropped without a recent code: ask, never silently */
    setTimeout(function(){reveal(p);if(!fr.__fw&&fr.getAttribute('src')&&p.isConnected){fr.__fw=1;p.classList.add('failed')}},15000);  /* the frame never even loaded */  /* never left hidden if the frame never loads */
    if(!fr.getAttribute('src')){p.classList.add('resuming');
      var go=function(j){if(panels[s]!==p)return;p.classList.remove('resuming');fr.src=turl(s);
        if(j&&j.ok&&(j.action==='relaunched'||j.action==='created'))toast('Resumed '+s)};
      api('/api/control/ensure',{session:s}).then(go,function(){go(null)})}
    var cf=p.querySelector('.ctl-term-compose'),ct=cf.querySelector('textarea');
    if(touchy())ct.placeholder='Type or talk';  /* the mic leaves less room on a phone: keep it to one line */
    function grow(){ct.style.height='auto';ct.style.height=Math.min(120,ct.scrollHeight+2)+'px'}
    ct.addEventListener('input',grow);
    /* attach (0.56.0): each file goes up at once through Files' resumable uploads (board_upload_client.js, the same
       engine Files uses: 8 MB chunks, carries on after a dropped link, up to 4 GB), lands in ~/Inbox and in Files'
       From you tagged with this session's project, and shows as a chip above the message box: a picture as itself,
       anything else as a named tile, with its progress, x to cancel or remove, and retry when it failed. "Pick from
       Files" adds a file already there. The paths are added to the message only as it is sent ([attached: <path>]),
       so Claude can open them; a send waits while anything is still uploading. */
    var att=[],tray=document.createElement('div');tray.className='tray';tray.hidden=true;cf.appendChild(tray);
    var cnt=document.createElement('b');cnt.className='tn';tray.appendChild(cnt);
    var hint=document.createElement('span');hint.className='hint';hint.textContent='Goes with your next message';tray.appendChild(hint);
    var sndB=cf.querySelector('.snd'),attIn=cf.querySelector('.att-in');
    function upPc(a){var j=a.j;return j&&j.size?Math.floor(Math.min(1,(j.st==='done'?j.size:j.off+j.fly)/j.size)*100):100}
    function drawTray(){tray.hidden=!att.length;var n=att.length,up=att.filter(function(a){return !a.path}),bad=up.filter(function(a){return a.j&&(a.j.st==='err'||a.j.st==='need')});
      var go=up.filter(function(a){return bad.indexOf(a)<0}),pc=go.length?Math.floor(go.reduce(function(s,a){return s+upPc(a)},0)/go.length):0;
      cnt.textContent=n?(n+' attached'+(go.length?'\n'+go.length+' uploading · '+pc+'%':'')+(bad.length?'\n'+bad.length+' failed':'')):'';tray.dataset.n=cnt.textContent;
      tray.classList.toggle('hold',!!held);hint.textContent=held?'Sends when uploaded':'Goes with your next message';
      var w=go.length>0||bad.length>0;sndB.classList.toggle('wait',w);sndB.title=w?(bad.length?'An attachment did not upload: retry it or remove it':'Uploading '+go.map(function(a){return a.name}).join(', ')+' ('+pc+'%): sends when it is there'):'Send'}
    function paintAtt(){att.forEach(function(a){var j=a.j;if(!j)return;var st=j.st,pc=upPc(a);
        if(st==='done'&&!a.path){a.path=j.path||'';if(!a.path){j.st='err';j.err='@@HOST@@ did not say where it saved it'}}
        a.el.classList.toggle('up',!a.path&&st!=='err'&&st!=='need');a.el.classList.toggle('bad',st==='err'||st==='need');a.el.classList.toggle('wt',st==='wait'||st==='paused');
        a.bar.style.width=(a.path?100:pc)+'%';a.pc.textContent=a.path?'':st==='err'?'Failed':st==='need'?'Choose':st==='wait'?'Retrying':st==='check'?'Checking':st==='queued'?'Queued':pc+'%';
        a.rt.hidden=!(st==='err'||st==='need'||st==='wait');a.rt.title=st==='need'?'Choose '+a.name+' again to carry on':st==='wait'?'Try now':'Try again';
        a.el.title=a.name+' · '+(a.path?'on @@HOST@@: '+a.path:st==='err'?(j.err||'failed'):st==='need'?'paused when the page closed: choose the file again':st==='wait'?'connection lost, trying again':pc+'% uploaded')});
      drawTray()}
    p.__attPaint=paintAtt;
    /* removed before sending (changed your mind): an upload still going is cancelled (the partial goes), a finished one
       is deleted from @@HOST@@ and Files; a picked Files item is only taken off the message; a sent message keeps its files */
    function dropAtt(a,sent){att=att.filter(function(x){return x!==a});a.el.remove();if(a.url)URL.revokeObjectURL(a.url);
      var E=window.boardAttach;if(a.j&&E){if(sent||a.j.st==='done')E.forget(a.j);else E.act('cancel',a.j.k)}
      if(!sent&&a.j&&a.j.st==='done'&&a.j.item)api('/api/control/unattach',{id:a.j.item.id}).catch(function(){});drawTray()}
    /* with a mouse the message box is out of the way until it is needed: attaching (the title-bar clip, a
       file dropped on the terminal, a pasted picture) brings it up with the attachments, and sending puts it away */
    function showCompose(on){if(p.classList.contains('compose')===on)return;p.classList.toggle('compose',on);setTimeout(function(){refit(fr)},50)}
    attIn.addEventListener('change',function(){var fs=[].slice.call(this.files||[]);this.value='';addFiles(fs)});
    function dropZone(el){if(!el||el.__dz)return;el.__dz=1;
      el.addEventListener('dragover',function(e){if(e.dataTransfer&&[].indexOf.call(e.dataTransfer.types||[],'Files')>=0){e.preventDefault();p.classList.add('dropping')}});
      el.addEventListener('dragleave',function(e){if(!e.relatedTarget)p.classList.remove('dropping')});
      el.addEventListener('drop',function(e){p.classList.remove('dropping');var fs=e.dataTransfer&&e.dataTransfer.files;if(fs&&fs.length){e.preventDefault();addFiles([].slice.call(fs))}});
      el.addEventListener('paste',function(e){var fs=[].slice.call((e.clipboardData&&e.clipboardData.files)||[]);if(fs.length){e.preventDefault();e.stopPropagation();addFiles(fs)}},true)}
    dropZone(p);fr.addEventListener('load',function(){try{dropZone(fr.contentDocument)}catch(x){}});try{dropZone(fr.contentDocument)}catch(x){}
    function chip(a,img){var el=a.el=document.createElement('span');el.className='ti'+(a.j?' up':'');
      if(img){a.url=URL.createObjectURL(img);el.style.backgroundImage='url("'+a.url+'")';el.classList.add('pic')}
      else{var nm=document.createElement('i');nm.textContent=(a.name.split('.').pop()||'file').slice(0,5).toUpperCase();var nb=document.createElement('small');nb.textContent=a.name;el.appendChild(nm);el.appendChild(nb)}
      a.pc=document.createElement('em');a.pc.className='pc';el.appendChild(a.pc);
      var pg=document.createElement('span');pg.className='pg';a.bar=document.createElement('s');pg.appendChild(a.bar);el.appendChild(pg);
      a.rt=document.createElement('button');a.rt.type='button';a.rt.className='tr';a.rt.hidden=true;a.rt.setAttribute('aria-label','Try again: '+a.name);a.rt.textContent='↻';
      a.rt.onclick=function(e){e.preventDefault();var E=window.boardAttach;if(!E||!a.j)return;if(a.j.st==='need'){E.want=a.j.k;attIn.click()}else E.act('retry',a.j.k)};el.appendChild(a.rt);
      var x=document.createElement('button');x.type='button';x.className='tx';x.setAttribute('aria-label',(a.path?'Remove ':'Cancel ')+a.name);x.textContent='×';
      x.onclick=function(e){e.preventDefault();dropAtt(a)};el.appendChild(x);tray.insertBefore(el,cnt);att.push(a)}
    function adopt(j){if(j.__chip)return;j.__chip=1;if(!touchy())showCompose(true);chip({j:j,name:j.name,path:''},j.f&&/^image\//.test(j.f.type||'')&&j.f.size<26214400?j.f:null);paintAtt()}
    p.__adopt=adopt;
    function addFiles(fs){if(!fs.length)return;var E=attachEngine();if(!E){toast('Uploads are not available on this page');return}if(!touchy())showCompose(true);
      fs=fs.filter(function(f){return !E.match(f)});  /* the file of an upload interrupted by a reload, chosen again: it carries on */
      var big=fs.filter(function(f){return f.size>E.max});if(big.length){toast(big[0].name+' is over '+Math.round(E.max/1073741824)+' GB, the most @@HOST@@ takes');fs=fs.filter(function(f){return f.size<=E.max})}
      var empty=fs.filter(function(f){return !f.size});if(empty.length){toast(empty[0].name+' is empty: nothing to send');fs=fs.filter(function(f){return f.size})}
      if(fs.length)E.add(fs,{proj:s,ctx:s}).forEach(adopt);
      paintAtt();if(!touchy())ct.focus()}
    (window.boardAttach?window.boardAttach.jobs:[]).forEach(function(j){if(j.ctx===s)adopt(j)});  /* uploads restored after a reload (finished or not: not yet sent) */
    /* the paperclip's menu (and the title bar's clip): upload from this device, or pick a file already in Files */
    function attMenu(){var m=cf.querySelector('.ctl-attm');if(m){m.remove();return}m=document.createElement('div');m.className='ctl-attm';m.setAttribute('role','menu');
      m.innerHTML='<button type="button" role="menuitem" data-m="dev"><svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 15.5V4M7.5 8.5L12 4l4.5 4.5M4.5 14.5v5h15v-5"/></svg>Upload from this device</button>'+
        '<button type="button" role="menuitem" data-m="files"><svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true"><path d="M3.5 6.5h6l2 2h9v10h-17z"/></svg>Pick from Files</button>';
      cf.appendChild(m);var off=function(e){if(!m.contains(e.target)&&!e.target.closest('.att')){m.remove();document.removeEventListener('pointerdown',off,true)}};document.addEventListener('pointerdown',off,true);
      m.addEventListener('keydown',function(e){if(e.key==='Escape'){m.remove();ct.focus()}});
      m.addEventListener('click',function(e){var b=e.target.closest('[data-m]');if(!b)return;e.preventDefault();m.remove();document.removeEventListener('pointerdown',off,true);
        if(b.dataset.m==='dev')attIn.click();else pickFromFiles(function(path,name){addPicked(path,name)})});
      setTimeout(function(){var b=m.querySelector('button');if(b)b.focus()},0)}
    function addPicked(path,name){if(att.some(function(a){return a.path===path})){toast(name+' is already attached');return}
      showCompose(true);var a={name:name||path.split('/').pop(),path:path,picked:true};chip(a,null);a.el.classList.add('fl');paintAtt();if(!touchy())ct.focus()}
    p.__attMenu=function(){showCompose(true);attMenu()};
    cf.querySelector('.att').addEventListener('click',function(e){e.preventDefault();attMenu()});
    /* the paste key: text goes into the message box at the cursor (check it, then send); a picture is attached */
    function putText(v){if(!v)return;p.classList.add('compose');cf.classList.remove('off');var a=ct.selectionStart||0,b=ct.selectionEnd||0;
      ct.value=ct.value.slice(0,a)+v+ct.value.slice(b);ct.selectionStart=ct.selectionEnd=a+v.length;grow();ct.focus();setTimeout(function(){refit(fr)},50)}
    function pasteKey(){var c=navigator.clipboard,no=function(){toast('No clipboard: long-press and Paste')};
      if(!c){no();return}
      if(c.read)c.read().then(function(items){var fs=[],txt=[];return Promise.all(items.map(function(it){
          var img=it.types.filter(function(ty){return /^image\//.test(ty)})[0];
          if(img)return it.getType(img).then(function(bl){fs.push(new File([bl],'pasted.'+(img.split('/')[1]||'png').replace('jpeg','jpg'),{type:img}))});
          if(it.types.indexOf('text/plain')>=0)return it.getType('text/plain').then(function(bl){return bl.text()}).then(function(v){txt.push(v)})})).then(function(){
          if(fs.length)addFiles(fs);if(txt.length)putText(txt.join(''));if(!fs.length&&!txt.length)toast('The clipboard is empty')})})
        .catch(function(){c.readText?c.readText().then(function(v){v?putText(v):toast('The clipboard is empty')},no):no()});
      else if(c.readText)c.readText().then(function(v){v?putText(v):toast('The clipboard is empty')},no);else no()}
    ct.addEventListener('focus',function(){if(p.querySelector('.ctl-term-hist.on'))histClose(p)});
    ct.addEventListener('keydown',function(e){if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();cf.requestSubmit?cf.requestSubmit():cf.dispatchEvent(new Event('submit',{cancelable:true}))}});
    /* the message goes in as one paste then Enter: a phone keyboard typing straight into xterm can repeat a
       word or the whole line when it is closed and reopened mid-word (its text-composition events replay) */
    cf.addEventListener('submit',function(e){e.preventDefault();var v=ct.value;
      if(held){toast(upNote('Still waiting to send: '));return}if(stillUp()){if(upBad())return;toast(upNote('Sends once '));whenUp(function(){cf.requestSubmit?cf.requestSubmit():cf.dispatchEvent(new Event('submit',{cancelable:true}))});return}
      if(att.length){v=(v.replace(/\s+$/,'')+(v.trim()?' ':'')+att.map(function(a){return '[attached: '+a.path+']'}).join(' '));att.slice().forEach(function(a){dropAtt(a,true)})}
      if(v)sendKey(fr,/\n/.test(v)?'\x1b[200~'+v+'\x1b[201~':v,true);setTimeout(function(){sendKey(fr,'\r',true)},v?60:0);ct.value='';grow();
      /* sent: on a touch screen the keyboard closes (the owner, 16 Nov) so the reply has the whole screen */
      if(touchy())ct.blur();else if(p.classList.contains('compose')&&!p.classList.contains('keys')&&!p.classList.contains('cbox')){showCompose(false);try{xterm(fr).focus()}catch(x){}}else ct.focus()});
    /* Enter pressed in the terminal itself (Claude Code's own input line) while attachments wait in the tray
       (17 Nov: the picture was left behind and the tray stayed up). With Claude at its input box the paths go on
       the end of that line (Ctrl+E, then the text) before the Enter, and the tray clears as a send from the box
       does. Anywhere else (a permission menu, a question) the Enter goes through untouched and the attachments
       wait for the next message. Still uploading: the Enter waits for it (0.56.0: however long a big file takes, while
       it is still going; a failed or removed upload stops the wait and says which), as a send from the box does.
       An Enter Claude uses for something else is also left alone: a line ending in \ (a new line), a / command
       or an @ file being completed. Until the final Enter has gone, further Enters are held back (no split send). */
    var held=false;
    function boxText(t){var b=claudeBox(t);if(!b)return null;var a=t.buffer.active,r=[];
      for(var i=b.top+1;i<b.bot;i++){var l=a.getLine(a.viewportY+i);r.push(l?l.translateToString(true):'')}return r.join('\n').replace(/^\s*[\u276f>]\s?/,'').replace(/\s+$/,'')}
    function busyEnter(v){return /\\$/.test(v)||/^\/\S*$/.test(v)||/(^|\s)@\S*$/.test(v)}
    function stillUp(){return att.some(function(a){return !a.path})}
    /* what is still going, by name and %, for the notes; a failed one (or one to choose again) is said and stops a send */
    function upNote(pre){var up=att.filter(function(a){return !a.path});if(!up.length)return pre+'the attachments are there';
      return pre+up.slice(0,2).map(function(a){return a.name+' ('+upPc(a)+'%)'}).join(', ')+(up.length>2?' and '+(up.length-2)+' more':'')+(pre==='Sends once '?(up.length>1?' have':' has')+' uploaded\u2026':'')}
    function upBad(){var b=att.filter(function(a){return a.j&&(a.j.st==='err'||a.j.st==='need')})[0];if(!b)return false;
      toast('Not sent: '+b.name+(b.j.st==='need'?' needs choosing again (tap \u21bb)':' did not upload ('+(b.j.err||'failed')+'). Tap \u21bb to try again, or \u00d7 to remove it'));return true}
    function whenUp(go){held=true;drawTray();(function w(){
      if(!held)return;
      if(!att.length){held=false;drawTray();toast('Attachment removed: Enter to send without it');return}
      if(upBad()){held=false;drawTray();return}
      if(!stillUp()){held=false;drawTray();go();return}
      setTimeout(w,150)})()}
    function termSend(){var t=xterm(fr);if(!t||!claudeBox(t)){toast('Not sent: attachment kept for next message');return}
      /* each step looks again: if a permission menu has replaced the box meanwhile, nothing more is typed and no
         Enter goes (it would answer the menu). The tray is cleared only once the paths are in Claude's input. */
      var sent=att.slice(),r=sent.map(function(a){return '[attached: '+a.path+']'}).join(' '),done=function(){held=false;sent.forEach(function(a){if(att.indexOf(a)>=0)dropAtt(a,true)});
        if(!touchy()&&!ct.value&&p.classList.contains('compose')&&!p.classList.contains('keys')&&!p.classList.contains('cbox'))showCompose(false)};
      held=true;sendKey(fr,'\x05',true);
      setTimeout(function(){if(!claudeBox(xterm(fr))){held=false;toast('Not sent: attachment kept for next message');return}
        sendKey(fr,' '+r,true);
        setTimeout(function(){if(!claudeBox(xterm(fr))){done();toast('Not sent: press Enter to send');return}
          sendKey(fr,'\r',true);done()},60)},40)}
    function hookEnter(d){if(!d||d.__boardAtt)return;d.__boardAtt=1;
      d.addEventListener('focusin',function(){tray.classList.add('tf')});d.addEventListener('focusout',function(){tray.classList.remove('tf')});
      try{d.defaultView.addEventListener('pagehide',function(){tray.classList.remove('tf')})}catch(x){}
      /* Shift+Enter and Ctrl+Enter also send in xterm (both are a plain \r); Alt+Enter is Claude's new line */
      d.addEventListener('keydown',function(e){if(e.key!=='Enter'||e.altKey||e.metaKey||e.isComposing)return;
        if(held){e.preventDefault();e.stopImmediatePropagation();toast(upNote('Still waiting to send: '));return}
        if(!att.length)return;
        var t=xterm(fr),v=t&&boxText(t);if(v==null){toast('Attachment goes with your next message');return}
        if(busyEnter(v)){toast('The attachment is still waiting: this Enter goes to Claude (a new line or a completion)');return}
        e.preventDefault();e.stopImmediatePropagation();
        if(stillUp()){if(upBad())return;toast(upNote('Sends once '));whenUp(termSend)}else termSend()},true)}
    fr.addEventListener('load',function(){try{hookEnter(fr.contentDocument)}catch(x){}});try{hookEnter(fr.contentDocument)}catch(x){}
    ct.addEventListener('keydown',function(e){if(e.key==='Escape'&&!touchy()&&!ct.value&&!att.length&&p.classList.contains('compose')&&!p.classList.contains('cbox')){showCompose(false);try{xterm(fr).focus()}catch(x){}}});
    /* dictation: tap the mic, speak, tap again. The recording goes to @@HOST@@, comes back as text at the cursor in
       the message box (never sent by itself unless "After dictating: send" is chosen in the menu), and is not kept. */
    var micB=cf.querySelector('.mic'),rec=null,pending=false,discard=false;
    /* a menu opens under its own button (the buttons are no longer all at the right edge), kept inside the bar */
    function anchorMenu(m,b){if(!m||!b)return;var bar=p.querySelector('.ctl-term-bar');m.style.right='auto';var w=m.offsetWidth||240,l=b.offsetLeft;l=Math.max(6,Math.min(l,bar.clientWidth-w-6));m.style.left=l+'px'}
    /* the voice button's face and the first line of its sheet say what the voice is doing: one state at a time */
    function voiceUI(){var vb=p.querySelector('.ctl-term-bar .voice'),vm=p.querySelector('.ctl-term-vmenu');if(!vb)return;
      var fl=flowOn()&&window.boardFlow.on(s),fst=fl?window.boardFlow.state().state:'',sy=p.querySelector('.say'),rd=sy&&sy.classList.contains('play'),
        ld=sy&&sy.classList.contains('load'),mr=micB.classList.contains('rec'),mb=micB.classList.contains('busy'),au=VOX.auto(s),st,tx;
      if(fl){st=fst==='speaking'?'speaking':fst==='working'||fst==='sending'?'thinking':fst==='lapsed'||fst==='hold'?'paused':'listening';
        tx='Conversation \u00b7 '+({listening:'listening',thinking:'Claude is working',speaking:'reading the reply',paused:'paused'})[st]}
      else if(mr){st='listening';tx='Listening to you\u2026 tap the mic to stop'}
      else if(mb){st='thinking';tx='Turning your words into text\u2026'}
      else if(rd||ld){st='speaking';tx=ld?'Preparing the reply\u2026':'Reading the reply aloud'}
      else if(au){st='armed';tx='Listening to replies: each new one is read aloud'}
      else{st='';tx='Voice is off'}
      vb.dataset.vs=st;vb.classList.toggle('on',!!st);vb.dataset.mode=fl?'conv':au?'listen':'';
      vb.title='Voice: '+tx;vb.setAttribute('aria-label','Voice: '+tx);
      if(vm){var vk=vm.querySelector('.vtalk');if(vk)vk.classList.toggle('rec',mr);vm.dataset.vs=st;vm.querySelector('.vstate span').textContent=tx;
        var f=vm.querySelector('.flow');f.classList.toggle('on',fl);f.setAttribute('aria-pressed',fl?'true':'false');
        if(sy){var lk=flowOn();sy.classList.toggle('lock',lk);sy.classList.toggle('lockoth',lk&&!fl);sy.setAttribute('aria-disabled',lk?'true':'false');var sw=sy.querySelector('small');if(sw)sw.textContent=fl?'Conversation reads the replies while it is on':lk?'Conversation is on for another session: turn it off to change this':'Reads the last reply, then each new one'}}}
    p.__vui=voiceUI;
    function micState(m,label){[micB,p.querySelector('.ctl-term-bar .mic')].forEach(function(b){if(!b)return;b.classList.toggle('rec',m==='rec');b.classList.toggle('busy',m==='busy')});
      micB.innerHTML=(m==='busy'?SPIN:MIC)+'<small>'+(label||'')+'</small>';if(m!=='rec')micB.style.removeProperty('--lvl');voiceUI()}
    function addSaid(t){var a=ct.selectionStart,b=ct.selectionEnd;if(document.activeElement!==ct){a=b=ct.value.length}
      var pre=ct.value.slice(0,a),post=ct.value.slice(b),sep=pre&&!/\s$/.test(pre)?' ':'';
      ct.value=pre+sep+t+(post&&!/^\s/.test(post)?' ':'')+post;var at=(pre+sep+t).length;try{ct.selectionStart=ct.selectionEnd=at}catch(x){}
      p.classList.add('compose');cf.classList.remove('off');grow();setTimeout(function(){refit(fr)},50)}
    function dictate(){
      if(rec){rec.stop();return}
      if(flowOn()){toast('Stop Conversation, then use the mic');return}
      if(pending){pending='cancel';VOX.recording(false);micState('');return}  /* tapped again before the mic opened */
      if(micB.classList.contains('busy'))return;
      var md=navigator.mediaDevices;
      if(!md||!md.getUserMedia||!window.MediaRecorder){toast('This browser cannot record here (it needs Claude Control over HTTPS)');return}
      VOX.recording(true);showCompose(true);pending=true;micState('rec','\u2026');
      (window.boardMic?window.boardMic.open('dictate',{onLost:function(){try{rec&&rec.stop()}catch(x){}}}):md.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true}})).then(function(stream){
        if(pending==='cancel'){pending=false;stream.getTracks().forEach(function(t){t.stop()});return}
        pending=false;
        var type=['audio/webm;codecs=opus','audio/ogg;codecs=opus','audio/mp4','audio/webm'].filter(function(t){try{return MediaRecorder.isTypeSupported(t)}catch(x){return false}})[0];
        var mr;try{mr=new MediaRecorder(stream,type?{mimeType:type,audioBitsPerSecond:64000}:undefined)}catch(x){mr=new MediaRecorder(stream)}
        var chunks=[],t0=Date.now(),an=null,buf=null,src=null,c=VOX.actx(),tick;
        try{src=c.createMediaStreamSource(stream);an=c.createAnalyser();an.fftSize=512;src.connect(an);buf=new Uint8Array(an.fftSize)}catch(x){an=null}
        rec=mr;
        mr.ondataavailable=function(e){if(e.data&&e.data.size)chunks.push(e.data)};
        mr.onstop=function(){clearInterval(tick);stream.getTracks().forEach(function(t){t.stop()});try{src&&src.disconnect()}catch(x){}rec=null;VOX.recording(false);
          if(discard){discard=false;micState('');return}  /* the panel was closed: drop the recording */
          var blob=new Blob(chunks,{type:mr.mimeType||type||'audio/webm'});
          if(Date.now()-t0<500||!blob.size){micState('');toast('Too short: tap, speak, tap');return}
          micState('busy','…');
          fetch('/api/control/stt',{method:'POST',headers:{'X-Board':'1','Content-Type':'application/octet-stream'},body:blob})
            .then(function(r){return r.json()}).then(function(j){micState('');
              if(!j.ok){toast('Dictation failed: '+(j.error||'unknown error'));return}
              if(!j.text){toast('Nothing heard: try again');return}
              addSaid(j.text);
              if(VOX.pref('send','0')==='1'){cf.requestSubmit?cf.requestSubmit():cf.dispatchEvent(new Event('submit',{cancelable:true}))}
              else if(!touchy())ct.focus()})
            .catch(function(){micState('');toast('Dictation failed: Claude Control unreachable')})};
        mr.start(1000);micState('rec','0:00');
        tick=setInterval(function(){var sec=Math.floor((Date.now()-t0)/1000);micB.querySelector('small').textContent=Math.floor(sec/60)+':'+('0'+sec%60).slice(-2);
          if(an){an.getByteTimeDomainData(buf);var m=0;for(var i=0;i<buf.length;i++)m=Math.max(m,Math.abs(buf[i]-128));micB.style.setProperty('--lvl',Math.min(1,m/70).toFixed(2))}
          if(sec>=300){toast('Stopped at 5 minutes');mr.stop()}},100);
      }).catch(function(e){var was=pending;pending=false;VOX.recording(false);if(window.boardMic&&!rec)window.boardMic.reset();micState('');if(was==='cancel')return;
        toast(window.boardMic?window.boardMic.msg(e):'No microphone: '+(e&&(e.message||e.name)||e))});
    }
    micB.addEventListener('click',function(e){e.preventDefault();dictate()});
    p.__dictate=dictate;voiceUI();
    p.__stopRec=function(){if(rec){discard=true;rec.stop()}else if(pending)pending='cancel'};
    function voiceMenu(m){var v=VOX.pref('name','af_heart');m.querySelector('.vv').textContent=VOX.names[v]||v;
      m.querySelector('.vsp').textContent=(+VOX.pref('speed','1')).toFixed(1)+'×';
      m.querySelector('.vsend').textContent=VOX.pref('send','0')==='1'?'Send':'Check first';
      m.querySelector('.vbarge').textContent=VOX.pref('flow-barge','off')==='on'?'On':'Off (louder)';m.querySelector('.vprog').textContent=VOX.pref('flow-progress','normal')==='quiet'?'Quiet':'Spoken';m.querySelector('.vcar').textContent=VOX.pref('flow-car','off')==='on'?'On':'Off'}
    p.querySelector('.ctl-term-keys').addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;var k=KEYS[+b.dataset.k][1],hon=p.querySelector('.ctl-term-hist').classList.contains('on');
      if(k==='WHEEL-UP'){touchy()&&!(fr.__alt&&Date.now()-fr.__alt<600000)?histOpen(p,s):wheel(fr,true,8)}
      else if(k==='PASTE')pasteKey();
      else if(k==='COPY'){var hs=String(window.getSelection&&window.getSelection()||'')||(p.__sel&&Date.now()-p.__sel.at<30000?p.__sel.t:'');if(hon&&hs){copyText(hs);return}
        if(!hon)histOpen(p,s);toast('Long-press the text to select it, then Copy')}
      else if(k==='WHEEL-DOWN'){if(hon){var pre=p.querySelector('.ctl-term-hist pre');if(pre.scrollTop+pre.clientHeight>=pre.scrollHeight-4)histClose(p);else pre.scrollBy({top:pre.clientHeight*0.85,behavior:'smooth'})}else wheel(fr,false,8)}
      else{if(hon)histClose(p);sendKey(fr,k)}});
    p.querySelector('.ctl-term-hist .live').addEventListener('click',function(){histClose(p)});
    /* a tap on the copy key can clear the selection before its click arrives: remember the last one made in the history */
    document.addEventListener('selectionchange',function(){var g=window.getSelection&&window.getSelection(),pre=p.querySelector('.ctl-term-hist pre');
      if(g&&pre&&g.rangeCount&&pre.contains(g.anchorNode)&&String(g))p.__sel={t:String(g),at:Date.now()}});
    (function(h){var q=0;h.querySelector('pre').addEventListener('scroll',function(){if(!q)q=requestAnimationFrame(function(){q=0;histWhen(h)})},{passive:true})})(p.querySelector('.ctl-term-hist'));
    if(touchy())fr.__hist=function(dy){histOpen(p,s,dy)};
    /* fetch the history ahead (0.42.0): a finger on the terminal, the pointer over History, a phone a moment after opening */
    fr.__ahead=function(){histAhead(p,s)};p.querySelector('[data-a=hist]').addEventListener('pointerenter',fr.__ahead);
    if(touchy())setTimeout(fr.__ahead,2500);
    p.addEventListener('pointerdown',function(){front(p)},true);
    p.querySelector('.ctl-term-bar').addEventListener('click',function(e){var a=e.target.closest('button');if(!a){focusTerm(s);return}a=a.dataset.a;var pinned=dock.indexOf(s)>=0;
      var menu=p.querySelector('.ctl-term-menu'),vmenu=p.querySelector('.ctl-term-vmenu'),vb=p.querySelector('.ctl-term-bar .voice');
      if(a==='voice'){var vo=vmenu.hidden;vmenu.hidden=!vo;menu.hidden=true;vb.setAttribute('aria-expanded',vo?'true':'false');if(vo){p.classList.remove('min');voiceMenu(vmenu);voiceUI();VOX.actx();anchorMenu(vmenu,vb)}return}
      if(a==='more'){var open=menu.hidden;menu.hidden=!open;vmenu.hidden=true;vb.setAttribute('aria-expanded','false');if(open){p.classList.remove('min');anchorMenu(menu,p.querySelector('.ctl-term-bar .more'));readout(fr);fr.__ahead&&fr.__ahead();
        var cl=menu.querySelector('.cbl');if(cl)cl.textContent='Message box: '+(p.classList.contains('cbox')?'on':'off');menu.querySelector('.kl').textContent='Key row: '+(p.classList.contains('keys')?'on':'off');menu.querySelector('.pl').textContent=pinned?'Unpin':'Pin to the side'}return}
      /* voice settings and modes: the voice sheet stays open, so a choice can be tried and changed */
      if(a==='vv'){var o=VOX.order,i=o.indexOf(VOX.pref('name','af_heart'));VOX.setPref('name',o[(i+1)%o.length]);voiceMenu(vmenu);return}
      if(a==='say'){VOX.latch(s);voiceMenu(vmenu);voiceUI();return}
      if(a==='flow'){flowTap(s);voiceMenu(vmenu);voiceUI();return}
      if(a==='mic'&&vmenu.contains(e.target)){vmenu.hidden=true;vb.setAttribute('aria-expanded','false');dictate();return}
      if(a==='vs-'||a==='vs+'){var sp=Math.max(0.7,Math.min(1.6,Math.round((+VOX.pref('speed','1')+(a==='vs+'?0.1:-0.1))*10)/10));VOX.setPref('speed',sp);voiceMenu(vmenu);return}
      if(a==='vsend'){VOX.setPref('send',VOX.pref('send','0')==='1'?'0':'1');voiceMenu(vmenu);return}
      if(a==='vcar'){var on=VOX.pref('flow-car','off')!=='on';if(window.boardFlow&&window.boardFlow.car)window.boardFlow.car(on);else VOX.setPref('flow-car',on?'on':'off');voiceMenu(vmenu);return}
      if(a==='vbarge'){VOX.setPref('flow-barge',VOX.pref('flow-barge','off')==='on'?'off':'on');voiceMenu(vmenu);return}
      if(a==='vset'){vmenu.hidden=true;vb.setAttribute('aria-expanded','false');if(window.boardMenu)window.boardMenu.open('v-name');return}
      if(a==='vprog'){VOX.setPref('flow-progress',VOX.pref('flow-progress','normal')==='quiet'?'normal':'quiet');voiceMenu(vmenu);return}
      if(a==='fs-'||a==='fs+'){setFont(curFont()+(a==='fs+'?1:-1));setTimeout(function(){readout(fr)},120);return}  /* menu stays open: tap again */
      menu.hidden=true;vmenu.hidden=true;vb.setAttribute('aria-expanded','false');
      if(a==='note'){if(window.boardNotes)window.boardNotes.edit(s);return}
      if(a==='rc'){reconnect(fr);return}
      if(a==='hist'){var hh=p.querySelector('.ctl-term-hist');if(hh.classList.contains('on')||p.classList.contains('hwait'))histClose(p);else histOpen(p,s);return}
      if(a==='att'){p.__attMenu();return}
      if(a==='mic'){dictate();return}
      if(a==='cbox'){var on=!p.classList.contains('cbox');p.classList.toggle('cbox',on);try{localStorage.setItem('board-cbox',on?'1':'0')}catch(x){}if(on){cf.classList.remove('off');p.classList.add('compose')}else if(!p.classList.contains('keys')&&!ct.value&&!att.length)showCompose(false);menu.hidden=true;setTimeout(function(){refit(fr)},50);return}
      if(a==='keys'){p.classList.toggle('keys');save();setTimeout(function(){refit(fr)},50);return}
      if(a==='x')close(s);else if(a==='det')detach(s);else if(a==='pin'){pinned?unpin(s):pin(s)}
      else if(a==='min'){p.classList.toggle('min');p.classList.remove('max');if(pinned)reflow()}else if(a==='max'){toggleMax(s)}save();vvFit()});
    p.querySelector('.ctl-term-bar').addEventListener('dblclick',function(e){if(e.target.closest('button,.ctl-term-menu'))return;toggleMax(s);save();vvFit()});
    function drag(el,mode){el.addEventListener('pointerdown',function(e){if(e.target.closest('button,.ctl-term-menu')||p.classList.contains('max'))return;e.preventDefault();
      var sx=e.clientX,sy=e.clientY,ox=p.offsetLeft,oy=p.offsetTop,ow=p.offsetWidth,oh=p.offsetHeight,wasPinned=dock.indexOf(s)>=0,moved=false,snapping=false;
      frames(false);el.setPointerCapture(e.pointerId);
      function mv(ev){var dx=ev.clientX-sx,dy=ev.clientY-sy;
        if(mode==='move'){
          if(wasPinned){if(Math.abs(dx)+Math.abs(dy)<8)return;wasPinned=false;unpin(s,false,{x:ev.clientX,y:ev.clientY});frames(false);
            ox=p.offsetLeft;oy=p.offsetTop;ow=p.offsetWidth;sx=ev.clientX;sy=ev.clientY;dx=dy=0}
          moved=true;p.style.left=Math.max(-ow+120,Math.min(vw()-120,ox+dx))+'px';p.style.top=Math.max(0,Math.min(innerHeight-36,oy+dy))+'px';
          snapping=canDock()&&ev.clientX>=vw()-28;showSnap(snapping)}
        else if(!wasPinned){p.style.width=Math.max(320,ow+dx)+'px';p.style.height=Math.max(180,oh+dy)+'px'}}
      function up(){el.removeEventListener('pointermove',mv);el.removeEventListener('pointerup',up);el.removeEventListener('pointercancel',up);frames(true);showSnap(false);
        if(snapping&&moved)pin(s);else{save();focusTerm(s)}}
      el.addEventListener('pointermove',mv);el.addEventListener('pointerup',up);el.addEventListener('pointercancel',up)})}
    drag(p.querySelector('.ctl-term-bar'),'move');drag(p.querySelector('.ctl-term-grip'),'size');
    markCards();focusTerm(s);
  }
  /* On a touch screen the compose box sits exactly over Claude Code's own input box (the rows between its two
     horizontal rules around the ❯ prompt), so it takes no extra space and reads as Claude's own prompt. When
     that box is not on screen (a permission menu, a question, a scrolled-back view) the overlay steps aside so
     what is there can be seen and answered with the key row; tapping to type brings it back at the bottom. */
  function claudeBox(t){try{var b=t.buffer.active;if(b.viewportY!==b.baseY)return null;var R=t.rows,C=t.cols,txt=function(r){var l=b.getLine(b.viewportY+r);return l?l.translateToString(true):''};
      /* the box's bottom rule is all dashes; its top one carries the session's name (and on a narrow screen
         may be mostly name), so it only has to start and end with a dash */
      var dash=function(r){var x=txt(r).trim();return [x,(x.match(/[\u2500\u2501]/g)||[]).length]};
      var strong=function(r){var d=dash(r);return d[1]>=6&&d[1]>=d[0].length*0.6};
      var weak=function(r){var d=dash(r);return d[1]>=2&&/^[\u2500\u2501]/.test(d[0])&&/[\u2500\u2501]$/.test(d[0])};
      for(var B=R-1;B>=Math.max(1,R-8);B--){if(!strong(B))continue;
        for(var T=B-1;T>=Math.max(0,B-9);T--){if(weak(T)){return /^\s*[\u276f>]/.test(txt(T+1))?{top:T,bot:B}:null}}return null}}catch(x){}return null}
  function placeCompose(p,fr){var cf=p.querySelector('.ctl-term-compose');if(!cf)return;
    var on=touchy()&&p.classList.contains('keys');p.classList.toggle('ovl',on);
    var ta=cf.querySelector('textarea');ta.placeholder=on?'Message Claude':'Type here \u00b7 Enter sends';if(!on){cf.style.top=cf.style.bottom=cf.style.minHeight='';return}
    var t=xterm(fr),box=t&&claudeBox(t),ct=cf.querySelector('textarea'),busy=document.activeElement===ct||ct.value||cf.querySelector('.tray .ti');  /* attachments waiting keep it up */
    var keysH=p.querySelector('.ctl-term-keys').offsetHeight;
    if(box){var ch=0,top=0;try{ch=t._core._renderService.dimensions.css.cell.height;top=t.element.querySelector('.xterm-screen').getBoundingClientRect().top}catch(x){}
      if(ch){var y=fr.offsetTop+top+box.top*ch,h=(box.bot-box.top+1)*ch;cf.classList.remove('off');
        cf.style.minHeight=Math.round(h)+'px';cf.style.top='';cf.style.bottom=Math.max(keysH,Math.round(p.clientHeight-(y+h)))+'px';return}}
    cf.style.minHeight='';cf.style.top='';cf.style.bottom=keysH+'px';cf.classList.toggle('off',!busy)}
  function hookCompose(p,fr,n){var t=xterm(fr);if(!t||!t.onRender){if((n||0)<25)setTimeout(function(){hookCompose(p,fr,(n||0)+1)},200);return}
    try{var c=t._core._themeService.colors;p.style.setProperty('--ctl-tbg',c.background.css);p.style.setProperty('--ctl-tfg',c.foreground.css);p.style.setProperty('--ctl-tff',t.options.fontFamily);p.style.setProperty('--ctl-tfs',t.options.fontSize+'px')}catch(x){}
    var q=0,go=function(){if(!q)q=requestAnimationFrame(function(){q=0;placeCompose(p,fr)})};
    t.onRender(go);t.onResize(go);try{t.onScroll(go)}catch(x){}go();
    var ct=p.querySelector('.ctl-term-compose textarea');ct.addEventListener('focus',go);ct.addEventListener('blur',function(){setTimeout(go,50)});ct.addEventListener('input',go)}
  /* 22 Nov: on a phone a maximised terminal sits BELOW the session page's pinned row (#crumb), never over it. The row is lifted to a fixed
     bar at the top of the screen (html.ctl-pfix, board_overview.css) and the panel starts at its bottom edge; both follow the visual viewport
     (keyboard, URL bar). pt is the row's own height, so there is no magic number. */
  function pfix(){var c=document.getElementById('crumb');return c&&vw()<900&&document.documentElement.classList.contains('solo')?c.offsetHeight:0}
  var crumbRO=null,crumbEl=null;
  function vvFit(){var v=window.visualViewport,R=document.documentElement,any=false,cr=document.getElementById('crumb');
    if(cr!==crumbEl&&window.ResizeObserver){crumbEl=cr;if(!crumbRO)crumbRO=new ResizeObserver(function(){vvFit()});crumbRO.disconnect();if(cr)crumbRO.observe(cr)}
    var pt=Object.keys(panels).some(function(k){return panels[k].classList.contains('max')})?pfix():0;
    Object.keys(panels).forEach(function(k){var p=panels[k];
      if(p.classList.contains('max')&&vw()<900){any=true;if(!p.__vv){p.__vv=[p.style.height,p.style.top]}
        var h=v?v.height:innerHeight,t=v?v.offsetTop:0;
        p.style.setProperty('height',Math.round(h-pt)+'px','important');p.style.setProperty('top',Math.round(t+pt)+'px','important')}
      else if(p.__vv){p.style.height=p.__vv[0];p.style.top=p.__vv[1];p.__vv=0}
      setTimeout(function(){refit(p.querySelector('iframe'))},50)});
    R.classList.toggle('ctl-pfix',any&&pt>0);R.style.setProperty('--ctl-vt',v?Math.round(v.offsetTop)+'px':'0px')}
  if(window.visualViewport){visualViewport.addEventListener('resize',vvFit);visualViewport.addEventListener('scroll',vvFit)}
  var rT=0;window.addEventListener('resize',function(e){if(!e.isTrusted)return;clearTimeout(rT);rT=setTimeout(function(){vvFit();if(dock.length){layoutDock();save()}else applyMQ();Object.keys(panels).forEach(function(k){applyFont(panels[k].querySelector('iframe'))})},120)});
  /* 0.92.0: open a session's terminal and its history at the moment `ts` (a feed item that refers to an older message).
     Returns at once; the history opens as soon as the conversation is fetched. */
  function termAt(s,ts){term(s);var p=panels[s];if(!p||!(ts>0))return false;var h=p.querySelector('.ctl-term-hist'),pre=h&&h.querySelector('pre');if(!h)return false;
    if(h.classList.contains('on')&&h.__marks&&h.__marks.length){histAnchor(h,pre,ts);return true}
    h.__at=ts;histOpen(p,s);return true}
  window.boardTerm={at:termAt,open:term,pin:pin,unpin:unpin,close:close,dock:function(){return dock.slice()}};  /* for tests and the console */
  function restore(){layoutDock();
    /* a phone arriving by Back/Forward does not reopen the full-screen terminal over the page it came back to */
    try{if(touchy()&&(performance.getEntriesByType('navigation')[0]||{}).type==='back_forward'){sessionStorage.removeItem(KEY);return}}catch(x){}
    try{(JSON.parse(sessionStorage.getItem(KEY)||'[]')||[]).forEach(function(g){if(/^[A-Za-z0-9._-]{1,80}$/.test(g.s))term(g.s,g)})}catch(x){}}
  function markCards(){document.querySelectorAll('.slot[data-slot=session-actions]').forEach(function(sl){var t=(sl.dataset.tmux||'').split(':')[0];if(t&&panels[t])sl.dataset.term='1';else delete sl.dataset.term})}
  /* On one project's page the session's terminal IS the detail: open it (pinned) as soon as its card appears. */
  var autoDone=false;
  function autoOpen(sess){if(autoDone||!document.documentElement.classList.contains('solo'))return;autoDone=true;if(panels[sess]||wasShut(sess)){markCards();return}autoing=true;try{term(sess)}finally{autoing=false}}
  function sendPrompt(sess,text,o){o=o||{};var h=window.boardToast?window.boardToast('Sending to '+sess+'\u2026',{kind:'busy',id:'send-'+sess+'-'+Date.now()}):null;
    if(o.from)fly(o.from);
    try{document.dispatchEvent(new CustomEvent('board:prompt-sent',{detail:{session:sess}}))}catch(x){}
    function no(msg){buzz([30,50,30]);if(o.restore)try{o.restore()}catch(x){}var t='Not sent to '+sess+': '+msg+(o.restore?' (your text is back in the box)':'');if(h)h.update(t,{kind:'err'});else toast(t);return false}
    return api('/api/control/prompt',{session:sess,text:text}).then(function(j){if(j.ok){buzz(12);if(h)h.update('Sent to '+sess,{kind:'ok'});else toast('Sent to '+sess);return true}return no(j.error||'refused')},function(){return no('Claude Control unreachable')})}
  /* one recording for whoever asks (focus mode): tap to start, tap to finish; the words come back as text. The
     terminal panels keep their own (it is tied to their message box). on(event, value): rec (level 0..1), busy,
     idle, text, error. */
  var LIS=null;
  function listen(on,cancel){
    if(!LIS&&!cancel&&flowOn()){if(on)on('error','Conversation is listening: tap its bar to stop it first');return}
    if(LIS){var l=LIS;if(cancel)l.drop=true;if(l.mr)l.mr.stop();else l.cancel=true;return}
    if(cancel||!on)return;
    var md=navigator.mediaDevices;
    if(!md||!md.getUserMedia||!window.MediaRecorder){on('error','This browser cannot record here (it needs Claude Control over HTTPS)');return}
    var L=LIS={};VOX.recording(true);on('rec',0);
    (window.boardMic?window.boardMic.open('listen',{onLost:function(){if(L.mr)try{L.mr.stop()}catch(x){}}}):md.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true}})).then(function(stream){
      if(L.cancel){LIS=null;VOX.recording(false);stream.getTracks().forEach(function(t){t.stop()});on('idle');return}
      var type=['audio/webm;codecs=opus','audio/ogg;codecs=opus','audio/mp4','audio/webm'].filter(function(t){try{return MediaRecorder.isTypeSupported(t)}catch(x){return false}})[0];
      var mr;try{mr=new MediaRecorder(stream,type?{mimeType:type,audioBitsPerSecond:64000}:undefined)}catch(x){mr=new MediaRecorder(stream)}
      var chunks=[],t0=Date.now(),an=null,buf=null,src=null,c=VOX.actx(),tick;
      try{src=c.createMediaStreamSource(stream);an=c.createAnalyser();an.fftSize=512;src.connect(an);buf=new Uint8Array(an.fftSize)}catch(x){an=null}
      L.mr=mr;
      mr.ondataavailable=function(e){if(e.data&&e.data.size)chunks.push(e.data)};
      mr.onstop=function(){clearInterval(tick);stream.getTracks().forEach(function(t){t.stop()});try{src&&src.disconnect()}catch(x){}LIS=null;VOX.recording(false);
        if(L.drop){on('idle');return}
        var blob=new Blob(chunks,{type:mr.mimeType||type||'audio/webm'});
        if(Date.now()-t0<500||!blob.size){on('error','Too short: tap the mic, speak, then tap it again');return}
        on('busy');
        fetch('/api/control/stt',{method:'POST',headers:{'X-Board':'1','Content-Type':'application/octet-stream'},body:blob})
          .then(function(r){return r.json()}).then(function(j){
            if(!j.ok)on('error','Dictation failed: '+(j.error||'unknown error'));else if(!j.text)on('error','Nothing heard: try again, a little closer to the mic');else on('text',j.text)})
          .catch(function(){on('error','Dictation failed: Claude Control unreachable')})};
      mr.start(1000);
      tick=setInterval(function(){var m=0;if(an){an.getByteTimeDomainData(buf);for(var i=0;i<buf.length;i++)m=Math.max(m,Math.abs(buf[i]-128))}on('rec',Math.min(1,m/70));
        if(Date.now()-t0>=300000)mr.stop()},100);
    }).catch(function(e){LIS=null;VOX.recording(false);if(window.boardMic)window.boardMic.reset();if(L.cancel){on('idle');return}
      on('error',window.boardMic?window.boardMic.msg(e):'No microphone: '+(e&&(e.message||e.name)||e))});
  }
  function fill(slot){
    var sess=(slot.dataset.tmux||'').split(':')[0]; if(!sess||slot.dataset.ctl)return; slot.dataset.ctl='1';
    var solo=document.documentElement.classList.contains('solo');  /* 0.113.0: a session's own page has no prompt box (prompts go from the terminal and Focus); only the card's hidden buttons stay, as handles for the pinned row */
    slot.innerHTML='<div class="ctl-row ctl-card">'+(solo?'':'<input placeholder="Type a prompt for '+sess+' and press Enter" maxlength="4000">')+'<button class="ctl-btn ctl-tm" aria-label="Terminal" title="Open a live terminal on this session">'+TERM+'<span class="ctl-lbl">Terminal</span></button>'+
      '<button class="ctl-btn ctl-flow" aria-pressed="false" aria-label="Conversation Flow" title="Conversation Flow: talk hands-free with this session (tap again to stop)">'+HEADSET+'<span class="fl">Flow</span></button></div>';
    var inp=slot.querySelector('input'),btn=slot.querySelector('.ctl-tm'),fb=slot.querySelector('.ctl-flow'),row=slot.querySelector('.ctl-row');fb.dataset.flow=sess;
    fb.addEventListener('click',function(){flowTap(sess)});flowMark();
    if(inp)inp.addEventListener('keydown',function(ev){if(ev.key!=='Enter'||ev.isComposing||!inp.value.trim())return;var t=inp.value;inp.value='';
      sendPrompt(sess,t,{from:inp,restore:function(){if(!inp.value)inp.value=t}})});
    btn.addEventListener('click',function(){term(sess)});
    setTimeout(function(){markCards();autoOpen(sess)},0);
  }
  function newProject(){
    var m=document.createElement('div');m.className='ctl-modal';
    m.innerHTML='<div class="ctl-box" role="dialog" aria-modal="true" aria-label="New project"><div class="pbar">'+XBTN+'<div class="pb-t"><h3>New project</h3></div></div><div class="ctl-bd"><div style="color:#8b9bb4;font-size:12px">Made from the baseline template; its session starts on @@HOST@@ and appears here.</div>'+
      '<label>Id (folder and tmux session; lowercase-with-hyphens; never renamed)</label><input id="ctl-id" placeholder="garden-planner">'+
      '<label>Title</label><input id="ctl-title" placeholder="Garden Planner">'+
      '<label>Profile</label><select id="ctl-prof"><option value="python">python</option></select><div id="ctl-prof-hint" style="color:#8b9bb4;font-size:12px;margin-top:4px;line-height:1.35"></div>'+
      '<label>One line on what it is for (optional)</label><input id="ctl-desc">'+
      '<div class="ctl-row" style="margin-top:14px"><button class="ctl-btn" id="ctl-cancel">Cancel</button><button class="ctl-btn primary" id="ctl-go" style="flex:1">Create and start</button></div></div></div>';
    document.body.appendChild(m);
    /* a form: Esc and X close it; a click on the scrim only when nothing has been typed yet */
    var shutNP=function(){m.remove();mshut(m)};
    mopen(m,{close:shutNP,scrim:function(){return ![].some.call(m.querySelectorAll('input'),function(i){return i.value.trim()})}});
    m.querySelector('#ctl-cancel').onclick=shutNP;
    /* the profiles are the template's own (its profiles folder), each with its one-line hint */
    var sel=m.querySelector('#ctl-prof'),hint=m.querySelector('#ctl-prof-hint'),desc={};
    function showHint(){hint.textContent=desc[sel.value]||''}
    sel.addEventListener('change',showHint);
    api('/api/control/profiles',{}).then(function(j){if(!j.ok||!j.profiles||!j.profiles.length)return;var was=sel.value;sel.innerHTML='';
      j.profiles.forEach(function(p){var o=document.createElement('option');o.value=o.textContent=p.name;desc[p.name]=p.description;sel.appendChild(o)});
      sel.value=desc.hasOwnProperty(was)?was:j.profiles[0].name;showHint()});
    m.querySelector('#ctl-go').onclick=function(){var b=this;b.disabled=true;b.textContent='Creating…';
      api('/api/control/new',{id:m.querySelector('#ctl-id').value.trim(),title:m.querySelector('#ctl-title').value,profile:m.querySelector('#ctl-prof').value,description:m.querySelector('#ctl-desc').value})
      .then(function(j){if(j.ok){shutNP();toast('Created '+j.session+' (launcher '+j.launcher+'); opening its terminal');setTimeout(function(){term(j.session)},1500)}else{b.disabled=false;b.textContent='Create and start';toast('Failed: '+j.error)}})};
  }
  /* Open: every project, running or not. Tapping one starts its session if it is not running (claude-session
     ensure, the same as its launcher) and opens its terminal. */
  function openPicker(){var m=document.createElement('div');m.className='ctl-modal';
    m.innerHTML='<div class="ctl-box ctl-pick"><div class="pbar">'+XBTN+'<div class="pb-t"><h3>Open a session</h3></div></div>'+
      '<div class="ctl-bd"><div class="ctl-tools"><input class="ctl-q" placeholder="Filter by name" autocomplete="off"></div><div class="ctl-sort" role="group" aria-label="Sort by"></div>'+
      '<div class="ctl-count" aria-live="polite"></div><div class="ctl-th"><span></span></div><div class="ctl-list">Loading\u2026</div></div></div>';
    document.body.appendChild(m);var list=m.querySelector('.ctl-list'),q=m.querySelector('.ctl-q'),cnt=m.querySelector('.ctl-count'),all=[];
    /* sort by any heading (the owner, 24 Dec): tap one to sort by it, tap again to reverse; the same buttons are the chips on a phone */
    var COLS=[['name','Session','Name'],['template','Template','Template'],['github','GitHub','GitHub'],['started','Started','Started'],['active','Last active','Last active']],sortK='name',sortD=1,
        TPL={on:0,gaps:1,self:2,off:3,'':4},GHR={private:0,public:1,github:2,remote:3,local:4,none:5,'':6};
    function keyOf(p,k){return k==='name'?(p.name||p.id).toLowerCase():k==='template'?(TPL[(p.template||{}).state||'']):k==='github'?(GHR[(p.github||{}).state||'']):(p[k]||0)}
    function sortAll(){all.sort(function(a,b){var x=keyOf(a,sortK),y=keyOf(b,sortK),c=x<y?-1:x>y?1:0;
      /* dates: the first tap puts the newest first; a missing date always sorts last */
      if((sortK==='started'||sortK==='active')){if(!x&&y)return 1;if(x&&!y)return -1;c=-c}
      return c*sortD||a.id.localeCompare(b.id)})}
    function sortUI(){var th=m.querySelector('.ctl-th'),sc=m.querySelector('.ctl-sort');th.innerHTML='<span></span>';sc.innerHTML='';
      COLS.forEach(function(c){[['th',c[1]],['sc',c[2]]].forEach(function(w){var on=sortK===c[0],bt=document.createElement('button'),dir=sortD*((c[0]==='started'||c[0]==='active')?-1:1);bt.type='button';bt.setAttribute('aria-pressed',on?'true':'false');
        bt.textContent=c[w[0]==='th'?1:2]+(on?(dir>0?' \u25b2':' \u25bc'):'');bt.title='Sort by '+c[1].toLowerCase()+(on?' (tap again to reverse)':'');
        bt.onclick=function(){if(sortK===c[0])sortD=-sortD;else{sortK=c[0];sortD=1}sortAll();sortUI();draw()};(w[0]==='th'?th:sc).appendChild(bt)})})}
    /* a short, local date: "3h ago" inside a day, "5d ago" inside two weeks, else "12 Nov 2026" (the title has the exact time) */
    function ago(t){if(!t)return '';var d=Math.max(0,Date.now()/1000-t);
      if(d<90)return 'just now';if(d<3600)return Math.round(d/60)+'m ago';if(d<86400)return Math.round(d/3600)+'h ago';if(d<14*86400)return Math.round(d/86400)+'d ago';
      return new Date(t*1000).toLocaleDateString('en-GB',{day:'numeric',month:'short',year:'numeric'})}
    function whenFull(t){return new Date(t*1000).toLocaleString('en-GB',{day:'numeric',month:'long',year:'numeric',hour:'2-digit',minute:'2-digit'})}
    function mono(id){var w=id.replace(/^ad-hoc$/,'ad hoc').split(/[-_ ]+/).filter(Boolean),t=((w[0]||'?')[0]+(w.length>1?w[1][0]:(w[0]||'')[1]||'')).toUpperCase(),h=0;for(var i=0;i<id.length;i++)h=(h*31+id.charCodeAt(i))%360;return [t,h]}
    var shut=function(){m.remove();mshut(m)};mopen(m,{close:shut});
    var showH=false;
    function draw(){var f=q.value.trim().toLowerCase();list.innerHTML='';
      var hit=all.filter(function(p){return !f||p.id.toLowerCase().indexOf(f)>=0||(p.name||'').toLowerCase().indexOf(f)>=0}),
          main=hit.filter(function(p){return p.running||!p.helper}),idle=hit.filter(function(p){return !p.running&&p.helper});
      /* stopped helper worktrees fold away under one heading (a filter that matches them opens it) */
      var rows=main.slice();if(idle.length){rows.push({head:idle.length});if(showH||f)rows=rows.concat(idle)}
      rows.forEach(function(p){
        if(p.head){var hb=document.createElement('button');hb.type='button';hb.className='ctl-hhead';var open=showH||f;
          hb.textContent=(open?'\u25be':'\u25b8')+' Helpers ('+p.head+') \u00b7 worktree helpers, not running';
          hb.onclick=function(){showH=!showH;draw()};list.appendChild(hb);return}var b=document.createElement('button');b.type='button';b.className='ctl-proj'+(p.running?' up':'');
        var dot=document.createElement('i'),mo=mono(p.id),n=document.createElement('span'),st=document.createElement('small');dot.className='pic';dot.textContent=mo[0];dot.style.setProperty('--h',mo[1]);
          if(p.icon){(function(d,u){var im=new Image();im.onload=function(){d.textContent='';d.classList.add('has');d.style.backgroundImage='url("'+u+'")'};im.src=u})(dot,'/api/control/project-icon/'+encodeURIComponent(p.id)+'?v='+encodeURIComponent(p.icon))}n.appendChild(document.createTextNode(p.name||p.id));if(p.name)b.title=p.id;st.textContent=(p.name?p.id+' \u00b7 ':'')+(p.helper?'helper \u00b7 ':'')+(p.running?'running':p.ended?'ended \u00b7 resumes it':'not running \u00b7 starts it');
        n.appendChild(st);b.appendChild(dot);b.appendChild(n);
        var pm=document.createElement('div'),ct=document.createElement('div'),cg=document.createElement('div'),cs=document.createElement('div'),ca=document.createElement('div');pm.className='pm';[ct,cg,cs,ca].forEach(function(c){c.className='pc';pm.appendChild(c)});cs.classList.add('dt');ca.classList.add('dt');
        /* which projects use the project template (the owner, 16 Nov): green ◆ template, amber when its checks fail, grey when not on it */
        var tp=p.template||{};if(tp.state){var tg=document.createElement('em');tg.className='tpl '+tp.state;
          var tmk='<svg class="tm'+(tp.state==='off'?'':' on')+(tp.state==='gaps'?' gap':'')+'" viewBox="0 0 12 12" aria-hidden="true"><path d="M6 .75L11.25 6 6 11.25.75 6z" fill="currentColor" fill-opacity="'+(tp.state==='off'?'.16':'1')+'" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/></svg>';
          tg.innerHTML=tmk+(tp.state==='self'?'the template':tp.state==='off'?'no template':'template'+(tp.state==='gaps'?' \u00b7 '+tp.gaps+' gap'+(tp.gaps===1?'':'s'):''));
          tg.title=tp.state==='self'?'The Claude Control project template: new projects are made from it, old ones migrated to it':tp.state==='off'?'Set up before the project template; not migrated to it yet':'Uses the project template v'+tp.version+(tp.profile?' ('+tp.profile+' profile)':'')+(tp.state==='gaps'?'; baseline-check finds '+tp.gaps+' gap'+(tp.gaps===1?'':'s'):tp.checked?'; every baseline check passes':'');
          ct.appendChild(tg)}
        /* GitHub status: lock = private, globe = public; neutral for local only / not a repo / visibility unknown */
        var gh=p.github||{};if(gh.state){var gg=document.createElement('em');gg.className='tpl gh '+gh.state;
          var LK='<svg class="gi" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 10.5h12v9.5H6zM8.5 10.5V8a3.5 3.5 0 0 1 7 0v2.5"/></svg>',
              GL='<svg class="gi" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18"/></svg>',
              slug=gh.owner?gh.owner+'/'+gh.repo:'';
          var GT={private:[LK,'private','GitHub repository '+slug+' is private'],public:[GL,'public','GitHub repository '+slug+' is public'],
            github:['','GitHub','Has a GitHub remote ('+slug+'); visibility not known'],local:['','local only','A git repository with no remote'],
            remote:['','remote','Has a git remote that is not on GitHub'],none:['','not a repo','Not a git repository']}[gh.state];
          if(GT){gg.innerHTML=GT[0]+GT[1];gg.title=GT[2];cg.appendChild(gg)}}
        function dcell(c,lb,t){if(!t)return;var tm=document.createElement('time');tm.dateTime=new Date(t*1000).toISOString();tm.title=lb+' '+whenFull(t);
          var l=document.createElement('b');l.className='lb';l.textContent=lb+' ';tm.appendChild(l);tm.appendChild(document.createTextNode(ago(t)));c.appendChild(tm)}
        dcell(cs,'Started',p.started);dcell(ca,'Active',p.active);b.appendChild(pm);
        /* "running" means Claude runs in its tmux session; an ended one (tmux and shell left after /exit) is resumed */
        b.onclick=function(){if(p.running){shut();term(p.id);return}st.textContent=p.ended?'resuming\u2026':'starting\u2026';b.disabled=true;
          api('/api/control/ensure',{session:p.id}).then(function(j){if(j.ok){shut();term(p.id,null,{ensured:true})}else{b.disabled=false;st.textContent='failed';toast('Failed: '+j.error)}})};
        list.appendChild(b)});
      cnt.textContent=hit.length+(hit.length===1?' session':' sessions')+(f?' match':'')+' \u00b7 '+hit.filter(function(p){return p.running}).length+' running';
      if(!list.children.length)list.textContent='No match'}
    q.addEventListener('input',draw);
    api('/api/control/projects',{}).then(function(j){if(!j.ok){list.textContent='Failed: '+(j.error||'');return}
      all=j.projects;sortAll();sortUI();draw()})}
  function header(){
    var h=document.getElementById('slot-header'); if(!h||h.dataset.ctl)return; h.dataset.ctl='1';
    h.innerHTML='<span class="ctl-row"><button class="ctl-btn" id="ctl-adhoc" title="Open any project\u2019s session (starts it if it is not running)">'+OPENF+'<span class="ctl-lbl">Open</span></button><button class="ctl-btn primary" id="ctl-new" title="New project">'+SESS+'<span class="ctl-lbl"> New project</span></button></span>';
    document.getElementById('ctl-new').onclick=newProject;
    document.getElementById('ctl-adhoc').onclick=openPicker;
  }
  fetch('/api/control/whoami').then(function(r){return r.json()}).then(function(j){
    if(!j.allowed)return; me=j.login; header(); restore();
    /* what the palette, the "needs you" bar and focus mode (board_next.py) may ask of the controls */
    window.boardControl={openPicker:function(){openPicker()},newProject:function(){newProject()},term:function(s){term(s)},flow:function(s){flowTap(s)},termAt:function(s,t){return termAt(s,t)},prompt:sendPrompt,speak:function(s,auto){VOX.speak(s,auto)},stop:function(q){VOX.stop(q)},playing:function(s){return VOX.playing(s)},
      listen:listen,wake:function(){VOX.actx()},pref:VOX.pref,setPref:VOX.setPref,names:VOX.names,order:VOX.order,
      voxOff:function(s){VOX.setPref('autoprev-'+s,VOX.auto(s)?'1':'0');VOX.setPref('auto-'+s,'0');VOX.mark(s);VOX.stop(true);
        Object.keys(panels).forEach(function(k){if(panels[k].__stopRec)panels[k].__stopRec()});  /* Conversation owns the microphone now */
        if(LIS)listen(null,true)},
      /* Conversation ended: hand the reader back as it was before */
      voxBack:function(s){if(VOX.pref('autoprev-'+s,'0')==='1'){VOX.setPref('autoprev-'+s,'0');VOX.setPref('auto-'+s,'1');VOX.actx();VOX.arm(s)}VOX.mark(s)},recording:function(on){VOX.recording(on)},reply:function(s){return api('/api/control/speak',{session:s,peek:true,text:true})}};
    try{document.dispatchEvent(new CustomEvent('board:control-ready'))}catch(x){}
    document.querySelectorAll('.slot[data-slot=session-actions]').forEach(fill);
    document.addEventListener('board:session-card',function(e){fill(e.detail.slot)});
    /* a session End confirmed closed: its panel would only show the shell left behind, and fronting that panel later
       skips the resume. Close it, so the next Terminal opens a new panel, which resumes Claude first (18 Nov). */
    document.addEventListener('board:session-ended',function(e){var t=e.detail&&e.detail.session;if(t&&panels[t])close(t)});
  }).catch(function(){});
})();
</script>
"""
CONTROL_JS = (CONTROL_JS.replace("__FONT_CSS_JS__", board_store.script_json(FONT_CSS)).replace("__BOARD_FONT_JS__", board_store.script_json(BOARD_FONT))
              .replace("__FONT_CSS__", FONT_CSS))
# 0.56.0: the one upload client (Files' resumable protocol), shared by Files and the board's attachments; first, so the
# controls can make their engine
with open(os.path.join(os.path.dirname(os.path.realpath(__file__)), "board_upload_client.js"), encoding="utf-8") as _f:
    UPLOAD_CLIENT_JS = "<script>\n" + _f.read() + "</script>\n"
CONTROL_JS = UPLOAD_CLIENT_JS + CONTROL_JS
CONTROL_JS = board_icons.apply(CONTROL_JS)

import board_end  # noqa: E402  End session (0.29.0): its sheets and row menu follow the controls, for the owner only
CONTROL_JS += board_end.END_JS
import board_flow  # noqa: E402  CC Conversation Flow (17 Nov): the hands-free loop, for the owner only
CONTROL_JS += board_flow.FLOW_JS
import board_notes  # noqa: E402  Session notes (0.33.0): the owner's own line on each session, for the owner only
CONTROL_JS += board_notes.NOTES_JS
import board_names  # noqa: E402  Session display names (0.99.0): the owner's rename, else the tmux session name
CONTROL_JS += board_names.NAMES_JS
import board_chat  # noqa: E402  (0.42.0: the Conversation view as a chat)
CONTROL_JS += board_chat.CHAT_JS
import board_answer  # noqa: E402  (0.44.0: answer an open question from "Shared with you")
CONTROL_JS += board_answer.ANSWER_JS
import board_viewer  # noqa: E402  (0.52.0: the file viewer, shared with Files; the Conversation view opens pictures in it)
CONTROL_JS += "<style>" + board_viewer.VIEWER_CSS + "</style>" + board_viewer.VIEWER_JS
CONTROL_JS += board_answer.NEEDS_JS  # (0.52.0: the Needs sheet, where open questions are answered)
