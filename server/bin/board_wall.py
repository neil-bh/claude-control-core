"""board_wall: the Orbits on a wall of its own (/wall) and the Overview's "Pop out" button.

  what     /wall is the Overview's own page (same PAGE, same renderers for Orbits, Office and Tower, same /events stream) with
           the `wall` mode on: every other panel is hidden by CSS, the Orbits panel fills the window, and it is scaled
           from a 1100x620 stage to the window so text reads from across a room on a 4K screen or a 16:9 TV. Nothing is
           forked: the canvases draw exactly as on the Overview, only into a bigger-scaled box. The one change to the shared
           renderers is their pixel-ratio cap (window.__dprCap, default 2), which the wall raises so the scaled stage stays sharp.
  access   READ class, exactly like "/" (board_auth ROUTES). The owner-only layers (terminals, Ask, menu, Files...) are not
           put on this page, the canvases take no pointer events (a click cannot open or act on a session), and no token or
           session id is in the URL (only ?view=orbits|office|tower, plus ?demo=1 and ?theme= like the Overview).
  chrome   a control cluster (view switcher, Fullscreen, Cast help, Back) that fades after 3 s without pointer movement and
           returns on movement, a key or focus. F or a double click toggles fullscreen, Esc leaves it. Casting is the
           browser's own (Edge or Chrome: menu, Cast, the TV): there is no network service in the board for it.
  popout   a compact button on the Orbits, Sessions and Live feed headers (0.92.0; /wall?view=sessions|feed, ?p=<project> for one session's own): window.open(popup 1280x720), a normal tab if that is
           blocked, the toast the terminal uses if both are; in the Windows and Android apps it opens /wall in the same view.
  tests    tools/test-board-wall.js (a real browser).
"""

HEAD_JS = """<script>(function(){var d=document.documentElement,base=window.devicePixelRatio||1,Z=1;d.classList.add('wall');window.__wall=1;window.__dprCap=8;
function calc(){var v=d.getAttribute('data-wm')||new URLSearchParams(location.search).get('view');
  /* 0.102.6: the Sessions and Live feed views are lists, so they scale by AREA (text grows with the window, the list reflows to its shape); the maps keep the 1100x620 stage, scaled to fit */
  if(v==='feed'||v==='sessions')Z=Math.max(.6,Math.min(Math.sqrt(innerWidth*innerHeight/(1100*620)),innerWidth/380,6));
  else Z=Math.max(.5,Math.min(innerWidth/1100,innerHeight/620,6));d.style.setProperty('--wz',Z)}calc();
try{Object.defineProperty(window,'devicePixelRatio',{configurable:true,get:function(){return base*Z}})}catch(e){}
window.addEventListener('resize',calc)})()</script>"""


def page(html_text):
    """The Overview page as /wall: the wall mode on before anything paints."""
    return (html_text.replace('<html lang="en">', '<html lang="en" class="wall">', 1)
            .replace('<meta charset="utf-8">', '<meta charset="utf-8">' + HEAD_JS, 1)
            .replace("<title>Claude Control</title>", "<title>Orbits · Claude Control</title>", 1))


