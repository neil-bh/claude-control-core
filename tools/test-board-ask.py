#!/usr/bin/env python3
"""Proves "Ask Claude Control" (server/bin/board_ask.py): the rules-based router, the confirm flow, and the fence.

  * the router, on Nell's three sentences and about forty variations: questions are answered from the board's own
    state (ETA from the progress line, else "no ETA recorded" with how long it has worked, never invented), requests are
    turned into a confirm card addressed to the right session, destructive ones become a question, a group name goes to
    the integrator, ambiguity and unknown projects ask, and nonsense says it could not tell
  * the router never sends: only a confirm_token from an earlier call does; tokens are single use, tied to who asked,
    and expire
  * through a real throwaway board (fake HOME, no tmux pane): a stranger and a missing X-Board are refused (403), a request
    is only a card until confirmed, a running session whose pane is gone fails with 404 and nothing is sent, a session that is
    not running gets a handoff note (HANDOFF_DIR in the temp folder; nothing is woken), demo mode sends nothing, the audit
    log never holds the text
Everything lives in a temporary folder; nothing real is read, sent or woken."""
import re
import json, os, shutil, socket, subprocess, sys, tempfile, time, urllib.error, urllib.request

HERE = os.path.dirname(os.path.realpath(__file__))
REPO = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(REPO, "server", "bin"))
tmp = tempfile.mkdtemp(prefix="ask-test-")
home = os.path.join(tmp, "home")
os.makedirs(os.path.join(home, ".claude", "sessions"))
os.environ.update(BOARD_OWNER_LOGIN="owner@test", BOARD_CONTROL_AUDIT=os.path.join(tmp, "audit.log"), HOME=home)
# the owner's project group, as board.json configures it (the server has no group names of its own)
_gcfg = tempfile.mkdtemp(prefix="groups-cfg-")
with open(os.path.join(_gcfg, "board.json"), "w") as _f:
    json.dump({"owner_name": "Nell", "groups": {"my-game": {"roles": ["integrator", "director", "visual", "tooling", "voicetest"], "default": "integrator"}}}, _f)
os.environ["BOARD_CONFIG_DIR"] = _gcfg
import board_ask as ba  # noqa: E402

fails = 0
def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1

NOW = 1_800_000_000.0
IDS = ("ad-hoc my-app claude-docs claude-control homelab remote-browser my-game--integrator my-game--director "
       "my-game--visual my-game--tooling my-game--a176 new-project-template web-shop-storefront project-improver").split()
def S(project, state, **kw):
    d = {"project": project, "tmux": project, "state": state, "since": NOW - 1500, "task": "Fix the tunnel retry", "live": True, "last": NOW}
    d.update(kw)
    return d
SNAP = {"sessions": [
    S("remote-browser", "working", turns={"n": 8, "median": 600}),
    S("homelab", "idle", since=NOW - 300, task="Draw the rack"),
    S("my-game--integrator", "working", since=NOW - 600, task="verify-fast"),
    S("my-game--director", "needs-input", since=NOW - 100, wait_what="Claude has a question: which track?"),
    S("my-app", "working", since=NOW - 100, task="daily reward", progress={"set": NOW - 60, "kind": "run", "eta": NOW + 420, "step": "2/4", "text": "dev all"}),
    S("claude-docs", "working", since=NOW - 900, task="rotate", progress={"set": NOW - 60, "kind": "run", "eta": NOW - 200, "step": "1/3", "text": "migrate"}),
    S("web-shop-storefront", "idle", since=NOW - 7200, task="old", progress={"set": NOW - 3000, "kind": "done", "eta": None, "step": "-", "text": "automation tidy"}),
    S("my-game--tooling", "idle", since=NOW - 120, task="audit", progress={"set": NOW - 600, "kind": "run", "eta": NOW + 900, "step": "3/5", "text": "audit sweep"}),
    S("new-project-template", "ended", since=NOW - 9000, live=False),
], "limits": {"fh_pct": 59, "fh_reset": NOW + 3400, "sd_pct": 43, "sd_reset": NOW + 4 * 86400, "record_age_sec": 2}}
REG = ba.Registry([{"id": i, "running": i not in ("homelab", "project-improver")} for i in IDS], SNAP)
def R(text, snap=SNAP, reg=REG, **kw):
    return ba.route(text, snap, reg, NOW, **kw)
