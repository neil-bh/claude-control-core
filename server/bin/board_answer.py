"""board_answer: answer a session's open question (AskUserQuestion) from the board (0.44.0, phase 7 of
docs/plans/2026-11-17-shared-replaces-bridge.md). Owner only: the route sits behind board_control.handle_post's
owner gate, same-origin check and audit (the audit line names the item and the outcome, never the answer).

The answer is given the way the owner would give it at the keyboard: arrow keys, Space and Enter into the live dialog in
that session's own tmux pane, typed text for "Other". Nothing is typed unless the pane is showing THAT dialog, and
every key is followed by a fresh look at the screen:

  * the session is found by its session id in Claude's registry (one live interactive Claude, its procStart matching,
    its pane one of its tmux session's panes, the process running inside that pane), as board_end does;
  * the pane is not scrolled back (copy mode) and its window does not have synchronize-panes on;
  * the screen's bottom shows the dialog: the question's own text, then its options numbered 1..n with exactly the
    labels the transcript recorded, then the dialog's key hints, and no input box below it;
  * the cursor is moved one row at a time and read back each time; a checkbox is toggled and read back; typed text
    must appear in the dialog's free-text row before Enter; a question that changes under the keys stops everything;
  * afterwards the dialog must be gone (or have moved to the next question / the review screen, which is answered
    the same way), else the reply says the keys went in but it could not confirm.

Claude Code's dialog (2.1.32x, read from its bundle; never from a real pane): an optional tab bar, the question, the
options `❯ 1. Label` (a description indented under each), a free-text row `n+1. Type something.`, for a single choice
a `Chat about this` row, then `Enter to select · ↑/↓ to navigate · Esc to cancel`. A multiple choice draws
`☐`/`☒` (or `[ ]`/`[×]`) before each number, toggles with Space and has a `Submit` (or `Next`) button under the list.
With more than one question, the last answer leads to "Review your answers" with `1. Submit answers` / `2. Cancel`.

Also: QuestionWatcher, one push per new open question (board_push), tapping opens the drawer at it.
"""
import glob
import json
import os
import re
import threading
import time
import unicodedata

import board_end as be

STEP = float(os.environ.get("BOARD_ANSWER_STEP") or 0.18)    # seconds after each key before the screen is read back
SETTLE = float(os.environ.get("BOARD_ANSWER_SETTLE") or 3.0)  # how long a question may take to move on after Enter
ID_RE = re.compile(r"^[0-9a-f]{12}$")
SID_RE = re.compile(r"^[0-9a-f-]{8,64}$")
OPT = re.compile(r"^\s*(?P<cur>[❯›>▸])?\s*(?P<box>\[[ ×xX✓✔]\]|[☐☒☑])?\s*(?P<n>\d{1,2})\.\s+(?P<label>\S.*?)\s*$")
SUBMIT = re.compile(r"^\s*(?P<cur>[❯›>▸])?\s*[\[(]?\s*(?P<w>Submit|Next)\s*[\])]?\s*(?:→)?\s*$")
CHECKED = ("☒", "☑", "[×]", "[x]", "[X]", "[✓]", "[✔]")
HINTS = ("Enter to select", "to navigate", "Esc to cancel", "to cancel")
PLACEHOLDER = ("Type something.", "Type something")
_LOCKS = {}
_GUARD = threading.Lock()


def norm(s):
    """Text as compared with the screen: markdown marks, gutters and spacing dropped."""
    s = unicodedata.normalize("NFC", str(s or "")).replace(" ", " ")
    s = re.sub(r"[*_`│┃▌]", "", s)
    return " ".join(s.split())


def _same(seen, want):
    a, b = norm(seen), norm(want)
    return a == b or (a.endswith("…") and len(a) > 4 and b.startswith(a[:-1].rstrip()))


# ---------------------------------------------------------------------------------------------------------------
# finding the pane

def locate(sid):
    """(entry, None) for the one live Claude whose session id starts with `sid`, or (None, reason)."""
    if not SID_RE.match(sid or ""):
        return None, "bad session id"
    hits = []
    for f in glob.glob(os.path.join(be._registry_dir(), "*.json")):
        try:
            with open(f) as fh:
                e = json.load(fh)
            pid = int(e.get("pid") or 0)
        except (OSError, ValueError, TypeError):
            continue
        t, s = str(e.get("tmux") or ""), str(e.get("sessionId") or "")
        if not s.startswith(sid) or "%" not in t or not be._alive(pid) or (e.get("kind") and e.get("kind") != "interactive"):
            continue
        if e.get("procStart") and str(e["procStart"]) != be._start_time(pid):
            continue  # a stale entry whose pid now belongs to another process
        hits.append({"pid": pid, "pane": "%" + t.rsplit("%", 1)[1], "status": str(e.get("status") or "")})
    if not hits:
        return None, "that session is no longer running"
    if len(hits) > 1:
        return None, "more than one running Claude has that session id; answer in its terminal"
    e = hits[0]
    r = be.tmux("display-message", "-p", "-t", e["pane"], "#{session_name}")
    session = r.stdout.strip() if r.returncode == 0 else ""
    if not be.SESSION_RE.match(session):
        return None, "its tmux pane is gone"
    e["session"] = session
    return e, None


