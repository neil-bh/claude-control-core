"""board_util: small helpers several board modules each used to carry their own copy of. A leaf: it imports nothing from
the other board modules, so any of them may import it. Each module keeps its own public name (SESSION_RE, _BAD, _VER_RE,
human) by assignment, so callers and tests are unchanged."""
import json
import os
import re
import time

# a tmux session / project id as the board accepts it
SESSION_RE = re.compile(r"^[A-Za-z0-9._-]{1,80}$")

# control characters and the bidi / zero-width marks (LRM RLM, embeddings and overrides, isolates, BOM): never kept in a name or a note
BAD = re.compile("[\x00-\x1f\x7f-\x9f\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]")

# an app version: 1 to 4 dotted numbers
VER_RE = re.compile(r"\d{1,4}(\.\d{1,4}){0,3}")


def human(n):
    """A byte count as '512 B', '1.5 KB', '3.0 MB', '2.0 GB'."""
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024


# the owner's settings from board.json (<config dir>/board.json), read at most every 5 seconds. Nothing here is required:
#   "owner_name": "the owner"                     how the Ask box introduces the owner to a session (default "The owner")
#   "files_dir": "/data/files"               where Files keeps its inbox and upload spool (default ~/.local/share/claude-board/files)
#   "groups": {"my-game": {"roles": ["integrator", "director"], "default": "integrator"}}
#                                            project groups whose children are standing roles; any other child is a helper
_CFG = {"at": 0.0, "val": {}}


def board_config():
    if time.time() - _CFG["at"] > 5:
        try:
            d = os.environ.get("BOARD_CONFIG_DIR") or os.path.expanduser("~/.config/claude-board")
            with open(os.path.join(d, "board.json"), encoding="utf-8") as f:
                v = json.load(f)
            _CFG["val"] = v if isinstance(v, dict) else {}
        except (OSError, ValueError):
            _CFG["val"] = {}
        _CFG["at"] = time.time()
    return _CFG["val"]


def owner_name():
    n = board_config().get("owner_name")
    return n.strip()[:40] if isinstance(n, str) and n.strip() else "The owner"


def server_name():
    """What the interface calls this computer: `server_name` in board.json, else "this computer"."""
    n = board_config().get("server_name")
    return n.strip()[:40] if isinstance(n, str) and n.strip() else "this computer"


def fill(x):
    """Swap the host placeholders (@@HOST@@ mid-sentence, @@Host@@ at a sentence start) for server_name().
    Takes str or bytes and returns the same type; anything without a placeholder comes back untouched."""
    b = isinstance(x, (bytes, bytearray))
    if (b"@@H" if b else "@@H") not in x:
        return x
    n = server_name()
    sh = (board_config().get("server_short") or "Server")
    sh = sh.strip()[:20] if isinstance(sh, str) and sh.strip() else "Server"
    cap = n[:1].upper() + n[1:]
    if b:
        return bytes(x).replace(b"@@HOST@@", n.encode()).replace(b"@@Host@@", cap.encode()).replace(b"@@SHORT@@", sh.encode())
    return x.replace("@@HOST@@", n).replace("@@Host@@", cap).replace("@@SHORT@@", sh)


def group_cfg(group):
    """{"roles": (...), "default": role or None} for a project group named in board.json, else None."""
    g = (board_config().get("groups") or {})
    g = g.get(group) if isinstance(g, dict) else None
    if not isinstance(g, dict):
        return None
    roles = tuple(r for r in (g.get("roles") or []) if isinstance(r, str))
    d = g.get("default")
    return {"roles": roles, "default": d if isinstance(d, str) else None}