def kind(text, **kw):
    return R(text, **kw)["kind"]

# ------------------------------------------------------------------ Nell's three sentences
r = R("can you commit all the uncommitted files in the my-game project")
check("sentence 1: a confirm card for my-game's integrator (the default role), never sent", r["kind"] == "confirm" and r["session"] == "my-game--integrator" and "plan" in r, str(r))
check("sentence 1: the commit request is worded as a request to follow the project's rules and report back",
      r["message"].startswith(ba.PREFIX + "commit all the uncommitted files") and "commit rules" in r["message"] and "report back" in r["message"], r["message"])
check("sentence 1: a card says where it goes and what will be sent", "my-game" in r["text"] and r["message"] in r["text"])
r = R("do you have an ETA for the remote-browser to finish its last task")
check("sentence 2: answered from the board (no ETA recorded, how long it has worked, what on)", r["kind"] == "answer" and "No ETA recorded" in r["text"] and "25 min" in r["text"] and "Fix the tunnel retry" in r["text"], r["text"])
check("sentence 2: gives its typical turn as a guide, not an ETA", "10 min" in r["text"] and "not an ETA" in r["text"])
check("sentence 2: names its evidence", "activity log" in r["evidence"])
r = R("in the homelab session/project can you create another random 3d model house")
check("sentence 3: a card to homelab", r["kind"] == "confirm" and r["session"] == "homelab", str(r))
check("sentence 3: the instruction, trimmed of the politeness and the project phrase", r["message"] == ba.PREFIX + "Create another random 3d model house.", r["message"])
check("sentence 3: homelab is idle and live, so it is typed into the session", r["mode"] == "prompt")

# ------------------------------------------------------------------ ETA and status answers
r = R("ETA for my-app?")
check("the session's own ETA is used, with the step and when it was set", r["kind"] == "answer" and "ETA" in r["text"] and "in 7 min" in r["text"] and "2/4" in r["text"] and "progress line" in r["evidence"], r["text"])
r = R("when will claude-docs finish")
check("an ETA in the past says so and does not invent a new one", "ago" in r["text"] and "still working" in r["text"], r["text"])
r = R("when will my-game director finish")
check("a session waiting on Nell has no ETA and says what it waits on", "waiting on you" in r["text"] and "no eta" in r["text"].lower() and "which track" in r["text"], r["text"])
r = R("what is web-shop-storefront doing")
check("an idle session says it is idle and what it last finished", "idle" in r["text"] and "old" in r["text"], r["text"])
r = R("ETA for web-shop-storefront")
check("a finished progress line is reported as finished, not as an ETA", "marked" in r["text"] and "done" in r["text"] and "automation tidy" in r["text"], r["text"])
r = R("what is remote browser doing")
check("status: working, for how long, on what, no ETA", "working 25 min" in r["text"] and "No ETA recorded" in r["text"] and r["session"] == "remote-browser", r["text"])
check("status by a near spelling (remotebrowser)", R("whats remotebrowser up to")["session"] == "remote-browser")
check("status by a distinctive word (my-app)", R("how is my-app getting on")["session"] == "my-app")
r = R("ETA for my-game tooling")
check("an idle session with an open progress line reports its step and ETA", "step 3/5" in r["text"] and "ETA" in r["text"] and "nothing is running" not in r["text"], r["text"])
check("a session that is not on the board has no ETA to read", "no live session" in R("ETA for project-improver")["text"] and "no eta" in R("ETA for project-improver")["text"].lower())
r = R("what is my-game doing")
check("a group name in a question answers for its integrator", r["session"] == "my-game--integrator" and "verify-fast" in r["text"], r["text"])
check("which sessions need me lists the blocked one", "director" in R("which sessions need me")["text"] and R("which sessions need me")["text"].startswith("1 waiting"))
check("what is blocked", "which track" in R("what is blocked?")["text"])
check("nothing waiting says so", "Nothing is waiting" in R("which sessions need me", {"sessions": [S("homelab", "idle")], "limits": {}})["text"])
r = R("how much usage is left")
check("usage: both windows from the reading, with the reset", "41% left" in r["text"] and "57% left" in r["text"] and "resets" in r["text"], r["text"])
check("usage without a reading says so", "no usage reading" in R("how much usage is left", {"sessions": []})["text"])
check("everyone: counts and one line each", "4 working" in R("what is everyone doing")["text"] and "waiting on you" in R("what is everyone doing")["text"], R("what is everyone doing")["text"])
check("idle list", R("which sessions are idle")["text"].startswith("3 idle"), R("which sessions are idle")["text"])
check("help", R("help")["kind"] == "answer" and "commit" in R("help")["text"].lower())
ba_st, ba_o = ba.process({"text": "which sessions need me"}, "owner@test", SNAP, REG, NOW)
check("every reply carries a short car-safe line to speak", ba_o["speak"] and len(ba_o["speak"]) < 170 and "\n" not in ba_o["speak"], str(ba_o.get("speak")))