def guard(e):
    """None when keys may go into the pane right now, else why not (asked of tmux each time, not remembered)."""
    panes = be._session_panes(e["session"])
    p = (panes or {}).get(e["pane"])
    if not p:
        return "its tmux pane is gone"
    if not be._alive(e["pid"]):
        return "the session ended"
    if not be._inside(e["pid"], p["pane_pid"]):
        return "its Claude process is not running in that pane"
    if p["in_mode"]:
        return "its terminal is scrolled back (copy mode); press q there first"
    if p["sync"]:
        return "its tmux window has synchronize-panes on, so keys would reach other panes too"
    return None


# ---------------------------------------------------------------------------------------------------------------
# reading the dialog

def capture(pane):
    r = be.tmux("capture-pane", "-p", "-e", "-t", pane)
    if r.returncode:
        return None
    return r.stdout.rstrip("\n").split("\n")


def parse(raw, q):
    """What the screen shows of question `q` ({q, options, multi}): {shown, reason, rows, other, submit, cursor}.
    rows: [{n, label, cur, checked}] for 1..; other: the free-text row's number (or None); cursor: a row number,
    "submit", or None."""
    plain = [be.plain(l).replace(" ", " ") for l in raw]
    out = {"shown": False, "reason": "", "rows": [], "other": None, "submit": None, "cursor": None, "review": False}
    tail = plain[-60:]
    off = len(plain) - len(tail)
    if any("Review your answers" in l for l in tail[-30:]):
        out["review"] = True
    want, start = norm(q["q"]), None
    if not want:
        out["reason"] = "the question has no text to match"
        return out
    for i in range(len(tail) - 1, -1, -1):  # the LAST place the question's text starts
        if not want.startswith(norm(tail[i])[:24]) or not norm(tail[i]):
            continue
        for k in range(1, 9):
            if norm(" ".join(tail[i:i + k])).startswith(want):
                start = (i, i + k)
                break
        if start:
            break
    if not start:
        out["reason"] = "the question is not on screen"
        return out
    rows = []
    for j in range(start[1], len(tail)):
        m = OPT.match(tail[j])
        if m:
            if int(m.group("n")) != len(rows) + 1:
                break  # another numbered list (the review screen's, or one in the conversation): not this dialog
            if not rows and j - start[1] > 3:
                break  # the options sit right under the question
            rows.append({"n": len(rows) + 1, "label": m.group("label"), "cur": bool(m.group("cur")),
                         "checked": (m.group("box") or "") in CHECKED, "line": off + j})
            continue
        s = SUBMIT.match(tail[j])
        if s and rows and q.get("multi"):
            out["submit"] = {"cur": bool(s.group("cur")), "line": off + j}
    last = (out["submit"] or rows[-1])["line"] - off if rows else start[1]
    hints = any(h in l for l in tail[last:last + 8] for h in HINTS)
    box, _ = be._box(raw, plain)
    if box is not None and box > off + start[1]:
        out["reason"] = "the session's input box is showing, not the question"
        return out
    opts = q.get("options") or []
    if len(rows) < len(opts) + 1 or not hints:  # the options, then a free-text or "Chat about this" row, then the hints
        out["reason"] = "the question is no longer showing as a dialog"
        return out
    if not all(_same(rows[i]["label"], opts[i]) for i in range(len(opts))):
        out["reason"] = "the dialog on screen offers different options"
        return out
    if not norm(rows[len(opts)]["label"]).lower().startswith("chat about this"):
        out["other"] = len(opts) + 1
    out["rows"] = rows
    cur = [r["n"] for r in rows if r["cur"]]
    out["cursor"] = cur[-1] if cur else ("submit" if out["submit"] and out["submit"]["cur"] else None)
    out["shown"] = True
    return out


