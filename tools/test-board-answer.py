#!/usr/bin/env python3
"""Proves answering a question from "Shared with you" (board_answer.py, 0.44.0) only ever drives a dialog that is
showing THAT question, picks exactly what was chosen, and says "answered" only once the dialog has gone.

Nothing here touches tmux: `tmux` on PATH is tools/fake-dialog-tmux, a stub whose one pane draws Claude Code's
AskUserQuestion dialog (shape read from the Claude Code bundle) and reacts to the keys. Claude's registry is a temp
folder (CLAUDE_SESSIONS_DIR) whose one entry is a `sleep` standing in for Claude. The refusals must leave the stub's
key log empty: a refusal that typed first and refused after is no refusal."""
import json, os, subprocess, sys, tempfile, time

for k in ("TMUX", "TMUX_PANE"):
    os.environ.pop(k, None)
HERE = os.path.dirname(os.path.realpath(__file__))
BIN = os.path.join(HERE, "..", "server", "bin")
WORK = tempfile.mkdtemp(prefix="board-answer-")
STUB, REG = os.path.join(WORK, "stub"), os.path.join(WORK, "sessions")
os.makedirs(STUB); os.makedirs(REG)
os.symlink(os.path.join(HERE, "fake-dialog-tmux"), os.path.join(STUB, "tmux"))
STATE = os.path.join(WORK, "dialog.json")
os.environ.update(PATH=STUB + ":" + os.environ["PATH"], FAKE_DIALOG_STATE=STATE, CLAUDE_SESSIONS_DIR=REG,
                  BOARD_ANSWER_STEP="0.01", BOARD_ANSWER_SETTLE="1.0", BOARD_CONTROL_AUDIT=os.path.join(WORK, "audit.log"),
                  BOARD_OWNER_LOGIN="owner@test", BOARD_QUESTION_PINGS=os.path.join(WORK, "pings.json"), HOME=WORK)
os.environ.pop("BOARD_TMUX_SOCKET", None)
os.environ.pop("BOARD_NO_PUSH", None)
sys.path.insert(0, BIN)
import board_end as be  # noqa: E402
import board_answer as ba  # noqa: E402
import board_control as bc  # noqa: E402
import board_shares as bs  # noqa: E402

fails = 0
def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1

sleeper = subprocess.Popen(["sleep", "600"])
SID = "abcdef12-3456-7890-abcd-ef1234567890"
def registry(pid=None, stale=False):
    for f in os.listdir(REG):
        os.remove(os.path.join(REG, f))
    pid = pid or sleeper.pid
    born = be._start_time(pid) or "1"
    json.dump({"pid": pid, "sessionId": SID, "cwd": WORK, "kind": "interactive", "status": "waiting",
               "procStart": str(int(born) + 9) if stale else born, "tmux": "demo-sess:@1.%77"},
              open(os.path.join(REG, f"{pid}.json"), "w"))

Q1 = {"q": "Which lobby backdrop should ship first?", "options": ["Night market", "Rooftop stage", "Practice room"], "multi": False}
Q2 = {"q": "Which extras should go in with it?", "options": ["Fireworks", "Crowd chant", "Confetti"], "multi": True}

def dialog(questions, **kw):
    s = {"questions": [dict(q) for q in questions], "qi": 0, "phase": "q", "cur": 1, "checked": {}, "other": {}, "answers": [],
         "keys": [], "pane_pid": sleeper.pid, "session": "demo-sess"}
    s.update(kw)
    json.dump(s, open(STATE, "w"))

def st():
    return json.load(open(STATE))

def item(questions, **kw):
    it = {"id": "0123456789ab", "kind": "question", "project": "demo-proj", "sid": SID[:8], "ts": time.time(),
          "answered": False, "questions": [dict(q) for q in questions]}
    it.update(kw)
    return it

def keys():
    return [k for c in st()["keys"] for k in (["".join(c["keys"])] if c["literal"] else c["keys"])]