WALL_CSS = r"""
/* 0.82.0 Pop out + /wall (board_wall.py) */
#wallpop{margin-left:0}
.wpop{margin-left:0}
@media (max-width:700px){.wpop{display:none}}
html.wall,html.wall body{height:100%;overflow:hidden!important;margin:0;background:var(--psky,var(--bg))}
html.wall #app{visibility:hidden}
html.wall body>*:not(#app):not(#wallui):not(script):not(style){display:none!important}
html.wall #main[data-tab] .colL{display:contents!important}
html.wall #p-sky{display:block!important;visibility:visible;position:fixed;left:0;top:0;width:100vw;height:100vh;height:100dvh;margin:0;padding:0;border:0;border-radius:0;background:var(--psky,var(--bg));box-shadow:none;overflow:hidden;z-index:1}
html.wall #p-sky .ph{display:none}
/* 0.92.0: the Sessions list and the Live feed on a wall of their own (?view=sessions|feed): the same panel, same renderers, same stream,
   scaled from the 1100x620 stage like the Orbits, read-only (inert), the controls of its header gone, long lists drift slowly */
html.wall #main[data-tab] .colR{display:contents!important}
html.wall[data-wm=sessions] #p-sky,html.wall[data-wm=feed] #p-sky{display:none!important}
html.wall[data-wm=sessions] #p-list,html.wall[data-wm=feed] #p-feed{display:flex!important;visibility:visible;position:fixed;left:0;top:0;width:calc(100vw / var(--wz,1));height:calc(100vh / var(--wz,1));max-height:none!important;box-sizing:border-box;margin:0;padding:18px 26px 14px;border:0;border-radius:0;box-shadow:none;background:var(--psky,var(--bg));transform:scale(var(--wz,1));transform-origin:0 0;overflow:hidden;z-index:1;pointer-events:none}
html.wall[data-wm=sessions] #p-list .ph>:not(h2):not(.hint):not(.wlive),html.wall[data-wm=feed] #p-feed .ph>:not(h2):not(.hint):not(.wlive){display:none!important}
html.wall[data-wm=sessions] #p-list .ph button,html.wall[data-wm=feed] #p-feed .ph button{display:none!important}
html.wall[data-wm=sessions] #p-list .ph h2,html.wall[data-wm=feed] #p-feed .ph h2{font-size:15px}
html.wall[data-wm=sessions] #p-list #listb,html.wall[data-wm=feed] #p-feed #feedb{overflow:hidden!important;flex:1 1 auto;min-height:0}
html.wall[data-wm=feed] #p-feed #feed li{font-size:15px;transition:background 1.6s}
/* 0.101.0: the live edge. Newest first; the newest event is tinted for a few seconds; a small live line (dot, clock, last event) sits in the header */
html.wall .wlive{display:none;margin-left:auto;align-items:center;gap:8px;font:600 13px/1 ui-sans-serif,system-ui,sans-serif;color:var(--mut,#8a93a8);white-space:nowrap}
html.wall[data-wm=sessions] .wlive,html.wall[data-wm=feed] .wlive{display:inline-flex}
.wlive .wd{width:9px;height:9px;border-radius:50%;background:var(--ok,#3ecf8e);box-shadow:0 0 0 0 rgba(62,207,142,.5);animation:wpulse 2s ease-out infinite}
.wlive[data-c=late] .wd{background:var(--warn,#f0b429);animation:none}.wlive[data-c=off] .wd{background:var(--bad,#ef5a5a);animation:none}
.wlive b{color:var(--fg,#eef0f6);font-weight:700}.wlive .num{font-variant-numeric:tabular-nums}
@keyframes wpulse{70%{box-shadow:0 0 0 7px rgba(62,207,142,0)}100%{box-shadow:0 0 0 0 rgba(62,207,142,0)}}
#feed li.wnew{transition:background 1.6s;background:color-mix(in srgb,var(--accent,#6ba4ff) 20%,transparent);border-radius:6px}
html.wall #feed li.wnew{background:color-mix(in srgb,var(--accent,#6ba4ff) 20%,transparent);border-radius:6px}
/* the card's own live line and Back to live button (Overview and a session's page) */
.flive{display:inline-flex;align-items:center;gap:6px;margin-left:auto;color:var(--mut);font-size:11.5px;font-weight:500;min-width:0;overflow:hidden}
.flive .wd{flex:none;width:7px;height:7px;border-radius:50%;background:var(--ok,#3ecf8e);animation:wpulse 2s ease-out infinite}
.flive[data-c=late] .wd{background:var(--warn,#f0b429);animation:none}.flive[data-c=off] .wd{background:var(--bad,#ef5a5a);animation:none}
.flive b{color:var(--fg2,var(--fg));font-weight:600;font-variant-numeric:tabular-nums}
.fback{flex:none;appearance:none;display:inline-flex;align-items:center;justify-content:center;width:28px;height:28px;padding:0;border-radius:50%;border:1px solid var(--line2,var(--line));background:var(--accent,#6ba4ff);color:#fff;cursor:pointer}
.fback[hidden]{display:none}.fback:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
@media (max-width:440px){.flive .fl{display:none}#p-feed #feedhint{display:none}}
html.wall .flive,html.wall .fback{display:none!important}
@media (prefers-reduced-motion:reduce){.flive .wd{animation:none}#feed li.wnew{transition:none}.wlive .wd{animation:none}html.wall[data-wm=feed] #p-feed #feed li{transition:none}html.wall #feed li.new{animation:none}}

html.wall #skyb{position:absolute!important;left:0;top:0;width:calc(100vw / var(--wz,1))!important;height:calc(100vh / var(--wz,1))!important;max-height:none!important;transform:scale(var(--wz,1));transform-origin:0 0;pointer-events:none}
html.wall.wall-idle{cursor:none}
#wallui{position:fixed;bottom:max(14px,env(safe-area-inset-bottom));right:max(14px,env(safe-area-inset-right));max-width:calc(100vw - 28px);box-sizing:border-box;flex-wrap:wrap;justify-content:flex-end;z-index:50;display:flex;gap:8px;align-items:center;padding:6px;border-radius:14px;background:var(--glass,rgba(13,17,28,.72));border:1px solid var(--line,#232a3e);backdrop-filter:blur(10px);color:var(--fg,#eef0f6);font:600 13px/1.2 ui-sans-serif,system-ui,sans-serif;opacity:1;transition:opacity .35s}
#wallui.idle:not(:focus-within){opacity:0;pointer-events:none}
#wallui button{appearance:none;display:inline-flex;align-items:center;gap:6px;min-height:36px;padding:0 12px;border-radius:10px;border:1px solid var(--line,#232a3e);background:var(--panel2,#171c2b);color:inherit;font:inherit;cursor:pointer}
#wallui #wallfs{width:32px;min-height:32px;height:32px;padding:0;border-radius:50%;justify-content:center}
#wallui #wallfs span{display:none}
#wallui button:hover{background:var(--hover,rgba(255,255,255,.08))}
#wallui button[aria-pressed=true]{border-color:var(--accent,#6ba4ff);color:var(--accent,#6ba4ff)}
#wallui button:focus-visible{outline:2px solid var(--accent,#6ba4ff);outline-offset:2px}
#wallui .wseg{display:flex;gap:4px;flex-wrap:wrap}
@media (max-width:520px){#wallui{gap:6px}#wallui button{padding:0 10px}#wallui #wallfs span,#wallui #wallcastb span{display:none}}
#wallcast{position:absolute;bottom:calc(100% + 8px);right:0;width:min(340px,86vw);padding:12px 14px;border-radius:12px;background:var(--panel2,#171c2b);border:1px solid var(--line2,#34405e);box-shadow:var(--e2,0 10px 28px rgba(0,0,0,.5));font-weight:500;line-height:1.45}
#wallcast[hidden]{display:none}
#wallcast b{display:block;margin-bottom:4px}
@media (prefers-reduced-motion:reduce){#wallui{transition:none}}
"""