def review(raw):
    """The review screen's rows {label: n} and the cursor, when "Review your answers" is at the bottom, else None."""
    plain = [be.plain(l).replace(" ", " ") for l in raw]
    tail = plain[-40:]
    at = [i for i, l in enumerate(tail) if "Review your answers" in l]
    if not at:
        return None
    rows, cur = {}, None
    for l in tail[at[-1]:]:
        m = OPT.match(l)
        if m:
            rows[norm(m.group("label"))] = int(m.group("n"))
            if m.group("cur"):
                cur = int(m.group("n"))
    return {"rows": rows, "cursor": cur} if "Submit answers" in rows else None


# ---------------------------------------------------------------------------------------------------------------
# answering

def _screen(e):
    raw = capture(e["pane"])
    if raw is None:
        raise Stop("could not read its screen", 500)
    return raw


class Stop(Exception):
    def __init__(self, reason, code=409):
        super().__init__(reason)
        self.reason, self.code = reason, code


def _keys(e, *keys, literal=False):
    why = guard(e)
    if why:
        raise Stop(why)
    r = be.tmux("send-keys", "-t", e["pane"], *(["-l", "--"] if literal else []), *keys)
    if r.returncode:
        raise Stop("tmux would not take the keys: " + r.stderr.strip()[:120], 500)
    time.sleep(STEP)


def _look(e, q, what):
    raw = capture(e["pane"])
    if raw is None:
        raise Stop("could not read its screen", 500)
    s = parse(raw, q)
    if not s["shown"]:
        raise Stop(f"{what}: {s['reason']}")
    return s


def _move(e, q, target, what):
    """Cursor to row `target` (or "submit"), one arrow key at a time, read back after each."""
    stuck = 0
    for _ in range(3 * (len(q["options"]) + 4)):
        s = _look(e, q, what)
        cur = s["cursor"]
        if cur == target:
            return s
        if cur is None:
            raise Stop(f"{what}: no option is highlighted in the dialog")
        rank = lambda x: 99 if x == "submit" else x
        _keys(e, "Down" if rank(cur) < rank(target) else "Up")
        after = _look(e, q, what)["cursor"]
        stuck = stuck + 1 if after == cur else 0
        if stuck >= 3:
            raise Stop(f"{what}: the dialog did not move with the arrow keys")
    raise Stop(f"{what}: could not reach that option")


def _shows(got, text):
    """Whether the free-text row's first line shows `text` (it may be cut short by wrapping or an ellipsis)."""
    g, t = norm(got).rstrip("…").strip(), norm(text)
    return bool(g) and (g.startswith(t[:40]) or (t.startswith(g) and len(g) >= min(len(t), 12)))


def _type_other(e, q, s, text, what):
    row = s["rows"][s["other"] - 1]
    typed = False
    if norm(row["label"]) in PLACEHOLDER:
        _keys(e, text, literal=True)
        typed = True
    elif not _shows(row["label"], text):
        raise Stop(f"{what}: its free-text row already holds other text; answer in the terminal")
    s = _look(e, q, what)
    if not _shows(s["rows"][s["other"] - 1]["label"] if s["other"] else "", text):
        if typed:
            _keys(e, *(["BSpace"] * len(text)))  # take back only what this typed
        raise Stop(f"{what}: the typed answer did not show in the dialog, so Enter was not pressed")
    return s


def _after(e, qs, i):
    """Wait for question i to move on: the next question, the review screen, or no dialog at all."""
    end = time.time() + SETTLE
    while True:
        raw = _screen(e)
        if i + 1 < len(qs) and parse(raw, qs[i + 1])["shown"]:
            return "next"
        if review(raw):
            return "review"
        if not parse(raw, qs[i])["shown"]:
            return "gone"
        if time.time() > end:
            raise Stop(f"question {i + 1}: the keys went in but the dialog did not move on; look at its terminal", 504)
        time.sleep(0.15)


def _one(e, q, a, i, total):
    what = f"question {i + 1}" if total > 1 else "the question"
    s = _look(e, q, what)
    n = len(q["options"])
    if a["other"] is not None and not s["other"]:
        raise Stop(f"{what}: the dialog has no free-text row")
    if not q.get("multi"):
        if a["other"] is not None:
            s = _move(e, q, s["other"], what)
            _type_other(e, q, s, a["other"], what)
        else:
            _move(e, q, a["rows"][0], what)
        _keys(e, "Enter")
        return
    for r in range(1, n + 1):  # multiple choice: make the ticks exactly the chosen ones
        want = r in a["rows"]
        if s["rows"][r - 1]["checked"] != want:
            _move(e, q, r, what)
            _keys(e, "Space")
            s = _look(e, q, what)
            if s["rows"][r - 1]["checked"] != want:
                raise Stop(f"{what}: option {r} did not {'tick' if want else 'untick'}")
    if s["other"] and s["rows"][s["other"] - 1]["checked"] and a["other"] is None:
        raise Stop(f"{what}: its free-text row is ticked with text from before; answer in the terminal")
    if a["other"] is not None:
        s = _move(e, q, s["other"], what)
        _type_other(e, q, s, a["other"], what)
    s = _look(e, q, what)
    if not s["submit"]:
        raise Stop(f"{what}: the dialog's Submit button is not on screen")
    _move(e, q, "submit", what)
    _keys(e, "Enter")


