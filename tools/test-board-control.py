#!/usr/bin/env python3
"""Proves the board's write side refuses everyone except its owner, and that what it types is literal.
Each check must be able to say NO: a stranger, a missing header, a cross-site page and a bad name are all
refused, and a typed prompt arrives as one literal line (no shell expansion, no early Enter)."""
import json, os, re, socket, subprocess, sys, tempfile, time, urllib.request

HERE = os.path.dirname(os.path.realpath(__file__))
BIN = os.path.join(HERE, "..", "server", "bin")
sys.path.insert(0, BIN)
# the owner's project group, as board.json configures it (the server has no group names of its own)
_gcfg = tempfile.mkdtemp(prefix="groups-cfg-")
with open(os.path.join(_gcfg, "board.json"), "w") as _f:
    json.dump({"owner_name": "Nell", "groups": {"my-game": {"roles": ["integrator", "director", "visual", "tooling", "voicetest"], "default": "integrator"}}}, _f)
os.environ["BOARD_CONFIG_DIR"] = _gcfg
import board_control as bc  # noqa: E402

fails = 0
def check(name, cond):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name)
    fails += 0 if cond else 1

s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
# a throwaway template profiles folder: the New project sheet must follow what is on disk, not a list in code
TPL = tempfile.mkdtemp(prefix="bctl-tpl-")
for _n, _d in (("custom", "Anything else."), ("python", "Python (the default)."), ("game", "game."), ("zz-extra", "Added on disk only."), ("web", "Website.")):
    os.makedirs(os.path.join(TPL, "profiles", _n))
    json.dump({"description": _d}, open(os.path.join(TPL, "profiles", _n, "profile.json"), "w"))
_HOME = tempfile.mkdtemp(prefix="bctl-home-")  # a throwaway state dir: this board must never share the real one (it once ate real push receipts)
os.makedirs(os.path.join(_HOME, "projects", "new-project-template"))  # the "folder already exists" checks look under HOME/projects
env = dict(os.environ, HOME=_HOME, BOARD_NO_PUSH="1", BOARD_TEMPLATE_DIR=TPL, BOARD_OWNER_LOGIN="owner@test", BOARD_CONTROL_AUDIT=os.path.join(tempfile.gettempdir(), f"bctl-audit-{os.getpid()}.log"))
srv = subprocess.Popen([os.path.join(BIN, "board"), "--serve", f"127.0.0.1:{port}"], env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
base = f"http://127.0.0.1:{port}"

def req(path, headers=None, body=None):
    r = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(),
                               headers=headers or {}, method="GET" if body is None else "POST")
    try:
        with urllib.request.urlopen(r, timeout=60) as resp:  # a cold board takes ~18 s to build its first page
            return resp.status, resp.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()

