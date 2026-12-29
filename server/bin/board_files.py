"""board_files: Claude Control **Files** (phase A of docs/plans/2026-11-18-shared-rework.md).

"Shared with you" was a drawer on the board. It is now a page of its own at /files/, and an installable app of its
own (its manifest, icons, start URL, scope and Share target live under /files/), served by the same board process on
the same port, to the same owner (Tailscale-User-Login == owner, through `tailscale serve`), from the same store.
Nothing here imports the sessions UI: the board hands over two callables (TRANSCRIPT, VERSION) and routes requests.

Three tabs, named by direction:
  From Claude  what sessions handed the owner: share-store items (board_store, dir "out") and the files and pages read
               from transcripts (board_shares); a link to Secrets while secrets wait (Secrets is its own app)
  From you     what the owner sent to @@HOST@@ (uploads, the phone's Share sheet), with Send to session…
  server         browsing allow-listed server folders: phase C (a placeholder until then)
Questions are not files: open questions are answered in the board's Needs sheet (board_answer NEEDS_JS); Files
shows a one-line link to it while any is waiting.

Routes (all GET unless said):
  /files/  /files/from-you  /files/server[/…]  /files/i/<id-or-slug>  /files/c/<name>   the page (owner only; 403 otherwise)
  /files/manifest.webmanifest  /files/sw.js  /files/icon*.png|svg           the app's files (public, static)
  POST /files/share-target                                                 the Share sheet (handled by the board)
  /api/files/feed     owner only: transcript items, disk free, store usage split by direction
  /api/files/badge    owner only: the board's header count (unseen kept items; secrets have /api/secrets/badge)
Old links: /?shared=1[&q=|&secret=] and /?received=<ids> redirect here (legacy_redirect); /s/<id> still serves the
file itself (sessions' stable links), and a push for a kept file now opens /files/i/<id>.

The page: a full-screen app (phone: app bar, segmented tabs, filter chips, a dense list with thumbnails, a floating +;
desktop: a left rail, a list or grid, a preview pane on selection, drop anywhere). The viewer is board_viewer's.
A close button at the top left on every screen: back to the board when the board opened it (a flag the board
puts in this tab's sessionStorage, cc-files-from), else it closes its own window (Files as its own app).
"""
import html
import os
import re
import shutil
import urllib.parse
import zlib

import board_appbar
import board_auth_ui
import board_settings
import board_control
import board_icons
import board_http
import board_store
import board_util
import board_viewer

TRANSCRIPT = None   # set by the board: fn(demo) -> {"ready": bool, "items": [...]} (board_shares.public; no local paths)
VERSION = None      # set by the board: fn() -> its version string
# Files is an app in its own right, built into Claude Control and versioned apart from it. Bump it when Files itself
# changes (the history is FILES_CHANGELOG below).
FILES_VERSION = "1.6.1"
# What changed in each version, newest first, for the menu's "What's new" (docs/specs/app-changelog.md). A new
# FILES_VERSION needs its entry here: tools/test-board-changelog.py fails without one.
FILES_CHANGELOG = [
    {"version": "1.6.1", "date": "2026-12-29", "title": "Stable links open in Files too",
     "notes": ["A file with a lasting link (an editor or a report that is published again and again) now opens straight in Files from that link's name, as other files do. The Android app uses this when you tap a shared link.",
               "A link to a file that has been deleted now says so, instead of just opening the list."]},
    {"version": "1.6.0", "date": "2026-11-24", "title": "Opens with its frame already there",
     "notes": ["Files now paints its header, side list, tabs, filters and a placeholder list the moment the page starts, then fills the real files in without anything moving. Before, those parts appeared one by one after the page had loaded.",
               "The page's frame is sent before @@HOST@@ has finished reading your files, so a big store no longer delays the first picture.",
               "Placeholders hold still when Reduce motion is on."]},
    {"version": "1.5.0", "date": "2026-11-21", "title": "The same header as every app",
     "notes": ["Files' header now matches Secrets: the same back arrow, the title with Files' version beside it, search, and a round + button for Upload (it replaces the floating button on a phone).",
               "The 3-dots menu keeps view, select, Secrets, install and the Claude Control version; search is still an icon that opens a search box."]},
    {"version": "1.4.0", "date": "2026-11-20", "title": "Deleted means gone",
     "notes": ["A file you delete from Files stays deleted: it is no longer brought back from the old bridge on the next import, and the copies Files made for you in ~/Inbox go with it.",
               "Files keeps its own copy of every file, so a script that overwrites a published page or an edit in ~/Inbox can no longer change what Files holds.",
               "A caption or name with odd characters can no longer blank the page, and Files cannot be framed inside another site.",
               "Files you send from Telegram now also appear in ~/Inbox."]},
    {"version": "1.3.0", "date": "2026-11-20", "title": "Find anything, read any script",
     "notes": ["Search looks in From Claude and From you together, and also finds a file by the name the old bridge gave it (with its date stamp), by the other names it was sent under, and by a pasted old bridge link.",
               "Old bridge links (/in/, /out/, /raw/, /item/ and #name) open the matching file in Files.",
               "Files from the old bridge now show on project pages too.",
               "Code is coloured in the viewer: PowerShell, shell, batch (.ps1 .sh .bat .cmd), Python, JavaScript, JSON, YAML, TOML, INI, CSS, HTML and more, in light and dark. A web page has a View source chip."]},
    {"version": "1.2.0", "date": "2026-11-18", "title": "Attachments go through Files",
     "notes": ["Files you attach in a session's message box, drop on a terminal or paste into it now upload the same way as in Files: "
               "with progress, cancel and retry, and they carry on after a dropped connection.",
               "Pick from Files attaches something already in Files to a message."]},
    {"version": "1.1.0", "date": "2026-11-18", "title": "Big uploads that resume",
     "notes": ["Send files up to 4 GB; each shows its progress, speed and time left, with Pause, Resume and Cancel.",
               "An upload cut off by a dropped connection or a reload carries on from where it stopped.",
               "What you send lands in ~/Inbox on @@HOST@@."]},
    {"version": "1.0.0", "date": "2026-11-18", "title": "Files, an app of its own",
     "notes": ["\"Shared with you\" becomes Files: a full page that looks like a phone's Files app, and installs as its own app.",
               "Three tabs: From Claude, From you and server, with search, filters, a grid view and pinning."]},
]
PWA = os.path.join(os.path.dirname(os.path.realpath(__file__)), "pwa")
STATIC = {"/files/manifest.webmanifest": ("files-manifest.webmanifest", "application/manifest+json"),
          "/files/sw.js": ("files-sw.js", "text/javascript; charset=utf-8"),
          "/files/icon.svg": ("files-icon.svg", "image/svg+xml"),
          **{f"/files/icon-{n}.png": (f"files-icon-{n}.png", "image/png") for n in (32, 96, 192, 512)},
          "/files/icon-maskable-512.png": ("files-icon-maskable-512.png", "image/png")}
PAGE_RE = re.compile(r"^/files/(?:from-you|server(?:/.*)?|i/[A-Za-z0-9._-]{1,80}|c/[A-Za-z0-9._ -]{1,80})?$")
CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-src 'self'; "
       "img-src data: blob: 'self'; media-src 'self' blob:; font-src 'self'; manifest-src 'self'; worker-src 'self'; "
       "base-uri 'self'; form-action 'none'")


def legacy_redirect(q):
    """Where an old drawer link (/?shared=1…, /?received=…) goes now, or None. q: parse_qs of the query."""
    one = lambda k: (q.get(k) or [""])[0]
    if "received" in q:
        keep = {k: one(k) for k in ("received", "rerr") if k in q}
        return "/files/from-you?" + urllib.parse.urlencode(keep)
    if one("shared") != "1":
        return None
    qid, sec = one("q"), one("secret")
    if re.fullmatch(r"[0-9a-f]{12}", qid):
        return "/?needs=1&q=" + qid       # a question: the board's Needs sheet
    if re.fullmatch(r"[0-9a-f]{12}", sec):
        return "/secrets/?secret=" + sec
    return "/files/"


# The old legacy-bridge gallery's links (in Telegram history and project docs) land on the Files item.
#   /files/bridge/<box>/<name>   the canonical form (box: in, out, inbox, outbox, any)
#   /in/<name>  /out/<name>  /raw/<name>  /item/<box>/<name>   the gallery's own paths (/#<name> is forwarded by the page)
BRIDGE_PATHS = ("/in/", "/out/", "/raw/", "/item/", "/files/bridge/")


def bridge_ref(path):
    """(box, name) for an old bridge link path, else None. box is in, out or '' (any)."""
    m = (re.match(r"^/files/bridge/(in|out|inbox|outbox|any)/(.+)$", path) or re.match(r"^/item/(in|out|inbox|outbox)/(.+)$", path)
         or re.match(r"^/(in|out)/(.+)$", path) or re.match(r"^/(raw)/(.+)$", path))
    if not m:
        return None
    box = {"in": "in", "inbox": "in", "out": "out", "outbox": "out"}.get(m.group(1), "")
    name = urllib.parse.unquote(m.group(2)).split("?")[0]
    return (box, name) if name and "/" not in name.strip("/") else None


def bridge_target(box, name):
    """Where an old bridge link goes: the item when the store has that name, else Files searching for it."""
    m = board_store.resolve_bridge(box, name)
    if m:
        return "/files/i/" + m["id"]
    return "/files/?" + urllib.parse.urlencode({"q": name})


def disk():
    """Free and total bytes where the store lives (it follows the symlink to /data on @@HOST@@)."""
    p = board_store.root()
    while p and not os.path.exists(p):
        p = os.path.dirname(p)
    try:
        u = shutil.disk_usage(p or "/")
        return {"free": u.free, "total": u.total}
    except OSError:
        return None


def transcript(demo=False):
    try:
        return TRANSCRIPT(demo) if TRANSCRIPT else {"ready": True, "items": []}
    except Exception:
        return {"ready": False, "items": []}


def boot(demo=False, focus=""):
    """Everything the page draws on first paint, so a phone shows files without waiting for a request."""
    tr = transcript(demo)
    lst = board_store.listing(None, board_control.SHARES_TRANSCRIPT() if board_control.SHARES_TRANSCRIPT else ())
    import board_upload
    out = {"store": lst, "tr": tr, "disk": disk(), "demo": bool(demo), "ver": VERSION() if VERSION else "", "appver": FILES_VERSION, "upmax": board_upload.max_bytes()}
    if focus:
        m = board_store.resolve(focus)
        if m:
            out["focus"] = board_store.public(m)
        else:
            out["gone"] = True  # a link to an item that was deleted: the page says so
    return out


def badge():
    """The board header's Files count: kept items not yet seen (From Claude). Secrets have their own app and count."""
    n = sum(1 for m in board_store.all_items() if m.get("dir") != "in" and board_store.is_unseen(m))
    return {"ok": True, "unseen": n, "secrets": 0}


def _static(h, path):
    name, ctype = STATIC[path]
    try:
        with open(os.path.join(PWA, name), "rb") as f:
            data = f.read()
    except OSError:
        return h.send(404, "text/plain; charset=utf-8", b"not found\n")
    extra = [("Cache-Control", "no-cache")]
    if name.endswith("sw.js"):
        extra.append(("Service-Worker-Allowed", "/files/"))
    board_http.send(h, 200, ctype, data, extra)


def _html(h, code, page):
    board_http.send(h, code, "text/html; charset=utf-8", page.encode(), (("Content-Security-Policy", CSP),))


def handle_get(h, path, q):
    """True when the request was a Files route (and has been answered)."""
    if path == "/files":
        board_http.redirect(h, 301, "/files/" + ("?" + h.path.partition("?")[2] if "?" in h.path else ""), cache=None)
        return True
    if path in STATIC:
        _static(h, path)
        return True
    if path == "/api/files/feed":
        if not board_control.allowed(h):
            board_http.json(h, 403, {"ok": False, "error": "Files is for Claude Control's owner, through Tailscale"})
        else:
            board_http.json(h, 200, {"ok": True, "tr": transcript((q.get("demo") or [""])[0] == "1"), "disk": disk()})
        return True
    if path == "/api/files/badge":
        board_http.json(h, *((200, badge()) if board_control.allowed(h) else (403, {"ok": False, "error": "owner only"})))
        return True
    ref = bridge_ref(path)
    if ref:
        if not board_control.allowed(h):
            _html(h, 403, DENIED)
            return True
        board_http.redirect(h, 302, bridge_target(*ref))
        return True
    if not PAGE_RE.match(path):
        return False
    sec = (q.get("secret") or [""])[0]
    if path == "/files/" and re.fullmatch(r"[0-9a-f]{12}", sec):   # a push sent before Secrets became its own app: Secrets is its own app now
        board_http.redirect(h, 302, "/secrets/?secret=" + sec)
        return True
    if not board_control.allowed(h):
        _html(h, 403, DENIED)
        return True
    focus = path[len("/files/i/"):] if path.startswith("/files/i/") else ""
    demo = (q.get("demo") or [""])[0] == "1"
    tab = "you" if path.startswith("/files/from-you") else "server" if path.startswith("/files/server") else "claude"
    if focus:
        m = board_store.resolve(focus)
        if m and m.get("dir") == "in":
            tab = "you"
    # 0.122.0: the frame (header, rail, tabs, chips, a skeleton list) goes out FIRST, and is on the screen while @@HOST@@ builds the
    # list below it (a store scan is 20-850 ms on the real store); the data follows in the same response, inside the page's own
    # <script id="fboot">. The cut is just before that script; everything above it needs nothing from the store.
    page = (PAGE.replace("__APPVER__", html.escape(FILES_VERSION)).replace("__VIEWER_CSS__", board_viewer.VIEWER_CSS).replace("__VIEWER_JS__", board_viewer.VIEWER_JS)
            .replace("__UPLOAD_JS__", board_control.UPLOAD_CLIENT_JS)
            .replace("</style></head><body>", "</style>" + board_auth_ui.STEPUP_JS + "</head><body>", 1))  # the step-up layer (board_auth_ui.py)
    for k, v in _skeleton(tab).items():
        page = page.replace(k, v)
    page = board_settings.inject(page)  # the owner's settings and name, before any other script
    cut = page.index(_BOOT_TAG)
    head, tail = page[:cut], page[cut:]

    def build():
        try:
            data = boot(demo, focus)
        except Exception:   # the frame is already out: draw it empty and let the page fetch its own list
            import traceback; traceback.print_exc()
            data = {"store": {"ok": False}, "tr": {"ready": False, "items": []}, "disk": None, "demo": demo, "ver": "", "appver": FILES_VERSION, "upmax": 4294967296}
        data["tab"] = tab
        data["base"] = board_store.board_url()   # links to an item use this name, whichever one the page was opened on
        return tail.replace("__BOOT__", board_store.script_json(data, separators=(",", ":")), 1)
    _stream(h, head, build)
    return True


_BOOT_TAG = '<script id="fboot" type="application/json">__BOOT__</script>'


