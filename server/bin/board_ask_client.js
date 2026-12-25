/* board_ask_client (0.62.0 candidate): "Ask Claude Control", the assistant docked on the overview page. Injected for the
   owner only by board_ask.page_js(). A thin client of POST /api/ask (docs/ask.md): it types, dictates, shows what the board
   answers and the confirm card before anything is sent; the rules live on the server. Plain ES5 like the rest of the page.
   Public: window.boardAsk = {open, close, ask(text), isOpen, speaking(on?)}. */
(function(){
var A=window.boardApp;if(!A||A.DV||A.SOLO||document.getElementById('ask'))return;
var esc=A.esc,RM=window.matchMedia&&matchMedia('(prefers-reduced-motion: reduce)').matches;
function lsGet(k){try{return localStorage.getItem(k)}catch(e){return null}}
function lsPut(k,v){try{localStorage.setItem(k,v)}catch(e){}}
function el(t,c,h){var e=document.createElement(t);if(c)e.className=c;if(h!=null)e.innerHTML=h;return e}
var IC={spark:'<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/><path d="M19 15l.7 1.8L21.5 17.5l-1.8.7L19 20l-.7-1.8-1.8-.7 1.8-.7z"/></svg>',
  mic:'<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0013 0M12 17.5V21"/></svg>',
  send:'<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h13M13 6l6 6-6 6"/></svg>',
  vol:'<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 9.5v5h3.5L12 18.5v-13L7.5 9.5z"/><path d="M15.5 9a4 4 0 010 6M18 6.5a7.5 7.5 0 010 11"/></svg>',
  x:'<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>'};

var css=el('style');css.textContent=[
'#ask{position:fixed;z-index:35;bottom:calc(14px + env(safe-area-inset-bottom));left:50%;width:min(680px,calc(100vw - 24px));transform:translateX(-50%);display:flex;flex-direction:column;gap:8px;pointer-events:none;font-family:var(--ui)}',
'html.hasnav #ask{bottom:calc(var(--askb,64px) + 10px + env(safe-area-inset-bottom))}',
'#ask>*{pointer-events:auto}',
'#ask .apanel{display:none;flex-direction:column;border:1px solid var(--line2,var(--line));border-radius:var(--r4);background:color-mix(in srgb,var(--panel) 94%,transparent);backdrop-filter:blur(14px) saturate(1.2);-webkit-backdrop-filter:blur(14px) saturate(1.2);box-shadow:var(--shadow);max-height:min(56vh,460px);overflow:hidden;transform-origin:50% 100%}',
'#ask.open .apanel{display:flex;animation:askin var(--d3) var(--ease) both}',
'@keyframes askin{from{opacity:0;transform:translateY(10px) scale(.985)}to{opacity:1;transform:none}}',
'#ask .ahead{display:flex;align-items:center;gap:8px;padding:9px 10px 7px 14px;border-bottom:1px solid var(--line)}',
'#ask .ahead b{font-size:13px;letter-spacing:.01em;white-space:nowrap}#ask .ahead .sub{font-size:11.5px;color:var(--mut)}',
'#ask .ahead .sp{flex:1}#ask .ahead b{min-width:0;overflow:hidden;text-overflow:ellipsis}#ask .ahead .ib,#ask .ahead .clr{flex:none}',
'#ask .ib{display:inline-flex;align-items:center;justify-content:center;width:32px;height:32px;border:0;border-radius:var(--rf);background:none;color:var(--fg2);cursor:pointer}',
'#ask .ib:hover{background:var(--panel2);color:var(--fg)}#ask .ib[aria-pressed=true]{color:var(--accent);background:color-mix(in srgb,var(--accent) 14%,transparent)}',
'#ask .ib:focus-visible,#ask button:focus-visible,#ask input:focus-visible,#ask textarea:focus-visible{outline:2px solid var(--accent);outline-offset:2px}',
'#ask .alog{overflow-y:auto;padding:10px 12px 6px;display:flex;flex-direction:column;gap:9px;-webkit-overflow-scrolling:touch;overscroll-behavior:contain}',
'#ask .m{max-width:92%;font-size:13.5px;line-height:1.5;border-radius:var(--r3);padding:8px 12px;white-space:pre-wrap;overflow-wrap:anywhere;animation:askm var(--d2) var(--ease) both}',
'@keyframes askm{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}',
'#ask .m.u{align-self:flex-end;background:color-mix(in srgb,var(--accent) 18%,var(--panel2));border-bottom-right-radius:5px}',
'#ask .m.a{align-self:flex-start;background:var(--panel2);border:1px solid var(--line);border-bottom-left-radius:5px}',
'#ask .m.a.err{border-color:color-mix(in srgb,var(--need) 55%,var(--line))}',
'#ask .m .ev{display:block;margin-top:5px;font-size:11px;color:var(--mut)}',
'#ask .m.a .cur::after{content:"";display:inline-block;width:6px;height:13px;margin-left:2px;vertical-align:-2px;background:var(--accent);border-radius:2px;animation:askblink 1s steps(2) infinite}',
'@keyframes askblink{50%{opacity:0}}',
'#ask .think{align-self:flex-start;display:flex;gap:5px;padding:10px 14px;border-radius:var(--r3);background:var(--panel2);border:1px solid var(--line)}',
'#ask .think i{width:6px;height:6px;border-radius:50%;background:var(--accent);animation:askdot 1s var(--ease) infinite}#ask .think i:nth-child(2){animation-delay:.15s}#ask .think i:nth-child(3){animation-delay:.3s}',
'@keyframes askdot{0%,80%,100%{opacity:.3;transform:scale(.8)}40%{opacity:1;transform:scale(1.15)}}',
'#ask .card{align-self:stretch;border:1px solid color-mix(in srgb,var(--accent) 45%,var(--line));border-radius:var(--r3);background:color-mix(in srgb,var(--accent) 7%,var(--panel));padding:10px 12px;display:flex;flex-direction:column;gap:8px;animation:askm var(--d2) var(--ease) both}',
'#ask .card.strong{border-color:color-mix(in srgb,var(--need) 60%,var(--line));background:color-mix(in srgb,var(--need) 8%,var(--panel))}',
'#ask .card.done{padding:6px 12px}#ask .card .to{font-size:12px;color:var(--mut)}#ask .card .to b{color:var(--fg);font-size:13px}',
'#ask .card .msg{font-size:13.5px;line-height:1.5;white-space:pre-wrap;overflow-wrap:anywhere;border-left:3px solid var(--accent);padding:2px 0 2px 10px}',
'#ask .card.strong .msg{border-left-color:var(--need)}',
'#ask .card textarea{width:100%;box-sizing:border-box;min-height:84px;resize:vertical;font:13.5px/1.45 var(--ui);color:var(--fg);background:var(--bg2);border:1px solid var(--line2,var(--line));border-radius:var(--r2);padding:8px 10px}',
'#ask .card .why{font-size:11.5px;color:var(--mut)}',
'#ask .card .acts{display:flex;gap:8px;flex-wrap:wrap}',
'#ask .btn{border:1px solid var(--line2,var(--line));background:var(--panel2);color:var(--fg);font:600 13px var(--ui);padding:0 16px;min-height:40px;border-radius:var(--rf);cursor:pointer;transition:transform var(--d1) var(--ease),background var(--d1)}',
'#ask .btn:active{transform:scale(.96)}',
'#ask .btn.go{background:var(--accent);border-color:var(--accent);color:#fff}#ask .card.strong .btn.go{background:var(--need);border-color:var(--need)}',
'#ask .btn[disabled]{opacity:.55;cursor:default}',
'#ask .sent{align-self:stretch;display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-size:13px;border:1px solid color-mix(in srgb,var(--work) 45%,var(--line));background:color-mix(in srgb,var(--work) 8%,var(--panel));border-radius:var(--r3);padding:8px 12px;animation:askm var(--d2) var(--ease) both}',
'#ask .sent .tick{color:var(--work);font-weight:700;animation:asktick .5s var(--spring) both}@keyframes asktick{from{transform:scale(.3);opacity:0}to{transform:none;opacity:1}}',
'#ask .sent a,#ask .link{color:var(--accent);font-weight:600;text-decoration:none;cursor:pointer;background:none;border:0;font:inherit;padding:0}',
'#ask .ahead .clr{font-size:12px;padding:0 6px}#ask .chips[hidden]{display:none}\n#ask .chips{display:flex;gap:7px;flex-wrap:wrap;padding:2px 12px 10px}',
'#ask .chip2{border:1px solid var(--line2,var(--line));background:var(--panel2);color:var(--fg2);font:12.5px var(--ui);padding:0 12px;min-height:34px;border-radius:var(--rf);cursor:pointer;transition:background var(--d1),border-color var(--d1),transform var(--d1) var(--ease)}',
'#ask .chip2:hover{border-color:var(--accent);color:var(--fg)}#ask .chip2:active{transform:scale(.96)}',
'#ask .bar{--ah:color-mix(in srgb,var(--accent) 16%,transparent);display:flex;align-items:center;gap:4px;border:1px solid color-mix(in srgb,var(--accent) 38%,var(--line2,var(--line)));border-radius:var(--rf);background:color-mix(in srgb,var(--accent) 5%,var(--panel2));backdrop-filter:blur(14px) saturate(1.2);-webkit-backdrop-filter:blur(14px) saturate(1.2);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent) 9%,transparent),0 4px 22px var(--ah),var(--shadow);padding:4px 5px 4px 12px;transition:border-color var(--d2),box-shadow var(--d2)}',
'#ask::before{content:"";position:absolute;z-index:-1;left:-12px;right:-12px;bottom:-12px;height:92px;pointer-events:none;background:linear-gradient(to bottom,transparent,color-mix(in srgb,var(--bg) 82%,transparent) 55%,var(--bg))}',
'#ask.open .bar,#ask .bar:focus-within{border-color:color-mix(in srgb,var(--accent) 70%,var(--line))}',
'#ask .bar:focus-within{box-shadow:0 0 0 4px color-mix(in srgb,var(--accent) 18%,transparent),0 6px 28px color-mix(in srgb,var(--accent) 30%,transparent),var(--shadow)}',
'@media (max-width:699px){html.hasnav #nav{margin-top:var(--askres,0px)}}',
'#ask .bar .ico{color:var(--accent);display:flex;flex:none}',
'#ask.busy .bar .ico{animation:askpulse 1.4s var(--ease) infinite}@keyframes askpulse{50%{transform:scale(1.18) rotate(12deg);opacity:.8}}',
'#ask .bar input{flex:1;min-width:0;border:0;background:none;color:var(--fg);font:14.5px var(--ui);padding:9px 6px;outline:0}',
'#ask .bar input::placeholder{color:var(--mut)}',
'#ask .bar .ib.rec{color:#fff;background:var(--need);animation:askrec 1.2s ease-in-out infinite}@keyframes askrec{50%{box-shadow:0 0 0 7px color-mix(in srgb,var(--need) 25%,transparent)}}',
'#ask .bar .ib.go{background:var(--accent);color:#fff}#ask .bar .ib.go[disabled]{opacity:.4}',
'#ask .bar .kbd{font-size:11px;color:var(--mut);border:1px solid var(--line);border-radius:6px;padding:1px 6px;margin-right:2px}',
'#ask.closing .apanel{animation:askout .17s cubic-bezier(.4,0,1,1) both}@keyframes askout{to{opacity:0;transform:translateY(10px) scale(.985)}}',
'#ask .chip2{max-width:100%;white-space:normal;text-align:left;padding-top:5px;padding-bottom:5px;flex:0 1 auto;min-width:0}#ask .chips,#ask .intro{flex:none}',
'#ask .intro{padding:10px 14px 2px;font-size:13px;color:var(--fg2);line-height:1.5}#ask .intro b{color:var(--fg)}#ask .intro[hidden]{display:none}',
'#ask .think .tl{font-size:12px;color:var(--mut);margin-left:4px;align-self:center;animation:askm var(--d2) var(--ease) both}#ask .think{align-items:center}',
'#ask .m.a .rt{display:inline-block;margin-top:7px}',
'#ask .ib[disabled]{opacity:.45;cursor:default}',
'#ask .bar .kbd{display:none}@media (hover:hover) and (pointer:fine){#ask .bar .kbd{display:inline-block}#ask.open .bar .kbd,#ask .bar.has .kbd{display:none}}',
'@media (max-width:699px){#ask .ahead{padding-left:10px;gap:4px}#ask .ahead .sub{display:none}#ask .ahead .clr{padding:0 4px}#ask .apanel{max-height:min(52vh,420px)}#ask .m{max-width:96%}}',
'@media (max-height:520px){#ask .apanel{max-height:44vh}}',
'.dock{position:fixed;z-index:35;display:none;align-items:stretch;gap:2px;pointer-events:auto;font-family:var(--ui);box-sizing:border-box;padding:4px;border:1px solid var(--line2,var(--line));border-radius:var(--rf);background:color-mix(in srgb,var(--panel2) 94%,transparent);-webkit-backdrop-filter:blur(14px) saturate(1.2);backdrop-filter:blur(14px) saturate(1.2);box-shadow:var(--shadow)}.dock.on{display:flex}',
'.dock.dl{justify-content:flex-end}.dock.dr{justify-content:flex-start}',
/* the same capsule as the Ask bar: segments inside it carry no borders of their own, hairlines divide them, the one live item is a tinted inner pill */
'.dock .chip{display:inline-flex;align-items:center;border:0;box-shadow:none;background:none;-webkit-backdrop-filter:none;backdrop-filter:none;border-radius:var(--rf);min-height:0;margin:0;padding:0 14px;font-size:13px;color:var(--fg2)}',
'.dock .chip+.chip{box-shadow:inset 1px 0 0 var(--line);border-radius:0 var(--rf) var(--rf) 0}',
'.dock .dn{display:inline-flex;align-items:center;gap:8px;padding:0 14px 0 12px;border:0;border-radius:var(--rf);background:color-mix(in srgb,var(--need) 16%,transparent);color:var(--fg);font:600 13px var(--ui);cursor:pointer;white-space:nowrap}',
'.dock .dn .dd{width:9px;height:9px;border-radius:50%;background:var(--need);box-shadow:0 0 0 0 color-mix(in srgb,var(--need) 55%,transparent);animation:dockp 1.8s ease-out infinite}@keyframes dockp{70%,100%{box-shadow:0 0 0 8px transparent}}',
'.dock .dn b{color:var(--need)}.dock .dn:hover{background:color-mix(in srgb,var(--need) 26%,transparent)}.dock .dn:focus-visible{outline:2px solid var(--accent);outline-offset:1px}',
'.dock .dq{display:inline-flex;align-items:center;gap:8px;padding:0 14px;color:var(--mut);font:500 13px var(--ui);white-space:nowrap}.dock .dq i{width:7px;height:7px;border-radius:50%;background:var(--ok,#2a9d5c)}',
'.dock #mxwork{border:0;box-shadow:none;margin:0;min-height:0;padding:0 14px;border-radius:var(--rf);background:color-mix(in srgb,var(--work) 14%,transparent);font-size:13px}.dock #mxwork::after{display:none}.dock .dn+#mxwork,.dock .dq+#mxwork{margin-left:2px}',
'@media (prefers-reduced-motion:reduce){#ask *,#ask *::before,#ask *::after{animation:none!important;transition:none!important}}'
].join('\n');document.head.appendChild(css);

var root=el('section');root.id='ask';root.setAttribute('aria-label','Ask Claude Control');
root.innerHTML='<div class="apanel" role="dialog" aria-label="Conversation with Claude Control"><div class="ahead"><b>Ask Claude Control</b><span class="sub">answers from Claude Control; nothing is sent without your OK</span><span class="sp"></span>'+
 '<button type="button" class="ib" id="ask-vol" aria-pressed="false" title="Read answers aloud" aria-label="Read answers aloud">'+IC.vol+'</button>'+
 '<button type="button" class="link clr" id="ask-clr" title="Clear the conversation" aria-label="Clear the conversation">Clear</button>'+
 '<button type="button" class="ib" id="ask-x" title="Close" aria-label="Close">'+IC.x+'</button></div>'+
 '<div class="intro" id="ask-intro" hidden></div><div class="alog" id="ask-log" role="log" aria-live="polite"></div><div class="chips" id="ask-chips"></div></div>'+
 '<form class="bar" id="ask-form" autocomplete="off"><span class="ico">'+IC.spark+'</span><input id="ask-in" type="text" enterkeyhint="send" maxlength="600" placeholder="Ask Claude Control…" aria-label="Ask Claude Control" aria-keyshortcuts="A"><span class="kbd" title="Press A anywhere on the Overview to ask" aria-hidden="true">A</span>'+
 '<button type="button" class="ib" id="ask-mic" title="Dictate" aria-label="Dictate a question">'+IC.mic+'</button>'+
 '<button type="submit" class="ib go" id="ask-go" title="Ask" aria-label="Ask" disabled>'+IC.send+'</button></form>';
document.body.appendChild(root);
var $=function(i){return document.getElementById(i)},log=$('ask-log'),inp=$('ask-in'),goB=$('ask-go'),micB=$('ask-mic'),volB=$('ask-vol'),chips=$('ask-chips'),intro=$('ask-intro'),panel=root.querySelector('.apanel');
var hist=[],pending=null,busy=false;
/* 0.64.0: the full placeholder ("Ask Claude Control…") does not fit the bar on a phone: a shorter one there, the panel's heading names it */
function fitHolder(){try{var w=window.innerWidth;inp.placeholder=w<=330?'Ask…':w<=520?'Ask Claude…':'Ask Claude Control…'}catch(e){}}
fitHolder();window.addEventListener('resize',fitHolder);
var demo=/[?&]demo=1\b/.test(location.search);

/* ---------- layout: sit inside the board's own column, clear of the phone's bottom bar ---------- */
function place(){var n=document.getElementById('nav'),on=n&&getComputedStyle(n).display!=='none';
  if(on)root.style.setProperty('--askb',Math.ceil(n.getBoundingClientRect().height)+'px');
  var bh=Math.ceil(root.querySelector('.bar').getBoundingClientRect().height);
  document.documentElement.style.setProperty('--askres',on?(bh+22)+'px':innerWidth>700?(bh+22)+'px':'0px');
  var a=document.getElementById('app');if(a&&innerWidth>700){var r=a.getBoundingClientRect(),w=Math.min(680,r.width-24);root.style.width=w+'px';root.style.left=(r.left+r.width/2)+'px'}else{root.style.width='';root.style.left=''}}
place();addEventListener('resize',place);setTimeout(place,600);
/* ---------- the bottom dock (0.137.0): where the bar has room either side, @@HOST@@ chip and clock move down beside it on the left, and a
   "needs you" button sits on the right; too narrow, they stay in the header ---------- */
var dockL=el('div'),dockR=el('div');dockL.className='dock dl';dockL.id='dockl';dockR.className='dock dr';dockR.id='dockr';dockR.setAttribute('aria-live','polite');
document.body.appendChild(dockL);document.body.appendChild(dockR);
function needsN(){var v=document.querySelector('#k-needs .v');return v?parseInt(v.textContent,10)||0:0}
var dockK='',dkn=el('span');dkn.id='dkn';dkn.style.display='contents';dockR.appendChild(dkn);
function dockRight(){var n=needsN(),k=String(n);if(k===dockK)return;dockK=k;
  dkn.innerHTML=n?'<button type="button" class="dn" id="dockn" title="Open the next session waiting on you (N)"><span class="dd"></span><span><b>'+n+'</b> '+(n===1?'needs':'need')+' you</span><span aria-hidden="true">Open \u203a</span></button>':'<span class="dq"><i></i>Nobody waiting on you</span>';
  var b=$('dockn');if(b)b.onclick=function(){document.dispatchEvent(new KeyboardEvent('keydown',{key:'n',bubbles:true}))}}
var dockKey='';
/* Placement is decided once per layout (the room either side of the bar, and which items are showing), never re-measured in its own result: an item's width differs between the header and the dock, so measuring it where it lands made it hop back and forth (0.137.3, Deck Signal at 1366 px). */
function dockFit(){var bar=root.querySelector('.bar'),pw=$('power'),ck=$('clock'),me=$('me'),hd=document.querySelector('header'),wk=$('mxwork');if(!bar||!ck||!hd)return;
  var r=bar.getBoundingClientRect(),on=innerWidth>=1000&&r.width>0,aL=r.left-12-16,aR=innerWidth-r.right-12-16;
  var key=[Math.round(aL),Math.round(aR),on,pw&&!pw.hidden,wk&&!wk.hidden,document.documentElement.getAttribute('data-style')].join('|');
  if(key!==dockKey){dockKey=key;
    var all=[pw,ck].filter(Boolean);function wid(list,slack){var n=slack;list.forEach(function(x){if(!x.hidden)n+=x.getBoundingClientRect().width+(x.parentNode===dockL?0:28)});return n}
    var want=!on?[]:wid(all,12)<=aL?all:wid([ck],12)<=aL?[ck]:[];
    all.slice().reverse().forEach(function(x){if(want.indexOf(x)<0&&x.parentNode!==hd)hd.insertBefore(x,me&&me.parentNode===hd?me:null)});
    if(pw&&ck&&pw.parentNode===hd&&ck.parentNode===hd&&pw.nextElementSibling!==ck)hd.insertBefore(pw,ck);
    want.forEach(function(x){if(x.parentNode!==dockL)dockL.appendChild(x)});
    var okR=on&&aR>=190,okW=okR&&(!wk||wk.hidden||aR>=190+(wk.getBoundingClientRect().width||110)+(wk.parentNode===dockR?0:28)+12);
    dockL.classList.toggle('on',want.length>0);dockR.classList.toggle('on',okR);
    if(wk){if(okW&&wk.parentNode!==dockR)dockR.appendChild(wk);else if(!okW&&wk.parentNode===dockR){var dm=$('demo')||$('link');if(dm&&dm.parentNode)dm.parentNode.insertBefore(wk,dm.nextSibling)}}
    if(window.fitHeader)window.fitHeader()}
  dockRight();
  [dockL,dockR].forEach(function(d){d.style.top=r.top+'px';d.style.height=r.height+'px'});
  /* anchored by its LEFT edge, from the bar's own rectangle: right-anchoring used innerWidth, which is not the layout width when the Windows app pins terminals beside the page (0.139.2) */
  dockL.style.right='auto';dockL.style.left=Math.max(8,Math.round(r.left-12-dockL.offsetWidth))+'px';dockR.style.left=(r.right+12)+'px';dockR.style.right=''}
dockFit();addEventListener('resize',function(){dockFit()});setInterval(dockFit,1000);
try{var kn=document.getElementById('k-needs');if(kn&&window.MutationObserver)new MutationObserver(dockRight).observe(kn,{childList:true,subtree:true,characterData:true})}catch(e){}


/* ---------- conversation ---------- */
function scroll(){log.scrollTop=log.scrollHeight}
function save(){try{sessionStorage.setItem('board-ask-hist',JSON.stringify(hist.slice(-8)))}catch(e){}}
function add(cls,html){var d=el('div',cls,html);log.appendChild(d);scroll();return d}
function me(t){hist.push({u:t});add('m u',esc(t));save()}
function typeInto(node,text,done){
  if(RM||text.length<40){node.textContent=text;scroll();done&&done();return}
  var i=0,step=Math.max(2,Math.ceil(text.length/(Math.min(1400,text.length*7)/16)));node.classList.add('cur');
  (function tick(){i=Math.min(text.length,i+step);node.textContent=text.slice(0,i);scroll();if(i<text.length)setTimeout(tick,16);else{node.classList.remove('cur');done&&done()}})()}
function reply(j,instant){
  var cls='m a'+(j.kind==='error'?' err':''),d=add(cls,'<span class="tx"></span>'+(j.evidence?'<span class="ev">from: '+esc(j.evidence)+'</span>':'')),tx=d.querySelector('.tx');
  if(instant)tx.textContent=j.text;else typeInto(tx,j.text||'');
  if(j.kind==='clarify'&&j.options&&j.options.length){var c=el('div','chips');c.style.padding='8px 0 0';j.options.forEach(function(o){var b=el('button','chip2',esc(o.label));b.type='button';
    b.onclick=function(){c.remove();ask(lastText,o.project)};c.appendChild(b)});d.appendChild(c);scroll()}
  if(j.kind==='error'&&lastText&&!instant){var rt=el('button','chip2 rt','Try again');rt.type='button';rt.onclick=function(){rt.remove();ask(lastText)};d.appendChild(rt);scroll()}
  hist.push({a:j.text});save();if(!instant)speak(j.speak||j.text)}
var lastText='';
function thinking(on){busy=on;root.classList.toggle('busy',on);var t=document.getElementById('ask-think');if(on&&!t){t=el('div','think','<i></i><i></i><i></i><span class="tl">Reading Claude Control…</span>');t.id='ask-think';t.setAttribute('aria-label','Working on it');log.appendChild(t);scroll();
    var tl=t.querySelector('.tl');setTimeout(function(){if(t.parentNode&&tl)tl.textContent='Still working, one moment…'},4000)}else if(!on&&t)t.remove()}
function api(body){body.demo=demo||undefined;return fetch('/api/ask',{method:'POST',headers:{'X-Board':'1','Content-Type':'application/json'},body:JSON.stringify(body)}).then(function(r){return r.json().catch(function(){return {kind:'error',text:'Unreadable reply. Reload and ask again.'}})}).catch(function(){return {kind:'error',text:'Unreachable: nothing was sent. Press Try again.'}})}

function ask(text,project){
  text=String(text||'').trim();if(!text||busy)return;
  if(pending&&voiceAnswer(text))return;
  open();lastText=text;if(!project)me(text);chipsOff();
  thinking(true);
  api({text:text,project:project||undefined}).then(function(j){thinking(false);
    if(j.kind==='confirm'){confirmCard(j);hist.push({a:j.text});save();speak(j.speak)}else reply(j)})}
function chipsOff(){chips.hidden=true;intro.hidden=true}

/* a confirm card: Send / Edit / Cancel. Nothing leaves until Send. */
function confirmCard(j){
  if(pending)closeCard(pending,'Replaced by a newer one');
  var c=el('div','card'+(j.strong?' strong':'')),msgTxt=j.message;
  c.innerHTML='<div class="to">'+(j.strong?'This sounds destructive, so it goes as a <b>question</b> to ':'Send to ')+'<b>'+esc(String(j.session).replace('--',' › '))+'</b></div><div class="msg"></div><div class="why">'+esc(j.why||'')+'</div>'+
    '<div class="acts"><button type="button" class="btn go">'+(j.strong?'Send as a question':'Send')+'</button><button type="button" class="btn ed">Edit</button><button type="button" class="btn ca">Cancel</button></div>';
  var m=c.querySelector('.msg');m.textContent=msgTxt;log.appendChild(c);scroll();
  var st={card:c,tok:j.confirm_token,j:j,get:function(){return msgTxt}};pending=st;
  var go=c.querySelector('.go'),ed=c.querySelector('.ed'),ca=c.querySelector('.ca'),ta=null;
  ed.onclick=function(){if(!ta){ta=el('textarea');ta.value=msgTxt;ta.setAttribute('aria-label','Edit the message');m.replaceWith(ta);ta.focus();ed.textContent='Done editing';
      ta.addEventListener('input',function(){msgTxt=ta.value})}else{msgTxt=ta.value.trim()||msgTxt;m.textContent=msgTxt;ta.replaceWith(m);ta=null;ed.textContent='Edit'}};
  ca.onclick=function(){cancelCard(st)};
  go.onclick=function(){sendCard(st,go,ta?ta.value:msgTxt)};
}
function closeCard(st,note){if(!st)return;var c=st.card;c.className='card done';c.style.opacity='.65';c.innerHTML='<div class="to">'+esc(note||'')+' \u00b7 to <b>'+esc(String(st.j.session).replace('--',' \u203a '))+'</b></div>';if(pending===st)pending=null}
function cancelCard(st){api({cancel_token:st.tok});closeCard(st,'Cancelled. Nothing was sent.');hist.push({a:'Cancelled.'});save();speak('Cancelled.')}
function sendCard(st,btn,msg){
  btn.disabled=true;btn.textContent='Sending…';
  var body={confirm_token:st.tok};if(msg&&msg!==st.j.message)body.message=msg;
  api(body).then(function(j){
    if(j.kind==='sent'){closeCard(st,'');st.card.remove();sentLine(j)}
    else{btn.disabled=false;btn.textContent=st.j.strong?'Send as a question':'Send';reply(j,true)}})}
function sentLine(j){
  var t=window.boardControl&&window.boardControl.term,d=el('div','sent','<span class="tick">✓</span><span>Sent to <b>'+esc(String(j.session).replace('--',' › '))+'</b> at '+esc(j.at)+' ('+(j.mode==='prompt'?'typed into its running session':'queued as a handoff note')+')</span>');
  var a=el('a','',' open session');a.href=A.link({p:[j.session]});d.appendChild(a);
  if(t){var b=el('button','link','terminal');b.type='button';b.onclick=function(){t(j.session)};d.appendChild(b)}
  log.appendChild(d);scroll();hist.push({a:j.text});save();speak(j.speak)}
/* by voice: "send" / "cancel" answer the card that is waiting */
function voiceAnswer(t){var s=t.toLowerCase().replace(/[^a-z ]/g,'').trim();
  if(/^(send|send it|yes|yes send|go ahead|confirm|do it|ok send)$/.test(s)){me(t);var b=pending.card.querySelector('.go');if(b&&!b.disabled)b.click();return true}
  if(/^(cancel|no|stop|never mind|dont|do not)$/.test(s)){me(t);cancelCard(pending);return true}return false}

/* ---------- examples ---------- */
function examples(){chips.innerHTML='';var S=A.state()||{},ss=(S.sessions||[]).filter(function(s){return s.state!=='ended'}),
  by=function(st){return ss.filter(function(s){return s.state===st})},w=by('working')[0],n=by('needs-input')[0],i=by('idle')[0]||ss[0],list=[['What is everyone doing?',1]];
  list.push(n?['What is '+n.project+' waiting for?',1]:['Which sessions need me?',1]);
  if(w)list.push(['ETA for '+w.project+'?',1]);
  list.push(['How much usage is left?',1]);
  if(i)list.push(['Commit all the uncommitted files in '+i.project,0]);
  intro.innerHTML=ss.length?'You have <b>'+ss.length+'</b> live session'+(ss.length===1?'':'s')+(by('working').length?', <b>'+by('working').length+'</b> working':'')+(by('needs-input').length?', <b>'+by('needs-input').length+'</b> waiting on you':'')+'. Nothing is sent until you press Send.':'No session is live. Ask about usage, or leave a project a note.';
  list.forEach(function(x){var b=el('button','chip2',esc(x[0]));b.type='button';b.onclick=function(){if(x[1])ask(x[0]);else{open();inp.value=x[0];sync();inp.focus()}};chips.appendChild(b)});chips.hidden=intro.hidden=!!log.children.length}

/* ---------- open / close ---------- */
var closing=0;
function isOpen(){return root.classList.contains('open')&&!closing}
var back=null;
function open(){if(isOpen())return;closing=0;root.classList.remove('closing');root.classList.add('open');if(!log.children.length)restore();examples();place();scroll();requestAnimationFrame(scroll);
  if(!back){back=function(){back=null;close(true)};try{window.boardBack.push(back)}catch(e){}}}
function close(fromBack){if(!isOpen())return;if(pending)cancelCard(pending);
  if(window.mxOn&&window.mxOn()){closing=1;root.classList.add('closing');setTimeout(function(){if(closing){closing=0;root.classList.remove('open','closing')}},170)}else root.classList.remove('open');if(!fromBack&&back){var f=back;back=null;try{window.boardBack.drop(f)}catch(e){}}}
function restore(){try{var h=JSON.parse(sessionStorage.getItem('board-ask-hist')||'[]');hist=[];h.forEach(function(x){if(x.u){hist.push(x);add('m u',esc(x.u))}else if(x.a){hist.push(x);add('m a','<span class="tx"></span>').firstChild.textContent=x.a}})}catch(e){}}
$('ask-x').onclick=function(){close();inp.blur()};
$('ask-clr').onclick=function(){if(pending)api({cancel_token:pending.tok});log.innerHTML='';hist=[];pending=null;save();examples();inp.focus()};
/* open on a touch or a keystroke in the bar, never on a bare focus: closing the menu hands focus back to the input, and that must not reopen the panel */
inp.addEventListener('pointerdown',function(){open()});inp.addEventListener('input',function(){open()});
inp.addEventListener('keydown',function(e){if(e.key==='ArrowUp'||e.key==='ArrowDown')open()});
function sync(){goB.disabled=!inp.value.trim();root.querySelector('.bar').classList.toggle('has',!!inp.value)}
inp.addEventListener('input',sync);
$('ask-form').addEventListener('submit',function(e){e.preventDefault();var t=inp.value;inp.value='';sync();ask(t)});
document.addEventListener('keydown',function(e){
  if(e.key==='Escape'&&isOpen()&&root.contains(document.activeElement)){e.stopPropagation();inp.blur();close()}
});
document.addEventListener('pointerdown',function(e){if(isOpen()&&!root.contains(e.target)&&!log.children.length)close()});

/* ---------- reading answers aloud: the board's own voice (Kokoro on @@HOST@@) through /api/control/say; the device's voice if that fails ---------- */
var audio=null,gen=0;
function speaking(on){if(on===undefined)return lsGet('board-ask-speak')==='1';lsPut('board-ask-speak',on?'1':'0');volB.setAttribute('aria-pressed',String(!!on));if(!on)stopSpeech();return !!on}
volB.setAttribute('aria-pressed',String(speaking()));
volB.onclick=function(){var on=!speaking();speaking(on);if(on&&window.boardControl&&window.boardControl.wake)try{window.boardControl.wake()}catch(e){}};
function stopSpeech(){gen++;try{if(audio){audio.pause();audio=null}}catch(e){}try{window.speechSynthesis&&speechSynthesis.cancel()}catch(e){}}
/* one voice for the whole board: while Conversation holds the speaker and microphone the answer is only shown; otherwise it takes the speaker from any terminal reply that is playing */
function flowOn(){try{return !!(window.boardFlow&&window.boardFlow.state&&window.boardFlow.state().session)}catch(e){return false}}
function voiceMark(){var f=flowOn();volB.classList.toggle('lock',f);volB.title=f?'Conversation is reading replies: answers stay on screen while it runs':'Read answers aloud';micB.disabled=false;micB.title=f?'Conversation is listening: stop it first to dictate here':'Dictate'}
document.addEventListener('board:flow',voiceMark);voiceMark();
function speak(text){if(!speaking()||!text||flowOn())return;stopSpeech();try{window.boardControl&&window.boardControl.stop&&window.boardControl.stop(true)}catch(e){}var g=gen,pf=window.boardControl&&window.boardControl.pref;
  fetch('/api/control/say',{method:'POST',headers:{'X-Board':'1','Content-Type':'application/json'},body:JSON.stringify({text:text})}).then(function(r){return r.json()}).then(function(j){
    if(!j.ok)throw 0;var v=pf?pf('name','af_heart'):'af_heart',sp=pf?pf('speed','1'):'1',n=0;
    (function next(){if(g!==gen||n>=j.parts)return;var a=new Audio('/api/control/tts/'+j.id+'/'+n+'?voice='+encodeURIComponent(v)+'&speed='+encodeURIComponent(sp));audio=a;n++;a.onended=next;a.onerror=function(){if(!n)throw 0};a.play().catch(function(){})})()})
  .catch(function(){try{var u=new SpeechSynthesisUtterance(text);speechSynthesis.speak(u)}catch(e){}})}

/* ---------- dictation: the same recorder and /api/control/stt the terminal's mic uses; the question goes at once (asking is safe: a request still waits for Send) ---------- */
var rec=null;
function dictate(){
  if(window.boardDictate){try{window.boardDictate(function(t){if(t)ask(t)});return}catch(e){}}
  if(rec){rec.stop();return}
  if(flowOn()){window.boardToast&&boardToast('Conversation is listening: tap its bar to stop it, then use the mic');return}
  var md=navigator.mediaDevices;if(!md||!md.getUserMedia||!window.MediaRecorder){window.boardToast&&boardToast('This browser cannot record here (it needs Claude Control over HTTPS)');return}
  stopSpeech();open();
  (window.boardMic?window.boardMic.open('ask',{onLost:function(){try{rec&&rec.stop()}catch(x){}}}):md.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true}})).then(function(stream){
    var type=['audio/webm;codecs=opus','audio/ogg;codecs=opus','audio/mp4','audio/webm'].filter(function(t){try{return MediaRecorder.isTypeSupported(t)}catch(x){return false}})[0],mr;
    try{mr=new MediaRecorder(stream,type?{mimeType:type,audioBitsPerSecond:64000}:undefined)}catch(x){mr=new MediaRecorder(stream)}
    var chunks=[],t0=Date.now();rec=mr;try{window.boardControl&&window.boardControl.recording&&window.boardControl.recording(true)}catch(e){}micB.classList.add('rec');micB.setAttribute('aria-label','Stop dictating');
    mr.ondataavailable=function(e){if(e.data&&e.data.size)chunks.push(e.data)};
    mr.onstop=function(){stream.getTracks().forEach(function(t){t.stop()});rec=null;try{window.boardControl&&window.boardControl.recording&&window.boardControl.recording(false)}catch(e){}micB.classList.remove('rec');micB.setAttribute('aria-label','Dictate a question');
      var blob=new Blob(chunks,{type:mr.mimeType||type||'audio/webm'});if(Date.now()-t0<500||!blob.size)return;
      inp.placeholder='Listening… turning it into text';
      fetch('/api/control/stt',{method:'POST',headers:{'X-Board':'1','Content-Type':'application/octet-stream'},body:blob}).then(function(r){return r.json()}).then(function(j){
        inp.placeholder='Ask Claude Control…';if(j.ok&&j.text)ask(j.text);else window.boardToast&&boardToast(j.ok?'Nothing heard: try again':'Dictation failed: '+(j.error||'unknown'))})
      .catch(function(){inp.placeholder='Ask Claude Control…'})};
    mr.start(1000);setTimeout(function(){if(rec===mr)mr.stop()},60000)
  }).catch(function(e){if(window.boardMic&&!rec)window.boardMic.reset();window.boardToast&&boardToast(window.boardMic?window.boardMic.msg(e):'No microphone')})}
micB.onclick=dictate;

(window.boardCommands=window.boardCommands||[]).push(function(){
  return {ic:'ask',d:'M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z',t:'Ask Claude Control',h:'what is X doing, ETA, who needs me, or tell a session to do something',run:function(){open();setTimeout(function(){inp.focus()},50)},w:'ask assistant chat talk say tell commit eta status question voice'}});
window.boardAsk={open:open,focus:function(){open();setTimeout(function(){inp.focus()},30)},close:function(){close()},ask:ask,isOpen:isOpen,speaking:speaking,stop:stopSpeech,pending:function(){return pending&&pending.tok||null}};
try{document.dispatchEvent(new CustomEvent('board:ask-ready'))}catch(e){}
})();
