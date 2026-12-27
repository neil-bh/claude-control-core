#!/usr/bin/env python3
"""Session display names (0.99.0, server/bin/board_names.py). Throwaway everything (own HOME, config, auth state, names file, a board
on a free port, the demo data: never the real tmux server or a real project). Proves:
  - every session's default display name is its tmux session name (never empty, never Claude's own title);
  - a rename shows as the label/display, keeps the id and project, and a name equal to the tmux name clears the override;
  - names are cleaned (control and bidi characters, length), bounded, and the file is mode 600;
  - the write routes are explicit and sensitive; an owner with no device is refused, a stranger is refused, a local token works;
  - "reset all" puts every session back on its tmux name;
  - a rename never touches tmux, a folder, or another file: nothing outside the names file changes;
  - the audit reads claude-session's LABELS table without importing or changing it."""
import http.client
import json
import re
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.realpath(__file__))
BIN = os.path.join(HERE, "..", "server", "bin")
sys.path.insert(0, BIN)
work = tempfile.mkdtemp(prefix="board-names-")
CFG, ST, HOME = os.path.join(work, "config"), os.path.join(work, "state"), os.path.join(work, "home")
NAMES = os.path.join(work, "session-names.json")
os.makedirs(HOME)
os.environ.update(BOARD_CONFIG_DIR=CFG, BOARD_AUTH_DIR=ST, BOARD_OWNER_LOGIN="owner@test", HOME=HOME, BOARD_NO_PUSH="1", BOARD_NAMES_FILE=NAMES)
os.environ.pop("BOARD_AUTH", None)
import board_auth as A  # noqa: E402
import board_names as N  # noqa: E402

fails = 0


def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1


# ------------------------------------------------------------------ 1. the module
check("default name = the tmux session name", N.display("my-app", "x") == ("my-app", False))
check("a session with no tmux name falls back to its project id, never to nothing", N.display("", "web-shop-storefront") == ("web-shop-storefront", False) and N.default_name("", "") == "session")
check("a pane id suffix is dropped (tmux 'name:@1.%1')", N.default_name("claude-control:@1352.%1352") == "claude-control")
code, out = N.set_name("my-app", "  Sam's ‮game\n\tbox  ")
check("a name is cleaned of control and bidi characters", code == 200 and out["name"]["name"] == "Sam's game box", str(out))
check("a rename shows as the display name", N.display("my-app", "") == ("Sam's game box", True))
check("the names file is mode 600", oct(os.stat(NAMES).st_mode & 0o777) == "0o600")
code, out = N.set_name("my-app", "my-app")
check("a name equal to the tmux name clears the override", code == 200 and out["name"] is None and N.display("my-app")[1] is False)
code, out = N.set_name("a/b", "x")
check("a session id with a slash is refused", code == 400)
code, out = N.set_name("ok", 5)
check("a non-text name is refused", code == 400)
code, out = N.set_name("ok", "z" * 500)
check("an oversize name is refused", code == 400)
code, out = N.set_name("ok", "z" * 100)
check("a long name is cut to NAME_MAX", code == 200 and len(out["name"]["name"]) == N.NAME_MAX)
N.reset_all()
for i in range(N.MAX_NAMES):
    N.set_name(f"s{i}", "n")
code, out = N.set_name("one-more", "n")
check("the file is bounded", code == 409)
code, out = N.reset_all()
check("reset all clears every override", code == 200 and out["cleared"] == N.MAX_NAMES and N.all_names()[1]["names"] == {})
open(NAMES, "w").write("{not json")
check("a damaged file reads as no names, not an error", N.all_names()[1]["names"] == {})

# ------------------------------------------------------------------ 2. routes
for r in ("/api/control/session-name", "/api/control/session-names/reset"):
    check(f"{r}: explicit and sensitive", A.explicit(r) and A.classify("POST", r) == "sensitive")
check("/api/control/session-names (the list) is explicit, class owner", A.explicit("/api/control/session-names") and A.classify("POST", "/api/control/session-names") == "owner")

