"""board_speech: the board's voice — dictation into the message box, and a session's reply read aloud.

The speech models run in a separate warm process, `claude-speech` (127.0.0.1:8791, its own venv, set up by
tools/install-speech). This module is the board's side, standard library only:

  * last_reply(transcript) — the reply to read: the text Claude wrote after its last tool call in the latest
    turn (the answer, not the "let me check…" lines on the way), or, while it is still working, the newest
    text so far. `done` says whether the turn has ended.
  * speakable(markdown) — that reply as something worth hearing: code blocks, tables, paths, links and
    markdown marks are dropped or shortened, so it is read the way a person would read it out.
  * parts(text) — cut into sentences grouped into short pieces, the first one shortest, so the first audio
    is back in about a second and the rest is made while it plays.

Routes (in `board`, owner only through tailscale serve, like every control):
  POST /api/control/speak  {session, peek?}  -> {ok, id, parts, chars, at, done, preview}
  GET  /api/control/tts/<id>/<n>?voice=&speed=   -> audio (Ogg Opus) for piece n
  POST /api/control/stt    body = the recording  -> {ok, text}
  POST /api/control/speech -> {ok, up, voices}   is the speech service running?
Nothing here is sent anywhere but @@HOST@@'s own loopback.
"""
import collections
import hashlib
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request

ADDR = os.environ.get("CLAUDE_SPEECH_ADDR", "127.0.0.1:8791")
VOICES = ("af_heart", "af_bella", "af_nicole", "am_michael", "am_fenrir", "bf_emma", "bf_isabella", "bm_george", "bm_fable")
_CACHE = collections.OrderedDict()  # id -> pieces
_PEEK = {}  # transcript -> (mtime, size, reply)
_lock = threading.Lock()


# ---------------------------------------------------------------- which reply
def _tail(tp, max_bytes=4_000_000):
    size = os.path.getsize(tp)
    with open(tp, "rb") as f:
        f.seek(max(0, size - max_bytes))
        data = f.read()
    if size > max_bytes:
        data = data[data.find(b"\n") + 1:]
    return data


def _real_prompt(r):
    """A user record that starts a turn: the owner's own words (or a peer session's), not a tool result or a
    harness note."""
    if r.get("type") != "user" or r.get("isSidechain") or r.get("isCompactSummary"):
        return False
    if r.get("isMeta") and (r.get("origin") or {}).get("kind") != "peer":
        return False
    c = (r.get("message") or {}).get("content")
    if isinstance(c, str):
        c = [{"type": "text", "text": c}]
    for b in c if isinstance(c, list) else []:
        if isinstance(b, dict) and b.get("type") == "text":
            t = str(b.get("text") or "").strip()
            if t and not re.match(r"^<(command-|local-command|system-reminder|task-notification)", t):
                return True
    return False


def last_reply(tp):
    """{"text", "at", "done"} for the latest turn's reply, or None when the transcript has none."""
    try:
        st = os.stat(tp)
    except OSError:
        return None
    key = (st.st_mtime_ns, st.st_size)
    with _lock:
        hit = _PEEK.get(tp)
        if hit and hit[0] == key:
            return hit[1]
    turn = []  # (kind, text, ts, stop) since the last real prompt
    for raw in _tail(tp).split(b"\n"):
        try:
            r = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(r, dict) or r.get("isSidechain"):
            continue
        if _real_prompt(r):
            turn = []
            continue
        if r.get("type") != "assistant":
            continue
        m = r.get("message") or {}
        for b in m.get("content") or []:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "text" and str(b.get("text") or "").strip():
                turn.append(("text", str(b["text"]).strip(), str(r.get("timestamp") or ""), m.get("stop_reason")))
            elif b.get("type") == "tool_use":
                turn.append(("tool", "", str(r.get("timestamp") or ""), m.get("stop_reason")))
    texts = [x for x in turn if x[0] == "text"]
    if not texts:
        out = None
    else:
        last_tool = max((i for i, x in enumerate(turn) if x[0] == "tool"), default=-1)
        after = [x for x in turn[last_tool + 1:] if x[0] == "text"]
        done = bool(after) and after[-1][3] in ("end_turn", "stop_sequence", "max_tokens")
        pick = after if after else texts[-1:]
        out = {"text": "\n\n".join(x[1] for x in pick), "at": pick[-1][2], "done": done}
    with _lock:
        _PEEK[tp] = (key, out)
        while len(_PEEK) > 50:
            _PEEK.pop(next(iter(_PEEK)))
    return out


