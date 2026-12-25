#!/usr/bin/env python3
"""Proves Claude Control's voice works and refuses what it must (board_speech + claude-speech).

  * which reply is read: the answer after the last tool call, not the "let me check" lines; a new prompt
    starts a new turn; a turn still running says so
  * what is said: code, paths, links and markdown marks never read out character by character
  * pieces: the first short (the voice starts quickly), none too long, no words lost
  * the routes: only the owner, through Tailscale, same origin; a stopped speech service is reported plainly
  * when the speech service is running: a reply is spoken (real Ogg Opus audio) and that audio, sent back
    through dictation, is heard as the same words. Skipped (not passed) when the service is not running.
No real project, tmux session or transcript is touched: the board under test gets a throwaway HOME."""
import json, os, socket, subprocess, sys, tempfile, time, urllib.request, urllib.error

HERE = os.path.dirname(os.path.realpath(__file__))
BIN = os.path.join(HERE, "..", "server", "bin")
sys.path.insert(0, BIN)
import board_speech as bs  # noqa: E402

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

tmp = tempfile.mkdtemp(prefix="voice-test-")
def transcript(*lines):
    fp = os.path.join(tmp, f"t{time.time_ns()}.jsonl")
    with open(fp, "w") as f:
        f.write("\n".join(lines) + "\n")
    return fp

# ---- which reply
r = bs.last_reply(transcript(user("hi"), say("Let me look.", tool=True),
                             rec(type="user", message={"content": [{"type": "tool_result", "tool_use_id": "t", "content": "x"}]}),
                             say("All done: it passed.")))
check("the answer after the last tool call is read, not the lines on the way", r and r["text"] == "All done: it passed." and r["done"], r)
r = bs.last_reply(transcript(user("one"), say("Old answer."), user("two"), say("Checking now.", tool=True)))
check("a new prompt starts a new turn; a running turn reads its latest text, marked not done",
      r and r["text"] == "Checking now." and not r["done"], r)
r = bs.last_reply(transcript(user("one"), say("Answer."), rec(type="user", isMeta=True, message={"content": "<system-reminder>x</system-reminder>"})))
check("a harness note does not hide the answer", r and r["text"] == "Answer.", r)
check("no reply at all is None, not an empty reading", bs.last_reply(transcript(user("hi"))) is None)

# ---- what is said
t = bs.speakable("## Done\nSee `/home/user/projects/x/src/app.py:42` and https://github.com/a/b/pull/3\n\n```bash\nrm -rf /tmp/x\n```\n"
                 "| A | B |\n|---|---|\n| one | two |\n- **Bold** point\nCommit 1b963ee4a2b3 landed.")
check("a code block is announced, never read", "rm -rf" not in t and "code block" in t, t)
check("a path is read as its file name", "app.py" in t and "/home" not in t, t)
check("a link is read as its site", "github.com" in t and "pull" not in t, t)
check("markdown marks, table rules and hashes are dropped", "**" not in t and "|" not in t and "---" not in t and "1b963ee" not in t, t)
check("a table row is read as its cells", "one, two" in t, t)
t = bs.speakable("It took 123456789012 ms. Cost is 1/2.5 of before, and/or 24/7.")
check("plain numbers and fractions are read as they are", "123456789012" in t and "1/2.5" in t and "and/or" in t, t)

# ---- pieces
long = " ".join(f"Sentence number {i} says something useful about the build." for i in range(40))
ps = bs.parts(long)
check("the first piece is short, so the voice starts quickly", len(ps[0]) <= 140, len(ps[0]))
check("no piece is too long", max(map(len, ps)) <= 420, max(map(len, ps)))
check("no words are lost", " ".join(ps).split() == long.split())
ps = bs.parts("I have looked at the board code, and the speaker button now latches so each new reply is read as it lands.")
check("a long first sentence starts at its first clause, so the voice starts sooner", ps[0] == "I have looked at the board code,", ps)
ps = bs.parts("Done. The tests pass and nothing else changed today at all.")
check("a short first sentence is left whole", ps[0].startswith("Done."), ps)
ps = bs.parts("The fix was a one line change in the board where the sheet class leaked onto the phone panel because both of them used the very same class name and so on.")
check("a very long first sentence with no clause is cut near 60 characters", len(ps[0]) <= 60 and " ".join(ps).split() == "The fix was a one line change in the board where the sheet class leaked onto the phone panel because both of them used the very same class name and so on.".split(), ps)
check("one enormous sentence is still cut", max(map(len, bs.parts("word " * 300))) <= 420)

