"""board_windows: the board's side of Claude Control for Windows (the Go + Wails app in windows/).

The app is this board in a window, with the board's usage in the Windows notification area. It installs and
updates itself from here:

  GET /api/windows/latest.json      -> {ok, available, version, sha256, size, built, url, problem}
  GET /api/windows/ClaudeControl.exe -> the published build (application/vnd.microsoft.portable-executable)

Both are owner only (board_control.allowed: through tailscale serve, signed in as the server's owner), and the
download also only for the board's own page, a typed address or the app (Sec-Fetch-Site same-origin / none /
absent), like the Android companion's APK. Exactly these two paths: nothing in a path or query picks a file.

The exe is not in git: windows/tools/publish puts it, with windows.json holding its version, size and SHA-256, in
~/.local/share/claude-board/windows/ (BOARD_WINDOWS_DIR to test). Only the file windows.json names is served, and
only while its bytes still match the recorded size and SHA-256; the app checks the SHA-256 again before it swaps
itself. What the app reports about itself (POST /api/control/apps/report, app "windows") is board_apps.py's
(0.50.0), not this module's. Standard library only.
"""
import hashlib
import json
import os
import re

import board_control
import board_http
import board_util

NAME = "Claude Control for Windows"
EXE_PREFIX = "ClaudeControl"
EXE_TYPE = "application/vnd.microsoft.portable-executable"
EXE_MAX = 100 * 1048576  # the app refuses anything larger too (windows/internal/update.MaxSize)
LATEST, EXE = "/api/windows/latest.json", "/api/windows/ClaudeControl.exe"
# always fullmatch: "$" would let a trailing newline through, and the version goes into a header
_FILE_RE = re.compile(r"ClaudeControl-\d{1,4}(\.\d{1,4}){0,3}\.exe")
_VER_RE = board_util.VER_RE
_SHA = {}  # (path, mtime_ns, size) -> sha256 hex


def store_dir():
    return os.environ.get("BOARD_WINDOWS_DIR") or os.path.expanduser("~/.local/share/claude-board/windows")


def _sha256(path, st):
    key = (path, st.st_mtime_ns, st.st_size)
    got = _SHA.get(key)
    if got is None:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        got = h.hexdigest()
        _SHA.clear()
        _SHA[key] = got
    return got


def published():
    """(meta, path, problem). meta is None when nothing usable is published; problem then says why, plainly."""
    d = store_dir()
    try:
        with open(os.path.join(d, "windows.json"), encoding="utf-8") as f:
            m = json.load(f)
    except FileNotFoundError:
        return None, None, "No Windows build has been published here yet."
    except (OSError, ValueError):
        return None, None, "The published build's details cannot be read."
    if not isinstance(m, dict):
        return None, None, "The published build's details cannot be read."
    name, ver, sha = str(m.get("file", "")), str(m.get("version", "")), str(m.get("sha256", "")).lower()
    if not _FILE_RE.fullmatch(name) or not _VER_RE.fullmatch(ver) or not re.fullmatch(r"[0-9a-f]{64}", sha):
        return None, None, "The published build's details are not in the expected form."
    path = os.path.join(d, name)
    try:
        st = os.lstat(path)
    except OSError:
        return None, None, "The published build's file is missing."
    if not os.path.isfile(path) or os.path.islink(path) or os.path.dirname(os.path.realpath(path)) != os.path.realpath(d):
        return None, None, "The published build's file is not an ordinary file."
    if st.st_size != m.get("size") or st.st_size > EXE_MAX or st.st_size < 64:
        return None, None, "The published build's file is not the size that was recorded."
    try:
        if _sha256(path, st) != sha:
            return None, None, "The published build's file does not match its recorded checksum."
    except OSError:
        return None, None, "The published build's file cannot be read."
    return m, path, ""


def latest():
    m, _p, problem = published()
    out = {"ok": True, "name": NAME, "available": bool(m), "problem": problem,
           "version": "", "sha256": "", "size": 0, "built": "", "url": EXE}
    if m:
        out.update(version=str(m["version"]), sha256=str(m["sha256"]).lower(), size=m["size"],
                   built=str(m.get("built", ""))[:40], commit=str(m.get("commit", ""))[:40])
    return out


def handle_get(handler, path):
    """Answers /api/windows/*. Owner only, checked before anything else."""
    if not board_control.allowed(handler):
        return board_http.json(handler, 403, {"ok": False, "error": "Claude Control for Windows is for Claude Control's owner, through Tailscale"})
    if path == LATEST:
        return board_http.json(handler, 200, latest())
    if path == EXE:
        # any page the owner has open could ask (Tailscale names the device, not a cookie): only the board's own
        # page, a typed address, or the app itself (which sends no such header) may start a download
        if handler.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
            return board_http.json(handler, 403, {"ok": False, "error": "the download must be started from Claude Control itself"})
        m, fp, problem = published()
        if not m:
            return board_http.json(handler, 404, {"ok": False, "error": problem})
        try:
            with open(fp, "rb") as f:
                data = f.read(EXE_MAX + 1)
        except OSError:
            return board_http.json(handler, 404, {"ok": False, "error": "The published build's file cannot be read."})
        if hashlib.sha256(data).hexdigest() != str(m["sha256"]).lower() or data[:2] != b"MZ":
            return board_http.json(handler, 404, {"ok": False, "error": "The published build's file does not match its recorded checksum."})
        board_control.audit(board_control.caller(handler), "windows-exe", f"{m['version']} {len(data)} bytes")
        return board_http.send(handler, 200, EXE_TYPE, data,
                               (("Content-Disposition", f'attachment; filename="{EXE_PREFIX}-{m["version"]}.exe"'),
                                ("X-App-Version", str(m["version"])), ("X-Content-SHA256", str(m["sha256"]).lower())))
    return board_http.json(handler, 404, {"ok": False, "error": "unknown Windows app route"})