# ---------------------------------------------------------------- what to say
def _path_word(m):
    name = re.sub(r":\d+(?::\d+)?$", "", m.group(0).rstrip("/")).rsplit("/", 1)[-1]
    return name or "a path"


def speakable(md):
    """Markdown as it should sound. Code is never read character by character."""
    t = str(md or "").replace("\r", "")
    # fenced code: say there is some, once per block
    t = re.sub(r"(?ms)^\s*(```|~~~)[^\n]*\n.*?(^\s*\1\s*$|\Z)", "\n(There's a code block here.)\n", t)
    lines = []
    for ln in t.split("\n"):
        s = ln.strip()
        if re.match(r"^\|?\s*:?-{3,}", s):  # table rule
            continue
        if s.startswith("|") and s.count("|") >= 2:  # table row: its cells, as a list
            cells = [c.strip() for c in s.strip("|").split("|") if c.strip()]
            s = ", ".join(cells) + "."
        s = re.sub(r"^#{1,6}\s+(.*)$", r"\1.", s)  # heading: a sentence of its own
        s = re.sub(r"^>\s?", "", s)
        s = re.sub(r"^([-*+]|\d+[.)])\s+", "", s)  # bullet / number
        if re.fullmatch(r"[-*_=─-╿\s]{3,}", s):  # horizontal rule
            continue
        if s and not re.search(r"[.!?:;,)]$", re.sub(r"[*_`]+$", "", s)) and not s.endswith("(There's a code block here.)"):
            s += "."  # one line is one thought: end it, so it is not run into the next
        lines.append(s)
    t = "\n".join(lines)
    t = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", t)  # image
    t = re.sub(r"\[([^\]]+)\]\((?:https?://)?([^)/\s]+)[^)]*\)", r"\1", t)  # link: its words
    t = re.sub(r"https?://(?:www\.)?([^/\s)]+?)(?:[/?#][^\s)]*?)?(?=[.,;:!?]?(?:\s|\)|$))", r"a link to \1", t)  # bare URL: its site
    t = re.sub(r"(?<![\w.])(?:~|\.{1,2})?(?:/[\w.@+-]+){2,}/?(?::\d+(?::\d+)?)?", _path_word, t)  # paths: the file's name
    t = re.sub(r"(?<![\w./-])[\w.@+-]+(?:/[\w.@+-]+){2,}/?(?::\d+(?::\d+)?)?|(?<![\w./-])[\w.@+-]+/(?=[\w@+-]*[A-Za-z])[\w@+-]+\.[A-Za-z0-9]{1,6}(?::\d+)?(?![\w/])",
               _path_word, t)  # relative paths (two slashes, or one and a file name)
    t = re.sub(r"`([^`\n]{1,40})`", r"\1", t)  # short inline code: read it
    t = re.sub(r"`[^`\n]{41,}`", "(a command)", t)  # long inline code: name it
    t = re.sub(r"\*\*|__|(?<!\w)[*_](?=\S)|(?<=\S)[*_](?!\w)", "", t)  # emphasis marks
    t = re.sub(r"[←-⇿─-➿⬀-⯿\U0001F000-\U0001FAFF️]", " ", t)  # arrows, boxes, emoji
    t = re.sub(r"\b(?=[0-9a-f]*[a-f])[0-9a-f]{12,}\b", "", t)  # hashes, ids (not plain numbers)
    t = t.replace("&", " and ").replace(" -> ", " to ").replace("e.g.", "for example").replace("i.e.", "that is")
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r" ([.,;:!?])", r"\1", t)
    t = re.sub(r"\n{2,}", "\n\n", t).strip()
    return t


