"""board_car: what the Android Auto companion app shows on the car screen for one session.

The car shows a session's latest reply as text under its state, short enough to glance at. The board's
/api/state carries only a ~120-character `say` line; this gives the same reply board_speech reads aloud
(the answer after the last tool call, as it should sound: no code, paths or markdown marks), cut at a word
boundary to a car-sized length. Standard library only; reads nothing but the session's own transcript.

Route (owner only, like every control; to be wired into board_control.handle_post):
  POST /api/control/car-reply {session}  -> {ok, text, chars, cut, done, at}
"""
import re

import board_speech

LIMIT = 700  # what the car may show when parked; the app shortens further while driving


def clip(text, n=LIMIT):
    """Whole words, an ellipsis when cut; paragraph breaks kept (the car shows them as line breaks)."""
    t = re.sub(r"[ \t]+", " ", str(text or "")).strip()
    t = re.sub(r"\n{3,}", "\n\n", t)
    if len(t) <= n:
        return t, False
    cut = t.rfind(" ", 0, n - 1)
    cut = cut if cut > n // 2 else n - 1
    return t[:cut].rstrip(" ,;:") + "…", True


def reply(session, find_transcript, limit=LIMIT):
    """(status, payload) for the car-reply route. `find_transcript` is board_control._session_transcript."""
    if not re.match(r"^[A-Za-z0-9._-]{1,80}$", str(session or "")):
        return 400, {"ok": False, "error": "bad session name"}
    tp = find_transcript(session)
    if not tp:
        return 404, {"ok": False, "error": "no running Claude session there to read from"}
    r = board_speech.last_reply(tp)
    if not r:
        return 404, {"ok": False, "error": "no reply yet in this session"}
    said = board_speech.speakable(r["text"])
    if not re.search(r"\w", said):
        said = "(The reply is only code.)"
    text, cut = clip(said, max(80, min(int(limit or LIMIT), 4000)))
    return 200, {"ok": True, "text": text, "chars": len(said), "cut": cut, "done": r["done"], "at": r["at"]}
