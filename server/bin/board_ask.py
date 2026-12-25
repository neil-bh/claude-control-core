"""board_ask: "Ask Claude Control", an assistant on the board's overview page (0.62.0 candidate). Rules, not a model:
nothing here calls an LLM, so it costs nothing and cannot be talked into anything. Design and the exact JSON are in
docs/ask.md.

  POST /api/ask {"text": "..."}                     -> {"kind": "answer|confirm|clarify|sent|error", "text", "speak", ...}
  POST /api/ask {"text": "...", "project": "<id>"}  -> the same, with the project already chosen (a clarify tap)
  POST /api/ask {"confirm_token": "...", "message"?} -> sends what the confirm card showed (message = the edited text)
  POST /api/ask {"cancel_token": "..."}              -> drops it

Three kinds of request:
  * a question (status, ETA, who needs me, what is idle, usage left): answered from the board's own state (activity
    log, the progress line, turn history, the usage limits); an answer says where it came from and never invents an
    ETA: with none recorded it says how long the session has worked on its last request, and what its turns usually take
  * a request ("commit all the uncommitted files in my-app", "in homelab create another random 3d model house",
    "tell X to ..."): RELAYED as one clearly worded line to that project's own Claude, after a confirm card (the
    board never runs git or anything else itself). A running session gets it typed into its pane (board_control.prompt);
    one that is not running, or is stopped on a permission prompt, gets a `handoff` note (which opens a closed session
    and posts into a live one's inbox, never into its dialog)
  * anything else: "I could not tell ...", with what it can do, never a guess that gets sent

Fenced exactly like the other controls: the owner's Tailscale login, X-Board: 1 from the board's origin, audited (who,
what, size; never the text). A request is never written without a confirm_token from a previous call, tokens are single use,
tied to who asked, and expire after 10 minutes. Destructive words (delete, force push, rm, drop, reset --hard...) turn the
order into a question to the session and a stronger card. Standard library only."""
import datetime
import difflib
import json
import os
import re
import secrets
import subprocess
import threading
import time

import board_control

PREFIX = board_control.board_util.owner_name() + " asks (via Claude Control): "  # the name is read once, at start
TOKEN_TTL = 600
MAX_TEXT = 600

try:
    from zoneinfo import ZoneInfo
    LONDON = ZoneInfo("Europe/London")
except Exception:  # pragma: no cover
    LONDON = None

# ------------------------------------------------------------------------------------------------ small helpers
def hm(t):
    return datetime.datetime.fromtimestamp(t, LONDON).strftime("%H:%M") if LONDON else time.strftime("%H:%M", time.localtime(t))


def dur(sec):
    sec = max(0, int(sec))
    if sec < 90:
        return f"{sec} s"
    m = round(sec / 60)
    if m < 60:
        return f"{m} min"
    h, m = divmod(m, 60)
    return f"{h} h {m:02d} min" if m else f"{h} h"


def shorten(s, n=110):
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def nice(pid):
    return str(pid).replace("--", " › ")


def say(text, **kw):
    """What a car or a watch may read aloud: the first sentence, plain."""
    t = re.sub(r"\s+", " ", re.sub(r"[`*_#>›•]", " ", text)).strip()
    m = re.match(r"(.{20,}?[.!?])(\s|$)", t)
    t = m.group(1) if m else t
    return shorten(t, 160)


# ------------------------------------------------------------------------------------------------ the registry
STOP = {"the", "a", "an", "of", "in", "on", "for", "to", "my", "our", "session", "project", "repo", "folder"}
TOKEN = re.compile(r"[a-z0-9]+")


def toks(s):
    return TOKEN.findall(str(s).lower())


class Registry:
    """Project ids the board knows (projid list plus every session on the board), their groups, which run."""

    def __init__(self, rows, snap=None):
        self.ids, self.running = [], set()
        for r in rows:
            if r["id"] not in self.ids:
                self.ids.append(r["id"])
            if r.get("running"):
                self.running.add(r["id"])
        for s in (snap or {}).get("sessions", []) or []:
            for k in ("project", "tmux"):
                v = s.get(k)
                if v and board_control.SESSION_RE.match(v) and v not in self.ids:
                    self.ids.append(v)
            if s.get("live") and s.get("state") != "ended":
                self.running.add(s.get("tmux") or s.get("project"))
        self.groups = {}
        for i in self.ids:
            g, sep, c = i.partition("--")
            if sep:
                self.groups.setdefault(g, []).append(i)
        self.by_name = {}
        for s in (snap or {}).get("sessions", []) or []:
            n = toks(s.get("name") or "")
            if n and s.get("project") in self.ids:
                self.by_name[tuple(n)] = s["project"]

    def standing(self, g):
        roles = board_control.standing_roles(g)
        kids = self.groups.get(g, [])
        if roles:
            return [k for k in kids if k.partition("--")[2] in roles]
        return [k for k in kids if not board_control.is_helper(k)]

    def default_of(self, g):
        cfg = board_control.board_util.group_cfg(g)  # a group named without a role goes to its configured default role
        want = cfg["default"] if cfg else None
        if want and f"{g}--{want}" in self.groups.get(g, []):
            return f"{g}--{want}"
        kids = self.standing(g)
        return kids[0] if len(kids) == 1 else None


def _find(tokens, seq):
    n = len(seq)
    return [i for i in range(len(tokens) - n + 1) if all(tokens[i + j][0] == seq[j] for j in range(n))]