def parts(text, first=140, most=420):
    """Sentences grouped into pieces: the first short (it decides how soon the voice starts), the rest
    longer (fewer seams). A paragraph break always ends a piece."""
    out = []
    for para in re.split(r"\n\s*\n", text):
        para = re.sub(r"\s*\n\s*", " ", para).strip()
        if not para:
            continue
        if not re.search(r"[.!?:;)]$", para):
            para += "."
        sents = re.split(r"(?<=[.!?])\s+(?=[\"'(A-Z0-9])", para)
        cur = ""
        for s in sents:
            limit = first if not out else most
            while len(s) > most:  # one enormous sentence: break at a comma or a space
                cut = max(s.rfind(", ", 0, most), s.rfind("; ", 0, most))
                cut = cut + 1 if cut > most // 3 else (s.rfind(" ", 0, most) if s.rfind(" ", 0, most) > 0 else most)
                if cur:
                    out.append(cur)
                    cur = ""
                out.append(s[:cut].strip())
                s = s[cut:].strip()
            if cur and len(cur) + 1 + len(s) > limit:
                out.append(cur)
                cur = s
            else:
                cur = (cur + " " + s).strip()
            if not out and cur and len(cur) >= first // 2:  # the very first piece goes out as soon as it is a sentence
                out.append(cur)
                cur = ""
        if cur:
            out.append(cur)
    out = [p for p in out if re.search(r"\w", p)]
    if out:
        out[0:1] = _lead(out[0])
    return out


def _lead(p, short=80):
    """The first piece decides how soon the voice starts: Kokoro on @@HOST@@ makes about 1.5 s of audio a second,
    so a 140-character sentence is ~2.5 s of silence first. A long first sentence is cut at its first clause
    (comma, semicolon, colon or dash) of 25-90 characters; failing that, only a very long one is cut at a space
    near 60 characters. Cutting mid-clause would put a full stop's fall in the middle of a phrase."""
    if len(p) <= short:
        return [p]
    m = [x for x in re.finditer(r"[,;:]\s|\s[\u2013\u2014-]\s", p) if 25 <= x.end() <= 90]
    if m:
        cut = m[0].end()
    elif len(p) > 140:
        cut = p.rfind(" ", 0, 60)
        if cut < 30:
            return [p]
    else:
        return [p]
    head, tail = p[:cut].strip(), p[cut:].strip()
    return [head, tail] if re.search(r"\w", tail) else [p]


# ---------------------------------------------------------------- the routes
DIVIDER = re.compile(r"^[ \t]*---[ \t]*$", re.M)


def split_spoken(text):
    """Conversation Flow asks Claude for a short spoken part, a line of only `---`, then the normal reply.
    Returns (spoken, rest); with no divider the whole reply is both (read through speakable() as before)."""
    m = DIVIDER.search(text or "")
    if not m or not text[:m.start()].strip():
        return text, ""
    return text[:m.start()].strip(), text[m.end():].strip()