WALL_JS = r"""<script>(function(){
var A=window.boardApp;if(!A)return;
var U=new URLSearchParams(location.search),SKY=['orbits','office','tower'],PRJ=(U.get('p')||'').replace(/[^A-Za-z0-9._,-]/g,''),VIEWS=SKY.concat(PRJ?['feed']:['sessions','feed']);
function toast(t){try{if(window.boardToast)return window.boardToast(t,{kind:'warn'})}catch(e){}}
function qs(view){var q=new URLSearchParams();if(view&&view!=='orbits')q.set('view',view);if(PRJ)q.set('p',PRJ);if(U.get('demo')==='1')q.set('demo','1');if(U.get('theme'))q.set('theme',U.get('theme'));var s=q.toString();return s?'?'+s:''}
function wallUrl(view){return new URL('wall'+qs(view),location.href).href}
var ICO={pop:'<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 4h6v6M20 4l-8 8"/><path d="M18 14v4a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4"/></svg>',
  fs:'<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/></svg>',
  cast:'<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 18a3 3 0 0 1 3 3M3 13a8 8 0 0 1 8 8M3 8a13 13 0 0 1 13 13"/><path d="M3 5V4h18v16h-6"/></svg>',
  back:'<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 5l-7 7 7 7"/></svg>'};
function inApp(){var k=window.boardHost&&window.boardHost.kind;return k==='windows'||k==='android'}

/* ---- the Overview: the Pop out button (it is in the Orbits header) ---- */
/* 0.92.0: one Pop out button on each of the Orbits, Sessions and Live feed headers (.wpop; data-wall names the view, the Orbits's follows its style) */
if(!window.__wall)[].forEach.call(document.querySelectorAll('.wpop'),function(pop){pop.innerHTML=ICO.pop;
  pop.addEventListener('click',function(){var url=wallUrl(pop.dataset.wall||A.sky());
    var H=window.boardHost||{},wv=String(H.winVersion||'').split('.').map(Number);
    if(H.kind==='windows'&&(wv[0]>1||(wv[0]===1&&wv[1]>=7))){window.open(url,'cc-wall');return}   /* 0.102.3: Windows app 1.7.0+ turns window.open of /wall into a window of its own */
    if(inApp()){location.href=url;return}   /* the other apps have one window: the wall opens there, with its Back control */
    var w=null;try{w=window.open(url,'cc-wall','popup,width=1280,height=720')}catch(e){}
    if(!w){try{w=window.open(url,'_blank')}catch(e){}}
    if(!w)toast('Pop-ups blocked: allow them to pop out')})});
/* 0.101.0: ONE live-ticker for the Live feed card (Overview and a session's page) and for the /wall Live feed and Sessions views.
   The live edge is the TOP of the list (newest first). The list rests there. If nothing new has come for T.hold ms and it is longer than its box, it drifts slowly
   down into older items, dwells, then eases back to the live edge. Anything new (o.sig() changes) eases it back at once. Nobody is ever left stranded in the past:
   an interactive card (o.interactive) never drifts while the pointer is over it, a finger is on it or something in it has focus; if the viewer scrolls it by hand it
   is "held" (no yanking; o.onAway(true) shows a Back to live button) and eases back by itself T.idle ms after the last touch. Reduced motion: no drift, no easing, the
   newest is simply first. o.block() pins it (the wall's Sessions view while a session needs you). */
window.boardTicker=function(o){var T={hold:14000,dwell:2500,back:1300,speed:0.02,maxDrift:0.6,idle:20000},tk={st:'rest',t0:0,from:0,pos:0,sig:'',last:0,el:null,raf:0,tm:0,ours:0,eng:0,uAt:0,away:false},mq=matchMedia('(prefers-reduced-motion: reduce)');
  function rm(){return mq.matches}
  function wake(){if(!tk.on)return;clearTimeout(tk.tm);tk.tm=0;if(!tk.raf)tk.raf=requestAnimationFrame(step)}   /* 0.113.1: the loop only runs frames while it moves something; resting, it sleeps on a timer and these events wake it */
  function set(v){var e=tk.el;if(!e)return;e.scrollTop=v;tk.ours=e.scrollTop;tk.pos=tk.ours}
  function aw(a){if(a!==tk.away){tk.away=a;if(o.onAway)o.onAway(a)}}
  function toBack(now){var e=tk.el;tk.from=e?e.scrollTop:0;tk.t0=now;tk.st=tk.from>0?'back':'rest'}
  function attach(e){tk.el=e;if(!e||!o.interactive||e.__tk)return;e.__tk=1;
    function eng(on){tk.eng=on?1:0;tk.uAt=performance.now();wake()}
    e.addEventListener('pointerenter',function(ev){if(ev.pointerType!=='touch')eng(1)});e.addEventListener('pointerleave',function(){eng(0)});
    e.addEventListener('touchstart',function(){eng(1)},{passive:true});['touchend','touchcancel'].forEach(function(n){e.addEventListener(n,function(){eng(0)},{passive:true})});
    e.addEventListener('focusin',function(){eng(1)});e.addEventListener('focusout',function(){eng(0)});
    e.addEventListener('scroll',function(){if(Math.abs(e.scrollTop-tk.ours)<=2)return;tk.uAt=performance.now();tk.ours=e.scrollTop;tk.pos=tk.ours;tk.st=e.scrollTop>2?'held':'rest';if(tk.st==='rest')tk.t0=tk.uAt;wake()},{passive:true})}
  function step(now){tk.raf=0;clearTimeout(tk.tm);tk.tm=0;run(now);var s=tk.st;
    if(s==='drift'||s==='back'){tk.raf=requestAnimationFrame(step);return}
    var d=s==='rest'?T.hold-(now-tk.t0)+20:s==='dwell'?T.dwell-(now-tk.t0)+20:250;if(!(d>0)||s==='rest'&&!tk.el)d=500;
    tk.tm=setTimeout(function(){tk.tm=0;step(performance.now())},Math.max(50,Math.min(500,d)))}
  function run(now){var e=o.el();if(e!==tk.el){attach(e);tk.st='rest';tk.t0=now}if(!e)return;
    var max=e.scrollHeight-e.clientHeight,dt=Math.min(100,now-tk.last);tk.last=now;
    var sg=o.sig();if(sg!==tk.sig){tk.sig=sg;if(o.onNew)o.onNew();if(tk.st!=='held')toBack(now)}
    if(rm()){if(tk.st!=='held'&&e.scrollTop>0)set(0);if(tk.st==='held'&&!tk.eng&&now-tk.uAt>T.idle){set(0);tk.st='rest'}aw(tk.st==='held');return}
    if(o.block&&o.block()){set(0);tk.st='rest';tk.t0=now;aw(false);return}
    if(tk.eng&&tk.st!=='held'){if(e.scrollTop>8)tk.st='held';else{tk.st='rest';tk.t0=now}tk.uAt=now}
    if(tk.st==='held'){if(tk.eng)tk.uAt=now;else if(now-tk.uAt>T.idle)toBack(now)}
    else if(tk.st==='rest'){if(e.scrollTop>0)set(0);if(now-tk.t0>T.hold&&max>4&&e.offsetParent){tk.st='drift';tk.pos=e.scrollTop}}
    else if(tk.st==='drift'){var lim=Math.min(max,Math.max(e.clientHeight*T.maxDrift,60));tk.pos=Math.min(lim,tk.pos+dt*T.speed);e.scrollTop=tk.pos;tk.ours=e.scrollTop;if(tk.pos>=lim-1){tk.st='dwell';tk.t0=now}}
    else if(tk.st==='dwell'){if(now-tk.t0>T.dwell)toBack(now)}
    if(tk.st==='back'){var k=Math.min(1,(now-tk.t0)/T.back),q=1-Math.pow(1-k,3);set(tk.from*(1-q));if(k>=1){set(0);tk.st='rest';tk.t0=now}}
    aw(tk.st==='held')}
  if(A.on)A.on(wake);   /* a feed or state change wakes the sleeping loop at once */
  return {T:T,start:function(){tk.on=1;cancelAnimationFrame(tk.raf);tk.raf=0;clearTimeout(tk.tm);tk.tm=0;var e=o.el();tk.el=null;attach(e);if(e)set(0);tk.st='rest';tk.t0=tk.last=performance.now();tk.sig=e?o.sig():'';aw(false);if(e)tk.raf=requestAnimationFrame(step)},
    wake:wake,
    backToLive:function(){var e=tk.el;if(!e)return;tk.from=e.scrollTop;tk.t0=performance.now();tk.st=tk.from>0?'back':'rest';tk.uAt=0;if(rm()){set(0);tk.st='rest'}},
    info:function(){return {st:tk.st,top:tk.el?tk.el.scrollTop:0,away:tk.away}}}};
function boardFeedLive(){var S=A.state(),e=(S.events||[])[0],bt=document.getElementById('beat'),c=bt&&/\b(late|off)\b/.exec(bt.className);return {ev:e,cc:c?c[1]:'on'}}
function pulseNew(){var ul=document.getElementById('feed');if(!ul)return;setTimeout(function(){[].forEach.call(ul.querySelectorAll('li.new'),function(li){li.classList.add('wnew');setTimeout(function(){li.classList.remove('wnew')},7000)})},30)}
function feedSig(){var e=A.state().events||[];return e.length+':'+(e[0]&&e[0].id)}
var fHM2=new Intl.DateTimeFormat([],{hour:'2-digit',minute:'2-digit'});

/* ---- the Live feed card on the Overview and a session's page (not /wall) ---- */
if(!window.__wall){(function(){var ph=document.querySelector('#p-feed .ph'),fb=document.getElementById('feedb');if(!ph||!fb)return;
  var lv=document.createElement('span');lv.className='flive';lv.setAttribute('role','status');var hint=document.getElementById('feedhint');ph.insertBefore(lv,hint?hint.nextSibling:ph.children[1]);
  var bk=document.createElement('button');bk.type='button';bk.className='fback';bk.hidden=true;bk.setAttribute('aria-label','Back to live');bk.title='Back to the newest events';
  bk.innerHTML='<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 19V5M5 12l7-7 7 7"/></svg>';ph.insertBefore(bk,lv.nextSibling);
  var tt=window.boardTicker({el:function(){return fb},sig:feedSig,interactive:true,onNew:pulseNew,onAway:function(a){bk.hidden=!a}});
  bk.addEventListener('click',function(ev){ev.stopPropagation();tt.backToLive();bk.hidden=true});
  function tick(){var f=boardFeedLive(),h='<i class="wd" aria-hidden="true"></i>'+(f.ev?'<span class="fl">last event </span><b class="num">'+fHM2.format(new Date(f.ev.ts*1000))+'</b>':'');if(lv.__h!==h){lv.__h=h;lv.innerHTML=h}lv.dataset.c=f.cc;lv.title=f.cc==='on'?'Live: new events slide in at the top':f.cc==='late'?'The stream is late':'Offline: showing what was last received'}
  setInterval(tick,2000);tick();tt.start();window.boardFeed={T:tt.T,info:tt.info,back:tt.backToLive}})();return}

/* ---- /wall ---- */
var root=document.documentElement,ui=document.createElement('div');ui.id='wallui';ui.setAttribute('role','toolbar');ui.setAttribute('aria-label','Wall controls');
var names={orbits:'Orbits',office:'Office',tower:'Tower',sessions:'Sessions',feed:'Live feed'},cur='orbits';
ui.innerHTML='<div class="wseg" role="group" aria-label="View">'+VIEWS.map(function(v){return '<button type="button" data-wv="'+v+'" aria-pressed="false">'+names[v]+'</button>'}).join('')+'</div>'+
 '<button type="button" id="wallfs" aria-label="Fullscreen" title="Fullscreen (F)">'+ICO.fs+'<span>Fullscreen</span></button>'+
 '<button type="button" id="wallcastb" aria-label="Cast to a TV" aria-expanded="false" aria-controls="wallcast" title="Cast to a TV">'+ICO.cast+'<span>Cast</span></button>'+
 '<button type="button" id="wallback" aria-label="Back" title="Back">'+ICO.back+'<span>Back</span></button>'+
 '<div id="wallcast" role="dialog" aria-label="Cast to a TV" hidden><b>Cast this wall to a TV</b>Browser menu › Cast, then pick your TV.</div>';
document.body.appendChild(ui);
var fsb=document.getElementById('wallfs'),castb=document.getElementById('wallcastb'),cast=document.getElementById('wallcast');
function pick(v){if(VIEWS.indexOf(v)<0)return;cur=v;
  if(SKY.indexOf(v)>=0){root.removeAttribute('data-wm');if(A.sky()!==v)A.setSky(v)}else root.setAttribute('data-wm',v);
  [['p-list',v==='sessions'],['p-feed',v==='feed']].forEach(function(x){var e=document.getElementById(x[0]);if(e)e.inert=!!x[1]});  /* read-only: nothing in it takes a click or focus */
  document.title=(SKY.indexOf(v)>=0?'Orbits':names[v])+' \u00b7 Claude Control';
  try{window.dispatchEvent(new Event('resize'))}catch(e){}sync();drift();try{history.replaceState(null,'','wall'+qs(v))}catch(e){}}
function sync(){[].forEach.call(ui.querySelectorAll('[data-wv]'),function(b){b.setAttribute('aria-pressed',String(b.dataset.wv===cur))})}
/* the wall's ticker is the shared one (boardTicker above): not interactive (the page is inert), the Sessions view is pinned while a session needs you */
function tkSig(){var S=A.state();if(cur==='feed')return feedSig();return (S.sessions||[]).map(function(s){return s.id+':'+s.state}).join('|')}
function tkNeeds(){return cur==='sessions'&&(A.state().sessions||[]).some(function(s){return s.state==='needs-input'})}
var wt=window.boardTicker({el:function(){return cur==='sessions'?document.getElementById('listb'):cur==='feed'?document.getElementById('feedb'):null},sig:tkSig,block:tkNeeds,onNew:function(){if(cur==='feed')pulseNew()}}),T=wt.T;
function drift(){wt.start()}
/* the live line in each panel header: dot (green live, amber late, red offline, from the stream's own beat), the time, and when the newest event happened */
var fT=new Intl.DateTimeFormat([],{hour:'2-digit',minute:'2-digit'}),fS=new Intl.DateTimeFormat([],{hour:'2-digit',minute:'2-digit',second:'2-digit'});
['p-list','p-feed'].forEach(function(id){var ph=document.querySelector('#'+id+' .ph');if(!ph)return;var w=document.createElement('span');w.className='wlive';w.setAttribute('role','status');w.dataset.for=id;ph.appendChild(w)});
function liveTick(){var S=A.state(),bt=document.getElementById('beat'),c=bt&&/\b(late|off)\b/.exec(bt.className),cc=c?c[1]:'on',now=new Date();
  [].forEach.call(document.querySelectorAll('.wlive'),function(w){var f=w.dataset.for==='p-feed',ev=(S.events||[])[0],need=(S.sessions||[]).filter(function(s){return s.state==='needs-input'}).length;
    var h='<i class="wd" aria-hidden="true"></i><b>'+(cc==='on'?'LIVE':cc==='late'?'LATE':'OFFLINE')+'</b><span class="num">'+fS.format(now)+'</span>'+(f?(ev?'<span>last event <b class="num">'+fT.format(new Date(ev.ts*1000))+'</b></span>':'<span>no events yet</span>'):'<span>'+(need?'<b>'+need+'</b> need you':'nobody needs you')+'</span>');
    if(w.__h!==h){w.__h=h;w.dataset.c=cc;w.innerHTML=h}})}
setInterval(liveTick,1000);liveTick();
ui.addEventListener('click',function(ev){var b=ev.target.closest('[data-wv]');if(b)pick(b.dataset.wv)});
var v0=U.get('view');if(VIEWS.indexOf(v0)>=0){pick(v0);window.addEventListener('load',function(){setTimeout(function(){pick(v0)},50)})}else{sync();document.title='Orbits \u00b7 Claude Control'}
function fsOn(){return !!(document.fullscreenElement||document.webkitFullscreenElement)}
function fsToggle(){try{if(fsOn())(document.exitFullscreen||document.webkitExitFullscreen).call(document);else{var e=root;(e.requestFullscreen||e.webkitRequestFullscreen).call(e)}}catch(x){}}
if(!(root.requestFullscreen||root.webkitRequestFullscreen))fsb.hidden=true;
function fsSync(){fsb.setAttribute('aria-pressed',String(fsOn()));fsb.setAttribute('aria-label',fsOn()?'Exit fullscreen':'Fullscreen');fsb.querySelector('span').textContent=fsOn()?'Exit':'Fullscreen'}
fsb.addEventListener('click',fsToggle);document.addEventListener('fullscreenchange',fsSync);
document.addEventListener('dblclick',function(ev){if(!ev.target.closest('#wallui'))fsToggle()});
function castShow(on){cast.hidden=!on;castb.setAttribute('aria-expanded',String(on));if(on)wake()}
castb.addEventListener('click',function(){castShow(cast.hidden)});
var wb=document.getElementById('wallback');
/* In the Windows app a detached view is a window that was opened straight on this page (no referrer, nothing to go back to). The app's own script
   marks it too (window.claudeControlWindows.detached), but it arrives late and may not at all, so the page also trusts the
   empty history and posts the close request to the app itself; the app ignores it for any window that is not a detached view. */
function CWx(){var c=window.claudeControlWindows;return c&&c.detached&&c.close?c:null}
function hostWV(){try{return window.chrome&&window.chrome.webview&&typeof window.chrome.webview.postMessage==='function'?window.chrome.webview:null}catch(e){return null}}
function detachedWin(){return !!CWx()||(inApp()&&window.boardHost.kind==='windows'&&!document.referrer&&!!hostWV())||(!inApp()&&!!window.opener)}
function backLbl(){if(detachedWin()){wb.setAttribute('aria-label','Close');wb.title='Close this window';wb.querySelector('span').textContent='Close';return true}return false}
if(!backLbl()){var bt=0,bi=setInterval(function(){if(backLbl()||++bt>40)clearInterval(bi)},250)}
wb.addEventListener('click',function(){
  var c=CWx(),home0=function(){var hq=new URLSearchParams();if(PRJ)hq.set('p',PRJ);if(U.get('demo')==='1')hq.set('demo','1');return new URL('./'+(hq.toString()?'?'+hq.toString().replace(/%2C/g,','):''),location.href).href};
  if(c){c.close();return}
  if(inApp()&&window.boardHost.kind==='windows'&&!document.referrer&&hostWV()){hostWV().postMessage('ccw:wall:close');setTimeout(function(){location.href=home0()},1500);return}
  var hq=new URLSearchParams();if(PRJ)hq.set('p',PRJ);if(U.get('demo')==='1')hq.set('demo','1');var home=new URL('./'+(hq.toString()?'?'+hq.toString().replace(/%2C/g,','):''),location.href).href;
  if(!inApp()&&window.opener){try{window.close()}catch(e){}setTimeout(function(){location.href=home},250);return}
  if(inApp()&&history.length>1){history.back();return}
  location.href=home});
/* the cluster fades after 3 s without the pointer moving, and comes back on movement, a key or focus */
var idleT=0;function wake(){ui.classList.remove('idle');root.classList.remove('wall-idle');clearTimeout(idleT);idleT=setTimeout(function(){if(!cast.hidden||ui.contains(document.activeElement))return;ui.classList.add('idle');root.classList.add('wall-idle')},3000)}
['pointermove','pointerdown','keydown','touchstart'].forEach(function(t){window.addEventListener(t,wake,true)});ui.addEventListener('focusin',wake);wake();
/* keys: F fullscreen, V next view, 1-3 a view, Esc closes the Cast note; the Overview's own single-key shortcuts do nothing here */
window.addEventListener('keydown',function(ev){if(ev.ctrlKey||ev.metaKey||ev.altKey)return;var k=ev.key;
  if(k==='Escape'){if(!cast.hidden){castShow(false);castb.focus()}return}
  if(k.length!==1||(k===' '&&ev.target.closest&&ev.target.closest('#wallui')))return;
  var l=k.toLowerCase();ev.stopImmediatePropagation();
  if(l==='f'){ev.preventDefault();fsToggle()}else if(l==='v'){pick(VIEWS[(VIEWS.indexOf(cur)+1)%VIEWS.length])}else if(l>='1'&&+l<=VIEWS.length)pick(VIEWS[+l-1])},true);
window.boardWall={T:T,ticker:function(){var i=wt.info();i.view=cur;return i},fullscreen:fsToggle,view:pick,scale:function(){return parseFloat(getComputedStyle(root).getPropertyValue('--wz'))}};
})()</script>"""