try:
    for _ in range(50):
        try:
            req("/api/control/whoami"); break
        except OSError:
            time.sleep(0.2)
    OWN = {"Tailscale-User-Login": "owner@test", "X-Board": "1"}
    check("whoami without the Tailscale header: not allowed", '"allowed": false' in req("/api/control/whoami")[1])
    check("whoami as owner: allowed", '"allowed": true' in req("/api/control/whoami", OWN)[1])
    check("page without the header carries no controls", "ctl-toast" not in req("/")[1])
    own_page = req("/", OWN)[1]
    for ref in re.findall(r'(?:src|href)="(/static/[^"]+)"', own_page):  # the big scripts are hashed files (board_static.py)
        own_page += req(ref, OWN)[1]
    check("page for the owner carries controls", "ctl-toast" in own_page)
    check("stranger's POST refused (403)", req("/api/control/prompt", {"Tailscale-User-Login": "x@y", "X-Board": "1"}, {})[0] == 403)
    check("anonymous POST refused (403)", req("/api/control/prompt", {"X-Board": "1"}, {})[0] == 403)
    check("owner POST without X-Board refused (403)", req("/api/control/prompt", {"Tailscale-User-Login": "owner@test"}, {})[0] == 403)
    check("owner POST from another site refused (403)", req("/api/control/prompt", dict(OWN, Origin="https://evil.example"), {})[0] == 403)
    check("shell-ish session name refused (400)", req("/api/control/prompt", OWN, {"session": "a;rm -rf", "text": "x"})[0] == 400)
    check("session without Claude: 404, nothing typed", req("/api/control/prompt", OWN, {"session": "no-such-sess-zz", "text": "x"})[0] == 404)
    check("bad project id refused (400)", req("/api/control/new", OWN, {"id": "Bad Id", "profile": "python"})[0] == 400)
    _c, _b = req("/api/control/profiles", OWN, {})
    _names = [p["name"] for p in json.loads(_b).get("profiles", [])] if _c == 200 else []
    check("profiles: read from the template folder, python first, custom last, a new folder included", _names == ["python", "web", "game", "zz-extra", "custom"])
    check("profiles: each comes with its description", _c == 200 and json.loads(_b)["profiles"][3]["description"] == "Added on disk only.")
    check("profiles: a stranger gets none (403)", req("/api/control/profiles", {"Tailscale-User-Login": "x@y", "X-Board": "1"}, {})[0] == 403)
    check("a profile added on disk is accepted by New project (gets past the profile check to 409)", req("/api/control/new", OWN, {"id": "new-project-template", "profile": "zz-extra"})[0] == 409)
    check("unknown profile refused (400)", req("/api/control/new", OWN, {"id": "zz-test", "profile": "cobol"})[0] == 400)
    check("existing folder refused (409)", req("/api/control/new", OWN, {"id": "new-project-template", "profile": "python"})[0] == 409)
finally:
    srv.terminate(); srv.wait(5)

# Typing is literal and single-line, into a throwaway tmux session.
with tempfile.TemporaryDirectory() as d:
    out, name = os.path.join(d, "out"), f"bctl-test-{os.getpid()}"
    subprocess.run(["tmux", "new-session", "-d", "-s", name, f"cat > {out}"], check=True)
    try:
        time.sleep(0.4)
        pane = subprocess.run(["tmux", "list-panes", "-t", name, "-F", "#{pane_id}"], capture_output=True, text=True).stdout.strip()
        bc.claude_pane = lambda s: pane
        code, _ = bc.prompt(name, 'echo $(whoami); "q"\nline two')
        time.sleep(0.5)
    finally:
        subprocess.run(["tmux", "kill-session", "-t", name], capture_output=True)
    time.sleep(0.3)
    got = open(out).read() if os.path.exists(out) else ""
    check("prompt typed literally as one line + Enter", code == 200 and got == 'echo $(whoami); "q" line two\n')

# The Open picker says whether ad-hoc uses the project template, like any other project (it was skipped by name).
_meta, _run = bc.PROJECT_META, bc.subprocess.run
class _R: returncode, stdout, stderr = 0, "ad-hoc zz-plain my-game--zz-helper\n", ""
try:
    bc.subprocess.run = lambda *a, **k: _R()
    bc.tmux_sessions = lambda: set()
    bc.PROJECT_META = lambda pid: {"exists": True, "path": "/nonexistent/" + pid, "gaps_known": True, "gaps": [],
                                   "baseline": {"version": "9.9.9", "profile": "custom"} if pid == "ad-hoc" else None}
    rows = {r["id"]: r for r in bc.projects()[1]["projects"]}
finally:
    bc.PROJECT_META, bc.subprocess.run = _meta, _run
check("picker: ad-hoc on the template is marked on", rows["ad-hoc"].get("template", {}).get("state") == "on")
check("picker: a project without the marker is marked off", rows["zz-plain"].get("template", {}).get("state") == "off")
check("picker: a helper worktree carries no template mark", "template" not in rows["my-game--zz-helper"])

ta = os.path.join(BIN, "term-attach")
check("term-attach refuses a bad name", subprocess.run([ta, "a;b"], capture_output=True, env=dict(os.environ, TERM_ATTACH_NOWAIT="1")).returncode == 2)
check("term-attach refuses a missing session", subprocess.run([ta, "no-such-sess-zz"], capture_output=True, env=dict(os.environ, TERM_ATTACH_NOWAIT="1")).returncode == 1)
sys.exit(1 if fails else 0)
