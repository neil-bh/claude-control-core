"""board_received: what the owner sends IN to the server (0.39.0, phase 5 of docs/plans/2026-11-17-shared-replaces-bridge.md).

"Shared with you" gets two tabs: Sent to you (what sessions handed him) and Received (what he sent). The Received tab
has an upload area (file picker, drag and drop, paste a picture), a caption and an optional "for project"; the phone's
Share sheet sends straight in through the board's PWA share_target (POST /share-target, handled in `board`). Every
received file is a share-store item with dir "in" (board_store.receive) plus a copy in the legacy-bridge inbox with
the bridge's name and caption sidecar, so `bridge inbox`, `claude-control inbox` and the scripts that read that folder
all see it.

"Send to session…" on a received item types one line into a running session's pane, through board_control.prompt
(the same guarded path as the board's message box): `the owner sent you a file: <path> — <caption>`.

Owner only, always: the routes below are reached through board_control.handle_post (Tailscale owner + same origin).
"""
import board_control
import board_store


def send_line(meta):
    """The line typed into the session for a received item, or None when its file is gone."""
    path = board_store.received_path(meta)
    if not path:
        return None
    cap = board_store.clean_text(meta.get("caption") or "", 500)
    proj = meta.get("project") or ""
    return f"the owner sent you a file: {path}" + (f" — {cap}" if cap else "") + (f" (for {proj})" if proj else "")


def handle(path, body, who):
    """(status, payload) for /api/control/received/*; the caller has already checked owner and origin."""
    if path == "/api/control/received/send":
        sid, session = str(body.get("id", "")), str(body.get("session", ""))
        m = board_store.get(sid) if board_store.ID_RE.match(sid) else None
        if not m or m.get("dir") != "in":
            code, out = 404, {"ok": False, "error": "no such received item"}
        else:
            line = send_line(m)
            if not line:
                code, out = 404, {"ok": False, "error": "that file is no longer on @@HOST@@"}
            else:
                code, out = board_control.prompt(session, line)
                if code == 200:
                    out = {"ok": True, "item": board_store.public(board_store.mark_sent(sid, session) or m)}
        name = "".join(c if c.isalnum() or c in "._-" else "?" for c in session)[:80]
        board_control.audit(who, "received-send", f"{sid if board_store.ID_RE.match(sid) else '?'} -> {name}: {code}")
        return code, out
    return 404, {"ok": False, "error": "unknown control"}

# 0.52.0: the drawer's Received tab (RECEIVED_JS) is gone: Files' From you tab (board_files.py) does this.