# ------------------------------------------------------------------ requests
cases = [
    ("tell homelab to run the tests", "homelab", "Run the tests."),
    ("tell the remote-browser session to restart the tunnel", "remote-browser", "Restart the tunnel."),
    ("ask my-app to add a lobby track", "my-app", "Add a lobby track."),
    ("homelab: add a roof to the house", "homelab", "Add a roof to the house."),
    ("please build a snowman in homelab", "homelab", "Build a snowman."),
    ("in remote-browser write the README section on setup", "remote-browser", "Write the README section on setup."),
    ("could you generate three more house models in the homelab project", "homelab", "Generate three more house models."),
    ("in homelb create a pool", "homelab", "Create a pool."),
    ("my game director run verify-fast", "my-game--director", "Run verify-fast."),
    ("in my-game visual render a sphere", "my-game--visual", "Render a sphere."),
    ("I want you to fix the build in my-app", "my-app", "Fix the build."),
    ("go ahead and update the changelog in claude-control", "claude-control", "Update the changelog."),
]
for text, sid, want in cases:
    r = R(text)
    check(f"request: {text!r} -> {sid}", r["kind"] == "confirm" and r["session"] == sid and r["message"] == ba.PREFIX + want, f"{r.get('session')} / {r.get('message') or r.get('text')}")
r = R("let remote-browser know that the tunnel is back")
check("let X know -> an FYI, not an order", r["kind"] == "confirm" and r["message"] == ba.PREFIX + "FYI, the tunnel is back.", r.get("message"))
r = R("ask my-app whether the build passes")
check("ask X whether -> a question to tell Nell", "please let me know whether the build passes" in r["message"], r.get("message"))
r = R("commit everything in my-game director")
check("commit variants all get the commit wording", "commit rules" in r["message"] and r["session"] == "my-game--director")
check("a project that is not running is queued, a running one typed in", R("tell remote-browser to rest")["mode"] == "prompt" and
      ba.route("tell project-improver to rest", SNAP, REG, NOW)["mode"] == "queue")
check("a session stopped on a prompt gets a handoff note, never typed into its dialog", R("tell my-game director to run tests")["mode"] == "queue")
for text in ("delete the old branches in homelab", "force push my-game", "please remove the build folder in remote-browser", "rm -rf homelab",
             "git reset --hard in my-app", "drop the table in homelab", "wipe everything in remote-browser", "kill the server in homelab"):
    r = R(text)
    check(f"destructive: {text!r} is a stronger card and a question", r["kind"] == "confirm" and r["strong"] and "question, not an order" in r["message"], str(r.get("message") or r.get("text")))
check("a normal request is not strong", not R("tell homelab to run the tests")["strong"])

# ------------------------------------------------------------------ ambiguity, unknown, nonsense
r = R("run the tests in claude")
check("two projects share a word: asks which", r["kind"] == "clarify" and len(r["options"]) == 2 and {o["project"] for o in r["options"]} == {"claude-docs", "claude-control"}, str(r))
ids2 = ["my-game--integrator", "my-game--director"]
reg2 = ba.Registry([{"id": i, "running": True} for i in ids2 + ["homelab"]], {"sessions": []})
reg3 = ba.Registry([{"id": i, "running": True} for i in ["my-game--director", "my-game--visual", "homelab"]], {"sessions": []})
r = ba.route("commit everything in my-game", {"sessions": []}, reg3, NOW)
check("a group with no integrator asks which role", r["kind"] == "clarify" and {o["project"] for o in r["options"]} == {"my-game--director", "my-game--visual"}, str(r))
r = R("commit everything in my-game", project="my-game--visual")
check("a clarify tap (project given) goes to that one", r["kind"] == "confirm" and r["session"] == "my-game--visual")
check("a project given must be one the board knows", R("commit it", project="rm -rf /")["kind"] == "clarify")
r = R("create a house")
check("a request with no project asks, suggesting running sessions", r["kind"] == "clarify" and r["options"], str(r))
r = R("tell zebra-farm to run the tests")
check("an unknown project name is never invented as a target", r["kind"] == "clarify" or r.get("session") in IDS, str(r.get("session")))
for t in ("hello", "make coffee for everyone", "what is the meaning of life", "asdf qwer", "git status", "thanks", "ok"):
    check(f"never sent: {t!r}", kind(t) in ("clarify", "answer") and "plan" not in R(t) and kind(t) != "confirm", str(R(t).get("text"))[:80])
