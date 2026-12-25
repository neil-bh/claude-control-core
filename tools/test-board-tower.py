#!/usr/bin/env python3
"""Proves the Tower map style's files are whole, small enough and wired in (board_tower.py, server/bin/pwa/tower/).

  * every file the view fetches exists, is what its name says (WebP pictures, JSON numbers) and is in the board's
    static table, so a missing or renamed picture fails here and not as a blank panel on a phone
  * the size budget: everything the view adds, script included, stays under 6 MB (it is far below; the ceiling
    is there so a re-render at a silly resolution is noticed)
  * tower.json holds what the script reads: the camera matrix and rooms of both layouts, the robot sheet's
    frames (and the sheet really is that many cells), the lift's anchor
  * the page carries the Tower button, its canvas CSS, the script (inline: the page's CSP allows nothing else)
    and no outside address; the art is fetched only from /pwa/tower/
  * a throwaway board serves every file with its type, and the pictures are cacheable
No real project, tmux server or live board is involved."""
import json, os, re, struct, subprocess, sys, tempfile, time, urllib.request, socket

HERE = os.path.dirname(os.path.realpath(__file__))
BIN = os.path.join(HERE, "..", "server", "bin")
sys.path.insert(0, BIN)
import board_tower  # noqa: E402

fails = 0
def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1

D = board_tower.DIR
missing = [f for f in board_tower.FILES + ("tower.js",) if not os.path.isfile(os.path.join(D, f))]
check("every Tower file exists", not missing, missing)
extra = sorted(set(os.listdir(D)) - set(board_tower.FILES) - {"tower.js"})
check("nothing unlisted sits in pwa/tower", not extra, extra)
sizes = {f: os.path.getsize(os.path.join(D, f)) for f in os.listdir(D)}
total = sum(sizes.values())
check(f"the view adds under 6 MB in all ({total // 1024} KB)", total < board_tower.BUDGET, sizes)
check("no single picture is over 1.5 MB", all(v < 1.5 * 1048576 for v in sizes.values()), sizes)

def webp_size(path):
    """(w, h) of a WebP (VP8, VP8L or VP8X), read from its header."""
    b = open(path, "rb").read(64)
    if b[:4] != b"RIFF" or b[8:12] != b"WEBP":
        return None
    kind = b[12:16]
    if kind == b"VP8X":
        return 1 + int.from_bytes(b[24:27], "little"), 1 + int.from_bytes(b[27:30], "little")
    if kind == b"VP8L":
        n = struct.unpack("<I", b[21:25])[0]
        return (n & 0x3FFF) + 1, ((n >> 14) & 0x3FFF) + 1
    if kind == b"VP8 ":
        w, h = struct.unpack("<HH", b[26:30])
        return w & 0x3FFF, h & 0x3FFF
    return None

dims = {f: webp_size(os.path.join(D, f)) for f in board_tower.FILES if f.endswith(".webp")}
check("every picture is a WebP", all(dims.values()), dims)
M = json.load(open(os.path.join(D, "tower.json")))
check("tower.json: both layouts, the robots and the lift", all(k in M for k in ("wide", "tall", "robots", "lift")), list(M))
for kind in ("wide", "tall"):
    L = M[kind]
    check(f"{kind}: camera matrix, rooms for all four states, shaft, pads",
          all(k in L["m"] for k in "oxyz") and set(L["rooms"]) == {"control", "workshop", "lounge", "dock"}
          and len(L["shaft"]) == 2 and L["pads"]["n"] >= 3 and L["floors"] >= 2, L)
    for theme in ("day", "night"):
        check(f"{kind} {theme}: the picture is the size the numbers were measured on",
              dims.get(f"tower-{kind}-{theme}.webp") == (L["w"], L["h"]), (dims.get(f"tower-{kind}-{theme}.webp"), L["w"], L["h"]))
R = M["robots"]
need = {"stand", "sleep", "cheer", "crate"} | {f"walk{i}" for i in range(8)} | {f"carry{i}" for i in range(8)} | \
       {f"work{i}" for i in range(6)} | {f"wave{i}" for i in range(6)}