def _lock(pane):
    with _GUARD:
        return _LOCKS.setdefault(pane, threading.Lock())


def check_answers(item, answers):
    """(normalised answers, None) or (None, reason): one entry per question, labels the transcript recorded only."""
    qs = item.get("questions") or []
    if not isinstance(answers, list) or len(answers) != len(qs) or not qs:
        return None, "one answer per question is needed"
    out = []
    for i, (q, a) in enumerate(zip(qs, answers)):
        if not isinstance(a, dict):
            return None, "bad answer"
        pick = a.get("pick") if isinstance(a.get("pick"), list) else []
        other = a.get("other")
        if other is not None:
            if not isinstance(other, str):
                return None, "bad answer"
            other = " ".join(other.split())  # one line: a newline would submit half an answer
            if not other:
                other = None
            elif len(other) > 1000 or any(unicodedata.category(c) == "Cc" for c in other):
                return None, "the typed answer is too long (1000 characters max)"
        if any(not isinstance(p, str) or p not in q["options"] for p in pick) or len(set(pick)) != len(pick):
            return None, f"question {i + 1}: that is not one of its options"
        rows = sorted(q["options"].index(p) + 1 for p in pick)
        if q.get("multi"):
            if not rows and other is None:
                return None, f"question {i + 1}: choose at least one"
        elif len(rows) + (other is not None) != 1:
            return None, f"question {i + 1}: choose exactly one"
        out.append({"rows": rows, "other": other})
    return out, None


def answer(item, answers):
    """Drive the open dialog of `item` (a board_shares question item) to `answers`. -> (status, payload)."""
    if not item or item.get("kind") != "question":
        return 404, {"ok": False, "error": "no such question"}
    if item.get("answered"):
        return 409, {"ok": False, "error": "that question has already been answered"}
    qs = item["questions"]
    norm_answers, err = check_answers(item, answers)
    if err:
        return 400, {"ok": False, "error": err}
    e, err = locate(str(item.get("sid") or ""))
    if not e:
        return 409, {"ok": False, "error": err}
    lk = _lock(e["pane"])
    if not lk.acquire(blocking=False):
        return 409, {"ok": False, "error": "already answering in that session"}
    try:
        why = guard(e)
        if why:
            return 409, {"ok": False, "error": why}
        raw = capture(e["pane"])
        if raw is None:
            return 500, {"ok": False, "error": "could not read its screen"}
        first = parse(raw, qs[0])
        if not first["shown"]:
            if review(raw) or any(parse(raw, q)["shown"] for q in qs[1:]):
                return 409, {"ok": False, "error": "the dialog has moved past the first question; finish it in the terminal"}
            box, _ = be._box(raw, [be.plain(l) for l in raw])
            if "different options" in first["reason"]:
                why = "the dialog on screen is a different question"
            elif box is not None:
                why = "the question is no longer on screen; the session moved on"
            else:
                why = "the question is no longer on screen"
            return 409, {"ok": False, "error": why}
        done = 0
        try:
            for i, (q, a) in enumerate(zip(qs, norm_answers)):
                _one(e, q, a, i, len(qs))
                done = i + 1
                nxt = _after(e, qs, i)
                if i + 1 < len(qs) and nxt != "next":
                    raise Stop(f"after question {i + 1} the dialog did not show question {i + 2}; look at its terminal")
            raw = _screen(e)
            rv = review(raw)
            if rv:
                for _ in range(len(rv["rows"]) + 2):
                    if not rv or rv["cursor"] == rv["rows"]["Submit answers"]:
                        break
                    if rv["cursor"] is None:
                        raise Stop("the review screen has nothing highlighted; look at its terminal")
                    _keys(e, "Up" if rv["cursor"] > rv["rows"]["Submit answers"] else "Down")
                    rv = review(_screen(e))
                if rv and rv["cursor"] != rv["rows"]["Submit answers"]:
                    raise Stop("the review screen's Submit answers could not be reached; look at its terminal")
                if rv:
                    _keys(e, "Enter")
                end = time.time() + SETTLE
                while review(_screen(e)):
                    if time.time() > end:
                        raise Stop("Submit answers was pressed but the review screen stayed; look at its terminal", 504)
                    time.sleep(0.15)
            raw = _screen(e)
            if parse(raw, qs[-1])["shown"] or review(raw):
                raise Stop("the keys went in but the dialog is still showing; look at its terminal", 504)
        except Stop as s:
            part = f" ({done} of {len(qs)} answered)" if done and len(qs) > 1 else ""
            return s.code, {"ok": False, "error": s.reason + part, "answered": done}
        return 200, {"ok": True, "answered": len(qs), "session": e["session"]}
    finally:
        lk.release()