def _stream(h, head, tail_fn):
    """200 text/html in two writes: `head` at once (flushed, so the browser paints it), then tail_fn() once it is ready. The board's
    server speaks HTTP/1.0, so the body ends when the connection closes and needs no length; gzip keeps one stream across both."""
    gz = board_http._accepts_gzip(h)
    h.send_response(200)
    h.send_header("Content-Type", "text/html; charset=utf-8")
    h.send_header("Cache-Control", "no-store")
    h.send_header("X-Content-Type-Options", "nosniff")
    h.send_header("Referrer-Policy", "no-referrer")
    h.send_header("Vary", "Accept-Encoding")
    h.send_header("Content-Security-Policy", CSP)
    h.send_header("Connection", "close")
    if gz:
        h.send_header("Content-Encoding", "gzip")
    h.end_headers()
    co = zlib.compressobj(6, zlib.DEFLATED, 31) if gz else None
    try:
        b = board_util.fill(head.encode())
        h.wfile.write(co.compress(b) + co.flush(zlib.Z_SYNC_FLUSH) if co else b)
        h.wfile.flush()
        b = board_util.fill(tail_fn().encode())
        h.wfile.write(co.compress(b) + co.flush() if co else b)
    except (BrokenPipeError, ConnectionResetError):
        pass
    h.close_connection = True


DENIED = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Files</title><meta name="color-scheme" content="dark light"><style>body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
font:15px/1.5 system-ui,sans-serif;text-align:center;padding:24px;background:#07090f;color:#eef0f6}p{color:#bcc2d3;max-width:420px}a{color:#6ba4ff}</style></head>
<body><main><h1>Files is for Claude Control's owner</h1><p>Open it through Tailscale on your own device.</p>
<p><a href="/">Back to Claude Control</a></p></main></body></html>"""


# --------------------------------------------------------------------------------------------------------------
# The board's half (owner only, appended to the board page with the controls): the header's Files button shows
# itself and its count. The count = kept items not yet seen + secrets waiting + transcript items newer than the last
# look (the page keeps that time in localStorage 'claude-controls-seen'; Files moves it forward).
BOARD_JS = r"""<script>
(function(){var b=document.getElementById('sharesbtn');if(!b)return;b.hidden=false;
  function poll(){if(document.hidden)return;fetch('/api/files/badge',{cache:'no-store'}).then(function(r){return r.ok?r.json():null}).then(function(j){if(j&&j.ok&&window.boardFiles)window.boardFiles.badge(j)}).catch(function(){})}
  /* an old bridge link's #name lands on Claude Control's own page: send it to the Files item */
  try{var hs=decodeURIComponent((location.hash||'').slice(1));if(/^[^\/\s=&]+\.[A-Za-z0-9]{1,8}$/.test(hs)&&location.pathname==='/')location.replace('/files/bridge/any/'+encodeURIComponent(hs))}catch(e){}
  poll();setInterval(poll,20000);document.addEventListener('visibilitychange',function(){if(!document.hidden){poll();if(window.boardFiles)window.boardFiles.badge()}});
  window.addEventListener('pageshow',function(){poll()});
})();
</script>"""


PAGE = r"""__HEAD__
<style>
__BASE_CSS__