def resolve(text, reg):
    """[(kind, value, a, b)] project mentions in the text, earliest first, a..b the character span. kind is `id`
    (a project), `group` (value = the group's name) or `many` (value = ids it could be). Exact words first (the longest
    run of words wins), then a unique distinctive word, then a near-spelling."""
    t = [(m.group(), m.start(), m.end()) for m in TOKEN.finditer(str(text).lower())]
    cands = []  # (tokens, kind, value)
    for i in reg.ids:
        cands.append((tuple(toks(i)), "id", i))
    for g in reg.groups:
        cands.append((tuple(toks(g)), "group", g))
    for n, i in reg.by_name.items():
        cands.append((n, "id", i))
    hits = []
    for seq, kind, val in cands:
        if not seq:
            continue
        for at in _find(t, seq):
            hits.append((len(seq), kind != "group", at, at + len(seq) - 1, kind, val))
    hits.sort(key=lambda h: (-h[0], -h[1], h[2]))
    taken, out = set(), []
    for ln, _pref, a, b, kind, val in hits:
        span = set(range(a, b + 1))
        if span & taken:
            continue
        taken |= span
        out.append((kind, val, t[a][1], t[b][2], a))
    # a project's name given once as a group and as an id of one word is still one project
    if not out:
        # pass 2: one distinctive word that belongs to exactly one project, or a bare lane name
        for idx, (w, s0, e0) in enumerate(t):
            if len(w) < 4 or w in STOP:
                continue
            ids = {i for i in reg.ids if w in toks(i) and not board_control.is_helper(i)}
            ids |= {i for g in reg.groups for i in reg.standing(g) if w == i.partition("--")[2]}
            groups = {g for g in reg.groups if w in toks(g)}
            if len(ids) == 1 and not groups:
                out.append(("id", next(iter(ids)), s0, e0, idx))
            elif len(ids | groups) > 1:
                if groups and not (ids - {i for g in groups for i in reg.groups[g]}):
                    out.append(("group", sorted(groups)[0], s0, e0, idx)) if len(groups) == 1 else out.append(("many", sorted(ids | groups), s0, e0, idx))
                else:
                    out.append(("many", sorted(ids | groups), s0, e0, idx))
            if out:
                break
    if not out:
        # pass 3: a near spelling ("homelb", "remotebrowser", "star academi")
        for n in (3, 2, 1):
            for at in range(len(t) - n + 1):
                chunk = "".join(x[0] for x in t[at:at + n])
                if len(chunk) < 5 or chunk in STOP:
                    continue
                pool = {"".join(seq): (kind, val) for seq, kind, val in cands if seq and len("".join(seq)) >= 5}
                best = difflib.get_close_matches(chunk, list(pool), 1, 0.86)
                if best:
                    kind, val = pool[best[0]]
                    return [(kind, val, t[at][1], t[at + n - 1][2], at)]
    return sorted(out, key=lambda x: x[4])


def pick(m, reg):
    """One session id from a mention, or (None, [options]) when it is ambiguous."""
    kind, val = m[0], m[1]
    if kind == "id":
        return val, []
    if kind == "group":
        d = reg.default_of(val)
        if d:
            return d, []
        return None, reg.standing(val) or reg.groups.get(val, [])
    return None, val


# ------------------------------------------------------------------------------------------------ words
POLITE = re.compile(r"^(?:(?:hey|hi|hello|ok|okay|right|so|now|please|thanks|claude control|claude|assistant)\b[,\s]*)*"
                    r"(?:(?:can|could|would|will) you(?: please)?|i(?:'d| would) (?:like|want) you to|i want you to|go and|go ahead and|just)?[,\s:;-]*"
                    r"(?:please[,\s]*)?", re.I)
ACTION = {"commit", "push", "pull", "merge", "rebase", "create", "add", "make", "build", "write", "generate", "fix", "run", "start", "restart",
          "stop", "update", "upgrade", "install", "deploy", "publish", "release", "refactor", "rename", "delete", "remove", "clean", "test",
          "review", "implement", "continue", "resume", "draw", "design", "draft", "prepare", "set", "switch", "enable", "disable", "move",
          "copy", "tidy", "document", "summarise", "summarize", "investigate", "look", "try", "retry", "redo", "undo", "revert", "reset", "drop",
          "wipe", "kill", "squash", "tag", "bump", "format", "lint", "compile", "render", "plan", "finish", "wrap", "save", "close", "open",
          "discard", "clear", "uninstall", "shutdown", "shut", "throw", "flush", "git", "checkout", "restore", "force", "rm", "rmdir", "nuke", "destroy", "erase", "purge", "truncate", "overwrite", "stage", "unstage", "stash", "backup", "sync", "pause", "cancel", "abort", "ship", "approve", "reply", "answer", "explain", "report"}