def say(text, max_chars=400):
    """A board-voice line (Conversation Flow: "Still running the tests", "That mentions push. Say send to send
    it."), cached like a reply so /api/control/tts/<id>/<n> speaks it."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()[:max_chars]
    if not re.search(r"\w", t):
        return 400, {"ok": False, "error": "nothing to say"}
    ps = parts(t)
    i = "say" + hashlib.sha1(t.encode()).hexdigest()[:13]
    with _lock:
        _CACHE[i] = ps
        _CACHE.move_to_end(i)
        while len(_CACHE) > 40:
            _CACHE.popitem(last=False)
    return 200, {"ok": True, "id": i, "parts": len(ps)}


def prepare(session, find_transcript, peek=False, text=False, part=""):
    if not re.match(r"^[A-Za-z0-9._-]{1,80}$", str(session or "")):
        return 400, {"ok": False, "error": "bad session name"}
    tp = find_transcript(session)
    if not tp:
        return 404, {"ok": False, "error": "no running Claude session there to read from"}
    r = last_reply(tp)
    if not r:
        return 404, {"ok": False, "error": "no reply yet in this session"}
    if peek:
        out = {"ok": True, "at": r["at"], "done": r["done"], "sig": hashlib.sha1((r["at"] + r["text"]).encode()).hexdigest()[:12]}
        if text:  # focus mode shows the reply it is about to read (owner only, like every /api/control route)
            out["text"] = r["text"][-12000:]
        return 200, out
    body, more = r["text"], ""
    if part in ("spoken", "rest"):  # Conversation Flow: the spoken part first, the rest on "details"
        spoken, rest = split_spoken(r["text"])
        body, more = (spoken, rest) if part == "spoken" else (rest or spoken, "")
    ps = parts(speakable(body))
    if not ps:
        return 200, {"ok": False, "error": "the reply has nothing to read aloud (only code)", "more": bool(more)}
    i = hashlib.sha1((tp + r["at"] + part + body).encode()).hexdigest()[:16]
    with _lock:
        _CACHE[i] = ps
        _CACHE.move_to_end(i)
        while len(_CACHE) > 40:
            _CACHE.popitem(last=False)
    return 200, {"ok": True, "id": i, "parts": len(ps), "chars": sum(map(len, ps)), "at": r["at"], "done": r["done"],
                 "sig": hashlib.sha1((r["at"] + r["text"]).encode()).hexdigest()[:12], "preview": ps[0][:120],
                 "more": bool(more), "ask": bool(re.search(r"\?[\s\"')]*$", body.strip()))}


def wait_reply(session, find_transcript, since, secs):
    """prepare(peek) that waits up to `secs` for a finished reply whose sig is not `since` (the read-aloud latch
    long-polls this instead of asking every 3 s: the reply is spoken ~0.25 s after Claude's turn ends). Cheap to
    repeat: last_reply is cached on the transcript's mtime and size."""
    end, memo = time.time() + secs, [0.0, None]

    def find(s):  # the registry scan is a glob; once every 3 s is plenty (a /clear starts a new transcript)
        if time.time() - memo[0] > 3:
            memo[:] = [time.time(), find_transcript(s)]
        return memo[1]
    while True:
        code, out = prepare(session, find, peek=True)
        if code != 200 or (out.get("done") and out.get("sig") != since) or time.time() >= end:
            return code, out
        time.sleep(0.25)


def _call(path, data=None, ctype="application/json", timeout=90):
    req = urllib.request.Request(f"http://{ADDR}{path}", data=data, method="POST" if data is not None else "GET",
                                 headers={"Content-Type": ctype, "X-Claude-Speech": "1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.headers.get("Content-Type", ""), r.read()


DOWN = "the speech service is not running on @@HOST@@ (systemctl --user start claude-speech)"


def audio(i, n, voice="af_heart", speed=1.0):
    """(status, content-type, bytes) for piece n of a prepared reply."""
    with _lock:
        ps = _CACHE.get(str(i))
    try:
        n = int(n)
    except (TypeError, ValueError):
        n = -1
    if not ps or not 0 <= n < len(ps):
        return 404, "application/json", b'{"ok":false,"error":"no such piece (prepare the reply again)"}'
    voice = voice if voice in VOICES else VOICES[0]
    try:
        speed = max(0.6, min(1.8, float(speed)))
    except (TypeError, ValueError):
        speed = 1.0
    try:
        return _call("/tts", json.dumps({"text": ps[n], "voice": voice, "speed": speed, "fmt": "ogg"}).encode())
    except urllib.error.HTTPError as e:
        return e.code, "application/json", e.read()
    except OSError as e:
        return 503, "application/json", json.dumps({"ok": False, "error": BUSY if _timed_out(e) else DOWN}).encode()


BUSY = "the speech service is still working on earlier audio; try again in a minute"


def _timed_out(e):
    return isinstance(e, TimeoutError) or isinstance(getattr(e, "reason", None), TimeoutError)


def stt(raw):
    try:
        _, _, body = _call("/stt", raw, "application/octet-stream", timeout=240)
        return 200, json.loads(body)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read())
        except ValueError:
            return e.code, {"ok": False, "error": f"speech service error {e.code}"}
    except OSError as e:
        return (504, {"ok": False, "error": BUSY}) if _timed_out(e) else (503, {"ok": False, "error": DOWN})


def status():
    try:
        _, _, body = _call("/health", timeout=3)
        j = json.loads(body)
        return 200, {"ok": True, "up": True, "ready": bool(j.get("stt") and j.get("tts")), "voices": list(VOICES)}
    except (OSError, ValueError):
        return 200, {"ok": True, "up": False, "ready": False, "voices": list(VOICES), "error": DOWN}