check("empty and over-long are errors", kind("") == "error" and kind("x" * 700) == "error")
r = R("homelab")
check("a bare project name asks what to do, sends nothing", r["kind"] == "clarify" and "plan" not in r)
check("a request mentioning a project but no verb asks", kind("the homelab house looks nice") == "clarify")

# ------------------------------------------------------------------ review fixes: addressee, destructive wording, unknown projects
r = R("Claude Control, commit the files in homelab")
check("addressing the assistant by name is not a mention of claude-control", r["kind"] == "confirm" and r["session"] == "homelab", str(r.get("session") or r.get("text")))
r = R("hey claude control can you run the tests in homelab")
check("polite address plus name", r["kind"] == "confirm" and r["session"] == "homelab" and r["message"] == ba.PREFIX + "Run the tests.", str(r.get("message") or r.get("text")))
r = R("Claude Control what is homelab doing")
check("address without punctuation: the question is about homelab", r["kind"] == "answer" and r.get("session") == "homelab", str(r))
r = R("in claude-control run the tests")
check("a request that really targets claude-control still works", r["kind"] == "confirm" and r["session"] == "claude-control", str(r))
r = R("claude control, run the tests in claude-control")
check("address and target both named", r["kind"] == "confirm" and r["session"] == "claude-control", str(r))
destructive = ["tell homelab to run git clean -fdx", "tell homelab to run git clean -fd", "git clean -f in homelab", "push -f in homelab", "git push --force in homelab",
               "git push origin main -f in homelab", "force-push homelab", "run git push --force-with-lease in homelab", "git checkout -- . in homelab",
               "git checkout . in homelab", "git reset --hard HEAD~3 in homelab", "git reset HEAD~1 --hard in homelab", "delete the db in homelab",
               "drop table users in homelab", "rm -rf build in homelab", "git branch -D old in homelab", "git stash clear in homelab",
               "let homelab know that you should delete the db", "tell homelab that we need to rm -rf the cache", "tell homelab that you can git clean -fdx",
               "ask homelab: delete the db", "ask homelab to delete the db", "tell homelab to force push", "ask homelab whether to push -f",
               "let homelab know that git reset --hard is fine", "in homelab reset the repo to origin", "git reset to main in homelab",
               "force the push in homelab", "discard the changes in homelab", "clear the cache in homelab", "uninstall the package in homelab",
               "shut down the server in homelab", "throw away the branch in homelab", "tell homelab to throw away the local changes", "git restore . in homelab", "tell homelab to wipe the volume"]
for t in destructive:
    r = R(t)
    check(f"destructive on every path: {t!r}", r["kind"] == "confirm" and r["strong"], str(r.get("message") or r.get("text")))
fyi = R("tell homelab that we need to delete the db")
check("a destructive FYI is not worded as an order", "not an order" in fyi["message"] and "delete the db" in fyi["message"])
st, out = ba.process({"text": "tell homelab to run the tests"}, "owner@test", SNAP, REG, NOW)
st, ed = ba.process({"confirm_token": out["confirm_token"], "message": "git reset --hard origin/main"}, "owner@test", SNAP, REG, NOW)
check("Edit-then-Send re-checks danger: a destructive edit is not sent, it comes back as a strong question card",
      ed.get("kind") == "confirm" and ed["strong"] and "question, not an order" in ed["message"] and ed.get("confirm_token"), str(ed))
benign = ["tell homelab that the build is clean", "let homelab know that the tests pass", "tell homelab to run git status", "tell homelab to push the branch",
          "push to origin in homelab", "git push -u origin main in homelab", "git push --follow-tags in homelab", "tell homelab that the cache was deleted",
          "tell homelab to commit the changes", "tell homelab to run git clean --dry-run", "git checkout main in homelab", "git checkout -b new in homelab",
          "tell homelab to clean up the notes", "ask homelab: what is the plan", "ask homelab to run the formatter", "tell homelab that the form is ready"]