RELAY = re.compile(r"^(?:please\s+)?(tell|ask|message|msg|ping|notify|remind|let)\b", re.I)
_NB = r"(?<![\w-])"  # a word start that also refuses to begin inside "--force" or "x-delete"
DESTRUCTIVE = re.compile("|".join([
    _NB + r"(?:delete|deleting|remove|removing|rm|rmdir|drop|dropping|wipe|wiping|erase|destroy|purge|truncate|nuke|kill|overwrite|rebase|revert|undo|squash|abort|discard|discarding|uninstall|uninstalling|clear|clearing|flush|reset|resetting|shutdown)(?![\w-])",
    _NB + r"shut\s+(?:it\s+|them\s+|everything\s+)?down", _NB + r"power\s+off", _NB + r"throw\s+(?:\w+\s+){0,2}?(?:away|out)(?![\w-])",
    _NB + r"force\s+(?:the\s+|a\s+)?push", _NB + r"force\s+(?:it\s+)?(?:onto|to)\b",
    _NB + r"force[- ]?push\w*", _NB + r"--force(?:-with-lease)?(?![\w-])", _NB + r"hard reset", _NB + r"reset\b[^.;]*?--hard",
    _NB + r"push\b[^.;]*?\s-[a-zA-Z]*f[a-zA-Z]*(?![\w-])",                  # push -f, push origin main -fu
    _NB + r"git\s+clean\b(?!.*(?:--dry-run|\s-n\b))", _NB + r"clean\s+-[a-zA-Z]*f",                    # git clean -fdx
    _NB + r"checkout\s+(?:--(?:\s|$)|\.(?![\w./-]))", _NB + r"restore\s+(?:--?\S+\s+)*\.(?![\w./-])",
    _NB + r"stash\s+clear", r"(?-i:" + _NB + r"branch\s+-D(?![\w-]))",
]), re.I)
QUESTION_START = re.compile(r"^(what|whats|what's|which|who|when|how|is|are|was|were|do|does|did|any|anything|where|why|has|have|show|list|give|tell me|status|overview|summary|eta)\b", re.I)
ETA_WORDS = re.compile(r"\b(eta|how long|when (?:will|is|does|do|should)|finish(?:ed|es|ing)?|done|complete[ds]?|long (?:left|until|before)|remaining|time left|ready|wrap(?:ped|s)? up)\b", re.I)
HELP_RE = re.compile(r"^(help|what can you do|what do you do|how do (?:i|you) use|commands|examples?)\b", re.I)
USAGE_RE = re.compile(r"\b(usage|rate[- ]?limit|limits?|quota|tokens? left|weekly|5[- ]?hour|five[- ]hour|how much (?:\w+ ){0,3}(?:left|remaining|used))\b", re.I)
NEEDS_RE = re.compile(r"\b(need(?:s|ing)? (?:me|my|input|attention|you)|waiting (?:on|for) (?:me|my|you)|wants? me|blocked|stuck|asking me|awaiting|needs? input|attention)\b", re.I)
LIST_RE = re.compile(r"\b(which|what|who|any|anything|everyone|everything|all)\b.*\b(working|running|idle|busy|active|doing|up to|going on|happening)\b|"
                     r"\b(whats|what's|what is) (?:going on|happening|up)\b|^(?:status|overview|summary|sitrep|report)\b|\bhow (?:are|is) (?:things|everything|everyone|it going)\b", re.I)
IDLE_RE = re.compile(r"\bidle|free|not working|doing nothing|spare\b", re.I)
STATUS_RE = re.compile(r"\b(check(?:ing)? (?:in )?on|doing|working on|working|status|progress|how(?:'s| is| are)|up to|busy|idle|stuck|state|going on|latest|last (?:task|request|thing)|current)\b", re.I)


def strip_polite(s):
    prev = None
    while prev != s:
        prev = s
        s = POLITE.sub("", s.strip(), count=1)
    return s.strip(" ,;:-")


def cap(s):
    return s[:1].upper() + s[1:] if s else s


def widen(text, a, b):
    """The span of a project's name plus the words that went with it ("in the ... session/project")."""
    left = re.search(r"(?:\b(?:in|on|for|to|at|within|inside|from|of)\s+)?(?:\b(?:the|my|our)\s+)?$", text[:a], re.I)
    a2 = left.start() if left else a
    right = re.match(r"(?:\s*[/,]?\s*(?:session|project|repo|repository|folder|workspace|one|side)\b)+", text[b:], re.I)
    b2 = b + (right.end() if right else 0)
    return a2, b2


def instruction(text, span):
    """The request with the project's name (and its "in the ... project") taken out and the politeness trimmed."""
    a, b = widen(text, span[0], span[1]) if span else (0, 0)
    rest = (text[:a] + " " + text[b:]) if span else text
    rest = re.sub(r"\s+", " ", rest).strip(" ,;:").lstrip("-. ")
    rest = strip_polite(rest)
    rest = re.sub(r"\s+([?!,])", r"\1", rest).rstrip(" ?!,")
    return re.sub(r"(?<![\s-])\.+$", "", rest).rstrip()  # a sentence's full stop goes; the "." of "checkout -- ." stays


def _question(rest):
    q = rest[0].lower() + rest[1:]
    return (PREFIX + "this is a question, not an order: would it be safe to " + q + " here? Say what it would touch and what could not be "
            "undone, and wait for his answer before doing anything."), True


def body_of(rest, kind_hint=""):
    """(message, strong) from the instruction: the commit wording, the question for a destructive one, else as said.
    The destructive check covers every path, the FYI and ask forms included."""
    low = rest.lower()
    rel = RELAY.match(rest)
    if rel:  # "tell X to ..." / "ask X whether ..." / "let X know that ..."
        verb = rel.group(1).lower()
        tail = rest[rel.end():].strip(" ,:-")
        tail = re.sub(r"^(?:me|it|them|him|her|that session)\s+", "", tail, flags=re.I) if verb == "ask" else tail
        fyi = None
        if verb == "let":
            fyi = re.sub(r"^know\s+(?:that\s+)?", "", tail, flags=re.I).strip()
        else:
            m = re.match(r"^(to|that)\s+(.*)$", tail, re.I)
            if m and m.group(1).lower() == "that":
                fyi = m.group(2).strip()
            else:
                tail = m.group(2) if m else tail
                rest, low = tail.strip(), tail.strip().lower()
                if verb == "ask" and not m:
                    danger = bool(DESTRUCTIVE.search(rest))
                    if re.match(r"(?:whether|if|what|how|when|why|which|who|where)\b", rest, re.I):
                        return PREFIX + "please let me know " + rest.rstrip("?. ") + ".", danger
                    if not danger:
                        return PREFIX + cap(rest) + ("" if rest.endswith("?") else "?"), False
        if fyi is not None:
            if DESTRUCTIVE.search(fyi):
                return (PREFIX + "FYI only, not an order (do not delete, overwrite, reset or force-push anything because of it, and ask first if unsure): "
                        + fyi + "."), True
            return PREFIX + "FYI, " + fyi + ".", False
    if not rest:
        return "", False
    if DESTRUCTIVE.search(rest):
        return _question(rest)
    if low == "commit":
        rest = "commit all the uncommitted changes"
    if re.match(r"^commit\b", low):
        return PREFIX + rest + ". Follow this project's own commit rules, stage by explicit path, and report back when done.", False
    return PREFIX + cap(rest) + ("" if rest[-1:] in ".?!" else "."), False


