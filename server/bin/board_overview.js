
(function(){
'use strict';
var $=function(id){return document.getElementById(id)};
/* 0.54.0: how this device runs Claude Control, for the menu and every install offer: "windows" inside Claude Control
   for Windows (its WebView2 adds ClaudeControlWindows/<version> to the User-Agent), "pwa" the installed web app
   (display-mode standalone), "browser" otherwise. Inside the Windows app nothing offers the web app's install, its
   home-screen hints or its Web Push alerts: the app has its own window, tray and Windows notifications. */
/* 0.60.0: "android" inside Claude Control for Android (app 1.1.0+; its WebView adds ClaudeControlAndroid/<version>):
   likewise no web-app install offers or Web Push there (the app has its own notifications). */
window.boardHost=(function(){var u=navigator.userAgent||'',m=/ClaudeControlWindows\/([0-9][0-9.]*)/.exec(u),a=/ClaudeControlAndroid\/([0-9][0-9.]*)/.exec(u),
  sa=!!(window.matchMedia&&matchMedia('(display-mode: standalone)').matches||navigator.standalone);
  var h={kind:m?'windows':a?'android':sa?'pwa':'browser',winVersion:m?m[1]:'',andVersion:a?a[1]:'',onWindows:/Windows/.test(u)&&!/Mobile|Android/.test(u),android:/Android/.test(u)};
  if(m)document.documentElement.classList.add('ccwin');if(a)document.documentElement.classList.add('ccand');
  /* 0.62.8: inside an app the heading is that app's own: "Claude Control for Android|Windows" and the app's own version (the board's version stays in data-board for the menu) */
  var av=m?m[1]:a?a[1]:'';if(av)try{var ve=document.querySelector('header .ver'),nm='for '+(m?'Windows':'Android');
    if(ve){ve.setAttribute('data-board',ve.textContent.trim());ve.innerHTML='<span class="bfor">'+nm+'</span> \u00b7 v'+av;ve.classList.add('inapp');ve.title='Claude Control '+nm+' '+av+' (web '+ve.getAttribute('data-board').split('\u00b7')[0].trim()+')'}}catch(e){}
  return h})();
var root=document.documentElement,booted=false;
function fail(e){try{$('err').style.display='block';$('err').textContent='The live view hit an error ('+(e&&e.message||e)+'); showing the plain view below.';root.classList.remove('js');root.classList.add('scroll');$('app').style.display='block';$('app').style.height='auto';var a=$('app').children;for(var i=0;i<a.length;i++)if(a[i].id!=='err')a[i].style.display='none'}catch(x){}}
window.addEventListener('error',function(ev){if(!booted)fail(ev.error||ev.message)});
try{
var S=JSON.parse($('boot').textContent);
var LIVE=!!S.live&&/^http/.test(location.protocol);
var DV=!!S.view;root.classList.toggle('dv',DV);root.classList.toggle('ov',!DV);
var SOLO=DV&&!S.view.g&&(S.view.p||[]).length===1;root.classList.toggle('solo',SOLO);
var skew=S.now-Date.now()/1000;
function now(){return LIVE?Date.now()/1000+skew:S.now}
var RM=window.matchMedia&&matchMedia('(prefers-reduced-motion: reduce)').matches;
var U=new URLSearchParams(location.search);
var skyMode=U.get('sky')==='office'?'office':U.get('sky')==='tower'?'tower':'orbits';
function link(view){var q=new URLSearchParams();if(view&&view.g)q.set('g',view.g);if(view&&view.p&&view.p.length)q.set('p',view.p.join(','));if(U.get('demo')==='1')q.set('demo','1');if(U.get('theme'))q.set('theme',U.get('theme'));if(skyMode!=='orbits')q.set('sky',skyMode);var s=q.toString().replace(/%2C/g,',');return s?'?'+s:'./'}
var QS=(function(){var q=new URLSearchParams();if(U.get('demo')==='1')q.set('demo','1');if(S.view){if(S.view.g)q.set('g',S.view.g);if(S.view.p&&S.view.p.length)q.set('p',S.view.p.join(','))}var s=q.toString();return s?'?'+s:''})();
function esc(s){return String(s==null?'':s).replace(/[&<>"']/g,function(c){return{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]})}
function dur(s){s=Math.max(0,Math.floor(s));if(s<60)return s+'s';if(s<3600)return s<600?Math.floor(s/60)+'m'+('0'+s%60).slice(-2)+'s':Math.floor(s/60)+'m';if(s<86400)return Math.floor(s/3600)+'h'+('0'+Math.floor(s%3600/60)).slice(-2)+'m';return Math.floor(s/86400)+'d'+Math.floor(s%86400/3600)+'h'}
function ktok(n){if(!n)return '0';return n>=1e6?(n/1e6).toFixed(1)+'M':n>=1000?Math.round(n/1000)+'k':String(n)}
var TZ='Europe/London';
function fmt(o){try{return new Intl.DateTimeFormat('en-GB',Object.assign({timeZone:TZ,hour12:false},o))}catch(e){return new Intl.DateTimeFormat('en-GB',o)}}
var fHM=fmt({hour:'2-digit',minute:'2-digit'}),fHMS=fmt({hour:'2-digit',minute:'2-digit',second:'2-digit'}),fDay=fmt({weekday:'short',day:'numeric',month:'short'}),fDH=fmt({weekday:'short',hour:'2-digit',minute:'2-digit'});
function hm(t){return fHM.format(new Date(t*1000))}
function css(v){return getComputedStyle(root).getPropertyValue(v).trim()}
var C={};function readColours(){['bg','bg2','panel','panel2','line','fg','fg2','mut','work','need','idle','warn','accent','h1','h2','h3','h4','h5','gm','brand'].forEach(function(k){C[k]=css('--'+k)});C.panel=css('--psky')||C.panel}
var HTYPE={explorer:'h1',implementer:'h2',reviewer:'h3',verifier:'h4'};
function hvar(type){return HTYPE[type]||(/^Gemini /.test(type)?'gm':'h5')}
function hcol(type){return C[hvar(type)]}
var STATE={'needs-input':{c:'need',t:'needs input'},working:{c:'work',t:'working'},idle:{c:'idle',t:'idle'},ended:{c:'idle',t:'ended'}};
function rgba(hex,a){var h=hex.replace('#','');if(h.length===3)h=h[0]+h[0]+h[1]+h[1]+h[2]+h[2];var n=parseInt(h,16);return 'rgba('+(n>>16&255)+','+(n>>8&255)+','+(n&255)+','+a+')'}
/* context, in absolute tokens (never a share of the model's 1M window, which reads as "plenty left" at the very
   point auto-compact fires): under 150k fine, from 150k compact at the next break, from 300k checkpoint now;
   the effective auto-compact window is a marker on every gauge. A session carries its own window. */
function ctxWin(s){return (s&&s.ctx_window)||S.thresholds.ctx_window||1e6}
function ctxBand(s){var n=s.ctx_n||0,T=S.thresholds;return n>=ctxWin(s)?3:n>=T.ctx_red?2:n>=T.ctx_amber?1:0}
var BANDC=['accent','warn','need','need'],BANDW=['fine','compact at next break','checkpoint now','auto-compact due'];
function ctxColour(s){return BANDC[ctxBand(s)]}
function ctxWord(s){return BANDW[ctxBand(s)]}
function ctxScale(s){return ctxWin(s)*1.08}
function ctxFrac(s){return Math.min(1,(s.ctx_n||0)/ctxScale(s))}
/* where the gauge is marked: the two band edges (when they lie below the window) and the auto-compact point */
function ctxMarks(s){var T=S.thresholds,w=ctxWin(s),sc=ctxScale(s),m=[];[T.ctx_amber,T.ctx_red].forEach(function(v){if(v<w*0.97)m.push([v/sc,0])});m.push([w/sc,1]);return m}
function ctxSay(s){return 'context '+ktok(s.ctx_n)+' · '+ctxWord(s)+' · auto-compact at '+ktok(ctxWin(s))}
function ctxTip(s){var T=S.thresholds;return 'Context '+ktok(s.ctx_n)+' tokens: '+ctxWord(s)+'. Under '+ktok(T.ctx_amber)+' fine · from '+ktok(T.ctx_amber)+' compact at the next break'+(T.ctx_red<ctxWin(s)*0.97?' · from '+ktok(T.ctx_red)+' checkpoint now':'')+'. The bright tick is where auto-compact fires for this session: about '+ktok(ctxWin(s))+'.'}
/* The context gauge is one colour flow on the absolute scale, green through yellow and orange into red; the
   notches are where it tips over each threshold (the owner, 16 Nov). Stops: green at empty, yellow at the amber
   threshold, orange at the red one, red at the auto-compact point. */
function ctxStops(s){var m=ctxMarks(s),w=m[m.length-1][0],a=m.length>2?m[0][0]:w*0.55,r=m.length>2?m[1][0]:m.length>1?m[0][0]:w*0.8;
  return [[0,'#22c55e'],[a*0.55,'#4ade80'],[a,'#facc15'],[r,'#f97316'],[Math.min(1,w),'#ef4444'],[1,'#dc2626']]}
function ctxGrad(s,mk){var gr=mk();ctxStops(s).forEach(function(p){gr.addColorStop(Math.max(0,Math.min(1,p[0])),p[1])});return gr}
function gaugeHtml(s,cls){var f=ctxFrac(s),st=ctxStops(s).map(function(p){return p[1]+' '+(p[0]*100).toFixed(1)+'%'}).join(',');
  var o='<b style="width:'+(f*100).toFixed(1)+'%;background:linear-gradient(90deg,'+st+');background-size:'+(f>0?(100/f).toFixed(1):100)+'% 100%"></b>';
  ctxMarks(s).forEach(function(m){o+=(m[1]?'<em':'<u')+' style="left:'+(m[0]*100).toFixed(2)+'%"></'+(m[1]?'em>':'u>')});return o}
/* the compaction line: how often, when and how the last one happened, whether its summary was saved */
function compactLine(s){var c=s.compact||{},l=c.last,o;
  if(c.busy)o='<b style="color:var(--warn)">compacting now…</b>';
  else if(!c.n)o='not compacted this session';
  else{o='compacted <b class="num">'+c.n+'×</b>';
    if(l)o+=' · last <span class="num" data-since="'+l.ts+'">'+dur(now()-l.ts)+'</span> ago'+(l.trigger?' ('+esc(l.trigger)+')':'')+(l.saved?' · summary saved':l.saved===false?' · <span style="color:var(--warn)">summary not saved</span>':'')}
  return o}
function compactNotes(s){var c=s.compact||{},o='';
  /* tips about this session's context, not about the project or its template (the owner read the red one as "the migration is incomplete") */
  var why=' title="A tip about this session\u2019s context only: nothing to do with the project or the project template"';
  if(c.nostate)o+='<div class="cxn"'+why+'>'+ico('compact','warn',13)+' Session tip: it '+(c.last&&c.last.trigger==='idle'?'compacted while idle':'auto-compacted')+' without a STATUS.md or resume note saved in the '+Math.round((S.thresholds.state_fresh||1800)/60)+' min before, so some working detail may be lost</div>';
  if(c.n>=3)o+='<div class="cxn"'+why+'>'+ico('compact','warn',13)+' Session tip: compacted '+c.n+' times; a /clear with a resume note would give it a fresh start</div>';
  return o}
function store(k,v){try{if(v===undefined)return localStorage.getItem(k);localStorage.setItem(k,v)}catch(e){return null}}
function each(sel,fn){Array.prototype.forEach.call(document.querySelectorAll(sel),fn)}
function title(id){return id.replace(/--/g,' · ').replace(/-/g,' ').replace(/\b[a-z]/g,function(c){return c.toUpperCase()})}

function toolName(t){t=String(t||'');var m=/^mcp__.*__(.+)$/.exec(t);return m?m[1]:t}
function doingText(s){var d=s.doing;if(!d||now()-d.ts>300)return '';return toolName(d.tool)+(d.what?' · '+d.what:'')}
function norm(x){return String(x||'').toLowerCase().replace(/[^a-z0-9]/g,'')}
function findSession(name){var n=norm(name),hit=null;if(!n)return null;
  S.sessions.forEach(function(s){if(!hit&&[s.project,s.name,s.tmux,s.sid,s.who].some(function(v){return norm(v)===n}))hit=s});
  if(!hit&&n.length>=4)S.sessions.forEach(function(s){if(!hit&&norm(s.project).slice(-n.length)===n)hit=s});return hit}

/* ---------- art: one hand-built set of icons and characters. Every shape is SVG path data kept in one table;
   the DOM draws it as inline <svg>, the canvas draws the very same data through Path2D. Nothing is loaded. ---------- */
function n1(v){return Math.round(v*10)/10}
function rrp(x,y,w,h,r){return 'M'+n1(x+r)+' '+y+'h'+n1(w-2*r)+'a'+r+' '+r+' 0 0 1 '+r+' '+r+'v'+n1(h-2*r)+'a'+r+' '+r+' 0 0 1 -'+r+' '+r+'h-'+n1(w-2*r)+'a'+r+' '+r+' 0 0 1 -'+r+' -'+r+'v-'+n1(h-2*r)+'a'+r+' '+r+' 0 0 1 '+r+' -'+r+'z'}
function cp(cx,cy,r){return 'M'+n1(cx-r)+' '+cy+'a'+r+' '+r+' 0 1 0 '+n1(2*r)+' 0a'+r+' '+r+' 0 1 0 -'+n1(2*r)+' 0z'}
function gear(cx,cy,ro,ri,n,hole){var d='',st=Math.PI/n;for(var i=0;i<2*n;i++){var r=i%2?ri:ro,a0=i*st-st*0.32,a1=i*st+st*0.32;
  d+=(i?'L':'M')+n1(cx+r*Math.cos(a0))+' '+n1(cy+r*Math.sin(a0))+'L'+n1(cx+r*Math.cos(a1))+' '+n1(cy+r*Math.sin(a1))}return d+'z'+cp(cx,cy,hole)}
/* layers: f fill · s stroke · t tinted fill + stroke · p paper cut-out · d dark visor · w bright eye · g fill with a hole */
var DRONE=[['s','M12 7V3.6'],['f',cp(12,3.2,1.5)+rrp(3.5,6.8,17,12.4,5.2)],['d',rrp(6,9.6,12,6.6,3.2)],['w',cp(9.6,12.9,1.35)+cp(14.4,12.9,1.35)],['t','M9.4 20.4h5.2L12 23.6z']];
var GEMI=[['s','M8.5 7.5L4.5 2.5l6 3M15.5 7.5l4-5-6 3'],['t','M12 5l7 3.5v7.5L12 20l-7-4V8.5z'],['d','M9.2 9.2h5.6a2.8 2.8 0 0 1 0 5.6H9.2a2.8 2.8 0 0 1 0-5.6z'],['w','M12 9.3q.4 2.2 2.7 2.7-2.3.5-2.7 2.7-.4-2.2-2.7-2.7 2.3-.5 2.7-2.7z']];
var IC={
  ask:[['t',rrp(3,3.5,18,13,4)+'M7 16.5v4.5l4.5-4.5z'],['s','M8.5 7.6l3 2.4-3 2.4M13.5 12.6h3']],
  answer:[['t',rrp(3,3.5,18,13,4)+'M17 16.5v4.5l-4.5-4.5z'],['s','M8.2 10.2l2.6 2.6 5-5.6']],
  msg:[['t',rrp(2.5,5.5,19,13.5,2.5)],['s','M3.6 7.4l8.4 6.2 8.4-6.2']],
  result:[['t','M6 2.8h8l4.8 4.8V21.2H6z'],['s','M14 2.8v4.8h4.8M9 14.6l2.2 2.2 3.9-4.6']],
  handoff:[['t','M2.8 11.2L21.2 3.2 15.4 21l-3.9-7.2z'],['s','M11.5 13.8L21.2 3.2']],
  broadcast:[['t','M3.5 9.6v4.8h3.2l6.8 4.1V5.5L6.7 9.6z'],['s','M16.6 9.2a4.2 4.2 0 0 1 0 5.6M19.2 6.8a8 8 0 0 1 0 10.4']],
  done:[['s','M5.5 3v18.5'],['t','M5.5 4h13l-3.2 4.5 3.2 4.5h-13z']],
  need:[['f',rrp(7,9.5,10.4,11.5,4.2)],['f',rrp(7,4.2,2.3,8,1.15)+rrp(9.7,2.6,2.3,9,1.15)+rrp(12.4,3,2.3,9,1.15)+rrp(15.1,4.8,2.3,8,1.15)],['f','M7.6 16.4L4.3 12.6a1.45 1.45 0 0 1 2.2-1.9l2.2 2.5z']],
  perm:[['s','M8 10.5V8a4 4 0 0 1 8 0v2.5'],['f',rrp(5,10.5,14,10.5,2.6)],['p',cp(12,14.8,1.7)],['p','M11.2 15.4h1.6v3h-1.6z']],
  question:[['t',cp(12,12,9.3)],['s','M9.3 9.4a2.8 2.8 0 1 1 4.3 2.4c-.9.6-1.6 1.2-1.6 2.4'],['f',cp(12,17.2,1.15)]],
  long:[['s','M6 3h12M6 21h12M7.6 3.4v3.4c0 2.4 4.4 3.6 4.4 5.2s-4.4 2.8-4.4 5.2v3.4M16.4 3.4v3.4c0 2.4-4.4 3.6-4.4 5.2s4.4 2.8 4.4 5.2v3.4'],['f','M9.2 20.6c.5-2.4 5.1-2.4 5.6 0zM9.9 7.4h4.2L12 10.2z']],
  error:[['t','M8.2 2.6h7.6l5.6 5.6v7.6l-5.6 5.6H8.2l-5.6-5.6V8.2z'],['s','M9 9l6 6M15 9l-6 6']],
  inject:[['t','M3.2 13.2h4.6l1.5 2.6h5.4l1.5-2.6h4.6v6.6H3.2z'],['s','M12 3v7.6M8.8 7.6l3.2 3.2 3.2-3.2']],
  start:[['s','M7.4 6.6a7.6 7.6 0 1 0 9.2 0M12 3v8']],
  end:[['s',cp(12,12,9.2)],['f',rrp(8.4,8.4,7.2,7.2,1.6)]],
  stop:[['t',cp(12,12,9.3)],['s','M7.9 12.3l2.8 2.8 5.3-6']],
  drone:DRONE,
  gem:GEMI,
  gemdone:GEMI.concat([['p',cp(18.6,18.4,5.2)],['s','M16.3 18.5l1.6 1.6 2.9-3.3']]),
  dronedone:DRONE.concat([['p',cp(18.6,18.4,5.2)],['s','M16.3 18.5l1.6 1.6 2.9-3.3']]),
  phone:[['t',rrp(6.8,2.4,10.4,19.2,2.6)],['s','M10.6 18.4h2.8'],['f',cp(12,5.2,0.9)]],
  fold:[['t',rrp(2.4,4,19.2,16,2.6)],['s','M12 4.2v15.6']],
  laptop:[['t',rrp(4.6,4.4,14.8,10.6,1.8)],['f',rrp(1.8,16.6,20.4,2.8,1.4)]],
  you:[['f',cp(12,7.4,4.1)+'M3.8 21.2c0-4.8 3.5-7.8 8.2-7.8s8.2 3 8.2 7.8z']],
  cog:[['g',gear(12,12,9.8,7.2,8,3.2)]],
  compact:[['t',rrp(4,9.6,16,4.8,1.6)],['s','M12 2.4v4.6M9.2 4.6L12 7.4l2.8-2.8M12 21.6V17M9.2 19.4L12 16.6l2.8 2.8']],
  zz:[['s','M4.5 6.5h6.5l-6.5 8h6.5M14 12.5h5l-5 6h5']],
  bolt:[['f','M13.2 2L5 13.4h5.4L9.2 22 18.6 10h-5.6z']],
  artifact:[['t',rrp(2.5,4,19,16,2.5)],['s','M2.5 8.6h19M8 13.2l-2.2 2 2.2 2M16 13.2l2.2 2-2.2 2M12.8 12.4l-1.6 5.6'],['f',cp(5.2,6.3,.8)+cp(7.6,6.3,.8)]],
  image:[['t',rrp(3,4,18,16,2.5)],['s','M5 17.5l4.8-4.8 3.2 3.2 2-2 4 3.6'],['f',cp(15.6,8.6,1.6)]],
  inst:[['t',rrp(3,3,18,18,4.5)],['s','M12 7.5v7.2M8.8 11.6l3.2 3.2 3.2-3.2M8 17.2h8']],
  doc:[['t','M6 2.8h8l4.8 4.8V21.2H6z'],['s','M14 2.8v4.8h4.8M9 12h6M9 15h6M9 18h4']],
  files:[['s','M8.200 7V5.200a1.700 1.700 0 0 1 1.700-1.700h6.100l4 4v9.300a1.700 1.700 0 0 1-1.700 1.700H17M4 8.800a1.700 1.700 0 0 1 1.700-1.700h5.800L16 11.600v8.700a1.700 1.700 0 0 1-1.700 1.700H5.700A1.700 1.700 0 0 1 4 20.300zM11.500 7.100v4.500H16M7.500 15.600h5M7.500 18.600h3']]
};
var VIS='#10141f',EYE={working:'#3ee08c','needs-input':'#ff6b78',idle:'#8792aa',long:'#ffc042',cheer:'#3ee08c'};
function ico(name,cv,size){var L=IC[name]||[],o='<svg class="ico" width="'+size+'" height="'+size+'" viewBox="0 0 24 24" style="color:var(--'+cv+')" aria-hidden="true">';
  L.forEach(function(l){var k=l[0];o+='<path d="'+l[1]+'"'+(k==='f'?' fill="currentColor"':k==='s'?' class="st" fill="none"':k==='t'?' class="st" fill="currentColor" fill-opacity=".2"':k==='p'?' fill="var(--panel)"':k==='d'?' fill="'+VIS+'"':k==='w'?' fill="#eef0f6"':' fill="currentColor" fill-rule="evenodd"')+'/>'});
  return o+'</svg>'}
/* the characters. Every session is CC, Claude Control's floating astro buddy (the owner, 27 Nov): a glossy white helmet with a
   dark visor, ear pods, an antenna tip and sleeves in the project's colour, a short torso with the model's letter in a dark
   chest window, and a thruster where legs would be. A helper is the same head alone on its own thruster.
   The eyes, the arms and the flame say what it is doing; the shell stays white in every page style.
   Drawn on a 96-unit grid (docs/design/cc/gen2.py): viewBox -6 -4 108 108, a helper's is 4 -6 88 88. */
function fam(m){m=String(m||'').toLowerCase();if(m.indexOf('gemini')>=0){var e=/hydrogen|carbon|neon|argon/.exec(m);return e?e[0]:'gemini'}var c=/haiku|sonnet|opus|fable/.exec(m);return c?c[0]:''}
function isGem(f){return /^(gemini|hydrogen|carbon|neon|argon)$/.test(f)}
/* ' · opus', ' · Gemini Neon': what a tooltip says after a name */
function famTag(m){var f=fam(m);return !f?'':' \u00b7 '+(f==='gemini'?'Gemini':isGem(f)?'Gemini '+f.charAt(0).toUpperCase()+f.slice(1):f)}
/* the model's initial, drawn as strokes so the canvas and the SVG show the same letter (the owner, 16 Nov: a letter reads faster than antennas); centred on the chest window, 48 72 */
var GLYPH={gemini:'M48 66.5q.9 4.6 5.5 5.5-4.6.9-5.5 5.5-.9-4.6-5.5-5.5 4.6-.9 5.5-5.5z',
  hydrogen:'M45 67.6v8.8M51 67.6v8.8M45 72h6',carbon:'M51.2 69.2c-.8-1.1-1.9-1.7-3.2-1.7-2.4 0-4 1.9-4 4.5s1.6 4.5 4 4.5c1.3 0 2.4-.6 3.2-1.7',
  neon:'M41.8 76.4v-8.8l5.2 8.8v-8.8M49.4 73.2h5c0-2-1.1-3.1-2.5-3.1s-2.5 1.2-2.5 3.1 1.1 3.2 2.7 3.2c.9 0 1.6-.3 2.1-.9',
  argon:'M41.6 76.4l3-8.8 3 8.8M42.7 73.4h3.8M50.4 76.4v-6M50.4 72.4c.5-1.5 1.7-2.3 3.1-2.1',haiku:'M45 67.6v8.8M51 67.6v8.8M45 72h6',sonnet:'M51.1 69c-.75-1.1-1.9-1.5-3.1-1.5-2 0-3.25 1.1-3.25 2.5 0 3.4 6.5.9 6.5 4.25 0 1.4-1.25 2.25-3.25 2.25-1.4 0-2.75-.5-3.4-1.6',opus:'M44.4 72a3.6 4.5 0 1 0 7.2 0a3.6 4.5 0 1 0-7.2 0',fable:'M50.9 67.6h-5.6v8.8M45.3 71.9h4.7'};
/* what each kind of part is painted with: [fill, stroke, stroke width, opacity]. A one-letter colour is looked up when drawn:
   S shell (white to a cool grey) · V visor · F thruster flame and K keyboard glow (the eye colour fading out) · P the project's
   colour · D its darker shade · E the eye colour (the state). The SVG and the canvas both paint from this table. */
var INK='#121830',CCK={F:['F',0,0,.95],f:['#fff',0,0,.6],K:['K'],k:[0,'E',1.8],j:[0,'E',1.4,.7],N:['#2a3252',INK,2.6],I:[0,INK,4],p:['P',INK,2.6],Z:['#8792aa',INK,2.6],
  S:['S',INK,3.1],L:['#0c1124',INK,2],T:[0,'E',2.4],t:[0,'E',2.6],a:[0,INK,11.4],A:[0,'P',7.2],g:[0,'#fff',2,.28],B:[0,INK,6.4],C:[0,'D',3.2],D:['D',INK,2.8],d:['#fff',0,0,.6],
  G:['G',INK,3],Y:['G',INK,2.2],o:[0,'E',2.6,.9],W:['#fff',INK,2.1],M:['#fff',INK,3],w:['#c9d3e8'],P:['P',INK,3],V:['V'],H:[0,'#fff',2.6,.35],h:['E',0,0,.22],E:['E'],e:[0,'E',3.4],q:['#fff'],r:['#2a0a10']};
function ep(cx,cy,rx,ry,rot){var a=(rot||0)*Math.PI/180,dx=n1(2*rx*Math.cos(a)),dy=n1(2*rx*Math.sin(a)),e='a'+rx+' '+ry+' '+(rot||0)+' 1 0 ';return 'M'+n1(cx-dx/2)+' '+n1(cy-dy/2)+e+dx+' '+dy+e+(-dx)+' '+(-dy)+'z'}
function cq(cx,cy,r){return cp(n1(cx),n1(cy),r)}
/* one arm, shoulder to hand: an inked sleeve in the project's colour, a dark cuff at the wrist, a shoulder ball, a white glove
   (a fist with a thumb, or the open four-finger hand it waves with) */
function ccArm(a,pts,open,side,c,sm){var ha=pts[pts.length-1],el=pts[pts.length-2],sh=pts[0],hx=ha[0],hy=ha[1],ux=hx-el[0],uy=hy-el[1],n=Math.sqrt(ux*ux+uy*uy)||1;ux/=n;uy/=n;
  var d='M'+pts.map(function(p){return p[0]+' '+p[1]}).join('L'),wx=hx-ux*7.5,wy=hy-uy*7.5,cuff='M'+n1(wx+uy*5)+' '+n1(wy-ux*5)+'L'+n1(wx-uy*5)+' '+n1(wy+ux*5);
  a('a',d,c);a('A',d,c);
  /* a small figure (a list row) gets a stub: the sleeve and a plain glove; cuffs, shine and fingers only turn to mush at that size */
  if(sm){a('M',cq(hx,hy,open?8.4:7.4),c);return}
  a('g','M'+pts.map(function(p){return n1(p[0]-1.2)+' '+n1(p[1]-1.4)}).join('L'),c);a('B',cuff,c);a('C',cuff,c);
  a('D',cq(sh[0],sh[1],5.4),c);a('d',cq(sh[0]-1.2,sh[1]-1.4,1.7),c);
  a('W',open?[[-5.2,-5.8,-22],[-1.7,-8.2,-6],[2.2,-8,8],[5.8,-5,24]].map(function(f){return ep(hx+f[0]*side,hy+f[1],2.7,3.8,f[2]*side)}).join('')+cq(hx-6*side,hy+1.2,2.7):cq(hx-side*5.2,hy-2.4,2.9),c);
  a('M',cq(hx,hy,6.2),c);a('w',cq(hx-1.6,hy-1.8,1.6),c)}
/* the part list for one figure: [kind, path, class, gradient span]. A part that moves in this state carries a class (jet, arml,
   armr, eyes); the order is the paint order: flame, keyboard, nozzle, antenna, torso, arms, pods and helmet, (the waving arm,
   in front of the helmet), eyes */
var BP={};
/* Gemini's own robot (the owner, 11 Dec), nothing like CC: a faceted crystal head with twin antenna fins (the twins), one
   four-point spark for an eye, a body that tapers to a point above a hover ring, and loose floating mitts; its shell runs
   blue to violet to rose. The chest (a hexagon) names the model: H, C, Ne or Ar. Classes jet/arml/armr/eyes as CC's. */
function spark(cx,cy,r,ry){var k=r*0.22,j=ry*0.22;return 'M'+n1(cx)+' '+n1(cy-ry)+'Q'+n1(cx+k)+' '+n1(cy-j)+' '+n1(cx+r)+' '+n1(cy)+'Q'+n1(cx+k)+' '+n1(cy+j)+' '+n1(cx)+' '+n1(cy+ry)+'Q'+n1(cx-k)+' '+n1(cy+j)+' '+n1(cx-r)+' '+n1(cy)+'Q'+n1(cx-k)+' '+n1(cy-j)+' '+n1(cx)+' '+n1(cy-ry)+'z'}
function hexAt(cx,cy,rx,ry){return 'M'+n1(cx-rx)+' '+cy+'L'+n1(cx-rx/2)+' '+n1(cy-ry)+'H'+n1(cx+rx/2)+'L'+n1(cx+rx)+' '+cy+'L'+n1(cx+rx/2)+' '+n1(cy+ry)+'H'+n1(cx-rx/2)+'z'}
function gemParts(a,P,f,state,mini,sm){
  var idle=state==='idle',w=state==='working',nd=state==='needs-input',lg=state==='long',ch=state==='cheer',jc=w||ch?'jet':'',ec=idle||ch?'':'eyes',fy=mini?83:93;
  a('o',ep(48,fy,idle?9:13,idle?2.2:3.4),jc);
  if(w&&!mini){a('K','M20 88h56l6 9H14z','',[88,97]);a('k','M20 88h56');a('j','M26 91h6M36 91h6M46 91h6M56 91h6M66 91h6')}
  if(!mini){a('G','M30 62h36q7 1 3 8L55 87q-7 9-14 0L27 70q-4-7 3-8z','',[8,90]);
    a('L',sm?hexAt(48,79,22,16):hexAt(48,72,12,10));a('T',GLYPH[f],'',0,sm)}
  /* twin fins, then the crystal head */
  a('Y','M31 21L19 1q10 2 19 12z','',[8,90]);a('Y','M65 21L77 1q-10 2-19 12z','',[8,90]);a('E',spark(19,1.5,4.6,4.6)+spark(77,1.5,4.6,4.6));
  a('G','M44 9.5q4-1.6 8 0L74 19q6 3 6 9v19q0 6-6 9l-20 9q-6 2.6-12 0l-20-9q-6-3-6-9V28q0-6 6-9z','',[8,90]);
  a('V',rrp(23,26,50,29,14.5),'',[26,55]);a('H','M29 33q4-5 11-5');a('g','M48 11v10M33 16l7 7M63 16l-7 7');
  if(idle)a('e','M36 41q12 7 24 0');
  else if(ch)a('e','M36 44q12-12 24 0');
  else{var rx=nd?13:lg?12:11,ry=nd?13:lg?5.5:11.5;a('h',spark(48,40.5,rx+4,ry+3.5),ec);a('E',spark(48,40.5,rx,ry),ec);a('q',cp(48,40.5,nd?3.2:2.4),ec);
    if(!sm){a('E',cp(30,40.5,2.2)+cp(66,40.5,2.2),ec)}}
  /* a mini figure (a moon, a chip) has no body: its model sits on a plate under the chin, so it is still named */
  if(mini){a('L',hexAt(48,70,17,13));a('t',GLYPH[f])}
  else{var L=w?[[17,80],'arml']:nd||ch?(ch?[[11,50],'arml']:[[15,76],'']):lg?[[19,82],'arml']:[[15,76],''],
      R=w?[[79,80],'armr']:nd||ch?[[85,50],'armr']:lg?[[80,78],'']:[[81,76],''];
    [L,R].forEach(function(h){a('Y',hexAt(h[0][0],h[0][1],sm?8.6:7.6,sm?8:7),h[1],[8,90])})}
  return P}
function botParts(model,state,mini,sm){sm=sm&&!mini;var f=fam(model),key=f+'|'+state+'|'+(mini?1:0)+(sm?'s':'');if(BP[key])return BP[key];var P=[];
  function a(k,d,c,y,big){P.push([k,d,c||'',y,big])}
  /* cheer: a turn has just finished. Both arms up with open hands, smiling eyes, a livelier flame; shown for about a second, then idle */
  if(isGem(f))return BP[key]=gemParts(a,P,f,state,mini,sm);
  var idle=state==='idle',w=state==='working',nd=state==='needs-input',lg=state==='long',ch=state==='cheer',fy=mini?69:86,fl=mini?(idle?8:15):idle?10:w?18:nd?14:ch?15:12,jc=w||ch||(mini&&lg)?'jet':'',ec=idle||ch?'':'eyes';
  a('F','M41 '+fy+'q7 '+(fl+4)+' 14 0z',jc,[fy,fy+(fl+4)/2]);a('f','M44.5 '+fy+'q3.5 '+fl+' 7 0z',jc);
  if(w&&!mini){a('K','M20 88h56l6 9H14z','',[88,97]);a('k','M20 88h56');a('j','M26 91h6M36 91h6M46 91h6M56 91h6M66 91h6')}
  a('N',mini?'M38 63h20l-3 7H41z':'M38 80h20l-3 7H41z');a('I','M48 17V9');a(idle?'Z':'p',cp(48,7.5,4.6));
  /* a small figure (a list row): the chest window is a dark plate over the whole torso and the nozzle, and the letter is drawn 2.3 times the size on it (botSvg) */
  if(!mini){a('S',rrp(26,59,44,25,12.5),'',[59,84]);a('L',sm?rrp(28,63.5,40,29.5,11):cp(48,72,8.5));if(GLYPH[f])a('T',GLYPH[f],'',0,sm);else a('E',cp(48,sm?79:72,sm?6:3));
    var R=w?[[70,68],[81,78],[63,87]]:nd?[[70,68],[90,71],[90,51]]:ch?[[70,68],[89,67],[92,48]]:lg?[[70,68],[79,80],[56,88]]:[[70,68],[81,74],[81,83]];
    if(!ch)ccArm(a,w?[[26,68],[15,78],[33,87]]:lg?[[26,68],[17,80],[40,88]]:[[26,68],[15,74],[15,83]],false,-1,w?'arml':'',sm);
    if(!nd&&!ch)ccArm(a,R,false,1,w?'armr':'',sm)}
  a('P',rrp(8,33,11,22,5.5)+rrp(77,33,11,22,5.5));a('S',rrp(16,15,64,50,24),'',[15,65]);a('V',rrp(24,24,48,31,15.5),'',[24,55]);a('H','M30 31q4-5 11-5');
  if(!mini&&(nd||ch))ccArm(a,R,true,1,'armr',sm);
  if(!mini&&ch)ccArm(a,[[26,68],[7,67],[4,48]],true,-1,'arml',sm);
  if(idle)a('e','M33 40q5.5 5 11 0M52 40q5.5 5 11 0');
  else if(ch)a('e','M32.5 42.5q5.5-7 11 0M52.5 42.5q5.5-7 11 0');
  else if(nd){a('h',cp(37,40,9.6)+cp(59,40,9.6),ec);a('E',cp(37,40,7)+cp(59,40,7),ec);if(!sm)a('r',cp(37,40,2.6)+cp(59,40,2.6),ec);a('q',cp(39.2,37.4,1.7)+cp(61.2,37.4,1.7),ec)}
  else if(lg){a('h',ep(38,40,7.4,5.8)+ep(58,40,7.4,5.8),ec);a('E',ep(38,40,5,3.4)+ep(58,40,5,3.4),ec);a('q',cp(39.4,38.6,1.1)+cp(59.4,38.6,1.1),ec)}
  else{a('h',ep(38,40,7.4,8.6)+ep(58,40,7.4,8.6),ec);a('E',ep(38,40,5,6.2)+ep(58,40,5,6.2),ec);a('q',cp(39.6,37.6,1.6)+cp(59.6,37.6,1.6),ec)}
  return BP[key]=P}
/* the gradients every figure shares, put in the page once (a 0 by 0 SVG): the shell, the visor, and per state the flame and the keyboard glow */
var GEMC=['#6fb4ff','#8f7bf2','#e07fb4'];
function ccDefs(){if(!document.body||document.getElementById('ccdefs'))return;
  function lg(id,c0,o0,c1,o1){return '<linearGradient id="'+id+'" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="'+c0+'" stop-opacity="'+o0+'"/><stop offset="1" stop-color="'+c1+'" stop-opacity="'+o1+'"/></linearGradient>'}
  var h='<svg id="ccdefs" width="0" height="0" style="position:absolute" aria-hidden="true" focusable="false"><defs>'+lg('ccS','#ffffff',1,'#c9d3e8',1)+lg('ccV','#1b2342',1,'#0a0f20',1)+'<linearGradient id="ccG" gradientUnits="userSpaceOnUse" x1="0" y1="8" x2="0" y2="90"><stop offset="0" stop-color="'+GEMC[0]+'"/><stop offset=".5" stop-color="'+GEMC[1]+'"/><stop offset="1" stop-color="'+GEMC[2]+'"/></linearGradient>';
  Object.keys(EYE).forEach(function(s){h+=lg('ccF'+s,EYE[s],1,EYE[s],0)+lg('ccK'+s,EYE[s],.5,EYE[s],0)});
  /* under <html>, not <body>: a loose child of the body is a 'page behind' the overlay manager must make inert */
  document.documentElement.insertAdjacentHTML('beforeend',h+'</defs></svg>')}
var BS={};
function botSvg(o){var st=EYE[o.state]?o.state:'idle',cv=o.cv||'accent',s=o.size||22,key=fam(o.model)+'|'+st+'|'+(o.mini?1:0)+'|'+cv+'|'+s+'|'+(o.faded?1:0);ccDefs();if(BS[key])return BS[key];
  /* 30 px and under (a list row): arms are stubs, the chest window is a dark plate over the torso and the nozzle, and the model's
     letter is drawn 2.3 times the size on it: 6 px tall with a 1.3 px stroke in a 26 px row at 1x (it was 1.4 times: under 4 px
     with a 0.8 px stroke, which nobody could read). Larger figures and the maps are unchanged. */
  var BIG=' transform="matrix(2.3 0 0 2.3 -62.4 -86.6)"';
  /* The parts that move (arms, eyes, flame) are each a small SVG of their own, stacked with the still ones in paint order:
     the browser then animates them as whole boxes on the compositor. Animating a shape INSIDE one SVG made
     Chromium lay the page out again on every frame (measured 17 Nov: 60 layouts a second, gone with this).
     Neighbouring parts of one class share a layer, so an idle figure is a single SVG and a typing one is six. */
  var P=botParts(o.model,st,o.mini,s<=30),pc='var(--'+cv+')',dk='color-mix(in srgb,var(--'+cv+') 62%,#000)',gm=isGem(fam(o.model)),vb=o.mini?(gm?'2 -4 92 92':'4 -6 88 88'):'-6 -4 108 108',runs=[];
  function paint(c){return c==='G'?'url(#ccG) '+GEMC[1]:c==='S'?'url(#ccS) #eef1f8':c==='V'?'url(#ccV) #10162c':c==='F'?'url(#ccF'+st+') var(--eye)':c==='K'?'url(#ccK'+st+') none':c==='P'?pc:c==='D'?dk:c==='E'?'var(--eye)':c}
  P.forEach(function(p){var k=CCK[p[0]],q='<path d="'+p[1]+'"'+(k[0]?' fill="'+paint(k[0])+'"':'')+(k[1]?' stroke="'+paint(k[1])+'" stroke-width="'+k[2]+'"':'')+(k[3]?' opacity="'+k[3]+'"':'')+(p[4]?BIG:p[0]==='t'?' transform="matrix(1.5 0 0 1.5 -24 -38)"':'')+'/>',r=runs[runs.length-1];
    if(r&&r[0]===p[2])r[1]+=q;else runs.push([p[2],q])});
  return BS[key]='<span class="bot '+(gm?'gem ':'')+st+(o.mini?' mini':'')+(o.faded?' faded':'')+'" style="width:'+s+'px;height:'+s+'px;--eye:'+EYE[st]+'" aria-hidden="true">'+
    runs.map(function(r,i){var c=((i?'bl ':'')+r[0]).trim();return '<svg'+(c?' class="'+c+'"':'')+' width="'+s+'" height="'+s+'" viewBox="'+vb+'" fill="none" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+r[1]+'</svg>'}).join('')+'</span>'}
/* each project wears its own colour (stable: a hash of its name picks one of six), so sessions tell apart on every map and list */
var PCOL=['#2dd4bf','#ff9f43','#a78bfa','#60a5fa','#f472b6','#a3e635'];
function pidx(n){var h=0;n=String(n||'');for(var i=0;i<n.length;i++)h=(h*31+n.charCodeAt(i))>>>0;return h%PCOL.length}
function pcv(s){return 'p'+pidx(s&&s.project)}
/* the page's title block in the header (0.134.0): Overview, or Session / Sessions / Group in the project's colour; a live line under it */
var PGK='';
function renderPg(){var el=document.getElementById('pgn');if(!el)return;var v=S.view,I=function(d){return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+d+'</svg>'},
  grid='<rect x="3.5" y="3.5" width="7" height="7" rx="1.6"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.6"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.6"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.6"/>',
  one='<rect x="3.5" y="4.5" width="17" height="12" rx="2.4"/><path d="M8 20.5h8M12 16.5v4"/>',many='<rect x="3" y="4" width="13" height="10" rx="2"/><path d="M8 18h8a2 2 0 0 0 2-2V9"/>';
  var name='Overview',ic=grid,cls='',pc='',sub='',k=S.kpi||{},n=(S.sessions||[]).length,nd=k.needs||0;
  if(!v){sub=n?n+' session'+(n===1?'':'s')+(nd?' \u00b7 <b>'+nd+' need'+(nd===1?'s':'')+' you</b>':k.working?' \u00b7 '+k.working+' working':''):'No live sessions'}
  else{cls=' ses';if(v.g&&!(v.p&&v.p.length)){name='Group';ic=many;sub=esc(title(v.g))+' \u00b7 '+n+' session'+(n===1?'':'s')}
    else if((v.p||[]).length===1){name='Session';ic=one;pc='--pc:var(--'+pcv({project:v.p[0]})+')';sub=esc(v.p[0])}
    else{name='Sessions';ic=many;sub=(v.p||[]).length+' projects'}}
  var inner='<span class="pgi">'+I(ic)+'</span><span class="pgx"><span class="pgn1">'+name+'</span><span class="pgn2">'+sub+'</span></span>',key=cls+'|'+pc+'|'+inner;
  document.documentElement.classList.toggle('crumbed',!!v);  /* 0.137.1: a session or group page names itself in the breadcrumb, so the title block steps aside */
  if(key===PGK)return;PGK=key;
  el.className='pgt'+cls;el.setAttribute('style',pc);el.innerHTML=inner;el.setAttribute('aria-label','You are on the '+name+' page');
  var rw=document.getElementById('pgrow');if(rw)rw.innerHTML='<div class="pgt'+cls+'" style="'+pc+'">'+inner+'</div>';
  if(!v)document.title='Overview \u00b7 Claude Control'}
function pcol(s){return PCOL[pidx(s&&s.project)]}
var LONG=60;
/* a long step: one tool call (not a helper launch) that has been running for a minute or more, or a shell
   command the registry reports. `open` false means the transcript shows that call already came back. */
function longOp(s){if(s.state!=='working')return null;var d=s.doing,t=now();
  if(d&&d.tool&&d.open!==false&&!/^(Agent|Task|SendMessage)$/.test(d.tool)&&t-d.ts>=LONG&&t-d.ts<21600)return{since:d.ts,what:toolName(d.tool)+(d.what?' · '+d.what:'')};
  if(s.reg==='shell'&&t-s.since>=LONG)return{since:s.since,what:'shell command'};return null}
function botState(s){return s.state==='needs-input'?'needs-input':s.state==='working'?(longOp(s)?'long':'working'):'idle'}
/* the cheer: when a turn finishes (working to idle) the figure throws both arms up and hops, once, for CHEER_MS. Set by take();
   never under reduced motion. figState is what the list and the map draw: 'cheer' for that moment, botState otherwise. */
var CHEER={},CHEER_MS=1200;
function cheerPh(id){var c=CHEER[id];if(!c)return -1;var p=(performance.now()-c)/CHEER_MS;if(p>=1||p<0){delete CHEER[id];return -1}return p}
function figState(s){return s.state==='idle'&&cheerPh(s.id)>=0?'cheer':botState(s)}
function waitIcon(s){return /permission/i.test(s.wait_what||'')?'perm':s.wait_what?'question':'need'}
function device(){return innerWidth<520?'phone':innerWidth<900?'fold':'laptop'}
var DEVSAY={phone:'phone',fold:'unfolded phone or tablet',laptop:'laptop or desktop'};

/* ---------- header ---------- */
var lastRx=Date.now(),mode=LIVE?'stream':'file';
function beat(){var b=$('beat');b.classList.remove('tick');void b.offsetWidth;b.classList.add('tick')}

/* 0.80.4: on a narrow screen, if the header would wrap (the owner's terminal and New project buttons), the wordmark gives way: the sun mark stays, every button keeps one row */
function fitHeader(){var h=document.querySelector('header');if(!h)return;h.classList.remove('tight','tiny','micro','nopg','nome');
  if(innerWidth>520){/* wide: only the page chip gives way, when the row is crowded (the Windows app's extra buttons, a theme's side rail) */
    var cr=function(){var hr=h.getBoundingClientRect().right,o=false;Array.prototype.forEach.call(h.children,function(c){if(c.hidden||!c.offsetWidth)return;if(c.getBoundingClientRect().right>hr+0.5)o=true});return o};
    if(cr()){h.classList.add('tiny');if(cr()){h.classList.add('micro');if(cr()){h.classList.add('nopg');if(cr())h.classList.add('nome')}}}return}
  var wr=function(){var top=null,w=false;Array.prototype.forEach.call(h.children,function(c){if(c.hidden||!c.offsetWidth)return;if(top===null)top=c.offsetTop;else if(c.offsetTop>top+12)w=true});return w};
  var wrapped=wr();
  if(wrapped)h.classList.add('tight');var sig=h.getBoundingClientRect().height;if(sig!==fitHdrH){fitHdrH=sig;try{fitSoon(true)}catch(e){}}}
var fitHdrH=0;
addEventListener('resize',fitHeader);addEventListener('load',function(){setTimeout(fitHeader,200)});
if(window.ResizeObserver){var _hw=0;new ResizeObserver(function(){var h=document.querySelector('header');if(h&&h.offsetWidth!==_hw){_hw=h.offsetWidth;fitHeader()}}).observe(document.documentElement)}
/* the header's own box is watched too (a button appearing, a name changing): the old 3 s poll stays only as a slow safety net */
(function(){var h=document.querySelector('header');if(h&&window.ResizeObserver)try{new ResizeObserver(function(){fitHeader()}).observe(h)}catch(e){}})();
(function(){var h=document.querySelector('header'),q=0;if(h&&window.MutationObserver)try{new MutationObserver(function(){if(q)return;q=requestAnimationFrame(function(){q=0;fitHeader()})}).observe(h,{childList:true,subtree:true,characterData:true,attributes:true,attributeFilter:['hidden']})}catch(e){}})();/* a count or button appearing in the header (the Secrets count arrives after the render) refits it at once */
setInterval(fitHeader,15000);
function renderLink(){var b=$('beat'),l=$('link');if(!LIVE){b.className='beat';l.innerHTML='snapshot <b>'+esc(fHMS.format(new Date(S.now*1000)))+'</b>';return}
  var age=(Date.now()-lastRx)/1000;var cls=age<8?'on':age<25?'late':'off';if(b.className.indexOf(cls)<0)b.className='beat '+cls;
  var pl=[];  /* 0.137.1: the "LIVE - N Pending" badge is gone (the owner: not needed); pendList() stays for a later home */
  l.classList.toggle('hide-s',cls==='on'&&!pl.length);  /* on a phone the lit mark says live; stale and offline still spell it out */
  /* healthy and nothing pending: a small green dot (the words stay for screen readers and the title); stale/offline keep words with an amber/red dot */
  var live=cls==='on'&&!pl.length,dot='<i class="ld '+cls+'" aria-hidden="true"></i>';
  var lh=cls==='on'?(pl.length?'<i class="ld late" aria-hidden="true"></i><span class="hide-s"><b>LIVE</b> - </span><span class="pend">'+pl.length+'<span class="hide-s"> Pending</span></span>':dot+'<span class="ldt"><b>LIVE</b> · '+(mode==='stream'?'push':'polling')+'</span>'):cls==='late'?dot+'<b>stale</b> · '+dur(age):dot+'<b>offline</b> · '+dur(age);
  l.classList.toggle('dot',live);
  l.classList.toggle('pending',!!pl.length);l.title=pl.length?pl.length+' change'+(pl.length>1?'s':'')+' not live yet: tap for what and how':live?'Live ('+(mode==='stream'?'push':'polling')+')':'';
  if(pl.length){l.setAttribute('role','button');l.tabIndex=0}else{l.removeAttribute('role');l.removeAttribute('tabindex');pendClose()}
  if(l.__h!==lh){l.__h=lh;l.innerHTML=lh}root.classList.toggle('offline',cls==='off')}
/* changes made here that the owner cannot see yet (board_pending.py): the pill turns amber and a tap lists them, each with its one command */
function pendList(){var p=S.pending||{},o=[],n;
  if(p.restart)o.push({t:'Claude Control code changed on disk: restart it to see it',c:'systemctl --user restart claude-board-web'});
  if((n=p.unpushed|0)>0)o.push({t:n+' commit'+(n>1?'s':'')+' not pushed to GitHub',c:'git push'});
  if((n=p.uncommitted|0)>0)o.push({t:n+' file'+(n>1?'s':'')+' changed but not committed',c:'git status'});
  (p.apps||[]).forEach(function(a){o.push({t:a.name+' '+a.repo+' in the repo, '+a.published+' published',c:(/Windows/.test(a.name)?'windows':'android-auto')+'/tools/publish'})});return o}
function pendClose(){var e=document.getElementById('pendpop');if(e)e.remove()}
function pendToggle(){if(document.getElementById('pendpop'))return pendClose();var l=$('link'),pl=pendList();if(!pl.length)return;
  var d=document.createElement('div');d.id='pendpop';d.setAttribute('role','dialog');d.setAttribute('aria-label','Changes not live yet');
  d.innerHTML='<b>Not live yet</b><ul>'+pl.map(function(x){return'<li>'+esc(x.t)+(x.c?'<code>'+esc(x.c)+'</code>':'')+'</li>'}).join('')+'</ul>';
  document.body.appendChild(d);var r=l.getBoundingClientRect();d.style.top=(r.bottom+6)+'px';d.style.right=Math.max(8,innerWidth-r.right)+'px'}
$('link').addEventListener('click',function(){pendToggle()});
$('link').addEventListener('keydown',function(e){if((e.key==='Enter'||e.key===' ')&&this.classList.contains('pending')){e.preventDefault();pendToggle()}if(e.key==='Escape')pendClose()});
document.addEventListener('click',function(e){if(!e.target.closest('#link,#pendpop'))pendClose()});
function renderClock(){var d=new Date(now()*1000);$('clock').innerHTML='<span class="hide-s hide-m">'+esc(fDay.format(d))+' · </span>'+esc(fHMS.format(d))}
function renderPower(){var p=S.power,el=$('power');if(!p){el.hidden=true;return}el.hidden=false;var t;
  if(p.hold)t='<b>awake hold</b> '+(p.until?dur(p.until-now())+' left':'no expiry');
  else if(p.verdict==='BUSY')t='<b>busy</b> · will not sleep';
  else t='<b>'+esc(String(p.verdict||'').toLowerCase())+'</b>'+(p.suspend_idle&&p.idle!=null?' · sleeps in '+dur(p.suspend_idle-p.idle):'');
  el.innerHTML='@@SHORT@@ · '+t}
function themeName(){return root.dataset.theme||'auto'}
function renderTheme(){document.querySelectorAll('[data-theme-now]').forEach(function(e){e.textContent=themeName()})}
/* 0.47.0: theme, text size, alerts and chime live in the menu (board_menu.py); these are their workings */
function setTheme(n){if(n==='auto')delete root.dataset.theme;else root.dataset.theme=n;store('board-theme',n);readColours();renderTheme();cardSig={};renderAll();try{document.dispatchEvent(new CustomEvent('board:theme'))}catch(e){}}
/* 24 Nov 2026: the STYLE (Default or Bridge, board_themes.py) is a second axis next to the mode above. boardStyle.set() (the early head script) swaps html[data-style] and loads the file; the choice is saved like the theme */
function styleName(){return window.boardStyle?window.boardStyle.get():'default'}
function setStyle(n){if(!window.boardStyle)return;window.boardStyle.set(n);store('board-style',n)}
document.addEventListener('board:style',function(){readColours();cardSig={};renderAll();try{document.dispatchEvent(new CustomEvent('board:theme'))}catch(e){}});
function cycleTheme(){setTheme({auto:'dark',dark:'light',light:'auto'}[themeName()])}
/* board text size: the menu's − / + / Reset; a two-finger pinch anywhere outside a terminal sets it too */
(function(){var hud=document.createElement('div');hud.id='zoomhud';hud.hidden=true;document.body.appendChild(hud);
  /* Alerts: a phone notification (Claude Control's own, via its service worker) when a session needs you,
     even with the app closed. On: asks permission, subscribes this device, sends a test. Off: unsubscribes. */
  function post(path,body){return window.boardApi(path,body,{plain:1})}  /* owner-only button; boardApi is the shared POST helper */
  function u8(k){var s=atob(k.replace(/-/g,'+').replace(/_/g,'/')+'==='.slice((k.length+3)%4));var a=new Uint8Array(s.length);for(var i=0;i<s.length;i++)a[i]=s.charCodeAt(i);return a}
  function alerts(btn,toggle){if(!btn)return;
    if(!('serviceWorker' in navigator)||!('PushManager' in window)||!('Notification' in window)){btn.textContent='Alerts: not here';btn.disabled=true;return}
    navigator.serviceWorker.ready.then(function(reg){return reg.pushManager.getSubscription().then(function(sub){
      if(!toggle){btn.textContent=sub&&Notification.permission==='granted'?'Alerts: on':'Alerts: off';return}
      btn.textContent='Alerts…';
      if(sub)return post('/api/control/push',{on:false,sub:sub.toJSON()}).then(function(){return sub.unsubscribe()}).then(function(){btn.textContent='Alerts: off'});
      return Notification.requestPermission().then(function(p){if(p!=='granted'){btn.textContent='Alerts: blocked';return}
        return fetch('/api/push/key').then(function(r){return r.json()}).then(function(k){return reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:u8(k.key)})})
          .then(function(s2){return post('/api/control/push',{on:true,sub:s2.toJSON()})}).then(function(j){
            if(!j.ok){btn.textContent='Alerts: failed';return}btn.textContent='Alerts: on';return post('/api/control/push-test',{})})})})})
      .catch(function(){btn.textContent='Alerts: failed'})}
  function cur(){return +store('board-zoom')||boardZoomDefault}
  function set(z){z=boardZoom(z);store('board-zoom',String(z));setTimeout(function(){window.dispatchEvent(new Event('resize'))},60);
    document.querySelectorAll('[data-zoom-now]').forEach(function(e){e.textContent=Math.round(z*100)+'%'});return z}
  function setChime(on){store('board-chime',on?'on':'off');if(on){chimeWake();chime()}}
  window.boardView={styleName:styleName,styles:function(){return window.boardStyle?window.boardStyle.list:[]},setStyle:function(n){vtRun(function(){setStyle(n)})},themeName:themeName,setTheme:function(n){vtRun(function(){setTheme(n)})},cycleTheme:function(){vtRun(cycleTheme)},
    zoom:cur,setZoom:set,zoomBy:function(d){return set(cur()+d)},zoomReset:function(){return set(boardZoomDefault)},zoomDefault:boardZoomDefault,
    alerts:alerts,chimeOn:chimeOn,setChime:setChime};
  var d0=0,z0=1,zt=1;function dist(t){return Math.hypot(t[0].clientX-t[1].clientX,t[0].clientY-t[1].clientY)}
  document.addEventListener('touchstart',function(e){if(e.touches.length===2){d0=dist(e.touches);z0=cur();zt=z0}},{passive:true,capture:true});
  document.addEventListener('touchmove',function(e){if(e.touches.length!==2||!d0)return;if(e.cancelable)e.preventDefault();
    zt=Math.round(Math.max(.8,Math.min(2,z0*dist(e.touches)/d0))*20)/20;hud.textContent='Text '+Math.round(zt*100)+'%';hud.hidden=false},{passive:false,capture:true});
  document.addEventListener('touchend',function(e){if(!d0||e.touches.length)return;d0=0;hud.hidden=true;if(zt!==z0)set(zt)},{capture:true})})();
/* a theme change inside a view transition when the page has one (board_next sets window.boardVT) */
function vtRun(f){if(window.boardVT)window.boardVT(f);else f()}
$('home').href=link(null);

/* ---------- KPI tiles and usage rings ---------- */
function setNum(id,v,text){var el=$(id).querySelector('.v');var t=text||String(v);if(el.textContent!==t){el.textContent=t;if(booted&&!RM){el.classList.remove('bump');void el.offsetWidth;el.classList.add('bump')}}}
function renderKpis(){var k=S.kpi,gm=0;(S.sessions||[]).forEach(function(s){(s.helpers||[]).forEach(function(h){if(isGem(fam(h.model)))gm++})});
  var hs=$('k-helpers-s');if(hs){var hl=gm?(k.helpers-gm)+' Claude \u00b7 '+gm+' Gemini':'subagents running now';if(hs.textContent!==hl)hs.textContent=hl}setNum('k-needs',k.needs);setNum('k-working',k.working);setNum('k-idle',k.idle);setNum('k-helpers',k.helpers);setNum('k-out',k.out_today,ktok(k.out_today));$('k-out').dataset.len=Math.min(6,ktok(k.out_today).length);  /* Orbit sizes a long figure down */
  $('k-needs').classList.toggle('alarm',k.needs>0);$('k-working').classList.toggle('lit',k.working>0);$('k-helpers').classList.toggle('lit',k.helpers>0);
  $('k-needs').querySelector('.s').textContent=k.needs?'waiting on you now':'nobody is blocked';
  try{document.dispatchEvent(new CustomEvent('board:kpi',{detail:{needs:k.needs,working:k.working,idle:k.idle}}))}catch(e){}
  var n=S.sessions.length;$('k-out').querySelector('.s').textContent='tokens since midnight';
  ['k-needs','k-working','k-idle','k-helpers','k-out'].forEach(function(id){var el=$(id),t=el.querySelector('.s').textContent;if(el.title!==t)el.title=t});  /* the subtitle stays readable where it is hidden (1250 px and under) */
  if(window.mxWork)window.mxWork(k.working,k.helpers)}
/* 0.102.4: pace. Used share against the share of the window already gone: below pace stays calm (no motion), level is plain, ahead turns amber then red and pulses faster the further ahead you are. Shared by the Overview rings and the session page chips */
function pace(pct,reset,far,col,left){var has=pct!=null,win=far?604800:18000,el=left==null?null:Math.max(0,Math.min(1,1-left/win)),pc=0,pt='';
  if(has&&el!=null&&el>0.03){var q=pct/(el*100);pc=q<0.8?0:q<1.1?1:q<1.4?2:q<2?3:4;pt=pc===0?'below pace: calm':pc===1?'on pace':pc===2?'a little ahead of pace':pc===3?'ahead of pace':'well ahead of pace';pt=' ('+pt+': '+Math.round(el*100)+'% of the window gone)'}
  if(has&&pc>=2&&col==='accent')col=pc>=4?'need':'warn';else if(has&&pc>=3&&col==='warn')col='need';
  return {pc:pc,pt:pt,col:col}}
function ring(label,pct,reset,far,stale){var r=17,c=2*Math.PI*r,has=pct!=null;var col=!has?'idle':pct>=90?'need':pct>=70?'warn':'accent';
  var left=reset?reset-now():null;
  var P=pace(pct,reset,far,col,left),pc=P.pc,pt=P.pt;col=P.col;
var when=left==null?'':left<=0?'resetting…':far?'resets '+fDH.format(new Date(reset*1000)):'resets in '+dur(left);
  return '<div class="ring pace'+pc+'" data-tip="'+esc(label+' usage limit'+(has?': '+Math.round(pct)+'% used, '+when+pt:': no reading')+(stale?' (reading is over 30 min old)':''))+'"><svg width="44" height="44" viewBox="0 0 46 46" aria-hidden="true"><circle class="trk" cx="23" cy="23" r="'+r+'"/><circle class="arc" cx="23" cy="23" r="'+r+'" transform="rotate(-90 23 23)" stroke="var(--'+col+')" stroke-dasharray="'+c.toFixed(1)+'" stroke-dashoffset="'+(c*(1-Math.min(100,pct||0)/100)).toFixed(1)+'"/><text x="23" y="23">'+(has?Math.round(pct)+'%':'–')+'</text></svg><div class="t"><b>'+label+(stale?' <span style="display:inline;color:var(--warn)">· old</span>':'')+'</b><span>'+(has?esc(when).replace(/^resets /,'<i class="rw" style="font-style:normal">resets </i>'):'no reading')+'</span></div></div>'}
var ringSig='',gaSig='';
/* the Google AI Pro tiles (13 Dec): Gemini's weekly quota beside Claude's rings, and the Colab compute units. Each shows only
   when its tool is installed (G.gemini, G.colab from board_gemini.summary); a host with neither has no tiles. */
function renderGoogle(){var G=S.gemini,a=$('k-gm'),b=$('k-cu');if(!a||!b)return;
  var w=G&&((G.quota||{}).windows||[]).filter(function(x){return x.window==='weekly'})[0],C=G&&G.compute;
  var sig=JSON.stringify([!!G,G&&G.gemini,w&&w.left_pct,w&&w.reset,C&&C.balance,C&&C.active,C&&C.rate,Math.floor(now()/60)]);if(sig===gaSig)return;gaSig=sig;
  var gem=!!(G&&G.gemini);a.hidden=!gem;b.hidden=!G||!C;a.parentNode.classList.toggle('ga',gem||!!C);if(!G)return;
  if(gem)a.innerHTML=ring('Gemini',w?100-w.left_pct:null,w&&w.reset,true,false);
  if(!C)return;var n=C.balance!=null?Math.round(C.balance):'\u2013',u=C.active?C.active+' GPU on':'idle';
  b.innerHTML='<div class="ring" data-tip="'+esc('Google compute units: '+n+' left, '+(C.active?C.active+' GPU running'+(C.rate!=null?' at '+C.rate+'/h':''):'no GPU running'))+'"><svg width="44" height="44" viewBox="0 0 46 46" aria-hidden="true"><circle class="trk" cx="23" cy="23" r="17"/><text x="23" y="23">'+n+'</text></svg><div class="t"><b>Colab</b><span>'+u+'</span></div></div>'}
function renderRings(){renderGoogle();var L=S.limits||{};var stale=L.record_age_sec!=null&&(L.record_age_sec+(now()-(L.at||now())))>1800;
  var sig=[L.fh_pct,L.sd_pct,Math.floor(now()/20),stale].join('|');if(sig===ringSig)return;ringSig=sig;
  $('k-fh').innerHTML=ring('5-hour',L.fh_pct,L.fh_reset,false,stale);$('k-sd').innerHTML=ring('Weekly',L.sd_pct,L.sd_reset,true,stale);if(window.mxRings)window.mxRings(L);
  if(SOLO)$('crumbr').innerHTML=useChip('5-hour',L.fh_pct,L.fh_reset,false,stale)+useChip('Weekly',L.sd_pct,L.sd_reset,true,stale)}
/* the same two readings as a chip each, for a page that has no tile row */
function useChip(label,pct,reset,far,stale){var r=7,c=2*Math.PI*r,has=pct!=null;var col=!has?'idle':pct>=90?'need':pct>=70?'warn':'accent';
  var left=reset?reset-now():null;var when=left==null?'':left<=0?'resetting…':far?'resets '+fDH.format(new Date(reset*1000)):'resets in '+dur(left);
  var P=pace(pct,reset,far,col,left);col=P.col;
  var sw=left==null?'':left<=0?'resetting…':'<span class="hide-m">'+(far?'resets ':'resets in ')+'</span>'+esc(far?fDH.format(new Date(reset*1000)):dur(left));
  return '<span class="chip use pace'+P.pc+'" data-tip="'+esc(label+' usage limit, all sessions'+(has?': '+Math.round(pct)+'% used, '+when+P.pt:': no reading')+(stale?' (reading is over 30 min old)':''))+'"><svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true"><circle class="trk" cx="10" cy="10" r="'+r+'"/><circle class="arc" cx="10" cy="10" r="'+r+'" transform="rotate(-90 10 10)" stroke="var(--'+col+')" stroke-dasharray="'+c.toFixed(1)+'" stroke-dashoffset="'+(c*(1-Math.min(100,pct||0)/100)).toFixed(1)+'"/></svg><b class="num"'+(col==='accent'||col==='idle'?'':' style="color:var(--'+col+')"')+'>'+(has?Math.round(pct)+'%':'–')+'</b>'+label.toLowerCase()+(stale?' <span style="color:var(--warn)">· old</span>':'')+(has&&sw?' · '+sw:'')+'</span>'}

/* ---------- sessions: compact rows (overview) and full cards ---------- */
var sel={},selMode=false;
function selList(){return Object.keys(sel).sort()}
/* multi-select (the owner, 21 Nov): a long press on a row (or the Select chip, or Space on the highlighted row) turns it on; while on, a tap toggles a row */
function toggleSel(p){selMode=true;if(sel[p])delete sel[p];else sel[p]=1;renderList()}
function selOff(){sel={};selMode=false;renderList()}
function selStart(p){selMode=true;if(p)sel[p]=1;renderList()}
function go(view){location.href=link(view)}
function sparkSvg(s){var t1=Math.floor(now()/300)*300+300,n=24,t0=t1-n*300,v=new Array(n).fill(0),mx=0;
  (s.spark||[]).forEach(function(p){var i=Math.floor((p[0]-t0)/300);if(i>=0&&i<n){v[i]+=p[1];if(v[i]>mx)mx=v[i]}});
  var o='<svg class="spark" viewBox="0 0 '+n*10+' 26" preserveAspectRatio="none" aria-hidden="true">';
  for(var i=0;i<n;i++){var h=mx?Math.max(v[i]?2:0,v[i]/mx*24):0;o+='<rect x="'+(i*10+1)+'" y="'+(26-h).toFixed(1)+'" width="8" height="'+h.toFixed(1)+'" rx="2" data-tip="'+esc(hm(t0+i*300)+'–'+hm(t0+i*300+300)+' · '+ktok(v[i])+' output tokens')+'"/>'}
  return o+'</svg>'}
function noTask(s){return s.src==='registry'?(s.reg==='shell'?'A shell command is running. ':'')+'Started before the baseline plugin; shows after a restart.':'No request yet'}
/* request timing: when the current or last request started and how long it took, beside the session's typical time */
function whenT(t){var d=new Date(t*1000);return d.toDateString()===new Date().toDateString()?hm(t):fDH.format(d)}
function turnPre(s){var t=s.turns||{};
  if(t.now_start!=null&&s.state!=='idle')return '<span class="tp">from '+whenT(t.now_start)+' · </span>';
  if(s.state==='idle'&&t.last_dur!=null)return '<span class="tp"><b>'+dur(t.last_dur)+'</b> @'+whenT(t.last_start)+' · </span>';return ''}
/* the owner's own note on a session (board_notes.py, owner only: a visitor's page has no notes to show) */
function noteOf(s){var N=window.boardNotes;return N&&N.text?N.text(s)||'':''}
function cardHtml(s){var st=STATE[s.state]||STATE.idle;
  var who=esc(s.display||s.project)+' · '+esc(s.who)+(s.live?' · live process':'');
  var head='<div class="r1">'+botSvg({state:figState(s),model:s.model,size:40,cv:pcv(s)})+'<span class="pill '+esc(s.state)+'"'+(SOLO?' title="'+who+'"':'')+'><i></i>'+st.t+' <span class="num" data-since="'+s.since+'"></span></span><span class="model">'+esc((s.model||'').replace('claude-',''))+'</span></div>'+
    '<h3 title="'+esc(s.project)+'"><a href="'+esc(link({p:[s.project]}))+'">'+nameHtml(s,!SOLO)+'</a></h3><div class="who">'+who+'</div>';
  var wait=s.state==='needs-input'?'<div class="wait">'+ico(waitIcon(s),'need',14)+' Waiting on you'+(s.wait_what?': '+esc(s.wait_what):'')+'</div>':'';
  /* one card for every view (a group's children too): a headline, the few lines worth a glance, the rest under Details */
  return soloCard(s,head,wait)}
/* One project's page: the same facts as the card above, in tiers. A headline, the few lines worth a glance, and
   the long tail under Details; which disclosures are open survives the card's redraws (openD). */
var openD={};
document.addEventListener('toggle',function(ev){var d=ev.target;if(d&&d.dataset&&d.dataset.d)openD[d.dataset.d]=d.open},true);
document.addEventListener('click',function(ev){var b=ev.target.closest&&ev.target.closest('[data-more]');if(!b)return;var d=b.closest('.cbody').querySelector('details.more');if(d){d.open=true;d.scrollIntoView({block:'nearest'})}});
function det(key,cls,sum,body,lab){return '<details class="'+cls+'" data-d="'+esc(key)+'"'+(openD[key]?' open':'')+'><summary'+(lab?' aria-label="'+esc(lab)+'"':'')+'>'+sum+'</summary>'+body+'</details>'}
/* a redraw replaces the buttons and disclosures inside a box: put the keyboard focus back on the same one */
function keepFocus(box,draw){var a=document.activeElement,k=a&&a!==box&&box.contains(a)?(a.dataset.more?['more',a.dataset.more]:a.tagName==='SUMMARY'&&a.parentNode.dataset.d?['d',a.parentNode.dataset.d]:null):null;draw();
  if(k)Array.prototype.some.call(box.querySelectorAll(k[0]==='more'?'[data-more]':'details[data-d]'),function(e){if((k[0]==='more'?e.dataset.more:e.dataset.d)!==k[1])return false;(k[0]==='more'?e:e.firstChild).focus({preventScroll:true});return true})}
/* a reply shown as one plain line: Markdown's marks would only be noise there */
function plainMd(t){return String(t||'').replace(/!?\[([^\]]*)\]\((?:[^()]|\([^()]*\))*\)/g,'$1').replace(/\*\*(\S[^*]*?)\*\*/g,'$1').replace(/~~(\S[^~]*?)~~/g,'$1').replace(/`([^`]+)`/g,'$1').replace(/^#{1,6}\s+/gm,'').replace(/(^|[\s(])([*_])(?=[A-Za-z])([^*_]*[^\s*_])\2(?=$|[\s).,;:!?])/g,'$1$3').replace(/\*\*(?=\S*…?$)/,'')}
function soloCard(s,head,wait){var lo=longOp(s),dt=doingText(s),cc=ctxColour(s),c=s.compact||{},p=s.progress,t=s.turns||{},o=head+wait,more='';
  var m=p&&/^(\d+)\/(\d+)$/.exec(p.step||''),done=p&&p.kind==='done';
  if(p){o+='<div class="hl">'+(done?'✓ ':'')+esc(p.text)+'</div>';
    if(m||(p.eta&&!done)){o+='<div class="prog">'+(m?'<b class="num">'+esc(p.step)+'</b>':'');
      if(m){var a=+m[1],b=Math.min(+m[2],12);o+='<div class="steps" role="img" aria-label="Step '+a+' of '+(+m[2])+'">';for(var i=1;i<=b;i++)o+='<i class="'+(done||i<a?'d':i===a?'c':'')+'"></i>';o+='</div>'}
      o+=(p.eta&&!done?'<span>ETA <b class="num">'+hm(p.eta)+'</b></span>':'')+'</div>'}
    more+='<div class="dl"><b>Asked</b>'+(s.task?esc(s.task):noTask(s))+'</div><div class="dl"><b>Progress</b>'+(m?'step '+esc(p.step)+' · ':'')+(p.eta&&!done?'ETA '+hm(p.eta)+' <span class="num" data-eta="'+p.eta+'"></span> · ':'')+'set <span class="num" data-since="'+p.set+'"></span> ago</div>'}
  else o+='<div class="task hl'+(s.task?'':' none')+'" title="What you last asked it (from its transcript)">'+(s.task?'<b class="tw">You asked</b> '+esc(s.task):noTask(s))+'</div>';
  if(lo)o+='<div class="nowl long" title="One step has been running this long">'+ico('long','warn',14)+' <b>Long step</b><span class="num" data-since="'+lo.since+'"></span> <span class="w">· '+esc(lo.what)+'</span></div>';
  else if(dt&&s.state==='working')o+='<div class="nowl one" title="The tool Claude is running right now"><b>Running</b>'+esc(dt)+'</div>';
  if(p&&s.task)o+='<div class="nowl one" title="What you last asked it: '+esc(s.task)+'"><b>You asked</b>'+esc(s.task)+'</div>';
  if(s.say&&s.say.text)o+='<div class="nowl" title="Claude’s latest reply in the transcript, shortened (never its private reasoning)"><b>Claude replied</b>'+esc(plainMd(s.say.text))+'</div>';
  /* context: one labelled gauge; compactions and tips are chips that open Details */
  var tips=compactNotes(s);
  o+='<div class="row cxr"><span>Context <b class="num">'+ktok(s.ctx_n)+'</b> <span title="Auto-compact fires at about '+ktok(ctxWin(s))+' for this session">/ '+ktok(ctxWin(s))+'</span>'+(ctxBand(s)?' · <span style="color:var(--'+cc+');font-weight:600">'+ctxWord(s)+'</span>':'')+'</span><span class="sp"></span>'+
    (c.busy?'<b style="color:var(--warn)">compacting…</b>':c.n?'<button type="button" class="cxchip" data-more="c" title="Compacted '+c.n+' time'+(c.n===1?'':'s')+' this session: details below" aria-label="Compacted '+c.n+' time'+(c.n===1?'':'s')+': show details">'+ico('compact','mut',12)+'<span class="num">'+c.n+'×</span></button>':'')+
    (tips?'<button type="button" class="cxchip tipc" data-more="t" title="A tip about this session’s context: details below" aria-label="A tip about this session’s context: show details">'+ico('question','warn',13)+'</button>':'')+'</div>'+
    '<div class="gauge'+(c.busy?' cmp':'')+'" data-tip="'+esc(ctxTip(s))+'">'+gaugeHtml(s)+'</div>';
  /* helpers: chips while there are one or two, one chip to open once there are more; a shared type is said once */
  var H=s.helpers;if(H.length){var same=H.every(function(h){return h.type===H[0].type}),fold=H.length>2,tok=0,chips='<div class="helpers">';
    H.forEach(function(h){tok+=h.tokens||0;chips+='<span class="hc" title="'+esc((h.what||h.type)+famTag(h.model))+'">'+botSvg({cv:hvar(h.type),state:h.stale?'idle':'working',model:h.model,mini:true,size:17,faded:h.stale})+(fold&&same?'':'<b>'+esc(h.type)+'</b>')+'<span class="num" data-since="'+h.start+'"></span>'+(h.stale?' ?':'')+(h.tokens?' · '+ktok(h.tokens):'')+'</span>'});chips+='</div>';
    o+=fold?det(s.id+':h','hg',botSvg({cv:same?hvar(H[0].type):'h2',state:'working',model:H[0].model,mini:true,size:17})+'<b class="num">'+H.length+'</b> '+(same?esc(H[0].type)+' ':'')+'helpers'+(tok?' · '+ktok(tok):''),chips):chips}
  o+=sparkSvg(s)+'<div class="row"><span>output · 2 h</span><span>today <b class="num">'+ktok(s.out_today)+'</b> · session <b class="num">'+ktok(s.out_n)+'</b></span></div>';
  if(t.now_start!=null&&s.state!=='idle')more='<div class="dl" title="This request: when it started and how long it has run (pauses waiting on you included)"><b>Request</b>started '+whenT(t.now_start)+' · running <span class="num" data-since="'+t.now_start+'"></span>'+(t.median?' · typical <b>'+dur(t.median)+'</b>':'')+'</div>'+more;
  else if(t.last_dur!=null)more='<div class="dl" title="The last finished request: how long Claude worked on it (time waiting on you not counted); typical is the median of its recent requests"><b>Last</b>worked <b class="num">'+dur(t.last_dur)+'</b> · started '+whenT(t.last_start)+(t.median?' · typical <b>'+dur(t.median)+'</b>':'')+'</div>'+more;
  more+='<div class="dl" title="Compactions this session, from its transcript'+(c.since!=null?'; the context has grown by '+ktok(c.since)+' since the last one':'')+'"><b>Compaction</b>'+compactLine(s)+'</div>'+tips;
  more+='<div class="dl"><b>Session</b>'+esc(s.display||s.project)+' · '+esc(s.who)+(s.live?' · live process':'')+'</div>';
  if(s.name&&s.name!==s.display)more+='<div class="dl"><b>Claude title</b>'+esc(s.name)+' (set when the session was started; not used as its name here)</div>';
  return o+det(s.id+':m','more','Details',more,S.sessions.length>1?'Details: '+s.label:'')}
function canEnd(s){return !!(window.boardControl&&window.boardControl.end)&&s.state==='idle'&&/^[A-Za-z0-9._-]{1,80}$/.test(String(s.tmux||'').split(':')[0])}
var ENDX='<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" aria-hidden="true"><path d="M12 3v8"/><path d="M17.66 6.6a8 8 0 1 1-11.32 0"/></svg>';/* power symbol (the owner, 17 Nov: more universal than an X) */
/* short distinct label for a group worktree: my-game--integrator -> MG › integrator (the full id stays in the title) */
function sl(s){if(s.renamed)return s.label;var m=/^([a-z0-9]+(?:-[a-z0-9]+)*)--(.+)$/.exec(s.project||'');if(!m)return s.label;var ini=m[1].split('-').map(function(w){return w.charAt(0).toUpperCase()}).join('');return s.label.slice(0,2)+ini+' › '+m[2]}
/* 0.106.0: ONE session name for everything that prints one (Sessions, Orbits, timeline, Live feed, Usage, Tower, palette): nm(s) is
   sl() without the baseline glyph, nameOfProject(id) finds the live session of a project id (so a rename shows at once) and
   else shortens the id the same way. Display only: ids, folders and keys never change. */
function nm(s){return sl(s).replace(/^[\u25c6\u00b7] /,'')}
function prettyId(p){var m=/^([a-z0-9]+(?:-[a-z0-9]+)*)--(.+)$/.exec(p||'');if(!m)return p||'';return m[1].split('-').map(function(w){return w.charAt(0).toUpperCase()}).join('')+' \u203a '+m[2]}
function nameOfProject(p){var hit=null;S.sessions.forEach(function(s){if(!hit&&s.project===p)hit=s});return hit?nm(hit):prettyId(p)}
function rowHtml(s){var st=STATE[s.state]||STATE.idle,p=s.progress,m=p&&/^(\d+)\/(\d+)$/.exec(p.step||'');
  var dt=s.state==='working'?doingText(s):'';
  var lo=longOp(s),pre=s.state==='needs-input'?ico(waitIcon(s),'need',12)+' ':lo?'<span class="lo">'+ico('long','warn',12)+' <span class="num" data-since="'+lo.since+'"></span> · </span>':'';
  var line=s.state==='needs-input'?'Waiting on you'+(s.wait_what?': '+s.wait_what:''):lo?lo.what:dt?'▸ '+dt:(s.task||(s.src==='registry'?(s.reg==='shell'?'shell command running · ':'')+'no hook data until it restarts':'no request yet'));
  var prog=p&&p.kind!=='done'&&s.state!=='needs-input'?'<b style="color:var(--accent-t,var(--accent));font-weight:600">'+(m?'step '+esc(p.step)+' ':'')+(p.eta?'ETA '+hm(p.eta)+' ':'')+'</b>· ':'';
  /* two parts, step/ETA/start then tool or wait text: a desktop's narrow list gives the second its own full-width line (board_next.py) */
  var head=(prog+turnPre(s)).replace(/( ?\u00b7 )(<\/span>)?$/,'<i class="sep">$1</i>$2');
  var hd='';s.helpers.slice(0,5).forEach(function(h){hd+='<i class="hd" title="'+esc(h.type+famTag(h.model))+'">'+botSvg({cv:hvar(h.type),state:h.stale?'idle':'working',model:h.model,mini:true,size:14,faded:h.stale})+'</i>'});
  return '<span class="dot">'+botSvg({state:figState(s),model:s.model,size:26,cv:pcv(s)})+'<span class="ck" aria-hidden="true">✓</span></span><span class="n" title="'+esc(s.project)+'">'+nameHtml(s,true)+'</span><span class="st" title="'+st.t+'"><span class="sw">'+st.t+' </span><span class="num" data-since="'+s.since+'"></span></span>'+
    (canEnd(s)?'<button class="endx" type="button" title="End this session (/exit): checks it is idle first; its conversation is kept" aria-label="End '+esc(s.label)+'">'+ENDX+'</button>':'')+
    '<span class="t" title="'+esc(s.task||'')+'"><span class="sl1">'+head+'</span><span class="sl2">'+pre+esc(turnPre(s)&&line==='no request yet'?'its last request':line)+'</span></span><span class="m">'+hd+(s.helpers.length?'<span class="num">'+s.helpers.length+'</span>':'')+'<span class="mg'+(s.compact&&s.compact.busy?' cmp':'')+'" title="'+esc(ctxSay(s)+(s.compact&&s.compact.n?' · compacted '+s.compact.n+'×':''))+'">'+gaugeHtml(s)+'</span><span class="num"'+(ctxBand(s)?' style="color:var(--'+ctxColour(s)+');font-weight:600"':'')+' title="'+esc(ctxSay(s))+'">'+ktok(s.ctx_n)+'</span></span>'+
    (noteOf(s)?'<span class="un" title="Your note: '+esc(noteOf(s))+'">✎ '+esc(noteOf(s))+'</span>':'')}
var cardSig={};
function keyed(box,tag,cls,html,wantFlip){var seen={},first={};
  if(wantFlip){var have=[];Array.prototype.forEach.call(box.children,function(el){if(el.dataset.id)have.push(el.dataset.id)});
    wantFlip=have.length>0&&have.join('\n')!==S.sessions.map(function(s){return s.id}).join('\n')}
  if(wantFlip&&!RM)Array.prototype.forEach.call(box.children,function(el){if(el.dataset.id)first[el.dataset.id]=el.getBoundingClientRect()});
  Array.prototype.slice.call(box.children).forEach(function(el){if(!el.dataset.id)el.remove()});
  S.sessions.forEach(function(s,i){var el=null;Array.prototype.forEach.call(box.children,function(c){if(c.dataset.id===s.id)el=c});
    if(!el){el=document.createElement(tag);el.dataset.id=s.id;cardSig[cls+s.id]='';if(booted&&!RM){el.__new=1;setTimeout(function(){el.classList.remove('enter')},700)}}
    var sig=JSON.stringify([s.state,s.since,s.task,s.ctx_n,s.out_n,s.out_today,s.model,s.helpers,s.progress,s.handoff,s.spark&&s.spark.slice(-3),Math.floor(now()/300),!!sel[s.project],selMode,s.wait_what,s.doing&&s.doing.ts,s.say&&s.say.ts,!!longOp(s),s.compact,s.ctx_window,s.turns,canEnd(s),noteOf(s),figState(s)==='cheer']);
    if(sig!==cardSig[cls+s.id]){cardSig[cls+s.id]=sig;el.className=cls+(SOLO&&cls==='card'?' panel'+(el.classList.contains('cc')?' cc':''):'')+' '+s.state+(el.__new?' enter':'')+(el.classList.contains('kb')?' kb':'')+(sel[s.project]?' sel':'')+(selMode?' selmode':'');el.__new=0;el.style.setProperty('--ph',(-performance.now()/1000).toFixed(2)+'s');el.dataset.project=s.project;
      if(cls==='card'){/* the body is redrawn; the slot under it is left alone, so controls added there keep their state */
        if(!el.firstChild){/* 0.112.0: on a session's page the card is a panel with the same header as Live feed and Helpers (SESSION, a chevron, a one-line summary when folded) */
          el.innerHTML=(SOLO?'<div class="ph"><h2>Session</h2></div>':'')+'<div class="cbody"></div><div class="slot" data-slot="session-actions"></div>';if(SOLO)el.id='p-session';var sl=el.lastChild;sl.dataset.session=s.id;sl.dataset.project=s.project;sl.dataset.tmux=s.tmux||'';
          try{document.dispatchEvent(new CustomEvent('board:session-card',{detail:{slot:sl,session:s}}))}catch(e){}}
        var cb=el.querySelector(':scope>.cbody');keepFocus(cb,function(){cb.innerHTML=html(s)});try{window.boardCollapse&&boardCollapse.scan()}catch(e){}}
      else el.innerHTML=html(s)}
    if(box.children[i]!==el)box.insertBefore(el,box.children[i]||null);seen[s.id]=1});
  Array.prototype.slice.call(box.children).forEach(function(el){if(!seen[el.dataset.id]){delete cardSig[cls+el.dataset.id];if(window.mxLeave)window.mxLeave(el);el.remove()}});
  if(wantFlip&&!RM)Array.prototype.forEach.call(box.children,function(el){var a=first[el.dataset.id];if(!a)return;var b=el.getBoundingClientRect(),dx=a.left-b.left,dy=a.top-b.top;if(!dx&&!dy)return;
    if(el.animate){el.animate([{transform:'translate('+dx+'px,'+dy+'px)'},{transform:'none'}],{duration:520,easing:'cubic-bezier(.2,.8,.2,1)'});return}
    el.style.transition='none';el.style.transform='translate('+dx+'px,'+dy+'px)';requestAnimationFrame(function(){el.style.transition='transform .55s cubic-bezier(.2,.8,.2,1)';el.style.transform=''})})}
/* the one empty state: CC, what is empty, one line of help and one action (the action only where this viewer has it) */
function noSessions(){var c=window.boardControl;return '<div class="empty none"><img src="/pwa/cc-idle.svg" alt="" width="56" height="56"><b>No live sessions</b><span class="eh">A session on @@HOST@@ shows here as soon as it starts.</span>'+
  (c&&c.openPicker?'<button class="chip" type="button" data-opensession>Open a session</button>':'<a class="chip" href="?demo=1">See it with demo data</a>')+'</div>'}
document.addEventListener('click',function(e){var t=e.target.closest&&e.target.closest('[data-opensession]');if(t&&window.boardControl)window.boardControl.openPicker()});
function wideCards(){return !DV&&innerWidth>=2200}
function renderList(){
  if(DV){var box=$('cards');if(!S.sessions.length){box.innerHTML='<div class="panel empty">No live session in this view right now.</div>';cardSig={}}else keyed(box,'article','card',cardHtml,true);tick();return}
  var lb=$('listb'),cards=wideCards(),inner=lb.firstElementChild;
  if(!inner||inner.dataset.kind!==(cards?'c':'r')){lb.innerHTML='<div data-kind="'+(cards?'c':'r')+'"'+(cards?' class="cards"':'')+'></div>';inner=lb.firstElementChild;cardSig={}}
  if(!S.sessions.length){var no=noSessions();if(inner.dataset.no!==no){inner.dataset.no=no;inner.innerHTML=no}}
  else{delete inner.dataset.no;keyed(inner,cards?'article':'div',cards?'card':'srow',cards?cardHtml:rowHtml,true)}
  var g=Object.keys(S.groups||{}),h='';g.forEach(function(k){h+='<a class="chip" href="'+esc(link({g:k}))+'" title="Open every '+esc(k)+' session as one view">'+esc(title(k))+' · '+S.groups[k]+'</a> '});
  if($('listhint').dataset.h!==h){$('listhint').dataset.h=h;$('listhint').innerHTML=h}
  var n=selList().length,sa=$('selact');
  $('selbar').innerHTML=S.sessions.length?(selMode?'<button class="chip selgo on" type="button" id="clearsel">Done</button>':'<button class="chip selgo" type="button" id="selgo" aria-label="Select sessions" title="Select several sessions to open them together (or long-press a row)"><svg class="selic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="4" y="4" width="16" height="16" rx="3"/><path d="M8.5 12.2l2.4 2.4 4.6-5"/></svg>Select</button>'):'';
  sa.hidden=!selMode;if(selMode)sa.innerHTML='<span class="selct" role="status">'+(n?n+' selected':'Tap sessions to select them')+'</span>'+(n?'<a class="chip" id="opensel" href="'+esc(link({p:selList()}))+'"><b>Open '+(n>1?n+' as a view':'it')+'</b></a>':'')+'<button class="chip" type="button" id="clearsel2">Done</button>';
  tick()}
$('listb').addEventListener('click',function(ev){var xb=ev.target.closest('.endx');if(xb){ev.preventDefault();ev.stopPropagation();endAt(xb.closest('[data-id]').dataset.id);return}
  var row=ev.target.closest('[data-project]');if(!row)return;var p=row.dataset.project;
  if(Date.now()<lpAt+700){ev.preventDefault();return}  /* the tap that ends a long press is not a tap */
  if(selMode||ev.shiftKey||ev.ctrlKey||ev.metaKey){ev.preventDefault();toggleSel(p);return}
  if(ev.target.closest('a'))return;if(row.classList.contains('srow'))go({p:[p]})});
document.addEventListener('click',function(ev){var b=ev.target.closest&&ev.target.closest('#clearsel,#clearsel2,#selgo');if(!b)return;if(b.id==='selgo')selStart();else selOff()});
document.addEventListener('keydown',function(ev){if(ev.key==='Escape'&&selMode&&!document.querySelector('.es-menu:not([hidden]),.ctl-modal,#focus:not([hidden])')){selOff()}});
/* a long press on a row starts multi-select. Where the owner's controls exist the row menu (board_end.py) takes the press and offers Select; a visitor has no menu, so the press itself starts it. */
var lpAt=0;
(function(){var tm=0,x0=0,y0=0,r0=null,lb=$('listb');
  lb.addEventListener('touchstart',function(ev){clearTimeout(tm);var row=ev.touches.length===1&&ev.target.closest('[data-project]');if(!row||window.boardControl||ev.target.closest('a'))return;
    x0=ev.touches[0].clientX;y0=ev.touches[0].clientY;r0=row;tm=setTimeout(function(){lpAt=Date.now();try{navigator.vibrate&&navigator.vibrate(14)}catch(e){}if(!selMode)selStart(r0.dataset.project);else toggleSel(r0.dataset.project)},520)},{passive:true});
  lb.addEventListener('touchmove',function(ev){var t=ev.touches[0];if(t&&(Math.abs(t.clientX-x0)>10||Math.abs(t.clientY-y0)>10))clearTimeout(tm)},{passive:true});
  ['touchend','touchcancel'].forEach(function(n){lb.addEventListener(n,function(){clearTimeout(tm)},{passive:true})});
  lb.addEventListener('contextmenu',function(ev){if(window.boardControl||!ev.target.closest('.srow'))return;ev.preventDefault()})})();
/* once a second: only a figure that actually changed is written (most read in minutes, so most writes were no-ops
   that still dirtied the layout) */
function tick(){var t=now();each('[data-since]',function(el){var v=dur(t-(+el.dataset.since));if(el.textContent!==v)el.textContent=v});
  each('[data-eta]',function(el){var d=(+el.dataset.eta)-t,v=d>=0?'(in '+dur(d)+')':'('+dur(-d)+' over)';if(el.textContent!==v)el.textContent=v})}

/* ---------- live feed ---------- */
var KIND={ask:'accent',need:'need',stop:'idle',inject:'mut',start:'mut',end:'mut',handoff:'warn',progress:'accent',done:'work',msg:'accent',result:'work',spawn:'mut',compact:'warn'};
var FEEDIC={ask:['ask','accent'],stop:['stop','idle'],inject:['inject','mut'],start:['start','mut'],end:['end','mut'],handoff:['handoff','warn'],progress:['broadcast','accent'],done:['done','work'],spawn:['drone','mut']};
function feedIcon(e){var k=e.kind,bad=e.ok===0,z=15;
  if(k==='compact')return ico('compact',e.trigger==='manual'?'accent':'warn',z);
  var gi=/^Gemini /.test(e.atype);if(k==='hstart')return ico(gi?'gem':'drone',hvar(e.atype),z);if(k==='hstop')return ico(gi?'gemdone':'dronedone',hvar(e.atype),z);
  if(k==='msg')return bad?ico('error','need',z):ico('msg','accent',z);if(k==='result')return bad?ico('error','need',z):ico('result','work',z);
  if(k==='need')return ico(/permission/i.test(e.text)?'perm':/question|\?/i.test(e.text)?'question':'need','need',z);
  var m=FEEDIC[k]||['stop','mut'];return ico(m[0],m[1],z)}
var feedSeen=null;
/* 0.92.0: each feed item links to its session, whose page opens its terminal. An item about a moment older than FEED_OLD
   seconds is not on the live screen any more: its link carries &at=<time>, and the session page opens the terminal's History
   at that message (board_control termAt) with the spot highlighted. */
var FEED_OLD=600;
function feedOld(e){return !!(e&&e.ts&&now()-e.ts>FEED_OLD)}
function feedHref(e){var h=link({p:[e.project]});if(!feedOld(e))return h;return (h==='./'?'?':h+'&')+'at='+Math.floor(e.ts)}
function feedOpen(ts){var c=window.boardControl,s=S.sessions[0],t=String((s&&s.tmux)||'').split(':')[0];
  if(!c||!c.term||!/^[A-Za-z0-9._-]{1,80}$/.test(t))return false;
  if(ts&&now()-ts>FEED_OLD&&c.termAt)c.termAt(t,ts);else c.term(t);return true}
(function(){var ul=$('feed');if(!ul)return;ul.addEventListener('click',function(ev){var a=ev.target.closest&&ev.target.closest('a.feed-l[data-ts]');if(!a||ev.ctrlKey||ev.metaKey||ev.shiftKey||ev.button)return;
  if(window.__wall)return ev.preventDefault();if(SOLO){if(feedOpen(+a.dataset.ts))ev.preventDefault()}else a.href=feedHref({project:a.dataset.p,ts:+a.dataset.ts})})})();
(function(){var at=+U.get('at');if(!SOLO||!(at>0)||window.__wall)return;var done=0;
  function go(){if(done)return;if(feedOpen(at))done=1}
  document.addEventListener('board:control-ready',function(){setTimeout(go,300)});if(window.boardControl)go()})();
function renderFeed(){var ul=$('feed');var ev=S.events||[];$('feedhint').textContent='';
  if(!ev.length){ul.innerHTML='<li class="empty" style="display:block;text-align:center"><img src="/pwa/cc-idle.svg" alt="" width="40" height="40" style="display:block;margin:0 auto 4px">Nothing yet.</li>';feedSeen={};return}
  var fresh=feedSeen||{},next={},o='',cap=DV?150:40;
  ev.slice(0,cap).forEach(function(e){next[e.id]=1;
    o+='<li class="k-'+esc(e.kind)+(feedSeen&&!fresh[e.id]?' new':'')+'"><time class="num">'+hm(e.ts)+'</time><span class="ic">'+feedIcon(e)+'</span><span>'+(SOLO?'<a class="x feed-l" data-ts="'+(+e.ts||0)+'" href="'+esc(feedHref(e))+'" title="Open this session&#39;s terminal'+(feedOld(e)?', at this moment in its history':'')+'">'+esc(e.text)+'</a>':'<a class="p feed-l" data-ts="'+(+e.ts||0)+'" data-p="'+esc(e.project)+'" href="'+esc(feedHref(e))+'" title="Open this session&#39;s terminal'+(feedOld(e)?', at this moment in its history':'')+'">'+esc(nameOfProject(e.project))+'</a> <span class="x">· '+esc(e.text)+'</span>')+'</span></li>'});
  var sig=ev.slice(0,cap).map(function(e){return e.id+'\u0001'+nameOfProject(e.project)}).join();if(ul.dataset.sig!==sig){ul.dataset.sig=sig;ul.innerHTML=o}
  feedSeen=next}

/* ---------- constellation (canvas) ---------- */
var cv=$('sky'),g=cv.getContext('2d'),orbs={},parts=[],rings=[],squash=[],skyW=0,skyH=0,skyVisible=true,skyCompact=false;
function layoutSky(){var box=$('skyb'),W=box.clientWidth,H=box.clientHeight,n=S.sessions.length;if(W<40||H<40)return;
  if(W!==skyW||H!==skyH){skyW=W;skyH=H;var d=Math.min(window.devicePixelRatio||1,window.__dprCap||2);cv.width=Math.round(W*d);cv.height=Math.round(H*d);g.setTransform(d,0,0,d,0,0)}
  /* "You" has a band of its own along the bottom, centred under the sessions it talks to, so it never sits
     on a session's name whatever the size of the screen (the owner, 16 Nov); the sessions lay out above it */
  H=Math.max(40,H-(YOU_BAND||46));
  /* pick the column count that lets the orbs be largest in the space there is */
  var LB=SOLO&&n===1?80:60,best={k:0,cols:1};for(var c=1;c<=Math.max(1,n);c++){var r=Math.ceil(n/c),k=Math.min((W/c-8)/192,(H/r-LB)/178);if(k>best.k)best={k:k,cols:c}}
  /* a phone's map with more sessions than it can show at full dress (they came out a third of a size, on top of each other, under
     their own speech bubbles): the compact map. Rows of small figures with the name alone under each, and no bubbles; what
     each one is doing is on the Now tab. */
  skyCompact=!SOLO&&n>1&&W<420&&best.k<0.5;
  if(skyCompact){LB=20;best={k:0,cols:1};var anyH=S.sessions.some(function(s){return s.helpers.length>0}),fw=skyMode==='office'?(anyH?206:138):150,fh=skyMode==='office'?120:132;
    for(c=1;c<=n;c++){r=Math.ceil(n/c);k=Math.min((W/c-4)/fw,(H/r-LB)/fh);if(k>best.k)best={k:k,cols:c}}}
  var k=skyCompact?Math.max(0.3,Math.min(0.8,best.k)):Math.max(0.34,Math.min(SOLO&&n===1?2.6:W>1000?1.6:1.3,best.k)),cols=best.cols,rows=Math.max(1,Math.ceil(n/cols)),ch=Math.min(H/rows,178*k+LB+24),spare=Math.max(0,H-rows*ch),
    /* spare height goes above the top row first (up to 46 px): that is where its speech bubbles stack */
    y0=SOLO||skyCompact?spare/2:Math.min(spare,Math.max(spare/2,46));
  var live={};S.sessions.slice().sort(function(a,b){return (b.state==='needs-input')-(a.state==='needs-input')||(a.project<b.project?-1:a.project>b.project?1:0)}).forEach(function(s,i){
    var row=Math.floor(i/cols),inRow=Math.min(cols,n-row*cols),col=i-row*cols,cw=Math.min(W/inRow,300*Math.max(k,.8));
    var tx=W/2+(col-(inRow-1)/2)*cw,ty=skyCompact?y0+row*ch+3+(ch-LB)*0.52:y0+row*ch+26+(ch-LB)*0.47,o=orbs[s.id];
    if(!o)o=orbs[s.id]={x:tx,y:ty,h:{}};
    o.tx=tx;o.ty=ty;o.s=s;o.k=k;o.r=(20+26*Math.sqrt(ctxFrac(s)))*k;o.cw=cw;o.ch=ch;o.lab=(ch-LB)*0.53+13;o.top=y0+row*ch+13;o.row=row;live[s.id]=1;
    var hl={};s.helpers.forEach(function(h,j){var m=o.h[h.aid];if(!m)m=o.h[h.aid]={a:Math.random()*6.283,born:performance.now()};m.d=h;m.lane=j%3;m.n=j;hl[h.aid]=1});
    Object.keys(o.h).forEach(function(a){if(!hl[a]){o.gone=o.gone||{};o.gone[a]=o.h[a];delete o.h[a]}})});
  Object.keys(orbs).forEach(function(id){if(!live[id])delete orbs[id]});
  /* Room for speech. A row whose figures stand close under the top of the map (one row at 1280 x 800 once the "needs you" bar
     is up: the map is short and no height is spare) moves down into the space its cell keeps free under the names, as far
     as that goes, until two bubbles can stack above the figures (86 px: two of two lines each). */
  if(!SOLO&&!skyCompact){var rw={};Object.keys(orbs).forEach(function(id){var o=orbs[id],nh=Object.keys(o.h).length,e=skyMode==='office'?60*o.k:o.r+10*o.k+(nh?(19+Math.min(2,nh-1)*11)*o.k+8:0),q=rw[o.row]||(rw[o.row]={e:0,n:0,up:0});
      q.e=Math.max(q.e,e);q.up=Math.max(q.up,skyMode==='office'?73*o.k+3:e);q.n=Math.max(q.n||0,(o.two?13:0)+(noteOf(o.s)?15:0))});
    Object.keys(orbs).forEach(function(id){var o=orbs[id],q=rw[o.row],cell=y0+o.row*ch,slack=cell+ch-4-(o.ty+Math.round(q.e+16)+19+q.n),d=Math.max(0,Math.min(slack,86-(o.ty-q.up-(o.row?cell:0))));
      o.ty+=d;o.top+=d})}}
function moonPos(o,m,t){var rad=o.r+(19+m.lane*11)*o.k,a=RM?(-1.57+m.n*1.05):m.a+t*(0.55-m.lane*0.12);return{x:o.x+Math.cos(a)*rad,y:o.y+Math.sin(a)*rad,a:a,rad:rad}}
function moonR(h,k){return Math.max(3,Math.min(9,4+Math.sqrt((h.tokens||0)/1000)*0.55)*Math.max(k,.6))}
function clip(text,max){if(g.measureText(text).width<=max)return text;while(text.length>2&&g.measureText(text+'…').width>max)text=text.slice(0,-1);return text+'…'}
var FONT='ui-sans-serif,system-ui,sans-serif';
function drawSky(ms){var t=ms/1000,W=skyW,H=skyH;g.clearRect(0,0,W,H);BQ=[];
  if(!S.sessions.length){g.textAlign='center';g.textBaseline='middle';g.fillStyle=C.mut;g.font='13px '+FONT;var cs=Math.min(64,Math.max(0,H-60));if(cs>=30)drawBot(W/2,H/2-8,cs,{col:PCOL[0],state:'idle',model:'',seed:0,alpha:.78},t);g.fillText('No live sessions',W/2,H/2+(cs>=30?cs*0.62:0));return}
  var ids=Object.keys(orbs),groups={};
  ids.forEach(function(id){var o=orbs[id];if(RM){o.x=o.tx;o.y=o.ty}else{o.x+=(o.tx-o.x)*0.12;o.y+=(o.ty-o.y)*0.12}
    var gp=o.s.project.split('--');if(gp.length>1)(groups[gp[0]]=groups[gp[0]]||[]).push(o)});
  /* dashed link: sessions of one project group that sit side by side */
  g.lineWidth=1;g.setLineDash([3,5]);g.strokeStyle=rgba(C.mut,.55);
  Object.keys(groups).forEach(function(k){var a=groups[k].sort(function(p,q){return p.row-q.row||p.tx-q.tx});for(var i=1;i<a.length;i++){if(a[i].row!==a[i-1].row)continue;g.beginPath();var fy=skyMode==='office'?26*a[i].k:0;g.moveTo(a[i-1].x+a[i-1].r+4,a[i-1].y+fy);g.lineTo(a[i].x-a[i].r-4,a[i].y+fy);g.stroke()}});
  g.setLineDash([]);
  drawArcs();drawYou(t);
  ids.forEach(function(id){var o=orbs[id],s=o.s,st=STATE[s.state]||STATE.idle,col=C[st.c],r=o.r,x=o.x,y=o.y,k=o.k;
    if(skyMode==='office'){drawDesk(o,t)}else{
    var breathe=RM?0.5:(s.state==='needs-input'?0.5+0.5*Math.sin(t*4):s.state==='working'?0.5+0.5*Math.sin(t*1.6):0.25);
    var halo=g.createRadialGradient(x,y,r*0.6,x,y,r+26*k);halo.addColorStop(0,rgba(col,s.state==='idle'?0.10:0.20+0.22*breathe));halo.addColorStop(1,rgba(col,0));
    g.fillStyle=halo;g.beginPath();g.arc(x,y,r+26*k,0,6.283);g.fill();
    if(s.state==='needs-input'&&!RM){for(var i=0;i<2;i++){var ph=(t*0.6+i*0.5)%1;g.strokeStyle=rgba(col,(1-ph)*0.7);g.lineWidth=2;g.beginPath();g.arc(x,y,r+4+ph*30*k,0,6.283);g.stroke()}}
    if(sel[s.project]){g.strokeStyle=C.accent;g.lineWidth=2;g.setLineDash([5,4]);g.beginPath();g.arc(x,y,r+14*k,0,6.283);g.stroke();g.setLineDash([])}
    var body=g.createRadialGradient(x-r*0.35,y-r*0.4,r*0.1,x,y,r);body.addColorStop(0,C.panel2);body.addColorStop(1,C.bg2);
    g.fillStyle=body;g.beginPath();g.arc(x,y,r,0,6.283);g.fill();
    if(s.state==='needs-input'){g.fillStyle=rgba(col,0.16+0.10*breathe);g.beginPath();g.arc(x,y,r,0,6.283);g.fill()}
    var lw=Math.max(2.5,4*k);g.lineWidth=lw;g.strokeStyle=C.line;g.beginPath();g.arc(x,y,r,0,6.283);g.stroke();
    var f=ctxFrac(s);if(f>0){g.strokeStyle=g.createConicGradient?ctxGrad(s,function(){return g.createConicGradient(-1.5708,x,y)}):C[ctxColour(s)];g.lineCap='round';g.beginPath();g.arc(x,y,r,-1.5708,-1.5708+f*6.283);g.stroke();g.lineCap='butt'}
    ctxMarks(s).forEach(function(m){var a=-1.5708+m[0]*6.283,e=m[1]?lw*1.9:lw;g.strokeStyle=m[1]?C.fg:C.mut;g.lineWidth=m[1]?2.4:1.5;g.beginPath();g.moveTo(x+Math.cos(a)*(r-e),y+Math.sin(a)*(r-e));g.lineTo(x+Math.cos(a)*(r+e),y+Math.sin(a)*(r+e));g.stroke()});
    if(s.state==='working'){var a0=RM?-0.6:t*2.2;for(var j=0;j<10;j++){g.strokeStyle=rgba(col,(j+1)/10*0.9);g.lineWidth=2.5;g.beginPath();g.arc(x,y,r+8*k,a0+j*0.11,a0+(j+1)*0.11+0.02);g.stroke()}}
    var lo=longOp(s);
    var fs=figState(s);drawBot(x,y+r*0.03,r*1.62,{col:pcol(s),state:fs,cheer:cheerPh(s.id),model:s.model,seed:o.tx*0.37,alpha:s.state==='idle'&&fs!=='cheer'?0.78:1},t);
    if(s.state==='needs-input')badge(x+r*0.76,y-r*0.76,Math.max(7,10*k),C.need,waitIcon(s),t,true);
    else if(lo)badge(x-r*0.76,y-r*0.76,Math.max(7,10*k),C.warn,'long',t,false,lo.since);
    Object.keys(o.h).forEach(function(aid){var m=o.h[aid],p=moonPos(o,m,t),mr=moonR(m.d,k),hc=hcol(m.d.type);m.x=p.x;m.y=p.y;
      g.strokeStyle=rgba(C.mut,.28);g.lineWidth=1;g.beginPath();g.arc(x,y,p.rad,0,6.283);g.stroke();
      if(!RM){for(var j=0;j<6;j++){g.strokeStyle=rgba(hc,(j+1)/6*0.5);g.lineWidth=2;g.beginPath();g.arc(x,y,p.rad,p.a-0.5+j*0.083,p.a-0.5+(j+1)*0.083+0.01);g.stroke()}}
      drawBot(p.x,p.y,isGem(fam(m.d.model))?Math.max(22,mr*4):Math.max(13,mr*3.3),{col:hc,state:m.d.stale?'idle':'working',model:m.d.model,mini:true,seed:m.a,alpha:m.d.stale?0.5:1},t)});
    }
    drawClose(o,t);drawTermBadge(o);
    var note=o.note&&o.note.until>performance.now()?o.note:null;
    var lg=longOp(s);
    if(note)bubble(o,note.text,note.col,false,note.icon,2);
    else if(s.state==='needs-input')bubble(o,'Waiting on you'+(s.wait_what?': '+s.wait_what:''),C.need,false,waitIcon(s),3,waitShort(s));
    else if(lg)bubble(o,dur(now()-lg.since)+' · '+lg.what,C.warn,false,'long',1);
    else if(s.state==='working')bubble(o,doingText(s)||'working',null,true,'',0);
    /* the name and stats sit just under their own bot (the owner, 16 Nov: they were so far down it was unclear which
       bot they belonged to): below the ring, its working arc and any helper drones; in Office, below the desk */
    function extOf(q){var nh=Object.keys(q.h).length;return skyMode==='office'?60*q.k:q.r+10*q.k+(nh?(19+Math.min(2,nh-1)*11)*q.k+8:0)}
    var ext=0;Object.keys(orbs).forEach(function(id){var q=orbs[id];if(q.row===o.row)ext=Math.max(ext,extOf(q))});  /* one line per row */
    o.lab=Math.round(skyCompact?Math.min(ext+11,o.top-13+o.ch-4-o.ty):ext+16);
    var ly=o.ty+o.lab;g.textAlign='center';g.textBaseline='alphabetic';
    if(skyCompact){o.two=false;g.font='650 10.5px '+FONT;g.fillStyle=s.state==='idle'?C.fg2:s.state==='working'?C.fg:col;g.fillText(clip(sl(s),o.cw-3),x,ly);return}
    var la=st.t+' · '+dur(now()-s.since)+' · ',lk=ktok(s.ctx_n),bd=ctxBand(s);
    if(SOLO&&ids.length===1){/* the page already names the project: the state is the headline, sized with the stage */
      var hs=Math.round(Math.max(15,Math.min(26,8+7*k)));g.font='700 '+hs+'px '+FONT;g.fillStyle=s.state==='idle'?C.fg2:col;g.fillText(clip(st.t.charAt(0).toUpperCase()+st.t.slice(1)+' · '+dur(now()-s.since),o.cw-10),x,ly+hs-10);
      ly+=hs-6;la=sl(s)+' · '}
    else{g.fillStyle=C.fg;g.font='650 12.5px '+FONT;g.fillText(clip(sl(s),o.cw-10),x,ly)}
    g.font='11.5px '+FONT;g.fillStyle=s.state==='idle'||(SOLO&&ids.length===1)?C.mut:col;
    o.two=!SOLO&&clip(la+lk,o.cw-8)!==la+lk;  /* state and time, then the tokens on their own line, rather than "…" */
    if(o.two){g.fillText(clip(la.replace(/ \u00b7 $/,''),o.cw-8),x,ly+15);if(bd){g.fillStyle=C[ctxColour(s)];g.font='650 11.5px '+FONT}g.fillText(clip(lk,o.cw-8),x,ly+28)}
    else if(bd&&clip(la+lk,o.cw-8)===la+lk){/* the token figure takes its band's colour, so amber and red read without hovering */
      var wa=g.measureText(la).width,x0=x-(wa+g.measureText(lk).width)/2;g.textAlign='left';g.fillText(la,x0,ly+15);g.fillStyle=C[ctxColour(s)];g.font='650 11.5px '+FONT;g.fillText(lk,x0+wa,ly+15);g.textAlign='center'}
    else g.fillText(clip(la+lk,o.cw-8),x,ly+15);
    var nt=SOLO?'':noteOf(s);if(nt){g.textAlign='center';g.font='italic 11.5px '+FONT;g.fillStyle=C.accent;g.fillText(clip('✎ '+nt,o.cw-8),x,ly+(o.two?43:30))}});
  placeBubbles(t);
  drawPackets();drawSquash(t);
  var pn=performance.now();
  rings=rings.filter(function(q){var o=orbs[q.id];if(!o)return false;var ph=(pn-q.t0)/900;if(ph>=1)return false;if(ph<0)return true;g.strokeStyle=rgba(q.col,(1-ph)*0.9);g.lineWidth=2.5;g.beginPath();g.arc(o.x,o.y,o.r+ph*34*o.k,0,6.283);g.stroke();return true});
  parts=parts.filter(function(p){var o=orbs[p.id];if(!o)return false;var ph=(pn-p.t0)/p.dur;if(ph>=1)return false;if(ph<0)return true;var e=ph<.5?2*ph*ph:1-Math.pow(-2*ph+2,2)/2;
    var x1=p.out?o.x+p.dx:o.x,y1=p.out?o.y+p.dy:o.y,x0=p.out?o.x:(p.fx!=null?p.fx:o.x+p.dx),y0=p.out?o.y:(p.fy!=null?p.fy:o.y+p.dy);
    for(var j=0;j<7;j++){var ee=Math.max(0,e-j*0.035);g.fillStyle=rgba(p.col,(1-j/7)*(1-ph*0.4));g.beginPath();g.arc(x0+(x1-x0)*ee,y0+(y1-y0)*ee,Math.max(1,3.6-j*0.4),0,6.283);g.fill()}return true})}
/* office mode: the same sessions as people at desks. Typing = working, a raised hand and a red bubble =
   waiting on you, leaning back (z's after ten quiet minutes) = idle; the bar on the desk front is the context
   fill; a helper is a smaller colleague at a side desk for exactly as long as it runs. */
function rr(x,y,w,h,r){g.beginPath();g.moveTo(x+r,y);g.arcTo(x+w,y,x+w,y+h,r);g.arcTo(x+w,y+h,x,y+h,r);g.arcTo(x,y+h,x,y,r);g.arcTo(x,y,x+w,y,r);g.closePath()}
function seat(x,y,u,w,bo,light,mode,t,seed,frac,fcol,marks){
  g.fillStyle=rgba(C.mut,.16);g.beginPath();g.ellipse(x,y+30*u,w*0.56,7*u,0,0,6.283);g.fill();
  g.fillStyle=C.line;rr(x-16*u,y-24*u,32*u,28*u,6*u);g.fill();
  drawBot(x,y-17*u+(mode==='idle'?1.5*u:0),58*u,bo,t);  /* CC's helmet and a raised hand show over the laptop; the desk hides the rest */
  g.fillStyle=C.panel2;g.strokeStyle=C.line;g.lineWidth=1;
  g.beginPath();g.moveTo(x-w*0.42,y);g.lineTo(x+w*0.42,y);g.lineTo(x+w*0.5,y+16*u);g.lineTo(x-w*0.5,y+16*u);g.closePath();g.fill();g.stroke();
  g.fillStyle=C.bg2;g.fillRect(x-w*0.5,y+16*u,w,10*u);g.strokeRect(x-w*0.5,y+16*u,w,10*u);
  if(frac!=null){var bw=w-8*u;g.fillStyle=C.line;g.fillRect(x-bw/2,y+19*u,bw,4*u);
    g.fillStyle=fcol&&typeof fcol==='object'?ctxGrad(fcol,function(){return g.createLinearGradient(x-bw/2,0,x+bw/2,0)}):fcol;g.fillRect(x-bw/2,y+19*u,bw*frac,4*u);
    (marks||[]).forEach(function(m){g.fillStyle=m[1]?C.fg:C.mut;if(m[1])g.fillRect(x-bw/2+bw*m[0]-1,y+16.5*u,2,9*u);else g.fillRect(x-bw/2+bw*m[0],y+17.5*u,1,7*u)})}
  var glow=mode==='idle'?0:RM?0.5:0.5+0.5*Math.sin(t*(mode==='needs-input'?4:1.6)+seed);
  if(mode!=='idle'){var gl=g.createRadialGradient(x,y-2*u,2*u,x,y-2*u,26*u);gl.addColorStop(0,rgba(light,0.22+0.2*glow));gl.addColorStop(1,rgba(light,0));g.fillStyle=gl;g.beginPath();g.arc(x,y-2*u,26*u,0,6.283);g.fill()}
  g.fillStyle=C.panel;g.strokeStyle=C.line;rr(x-12*u,y-9*u,24*u,15*u,2.5*u);g.fill();g.stroke();
  /* the desk hides the robot's chest, so its model initial is written on the laptop lid instead (the lid's
     lamp when the model is not one of the four); coloured by state like the lamp it replaces */
  var gl2=GLYPH[fam(bo.model)];
  if(gl2){var gs=1.2*u;g.save();g.translate(x,y-1.5*u);g.scale(gs,gs);g.translate(-48,-72);g.strokeStyle=mode==='idle'?C.fg2:light;g.lineWidth=Math.max(2.4,1.5/gs);g.lineCap='round';g.lineJoin='round';g.stroke(p2(gl2));g.restore()}
  else{g.fillStyle=mode==='idle'?C.idle:light;g.beginPath();g.arc(x,y-1.5*u,2.6*u,0,6.283);g.fill()}}
function drawDesk(o,t){var s=o.s,st=STATE[s.state]||STATE.idle,col=C[st.c],x=o.x,y=o.y+8*o.k,u=o.k*1.45,seed=o.tx*0.37;
  if(sel[s.project]){g.strokeStyle=C.accent;g.lineWidth=2;g.setLineDash([5,4]);rr(x-58*u,y-48*u,116*u,84*u,10*u);g.stroke();g.setLineDash([])}
  var spots=[[-58,-2],[58,-2],[-58,-42],[58,-42]],hs=Object.keys(o.h),pn=performance.now();
  hs.slice(0,4).forEach(function(aid,i){var m=o.h[aid],grow=RM?1:Math.min(1,(pn-(m.born||0))/450),v=0.6*u*grow,hx=x+spots[i][0]*u,hy=y+spots[i][1]*u;
    m.x=hx;m.y=hy-18*v;if(grow>0.05)seat(hx,hy,v,44*v,{col:hcol(m.d.type),state:m.d.stale?'idle':'working',model:m.d.model,seed:seed+i*1.7,alpha:m.d.stale?0.5:1},hcol(m.d.type),m.d.stale?'idle':'working',t,seed+i*1.7,null,null)});
  if(hs.length>4){g.fillStyle=C.fg2;g.font='600 11px '+FONT;g.textAlign='center';g.textBaseline='middle';g.fillText('+'+(hs.length-4),x+70*u,y-70*u)}
  hs.slice(4).forEach(function(aid){o.h[aid].x=null});
  var lo=longOp(s);
  var fs=figState(s);seat(x,y,u,92*u,{col:pcol(s),state:fs,cheer:cheerPh(s.id),model:s.model,seed:seed,alpha:s.state==='idle'&&fs!=='cheer'?0.8:1},lo?C.warn:col,s.state==='needs-input'?'needs-input':s.state==='working'?'working':'idle',t,seed,ctxFrac(s),s,ctxMarks(s));
  if(s.state==='needs-input')badge(x-30*u,y-44*u,9*u,C.need,waitIcon(s),t,true);
  else if(lo)badge(x-30*u,y-44*u,9*u,C.warn,'long',t,false,lo.since);
  else if(s.state==='idle'&&now()-s.since>600){g.fillStyle=C.mut;g.textAlign='center';g.textBaseline='middle';
    for(var i=0;i<2;i++){var ph=RM?0.3+i*0.4:(t*0.25+i*0.5)%1;g.globalAlpha=1-ph;g.font='600 '+Math.round((9+ph*5)*u)+'px '+FONT;g.fillText('z',x+16*u+ph*10*u,y-40*u-ph*18*u)}g.globalAlpha=1}}
/* the flow of work: a thought bubble says what each session is doing, and a message, handoff or helper
   result is a packet that flies from whoever sent it to whoever picks it up */
var P2={};function p2(d){return P2[d]||(P2[d]=new Path2D(d))}
var DK={};function dark(hex){if(DK[hex])return DK[hex];var h=hex.replace('#','');if(h.length===3)h=h[0]+h[0]+h[1]+h[1]+h[2]+h[2];var n=parseInt(h,16);return DK[hex]='rgb('+Math.round((n>>16&255)*0.62)+','+Math.round((n>>8&255)*0.62)+','+Math.round((n&255)*0.62)+')'}
/* an icon from the shared table, centred on x,y. bare: outline only (used white, on a coloured badge) */
function cico(name,x,y,size,col,rot,bare){var L=IC[name];if(!L)return;var u=size/24;g.save();g.translate(x,y);if(rot)g.rotate(rot);g.scale(u,u);g.translate(-12,-12);g.lineCap='round';g.lineJoin='round';g.lineWidth=1.7;
  L.forEach(function(l){var p=p2(l[1]),k=l[0];
    if(k==='f'){g.fillStyle=col;g.fill(p)}else if(k==='s'){g.strokeStyle=col;g.stroke(p)}
    else if(k==='t'){if(!bare){g.fillStyle=C.panel;g.fill(p);g.fillStyle=rgba(col,.22);g.fill(p)}g.strokeStyle=col;g.stroke(p)}
    else if(k==='p'){if(!bare){g.fillStyle=C.panel;g.fill(p)}}else if(k==='d'){g.fillStyle=VIS;g.fill(p)}else if(k==='w'){g.fillStyle='#eef0f6';g.fill(p)}else{g.fillStyle=col;g.fill(p,'evenodd')}});
  g.restore()}
/* a character, centred on x,y, in a box `size` px tall: the same parts the DOM draws, moved by hand instead of by CSS.
   A faded one (o.alpha) is drawn solid on a scratch canvas and laid down once, so its overlapping parts do not show through each other. */
var botScratch=null;
function ccGrad(c,y,eye){var G=g._cc||(g._cc={}),k=c+y[0]+'|'+y[1]+(c==='F'||c==='K'?eye:''),q=G[k];if(q)return q;q=g.createLinearGradient(0,y[0],0,y[1]);
  if(c==='G'){q.addColorStop(0,GEMC[0]);q.addColorStop(0.5,GEMC[1]);q.addColorStop(1,GEMC[2])}
  else if(c==='S'){q.addColorStop(0,'#ffffff');q.addColorStop(1,'#c9d3e8')}else if(c==='V'){q.addColorStop(0,'#1b2342');q.addColorStop(1,'#0a0f20')}
  else{q.addColorStop(0,rgba(eye,c==='K'?0.5:1));q.addColorStop(1,rgba(eye,0))}return G[k]=q}
function drawBot(x,y,size,o,t){var al=o.alpha==null?1:o.alpha;
  if(al<1&&g.getTransform){var sc=g.getTransform().a||1,px=Math.ceil(size*sc*1.3)+4,oc=botScratch||(botScratch=document.createElement('canvas')),G=g;
    if(oc.width<px||oc.height<px)oc.width=oc.height=px;var og=oc.getContext('2d');og.setTransform(1,0,0,1,0,0);og.clearRect(0,0,oc.width,oc.height);og.setTransform(sc,0,0,sc,px/2,px/2);
    g=og;try{botDraw(0,0,size,o,t)}finally{g=G}
    g.save();g.globalAlpha=al;g.drawImage(oc,0,0,px,px,x-px/2/sc,y-px/2/sc,px/sc,px/sc);g.restore();return}
  botDraw(x,y,size,o,t)}
function botDraw(x,y,size,o,t){var st=EYE[o.state]?o.state:'idle',P=botParts(o.model,st,o.mini),u=size/(o.mini?(isGem(fam(o.model))?92:88):108),col=o.col,dk=dark(col),eye=EYE[st],sd=o.seed||0,mv=!RM,gem=isGem(fam(o.model));
  function paint(c,p){return c==='G'||c==='S'||c==='V'||c==='F'||c==='K'?ccGrad(c,p[3],eye):c==='P'?col:c==='D'?dk:c==='E'?eye:c}
  g.save();g.translate(x,y);g.scale(u,u);g.translate(-48,o.mini?(isGem(fam(o.model))?-42:-38):-50);g.lineCap='round';g.lineJoin='round';
  if(mv&&o.mini&&st!=='idle')g.translate(0,Math.sin(t*3+sd)*2.8);
  if(mv&&!o.mini&&st==='needs-input')g.translate(0,-Math.abs(Math.sin(t*6+sd))*2.6);
  var chp=st==='cheer'?Math.max(0,Math.min(1,o.cheer||0)):0;
  if(mv&&st==='cheer')g.translate(0,-Math.abs(Math.sin(chp*6.283))*8*(1-chp));  /* two small hops, the second lower */
  P.forEach(function(p){var k=CCK[p[0]],path=p2(p[1]),c=p[2],sv=mv&&c,tf=p[0]==='t';
    if(tf){g.save();g.translate(-24,-38);g.scale(1.5,1.5)}
    if(sv){g.save();
      if(c==='jet'){var jy=gem?(o.mini?83:93):o.mini?69:86;g.translate(48,jy);g.scale(1,0.55+0.45*Math.abs(Math.sin(t*21+sd)));g.translate(-48,-jy)}
      else if(c==='eyes'){
        if(st==='working'){g.translate(Math.sin(t*2.3+sd)*2.9,0);if((t*0.31+sd)%1<0.035){g.translate(0,40);g.scale(1,0.15);g.translate(0,-40)}}
        else if(st==='long')g.translate(Math.sin(t*1.1+sd)*1.6,0);
        else if((t*0.4+sd)%1<0.05){g.translate(0,40);g.scale(1,0.15);g.translate(0,-40)}}
      else if(st==='cheer'){var shx=c==='armr'?70:26;g.translate(shx,68);g.rotate(Math.sin(chp*25)*0.15*(c==='armr'?1:-1));g.translate(-shx,-68)}
      else if(gem)g.translate(0,Math.sin(t*(st==='working'?9:3)+sd+(c==='armr'?3.14:0))*(st==='working'?4:2.5));
      else if(st==='working')g.translate(0,-4.5*Math.max(0,Math.sin(t*13+sd+(c==='armr'?3.14:0))));
      else if(c==='armr'){g.translate(70,68);g.rotate(Math.sin(t*7+sd)*0.2);g.translate(-70,-68)}}
    g.globalAlpha=k[3]||1;
    if(k[0]){g.fillStyle=paint(k[0],p);g.fill(path)}
    if(k[1]){g.strokeStyle=paint(k[1],p);g.lineWidth=k[2];g.stroke(path)}
    if(sv)g.restore();if(tf)g.restore()});
  g.restore()}
/* a round marker on a figure: what it is blocked on, or an hourglass whose rim sweeps once a minute */
/* an idle robot's close button (owner only): top right of its ring, or of its seat in Office */
var xHot=null;
/* 0.125.1: on a session's own page the robot wears a small terminal badge (bottom right of its ring): the picture says "this opens the terminal", and a tap on it or the robot does */
function drawTermBadge(o){o.tb=null;return;/* 0.140.3: the Terminal button now sits beside power in the session header; the badge on the orb overlapped the ring */if(!SOLO||!window.boardControl||!window.boardControl.term)return;
  var k=o.k,rad=Math.max(11,13*k),x=o.x+o.r*0.78,y=o.y+o.r*0.78;o.tb={x:x,y:y,r:rad};
  g.fillStyle=C.panel;g.beginPath();g.arc(x,y,rad+2,0,6.283);g.fill();
  g.fillStyle=C.bg2;g.strokeStyle=C.accent;g.lineWidth=1.8;g.beginPath();g.arc(x,y,rad,0,6.283);g.fill();g.stroke();
  var w=rad*1.05,h=rad*0.8;g.strokeStyle=C.accent;g.lineWidth=Math.max(1.5,rad*0.15);g.lineCap='round';g.lineJoin='round';
  g.beginPath();g.rect(x-w/2,y-h/2,w,h);g.stroke();
  g.beginPath();g.moveTo(x-w*0.27,y-h*0.2);g.lineTo(x-w*0.08,y);g.lineTo(x-w*0.27,y+h*0.2);g.moveTo(x+w*0.04,y+h*0.22);g.lineTo(x+w*0.28,y+h*0.22);g.stroke();g.lineCap='butt'}
function drawClose(o){o.xb=null;if(SOLO&&document.querySelector('#crumb [data-pn=end]'))return;/* 0.140.4: a session's own page has End in its header; the orb's badge stays on the Overview */if(!canEnd(o.s)||cheerPh(o.s.id)>=0)return;  /* not during the cheer: it would sit on a raised hand */
  var k=o.k,rad=skyCompact?7:Math.max(9,11*k),x,y;
  if(skyMode==='office'){var u=k*1.45;x=o.x+21*u;y=o.y+8*k-40*u}else{x=o.x+o.r*0.76;y=o.y-o.r*0.76}
  if(skyCompact){/* small figures: the button stands clear of the face, up and to the right */
    if(skyMode==='office'){x=o.x+31*k*1.45;y=o.y+8*k-45*k*1.45}else{x=o.x+o.r*0.76+6;y=o.y-o.r*0.76-5}}
  o.xb={x:x,y:y,r:rad};var hot=xHot===o.s.id;
  g.fillStyle=C.panel;g.beginPath();g.arc(x,y,rad+2,0,6.283);g.fill();
  g.fillStyle=hot?C.need:C.bg2;g.strokeStyle=hot?C.need:C.line;g.lineWidth=1.5;g.beginPath();g.arc(x,y,rad,0,6.283);g.fill();g.stroke();
  var d=rad*0.5,cy=y+rad*0.06;g.strokeStyle=hot?'#ffffff':C.fg2;g.lineWidth=Math.max(1.8,rad*0.19);g.lineCap='round';g.beginPath();g.arc(x,cy,d,-1.5708+0.72,-1.5708-0.72+6.283);g.stroke();g.beginPath();g.moveTo(x,cy-d*1.2);g.lineTo(x,cy-d*0.15);g.stroke();g.lineCap='butt'}
function endAt(id){var s=null;S.sessions.forEach(function(q){if(q.id===id)s=q});if(s&&canEnd(s))window.boardControl.end(String(s.tmux).split(':')[0])}
document.addEventListener('board:control-ready',function(){setTimeout(function(){root.classList.toggle('can-end',!!(window.boardControl&&window.boardControl.end));cardSig={};renderList();wakeLoop()},0)});
function badge(x,y,rad,col,icon,t,pulse,since){var p=pulse&&!RM?1+0.1*Math.sin(t*6):1;
  g.fillStyle=C.panel;g.beginPath();g.arc(x,y,rad*p+2,0,6.283);g.fill();g.fillStyle=col;g.beginPath();g.arc(x,y,rad*p,0,6.283);g.fill();
  cico(icon,x,y,rad*1.45*p,'#ffffff',since!=null&&!RM&&t%4>3.4?(t%4-3.4)/0.6*3.1416:0,true);
  if(since!=null){var f=((now()-since)%60)/60;g.strokeStyle=rgba(col,.35);g.lineWidth=2;g.beginPath();g.arc(x,y,rad+4,0,6.283);g.stroke();g.strokeStyle=col;g.lineCap='round';g.beginPath();g.arc(x,y,rad+4,-1.5708,-1.5708+f*6.283);g.stroke();g.lineCap='butt'}}
/* A bot's speech bubble sits right above that bot, with its tail running down to it and its edge in the bot's
   colour, so it is plain whose words they are (the owner, 16 Nov) */
/* Every bubble of a frame is laid out together, after the figures are drawn (they used to be placed one by one, and the
   third in a crowded row landed on the robots). Laid out in two steps, so a reason is not cut while there is room.
   First every bubble gets the place that is always its own: its column, just above its figure, on two lines. Then, the most
   pressing first (someone is waited on, then a note, a long step, plain work), each tries for better: all its words on one
   line, then on two balanced lines. It may slide sideways as far as its tail still reaches its figure (borrowing a quiet
   neighbour's space) or step up a level (stacking), and it must stay clear of the other bubbles, of their tails (a bubble
   never hides whose words the one above it are), of every figure with its helpers, badge and buttons, and of the names of
   the row above. A bubble that says someone is waited on, and still has no room, may squeeze plain-work and long-step bubbles
   of its row a level up or narrower in their own columns (down to their sign alone), never out of sight, and only when that
   gets its whole reason shown. Cut to its column, a waited-on bubble says the reason alone. Not on the compact (phone) map. */
var BQ=[],bubMemo={sig:'',sol:null},FLEX=[300,260,224,192,164,140],BUB_OPS=60000,bubRects=[];
/* a waited-on bubble cut to its column says the reason alone, without the words every one of them starts with ("Waiting on
   you: Claude needs your permission to use Bash" becomes "Permission to use Bash"): the red, the sign on the bubble and
   "needs input" under the figure already say who is waited on, and what is left is the part that differs */
function waitShort(s){var w=String(s.wait_what||'').replace(/^Claude (?:needs your |has a question:\s*|is )/i,'').replace(/^asked:\s*/i,'');return w?w.charAt(0).toUpperCase()+w.slice(1):''}
function bubble(o,text,col,dots,icon,pri,alt){if(!skyCompact)BQ.push({o:o,text:String(text),col:col,dots:dots,icon:icon,pri:pri,alt:alt?String(alt):''})}
/* what a bubble must stay off: the figure with its helpers, its badge and its close and terminal buttons. A bubble may pass
   over its OWN figure's box (own), never over anything else. */
function figBox(o){var nh=Object.keys(o.h).length,k=o.k,up,dn,hw;
  if(skyMode==='office'){up=59*k;if(o.s.state==='needs-input'||longOp(o.s))up=Math.max(up,73*k+3);dn=56*k;hw=(nh?108:68)*k}
  else{up=dn=hw=o.r+10*k+(nh?(19+Math.min(2,nh-1)*11)*k+8:0)}
  if(o.xb){up=Math.max(up,o.y-o.xb.y+o.xb.r+3);hw=Math.max(hw,o.xb.x-o.x+o.xb.r+2)}
  if(o.tb){dn=Math.max(dn,o.tb.y-o.y+o.tb.r+3);hw=Math.max(hw,o.tb.x-o.x+o.tb.r+2)}
  return{o:o,own:1,x0:o.x-hw,x1:o.x+hw,y0:o.y-up,y1:o.y+dn}}
/* Office: the third and fourth helper sit at desks up and to the sides (and "+2" is written past them). They are boxes of their
   own, which the figure's own bubble must clear as well: it goes between them, over the figure's head, or above them. (They
   used to be one tall box with the figure, which its own bubble was let through: against the top of the map it sat on them.) */
function figSides(o,f){var nh=Object.keys(o.h).length,k=o.k,a=[];if(skyMode!=='office'||nh<3)return a;
  a.push({o:o,x0:o.x-108*k,x1:o.x-62*k,y0:o.y-98*k,y1:o.y-57*k});
  if(nh>3)a.push({o:o,x0:o.x+62*k,x1:Math.max(f.x1,o.x+(nh>4?118:108)*k),y0:o.y-(nh>4?110:98)*k,y1:o.y-57*k});
  return a}
/* the words of one bubble, in one of four shapes. w1: every word on one line, as wide as that takes (up to 340 px, or the
   bubble's column when that is wider). w2: two lines of about the same length, no wider than they need. c2: inside mw px
   (its column), on two lines when one is not enough, the second cut with an ellipsis. c1: inside mw px on one line, cut.
   Returns false when the shape cannot hold the words (w1: too long for one line; w2: a single word). b.full: nothing was cut;
   b.short: the words are the bubble's shorter wording. */
var BTW={},BTWn=0;function btw(x){var v=BTW[x];if(v===undefined){if(++BTWn>3000){BTW={};BTWn=0}v=BTW[x]=g.measureText(x).width}return v}  /* widths at the bubble font, kept: the search asks for the same ones over and over */
/* clip() for a bubble's line: the same answer, found by halving over the kept widths (clip measures once for every letter it
   drops: a 150-letter reason cut to a narrow column was 130 measurements, at every try of the search), and kept */
var BCL={},BCLn=0;function bclip(text,max){var key=max+'|'+text,v=BCL[key],lo,hi,m;if(v!==undefined)return v;
  if(btw(text)<=max)v=text;else{lo=2;hi=text.length;if(hi>2&&btw(text+'\u2026')>max){hi--;while(lo<hi){m=(lo+hi+1)>>1;if(btw(text.slice(0,m)+'\u2026')<=max)lo=m;else hi=m-1}}else lo=Math.max(lo,hi);v=text.slice(0,lo)+'\u2026'}
  if(++BCLn>2000){BCL={};BCLn=0}return BCL[key]=v}
/* the search asks for the same shape of the same bubble many times over (and w2 tries every place to break the line): each
   answer is kept on the bubble, which lives for one frame */
function bubFit(b,mode,mw,alt){var c=b.fc||(b.fc={}),k=mode+mw+'|'+(alt||0),v=c[k];
  if(v===undefined)v=c[k]=bubFit0(b,mode,mw,alt)?{mode:b.mode,mw:b.mw,h:b.h,l1:b.l1,l2:b.l2,ip:b.ip,full:b.full,short:b.short,w:b.w}:false;
  else if(v){b.mode=v.mode;b.mw=v.mw;b.h=v.h;b.l1=v.l1;b.l2=v.l2;b.ip=v.ip;b.full=v.full;b.short=v.short;b.w=v.w}
  return !!v}
function bubFit0(b,mode,mw,alt){var o=b.o,ip=b.icon?15:0,pad=18+(b.dots?16:0)+ip,text=alt===1?b.alt:b.text,line2='',col=mode==='c2'||mode==='c1',
    maxw=col?mw:Math.max(Math.max(64,o.cw-8),Math.min(skyW-8,340)),tw,ws,wv,sp,l1,i,a,c,best=0,bw=1e9;
  g.font='11.5px '+FONT;tw=btw(text);
  if(mode==='w1'&&tw+pad>maxw)return false;
  if(mode==='w2'){ws=text.split(' ');if(ws.length<2)return false;
    /* where to break: by the words' own widths (each word measured once, and kept), then the two lines themselves. It used to
       measure both halves at every break: 50 measurements of new text for one long reason, the slow part of a search in a browser */
    sp=btw(' ');wv=ws.map(btw);c=-sp;wv.forEach(function(v){c+=v+sp});a=-sp;
    for(i=1;i<ws.length;i++){a+=wv[i-1]+sp;c-=wv[i-1]+sp;if(Math.max(a,c)<bw){bw=Math.max(a,c);best=i}}
    bw=Math.max(btw(ws.slice(0,best).join(' ')),btw(ws.slice(best).join(' ')));
    if(bw+pad<=maxw){text=ws.slice(0,best).join(' ');line2=ws.slice(best).join(' ');maxw=Math.ceil(bw+pad)+1}}
  if((mode==='w2'&&!line2)||(mode==='c2'&&tw+pad>maxw)){ws=text.split(' ');sp=btw(' ');a=-sp;i=0;while(i<ws.length&&a+sp+btw(ws[i])+pad<=maxw+0.5){a+=sp+btw(ws[i]);i++}
      while(i>0&&btw(ws.slice(0,i).join(' '))+pad>maxw)i--;l1=ws.splice(0,i).join(' ');  /* the first line: as many words as fit (counted by their own widths, then checked whole) */
    if(l1&&ws.length){text=l1;line2=ws.join(' ')}else if(mode==='w2')return false}
  b.mode=mode;b.mw=mw;b.h=line2?34:20;b.l1=bclip(text,maxw-pad);b.l2=line2?bclip(line2,maxw-pad):'';b.ip=ip;b.full=b.l1===text&&b.l2===line2;b.short=alt===1?1:0;
  /* its words do not fit a column: the shorter wording, when it has one ("Waiting on you: Claud..." said nothing; the reason alone does) */
  if(col&&!alt&&b.alt&&!b.full){bubFit(b,mode,mw,1);if(!b.l1)bubFit(b,mode,mw,2);return true}  /* (not when its first word alone is too long: that would leave the sign and no word) */
  /* a column too narrow for even a word ("Wa..."): the bubble keeps its sign (the typing dots, the lock, the hourglass) and drops the words */
  if(col&&!line2&&b.l1!==text&&b.l1.length<7&&(b.dots||b.icon)){b.l1='';b.w=(b.dots?30:10)+(ip?20:0);b.ip=ip?ip-9:0}else
  b.w=Math.min(maxw,Math.max(btw(b.l1),b.l2?btw(b.l2):0)+pad);
  return true}
function placeBubbles(t){bubRects=[];if(!BQ.length)return;var obs=[],figs={},sides={},ops=0,cap=0;
  function world(){obs=[];Object.keys(orbs).forEach(function(id){var o=orbs[id],f=figBox(o),lw=Math.min(o.cw/2-2,64);figs[id]=f;obs.push(f);sides[id]=figSides(o,f);sides[id].forEach(function(e){obs.push(e)});
      obs.push({x0:o.x-lw,x1:o.x+lw,y0:o.ty+o.lab-11,y1:o.ty+o.lab+19+(o.two?13:0)+(!SOLO&&noteOf(o.s)?15:0)})});
    BQ.forEach(function(b){b.top=figs[b.o.s.id].y0;b.at=0;b.out=0;b.mod=0})}
  BQ.forEach(function(b){b.top=figBox(b.o).y0});
  function inX(x,w){return Math.max(w/2+2,Math.min(skyW-w/2-2,x))}
  /* would b, centred on x,y, touch a figure, a name, another bubble that has its place, or either one's tail? */
  function hit(b,x,y,near,nq){var w=b.w,h=b.h,x0=x-w/2-3,x1=x+w/2+3,y0=y-h/2-3,y1=y+h/2+3,ax=b.o.x,n,q,r;near=near||obs;nq=nq||BQ;ops++;
    for(n=0;n<near.length;n++){r=near[n];if(!(r.own&&r.o===b.o)&&x0<r.x1&&x1>r.x0&&y0<r.y1&&y1>r.y0)return true}
    for(n=0;n<nq.length;n++){q=nq[n];if(q===b||!q.at||q.out)continue;
      if(x0<q.x+q.w/2&&x1>q.x-q.w/2&&y0<q.y+q.h/2&&y1>q.y-q.h/2)return true;
      if(x0<q.o.x+4&&x1>q.o.x-4&&y0<q.top&&y1>q.y+q.h/2)return true;                         /* it would sit on the other one's tail */
      if(ax+4>q.x-q.w/2&&ax-4<q.x+q.w/2&&y+h/2<q.y+q.h/2&&b.top>q.y-q.h/2)return true}        /* its own tail would run behind the other one */
    return false}
  /* the first clear place for b as it is now fitted: from just above its figure upwards, and (slide) at each height from
     straight above its figure outwards, never further than its tail reaches. ok(x,y), when given, has the last word. */
  function seek(b,slide,ok){var h=b.h,w=b.w,o=b.o,cx=slide?o.x:Math.max(b.L+w/2,Math.min(b.R-w/2,o.x)),yb=Math.max(h/2+2,Math.min(o.top+12,b.top-h/2-12)),
      lim=Math.max(h/2+2,yb-70),md=slide?Math.max(0,w/2-12):0,y,d,s,x,near,nq,ax=o.x,xa=inX(cx-md,w)-w/2-3,xb=inX(cx+md,w)+w/2+3,ya=lim-h/2-3,yz=yb+h/2+3;b.yb=yb;b.cx=inX(cx,w);
    near=obs.filter(function(r){return r.x1>xa&&r.x0<xb&&r.y1>ya&&r.y0<yz});  /* only what the search can reach: a tenth of the map's boxes */
    /* and only the bubbles in its way sideways (their body, their tail, or across its own tail); not when ok may move them */
    if(!ok)nq=BQ.filter(function(q){var q0=q.x-q.w/2,q1=q.x+q.w/2;return q!==b&&q.at&&!q.out&&((q0<xb&&q1>xa)||(q.o.x+4>xa&&q.o.x-4<xb)||(ax+4>q0&&ax-4<q1))});
    for(y=yb;y>=lim;y-=3){if(late())return false;for(d=0;d<=md;d+=8)for(s=1;s>=-1;s-=2){x=inX(cx+s*d,w);
      if(!hit(b,x,y,near,nq)&&(!ok||ok(x,y))){b.x=x;b.y=y;b.at=1;return true}
      if(!d)break}}
    if((yb-lim)%3)for(d=0;d<=md;d+=8)for(s=1;s>=-1;s-=2){x=inX(cx+s*d,w);  /* the 3 px steps can step over the last clear height: the topmost one */
      if(!hit(b,x,lim,near,nq)&&(!ok||ok(x,lim))){b.x=x;b.y=lim;b.at=1;return true}
      if(!d)break}
    return false}
  function inCol(b,mode){bubFit(b,mode,b.R-b.L);return seek(b,false)}
  function keep(b){return{mode:b.mode,mw:b.mw,L:b.L,R:b.R,x:b.x,y:b.y,at:b.at}}
  function back(b,s){b.L=s.L;b.R=s.R;bubFit(b,s.mode,s.mw);b.x=s.x;b.y=s.y;b.at=s.at}
  function late(){return cap&&ops>cap}
  function solve(){var ord=BQ.slice().sort(function(p,q){return (q.pri-p.pri)||(p.o.x-q.o.x)}),pass;
    /* 1. its own column (kept off a taller neighbour's helpers, which lean into it), just above its own figure */
    ord.forEach(function(b){var o=b.o,hw=Math.max(64,o.cw-8)/2,L=o.x-hw,R=o.x+hw,L2,R2;
      obs.forEach(function(r){if(!r.o||r.o===o||r.o.row!==o.row||r.y0>=b.top-6)return;if(r.o.x<o.x)L=Math.max(L,Math.min(r.x1+4,o.x-16));else R=Math.min(R,Math.max(r.x0-4,o.x+16))});
      b.L=L;b.R=R;if(inCol(b,'c2')||(b.pri<2&&inCol(b,'c1')))return;
      /* no room above its own helpers' desks (Office, against the top of the map): between them, over its own head */
      L2=L;R2=R;sides[o.s.id].forEach(function(e){if(e.x1<o.x)L2=Math.max(L2,e.x1+4);else R2=Math.min(R2,e.x0-4)});
      if((L2>L||R2<R)&&R2-L2>=32){b.L=L2;b.R=R2;if(inCol(b,'c2')||inCol(b,'c1'))return}
      /* nowhere clear at all: where it would have gone (it may touch a neighbour) */
      b.L=L;b.R=R;bubFit(b,'c2',R-L);b.x=b.cx=inX(Math.max(L+b.w/2,Math.min(R-b.w/2,o.x)),b.w);b.y=Math.max(b.h/2+2,Math.min(o.top+12,b.top-b.h/2-12));b.at=1});
    /* 2. better, the most pressing first; a second round picks up what the first one's moves made room for. This step has
       BUB_MS of time (a search over 30 bubbles took 70 ms a frame): when that runs out, the rest keep the place step 1 gave them */
    ops=0;cap=BUB_OPS;
    for(pass=0;pass<2;pass++)ord.forEach(function(b){if(late()||b.mode==='w1'||b.mode==='w2'||(b.full&&!b.short&&b.h===20))return;var was=keep(b),two=b.full&&!b.short,said=b.full,low,saved,got;
      /* one of the wide shapes, whole: need says a cut one does not count (alt 1: the shorter wording) */
      function fit(mode,alt,need){return bubFit(b,mode,0,alt)&&(b.full||!need)}
      /* all on one line; else on two balanced lines; a bubble with a shorter wording (the reason alone) says that, on one line
         or two, before it shows its long wording cut; else two lines as wide as there is room for (the second one cut).
         With ok (others would have to give way) only a shape that shows every word will do. */
      function wide(ok){var n,m,need=!!ok;if((fit('w1',0)&&seek(b,true,ok))||(!two&&fit('w2',0,need||!!b.alt)&&seek(b,true,ok)))return true;
        if(!said&&b.alt&&((fit('w1',1)&&seek(b,true,ok))||(fit('w2',1,need)&&seek(b,true,ok))))return true;
        if(!said&&!ok)for(n=0;n<FLEX.length;n++){m=FLEX[n];if(m<was.mw+24)break;if(m<=skyW-8&&bubFit(b,'c2',m)&&(!b.full||b.short)&&seek(b,true,ok))return true}
        return false}
      if(wide())return;back(b,was);
      if(b.pri<3||pass||said||late())return;
      /* someone is waited on: plain-work and long-step bubbles of its row give way, each narrower inside its own column */
      low=BQ.filter(function(q){return q!==b&&q.pri<2&&q.o.row===b.o.row&&(q.mode==='c2'||q.mode==='c1')});if(!low.length)return;
      saved=low.map(keep);
      function undo(){low.forEach(function(q,n){if(q.mod){back(q,saved[n]);q.mod=0}})}
      function giveWay(x,y){var w=b.w,good=true,px=b.x,py=b.y,pa=b.at;b.x=x;b.y=y;b.at=1;low.forEach(function(q){q.out=0});
        low.forEach(function(q){var L=q.L,R=q.R;if(!good||!hit(q,q.x,q.y))return;
          q.mod=1;q.at=0;if(inCol(q,'c2'))return;                                     /* a level up, in its whole column */
          if(x<q.o.x)L=Math.max(L,x+w/2+4);else R=Math.min(R,x-w/2-4);
          if(q.o.x<L+4||q.o.x>R-4||R-L<32){good=false;return}
          q.L=L;q.R=R;if(!(inCol(q,'c2')||inCol(q,'c1')))good=false});                  /* or beside it, narrower */
        if(!good){undo();b.x=px;b.y=py;b.at=pa;low.forEach(function(q){q.out=1})}
        return good}
      low.forEach(function(q){q.out=1});got=wide(giveWay);low.forEach(function(q){q.out=0;q.mod=0});
      if(!got)back(b,was)})}
  /* The same words in the same places as the last frame: the same answer, with no search. "Places" are where the figures are
     GOING (tx, ty), not where they are in mid-glide: the key holds still while they move, the search is done once, with the
     figures stood at their targets, and its answer (kept as each bubble's offset from its figure) rides along with them.
     The key also has a word on every figure, bubble or not: a note, a helper or a close button on a quiet one is in the way too. */
  var sig=skyMode+skyW+'x'+skyH+(SOLO?'s':'')+'|'+BQ.map(function(b){var o=b.o;return o.s.id+b.text.replace(/^\d+[hms]\S*/,'')+b.text.length+','+b.pri+','+Math.round((b.top-o.y+o.ty)/6)}).join('|')+
      '#'+Object.keys(orbs).map(function(id){var o=orbs[id];return Math.round(o.tx/6)+','+Math.round((o.ty+o.lab)/6)+','+Math.round(o.r)+','+Object.keys(o.h).length+(!SOLO&&noteOf(o.s)?'n':'')+(o.two?'2':'')+(o.xb?'x':'')+(o.tb?'t':'')}).join('|'),
    sol=sig===bubMemo.sig&&bubMemo.sol,go;
  function search(){var mv=[];
    Object.keys(orbs).forEach(function(id){var o=orbs[id],dx=o.tx-o.x,dy=o.ty-o.y;if(!dx&&!dy)return;mv.push([o,o.x,o.y,o.xb&&[o.xb.x,o.xb.y],o.tb&&[o.tb.x,o.tb.y]]);o.x=o.tx;o.y=o.ty;
      if(o.xb){o.xb.x+=dx;o.xb.y+=dy}if(o.tb){o.tb.x+=dx;o.tb.y+=dy}});
    try{world();solve();sol={};BQ.forEach(function(b){sol[b.o.s.id]={text:b.text,mode:b.mode,mw:b.mw,short:b.short,full:b.full,l1:b.l1,l2:b.l2,w:b.w,h:b.h,ip:b.ip,dx:b.x-b.o.x,dy:b.y-b.top}})}
    finally{mv.forEach(function(m){var o=m[0];o.x=m[1];o.y=m[2];if(o.xb&&m[3]){o.xb.x=m[3][0];o.xb.y=m[3][1]}if(o.tb&&m[4]){o.tb.x=m[4][0];o.tb.y=m[4][1]}});
      BQ.forEach(function(b){b.top=figBox(b.o).y0})}
    bubMemo={sig:sig,sol:sol}}
  /* a kept answer is laid back down without measuring anything, unless the words moved on under the same key (a long step's
     clock): then they are fitted again in the same shape, and searched again when they no longer fit it */
  function replay(){var good=true;BQ.forEach(function(b){var s=sol[b.o.s.id];if(!good)return;if(!s){good=false;return}
      if(s.text===b.text){b.mode=s.mode;b.mw=s.mw;b.short=s.short;b.full=s.full;b.l1=s.l1;b.l2=s.l2;b.w=s.w;b.h=s.h;b.ip=s.ip}
      else if(!bubFit(b,s.mode,s.mw,s.short?1:0)){good=false;return}
      b.x=inX(b.o.x+s.dx,b.w);b.y=Math.max(b.h/2+2,b.top+s.dy)});return good}
  for(go=0;go<2;go++){if(!sol)search();if(replay())break;sol=null}
  /* where each bubble is drawn, kept for skyHit: a close button under another figure's bubble cannot be seen, so it is not pressed */
  BQ.forEach(function(b){bubRects.push({id:b.o.s.id,x0:b.x-b.w/2,x1:b.x+b.w/2,y0:b.y-b.h/2,y1:b.y+b.h/2+6})});
  BQ.forEach(function(b){var o=b.o,h=b.h,edge=b.col||C[(STATE[o.s.state]||STATE.idle).c]||C.line,ey=Math.max(b.y+h/2+5,b.top-2);
    g.strokeStyle=rgba(edge,.55);g.lineWidth=1.5;g.setLineDash([2,3]);g.beginPath();g.moveTo(o.x,b.y+h/2+5);g.lineTo(o.x,ey);g.stroke();g.setLineDash([]);
    g.fillStyle=edge;g.beginPath();g.arc(o.x,ey,2.2,0,6.283);g.fill()});
  BQ.slice().sort(function(p,q){return p.pri-q.pri}).forEach(function(b){var o=b.o,h=b.h,w=b.w,x=b.x,y=b.y,col=b.col,edge=col||C[(STATE[o.s.state]||STATE.idle).c]||C.line,ip=b.ip;
    /* the body is opaque (the panel colour under the tint), so whatever a bubble does pass over never shows through its words */
    rr(x-w/2,y-h/2,w,h,9);g.fillStyle=C.panel2;g.fill();if(col){g.fillStyle=rgba(col,.18);g.fill()}g.strokeStyle=col?col:rgba(edge,.7);g.lineWidth=1;g.stroke();
    var tx=Math.max(x-w/2+10,Math.min(x+w/2-10,o.x));g.beginPath();g.moveTo(tx-5,y+h/2-0.5);g.lineTo(tx,y+h/2+6);g.lineTo(tx+5,y+h/2-0.5);g.fillStyle=C.panel2;g.fill();if(col){g.fillStyle=rgba(col,.18);g.fill()}g.stroke();
    if(b.icon)cico(b.icon,b.l1?x-w/2+13:b.dots?x-w/2+12:x,y+0.5,13,col||C.fg2);
    g.font='11.5px '+FONT;g.fillStyle=col?C.fg:C.fg2;g.textAlign='left';g.textBaseline='middle';if(b.l2){g.fillText(b.l1,x-w/2+9+ip,y-7);g.fillText(b.l2,x-w/2+9+ip,y+8)}else g.fillText(b.l1,x-w/2+9+ip,y+0.5);
    if(b.dots)for(var d=0;d<3;d++){g.fillStyle=rgba(C.fg2,RM?0.6:0.25+0.75*Math.max(0,Math.sin(t*5-d*0.9)));g.beginPath();g.arc(x+w/2-19+d*5.5,y+0.5,1.7,0,6.283);g.fill()}})}
var packets=[];
var YOU={x:20,y:17,flash:0},sentHere={},YOU_BAND=46;
function anchor(id,you){var o=id&&orbs[id];return o?{x:o.x,y:o.y}:you?YOU:{x:skyW+14,y:16}}
function along(a,b,e){var d=Math.hypot(b.x-a.x,b.y-a.y),cx=(a.x+b.x)/2,cy=Math.max(12,(a.y+b.y)/2-Math.min(120,d*0.3)-26),u=1-e;return{x:u*u*a.x+2*u*e*cx+e*e*b.x,y:u*u*a.y+2*u*e*cy+e*e*b.y}}

function tag(text,x,y,col){g.font='600 11px '+FONT;var txt=clip(text,200),w=g.measureText(txt).width+12;x=Math.max(w/2+2,Math.min(skyW-w/2-2,x));y=Math.max(10,y);
  g.fillStyle=rgba(C.bg,.9);rr(x-w/2,y-9,w,18,6);g.fill();g.strokeStyle=rgba(col,.8);g.lineWidth=1;g.stroke();g.fillStyle=C.fg;g.textAlign='center';g.textBaseline='middle';g.fillText(txt,x,y+0.5)}
function ends(p){var a,b;if(p.toYou){var f=orbs[p.from];if(!f)return null;return[{x:f.x,y:f.y},YOU]}
  if(p.kind==='result'){var o=orbs[p.to];if(!o)return null;b={x:o.x,y:o.y};a=p.fx!=null?{x:p.fx,y:p.fy}:{x:o.x+o.cw*0.36,y:o.y-10}}
  else{a=anchor(p.from,p.you);b=p.hx!=null?{x:p.hx,y:p.hy}:anchor(p.to,false);if(!p.from&&!p.to)return null}return[a,b]}
function meName(){var n='You';try{n=window.boardMe?window.boardMe().name:'You'}catch(e){}return n}
function meColour(){var c='';try{c=window.boardMe?window.boardMe().colour:''}catch(e){}return c||C.accent}
function meShort(n){return n.length>18?n.slice(0,17)+'\u2026':n}
function drawYou(t){var nm=meShort(meName());g.font='600 11.5px '+FONT;var tw=Math.ceil(g.measureText(nm).width);YOU.w=(AV.ok?50:48)+tw;
  YOU.y=skyH-YOU_BAND/2+1;YOU.x=Math.round(skyW/2-(AV.ok?(54+tw)/2-4:(52+tw)/2-13));
  g.strokeStyle=rgba(C.fg2,.12);g.lineWidth=1;g.setLineDash([]);g.beginPath();g.moveTo(16,skyH-YOU_BAND+2);g.lineTo(skyW-16,skyH-YOU_BAND+2);g.stroke();var need=false;Object.keys(orbs).forEach(function(id){var o=orbs[id];if(o.s.state!=='needs-input')return;need=true;g.strokeStyle=rgba(C.need,RM?0.6:0.35+0.3*Math.sin(t*4));g.lineWidth=1.5;g.setLineDash([4,5]);g.beginPath();g.moveTo(YOU.x+10,YOU.y-10);g.lineTo(o.x,o.y);g.stroke();g.setLineDash([])});
  var fl=YOU.flash>performance.now(),yc=need?C.need:meColour();
  g.fillStyle=fl?rgba(C.work,.25):C.panel2;g.strokeStyle=fl?C.work:yc;g.lineWidth=1.5;
  if(AV.ok){/* the owner's own picture (profile picture, else initials), ringed in the profile colour */
    rr(YOU.x-4,YOU.y-12,54+tw,24,12);g.fill();g.stroke();
    var ax=YOU.x+2,ar=15;g.save();g.beginPath();g.arc(ax,YOU.y,ar,0,Math.PI*2);g.closePath();g.fillStyle=C.panel2;g.fill();g.clip();g.drawImage(AV,ax-ar,YOU.y-ar,ar*2,ar*2);g.restore();
    g.beginPath();g.arc(ax,YOU.y,ar,0,Math.PI*2);g.lineWidth=2;g.strokeStyle=fl?C.work:yc;g.stroke();
    cico(device(),YOU.x+29,YOU.y+0.5,13,C.fg2);g.fillStyle=C.fg;g.font='600 11.5px '+FONT;g.textAlign='left';g.textBaseline='middle';g.fillText(nm,YOU.x+40,YOU.y+0.5);return}
  rr(YOU.x-13,YOU.y-11,52+tw,22,11);g.fill();g.stroke();
  cico('you',YOU.x-1,YOU.y,15,yc);cico(device(),YOU.x+15,YOU.y+0.5,13,C.fg2);
  g.fillStyle=C.fg;g.font='600 11.5px '+FONT;g.textAlign='left';g.textBaseline='middle';g.fillText(nm,YOU.x+26,YOU.y+0.5)}
var AV=new Image();function avLoad(){var u='api/avatar';try{if(window.boardMe)u=window.boardMe().img.replace(/^\//,'')}catch(e){}AV.src=u}
AV.onload=function(){AV.ok=AV.naturalWidth>0;var me=document.getElementById('me');if(me&&AV.ok){me.hidden=false;me.title=meName()}};avLoad();
document.addEventListener('board:me',function(){avLoad();var me=document.getElementById('me');if(me)me.title=meName();try{if(typeof renderAll==='function')renderAll()}catch(e){}});
/* Compaction, made visible (the owner, 16 Nov). While a session is compacting, its context is pulled into a
   vortex round the bot. When the compaction lands: the tokens spiral in and are crushed (a white-hot core),
   then a green shockwave and sparks blow out and the saving floats up ("467k → 71k"). 3.6 s. */
var SQ_COLS=['#ef4444','#f97316','#facc15','#f97316','#ef4444','#fb7185'];
function sqR(o){return skyMode==='office'?44*o.k:o.r}
function drawSquash(t){var pn=performance.now();
  Object.keys(orbs).forEach(function(id){var o=orbs[id],c=o.s.compact||{};if(!c.busy||RM)return;var x=o.x,y=o.y,R=sqR(o);
    for(var i=0;i<28;i++){var ph=((t*0.55+i/28)%1),a=i*2.4+t*3.2+ph*5,rad=R*(2.6-1.9*ph);
      g.fillStyle=rgba(SQ_COLS[i%6],0.85*Math.sin(ph*3.1416));g.fillRect(x+Math.cos(a)*rad-2,y+Math.sin(a)*rad-2,4,4)}
    g.strokeStyle=rgba('#f97316',0.35+0.3*Math.sin(t*6));g.lineWidth=2;g.setLineDash([6,6]);g.lineDashOffset=-t*40;
    g.beginPath();g.arc(x,y,R*1.45,0,6.283);g.stroke();g.setLineDash([]);g.lineDashOffset=0;
    g.font='700 11px '+FONT;g.textAlign='center';g.textBaseline='middle';g.fillStyle=rgba('#f97316',0.7+0.3*Math.sin(t*5));g.fillText('compacting…',x,y-R*1.45-10)});
  squash=squash.filter(function(q){var o=orbs[q.id];if(!o)return false;var e=(pn-q.t0)/3600;if(e>=1)return false;if(e<0)return true;
    var x=o.x,y=o.y,R=sqR(o),i,a;
    if(RM){g.strokeStyle=rgba('#22c55e',1-e);g.lineWidth=3;g.beginPath();g.arc(x,y,R*1.6,0,6.283);g.stroke()}
    else{
      if(e<0.32){var p=e/0.32,ease=p*p;          /* 1: the tokens spiral in */
        g.fillStyle=rgba('#000',0.25*p);g.beginPath();g.arc(x,y,R*3*(1-ease*0.6),0,6.283);g.fill();
        for(i=0;i<60;i++){a=i*0.618*6.283+ease*7;var rad=R*(3.4-3.3*ease)*(0.7+0.3*((i*37)%10)/10),sz=4.5*(1-ease*0.6);
          g.fillStyle=rgba(SQ_COLS[i%6],0.95);g.fillRect(x+Math.cos(a)*rad-sz/2,y+Math.sin(a)*rad-sz/2,sz,sz)}}
      if(e>0.24&&e<0.46){var p2=(e-0.24)/0.22,cr=R*0.9*(1-Math.abs(p2*2-1)); /* 2: crushed to a white-hot core */
        var gl=g.createRadialGradient(x,y,0,x,y,cr*2.6+1);gl.addColorStop(0,'rgba(255,255,255,0.95)');gl.addColorStop(0.35,'rgba(253,224,71,0.7)');gl.addColorStop(1,'rgba(249,115,22,0)');
        g.fillStyle=gl;g.beginPath();g.arc(x,y,cr*2.6+1,0,6.283);g.fill()}
      if(e>0.4){var p3=(e-0.4)/0.6,out=1-Math.pow(1-p3,3);  /* 3: shockwave, sparks, freed space */
        for(var k=0;k<3;k++){var pk=Math.max(0,out-k*0.12);if(pk<=0)continue;g.strokeStyle=rgba(k?'#4ade80':'#22c55e',(1-p3)*(0.9-k*0.25));g.lineWidth=(5-k*1.5)*(1-p3)+0.5;
          g.beginPath();g.arc(x,y,R*(0.9+pk*3.2),0,6.283);g.stroke()}
        for(i=0;i<24;i++){a=i/24*6.283+0.13;var d=R*(1+out*3.4)*(0.75+0.25*((i*7)%5)/5);
          g.fillStyle=rgba(i%3?'#86efac':'#ffffff',(1-p3)*0.95);g.beginPath();g.arc(x+Math.cos(a)*d,y+Math.sin(a)*d,2.2*(1-p3)+0.6,0,6.283);g.fill()}}
    }
    if(e>0.42&&q.pre){var p4=(e-0.42)/0.58,al=p4<0.15?p4/0.15:Math.max(0,1-(p4-0.6)/0.4);   /* the saving */
      var txt=ktok(q.pre)+' \u2192 '+ktok(q.post||0),yy=y-R*1.3-28*p4;g.font='800 '+Math.round(15+5*Math.min(1,p4*3))+'px '+FONT;g.textAlign='center';g.textBaseline='middle';
      g.lineWidth=4;g.strokeStyle=rgba(C.bg,al*0.9);g.strokeText(txt,x,yy);g.fillStyle=rgba('#4ade80',al);g.fillText(txt,x,yy);
      g.font='600 10.5px '+FONT;g.fillStyle=rgba(C.fg2,al);g.fillText('context compacted',x,yy+16)}
    return true})}
/* replay the compaction animation on a bot from the console: boardFx.compact('project-improver') */
window.boardFx={compact:function(p,pre,post){var id=orbFor(p)||Object.keys(orbs)[0];if(id)rowFx(id,'compacted',2600);if(id)squash.push({id:id,t0:performance.now(),pre:pre||467000,post:post||71000})},
  compacting:function(p,on){var o=orbs[orbFor(p)||Object.keys(orbs)[0]];if(!o)return;o.s.compact=Object.assign({},o.s.compact,{busy:on!==false});
    [].forEach.call(document.querySelectorAll('.srow,.card'),function(el){if(el.dataset.id===o.s.id)[].forEach.call(el.querySelectorAll('.mg,.gauge'),function(m){m.classList.toggle('cmp',on!==false)})})}};
function drawPackets(){var pn=performance.now();
  packets=packets.filter(function(p){var ph=(pn-p.t0)/p.dur;if(ph<0)return true;var ab=ends(p);if(!ab)return false;
    if(ph>=1){var o=orbs[p.to];if(p.toYou)YOU.flash=pn+1600;else if(o){o.note={text:p.label,icon:p.icon,until:pn+4200,col:p.col};rings.push({id:p.to,t0:pn,col:p.col})}return false}
    var e=ph<.5?2*ph*ph:1-Math.pow(-2*ph+2,2)/2;
    for(var j=1;j<=9;j++){var q=along(ab[0],ab[1],Math.max(0,e-j*0.03));g.fillStyle=rgba(p.col,(1-j/10)*0.8);g.beginPath();g.arc(q.x,q.y,Math.max(1,3.4-j*0.3),0,6.283);g.fill()}
    var pt=along(ab[0],ab[1],e),rot=0;if(p.icon==='handoff'){var q2=along(ab[0],ab[1],Math.min(1,e+0.03));rot=Math.atan2(q2.y-pt.y,q2.x-pt.x)+0.785}
    cico(p.icon,pt.x,pt.y,p.icon==='handoff'?24:21,p.col,rot);if(p.dev)cico(p.dev,pt.x-19,pt.y,14,C.fg2);tag(p.label,pt.x,pt.y-23,p.col);return true})}
/* a message or handoff of the last 75 s stays drawn as a fading arrow, so the path is still readable after it lands */
function drawArcs(){var t=now();(S.events||[]).forEach(function(e){if(e.kind!=='msg'&&e.kind!=='handoff')return;var age=t-e.ts;if(age>75||age<0)return;
    var a,b;if(e.kind==='msg'){a=orbs[e.project+'/'+e.sid];var ts=e.to_project?S.sessions.filter(function(s){return s.project===e.to_project})[0]:findSession(e.to);b=ts&&orbs[ts.id]}
    else{var fs=e.frm&&findSession(e.frm);a=fs&&orbs[fs.id];b=orbs[orbFor(e.project)]}
    if(!a||!b||a===b)return;var col=e.kind==='msg'?C.accent:C.warn,al=(1-age/75)*0.6;
    g.strokeStyle=rgba(col,al);g.lineWidth=1.5;g.setLineDash([2,5]);g.beginPath();for(var i=0;i<=24;i++){var q=along(a,b,0.08+0.84*i/24);if(i)g.lineTo(q.x,q.y);else g.moveTo(q.x,q.y)}g.stroke();g.setLineDash([]);
    var p1=along(a,b,0.9),p2=along(a,b,0.93),an=Math.atan2(p2.y-p1.y,p2.x-p1.x);g.fillStyle=rgba(col,al+0.2);g.beginPath();g.moveTo(p2.x+Math.cos(an)*7,p2.y+Math.sin(an)*7);g.lineTo(p2.x+Math.cos(an+2.5)*6,p2.y+Math.sin(an+2.5)*6);g.lineTo(p2.x+Math.cos(an-2.5)*6,p2.y+Math.sin(an-2.5)*6);g.closePath();g.fill()})}
/* The map draws about 30 times a second while it is on screen. It used to ask the browser for all 60 frames and
   skip half, and kept asking with the map hidden (a phone on the Now tab, a tab in the background): every one of
   those frames also made the page recompute its running animations. Now it sleeps and is woken (wakeLoop). */
var lastFrame=0,looping=false;
function loop(ms){looping=false;if(!skyVisible||document.hidden||!skyW||RM||skyMode==='tower')return;
  if(ms-lastFrame>=30){lastFrame=ms;drawSky(ms)}
  looping=true;setTimeout(function(){requestAnimationFrame(loop)},14)}
function wakeLoop(){if(looping||RM)return;looping=true;requestAnimationFrame(loop)}
/* 0.68.0 Tower: drawn by its own layer (board_tower.py, pwa/tower/tower.js) on a canvas of its own (#tower); this one is
   hidden meanwhile, which also puts this loop to sleep. Its pictures are fetched the first time it is chosen, never before. */
function renderSky(){var tw=skyMode==='tower';$('skyb').classList.toggle('tower',tw);
  if(window.boardTower)window.boardTower.render();
  if(!tw){layoutSky();if(RM&&skyW)drawSky(0);wakeLoop()}
  $('skyh').textContent=SOLO?'Now':tw?'Tower':skyMode==='office'?'Office':'Orbits';
  each('.seg button[data-sky]',function(b){b.setAttribute('aria-pressed',String(b.dataset.sky===skyMode))});}
function orbFor(project){var hit=null;Object.keys(orbs).forEach(function(id){if(orbs[id].s.project===project&&!hit)hit=id});return hit}
function rowFx(id,fx,ms){[].forEach.call(document.querySelectorAll('.srow,.card'),function(el){if(el.dataset.id!==id)return;
  el.dataset.fx='';void el.offsetWidth;el.dataset.fx=fx;clearTimeout(el.__fx);el.__fx=setTimeout(function(){el.dataset.fx=''},ms)})}
function animateEvents(prev){if(RM||!prev)return;var old={};prev.forEach(function(e){old[e.id]=1});var t0=performance.now(),n=0;
  (S.events||[]).forEach(function(e){if(old[e.id]||n>12)return;var id=e.sid?e.project+'/'+e.sid:orbFor(e.project),o=orbs[id];if(!o)return;n++;
    if(e.kind==='hstop'){var m=o.gone&&o.gone[e.aid];parts.push({id:id,t0:t0,dur:900,col:hcol(e.atype),fx:m?m.x:null,fy:m?m.y:null,dx:o.r+24,dy:-10});rings.push({id:id,t0:t0+800,col:hcol(e.atype)})}
    else if(e.kind==='hstart'){rowFx(id,'helper',700);o.note={text:'sent out a helper: '+e.atype,until:t0+3200,col:hcol(e.atype)};var a=Math.random()*6.283;parts.push({id:id,t0:t0,dur:700,col:hcol(e.atype),out:true,dx:Math.cos(a)*(o.r+22*o.k),dy:Math.sin(a)*(o.r+22*o.k)})}
    else if(e.kind==='handoff'){var fs=e.frm&&findSession(e.frm);packets.push({kind:'handoff',icon:'handoff',from:fs?fs.id:null,to:id,t0:t0+n*220,dur:2100,col:C.warn,label:'handoff note'+(e.frm?' from '+e.frm:'')})}
    else if(e.kind==='compact'){rowFx(id,'compacted',2600);squash.push({id:id,t0:t0,pre:e.pre||0,post:e.post||0});o.note={text:e.text,until:t0+5200,col:C.warn}}
    else if(e.kind==='inject'){rings.push({id:id,t0:t0,col:C.fg2});o.note={text:'picked up: '+e.text.replace(' arrived',''),until:t0+3000,col:null}}
    else if(e.kind==='msg'){var ts=e.to_project?S.sessions.filter(function(s){return s.project===e.to_project})[0]:findSession(e.to),hx=null,hy=null;
      if(!ts)Object.keys(o.h).forEach(function(a){if(String(e.to).indexOf(a)===0||a.indexOf(String(e.to))===0){hx=o.h[a].x;hy=o.h[a].y}});
      packets.push({kind:'msg',icon:e.ok===0?'error':'msg',from:id,to:ts?ts.id:null,hx:hx,hy:hy,t0:t0+n*220,dur:1900,col:e.ok===0?C.need:C.accent,label:(ts||hx!=null?'':'to '+e.to+': ')+(e.label||'message')+(e.ok===0?' (failed)':'')})}
    else if(e.kind==='result')packets.push({kind:'result',icon:e.ok===0?'error':'result',to:id,t0:t0+n*220,dur:1300,col:e.ok===0?C.need:hcol(e.atype),label:(e.label||e.text)+(e.ok===0?' (failed)':'')});
    else if(e.kind==='spawn'){o.note={text:'started '+(e.label||'a helper'),until:t0+3500,col:null}}
    else if(e.kind==='ask'){if(sentHere[id]&&t0-sentHere[id]<20000)return;packets.push({kind:'msg',icon:'ask',you:true,from:null,to:id,t0:t0+n*220,dur:1500,col:C.accent,label:e.text})}
    else if(e.kind==='need'){rings.push({id:id,t0:t0,col:C.need})}
    else if(e.kind==='stop'){rings.push({id:id,t0:t0,col:C.idle});
      /* the reply goes back to you only when the turn that just ended was one you asked for */
      var why=null;(S.events||[]).forEach(function(q){if(!why&&q.project===e.project&&q.sid===e.sid&&q.ts<e.ts&&(q.kind==='ask'||q.kind==='inject'))why=q.kind});
      if(why==='ask')packets.push({kind:'answer',icon:'answer',from:id,toYou:true,t0:t0+n*220,dur:1500,col:C.work,label:'reply ready'})}});
  /* nothing clears these while the map is not being drawn: keep them bounded */
  [packets,parts,rings,squash].forEach(function(a){if(a.length>80)a.splice(0,a.length-80)})}
/* a prompt typed into this page's own box is the one case where the device is known: it left this one */
document.addEventListener('board:prompt-sent',function(ev){try{var d=ev.detail||{},hit=null;S.sessions.forEach(function(s){if(!hit&&(s.tmux===d.session||s.project===d.session))hit=s});if(!hit||RM||!orbs[hit.id])return;
  sentHere[hit.id]=performance.now();packets.push({kind:'msg',icon:'ask',dev:device(),you:true,from:null,to:hit.id,t0:performance.now(),dur:1500,col:C.accent,label:'sent from this '+(device()==='laptop'?'computer':'phone')})}catch(e){}});
function skyHit(ev){var b=cv.getBoundingClientRect(),x=ev.clientX-b.left,y=ev.clientY-b.top,best=null,tch=window.matchMedia&&matchMedia('(pointer:coarse)').matches;
  /* a close button with another figure's speech bubble drawn over it (a crowded row) is not there to press: the tap is on the words */
  function under(o){return bubRects.some(function(r){return r.id!==o.s.id&&x>=r.x0&&x<=r.x1&&y>=r.y0&&y<=r.y1})}
  Object.keys(orbs).forEach(function(id){var o=orbs[id];if(!best&&o.xb&&Math.hypot(x-o.xb.x,y-o.xb.y)<o.xb.r+(tch?9:4)&&!under(o))best={o:o,close:true}});if(best)return best;
  Object.keys(orbs).forEach(function(id){var o=orbs[id];Object.keys(o.h).forEach(function(a){var m=o.h[a];if(m.x!=null&&Math.hypot(x-m.x,y-m.y)<12)best={o:o,m:m}});
    if(!best&&(Math.hypot(x-o.x,y-o.y)<(skyMode==='office'?46*o.k:o.r+10)||(Math.abs(x-o.x)<o.cw/2-6&&y>o.ty+o.lab-14&&y<o.ty+o.lab+20)))best={o:o}});return best}
function skyTip(ev){var h=skyHit(ev);cv.style.cursor=h?'pointer':'default';var xh=h&&h.close?h.o.s.id:null;if(xh!==xHot){xHot=xh;wakeLoop()}
  if(h&&h.close)return showTip(ev,'<b>End '+esc(h.o.s.label)+'</b><br>Types /exit after checking it is idle. Its conversation is kept.');
  if(!h){var b=cv.getBoundingClientRect(),mx=ev.clientX-b.left,my=ev.clientY-b.top;
    if(mx>YOU.x-14&&mx<YOU.x+(YOU.w||73)&&Math.abs(my-YOU.y)<15)return showTip(ev,'<b>'+esc(meName())+'</b><br>The device this page is open on (a '+DEVSAY[device()]+').<br>A prompt typed in a terminal is drawn leaving you.');
    return hideTip()}
  var s=h.o.s,lo=longOp(s);
  if(h.m){var d=h.m.d;showTip(ev,'<b>'+esc(d.type)+'</b> helper for '+esc(s.project)+famTag(d.model)+'<br>running '+dur(now()-d.start)+(d.tokens?' · '+ktok(d.tokens)+' tokens':'')+(d.stale?'<br>over 3 h: probably a missed stop event':'')+(d.what?'<br>'+esc(d.what):''))}
  else showTip(ev,'<b>'+esc(s.label)+'</b>'+famTag(s.model)+'<br>'+(STATE[s.state]||STATE.idle).t+' for '+dur(now()-s.since)+(lo?'<br>long step, '+dur(now()-lo.since)+' so far: '+esc(lo.what):'')+'<br>'+esc(ctxSay(s))+'<br>'+compactLine(s)+' · output '+ktok(s.out_n)+(s.task?'<br>'+esc(s.task):'')+(DV?'':'<br><i>click to open · shift-click to select</i>'))}
cv.addEventListener('mousemove',skyTip);cv.addEventListener('mouseleave',function(){hideTip();if(xHot){xHot=null;wakeLoop()}});
cv.addEventListener('click',function(ev){var h=skyHit(ev);if(!h&&SOLO){var bb=cv.getBoundingClientRect(),bx=ev.clientX-bb.left,by=ev.clientY-bb.top,o0=null;Object.keys(orbs).forEach(function(id){if(orbs[id].tb)o0=orbs[id]});if(o0&&Math.hypot(bx-o0.tb.x,by-o0.tb.y)<=o0.tb.r+8&&openTermOf(o0.s))return}
  if(!h)return skyTip(ev);if(h.close){hideTip();endAt(h.o.s.id);return}var p=h.o.s.project;
  if(!DV&&(ev.shiftKey||ev.ctrlKey||ev.metaKey)){toggleSel(p);return}
  if(DV&&S.sessions.every(function(s){return s.project===p})){if(openTermOf(h.o.s))hideTip();else skyTip(ev);return}go({p:[p]})});
/* On a session's own page its robot opens (or fronts) the session's terminal, every time: the terminal is opened by the
   panel code, which fronts an open panel and builds a new one after a close, so no "already opened" state lives here
   (20 Nov: after closing the terminal, the robot did nothing and only the Terminal button worked). */
function openTermOf(s){var c=window.boardControl,t=String((s&&s.tmux)||'').split(':')[0];
  if(c&&c.term&&/^[A-Za-z0-9._-]{1,80}$/.test(t)){c.term(t);return true}return false}
if(SOLO){cv.tabIndex=0;cv.setAttribute('role','button');cv.setAttribute('aria-label','Open this session’s terminal');
  cv.addEventListener('keydown',function(ev){if(ev.key!=='Enter'&&ev.key!==' ')return;var s=S.sessions[0];if(s&&openTermOf(s))ev.preventDefault()});
  document.addEventListener('click',function(ev){var b=ev.target.closest&&ev.target.closest('.card .r1 .bot');if(!b)return;
    var c=b.closest('.card'),id=c&&c.dataset.id,s=null;S.sessions.forEach(function(q){if(q.id===id)s=q});if(s)openTermOf(s)})}

/* ---------- 0.125.0: text that does not fit its slot is never cut off ----------
   A pane title (.ph h2), its hint and a session's name (#crumb .pn-nt) shrink (titles down to 62 %; a hint steps aside when its title still does not fit), and if they still do not fit
   they bounce slowly back and forth inside their slot (reduced motion: the slot scrolls sideways instead). The text sits in an
   inner span, so textContent is unchanged. Re-measured when the slot's row changes width, when fonts arrive, on a style change
   and when the text is replaced. */
var FIT=(function(){
  var SEL='.ph h2,.ph .hint,#crumb .pn-nt,#focus .fx-who b',raf=0,mos=[],ro=window.ResizeObserver?new ResizeObserver(function(){later()}):null,seen=[];
  function inner(el){var i=el.firstElementChild;if(i&&i.classList.contains('fit-in')&&el.children.length===1)return i;
    i=document.createElement('span');i.className='fit-in';while(el.firstChild)i.appendChild(el.firstChild);el.appendChild(i);return i}
  function fit(el){var i=inner(el);el.classList.add('fit');el.classList.remove('fit-b');el.style.removeProperty('--fit-o');el.style.removeProperty('font-size');
    var cs=getComputedStyle(el),pad=(parseFloat(cs.paddingLeft)||0)+(parseFloat(cs.paddingRight)||0);
    function room(){return el.clientWidth-pad}
    if(!room()||!i.offsetWidth)return;
    if(i.offsetWidth>room()&&el.tagName==='H2'){var base=parseFloat(cs.fontSize)||12,f=base;
      while(f>base*.62&&i.offsetWidth>room()){f-=.5;el.style.fontSize=f+'px'}}
    var over=i.offsetWidth-room();
    if(over>1){el.style.setProperty('--fit-o',-(over+2)+'px');el.classList.add('fit-b')}}
  function all(){raf=0;[].forEach.call(document.querySelectorAll('.ph .hint.fit-hide'),function(h){h.classList.remove('fit-hide')});
    [].forEach.call(document.querySelectorAll(SEL),function(el){
      fit(el);
      if(el.tagName==='H2'&&el.classList.contains('fit-b')){var hn=el.parentNode.querySelector('.hint');   /* the title comes first: its hint steps aside */
        if(hn&&hn.offsetWidth){hn.classList.add('fit-hide');fit(el)}}
      var par=el.closest('.ph,.pn-r1');if(ro&&par&&seen.indexOf(par)<0){seen.push(par);ro.observe(par)}});
    mos.forEach(function(m){m.takeRecords()})}   /* our own wrapping is not a reason to measure again */
  function later(){if(!raf)raf=requestAnimationFrame(all)}
  [].forEach.call(document.querySelectorAll('.ph,#crumb'),function(n){if(window.MutationObserver){var m=new MutationObserver(later);m.observe(n,{childList:true,characterData:true,subtree:true});mos.push(m)}});
  window.addEventListener('resize',later);document.addEventListener('board:style',later);
  if(document.fonts&&document.fonts.ready)document.fonts.ready.then(later);
  later();window.boardFit={run:later};return {run:later}})();

/* ---------- 0.92.0: fold any panel to its header ----------
   Every .panel with a .ph header gets a chevron button (aria-expanded) at the start of the header; a tap on the header's title
   or hint does the same. The state is kept per panel and per page kind (overview or a session's page) in localStorage (every
   access in try/catch: private windows throw). Folding hides everything but the header (CSS .panel.cc), after a short
   fade-and-shrink (none with reduced motion). A folded header keeps a badge: how many sessions need you (Orbits, Timeline,
   Sessions, Live feed), how many helpers run (Helpers), so nothing urgent hides. /wall never folds. */
var CC=(function(){if(window.__wall)return null;
  var CH='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg>',
    KIND=DV?'dv':'ov',BADGE={'p-sky':'need','p-tl':'need','p-list':'need','p-feed':'need','p-runs':'help','p-session':'sess'},NAMES={'p-session':'Session','p-sky':'Orbits','p-tl':'Timeline','p-list':'Sessions','p-feed':'Live feed','p-charts':'Charts','p-runs':'Helpers'};
  function key(id){return 'board-cc-'+KIND+'-'+id}
  /* the Live feed starts folded on a phone (the sessions are the page); every other panel starts open. An explicit choice is kept ('0' = opened). */
  function dflt(id){return id==='p-feed'&&window.matchMedia&&matchMedia('(max-width:899px)').matches}
  function load(id){try{var v=localStorage.getItem(key(id));return v===null?dflt(id):v==='1'}catch(e){return dflt(id)}}
  function save(id,on){try{if(on)localStorage.setItem(key(id),'1');else if(dflt(id))localStorage.setItem(key(id),'0');else localStorage.removeItem(key(id))}catch(e){}}
  function idOf(p){return p.id||(p.classList.contains('facts')?'p-facts':'')}
  function nameOf(p){var h=p.querySelector('.ph h2');return NAMES[idOf(p)]||(h&&h.textContent.trim())||'panel'}
  function bodies(p){return [].filter.call(p.children,function(c){return !c.classList.contains('ph')})}
  function label(p){var b=p.querySelector('.pchev'),on=p.classList.contains('cc');if(!b)return;b.setAttribute('aria-expanded',String(!on));b.setAttribute('aria-label',(on?'Expand ':'Collapse ')+nameOf(p));b.title=(on?'Expand ':'Collapse ')+nameOf(p)}
  function badge(p){var b=p.querySelector('.ccb'),k=BADGE[idOf(p)];if(!b||!k)return;var n=0,t='';
    if(k==='need'){S.sessions.forEach(function(x){if(x.state==='needs-input')n++});t=n+(n===1?' needs you':' need you')}
    else if(k==='sess'){var x0=S.sessions[0];if(x0){n=1;t=((STATE[x0.state]||STATE.idle).t)+' '+dur(now()-x0.since)}}
    else{S.sessions.forEach(function(x){n+=(x.helpers||[]).length});t=n+(n===1?' helper running':' helpers running')}
    b.hidden=!n;b.dataset.n=n;b.textContent=t;b.className='ccb'+(k==='need'?'':' q')+(k==='sess'&&x0&&x0.state==='needs-input'?' n':'');b.setAttribute('role','status')}
  function adopt(p){if(p.__cc)return;var ph=p.querySelector(':scope>.ph');if(!ph)return;p.__cc=1;ph.dataset.cc='1';
    var b=document.createElement('button');b.type='button';b.className='pchev';b.innerHTML=CH;
    var body=bodies(p)[0];if(body){if(!body.id)body.id=idOf(p)+'-body';b.setAttribute('aria-controls',body.id)}
    ph.insertBefore(b,ph.firstChild);if(BADGE[idOf(p)]){var c=document.createElement('span');c.className='ccb';c.hidden=true;ph.appendChild(c)}
    if(load(idOf(p)))p.classList.add('cc');label(p);badge(p)}
  function set(p,on,instant){if(p.classList.contains('cc')===on)return;var id=idOf(p);save(id,on);
    function fin(){p.classList.toggle('cc',on);label(p);badge(p);window.dispatchEvent(new Event('resize'));try{wakeLoop()}catch(e){}}
    var bs=bodies(p),can=!instant&&!RM&&bs.length&&p.animate&&p.offsetParent;
    if(!can){fin();return}
    p.__ccAnim&&p.__ccAnim.forEach(function(a){try{a.cancel()}catch(e){}});
    if(on){var an=bs.map(function(el){var h=el.getBoundingClientRect().height;el.style.overflow='hidden';return el.animate([{maxHeight:h+'px',opacity:1},{maxHeight:'0px',opacity:0}],{duration:170,easing:'ease'})});
      p.__ccAnim=an;Promise.all(an.map(function(a){return a.finished})).then(function(){bs.forEach(function(el){el.style.overflow=''});fin()},function(){bs.forEach(function(el){el.style.overflow=''})})}
    else{fin();var an2=bodies(p).map(function(el){var h=el.getBoundingClientRect().height;el.style.overflow='hidden';return el.animate([{maxHeight:'0px',opacity:0},{maxHeight:Math.max(h,1)+'px',opacity:1}],{duration:170,easing:'ease'})});
      p.__ccAnim=an2;Promise.all(an2.map(function(a){return a.finished})).then(function(){bodies(p).forEach(function(el){el.style.overflow=''});window.dispatchEvent(new Event('resize'))},function(){})}}
  document.addEventListener('click',function(ev){var t=ev.target;if(!t.closest)return;var ph=t.closest('.ph[data-cc]');if(!ph)return;
    if(!(t.closest('.pchev')||t===ph||t.closest('h2,.hint')))return;var p=ph.parentNode;set(p,!p.classList.contains('cc'))});
  function scan(){[].forEach.call(document.querySelectorAll('#app .panel'),function(p){if(p.querySelector(':scope>.ph'))adopt(p)})}
  scan();var mo=$('metas');if(mo&&window.MutationObserver)new MutationObserver(scan).observe(mo,{childList:true});
  function badges(){[].forEach.call(document.querySelectorAll('.panel.cc'),badge)}
  setInterval(badges,1500);  /* renderAll refreshes them too; kept at 1.5 s: it is one query when nothing is folded, and it keeps the session badge's "for 1m" and a state set outside a render current */
  return {badges:badges,set:function(id,on,instant){var p=document.getElementById(id)||document.querySelector('.'+id.replace(/^p-/,''));if(p)set(p,!!on,instant)},scan:scan,state:function(id){var p=document.getElementById(id);return !!(p&&p.classList.contains('cc'))}}})();
window.boardCollapse=CC;

/* ---------- tooltip ---------- */
var tipEl=$('tip');
function showTip(ev,htmlText){tipEl.innerHTML=htmlText;tipEl.style.display='block';var w=tipEl.offsetWidth,h=tipEl.offsetHeight,x=ev.clientX+14,y=ev.clientY+14;
  if(x+w>innerWidth-8)x=Math.max(8,ev.clientX-w-10);if(y+h>innerHeight-8)y=Math.max(8,ev.clientY-h-10);tipEl.style.left=x+'px';tipEl.style.top=y+'px'}
function hideTip(){tipEl.style.display='none'}
function tipFrom(ev){var t=ev.target;if(t===cv||t.id==='tower')return;var el=t.closest?t.closest('[data-tip]'):null;if(el)showTip(ev,esc(el.getAttribute('data-tip')));else hideTip()}
document.addEventListener('mousemove',tipFrom);document.addEventListener('click',tipFrom);
window.addEventListener('scroll',hideTip,{passive:true,capture:true});

/* ---------- timeline ---------- */
var zoom=6;
each('.seg button[data-z]',function(b){b.addEventListener('click',function(){zoom=+b.dataset.z;store('board-tl-zoom',String(zoom));renderTimeline()})});
(function(){var z=+store('board-tl-zoom');if(z===1||z===6||z===24)zoom=z})();
function lanesFor(sp){var ends=[],out=[];sp.sort(function(a,b){return a[0]-b[0]}).forEach(function(s){var i=0;while(i<ends.length&&s[0]<ends[i])i++;ends[i]=s[1];out.push([s,i])});return{n:ends.length,placed:out}}
function renderTimeline(){var box=$('tl'),body=$('tlb'),W=Math.max(240,Math.floor(body.clientWidth)),narrow=W<560,t1=now(),t0=t1-zoom*3600,n=S.sessions.length;
  if(body.clientWidth<40)return;
  $('tlh').textContent=zoom===1?'Last hour':'Last '+zoom+' hours';
  each('.seg button[data-z]',function(b){b.setAttribute('aria-pressed',String(+b.dataset.z===zoom))});
  var data=S.sessions.map(function(s){var sp=s.spans.filter(function(q){return q[1]>=t0}).map(function(q){return q.slice()});
    if(s.work_start!=null)sp.push([s.work_start,t1,'work',s.task]);if(s.wait_start!=null)sp.push([s.wait_start,t1,'wait',s.wait_what]);
    s.helpers.forEach(function(h){sp.push([h.start,t1,'helper',h.type])});
    return{s:s,sp:sp,L:lanesFor(sp.filter(function(q){return q[2]==='helper'}))}});
  /* how tall the roomy drawing would be; the overview falls back to one tight row per session when that will not fit */
  var full=24;data.forEach(function(d){full+=(narrow?17:0)+Math.max(17+d.L.n*7+(d.L.n?2:0)+6,narrow?0:28)+9});
  var avail=1e9,tight=false;
  if(!DV){var col=$('p-tl').parentNode,solo=getComputedStyle(col).display==='contents'||innerWidth<700;
    avail=innerWidth<700?$('p-tl').clientHeight-44:solo?innerHeight*0.6-60:Math.max(90,(col.clientHeight||600)*0.44-44);
    tight=full>avail}
  var bare=SOLO&&n===1,LW=bare?0:narrow?(tight?96:0):(tight?178:200),PR=10,PW=W-LW-PR;
  function X(ts){return LW+Math.max(0,Math.min(1,(ts-t0)/(t1-t0)))*PW}
  function tip(q){var k=q[2];return (k==='helper'?String(q[3])+' helper':k==='wait'?'waiting on you: '+(q[3]||'input needed'):(q[3]||'working'))+' · '+hm(q[0])+'–'+(q[1]>=t1-1?'now':hm(q[1]))+' ('+dur(q[1]-q[0])+')'}
  var o='',y=24,step=zoom===1?600:zoom===6?(PW<520?7200:3600):(PW<520?21600:10800);
  var rh=tight?Math.max(15,Math.min(24,Math.floor((avail-28)/Math.max(1,n)))):0;
  data.forEach(function(d){var s=d.s,sp=d.sp,href=esc(link({p:[s.project]}));
    if(tight){var bh=rh>=20?8:7,L0=sl(s),lab=L0.length>(narrow?13:24)?L0.slice(0,narrow?12:23)+'…':L0;
      o+='<a href="'+href+'"><text class="lbl" x="0" y="'+(y+bh+2)+'">'+esc(lab)+'</text></a><rect x="'+LW+'" y="'+(y+1)+'" width="'+PW+'" height="'+bh+'" rx="3" fill="var(--bg2)"/>';
      sp.forEach(function(q){var x1=X(q[0]),x2=Math.max(X(q[1]),x1+2);
        if(q[2]==='helper')o+='<rect x="'+x1.toFixed(1)+'" y="'+(y+bh+2)+'" width="'+(x2-x1).toFixed(1)+'" height="3" rx="1.5" opacity=".85" fill="var(--'+hvar(String(q[3]))+')" data-tip="'+esc(tip(q))+'"/>';
        else o+='<rect class="'+q[2]+'" x="'+x1.toFixed(1)+'" y="'+(y+1)+'" width="'+(x2-x1).toFixed(1)+'" height="'+bh+'" rx="3" data-tip="'+esc(tip(q))+'"/>'});
      if(rh>=19){var mx=0,pts=(s.spark||[]).filter(function(p){return p[0]+300>=t0});pts.forEach(function(p){if(p[1]>mx)mx=p[1]});
        pts.forEach(function(p){if(!p[1])return;var x1=X(p[0]),x2=X(p[0]+300);if(x2-x1<0.4)return;o+='<rect class="heat" x="'+x1.toFixed(1)+'" y="'+(y+bh+6)+'" width="'+Math.max(1,x2-x1).toFixed(1)+'" height="3" opacity="'+(0.18+0.82*Math.sqrt(p[1]/mx)).toFixed(2)+'" data-tip="'+esc(hm(p[0])+'–'+hm(p[0]+300)+' · '+ktok(p[1])+' output tokens')+'"/>'})}
      y+=rh;return}
    var laneOf=new Map();d.L.placed.forEach(function(p){laneOf.set(p[0],p[1])});
    if(bare){}else if(narrow){o+='<a href="'+href+'"><text class="lbl" x="0" y="'+(y+11)+'">'+esc(sl(s))+'</text></a>';y+=17}
    else{o+='<a href="'+href+'"><text class="lbl" x="0" y="'+(y+11)+'">'+esc(sl(s).length>27?sl(s).slice(0,26)+'…':sl(s))+'</text></a><text x="0" y="'+(y+25)+'">'+esc((STATE[s.state]||STATE.idle).t+' · '+dur(t1-s.since))+'</text>'}
    o+='<rect x="'+LW+'" y="'+(y+1)+'" width="'+PW+'" height="12" rx="3" fill="var(--bg2)"/>';
    sp.forEach(function(q){var x1=X(q[0]),x2=Math.max(X(q[1]),x1+2),k=q[2];
      if(k==='helper'){var ln=laneOf.get(q)||0;o+='<rect x="'+x1.toFixed(1)+'" y="'+(y+17+ln*7)+'" width="'+(x2-x1).toFixed(1)+'" height="5" rx="2.5" fill="var(--'+hvar(String(q[3]))+')" data-tip="'+esc(tip(q))+'"/>'}
      else o+='<rect class="'+k+'" x="'+x1.toFixed(1)+'" y="'+(y+1)+'" width="'+(x2-x1).toFixed(1)+'" height="12" rx="3" data-tip="'+esc(tip(q))+'"/>'});
    var hy=y+17+d.L.n*7+(d.L.n?2:0),mx=0;var pts=(s.spark||[]).filter(function(p){return p[0]+300>=t0});pts.forEach(function(p){if(p[1]>mx)mx=p[1]});
    pts.forEach(function(p){if(!p[1])return;var x1=X(p[0]),x2=X(p[0]+300);if(x2-x1<0.4)return;o+='<rect class="heat" x="'+x1.toFixed(1)+'" y="'+hy+'" width="'+Math.max(1,x2-x1-(x2-x1>4?1:0)).toFixed(1)+'" height="6" rx="1.5" opacity="'+(0.18+0.82*Math.sqrt(p[1]/mx)).toFixed(2)+'" data-tip="'+esc(hm(p[0])+'–'+hm(p[0]+300)+' · '+ktok(p[1])+' output tokens')+'"/>'});
    if(s.src==='registry'&&!sp.length)o+='<text x="'+(LW+6)+'" y="'+(y+11)+'" style="font-size:10.5px">no hook data until this session restarts · token activity below is from its transcript</text>';
    y=Math.max(hy+6,narrow||bare?0:y+28)+9;o+='<line class="grid" x1="'+LW+'" x2="'+(W-PR)+'" y1="'+(y-4)+'" y2="'+(y-4)+'"/>'});
  if(!n){o+='<image href="/pwa/cc-idle.svg" x="'+LW+'" y="'+(y+2)+'" width="36" height="36" opacity=".85"/><text x="'+(LW+44)+'" y="'+(y+25)+'">No live sessions</text>';y+=44}
  if(tight)y+=4;
  var ticks='';for(var ts=Math.ceil(t0/step)*step;ts<=t1;ts+=step){var x=X(ts);if(x>W-PR-52||x<LW+14)continue;ticks+='<line class="grid" x1="'+x.toFixed(1)+'" x2="'+x.toFixed(1)+'" y1="18" y2="'+(y-4)+'"/><text x="'+x.toFixed(1)+'" y="12" text-anchor="middle">'+hm(ts)+'</text>'}
  var nx=W-PR;ticks+='<text x="'+nx+'" y="12" text-anchor="end" style="fill:var(--fg);font-weight:650">now</text>';
  var nowm='<line class="nowl" x1="'+nx+'" x2="'+nx+'" y1="18" y2="'+(y-4)+'"/><circle class="nowd" cx="'+nx+'" cy="18" r="3"/>';
  box.innerHTML='<svg width="'+W+'" height="'+y+'" viewBox="0 0 '+W+' '+y+'" role="img" aria-label="Timeline of the last '+zoom+' hours for each session">'+ticks+o+nowm+'</svg>'+(LIVE&&!RM?'<i class="nowp" style="left:'+nx+'px"></i>':'')}

/* ---------- detail pages: project facts, charts, helper runs ---------- */
/* Whether a project follows the Claude Control project template (the owner, 16 Nov: "baseline 0.24.6 · game" did not
   read as that). Green: it carries the .baseline marker and baseline-check passes; amber: marker, but checks fail;
   grey: not on the template yet. The marker's version is the template it was made from or migrated to. */
function tplMk(on,gap){return '<svg class="tm'+(on?' on':'')+(gap?' gap':'')+'" viewBox="0 0 12 12" aria-hidden="true"><path d="M6 .75L11.25 6 6 11.25.75 6z" fill="currentColor" fill-opacity="'+(on?1:.16)+'" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/></svg>'}
function nameHtml(s,compact){return tplMk(String(s.label||'').charAt(0)==='\u25c6')+esc((compact?sl(s):s.label).replace(/^[\u25c6\u00b7] /,''))}
function tplBadge(m,mini){if(!m.exists)return '<span class="badge">folder not found</span>';
  if(!m.baseline)return '<span class="badge tpl'+(mini?' pn-tpl':'')+'" role="img" aria-label="Not on the project template yet" title="Not on the project template yet"><span class="ti">'+tplMk(false)+'</span>'+(mini?'':'<span class="tl"> No template</span>')+'</span>';
  var b=m.baseline,g=m.gaps_known&&m.gaps&&m.gaps.length?m.gaps:null,
      tip='Uses the Claude Control project template: migrated to (or made from) template v'+b.version+(b.profile?', '+b.profile+' profile':'')+(b.created?', since '+b.created:'')+'. '+
        (g?'baseline-check finds '+g.length+' gap'+(g.length===1?'':'s')+': '+g.join(', '):!m.gaps_known?'baseline-check is running.':m.gaps==null?'baseline-check is not installed here.':'baseline-check: every check passes.');
  var tl=esc('Uses the project template'+(g?', '+g.length+' gap'+(g.length===1?'':'s'):'')+' (v'+b.version+(b.profile?', '+String(b.profile).charAt(0).toUpperCase()+String(b.profile).slice(1):'')+')');
  return '<span class="badge tpl on'+(g?' gap':'')+(mini?' pn-tpl':'')+'" role="img" aria-label="'+tl+'" title="'+esc(tip)+'"><span class="ti">'+tplMk(true,!!g)+'</span>'+(mini?'':'<span class="tl"> Template</span><span class="bv"> - v'+esc(b.version)+(b.profile?' - '+esc(String(b.profile).charAt(0).toUpperCase()+String(b.profile).slice(1)):'')+'</span>')+'</span>'}
var PNE=null;/* the pinned row's inline note editor: {t, draft, msg, busy, force, focus} while open */
function renderCrumb(){if(!DV)return;var v=S.view,P=(S.detail||{}).projects||{},names=Object.keys(P),t=v.g&&!(v.p&&v.p.length)?title(v.g)+' group':names.length===1?names[0]:names.length+' projects';
  var o='<a class="bk" href="'+esc(link(null))+'" aria-label="Back to the Overview" title="Back to the Overview"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14.5 5.5L8 12l6.5 6.5"/></svg><span>Overview</span></a>';
  if(SOLO&&names.length===1){/* 0.112.0: the pinned session row: name (tap to rename), template mark, terminal / headphones (Conversation Flow) / power, and the note on a second line */
    var id=names[0],m=P[id]||{},s0=S.sessions[0],nm=s0&&(s0.display||s0.name)&&(s0.display||s0.name)!==id?(s0.display||s0.name):'';t=nm||id;
    var tm=s0&&s0.tmux?String(s0.tmux).split(':')[0]:'',own=!!(window.boardControl&&tm&&/^[A-Za-z0-9._-]{1,80}$/.test(tm)),nt=own&&window.boardNotes?String(boardNotes.text(tm)||''):'';
    var I=function(d,w){return '<svg width="'+(w||20)+'" height="'+(w||20)+'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+d+'</svg>'},
        pb=function(a,lab,tip,svg,cls){return '<button type="button" class="pn-b'+(cls?' '+cls:'')+'" data-pn="'+a+'" data-t="'+esc(tm)+'" aria-label="'+lab+'" title="'+tip+'">'+svg+'</button>'};
    var nameH=own?'<button type="button" class="pn-name" data-pn="rename" data-t="'+esc(tm)+'" aria-label="Rename session '+esc(t)+'" title="Rename this session here (a display name only: the tmux session, folder and memory keep theirs)"><span class="pn-nt">'+esc(t)+'</span>'+I('<path d="M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16zM13.5 6.5l4 4"/>',12)+'</button>':'<span class="pn-nt">'+esc(t)+'</span>';
    o='<div class="pn"><div class="pn-r1">'+o+tplBadge(m,true)+'<h1 class="pn-h"'+(m.path?' title="'+esc(m.path)+'"':'')+'>'+nameH+'</h1>'+(nm?'<span class="pid hide-m">'+esc(id)+'</span>':'')+'<span class="spacer"></span>';
    var ed=own&&PNE&&PNE.t===tm;
    if(own)o+='<span class="pn-acts" role="group" aria-label="Session actions">'+
      pb('term','Terminal','Open this session\u2019s terminal (Conversation Flow is in its Voice menu)',I('<rect x="2.5" y="4.5" width="19" height="15" rx="2.6"/><path d="M6.6 9.6l3 2.4-3 2.4M12 14.6h5"/>'),'pn-term')+
      pb('end','End','End this session: types /exit after a check',I('<path d="M12 3.5v8M7.2 6.6a7 7 0 1 0 9.6 0"/>'),'pn-end')+'</span>';
    o+='</div>';
    if(ed)o+='<form class="pn-ne" data-pn-form="'+esc(tm)+'"><input class="pn-ni" type="text" maxlength="'+((window.boardNotes&&boardNotes.max)||280)+'" enterkeyhint="done" autocomplete="off" aria-label="Note on this session" placeholder="What this session is for, or what to do next" value="'+esc(PNE.draft)+'"><button type="submit" class="pn-nbtn go"'+(PNE.busy?' disabled':'')+'>Save</button><button type="button" class="pn-nbtn" data-pn="ncancel" data-t="'+esc(tm)+'">Cancel</button>'+(PNE.msg?'<div class="pn-nm" role="status">'+PNE.msg+'</div>':'')+'</form>';
    else if(own)o+='<button type="button" class="pn-ns'+(nt?'':' empty')+'" data-pn="note" data-t="'+esc(tm)+'" title="'+esc(nt?'Your note: '+nt+' (tap to change)':'Add a note: what this session is for, or what to do next')+'" aria-label="'+esc(nt?'Your note: '+nt+'. Tap to change':'Add a note')+'">'+I('<path d="M5 4h14v10.5L13.5 20H5z"/><path d="M13.5 20v-5.5H19M8.5 9h7M8.5 12.5h3.5"/>',11)+'<span>'+esc(nt||'Add a note')+'</span></button>';
    else if(nt)o+='<div class="pn-ns" title="'+esc(nt)+'">'+I('<path d="M5 4h14v10.5L13.5 20H5z"/><path d="M13.5 20v-5.5H19M8.5 9h7M8.5 12.5h3.5"/>',11)+'<span>'+esc(nt)+'</span></div>';
    o+='</div>'}
  else{o+='<h1>'+esc(t)+'</h1>';
    if(names.length>1)names.forEach(function(p){o+='<a class="chip" href="'+esc(link({p:[p]}))+'">'+esc(p)+'</a>'})}
  if($('crumb').dataset.o!==o){var ae=document.activeElement,hadF=!!(ae&&ae.classList&&ae.classList.contains('pn-ni')),se=hadF?ae.selectionStart:0;$('crumb').dataset.o=o;$('crumbl').innerHTML=o;
    if(PNE){var ni=$('crumbl').querySelector('.pn-ni');if(ni&&(hadF||PNE.focus)){PNE.focus=false;ni.focus();var q=hadF?se:ni.value.length;try{ni.setSelectionRange(q,q)}catch(e){}}}
    try{document.dispatchEvent(new CustomEvent('board:crumb'))}catch(e){}}
  document.title=t+' · Claude Control'}
/* the pinned session row's buttons (0.112.0): each calls the module that owns the feature */
function pneShut(){PNE=null;renderCrumb()}
function pneSave(){if(!PNE||PNE.busy||!window.boardNotes)return;var me=PNE;me.busy=true;me.msg='';renderCrumb();
  boardNotes.put(me.t,me.draft,me.force?{force:true,base:me.base}:null).then(function(j){if(PNE!==me)return;me.busy=false;
    if(j.ok){PNE=null;if(window.boardToast)boardToast(j.note?'Note saved':'Note cleared',{kind:'ok',ms:1600})}
    else if(j.changed){me.force=true;me.base=j.note?j.note.at:0;me.msg='Changed on another screen: '+(j.note?'“'+esc(j.note.text)+'”':'it was cleared')+'. Save again to replace it with yours.'}
    else me.msg='Not saved: '+esc(j.error||'refused');
    me.focus=true;renderCrumb()})}
/* the pinned session row's buttons (0.112.0, note inline 0.113.0): each calls the module that owns the feature */
document.addEventListener('click',function(ev){var b=ev.target.closest&&ev.target.closest('#crumb [data-pn]');if(!b)return;var t=b.dataset.t,c=window.boardControl,a=b.dataset.pn;
  if(a==='rename'&&window.boardNames)boardNames.edit(t);
  else if(a==='note'&&window.boardNotes){if(PNE&&PNE.t===t&&b.classList.contains('pn-b')){pneShut();return}PNE={t:t,draft:String(boardNotes.text(t)||''),msg:'',busy:false,force:false,focus:true};renderCrumb()}
  else if(a==='ncancel')pneShut();
  else if(a==='term'&&c)c.term(t);else if(a==='flow'&&c&&c.flow)c.flow(t);else if(a==='end'&&c&&c.end)c.end(t)});
document.addEventListener('submit',function(ev){var f=ev.target.closest&&ev.target.closest('#crumb [data-pn-form]');if(!f)return;ev.preventDefault();pneSave()});
document.addEventListener('input',function(ev){var i=ev.target;if(PNE&&i.classList&&i.classList.contains('pn-ni')&&i.closest('#crumb')){var v=i.value.replace(/[\r\n]+/g,' ');if(v!==i.value)i.value=v;PNE.draft=v}});
document.addEventListener('keydown',function(ev){if(ev.key==='Escape'&&PNE&&ev.target.classList&&ev.target.classList.contains('pn-ni')){ev.preventDefault();ev.stopPropagation();pneShut()}},true);
['board:control-ready','board:notes','board:names'].forEach(function(n){document.addEventListener(n,function(){try{renderCrumb()}catch(e){}})});
/* one project's standing facts, ranked: notes waiting for it and baseline gaps first (only when there are any),
   then where STATUS.md says it is; "nothing waiting" is one quiet line, so its absence is never ambiguous */
function factsHtml(id,m){var ss=S.sessions.filter(function(s){return s.project===id}),hand=ss.length&&ss[0].handoff,o='<article class="panel facts"><div class="ph"><h2>Status</h2><span class="hint">'+(m.status&&m.status.length&&m.status_at?'STATUS.md · updated <span data-since="'+m.status_at+'"></span> ago':'')+'</span></div>';
  if(hand)o+='<div class="flag">'+ico('handoff','warn',15)+'<div>'+hand.n+' handoff note'+(hand.n===1?'':'s')+' waiting <span>· newest '+esc(fDH.format(new Date(hand.newest*1000)))+'</span></div></div>';
  var gaps=m.exists&&m.gaps_known&&m.gaps&&m.gaps.length?m.gaps:null;
  if(gaps)o+=det('gaps:'+id,'flag',ico('error','warn',15)+'<div>'+gaps.length+' baseline gap'+(gaps.length===1?'':'s')+'</div>','<ul>'+gaps.map(function(x){return '<li>'+esc(x)+'</li>'}).join('')+'</ul>');
  if(m.status&&m.status.length)m.status.forEach(function(l){var k=/^([A-Z][A-Za-z ]{1,16}:)\s+(.*)$/.exec(l);o+='<p>'+(k?'<b>'+esc(k[1])+'</b> '+esc(k[2]):esc(l))+'</p>'});
  var fine=[];if(!(m.status&&m.status.length))fine.push(m.exists?'no docs/STATUS.md':'its folder was not found');
  if(!hand)fine.push('no handoff notes waiting');
  if(m.exists&&!gaps)fine.push(!m.gaps_known?'baseline check running…':m.gaps==null?'baseline not checked (baseline-check is not installed here)':'every baseline check passes');
  if(fine.length){fine[0]=fine[0].charAt(0).toUpperCase()+fine[0].slice(1);o+='<div class="fine">'+fine.join(' · ')+'</div>'}
  return o+'</article>'}
function renderMetas(){if(!DV)return;var P=(S.detail||{}).projects||{},o='';
  if(SOLO&&Object.keys(P).length===1){var k=Object.keys(P)[0],el=$('metas');o=factsHtml(k,P[k]);if(el.dataset.o!==o){el.dataset.o=o;keepFocus(el,function(){el.innerHTML=o});tick()}return}
  Object.keys(P).sort().forEach(function(id){var m=P[id],ss=S.sessions.filter(function(s){return s.project===id}),hand=ss.length&&ss[0].handoff,runs=((S.detail||{}).runs||[]).filter(function(r){return r.project===id}).length;
    o+='<article class="panel meta"><h3>'+tplMk(!!m.baseline,m.baseline&&m.gaps_known&&m.gaps&&m.gaps.length)+esc(id)+' '+tplBadge(m)+'</h3>';
    if(m.path)o+='<div class="path">'+esc(m.path)+'</div>';
    o+='<dl><dt>Sessions</dt><dd>'+(ss.length?ss.length+' live · '+ss.map(function(s){return (STATE[s.state]||STATE.idle).t}).join(', '):'none live right now')+'</dd>';
    o+='<dt>Baseline gaps</dt><dd>'+(!m.exists?'–':!m.gaps_known?'checking…':m.gaps==null?'not checked (baseline-check is not installed here)':m.gaps.length?m.gaps.map(function(x){return '✗ '+esc(x)}).join('<br>'):'none: every check passes')+'</dd>';
    if(m.status&&m.status.length)o+='<dt>STATUS.md</dt><dd>'+m.status.map(esc).join('<br>')+(m.status_at?'<br><span style="color:var(--mut)">updated <span data-since="'+m.status_at+'"></span> ago</span>':'')+'</dd>';
    o+='<dt>Handoff</dt><dd>'+(hand?hand.n+' note'+(hand.n===1?'':'s')+' in its handoff file · newest '+esc(fDH.format(new Date(hand.newest*1000))):'no notes waiting')+'</dd>';
    o+='<dt>Helpers</dt><dd>'+ss.reduce(function(a,s){return a+s.helpers.length},0)+' running · '+runs+' finished runs on record</dd></dl></article>'});
  var el=$('metas');if(el.dataset.o!==o){el.dataset.o=o;el.innerHTML=o}}
function renderCharts(){if(!DV)return;var box=$('charts'),W=Math.max(180,Math.floor(box.clientWidth)),t1=Math.floor(now()/300)*300+300,t0=t1-86400,PL=44,PW=W-PL-8,o='';
  function X(ts){return PL+(ts-t0)/(t1-t0)*PW}
  var step=PW<520?21600:10800,axis='';for(var ts=Math.ceil(t0/step)*step;ts<t1;ts+=step){axis+='<text x="'+X(ts).toFixed(1)+'" y="STAMP" text-anchor="middle">'+hm(ts)+'</text>'}
  S.sessions.forEach(function(s){var pts=(s.spark||[]).filter(function(p){return p[0]>=t0}),mo=0,mc=Math.max(ctxWin(s)*1.08,s.ctx_n);pts.forEach(function(p){if(p[1]>mo)mo=p[1];if(p[2]>mc)mc=p[2]});
    o+='<div class="chart"><h4>'+nameHtml(s)+' <span>· '+esc(s.who)+' · output '+ktok(s.out_today)+' today · context now '+ktok(s.ctx_n)+'</span></h4>';
    if(!pts.length){o+='<p class="cap">No transcript activity in the last 24 hours.</p></div>';return}
    var H=64,bw=Math.max(1.2,PW/288-0.6),a='<svg width="'+W+'" height="'+(H+18)+'" role="img" aria-label="Output tokens per 5 minutes, last 24 hours"><text x="'+(PL-6)+'" y="10" text-anchor="end">'+ktok(mo)+'</text><text x="'+(PL-6)+'" y="'+H+'" text-anchor="end">0</text><line class="grid" x1="'+PL+'" x2="'+(W-8)+'" y1="'+H+'" y2="'+H+'"/>';
    pts.forEach(function(p){if(!p[1])return;var h=Math.max(1.5,p[1]/mo*(H-6));a+='<rect class="bar" x="'+X(p[0]).toFixed(1)+'" y="'+(H-h).toFixed(1)+'" width="'+bw.toFixed(1)+'" height="'+h.toFixed(1)+'" rx="1" data-tip="'+esc(hm(p[0])+'–'+hm(p[0]+300)+' · '+ktok(p[1])+' output tokens')+'"/>'});
    a+=axis.replace(/STAMP/g,String(H+14))+'</svg><p class="cap">Output tokens per 5 minutes</p>';
    function Y(v){return H-v/mc*(H-6)}
    var c='<svg width="'+W+'" height="'+(H+4)+'" role="img" aria-label="Context size, last 24 hours"><text x="'+(PL-6)+'" y="10" text-anchor="end">'+ktok(mc)+'</text><text x="'+(PL-6)+'" y="'+H+'" text-anchor="end">0</text><line class="grid" x1="'+PL+'" x2="'+(W-8)+'" y1="'+H+'" y2="'+H+'"/>';
    [[S.thresholds.ctx_amber,'warn',ktok(S.thresholds.ctx_amber)],[S.thresholds.ctx_red,'need',ktok(S.thresholds.ctx_red)],[ctxWin(s),'fg','auto-compact '+ktok(ctxWin(s))]].forEach(function(r){if(r[1]!=='fg'&&r[0]>=ctxWin(s)*0.97)return;var yy=Y(r[0]).toFixed(1);c+='<line class="ref" stroke="var(--'+r[1]+')" x1="'+PL+'" x2="'+(W-8)+'" y1="'+yy+'" y2="'+yy+'"/><text x="'+(W-10)+'" y="'+(yy-3)+'" text-anchor="end">'+r[2]+'</text>'});
    var path='',prev=null;pts.forEach(function(p){if(!p[2])return;var x=X(p[0]+150).toFixed(1),yy=Y(p[2]).toFixed(1);path+=(prev!=null&&p[0]-prev<=900?'L':'M')+x+' '+yy;prev=p[0];
      c+='<rect class="hit" x="'+X(p[0]).toFixed(1)+'" y="0" width="'+Math.max(3,PW/288).toFixed(1)+'" height="'+H+'" data-tip="'+esc(hm(p[0])+' · context '+ktok(p[2]))+'"/>'});
    c+='<path class="ctx" d="'+path+'"/></svg><p class="cap">Context size (tokens in the window); a drop is a compaction or a fresh start</p>';
    o+=a+c+'</div>'});
  if(!S.sessions.length)o='<p class="empty">No live session in this view.</p>';
  var sig=W+'|'+Math.floor(now()/60)+'|'+S.sessions.map(function(s){return s.id+':'+(s.spark||[]).length+':'+s.ctx_n}).join();if(box.dataset.sig!==sig){box.dataset.sig=sig;box.innerHTML=o}}
function renderRuns(){if(!DV)return;var runs=(S.detail||{}).runs||[],multi=Object.keys((S.detail||{}).projects||{}).length>1,mx=1,o='';
  runs.forEach(function(r){if(r.tokens>mx)mx=r.tokens});S.sessions.forEach(function(s){s.helpers.forEach(function(h){if(h.tokens>mx)mx=h.tokens})});
  function row(when,proj,type,ran,tok,live){return '<tr><td class="num">'+when+'</td>'+(multi?'<td>'+esc(proj)+'</td>':'')+'<td><i style="background:var(--'+hvar(type)+')"></i>'+esc(type)+'</td><td class="r num">'+ran+'</td><td class="num">'+(tok?ktok(tok):'–')+(tok?'<span class="bar" style="width:'+Math.max(2,Math.round(tok/mx*90))+'px'+(live?';opacity:.6':'')+'"></span>':'')+'</td></tr>'}
  S.sessions.forEach(function(s){s.helpers.forEach(function(h){o+=row('<b style="color:var(--work)">running</b>',s.project,h.type,'<span data-since="'+h.start+'"></span>'+(h.stale?' ?':''),h.tokens,true)})});
  runs.forEach(function(r){o+=row(esc(fDH.format(new Date(r.start*1000))),r.project,r.type,dur(r.secs),r.tokens,false)});
  var html=o?'<table class="runs"><tr><th>Started</th>'+(multi?'<th>Project</th>':'')+'<th>Helper</th><th class="r">Ran</th><th>Tokens</th></tr>'+o+'</table>':'<p class="empty">No helper has run yet.</p>';
  if(SOLO){var nr=S.sessions.reduce(function(a,s){return a+s.helpers.length},0);$('runshint').textContent=nr+' running · '+runs.length+' finished'}
  var el=$('runs'),sig=JSON.stringify([runs.length,runs[0],S.sessions.map(function(s){return s.helpers})]);if(el.dataset.sig!==sig){el.dataset.sig=sig;el.innerHTML=html;tick()}}

/* 0.110.3: scroll containers inside cards: mark the ones with more rows below so a half-cut row reads as "scrolls", never as clipped */
function fadeScroll(){['feedb','runs','listb','tlb'].forEach(function(id){var e=$(id);if(!e)return;var on=e.offsetParent&&e.scrollHeight>e.clientHeight+2&&e.scrollTop+e.clientHeight<e.scrollHeight-2;e.classList.toggle('fadescroll',!!on)});
  each('.dvtop,.dvtop .cards',function(e){var on=e.offsetParent&&getComputedStyle(e).overflowY==='auto'&&e.scrollHeight>e.clientHeight+2&&e.scrollTop+e.clientHeight<e.scrollHeight-2;e.classList.toggle('fadescroll',!!on)})}
var fadeSoon=(function(){var q=0;function go(){if(q)return;q=requestAnimationFrame(function(){q=0;fadeScroll()})}
  document.addEventListener('scroll',go,true);addEventListener('resize',go);setInterval(go,10000);setTimeout(go,300);return go})();  /* rows change in renderAll, which calls it; the timer is only a safety net */
/* ---------- fit: the overview must sit inside one screen; say so honestly when it does not ---------- */
function measureFit(){var vh=innerHeight,vw=innerWidth,bad=[];
  if(root.scrollHeight>vh+1||document.body.scrollHeight>vh+1)bad.push('page');
  each('#app .tile,#app .panel,#app header,#app .tabs,#app #nav,#app #needbar',function(el){if(!el.offsetParent)return;var r=el.getBoundingClientRect(),id=el.id||el.className;
    if(r.bottom>vh+1||r.right>vw+1)bad.push(id);else if(el.classList.contains('panel')&&r.height<70&&!el.classList.contains('cc'))bad.push(id+':squeezed')});
  /* 0.105.0: on a phone the Sessions list is never a scroller of a row or two (a scorer saw 158 px, one and a half rows, text cut mid-line):
     when the list body is squeezed under min(360 px, 40% of the screen: about four rows) with more behind it, the page scrolls instead and the list shows every row (0.110.0: was 180 px / 30%, which left 2.5 of 7 rows on a 436 x 897 phone) */
  if(vw<700){var lb=$('listb');if(lb&&lb.offsetParent&&lb.scrollHeight>lb.clientHeight+2&&lb.clientHeight<Math.min(360,vh*0.4))bad.push('list:squeezed')}
  return bad}
function checkFit(){if(DV){root.dataset.fit='n/a';return}
  /* try the one-screen layout first every time; only a viewport that truly cannot hold it scrolls.
     0.141.2: the trial drops the page to one screen, which clamps the page's scroll to the top; a row that changes height
     (a ticking timer wrapping a line) re-runs this every few seconds, so a phone scrolled down was thrown back up. Put it back. */
  var y=scrollY,ps=['listb','feedb','tlb'].map(function(id){var e=$(id);return e?e.scrollTop:0});
  var was=root.classList.contains('scroll');if(was){root.classList.remove('scroll');renderSky();renderTimeline()}
  var bad=innerHeight<470?['short viewport']:measureFit();
  root.dataset.fit=bad.length?'overflow:'+bad.join(','):'ok';
  if(bad.length){root.classList.add('scroll');renderSky();renderTimeline()}
  if(was||bad.length){['listb','feedb','tlb'].forEach(function(id,i){var e=$(id);if(e&&e.scrollTop!==ps[i])e.scrollTop=ps[i]});if(scrollY!==y)window.scrollTo(scrollX,y)}}

/* ---------- data flow ---------- */
/* alerts on this device for sessions that no longer wait on you are cleared whenever the board is open */
var tidyAt=0;function tidyAlerts(){if(Date.now()-tidyAt<5000||document.hidden||!('serviceWorker' in navigator))return;tidyAt=Date.now();
  var need={};(S.sessions||[]).forEach(function(s){if(s.state==='needs-input')need[s.id]=1});
  navigator.serviceWorker.getRegistration().then(function(r){return r&&r.getNotifications()}).then(function(ns){(ns||[]).forEach(function(n){if(n.tag&&n.tag!=='test'&&!need[n.tag]&&!S.demo)n.close()})}).catch(function(){})}
/* Chime (Aa panel, off unless switched on): a soft two-note sound when a session starts waiting on you while
   the board is on screen. Never while you are typing; with the board closed the phone's own alert sound plays. */
var chimeCtx=null,chimeSeen=null;
function chimeOn(){return store('board-chime')==='on'}
function chimeWake(){try{if(!chimeCtx)chimeCtx=new (window.AudioContext||window.webkitAudioContext)();if(chimeCtx.state==='suspended')chimeCtx.resume()}catch(e){}}
function chime(){if(!chimeCtx)return;try{var t=chimeCtx.currentTime;[[659.25,0],[880,0.13]].forEach(function(n){var o=chimeCtx.createOscillator(),g=chimeCtx.createGain();
    o.type='sine';o.frequency.value=n[0];g.gain.setValueAtTime(0.0001,t+n[1]);g.gain.exponentialRampToValueAtTime(0.09,t+n[1]+0.02);g.gain.exponentialRampToValueAtTime(0.0001,t+n[1]+0.55);
    o.connect(g);g.connect(chimeCtx.destination);o.start(t+n[1]);o.stop(t+n[1]+0.6)})}catch(e){}}
document.addEventListener('pointerdown',function(){if(chimeOn())chimeWake()},{capture:true,passive:true});
function chimeCheck(){var now={};(S.sessions||[]).forEach(function(s){if(s.state==='needs-input')now[s.id+'@'+s.since]=1});
  var fresh=chimeSeen&&Object.keys(now).some(function(k){return !chimeSeen[k]});chimeSeen=now;
  var a=document.activeElement,typing=a&&(a.tagName==='TEXTAREA'||a.tagName==='INPUT');
  if(fresh&&chimeOn()&&!document.hidden&&!typing&&!S.demo)chime()}
/* Each snapshot used to redraw the whole timeline and re-measure every panel (two forced layouts) although
   nothing they depend on had changed. Both now keep a signature of their inputs: the timeline is redrawn when a
   bar changes or the clock has moved it a pixel; the fit is re-measured when the session count, the window, the
   tab or the alarm changes, and every 15th snapshot regardless. `gen` counts layout changes (resize, tab, dock). */
var gen=0,tlSig='',fitSig='',fitN=0,subs=[];
function timelineSoon(force){var px=Math.max(4,zoom*3600/700),sig=[gen,zoom,Math.floor(now()/px),S.sessions.map(function(s){var l=s.spans&&s.spans.length?s.spans[s.spans.length-1]:0;
    return [s.id,s.state,s.label,s.spans?s.spans.length:0,l&&l[1],s.work_start,s.wait_start,s.helpers.length,(s.spark||[]).length].join(':')}).join('|')].join('~');
  if(!force&&sig===tlSig)return;tlSig=sig;renderTimeline()}
function fitSoon(force){var sig=[gen,S.sessions.length,tab,S.kpi.needs>0,(S.events||[]).length>0,Object.keys(S.groups||{}).length,root.classList.contains('scroll'),(function(){var l=$('listb');return l?l.clientHeight+'/'+l.scrollHeight:''})()].join('|');
  if(!force&&sig===fitSig&&++fitN<15)return;fitSig=sig;fitN=0;checkFit();fitSig=[gen,S.sessions.length,tab,S.kpi.needs>0,(S.events||[]).length>0,Object.keys(S.groups||{}).length,root.classList.contains('scroll'),(function(){var l=$('listb');return l?l.clientHeight+'/'+l.scrollHeight:''})()].join('|')}
/* 0.106.1: the list can shrink after the first fit (feed, timeline, fonts settle): look again when its box changes size (same signature = no work) */
(function(){var t=null;try{new ResizeObserver(function(){clearTimeout(t);t=setTimeout(function(){fitSoon(false)},150)}).observe($('listb'))}catch(e){}})();
document.addEventListener('board:names',function(){setTimeout(function(){fitSoon(true)},60)});
/* 0.140.13/14: /exit (or any end) inside the session being viewed: a bar says it ended, counts down and goes back to the Overview, instead of leaving a blank session with no terminal; Stay keeps the page (to read what it last did), and a restart within the wait takes the bar away. Only once this page has seen the session up: opening an ended session to read its history stays put. */
var EW={live:false,t:0,secs:6};
function endUp(){return (S.sessions||[]).some(function(s){return s.state!=='ended'})}
function endStop(){clearInterval(EW.t);EW.t=0;var b=$('endbar');if(b)b.remove()}
function endHome(){endStop();try{sessionStorage.setItem('board-ended',(S.view.p||[''])[0])}catch(e){}go({})}
function endWatch(){if(!SOLO||!LIVE||window.__wall)return;
  if(endUp()){EW.live=true;endStop();return}
  if(!EW.live||EW.t)return;
  var left=EW.secs,b=document.createElement('div');b.id='endbar';b.setAttribute('role','status');
  b.innerHTML='<span>This session has ended. <span class="eb-n"></span></span><button type="button" data-eb="go">Overview now</button><button type="button" data-eb="stay">Stay</button>';
  var n=b.querySelector('.eb-n');function say(){n.textContent='Back to the Overview in '+left+' s'}say();
  b.addEventListener('click',function(ev){var w=ev.target.closest('[data-eb]');if(!w)return;if(w.dataset.eb==='go')endHome();else{EW.live=false;endStop()}});
  document.body.appendChild(b);
  EW.t=setInterval(function(){if(endUp())return endStop();if(--left<=0)return endHome();say()},1000)}
if(!SOLO)setTimeout(function(){try{var n=sessionStorage.getItem('board-ended');if(n){sessionStorage.removeItem('board-ended');if(window.boardToast)window.boardToast(n+' ended: back on the Overview')}}catch(e){}},900);
function renderAll(force){tidyAlerts();endWatch();chimeCheck();renderShares();renderLink();renderClock();renderPower();renderKpis();renderPg();renderRings();renderCrumb();renderMetas();renderList();renderFeed();renderSky();timelineSoon(force);renderCharts();renderRuns();$('demo').hidden=!S.demo;fitHeader();fitSoon(force);try{fadeSoon();CC.badges()}catch(e){}
  for(var i=0;i<subs.length;i++)try{subs[i](S)}catch(e){}}
/* A new board version on @@HOST@@: an open page (often the installed app, left open for days) picks it up.
   With nothing in hand (no terminal open, nothing typed, no viewer) it reloads by itself; otherwise the
   version stamp turns into an "update" button so a terminal is never cut off mid-use. */
var PAGEVER=(function(e){return e?(e.getAttribute('data-board')||e.textContent):''})(document.querySelector('.ver'));  /* the board's own stamp, not the app's version shown in the heading */
function verKey(v){return String(v||'').replace(/\+$/,'')}
function newVersion(v){if(!v||!PAGEVER||verKey(v)===verKey(PAGEVER)||window.__upd)return;window.__upd=1;
  var busy=document.querySelector('.ctl-term,#shview')||[].some.call(document.querySelectorAll('textarea,input[type=text]'),function(t){return t.value});
  if(!busy){setTimeout(function(){location.reload()},1500);return}
  var el=document.querySelector('.ver');if(el){el.classList.remove('inapp');el.textContent='update to '+v.replace(/\u00b7.*/,'')+' \u21bb';el.classList.add('upd');el.title='A new version is on @@HOST@@: tap to reload';
    el.addEventListener('click',function(e){e.preventDefault();location.reload()})}}
/* The stream sends the first snapshot whole and then only what changed (data.d): top-level parts that differ,
   the sessions that differ, and the order of all of them. Anything not sent is kept from the copy in hand. A
   delta that names a session this page has never seen (it cannot happen on one stream) asks for a whole one. */
var dirty=false;
function take(data){try{newVersion(data.ver)}catch(x){}try{(data.sessions||[]).forEach(function(q){q.colour=pcol(q)})}catch(x){}var prev=S.events,old={};S.sessions.forEach(function(s){old[s.id]=s});
  if(data.d){var ch={},lost=false;(data.sessions||[]).forEach(function(s){ch[s.id]=s});
    var list=(data.order||[]).map(function(id){var s=ch[id]||old[id];if(!s)lost=true;return s});
    /* open the stream again rather than poll: a new connection starts with a whole snapshot, and nothing this
       delta carried is lost if one request fails */
    if(lost){reopen();return}
    var full={};Object.keys(S).forEach(function(k){full[k]=S[k]});Object.keys(data).forEach(function(k){full[k]=data[k]});full.sessions=list;delete full.d;delete full.order;
    /* events_h: [the new events, how many to keep]: put them on top of the list in hand */
    if(full.events_h){full.events=full.events_h[0].concat(S.events||[]).slice(0,full.events_h[1]);delete full.events_h}data=full}
  /* spans_t / spark_t: [how many of the last entries in hand are replaced, the entries that replace them] */
  data.sessions.forEach(function(s){var p=old[s.id]||{};['spans','spark'].forEach(function(k){var t=s[k+'_t'];
    if(t){var base=p[k]||[];s[k]=base.slice(0,Math.max(0,base.length-t[0])).concat(t[1]).slice(-700);delete s[k+'_t']}else if(!s[k])s[k]=p[k]||[]})});data.live=S.live;S=data;skew=S.now-Date.now()/1000;lastRx=Date.now();
  /* a turn that just finished gets its cheer; the list is drawn again when it is over, so the figure goes back to idle */
  if(booted&&!RM&&!document.hidden){var chn=0;S.sessions.forEach(function(s){var p=old[s.id];if(p&&p.state==='working'&&s.state==='idle'){CHEER[s.id]=performance.now();chn++}});
    if(chn)setTimeout(function(){try{renderList()}catch(e){}},CHEER_MS+80)}
  /* a hidden tab keeps the data and draws nothing; it catches up in one go when it is looked at again */
  if(document.hidden){dirty=true;chimeCheck();for(var i=0;i<subs.length;i++)try{subs[i](S)}catch(e){}return}  /* the tab title's count still follows */
  beat();renderAll();animateEvents(prev)}
document.addEventListener('visibilitychange',function(){root.classList.toggle('away',document.hidden);if(!document.hidden){if(dirty){dirty=false;renderAll(true)}wakeLoop()}});
/* a poll that was already on its way when the stream came back is dropped: it is older than what the stream sent */
function poll(){fetch('api/state'+QS,{cache:'no-store'}).then(function(r){return r.json()}).then(function(d){if(mode==='stream')return;take(d)}).catch(function(){})}
function reopen(){try{if(es)es.close()}catch(e){}es=null;connect()}
var es=null,errs=0,pollTimer=null;
function startPolling(){if(pollTimer)return;mode='poll';poll();pollTimer=setInterval(poll,4000)}
function connect(){if(!LIVE)return;if(!window.EventSource)return startPolling();
  es=new EventSource('events'+QS);
  es.onmessage=function(m){errs=0;if(pollTimer){clearInterval(pollTimer);pollTimer=null}mode='stream';try{take(JSON.parse(m.data))}catch(e){}};
  es.addEventListener('hb',function(){errs=0;lastRx=Date.now();beat()});
  es.onerror=function(){errs++;if(errs>=3)startPolling()}}
each('.seg button[data-sky]',function(b){b.addEventListener('click',function(){skyMode=b.dataset.sky;try{var q=new URLSearchParams(location.search);if(skyMode!=='orbits')q.set('sky',skyMode);else q.delete('sky');var qs=q.toString().replace(/%2C/g,',');history.replaceState(null,'',qs?'?'+qs:location.pathname)}catch(e){}cardSig={};renderAll()})});
var tab='now';
each('.tabs button',function(b){b.addEventListener('click',function(){tab=b.dataset.tab;setTab()})});
function setTab(){gen++;$('main').dataset.tab=tab;each('.tabs button,[data-navtab]',function(b){b.setAttribute('aria-pressed',String((b.dataset.tab||b.dataset.navtab)===tab))});skyW=0;renderSky();renderTimeline();checkFit()}

/* ---------- the key: every figure and symbol, drawn from the same table the board uses ---------- */
function legendHtml(){
  function it(svg,name,desc){return '<div class="lg"><span class="lgi">'+svg+'</span><span><b>'+name+'</b><br>'+desc+'</span></div>'}
  function sec(t,a){return '<h4>'+t+'</h4><div class="lgg">'+a.join('')+'</div>'}
  function B(st,m,cv){return botSvg({state:st,model:m,cv:cv,size:46})}
  function D(cv,m,faded){return botSvg({state:faded?'idle':'working',model:m,cv:cv,mini:true,size:28,faded:faded})}
  function I(n,c){return ico(n,c,24)}
  function G(f,c,only){var T=S.thresholds,sc=T.ctx_window*1.08,o='<span class="gauge" style="display:inline-block">'+(only?'':'<b style="width:'+(f*100)+'%;background:var(--'+c+')"></b>');
    [T.ctx_amber,T.ctx_red].forEach(function(v){if(v<T.ctx_window*0.97)o+='<u style="left:'+(v/sc*100).toFixed(1)+'%"></u>'});return o+'<em style="left:'+(100/1.08).toFixed(1)+'%"></em></span>'}
  return sec('A session is CC, a small floating robot: what it is doing',[it(B('working','opus'),'Working','typing on its light keyboard, eyes scanning, thruster flickering'),
    it(B('long','opus')+'<span class="hourglass" style="display:inline-flex">'+I('long','warn')+'</span>','Long step','one tool call running for over a minute, with the time so far'),
    it(B('needs-input','opus')+I('perm','need'),'Waiting on you','waving at you: it cannot go on until you answer'),
    it(B('idle','opus')+I('zz','idle'),'Idle','eyes closed, ready for a request')])+
  sec('Which model: the letter on its chest (in Office, on its laptop lid)',[it(B('working','haiku'),'Haiku','H'),it(B('working','sonnet'),'Sonnet','S'),it(B('working','opus'),'Opus','O'),it(B('working','fable'),'Fable','F'),it(B('working',''),'Another model','a plain chest light')])+
  sec('Context: how much a session is holding, in tokens (the gauge, the ring, the desk bar)',[
    it(G(0.2,'accent'),'Under '+ktok(S.thresholds.ctx_amber)+': fine','work freely'),
    it(G(0.45,'warn'),'From '+ktok(S.thresholds.ctx_amber)+': compact at next break','save state, then /compact or /clear'),
    (S.thresholds.ctx_red<S.thresholds.ctx_window*0.97?it(G(0.75,'need'),'From '+ktok(S.thresholds.ctx_red)+': checkpoint now','start nothing new; save state'):''),
    it(G(0,'accent',true),'Bright tick: auto-compact','fires at about '+ktok(S.thresholds.ctx_window)+' (from '+esc(S.thresholds.ctx_window_src||'settings')+')'),
    it(I('compact','warn'),'Compacted','replaced by a summary: auto, idle (parked 54 min) or manual (blue)'),
    it(I('compact','warn')+'<b style="color:var(--warn)">3×</b>','Three or more','each one loses more: /clear + a resume note'),
    it(I('error','need'),'No state file first','auto or idle compaction, nothing written to STATUS.md or a resume note in the 30 min before')])+
  '<p class="lgn">Thin ticks are band edges. Figures are tokens.</p>'+
  sec('A helper (subagent) is a drone: colour says its job',[it(D('h1','haiku'),'explorer','reads and searches'),it(D('h2','sonnet'),'implementer','writes the change'),it(D('h3','opus'),'reviewer','reads the diff'),it(D('h4','haiku'),'verifier','runs the checks'),it(D('h5','fable'),'any other helper','in its own colour'),it(D('h1','haiku',true),'Faded','over 3 h: probably a missed stop')])+
  sec('Gemini has its own robot: the chest says which model',[it(D('gm','gemini-neon'),'Neon','the deep tier: reviews, hard problems'),it(D('gm','gemini-carbon'),'Carbon','the balanced tier: the usual one'),it(D('gm','gemini-hydrogen'),'Hydrogen','the fast tier: media, summaries'),it(D('gm','gemini'),'Gemini','model not known')])+
  sec(esc(meName())+' and your devices',[it(I('you','accent'),esc(meName()),'requests leave from here, replies come back'),it(I('phone','fg2'),'Phone','this page is open on a narrow screen'),it(I('fold','fg2'),'Unfolded phone or tablet','a mid-width screen'),it(I('laptop','fg2'),'Laptop or desktop','a wide screen')])+
  '<p class="lgn">The device shown is the one this page is open on.</p>'+
  sec('Things that travel',[it(I('ask','accent'),'Request','from you to a session'),it(I('answer','work'),'Reply ready','a turn you asked for has finished'),it(I('msg','accent'),'Message','one agent to another'),it(I('result','work'),'Result','a helper hands its work back'),it(I('handoff','warn'),'Handoff note','left for another project'),it(I('broadcast','accent'),'Progress line','a session announcing where it is'),it(I('done','work'),'Milestone','a session says a job is done'),it(I('inject','mut'),'Picked up','a delivered message started a turn')])+
  sec('Needs attention',[it(I('perm','need'),'Permission','waiting for you to allow a tool'),it(I('question','need'),'Question','waiting for your answer'),it(I('need','need'),'Blocked','waiting on you, reason not recorded'),it(I('long','warn'),'Long step','hourglass, the rim sweeps once a minute'),it(I('error','need'),'Failed','a message or a helper result that failed')])+
  sec('Other marks in the feed',[it(I('start','mut'),'Session started',''),it(I('end','mut'),'Session ended',''),it(I('stop','idle'),'Turn finished',''),it(I('drone','h2'),'Helper started','in its job colour'),it(I('dronedone','h2'),'Helper finished',''),it(I('gem','gm'),'Gemini started',''),it(I('gemdone','gm'),'Gemini finished','or failed')])}
/* ---------- Back: one stack for everything that opens over the page (drawers, viewers, terminals) ----------
   Opening one adds a history entry; the phone's Back gesture closes the newest open thing instead of leaving the
   app. Closing it by its own button takes the entry back off, so Back never lands on a dead step. */
var BACKS=[],backSkip=0,backWait=[],backT=0;
/* 0.38.0: an entry pushed while our own history.back() is still pending would be the one that back() removes (it
   runs later, from wherever the history then is). So a push waits until that back() has landed, then adds its entry
   (or never, if it was closed meanwhile). The timer covers a back() that never fires popstate. */
function backFlush(){clearTimeout(backT);backT=0;var w=backWait;backWait=[];w.forEach(function(f){if(BACKS.indexOf(f)>=0)try{history.pushState({board:BACKS.length},'')}catch(e){}})}
window.boardBack={push:function(f){BACKS.push(f);if(backSkip){backWait.push(f);if(!backT)backT=setTimeout(function(){backSkip=0;backFlush()},700);return}
    try{history.pushState({board:BACKS.length},'')}catch(e){}},
  drop:function(f){var i=BACKS.lastIndexOf(f);if(i<0)return;BACKS.splice(i,1);var w=backWait.indexOf(f);if(w>=0){backWait.splice(w,1);return}
    if(i===BACKS.length-backWait.length||i===BACKS.length){backSkip++;try{history.back()}catch(e){backSkip--}}},
  pending:function(){return backSkip+backWait.length}};
window.addEventListener('popstate',function(){if(backSkip){backSkip--;if(!backSkip&&backWait.length)backFlush();return}var f=BACKS.pop();if(f)f()});
/* ---------- Files (0.52.0): "Shared with you" is its own page and app at /files/ (board_files.py) ----------
   The header keeps a Files button with the count of what is new there: kept files not yet seen and secrets waiting
   (/api/files/badge, polled by board_files.BOARD_JS, owner only) plus transcript files newer than the last look
   (Files moves 'claude-controls-seen' forward). Questions are answered in the Needs sheet (board_answer NEEDS_JS); the
   viewer, still used here for the Conversation view's pictures, is board_viewer's. */
var SHSEEN=+(store('claude-controls-seen')||0)||0,FBADGE={unseen:0,secrets:0};
function renderShares(){var b=$('sharesn');if(!b)return;SHSEEN=+(store('claude-controls-seen')||0)||SHSEEN;
  var n=FBADGE.unseen+FBADGE.secrets+((S.shares||{}).items||[]).filter(function(i){return i.kind!=='question'&&i.ts>SHSEEN}).length;
  b.hidden=!n;b.textContent=n>99?'99+':n;$('sharesbtn').setAttribute('aria-label','Files'+(n?', '+n+' new':''))}
/* 0.54.0: Files' close button returns here when the board opened it (board_files.py reads this flag) */
function filesFrom(){try{sessionStorage.setItem('cc-files-from',JSON.stringify({url:location.pathname+location.search,at:Date.now()}))}catch(e){}}
function showShares(){filesFrom();location.href='/files/'}
if($('sharesbtn'))$('sharesbtn').addEventListener('click',filesFrom);
window.boardFiles={badge:function(j){if(j)FBADGE={unseen:+j.unseen||0,secrets:+j.secrets||0};renderShares()}};
window.boardViewerHost={back:boardBack};
function showLegend(on){var el=$('legend');if(on&&!el.firstChild.firstChild)el.firstChild.innerHTML='<div class="pbar"><button class="pb-i" id="legx" type="button" data-bm-x aria-label="Close"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button><div class="pb-t"><h3>Key to Claude Control</h3></div></div><div class="lgbd">'+legendHtml()+'</div>';
  var was=!el.hidden;el.hidden=!on;
  if(on&&!was){try{window.boardModal.open(el,{close:function(){showLegend(false)}})}catch(e){}}else if(!on&&was){try{window.boardModal.shut(el)}catch(e){}}}
$('keybtn').addEventListener('click',function(){showLegend(true)});
$('morebtn').addEventListener('click',function(){var on=!root.classList.contains('dvmore');root.classList.toggle('dvmore',on);this.textContent=on?'Back to the one-screen view':'24 h charts';relayout();if(on)setTimeout(function(){$('p-charts').scrollIntoView({behavior:'smooth'})},200);else scrollTo(0,0)});
each('[data-ic]',function(el){el.innerHTML=ico(el.dataset.ic,el.dataset.c,13)});

readColours();renderTheme();setTab();renderAll();booted=true;
if(U.get('key')==='1')showLegend(true);
/* installable app: register the service worker, and offer Install when the browser says it can */
(function(){var ev=null,standalone=window.matchMedia&&matchMedia('(display-mode: standalone)').matches||navigator.standalone;
  try{if('serviceWorker' in navigator&&location.protocol==='https:')navigator.serviceWorker.register('/sw.js').catch(function(){})}catch(e){}
  if(standalone||window.boardHost.kind==='windows'||window.boardHost.kind==='android')return;  /* 0.54.0: the Windows app is installed already; 0.60.0: so is the Android app */
  /* 0.47.0: Install is in the menu (Apps › Claude Control) and the one-time card, not the header */
  function hideAll(){$('instcard').hidden=true;try{document.dispatchEvent(new CustomEvent('board:installable'))}catch(e){}}
  function go(){if(!ev)return;ev.prompt();ev.userChoice.then(function(){ev=null;hideAll()}).catch(hideAll)}
  window.boardInstall={can:function(){return !!ev},go:go};
  window.addEventListener('beforeinstallprompt',function(e){e.preventDefault();ev=e;try{document.dispatchEvent(new CustomEvent('board:installable'))}catch(x){}
    var last=+(store('board-install-dismissed')||0);if(Date.now()-last>14*86400000&&!window.boardHost.onWindows)$('instcard').hidden=false});  /* 0.54.0: a Windows PC is offered Claude Control for Windows instead (the menu) */
  window.addEventListener('appinstalled',hideAll);
  $('instyes').addEventListener('click',go);
  $('instno').addEventListener('click',function(){$('instcard').hidden=true;store('board-install-dismissed',String(Date.now()))});
})();
wakeLoop();
if(window.IntersectionObserver)new IntersectionObserver(function(en){skyVisible=en[0].isIntersecting;if(skyVisible)wakeLoop()}).observe(cv);
/* the drawing follows its box: a panel that settles to a new size after the first layout is laid out again */
if(window.ResizeObserver)new ResizeObserver(function(){var b=$('skyb');if(b.clientWidth!==skyW||b.clientHeight!==skyH){layoutSky();if(RM&&skyW)drawSky(0)}}).observe($('skyb'));
var rz=null;function relayout(){clearTimeout(rz);rz=setTimeout(function(){var y=scrollY;gen++;root.classList.remove('scroll');renderList();renderSky();renderTimeline();renderCharts();checkFit();if(root.classList.contains('scroll')&&scrollY!==y)window.scrollTo(scrollX,y)},120)}
window.addEventListener('resize',relayout);
if(window.matchMedia)try{matchMedia('(prefers-color-scheme: dark)').addEventListener('change',function(){readColours();renderAll()})}catch(e){}
setInterval(function(){renderLink();renderClock();tick();if(LIVE){renderPower();renderRings()}},1000);
if(LIVE)setInterval(function(){if(!document.hidden)timelineSoon()},5000);
if(U.get('static')!=='1')connect();  /* ?static=1: one snapshot, no stream (used by the fit test) */
/* The page's own helpers, for the layers added after it (board_next.py: palette, shortcuts, focus mode, phone bar;
   board_control.py: the owner's controls). Read-only views of the same state the board draws from. */
window.boardApp={pcv:pcv,state:function(){return S},colour:function(k){return C[k]},closeSpots:function(){var b=cv.getBoundingClientRect(),o={};Object.keys(orbs).forEach(function(id){var q=orbs[id];if(q.xb)o[q.s.id]={x:b.left+q.xb.x,y:b.top+q.xb.y}});return o},now:now,esc:esc,dur:dur,ktok:ktok,hm:hm,ico:ico,botSvg:botSvg,botState:botState,link:link,go:go,store:store,title:title,
  STATE:STATE,DV:DV,SOLO:SOLO,LIVE:LIVE,EW:EW,RM:RM,waitIcon:waitIcon,doingText:doingText,longOp:longOp,ctxSay:ctxSay,fam:fam,
  tab:function(){return tab},setTab:function(t){tab=t;setTab()},zoom:function(){return zoom},setZoom:function(z){zoom=z;store('board-tl-zoom',String(z));renderTimeline()},
  isGem:function(m){return isGem(fam(m))},glyph:function(m){return GLYPH[fam(m)]},
  sl:sl,nm:nm,nameOfProject:nameOfProject,selected:function(p){return !!sel[p]},selMode:function(){return selMode},selStart:selStart,selToggle:toggleSel,selOff:selOff,hideTip:hideTip,
  /* 0.68.0 Tower: the same tooltip and the same click as a robot on the canvas above (skyTip, the canvas's click) */
  mapTip:function(ev,s){var lo=longOp(s);showTip(ev,'<b>'+esc(s.label)+'</b>'+famTag(s.model)+'<br>'+(STATE[s.state]||STATE.idle).t+' for '+dur(now()-s.since)+(lo?'<br>long step, '+dur(now()-lo.since)+' so far: '+esc(lo.what):'')+'<br>'+esc(ctxSay(s))+'<br>'+compactLine(s)+' · output '+ktok(s.out_n)+(s.task?'<br>'+esc(s.task):'')+(DV?'':'<br><i>click to open · shift-click to select</i>'))},
  ownerTip:function(ev,html){showTip(ev,html)},  /* 0.100.0 Tower: the owner's own figure (name, who is waiting on you) */
  helperTip:function(ev,s,d){showTip(ev,'<b>'+esc(d.type)+'</b> helper for '+esc(s.project)+famTag(d.model)+'<br>running '+dur(now()-d.start)+(d.tokens?' · '+ktok(d.tokens)+' tokens':'')+(d.stale?'<br>over 3 h: probably a missed stop event':'')+(d.what?'<br>'+esc(d.what):''))},
  mapOpen:function(ev,s){var p=s.project;if(!DV&&(ev.shiftKey||ev.ctrlKey||ev.metaKey)){toggleSel(p);renderSky();return}
    if(DV&&S.sessions.every(function(q){return q.project===p})){if(openTermOf(s))hideTip();return}go({p:[p]})},
  sky:function(){return skyMode},setSky:function(m){var b=document.querySelector('.seg button[data-sky="'+m+'"]');if(b)b.click()},
  shares:function(){showShares()},legend:function(){showLegend(true)},theme:cycleTheme,themeName:themeName,setTheme:setTheme,
  relayout:relayout,render:function(){renderAll(true)},mode:function(){return mode},poll:poll,on:function(fn){subs.push(fn);try{fn(S)}catch(e){}},take:take};
try{document.dispatchEvent(new CustomEvent('board:ready'))}catch(e){}
}catch(e){fail(e)}
})();