for t in benign:
    r = R(t)
    check(f"not strong: {t!r}", r["kind"] == "confirm" and not r["strong"], str(r.get("message") or r.get("text")))
# a clarify choice drops the words typed for the project
r = R("tell claude to run the tests", project="claude-control")
check("clarify choice strips the project words from the message", r["kind"] == "confirm" and r["session"] == "claude-control" and r["message"] == ba.PREFIX + "Run the tests.", r.get("message"))
r = R("in the claude project run the tests", project="claude-docs")
check("clarify choice strips 'in the claude project'", r["kind"] == "confirm" and r["message"] == ba.PREFIX + "Run the tests.", r.get("message"))
# unknown project: never unrelated running sessions
SNAP_NR = {"sessions": [x for x in SNAP["sessions"] if x["project"] != "remote-browser"]}
REG_NR = ba.Registry([{"id": i, "running": i not in ("homelab", "project-improver")} for i in IDS if i != "remote-browser"], SNAP_NR)
for t in ("tell remote-browser to run the tests", "in remote-browser run the tests", "run the tests in the remote-browser session", "remote-browser: run the tests"):
    r = ba.route(t, SNAP_NR, REG_NR, NOW)
    check(f"unknown project says so: {t!r}", r["kind"] == "clarify" and "don't know a project called remote-browser" in r["text"] and "plan" not in r, str(r))
    check(f"  and offers no unrelated sessions: {t!r}", not r.get("options") or all("remote" in o["project"] for o in r["options"]), str(r.get("options")))
r = ba.route("tell zebra-farm to run the tests", SNAP_NR, REG_NR, NOW)
check("a nonsense project name gets no options at all", r["kind"] == "clarify" and "zebra-farm" in r["text"] and not r.get("options"), str(r))
r = ba.route("tell homelb to run the tests", SNAP_NR, REG_NR, NOW)
check("a near spelling still resolves", r["kind"] == "confirm" and r["session"] == "homelab", str(r))
r = ba.route("in remotebrowzer run the tests", SNAP_NR, REG_NR, NOW)
check("an unknown name far from everything offers nothing", not r.get("options"), str(r))
r = R("tell project-improver to rest")
check("a known project that is not running is relayed by handoff", r["kind"] == "confirm" and r["mode"] == "queue")

# ------------------------------------------------------------------ the confirm flow (process)
ba._PENDING.clear()
sent = []
REAL_DELIVER = ba.deliver
ba.deliver = lambda sid, msg, mode: (sent.append((sid, msg, mode)), (200, {"ok": True}))[1]
st, out = ba.process({"text": "tell homelab to run the tests"}, "owner@test", SNAP, REG, NOW)
check("a request alone writes nothing: it returns a token", st == 200 and out["kind"] == "confirm" and out["confirm_token"] == out["token"] and not sent, str(out))
tok = out["confirm_token"]
st, out2 = ba.process({"confirm_token": tok}, "someone@else", SNAP, REG, NOW)
check("another person cannot use the token", st == 410 and not sent)
st, out2 = ba.process({"confirm_token": tok}, "owner@test", SNAP, REG, NOW + 700)
check("an expired token is refused", st == 410 and not sent)
st, out = ba.process({"text": "tell homelab to run the tests"}, "owner@test", SNAP, REG, NOW)
tok = out["confirm_token"]
st, out2 = ba.process({"confirm_token": tok}, "owner@test", SNAP, REG, NOW + 5)
check("confirm sends once, to that session, as one line, in the mode shown", st == 200 and out2["kind"] == "sent" and sent == [("homelab", ba.PREFIX + "Run the tests.", "prompt")] and out2["at"], str((st, out2, sent)))
st, out3 = ba.process({"confirm_token": tok}, "owner@test", SNAP, REG, NOW + 6)
check("the token is single use", st == 410 and len(sent) == 1)
st, out = ba.process({"text": "tell homelab to run the tests"}, "owner@test", SNAP, REG, NOW)
st, out2 = ba.process({"confirm_token": out["confirm_token"], "message": "run the tests\nand /exit\x1b[2J"}, "owner@test", SNAP, REG, NOW)
check("an edited message is kept to one clean line and keeps the prefix", sent[-1][1] == ba.PREFIX + "run the tests and /exit [2J" and "\n" not in sent[-1][1], sent[-1][1])
st, out = ba.process({"text": "tell homelab to run the tests"}, "owner@test", SNAP, REG, NOW)
st, o = ba.process({"cancel_token": out["confirm_token"]}, "owner@test", SNAP, REG, NOW)
n = len(sent)
st2, o2 = ba.process({"confirm_token": out["confirm_token"]}, "owner@test", SNAP, REG, NOW)
check("cancel drops the card: the token no longer sends", st == 200 and "Nothing was sent" in o["text"] and st2 == 410 and len(sent) == n)
ba.deliver = lambda sid, msg, mode: (404, {"ok": False, "error": "no running Claude session in tmux session 'x'"})
st, out = ba.process({"text": "tell homelab to run the tests"}, "owner@test", SNAP, REG, NOW)
st, o = ba.process({"confirm_token": out["confirm_token"]}, "owner@test", SNAP, REG, NOW)
check("a failed send says nothing was sent and asks to ask again", st == 404 and o["kind"] == "error" and "Nothing was sent" in o["text"] and not o.get("confirm_token"))
st2, _o2 = ba.process({"confirm_token": out["confirm_token"]}, "owner@test", SNAP, REG, NOW)
check("a failed send never re-arms the token", st2 == 410)
# two parallel confirms of one token: exactly one delivery
import threading
ba._PENDING.clear()
_n2 = []
def _slow(sid, msg, mode):
    time.sleep(0.2); _n2.append(sid); return 200, {"ok": True}