# ------------------------------------------------------------------------------------------------ answers
def rows_for(snap, pid):
    rows = [s for s in (snap or {}).get("sessions", []) or [] if s.get("project") == pid or s.get("tmux") == pid]
    return sorted(rows, key=lambda s: (bool(s.get("live")), s.get("last") or 0), reverse=True)


def state_word(s):
    return {"needs-input": "waiting on you", "working": "working", "idle": "idle", "ended": "ended"}.get(s.get("state"), s.get("state") or "unknown")


def one_line(s, now):
    st = s.get("state")
    nm = nice(s.get("project") or s.get("tmux"))
    if st == "needs-input":
        return f"{nm}: waiting on you ({shorten(s.get('wait_what') or 'a question or a permission prompt', 90)})"
    if st == "working":
        p = s.get("progress") or {}
        tail = f", step {p['step']}" if p.get("step") and p.get("kind") != "done" else ""
        return f"{nm}: working {dur(now - (s.get('since') or now))} on “{shorten(s.get('task') or 'its current request', 70)}”{tail}"
    return f"{nm}: {state_word(s)}" + (f" since {hm(s['since'])}" if s.get("since") else "")


def _progress(s, now):
    p = s.get("progress")
    if not p:
        return None
    return p


def eta_answer(pid, snap, reg, now):
    rows = rows_for(snap, pid)
    nm = nice(pid)
    if not rows:
        run = "its tmux session is up" if pid in reg.running else "it is not running"
        return {"kind": "answer", "text": f"There is no live session for {nm} in Claude Control ({run}), so no ETA exists. Tell me to message it and I will queue a note that opens it.",
                "evidence": "session registry: no session row"}
    s = rows[0]
    p, st = _progress(s, now), s.get("state")
    last = shorten(s.get("task") or "", 90)
    ev = []
    if st == "needs-input":
        t = f"{nm} is not progressing: it is waiting on you ({shorten(s.get('wait_what') or 'a question or a permission prompt', 120)}). There is no ETA while it waits."
        ev.append("activity log: needs-input")
    elif st == "idle" or st == "ended":
        t = f"{nm} is {state_word(s)}" + (f" since {hm(s['since'])}" if s.get("since") else "") + "; nothing is running."
        if last:
            t += f" Its last request was “{last}”."
        if p and p.get("kind") != "done" and (p.get("eta") or (p.get("step") and p["step"] != "-")) and st == "idle":
            t = f"{nm} is idle between turns since {hm(s['since'])}" if s.get("since") else f"{nm} is idle between turns"
            t += "; its progress line is still open:" + (f" step {p['step']}" if p.get("step") and p["step"] != "-" else "")
            t += (f", ETA {hm(p['eta'])}" if p.get("eta") else "") + (f" (“{shorten(p.get('text'), 80)}”)" if p.get("text") else "") + f". Set {dur(now - p['set'])} ago; that is the session's own estimate."
            ev.append("progress line (open) + activity log: idle")
        elif p and p.get("kind") == "done":
            t += f" It marked “{shorten(p.get('text'), 80)}” done at {hm(p['set'])}."
        if not ev:
            ev.append("activity log: idle" + (" + progress line (done)" if p and p.get("kind") == "done" else ""))
    else:
        worked = now - (s.get("since") or now)
        if p and p.get("kind") != "done" and p.get("eta"):
            left = p["eta"] - now
            t = (f"{nm}: ETA {hm(p['eta'])} (in {dur(left)})" if left > 0 else f"{nm}: it said it would be done by {hm(p['eta'])}, {dur(-left)} ago, and is still working")
            t += (f", step {p['step']}" if p.get("step") and p["step"] != "-" else "") + (f" of “{shorten(p.get('text'), 80)}”" if p.get("text") else "") + "."
            t += f" That is the session's own estimate, set {dur(now - p['set'])} ago."
            ev.append("progress line (the session's own ETA)")
        else:
            t = f"No ETA recorded for {nm}. It has been working {dur(worked)} on “{last or 'its current request'}”"
            t += (f" (step {p['step']}, “{shorten(p.get('text'), 60)}”)" if p and p.get("step") and p["step"] != "-" else "") + "."
            ev.append("activity log: working since " + hm(s.get("since") or now))
        tu = s.get("turns") or {}
        if tu.get("median"):
            t += f" Its recent requests took about {dur(tu['median'])} each (median of {tu.get('n', '?')}); that is a guide, not an ETA."
            ev.append("turn history")
        if s.get("helper_text"):
            t += f" Helpers running: {s['helper_text']}."
    return {"kind": "answer", "text": t, "evidence": "; ".join(ev) or "activity log", "session": pid}


