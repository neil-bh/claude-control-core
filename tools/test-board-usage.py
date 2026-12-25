#!/usr/bin/env python3
"""Proves usage in depth (server/bin/board_usage.py, 0.37.0) records, judges and serves what it says.

  * samples: a new reading is written, an unchanged one at most once per 10 minutes, an older one never, and each is
    timed by the reading's own age (a stale cache adds nothing); the file is trimmed to 8 days
  * the window: burn rate from the samples of THIS window only, when 100% is reached at that rate, or the % at the
    reset when it is not; the window average when there are too few samples; no reading gives no window
  * the token scan: only the last day of each transcript is read (bisected, not read whole), a message counted once
    however many lines repeat it, synthetic rows skipped, helpers' transcripts included, each named by its cwd
  * the tray scripts: this board's address and the version written in, nothing left unfilled, the checksum the
    endpoint gives is the checksum of the bytes it serves
  * through a real (throwaway) board: a visitor gets 403 from every route and none of the scripts; the owner gets
    the reading from the limits file, the history the sampler wrote, token shares from a transcript in the fake
    HOME, and the scripts, each audited
Everything lives in a temporary folder (fake HOME, BOARD_NO_PUSH, a spare port); nothing real is read or served."""
import re
import hashlib, json, os, socket, subprocess, sys, tempfile, time, urllib.error, urllib.request

HERE = os.path.dirname(os.path.realpath(__file__))
REPO = os.path.join(HERE, "..")
sys.path.insert(0, os.path.join(REPO, "server", "bin"))
tmp = tempfile.mkdtemp(prefix="usage-test-")
home = os.path.join(tmp, "home")
os.makedirs(os.path.join(home, ".claude", "sessions"))
os.environ.update(BOARD_OWNER_LOGIN="owner@test", BOARD_CONTROL_AUDIT=os.path.join(tmp, "audit.log"),
                  BOARD_USAGE_SAMPLES=os.path.join(tmp, "samples.jsonl"), HOME=home)
import board_usage as bu  # noqa: E402

fails = 0
def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1

NOW = 1_800_000_000.0
FR, SR = NOW + 2 * 3600, NOW + 3 * 86400

# ------------------------------------------------------------------ samples
lim = lambda fh, sd, at, age=0, fr=FR: {"fh_pct": fh, "fh_reset": fr, "sd_pct": sd, "sd_reset": SR, "at": at, "record_age_sec": age}
check("a first reading is written", bu.record(lim(10, 40, NOW - 3000), NOW - 3000))
check("the same reading a minute later is not", not bu.record(lim(10, 40, NOW - 2940), NOW - 2940))
check("the same reading 11 minutes later is (the line keeps moving)", bu.record(lim(10, 40, NOW - 2340), NOW - 2340))
check("a changed reading is written at once", bu.record(lim(14, 41, NOW - 2280), NOW - 2280))
check("a reading older than the newest is not (a stale cache adds nothing)", not bu.record(lim(15, 41, NOW - 1000, age=1500), NOW - 1000))
check("no reading at all is not written", not bu.record({"verdict": "nodata"}, NOW) and not bu.record(None, NOW))
rows = bu.load(0)
check("rows carry the reading's own time", [r["t"] for r in rows] == [round(NOW - 3000), round(NOW - 2340), round(NOW - 2280)], str(rows))
for i, (dt, fh) in enumerate([(1800, 20), (1200, 25), (600, 30), (0, 35)]):
    bu.record(lim(fh, 42 + i * 0.2, NOW - dt), NOW - dt)
bu.record(lim(90, 42, NOW - 9 * 86400, fr=NOW - 9 * 86400 + 3600), NOW)   # out of order: refused anyway
old = {"t": NOW - 9 * 86400, "fh": 5, "fhr": NOW - 9 * 86400 + 3600, "sd": 1, "sdr": NOW - 8 * 86400}
with open(os.environ["BOARD_USAGE_SAMPLES"]) as f:
    body = f.read()
with open(os.environ["BOARD_USAGE_SAMPLES"], "w") as f:
    f.write(json.dumps(old) + "\n" + body + "not json\n")