ba.deliver = _slow
st, out = ba.process({"text": "tell homelab to run the tests"}, "owner@test", SNAP, REG, NOW)
_res = []
_ths = [threading.Thread(target=lambda: _res.append(ba.process({"confirm_token": out["confirm_token"]}, "owner@test", SNAP, REG, NOW + 1)[0])) for _ in range(2)]
[t.start() for t in _ths]; [t.join() for t in _ths]
check("two simultaneous confirms deliver exactly once", len(_n2) == 1 and sorted(_res) == [200, 410], str((_n2, _res)))
ba.deliver = REAL_DELIVER
check("a bad session name never reaches tmux", ba.deliver("a b; rm -rf /", "x", "prompt")[0] == 400 and ba.deliver("../x", "x", "queue")[0] == 400)

# ------------------------------------------------------------------ through a real throwaway board
projects = os.path.join(tmp, "projects")
for d in ("remote-browser", "homelab", "my-game--integrator"):
    os.makedirs(os.path.join(projects, d))
hand = os.path.join(tmp, "handoff")
port = socket.socket(); port.bind(("127.0.0.1", 0)); p = port.getsockname()[1]; port.close()
env = dict(os.environ, HOME=home, BOARD_OWNER_LOGIN="owner@test", BOARD_NO_PUSH="1", BOARD_USAGE_SAMPLER="0", CLAUDE_ACTIVITY_DIR=os.path.join(tmp, "act"),
           BOARD_CONTROL_AUDIT=os.path.join(tmp, "audit.log"), TMUX_TMPDIR=os.path.join(tmp, "tmux"), HANDOFF_DIR=hand, HANDOFF_NO_START="1", HANDOFF_NO_LIVE="1",
           PROJECTS_DIR=projects, BOARD_ASK_PROJECTS="remote-browser:running,homelab,my-game--integrator",
           BOARD_LIMITS_FILE=os.path.join(tmp, "limits.json"), PROGRESS_DIR=os.path.join(tmp, "progress"))
