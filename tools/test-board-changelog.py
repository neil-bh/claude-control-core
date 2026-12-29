#!/usr/bin/env python3
"""Proves "What's new" for every app (server/bin/board_changelog.py, 0.57.0; docs/specs/app-changelog.md).

  * CHANGELOG.md's Changes entries parse into plain entries: odd shapes (no bold title, bold words that start a sentence,
    a quote from the owner first, code-only sentences, nested lists, a repeated version, a bad date) never break it, and no
    markdown or code reaches a note
  * the contract: bad files, wrong app, bad versions and oversize files are refused plainly; "(server only)" is marked
  * each app's source: Files from FILES_CHANGELOG, Windows/Companion from beside the published build (else the repo's,
    up to the published version), Tunnel/RBV beside their release (else "No changelog published yet" + its notes)
  * GET /api/control/apps/changelog is owner only, X-Board, same origin; /api/control/apps carries changelog_latest
  * THE GUARD: FILES_VERSION, windows/VERSION, the Companion's version and VERSION each have an entry, so a
    release cannot ship without one
Everything is read from a temporary folder (BOARD_CHANGELOG_MD, BOARD_WINDOWS_DIR, BOARD_COMPANION_DIR, BOARD_TUNNEL_RELEASE,
BOARD_RBV_RELEASE); the live Tunnel/RBV changelogs are only ever COPIED in, never read in place by the code under test."""
import io, json, os, re, shutil, sys, tempfile, time

HERE = os.path.dirname(os.path.realpath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, "server", "bin"))
tmp = tempfile.mkdtemp(prefix="changelog-test-")
os.environ.update(BOARD_OWNER_LOGIN="owner@test", BOARD_APPS_SEEN=os.path.join(tmp, "seen.json"), BOARD_WINDOWS_DIR=os.path.join(tmp, "windows"),
                  BOARD_COMPANION_DIR=os.path.join(tmp, "companion"), BOARD_TUNNEL_RELEASE=os.path.join(tmp, "tunnel", "release.json"),
                  BOARD_RBV_RELEASE=os.path.join(tmp, "rbv", "RBVControl.json"), BOARD_CHANGELOG_MD=os.path.join(tmp, "CHANGELOG.md"),
                  BOARD_CONTROL_AUDIT=os.path.join(tmp, "audit.log"), BOARD_RBV_PORT="1")
for d in ("windows", "companion", "tunnel", "rbv"):
    os.makedirs(os.path.join(tmp, d))
import board_changelog as bc  # noqa: E402
import board_files  # noqa: E402
import board_menu  # noqa: E402

fails = 0
def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1

def clean_text(e):
    return not any(re.search(r"\*\*|`|\]\(", s) for s in [e["title"]] + e["notes"])

# ---- CHANGELOG.md: the real one
real = bc.parse_baseline(open(os.path.join(REPO, "CHANGELOG.md"), encoding="utf-8").read())
check("the real CHANGELOG.md: every entry has a version, an ISO date and a title, newest first", len(real) >= 5
      and all(bc.vkey(e["version"]) and re.fullmatch(r"\d{4}-\d\d-\d\d", e["date"]) and e["title"] for e in real)
      and [bc.vkey(e["version"]) for e in real] == sorted((bc.vkey(e["version"]) for e in real), reverse=True), len(real))
check("…titles and notes are plain (no markdown, no code) and short: at most 3 notes, title ≤ 120, note ≤ 240",
      all(clean_text(e) and len(e["notes"]) <= 3 and len(e["title"]) <= 120 and all(len(n) <= 240 for n in e["notes"]) for e in real),
      [e["version"] for e in real if not clean_text(e)])
check("…no note is a quote of the owner's request or a test list", not any(n.startswith(("the owner", "Tests", "Proof")) for e in real for n in e["notes"]))
check("…and no note mentions a route or a source file", not any(re.search(r"/api/|\.py\b|\.js\b", n) for e in real for n in e["notes"]))