bu._trim(os.environ["BOARD_USAGE_SAMPLES"], NOW)
rows = bu.load(0)
check("trim keeps 8 days and drops junk lines", len(rows) == 7 and all(r["t"] >= NOW - bu.KEEP for r in rows), str(len(rows)))

# ------------------------------------------------------------------ the window
w = bu.window(rows, 35, FR, bu.FH_SPAN, NOW, 1900, 600)
check("burn rate from this window's recent samples: 30%/h", w and abs(w["rate_h"] - 30.0) < 0.01 and w["rate_from"] == "samples", str(w and w["rate_h"]))
check("at 35% and 30%/h with 2h to go: no limit, about 95% at reset", w["eta"] is None and w["at_reset"] == 95.0, str(w))
w2 = bu.window(rows, 35, NOW + 9 * 3600, bu.FH_SPAN, NOW, 3600, 600)
check("another window's samples are not used (the average instead)", w2["rate_from"] == "average", str(w2))
fast = [{"t": NOW - 1800, "fh": 40, "fhr": FR}, {"t": NOW, "fh": 70, "fhr": FR}]
w3 = bu.window(fast, 70, FR, bu.FH_SPAN, NOW, 3600, 600)
check("60%/h from 70%: the limit is reached in 30 minutes, before the reset", w3["eta"] and abs(w3["eta"] - (NOW + 1800)) < 2 and w3["at_reset"] is None, str(w3))
flat = [{"t": NOW - 1800, "fh": 40, "fhr": FR}, {"t": NOW, "fh": 40, "fhr": FR}]
w4 = bu.window(flat, 40, FR, bu.FH_SPAN, NOW, 3600, 600)
check("no movement: 0%/h, stays at 40% to the reset", w4["rate_h"] == 0 and w4["at_reset"] == 40 and w4["eta"] is None, str(w4))
check("no reading: no window", bu.window(rows, None, FR, bu.FH_SPAN, NOW, 3600, 600) is None)
# a banked reset (Nell, 18 Nov): 98% falls to 67% inside the same window; the rate comes from after the drop
banked = [{"t": NOW - 3000, "fh": 90, "fhr": FR}, {"t": NOW - 2400, "fh": 98, "fhr": FR},
          {"t": NOW - 1200, "fh": 67, "fhr": FR}, {"t": NOW, "fh": 77, "fhr": FR}]
w6 = bu.window(banked, 77, FR, bu.FH_SPAN, NOW, 3600, 600)
check("after a banked reset the rate is from the samples since the drop: 30%/h, not a flat 0", w6["rate_h"] and abs(w6["rate_h"] - 30.0) < 0.01 and w6["rate_from"] == "samples", str(w6))
w5 = bu.window([], 30, NOW + 4 * 3600, bu.FH_SPAN, NOW, 3600, 600)
check("no samples, an hour into the window: the average so far (30%/h)", abs(w5["rate_h"] - 30) < 0.01 and w5["rate_from"] == "average", str(w5))
check("at 100% there is no projection", bu.window(fast, 100, FR, bu.FH_SPAN, NOW, 3600, 600)["eta"] is None)

# ------------------------------------------------------------------ the token scan
real_now = time.time()
def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(t))
def line(t, mid, model, out, cwd="/work/alpha"):  # compact, as Claude Code writes them
    return json.dumps(separators=(",", ":"), obj={"type": "assistant", "timestamp": iso(t), "cwd": cwd, "message": {"id": mid, "model": model,
                       "usage": {"input_tokens": 5, "output_tokens": out}, "content": [{"type": "text", "text": "x"}]}}) + "\n"
pd = os.path.join(home, ".claude", "projects", "-work-alpha")
os.makedirs(os.path.join(pd, "sess1", "subagents"))
with open(os.path.join(pd, "sess1.jsonl"), "w") as f:
    pad = json.dumps(separators=(",", ":"), obj={"type": "user", "timestamp": iso(real_now - 30 * 3600), "cwd": "/work/alpha", "message": {"content": "p" * 2000}}) + "\n"
    for i in range(400):  # ~800 KB of day-old lines: the bisect has to skip them
        f.write(pad)
    f.write(line(real_now - 26 * 3600, "old", "claude-opus-5-5", 99999))
    f.write(line(real_now - 6 * 3600, "m1", "claude-opus-5-5", 1000))
    f.write(line(real_now - 3600, "m2", "claude-opus-5-5", 300))
    f.write(line(real_now - 3600, "m2", "claude-opus-5-5", 300))  # the same message on a second line
    f.write(line(real_now - 1800, "m3", "<synthetic>", 777))