def status_answer(pid, snap, reg, now):
    rows = rows_for(snap, pid)
    if not rows:
        return eta_answer(pid, snap, reg, now)
    s = rows[0]
    st, p = s.get("state"), s.get("progress")
    parts = [one_line(s, now) + "."]
    d = s.get("doing") or {}
    if st == "working" and d.get("tool"):
        parts.append(f"Right now: {d['tool']}{(' ' + shorten(d.get('what'), 50)) if d.get('what') else ''}.")
    if st in ("idle", "ended") and s.get("task"):
        parts.append(f"Its last request was \u201c{shorten(s['task'], 90)}\u201d.")
    if st == "working" and p and p.get("kind") != "done" and p.get("eta"):
        left = p["eta"] - now
        parts.append(f"Its own ETA: {hm(p['eta'])}" + (f" (in {dur(left)})." if left > 0 else f" ({dur(-left)} ago)."))
    elif st == "working":
        parts.append("No ETA recorded.")
    if s.get("ctx"):
        parts.append(f"Context {s['ctx']}.")
    if (s.get("handoff") or {}).get("n"):
        parts.append(f"{s['handoff']['n']} handoff note(s) waiting for it.")
    return {"kind": "answer", "text": " ".join(parts), "evidence": "activity log" + (" + progress line" if p else ""), "session": pid}


def needs_answer(snap, now):
    rows = [s for s in (snap or {}).get("sessions", []) or [] if s.get("state") == "needs-input"]
    if not rows:
        return {"kind": "answer", "text": "Nothing is waiting on you. Every session is working or idle.", "evidence": "activity log: no needs-input rows"}
    lines = [one_line(s, now) for s in rows]
    return {"kind": "answer", "text": f"{len(rows)} waiting on you:\n" + "\n".join("• " + x for x in lines), "evidence": "activity log: needs-input",
            "speak": f"{len(rows)} session{'s need' if len(rows) != 1 else ' needs'} you: " + ", ".join(nice(s.get('project')) for s in rows[:4]) + "."}


def list_answer(snap, now, idle_only=False):
    rows = [s for s in (snap or {}).get("sessions", []) or [] if s.get("state") != "ended"]
    if not rows:
        return {"kind": "answer", "text": "No live sessions in Claude Control right now.", "evidence": "activity log"}
    want = [s for s in rows if s.get("state") == "idle"] if idle_only else rows
    order = {"needs-input": 0, "working": 1, "idle": 2}
    want = sorted(want, key=lambda s: (order.get(s.get("state"), 3), -(now - (s.get("since") or now))))
    c = {k: sum(1 for s in rows if s.get("state") == k) for k in ("needs-input", "working", "idle")}
    head = (f"{len(want)} idle" if idle_only else f"{c['working']} working, {c['needs-input']} waiting on you, {c['idle']} idle")
    shown = want[:10]
    t = head + ":\n" + "\n".join("• " + one_line(s, now) for s in shown) + (f"\n… and {len(want) - 10} more" if len(want) > 10 else "")
    return {"kind": "answer", "text": t, "evidence": "activity log", "speak": head + "."}


def usage_answer(snap, now):
    L = (snap or {}).get("limits") or {}
    if L.get("fh_pct") is None and L.get("sd_pct") is None:
        return {"kind": "answer", "text": "I have no usage reading right now (the status-line cache is empty).", "evidence": "usage-weekly-warn: no data"}
    out = []
    if L.get("fh_pct") is not None:
        out.append(f"5-hour window: {round(L['fh_pct'])}% used, {round(100 - L['fh_pct'])}% left, resets {hm(L['fh_reset'])} (in {dur(L['fh_reset'] - now)})" if L.get("fh_reset") else f"5-hour window: {round(L['fh_pct'])}% used")
    if L.get("sd_pct") is not None:
        r = ""
        if L.get("sd_reset"):
            r = ", resets " + datetime.datetime.fromtimestamp(L["sd_reset"], LONDON).strftime("%a %H:%M") if LONDON else ""
        out.append(f"Weekly: {round(L['sd_pct'])}% used, {round(100 - L['sd_pct'])}% left{r}")
    age = L.get("record_age_sec")
    t = ". ".join(out) + "."
    if isinstance(age, (int, float)) and age > 900:
        t += f" (The reading is {dur(age)} old.)"
    return {"kind": "answer", "text": t, "evidence": "Claude Code's own status-line reading", "speak": say(t)}


HELP = ("Ask me about your sessions or give a session a job.\n"
        "• “What is remote-browser doing?” “ETA for my-game to finish?” “Which sessions need me?” “How much usage is left?” "
        "(answered at once, from Claude Control)\n"
        "• “Commit all the uncommitted files in my-app” “In homelab create another random 3d model house” “Tell my-game to run the tests” "
        "(I show you the message first; nothing is sent until you press Send)")


ADDRESS = re.compile(r"^(?:(?:hey|hi|hello|ok|okay|right|so|now|please)\b[,\s]*)*claude control\b(?:\s*[,:;]\s*|\s+(?=(?:can|could|would|will|please|i)\b))", re.I)
UNKNOWN_PATS = [
    re.compile(r"^(?:please\s+)?(?:tell|ask|message|msg|ping|notify|remind)\s+(?:the\s+)?([a-z0-9][\w-]*)(?=\s+(?:to|that|about|whether|if|what|how|when|why)\b|\s*:)", re.I),
    re.compile(r"\b(?:in|on|for|inside|within|to)\s+(?:the\s+|my\s+|our\s+)?([a-z0-9][\w-]*(?:\s+[a-z0-9][\w-]*)?)\s+(?:session|project|repo|repository|folder)\b", re.I),
    re.compile(r"\b(?:in|on|for|inside|within)\s+(?:the\s+|my\s+|our\s+)?([a-z0-9]+(?:-[a-z0-9]+)+)(?![\w-])", re.I),
    re.compile(r"^([a-z0-9]+(?:-[a-z0-9]+)+)\s*:\s", re.I),
]
NOT_NAMES = {"me", "it", "him", "her", "them", "us", "everyone", "everybody", "you", "this", "that", "session", "project", "all", "claude", "control"}