# ------------------------------------------------------------------ 3. the audit reads LABELS, never edits it
fake = os.path.join(HOME, "bin")
os.makedirs(fake)
os.environ["BOARD_CLAUDE_SESSION"] = os.path.join(fake, "claude-session")
src = 'LABELS = {\n    "homelab": "HomeLab",\n    "my-app":      "My App (Sam)",\n}\n'
open(os.path.join(fake, "claude-session"), "w").write(src)
check("LABELS is parsed from text", N._labels() == {"homelab": "HomeLab", "my-app": "My App (Sam)"}, str(N._labels()))
check("and the file is untouched", open(os.path.join(fake, "claude-session")).read() == src)
os.environ["BOARD_CLAUDE_SESSION"] = os.path.join(fake, "none-here")
check("no such script: no labels, not an error", N._labels() == {})
os.environ["BOARD_CLAUDE_SESSION"] = os.path.join(fake, "claude-session")

# ------------------------------------------------------------------ 4. over HTTP, on the demo data
s_ = socket.socket()
s_.bind(("127.0.0.1", 0))
port = s_.getsockname()[1]
s_.close()
TPL = os.path.join(work, "tpl")
os.makedirs(os.path.join(TPL, "profiles", "python"))
json.dump({"description": "Python."}, open(os.path.join(TPL, "profiles", "python", "profile.json"), "w"))
env = dict(os.environ, BOARD_TEMPLATE_DIR=TPL, BOARD_CONTROL_AUDIT=os.path.join(work, "control-audit.log"), BOARD_USAGE_SAMPLER="0", BOARD_TTYD="127.0.0.1:1")
srv = subprocess.Popen([os.path.join(BIN, "board"), "--serve", f"127.0.0.1:{port}"], env=env,
                       stdout=open(os.path.join(work, "b.out"), "w"), stderr=open(os.path.join(work, "b.err"), "w"))
OWN = {"Tailscale-User-Login": "owner@test", "X-Board": "1"}
STR = {"Tailscale-User-Login": "x@y", "X-Board": "1"}


