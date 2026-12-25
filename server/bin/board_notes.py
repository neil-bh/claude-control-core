"""board_notes: a short note of the owner's own on each session (0.33.0, owner only).

the owner (17 Nov): "a way of adding a small note to a terminal session so that I am able to remind myself at a glance
what the session is doing or what my thinking is or what sort of thing I want to do next".

One line of plain text, up to NOTE_MAX characters, per tmux session (the project id, so a note outlives a
restart of the Claude inside it and comes back when the project is opened again). Kept on @@HOST@@, so the phone
and the laptop see the same note. Only the owner's page gets the notes: they are never in /api/state or /events,
which a visitor's page reads.

Shown on: the session's row and card, under its robot (Orbits and Office), focus mode, and the terminal panel's
title bar. Edited from the terminal title bar, the card, the row menu (right-click or long press) and focus mode.

Routes (dispatched by board_control.handle_post, behind its owner gate, same-origin check and audit):
  POST /api/control/notes  {}                               -> {ok, notes: {session: {text, at}}}
  POST /api/control/note   {session, text, base?, force?}   -> {ok, session, note: {text, at} | null}
       empty text clears the note. `base` is the `at` the editor started from: when the note has changed since
       (another device saved first), 409 {changed: true, note} unless `force`.
"""
import json
import os
import re
import tempfile
import threading
import time

import board_util

NOTE_MAX = 280
MAX_NOTES = 400                      # a bound on the file, far above the number of projects
SESSION_RE = board_util.SESSION_RE
# control characters, and the bidi overrides and isolates that could make a note display other than it reads
_BAD = board_util.BAD
_LOCK = threading.Lock()


def path():
    return os.environ.get("BOARD_NOTES_FILE") or os.path.expanduser("~/.local/state/claude-board/notes.json")


def clean(text):
    """One line of plain text: line breaks and tabs become spaces, other control and bidi characters go, runs of
    spaces collapse, and it is cut at NOTE_MAX characters."""
    t = _BAD.sub(lambda m: " " if m.group(0) in "\r\n\t" else "", str(text if text is not None else ""))
    return re.sub(r" {2,}", " ", t).strip()[:NOTE_MAX].rstrip()