json.dump({"fh_pct": 12, "fh_reset": time.time() + 3000, "sd_pct": 30, "sd_reset": time.time() + 86400 * 3, "record_age_sec": 1, "verdict": "ok"}, open(env["BOARD_LIMITS_FILE"], "w"))
srv = subprocess.Popen([os.path.join(REPO, "server", "bin", "board"), "--serve", f"127.0.0.1:{p}"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
base = f"http://127.0.0.1:{p}"
def post(body, headers=None, raw=None):
    h = {"Content-Type": "application/json"}
    h.update(headers or {})
    req = urllib.request.Request(base + "/api/ask", data=raw if raw is not None else json.dumps(body).encode(), headers=h, method="POST")
    try:
        r = urllib.request.urlopen(req, timeout=60)
        return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read())
        except ValueError:
            return e.code, {}
OWN = {"Tailscale-User-Login": "owner@test", "X-Board": "1"}
try:
    for _ in range(60):
        try:
            urllib.request.urlopen(base + "/api/control/whoami", timeout=2)
            break
        except Exception:
            time.sleep(0.25)
    check("a stranger (no Tailscale login) is refused", post({"text": "help"}, {"X-Board": "1"})[0] == 403)
    check("another person's login is refused", post({"text": "help"}, {"X-Board": "1", "Tailscale-User-Login": "eve@test"})[0] == 403)
    check("the owner without X-Board is refused", post({"text": "help"}, {"Tailscale-User-Login": "owner@test"})[0] == 403)
    check("a cross-origin request is refused", post({"text": "help"}, dict(OWN, Origin="https://evil.example"))[0] == 403)
    check("bad JSON is a 400", post(None, OWN, raw=b"[1,2]")[0] == 400)
    st, j = post({"text": "how much usage is left"}, OWN)
    check("the owner is answered: usage from the limits file", st == 200 and j["kind"] == "answer" and "88% left" in j["text"] and j["ok"], str((st, j)))
    st, j = post({"text": "which sessions need me"}, OWN)
    check("a question on an empty board", st == 200 and j["kind"] == "answer")
    st, j = post({"text": "tell remote-browser to run the tests"}, OWN)
    check("a request over HTTP is only a card", st == 200 and j["kind"] == "confirm" and j["session"] == "remote-browser" and j["confirm_token"] and not os.path.exists(hand), str(j))
    tok = j["confirm_token"]
    st, j = post({"confirm_token": tok}, {"Tailscale-User-Login": "owner@test"})
    check("confirming without X-Board is refused and the token survives", st == 403 and post({"confirm_token": tok}, OWN)[0] == 404)
    st, j = post({"text": "tell remote-browser to run the tests"}, OWN)
    st, j = post({"confirm_token": j["confirm_token"]}, OWN)
    check("running session whose pane is gone: 404, nothing sent, honest text", st == 404 and j["kind"] == "error" and "Nothing was sent" in j["text"], str((st, j)))
    st, j = post({"text": "in homelab create another random 3d model house"}, OWN)
    st2, j2 = post({"confirm_token": j["confirm_token"]}, OWN)
    if shutil.which("handoff"):
        note = open(os.path.join(hand, "homelab.md")).read() if os.path.exists(os.path.join(hand, "homelab.md")) else ""
        check("a session not running gets a handoff note (queued, nothing woken)", st2 == 200 and j2["kind"] == "sent" and j2["mode"] == "queue" and ba.PREFIX + "Create another random 3d model house." in note, str((st2, j2, note[:200])))
    else:
        print("  skip handoff delivery: no `handoff` on PATH")
    st, j = post({"text": "tell remote-browser to run the tests", "demo": True}, OWN)
    st, j = post({"confirm_token": j["confirm_token"], "demo": True}, OWN)
    check("demo mode sends nothing", "Demo mode" in j.get("text", "") and not os.path.exists(os.path.join(hand, "remote-browser.md")), str(j))
    log = open(os.path.join(tmp, "audit.log")).read()
    check("the audit log records asks and sends, never the text", "ask-send" in log and "\task\t" in log and "3d model" not in log and "run the tests" not in log, log[-300:])
    # the page: owner gets the client, a visitor does not
    page = urllib.request.urlopen(urllib.request.Request(base + "/", headers={"Tailscale-User-Login": "owner@test"}), timeout=30).read().decode()
    for ref in re.findall(r'(?:src|href)="(/static/[^"]+)"', page):  # the big scripts are hashed files (board_static.py)
        page += urllib.request.urlopen(urllib.request.Request(base + ref, headers={"Tailscale-User-Login": "owner@test"}), timeout=30).read().decode()
    visitor = urllib.request.urlopen(base + "/", timeout=30).read().decode()
    check("the owner's page carries the Ask client; a visitor's does not", "board:ask-ready" in page and "board:ask-ready" not in visitor)
finally:
    srv.kill()
    shutil.rmtree(tmp, ignore_errors=True)
print("FAILED" if fails else "ok", fails)
sys.exit(1 if fails else 0)