check("the robot sheet has every pose the script asks for", need <= set(R["frames"]), sorted(need - set(R["frames"])))
rows = -(-len(R["frames"]) // R["cols"])
want = (R["cols"] * R["cell"][0], rows * R["cell"][1])
check("the robot sheet, its light pass and its wear pass are the same grid of cells", dims.get("robots.webp") == want and dims.get("robots-glow.webp") == want and dims.get("robots-wear.webp") == want, (dims.get("robots.webp"), dims.get("robots-glow.webp"), dims.get("robots-wear.webp"), want))
G = M.get("gemini", {})
check("Gemini's sheet has CC's poses in CC's cell, with a chest spot (or none) for each", G.get("frames") == R["frames"] and G.get("cell") == R["cell"]
      and len(G.get("chest", [])) == len(R["frames"]) and G["chest"][0], G.get("chest", [])[:3])
check("Gemini's sheet and its light pass are that grid", dims.get("gemini.webp") == want and dims.get("gemini-glow.webp") == want, (dims.get("gemini.webp"), dims.get("gemini-glow.webp")))
B = M.get("boss", {})
need_b = {"idle0", "idle1", "idle2", "cheer0", "cheer3", "facepalm0", "facepalm1"} | {f"walk{i}" for i in range(8)} | {f"conduct{i}" for i in range(8)} | \
         {f"tablet{i}" for i in range(4)} | {f"watch{i}" for i in range(3)} | {f"point{i}" for i in range(3)} | {f"phone{i}" for i in range(4)} | \
         {f"alarm{i}" for i in range(6)} | {f"coffee{i}" for i in range(4)}
check("the boss sheet has every pose the script asks for (idle, walk, tablet, watch, point, conduct, phone, alarm, facepalm, cheer, coffee)",
      need_b <= set(B.get("frames", [])), sorted(need_b - set(B.get("frames", []))))
b_rows = -(-len(B.get("frames", [])) // B.get("cols", 8))
b_want = (B.get("cols", 8) * B.get("cell", [0, 0])[0], b_rows * B.get("cell", [0, 0])[1])
check("the boss sheet is one grid of cells, its anchor inside the cell, and weighs under 400 KB",
      dims.get("boss.webp") == b_want and 0 < B["anchor"][0] < B["cell"][0] and 0 < B["anchor"][1] < B["cell"][1]
      and os.path.getsize(os.path.join(D, "boss.webp")) < 400 * 1024, (dims.get("boss.webp"), b_want))
check("the lift picture matches its numbers", dims.get("lift.webp") == (M["lift"]["w"], M["lift"]["h"]), (dims.get("lift.webp"), M["lift"]))

js = open(os.path.join(D, "tower.js"), encoding="utf-8").read()
check("the script asks for no outside address", not re.search(r"https?://", js))
check("the script uses no WebGL", not re.search(r"getContext\('(?!2d')", js) and "getContext('2d')" in js and "THREE" not in js)
check("the script's frame names are all on the sheet", all(n.rstrip("'") in R["frames"] or n in ("walk", "carry", "work", "wave") for n in re.findall(r"name='([a-z]+)'", js)), re.findall(r"name='([a-z]+)'", js))
check("the owner is drawn as part of the workforce (figure, frame, bubble, tooltip, no click)", all(k in js for k in ("function drawOwner", "boardMe", "waiting", "ownerTip", "function atOwner")) and "waiting on you" in js)
check("the boss is drawn from boss.webp and every move the script names is on the sheet",
      "bsprite(" in js and "img('boss')" in js and all(m + "0" in "".join(B.get("frames", [])) or m + "0" in B.get("frames", []) or m == "pace"
                                                       for m in re.findall(r"'([a-z]+)'", re.search(r"PLAN=\{(.*?)\};", js, re.S).group(1))),
      re.search(r"PLAN=\{(.*?)\};", js, re.S).group(1)[:200])
check("the Tower no longer uses the profile picture (no avatar fetch, no initials badge)", "/api/avatar" not in js and "meImg" not in js and "meInit" not in js and "initials" not in js)
check("name tags shorten by words, the roof sign is drawn whole on the tall building, a small tower names robots that need you", all(k in js for k in ("function fit(", "function roofSign(", "hot=s.state==='needs-input'")))
check("robots wear a colour: the wear pass is loaded, multiplied with the session's or helper's colour and laid over the robot",
      all(k in js for k in ("img('robots-wear')", "function wearing(", "function wearCol(", "'multiply'", "'destination-in'")) and "wearCol(s))" in js)
check("TOWER_JS is the script, inline", board_tower.TOWER_JS.startswith("<script>") and "window.boardTower=" in board_tower.TOWER_JS and "</script>" == board_tower.TOWER_JS[-9:])

# a throwaway board serves the page and the files
home = tempfile.mkdtemp(prefix="tower-test-", dir=os.environ.get("TMPDIR") or None)
os.makedirs(os.path.join(home, ".claude", "sessions"))
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
env = dict(os.environ, HOME=home, BOARD_NO_PUSH="1", BOARD_USAGE_SAMPLER="0", CLAUDE_ACTIVITY_DIR=os.path.join(home, "act"), TMUX_TMPDIR=os.path.join(home, "tmux"))
srv = subprocess.Popen([os.path.join(BIN, "board"), "--serve", f"127.0.0.1:{port}"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    base = f"http://127.0.0.1:{port}"
    page = ""
    for _ in range(60):
        try:
            page = urllib.request.urlopen(base + "/?demo=1&sky=tower", timeout=5).read().decode()
            break
        except Exception:
            time.sleep(0.2)
    check("the page has the Tower button beside Orbits and Office", 'data-sky="orbits"' in page and 'data-sky="office"' in page and 'data-sky="tower">Tower<' in page)
    check("the page carries the Tower script and its canvas rules", "window.boardTower=" in page and "#skyb.tower #tower{display:block}" in page and ".tw-sr{" in page)
    check("the page loads no script by address", not re.search(r"<script[^>]+src=", page))
    types = {"tower.json": "application/json"}
    bad = []
    for f in board_tower.FILES:
        try:
            r = urllib.request.urlopen(f"{base}/pwa/tower/{f}?v=test", timeout=10)
            body = r.read()
            ok = r.status == 200 and len(body) == sizes[f] and r.headers.get("Content-Type", "").startswith(types.get(f, "image/webp"))
            if f.endswith(".webp"):
                ok = ok and "max-age" in r.headers.get("Cache-Control", "")
            if not ok:
                bad.append((f, r.status, len(body), r.headers.get("Content-Type"), r.headers.get("Cache-Control")))
        except Exception as e:
            bad.append((f, str(e)))
    check("the board serves every Tower file, typed, the pictures cacheable", not bad, bad)
    try:
        urllib.request.urlopen(f"{base}/pwa/tower/../../board", timeout=5)
        stray = True
    except Exception:
        stray = False
    check("nothing outside the listed files is served from there", not stray)
finally:
    srv.kill()
print("FAILED" if fails else "all passed")
sys.exit(1 if fails else 0)