# ---- Conversation Flow: the spoken part, the rest on "details", board-voice lines
sp, rest = bs.split_spoken("Two tests fail, both in the shop module.\n\n---\n\n## Details\nThe shop tests fail.")
check("flow: the spoken part is what comes before the --- line", sp == "Two tests fail, both in the shop module." and rest.startswith("## Details"), (sp, rest))
check("flow: a reply with no divider is read whole", bs.split_spoken("Just this.") == ("Just this.", ""))
check("flow: a divider at the very top is not a spoken part", bs.split_spoken("---\nBody.")[0] == "---\nBody.")
code, j = bs.say("Still running the tests.")
check("flow: a board-voice line is prepared for /tts", code == 200 and j["ok"] and j["parts"] == 1 and bs._CACHE.get(j["id"]) == ["Still running the tests."], j)
check("flow: an empty board-voice line is refused", bs.say("  ")[0] == 400)
# the instruction Flow adds to a spoken prompt is not Nell's words: the History view and the board's request line drop it
SUF = " [Spoken via Conversation Flow: begin your final message with one to three plain spoken sentences; then a line containing only ---.]"
import board_control as bc  # noqa: E402
_tp = os.path.join(tmp, "flowmark.jsonl")
with open(_tp, "w") as fh:
    fh.write(json.dumps({"type": "user", "timestamp": "2026-11-17T10:00:00Z", "message": {"role": "user", "content": "Run the tests" + SUF}}) + "\n")
_cv = bc.conversation(_tp)
check("flow: History shows the spoken prompt without the instruction, marked spoken", "Run the tests" in _cv and "Spoken via" not in _cv and "spoken" in _cv, _cv[-200:])
_ad = os.path.join(tmp, "act")
_proj = os.path.join(tmp, "flowproj")
os.makedirs(_proj, exist_ok=True)
subprocess.run([os.path.join(os.environ.get("BOARD_TEMPLATE_DIR") or os.path.expanduser("~/projects/new-project-template"), "plugin", "hooks", "activity-log")], input=json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": "ffff0001", "prompt": "Run the tests" + SUF}),
               text=True, env=dict(os.environ, CLAUDE_ACTIVITY_DIR=_ad, CLAUDE_PROJECT_DIR=_proj, BASELINE_PING="0"), capture_output=True, timeout=20)
_acts = "".join(open(os.path.join(_ad, f)).read() for f in os.listdir(_ad)) if os.path.isdir(_ad) else ""
check("flow: the board's request line is the words said, not the instruction", '"what": "Run the tests"' in _acts or '"what":"Run the tests"' in _acts, _acts[-300:])
# ---- the routes, on a throwaway board
home = os.path.join(tmp, "home")
sid = "0000aaaa-1111-2222-3333-444455556666"
os.makedirs(os.path.join(home, ".claude", "sessions"))
os.makedirs(os.path.join(home, ".claude", "projects", "zz"))
with open(os.path.join(home, ".claude", "sessions", "1.json"), "w") as f:
    json.dump({"pid": os.getpid(), "sessionId": sid, "tmux": "zz-voice:@1.%1"}, f)
with open(os.path.join(home, ".claude", "projects", "zz", sid + ".jsonl"), "w") as f:
    f.write(user("status?") + "\n" + say("The build passed. Everything is published.") + "\n")

def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p