try:
    registry()
    # ---------- the screen parser on the stub's dialog ----------
    dialog([Q1])
    raw = ba.capture("%77")
    p = ba.parse(raw, Q1)
    check("the dialog is recognised under a conversation that lists the same options", p["shown"] and p["cursor"] == 1 and p["other"] == 4, p)
    dialog([Q1], phase="done")
    p = ba.parse(ba.capture("%77"), Q1)
    check("…but the conversation's copy alone (dialog gone, input box back) is not the dialog", not p["shown"], p)

    # ---------- single choice ----------
    dialog([Q1])
    code, out = ba.answer(item([Q1]), [{"pick": ["Practice room"]}])
    s = st()
    check("single choice: 200, the dialog closed with exactly that option", code == 200 and out["ok"] and s["phase"] == "done" and s["answers"] == ["Practice room"], (code, out, s["answers"]))
    check("…reached with arrow keys and Enter, nothing typed", keys() == ["Down", "Down", "Enter"], keys())

    # ---------- multiple choice (one box ticked from before is unticked) ----------
    dialog([Q2], checked={"0": [2]})
    code, out = ba.answer(item([Q2]), [{"pick": ["Fireworks", "Confetti"]}])
    s = st()
    check("multiple choice: exactly the chosen boxes are submitted", code == 200 and s["phase"] == "done" and s["answers"] == [["Fireworks", "Confetti"]], (code, out, s["answers"]))
    check("…ticked with Space, the stale tick taken off, Submit with Enter", keys().count("Space") == 3 and keys()[-1] == "Enter" and "Enter" not in keys()[:-1], keys())

    # ---------- Other: free text ----------
    dialog([Q1])
    code, out = ba.answer(item([Q1]), [{"pick": [], "other": "The beach one, at sunset"}])
    s = st()
    check("Other: the typed text is the answer", code == 200 and s["answers"] == ["The beach one, at sunset"], (code, out, s["answers"]))
    check("…typed into the free-text row (row 4) before Enter", keys() == ["Down", "Down", "Down", "The beach one, at sunset", "Enter"], keys())

    # ---------- two questions: the second a multiple choice with Other, then the review screen ----------
    dialog([Q1, Q2])
    code, out = ba.answer(item([Q1, Q2]), [{"pick": ["Night market"]}, {"pick": ["Crowd chant"], "other": "Drums"}])
    s = st()
    check("two questions: both answered and the review screen submitted", code == 200 and s["phase"] == "done" and s["answers"] == ["Night market", ["Crowd chant", "Drums"]], (code, out, s.get("answers"), s["phase"]))

    # ---------- refusals: nothing may be typed ----------
    dialog([Q1], phase="done")
    code, out = ba.answer(item([Q1]), [{"pick": ["Night market"]}])
    check("dialog not shown (session moved on): refused, precise reason, no keys", code == 409 and "no longer on screen" in out["error"] and "moved on" in out["error"] and not st()["keys"], (code, out))

    dialog([dict(Q1, options=["Night market", "Rooftop stage", "Beach"])])
    code, out = ba.answer(item([Q1]), [{"pick": ["Night market"]}])
    check("a dialog asking the same words with other options: refused, no keys", code == 409 and "different question" in out["error"] and not st()["keys"], (code, out))

    dialog([Q1], switch_after=1)
    code, out = ba.answer(item([Q1]), [{"pick": ["Practice room"]}])
    s = st()
    check("the question changes under the keys: stops after that key, no Enter", code == 409 and len(s["keys"]) == 1 and "Enter" not in keys() and not s["answers"], (code, out, keys()))
    check("…and says the question is gone", "no longer showing" in out.get("error", "") or "not on screen" in out.get("error", ""), out)

    dialog([Q1], in_mode=True)
    code, out = ba.answer(item([Q1]), [{"pick": ["Night market"]}])
    check("terminal scrolled back (copy mode): refused, no keys", code == 409 and "copy mode" in out["error"] and not st()["keys"], (code, out))

    dialog([Q1], sync=True)
    code, out = ba.answer(item([Q1]), [{"pick": ["Night market"]}])
    check("synchronize-panes on: refused, no keys", code == 409 and "synchronize" in out["error"] and not st()["keys"], (code, out))

    dialog([Q1], freeze=True)
    code, out = ba.answer(item([Q1]), [{"pick": ["Practice room"]}])
    check("a dialog that ignores the arrows: stops, Enter never pressed", code == 409 and "did not move" in out["error"] and "Enter" not in keys(), (code, out, keys()))

    dialog([Q1])
    code, out = ba.answer(item([Q1], answered=True), [{"pick": ["Night market"]}])
    check("an answered question: refused, no keys", code == 409 and "already been answered" in out["error"] and not st()["keys"], (code, out))
    for name, ans in (("an option it does not have", [{"pick": ["Beach"]}]), ("two picks for a single choice", [{"pick": ["Night market", "Rooftop stage"]}]),
                      ("nothing chosen", [{"pick": []}]), ("a missing answer", []), ("text with a control character", [{"other": "a\x1b[2Jb"}])):
        code, out = ba.answer(item([Q1]), ans)
        check(f"refused before any key: {name}", code == 400 and not st()["keys"], (code, out))

    registry(stale=True)
    code, out = ba.answer(item([Q1]), [{"pick": ["Night market"]}])
    check("a stale registry entry (pid reused) is not a session: refused, no keys", code == 409 and "no longer running" in out["error"] and not st()["keys"], (code, out))
    registry()

    # ---------- the route: owner only, same origin, audited without the answer ----------
    class H:
        def __init__(self, login=None, origin="", xb="1"):
            self.client_address = ("127.0.0.1", 5)
            self.headers = {k: v for k, v in (("Tailscale-User-Login", login), ("Origin", origin), ("X-Board", xb), ("Host", "board.test")) if v}
    bc.SHARES_FRESH = lambda: [item([Q1])]
    dialog([Q1])
    code, out = bc.handle_post(H(), "/api/control/answer", {"id": "0123456789ab", "answers": [{"pick": ["Night market"]}]})
    check("a visitor gets 403 and nothing is typed", code == 403 and not st()["keys"], (code, out))
    code, out = bc.handle_post(H("owner@test", "https://evil.example"), "/api/control/answer", {"id": "0123456789ab", "answers": [{"pick": ["Night market"]}]})
    check("a cross-site request from the owner's browser is refused, nothing typed", code == 403 and "cross-origin" in out["error"] and not st()["keys"], (code, out))
    code, out = bc.handle_post(H("owner@test", "https://board.test"), "/api/control/answer", {"id": "ffffffffffff", "answers": [{"pick": ["Night market"]}]})
    check("an unknown question id: 404", code == 404, (code, out))
    code, out = bc.handle_post(H("owner@test", "https://board.test"), "/api/control/answer", {"id": "0123456789ab", "answers": [{"pick": [], "other": "Secret plan B"}]})
    check("the owner, same origin: answered", code == 200 and st()["answers"] == ["Secret plan B"], (code, out))
    log = open(os.environ["BOARD_CONTROL_AUDIT"]).read()
    check("the audit names the item and the outcome", "\tanswer\t0123456789ab -> 200 answered" in log, log[-300:])
    check("…but never the answer", "Secret plan B" not in log and "Night market" not in log, log[-300:])

    # ---------- the transcript side carries what the answer needs ----------
    tp = os.path.join(WORK, SID + ".jsonl")
    open(tp, "w").write(json.dumps({"cwd": WORK, "timestamp": "2026-11-17T10:00:00Z", "message": {"content": [{"type": "tool_use", "id": "q1", "name": "AskUserQuestion",
        "input": {"questions": [{"question": Q2["q"], "multiSelect": True, "options": [{"label": o, "description": "d"} for o in Q2["options"]]}]}}]}}) + "\n")
    its = [i for i in bs._scan(tp, lambda c: "demo-proj") if i["kind"] == "question"]
    check("board_shares: an open question carries multi and its full labels", len(its) == 1 and its[0]["questions"][0] == Q2 and its[0]["sid"] == SID[:8], its)

    # ---------- the push for a new question ----------
    sent = []
    now = time.time()
    items = [item([Q1]), item([Q2], id="bbbbbbbbbbbb", ts=now - 3600)]
    w = ba.QuestionWatcher(lambda: items, send=lambda m: sent.append(m) or [201], title=lambda p: "Demo Proj")
    w.tick(now)
    check("a new open question is pushed once, tap opens the board's Needs sheet at it", len(sent) == 1 and sent[0]["url"] == "/?needs=1&q=0123456789ab" and sent[0]["title"] == "Demo Proj asks" and Q1["q"] in sent[0]["body"], sent)
    check("…a question older than 15 minutes is not news", not any("bbbbbbbbbbbb" in m.get("url", "") for m in sent))
    w.tick(now + 5)
    w2 = ba.QuestionWatcher(lambda: items, send=lambda m: sent.append(m) or [201])
    w2.tick(now + 10)
    check("…not again on the next look, nor after a restart", len(sent) == 1, sent)
    items[0]["answered"] = True
    w2.tick(now + 20)
    check("…and taken back off the phone once answered", sent[-1] == {"close": "q-0123456789ab"}, sent[-1])
    os.environ["BOARD_NO_PUSH"] = "1"
    w3 = ba.QuestionWatcher(lambda: [item([Q1], id="cccccccccccc")], send=lambda m: sent.append(m) or [201])
    n = len(sent); w3.tick()
    check("BOARD_NO_PUSH: nothing is sent", len(sent) == n)
    os.environ.pop("BOARD_NO_PUSH")
    w4 = ba.QuestionWatcher(lambda: None, send=lambda m: sent.append(m) or [201])
    n = len(sent); w4.tick()
    check("before the first read of the transcripts nothing is sent or withdrawn", len(sent) == n)
finally:
    sleeper.kill()
sys.exit(1 if fails else 0)