def unknown_name(text):
    """(name, (a, b)) when the request names a project the board does not know (no known project matched), else None."""
    for pat in UNKNOWN_PATS:
        m = pat.search(text)
        if m:
            nm = m.group(1)
            ws = [w for w in re.findall(r"[a-z0-9][\w-]*", nm.lower()) if w not in STOP]
            if ws and not all(w in NOT_NAMES for w in ws):
                return nm, (m.start(1), m.end(1))
    return None


def near_names(name, reg):
    """Known projects whose name genuinely resembles `name` (a clear threshold); empty otherwise."""
    pool = {}
    for i in reg.ids:
        pool[i.lower()] = i
        pool["".join(toks(i))] = i
    for g in reg.groups:
        pool[g.lower()] = g
    key = name.lower()
    flat = "".join(toks(name))
    best = []
    for k in {key, flat}:
        best += difflib.get_close_matches(k, list(pool), 3, 0.75)
    out = []
    for b in best:
        v = pool[b]
        if v not in out:
            out.append(v)
    return out[:3]


# ------------------------------------------------------------------------------------------------ the router
def route(text, snap, reg, now=None, project=None):
    """Decide what a sentence means. Returns a payload (kind answer|clarify|confirm|error); a confirm carries `plan`
    {session, message, strong} for handle() to keep until the owner confirms. Pure: reads only what it is given."""
    now = now or time.time()
    text = " ".join(str(text or "").split())
    if not text:
        return {"kind": "error", "text": "Type or say what you want.", "speak": "I did not hear anything."}
    if len(text) > MAX_TEXT:
        return {"kind": "error", "text": f"That is too long ({len(text)} characters, {MAX_TEXT} at most). Say the short version.", "speak": "That was too long."}
    stripped = ADDRESS.sub("", text, count=1).strip(" ,;:-")
    if stripped:  # "Claude Control, commit the files in homelab": the addressee is not the project
        text = stripped
    low = text.lower().strip(" ?!.")
    ms = []
    span = None
    if project and project in reg.ids:
        ms = [("id", project, 0, 0, 0)]
        typed = resolve(text, reg)  # the words the user typed for the project come out of the message
        if typed:
            t0 = next((m for m in typed if m[0] == "many"), typed[0])
            span = (t0[2], t0[3])
        else:
            un = unknown_name(text)
            span = un[1] if un else None
    else:
        ms = resolve(text, reg)
        if len(ms) > 1 and ms[0][0] == "id" and ms[0][1] == "claude-control" and not strip_polite(text[:ms[0][2]]):
            ms = ms[1:]  # addressed by name without punctuation: the first mention is the addressee
        span = (ms[0][2], ms[0][3]) if ms and (ms[0][3] > ms[0][2]) else None
        if not ms:
            un = unknown_name(text)
            span = un[1] if un else None  # an unknown project's name comes out of the request, so the verb is still seen
    if HELP_RE.match(low) and not ms:
        return {"kind": "answer", "text": HELP, "speak": "Ask what a session is doing, or tell one what to do. I will show you the message before anything is sent."}
    rel = RELAY.match(strip_polite(text))
    if rel and rel.group(1).lower() == "ask" and ms and re.search(r"\b(?:doing|working on|progress|status|eta|up to|busy|idle|finish(?:ed)?|done)\b", text, re.I):
        rel = None  # "ask X what it is doing" is answered from the board, no need to bother the session
    rest = instruction(text, span)
    first = (re.match(r"[a-z']+", rest.lower()) or [""])[0] if rest else ""
    if rel and not re.match(r"^(?:please\s+)?(?:tell)\s+me\b", strip_polite(text).lower()):
        action = True
    elif first in ("show", "list", "look", "explain", "report", "answer", "reply"):
        action = bool(ms) and first in ("explain", "report", "answer", "reply") and not QUESTION_START.match(rest) and bool(re.search(r"\bto\b|\bthe\b", rest))
    else:
        action = first in ACTION
    if action:
        if not ms:
            un = unknown_name(text)
            if un:
                near = []
                for n in near_names(un[0], reg):
                    sid2 = n if n in reg.ids else reg.default_of(n)
                    if sid2 and sid2 not in near:
                        near.append(sid2)
                msg = f"I don't know a project called {un[0]}."
                if near:
                    msg += " Did you mean " + " or ".join(nice(i) for i in near) + "? Nothing has been sent."
                else:
                    msg += " Nothing has been sent."
                out = {"kind": "clarify", "text": msg, "speak": f"I do not know a project called {un[0]}."}
                if near:
                    out["options"] = [{"label": nice(i), "project": i} for i in near]
                return out
            names = [i for i in sorted(reg.running) if i != "ad-hoc"][:6]
            return {"kind": "clarify", "text": "Which project should I send that to? Say it again with the project's name, for example “"
                    + rest.rstrip(".") + " in " + (names[0] if names else "my-project") + "”.", "options": [{"label": nice(i), "project": i} for i in sorted(reg.running)[:8]],
                    "speak": "Which project should I send that to?"}
        sid, opts = pick(ms[0], reg)
        if not sid:
            return {"kind": "clarify", "text": f"“{text[ms[0][2]:ms[0][3]]}” could be more than one session. Which one?",
                    "options": [{"label": nice(i), "project": i} for i in opts[:10]], "speak": "Which session did you mean?"}
        msg, strong = body_of(rest)
        if not msg or len(rest) < 3:
            return {"kind": "clarify", "text": f"I found {nice(sid)} but not what to ask it. Try “tell {sid} to …”.", "speak": "I did not catch what to tell it."}
        running = sid in reg.running or bool(rows_for(snap, sid) and rows_for(snap, sid)[0].get("live"))
        blocked = any(s.get("state") == "needs-input" for s in rows_for(snap, sid))
        via = "queue" if (not running or blocked) else "prompt"
        defaulted = ms[0][0] == "group"
        why = ("it is not running, so this is queued as a handoff note and its session is opened" if not running else
               "it is waiting on a permission prompt or question, so this goes as a handoff note rather than being typed into the prompt" if blocked else
               "it is running, so this is typed into its session as a message from you")
        card = f"Send to {nice(sid)}" + (" (the integrator, by default)" if defaulted and sid.endswith("--integrator") else "") + f": “{msg}”"
        return {"kind": "confirm", "text": card, "session": sid, "message": msg, "mode": via, "strong": strong, "why": why,
                "plan": {"session": sid, "message": msg, "strong": strong},
                "speak": ("Confirm: send " + ("a question " if strong else "a message ") + f"to {nice(sid)}. Send it, or cancel?"), "evidence": "rules: request relayed, nothing sent yet"}
    # questions
    if ms and len({m[1] for m in ms if m[0] == "id"} | {m[1] for m in ms if m[0] == "group"}) >= 1:
        ids, amb = [], None
        for m in ms[:3]:
            sid, opts = pick(m, reg)
            if sid and sid not in ids:
                ids.append(sid)
            elif not sid and amb is None:
                amb = (m, opts)
        if not ids and amb:
            return {"kind": "clarify", "text": f"“{text[amb[0][2]:amb[0][3]]}” could be more than one session. Which one?",
                    "options": [{"label": nice(i), "project": i} for i in amb[1][:10]], "speak": "Which session did you mean?"}
        if ids:
            fn = eta_answer if ETA_WORDS.search(text) and not re.search(r"\bwhat\b.*\bdoing\b", low) else status_answer
            if fn is status_answer and not STATUS_RE.search(text) and not ETA_WORDS.search(text) and not QUESTION_START.match(low):
                return {"kind": "clarify", "text": f"I found {nice(ids[0])}, but I could not tell what you want. Ask “what is {ids[0]} doing?”, “ETA for {ids[0]}?”, or tell it something: “tell {ids[0]} to …”.",
                        "speak": "I could not tell what you want."}
            outs = [fn(i, snap, reg, now) for i in ids]
            r = dict(outs[0])
            if len(outs) > 1:
                r["text"] = "\n".join(o["text"] for o in outs)
                r["session"] = None
            r["speak"] = say(outs[0]["text"])
            return r
    if NEEDS_RE.search(text) and not ms:
        return needs_answer(snap, now)
    if USAGE_RE.search(text) and not ms:
        return usage_answer(snap, now)
    if LIST_RE.search(text) or re.match(r"^(?:any )?(?:sessions? )?(?:working|running|idle)\b", low):
        return list_answer(snap, now, idle_only=bool(IDLE_RE.search(text)) and not re.search(r"\bworking|doing\b", low))
    return {"kind": "clarify", "text": "I could not tell what you want me to do, so I have sent nothing. " + HELP, "speak": "I could not tell what you want. Ask what a session is doing, or tell one what to do."}