def board(speech_addr):
    port = free_port()
    env = dict(os.environ, HOME=home, BOARD_OWNER_LOGIN="owner@test", BOARD_NO_PUSH="1", CLAUDE_SPEECH_ADDR=speech_addr,
               CLAUDE_ACTIVITY_DIR=os.path.join(tmp, "act"), BOARD_CONTROL_AUDIT=os.path.join(tmp, "audit.log"))
    p = subprocess.Popen([os.path.join(BIN, "board"), "--serve", f"127.0.0.1:{port}"], env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return p, f"http://127.0.0.1:{port}"

def req(base, path, headers=None, body=None, raw=None, method=None):
    data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
    r = urllib.request.Request(base + path, data=data, headers=headers or {}, method=method or ("GET" if data is None else "POST"))
    try:
        with urllib.request.urlopen(r, timeout=120) as resp:
            return resp.status, resp.headers.get("Content-Type", ""), resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Content-Type", ""), e.read()

def wait_up(base):
    for _ in range(60):
        try:
            req(base, "/api/control/whoami"); return
        except OSError:
            time.sleep(0.2)

OWN = {"Tailscale-User-Login": "owner@test", "X-Board": "1"}
real = os.environ.get("CLAUDE_SPEECH_ADDR", "127.0.0.1:8791")
srv, base = board(f"127.0.0.1:{free_port()}")  # nothing listens there: the service is "down"
try:
    wait_up(base)
    check("speak: a stranger is refused (403)", req(base, "/api/control/speak", {"Tailscale-User-Login": "x@y", "X-Board": "1"}, {"session": "zz-voice"})[0] == 403)
    check("speak: no X-Board header is refused (403)", req(base, "/api/control/speak", {"Tailscale-User-Login": "owner@test"}, {"session": "zz-voice"})[0] == 403)
    check("dictation: a stranger is refused (403)", req(base, "/api/control/stt", {"Tailscale-User-Login": "x@y", "X-Board": "1"}, raw=b"abc")[0] == 403)
    check("dictation: a cross-site page is refused (403)", req(base, "/api/control/stt", dict(OWN, Origin="https://evil.example"), raw=b"abc")[0] == 403)
    check("audio: a stranger is refused (403)", req(base, "/api/control/tts/x/0")[0] == 403)
    check("speak: a bad session name is refused (400)", req(base, "/api/control/speak", OWN, {"session": "a;b"})[0] == 400)
    code, _, body = req(base, "/api/control/speak", OWN, {"session": "zz-voice"})
    j = json.loads(body)
    check("speak: the owner gets the reply in pieces", code == 200 and j.get("ok") and j.get("parts") >= 1 and j.get("done"), j)
    check("speak: an unknown session says so (404)", req(base, "/api/control/speak", OWN, {"session": "nobody-here"})[0] == 404)
    code, _, body = req(base, f"/api/control/tts/{j.get('id')}/0", {"Tailscale-User-Login": "owner@test"})
    check("audio with the speech service down: 503 and a plain reason", code == 503 and b"not running" in body, code)
    code, _, body = req(base, "/api/control/stt", OWN, raw=b"not audio")
    check("dictation with the speech service down: 503 and a plain reason", code == 503 and b"not running" in body, code)
    import http.client  # 0.114.x: a Content-Length that is not a number is a 400, not a dropped connection
    hc = http.client.HTTPConnection(base.split("//", 1)[1], timeout=10)
    hc.putrequest("POST", "/api/control/stt")
    for k, v in dict(OWN, **{"Content-Length": "abc"}).items():
        hc.putheader(k, v)
    hc.endheaders()
    rr = hc.getresponse(); rb = rr.read(); hc.close()
    check("dictation: a Content-Length that is not a number is refused (400)", rr.status == 400 and b"bad request" in rb, (rr.status, rb[:80]))
    # the read-aloud latch long-polls: an answer the moment a new finished reply exists, else at the deadline
    sig = json.loads(req(base, "/api/control/speak", OWN, {"session": "zz-voice", "peek": True})[2])["sig"]
    t0 = time.time(); j = json.loads(req(base, "/api/control/speak", OWN, {"session": "zz-voice", "peek": True, "wait": 5, "since": "other"})[2])
    check("long-poll: a finished reply the page has not read comes back at once", j.get("sig") == sig and time.time() - t0 < 1, time.time() - t0)
    t0 = time.time(); j = json.loads(req(base, "/api/control/speak", OWN, {"session": "zz-voice", "peek": True, "wait": 1.5, "since": sig})[2])
    check("long-poll: with nothing new it waits out its deadline and says the same reply", j.get("sig") == sig and 1.3 < time.time() - t0 < 3, time.time() - t0)
    import threading
    def later():
        time.sleep(0.8)
        with open(os.path.join(home, ".claude", "projects", "zz", sid + ".jsonl"), "a") as f:
            f.write(user("and now?") + "\n" + say("Working on it.", tool=True) + "\n")
        time.sleep(0.6)
        with open(os.path.join(home, ".claude", "projects", "zz", sid + ".jsonl"), "a") as f:
            f.write(say("All finished, the release is out.") + "\n")
    threading.Thread(target=later).start()
    t0 = time.time(); j = json.loads(req(base, "/api/control/speak", OWN, {"session": "zz-voice", "peek": True, "wait": 10, "since": sig})[2])
    took = time.time() - t0
    check("long-poll: a reply finishing mid-wait is answered within half a second, not at the deadline (a running turn is not)",
          j.get("done") and j.get("sig") != sig and 1.3 < took < 2.0, (round(took, 2), j))
    with open(os.path.join(home, ".claude", "projects", "zz", sid + ".jsonl"), "w") as f:  # back as it was, for the live checks
        f.write(user("status?") + "\n" + say("The build passed. Everything is published.") + "\n")
    with open(os.path.join(home, ".claude", "projects", "zz", sid + ".jsonl"), "a") as f:
        f.write(user("and?") + "\n" + say("All good, it shipped.\n\n---\n\nThe long version is here.") + "\n")
    j = json.loads(req(base, "/api/control/speak", OWN, {"session": "zz-voice", "part": "spoken"})[2])
    check("flow: part=spoken reads only the spoken part and says there is more", j.get("ok") and j.get("preview") == "All good, it shipped." and j.get("more") is True and j.get("ask") is False, j)
    j = json.loads(req(base, "/api/control/speak", OWN, {"session": "zz-voice", "part": "rest"})[2])
    check("flow: part=rest reads the details", j.get("ok") and j.get("preview", "").startswith("The long version"), j)
    j = json.loads(req(base, "/api/control/say", OWN, {"text": "Still working."})[2])
    check("flow: /api/control/say prepares a board-voice line for the owner", j.get("ok") and j.get("parts") == 1, j)
    check("flow: /api/control/say refuses a stranger (403)", req(base, "/api/control/say", {"Tailscale-User-Login": "x@y", "X-Board": "1"}, {"text": "hi"})[0] == 403)
    with open(os.path.join(home, ".claude", "projects", "zz", sid + ".jsonl"), "w") as f:  # back as it was
        f.write(user("status?") + "\n" + say("The build passed. Everything is published.") + "\n")
    check("speech status reports the service down", json.loads(req(base, "/api/control/speech", OWN, {})[2]).get("up") is False)
finally:
    srv.kill()

try:
    up = json.loads(urllib.request.urlopen(f"http://{real}/health", timeout=3).read()).get("tts")
except (OSError, ValueError):
    up = False
if not up:
    print("  SKIP live speech: claude-speech is not running (tools/install-speech)")
else:
    srv, base = board(real)
    try:
        wait_up(base)
        _, _, body = req(base, "/api/control/speak", OWN, {"session": "zz-voice"})
        j = json.loads(body)
        code, ctype, audio = req(base, f"/api/control/tts/{j['id']}/0?voice=am_michael", {"Tailscale-User-Login": "owner@test"})
        check("live: a reply piece comes back as Ogg Opus audio", code == 200 and ctype == "audio/ogg" and audio[:4] == b"OggS", f"{code} {ctype} {len(audio)}")
        check("live: a piece that was never prepared is 404", req(base, f"/api/control/tts/{j['id']}/99", {"Tailscale-User-Login": "owner@test"})[0] == 404)
        code, _, body = req(base, "/api/control/stt", OWN, raw=audio)
        heard = json.loads(body).get("text", "")
        check("live: that audio, dictated back, is heard as the same words", "build passed" in heard.lower(), heard)
        code = req(f"http://{real}", "/tts", {"Content-Type": "text/plain"}, raw=b'{"text":"hi"}')[0]
        check("live: the speech service refuses a caller that is not the board (403)", code == 403, code)
        code = req(f"http://{real}", "/tts", {"X-Claude-Speech": "1", "Origin": "https://evil.example"}, raw=b'{"text":"hi"}')[0]
        check("live: the speech service refuses anything a web page sends (403)", code == 403, code)
        code, _, body = req(base, "/api/control/stt", OWN, raw=b"\x00" * 2000)
        check("live: something that is not audio is refused plainly (400)", code == 400 and b"could not read" in body, (code, body[:80]))
    finally:
        srv.kill()

print("OK: all voice checks passed" if not fails else f"FAIL: {fails} voice check(s)")
sys.exit(1 if fails else 0)
