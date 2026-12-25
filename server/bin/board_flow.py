"""board_flow: CC Conversation Flow (17 Nov 2026) — the hands-free conversation loop, and its device tests.

The loop (FLOW_JS, appended to the owner's controls; phase 1, browser only, half-duplex):
  listening -> the owner talks -> 1.2 s of silence (3 s if he trailed off on "and…", "um…") -> "heard" tick ->
  2.5 s grace (more speech appends, "scratch that" drops, "send it" sends now) -> sent to the session with a
  request for a short spoken part first -> quiet while Claude works (a short board-voice line at 20 s, 1 min,
  2 min, then every 5 min) -> "done" chime -> the spoken part is read -> the mic reopens for 8 s (20 s after a
  question), then lapses until a tap or the space bar. Risky words (push, delete, deploy…) and very short
  prompts are read back first. The mic is not listened to while the board speaks (tap to interrupt).
  Design and research: project-improver/reports/CC Conversation Flow design.md.

Device tests (phase 0):

Two questions decide how hands-free Conversation Flow can be, and only the owner's own phone and laptop can answer
them (design: project-improver/reports/CC Conversation Flow design.md, risks 1 and 2):

  1. Echo: while the board speaks through the phone or laptop speaker, does the microphone (with the browser's
     echo cancellation on) still hear it? Played two ways, through WebAudio (how read-aloud plays today) and an
     <audio> element; each recording is transcribed, and the share of the spoken words that come back is the leak.
  2. Locked screen: with the screen locked, does the page keep the microphone, keep running, keep reaching the
     server? It records throughout, pings every 5 s and logs every track/visibility event; the markers the owner says
     while locked are looked for in the transcript afterwards.

Routes (owner only, like every control):
  GET  /flow-test                                  the test page
  POST /api/control/flow-sample                    -> {ok, id, parts}   the sample reply, ready for /tts
  POST /api/control/flow-ping   {run, n, vis}      -> {ok}              a heartbeat while locked
  POST /api/control/flow-result {run, kind, ...}   -> {ok, file}        saved under ~/.local/state/claude-board/flow-tests/
"""
import json
import os
import re
import threading
import time

SAMPLE = ("Here is a test of Claude Control's own voice. If you can hear this through the speaker, the microphone should not. "
          "The tests passed, the release is out, and nothing else needs your attention right now. "
          "Version two point nine shipped this morning, and the garden robots are all asleep.")
DIR = os.path.expanduser("~/.local/state/claude-board/flow-tests")
_PINGS = {}  # run -> [(server time, n, visibility)]
_lock = threading.Lock()


def sample():
    import board_speech
    ps = board_speech.parts(SAMPLE)
    i = "flowtest" + str(len(SAMPLE))
    with board_speech._lock:
        board_speech._CACHE[i] = ps
    return 200, {"ok": True, "id": i, "parts": len(ps), "text": SAMPLE}


def ping(body):
    run = str(body.get("run") or "")[:40]
    if not re.match(r"^[A-Za-z0-9-]{4,40}$", run):
        return 400, {"ok": False, "error": "bad run"}
    with _lock:
        _PINGS.setdefault(run, []).append((round(time.time(), 2), int(body.get("n") or 0), str(body.get("vis") or "")[:12]))
        while len(_PINGS) > 20:
            _PINGS.pop(next(iter(_PINGS)))
    return 200, {"ok": True}


def result(body):
    run = str(body.get("run") or "")[:40]
    if not re.match(r"^[A-Za-z0-9-]{4,40}$", run):
        return 400, {"ok": False, "error": "bad run"}
    with _lock:
        body["server_pings"] = _PINGS.get(run, [])
    os.makedirs(DIR, exist_ok=True)
    fp = os.path.join(DIR, time.strftime("%Y%m%d-%H%M%S") + "-" + re.sub(r"[^a-z]", "", str(body.get("kind") or "x"))[:10] + ".json")
    with open(fp, "w") as f:
        json.dump(body, f, indent=1)
    if fp.endswith("-live.json"):  # one per reply read aloud (0.58.4): keep the newest 30
        old = sorted(x for x in os.listdir(DIR) if x.endswith("-live.json"))[:-30]
        for x in old:
            try:
                os.remove(os.path.join(DIR, x))
            except OSError:
                pass
    return 200, {"ok": True, "file": os.path.basename(fp)}


def handle_post(path, body):
    if path == "/api/control/flow-sample":
        return sample()
    if path == "/api/control/flow-ping":
        return ping(body)
    return result(body)


PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Conversation Flow · device test</title>
<style>
:root{--bg:#f6f7f9;--fg:#1d2330;--fg2:#5b6475;--card:#fff;--line:#dfe3ea;--acc:#2f6fe4;--ok:#1f9d55;--bad:#d64545;--warn:#c98a12}
@media (prefers-color-scheme:dark){:root{--bg:#12151b;--fg:#e8ebf1;--fg2:#9aa3b5;--card:#1b2029;--line:#2c3340;--acc:#5b8dff}}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.45 system-ui,sans-serif}
main{max-width:640px;margin:0 auto;padding:16px}
h1{font-size:20px;margin:4px 0 2px}h2{font-size:16px;margin:0 0 6px}p{margin:6px 0}.mut{color:var(--fg2);font-size:13px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px;margin:14px 0}
button{font:inherit;font-weight:600;border:0;border-radius:10px;padding:12px 16px;background:var(--acc);color:#fff;width:100%;margin-top:8px;cursor:pointer}
button:disabled{opacity:.5}button.sec{background:transparent;color:var(--acc);border:1px solid var(--acc)}
.st{font-weight:600;margin-top:10px;min-height:1.4em}.big{font-size:28px;font-weight:700}
.res{white-space:pre-wrap;font:12.5px/1.4 ui-monospace,monospace;background:var(--bg);border-radius:8px;padding:8px;margin-top:8px;max-height:280px;overflow:auto}
.ok{color:var(--ok)}.bad{color:var(--bad)}.warn{color:var(--warn)}
meter{width:100%;height:14px}ol{padding-left:20px;margin:6px 0}
</style></head><body><main>
<h1>Conversation Flow · device test</h1>
<p class="mut">Two checks for hands-free Conversation Flow. Results stay on @@HOST@@. About 10 minutes.</p>

<div class="card"><h2>1 · Does the microphone hear Claude Control's own voice?</h2>
<ol><li>Speaker volume at a normal listening level, no earbuds.</li><li>Press Start and stay <b>silent</b> while Claude Control speaks twice (about 40 s).</li><li>Then it speaks a third time: say <b>"stop, stop, stop"</b> clearly while it is talking.</li></ol>
<button id="e-go">Start echo test</button>
<meter id="e-lv" min="0" max="1" value="0"></meter><div class="st" id="e-st"></div><div class="res" id="e-res" hidden></div></div>

<div class="card"><h2>2 · Does the microphone keep working with the screen locked?</h2>
<p class="mut">Best run in the installed app.</p>
<ol><li>Press Start, then lock the phone straight away and put it down.</li><li>While it is locked, say <b>"marker one"</b> after about 15 seconds, <b>"marker two"</b> after about a minute, and <b>"marker three"</b> after about three minutes.</li><li>Unlock, come back here and press Finish.</li></ol>
<button id="l-go">Start locked-screen test</button><button id="l-end" class="sec" hidden>Finish</button>
<div class="big" id="l-t"></div><div class="st" id="l-st"></div><div class="res" id="l-res" hidden></div></div>
<p class="mut" id="ua"></p>
</main><script>
(function(){
var $=function(i){return document.getElementById(i)},run=Math.random().toString(36).slice(2,10)+'-'+Date.now().toString(36);
$('ua').textContent=navigator.userAgent;
function api(p,b){return fetch(p,{method:'POST',headers:{'Content-Type':'application/json','X-Board':'1'},body:JSON.stringify(b||{})}).then(function(r){return r.json()})}
function stt(blob){return fetch('/api/control/stt',{method:'POST',headers:{'X-Board':'1','Content-Type':'application/octet-stream'},body:blob}).then(function(r){return r.json()}).then(function(j){return j.text||''},function(){return ''})}
function words(t){return (t.toLowerCase().match(/[a-z']{4,}/g)||[])}
function leak(heard,said){var w=words(said),h=words(heard),hs={};h.forEach(function(x){hs[x]=1});var n=0,u={};w.forEach(function(x){if(!u[x]){u[x]=1;if(hs[x])n++}});return Math.round(100*n/Object.keys(u).length)}
function sleep(ms){return new Promise(function(r){setTimeout(r,ms)})}
var C=window.AudioContext||window.webkitAudioContext,ctx=null;
function mic(){return navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true}})}
function meterOf(stream,el){var an=ctx.createAnalyser();an.fftSize=1024;ctx.createMediaStreamSource(stream).connect(an);var buf=new Float32Array(1024),peak=0,sum=0,n=0;
  var o={level:function(){an.getFloatTimeDomainData(buf);var s=0;for(var i=0;i<buf.length;i++)s+=buf[i]*buf[i];var r=Math.sqrt(s/buf.length);if(el)el.value=Math.min(1,r*8);return r},
    reset:function(){peak=0;sum=0;n=0},tick:function(){var r=o.level();peak=Math.max(peak,r);sum+=r;n++},stats:function(){return {peak:+peak.toFixed(4),mean:+(n?sum/n:0).toFixed(4)}}};return o}
function recorder(stream){var mr=new MediaRecorder(stream),ch=[];mr.ondataavailable=function(e){if(e.data&&e.data.size)ch.push(e.data)};
  return {start:function(){ch=[];mr.start(1000)},stop:function(){return new Promise(function(ok){mr.onstop=function(){ok(new Blob(ch,{type:mr.mimeType}))};mr.stop()})}}}

/* ---------- 1. echo ---------- */
$('e-go').onclick=function(){var b=this;b.disabled=true;echo().catch(function(e){$('e-st').innerHTML='<span class="bad">Stopped: '+(e&&e.message||e)+'</span>'}).then(function(){b.disabled=false})};
async function echo(){
  var st=$('e-st'),out={run:run,kind:'echo',ua:navigator.userAgent,started:new Date().toISOString()};
  ctx=ctx||new C();await ctx.resume();
  st.textContent='Asking for the microphone…';var stream=await mic(),tr=stream.getAudioTracks()[0];
  out.settings=tr.getSettings?tr.getSettings():{};out.supported=navigator.mediaDevices.getSupportedConstraints();out.label=tr.label;
  var m=meterOf(stream,$('e-lv')),iv=setInterval(m.tick,50);
  st.textContent='Preparing the voice…';var sm=await api('/api/control/flow-sample',{});out.sample=sm.text;
  var bufs=[],raws=[];for(var i=0;i<sm.parts;i++){var r=await fetch('/api/control/tts/'+sm.id+'/'+i+'?voice=bf_emma');var a=await r.arrayBuffer();raws.push(a.slice(0));bufs.push(await ctx.decodeAudioData(a))}
  st.textContent='Quiet please: measuring the room (3 s)…';m.reset();await sleep(3000);out.room=m.stats();
  async function playWeb(){var t=ctx.currentTime+0.1;var last;bufs.forEach(function(bf){var s=ctx.createBufferSource();s.buffer=bf;s.connect(ctx.destination);s.start(t);t+=bf.duration+0.15;last=s});
    await new Promise(function(ok){last.onended=ok})}
  async function playEl(){for(var i=0;i<raws.length;i++){var u=URL.createObjectURL(new Blob([raws[i]],{type:'audio/ogg'})),a=new Audio(u);await new Promise(function(ok){a.onended=ok;a.onerror=ok;a.play().catch(ok)});URL.revokeObjectURL(u)}}
  var rounds=[['webaudio','Speaking through WebAudio (how read-aloud plays today). Stay silent…',playWeb],['element','Speaking through an audio element. Stay silent…',playEl],['bargein','Now say "stop, stop, stop" while it talks…',playWeb]];
  out.rounds={};
  for(var k=0;k<rounds.length;k++){var R=rounds[k];st.textContent=R[1];var rec=recorder(stream);m.reset();rec.start();var t0=performance.now();await R[2]();await sleep(600);var blob=await rec.stop();
    var res={secs:+((performance.now()-t0)/1000).toFixed(1),level:m.stats()};st.textContent='Transcribing what the microphone heard…';res.heard=await stt(blob);res.leak_pct=leak(res.heard,sm.text);
    res.said_stop=/\bstop\b/i.test(res.heard);out.rounds[R[0]]=res}
  clearInterval(iv);stream.getTracks().forEach(function(t){t.stop()});
  var w=out.rounds.webaudio,e=out.rounds.element,bi=out.rounds.bargein;
  function v(p){return p<=10?'<span class="ok">clean ('+p+'% of its words heard)</span>':p<=35?'<span class="warn">partial leak ('+p+'%)</span>':'<span class="bad">leaks ('+p+'% of its words heard)</span>'}
  st.innerHTML='Done. WebAudio: '+v(w.leak_pct)+' · audio element: '+v(e.leak_pct)+' · your "stop" '+(bi.said_stop?'<span class="ok">was heard</span>':'<span class="bad">was not heard</span>');
  var sv=await api('/api/control/flow-result',out);$('e-res').hidden=false;$('e-res').textContent=(sv.ok?'Saved on @@HOST@@ as '+sv.file+'\n\n':'Not saved: '+(sv.error||'')+'\n\n')+JSON.stringify({settings:out.settings,room:out.room,rounds:out.rounds},null,1)}

/* ---------- 2. locked screen ---------- */
var L=null;
$('l-go').onclick=function(){lockStart().catch(function(e){$('l-st').innerHTML='<span class="bad">Stopped: '+(e&&e.message||e)+'</span>'})};
$('l-end').onclick=function(){lockEnd()};
async function lockStart(){
  ctx=ctx||new C();await ctx.resume();var stream=await mic(),tr=stream.getAudioTracks()[0],t0=Date.now();
  L={run:run,kind:'locked',ua:navigator.userAgent,started:new Date().toISOString(),standalone:matchMedia('(display-mode: standalone)').matches,settings:tr.getSettings?tr.getSettings():{},events:[],levels:[],pings_ok:0,pings_fail:0,stream:stream,t0:t0};
  function ev(x){L.events.push([+((Date.now()-t0)/1000).toFixed(1),x])}
  ['mute','unmute','ended'].forEach(function(n){tr.addEventListener(n,function(){ev('track '+n)})});
  document.addEventListener('visibilitychange',function(){ev('page '+document.visibilityState)});
  ctx.onstatechange=function(){ev('audio '+ctx.state)};
  var m=meterOf(stream,null);L.rec=recorder(stream);L.rec.start();ev('recording');
  var last=Date.now();L.iv=setInterval(function(){var now=Date.now(),r=m.level();L.levels.push([+((now-t0)/1000).toFixed(1),+r.toFixed(4)]);if(L.levels.length>300)L.levels.splice(0,L.levels.length-300);
    if(now-last>3000)ev('timers paused '+((now-last)/1000).toFixed(0)+' s');last=now;$('l-t').textContent=Math.round((now-t0)/1000)+' s'},500);
  var n=0;L.pi=setInterval(function(){n++;api('/api/control/flow-ping',{run:run,n:n,vis:document.visibilityState}).then(function(){L.pings_ok++},function(){L.pings_fail++})},5000);
  $('l-go').hidden=true;$('l-end').hidden=false;$('l-st').textContent='Recording. Lock the phone and say the three markers.'}
async function lockEnd(){if(!L)return;clearInterval(L.iv);clearInterval(L.pi);$('l-end').disabled=true;
  var st=$('l-st'),tr=L.stream.getAudioTracks()[0];L.track_end_state=tr.readyState+(tr.muted?' (muted)':'');L.secs=Math.round((Date.now()-L.t0)/1000);
  var blob=await L.rec.stop();L.stream.getTracks().forEach(function(t){t.stop()});L.audio_bytes=blob.size;
  st.textContent='Transcribing '+L.secs+' s of recording (this can take a minute)…';L.heard=await stt(blob);
  L.markers={one:/marker (one|1)\b/i.test(L.heard),two:/marker (two|2|to|too)\b/i.test(L.heard),three:/marker (three|3)\b/i.test(L.heard)};
  var stream=L.stream,rec=L.rec;delete L.stream;delete L.rec;
  var got=Object.keys(L.markers).filter(function(k){return L.markers[k]}).length;
  st.innerHTML=(got===3?'<span class="ok">All three markers were heard</span>':got?'<span class="warn">'+got+' of 3 markers heard</span>':'<span class="bad">No markers heard</span>')+' · '+L.pings_ok+' heartbeats reached @@HOST@@ · '+L.events.length+' events';
  var sv=await api('/api/control/flow-result',L);$('l-res').hidden=false;$('l-res').textContent=(sv.ok?'Saved on @@HOST@@ as '+sv.file+'\n\n':'Not saved: '+(sv.error||'')+'\n\n')+JSON.stringify({markers:L.markers,heard:L.heard,events:L.events,track:L.track_end_state},null,1);
  $('l-end').hidden=true;$('l-end').disabled=false;$('l-go').hidden=false;L=null}
})();
</script></body></html>"""


FLOW_JS = r"""<style>
#cflow{position:fixed;left:50%;bottom:calc(14px + env(safe-area-inset-bottom));transform:translateX(-50%);z-index:99400;display:flex;align-items:center;gap:10px;
  width:min(560px,calc(100vw - 24px));padding:10px 10px 10px 14px;border-radius:999px;background:var(--panel,#111827);color:var(--fg,#e5ecf5);
  border:1px solid var(--line2,#2a3550);box-shadow:0 10px 30px rgba(0,0,0,.35);font:500 14px var(--ui,system-ui,sans-serif);cursor:pointer;user-select:none}
#cflow[hidden]{display:none}
#cflow .cf-dot{flex:none;width:34px;height:34px;border-radius:50%;display:flex;align-items:center;justify-content:center;background:var(--bg2,#0b1220);color:var(--mut,#8b9bb4);transition:background .2s,color .2s}
#cflow .cf-dot i{display:block;width:12px;height:12px;border-radius:50%;background:currentColor;transform:scale(var(--lv,1));transition:transform .08s}
#cflow[data-st=listening] .cf-dot,#cflow[data-st=capturing] .cf-dot{background:color-mix(in srgb,var(--work,#22c55e) 22%,transparent);color:var(--work,#22c55e)}
#cflow[data-st=grace] .cf-dot,#cflow[data-st=confirm] .cf-dot{background:color-mix(in srgb,var(--warn,#f59e0b) 22%,transparent);color:var(--warn,#f59e0b)}
#cflow[data-st=working] .cf-dot{color:var(--accent,#38bdf8)}#cflow[data-st=working] .cf-dot i{animation:cfp 1.4s ease-in-out infinite}
#cflow[data-st=speaking] .cf-dot{background:color-mix(in srgb,var(--accent,#38bdf8) 22%,transparent);color:var(--accent,#38bdf8)}
@keyframes cfp{50%{transform:scale(.55);opacity:.6}}
#cflow .cf-t{flex:1;min-width:0;display:flex;flex-direction:column;line-height:1.25}
#cflow .cf-t b{font-weight:650;font-size:13px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#cflow .cf-t span{font-size:13px;color:var(--fg2,#c4cede);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#cflow .cf-x{flex:none;width:36px;height:36px;border-radius:50%;border:1px solid var(--line,#1f2a3d);background:transparent;color:var(--fg2,#c4cede);cursor:pointer;display:flex;align-items:center;justify-content:center}
#cflow .cf-car{flex:none;width:36px;height:36px;border-radius:50%;border:1px solid var(--line,#1f2a3d);background:transparent;color:var(--fg2,#c4cede);cursor:pointer;display:flex;align-items:center;justify-content:center}
#cflow .cf-car.on{border-color:var(--work,#22c55e);color:var(--work,#22c55e);background:color-mix(in srgb,var(--work,#22c55e) 18%,transparent)}
#cflow .cf-x:hover{border-color:var(--need,#f43f5e);color:var(--need,#f43f5e)}
#cflow .cf-bar{position:absolute;left:18px;right:58px;bottom:5px;height:2px;border-radius:2px;background:var(--warn,#f59e0b);transform-origin:left;transform:scaleX(0)}
html.ctl-has-term #cflow{bottom:auto;top:calc(58px + env(safe-area-inset-top))}  /* clear of the message box and key row */
</style>
<script>
(function(){
  /* CC Conversation Flow: see board_flow.py's docstring for the loop. Everything here is the owner's only. */
  var SUFFIX=' [Spoken via Conversation Flow: begin your final message with one to three plain spoken sentences, answer first, any question last and alone, no code, paths or lists; then a line containing only ---, then your normal reply. Say plainly if something failed.]';
  var RISK=/\b(delete|deleting|remove|removing|rm|wipe|drop|reset|force|push|pushing|publish|publishing|deploy|deploying|release|merge|rebase|revert|overwrite|destroy|kill|uninstall|purge)\b/i;
  var TRAIL=/\b(um+|uh+|er+m?|and|but|so|or|because|also|then|the|a|an|to|of|with|for|like|if|which|that)[.,!?\s]*$/i;
  var STOPW=/^((stop|stop it|stop talking|ok|okay|alright|quiet|be quiet|shush|enough|thanks|thank you|please|that's enough|got it|right|now|no|not now|skip|skip it|skip that|later|that's fine|fine)\b ?)+$/;
  var F={s:null,st:'off',text:'',busy:0,since:'',sig:'',more:false,ask:false,tmr:{},play:null,lastSpoken:'',gen:0,cseq:0,ctext:''},ctx=null,stream=null,proc=null;
  var el=null,$t,$c,$bar;
  function api(p,b){return window.boardApi(p,b,{plain:1})}
  function pref(k,d){try{var v=localStorage.getItem('board-voice-'+k);return v===null?d:v}catch(x){return d}}
  function clear(k){if(F.tmr[k]){clearTimeout(F.tmr[k]);delete F.tmr[k]}}
  function later(k,ms,fn){clear(k);F.tmr[k]=setTimeout(function(){delete F.tmr[k];fn()},ms)}
  function log(x){try{(window.__flowlog=window.__flowlog||[]).push([Date.now(),x])}catch(e){}}

  /* ---------- sound: earcons made on the spot, no files ---------- */
  function ac(){var C=window.AudioContext||window.webkitAudioContext;if(!ctx&&C)ctx=new C();if(ctx&&ctx.state==='suspended')ctx.resume();return ctx}
  var EAR={open:[[660,.08,0],[880,.11,.07]],heard:[[420,.07,0]],sent:[[700,.06,0],[940,.09,.08]],done:[[523,.1,0],[784,.2,.11]],
    needs:[[600,.09,0],[800,.09,.11],[1000,.15,.22]],closed:[[700,.08,0],[470,.15,.08]]};
  function ear(n){var c=ac();if(!c)return;log('ear '+n);EAR[n].forEach(function(t){var o=c.createOscillator(),g=c.createGain(),at=c.currentTime+0.02+t[2];
    o.type='sine';o.frequency.value=t[0];g.gain.setValueAtTime(0,at);g.gain.linearRampToValueAtTime(0.16,at+0.012);g.gain.exponentialRampToValueAtTime(0.0008,at+t[1]);
    o.connect(g);g.connect(c.destination);o.start(at);o.stop(at+t[1]+0.03)});try{navigator.vibrate&&navigator.vibrate(n==='needs'?[20,60,20]:n==='heard'||n==='sent'?12:0)}catch(x){}}
  function voiceOf(board){return pref('name','af_heart')}  /* one voice for everything (the owner, 18 Nov: "still working" in another voice did not sound consistent) */
  /* play prepared pieces (a reply, or a board-voice line); resolves when the last one ends or it is stopped */
  /* louder (the owner, 18 Nov: "can it be any louder? … in our tests it came out of a different set of speakers"): while the mic
     is open, Android (and Windows) treat the page as a call and play it at call volume; the device tests played with
     the mic closed, at media volume. So, unless "Interrupt by voice" is on, the mic is closed while the board speaks
     and opened again straight after (a tap or the space bar still stops it), and the voice goes through a
     compressor with make-up gain, so it is louder without clipping */
  function playId(id,n,board){var c=ac(),p={dead:false,srcs:[],at:0};stopPlay();F.play=p;p.g=c.createGain();
    var cmp=c.createDynamicsCompressor();try{cmp.threshold.value=-24;cmp.knee.value=12;cmp.ratio.value=6;cmp.attack.value=0.003;cmp.release.value=0.25}catch(x){}
    var mk=c.createGain();mk.gain.value=2.2;p.g.connect(cmp);cmp.connect(mk);mk.connect(c.destination);
    if(!board&&!barge()&&!car()&&stream){micOff();p.reopen=true;log('mic closed while speaking (louder)')}else if(!board&&car())log('mic kept open while speaking (in the car)');var v=voiceOf(board),sp=pref('speed','1');
    return new Promise(function(done){
      function fin(){if(F.play===p)F.play=null;if(p.reopen&&F.s&&!F.play)micOn().catch(function(){});done(!p.dead)}
      p.end=fin;
      function get(i){log('play get '+i+'/'+n+' ctx '+c.state);return fetch('/api/control/tts/'+id+'/'+i+'?voice='+encodeURIComponent(v)+'&speed='+encodeURIComponent(sp)).then(function(r){if(!r.ok)throw new Error('tts '+r.status);return r.arrayBuffer()})
        .then(function(b){log('play got '+i+' '+b.byteLength+' bytes');return new Promise(function(ok,no){c.decodeAudioData(b,ok,function(e){no(new Error('decode: '+(e&&e.message||e)))})})})}
      function pump(i){if(i>=n||p.dead)return Promise.resolve();return get(i).then(function(buf){if(p.dead)return;var s=c.createBufferSource();s.buffer=buf;s.connect(p.g);
        var at=Math.max(c.currentTime+0.05,p.at);s.start(at);log('play start '+i+' '+buf.duration.toFixed(1)+'s ctx '+c.state+' t '+c.currentTime.toFixed(1));p.at=at+buf.duration+0.15;p.srcs.push(s);if(i===n-1)s.onended=fin;return pump(i+1)})}
      pump(0).catch(function(e){log('play failed '+(e&&e.message||e));if(!board)toast('Could not play the reply: '+(e&&e.message||e));var last=p.srcs[p.srcs.length-1];if(last&&c.currentTime<p.at-0.15)last.onended=fin;else fin()})})}
  function stopPlay(){var p=F.play;if(!p)return;F.play=null;p.dead=true;p.srcs.forEach(function(x){try{x.onended=null;x.stop()}catch(e){}});if(p.end)p.end()}
  function duck(v){var p=F.play;if(p&&p.g&&ctx)try{p.g.gain.setTargetAtTime(v,ctx.currentTime,0.03)}catch(x){}}
  /* voice barge-in while a reply is read: on by default, since echo was proven clean on both of the owner's devices (17 Nov: Android Chrome
     on the phone speaker, Edge on the laptop speakers, 0% of the board's words heard); board-voice-flow-barge off turns it off */
  function barge(){return pref('flow-barge','off')==='on'}  /* off by default since 0.58.5: louder wins */
  /* In the car (0.58.7, the owner 18 Nov): a car on Bluetooth plays only the call route, so a reply read with the mic closed
     (media route) never reaches its speakers. On keeps the mic open while replies are read; barge-in still follows its own pref */
  function car(){return pref('flow-car','off')==='on'}
  function setCar(on){try{localStorage.setItem('board-voice-flow-car',on?'on':'off')}catch(x){}carUi();log('in the car '+(on?'on':'off'));
    var p=F.play;if(on&&p&&p.reopen&&F.s){p.reopen=false;micOn().catch(function(){})}}  /* turned on mid-reply: back to the call route now */
  function carUi(){var b=el&&el.querySelector('.cf-car');if(!b)return;var on=car();b.classList.toggle('on',on);b.setAttribute('aria-pressed',on?'true':'false')}
  function say(text){log('say '+text);var g=F.gen;return api('/api/control/say',{text:text}).then(function(j){return j.ok&&g===F.gen?playId(j.id,j.parts,true):false}).catch(function(){return false})}

  /* ---------- the mic: frames in, a level-based voice detector, segments out as 16 kHz WAV ---------- */
  var V={on:false,nf:0.004,speech:false,run:0,lastVoice:0,frames:[],pre:[],t0:0,zeros:0,bargeAt:0},FR=2048;
  var micP=null;
  function micOn(){if(stream){var tr=stream.getAudioTracks()[0];if(tr&&tr.readyState==='live')return Promise.resolve();micOff()}
    if(micP)return micP;var md=navigator.mediaDevices;if(!md||!md.getUserMedia)return Promise.reject(new Error('this browser cannot use the microphone here (it needs Claude Control over HTTPS)'));
    var g=F.gen;micP=(window.boardMic?window.boardMic.open('flow',{onLost:function(){if(stream){micOff();resetV()}}}):md.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true}})).then(function(st){micP=null;
      if(!F.s||g!==F.gen){st.getTracks().forEach(function(t){t.stop()});throw new Error('stale')}  /* turned off (or switched) while the browser was opening the mic */
      stream=st;var c=ac(),src=c.createMediaStreamSource(st);
      proc=c.createScriptProcessor(FR,1,1);var mute=c.createGain();mute.gain.value=0;src.connect(proc);proc.connect(mute);mute.connect(c.destination);proc.onaudioprocess=frame;
      st.getAudioTracks()[0].addEventListener('ended',function(){if(stream!==st)return;micOff();resetV();if(!F.s)return;toast('The microphone was taken away; Conversation Flow paused');
        if(/^(listening|capturing|grace|confirm|hold)$/.test(F.st))lapse()})},function(e){micP=null;throw e});return micP}
  function resetV(){V.speech=false;V.run=0;V.frames=[];V.pre=[];V.bargeAt=0;V.zeros=0}
  function micOff(){if(proc){try{proc.disconnect()}catch(x){}proc.onaudioprocess=null;proc=null}if(stream){stream.getTracks().forEach(function(t){t.stop()});stream=null}}
  function frame(e){var d=e.inputBuffer.getChannelData(0),s=0;for(var i=0;i<d.length;i++)s+=d[i]*d[i];var r=Math.sqrt(s/d.length),now=performance.now();
    if(el)el.style.setProperty('--lv',(1+Math.min(1.2,r*30)).toFixed(2));
    /* a locked phone hands the page exact zeros while the track still says "live" (measured 17 Nov): stop listening rather than hear nothing */
    if(document.hidden&&F.s){if(r===0){if(++V.zeros>=8&&!F.silenced)silenced()}else V.zeros=0}else V.zeros=0;
    var B=!!(F.play&&F.st==='speaking'&&barge());
    if(F.silenced||(!B&&(!V.on||F.play))){V.pre=[];V.speech=false;V.run=0;V.bargeAt=0;return}  /* otherwise half-duplex: never listen to our own voice */
    var copy=new Float32Array(d);var loud=r>(B||V.bargeAt?Math.max(V.nf*4,0.015):Math.max(V.nf*3.2,0.008));
    if(!V.speech){V.pre.push(copy);if(V.pre.length>10)V.pre.shift();   /* ~0.45 s kept from before the first word */
      if(loud){if(++V.run>=3){V.speech=true;V.frames=V.pre.slice();V.pre=[];V.lastVoice=now;V.t0=now;if(B){V.bargeAt=now;duck(0.18);log('barge duck')}else onSpeechStart()}}else{V.run=0;if(!B)V.nf=V.nf*0.95+r*0.05}
      return}
    V.frames.push(copy);if(loud)V.lastVoice=now;
    if(V.bargeAt){  /* talking over the reply: duck at once. Over a second of speech stops it and is heard as a message;
                       a short burst is transcribed while ducked: "mm-hm", "yeah" let it carry on, anything else ("stop", "repeat that") stops it */
      if(now-V.lastVoice>=350){var fr=V.frames;V.bargeAt=0;V.speech=false;V.run=0;V.frames=[];shortBarge(fr);return}
      if(now-V.bargeAt>=1200){V.bargeAt=0;F.barged=true;stopPlay();clear('window');set('capturing','');log('barge stop')}
      return}
    var quiet=now-V.lastVoice,need=F.hold?30000:F.wantShort?700:1200;
    if(quiet>=need||now-V.t0>60000){V.speech=false;V.run=0;var fr=V.frames;V.frames=[];onSpeechEnd(fr,quiet)}}
  function wav(frames,rate){var n=0;frames.forEach(function(f){n+=f.length});var all=new Float32Array(n),o=0;frames.forEach(function(f){all.set(f,o);o+=f.length});
    var ratio=rate/16000,m=Math.floor(n/ratio),pad=4800,b=new DataView(new ArrayBuffer(44+(m+pad)*2));
    function w(o,s){for(var i=0;i<s.length;i++)b.setUint8(o+i,s.charCodeAt(i))}
    w(0,'RIFF');b.setUint32(4,36+(m+pad)*2,true);w(8,'WAVE');w(12,'fmt ');b.setUint32(16,16,true);b.setUint16(20,1,true);b.setUint16(22,1,true);b.setUint32(24,16000,true);b.setUint32(28,32000,true);b.setUint16(32,2,true);b.setUint16(34,16,true);w(36,'data');b.setUint32(40,(m+pad)*2,true);
    for(var i=0;i<m;i++){var x=all[Math.floor(i*ratio)]||0;x=Math.max(-1,Math.min(1,x));b.setInt16(44+i*2,x<0?x*32768:x*32767,true)}  /* then 0.3 s of silence: short words are heard better with it */
    return new Blob([b.buffer],{type:'audio/wav'})}
  function stt(blob){return fetch('/api/control/stt',{method:'POST',headers:{'X-Board':'1','Content-Type':'application/octet-stream'},body:blob}).then(function(r){return r.json()}).then(function(j){return (j.text||'').trim()},function(){return ''})}

  /* ---------- the conversation ---------- */
  function norm(t){return t.toLowerCase().replace(/[^a-z0-9' ]+/g,' ').replace(/\s+/g,' ').trim().replace(/\b(\w+)( \1\b)+/g,'$1')}
  function words(t){return norm(t).split(' ').filter(Boolean).length}
  function set(st,cap){F.st=st;flowEv();log('st '+st+(cap?' · '+cap:''));if(!el)return;el.dataset.st=st;var L={listening:'Listening',capturing:'Hearing you\u2026',grace:'Sending soon \u00b7 tap: now',confirm:'Say \u201csend\u201d \u00b7 tap: send',
      sending:'Sending\u2026',working:'Claude is working',speaking:'Reading \u00b7 tap to stop',lapsed:'Paused \u00b7 tap to talk',hold:'Holding on'};
    $t.textContent=L[st]||st;if(cap!=null)F.cap=cap;$c.textContent=F.cap||('Conversation Flow \u00b7 '+F.s);V.on=st==='listening'||st==='capturing'||st==='grace'||st==='confirm'||st==='hold'}
  var BACK=/^((m+h?m+|m+|hm+|h?mh?m+|oh|ooh|uh|huh|uh huh|ah|aha|wow|yeah|yes|yep|right|ok|okay|sure|go on|carry on|continue|i see|got it|cool|nice|great|good|alright)\b ?)+$/;
  var CMD=/^(repeat that|say that again|repeat|details|more details|tell me more|the details|go on|yes details|hold on|wait|let me think|hang on|status|what'?s it doing|what is it doing|cancel|scratch that|never mind|stop listening|pause flow|stop flow|goodbye)$/;
  function shortBarge(fr){var mine=F.play,g=F.gen;log('barge short');F.busy++;stt(wav(fr,ctx.sampleRate)).then(function(t){if(g!==F.gen)return;F.busy--;var n=norm(t);log('barge heard '+JSON.stringify(t));if(!F.s)return;
      if(F.st==='grace'&&F.text&&!F.busy){grace();return}  /* a message is waiting on this one: it is not a barge any more */
      if(!n||BACK.test(n)){if(F.play===mine&&!V.bargeAt)duck(1);log('barge resume');return}
      if(F.st!=='speaking'&&F.st!=='listening')return;
      stopPlay();clear('window');F.barged='short';log('barge stop');F.ended=performance.now();ear('heard');set('grace','');handle(t,false)})}
  function onSpeechStart(){clear('window');clear('confirm');if(F.st==='grace'||F.st==='confirm'){clear('grace');$bar.style.transition='none';$bar.style.transform='scaleX(0)'}if(F.st==='listening'||F.st==='hold'||F.st==='grace')set('capturing')}
  function onSpeechEnd(frames,quiet){var blob=wav(frames,ctx.sampleRate),confirming=F.st==='confirm';F.busy++;F.ended=performance.now();
    if(!confirming){ear('heard');set('grace')}
    var barged=F.barged;F.barged=false;
    var g=F.gen;stt(blob).then(function(t){if(g!==F.gen)return;F.busy--;log('heard '+JSON.stringify(t));if(!F.s)return;F.barged=barged;handle(t,confirming)})}
  var SENDW=/^(send|send it|send now|now send it|ok send it|okay send it|send it now)$/,CANCELW=/^(cancel|no|scratch that|never mind|stop|don't send|do not send|forget it|forget that)$/;
  function sendSoon(){if(F.busy||V.speech){F.sendNow=true;log('send when heard')}else commit()}
  function handle(t,confirming){var barged=F.barged,sn=F.sendNow,n0=norm(t);F.barged=false;F.sendNow=false;
      /* the screen went off while this was being heard: send nothing. An answer to a read-back counts (cancel drops it), barge words
         are ignored, anything else is added to the held message; unsilence() reads it back */
      if((F.silenced||F.st==='lapsed')&&/^(listening|capturing|grace|confirm|hold|lapsed)$/.test(F.st)){if(confirming){if(CANCELW.test(n0))F.text=''}else if(t&&!barged&&!CMD.test(n0)&&!SENDW.test(n0)&&!CANCELW.test(n0)){F.text=(F.text?F.text+' ':'')+t}
        set('lapsed',F.text||'Screen off: not listening');return}
      if(!/^(grace|capturing|listening|confirm|hold)$/.test(F.st)){log('late, dropped '+JSON.stringify(t));  /* it moved on (sent, reading): never a second send, but say so */
        if(/^(sending|working)$/.test(F.st)&&CANCELW.test(n0)){say('That was already sent.');return}
        if(t&&!BACK.test(n0)&&!STOPW.test(n0)&&!SENDW.test(n0)&&!/^yes send( it)?$/.test(n0)&&/^(sending|working)$/.test(F.st)){toast('Not sent (it came after the send): '+t);say('The last part came after I sent it, so it was not sent.')}return}
      /* words heard before a read-back started that land during it: added, then read back again; never past the read-back */
      if(F.st==='confirm'&&!confirming){if(t&&!barged&&!CMD.test(n0)&&!SENDW.test(n0)&&!STOPW.test(n0)){F.text=(F.text?F.text+' ':'')+t;confirm('I added: '+t+'. Say send, or cancel.')}return}
      if(barged&&!F.text&&(!t||STOPW.test(norm(t))||BACK.test(norm(t))||words(t)<=3&&!CMD.test(norm(t)))){relisten('Stopped');return}  /* a few words over the reply that are no command: just stop */
      if(confirming){if(SENDW.test(n0)||/^yes send( it)?$/.test(n0)){if(F.text!==F.ctext){confirm('It now says: '+F.text.trim()+'. Say send, or cancel.');return}return commit(true)}
        if(CANCELW.test(n0)){drop();return}confirm('Say send to send it, or cancel.');return}
      if(SENDW.test(n0)){if(F.text.trim())sendSoon();else relisten();return}  /* "send it" on its own: a command, never part of the message */
      if(!t){if(!F.text)relisten(F.text);else grace();return}
      var n=norm(t);
      if(/^(cancel|scratch that|never mind|forget it|forget that)$/.test(n)){drop();return}
      if(/^(stop listening|pause flow|stop flow|goodbye|turn off flow|conversation flow off)$/.test(n)){F.text='';ear('closed');off();return}
      if(/^(repeat that|say that again|repeat)$/.test(n)&&!F.text){replay();return}
      if(/^(details|more details|tell me more|the details|go on|yes details)$/.test(n)&&!F.text&&F.more){details();return}
      if(/^(hold on|wait|let me think|hang on)$/.test(n)){F.hold=true;set('hold');later('hold',30000,function(){F.hold=false;if(F.st!=='hold')return;if(F.text)confirm('Still want to send that? Say send, or cancel.');else{ear('closed');lapse()}});return}
      if(/^(status|what'?s it doing|what is it doing)$/.test(n)&&!F.text){status();return}
      var SN=/[,.;:!?]\s*(send it|send now|send)[\s.!]*$/i,now=SN.test(t)&&words(t)>2;
      if(now)t=t.replace(SN,'');
      F.text=(F.text?F.text+' ':'')+t;F.hold=false;clear('hold');F.cap=F.text;$c.textContent=F.text;
      if(now||sn){sendSoon();if(F.sendNow)grace();return}  /* waits for any words still being heard */
      grace()}
  function grace(){if(F.busy){return}if(F.silenced||F.st==='lapsed')return;if(F.sendNow&&!V.speech){F.sendNow=false;return commit()}  /* the grace window runs from the end of speech, so transcription time is inside it */
    var ms=Math.max(900,(TRAIL.test(F.text)?3500:2500)-(performance.now()-(F.ended||0)));set('grace',F.text);
    $bar.style.transition='none';$bar.style.transform='scaleX(1)';void $bar.offsetWidth;$bar.style.transition='transform '+ms+'ms linear';$bar.style.transform='scaleX(0)';
    later('grace',ms,function(){if(F.st==='grace'&&!V.speech&&!F.busy)commit()})}
  function relisten(cap){F.sendNow=false;set('listening',cap==null?'':cap);openWindow()}
  function drop(){clear('grace');clear('confirm');F.text='';F.sendNow=false;ear('closed');relisten('Dropped')}
  /* read back and wait for "send"; unanswered, it pauses with the message held (never sent by a timeout) */
  function confirm(line){clear('grace');clear('confirm');set('confirm',F.text);F.ctext=F.text;var g=F.gen,c=++F.cseq;
    function arm(ms){later('confirm',ms,function(){if(F.st!=='confirm')return;if(V.speech||F.busy||F.play){arm(3000);return}ear('closed');lapse()})}  /* never while it is still reading or hearing */
    say(line).then(function(){if(g===F.gen&&c===F.cseq&&F.st==='confirm')arm(15000)})}
  function commit(confirmed){clear('grace');clear('confirm');F.sendNow=false;var t=F.text.trim();if(!t){relisten();return}
    var short=words(t)<3&&!(F.ask&&!F.qRisk),risky=RISK.exec(t)||(short&&F.ask&&F.qRisk?['that']:null);
    if(!confirmed&&(short||risky)){confirm(risky?'That mentions '+risky[0].toLowerCase()+'. Say send to send it, or cancel.':'Did you mean: '+t+'? Say send, or cancel.');return}
    F.text='';set('sending',t);F.lastSpoken=t;var g=F.gen,s=F.s;
    api('/api/control/speak',{session:s,peek:true}).then(function(j){if(g===F.gen)F.since=j&&j.ok?j.sig:''},function(){if(g===F.gen)F.since=''}).then(function(){
      if(g!==F.gen)return null;return window.boardControl.prompt(s,t+SUFFIX)}).then(function(ok){if(ok===null||g!==F.gen)return;if(!ok){ear('closed');relisten('Not sent: '+t);return}
      ear('sent');working()})}
  function working(){set('working',F.lastSpoken);F.wantShort=false;F.t0=Date.now();progress(0);watch()}
  var STEPS=[20,60,120,300];
  function progress(i){var at=i<STEPS.length?STEPS[i]:STEPS[STEPS.length-1]+300*(i-STEPS.length+1);
    later('prog',at*1000-(Date.now()-F.t0),function(){if(F.st!=='working')return;if(pref('flow-progress','normal')==='quiet')return progress(i+1);
      api('/api/control/speak',{session:F.s,peek:true,text:true}).then(function(j){if(F.st!=='working')return;var m=Math.round((Date.now()-F.t0)/60000),
        line=j&&j.ok&&!j.done&&j.text?j.text.split(/(?<=[.!?])\s/)[0].replace(/[`*_#]/g,'').split(' ').slice(0,9).join(' '):'';
        line=line&&line!==F.lastLine?line:(m?'Still working, '+m+(m===1?' minute':' minutes')+' in.':'Still working.');F.lastLine=line;say(line)}).then(function(){progress(i+1)})})}
  function watch(){var mine=F.s;api('/api/control/speak',{session:mine,peek:true,wait:25,since:F.since}).then(function(j){
      if(F.s!==mine||F.st!=='working')return;if(j.ok&&j.done&&j.sig!==F.since){F.sig=j.sig;F.since=j.sig;return replyDone()}setTimeout(watch,j.ok?50:3000)},function(){if(F.s===mine&&F.st==='working')setTimeout(watch,3000)})}
  function replyDone(){clear('prog');ear('done');set('speaking','');later('read',300,function(){if(F.st==='speaking')read('spoken')})}
  function read(part){set('speaking');var g=F.gen;api('/api/control/speak',{session:F.s,part:part}).then(function(j){if(g!==F.gen||!F.s)return;
      if(!j.ok){F.more=!!j.more;afterRead(false);return}if(part==='spoken'){F.more=!!j.more;F.ask=!!j.ask;F.qRisk=F.ask&&RISK.test(j.preview||'')}F.cap=j.preview||'';$c.textContent=F.cap;
      return playId(j.id,j.parts,false).then(function(full){if(g===F.gen&&F.s&&F.st==='speaking')afterRead(full)})}).catch(function(){if(g===F.gen&&F.s&&F.st==='speaking')afterRead(false)})}
  /* 0.58.4 (the owner, 18 Nov: "I got your response, but I didn't hear you speak"): after each reply is read, the flow's
     own log goes to @@HOST@@ (flow-tests/…-live.json), so a silent read can be diagnosed without his device */
  function report(full){try{var L=(window.__flowlog||[]).slice(-60);api('/api/control/flow-result',{run:'live-'+Date.now().toString(36),kind:'live',full:!!full,
      ctx:ctx?ctx.state:'none',ua:navigator.userAgent,vis:document.visibilityState,log:L}).catch(function(){})}catch(e){}}
  function afterRead(full){report(full);if(!F.s)return;var g=F.gen,p=F.more&&!F.ask?say('Want the details?'):Promise.resolve();p.then(function(){if(g!==F.gen||!F.s||F.st!=='speaking')return;F.wantShort=F.ask;set('listening','');ear('open');openWindow()})}
  function replay(){read('spoken')}
  function details(){F.more=false;read('rest')}
  function status(){var m=F.t0?Math.round((Date.now()-F.t0)/60000):0;var g=F.gen;say(F.st==='working'?'Still working, '+m+' minutes in.':'Ready when you are.').then(function(){if(g===F.gen&&F.s&&F.st!=='working'&&F.st!=='speaking')relisten()})}
  function openWindow(){if(F.st!=='listening')return;later('window',F.ask?20000:8000,function(){if(F.st==='listening'&&!V.speech){ear('closed');lapse()}})}
  function lapse(){clear('window');clear('grace');set('lapsed',F.text||'')}
  function listen(){stopPlay();ac();var g=F.gen;micOn().then(function(){if(!F.s||g!==F.gen)return;F.ask=false;
      if(F.text.trim()){confirm('You have a message waiting: '+F.text.trim()+'. Say send, or cancel.');return}set('listening','');ear('open');openWindow()},
      function(e){if(g!==F.gen||e&&e.message==='stale')return;toast('Conversation Flow needs the microphone: '+(e&&e.message||e));off()})}
  /* a tap: stop reading; send now (waiting for words still being heard); say "send" for a read-back; wake a pause; status while working */
  function tap(){if(!F.s)return;if(F.st==='speaking'){stopPlay();relisten();ear('open');return}
    if(F.st==='grace'||F.st==='capturing'&&F.text){if(F.busy||V.speech){F.sendNow=true;log('send when heard');return}commit();return}
    if(F.st==='confirm'){commit(true);return}if(F.st==='lapsed'){listen();return}if(F.st==='working'){status();return}}

  /* needs-input from any watched session: the needs chime and one line; the approval itself stays on screen (phase 1) */
  var lastState={};
  function onState(S){if(!F.s||!S||!S.sessions)return;S.sessions.forEach(function(x){var t=String(x.tmux||'').split(':')[0];if(!t)return;
      var was=lastState[t];lastState[t]=x.state;if(x.state==='needs-input'&&was&&was!=='needs-input'){ear('needs');if(!V.speech&&!F.busy&&/^(listening|working|lapsed)$/.test(F.st))say((t===F.s?'':(x.label||t)+' ')+'needs you on screen.')}})}

  var wl=null;function wake(){try{if(navigator.wakeLock&&!wl&&!document.hidden)navigator.wakeLock.request('screen').then(function(w){wl=w;w.addEventListener('release',function(){wl=null})},function(){})}catch(x){}}
  function silenced(){F.silenced=true;F.lostSpeech=V.speech&&!V.bargeAt;V.speech=false;V.frames=[];V.bargeAt=0;log('mic silenced');
    if(/^(listening|capturing|grace|hold|confirm)$/.test(F.st)){clear('confirm');clear('window');clear('grace');clear('hold');F.hold=false;set('lapsed',F.text||'Screen off: not listening')}}
  function unsilence(){F.silenced=false;V.zeros=0;if(!F.s||F.st!=='lapsed')return;var lost=F.lostSpeech;F.lostSpeech=false;
    var line=F.text?'The screen went off, so I held your message: '+F.text.trim()+'. Say send, or cancel.':lost?'The screen went off while you were talking, so I missed that. Go ahead.':'The screen went off, so I stopped listening. Go ahead.';
    ac();if(F.text){confirm(line);return}var g=F.gen;say(line).then(function(){if(g!==F.gen||!F.s||F.st!=='lapsed')return;set('listening','');ear('open');openWindow()})}
  document.addEventListener('visibilitychange',function(){if(F.s&&!document.hidden){wake();if(F.silenced)unsilence()}});
  function toast(t){try{window.boardToast?window.boardToast(t):0}catch(x){}}
  function ui(){if(el)return;el=document.createElement('div');el.id='cflow';el.hidden=true;el.setAttribute('role','button');el.tabIndex=0;
    el.innerHTML='<span class="cf-dot"><i></i></span><span class="cf-t"><b></b><span></span></span><button class="cf-car" aria-pressed="false" title="In the car: keeps the mic open so replies play through the car speakers" aria-label="In the car"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 17H3v-5l2-5h14l2 5v5h-2"/><path d="M3 12h18"/><circle cx="7.5" cy="17" r="1.8"/><circle cx="16.5" cy="17" r="1.8"/></svg></button><button class="cf-x" title="Turn Conversation Flow off" aria-label="Turn Conversation Flow off"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M12 3v8"/><path d="M17.66 6.6a8 8 0 1 1-11.32 0"/></svg></button><i class="cf-bar"></i>';
    document.body.appendChild(el);$t=el.querySelector('.cf-t b');$c=el.querySelector('.cf-t span');$bar=el.querySelector('.cf-bar');
    el.addEventListener('click',function(e){if(e.target.closest('.cf-x')){off();return}if(e.target.closest('.cf-car')){setCar(!car());return}tap()});carUi()}
  document.addEventListener('keydown',function(e){if(!F.s||e.code!=='Space'||e.repeat)return;var t=e.target;if(t&&(t.isContentEditable||/^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName)||t.closest&&t.closest('.ctl-term')))return;e.preventDefault();tap()});
  function start(s){if(F.s===s)return;if(F.s)off(true);ui();F.gen++;resetV();F.s=s;F.text='';F.silenced=false;F.barged=false;F.hold=false;F.wantShort=false;F.sendNow=false;F.busy=0;F.qRisk=false;F.since='';F.more=false;F.ask=false;el.hidden=false;
    try{window.boardControl.voxOff(s)}catch(x){}wake();toast('Conversation Flow on for '+s+': talk when you hear the chime');flowEv();listen()}
  function off(quiet){if(!F.s)return;F.gen++;micP=null;Object.keys(F.tmr).forEach(clear);stopPlay();micOff();V.on=false;resetV();F.busy=0;F.hold=false;F.barged=false;F.sendNow=false;F.text='';var s=F.s;F.s=null;F.st='off';if(el)el.hidden=true;
    try{wl&&wl.release()}catch(x){}wl=null;if(!quiet)toast('Conversation Flow off for '+s);flowEv();try{window.boardControl.voxBack(s)}catch(x){}}
  /* the one-tap headset buttons (board_control, 0.58.6) follow this: on, off, or moved to another session */
  function flowEv(){try{document.dispatchEvent(new CustomEvent('board:flow',{detail:{session:F.s}}))}catch(x){}}
  function ready(){if(!window.boardControl)return;window.boardFlow={start:start,off:function(){off()},toggle:function(s){if(F.s===s)off();else start(s)},on:function(s){return F.s===s},
      state:function(){return {session:F.s,state:F.st,text:F.text,barge:barge(),car:car(),silenced:!!F.silenced}},car:function(v){if(v===undefined)return car();setCar(!!v)},tap:tap,repeat:function(){if(F.s&&F.st!=='working')replay()}};
    try{window.boardApp&&window.boardApp.on(onState)}catch(x){}}
  if(window.boardControl)ready();else document.addEventListener('board:control-ready',ready);
})();
</script>
"""