with open(os.path.join(pd, "sess1", "subagents", "agent-a1.jsonl"), "w") as f:
    f.write(line(real_now - 600, "h1", "claude-haiku-4-5", 200, cwd="/work/beta"))
names = lambda cwd: os.path.basename(cwd)
b = bu.scan(names, real_now)
st = bu._FILES[os.path.join(pd, "sess1.jsonl")]
check("the scan skips the day-old start of the file (bisected)", st["off"] > 0 and st["off"] >= 400 * len(pad) - 262144 * 2, str(st["off"]))
fh = bu.shares(b, real_now - 5 * 3600)
day = bu.shares(b, real_now - 24 * 3600)
check("5-hour window: 300 (once) + 200 from the helper; synthetic skipped", fh["total"] == 500, str(fh))
check("last day: adds the 6-hour-old 1000, never the 26-hour-old one", day["total"] == 1500, str(day))
check("per project by cwd, per model by family", [p["name"] for p in day["projects"]] == ["alpha", "beta"] and
      {m["name"] for m in day["models"]} == {"Opus 5.5", "Haiku 4.5"} and abs(sum(p["share"] for p in day["projects"]) - 1) < 0.001, str(day))
with open(os.path.join(pd, "sess1.jsonl"), "a") as f:
    f.write(line(real_now - 60, "m4", "claude-sonnet-5", 50))
bu._SCAN["at"] = 0
check("a new line is picked up incrementally", bu.shares(bu.scan(names, real_now), real_now - 5 * 3600)["total"] == 550)
check("model families", bu.family("claude-opus-4-1-20250805") == "Opus 4.1" and bu.family("claude-fable-5") == "Fable 5" and bu.family("x") == "x")
# 1.1.0 of the Android app: each wait carries its session id and since, so the app alerts once per wait
_c, _n, _x = bu._sessions({"sessions": [{"id": "s1", "project": "alpha", "who": "w", "state": "needs-input", "since": 1700000000.5, "tmux": "alpha-t", "wait_what": "Allow Bash?"},
                                        {"id": "s2", "project": "beta", "state": "working"}]})
check("needs entries carry id and since (one alert per wait in the app)", _n == [{"project": "alpha", "who": "w", "what": "Allow Bash?", "id": "s1", "since": 1700000000, "tmux": "alpha-t", "command": None}], str(_n))
check("needs entries carry the tmux session name the car looks up", all(isinstance(n.get("tmux"), str) for n in _n) and _n[0]["tmux"] == "alpha-t", str(_n))
check("series: per 5 minutes, oldest first", [v for _t, v in bu.series(b, real_now - 5 * 3600)] == [300, 200])

# ------------------------------------------------------------------ the scripts
class H:
    def __init__(self, host): self.headers = {"Host": host}
check("origin: a tailnet name is https", bu.origin_of(H("box.tail1.ts.net")) == "https://box.tail1.ts.net")
check("origin: an address with a port is http", bu.origin_of(H("100.1.2.3:8787")) == "http://100.1.2.3:8787")
check("origin: a Host that could inject is refused", bu.origin_of(H("x.ts.net'; calc")) == "" and bu.origin_of(H("")) == "")
ps1 = bu.tray_script("https://b.ts.net")
check("tray script: address and version written in, nothing left unfilled, UTF-8 with BOM for PowerShell 5.1",
      b"$Board = 'https://b.ts.net'" in ps1 and f"$Version = '{bu.TRAY_VERSION}'".encode() in ps1 and b"__" not in ps1.replace(b"__BOARD", b"") and ps1.startswith(b"\xef\xbb\xbf"))
check("the checksum offered is the checksum of the bytes served", bu.tray_info("https://b.ts.net")["sha256"] == hashlib.sha256(ps1).hexdigest())

