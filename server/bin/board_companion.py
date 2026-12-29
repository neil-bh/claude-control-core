"""board_companion: the board's side of Claude Control for Android (formerly "CC Companion"), the Android app in android-auto/.

Until 0.43.0 (app 0.4.0) it was Claude Control Car Companion (CCCC): the app began as the car alone and is now
the board's general Android companion (usage notification and widgets, Android Auto, more to come). The
folder, the cccc:// setup link and the page's element ids keep the old short name: tooling and installed apps
depend on them.

The app is a companion to this board, not a thing of its own, so the board is where it comes from and what it
is set up against:

  GET /api/control/companion        -> what the app needs to judge whether the two fit together:
                                       {ok, api, board_version, min_app_version, available, latest_version,
                                        latest_code, apk_sha256, apk_size, built, problem}
  GET /api/control/companion/apk    -> the published APK (application/vnd.android.package-archive)

Since 0.58.0 the build is also published to app-releases on GitHub (android-auto/tools/publish --github) and the app
checks there first; /api/control/companion then also carries release {source, version, url, sha256, size, date,
readme} when GitHub has this build or a newer one (board_releases.py), and the sheet's Download goes there.

Both are owner only (board_control.allowed: through tailscale serve, signed in as @@HOST@@'s owner), like every
control. The APK is not in git: android-auto/tools/publish builds it and puts it, with a companion.json holding
its version, size and SHA-256, in ~/.local/share/claude-board/companion/ (BOARD_COMPANION_DIR to test). Only the
one file that companion.json names is ever served, and only if its bytes still match the recorded size and
SHA-256, so a half-copied or swapped file is refused rather than installed on a phone.

PAGE (page_js) is the entry the owner's page gets: a palette command (and, from 0.47.0, the menu's Apps entry) that open
a small sheet (what the app does, the published version, Download, and "Set up the app": a cccc://setup link carrying
this board's address, which the app shows and asks to confirm before it takes it). It is sent only to an Android
phone's browser (wanted), and the page hides it again on a car-sized screen: the companion is offered where it
can be installed and nowhere else. Standard library only.
"""
import hashlib
import json
import os
import re

import board_control
import board_http
import board_store
import board_util

API = 1                    # raised when the app needs something new from the board
MIN_APP_VERSION = "0.2.0"  # the oldest app this board still works with (0.2.0: setup link, companion check)
NAME, SHORT = "Claude Control for Android", "Claude Control for Android"  # 0.62.0: was "Claude Control Companion" / "CC Companion"
# published as ClaudeControlCompanion-<version>.apk; a store published before the rename names CCCC-<version>.apk,
# which is still served (companion.json says which file, and the download is named afresh either way)
APK_PREFIX = "ClaudeControlCompanion"
APK_TYPE = "application/vnd.android.package-archive"
APK_MAX = 200 * 1048576
# always used with fullmatch: "$" would let a trailing newline through, and the version goes into a header
_FILE_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,80}\.apk")
_VER_RE = board_util.VER_RE
_SHA = {}  # (path, mtime_ns, size) -> sha256 hex: the file is hashed once per change, not once per request


def store_dir():
    return os.environ.get("BOARD_COMPANION_DIR") or os.path.expanduser("~/.local/share/claude-board/companion")


def board_version():
    repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
    try:
        with open(os.path.join(repo, "VERSION"), encoding="utf-8") as f:
            v = f.read().strip()
    except OSError:
        v = ""
    return v if _VER_RE.fullmatch(v) else ""


def _sha256(path, st):
    key = (path, st.st_mtime_ns, st.st_size)
    got = _SHA.get(key)  # requests run on threads: never read back from the cache after writing it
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
        with open(os.path.join(d, "companion.json"), encoding="utf-8") as f:
            m = json.load(f)
    except FileNotFoundError:
        return None, None, "No build has been published here yet."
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
    # a regular file sitting in the folder itself: never a link out of it
    if not os.path.isfile(path) or os.path.islink(path) or os.path.dirname(os.path.realpath(path)) != os.path.realpath(d):
        return None, None, "The published build's file is not an ordinary file."
    if st.st_size != m.get("size") or st.st_size > APK_MAX or st.st_size < 4:
        return None, None, "The published build's file is not the size that was recorded."
    try:
        if _sha256(path, st) != sha:
            return None, None, "The published build's file does not match its recorded checksum."
    except OSError:
        return None, None, "The published build's file cannot be read."
    return m, path, ""