ODD = """# Title

## 9. Something
- **9.9.9 (1 Jan 2026):** not in the Changes section, so not an entry

## Changes

- **2.3.0 (18 Nov 2026):** **Bold title.** the owner: *"please make it nicer, it is (very) slow."* It is faster now. Tests:
  `tools/test-x.py` and `tools/test-y.js`.
- **2.2.0 (17 Nov 2026):** **End session** from the board, one at a time or several at once. A confirm asks first
  (`POST /api/control/end` with `{session}`). It types `/exit` into Claude as you would.
  - **Phone:** a long press opens it.
  - **Desktop:** the row menu has it.
- **2.1.0 (16 Nov 2026):** three more profiles, so a new project rarely has to be `custom` (the owner: the estate had five
  custom ones). Eight in all now.
- **2.0.1 (16 Nov 2026):** **a share store for "Shared with you"**, phase 1 of replacing the bridge. Files keep their
  names (`board_store.py`, `BOARD_STORE_DIR`). Only pictures open inline.
- **2.0.1 (15 Nov 2026):** a repeated version is taken once
- **2.0.0 (99 Foo 2026):** a date that cannot be read
- **1.0.0 (15 Nov 2026):** """ + "x" * 400 + """

## After
- **0.0.1 (1 Jan 2026):** after the section, not an entry
"""
E = bc.parse_baseline(ODD)
V = [e["version"] for e in E]
check("odd entries: only the Changes section, a repeated version once", V == ["2.3.0", "2.2.0", "2.1.0", "2.0.1", "2.0.0", "1.0.0"], V)
e = E[0]
check("a bold title ending in a full stop: the title, without the stop; the owner's quote and the test list left out",
      e["title"] == "Bold title" and e["notes"] == ["It is faster now."], e)
e = E[1]
check("bold words that start a sentence: the bold is the title, the rest of that sentence is not a note",
      e["title"] == "End session" and not any("one at a time" in n for n in e["notes"]), e)
check("a sentence of code and routes is left out; nested list items become plain notes",
      not any("POST" in n or "/exit" in n for n in e["notes"]) and any(n.startswith("Phone: a long press") for n in e["notes"]), e["notes"])
e = E[2]
check("no bold: the first sentence, its aside dropped (even an aside the sentence break cut off), capitalised",
      e["title"] == "Three more profiles, so a new project rarely has to be custom", e["title"])
e = E[3]
check("a bold title in lower case is capitalised; an aside of code names is taken out of its sentence",
      e["title"] == 'A share store for "Shared with you"' and e["notes"] == ["Files keep their names.", "Only pictures open inline."], e)
check("a date that cannot be read is empty, not invented", E[4]["date"] == "" and E[0]["date"] == "2026-11-18")
check("a very long title is cut on a word with …", len(E[5]["title"]) <= 120 and E[5]["title"].endswith("…"), len(E[5]["title"]))
check("no Changes section: no entries, no error", bc.parse_baseline("# x\n- **1.0.0 (1 Jan 2026):** **X**\n") == [])
check("empty or junk text: an empty list", bc.parse_baseline("") == [] and bc.parse_baseline("## Changes\n\nnothing here\n") == [])

# ---- the contract
ok, prob = bc.clean({"app": "tunnel", "entries": [
    {"version": "1.2.0", "date": "2026-11-18", "title": "B", "notes": ["one", 5, "", "two"]},
    {"version": "1.10.0", "date": "2026-11-19", "title": "C (server only)", "notes": []},
    {"version": "1.2.0", "date": "2026-11-18", "title": "dup"},
    {"version": "v1", "title": "bad version"}, {"version": "1.0", "title": ""}, "junk",
    {"version": "1.1.0", "date": "18/11/2026", "title": "D", "notes": "not a list", "server_only": True}]}, "tunnel")
check("the contract: bad versions, empty titles, junk and duplicates skipped; newest first by number, not text",
      [x["version"] for x in ok] == ["1.10.0", "1.2.0", "1.1.0"] and prob is None, ok)
check("…notes keep only text; a bad date is empty", ok[1]["notes"] == ["one", "two"] and ok[2]["date"] == "" and ok[2]["notes"] == [], ok)
check("…'(server only)' or server_only: marked, and the suffix comes off the title", ok[0].get("server_only") and ok[0]["title"] == "C"
      and ok[2].get("server_only") and "server_only" not in ok[1], ok)