# ---------------------------------------------------------------------------------------------------------------
# a push when a new question appears

PING_AGE = 15 * 60  # a question older than this when first seen is not news


def pings_file():
    return os.environ.get("BOARD_QUESTION_PINGS") or os.path.expanduser("~/.local/state/claude-board/question-pings.json")


class QuestionWatcher:
    """One push per new open question (keyed by item id and when it was asked, so the same question asked again is
    news again), remembered on disk so a restarted board never pings twice; withdrawn once it is answered."""

    def __init__(self, items, send=None, title=None, log=None, every=6):
        self.items, self.every, self.log = items, every, log or (lambda m: None)
        self.title = title or (lambda p: p)
        if send is None:
            import board_push
            send = board_push.send_all
        self.send = send
        try:
            with open(pings_file()) as f:
                self.done = {k: v for k, v in json.load(f).items() if isinstance(v, (int, float))}
        except (OSError, ValueError, AttributeError):
            self.done = {}

    def _save(self):
        try:
            os.makedirs(os.path.dirname(pings_file()), exist_ok=True)
            tmp = pings_file() + ".tmp"
            with open(tmp, "w") as f:
                json.dump(self.done, f)
            os.replace(tmp, pings_file())
        except OSError:
            pass

    def tick(self, now=None):
        now = now or time.time()
        if os.environ.get("BOARD_NO_PUSH"):
            return []
        items = self.items()
        if items is None:  # not read yet: nothing is news, nothing is withdrawn
            return []
        sent, open_keys, changed = [], set(), False
        for it in items:
            if it.get("kind") != "question" or it.get("answered"):
                continue
            key = f"{it.get('id')}@{int(it.get('ts') or 0)}"
            open_keys.add(key)
            if key in self.done or now - float(it.get("ts") or 0) > PING_AGE:
                continue
            q = (it.get("questions") or [{}])[0]
            msg = {"title": f"{self.title(it.get('project') or '')} asks", "body": str(q.get("q") or "A question")[:180],
                   "tag": "q-" + str(it.get("id")), "url": "/?needs=1&q=" + str(it.get("id")), "ts": int(now * 1000)}
            codes = self.send(msg)
            self.done[key], changed = now, True
            sent.append(msg)
            self.log(f"push: question {it.get('id')} -> {codes}")
        for key, at in list(self.done.items()):  # answered (or gone): take the alert back; forget it after a day
            if at > 0 and key not in open_keys:
                self.send({"close": "q-" + key.split("@")[0]})
                self.done[key], changed = -now, True
            elif at < 0 and now + at > 86400:
                del self.done[key]
                changed = True
        if changed:
            self._save()
        return sent

    def run(self):
        while True:
            try:
                self.tick()
            except Exception as e:  # never let the watcher die; say why
                self.log(f"question watcher: {type(e).__name__}: {e}")
            time.sleep(self.every)

    def start(self):
        threading.Thread(target=self.run, daemon=True, name="question-watcher").start()