/* ---------- the shell ---------- */
#files{display:flex;min-height:100vh;min-height:100dvh}
__SHELL_CSS__
.top.lift{box-shadow:0 1px 0 var(--line)}
__APPBAR_CSS__
.sbox{display:none;flex:1 1 auto;min-width:0;align-items:center;gap:4px;height:46px;padding:0 4px 0 12px;border-radius:999px;background:var(--seg)}
.sbox input{flex:1 1 auto;min-width:0;height:44px;border:0;background:none;outline:none;font-size:16px;color:var(--fg)}
.sbox input::placeholder{color:var(--mut)}.sbox input::-webkit-search-cancel-button{display:none}
.sbox .ib{width:36px;height:36px}
.abar.srch .bk,.abar.srch .ab-t,.abar.srch #fsearch,.abar.srch .ab-pri,.abar.srch #fview,.abar.srch #fmore{display:none}
.abar.srch .sbox{display:flex}
.abar .sx{display:none}.abar.srch .sx{display:inline-flex}
.tabs .n{display:inline-block;width:7px;height:7px;margin-left:5px;border-radius:50%;background:var(--accent);vertical-align:2px;font-size:0}
.tabs [aria-selected=true] .n{background:var(--bg)}
.rnav .n{display:inline-block;min-width:18px;height:18px;margin-left:5px;padding:0 5px;border-radius:999px;background:var(--accent);color:#fff;font:700 11px/18px var(--ui);text-align:center;vertical-align:1px}
.chipsw{position:relative}
.chips{display:flex;gap:8px;overflow-x:auto;scrollbar-width:none;padding:2px 16px 10px;scroll-padding:0 16px;-webkit-overflow-scrolling:touch}
.chips::-webkit-scrollbar{display:none}
.chipsw::before,.chipsw::after{content:"";position:absolute;top:0;bottom:8px;width:28px;pointer-events:none;opacity:0;transition:opacity .15s;z-index:1}
.chipsw::before{left:0;background:linear-gradient(to right,var(--bar),transparent)}.chipsw::after{right:0;background:linear-gradient(to left,var(--bar),transparent)}
.chipsw.l::before,.chipsw.r::after{opacity:1}
.chips .chip{flex:none;cursor:pointer}
.chips .chip[aria-pressed=true]{background:var(--accent2);border-color:transparent;color:var(--fg)}
.chips .chip[aria-pressed=true] svg{display:block}.chips .chip svg{display:none;width:16px;height:16px;margin-left:-4px}
@media (hover:hover){.chips .chip:hover{background:var(--hover)}.chips .chip[aria-pressed=true]:hover{background:var(--accent2)}}
.chips select.chip{appearance:none;-webkit-appearance:none;padding-right:28px;background:var(--panel) url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath d='M7 10l5 5 5-5' fill='none' stroke='%23888' stroke-width='2' stroke-linecap='round'/%3E%3C/svg%3E") no-repeat right 8px center/16px;max-width:200px}
.chips select.chip.on{background-color:var(--accent2);border-color:transparent;color:var(--fg)}
.selbar{display:flex;align-items:center;gap:4px;height:56px;padding:0 4px;background:var(--accent2);color:var(--fg)}
.selbar b{flex:1 1 auto;min-width:0;font-size:17px;font-weight:600;margin-left:4px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.selbar .ib{color:var(--fg)}
.top.selecting .abar,.top.selecting .tabs,.top.selecting .chipsw{display:none}

/* ---------- the list ---------- */
#flist{flex:1 1 auto;padding:0 0 calc(96px + env(safe-area-inset-bottom))}
.row.cur{background:var(--sel)}
.th img{width:100%;height:100%;object-fit:cover;display:block;background:var(--panel2)}
.th .ck{position:absolute;inset:0;display:none;align-items:center;justify-content:center;background:var(--accent);color:#fff}
.selecting .th .ck{display:none}.row.pick .th .ck{display:flex}.row.pick{background:var(--sel)}
.row.unread .t{font-weight:700}
.row.gone{opacity:.62;cursor:default}
.gonebox summary{list-style:none;display:flex;align-items:center;gap:14px;min-height:56px;padding:8px 16px;color:var(--fg2);cursor:pointer}
.gonebox summary::-webkit-details-marker{display:none}
.gonebox summary .th{width:40px;height:40px}
.pins{display:flex;gap:10px;overflow-x:auto;scrollbar-width:none;padding:2px 16px 6px}.pins::-webkit-scrollbar{display:none}
.pin{flex:none;width:116px;cursor:pointer;border-radius:14px;outline-offset:-2px}
.pin .pt{position:relative;height:72px;border-radius:14px;overflow:hidden;display:flex;align-items:center;justify-content:center;color:var(--k,var(--mut));background:color-mix(in srgb,var(--k,var(--mut)) 15%,var(--panel))}
.pin .pt img{width:100%;height:100%;object-fit:cover}.pin .pt svg.i{width:30px;height:30px}
.pin .pl{margin-top:5px;font-size:13px;font-weight:500;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pin .pm{font-size:11.5px;color:var(--mut);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.qlink{display:flex;align-items:center;gap:10px;margin:4px 12px 2px;padding:8px 12px;border-radius:14px;background:color-mix(in srgb,var(--need) 11%,var(--panel));color:var(--fg);font-weight:600;font-size:13.5px}
.qlink svg.i{color:var(--need);width:20px;height:20px}
.qlink.sec{background:color-mix(in srgb,var(--accent) 11%,var(--panel))}.qlink.sec svg.i,.qlink.sec i{color:var(--accent)}.qlink span{flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.qlink i{font-style:normal;color:var(--need);white-space:nowrap}
.more{display:flex;justify-content:center;padding:14px}
.status{padding:8px 16px 0;font-size:13px;color:var(--mut)}
.status .btn{min-height:30px;padding:0 12px;font-size:12.5px;margin-left:6px}
/* grid */
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(118px,1fr));gap:10px;padding:4px 14px;align-items:start}
.grid .day{grid-column:1/-1;padding:10px 0 0}
.tile{position:relative;display:flex;flex-direction:column;min-width:0;border-radius:16px;background:var(--panel);border:1px solid var(--line);overflow:hidden;cursor:pointer;outline-offset:-2px}
@media (hover:hover){.tile:hover{border-color:var(--line2);box-shadow:var(--e1)}}
.tile .tt{position:relative;aspect-ratio:4/3;display:flex;align-items:center;justify-content:center;color:var(--k,var(--mut));background:color-mix(in srgb,var(--k,var(--mut)) 13%,var(--panel))}
.tile .tt{overflow:hidden;flex:none}.tile .tt img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;display:block}.tile .tt svg.i{width:38px;height:38px}
.tile .tb{display:flex;align-items:center;gap:2px;padding:6px 0 6px 12px;min-width:0}
.tile .tn{flex:1;min-width:0}.tile .t{font-size:13.5px}.tile .m{font-size:11.5px}
.tile .ib{width:36px;height:36px}
.tile.cur{border-color:var(--accent);box-shadow:0 0 0 1px var(--accent)}
.tile.pick{border-color:var(--accent);box-shadow:0 0 0 2px var(--accent)}
.tile .ck{position:absolute;left:8px;top:8px;display:none;width:24px;height:24px;border-radius:50%;background:var(--accent);color:#fff;align-items:center;justify-content:center}
.tile.pick .ck{display:flex}.tile .ck svg.i{width:16px;height:16px}
.tile.unread .t{font-weight:700}
.pinmark{position:absolute;right:6px;top:6px;display:flex;width:26px;height:26px;border-radius:50%;background:var(--panel);color:var(--accent);align-items:center;justify-content:center;box-shadow:var(--e1)}
.pinmark svg.i{width:15px;height:15px}
/* server (phase C) */
.soon{display:flex;flex-direction:column;align-items:center;gap:12px;max-width:440px;margin:0 auto;padding:48px 24px;text-align:center;color:var(--fg2)}
.soon .big{display:flex;align-items:center;justify-content:center;width:80px;height:80px;border-radius:24px;background:color-mix(in srgb,var(--accent) 14%,var(--panel));color:var(--accent)}
.soon .big svg.i{width:38px;height:38px}.soon b{font-size:17px;color:var(--fg)}
.soon ul{margin:4px 0 0;padding:0;list-style:none;text-align:left;font-size:13.5px;color:var(--mut)}.soon li{padding:3px 0}
/* the floating + */
.fab{position:fixed;right:max(16px,env(safe-area-inset-right));bottom:max(18px,calc(env(safe-area-inset-bottom) + 12px));z-index:25;display:flex;align-items:center;justify-content:center;gap:8px;height:56px;min-width:56px;padding:0 16px;border:0;border-radius:18px;background:var(--accent);color:#fff;box-shadow:var(--e2);font-weight:600}
.fab svg.i{width:26px;height:26px}.fab span{display:none}
/* ---------- sheets, menus, the upload tray, the snackbar ---------- */
#fov{position:fixed;inset:0;z-index:60;display:flex;align-items:flex-end;justify-content:center;background:var(--scrim);animation:fd .15s ease}
@keyframes fd{from{opacity:0}}@keyframes su{from{transform:translateY(40px);opacity:.4}}@keyframes pop{from{transform:scale(.96);opacity:0}}
.sheet{width:100%;max-height:88vh;max-height:88dvh;overflow:auto;overscroll-behavior:contain;background:var(--panel);color:var(--fg);border-radius:22px 22px 0 0;padding:6px 0 calc(12px + env(safe-area-inset-bottom));box-shadow:var(--e3);animation:su .2s cubic-bezier(.2,.8,.2,1)}
.sheet.hasbar{padding-top:0}.sheet.hasbar .pbar{position:sticky;top:0;background:var(--panel);z-index:1;margin-bottom:12px}.sheet.hasbar .pbar+.sub{margin-top:0}
.sheet .grab{width:36px;height:4px;border-radius:2px;background:var(--line2);margin:4px auto 6px}
.sheet h2{margin:4px 20px 10px;font-size:18px;font-weight:600}
.sheet .sub{margin:-6px 20px 10px;font-size:13px;color:var(--mut)}
.shead{display:flex;align-items:center;gap:12px;padding:6px 20px 12px;border-bottom:1px solid var(--line);margin-bottom:6px}
.shead .th{width:40px;height:40px}.shead b{display:block;font-size:15px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.shead span{font-size:12.5px;color:var(--mut)}.shead>div{min-width:0}
.mver{padding:10px 22px 12px;border-top:1px solid var(--line);margin-top:4px;color:var(--mut);font-size:12px}#fov.pop .mver{padding:8px 16px 10px}
.mi{display:flex;align-items:center;gap:16px;width:100%;min-height:52px;padding:0 22px;border:0;background:none;color:var(--fg);font-size:15px;text-align:left}
.mi svg.i{color:var(--fg2)}.mi.dz,.mi.dz svg.i{color:var(--need)}
@media (hover:hover){.mi:hover{background:var(--hover)}}
.mi:active{background:var(--press)}
.form{display:flex;flex-direction:column;gap:12px;padding:0 20px 8px}
.form label{display:flex;flex-direction:column;gap:5px;font-size:13px;font-weight:500;color:var(--fg2)}
.form textarea,.form select,.form input{width:100%;min-height:44px;padding:10px 12px;border-radius:12px;border:1px solid var(--line2);background:var(--bg);color:var(--fg);font-size:15px}
.form textarea{min-height:76px;resize:vertical;line-height:1.4}
.acts{display:flex;justify-content:flex-end;gap:10px;flex-wrap:wrap;padding:6px 20px 4px}
.ql{display:flex;flex-direction:column;gap:2px;max-height:30vh;overflow:auto;margin:0;padding:0;list-style:none}
.ql li{display:flex;justify-content:space-between;gap:10px;padding:6px 0;font-size:14px;border-bottom:1px solid var(--line)}
.ql li span{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.ql li i{font-style:normal;color:var(--mut);white-space:nowrap}
.pick{display:flex;flex-direction:column}
@media (min-width:600px){#fov{align-items:center;padding:24px}
  .sheet{width:min(460px,100%);border-radius:22px;padding:10px 0 14px;animation:pop .16s ease}.sheet .grab{display:none}
  #fov.pop{background:transparent;align-items:flex-start;justify-content:flex-start;padding:0}
  #fov.pop .sheet{position:fixed;width:auto;min-width:240px;max-width:320px;border-radius:14px;padding:6px 0;border:1px solid var(--line)}
  #fov.pop .shead{display:none}#fov.pop .mi{min-height:42px;font-size:14px;padding:0 16px;gap:14px}#fov.pop .mi svg.i{width:20px;height:20px}}
#ftray{position:fixed;left:12px;right:12px;bottom:max(12px,env(safe-area-inset-bottom));z-index:40;background:var(--panel);color:var(--fg);border:1px solid var(--line);border-radius:18px;box-shadow:var(--e3);padding:12px 14px;max-height:50vh;overflow:auto}
#ftray .th1{display:flex;align-items:center;gap:10px;font-weight:600}#ftray .th1 span{flex:1}
#ftray .th1 span{display:flex;flex-direction:column;min-width:0;line-height:1.3}#ftray .th1 small{font-weight:400;font-size:12.5px;color:var(--mut);font-variant-numeric:tabular-nums}
#ftray .th1>svg.i{color:var(--accent)}
#ftray .ufs{display:flex;flex-direction:column}
#ftray .uf{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:4px 8px;align-items:center;padding:10px 0 2px;font-size:13.5px;border-top:1px solid var(--line);margin-top:10px}
#ftray .uf+.uf{margin-top:0}
#ftray .uf b{font-weight:500;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#ftray .uf i{grid-column:1/-1;font-style:normal;color:var(--mut);font-size:12.5px;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
#ftray .ua{display:flex;align-items:center;gap:2px;margin-right:-8px}#ftray .ua .ib{width:40px;height:40px}#ftray .ua .ib svg.i{width:20px;height:20px}
#ftray .btn.sm{min-height:34px;height:34px;padding:0 12px;font-size:13px}
#ftray .pb{grid-column:1/-1;height:6px;border-radius:3px;background:var(--seg);overflow:hidden}#ftray .pb s{display:block;height:100%;width:0;background:var(--accent);border-radius:3px;transition:width .25s linear}
#ftray .uf.bad i{color:var(--need)}#ftray .uf.ok .pb s{background:var(--work)}
#ftray .uf.st-paused .pb s,#ftray .uf.st-need .pb s{background:var(--mut)}#ftray .uf.st-wait .pb s{background:var(--warn)}#ftray .uf.st-wait i{color:var(--warn)}
#ftray .uf.st-check .pb s{background:color-mix(in srgb,var(--accent) 50%,var(--seg))}
#ftray .acts{padding:10px 0 0}
#fsnack{position:fixed;left:50%;bottom:max(88px,calc(env(safe-area-inset-bottom) + 84px));transform:translateX(-50%);z-index:70;display:flex;align-items:center;gap:12px;max-width:calc(100vw - 24px);padding:12px 16px;border-radius:12px;background:#1e2433;color:#f2f4f8;box-shadow:var(--e2);font-size:14px}
#fsnack button{border:0;background:none;color:#9cc2ff;font-weight:700;padding:4px 2px}
#fdrop{position:fixed;inset:0;z-index:80;display:flex;align-items:center;justify-content:center;background:color-mix(in srgb,var(--accent) 22%,transparent);pointer-events:none}
#fdrop div{display:flex;flex-direction:column;align-items:center;gap:10px;padding:28px 40px;border:2px dashed var(--accent);border-radius:24px;background:var(--panel);color:var(--fg);font-size:17px;font-weight:600;box-shadow:var(--e3)}
#fdrop svg.i{width:40px;height:40px;color:var(--accent)}
/* answer sheet for a send-to-session: running sessions */
.sess{display:flex;flex-direction:column;padding:0 8px 6px}

/* ---------- a laptop: rail, list or grid, preview pane ---------- */
@media (min-width:900px){
  __RAIL_CSS__
  .rnav .soonb{font-size:11px;font-weight:600;color:var(--mut);border:1px solid var(--line2);border-radius:999px;padding:0 6px}
  .rail .rq{margin:8px 0 0}.rail .qlink{margin:0}
  .rail .sp{flex:1}
  .rstore b{color:var(--fg2);font-weight:600}.rstore .meter{height:5px;border-radius:3px;background:var(--seg);overflow:hidden;margin:7px 0 4px}.rstore .meter s{display:block;height:100%;background:var(--accent)}
  .rstore div+div{margin-top:3px}
  .main{background:var(--panel);margin:10px 10px 10px 0;border-radius:20px;min-height:calc(100vh - 20px);height:calc(100vh - 20px);overflow:auto;box-shadow:var(--e1)}
  .top{background:var(--panel)}.chipsw::before{background:linear-gradient(to right,var(--panel),transparent)}.chipsw::after{background:linear-gradient(to left,var(--panel),transparent)}
  .abar{padding:0 12px 0 8px;gap:8px}
  #fsearch,.abar .sx,.abar .ab-pri,.tabs{display:none!important}
  .abar .ab-t{flex:0 1 auto;margin:0 8px 0 4px;min-width:120px}
  .abar .sbox{display:flex;max-width:640px;margin:0 auto 0 12px;height:48px;background:var(--seg)}
  .abar .sbox:focus-within{background:var(--panel);box-shadow:var(--e2)}
  .abar #fview{display:inline-flex}
  .chips{padding:2px 20px 12px}.chipsw::before{background:linear-gradient(to right,var(--panel) 30%,transparent)}.chipsw::after{background:linear-gradient(to left,var(--panel) 30%,transparent)}.chipsw::before,.chipsw::after{width:48px}
  #flist{padding-bottom:40px}
  .row{padding-left:20px;min-height:60px}.row .th{width:40px;height:40px;border-radius:10px}.row .th svg.i{width:22px;height:22px}
  .row .t{font-size:14.5px}
  .day{padding:18px 20px 6px}.grid{grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:14px;padding:4px 20px}
  .pins{padding:2px 20px 6px}.pin{width:160px}.pin .pt{height:104px}
  .qlink{margin-left:20px;margin-right:20px}
  .foot{margin-left:20px;margin-right:20px}
  #ftray{left:auto;right:24px;bottom:24px;width:380px}
  #fsnack{bottom:28px}
  .row .ib.rm{opacity:0}.row:hover .ib.rm,.row.cur .ib.rm,.row .ib.rm:focus-visible{opacity:1}
}
#fview{display:none}
.fab{display:none!important}
.pane{display:none}
@media (min-width:1200px){
  .pane.on{display:flex;flex-direction:column;flex:none;width:340px;margin:10px 10px 10px 0;height:calc(100vh - 20px);position:sticky;top:10px;border-radius:20px;background:var(--panel);box-shadow:var(--e1);overflow:auto}
  .pane .ph{display:flex;align-items:center;gap:6px;padding:12px 8px 6px 18px}.pane .ph b{flex:1;min-width:0;font-size:16px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .pane .pv{margin:6px 16px 12px;aspect-ratio:4/3;border-radius:14px;overflow:hidden;display:flex;align-items:center;justify-content:center;color:var(--k,var(--mut));background:color-mix(in srgb,var(--k,var(--mut)) 13%,var(--panel2));cursor:zoom-in}
  .pane .pv img{width:100%;height:100%;object-fit:contain;background:#0003}.pane .pv svg.i{width:56px;height:56px}
  .pane .pb{display:flex;gap:8px;flex-wrap:wrap;padding:0 16px 10px}
  .pane .cap{margin:2px 18px 10px;font-size:13.5px;color:var(--fg2);overflow-wrap:anywhere;white-space:pre-wrap}
  .pane dl{display:grid;grid-template-columns:auto minmax(0,1fr);gap:7px 14px;margin:6px 18px 14px;font-size:13px}
  .pane dt{color:var(--mut)}.pane dd{margin:0;overflow-wrap:anywhere}
  .pane .pa{display:flex;flex-direction:column;border-top:1px solid var(--line);padding:6px 0}
  .pane .mi{min-height:42px;font-size:14px;padding:0 18px}
}
__VIEWER_CSS__
</style></head><body>
<div id="files" role="application" aria-label="Files">
<aside class="rail" aria-label="Files">
  <div class="brand"><svg class="lg" viewBox="0 0 48 48" aria-hidden="true"><rect width="48" height="48" rx="13" fill="#11162a"/><path d="M9 15.5a3 3 0 0 1 3-3h7.2l3.3 3.3H36a3 3 0 0 1 3 3v14.7a3 3 0 0 1-3 3H12a3 3 0 0 1-3-3z" fill="#e8794f"/><path d="M9 20.5h30v12.5a3 3 0 0 1-3 3H12a3 3 0 0 1-3-3z" fill="#f0a868"/><g transform="translate(24 28) scale(.42) translate(-12 -12)" fill="none" stroke="#fff7ef" stroke-linecap="round"><path stroke-width="2.6" d="M12 3v4M12 17v4M3 12h4M17 12h4"/><path stroke-width="2.3" d="M6.2 6.2l2.4 2.4M15.4 15.4l2.4 2.4M17.8 6.2l-2.4 2.4M8.6 15.4l-2.4 2.4"/></g></svg><div><b>Files <em class="ab-ver" id="fverrail" title="Files version" style="font-style:normal">v__APPVER__</em></b><span>Claude Control</span></div></div>
  <button class="btn new" type="button" data-f="add">__I_plus__<span>Upload</span></button>
  <nav class="rnav" role="tablist" aria-label="Where from">__SK_RNAV__</nav>
  <div class="rq"></div>
  <div class="sp"></div>
  <div class="rstore" id="fstore">__SK_STORE__</div>
  <a class="rlink" href="/" id="fhome">__I_cc__<span>Open Claude Control</span></a>
</aside>
<div class="main" id="fmain">
  <div class="top" id="ftop">
__FBAR__
    <div class="tabs" role="tablist" aria-label="Where from" id="ftabs">__SK_TABS__</div>
    <div class="chipsw" id="fchipsw"__SK_CHIPSW__><div class="chips" id="fchips" role="group" aria-label="Filters">__SK_CHIPS__</div></div>
    <div class="selbar" id="fselbar" hidden><button class="ib" type="button" data-f="unselect" aria-label="Stop selecting">__I_x__</button><b id="fseln">0 selected</b>
      <button class="ib" type="button" data-f="selall" aria-label="Select all shown" title="Select all shown">__I_all__</button><button class="ib" type="button" data-f="seldl" aria-label="Download the selected" title="Download">__I_dl__</button><button class="ib" type="button" data-f="seldel" aria-label="Delete the selected" title="Delete">__I_trash__</button></div>
  </div>
  <div id="flist" role="list" aria-live="polite" aria-busy="true">__SK_LIST__</div>
</div>
<aside class="pane" id="fpane" aria-label="Details"></aside>
<button class="fab" type="button" data-f="add" aria-label="Upload files" title="Upload files">__I_plus__<span>Upload</span></button>
<input type="file" id="fpick" multiple hidden><input type="file" id="fcam" accept="image/*" capture="environment" hidden>
</div>
<div id="fsnack" role="status" hidden></div>
<div id="fdrop" hidden><div>__I_up__Drop to send to @@HOST@@</div></div>
<script id="fboot" type="application/json">__BOOT__</script>
__VIEWER_JS__
__UPLOAD_JS__
<script>
(function(){
var BOOT=JSON.parse(document.getElementById('fboot').textContent);
function $(i){return document.getElementById(i)}
var esc=window.boardEsc;
function store(k,v){try{if(v===undefined)return localStorage.getItem(k);localStorage.setItem(k,v)}catch(e){return null}}
function api(p,b){return window.boardApi(p,b,{cache:1})}
var I=__ICONS__;
function ic(n,cls){return '<svg class="i'+(cls?' '+cls:'')+'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+(I[n]||I.file)+'</svg>'}
var TZ='Europe/London';
function fmt(o){try{return new Intl.DateTimeFormat('en-GB',Object.assign({timeZone:TZ,hour12:false},o))}catch(e){return new Intl.DateTimeFormat('en-GB',o)}}
var fYMD=fmt({year:'numeric',month:'2-digit',day:'2-digit'}),fHM=fmt({hour:'2-digit',minute:'2-digit'}),fDay=fmt({weekday:'short',day:'numeric',month:'short'}),fDayY=fmt({day:'numeric',month:'short',year:'numeric'});
function now(){return Date.now()/1000}
function day(ts){var k=fYMD.format(new Date(ts*1000)),n=now();
  return k===fYMD.format(new Date(n*1000))?'Today':k===fYMD.format(new Date((n-86400)*1000))?'Yesterday':k.slice(-4)===fYMD.format(new Date(n*1000)).slice(-4)?fDay.format(new Date(ts*1000)):fDayY.format(new Date(ts*1000))}
function ago(ts){var t=now()-ts;return t<60?'just now':t<3600?Math.floor(t/60)+' min ago':fHM.format(new Date(ts*1000))}
function size(n){n=+n||0;return n<1024?n+' B':n<1048576?(n/1024).toFixed(n<10240?1:0)+' KB':n<1073741824?(n/1048576).toFixed(n<10485760?1:0)+' MB':n<1099511627776?(n/1073741824).toFixed(1)+' GB':(n/1099511627776).toFixed(1)+' TB'}
function cap1(t){t=String(t||'');return t.charAt(0).toUpperCase()+t.slice(1)}
function num(n){return String(n).replace(/\B(?=(\d{3})+(?!\d))/g,',')}
function title(id){return String(id||'').replace(/--/g,' · ').replace(/-/g,' ').replace(/\b[a-z]/g,function(c){return c.toUpperCase()})}
var COARSE=window.matchMedia&&matchMedia('(pointer:coarse)').matches;
function wide(){return window.matchMedia&&matchMedia('(min-width:900px)').matches}
function pane(){return window.matchMedia&&matchMedia('(min-width:1200px)').matches}
function phoneSheet(){return !(window.matchMedia&&matchMedia('(min-width:600px)').matches)}

/* ---------- state ---------- */
var TAB=BOOT.tab||'claude',ITEMS=[],OLD={out:[],'in':[]},NEXT={out:null,'in':null},TOTAL={out:0,'in':0},SPLIT=null,USAGE=null,KEEP=null,HIDE={},TR=BOOT.tr||{ready:false,items:[]},DISK=BOOT.disk,
  LAST=0,BUSY=false,MORE=false;
var Q='',KIND='',PROJ='',PIN=false,UNS=false,RES=null,SBUSY=false,SEQ=0,ST=0;
var VIEW=store('files-view')==='grid'?'grid':'list',SEL=null,CUR=null,FRESH={},SEEN0=+(store('claude-controls-seen')||0)||0,PROJS=null,SEARCHING=false;
var KINDS=[['image','Pictures','image'],['video','Video','video'],['audio','Audio','audio'],['doc','Docs','doc'],['page','Pages','page'],['app','Apps','app'],['other','Other','file']];
var KX={image:/\.(png|jpe?g|gif|webp|avif|bmp|svg|psd|heic|tiff?|ico)$/i,video:/\.(mp4|webm|mov|m4v|mkv|avi|ogv)$/i,audio:/\.(mp3|m4a|ogg|oga|opus|wav|flac|aac)$/i,page:/\.html?$/i,
  app:/\.(apk|aab|exe|msi|msix|appx|zip|7z|rar|dmg|deb|rbxlx?|rbxm|jar)$/i,
  doc:/\.(md|markdown|pdf|txt|log|url|jsonl?|csv|tsv|docx?|xlsx?|pptx|odt|ods|rtf|srt|vtt|ya?ml|toml|ini|xml|diff|patch|py|m?js|tsx?|jsx|sh|bash|zsh|ps1|psm1|bat|cmd|css|luau?|go|rs|c|h|cpp|hpp|java|kt|rb|sql|dart|cfg|conf)$/i};
var KC={image:'--h1',video:'--h5',audio:'--h3',doc:'--accent',page:'--h2',app:'--work',other:'--mut',link:'--brand'};
function kindOf(it){if(it.kind==='artifact')return 'link';if(it.store&&it.fkind)return it.fkind;var n=it.name||it.title||'';for(var k in KX)if(KX[k].test(n))return k;return 'other'}
function kicon(k){return k==='other'?'file':k}

/* ---------- data: the share store (board_store.listing) and the transcripts (board_shares) ---------- */
function ingest(j){if(!j||!j.ok)return;ITEMS=j.items||[];HIDE={};(j.hide||[]).forEach(function(h){HIDE[h]=1});
  ['out','in'].forEach(function(d){if(!OLD[d].length&&j.next)NEXT[d]=j.next[d]||null});TOTAL=j.total||TOTAL;USAGE=j.usage||USAGE;SPLIT=j.split||SPLIT;KEEP=j.keep||KEEP;LAST=Date.now()}
function reload(){if(BUSY)return Promise.resolve();BUSY=true;
  return api('/api/control/shares',{}).then(function(j){BUSY=false;ingest(j);seen();draw()}).catch(function(){BUSY=false})}
function feed(){return fetch('/api/files/feed'+(BOOT.demo?'?demo=1':''),{cache:'no-store'}).then(function(r){return r.ok?r.json():null}).then(function(j){if(j&&j.ok){TR=j.tr||TR;DISK=j.disk||DISK;draw()}}).catch(function(){})}
function all(){var have={},out=[];ITEMS.concat(OLD.out,OLD['in']).forEach(function(i){if(!have[i.id]){have[i.id]=1;out.push(i)}});return out}
function find(id){var it=all().filter(function(i){return i.id===id})[0];if(!it&&RES)it=RES.items.filter(function(i){return i.id===id})[0];
  if(!it)it=(TR.items||[]).filter(function(i){return i.id===id})[0];return it||(BOOT.focus&&BOOT.focus.id===id?BOOT.focus:null)}
function drop(ids){var g={};ids.forEach(function(i){g[i]=1});var keep=function(i){return !g[i.id]};ITEMS=ITEMS.filter(keep);OLD.out=OLD.out.filter(keep);OLD['in']=OLD['in'].filter(keep);
  if(RES){var n=RES.items.length;RES.items=RES.items.filter(keep);RES.total=Math.max(0,RES.total-(n-RES.items.length))}if(SEL)ids.forEach(function(i){delete SEL[i]});if(CUR&&g[CUR])CUR=null;draw()}
function more(){var d=TAB==='you'?'in':'out';
  if(active()){if(!RES||!RES.next||SBUSY)return;var r=RES,my=SEQ;SBUSY=true;draw();
    api('/api/control/shares',req({before:r.next})).then(function(j){if(my!==SEQ||RES!==r)return;SBUSY=false;
      if(j&&j.ok){var have={};r.items.forEach(function(i){have[i.id]=1});r.items=r.items.concat((j.items||[]).filter(function(i){return !have[i.id]}));r.next=j.next||null}draw()}).catch(function(){SBUSY=false;draw()});return}
  if(MORE||!NEXT[d])return;MORE=true;draw();
  api('/api/control/shares',{dir:d,before:NEXT[d],limit:60}).then(function(j){MORE=false;
    if(j&&j.ok){var have={};all().forEach(function(i){have[i.id]=1});OLD[d]=OLD[d].concat((j.items||[]).filter(function(i){return !have[i.id]}));NEXT[d]=j.next||null}draw()}).catch(function(){MORE=false;draw()})}
/* seen: what From Claude shows is seen (@@HOST@@ keeps that as the item's receipt); it stays bold until opened or left */
function seen(){if(TAB!=='claude'||document.hidden)return;var ids=ITEMS.filter(function(i){return i.unseen&&i.dir!=='in'}).map(function(i){FRESH[i.id]=1;i.unseen=false;return i.id});
  if(ids.length)api('/api/control/shares/seen',{ids:ids}).then(function(j){if(j&&j.ok){var t=now();ITEMS.forEach(function(i){if(j.marked.indexOf(i.id)>=0&&!i.seenAt)i.seenAt=t});draw()}}).catch(function(){});
  var tr=(TR.items||[]).reduce(function(m,i){return Math.max(m,i.ts||0)},0);if(tr>(+(store('claude-controls-seen')||0)||0))store('claude-controls-seen',String(tr))}
function unread(it){return it.store?!!(FRESH[it.id]||it.unseen):it.kind!=='question'&&it.ts>SEEN0}
function receipt(it){var r=it.rc,s='',bad=false;
  if(r){var ok=[],why=[];if(r.push){if(r.push.ok)ok.push('phone');else why.push(r.push.err)}if(r.telegram){if(r.telegram.ok)ok.push('Telegram');else why.push(r.telegram.err)}
    if(ok.length)s='sent to '+ok.join(' and ')+' '+fHM.format(new Date(r.at*1000));else if(why.length){s='not delivered';bad=true}}
  else if(it.notify&&it.notify.length&&now()-it.ts<120)s='sending…';
  if(it.seenAt)s+=(s?' · ':'')+'seen '+fHM.format(new Date(it.seenAt*1000));
  return {text:s,bad:bad}}

/* ---------- search and filters (@@HOST@@ matches kept items; transcript items are matched here, by the same rules) ---------- */
function active(){return !!(Q.trim()||KIND||PROJ||PIN||UNS)}
/* 0.66.0: words in the box search every tab and both directions (From Claude and From you together); only the chips alone stay on the open tab */
function everywhere(){return !!Q.trim()}
function key(){return JSON.stringify([everywhere()?'*':TAB,Q.trim(),KIND,PROJ,PIN,UNS])}
function req(extra){return Object.assign({dir:everywhere()?'':TAB==='you'?'in':'out',q:Q.trim(),kind:KIND==='link'?'page':KIND,project:PROJ,pinned:PIN,unseen:UNS,limit:60},extra||{})}
function search(){clearTimeout(ST);ST=0;if(!active()){RES=null;SBUSY=false;draw();return}
  var k=key(),my=++SEQ;SBUSY=true;draw();
  api('/api/control/shares',req()).then(function(j){if(my!==SEQ)return;SBUSY=false;
    RES=j&&j.ok?{key:k,items:j.items||[],next:j.next||null,total:j.total||0}:{key:k,items:[],next:null,total:0,err:(j&&j.error)||'error'};draw()})
  .catch(function(){if(my!==SEQ)return;SBUSY=false;RES={key:k,items:[],next:null,total:0,err:'network'};draw()})}
function soon(ms){clearTimeout(ST);SBUSY=active();ST=setTimeout(search,ms==null?250:ms);draw()}
function trMatch(i){var words=Q.trim().toLowerCase().split(/\s+/).filter(Boolean);
  if(KIND&&kindOf(i)!==KIND&&!(KIND==='page'&&i.kind==='artifact'))return false;if(PROJ&&i.project!==PROJ)return false;
  var hay=[i.title,i.desc,i.name,i.project].join(' ').toLowerCase();return words.every(function(w){return hay.indexOf(w)>=0})}
function trItems(){return (TR.items||[]).filter(function(i){return i.kind!=='question'&&!(i.kind==='file'&&HIDE[i.id])})}
function items(){var out;
  if(TAB==='server')return [];
  if(active()){out=(RES&&RES.key===key()?RES.items:[]).slice();if((TAB==='claude'||everywhere())&&!PIN&&!UNS)trItems().filter(trMatch).forEach(function(i){out.push(i)})}
  else{var inn=TAB==='you';out=all().filter(function(i){return (i.dir==='in')===inn});if(!inn)out=out.concat(trItems())}
  return out.sort(function(a,b){return b.ts-a.ts})}
function questions(){return (TR.items||[]).filter(function(i){return i.kind==='question'&&!i.answered})}

/* ---------- drawing ---------- */
function stem(name){var m=/^(.+?)(\.[A-Za-z0-9]{1,8})$/.exec(name||'');return m&&m[1].length>3?[m[1],m[2]]:[name||'untitled','']}
function nameHtml(it){var s=stem(it.store?(it.title||it.name):(it.title||it.name||'untitled'));return '<span class="t" title="'+esc(s[0]+s[1])+'"><span class="st">'+esc(s[0])+'</span><span class="ex">'+esc(s[1])+'</span></span>'}
function thumbSrc(it){if(it.store&&it.thumb)return '/s/'+encodeURIComponent(it.id)+'/thumb?v='+(it.versions||1);
  if(!it.store&&it.kind==='file'&&it.available&&/\.(png|jpe?g|gif|webp|avif)$/i.test(it.name||it.title||''))return '/api/share/'+encodeURIComponent(it.id);return ''}
function thumb(it,cls,big){var k=kindOf(it),src=thumbSrc(it);
  return '<span class="'+cls+'" style="--k:var('+KC[k]+')" data-k="'+k+'">'+(src?'<img alt="" loading="lazy" decoding="async" src="'+esc(src)+'">':ic(kicon(k)))+(cls==='th'?'<span class="ck">'+ic('check')+'</span>':'')+'</span>'}
function meta(it){var p=[];
  if(it.imported)p.push(it.dir==='in'?'sent to the bridge':'from the bridge');else if(it.dir==='in'){p.push(cap1(it.from||'device'));if(it.project)p.push('for '+title(it.project))}else p.push(title(it.project||'?'));
  if(everywhere()&&it.kind!=='artifact')p.unshift(it.dir==='in'?'From '+esc(meLc()):'From Claude');
  p.push(ago(it.ts));
  if(it.kind==='artifact')p.push('page on claude.ai');else if(it.store)p.push(size(it.size||0));
  if(it.store&&it.versions>1)p.push('v'+it.versions);
  var r=it.store&&it.dir!=='in'?receipt(it):null;
  return '<span class="m">'+(it.pinned?'<span class="pn" title="Pinned">'+ic('pin')+'</span>':'')+'<span>'+esc(p.join(' · '))+'</span>'+(r&&r.bad?'<span class="bad">· not delivered</span>':'')+'</span>'}
function openable(it){return it.kind==='file'&&(it.store||it.available)||it.kind==='artifact'}
function row(it){var gone=it.kind==='file'&&!it.store&&!it.available,sel=SEL&&it.store;
  return '<div class="row'+(unread(it)?' unread':'')+(gone?' gone':'')+(CUR===it.id?' cur':'')+(SEL&&SEL[it.id]?' pick':'')+'" role="listitem" tabindex="-1" data-id="'+esc(it.id)+'"'+(it.store?' data-sid="'+esc(it.id)+'"':'')+'>'+
    thumb(it,'th')+'<span class="nm">'+nameHtml(it)+meta(it)+'</span>'+(gone||sel?'':'<button class="ib rm" type="button" data-f="item" aria-label="More for '+esc(it.title||it.name||'this')+'">'+ic('more')+'</button>')+'</div>'}
function tile(it){var gone=it.kind==='file'&&!it.store&&!it.available;
  return '<div class="tile'+(unread(it)?' unread':'')+(CUR===it.id?' cur':'')+(SEL&&SEL[it.id]?' pick':'')+'" role="listitem" tabindex="-1" data-id="'+esc(it.id)+'"'+(it.store?' data-sid="'+esc(it.id)+'"':'')+'>'+
    thumb(it,'tt')+(it.pinned?'<span class="pinmark" title="Pinned">'+ic('pin')+'</span>':'')+'<span class="ck">'+ic('check')+'</span><span class="tb"><span class="tn">'+nameHtml(it)+meta(it)+'</span>'+(gone||SEL?'':'<button class="ib rm" type="button" data-f="item" aria-label="More">'+ic('more')+'</button>')+'</span></div>'}
function pinCard(it){return '<div class="pin" role="listitem" tabindex="-1" data-id="'+esc(it.id)+'" data-sid="'+esc(it.id)+'">'+thumb(it,'pt')+'<div class="pl">'+esc(it.title||it.name)+'</div><div class="pm">'+esc(title(it.project||'')||ago(it.ts))+'</div></div>'}
function groups(list,draw1){var o='',last=null;list.forEach(function(i){var d=day(i.ts);if(d!==last){o+='<div class="day" role="presentation">'+esc(d)+'</div>';last=d}o+=draw1(i)});return o}
function ordered(){var L=items(),act=active();if(act)return {pins:[],live:L.filter(function(i){return !(i.kind==='file'&&!i.store&&!i.available)}),gone:[]};
  var pins=L.filter(function(i){return i.pinned}),rest=L.filter(function(i){return !i.pinned});
  return {pins:pins,live:rest.filter(function(i){return !(i.kind==='file'&&!i.store&&!i.available)}),gone:rest.filter(function(i){return i.kind==='file'&&!i.store&&!i.available})}}
function viewList(){var o=ordered();return o.pins.concat(o.live).filter(function(i){return i.kind==='file'&&(i.store||i.available)})}
function storageLine(){var d=TAB==='you'?'in':'out',u=SPLIT&&SPLIT[d];var o='';
  if(u)o+='Kept on @@HOST@@'+(TAB==='you'?' from '+esc(meLc()):' from Claude')+': <b>'+size(u.bytes)+'</b> in '+num(u.n)+' item'+(u.n===1?'':'s');
  var k=KEEP;if(k&&!k.err&&TAB==='claude')o+=' · '+(k.days||k.gb?'kept '+(k.days?k.days+' days':'')+(k.days&&k.gb?', ':'')+(k.gb?'up to '+k.gb+' GB':'')+' (pinned stay)':'kept until you delete them');
  if(DISK)o+=' · '+size(DISK.free)+' free on @@HOST@@';return o}
function skel(n){var o='<div class="skl" aria-hidden="true">';while(n--)o+='<div class="row sk"><span class="th"></span><span class="nm"><i></i><i></i></span></div>';return o+'</div>'}
function emptyHtml(){if(active())return SBUSY?'<div class="status">Searching…</div>':'<div class="empty"><span class="big">'+ic('search')+'</span><b>Nothing matches</b><span class="eh">Try fewer or different words.</span><button class="btn" type="button" data-f="clear">Clear the search</button></div>';
  if(TAB==='you')return '<div class="empty"><img class="ecc" src="/pwa/cc-idle.svg" width="104" height="104" alt=""><b>Nothing sent yet</b><span>Files you send appear here.</span><button class="btn pri" type="button" data-f="add">'+ic('plus')+'Upload files</button></div>';
  return TR.ready||LAST?'<div class="empty"><img class="ecc" src="/pwa/cc-idle.svg" width="104" height="104" alt=""><b>Nothing from Claude yet</b><span>Pages and files sessions hand you show here.</span><button class="btn" type="button" data-f="add">'+ic('plus')+'Upload files</button></div>':skel(6)}
function serverHtml(){return '<div class="soon"><span class="big">'+ic('server')+'</span><b>@@Host@@’s own folders, coming next</b><span>Inbox, @@HOST@@ files and projects.</span>'+
  '<ul><li>· Inbox: everything you send, as plain files</li><li>· Files: your general area on @@HOST@@</li><li>· Projects: read-only, secrets never shown</li></ul></div>'}
function body(){var o='';var qn=questions().length;
  if(TAB==='claude'&&qn&&!active())o+='<a class="qlink" href="/?needs=1" data-f="answer">'+ic('question')+'<span>'+qn+' question'+(qn===1?'':'s')+' waiting</span><i>Answer ›</i></a>';
  if(TAB==='server')return serverHtml();
  if(TAB==='claude'&&SECW&&!active())o+='<a href="/secrets/" role="button" class="qlink sec" data-f="secrets">'+ic('lock')+'<span>'+(SECW===1?'A secret is waiting for you':SECW+' secrets are waiting for you')+' in Secrets</span><i>Open ›</i></a>';
  var g=ordered();
  if(active()){o+='<div class="status" role="status">'+(SBUSY&&(!RES||RES.key!==key())?'Searching…':RES&&RES.err?'Search failed ('+esc(RES.err)+')':num(g.live.length)+' shown'+(RES&&RES.total>RES.items.length?' of '+num(RES.total)+' kept':'')+(everywhere()?' · '+num(g.live.filter(function(i){return i.dir==='in'}).length)+' from you, '+num(g.live.filter(function(i){return i.dir!=='in'}).length)+' from Claude':'')+'<button class="btn" type="button" data-f="clear">Clear</button>')+'</div>'}
  if(g.pins.length&&!SEL)o+='<div class="day">Pinned</div><div class="pins" role="list">'+g.pins.map(pinCard).join('')+'</div>';
  if(g.pins.length&&SEL)g.live=g.pins.concat(g.live);
  if(g.live.length)o+=VIEW==='grid'?'<div class="grid">'+groups(g.live,tile)+'</div>':groups(g.live,row);
  else if(!g.pins.length)o+=emptyHtml();
  if(g.gone.length)o+='<details class="gonebox"><summary><span class="th" style="--k:var(--mut)">'+ic('gone')+'</span><span>'+g.gone.length+' no longer on @@HOST@@</span></summary>'+g.gone.map(row).join('')+'</details>';
  var d=TAB==='you'?'in':'out',left=active()?(RES&&RES.next?1:0):NEXT[d]?Math.max(0,TOTAL[d]-all().filter(function(i){return (i.dir==='in')===(d==='in')}).length):0;
  if(left)o+='<div class="more"><button class="btn" type="button" id="fmorebtn" data-f="loadmore"'+(MORE||SBUSY?' disabled':'')+'>'+(MORE||SBUSY?'Loading…':active()?'Load more results':'Load more ('+num(left)+' older)')+'</button></div>';
  var sl=storageLine();if(sl&&(g.live.length||g.pins.length))o+='<div class="foot" id="ffoot">'+sl+'</div>';
  return o}
var LASTH='',IO=null;
function draw(){var L=$('flist');var h=body();
  if(L.hasAttribute('aria-busy')&&(LAST||TR.ready))L.removeAttribute('aria-busy');
  if(h!==LASTH){var open=(L.querySelector('details.gonebox')||{}).open;LASTH=h;L.innerHTML=h;if(open){var dd=L.querySelector('details.gonebox');if(dd)dd.open=true}observe()}
  chrome()}
function observe(){if(!window.IntersectionObserver)return;if(IO){IO.disconnect();IO=null}var b=$('fmorebtn');if(!b||b.disabled)return;
  IO=new IntersectionObserver(function(en){if(en.some(function(e){return e.isIntersecting})){IO.disconnect();IO=null;more()}},{rootMargin:'0px 0px 300px 0px'});IO.observe(b)}
function meLc(){try{return window.boardMe?window.boardMe().lc:'you'}catch(e){return 'you'}}
var TABS=[['claude','From Claude','spark'],['you','From '+meLc(),'up'],['server','@@SHORT@@','server']];
document.addEventListener('board:me',function(){TABS[1][1]='From '+meLc();try{LASTH='';draw()}catch(e){}});
function counts(){var c=all().filter(function(i){return i.dir!=='in'&&unread(i)}).length+trItems().filter(unread).length;return {claude:c}}
function chrome(){var c=counts(),qn=questions().length;
  var tabs=TABS.map(function(t){var n=t[0]==='claude'&&c.claude?'<i class="n" aria-label="'+c.claude+' new">'+(c.claude>99?'99+':c.claude)+'</i>':'';return [t,n]});
  var th=tabs.map(function(x){return '<button type="button" role="tab" data-tab="'+x[0][0]+'" aria-selected="'+(TAB===x[0][0])+'">'+esc(x[0][1])+x[1]+'</button>'}).join('');
  if($('ftabs').dataset.h!==th){$('ftabs').dataset.h=th;$('ftabs').innerHTML=th}
  var rn=tabs.map(function(x){return '<button type="button" role="tab" data-tab="'+x[0][0]+'" aria-selected="'+(TAB===x[0][0])+'">'+ic(x[0][2])+'<span>'+esc(x[0][1])+'</span>'+(x[0][0]==='server'?'<i class="soonb">soon</i>':x[1])+'</button>'}).join('');
  var rnav=document.querySelector('.rnav');if(rnav.dataset.h!==rn){rnav.dataset.h=rn;rnav.innerHTML=rn}
  var rq=document.querySelector('.rail .rq'),rqh=qn?'<a class="qlink" href="/?needs=1" data-f="answer">'+ic('question')+'<span>'+qn+' question'+(qn===1?'':'s')+'</span><i>Answer ›</i></a>':'';if(rq.dataset.h!==rqh){rq.dataset.h=rqh;rq.innerHTML=rqh}
  $('ftitle').textContent=wide()?TABS.filter(function(t){return t[0]===TAB})[0][1]:'Files';
  $('fverbar').style.display=wide()?'none':'';
  $('fdemo').hidden=!BOOT.demo;
  var ch=chips();if($('fchips').dataset.h!==ch){var x=$('fchips').scrollLeft;$('fchips').dataset.h=ch;$('fchips').innerHTML=ch;$('fchips').scrollLeft=x;fade()}
  $('fchipsw').hidden=TAB==='server';
  var vb=$('fview');vb.innerHTML=ic(VIEW==='grid'?'list':'grid');vb.setAttribute('aria-label',VIEW==='grid'?'Show as a list':'Show as a grid');vb.title=vb.getAttribute('aria-label');vb.hidden=TAB==='server';
  $('fsearch').hidden=TAB==='server';
  var sb=$('fselbar');sb.hidden=!SEL;$('ftop').classList.toggle('selecting',!!SEL);if(SEL)$('fseln').textContent=Object.keys(SEL).length+' selected';
  $('fqx').hidden=!Q;if(document.activeElement!==$('fq')&&$('fq').value!==Q)$('fq').value=Q;
  $('fstore').innerHTML=railStore();paneDraw();fade();
  var fab=document.querySelector('.fab');fab.hidden=!!SEL||!!$('ftray');}
function railStore(){var o='';if(SPLIT){o+='<div><b>Storage</b></div>';if(DISK&&DISK.total){var used=DISK.total-DISK.free;o+='<div class="meter"><s style="width:'+Math.min(100,Math.round(used/DISK.total*100))+'%"></s></div><div>'+size(DISK.free)+' free of '+size(DISK.total)+'</div>'}
  o+='<div>From Claude: '+size(SPLIT.out.bytes)+' · '+num(SPLIT.out.n)+' items</div><div>From '+esc(meLc())+': '+size(SPLIT['in'].bytes)+' · '+num(SPLIT['in'].n)+' items</div>'}return o}
function chips(){var o='<button class="chip" type="button" data-f="kind" data-k="" aria-pressed="'+(!KIND&&!PIN&&!UNS&&!PROJ)+'">'+ic('check')+'All</button>';
  o+=KINDS.map(function(k){return '<button class="chip" type="button" data-f="kind" data-k="'+k[0]+'" aria-pressed="'+(KIND===k[0])+'">'+ic('check')+k[1]+'</button>'}).join('');
  o+='<button class="chip" type="button" data-f="pinned" aria-pressed="'+PIN+'">'+ic('check')+'Pinned</button>';
  if(TAB==='claude')o+='<button class="chip" type="button" data-f="unseen" aria-pressed="'+UNS+'">'+ic('check')+'Unseen</button>';
  o+='<select class="chip'+(PROJ?' on':'')+'" id="fproj" aria-label="Project"><option value="">All projects</option>'+projects().map(function(p){return '<option value="'+esc(p)+'"'+(p===PROJ?' selected':'')+'>'+esc(title(p))+'</option>'}).join('')+'</select>';
  return o}
function projects(){var seen={},out=[];function add(p){if(p&&p.charAt(0)!=='('&&!seen[p]){seen[p]=1;out.push(p)}}
  ((USAGE&&USAGE.projects)||[]).forEach(function(x){add(x.p)});(TR.items||[]).forEach(function(i){add(i.project)});add(PROJ);return out.sort()}
function fade(){var c=$('fchips'),w=$('fchipsw');w.classList.toggle('l',c.scrollLeft>4);w.classList.toggle('r',c.scrollLeft+c.clientWidth<c.scrollWidth-4)}
$('fchips').addEventListener('scroll',fade,{passive:true});
/* a mouse wheel scrolls the chips sideways (they never wrap, so opening the preview pane does not move the list under the pointer) */
$('fchips').addEventListener('wheel',function(ev){var c=this;if(c.scrollWidth<=c.clientWidth+2||Math.abs(ev.deltaX)>Math.abs(ev.deltaY))return;c.scrollLeft+=ev.deltaY;ev.preventDefault()},{passive:false});window.addEventListener('resize',function(){fade();chrome()});

/* ---------- the preview pane (a wide laptop): the selected item, its facts and actions ---------- */
function paneDraw(){var p=$('fpane'),it=CUR&&find(CUR);p.classList.toggle('on',!!(it&&pane()&&!SEL));if(!it||!pane()){p.innerHTML='';return}
  var k=kindOf(it),src=it.store&&/^(image)$/.test(k)?'/s/'+encodeURIComponent(it.id)+'?_':thumbSrc(it),f=[];
  f.push(['Kind',(KINDS.filter(function(x){return x[0]===k})[0]||['','Page'])[1]]);if(it.store)f.push(['Size',size(it.size)]);
  f.push([it.dir==='in'?'From':'Project',it.dir==='in'?'your '+(it.from||'device'):title(it.project||'?')]);f.push(['Added',fDayY.format(new Date((it.first||it.ts)*1000))+' '+fHM.format(new Date((it.first||it.ts)*1000))]);
  if(it.versions>1)f.push(['Versions',String(it.versions)]);if(it.follows)f.push(['Follows',it.follows]);
  var r=it.store&&it.dir!=='in'?receipt(it):null;if(r&&r.text)f.push(['Delivery',r.text]);
  if(it.sentTo&&it.sentTo.length)f.push(['Sent to',it.sentTo.map(function(x){return x.s}).join(', ')]);
  var h='<div class="ph"><b title="'+esc(it.title||it.name)+'">'+esc(it.title||it.name)+'</b><button class="ib" type="button" data-f="unpane" aria-label="Close details">'+ic('x')+'</button></div>'+
    '<div class="pv" style="--k:var('+KC[k]+')" data-f="open">'+(src?'<img alt="" src="'+esc(src.replace(/\?_$/,''))+'">':ic(kicon(k)))+'</div>'+
    '<div class="pb">'+(openable(it)?'<button class="btn pri" type="button" data-f="open">'+ic('open')+'Open</button>':'')+(it.store||it.available?'<a class="btn" href="'+esc(dlUrl(it))+'" download="'+esc(it.name||'')+'">'+ic('dl')+'Download</a>':'')+'</div>'+
    (it.desc?'<div class="cap"></div>':'')+'<dl>'+f.map(function(x){return '<dt>'+esc(x[0])+'</dt><dd>'+esc(x[1])+'</dd>'}).join('')+'</dl>'+
    '<div class="pa">'+acts(it).filter(function(a){return a[0]!=='open'&&a[0]!=='dl'}).map(function(a){return '<button class="mi'+(a[3]?' dz':'')+'" type="button" data-act="'+a[0]+'">'+ic(a[2])+esc(a[1])+'</button>'}).join('')+'</div>';
  if(p.dataset.h!==h){p.dataset.h=h;p.innerHTML=h;var c=p.querySelector('.cap');if(c)c.textContent=it.desc}}
function pick(id){CUR=id;[].forEach.call(document.querySelectorAll('#flist .cur'),function(e){e.classList.remove('cur')});
  [].forEach.call(document.querySelectorAll('#flist [data-id]'),function(e){if(e.dataset.id===id)e.classList.add('cur')});paneDraw();fade()}
function dlUrl(it){return it.store?'/s/'+encodeURIComponent(it.id)+'/dl':'/api/share/'+encodeURIComponent(it.id)}

/* ---------- Back: one stack for the viewer, sheets, search and selecting (a phone's Back closes them first) ---------- */
/* ONE history entry stands for the whole stack. Closing the last thing goes back over it; opening something before that
   Back has landed re-uses it instead of stacking a second entry (two quick sheets used to step back out of Files). */
var BK=[],bkSkip=0,bkRearm=0;
function bkArm(){try{history.pushState({files:1},'')}catch(e){}}
var BACK={push:function(f){var was=BK.length;BK.push(f);if(was)return;if(bkSkip){bkSkip--;bkRearm++;return}bkArm()},
  drop:function(f){var i=BK.indexOf(f);if(i<0)return;BK.splice(i,1);if(BK.length)return;bkSkip++;try{history.back()}catch(e){bkSkip--}}};
window.addEventListener('popstate',function(){if(bkRearm){bkRearm--;if(BK.length)bkArm();return}if(bkSkip){bkSkip--;return}
  var f=BK.pop();if(f)f();if(BK.length)bkArm()});
/* 0.54.0: the close button (top left, phone and desktop). Opened from the board (its flag in this tab's
   sessionStorage, or a same-origin referrer): back to where it came from (history.back, else /). On its own (its own
   installed app, a standalone window, a window opened only for it): close the window (window.close, else /). */
var FROMB=(function(){var f=null;try{f=JSON.parse(sessionStorage.getItem('cc-files-from')||'null')}catch(e){}
  if(f&&f.url)return f;try{var u=new URL(document.referrer||'');if(u.origin===location.origin&&!/^\/files\//.test(u.pathname))return {url:u.pathname+u.search}}catch(e){}return null})();
var ALONE=!FROMB&&(!!(window.matchMedia&&matchMedia('(display-mode: standalone)').matches)||navigator.standalone||history.length<=1);
function leave(){if(FROMB){try{sessionStorage.removeItem('cc-files-from')}catch(e){}
    if(history.length>1&&!BK.length){var here=location.href;history.back();setTimeout(function(){if(location.href===here)location.href=FROMB.url||'/'},600);return}location.href=FROMB.url||'/';return}
  if(ALONE){try{window.close()}catch(e){}setTimeout(function(){location.href='/'},300);return}location.href='/'}
(function(){var b=document.querySelector('#fbar .bk');if(!b)return;var t=FROMB?'Back to Claude Control':'Close Files';
  if(!FROMB)b.innerHTML=ic('x');b.setAttribute('aria-label',t);b.title=t;b.classList.toggle('cls',!FROMB)})();

/* ---------- the viewer (board_viewer), on the shown list ---------- */
function entry(it){var nm=it.name||it.title||'';return {id:it.id,name:nm,title:it.title||nm,url:it.store?'/s/'+encodeURIComponent(it.id):'/api/share/'+encodeURIComponent(it.id),store:!!it.store,it:it,kind:window.fileViewer.kind(nm,it.store?it.inline:undefined)}}
var HOST={back:BACK,api:api,receipt:receipt,project:title,
  changed:function(){LASTH='';draw()},dropped:function(id){drop([id])},
  opened:function(e){if(FRESH[e.id]){delete FRESH[e.id];draw()}},
  icon:function(name){var k=kindOf({name:name});return '<span class="th" style="--k:var('+KC[k]+');width:72px;height:72px;border-radius:20px">'+ic(kicon(k))+'</span>'},
  menu:function(e){return e.store&&e.it.dir==='in'?[['send','Send to session…']]:[]},
  act:function(k,e,V){if(k!=='send')return false;sendTo([e.it]);return true}};
function open(it){if(!it)return;if(it.kind==='artifact'){window.open(it.url,'_blank','noopener');return}
  if(!openable(it))return;var L=viewList(),i=-1;L.forEach(function(x,k){if(x.id===it.id)i=k});
  if(i<0){L=[it];i=0}if(FRESH[it.id]){delete FRESH[it.id];draw()}
  window.fileViewer.open(L.map(entry),i,HOST)}
window.boardViewerHost=HOST;

/* ---------- menus and sheets ---------- */
var OV=null,ovBack=null;
function closeOv(quiet){if(!OV)return;var o=OV;OV=null;o.remove();if(!quiet&&ovBack){var f=ovBack;ovBack=null;BACK.drop(f)}else ovBack=null;if(o._focus)try{o._focus.focus()}catch(e){}}
function sheetOpen(html,o){o=o||{};closeOv();var ov=document.createElement('div');ov.id='fov';if(o.pop)ov.className='pop';
  /* 0.111.0: a sheet that opens with a title (<h2>) wears the shared pane title bar: X at the left, the title, a divider */
  var tm=/^<h2>([\s\S]*?)<\/h2>/.exec(html),bar='';
  if(tm){bar='<div class="pbar"><button class="pb-i" type="button" data-xx aria-label="Close" title="Close"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button><div class="pb-t"><h2>'+tm[1]+'</h2></div></div>';html=html.slice(tm[0].length)}
  ov.innerHTML='<div class="sheet'+(bar?' hasbar':'')+'" role="dialog" aria-modal="true"'+(o.label?' aria-label="'+esc(o.label)+'"':'')+'>'+(bar||'<div class="grab"></div>')+html+'</div>';
  ov._focus=document.activeElement;document.getElementById('files').appendChild(ov);OV=ov;
  ov.addEventListener('click',function(ev){if(ev.target===ov||(ev.target.closest&&ev.target.closest('[data-xx]'))){closeOv();return}});
  if(o.pop&&o.anchor&&!phoneSheet()){var s=ov.firstChild,r=o.anchor.getBoundingClientRect();s.style.visibility='hidden';
    requestAnimationFrame(function(){var w=s.offsetWidth,h=s.offsetHeight,x=Math.min(innerWidth-w-8,Math.max(8,r.right-w)),y=r.bottom+4;if(y+h>innerHeight-8)y=Math.max(8,r.top-h-4);s.style.left=x+'px';s.style.top=y+'px';s.style.visibility=''})}
  ovBack=function(){ovBack=null;closeOv(true)};BACK.push(ovBack);
  setTimeout(function(){var f=ov.querySelector('[autofocus]')||ov.querySelector('.mi,button,input,textarea,select');if(f&&!COARSE)try{f.focus()}catch(e){}},30);return ov}
function acts(it){var a=[];if(openable(it))a.push(['open',it.kind==='artifact'?'Open the page':'Open','open']);
  if(it.store||it.available)a.push(['dl','Download','dl']);
  if(it.store&&it.dir==='in')a.push(['send','Send to session…','send']);
  if(it.store)a.push(['pin',it.pinned?'Unpin':'Pin to top','pin'],['caption',it.desc?'Edit caption':'Add a caption','edit']);
  if(it.store||it.kind==='artifact')a.push(['copy','Copy link','link']);
  if(it.store)a.push(['select','Select','check'],['del','Delete…','trash',1]);
  return a}
function itemMenu(it,anchor){var h='<div class="shead">'+thumb(it,'th')+'<div><b>'+esc(it.title||it.name)+'</b><span>'+esc(it.store?size(it.size)+' · '+(it.dir==='in'?'from '+esc(meLc()):title(it.project||'')):title(it.project||''))+'</span></div></div>'+
  acts(it).map(function(a){return '<button class="mi'+(a[3]?' dz':'')+'" type="button" data-act="'+a[0]+'" role="menuitem">'+ic(a[2])+esc(a[1])+'</button>'}).join('');
  var ov=sheetOpen(h,{pop:true,anchor:anchor,label:it.title||it.name});ov.dataset.id=it.id}
function act(a,it){if(!it)return;
  if(a==='open'){closeOv();open(it);return}
  if(a==='dl'){closeOv();var l=document.createElement('a');l.href=dlUrl(it);l.download=it.name||'';document.body.appendChild(l);l.click();l.remove();return}
  if(a==='send'){sendTo([it]);return}
  if(a==='pin'){closeOv();api('/api/control/shares/pin',{id:it.id,on:!it.pinned}).then(function(j){if(j.ok){it.pinned=j.item.pinned;it.follows=j.item.follows;snack(it.pinned?'Pinned to the top':'Unpinned');draw()}else snack('Not changed: '+(j.error||'error'))});return}
  if(a==='caption'){var ov=sheetOpen('<h2>'+(it.desc?'Edit caption':'Add a caption')+'</h2><div class="sub">'+esc(it.title||it.name)+'</div><div class="form"><textarea id="fcap" maxlength="500" aria-label="Caption" autofocus></textarea></div><div class="acts"><button class="btn" type="button" data-sh="cancel">Cancel</button><button class="btn pri" type="button" data-sh="capsave">Save</button></div>',{label:'Caption'});
    ov.dataset.id=it.id;$('fcap').value=it.desc||'';return}
  if(a==='copy'){closeOv();var u=it.kind==='artifact'?it.url:new URL('/s/'+encodeURIComponent(it.slug||it.id),BOOT.base||location.href).href;copyText(u).then(function(ok){snack(ok?'Link copied':'Could not copy the link')});return}
  if(a==='select'){closeOv();selStart(it.id);return}
  if(a==='del'){var ov2=sheetOpen('<h2>Delete this file?</h2><div class="sub">'+esc(it.title||it.name)+' is removed from @@HOST@@, with its earlier versions. This cannot be undone.</div><div class="acts"><button class="btn" type="button" data-sh="cancel">Keep</button><button class="btn pri dz" type="button" data-sh="delyes">Delete</button></div>',{label:'Delete'});ov2.dataset.id=it.id;return}}
function copyText(t){return new Promise(function(res){try{if(navigator.clipboard&&window.isSecureContext){navigator.clipboard.writeText(t).then(function(){res(true)},function(){res(fb())});return}}catch(e){}res(fb())});
  function fb(){try{var x=document.createElement('textarea');x.value=t;x.style.position='fixed';x.style.opacity='0';document.body.appendChild(x);x.select();var ok=document.execCommand('copy');x.remove();return ok}catch(e){return false}}}
var SNT=0;function snack(t,btn,fn){var s=$('fsnack');s.innerHTML='<span></span>'+(btn?'<button type="button">'+esc(btn)+'</button>':'');s.firstChild.textContent=t;s.hidden=false;
  if(btn)s.querySelector('button').onclick=function(){s.hidden=true;fn()};clearTimeout(SNT);SNT=setTimeout(function(){s.hidden=true},btn?8000:3200)}
/* Send to session…: one line typed into a running session (board_received), for each chosen received item */
function sendTo(list){list=list.filter(function(i){return i&&i.store&&i.dir==='in'});if(!list.length)return;
  var ov=sheetOpen('<h2>Send to a session</h2><div class="sub">'+(list.length===1?esc(list[0].title||list[0].name):list.length+' files')+': its path is typed into the session’s prompt.</div><div class="sess" id="fsess"><div class="sub">Finding running sessions…</div></div><div class="acts"><button class="btn" type="button" data-sh="cancel">Cancel</button></div>',{label:'Send to a session'});
  ov._list=list;
  api('/api/control/projects',{}).then(function(j){if(OV!==ov)return;var run=(j&&j.projects||[]).filter(function(p){return p.running&&!p.helper}).map(function(p){return p.id});
    var pr=list[0].project;run.sort(function(a,b){return (b===pr)-(a===pr)||a.localeCompare(b)});
    $('fsess').innerHTML=run.length?run.map(function(s){return '<button class="mi" type="button" data-sh="to" data-s="'+esc(s)+'">'+ic('send')+esc(title(s))+'</button>'}).join(''):'<div class="sub">No session is running.</div>'})
  .catch(function(){if(OV===ov)$('fsess').innerHTML='<div class="sub">Could not list the sessions.</div>'})}
function sheetClick(ev){var b=ev.target.closest('[data-sh],[data-act]');if(!b||!OV||!OV.contains(b))return false;ev.preventDefault();
  var it=OV.dataset.id&&find(OV.dataset.id);
  if(b.dataset.act){act(b.dataset.act,it);return true}
  var a=b.dataset.sh;
  if(a==='cancel'){closeOv();return true}
  if(a==='capsave'){b.disabled=true;api('/api/control/shares/caption',{id:it.id,caption:$('fcap').value}).then(function(j){if(j.ok){it.desc=j.item.desc;closeOv();snack('Caption saved');LASTH='';draw()}else{b.disabled=false;snack('Not saved: '+(j.error||'error'))}});return true}
  if(a==='delyes'){b.disabled=true;api('/api/control/shares/delete',{id:it.id}).then(function(j){if(j.ok){closeOv();drop([it.id]);snack('Deleted')}else{b.disabled=false;snack('Not deleted: '+(j.error||'error'))}});return true}
  if(a==='to'){var list=OV._list||[],s=b.dataset.s,ok=0,bad=[];b.disabled=true;
    (function next(){var x=list.shift();if(!x){closeOv();snack(bad.length?'Not sent: '+bad.join('; '):'Sent to '+title(s));draw();return}
      api('/api/control/received/send',{id:x.id,session:s}).then(function(j){if(j.ok){ok++;if(j.item)x.sentTo=j.item.sentTo}else bad.push(j.error||'error');next()}).catch(function(){bad.push('network');next()})})();return true}
  if(a==='secrets'){return true}
  return false}
function appMenu(anchor){var h=[['view',VIEW==='grid'?'Show as a list':'Show as a grid',VIEW==='grid'?'list':'grid'],['select','Select files','check'],['secret','Open Secrets','lock'],['home','Open Claude Control','cc']];
  if(window.filesInstall&&window.filesInstall.can()&&!/ClaudeControl(Windows|Android)\//.test(navigator.userAgent))h.splice(3,0,['install','Install Files on this device','dl']);
  sheetOpen(h.map(function(a){return '<button class="mi" type="button" data-sh="app" data-k="'+a[0]+'" role="menuitem">'+ic(a[2])+esc(a[1])+'</button>'}).join('')+'<div class="mver" data-files-ver>Files '+esc(BOOT.appver||'')+(BOOT.ver?' · Claude Control '+esc(String(BOOT.ver).replace(/^v/,'').split('·')[0]):'')+'</div>',{pop:true,anchor:anchor,label:'More options'})}
function appAct(k){closeOv(k==='home');
  if(k==='view'){VIEW=VIEW==='grid'?'list':'grid';store('files-view',VIEW);LASTH='';draw()}
  else if(k==='select')selStart(null);
  else if(k==='secret')secretSheet();
  else if(k==='install')window.filesInstall.go();
  else if(k==='home')location.href='/'}
/* 0.62.9: Secrets is an app of its own (board_secrets_app.py); Files only links to it */
var SECW=0;function secretSheet(dir){try{sessionStorage.setItem('cc-secrets-from',JSON.stringify({url:location.pathname+location.search,at:Date.now()}))}catch(e){}location.href='/secrets/'+(dir==='out'?'':'?tab=send')}
function secretWatch(){if(document.hidden)return;fetch('/api/secrets/badge',{cache:'no-store'}).then(function(r){return r.ok?r.json():null}).then(function(j){var n=j&&j.ok?(+j.waiting||0):0;if(n!==SECW){SECW=n;LASTH='';draw()}}).catch(function(){})}
setTimeout(secretWatch,300);setInterval(secretWatch,15000);

/* ---------- selecting (long press on a phone, Select, Ctrl+A) ---------- */
var selBack=null;
function selStart(id){if(!SEL){SEL={};selBack=function(){selBack=null;SEL=null;LASTH='';draw()};BACK.push(selBack)}if(id)SEL[id]=1;LASTH='';draw()}
function selStop(){if(!SEL)return;SEL=null;if(selBack){var f=selBack;selBack=null;BACK.drop(f)}LASTH='';draw()}
function selToggle(id){if(!SEL)return;if(SEL[id])delete SEL[id];else SEL[id]=1;LASTH='';draw()}
function selItems(){return Object.keys(SEL||{}).map(find).filter(Boolean)}

/* ---------- upload: choose, drop or paste; a sheet for the caption and project; a tray with progress ---------- */
/* 0.53.0: the chunked, resumable protocol of board_upload.py. 8 MB chunks, two files at a time; each chunk goes to
   the offset @@HOST@@ says it has, so a dropped link or a reloaded page carries on where it stopped. The page hashes
   the file (sha256, below) while it sends it and the last chunk carries the hash; @@HOST@@ checks it. */
var UPQ=[];
function addFiles(files){var fs=[].slice.call(files||[]).filter(Boolean).map(function(f){if(!f.name||f.name==='image.png'){try{f=new File([f],'pasted-'+new Date().toISOString().replace(/[:.]/g,'-').slice(0,19)+'.'+((f.type||'image/png').split('/')[1]||'png').replace(/[^a-z0-9]/g,''),{type:f.type})}catch(e){}}return f});
  fs=fs.filter(function(f){return !upMatch(f)});  /* the file of an interrupted upload, chosen again: it carries on */
  if(!fs.length)return;var big=fs.filter(function(f){return f.size>UP.max});
  if(big.length){snack(big.length===1?big[0].name+' is over '+size(UP.max)+', the most @@HOST@@ takes':big.length+' files are over '+size(UP.max));fs=fs.filter(function(f){return f.size<=UP.max})}
  if(!fs.length)return;UPQ=UPQ.concat(fs);upSheet()}
function upSheet(){var tot=UPQ.reduce(function(s,f){return s+(f.size||0)},0);
  var ov=sheetOpen('<h2>Send '+(UPQ.length===1?'a file':UPQ.length+' files')+' to @@HOST@@</h2><div class="sub">'+size(tot)+' · kept in Files and in ~/Inbox on @@HOST@@, for any session to pick up</div>'+
    '<div class="form"><ul class="ql">'+UPQ.map(function(f,i){return '<li><span>'+esc(f.name)+'</span><i>'+size(f.size||0)+' <button class="ib" type="button" data-sh="uprm" data-i="'+i+'" aria-label="Remove '+esc(f.name)+'" style="width:28px;height:28px">'+ic('x')+'</button></i></li>'}).join('')+'</ul>'+
    '<label>Caption (optional)<textarea id="fupcap" maxlength="500" rows="2" placeholder="What it is, or what to do with it"></textarea></label><label>For a project (optional)<select id="fupproj"><option value="">Any session</option></select></label></div>'+
    '<div class="acts"><button class="btn" type="button" data-sh="upcancel">Cancel</button><button class="btn pri" type="button" data-sh="upgo" autofocus>'+ic('up')+'Send</button></div>',{label:'Send to @@HOST@@'});
  loadProjects().then(function(ps){var s=$('fupproj');if(!s||OV!==ov)return;s.innerHTML='<option value="">Any session</option>'+ps.map(function(p){return '<option value="'+esc(p)+'">'+esc(title(p))+'</option>'}).join('')})}
function loadProjects(){if(PROJS)return Promise.resolve(PROJS);return api('/api/control/projects',{}).then(function(j){PROJS=(j&&j.projects||[]).filter(function(p){return !p.helper}).map(function(p){return p.id});return PROJS}).catch(function(){return []})}

/* 0.56.0: the engine (sha256, chunks, offsets, retries, IndexedDB resume) is board_upload_client.js, shared with the
   board's message box and terminal panel; Files keeps its own sheet and tray around it */
var UP=BoardUpload.engine({tag:'files',max:BOOT.upmax||4294967296,onPaint:function(){trayPaint()},onDone:function(){
  if(!UP.jobs.some(function(x){return live(x)||x.st==='queued'}))reload().then(function(){if(TAB!=='you')setTab('you')})}});
window.filesSha=BoardUpload.sha;  /* for the tests */
function live(j){return UP.live(j)}function speed(j){return UP.speed(j)}
function upMatch(f){return !!UP.match(f)}
function upload(cap,proj){var files=UPQ.slice();UPQ=[];if(!files.length)return;closeOv();UP.add(files,{cap:cap||'',proj:proj||''});trayShow()}
function upAct(a,k){if(a==='pick'){UP.want=k;$('fpick').click();return}UP.act(a,k)}
function dur(s){s=Math.round(s);return nb(s<60?s+' s':s<3600?Math.round(s/60)+' min':Math.floor(s/3600)+' h '+Math.round(s%3600/60)+' min')}
function nb(t){return String(t).replace(/ /g,'\u00a0')}function nsz(n){return nb(size(n))}
function trayShow(){if(!$('ftray')){var t=document.createElement('div');t.id='ftray';t.setAttribute('role','status');t.setAttribute('aria-live','polite');document.getElementById('files').appendChild(t)}trayPaint();chrome()}
function trayPaint(){var tray=$('ftray');if(!tray)return;var J=UP.jobs;if(!J.length){trayClose();return}
  var act=J.filter(function(j){return j.st!=='done'&&j.st!=='err'}),good=J.filter(function(j){return j.st==='done'}),bad=J.filter(function(j){return j.st==='err'});
  var tot=0,got=0,sp=0;J.forEach(function(j){tot+=j.size;got+=j.st==='done'?j.size:Math.min(j.size,j.off+j.fly);if(j.st==='up')sp+=speed(j)});
  var head,hic;
  if(act.length){var fin=good.length+bad.length,need=act.filter(function(j){return j.st==='need'}).length,waiting=act.some(function(j){return j.st==='wait'}),paused=act.every(function(j){return j.st==='paused'||j.st==='need'});
    hic=paused?'pause':'up';head=(paused?(need?'Waiting for you':'Paused'):waiting&&!sp?'Waiting for the connection':'Sending '+(J.length>1?(fin+1)+' of '+J.length:'1 file'))+
      '<small>'+(J.length>1?nsz(got)+' of '+nsz(tot)+(sp>0?' · '+nsz(sp)+'/s':''):'')+(sp>0?(J.length>1?' · ':'About ')+dur((tot-got)/sp)+' left':J.length>1?'':paused?(need?'Choose the file to carry on':'Resume any time'):'What arrives is kept if the link drops')+'</small>'}
  else{hic=good.length===J.length?'check':'gone';head=good.length===J.length?'Sent '+good.length+' file'+(good.length===1?'':'s')+' to @@HOST@@':'Sent '+good.length+' of '+J.length}
  var rows=J.map(function(j){var p=j.size?Math.min(1,(j.st==='done'?j.size:j.off+j.fly)/j.size):0,pc=Math.floor(p*100),s=speed(j),line,btn='';
    if(j.st==='done')line='Done · '+nsz(j.size)+' · in ~/Inbox';
    else if(j.st==='err')line=esc(j.err||'failed');
    else if(j.st==='need')line='Paused at '+pc+'% when the page closed. Choose the file again to carry on';
    else if(j.st==='paused')line='Paused · '+pc+'% · '+nsz(j.off)+' of '+nsz(j.size)+' on @@HOST@@';
    else if(j.st==='queued')line='Waiting to start · '+nsz(j.size);
    else if(j.st==='check')line='Checking what @@HOST@@ already has · '+Math.floor((j.hOff/Math.max(1,j.off))*100)+'%';
    else if(j.st==='wait')line='Connection lost · trying again in '+nb(Math.max(0,Math.ceil((j.until-Date.now())/1000))+' s')+' · '+pc+'% kept on @@HOST@@';
    else line=pc+'% · '+nsz(j.off+j.fly)+' of '+nsz(j.size)+(s>0?' · '+nsz(s)+'/s · '+dur((j.size-j.off-j.fly)/s)+' left':'');
    var B=function(a,i,l,c){return '<button class="ib'+(c?' '+c:'')+'" type="button" data-up="'+a+'" data-k="'+j.k+'" aria-label="'+l+' '+esc(j.name)+'" title="'+l+'">'+ic(i)+'</button>'};
    if(live(j)||j.st==='queued')btn=B('pause','pause','Pause')+B('cancel','x','Cancel');
    else if(j.st==='paused')btn=B('resume','play','Resume')+B('cancel','x','Cancel');
    else if(j.st==='need')btn='<button class="btn sm" type="button" data-up="pick" data-k="'+j.k+'">Choose file</button>'+B('cancel','x','Cancel');
    else if(j.st==='err')btn=B('retry','retry','Try again')+B('cancel','x','Remove');
    if(j.st==='wait')btn=B('retry','retry','Try now')+btn;
    return '<div class="uf st-'+j.st+(j.st==='err'?' bad':j.st==='done'?' ok':'')+'" data-k="'+j.k+'"><b title="'+esc(j.name)+'">'+esc(j.name)+'</b><span class="ua">'+btn+'</span>'+
      '<span class="pb" role="progressbar" aria-label="'+esc(j.name)+'" aria-valuemin="0" aria-valuemax="100" aria-valuenow="'+pc+'"><s style="width:'+(p*100).toFixed(1)+'%"></s></span><i>'+line+'</i></div>'}).join('');
  var foot=!act.length&&good.length?'<div class="acts"><button class="btn" type="button" data-f="traydone">Keep on @@HOST@@</button><button class="btn pri" type="button" data-f="traysend">'+ic('send')+'Send to session…</button></div>':'';
  var html='<div class="th1">'+ic(hic)+'<span>'+head+'</span>'+(!act.length?'<button class="ib" type="button" data-f="traydone" aria-label="Close">'+ic('x')+'</button>':'')+'</div><div class="ufs">'+rows+'</div>'+foot;
  if(tray._h!==html){tray._h=html;tray.innerHTML=html}
  tray._ids=good.map(function(j){return j.item&&j.item.id}).filter(Boolean)}
function trayClose(){if(UP.jobs.some(function(j){return j.st!=='done'&&j.st!=='err'}))return;UP.jobs=[];var t=$('ftray');if(t)t.remove();chrome()}
function upRestore(){UP.restore().then(function(got){if(got.length)trayShow()})}
window.filesUploads={jobs:function(){return UP.jobs.map(function(j){return {k:j.k,name:j.name,size:j.size,st:j.st,off:j.off,fly:j.fly,id:j.id,err:j.err||'',item:j.item&&j.item.id}})},act:upAct,set:function(o){UP.set(o)}};

/* ---------- tabs ---------- */
function setTab(t){if(t===TAB)return;TAB=t;SEL=null;CUR=null;if(t!=='claude')UNS=false;if(active()){RES=null;soon(0)}
  var p=t==='you'?'/files/from-you':t==='server'?'/files/server':'/files/';try{history.replaceState(history.state,'',p+location.search)}catch(e){}
  LASTH='';FRESH={};draw();seen();window.scrollTo(0,0);var m=$('fmain');if(m)m.scrollTop=0}

/* ---------- events ---------- */
var LP=null,SWALLOW=null;
document.addEventListener('click',function(ev){
  if(sheetClick(ev))return;
  var s=ev.target.closest('[data-sh=app]');if(s){ev.preventDefault();appAct(s.dataset.k);return}
  var u=ev.target.closest('[data-sh=uprm]');if(u){ev.preventDefault();UPQ.splice(+u.dataset.i,1);if(UPQ.length)upSheet();else closeOv();return}
  var ub=ev.target.closest('[data-up]');if(ub){ev.preventDefault();upAct(ub.dataset.up,+ub.dataset.k);return}
  if(ev.target.closest('[data-sh=upcancel]')){ev.preventDefault();UPQ=[];closeOv();return}
  if(ev.target.closest('[data-sh=upgo]')){ev.preventDefault();upload(($('fupcap')||{}).value||'',($('fupproj')||{}).value||'');return}
  var tb=ev.target.closest('[data-tab]');if(tb){setTab(tb.dataset.tab);return}
  var b=ev.target.closest('[data-f]'),it;
  if(b){var f=b.dataset.f;
    if(f==='answer')return;  /* a plain link to the board's Needs sheet */
    ev.preventDefault();
    if(f==='leave')return leave();
    if(f==='search'){SEARCHING=true;$('fbar').classList.add('srch');setTimeout(function(){$('fq').focus()},20);srBack=function(){srBack=null;unsearch(true)};BACK.push(srBack);return}
    if(f==='unsearch')return unsearch();
    if(f==='qclear'){Q='';$('fq').value='';soon(0);$('fq').focus();return}
    if(f==='more')return appMenu(b);
    if(f==='view'){VIEW=VIEW==='grid'?'list':'grid';store('files-view',VIEW);LASTH='';draw();return}
    if(f==='kind'){var k=b.dataset.k;if(!k){KIND='';PIN=false;UNS=false;PROJ=''}else KIND=KIND===k?'':k;soon(0);return}
    if(f==='pinned'){PIN=!PIN;soon(0);return}
    if(f==='unseen'){UNS=!UNS;soon(0);return}
    if(f==='clear'){Q='';KIND='';PROJ='';PIN=false;UNS=false;RES=null;$('fq').value='';search();return}
    if(f==='loadmore')return more();
    if(f==='add')return addMenu(b);
    if(f==='unselect')return selStop();
    if(f==='selall'){viewAll().forEach(function(i){if(i.store)SEL[i.id]=1});LASTH='';draw();return}
    if(f==='seldel'){var n=Object.keys(SEL||{}).length;if(!n)return;sheetOpen('<h2>Delete '+n+' file'+(n===1?'':'s')+'?</h2><div class="sub">They are removed from @@HOST@@. This cannot be undone.</div><div class="acts"><button class="btn" type="button" data-sh="cancel">Keep</button><button class="btn pri dz" type="button" data-f="seldelyes">Delete '+n+'</button></div>',{label:'Delete'});return}
    if(f==='seldelyes'){var ids=Object.keys(SEL||{});b.disabled=true;api('/api/control/shares/delete-many',{ids:ids}).then(function(j){closeOv();if(j&&j.ok){drop(j.deleted||[]);selStop();snack('Deleted '+(j.deleted||[]).length)}else snack('Not deleted: '+((j&&j.error)||'error'))});return}
    if(f==='seldl'){selItems().forEach(function(x,i){setTimeout(function(){act('dl',x)},i*250)});return}
    if(f==='traydone')return trayClose();
    if(f==='traysend'){var ids2=($('ftray')||{})._ids||[];trayClose();sendTo(ids2.map(find));return}
    if(f==='unpane'){CUR=null;LASTH='';draw();return}
    if(f==='open'){open(find(CUR));return}
    if(f==='item'){var r=b.closest('[data-id]');it=r&&find(r.dataset.id);if(it)itemMenu(it,b);return}
    if(f==='addpick'){closeOv();$('fpick').click();return}
    if(f==='addcam'){closeOv();$('fcam').click();return}
    if(f==='addpaste'){closeOv();pasteRead();return}
    if(f==='addsecret'){secretSheet();return}
    if(f==='secrets'){secretSheet('out');return}
    return}
  var pa=ev.target.closest('#fpane [data-act]');if(pa){ev.preventDefault();act(pa.dataset.act,find(CUR));return}
  var r=ev.target.closest('#flist [data-id]');if(!r||ev.target.closest('a,button,select,input,textarea,details>summary'))return;
  if(SWALLOW&&Date.now()-SWALLOW.t<800&&SWALLOW.id===r.dataset.id){SWALLOW=null;ev.preventDefault();return}
  it=find(r.dataset.id);if(!it)return;ev.preventDefault();
  if(SEL){if(it.store)selToggle(it.id);return}
  if(pane()&&!COARSE){var now=Date.now();if(DBL&&DBL.id===it.id&&now-DBL.t<500){DBL=null;open(it);return}DBL={id:it.id,t:now};pick(it.id);return}  /* a second click on the same row opens it: a double-click, even when the row was redrawn between the clicks */
  open(it)});
var DBL=null;
var srBack=null;function unsearch(quiet){SEARCHING=false;$('fbar').classList.remove('srch');if(Q){Q='';$('fq').value='';soon(0)}if(!quiet&&srBack){var f=srBack;srBack=null;BACK.drop(f)}}
$('fq').addEventListener('input',function(){Q=this.value;$('fqx').hidden=!Q;soon()});
$('fq').addEventListener('keydown',function(ev){if(ev.key==='Enter'){ev.preventDefault();soon(0);this.blur()}else if(ev.key==='Escape'&&!wide()){ev.preventDefault();unsearch()}});
document.addEventListener('change',function(ev){var t=ev.target;
  if(t.id==='fproj'){PROJ=t.value;soon(0)}
  else if(t.id==='fpick'||t.id==='fcam'){addFiles(t.files);t.value=''}});
function addMenu(anchor){if(COARSE||!wide()){sheetOpen('<h2>Send to @@HOST@@</h2>'+[['addpick','Upload files','up'],['addcam','Take a photo','camera'],['addpaste','Paste from the clipboard','paste'],['addsecret','Send a secret to a session (Secrets)…','lock']].map(function(a){return '<button class="mi" type="button" data-f="'+a[0]+'">'+ic(a[2])+esc(a[1])+'</button>'}).join(''),{label:'Send to @@HOST@@'});return}
  sheetOpen([['addpick','Upload files','up'],['addpaste','Paste from the clipboard','paste'],['addsecret','Send a secret to a session (Secrets)…','lock']].map(function(a){return '<button class="mi" type="button" data-f="'+a[0]+'">'+ic(a[2])+esc(a[1])+'</button>'}).join(''),{pop:true,anchor:anchor,label:'Send to @@HOST@@'})}
function pasteRead(){if(!(navigator.clipboard&&navigator.clipboard.read)){snack('Press Ctrl+V on this page to paste a file');return}
  navigator.clipboard.read().then(function(items){var ps=[];items.forEach(function(x){var t=x.types.filter(function(t){return /^image\//.test(t)})[0];if(t)ps.push(x.getType(t).then(function(b){return new File([b],'pasted.'+t.split('/')[1],{type:t})}))});
    return Promise.all(ps)}).then(function(fs){if(fs&&fs.length)addFiles(fs);else snack('No picture on the clipboard')}).catch(function(){snack('Press Ctrl+V on this page to paste a file')})}
document.addEventListener('paste',function(ev){if(ev.target.closest&&ev.target.closest('input,textarea'))return;var fs=[];[].forEach.call(ev.clipboardData&&ev.clipboardData.items||[],function(x){if(x.kind==='file'){var f=x.getAsFile();if(f)fs.push(f)}});if(fs.length){ev.preventDefault();addFiles(fs)}});
var DRAG=0;
document.addEventListener('dragenter',function(ev){if(!ev.dataTransfer||[].indexOf.call(ev.dataTransfer.types||[],'Files')<0)return;DRAG++;$('fdrop').hidden=false});
document.addEventListener('dragleave',function(){DRAG=Math.max(0,DRAG-1);if(!DRAG)$('fdrop').hidden=true});
document.addEventListener('dragover',function(ev){if(ev.dataTransfer&&[].indexOf.call(ev.dataTransfer.types||[],'Files')>=0)ev.preventDefault()});
document.addEventListener('drop',function(ev){DRAG=0;$('fdrop').hidden=true;if(!ev.dataTransfer||!ev.dataTransfer.files||!ev.dataTransfer.files.length)return;ev.preventDefault();addFiles(ev.dataTransfer.files)});
/* a long press on a kept item starts selecting with it */
document.addEventListener('pointerdown',function(ev){var r=ev.target.closest&&ev.target.closest('#flist [data-sid]');if(!r||ev.button>0||ev.target.closest('button,select,input,textarea'))return;
  var id=r.dataset.sid;if(LP)clearTimeout(LP.t);LP={id:id,x:ev.clientX,y:ev.clientY,t:setTimeout(function(){if(!LP)return;LP.fired=true;SWALLOW={t:Date.now(),id:id};if(SEL)selToggle(id);else selStart(id);try{if(navigator.vibrate)navigator.vibrate(15)}catch(e){}},500)}},true);
document.addEventListener('pointermove',function(ev){if(LP&&!LP.fired&&Math.hypot(ev.clientX-LP.x,ev.clientY-LP.y)>10){clearTimeout(LP.t);LP=null}},true);
['pointerup','pointercancel'].forEach(function(t){document.addEventListener(t,function(){if(LP){clearTimeout(LP.t);if(LP.fired)SWALLOW={t:Date.now(),id:LP.id};LP=null}},true)});
document.addEventListener('contextmenu',function(ev){var r=ev.target.closest&&ev.target.closest('#flist [data-id]');if(!r)return;if(COARSE||SEL||SWALLOW){ev.preventDefault();return}
  var it=find(r.dataset.id);if(it&&!(it.kind==='file'&&!it.store&&!it.available)){ev.preventDefault();if(pane()){CUR=it.id;LASTH='';draw()}itemMenu(it,{getBoundingClientRect:function(){return {right:ev.clientX+200,bottom:ev.clientY,top:ev.clientY}}})}});
/* keyboard: ↑ ↓ move, Enter or Space open, Delete asks, Ctrl+A selects all, / searches, Esc steps back */
function viewAll(){var o=ordered();return o.pins.concat(o.live)}
document.addEventListener('keydown',function(ev){if(window.fileViewer.isOpen())return;var tg=ev.target,typing=tg.closest&&tg.closest('input,textarea,select');
  if(ev.key==='Escape'){if(OV){ev.preventDefault();closeOv();return}if(SEL){ev.preventDefault();selStop();return}if(SEARCHING){ev.preventDefault();unsearch();return}if(CUR){CUR=null;LASTH='';draw();return}return}
  if(typing||OV)return;
  if(ev.key==='/'){ev.preventDefault();if(wide())$('fq').focus();else document.querySelector('#fsearch').click();return}
  if((ev.ctrlKey||ev.metaKey)&&ev.key.toLowerCase()==='a'){ev.preventDefault();selStart(null);viewAll().forEach(function(i){if(i.store)SEL[i.id]=1});LASTH='';draw();return}
  var L=viewAll(),i=-1;L.forEach(function(x,k){if(x.id===CUR)i=k});
  if(ev.key==='ArrowDown'||ev.key==='ArrowUp'){ev.preventDefault();i=Math.max(0,Math.min(L.length-1,i+(ev.key==='ArrowDown'?1:-1)));if(L[i]){CUR=L[i].id;LASTH='';draw();var r=document.querySelector('#flist [data-id="'+CUR+'"]');if(r){r.focus({preventScroll:true});r.scrollIntoView({block:'nearest'})}}return}
  if((ev.key==='Enter'||ev.key===' ')&&CUR){ev.preventDefault();open(find(CUR));return}
  if((ev.key==='Delete'||ev.key==='Backspace')&&CUR){var it=find(CUR);if(it&&it.store){ev.preventDefault();act('del',it)}}});
/* a thumbnail that cannot be drawn becomes the type's icon */
document.addEventListener('error',function(ev){var im=ev.target;if(!im||im.tagName!=='IMG'||!im.closest('#files'))return;var b=im.parentNode,k=b&&b.dataset&&b.dataset.k;if(b&&k)im.outerHTML=ic(kicon(k))},true);
var top=$('ftop');function lift(){var m=$('fmain'),y=wide()?m.scrollTop:window.scrollY;top.classList.toggle('lift',y>4)}window.addEventListener('scroll',lift,{passive:true});$('fmain').addEventListener('scroll',lift,{passive:true});

/* ---------- start: first paint from the page's own data, then live ---------- */
ingest(BOOT.store);
var U=new URLSearchParams(location.search),got=U.get('received');
if(got!==null){var rids=got.split(',').filter(Boolean),rerr=U.get('rerr')||'';U.delete('received');U.delete('rerr');
  try{history.replaceState(history.state,'',location.pathname+(U.toString()?'?'+U:''))}catch(e){}
  setTimeout(function(){if(rids.length)snack('Received '+rids.length+' item'+(rids.length===1?'':'s')+' from your Share sheet','Send to session…',function(){sendTo(rids.map(find))});else snack('Nothing received'+(rerr?': '+rerr:'.'))},300)}
draw();seen();upRestore();
if(!LAST){reload();feed()}
/* ?q=<name> (an old bridge link that found no exact item) and a #<name> open Files already searching for it */
(function(){var q0=U.get('q')||'';try{if(!q0&&location.hash.length>1)q0=decodeURIComponent(location.hash.slice(1))}catch(e){}q0=q0.slice(0,200);if(!q0)return;
  Q=q0;$('fq').value=Q;SEARCHING=true;$('fbar').classList.add('srch');srBack=function(){srBack=null;unsearch(true)};BACK.push(srBack);soon(0);
  try{history.replaceState(history.state,'',location.pathname)}catch(e){}})();
if(/^[0-9a-f]{12}$/.test(U.get('secret')||''))setTimeout(function(){secretSheet('out')},120);
if(BOOT.gone)setTimeout(function(){snack('That file is no longer in Files.')},300);
if(BOOT.focus){var fi=find(BOOT.focus.id)||BOOT.focus;setTimeout(function(){open(fi)},50)}
setInterval(function(){if(!document.hidden)reload()},20000);setInterval(function(){if(!document.hidden)feed()},30000);
if(!TR.ready)setTimeout(feed,1500);
document.addEventListener('visibilitychange',function(){if(!document.hidden){if(Date.now()-LAST>5000)reload();feed()}else FRESH={}});
/* installable on its own: the Files service worker (scope /files/) and the browser's install prompt, from ⋮ */
(function(){var ev=null;try{if('serviceWorker' in navigator&&location.protocol==='https:')navigator.serviceWorker.register('/files/sw.js',{scope:'/files/'}).catch(function(){})}catch(e){}
  window.filesInstall={can:function(){return !!ev},go:function(){if(ev){ev.prompt();ev.userChoice.then(function(){ev=null}).catch(function(){ev=null})}}};
  window.addEventListener('beforeinstallprompt',function(e){e.preventDefault();ev=e})})();
window.boardFilesPage={state:function(){return {tab:TAB,q:Q,kind:KIND,project:PROJ,pinned:PIN,unseen:UNS,view:VIEW,selected:SEL?Object.keys(SEL):null,cur:CUR,results:RES?{n:RES.items.length,total:RES.total,next:!!RES.next}:null,
  items:items().length,questions:questions().length,store:all().length}},reload:reload,feed:feed,setTab:setTab,find:find};
})();
</script>
</body></html>"""

ICONS = board_icons.elements(board_icons.FILES_PAGE)
_I = lambda n: ('<svg class="i" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
                'stroke-linejoin="round" aria-hidden="true">' + ICONS[n] + "</svg>")
_BAR = board_appbar.bar(
    "Files", back_label="Back to Claude Control", back_data={"f": "leave"}, back_cls="bk", title_id="ftitle",
    version="__APPVER__", version_id="fverbar", version_title="Files version", demo_id="fdemo", bar_id="fbar",
    lead=board_appbar.secondary("back", "Close search", cls="sx", data={"f": "unsearch"}),
    actions='<label class="sbox">__I_search__<input id="fq" type="search" placeholder="Search files" aria-label="Search files" autocomplete="off" enterkeyhint="search" spellcheck="false">'
      '<button class="ib" type="button" data-f="qclear" aria-label="Clear the search" hidden id="fqx">__I_x__</button></label>'
    + board_appbar.secondary("search", "Search", id="fsearch", data={"f": "search"})
    + board_appbar.secondary("grid", "Show as a grid", id="fview", data={"f": "view"})
    + board_appbar.primary("plus", "Upload files", text="Upload", data={"f": "add"})
    + board_appbar.secondary("more", "More options", id="fmore", data={"f": "more"}))
PAGE = board_appbar.page_css(PAGE.replace("__FBAR__", _BAR), board_appbar.page_head("Files", "files"))
PAGE = PAGE.replace("__ICONS__", board_store.script_json(ICONS))
for _n in ("plus", "cc", "back", "search", "x", "grid", "more", "all", "dl", "trash", "up"):
    PAGE = PAGE.replace(f"__I_{_n}__", _I(_n))


# 0.122.0: the page's first bytes are its frame, not an empty shell. These are the tab strip, rail list, filter chips and list rows
# the script draws after it starts, written out server-side in the same markup (the script replaces them in place, so nothing moves).
_TABS = (("claude", "From Claude", "spark"), ("you", "From you", "up"), ("server", "@@SHORT@@", "server"))
_KINDS = ("Pictures", "Video", "Audio", "Docs", "Pages", "Apps", "Other")


def _skeleton(tab):
    """{placeholder: html} for the page's frame, with `tab` selected."""
    sel = lambda t: "true" if t == tab else "false"
    tabs = "".join('<button type="button" role="tab" data-tab="%s" aria-selected="%s">%s</button>' % (k, sel(k), lbl) for k, lbl, _ in _TABS)
    rnav = "".join('<button type="button" role="tab" data-tab="%s" aria-selected="%s">%s<span>%s</span>%s</button>'
                   % (k, sel(k), _I(ic), lbl, '<i class="soonb">soon</i>' if k == "server" else "") for k, lbl, ic in _TABS)
    chip = lambda lbl, on=False, kind=None: ('<button class="chip" type="button" data-f="kind"%s aria-pressed="%s">%s%s</button>'
                                            % (' data-k=""' if kind == "" else "", "true" if on else "false", _I("check"), lbl))
    chips = (chip("All", True, "") + "".join(chip(k) for k in _KINDS) + chip("Pinned") + (chip("Unseen") if tab == "claude" else "")
             + '<select class="chip" id="fproj" aria-label="Project"><option value="">All projects</option></select>')
    rows = "".join('<div class="row sk"><span class="th"></span><span class="nm"><i></i><i></i></span></div>' for _ in range(9))
    return {"__SK_TABS__": tabs, "__SK_RNAV__": rnav, "__SK_CHIPS__": chips, "__SK_CHIPSW__": " hidden" if tab == "server" else "",
            "__SK_STORE__": '<div class="sk"><i></i><i></i></div>',
            "__SK_LIST__": "" if tab == "server" else '<div class="skl" aria-hidden="true"><div class="day sk"><i></i></div>' + rows + "</div>"}