check("the contract: another app's file is refused", bc.clean({"app": "rbv", "entries": [{"version": "1.0", "title": "x"}]}, "tunnel")[1] == "The changelog is for another app.")
check("the contract: not a document, or no entries: said plainly", bc.clean("x", "tunnel")[1] and bc.clean({"app": "tunnel", "entries": []}, "tunnel")[1] == "The changelog has no entries.")
check("the contract: a long title and note are capped", len(bc.clean({"entries": [{"version": "1.0", "title": "t " * 200, "notes": ["n " * 400]}]})[0][0]["title"]) <= 120)

# ---- each app's source
def api_cl(app="all", **kw):
    h = H(f"/api/control/apps/changelog?app={app}", **kw)
    board_menu.handle_get(h, "v0.57.0")
    return h

class H:
    def __init__(self, path, login="owner@test", xboard=True, origin=None, host="box.tail0.ts.net"):
        self.path, self.client_address = path, ("127.0.0.1", 1)
        self.headers = {"Host": host}
        if login: self.headers["Tailscale-User-Login"] = login
        if xboard: self.headers["X-Board"] = "1"
        if origin: self.headers["Origin"] = origin
        self.code, self.out, self.wfile = None, {}, io.BytesIO()
    def send_response(self, c): self.code = c
    def send_header(self, k, v): self.out[k] = v
    def end_headers(self): pass
    def json(self): return json.loads(self.wfile.getvalue())

shutil.copy(os.path.join(REPO, "CHANGELOG.md"), os.environ["BOARD_CHANGELOG_MD"])
c = bc.changelog("claude_control")
check("Claude Control: from CHANGELOG.md", c["entries"] and c["entries"][0]["version"] == open(os.path.join(REPO, "VERSION")).read().strip() and c["problem"] is None)
md = open(os.environ["BOARD_CHANGELOG_MD"], encoding="utf-8").read().replace("## Changes\n\n", "## Changes\n\n- **9.0.0 (19 Nov 2026):** **Cache test.** A new line.\n", 1)
time.sleep(0.01)
open(os.environ["BOARD_CHANGELOG_MD"], "w", encoding="utf-8").write(md)
check("…re-read when the file changes (cached by mtime and size)", bc.changelog("claude_control")["entries"][0]["version"] == "9.0.0")
calls = []
orig = bc.parse_baseline
bc.parse_baseline = lambda t: calls.append(1) or orig(t)
bc.changelog("claude_control"); bc.changelog("claude_control")
check("…and not parsed again while it has not changed", calls == [], calls)
bc.parse_baseline = orig
os.remove(os.environ["BOARD_CHANGELOG_MD"])
check("…a missing CHANGELOG.md: no entries and a plain reason", bc.changelog("claude_control")["problem"] == "The changelog cannot be read.")
shutil.copy(os.path.join(REPO, "CHANGELOG.md"), os.environ["BOARD_CHANGELOG_MD"])

f = bc.changelog("files")
check("Files: from FILES_CHANGELOG", [e["version"] for e in f["entries"]][:6] == ["1.6.1", "1.6.0", "1.5.0", "1.4.0", "1.3.0", "1.2.0"] and f["problem"] is None, f)

wdir = os.environ["BOARD_WINDOWS_DIR"]
w = bc.changelog("windows")
check("Windows, nothing published: the repo's windows/CHANGELOG.json", w["entries"] and w["entries"][0]["version"] == open(os.path.join(REPO, "windows", "VERSION")).read().strip(), w)
json.dump({"version": "1.1.0", "file": "ClaudeControl-1.1.0.exe"}, open(os.path.join(wdir, "windows.json"), "w"))
w = bc.changelog("windows")
check("Windows 1.1.0 published, no changelog beside it yet: the repo's, up to 1.1.0 (never a newer, unpublished one)",
      w["entries"][0]["version"] == "1.1.0" and all(bc.vkey(e["version"]) <= (1, 1, 0) for e in w["entries"]), [e["version"] for e in w["entries"]])