# ------------------------------------------------------------------------------------------------ pending sends
_PENDING = {}
_LOCK = threading.Lock()


def _gc(now):
    for k in [k for k, v in _PENDING.items() if v["exp"] < now]:
        _PENDING.pop(k, None)


def keep(who, plan, now):
    with _LOCK:
        _gc(now)
        while len(_PENDING) >= 50:
            _PENDING.pop(next(iter(_PENDING)), None)
        tok = secrets.token_hex(12)
        _PENDING[tok] = {"who": who, "plan": plan, "exp": now + TOKEN_TTL}
    return tok


def take(who, tok, now, consume=True):
    with _LOCK:
        _gc(now)
        e = _PENDING.get(str(tok or ""))
        if not e or e["who"] != who:
            return None
        if consume:
            _PENDING.pop(str(tok), None)
        return e["plan"]


# ------------------------------------------------------------------------------------------------ delivery
def _handoff_from():
    """The folder `handoff` runs in: it names the sender from its working directory. BOARD_HANDOFF_FROM (a project folder)
    sets it; unset or missing, the board service's own working directory is used."""
    d = os.path.expanduser(os.environ.get("BOARD_HANDOFF_FROM") or "")
    return d if d and os.path.isdir(d) else None


def queue_handoff(session, message):
    """The `handoff` command, argument list (no shell). It validates the project, posts into a live session's inbox,
    and opens a closed one. HANDOFF_DIR, HANDOFF_NO_START and HANDOFF_NO_LIVE (tests) are honoured by the command."""
    try:
        r = subprocess.run(["handoff", session, message], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL,
                           cwd=_handoff_from())
    except (OSError, subprocess.SubprocessError) as e:
        return 500, {"ok": False, "error": f"handoff failed: {e}"}
    if r.returncode:
        return 502, {"ok": False, "error": (r.stderr or r.stdout).strip()[:200] or "handoff refused it"}
    return 200, {"ok": True, "via": "handoff"}


def deliver(session, message, mode):
    if not board_control.SESSION_RE.match(session or "") or ".." in session:
        return 400, {"ok": False, "error": "bad session name"}
    if mode == "prompt":
        return board_control.prompt(session, message)
    return queue_handoff(session, message)


def clean_message(m):
    m = re.sub(r"[\x00-\x1f\x7f]", " ", str(m or ""))
    m = " ".join(m.split())[:1200]
    return m if m.startswith(PREFIX) else PREFIX + m


# ------------------------------------------------------------------------------------------------ the route
_REG = {"at": 0, "rows": []}