# ---------------------------------------------------------------------------------------------------------------
# The page's half: served only to the owner (appended to board_control.CONTROL_JS). An open question in "Shared with
# you" shows its options as buttons (a multiple choice as ticks), "Other…" with a text box, and Send. It never says
# "answered" before the server read the dialog back closed. 0.52.0: the cards live in the Needs sheet (NEEDS_JS below);
# ?needs=1&q=<id> (the push's tap; old /?shared=1&q= links redirect there) opens it at that question.
ANSWER_JS = r"""<style>
.aq{margin-top:6px;display:flex;flex-direction:column;gap:6px;min-width:0}
.aq-q{font-size:13px;color:var(--fg,#e5ecf5);margin-top:4px;overflow-wrap:anywhere}
.aq-o{display:flex;flex-wrap:wrap;gap:6px;min-width:0}
.aq-b{display:inline-flex;align-items:center;gap:6px;max-width:100%;min-height:36px;padding:4px 12px;border-radius:999px;border:1px solid var(--line2,#2a3550);background:var(--panel2,#0f172a);color:var(--fg,#e5ecf5);font:600 13px var(--ui,system-ui,sans-serif);text-align:left;white-space:normal;overflow-wrap:anywhere;cursor:pointer}
.aq-b:hover{border-color:var(--accent,#38bdf8)}.aq-b:focus-visible{outline:2px solid var(--accent,#38bdf8);outline-offset:2px}
.aq-b[aria-pressed=true]{background:color-mix(in srgb,var(--accent,#38bdf8) 22%,transparent);border-color:var(--accent,#38bdf8)}
.aq-b[disabled]{opacity:.5;cursor:default}
.aq-b.oth{font-weight:500;color:var(--fg2,#c4cede)}
.aq-ck{flex:none;width:16px;height:16px;border-radius:4px;border:1.5px solid currentColor;font:700 11px/13px system-ui;text-align:center;font-style:normal}
.aq-t{box-sizing:border-box;width:100%;min-height:38px;padding:0 10px;border-radius:9px;border:1px solid var(--line2,#2a3550);background:var(--bg2,#0b1220);color:var(--fg,#e5ecf5);font:14px var(--ui,system-ui,sans-serif)}
.aq-f{display:flex;align-items:center;gap:10px;flex-wrap:wrap;min-width:0}
.aq-send{min-height:36px;padding:0 18px;font-weight:700}
.aq-send:not([disabled]){background:var(--need,#e11d48);border-color:transparent;color:#fff}
.aq-msg{flex:1 1 160px;min-width:0;font-size:12px;color:var(--mut,#8b9bb4);overflow-wrap:anywhere}.aq-msg.bad{color:var(--need,#f43f5e)}
.aq-done{margin-top:5px;font-size:12.5px;color:var(--work,#22c55e)}
</style>
<script>
/* board_answer (0.44.0): answer a session's open question. Owner only. */
(function(){var ST={},ITEMS={},DONE={};
  var esc=window.boardEsc;
  var api=window.boardApi;
  var toast=window.boardSafeToast;
  function render(){if(window.boardNeeds)window.boardNeeds.render()}
  function name(p){return String(p||'the session').replace(/--/g,' · ').replace(/-/g,' ').replace(/\b[a-z]/g,function(c){return c.toUpperCase()})}
  function st(it){var s=ST[it.id];if(!s)s=ST[it.id]={pick:it.questions.map(function(){return []}),other:it.questions.map(function(){return ''}),on:it.questions.map(function(){return false}),busy:false,msg:'',bad:false};return s}
  function ready(it,s){return it.questions.every(function(q,i){var n=s.pick[i].length+(s.on[i]&&s.other[i].trim()?1:0);return q.multi?n>=1:n===1})}
  function body(it){ITEMS[it.id]=it;
    if(DONE[it.id])return '<div class="aq-done">Answered from here: '+esc(DONE[it.id])+'</div>';
    var s=st(it),many=it.questions.length>1,o='<div class="aq" data-aq="'+esc(it.id)+'">';
    it.questions.forEach(function(q,i){
      if(many)o+='<div class="aq-q"><b>'+(i+1)+'.</b> '+esc(q.q)+(q.multi?' <span class="aq-msg">(choose any)</span>':'')+'</div>';
      o+='<div class="aq-o" role="group" aria-label="'+esc(q.q)+'">';
      q.options.forEach(function(l,k){var on=s.pick[i].indexOf(l)>=0;
        o+='<button type="button" class="aq-b'+(q.multi?' m':'')+'" data-aqi="'+i+'" data-aqk="'+k+'" aria-pressed="'+on+'"'+(s.busy?' disabled':'')+'>'+(q.multi?'<i class="aq-ck" aria-hidden="true">'+(on?'✓':'')+'</i>':'')+esc(l)+'</button>'});
      o+='<button type="button" class="aq-b oth" data-aqi="'+i+'" data-aqk="other" aria-pressed="'+s.on[i]+'"'+(s.busy?' disabled':'')+'>Other…</button></div>';
      if(s.on[i])o+='<input class="aq-t" type="text" data-aqi="'+i+'" maxlength="1000" placeholder="Type your answer" aria-label="Your own answer" value="'+esc(s.other[i])+'"'+(s.busy?' disabled':'')+'>'});
    var hint=s.msg||(it.questions.some(function(q){return q.multi})&&!many?'Choose any, then Send':'Typed into its terminal for you');
    return o+'<div class="aq-f"><button type="button" class="chip aq-send" data-aqs="'+esc(it.id)+'"'+(ready(it,s)&&!s.busy?'':' disabled')+'>'+(s.busy?'Answering…':'Send')+'</button><span class="aq-msg'+(s.bad?' bad':'')+'" role="status">'+esc(hint)+'</span></div></div>'}
  function summary(it,s){return it.questions.map(function(q,i){return s.pick[i].concat(s.on[i]&&s.other[i].trim()?[s.other[i].trim()]:[]).join(', ')}).join(' · ')}
  function send(id){var it=ITEMS[id],s=it&&ST[id];if(!it||!s||s.busy||!ready(it,s))return;s.busy=true;s.msg='Answering in its terminal…';s.bad=false;render();
    api('api/control/answer',{id:id,answers:it.questions.map(function(q,i){return {pick:s.pick[i].slice(),other:s.on[i]&&s.other[i].trim()?s.other[i].trim():null}})}).then(function(j){
      s.busy=false;if(j.ok){DONE[id]=summary(it,s);s.msg='';toast('Answered in '+name(it.project),{kind:'ok'});if(window.boardBuzz)try{window.boardBuzz()}catch(e){}}
      else{s.msg='Not answered: '+(j.error||'error');s.bad=true;toast(s.msg,{kind:'err'})}render()},
      function(){s.busy=false;s.msg='Not answered: @@HOST@@ could not be reached';s.bad=true;toast(s.msg,{kind:'err'});render()})}
  document.addEventListener('click',function(ev){var b=ev.target.closest&&ev.target.closest('[data-aqk],[data-aqs]');if(!b||!b.closest('.aq'))return;
    ev.preventDefault();if(b.disabled)return;
    if(b.dataset.aqs){send(b.dataset.aqs);return}
    var id=b.closest('.aq').dataset.aq,it=ITEMS[id];if(!it)return;var s=st(it),i=+b.dataset.aqi,q=it.questions[i],k=b.dataset.aqk;if(!q||s.busy)return;
    s.msg='';s.bad=false;
    if(k==='other'){s.on[i]=!s.on[i];if(s.on[i]&&!q.multi)s.pick[i]=[]}
    else{var l=q.options[+k];if(q.multi){var at=s.pick[i].indexOf(l);if(at>=0)s.pick[i].splice(at,1);else s.pick[i].push(l)}else{s.pick[i]=[l];s.on[i]=false}}
    render();if(k==='other'&&s.on[i]){var t=document.querySelector('.aq[data-aq="'+id+'"] .aq-t[data-aqi="'+i+'"]');if(t)t.focus()}});
  document.addEventListener('input',function(ev){var t=ev.target;if(!t.classList||!t.classList.contains('aq-t'))return;var box=t.closest('.aq'),it=box&&ITEMS[box.dataset.aq];if(!it)return;
    var s=st(it);s.other[+t.dataset.aqi]=t.value;var b=box.querySelector('.aq-send');if(b)b.disabled=!ready(it,s)||s.busy});
  document.addEventListener('keydown',function(ev){var t=ev.target;if(ev.key==='Enter'&&t.classList&&t.classList.contains('aq-t')){ev.preventDefault();var box=t.closest('.aq');if(box)send(box.dataset.aq)}});
  window.boardAnswer={body:body,send:send,state:function(id){return ST[id]}};
  render();
})();
</script>
"""