def source_version():
    """The version in android-auto/ of this repo (versionName), which may be ahead of what is published (0.62.0: the board says so)."""
    here = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
    try:
        with open(os.path.join(os.environ.get("BOARD_ANDROID_SRC") or here, "android-auto", "app", "build.gradle.kts"), encoding="utf-8") as f:
            m = re.search(r'versionName\s*=\s*"(\d{1,4}(?:\.\d{1,4}){1,3})"', f.read(1 << 20))
    except OSError:
        return None
    return m.group(1) if m else None


def info():
    m, _path, problem = published()
    out = {"ok": True, "name": NAME, "short": SHORT, "api": API, "board_version": board_version(),
           "min_app_version": MIN_APP_VERSION, "available": bool(m), "problem": problem,
           "latest_version": None, "latest_code": None, "apk_sha256": None, "apk_size": None, "built": None,
           "source_version": source_version()}
    if m:
        code = m.get("version_code")
        out.update(latest_version=str(m["version"]), latest_code=code if isinstance(code, int) else None,
                   apk_sha256=str(m["sha256"]).lower(), apk_size=m["size"], built=str(m.get("built", ""))[:40] or None)
    # 0.58.0: app-releases on GitHub, when it has this build or a newer one, is where the sheet sends the download
    # (the app itself checks GitHub first too); the fields above stay @@HOST@@'s, which older apps judge by
    import board_releases
    gh, _why = board_releases.latest(["companion"])["companion"]
    if gh and board_releases.choose(gh, out["latest_version"]) == "github":
        out["release"] = {"source": "app-releases", "version": gh["version"], "url": gh["url"], "sha256": gh["sha256"],
                          "size": gh["size"], "date": gh["date"], "readme": gh["readme"]}
    return out


def wanted(ua):
    """Is this browser somewhere the companion can be installed: an Android phone? Not a desktop, not iOS,
    not a tablet or TV (the app is built and tested for a phone: Android Auto runs from one), not a car's own
    built-in browser."""
    ua = str(ua or "")
    if "Android" not in ua or "Mobile" not in ua:
        return False
    return not re.search(r"Windows|iPhone|iPad|iPod|Automotive|CarBrowser|\bTV\b", ua)


def handle_get(handler, path):
    """Answers /api/control/companion and /api/control/companion/apk. Owner only, checked first, for both."""
    if not board_control.allowed(handler):
        return board_http.json(handler, 403, {"ok": False, "error": "the companion app is for Claude Control's owner, through Tailscale"})
    if path == "/api/control/companion":
        return board_http.json(handler, 200, info())
    if path == "/api/control/companion/apk":
        # Tailscale names the caller by device, not by cookie, so any page the owner has open could ask for this.
        # It could not read the answer, but each ask reads and hashes the file and writes an audit line: only the
        # board's own page (same-origin) or a typed address (none) may. The app's client sends no such header.
        if handler.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
            return board_http.json(handler, 403, {"ok": False, "error": "the download must be started from Claude Control itself"})
        m, fp, problem = published()
        if not m:
            return board_http.json(handler, 404, {"ok": False, "error": problem})
        try:
            with open(fp, "rb") as f:
                data = f.read(APK_MAX + 1)
        except OSError:
            return board_http.json(handler, 404, {"ok": False, "error": "The published build's file cannot be read."})
        # the bytes about to leave are the bytes that were published (the file could change after the check above)
        if hashlib.sha256(data).hexdigest() != str(m["sha256"]).lower():
            return board_http.json(handler, 404, {"ok": False, "error": "The published build's file does not match its recorded checksum."})
        board_control.audit(board_control.caller(handler), "companion-apk", f"{m['version']} {len(data)} bytes")
        return board_http.send(handler, 200, APK_TYPE, data,
                               (("Content-Disposition", f'attachment; filename="{APK_PREFIX}-{m["version"]}.apk"'),))
    return board_http.json(handler, 404, {"ok": False, "error": "unknown companion route"})