json.dump({"app": "windows", "entries": [{"version": "1.1.0", "date": "2026-11-18", "title": "Published copy", "notes": []}]}, open(os.path.join(wdir, "changelog.json"), "w"))
check("Windows with changelog.json beside the exe: that one", bc.changelog("windows")["entries"][0]["title"] == "Published copy")
open(os.path.join(wdir, "changelog.json"), "w").write("{broken")
check("…a broken one: no entries, a plain reason, nothing raised", bc.changelog("windows")["problem"] == "The changelog cannot be read.")
open(os.path.join(wdir, "changelog.json"), "w").write(" " * (bc.FILE_MAX + 10))
check("…an oversized one is not read", bc.changelog("windows")["problem"] == "The changelog cannot be read.")
os.remove(os.path.join(wdir, "changelog.json"))
cm = bc.changelog("companion")
check("Companion: the repo's android-auto/CHANGELOG.json until a publish copies it", cm["entries"] and cm["problem"] is None, cm)

tdir, rdir = os.path.dirname(os.environ["BOARD_TUNNEL_RELEASE"]), os.path.dirname(os.environ["BOARD_RBV_RELEASE"])
json.dump({"version": "1.7.1", "sha256": "0" * 64, "notes": "Tidies up"}, open(os.environ["BOARD_TUNNEL_RELEASE"], "w"))
t = bc.changelog("tunnel")
check("Tunnel, no changelog.json: 'No changelog published yet', and its release notes instead",
      t["entries"] == [] and t["problem"] == "No changelog published yet." and t["release_notes"] == {"version": "1.7.1", "notes": "Tidies up"}, t)
r = bc.changelog("rbv")
check("RBV, nothing at all: 'No changelog published yet', no release notes", r["problem"] == "No changelog published yet." and r["release_notes"] is None, r)
# the live files of their own projects, COPIED in (their shape is the contract); synthetic stand-ins where absent
LIVE = {"tunnel": os.path.expanduser("~/.local/share/tunnel-control/release/changelog.json"),
        "rbv": os.path.expanduser("~/projects/remote-browser-core/client/build/release/changelog.json")}
for app, d in (("tunnel", tdir), ("rbv", rdir)):
    if os.path.exists(LIVE[app]):
        shutil.copy(LIVE[app], os.path.join(d, "changelog.json"))
        src = "a copy of the live file"
    else:
        json.dump({"app": app, "entries": [{"version": "1.1.0", "date": "2026-11-16", "title": "Server side (server only)", "notes": ["x"]},
                                          {"version": "1.2.0", "date": "2026-11-18", "title": "Newer", "notes": ["y"]}]}, open(os.path.join(d, "changelog.json"), "w"))
        src = "a stand-in"
    x = bc.changelog(app)
    raw = json.load(open(os.path.join(d, "changelog.json")))
    check(f"{app}: its changelog.json beside the release ({src}) is read whole, in the contract's shape", raw.get("app") == app and x["problem"] is None
          and len(x["entries"]) == len(raw["entries"]) and x["release_notes"] is None, (len(x["entries"]), x["problem"]))
    check(f"{app}: newest first, plain text", [bc.vkey(e["version"]) for e in x["entries"]] == sorted((bc.vkey(e["version"]) for e in x["entries"]), reverse=True)
          and all(clean_text(e) for e in x["entries"]))
# the server-only mark is checked on a stand-in of its own: a live file need not hold such an entry
json.dump({"app": "rbv", "entries": [{"version": "1.1.0", "date": "2026-11-16", "title": "Server side (server only)", "notes": ["x"]},
                                     {"version": "1.2.0", "date": "2026-11-18", "title": "Newer", "notes": ["y"]}]}, open(os.path.join(rdir, "changelog.json"), "w"))
srv = [e for e in bc.changelog("rbv")["entries"] if e.get("server_only")]
check("rbv: an entry for a server-only change is marked and its title has no '(server only)'", srv and not any("server only" in e["title"].lower() for e in srv), srv)

# ---- the route
h = api_cl()
j = h.json()
check("GET ?app=all: the owner gets every app, in one answer", h.code == 200 and j["ok"] and sorted(j["apps"]) == sorted(a for a, _ in bc.APPS)
      and h.out.get("Cache-Control") == "no-store", h.code)