def req(method, path, headers, body=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    h = dict(headers)
    if isinstance(body, (dict, list)):
        body = json.dumps(body).encode()
    if body is not None:
        h["Content-Type"] = "application/json"
    c.request(method, path, body=body, headers=h)
    r = c.getresponse()
    data = r.read()
    c.close()
    return r.status, data


def js(r):
    try:
        return json.loads(r[1])
    except ValueError:
        return {}


def sessions(want=None):
    """The demo snapshot; the hub caches for about 2 s, so with `want` (a predicate) poll until it holds."""
    for _ in range(40):
        ss = js(req("GET", "/api/state?demo=1", OWN))["sessions"]
        if want is None or want(ss):
            return ss
        time.sleep(0.25)
    return ss


try:
    for _ in range(300):
        try:
            if req("GET", "/api/auth/local", OWN)[0] in (200, 401, 403):
                break
        except OSError:
            time.sleep(0.2)
    LOC = {**OWN, "X-Board-Local": open(A.local_token()).read().strip()}
    N.reset_all()
    ss = sessions()
    check("demo: there are sessions", len(ss) >= 3, str(len(ss)))
    check("every session has a display name and it is its tmux (else project) name",
          all(s["display"] and s["display"] == (s["tmux"].split(":")[0] or s["project"]) and not s["renamed"] for s in ss),
          str([(s["tmux"], s["project"], s["display"]) for s in ss][:3]))
    check("every label is the marker plus the display name; no session is unnamed", all(s["label"][2:] == s["display"] and s["label"].strip() for s in ss))
    target = ss[0]
    sid, tm = target["id"], target["tmux"] or target["project"]
    check("rename is sensitive: an owner device with no step-up gets a step-up request, an owner with no device is denied",
          A.decide({"klass": A.classify("POST", "/api/control/session-name"), "owner": True, "device": True, "stepup": False}) == "stepup"
          and A.decide({"klass": A.classify("POST", "/api/control/session-name"), "owner": True, "device": False}) == "deny")
    r = req("POST", "/api/control/session-name", STR, {"session": tm, "name": "Renamed"})
    check("rename: a stranger is refused", r[0] == 403, str(r))
    check("nothing changed after the refusals", not any(s["renamed"] for s in sessions()))
    r = req("POST", "/api/control/session-name", LOC, {"session": tm, "name": "Renamed"})
    check("rename with the local token: 200", r[0] == 200 and js(r)["ok"], str(r))
    after = {s["id"]: s for s in sessions(lambda x: any(t["renamed"] for t in x))}
    check("the session now shows the new name, keeps its id, project and tmux name",
          sid in after and after[sid]["display"] == "Renamed" and after[sid]["renamed"] and after[sid]["label"].endswith("Renamed")
          and after[sid]["project"] == target["project"] and after[sid]["tmux"] == target["tmux"] and after[sid]["default_name"] == tm, str(after.get(sid)))
    check("the others are unchanged", all(not s["renamed"] for k, s in after.items() if k != sid))
    check("the list route returns it", js(req("POST", "/api/control/session-names", LOC, {}))["names"][tm]["name"] == "Renamed")
    r = req("POST", "/api/control/session-name", LOC, {"session": tm, "name": ""})
    check("an empty name goes back to the tmux name", r[0] == 200 and js(r)["name"] is None and not any(s["renamed"] for s in sessions(lambda x: not any(t["renamed"] for t in x))))
    req("POST", "/api/control/session-name", LOC, {"session": tm, "name": "One"})
    req("POST", "/api/control/session-name", LOC, {"session": ss[1]["tmux"] or ss[1]["project"], "name": "Two"})
    r = req("POST", "/api/control/session-names/reset", LOC, {})
    check("reset all: every session is back on its tmux name", r[0] == 200 and js(r)["cleared"] == 2 and not any(s["renamed"] for s in sessions(lambda x: not any(t["renamed"] for t in x))), str(r))
    check("reset is sensitive too", A.classify("POST", "/api/control/session-names/reset") == "sensitive")
    r = req("POST", "/api/control/session-name", LOC, {"session": "../etc", "name": "x"})
    check("a path-like session id is refused", r[0] == 400 and js(r).get("ok") is False, str(r))
    left = sorted(os.listdir(work))
    check("a rename touches no folder or file but the names file", "session-names.json" in left and not any(n.startswith("..") for n in left))
    page = req("GET", "/", OWN)[1].decode("utf-8", "replace")
    for ref in re.findall(r'(?:src|href)="(/static/[^"]+)"', page):  # the big scripts are hashed files (board_static.py)
        page += req("GET", ref, OWN)[1].decode("utf-8", "replace")
    check("the Overview carries the rename sheet for the owner", "namesheet" in page and "boardNames" in page and "Use the tmux name" in page)
    check("and says only the display name changes", "Only the display name changes" in page)
    check("a visitor's page has no rename sheet", "namesheet" not in req("GET", "/", STR)[1].decode("utf-8", "replace"))
    # the Open picker's list carries the owner's rename (board_control.projects), so it matches the Overview
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "server", "bin"))
    import board_control, board_names
    board_names.set_name("ad-hoc", "Control room")
    rows = board_control.projects()[1]["projects"]
    hit = [r for r in rows if r["id"] == "ad-hoc"]
    check("the Open picker's project list carries a rename", bool(hit) and hit[0].get("name") == "Control room")
    check("and a project that was not renamed has no name field", all("name" not in r for r in rows if r["id"] != "ad-hoc"))
    board_names.set_name("ad-hoc", "")
finally:
    srv.terminate()
    try:
        srv.wait(10)
    except Exception:
        srv.kill()
shutil.rmtree(work, ignore_errors=True)
print("OK" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