def _glyph():
    """The small companion mark (Claude Control's with a phone badge: pwa/companion.svg, made by android-auto/tools/make-icons), inline: no extra request."""
    try:
        with open(os.path.join(os.path.dirname(os.path.realpath(__file__)), "pwa", "companion.svg"), encoding="utf-8") as f:
            svg = f.read().strip()
    except OSError:
        return ""
    return svg if "<script" not in svg.lower() else ""


def page_js(ua):
    """The owner's "Android app" entry, or nothing when this browser is not an Android phone."""
    if not wanted(ua):
        return ""
    return PAGE.replace("__GLYPH__", board_store.script_json(_glyph())).replace("__NAME__", NAME).replace("__SHORT__", SHORT)


# Plain ES5 like the rest of the page. Reads only window.boardApp / boardBack / boardToast, which the page sets.
PAGE = r"""<style>
#cccc .dlg{width:min(520px,100%)}
#cccc .cb{flex:1 1 auto;min-height:0;overflow-y:auto;overscroll-behavior:contain;padding:0 18px 18px}
#cccc .cg{float:right;margin:12px 0 4px 12px}#cccc .cg svg{width:44px;height:44px;display:block}
#cccc p{margin:12px 0 0;font-size:13.5px;line-height:1.45;color:var(--fg2)}
#cccc .ver{margin-top:12px;padding:10px 12px;border:1px solid var(--line2);border-radius:var(--r3);font-size:13px}
#cccc .ver b{font-size:15px}#cccc .ver code{font-size:11px;color:var(--mut);word-break:break-all}
#cccc .ver.bad{border-color:var(--warn)}
#cccc .acts{display:flex;flex-direction:column;gap:8px;margin-top:14px}
#cccc .acts a{display:flex;align-items:center;justify-content:center;min-height:46px;border-radius:var(--r3);border:1px solid var(--line2);color:var(--fg);text-decoration:none;font-weight:600;font-size:14px}
#cccc .acts a.pri{background:var(--brand);border-color:var(--brand);color:#111}
#cccc .acts a[aria-disabled=true]{opacity:.45;pointer-events:none}
#cccc ul.does{margin:8px 0 0;padding-left:20px;font-size:13.5px;line-height:1.45;color:var(--fg2)}#cccc ul.does li{margin-top:4px}
#cccc ol{margin:10px 0 0;padding-left:20px;font-size:13px;line-height:1.5;color:var(--fg2)}
</style><script>
(function(){
var A=window.boardApp;if(!A)return;
var GLYPH=__GLYPH__,GLYPH2=GLYPH.replace(/cccc-m/g,'cccc-m2'),  /* two copies on the page: each needs its own mask id */
    NAME='__NAME__',SHORT='__SHORT__';
var esc=window.boardEsc;  /* the owner's page carries the shared helper (board_api_client.js) */
/* a car-sized screen (the board's own wide-and-short layout) is not where an app is installed */
var CAR=window.matchMedia?matchMedia('(min-width:1500px) and (max-height:800px)'):null;
function fits(){return /Android/.test(navigator.userAgent)&&/Mobile/.test(navigator.userAgent)&&!(CAR&&CAR.matches)}
var box=document.createElement('div');box.className='ovl';box.id='cccc';box.hidden=true;document.body.appendChild(box);
function close(){if(box.hidden)return;box.hidden=true;try{window.boardModal.shut(box)}catch(e){}}
function mb(n){return (n/1048576).toFixed(1)+' MB'}
function draw(j,err){
  var ver;
  if(err)ver='<div class="ver bad">'+esc(err)+'</div>';
  else if(!j)ver='<div class="ver">Checking what is published…</div>';
  else if(j.release)ver='<div class="ver"><b>Version '+esc(j.release.version)+'</b> · '+mb(j.release.size)+(j.release.date?' · '+esc(j.release.date):'')+' · from <a href="'+esc(j.release.readme)+'" target="_blank" rel="noopener">app-releases</a><br><code title="SHA-256 of the file">sha256 '+esc(j.release.sha256)+'</code></div>';
  else if(!j.available)ver='<div class="ver bad">'+esc(j.problem||'No build has been published here yet.')+' On @@HOST@@, run <code>android-auto/tools/publish</code>.</div>';
  else ver='<div class="ver"><b>Version '+esc(j.latest_version)+'</b> · '+mb(j.apk_size)+(j.built?' · built '+esc(j.built):'')+'<br><code title="SHA-256 of the file">sha256 '+esc(j.apk_sha256)+'</code></div>';
  var rel=j&&j.release,can=!!(j&&(j.available||rel)),dv=rel?rel.version:j&&j.latest_version;
  /* the address is this page's own origin: the app shows it and asks before it takes it */
  var setup='cccc://setup?board='+encodeURIComponent(location.origin);
  box.innerHTML='<div class="dlg" role="dialog" aria-label="'+esc(NAME)+'"><div class="pbar"><button class="pb-i" type="button" data-bm-x aria-label="Close"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/><\/svg></button><div class="pb-t"><h3>'+esc(NAME)+'</h3><div class="sub">Usage, widgets and Android Auto</div></div></div><div class="cb"><span class="cg" aria-hidden="true">'+GLYPH2+'</span>'+
    '<p>Claude Control on your Android phone:</p>'+
    '<ul class="does"><li><b>Usage notification and widgets</b>: 5-hour and weekly usage in a notification and widgets.</li>'+
    '<li><b>Android Auto</b>: your sessions on the car screen.</li>'+
    '<li><b>Setup</b>: one tap links it to Claude Control.</li></ul>'+ver+
    '<div class="acts"><a class="pri" id="cccc-dl" href="'+esc(rel?rel.url:'/api/control/companion/apk')+'" download'+(can?'':' aria-disabled="true" tabindex="-1"')+'>Download the app'+(can?' ('+esc(dv)+')':'')+'</a>'+
    (rel&&j.available?'<a id="cccc-server" href="/api/control/companion/apk" download>From @@HOST@@ ('+esc(j.latest_version)+')</a>':'')+
    '<a id="cccc-setup" href="'+esc(setup)+'">Set up the app with Claude Control</a></div>'+
    '<ol><li>Download, open the file and allow the install.</li><li>Tap “Set up the app” and confirm '+esc(location.host)+'.</li><li>For the car: Android Auto developer settings › “Unknown sources”.</li></ol></div></div>'}
function open(){if(!fits())return;
  if(box.hidden){box.hidden=false;try{window.boardModal.open(box,{close:close})}catch(e){}}
  draw(null);
  fetch('/api/control/companion',{cache:'no-store'}).then(function(r){if(!r.ok)throw new Error('Claude Control answered '+r.status+'.');return r.json()})
    .then(function(j){if(!box.hidden)draw(j)}).catch(function(e){if(!box.hidden)draw(null,'Could not ask Claude Control what is published. '+(e&&e.message||''))})}
/* 0.47.0: no header button any more; its entry is in the menu (board_menu.py: Apps › Claude Control for Android) */
function show(){if(!fits())close()}
show();if(CAR){if(CAR.addEventListener)CAR.addEventListener('change',show);else if(CAR.addListener)CAR.addListener(show)}
/* the palette (board_next reads window.boardCommands when it opens) */
(window.boardCommands=window.boardCommands||[]).push(function(){
  return fits()&&!/ClaudeControlAndroid\//.test(navigator.userAgent)?{ic:'companion',d:'M9 2.5h6a2 2 0 0 1 2 2v15a2 2 0 0 1-2 2H9a2 2 0 0 1-2-2v-15a2 2 0 0 1 2-2zM11 18.5h2',t:'Install '+NAME,h:'the Android app (usage notification, widgets, Android Auto): download it, set it up',run:open,w:'cc companion claude control companion cccc car companion android auto car app apk install usage notification widget phone'}:null});
window.boardCompanion={open:open,close:close,fits:fits};
/* the app's "Open Claude Control" and "Get the update" land here */
if(location.hash==='#companion'){try{history.replaceState(history.state,'',location.pathname+location.search)}catch(e){}open()}
})();
</script>"""