def registry(snap, demo=False):
    if os.environ.get("BOARD_ASK_PROJECTS") is not None:  # tests: "a,b:running"
        rows = [{"id": x.split(":")[0], "running": x.endswith(":running")} for x in os.environ["BOARD_ASK_PROJECTS"].split(",") if x]
    elif demo:
        rows = []
    else:
        if time.time() - _REG["at"] > 20:
            try:
                code, d = board_control.projects()
                _REG["rows"] = d["projects"] if code == 200 else []
            except Exception:
                _REG["rows"] = []
            _REG["at"] = time.time()
        rows = _REG["rows"]
    return Registry(rows, snap)


def process(body, who, snap, reg, now=None, demo=False):
    """(status, payload) for one /api/ask body. No fence here (handle() does that)."""
    now = now or time.time()
    if body.get("cancel_token"):
        take(who, body["cancel_token"], now)
        return 200, {"ok": True, "kind": "answer", "text": "Cancelled. Nothing was sent.", "speak": "Cancelled."}
    tok = body.get("confirm_token")
    if tok:
        plan = take(who, tok, now)  # atomic check-and-consume: two parallel confirms cannot both deliver
        if not plan:
            return 410, {"ok": False, "kind": "error", "text": "That confirmation has expired or was already used. Ask again.", "speak": "That expired. Ask again."}
        sid = plan["session"]
        msg = clean_message(body["message"]) if body.get("message") else plan["message"]
        if body.get("message") and msg != plan["message"]:
            # Edit-then-Send: the danger check runs again on the words that will really be sent.
            typed = msg[len(PREFIX):]
            if DESTRUCTIVE.search(typed) and "this is a question" not in typed and "FYI only, not an order" not in typed:
                qmsg, _ = _question(typed.rstrip(" .") or typed)
                plan2 = {"session": plan["session"], "message": qmsg, "strong": True}
                why = "You edited the message and it now sounds destructive, so it goes as a question. Nothing was sent."
                new = keep(who, plan2, now)
                return 200, {"ok": True, "kind": "confirm", "session": plan["session"], "message": qmsg, "strong": True, "why": why, "mode": plan.get("mode"),
                             "text": f"Nothing sent yet. {why}", "confirm_token": new, "token": new, "expires": int(now + TOKEN_TTL),
                             "speak": "That edit sounds destructive. Confirm sending it as a question, or cancel."}
        if sid not in reg.ids:
            return 404, {"ok": False, "kind": "error", "text": f"I no longer know a project called {sid}.", "speak": "I do not know that project any more."}
        if demo:
            return 200, {"ok": True, "kind": "error", "text": "Demo mode: nothing is sent.", "speak": "This is a demo. Nothing was sent."}
        running = sid in reg.running or bool(rows_for(snap, sid) and rows_for(snap, sid)[0].get("live"))
        blocked = any(s.get("state") == "needs-input" for s in rows_for(snap, sid))
        mode = "prompt" if running and not blocked else "queue"
        code, out = deliver(sid, msg, mode)
        board_control.audit(who, "ask-send", f"{sid}: {len(msg)} chars via {mode}{' (question)' if plan.get('strong') else ''} -> {code}")
        if code != 200 or not out.get("ok"):
            return code if code >= 400 else 502, {"ok": False, "kind": "error", "session": sid, "text": f"Could not reach {nice(sid)}: {out.get('error', 'unknown error')}. Nothing was sent. Ask again to get a fresh confirmation.",
                                                  "speak": "I could not reach that session. Nothing was sent. Ask again."}
        how = "typed into its running session" if mode == "prompt" else "queued as a handoff note (a closed session is opened to read it)"
        return 200, {"ok": True, "kind": "sent", "session": sid, "at": hm(now), "mode": mode, "message": msg,
                     "text": f"Sent to {nice(sid)} at {hm(now)}: {how}.", "speak": f"Sent to {nice(sid)}."}
    out = route(body.get("text"), snap, reg, now, project=str(body.get("project") or "") or None)
    plan = out.pop("plan", None)
    if plan:
        out["confirm_token"] = out["token"] = keep(who, plan, now)
        out["expires"] = int(now + TOKEN_TTL)
    out.setdefault("speak", say(out.get("text", "")))
    board_control.audit(who, "ask", f"{out['kind']}{(' ' + out['session']) if out.get('session') else ''}: {len(str(body.get('text') or ''))} chars")
    return 200, dict(out, ok=out["kind"] != "error")


def handle(handler, state, send):
    """POST /api/ask. `state(demo)` is the board's snapshot, `send(code, ctype, bytes)` its responder."""
    def reply(code, d):
        send(code, "application/json", json.dumps(d).encode())
    if not board_control.allowed(handler):
        return reply(403, {"ok": False, "kind": "error", "text": "Asking needs Claude Control opened through Tailscale HTTPS by its owner."})
    if not board_control.same_origin(handler):
        return reply(403, {"ok": False, "kind": "error", "text": "cross-origin request refused"})
    try:
        n = int(handler.headers.get("Content-Length") or 0)
        body = json.loads(handler.rfile.read(n) or b"{}") if n <= 20000 else None
    except ValueError:
        body = None
    if not isinstance(body, dict):
        return reply(400, {"ok": False, "kind": "error", "text": "bad request"})
    demo = bool(body.get("demo"))
    try:
        snap = state(demo)
        snap = {k: v for k, v in snap.items() if not str(k).startswith("_")}
        code, out = process(body, board_control.caller(handler), snap, registry(snap, demo), demo=demo)
    except Exception as e:  # a bug here must never take the page down
        code, out = 500, {"ok": False, "kind": "error", "text": f"Something broke in Claude Control ({type(e).__name__}). Nothing was sent."}
    reply(code, out)


def page_js():
    with open(os.path.join(os.path.dirname(os.path.realpath(__file__)), "board_ask_client.js"), encoding="utf-8") as f:
        return "<script>\n" + f.read() + "\n</script>"
