"""board_names: what Claude Control calls a session (0.99.0, owner only).

the owner (21 Nov 2026): "A rename could be implemented but it should only rename the tmux session, not the Claude project or the
project folder or any references within it. The default name for every session is the name given at creation (the tmux
session name). There shouldn't be any sessions without a name."

So a session's DISPLAY NAME is, in this order:
  1. the owner's rename, kept in the board's own state (session-names.json beside the notes), else
  2. the tmux session name (the name it was created with), else the project id (a session the board only knows from its log).
Claude's own `-n` title (the overlay launcher's LABELS table, e.g. "My Game (kid)") and the tmux window name are NOT
used for the title any more; Details still shows Claude's title as a fact when it differs.

It is a display name only. The tmux session id, the project folder, the handoff target, the memory key and every lookup keep the id:
a rename never touches tmux, the folder or a file. Routes (board_control.handle_post, behind the owner gate, same-origin check and
audit; class sensitive in board_auth.ROUTES):
  POST /api/control/session-names        {}                      -> {ok, names: {id: {name, at}}, max}
  POST /api/control/session-name         {session, name}          -> {ok, session, name: {name, at} | null}   (empty = back to the tmux name)
  POST /api/control/session-names/reset  {}                      -> {ok, cleared: n}                          (every rename removed)
`python3 board_names.py --audit` prints the audit table of docs/session-names.md (read-only: tmux, ~/.claude/sessions, claude-session's LABELS).
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

import board_util

NAME_MAX = 60
MAX_NAMES = 400
SESSION_RE = board_util.SESSION_RE
_BAD = board_util.BAD
_LOCK = threading.Lock()
_CACHE = {"sig": None, "data": {}}


def path():
    return os.environ.get("BOARD_NAMES_FILE") or os.path.expanduser("~/.local/state/claude-board/session-names.json")


def clean(name):
    t = _BAD.sub(lambda m: " " if m.group(0) in "\r\n\t" else "", str(name if name is not None else ""))
    return re.sub(r" {2,}", " ", t).strip()[:NAME_MAX].rstrip()


def _load():
    p = path()
    try:
        st = os.stat(p)
        sig = (st.st_mtime_ns, st.st_size)
    except OSError:
        _CACHE.update(sig=None, data={})
        return {}
    if _CACHE["sig"] == sig:
        return _CACHE["data"]
    out = {}
    try:
        with open(p, encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        raw = {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            if SESSION_RE.match(str(k)) and isinstance(v, dict) and isinstance(v.get("name"), str):
                n = clean(v["name"])
                if n:
                    out[k] = {"name": n, "at": int(v.get("at") or 0)}
    _CACHE.update(sig=sig, data=out)
    return out


def _save(names):
    p = path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".names-", dir=os.path.dirname(p))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(names, f, ensure_ascii=False, indent=1, sort_keys=True)
        os.chmod(tmp, 0o600)
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    _CACHE["sig"] = None


def default_name(tmux, project=""):
    """The name a session is created with: its tmux session name (never empty; falls back to the project id)."""
    return str(tmux or "").split(":")[0] or str(project or "") or "session"


def display(tmux, project=""):
    """(display name, renamed?) for a session."""
    key = default_name(tmux, project)
    hit = _load().get(key)
    return (hit["name"], True) if hit else (key, False)


def all_names():
    with _LOCK:
        return 200, {"ok": True, "names": dict(_load()), "max": NAME_MAX}


def set_name(session, name):
    session = str(session or "")
    if not SESSION_RE.match(session):
        return 400, {"ok": False, "error": "no such session"}
    if name is not None and not isinstance(name, str):
        return 400, {"ok": False, "error": "a name is plain text"}
    if isinstance(name, str) and len(name) > NAME_MAX * 4:
        return 400, {"ok": False, "error": f"a name is at most {NAME_MAX} characters"}
    n = clean(name)
    with _LOCK:
        names = dict(_load())
        if not n or n == session:  # empty, or the same as the tmux name: back to the default
            names.pop(session, None)
            out = None
        else:
            if session not in names and len(names) >= MAX_NAMES:
                return 409, {"ok": False, "error": f"too many renamed sessions ({MAX_NAMES}); reset some first"}
            out = names[session] = {"name": n, "at": int(time.time())}
        try:
            _save(names)
        except OSError as e:
            return 500, {"ok": False, "error": f"could not save the name: {e.strerror or e}"}
    return 200, {"ok": True, "session": session, "name": out}


def reset_all():
    with _LOCK:
        n = len(_load())
        try:
            _save({})
        except OSError as e:
            return 500, {"ok": False, "error": f"could not save: {e.strerror or e}"}
    return 200, {"ok": True, "cleared": n}


# ---------------------------------------------------------------- the audit (docs/session-names.md); read-only

def _run(*a):
    try:
        return subprocess.run(a, capture_output=True, text=True, timeout=10).stdout
    except Exception:
        return ""


def _labels():
    """claude-session's LABELS table, if that script has one, parsed from its text (we never import or edit it).
    The script is BOARD_CLAUDE_SESSION, else the claude-session on PATH; none, or one with no table, is no labels."""
    try:
        with open(os.environ.get("BOARD_CLAUDE_SESSION") or shutil.which("claude-session") or "", encoding="utf-8") as f:
            txt = f.read()
    except OSError:
        return {}
    m = re.search(r"^LABELS\s*=\s*\{(.*?)^\}", txt, re.S | re.M)
    return dict(re.findall(r'"([^"]+)"\s*:\s*"([^"]*)"', m.group(1))) if m else {}


def audit():
    """Rows: every tmux session and every live Claude registry entry, with each name the machine has for it."""
    labels = _labels()
    rows = {}
    for line in _run("tmux", "list-sessions", "-F", "#{session_name}").splitlines():
        if line:
            rows[line] = {"tmux": line, "window": "", "claude": "", "src": "", "label": labels.get(line, "")}
    for line in _run("tmux", "list-windows", "-a", "-F", "#{session_name}\t#{window_name}").splitlines():
        s, _t, w = line.partition("\t")
        if s in rows and not rows[s]["window"]:
            rows[s]["window"] = w
    sdir = os.path.expanduser("~/.claude/sessions")
    try:
        files = sorted(os.listdir(sdir))
    except OSError:
        files = []
    for fn in files:
        if not fn.endswith(".json"):
            continue
        try:
            with open(os.path.join(sdir, fn), encoding="utf-8") as f:
                d = json.load(f)
            os.kill(int(d["pid"]), 0)
        except Exception:
            continue
        t = str(d.get("tmux") or "").split(":")[0]
        if t:
            rows.setdefault(t, {"tmux": t, "window": "", "claude": "", "src": "", "label": labels.get(t, "")})
            rows[t]["claude"], rows[t]["src"] = str(d.get("name") or ""), str(d.get("nameSource") or "")
    own = _load()
    out = []
    for k in sorted(rows):
        r = rows[k]
        r["viewer"] = bool(re.match(r"^webview_.+_\d+$", k))
        r["override"] = own.get(k, {}).get("name", "")
        out.append(r)
    return out


def audit_text():
    lines = ["| tmux session (the default name) | tmux window name | Claude's own title (`-n`) | where the title comes from | issue |", "|---|---|---|---|---|"]
    for r in audit():
        issues = []
        if r["viewer"]:
            issues.append("a browser's viewer session (made by term-attach), not a project: never listed")
        else:
            if not r["window"]:
                issues.append("no window name")
            elif r["window"] != r["tmux"]:
                issues.append("window name differs from the tmux name")
            if r["claude"] and r["claude"] != r["tmux"]:
                issues.append("Claude title differs from the tmux name")
            if r["label"] and r["label"] != r["tmux"]:
                issues.append("LABELS names it \"%s\"" % r["label"])
            if not r["window"] and not r["claude"]:
                issues.append("NO NAME")
        if r["viewer"]:
            src = "term-attach (copies the session's window name)"
        elif r["label"]:
            src = "LABELS table in claude-session (window name and Claude -n)"
        elif r["claude"]:
            src = "Claude -n at launch (nameSource=%s)" % (r["src"] or "?")
        else:
            src = "the folder name (no LABELS entry)"
        lines.append("| %s | %s | %s | %s | %s |" % (r["tmux"], r["window"] or "(none)", r["claude"] or "(no live Claude)", src or "(none)", "; ".join(issues) or "none"))
    return "\n".join(lines)


# ---------------------------------------------------------------- the page side

NAMES_JS = r"""<script>
(function(){
'use strict';
var A=window.boardApp;if(!A)return;
var esc=A.esc,MAX=60;
function api(p,b){return window.boardApi(p,b,{err:'HTTP '})}
var toast=window.boardSafeToast;
function tmuxOf(s){return typeof s==='string'?s:String(s&&s.tmux||s&&s.project||'').split(':')[0]}
function sess(t){var hit=null;A.state().sessions.forEach(function(s){if(!hit&&tmuxOf(s)===t)hit=s});return hit}
function stepErr(j){return j&&j.error==='stepup_required'}
/* the sheet: one field, Save, "Use the tmux name", and a plain line saying what it does NOT rename */
var ovl=document.createElement('div');ovl.className='nt-ovl';ovl.id='namesheet';ovl.hidden=true;
ovl.innerHTML='<div class="nt-dlg" tabindex="-1" role="dialog" aria-modal="true" aria-labelledby="rn-h"><div class="pbar"><button class="pb-i" type="button" data-bm-x aria-label="Close"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button><div class="pb-t"><h3 id="rn-h">Rename</h3></div></div>'+
  '<div class="nt-bd"><p class="rn-sub"></p><input class="nt-ta rn-in" type="text" maxlength="'+MAX+'" enterkeyhint="done" autocomplete="off" spellcheck="false" aria-label="Session name" style="min-height:0;height:44px">'+
  '<div class="nt-row"><span class="nt-cnt rn-cnt"></span></div><div class="nt-msg rn-msg" hidden></div>'+
  '<p class="rn-help">Only the display name changes.</p></div>'+
  '<div class="nt-ft"><button type="button" class="nt-b" data-r="default">Use the tmux name</button><span class="nt-sp"></span><button type="button" class="nt-b cancel" data-r="cancel">Cancel</button><button type="button" class="nt-b go" data-r="save">Save</button></div>'+
  '<div class="nt-ft" style="border-top:0;padding-top:0"><button type="button" class="nt-b" data-r="all" style="min-height:36px;font-size:12.5px;font-weight:600">Reset every session to its tmux name…</button></div></div>';
document.body.appendChild(ovl);
var st=document.createElement('style');st.textContent='.rn-help{font-size:12.5px;color:var(--mut,#8b9bb4);margin:10px 0 2px}.rn-sub{margin:2px 0 8px}.rn-in{width:100%;box-sizing:border-box}.nt-ft .nt-sp{flex:1}';
document.head.appendChild(st);
var SUB=ovl.querySelector('.rn-sub'),IN=ovl.querySelector('.rn-in'),CNT=ovl.querySelector('.rn-cnt'),MSG=ovl.querySelector('.rn-msg'),H=ovl.querySelector('#rn-h'),SAVE=ovl.querySelector('[data-r=save]'),DEF=ovl.querySelector('[data-r=default]');
var cur=null,busy=false;
function count(){CNT.textContent=IN.value.length+' / '+MAX}
function show(){if(!ovl.hidden)return;ovl.hidden=false;try{window.boardModal.open(ovl,{close:close})}catch(e){}}
function hide(){ovl.hidden=true;cur=null}
function close(){if(ovl.hidden)return;hide();try{window.boardModal.shut(ovl)}catch(e){}}
function say(t){MSG.textContent=t||'';MSG.hidden=!t}
function apply(t,name){var s=sess(t);if(s){s.display=name||t;s.renamed=!!name;s.label=String(s.label||'').slice(0,2)+(name||t);try{A.render()}catch(e){}}document.dispatchEvent(new CustomEvent('board:names',{detail:{session:t}}))}
function edit(x){var t=tmuxOf(x);if(!/^[A-Za-z0-9._-]{1,80}$/.test(t))return;var s=sess(t);cur=t;busy=false;
  H.textContent='Rename “'+(s&&s.display||t)+'”';SUB.innerHTML='tmux name: <b>'+esc(t)+'</b>';
  IN.value=s&&s.renamed?s.display:t;DEF.hidden=!(s&&s.renamed);say('');SAVE.disabled=false;count();show();setTimeout(function(){try{IN.focus();IN.select()}catch(e){}},60)}
function save(def){if(!cur||busy)return;var me=cur,v=def?'':IN.value;busy=true;SAVE.disabled=true;say('');
  api('/api/control/session-name',{session:me,name:v}).then(function(j){busy=false;SAVE.disabled=false;
    if(j.ok){apply(me,j.name?j.name.name:'');if(cur===me)close();toast(j.name?'Renamed to “'+j.name.name+'”':'Back to the tmux name',{kind:'ok',ms:1800});return}
    if(stepErr(j)){say('Confirming was cancelled, so the name is unchanged.');return}
    say('Not renamed: '+(j.error||'refused'))},function(){busy=false;SAVE.disabled=false;say('Not renamed: Claude Control is unreachable. Try again.')})}
function resetAll(){var go=function(){api('/api/control/session-names/reset',{}).then(function(j){
    if(j.ok){A.state().sessions.forEach(function(s){apply(tmuxOf(s),'')});close();toast(j.cleared?'Names reset':'Already reset',{kind:'ok',ms:2200})}
    else say(stepErr(j)?'Confirming was cancelled, so nothing changed.':'Not reset: '+(j.error||'refused'))},function(){say('Not reset: Claude Control is unreachable.')})};
  var B=window.boardAuth;if(B&&B.confirm)B.confirm({title:'Reset every name?',danger:true,ok:'Reset all',text:'Every session shows its tmux name again.'}).then(function(y){if(y)go()});else go()}
ovl.addEventListener('click',function(ev){var b=ev.target.closest('[data-r]');if(!b||b.disabled)return;var a=b.dataset.r;if(a==='cancel')close();else if(a==='save')save(false);else if(a==='default')save(true);else if(a==='all')resetAll()});
IN.addEventListener('input',count);
document.addEventListener('keydown',function(ev){if(ovl.hidden)return;if(ev.key==='Escape'){ev.preventDefault();ev.stopImmediatePropagation();close();return}
  if(ev.key==='Enter'&&!ev.isComposing&&document.activeElement===IN){ev.preventDefault();ev.stopImmediatePropagation();save(false);return}ev.stopImmediatePropagation()},true);
window.boardNames={edit:edit,close:close,isOpen:function(){return !ovl.hidden},resetAll:resetAll};
})();
</script>
"""


if __name__ == "__main__":
    if "--audit" in sys.argv:
        print(audit_text())
    else:
        print(__doc__)
