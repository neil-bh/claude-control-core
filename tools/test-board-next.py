#!/usr/bin/env python3
"""Claude Control 0.28.0, the parts that can be proved without a browser.

The live stream now sends changes, not whole snapshots: this drives a run of changing snapshots through the
server's own message builder, applies each message the way the page does, and requires the page's copy to equal
the full snapshot every time (it must be able to say NO: a dropped session, a re-ordered list, a rewritten
history tail and a feed that changed in the middle are all in the run). Also: the page carries the new layer
for everyone and the controls only for the owner; the security header is unchanged; focus mode's reply text is
only added when asked for."""
import copy, importlib.machinery, importlib.util, json, os, random, sys, tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
BIN = os.path.join(HERE, "..", "server", "bin")
sys.path.insert(0, BIN)
argv, sys.argv = sys.argv, ["board"]
ld = importlib.machinery.SourceFileLoader("board", os.path.join(BIN, "board"))
b = importlib.util.module_from_spec(importlib.util.spec_from_loader("board", ld)); ld.exec_module(b)
sys.argv = argv
import board_speech  # noqa: E402

fails = 0
def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1


def page_take(S, data):
    """What the page's take() does with one stream message (board: `function take`)."""
    data = json.loads(json.dumps(data))  # as it arrives: over the wire
    old = {s["id"]: s for s in (S or {}).get("sessions", [])}
    if data.get("d"):
        ch = {s["id"]: s for s in data.get("sessions", [])}
        lst = [ch.get(i) or old.get(i) for i in data["order"]]
        assert all(lst), "a delta named a session the page never had"
        full = {**S, **data, "sessions": lst}
        full.pop("d"); full.pop("order")
        if "events_h" in full:
            fresh, n = full.pop("events_h")
            full["events"] = (fresh + S["events"])[:n]
        data = full
    for s in data["sessions"]:
        p = old.get(s["id"], {})
        for k in ("spans", "spark"):
            t = s.pop(k + "_t", None)
            if t:
                base = p.get(k, [])
                s[k] = (base[:max(0, len(base) - t[0])] + t[1])[-700:]
            elif k not in s:
                s[k] = p.get(k, [])
    return data


def same(page, full):
    """The page may hold older history than the server still sends; everything else must be identical."""
    if [s["id"] for s in page["sessions"]] != [s["id"] for s in full["sessions"]]:
        return "session order"
    for k in full:
        if k != "sessions" and page.get(k) != full[k]:
            return k
    for ps, fs in zip(page["sessions"], full["sessions"]):
        for k, v in fs.items():
            if k in ("spans", "spark"):
                if v and ps[k][-len(v):] != v:
                    return f"{fs['id']} {k}"
            elif ps.get(k) != v:
                return f"{fs['id']} {k}"
    return ""


rnd = random.Random(7)
snap = b.snapshot(demo=True, now=1_800_000_000)
pub = json.loads(json.dumps({k: v for k, v in snap.items() if not k.startswith("_")}))
sent, seen, page, sizes, bad = {}, {}, None, [], ""
for step in range(40):
    pub = copy.deepcopy(pub)
    pub["now"] += 2
    ss = pub["sessions"]
    s = rnd.choice(ss)
    s["ctx_n"] += rnd.randint(0, 900)                                   # one session moves on
    if step % 3 == 0 and s["spark"]:
        s["spark"][-1][1] += 50                                         # the open 5-minute bucket grows
    if step % 5 == 0:
        s["spark"].append([s["spark"][-1][0] + 300 if s["spark"] else 0, 10, s["ctx_n"]])
        s["spark"] = s["spark"][-288:]                                  # the oldest bucket falls off
    if step % 4 == 0:
        s["spans"].append([pub["now"] - 30, pub["now"], "work", "x"])
        s["spans"] = s["spans"][-400:]
    if step % 7 == 0:
        pub["events"] = ([{"id": f"e{step}", "ts": pub["now"], "project": s["project"], "kind": "stop", "text": "t"}] + pub["events"])[:60]
    if step == 11:
        pub["events"][5] = dict(pub["events"][5], text="rewritten in the middle")   # not a pure prepend: must go whole
    if step == 13:
        ss.reverse()                                                    # states changed: a new order
    if step == 17:
        gone = ss.pop()                                                 # a session ended
    if step == 23:
        ss.append(gone)                                                 # and came back
    if step == 29:
        s["spans"] = s["spans"][:-3] + [[1, 2, "work", "history rewritten"]]         # not a tail change
    msg = b.stream_message(sent, seen, pub)
    sizes.append(len(json.dumps(msg, separators=(",", ":"))))
    page = page_take(page, msg)
    bad = bad or same(page, pub)
