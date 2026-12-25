#!/usr/bin/env python3
"""Proves board_car (the Android Auto app's reply text) says the right thing and refuses what it must.

  * the reply shown is the one read aloud: the answer after the last tool call, as speech (no code, paths,
    markdown marks)
  * it is cut at a word, with an ellipsis, to the car's length; a short reply is not cut
  * a bad session name is refused (400); no session or no reply yet is 404, worded plainly
  * Approve's keys-only prompt ({"enter": false}) types the digit and NO Enter (a trailing Enter could
    confirm a permission prompt queued behind it); anything but a literal false still sends Enter; the
    route stays owner-only and audited
No board, tmux session or real transcript is involved: board_car.reply is called with throwaway files, and
the prompt route is driven through handle_post with tmux's send-keys stubbed out (nothing is typed)."""
import json, os, sys, tempfile, time

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "server", "bin"))
import board_car  # noqa: E402

fails = 0
def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1

def rec(**o):
    o.setdefault("timestamp", time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime()))
    return json.dumps(o)

def user(text):
    return rec(type="user", message={"role": "user", "content": text})

def say(text, stop="end_turn", tool=False):
    c = [{"type": "text", "text": text}] + ([{"type": "tool_use", "id": "t", "name": "Bash", "input": {}}] if tool else [])
    return rec(type="assistant", message={"stop_reason": "tool_use" if tool else stop, "content": c})

tmp = tempfile.mkdtemp(prefix="car-test-")
def transcript(*lines):
    fp = os.path.join(tmp, f"t{time.time_ns()}.jsonl")
    with open(fp, "w") as f:
        f.write("\n".join(lines) + "\n")
    return fp

tp = transcript(user("status?"), say("Let me check.", tool=True),
                rec(type="user", message={"content": [{"type": "tool_result", "tool_use_id": "t", "content": "x"}]}),
                say("## Done\nThe build **passed**. See `/home/user/projects/x/src/app.py:42`.\n\n```bash\nrm -rf /tmp/x\n```\nShip it?"))
code, out = board_car.reply("zz-car", lambda s: tp)
check("the answer after the last tool call is shown", code == 200 and out["ok"] and out["text"].startswith("Done."), out)
check("not the 'let me check' line on the way", "Let me check" not in out["text"], out)
check("as speech: no markdown marks, code or full paths", "**" not in out["text"] and "rm -rf" not in out["text"]
      and "/home" not in out["text"] and "app.py" in out["text"], out)
check("a finished turn says done", out["done"] is True and out["cut"] is False, out)

long = " ".join(f"Sentence {i} explains one more useful thing about the release." for i in range(60))
code, out = board_car.reply("zz-car", lambda s: transcript(user("go"), say(long)))
check("a long reply is cut to the car's length", code == 200 and len(out["text"]) <= board_car.LIMIT and out["cut"], len(out["text"]))
check("cut at a word, with an ellipsis", out["text"].endswith("…") and not out["text"][:-1].endswith(" "), out["text"][-20:])
check("the full length is reported", out["chars"] > board_car.LIMIT, out["chars"])
code, out = board_car.reply("zz-car", lambda s: transcript(user("go"), say(long)), limit=200)
check("a smaller limit is honoured", len(out["text"]) <= 200, len(out["text"]))

code, out = board_car.reply("zz-car", lambda s: transcript(user("go"), say("Checking now.", tool=True)))
check("a turn still running shows its latest text, not done", code == 200 and out["text"] == "Checking now." and out["done"] is False, out)
code, out = board_car.reply("zz-car", lambda s: transcript(user("go"), say("```python\nprint(1)\n```")))
check("a reply that is only code says so instead of showing nothing", code == 200 and "code" in out["text"], out)

check("a bad session name is refused (400)", board_car.reply("a;b", lambda s: tp)[0] == 400)
check("no session there: 404", board_car.reply("nobody", lambda s: None)[0] == 404)
code, out = board_car.reply("zz-car", lambda s: transcript(user("hi")))
check("no reply yet: 404, said plainly", code == 404 and "no reply" in out["error"], out)

# ---- the prompt route's keys-only mode (Approve), at the function level: send-keys is stubbed
audit_log = os.path.join(tmp, "audit.log")
os.environ.update(BOARD_OWNER_LOGIN="owner@test", BOARD_CONTROL_AUDIT=audit_log)
import board_control as bc  # noqa: E402
bc.AUDIT = audit_log
sent = []
class _Done:
    returncode, stdout, stderr = 0, "", ""
def fake_run(cmd, **kw):
    assert cmd[:2] == ["tmux", "send-keys"], cmd  # only send-keys may run, and it is never real
    sent.append(cmd[4:])
    return _Done()
class Handler:
    def __init__(self, login):
        self.client_address = ("127.0.0.1", 1)
        self.headers = {"X-Board": "1", "Host": "x", **({"Tailscale-User-Login": login} if login else {})}
real_run, real_pane, real_sleep = bc.subprocess.run, bc.claude_pane, bc.time.sleep
try:
    bc.subprocess.run, bc.claude_pane, bc.time.sleep = fake_run, (lambda s: "%999"), (lambda s: None)
    def post(body, login="owner@test"):
        sent.clear()
        return bc.handle_post(Handler(login), "/api/control/prompt", body)
    code, out = post({"session": "zz-car", "text": "1", "enter": False})
    check("enter:false types the digit and no Enter", code == 200 and sent == [["-l", "--", "1"]], (code, sent))
    code, out = post({"session": "zz-car", "text": "hello"})
    check("no enter field: text then Enter, as before", code == 200 and sent == [["-l", "--", "hello"], ["Enter"]], sent)
    for v in (0, "false", None, True, "no"):
        code, out = post({"session": "zz-car", "text": "hi", "enter": v})
        check(f"enter={v!r} (not a literal false) still sends Enter", sent[-1:] == [["Enter"]], sent)
    code, out = post({"session": "zz-car", "text": "1", "enter": False}, login="x@y")
    check("keys-only mode is still owner-only (403, nothing typed)", code == 403 and sent == [], (code, sent))
    code, out = post({"session": "a;b", "text": "1", "enter": False})
    check("keys-only mode still refuses a bad session name (400)", code == 400 and sent == [], code)
    log = open(audit_log).read() if os.path.exists(audit_log) else ""
    check("keys-only prompts are audited, marked (no Enter)", "zz-car: 1 chars (no Enter) -> 200" in log, log[-300:])
finally:
    bc.subprocess.run, bc.claude_pane, bc.time.sleep = real_run, real_pane, real_sleep

print("board_car:", "all passed" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
