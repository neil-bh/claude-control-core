"""board_settings: the owner's settings, saved with the profile. Python stdlib only.

One document per board (one owner, no accounts): <auth state dir>/settings.json, mode 600, written atomically under the auth
layer's lock. It holds an allow-listed set of the page's own preferences (the localStorage keys that are choices, never a
secret, token, URL or a thing that belongs to one device), each with the time it was last changed, so devices merge
last-write-wins PER KEY:  {"v": 1, "keys": {"board-theme": {"v": "dark", "t": 1763700000000}, ...}}   (t = ms since the epoch;
"v": null is a tombstone: the key was removed).

  GET  /api/auth/settings        class read   -> {"ok":true,"v":1,"keys":{...},"now":ms}
  POST /api/auth/settings/save   class owner  {"keys": {"<key>": {"v": "<text>"|null, "t": ms}}}
                                              -> the merged document, plus "rejected": [{"key","why"}]

The page side is board_settings_client.js (inlined into the head of every owner page): it seeds localStorage from the document
BEFORE the page's own scripts read it, wraps localStorage.setItem/removeItem for allow-listed keys and pushes changes back
debounced. localStorage stays the offline cache and the fallback.
"""
import os
import re
import time

import board_auth
import board_store

VERSION = 1
KEY_MAX = 64
VAL_MAX = 240          # characters per value
KEYS_MAX = 400         # keys in the document
SKEW_MS = 24 * 3600 * 1000  # a write stamped further ahead than this is refused (a wrong clock must not win forever)

# The allow-list. A key is a setting only when it matches one of these; everything else (device state, dismissals, history,
# anything that could hold a secret) is refused by the server, whatever the client sends. Schema = (pattern, max length, check).
_CHOICE = lambda v: bool(re.fullmatch(r"[A-Za-z0-9._ -]{0,40}", v))  # noqa: E731
_NUM = lambda v: bool(re.fullmatch(r"-?[0-9]{1,6}(\.[0-9]{1,16})?", v))  # noqa: E731
_FLAG = lambda v: v in ("0", "1", "on", "off")  # noqa: E731
SCHEMA = (
    (r"board-theme", lambda v: v in ("light", "dark", "auto")),                    # theme
    (r"board-style", lambda v: v in ("default", "bridge")),                         # style (board_themes.py)
    (r"board-tl-zoom|board-focus-size|board-term-font-[a-z0-9-]{1,16}", _NUM),   # density / layout sizes
    (r"board-tab|board-sky|board-usage-tab|board-usage-badge", _CHOICE),           # layout choices: tab, sky view, Usage tab/badge
    (r"board-cc-(ov|dv)-[A-Za-z0-9_-]{1,40}", lambda v: v in ("0", "1")),         # folded panels
    (r"board-viewer-wrap|board-chat-sys|board-focus-auto|board-haptics|board-chime", _FLAG),  # switches
    (r"board-focus-s", lambda v: bool(re.fullmatch(r"[A-Za-z0-9._,-]{0,80}", v))),  # Focus: the session last shown (a project id)
    (r"board-ask-speak", _FLAG),                                                   # Ask: read answers aloud
    (r"board-voice-(?!flow-|auto-)[a-z0-9-]{1,32}", lambda v: bool(re.fullmatch(r"[A-Za-z0-9._ -]{0,60}", v))),  # voice / speech choices
)
_COMPILED = [(re.compile(p), chk) for p, chk in SCHEMA]


def schema_names():
    return [p for p, _ in SCHEMA]


def check(key, val):
    """None when (key, val) may be stored, else why not. val None (a removal) needs only an allowed key."""
    if not isinstance(key, str) or len(key) > KEY_MAX:
        return "bad_key"
    for rx, chk in _COMPILED:
        if rx.fullmatch(key):
            if val is None:
                return None
            if not isinstance(val, str) or len(val) > VAL_MAX:
                return "bad_value"
            return None if chk(val) else "bad_value"
    return "not_allowed"


def _file():
    return board_auth._path(board_auth.state_dir(), "settings.json")