def _load():
    try:
        with open(path(), encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        return {}
    out = {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            if SESSION_RE.match(str(k)) and isinstance(v, dict) and isinstance(v.get("text"), str):
                t = clean(v["text"])
                if t:
                    out[k] = {"text": t, "at": int(v.get("at") or 0)}
    return out


def _save(notes):
    p = path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".notes-", dir=os.path.dirname(p))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(notes, f, ensure_ascii=False, indent=1, sort_keys=True)
        os.chmod(tmp, 0o600)
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def all_notes():
    with _LOCK:
        return 200, {"ok": True, "notes": _load(), "max": NOTE_MAX}


def set_note(session, text, base=None, force=False):
    session = str(session or "")
    if not SESSION_RE.match(session):
        return 400, {"ok": False, "error": "no such session"}
    if text is not None and not isinstance(text, str):
        return 400, {"ok": False, "error": "a note is plain text"}
    if isinstance(text, str) and len(text) > NOTE_MAX * 4:
        return 400, {"ok": False, "error": f"a note is at most {NOTE_MAX} characters"}
    t = clean(text)
    with _LOCK:
        notes = _load()
        cur = notes.get(session)
        if base is not None and not force and (cur["at"] if cur else 0) != _int(base):
            return 409, {"ok": False, "changed": True, "note": cur,
                         "error": "the note was changed on another screen since you opened it"}
        if not t:
            notes.pop(session, None)
            note = None
        else:
            if session not in notes and len(notes) >= MAX_NOTES:
                return 409, {"ok": False, "error": f"too many notes ({MAX_NOTES}); clear some first"}
            at = int(time.time())
            if cur and at <= cur["at"]:
                at = cur["at"] + 1   # every save gets a new stamp, so a second editor's `base` always tells
            note = notes[session] = {"text": t, "at": at}
        try:
            _save(notes)
        except OSError as e:
            return 500, {"ok": False, "error": f"could not save the note: {e.strerror or e}"}
    return 200, {"ok": True, "session": session, "note": note}


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return -1


NOTES_JS = r"""<style>
.nt-ovl{position:fixed;inset:0;z-index:var(--z-dialog,99500);display:flex;justify-content:center;align-items:center;padding:16px;background:var(--scrim,rgba(0,0,0,.5));-webkit-backdrop-filter:blur(3px);backdrop-filter:blur(3px);animation:ovlin var(--d2,.2s) ease-out}
.nt-ovl[hidden]{display:none}
.nt-dlg{width:min(520px,100%);display:flex;flex-direction:column;background:var(--panel,#111827);color:var(--fg,#e5ecf5);border:1px solid var(--line2,#2a3550);border-radius:var(--r4,16px);box-shadow:var(--e3,0 20px 50px rgba(0,0,0,.5));overflow:hidden;animation:dlgin var(--d2,.2s) var(--spring,ease)}
.nt-dlg:focus{outline:0}
.nt-dlg .nt-ic{flex:none;display:flex;color:var(--accent,#38bdf8);padding-right:8px}
.nt-bd{padding:12px 18px 8px;font-size:13.5px;color:var(--fg2,#c4cede)}
.nt-bd p{margin:2px 0 8px;color:var(--mut,#8b9bb4);font-size:12.5px}
.nt-ta{display:block;box-sizing:border-box;width:100%;min-height:78px;resize:vertical;padding:10px 12px;border-radius:var(--r3,12px);border:1px solid var(--line2,#2a3550);background:var(--bg2,#0b1220);color:var(--fg,#e5ecf5);font:15px/1.4 var(--ui,system-ui,sans-serif)}
.nt-ta:focus{outline:2px solid var(--accent,#38bdf8);outline-offset:1px;border-color:transparent}
.nt-row{display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin-top:8px}
.nt-chip{min-height:30px;padding:0 11px;border-radius:var(--rf,999px);border:1px solid var(--line2,#2a3550);background:var(--panel2,#0f172a);color:var(--fg2,#c4cede);font:600 12.5px var(--ui,system-ui,sans-serif);cursor:pointer}
.nt-chip:hover{border-color:var(--accent,#38bdf8);color:var(--fg,#e5ecf5)}
.nt-cnt{margin-left:auto;font-size:12px;color:var(--mut,#8b9bb4);font-variant-numeric:tabular-nums}.nt-cnt.full{color:var(--warn,#f59e0b);font-weight:650}
.nt-msg{margin-top:8px;padding:8px 12px;border-radius:var(--r3,12px);background:color-mix(in srgb,var(--warn,#f59e0b) 14%,transparent);color:var(--fg,#e5ecf5);font-size:13px}
.nt-msg[hidden]{display:none}.nt-msg b{color:var(--warn,#f59e0b)}
.nt-ft{display:flex;gap:10px;align-items:center;padding:12px 18px calc(14px + env(safe-area-inset-bottom));border-top:1px solid var(--line,#1f2a3d)}
.nt-ft .nt-sp{flex:1}
.nt-b{min-height:44px;padding:0 18px;border-radius:var(--rf,999px);border:1px solid var(--line2,#2a3550);background:var(--panel2,#0f172a);color:var(--fg,#e5ecf5);font:650 14px var(--ui,system-ui,sans-serif);cursor:pointer;display:inline-flex;align-items:center;justify-content:center;gap:6px}
.nt-b:hover{border-color:var(--accent,#38bdf8)}.nt-b:focus-visible{outline:2px solid var(--accent,#38bdf8);outline-offset:2px}
.nt-b.go{background:var(--accent,#0284c7);border-color:transparent;color:#fff}
.nt-b[disabled]{opacity:.45;cursor:default}.nt-b[hidden]{display:none}
.nt-b.mic{width:44px;padding:0}.nt-b.clr svg{display:none}.nt-b.mic.rec{background:var(--need,#e11d48);border-color:transparent;color:#fff}.nt-b.mic.busy{opacity:.7}
@media (max-width:700px){html.solo .ctl-card .nt-cb{display:none}}
/* the note where sessions are listed */
.srow .un{grid-column:2/4;grid-row:3;min-width:0;font-size:12px;font-style:italic;color:var(--accent,#38bdf8);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.ctl-term-bar .ctl-term-note{color:var(--mut,#8b9bb4)}.ctl-term-bar .ctl-term-note.has{color:var(--accent,#38bdf8)}
.ctl-term-nstrip{flex:none;display:flex;align-items:center;gap:6px;width:100%;min-height:24px;padding:3px 11px;border:0;border-bottom:1px solid color-mix(in srgb,var(--accent,#38bdf8) 35%,transparent);background:color-mix(in srgb,var(--accent,#38bdf8) 14%,var(--panel2,#16213a));color:var(--fg,#e5ecf5);font:500 12.5px/1.3 var(--ui,system-ui,sans-serif);text-align:left;cursor:pointer}
.ctl-term-nstrip[hidden]{display:none}.ctl-term-nstrip i{flex:none;font-style:normal;color:var(--accent,#38bdf8)}
.ctl-term-nstrip span{min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ctl-term.min .ctl-term-nstrip{display:none}
#focus .fx-note{flex:none;display:block;width:100%;box-sizing:border-box;margin:8px 0 0;padding:6px 12px;border:0;border-left:3px solid var(--accent,#38bdf8);border-radius:8px;background:color-mix(in srgb,var(--accent,#38bdf8) 10%,transparent);color:var(--fg,#e5ecf5);font:500 clamp(13px,1.3vw,16px)/1.35 var(--ui,system-ui,sans-serif);text-align:left;cursor:pointer;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#focus .fx-note[hidden]{display:none}
#focus .fx-note.none{border-left-color:transparent;background:none;color:var(--mut,#8b9bb4);padding:2px 12px}
@media (max-width:699px),(pointer:coarse){
 .nt-ovl{align-items:flex-end;padding:0}
 .nt-dlg{width:100%;border-radius:var(--r4,18px) var(--r4,18px) 0 0;border-bottom:0;animation:ntup var(--d2,.22s) var(--spring,ease)}
 .nt-ft{gap:6px;padding-left:14px;padding-right:14px}.nt-b{min-height:50px;font-size:15px;padding:0 8px}.nt-b.go,.nt-b.cancel{flex:1;min-width:0}.nt-b.mic,.nt-b.clr{width:48px;flex:none;padding:0}
 .nt-b.clr .t{display:none}.nt-b.clr svg{display:block}.nt-ft .nt-sp{display:none}.nt-chip{min-height:36px;font-size:13.5px}
 .nt-ta{font-size:16px}
}
@keyframes ntup{from{transform:translateY(30px);opacity:0}}
</style>
<script>
(function(){
'use strict';
var A=window.boardApp;if(!A)return;
var esc=A.esc,N={},sig='',MAX=280,loaded=false;
/* 0.111.0: a note page, not a pencil: Rename (board_names.py) keeps the pencil and the two sat side by side looking the same */
var PEN='<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 4h14v10.5L13.5 20H5z"/><path d="M13.5 20v-5.5H19M8.5 9h7M8.5 12.5h3.5"/></svg>';
var MIC='<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" aria-hidden="true"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21"/></svg>';
function api(p,b){return window.boardApi(p,b,{err:'HTTP '})}
var toast=window.boardSafeToast;
function buzz(p){try{window.boardBuzz&&window.boardBuzz(p)}catch(e){}}
function tmuxOf(s){return typeof s==='string'?s:String(s&&s.tmux||'').split(':')[0]}
function okName(t){return /^[A-Za-z0-9._-]{1,80}$/.test(t||'')}
function nameOf(t){var hit=null;A.state().sessions.forEach(function(s){if(!hit&&tmuxOf(s)===t)hit=s});return hit?(A.nm?A.nm(hit):String(hit.label||hit.project).replace(/^[^ ]+ /,'')):t}
function ago(at){var d=Math.max(0,Math.round(Date.now()/1000-at));return d<60?'just now':A.dur(d)+' ago'}
function text(s){var n=N[tmuxOf(s)];return n?n.text:''}
function changed(){try{A.render()}catch(e){}bars();try{document.dispatchEvent(new CustomEvent('board:notes'))}catch(e){}}
function take(notes){var g=JSON.stringify(notes||{});loaded=true;if(g===sig)return;sig=g;N=notes||{};changed()}
function load(){api('/api/control/notes').then(function(j){if(j.ok)take(j.notes)},function(){})}
/* the phone and the laptop share the notes: look again when the page comes back, and now and then while it is open */
load();setInterval(function(){if(!document.hidden)load()},30000);
document.addEventListener('visibilitychange',function(){if(!document.hidden)load()});

/* ---------- the terminal panel: a pencil in the title bar, and the note itself on a strip under it (the full
   width, so a phone shows it too; the bar has no room left there) ---------- */
function bars(){Array.prototype.forEach.call(document.querySelectorAll('.ctl-term'),function(p){var b=p.querySelector('.ctl-term-note'),bar=p.querySelector('.ctl-term-bar'),t=p.dataset.s;if(!b||!bar||!t)return;var x=text(t);
  if(!b.__on){b.__on=1;b.innerHTML=PEN.replace(/18/g,'14')}
  b.classList.toggle('has',!!x);b.title=x?'Change your note':'Add a note: what this session is for, or what to do next';b.setAttribute('aria-label',x?'Change your note':'Add a note');
  var st=p.querySelector('.ctl-term-nstrip');
  if(!st){st=document.createElement('button');st.type='button';st.className='ctl-term-nstrip';st.dataset.unote=t;st.innerHTML='<i>✎</i><span></span>';bar.insertAdjacentElement('afterend',st)}
  if(st.lastChild.textContent!==x)st.lastChild.textContent=x;st.title=x?'Your note: '+x+' (click to change)':'';
  if(st.hidden!==!x){st.hidden=!x;try{var fr=p.querySelector('iframe');fr&&fr.contentWindow&&fr.contentWindow.dispatchEvent(new Event('resize'))}catch(e){}}})}
var mo=new MutationObserver(function(){bars()});mo.observe(document.body,{childList:true});bars();

/* ---------- the editor: one sheet; Enter saves, Esc cancels ---------- */
var ovl=document.createElement('div');ovl.className='nt-ovl';ovl.id='notesheet';ovl.hidden=true;
ovl.innerHTML='<div class="nt-dlg" tabindex="-1" role="dialog" aria-modal="true" aria-labelledby="nt-h"><div class="pbar"><button class="pb-i" type="button" data-bm-x aria-label="Close"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button><div class="pb-t"><h3 id="nt-h"></h3></div><div class="pb-a"><span class="nt-ic">'+PEN+'</span></div></div>'+
  '<div class="nt-bd"><p class="nt-sub"></p><textarea class="nt-ta" maxlength="'+MAX+'" rows="3" enterkeyhint="done" autocapitalize="sentences" aria-label="Note" placeholder="What it is doing, what you are thinking, what to do next"></textarea>'+
  '<div class="nt-row"><button type="button" class="nt-chip" data-p="Doing: ">Doing</button><button type="button" class="nt-chip" data-p="Next: ">Next</button><button type="button" class="nt-chip" data-p="Waiting for: ">Waiting for</button><button type="button" class="nt-chip" data-p="Idea: ">Idea</button><span class="nt-cnt"></span></div>'+
  '<div class="nt-msg" hidden></div></div>'+
  '<div class="nt-ft"><button type="button" class="nt-b clr" data-n="clear" title="Clear the note" aria-label="Clear the note"><svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h16M9.5 7V4.5h5V7M6.5 7l1 13h9l1-13M10 11v5.5M14 11v5.5"/></svg><span class="t">Clear</span></button><button type="button" class="nt-b mic" data-n="mic" title="Say it" aria-label="Say the note" hidden>'+MIC+'</button><span class="nt-sp"></span><button type="button" class="nt-b cancel" data-n="cancel">Cancel</button><button type="button" class="nt-b go" data-n="save">Save</button></div></div>';
document.body.appendChild(ovl);
var H=ovl.querySelector('#nt-h'),SUB=ovl.querySelector('.nt-sub'),TA=ovl.querySelector('.nt-ta'),CNT=ovl.querySelector('.nt-cnt'),MSG=ovl.querySelector('.nt-msg'),
  SAVE=ovl.querySelector('[data-n=save]'),CLR=ovl.querySelector('[data-n=clear]'),MICB=ovl.querySelector('[data-n=mic]');
var cur=null,busy=false,force=false,micOn='';
function count(){var n=TA.value.length;CNT.textContent=n+' / '+MAX;CNT.classList.toggle('full',n>=MAX)}
function show(){if(!ovl.hidden)return;ovl.hidden=false;try{window.boardModal.open(ovl,{close:close})}catch(e){}}
function hide(){ovl.hidden=true;stopMic();cur=null}
function close(){if(ovl.hidden)return;hide();try{window.boardModal.shut(ovl)}catch(e){}}
function edit(t){t=tmuxOf(t);if(!okName(t))return;var n=N[t];cur={t:t,base:n?n.at:0};busy=false;force=false;
  H.textContent='Note · '+nameOf(t);SUB.textContent=n?'Set '+ago(n.at)+'. Only you see it.':'Only you see this note.';
  TA.value=n?n.text:'';MSG.hidden=true;SAVE.textContent='Save';SAVE.disabled=false;CLR.hidden=!n;
  var c=window.boardControl;MICB.hidden=!(c&&c.listen);micState('');count();show();
  setTimeout(function(){try{TA.focus();TA.setSelectionRange(TA.value.length,TA.value.length)}catch(e){}},60)}
function save(clear){if(!cur||busy)return;var me=cur,tx=clear?'':TA.value;busy=true;SAVE.disabled=true;stopMic();
  api('/api/control/note',{session:me.t,text:tx,base:me.base,force:force}).then(function(j){busy=false;
    if(j.ok){var o={};Object.keys(N).forEach(function(k){o[k]=N[k]});if(j.note)o[me.t]=j.note;else delete o[me.t];take(o);
      if(cur===me)close();buzz(10);toast(j.note?'Note saved':'Note cleared',{kind:'ok',ms:1600});return}
    if(cur!==me){toast('Note not saved: '+(j.error||'refused'),{kind:'err'});return}
    SAVE.disabled=false;
    if(j.changed){force=true;var o2={};Object.keys(N).forEach(function(k){o2[k]=N[k]});if(j.note)o2[me.t]=j.note;else delete o2[me.t];take(o2);
      MSG.innerHTML='<b>Changed on another screen</b> since you opened this: '+(j.note?'“'+esc(j.note.text)+'”':'it was cleared')+'. Save again to replace it with yours.';MSG.hidden=false;
      SAVE.textContent=clear?'Clear anyway':'Save mine';return}
    MSG.textContent='Not saved: '+(j.error||'refused');MSG.hidden=false},
    function(){busy=false;SAVE.disabled=false;if(cur===me){MSG.textContent='Not saved: Claude Control is unreachable. Try again.';MSG.hidden=false}else toast('Note not saved: Claude Control unreachable',{kind:'err'})})}
/* dictation: the words go into the box to check, like the terminal's own mic */
function micState(m){micOn=m;MICB.classList.toggle('rec',m==='rec');MICB.classList.toggle('busy',m==='busy');MICB.title=m==='rec'?'Tap to finish':m==='busy'?'Writing…':'Say it'}
function stopMic(){var c=window.boardControl;if(micOn==='rec'&&c&&c.listen){try{c.listen(null,true)}catch(e){}}micState('')}
function dictate(){var c=window.boardControl;if(!c||!c.listen)return;var me=cur;buzz(micOn==='rec'?[12,40,12]:16);
  c.listen(function(ev,v){if(cur!==me)return;if(ev==='rec')micState('rec');else if(ev==='busy')micState('busy');else if(ev==='idle')micState('');
    else if(ev==='error'){micState('');toast(v,{kind:'err'})}
    else if(ev==='text'){micState('');TA.value=(TA.value&&!/\s$/.test(TA.value)?TA.value+' ':TA.value)+String(v).trim();if(TA.value.length>MAX)TA.value=TA.value.slice(0,MAX);count();TA.focus()}})}
ovl.addEventListener('click',function(ev){var b=ev.target.closest('[data-n],[data-p]');if(!b||b.disabled)return;
  if(b.dataset.p){var p=b.dataset.p,v=TA.value.replace(/^(Doing|Next|Waiting for|Idea): /,'');TA.value=(p+v).slice(0,MAX);count();TA.focus();try{TA.setSelectionRange(TA.value.length,TA.value.length)}catch(e){}return}
  var a=b.dataset.n;if(a==='cancel')close();else if(a==='save')save(false);else if(a==='clear')save(true);else if(a==='mic')dictate()});
TA.addEventListener('input',function(){if(/[\r\n]/.test(TA.value))TA.value=TA.value.replace(/[\r\n]+/g,' ');count()});
document.addEventListener('keydown',function(ev){if(ovl.hidden)return;
  if(ev.key==='Escape'){ev.preventDefault();ev.stopImmediatePropagation();close();return}
  if(ev.key==='Enter'&&!ev.isComposing&&!ev.shiftKey){ev.preventDefault();ev.stopImmediatePropagation();if(document.activeElement&&document.activeElement.dataset&&document.activeElement.dataset.n&&document.activeElement.dataset.n!=='save'){document.activeElement.click();return}save(false);return}
  ev.stopImmediatePropagation()},true);  /* the board's own single-letter keys stay off while the sheet is up */

/* ---------- clicks on a note shown anywhere open it; full cards get a Note button ---------- */
document.addEventListener('click',function(ev){var b=ev.target.closest&&ev.target.closest('[data-unote]');if(!b)return;ev.preventDefault();ev.stopPropagation();edit(b.dataset.unote)},true);
function card(slot){var row=slot&&slot.querySelector('.ctl-row'),t=(slot&&slot.dataset.tmux||'').split(':')[0];if(!row||!okName(t)||row.querySelector('.nt-cb'))return;
  var b=document.createElement('button');b.className='ctl-btn nt-cb';b.type='button';b.title='Your note on this session: what it is for, or what to do next';b.setAttribute('aria-label','Note');b.innerHTML=PEN.replace(/18/g,'14')+'<span class="ctl-lbl">Note</span>';
  b.addEventListener('click',function(){edit(t)});var end=row.querySelector('.es-cb');row.insertBefore(b,end||null)}
function cards(){Array.prototype.forEach.call(document.querySelectorAll('.slot[data-slot=session-actions]'),card)}
document.addEventListener('board:session-card',function(e){setTimeout(function(){card(e.detail&&e.detail.slot)},0)});
function ready(){var c=window.boardControl;if(!c||c.note)return;c.note=edit;setTimeout(cards,0)}
document.addEventListener('board:control-ready',ready);ready();
/* 0.113.0: the pinned session row edits a note inline: it saves through here (same route, same base/409 check as the sheet).
   Resolves {ok} | {changed,note} (another screen saved first: call again with force) | {ok:false,error} */
function put(t,tx,frc){t=tmuxOf(t);if(!okName(t))return Promise.resolve({ok:false,error:'no such session'});var n=N[t],base=n?n.at:0;
  return api('/api/control/note',{session:t,text:String(tx==null?'':tx).replace(/[\r\n]+/g,' ').slice(0,MAX),base:frc&&frc.base!=null?frc.base:base,force:!!(frc&&frc.force)}).then(function(j){
    var o={};Object.keys(N).forEach(function(k){o[k]=N[k]});
    if(j.ok){if(j.note)o[t]=j.note;else delete o[t];take(o);buzz(10)}
    else if(j.changed){if(j.note)o[t]=j.note;else delete o[t];take(o)}
    return j},function(){return {ok:false,error:'Claude Control is unreachable. Try again.'}})}
window.boardNotes={put:put,max:MAX,text:text,edit:edit,close:close,isOpen:function(){return !ovl.hidden},reload:load,all:function(){return N},loaded:function(){return loaded}};
try{A.render()}catch(e){}
})();
</script>
"""