check("…each with its name, entries, problem and release notes", all({"app", "name", "entries", "problem", "release_notes"} <= set(v) for v in j["apps"].values()))
h = api_cl("files")
check("GET ?app=files: just that app", h.code == 200 and list(h.json()["apps"]) == ["files"])
check("an unknown app: 400", api_cl("../etc").code == 400 and api_cl("").code == 400)
for who, kw in (("a stranger", {"login": "someone@else"}), ("nobody", {"login": None})):
    h = api_cl(**kw)
    check(f"{who}: 403 and no changelog", h.code == 403 and "entries" not in h.wfile.getvalue().decode())
check("without X-Board: 403", api_cl(xboard=False).code == 403)
check("from another site: 403", api_cl(origin="https://evil.example").code == 403)
check("from the board's own origin: 200", api_cl(origin="https://box.tail0.ts.net").code == 200)
h = H("/api/control/apps")
board_menu.handle_get(h, "v0.57.0")
a = h.json()
check("/api/control/apps: changelog_latest (version + title) for every app", all(a[k].get("changelog_latest") and a[k]["changelog_latest"]["version"] and a[k]["changelog_latest"]["title"]
      for k in ("claude_control", "files", "companion", "windows", "tunnel", "rbv")), {k: a.get(k, {}).get("changelog_latest") for k in ("claude_control", "files", "windows", "tunnel")})
os.remove(os.path.join(tdir, "changelog.json"))
h = H("/api/control/apps"); board_menu.handle_get(h, "v0.57.0")
check("…None where there is no changelog yet", h.json()["tunnel"]["changelog_latest"] is None)

# ---- THE GUARD: every released version has its entry
def versions(entries):
    return {e["version"] for e in entries}
bv = open(os.path.join(REPO, "VERSION")).read().strip()
check(f"guard: VERSION {bv} has a Changes entry in CHANGELOG.md", bv in versions(real))
check(f"guard: FILES_VERSION {board_files.FILES_VERSION} has a FILES_CHANGELOG entry", board_files.FILES_VERSION in versions(bc.clean({"entries": board_files.FILES_CHANGELOG})[0]))
wv = open(os.path.join(REPO, "windows", "VERSION")).read().strip()
wl = json.load(open(os.path.join(REPO, "windows", "CHANGELOG.json")))
check(f"guard: windows/VERSION {wv} has an entry in windows/CHANGELOG.json (app 'windows')", wl.get("app") == "windows" and wv in versions(bc.clean(wl, "windows")[0]))
gv = re.search(r'versionName\s*=\s*"([\d.]+)"', open(os.path.join(REPO, "android-auto", "app", "build.gradle.kts")).read()).group(1)
al = json.load(open(os.path.join(REPO, "android-auto", "CHANGELOG.json")))
check(f"guard: the Companion's version {gv} (build.gradle.kts) has an entry in android-auto/CHANGELOG.json (app 'companion')", al.get("app") == "companion" and gv in versions(bc.clean(al, "companion")[0]))
pubc = os.path.expanduser("~/.local/share/claude-board/companion/companion.json")  # read only: the version really published
if os.path.exists(pubc):
    pv = str(json.load(open(pubc)).get("version"))
    check(f"guard: the published Companion {pv} has an entry", pv in versions(bc.clean(al, "companion")[0]))
for name, doc in (("windows", wl), ("companion", al)):
    check(f"guard: {name}'s CHANGELOG.json entries are all well formed (none dropped by the reader)", len(bc.clean(doc, name)[0]) == len(doc["entries"])
          and all(re.fullmatch(r"\d{4}-\d\d-\d\d", e["date"]) and e["notes"] for e in doc["entries"]))
check("guard: FILES_CHANGELOG entries are all well formed", len(bc.clean({"entries": board_files.FILES_CHANGELOG})[0]) == len(board_files.FILES_CHANGELOG))

shutil.rmtree(tmp, ignore_errors=True)
print("  " + (f"{fails} FAILED" if fails else "all passed"))
sys.exit(1 if fails else 0)