def load():
    d = board_auth._load(_file(), {})
    keys = d.get("keys") if isinstance(d, dict) else None
    out = {}
    for k, e in (keys if isinstance(keys, dict) else {}).items():
        if isinstance(e, dict) and isinstance(e.get("t"), int) and check(k, e.get("v")) is None:
            out[k] = {"v": e.get("v"), "t": e["t"]}
    return {"v": VERSION, "keys": out}


def public(extra=None):
    d = load()
    d["now"] = int(time.time() * 1000)
    d["ok"] = True
    if extra:
        d.update(extra)
    return d


def merge(incoming, now_ms=None):
    """Merge {key: {"v","t"}} into the stored document, last write wins per key. Returns (document, rejected)."""
    now_ms = int(time.time() * 1000) if now_ms is None else now_ms
    rejected = []
    if not isinstance(incoming, dict):
        return load(), [{"key": "", "why": "bad_request"}]
    with board_auth._txn():
        doc = load()
        keys = doc["keys"]
        changed = False
        for k, e in incoming.items():
            if not isinstance(e, dict):
                rejected.append({"key": str(k)[:KEY_MAX], "why": "bad_request"})
                continue
            v, t = e.get("v"), e.get("t")
            why = check(k, v)
            if why is None and (not isinstance(t, int) or isinstance(t, bool) or t <= 0):
                why = "bad_time"
            if why is None and t > now_ms + SKEW_MS:
                why = "future"
            if why is None and k not in keys and len(keys) >= KEYS_MAX:
                why = "too_many"
            if why:
                rejected.append({"key": str(k)[:KEY_MAX], "why": why})
                continue
            cur = keys.get(k)
            if cur is None or t > cur["t"]:
                if v is None and cur is None:
                    keys[k] = {"v": None, "t": t}  # a tombstone for a key this document never had still wins over older values
                else:
                    keys[k] = {"v": v, "t": t}
                changed = True
        if changed:
            board_auth._save(_file(), {"v": VERSION, "keys": keys})
    return {"v": VERSION, "keys": keys}, rejected


def reset():
    """Forget the document (the CLI / a test). The pages keep their own cached copy until they next sync."""
    with board_auth._txn():
        try:
            os.unlink(_file())
        except OSError:
            pass


# ---------------------------------------------------------------- HTTP (called from board_auth.HTTP_ROUTES)

def http_get(h, f, dev, b):
    return 200, public(), ()


def http_save(h, f, dev, b):
    doc, rejected = merge(b.get("keys"))
    board_auth.audit("settings_save", actor=dev["id"] if dev else "local", n=len(b.get("keys") or {}))
    out = {"ok": True, "v": VERSION, "keys": doc["keys"], "now": int(time.time() * 1000), "rejected": rejected}
    return 200, out, ()


# ---------------------------------------------------------------- the page side

def _client():
    here = os.path.dirname(os.path.realpath(__file__))
    try:
        with open(os.path.join(here, "board_settings_client.js"), encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


CLIENT_JS = _client()


def _api_client():
    try:
        with open(os.path.join(os.path.dirname(os.path.realpath(__file__)), "board_api_client.js"), encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


API_JS = _api_client()  # boardApi / boardEsc / boardSafeToast: one copy for every owner page (board_api_client.js)


def head_script(seed=True):
    """<script> for the head of an owner page: the allow-list, the document (so localStorage is seeded before any other script
    reads it) and the sync client. seed=False (a page that cannot know the owner) ships the client alone, which fetches."""
    data = {"names": schema_names(), "doc": load() if seed else None, "now": int(time.time() * 1000)}
    me = board_auth.profile_public() if seed else {}
    return ("<script>window.__ME=" + board_store.script_json(me) + ";window.__BSET=" + board_store.script_json(data)
            + ";" + CLIENT_JS.replace("</", "<\\/") + "\n" + API_JS.replace("</", "<\\/") + "</script>")


def inject(page, seed=True):
    """Put the settings script straight after <meta charset> (before every other script in the page)."""
    tag = '<meta charset="utf-8">'
    return page.replace(tag, tag + head_script(seed), 1)