# 0.52.0 (phase A of docs/plans/2026-11-18-shared-rework.md): questions are not files, so they left "Shared with you"
# (now Files) for a sheet of their own on the board: the Needs sheet. It lists every open question sessions have asked
# (the board's own snapshot, S.shares), newest first, each with ANSWER_JS's buttons. It opens from the header's red
# "Questions" chip (shown only while one is waiting), the command palette, Files' "N questions waiting" link and a
# push's tap (?needs=1&q=<id>, which brings that question into view). Esc, the scrim, ✕ and Back close it.
NEEDS_JS = r"""<style>
#needsd{position:fixed;inset:0;z-index:var(--z-sheet,99000);display:flex;align-items:flex-end;justify-content:center;background:var(--scrim,rgba(4,6,12,.5))}
#needsd[hidden]{display:none}
#needsd .nds{width:100%;max-height:86vh;max-height:86dvh;display:flex;flex-direction:column;overflow:hidden;overscroll-behavior:contain;background:var(--panel);color:var(--fg);border-radius:20px 20px 0 0;
  padding:0;box-shadow:var(--e3,0 20px 60px rgba(0,0,0,.5));animation:ndsup .2s cubic-bezier(.2,.8,.2,1)}
@keyframes ndsup{from{transform:translateY(32px);opacity:.4}}
@media (min-width:700px){#needsd{align-items:center;padding:24px}#needsd .nds{width:min(560px,100%);border-radius:20px}}
#needsd #ndl{flex:1 1 auto;min-height:0;overflow:auto;overscroll-behavior:contain;padding:0 16px calc(16px + env(safe-area-inset-bottom))}
#needsd .ndq{padding:12px 14px;margin:8px 0;border-radius:14px;border:1px solid var(--line);background:color-mix(in srgb,var(--need) 6%,var(--panel))}
#needsd .ndq.aq-hit{outline:2px solid var(--accent);outline-offset:1px}
#needsd .ndm{font-size:12px;color:var(--mut)}#needsd .ndm b{color:var(--fg2)}
#needsd .ndt{font-weight:600;font-size:14.5px;margin-top:3px;overflow-wrap:anywhere}
#needsd .nde{color:var(--mut);padding:24px 4px;text-align:center}#needsd .nde img{display:block;margin:0 auto 8px}
.qbtn{cursor:pointer;display:inline-flex;align-items:center;gap:5px;color:var(--need);border-color:color-mix(in srgb,var(--need) 55%,var(--line))!important;font-weight:700}
.qbtn[hidden]{display:none}
@media (max-width:520px){.qbtn .ql{display:none}}  /* count only on a phone: the icon and the number (aria-label keeps the words) */
</style>
<script>
/* board_answer NEEDS_JS (0.52.0): the Needs sheet, where open questions are answered. Owner only. */
(function(){var A=window.boardApp;if(!A)return;
  function esc(s){return A.esc(s)}
  var box=document.createElement('div');box.id='needsd';box.hidden=true;
  box.innerHTML='<div class="nds" role="dialog" aria-modal="true" aria-label="Questions waiting for you"><div class="pbar"><button class="pb-i" type="button" data-bm-x aria-label="Close"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button><div class="pb-t"><h3>Waiting for your answer</h3></div></div><div id="ndl"></div></div>';
  document.body.appendChild(box);
  var btn=document.createElement('button');btn.type='button';btn.id='qbtn';btn.className='chip qbtn';btn.hidden=true;btn.title='Questions sessions asked you';
  var fb=document.getElementById('sharesbtn');if(fb)fb.insertAdjacentElement('beforebegin',btn);
  function open1(){var S=A.state()||{};return ((S.shares||{}).items||[]).filter(function(i){return i.kind==='question'&&!i.answered}).sort(function(a,b){return b.ts-a.ts})}
  var last='';
  function render(){var L=open1(),n=L.length;btn.hidden=!n;btn.innerHTML=A.ico('question','need',14)+'<span class="qn">'+n+'</span><span class="ql"> question'+(n===1?'':'s')+'</span>';btn.setAttribute('aria-label',n+' question'+(n===1?'':'s')+' waiting');
    if(box.hidden)return;var AQ=window.boardAnswer;
    var h=n?L.map(function(it){var q=it.questions&&it.questions[0]||{};
      return '<div class="ndq" data-qid="'+esc(it.id)+'"><div class="ndm"><b>'+esc(A.title(it.project||''))+'</b> · '+esc(A.hm?A.hm(it.ts):'')+'</div><div class="ndt">'+esc(q.q||'A question')+'</div>'+(AQ?AQ.body(it):'')+'</div>'}).join('')
      :'<div class="nde"><img src="/pwa/cc-idle.svg" width="88" height="88" alt="">Nothing is waiting. A question a session asks you shows here.</div>';
    var l=document.getElementById('ndl');var act=document.activeElement,keep=act&&l.contains(act)&&act.classList.contains('aq-t')?[act.closest('.aq').dataset.aq,act.dataset.aqi,act.selectionStart]:null;
    if(h!==last){last=h;l.innerHTML=h;if(keep){var t=l.querySelector('.aq[data-aq="'+keep[0]+'"] .aq-t[data-aqi="'+keep[1]+'"]');if(t){t.focus();try{t.setSelectionRange(keep[2],keep[2])}catch(e){}}}}}
  function show(qid){if(box.hidden){box.hidden=false;try{window.boardModal.open(box,{close:hide})}catch(e){}}last='';render();
    if(qid){var n=0,iv=setInterval(function(){var r=box.querySelector('[data-qid="'+qid+'"]');
      if(r){clearInterval(iv);r.classList.add('aq-hit');try{r.scrollIntoView({block:'center'})}catch(e){}setTimeout(function(){r.classList.remove('aq-hit')},6000)}else if(++n>150)clearInterval(iv)},200)}}
  function hide(){if(box.hidden)return;box.hidden=true;try{window.boardModal.shut(box)}catch(e){}}
  btn.addEventListener('click',function(){show()});
  window.boardNeeds={open:show,close:hide,render:render,isOpen:function(){return !box.hidden},count:function(){return open1().length}};
  A.on(function(){render()});
  var U=new URLSearchParams(location.search);
  if(U.get('needs')==='1'){var q=U.get('q');show(/^[0-9a-f]{12}$/.test(q||'')?q:null)}
})();
</script>
"""