# ------------------------------------------------------------------ through a throwaway board
limf = os.path.join(tmp, "limits.json")
with open(limf, "w") as f:
    json.dump({"fh_pct": 33, "fh_reset": real_now + 3 * 3600, "sd_pct": 61, "sd_reset": real_now + 2 * 86400, "record_age_sec": 5, "verdict": "ok"}, f)
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
env = dict(os.environ, BOARD_NO_PUSH="1", BOARD_LIMITS_FILE=limf, CLAUDE_ACTIVITY_DIR=os.path.join(tmp, "act"),
           TMUX_TMPDIR=os.path.join(tmp, "tmux"), BOARD_USAGE_SAMPLES=os.path.join(tmp, "board-samples.jsonl"))
srv = subprocess.Popen([os.path.join(REPO, "server", "bin", "board"), "--serve", f"127.0.0.1:{port}"], env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
base = f"http://127.0.0.1:{port}"
def get(path, owner=True, host=None):
    h = {"Tailscale-User-Login": "owner@test"} if owner else {}
    if host:
        h["Host"] = host
    try:
        with urllib.request.urlopen(urllib.request.Request(base + path, headers=h), timeout=20) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()
try:
    for _ in range(80):
        try:
            get("/api/control/whoami"); break
        except Exception:
            time.sleep(0.2)
    for path in ("/api/usage", "/api/usage?detail=1", "/api/usage/tray.ps1", "/api/usage/install.ps1"):
        code, _h, body = get(path, owner=False, host="nbh.tail.ts.net")
        check(f"a visitor gets 403 from {path}", code == 403 and b"Board" not in body, str(code))
    code, _h, body = get("/api/usage", owner=True, host="nbh.tail.ts.net")
    d = json.loads(body)
    check("the owner gets the reading from the limits file", code == 200 and d["fh"]["pct"] == 33 and d["sd"]["pct"] == 61 and not d["stale"] and "hist" not in d["fh"], str(d)[:300])
    check("the tray checksum is for this board's address", d["tray"]["sha256"] == hashlib.sha256(bu.tray_script("https://nbh.tail.ts.net")).hexdigest())
    for _ in range(30):
        if os.path.exists(env["BOARD_USAGE_SAMPLES"]):
            break
        time.sleep(0.2)
    sam = bu.load(0, env["BOARD_USAGE_SAMPLES"])
    check("the sampler recorded the reading", len(sam) == 1 and sam[0]["fh"] == 33 and sam[0]["sd"] == 61, str(sam))
    bu._SCAN["at"] = 0
    code, _h, body = get("/api/usage?detail=1", host="nbh.tail.ts.net")
    d = json.loads(body)
    check("detail: history from the samples, token shares from the fake HOME's transcripts",
          code == 200 and len(d["fh"]["hist"]) == 1 and d["tokens"]["day"]["total"] == 1550 and d["tokens"]["fh"]["projects"][0]["name"] == "alpha"
          and isinstance(d["ctx"], list), str(d.get("tokens"))[:300])
    code, h, body = get("/api/usage/tray.ps1", host="nbh.tail.ts.net")
    check("the owner gets the tray script, written for this board, as a download", code == 200 and b"$Board = 'https://nbh.tail.ts.net'" in body and "attachment" in h.get("Content-Disposition", ""))
    code, h, body = get("/api/usage/install.ps1", host="nbh.tail.ts.net")
    check("0.54.0: the PowerShell tray installer is retired (410, no script, no irm|iex)", code == 410 and b"iex" not in body and b"Claude Control for Windows" in body)
    code, _h, _b = get("/api/usage/tray.ps1", host="evil host")
    check("a malformed Host gets no script", code == 400)
    code, _h, _b = get("/api/usage/nope", host="nbh.tail.ts.net")
    check("an unknown usage route is 404", code == 404)
    with open(os.environ["BOARD_CONTROL_AUDIT"]) as f:
        audit = f.read()
    check("script downloads are audited", audit.count("usage-tray") == 1, audit)
    code, _h, body = get("/?demo=1", owner=False)
    check("a visitor's page has no usage sheet", code == 200 and b"boardUsage" not in body)
    code, _h, body = get("/?demo=1")
    for ref in re.findall(rb'(?:src|href)="(/static/[^"]+)"', body):  # the big scripts are hashed files (board_static.py)
        body += get(ref.decode())[2]
    check("the owner's page carries it", code == 200 and b"boardUsage" in body)
finally:
    srv.terminate()
    srv.wait(5)

# permission command for the car (needs[].command): read from fixture pane text
BASH = ["  some output", "", " Bash command", "", "   API_TOKEN=abc123 curl -H 'Authorization: Bearer xyz' https://x.test", "   Call the thing", "",
        " Do you want to proceed?", " \u276f 1. Yes", "   2. No"]
c = bu.permission_command(BASH)
check("Bash prompt: the command, one line, secrets redacted", c and "curl" in c and "abc123" not in c and "xyz" not in c and "API_TOKEN=***" in c, str(c))
c = bu.permission_command([" Edit file", "", "  server/bin/board.py", "", " Do you want to make this edit?", " \u276f 1. Yes"])
check("Edit prompt: the file", c == "server/bin/board.py", str(c))
c = bu.permission_command([" Create file", "  docs/new.md", "", " Do you want to create new.md?", " 1. Yes"])
check("Write prompt: the file", c == "docs/new.md", str(c))
check("no dialog on screen: None", bu.permission_command(["hello", "Bash command", "  ls", "(no question follows)"]) is None and bu.permission_command([]) is None)
check("a long command is cut to 200", len(bu.permission_command([" Bash command", "  " + "x" * 500, " Do you want to proceed?"])) == 200)
R = "\u254c" * 52
REAL = [' Tip: auto mode handles these prompts for you \u2014 choose', ' "switch to auto mode" below', " Create empty test file", R,
        " touch /tmp/claude-1000/cc-prompt-test/car-test.txt", R, " Do you want to proceed?", " \u276f 1. Yes",
        "   2. Yes, and always allow access to", "      /tmp/claude-1000/cc-prompt-test from this project",
        "   3. Yes, and switch to auto mode \u00b7 auto mode handles these", "      prompts for you", "   4. No", " Esc to cancel \u00b7 Tab to amend"]
check("real Bash prompt: the command between the rules", bu.permission_command(REAL) == "touch /tmp/claude-1000/cc-prompt-test/car-test.txt", str(bu.permission_command(REAL)))
check("only a Tip line: None", bu.permission_command([" Tip: auto mode handles these prompts for you \u2014 choose", ' "switch to auto mode" below', " Do you want to proceed?", " \u276f 1. Yes"]) is None)
check("hint right under a header: None", bu.permission_command([" Bash command", " Tip: use auto mode", " Do you want to proceed?", " 1. Yes"]) is None)
c = bu.permission_command([" Desc", R, " git log --oneline", "   --since=yesterday | head", R, " Do you want to proceed?", " 1. Yes"])
check("multi-line command keeps a line-break mark", c == "git log --oneline \u21b5 --since=yesterday | head", str(c))
c = bu.permission_command([" Desc", R, " TOKEN=abc123 curl x", R, " Do you want to proceed?", " 1. Yes"])
check("secret between rules redacted", c == "TOKEN=*** curl x", str(c))
c = bu.permission_command([" Edit file", " server/bin/board.py", R, " @@ -1 +1 @@", " Do you want to make this edit to board.py?", " 1. Yes"])
check("Edit/Write with a diff: the path or None, never an option", c in ("server/bin/board.py", None), str(c))
check("a bad tmux name or missing session gives None", bu.pane_command("bad name;") is None and bu.pane_command("") is None)

check("a command over 200 chars ends in an ellipsis (the car refuses it)", bu._clean("echo " + "a" * 300).endswith("\u2026") and len(bu._clean("echo " + "a" * 300)) <= 200)
check("a short command is untouched", bu._clean("git status") == "git status")

_dash = "\u254c" * 40
_pane = ["Bash command", _dash, "rm -rf /tmp/x", _dash, "git status", _dash, "Do you want to proceed?", "1. Yes"]
check("a command that contains a dashed line is not parsed as its last part", bu.permission_command(_pane) is None, str(bu.permission_command(_pane)))
_fb = ["Bash command", "rm -rf /tmp/x", _dash, "git status", "Do you want to proceed?", "1. Yes"]
check("fallback: a dashed line inside the dialog gives None", bu.permission_command(_fb) is None, str(bu.permission_command(_fb)))

sys.exit(1 if fails else 0)