check("stream: the page's copy equals the full snapshot after every one of 40 changing messages", not bad, bad)
check("stream: the first message is whole and not marked as a delta", sizes[0] > 50_000 and "d" not in b.stream_message({}, {}, pub))
check("stream: later messages are a fraction of a snapshot", sorted(sizes[1:])[len(sizes) // 2] < sizes[0] / 20,
      f"first {sizes[0]}, median after {sorted(sizes[1:])[len(sizes) // 2]}")
quiet = b.stream_message(sent, seen, copy.deepcopy(pub))
check("stream: nothing changed sends no session and no feed", quiet.get("d") == 1 and quiet["sessions"] == [] and "events" not in quiet and "events_h" not in quiet)
# the feed gains an event (sent as a head), then loses it again: the page must not keep it
ev = lambda i: {"id": i, "ts": 1, "project": "p", "kind": "stop", "text": i}
A = [ev("a"), ev("b"), ev("c")]
base = {"now": 1, "kpi": {}, "sessions": [], "events": A}
sent2, seen2, pg = {}, {}, None
steps = [A, [ev("x")] + A, A, [ev("x")] + A, [ev("y"), ev("x")] + A, A]
ok, heads = True, 0
for evs in steps:
    m = b.stream_message(sent2, seen2, dict(base, events=evs))
    heads += "events_h" in m
    pg = page_take(pg, m)
    ok = ok and pg["events"] == evs
check("stream: a feed that gains an event and loses it again stays equal on the page (A, x+A, A, x+A, yx+A, A)", ok and heads == 3, f"heads {heads}")
check("list_tail: a changed tail is sent as a tail", b.list_tail([[1, 1], [2, 2], [3, 3]], [[1, 1], [2, 2], [3, 9], [4, 1]], 2) == [1, [[3, 9], [4, 1]]])
check("list_tail: rewritten history is refused (sent whole)", b.list_tail([[1, 1], [2, 2], [3, 3], [4, 4]], [[1, 1], [2, 9], [3, 3], [4, 4]], 2) is None)
check("list_head: new events on top", b.list_head([3, 2, 1], [5, 4, 3, 2]) == [[5, 4], 4])
check("list_head: a change lower down is refused (sent whole)", b.list_head([3, 2, 1], [4, 3, 9, 1]) is None)

# ---- the page ----
html = b.render_html(snap, 15, live=True)
check("page: placeholders all filled", "__NEXT" not in html and "__BOOT__" not in html and "__VER__" not in html)
check("page: the layer for everyone is in it (palette, focus mode, toasts, phone bar)",
      all(x in html for x in ('id="pal"', "boardFocus", "boardToast", "#nav{", "#needbar")) or all(x in html for x in ("box.id='pal'", "boardFocus", "boardToast", "#nav{", "#needbar")))
check("page: no owner control code without the owner", "boardControl=" not in html and "/api/control/prompt" not in html)
check("page: nothing is fetched from another site", not any(x in html for x in ('src="http', "src='http", 'href="http', "@import", "url(http")))
check("page: still works without scripts (the plain view is in the page)", 'id="fallback"' in html and "<noscript>" in html)
check("page: reduced motion and higher contrast are honoured", "prefers-reduced-motion:reduce" in html and "prefers-contrast:more" in html)
src = open(os.path.join(BIN, "board"), encoding="utf-8").read()
CSP = ("\"default-src 'none'; script-src 'self' 'unsafe-inline'; \"\n                                 \"style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-src 'self'; "
       "img-src data: blob: 'self'; media-src 'self' blob:; font-src 'self'; manifest-src 'self'; worker-src 'self'; base-uri 'none'; form-action 'none'\"")
check("security header unchanged: no eval, no outside sources", CSP in src)
nxt = open(os.path.join(BIN, "board_next.py"), encoding="utf-8").read()
check("the new layer never talks to the network itself", "fetch(" not in nxt and "XMLHttpRequest" not in nxt and "EventSource" not in nxt)

# ---- focus mode's reply text: only for the asking, only through the owner-only route ----
tmp = tempfile.mkdtemp(prefix="board-next-")
tp = os.path.join(tmp, "t.jsonl")
with open(tp, "w") as f:
    f.write(json.dumps({"type": "user", "timestamp": "2026-11-17T03:00:00Z", "message": {"role": "user", "content": "How did it go?"}}) + "\n")
    f.write(json.dumps({"type": "assistant", "timestamp": "2026-11-17T03:00:05Z", "message": {"stop_reason": "end_turn", "content": [{"type": "text", "text": "The build passed in 42 seconds."}]}}) + "\n")
code, out = board_speech.prepare("zz-test", lambda s: tp, peek=True)
check("speak peek: no reply text unless asked", code == 200 and out.get("ok") and "text" not in out)
code, out = board_speech.prepare("zz-test", lambda s: tp, peek=True, text=True)
check("speak peek with text: the reply focus mode shows", code == 200 and out.get("text") == "The build passed in 42 seconds.")
code, out = board_speech.prepare("bad name;", lambda s: tp, peek=True, text=True)
check("speak peek with text: a bad session name is still refused", code == 400 and "text" not in out)

# ---- efficiency pass: the faster page build, caches and lookups must answer exactly as the old code did ----
import time as _time
import board_companion, board_updatebar, board_ask, board_usage  # noqa: E402

def old_render_html(snap, history=0, live=False):
    public = {k: v for k, v in snap.items() if not k.startswith("_")}
    public["live"] = bool(live)
    boot = b.board_store.script_json(public, ensure_ascii=False, separators=(",", ":"))
    return (b.PAGE.replace("__NOSCRIPT__", "<noscript><meta http-equiv='refresh' content='10'></noscript>" if live else "")
            .replace("__FALLBACK__", b.fallback_html(snap["_rows"], snap["_finished"], history, snap["now"]))
            .replace("__VER__", __import__("html").escape(b.board_version()))
            .replace("__BOOT__", boot))

def old_index(page, owner, ua):
    page = page.replace("<body>", "<body>" + b.board_intro.intro_html(owner), 1)
    if owner:
        end = "</body></html>"
        for blk in (b.board_control.CONTROL_JS, board_companion.page_js(ua), board_usage.page_js(), b.board_menu.OWNER_JS,
                    board_updatebar.UPDATEBAR_JS, b.board_auth_ui.OWNER_JS, b.board_files.BOARD_JS, b.board_secrets_app.BOARD_JS,
                    board_ask.page_js()):
            page = page.replace(end, blk + end, 1)
        page = b.board_settings.inject(page)
    return page

def same_page(x, y):  # the settings script stamps the clock in milliseconds: that one number may differ between two builds
    import re
    return re.sub(r'"now": \d+', '"now": 0', x) == re.sub(r'"now": \d+', '"now": 0', y)

snap_d = b.snapshot(demo=True, now=1_800_000_000.0)
for live in (True, False):
    check(f"page build: render_html identical to the old four replaces (live={live})",
          b.render_html(snap_d, 15, live=live) == old_render_html(snap_d, 15, live=live))
pg = b.render_html(snap_d, 15, live=True)
for owner in (True, False):
    for ua in ("Mozilla/5.0 (Linux; Android 14; Pixel 8) Chrome/120", "Mozilla/5.0 (X11; Linux x86_64) Firefox/120"):
        check(f"page build: compose_index identical to the old nine replaces (owner={owner}, {'android' if 'Android' in ua else 'desktop'})",
              same_page(b.compose_index(pg, owner, ua), old_index(pg, owner, ua)))

# helper transcripts: one scandir kept until the folder changes, and the same answer a glob gave
sub_tp = os.path.join(tmp, "main.jsonl")
open(sub_tp, "w").close()
sd = os.path.join(tmp, "main", "subagents"); os.makedirs(sd)
def asst_line(n):
    return json.dumps({"type": "assistant", "timestamp": "2026-11-17T03:00:00Z", "message": {"id": f"x{n}", "model": "claude-x", "usage": {"input_tokens": 10, "output_tokens": 5},
                                                                                              "content": [{"type": "text", "text": "Should I go on?"}]}}, separators=(",", ":")) + "\n"
for aid in ("abc123", "abc999", "zzz"):
    with open(os.path.join(sd, f"agent-{aid}.jsonl"), "w") as f:
        f.write(asst_line(1))
check("helper lookup: exact id, then an id prefix, else none",
      b.helper_path(sub_tp, "abc123") == os.path.join(sd, "agent-abc123.jsonl") and b.helper_path(sub_tp, "zz") == os.path.join(sd, "agent-zzz.jsonl")
      and b.helper_path(sub_tp, "nope") is None and b.helper_path(sub_tp, "") is None and b.helper_path(None, "abc123") is None)
check("helper files: all of them", sorted(b.helper_files(sub_tp)) == sorted(os.path.join(sd, f"agent-{a}.jsonl") for a in ("abc123", "abc999", "zzz")))
check("helper tokens: read through the lookup", b.helper_tokens(sub_tp, "abc123") == 15 and b.helper_tokens(sub_tp, "nope") == 0)
before = b.merged_buckets(sub_tp, {1: 2})
with open(os.path.join(sd, "agent-new1.jsonl"), "w") as f:
    f.write(asst_line(2))
os.utime(sd, (_time.time() + 5, _time.time() + 5))  # a coarse folder clock: make the change visible
check("helper lookup: a file added to the folder is seen (the kept listing follows the folder's mtime)",
      b.helper_path(sub_tp, "new1") and len(b.helper_files(sub_tp)) == 4)
after = b.merged_buckets(sub_tp, {1: 2})
check("helper buckets: own buckets kept, merged again once a helper file exists",
      after.get(1, 0) >= 2 and sum(after.values()) > sum(before.values()) and b.merged_buckets(sub_tp, {1: 2}) == after)

# usage(): the last text block is shortened and checked for an ask only when asked for; the newest timestamp is kept
u = b.usage(os.path.join(sd, "agent-abc123.jsonl"))
check("usage: last text kept raw until say_of() resolves it", "raw" in u["say"] and "text" not in u["say"])
sy = b.say_of(u)
check("usage: say_of gives text and the ask, once", sy["text"].startswith("Should I go on") and sy["ask"] and "raw" not in sy and b.say_of(u) is sy)
check("usage: newest timestamp kept (parsed once at the end)", abs(u["seen"] - b._epoch("2026-11-17T03:00:00Z")) < 1)

# turn_stats: the kept answer equals the plain calculation, with and without a wait running
sess = {"project": "zz", "sid": "s1", "task": "t", "work_start": 1000.0, "wait_start": None,
        "spans": [(100.0, 200.0, "work", "a"), (150.0, 160.0, "wait", "q"), (300.0, 400.0, "work", "b"), (500.0, 600.0, "work", "b")]}
check("turn_stats: kept == calculated (no wait)", b.turn_stats(sess, 1100.0) == b.turn_stats_calc(sess, 1100.0) == b.turn_stats(sess, 1100.0))
sess2 = dict(sess, wait_start=900.0)
check("turn_stats: a running wait after every span changes nothing", b.turn_stats(sess2, 1200.0) == b.turn_stats_calc(sess2, 1200.0))
sess3 = dict(sess, wait_start=550.0)
check("turn_stats: a running wait that overlaps a span is counted", b.turn_stats(sess3, 1200.0) == b.turn_stats_calc(sess3, 1200.0))
sess4 = dict(sess, spans=sess["spans"] + [(700.0, 800.0, "work", "c")])
check("turn_stats: a new span is picked up", b.turn_stats(sess4, 1100.0) == b.turn_stats_calc(sess4, 1100.0) and b.turn_stats(sess4, 1100.0) != b.turn_stats(sess, 1100.0))

# progress lines: a file last written more than two hours ago is skipped without being read; a fresh one still shows
pdir = os.path.join(tmp, "prog"); os.makedirs(pdir)
now_p = _time.time()
for name, t, age in (("fresh", now_p - 60, 0), ("stale", now_p - 3 * 3600, 3 * 3600), ("donefresh", now_p - 100, 0)):
    fp = os.path.join(pdir, name + ".txt")
    with open(fp, "w") as f:
        f.write(f"{t}|{'done' if name == 'donefresh' else 'step'}||1/2|text {name}\n")
    os.utime(fp, (now_p - age, now_p - age))
os.environ["PROGRESS_DIR"] = pdir
check("progress lines: fresh ones only", sorted(b.progress_lines()) == ["donefresh", "fresh"])

print("OK: all checks passed" if not fails else f"FAIL: {fails} check(s)")
sys.exit(1 if fails else 0)
