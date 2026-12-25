/* board_usage (0.37.0): usage in depth, for the owner's page only (board_usage.py injects this file).
   1. Presence: the installed app's taskbar badge (navigator.setAppBadge), the window title and the page icon carry
      the 5-hour reading, so a minimised window still says where the limit stands.
   2. The detail sheet: the 5-hour and Weekly rings (and the chips on a project page, the palette, /#usage) open it:
      history over the window, burn rate, when the limit is reached at that rate, pace, where the tokens went
      (per project and per model), context per session, and this computer's options (badge; Claude Control for Windows).
   3. Gemini runs (in the sheet's Gemini section): the last few, builder branches waiting for review first, and one
      run's result (POST /api/control/gemini-runs, read only). Everything Gemini wrote goes through esc(): text, never
      markup, never a link.
   Plain ES5 like the rest of the page. Reads window.boardApp / boardBack / boardToast, which the page sets. */
(function(){
var A=window.boardApp;if(!A)return;
var esc=A.esc,dur=A.dur,ktok=A.ktok,now=A.now;
function noop(){}
function get(k){try{return localStorage.getItem(k)}catch(e){return null}}
function put(k,v){try{localStorage.setItem(k,v)}catch(e){}}
function fmt(o){try{return new Intl.DateTimeFormat('en-GB',Object.assign({timeZone:'Europe/London',hour12:false},o))}catch(e){return new Intl.DateTimeFormat('en-GB',o)}}
var fHM=fmt({hour:'2-digit',minute:'2-digit'}),fDH=fmt({weekday:'short',hour:'2-digit',minute:'2-digit'}),
    fDDH=fmt({weekday:'short',day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'}),fD=fmt({weekday:'short',day:'numeric'});
function at(t,far){return (far?fDH:fHM).format(new Date(t*1000))}
function col(p){return p==null?'idle':p>=90?'need':p>=70?'warn':'accent'}
function pc(p){return p==null?'–':Math.round(p)+'%'}

var css=document.createElement('style');css.textContent=[
'#k-fh,#k-sd,#k-gm,#k-cu{cursor:pointer}#k-fh:focus-visible,#k-sd:focus-visible,#k-gm:focus-visible,#k-cu:focus-visible{outline:2px solid var(--accent);outline-offset:2px}',
'#crumbr .chip.use{cursor:pointer}',
/* 0.102.0: the plan. A quiet pill beside the sheet title; on the Overview a small label on the Weekly tile (data-plan, set below, so a re-render of the ring never wipes it) */
'#usage .uh h3 .plan{display:inline-block;vertical-align:3px;margin-left:8px;padding:2px 8px;border:1px solid var(--line2);border-radius:var(--rf);font:500 12px/1.3 var(--ui);letter-spacing:0;color:var(--fg2)}',
'#usage .uh h3 .plan.none{color:var(--mut);border-color:var(--line)}',
'#k-sd[data-plan]::before{content:attr(data-plan);position:absolute;top:4px;right:10px;font-size:10.5px;line-height:1.2;color:var(--mut);white-space:nowrap;pointer-events:none}',
/* 0.105.0: the plan label sat on top of "Weekly" on a phone (the tile is two lines there); under 440 px the sheet's own title carries it */
'@media (max-width:899px){#k-sd[data-plan]::before{display:none}}',
'@media (min-width:600px) and (max-width:1100px){.kpis .ring .rw{display:none}}','@media (min-width:600px) and (max-width:780px){.kpis .ring{gap:5px}.kpis .ring svg{width:32px;height:32px}.kpis .tile.k2{padding-left:6px;padding-right:6px}}',
/* 0.54.0: centred on the screen (it sat at 9% from the top), clear of the notch, the home bar and the side insets */
'#usage{align-items:center;padding:max(12px,env(safe-area-inset-top)) max(12px,env(safe-area-inset-right)) max(12px,env(safe-area-inset-bottom)) max(12px,env(safe-area-inset-left))}',
'#usage .dlg{width:min(800px,100%);max-height:100%}',
'@media (max-width:699px){#usage{padding:0}#usage .dlg{width:100%;height:100%;max-height:100%;border-radius:0;border-width:0}#usage .uh{padding-top:max(8px,env(safe-area-inset-top));padding-right:max(8px,env(safe-area-inset-right))}}',
'#usage .ub{overflow-y:auto;padding:16px 20px 20px;-webkit-overflow-scrolling:touch}',
/* 0.102.0: the tabs are the board's shared .seg (sky, timeline); only the left edge differs, no one-off pill */
'#usage .ub>.seg{margin-left:0}',
'#usage .row1{display:flex;align-items:center;gap:16px;margin:16px 0 4px}',
'#usage .big{flex:none;position:relative;width:96px;height:96px}#usage .big svg{display:block}',
'#usage .big b{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;font-size:22px}',
'#usage .facts{min-width:0;font-size:13px;line-height:1.5;color:var(--fg2)}#usage .facts .h{font-size:15px;color:var(--fg);font-weight:600}',
'#usage .tiles{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin:16px 0}',
'#usage .t{background:linear-gradient(180deg,var(--sheen),transparent 46%) var(--panel2);border:1px solid var(--line);border-radius:var(--r3);box-shadow:var(--shadow);padding:8px 12px;min-width:0}',
'#usage .t .k{font-size:12px;color:var(--mut)}',
'#usage .t .v{font-size:22px;font-weight:650;line-height:1.2;letter-spacing:-.02em;margin-top:4px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}',
'#usage .t .s{font-size:11.5px;color:var(--mut);margin-top:4px}',
'#usage .pace{display:grid;grid-template-columns:auto 1fr auto;gap:4px 8px;align-items:center;font-size:11.5px;color:var(--mut);margin-top:6px}',
'#usage .pace i{display:block;height:6px;border-radius:3px;background:var(--line)}#usage .pace i span{display:block;height:100%;border-radius:3px}',
'#usage .chart{margin:6px 0 2px;min-height:150px}#usage .chart svg{display:block;width:100%}',
'#usage .chart text{font:11px var(--ui);fill:var(--mut)}',
'#usage .key{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:11.5px;color:var(--mut)}#usage .key span:before{content:"";display:inline-block;width:14px;height:0;border-top:2px solid var(--c);margin-right:5px;vertical-align:middle}',
'#usage .key span.d:before{border-top-style:dashed}#usage .key span.b:before{height:8px;border:0;background:var(--c);opacity:.5}',
'#usage h4{margin:20px 0 8px;font:650 12px/1.2 var(--ui);letter-spacing:.04em;text-transform:uppercase;color:var(--fg2);display:flex;align-items:center;gap:8px;flex-wrap:wrap}#usage h4::before{content:"";width:3px;height:10px;border-radius:2px;background:var(--brand);opacity:.9}#usage h4 .seg{margin-left:auto;letter-spacing:0;text-transform:none}',
'#usage .cols{display:grid;grid-template-columns:3fr 2fr;gap:14px}',
'#usage .bars{display:flex;flex-direction:column;gap:5px}',
'#usage .br{display:grid;grid-template-columns:minmax(0,1fr) 54px 40px;gap:8px;align-items:center;font-size:12.5px;color:var(--fg);text-decoration:none;min-height:24px}',
'#usage a.br:hover .n{text-decoration:underline}',
'#usage .br .n{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;position:relative;z-index:1;padding:2px 6px}',
'#usage .br .bw{grid-column:1;grid-row:1;height:100%;border-radius:var(--r1);background:color-mix(in srgb,var(--c) 22%,transparent)}',
'#usage .br .n{grid-column:1;grid-row:1}#usage .br .o{text-align:right;color:var(--fg2)}#usage .br .p{text-align:right;color:var(--mut)}',
'#usage .cx{display:grid;grid-template-columns:minmax(0,38%) minmax(0,1fr) 96px;gap:8px;align-items:center;font-size:12.5px;min-height:26px;color:var(--fg);text-decoration:none}',
'#usage .cx .n{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}#usage .cx i{display:block;height:7px;border-radius:4px;background:var(--line);overflow:hidden}',
'#usage .cx i span{display:block;height:100%}#usage .cx .o{color:var(--fg2);font-size:12px;white-space:nowrap;text-align:right}',
'#usage .mut{font-size:12px;color:var(--mut);line-height:1.45}',
'#usage .pc{border:1px solid var(--line);border-radius:var(--r3);padding:8px 12px;font-size:13px;line-height:1.45;color:var(--fg2)}',
'#usage .pc+.pc{margin-top:8px}#usage .pc b{color:var(--fg)}',
'#usage .pc select{font:500 13px var(--ui);background:var(--panel);color:var(--fg);border:1px solid var(--line2);border-radius:var(--r1);padding:4px 6px;margin-left:6px}',
/* Gemini runs: one line of who and what, one of when; a result is plain wrapped text */
'#usage .gmh{margin:12px 0 4px}#usage .gml{display:flex;flex-direction:column;border:1px solid var(--line);border-radius:var(--r3);overflow:hidden}',
'#usage .gmr{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:0 8px;align-items:center;min-height:44px;padding:4px 12px;border:0;border-radius:0;background:none;color:var(--fg);font:13px/1.35 var(--ui);text-align:left;cursor:pointer}',
'#usage .gmr+.gmr{border-top:1px solid var(--line)}#usage .gmr:hover{background:var(--panel2)}#usage .gmr:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}',
'#usage .gmr .n{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}#usage .gmr .m{grid-column:1/-1;font-size:11.5px;color:var(--mut)}',
'#usage .gms{font-size:11.5px;color:var(--mut);white-space:nowrap}#usage .gms.warn{color:var(--warn)}#usage .gms.need{color:var(--need)}',
'#usage .gmback{min-height:44px;cursor:pointer}#usage .gmback:focus-visible,#usage .gmcmd:focus-visible,#usage summary:focus-visible{outline:2px solid var(--accent);outline-offset:2px}',
'#usage .gmx{white-space:pre-wrap;overflow-wrap:anywhere;font-size:13px;line-height:1.5;color:var(--fg2)}#usage ul.gmx{white-space:normal;margin:4px 0;padding-left:18px}#usage .gmgap{margin-top:8px}',
'#usage .gmcmd{white-space:pre-wrap;overflow-wrap:anywhere;user-select:all;font:12px/1.5 var(--mono,monospace);border:1px solid var(--line);border-radius:var(--r1);padding:8px 10px;margin:8px 0;color:var(--fg)}',
'#usage summary{min-height:44px;display:flex;align-items:center;cursor:pointer;font-size:13px}',
'@media (max-width:699px){#usage .tiles{grid-template-columns:1fr 1fr}#usage .tiles .t:last-child{grid-column:1/-1}#usage .cols{grid-template-columns:1fr}',
' #usage .t .v{font-size:18px;white-space:normal}#usage .big{width:80px;height:80px}#usage .big b{font-size:19px}#usage .ub{padding:12px 16px 16px}}'
].join('\n');document.head.appendChild(css);

/* ---------- 1. presence: badge, title, icon ---------- */
var mode=get('board-usage-badge')||'fh',lastBadge=null,lastIcon='',fav=null;
var ICOL={accent:'#6ba4ff',warn:'#f2b441',need:'#ff6471',idle:'#8a92a8'};
var ccImg=null;
function ccHead(){if(!ccImg){ccImg=new Image();ccImg.onload=function(){lastIcon=''};ccImg.src='/pwa/icon-96.png'}return ccImg.complete&&ccImg.naturalWidth?ccImg:null}
function iconURL(p,needs){
  /* CC in the middle, the 5-hour reading as the ring around him (the % itself is in the title and the badge). */
  try{var c=document.createElement('canvas');c.width=c.height=64;var g=c.getContext('2d');
    g.fillStyle='#10141f';g.beginPath();g.arc(32,32,31,0,6.2832);g.fill();
    g.lineWidth=7;g.strokeStyle='rgba(255,255,255,.16)';g.beginPath();g.arc(32,32,27,0,6.2832);g.stroke();
    if(p!=null){g.strokeStyle=ICOL[col(p)];g.lineCap='round';g.beginPath();g.arc(32,32,27,-1.5708,-1.5708+6.2832*Math.min(100,Math.max(1,p))/100);g.stroke()}
    var im=ccHead();if(im)g.drawImage(im,13,13,38,38);
    else{g.fillStyle='#ffffff';g.textAlign='center';g.textBaseline='middle';var t=p==null?'?':p>=100?'!':String(Math.round(p));
      g.font='700 '+(t.length>1?26:30)+'px "Segoe UI",system-ui,sans-serif';g.fillText(t,32,34)}
    if(needs){g.fillStyle='#ff6471';g.beginPath();g.arc(53,11,10,0,6.2832);g.fill()}
    return c.toDataURL('image/png')}catch(e){return ''}}
var TITLE=/^(\(\d+\) )?(5h \d+% · wk \d+% — )?/;
function presence(S){
  var L=S.limits||{},needs=(S.kpi||{}).needs||0,fh=L.fh_pct,sd=L.sd_pct;
  var base=document.title.replace(TITLE,''),pre=(needs?'('+needs+') ':'')+(fh!=null&&sd!=null?'5h '+Math.round(fh)+'% · wk '+Math.round(sd)+'% — ':'');
  if(document.title!==pre+base)document.title=pre+base;
  var v=mode==='fh'?fh:mode==='sd'?sd:mode==='needs'?needs:null,b=v==null?0:Math.round(v);
  if(navigator.setAppBadge&&b!==lastBadge){lastBadge=b;try{(b?navigator.setAppBadge(b):navigator.clearAppBadge()).catch(noop)}catch(e){}}
  var sig=(fh==null?'?':Math.round(fh))+'|'+(needs?1:0);
  if(sig!==lastIcon){var u=iconURL(fh,needs);if(u){lastIcon=sig;
    if(!fav){Array.prototype.forEach.call(document.querySelectorAll('link[rel~="icon"]'),function(l){l.parentNode.removeChild(l)});
      fav=document.createElement('link');fav.rel='icon';fav.type='image/png';fav.id='usage-fav';document.head.appendChild(fav)}
    fav.href=u}}}
function setMode(m){mode=m;put('board-usage-badge',m);lastBadge=null;presence(A.state())}

/* ---------- 2. the sheet ---------- */
var box=document.createElement('div');box.className='ovl';box.id='usage';box.hidden=true;document.body.appendChild(box);
var plan=null,planKnown=false;
var tab=get('board-usage-tab')==='sd'?'sd':'fh',share='fh',data=null,err='',timer=null,busy=false;
function load(){if(busy)return;busy=true;var S=A.state();
  fetch('/api/usage?detail=1'+(S.demo?'&demo=1':''),{cache:'no-store'}).then(function(r){if(!r.ok)throw new Error('Claude Control answered '+r.status+'.');return r.json()})
    .then(function(j){busy=false;data=j;err='';setPlan(j);if(!box.hidden)draw()}).catch(function(e){busy=false;err='Could not read the usage details. '+(e&&e.message||'');if(!box.hidden)draw()})}
/* the plan comes from /api/usage (`plan`: the local `claude auth status`, cached on @@HOST@@ for 10 minutes) */
function setPlan(j){planKnown=true;var p=j&&typeof j.plan==='string'&&j.plan?j.plan:null;plan=p;
  var el=document.getElementById('k-sd');if(el){if(p)el.setAttribute('data-plan','Claude '+p);else el.removeAttribute('data-plan')}}
function loadPlan(){var S=A.state(),dm=S.demo||/[?&]demo=1/.test(location.search);fetch('/api/usage'+(dm?'?demo=1':''),{cache:'no-store'}).then(function(r){return r.ok?r.json():null}).then(function(j){if(j)setPlan(j);if(!box.hidden)draw()}).catch(noop)}
function open(which){if(which==='fh'||which==='sd')tab=which;
  if(box.hidden){box.hidden=false;try{window.boardModal.open(box,{close:close})}catch(e){}}
  draw();load();loadRuns();if(!timer)timer=setInterval(function(){load();loadRuns()},30000)}
function shut(){box.hidden=true;gid=gd=null;gerr='';if(timer){clearInterval(timer);timer=null}}
function close(){if(box.hidden)return;shut();try{window.boardModal.shut(box)}catch(e){}}

function bigRing(p){var r=38,c=2*Math.PI*r;return '<svg width="100%" height="100%" viewBox="0 0 92 92" aria-hidden="true"><circle cx="46" cy="46" r="'+r+'" fill="none" stroke="var(--line)" stroke-width="9"/>'+
  '<circle cx="46" cy="46" r="'+r+'" fill="none" stroke="var(--'+col(p)+')" stroke-width="9" stroke-linecap="round" transform="rotate(-90 46 46)" stroke-dasharray="'+c.toFixed(1)+'" stroke-dashoffset="'+(c*(1-Math.min(100,p||0)/100)).toFixed(1)+'"/></svg>'}
function win(){var S=A.state(),L=S.limits||{},W=data&&data[tab];
  if(W)return W;var p=tab==='fh'?L.fh_pct:L.sd_pct,r=tab==='fh'?L.fh_reset:L.sd_reset,sp=tab==='fh'?18000:604800;
  return p==null?null:{pct:p,reset:r,start:r?r-sp:null,span:sp,rate_h:null,eta:null,at_reset:null,hist:[]}}
function tiles(W){var t=now(),far=tab==='sd',o='';
  var rate=W.rate_h,rt=rate==null?'–':far?(rate*24).toFixed(rate*24<10?1:0)+'%/day':rate.toFixed(rate<10?1:0)+'%/h';
  o+='<div class="t"><div class="k">Burn rate</div><div class="v">'+rt+'</div><div class="s">'+(rate==null?(data?'not enough readings yet':'reading…'):W.rate_from==='average'?'average over the window so far':far?'over the last 24 hours':'over the last hour')+'</div></div>';
  var v,s,c='';
  if(W.pct>=100){v='At the limit';s='until '+at(W.reset,far);c='need'}
  else if(W.eta){v='Limit at '+at(W.eta,far);s='in '+dur(W.eta-t)+(W.reset?', '+dur(W.reset-W.eta)+' before it resets':'');c='need'}
  else if(W.at_reset!=null){v='≈ '+Math.round(W.at_reset)+'% at reset';s='stays under the limit at this rate';c=W.at_reset>=90?'warn':'work'}
  else{v='–';s=data?'no projection yet':'reading…'}
  o+='<div class="t"><div class="k">At this rate</div><div class="v"'+(c?' style="color:var(--'+c+')"':'')+'>'+esc(v)+'</div><div class="s">'+esc(s)+'</div></div>';
  if(W.start&&W.reset){var el=Math.max(0,Math.min(1,(t-W.start)/(W.reset-W.start))),d=W.pct-el*100,
      word=d>8?'Ahead of pace':d<-8?'Under pace':'On pace';
    o+='<div class="t"><div class="k">Pace</div><div class="v" style="color:var(--'+(d>8?'warn':'work')+')">'+word+'</div>'+
      '<div class="pace"><span>time</span><i><span style="width:'+(el*100).toFixed(1)+'%;background:var(--idle)"></span></i><span>'+Math.round(el*100)+'%</span>'+
      '<span>used</span><i><span style="width:'+Math.min(100,W.pct).toFixed(1)+'%;background:var(--'+col(W.pct)+')"></span></i><span>'+Math.round(W.pct)+'%</span></div></div>'}
  else o+='<div class="t"><div class="k">Pace</div><div class="v">–</div><div class="s">no reset time in the reading</div></div>';
  return o}
function chart(W,wpx){
  if(!W||!W.start||!W.reset)return '<div class="mut">No reset time in the reading, so there is no window to draw.</div>';
  var t=now(),w=Math.max(280,Math.round(wpx)),h=wpx<500?170:200,L=30,R=10,T=8,B=22,iw=w-L-R,ih=h-T-B,far=tab==='sd';
  var X=function(x){return L+(x-W.start)/(W.reset-W.start)*iw},Y=function(p){return T+ih-(Math.max(0,Math.min(100,p))/100)*ih};
  var o='<svg viewBox="0 0 '+w+' '+h+'" width="'+w+'" height="'+h+'" role="img" aria-label="'+esc((far?'Weekly':'5-hour')+' usage over the window')+'">';
  [0,25,50,75,100].forEach(function(p){o+='<line x1="'+L+'" x2="'+(w-R)+'" y1="'+Y(p)+'" y2="'+Y(p)+'" stroke="var(--line)" stroke-width="1"/><text x="'+(L-5)+'" y="'+(Y(p)+4)+'" text-anchor="end">'+p+'</text>'});
  /* output tokens per 5 minutes (per hour for the week), under the line */
  var ser=(data&&data.tokens&&data.tokens.series)||[],agg={},step=far?3600:300;
  ser.forEach(function(b){if(b[0]>=W.start){var k=Math.floor(b[0]/step)*step;agg[k]=(agg[k]||0)+b[1]}});
  var mx=0;Object.keys(agg).forEach(function(k){mx=Math.max(mx,agg[k])});
  if(mx){var bw=Math.max(1.5,iw*step/(W.reset-W.start)-1);Object.keys(agg).forEach(function(k){var v=agg[k],bh=v/mx*ih*0.32;
    o+='<rect x="'+X(+k).toFixed(1)+'" y="'+(T+ih-bh).toFixed(1)+'" width="'+bw.toFixed(1)+'" height="'+bh.toFixed(1)+'" fill="var(--h3)" opacity=".38"/>'})}
  [[70,'warn'],[90,'need']].forEach(function(z){o+='<line x1="'+L+'" x2="'+(w-R)+'" y1="'+Y(z[0])+'" y2="'+Y(z[0])+'" stroke="var(--'+z[1]+')" stroke-width="1" stroke-dasharray="3 4" opacity=".8"/>'});
  o+='<line x1="'+X(W.start)+'" y1="'+Y(0)+'" x2="'+X(W.reset)+'" y2="'+Y(100)+'" stroke="var(--idle)" stroke-width="1.2" stroke-dasharray="2 5"/>';
  /* time ticks */
  var ticks=[];
  if(far){for(var k=1;k<7;k++)ticks.push(W.start+k*86400)}else{var first=Math.ceil(W.start/3600)*3600;for(var q=first;q<=W.reset;q+=3600)ticks.push(q)}
  ticks.forEach(function(x){o+='<text x="'+X(x).toFixed(1)+'" y="'+(h-6)+'" text-anchor="middle">'+esc(far?fD.format(new Date(x*1000)):fHM.format(new Date(x*1000)))+'</text>'});
  /* the readings, then now */
  var pts=(W.hist||[]).filter(function(r){return r[0]>=W.start-60&&r[0]<=t+60}).map(function(r){return [r[0],r[1]]});
  if(!pts.length||pts[pts.length-1][0]<t-30)pts.push([Math.min(t,W.reset),W.pct]);
  if(pts.length===1)pts.unshift([Math.max(W.start,pts[0][0]-60),pts[0][1]]);
  var line=pts.map(function(p,i){return (i?'L':'M')+X(p[0]).toFixed(1)+' '+Y(p[1]).toFixed(1)}).join(' ');
  var c='var(--'+col(W.pct)+')';
  o+='<path d="'+line+' L'+X(pts[pts.length-1][0]).toFixed(1)+' '+Y(0)+' L'+X(pts[0][0]).toFixed(1)+' '+Y(0)+'Z" fill="'+c+'" opacity=".12"/>';
  o+='<path d="'+line+'" fill="none" stroke="'+c+'" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round"/>';
  if(W.eta||W.at_reset!=null){var ex=W.eta||W.reset,ey=W.eta?100:W.at_reset;
    o+='<line x1="'+X(t).toFixed(1)+'" y1="'+Y(W.pct).toFixed(1)+'" x2="'+X(ex).toFixed(1)+'" y2="'+Y(ey).toFixed(1)+'" stroke="'+(W.eta?'var(--need)':c)+'" stroke-width="2" stroke-dasharray="5 4"/>';
    if(W.eta)o+='<circle cx="'+X(ex).toFixed(1)+'" cy="'+Y(100)+'" r="4" fill="var(--need)"/>'}
  o+='<line x1="'+X(t).toFixed(1)+'" x2="'+X(t).toFixed(1)+'" y1="'+T+'" y2="'+(T+ih)+'" stroke="var(--fg2)" stroke-width="1" opacity=".5"/><circle cx="'+X(t).toFixed(1)+'" cy="'+Y(W.pct).toFixed(1)+'" r="4.5" fill="'+c+'" stroke="var(--panel)" stroke-width="2"/>';
  return o+'</svg>'}
function bars(list,kind,total){if(!list||!list.length)return '<div class="mut">No output tokens in this window yet.</div>';
  var MC={Fable:'var(--brand)',Opus:'var(--h3)',Sonnet:'var(--accent)',Haiku:'var(--work)'};
  return '<div class="bars">'+list.map(function(x,i){var c=kind==='m'?(MC[x.name.split(' ')[0]]||'var(--idle)'):'var(--accent)';
    var inner='<span class="bw" style="--c:'+c+';width:'+Math.max(2,x.share*100).toFixed(1)+'%"></span><span class="n" title="'+esc(x.name)+'">'+esc(kind==='p'&&x.name!=='unknown'&&A.nameOfProject?A.nameOfProject(x.name):x.name)+'</span><span class="o">'+ktok(x.out)+'</span><span class="p">'+Math.round(x.share*100)+'%</span>';
    return kind==='p'&&x.name!=='unknown'?'<a class="br" href="'+esc(A.link({p:[x.name]}))+'">'+inner+'</a>':'<div class="br">'+inner+'</div>'}).join('')+'</div>'}
function ctxName(c){var hit=null;A.state().sessions.forEach(function(s){if(!hit&&s.id===c.id)hit=s});return hit&&A.nm?A.nm(hit):A.nameOfProject?A.nameOfProject(c.project):(c.name||c.who||c.project)}
function ctxList(){var cx=(data&&data.ctx)||[];if(!cx.length)return '<div class="mut">'+(data?'No session has context in use.':'Reading…')+'</div>';
  var BC={green:'work',amber:'warn',red:'need'};
  return '<div class="bars">'+cx.slice(0,8).map(function(c){var f=Math.min(1,c.ctx/c.window);
    return '<a class="cx" href="'+esc(A.link({p:[c.project]}))+'"><span class="n" title="'+esc(c.id+(c.model?' · '+c.model:''))+'">'+esc(ctxName(c))+'</span>'+
      '<i><span style="width:'+(f*100).toFixed(1)+'%;background:var(--'+BC[c.band]+')"></span></i><span class="o">'+ktok(c.ctx)+' / '+ktok(c.window)+'</span></a>'}).join('')+'</div>'}
function thisComputer(){
  /* 0.54.0: no PowerShell tray installer any more (Claude Control for Windows has the tray built in) */
  var H=window.boardHost||{},o='';
  if(H.kind==='android')return '<div class="pc"><b>Claude Control for Android</b> keeps this reading in its own notification and home-screen widgets (App settings)'+(H.andVersion?' (v'+esc(H.andVersion)+')':'')+'.</div>';
  if(H.kind==='windows')return '<div class="pc"><b>Claude Control for Windows</b> keeps this reading in the notification area and sends its own Windows notifications'+(H.winVersion?' (v'+esc(H.winVersion)+')':'')+'.</div>';
  o+='<div class="pc"><b>Taskbar badge</b> (the installed app) shows<select id="usage-badge" aria-label="What the app badge shows">'+
    [['fh','the 5-hour %'],['sd','the weekly %'],['needs','sessions waiting on you'],['off','nothing']].map(function(m){return '<option value="'+m[0]+'"'+(m[0]===mode?' selected':'')+'>'+m[1]+'</option>'}).join('')+'</select>'+
    '<div class="mut" style="margin-top:4px">'+(navigator.setAppBadge?'The window title and tab icon show the 5-hour % too.':'No app badge here; the title and tab icon show the 5-hour %.')+'</div></div>';
  if(H.onWindows)o+='<div class="pc"><b>Claude Control for Windows</b> shows this in the notification area.'+
    (window.boardMenu?'<div style="margin-top:8px"><button class="chip" type="button" id="usage-win">Get Claude Control for Windows…</button></div>':'')+'</div>';
  else o+='<div class="mut" style="margin-top:8px">On a Windows PC, <b>Claude Control for Windows</b> shows this in the notification area.</div>';
  return o}
/* ---------- 3. Gemini runs ---------- */
var runs=null,runsErr='',gid=null,gd=null,gerr='',gtop=0,gwant='',drawn='';
var STATE={waiting:'waiting for review',fetched:'fetched, not merged',looked:'looked at',merged:'merged',pruned:'build copy pruned',unknown:'state not readable'};
function askRuns(body){if(A.state().demo||/[?&]demo=1/.test(location.search))body.demo=true;
  return window.boardApi('/api/control/gemini-runs',body,{cache:1}).then(function(j){if(!j||!j.ok)throw new Error((j&&j.error)||'no answer');return j})}
function loadRuns(){if(!A.state().gemini)return;
  askRuns({}).then(function(j){runs=j;runsErr='';if(box.hidden)return;draw();if(gwant){heading(gwant);gwant=''}},
    function(e){runsErr='Could not read the Gemini runs: '+(e&&e.message||'');if(!box.hidden)draw()})}
function heading(word){var h=[].filter.call(box.querySelectorAll('h4'),function(x){return x.textContent.indexOf(word)>=0})[0];if(h)h.scrollIntoView()}
function took(s){return s<60?s+'s':Math.floor(s/60)+'m '+(s%60)+'s'}
function meta(r){return [r.family,r.end?at(r.end,now()-r.end>72000):'',r.end?took(r.secs):''].filter(Boolean).join(' · ')}
function chip(r){var s=r.state?STATE[r.state]||r.state:'',c=!r.ok?'need':r.state==='waiting'?'warn':'';
  return '<span class="gms'+(c?' '+c:'')+'">'+esc((r.ok?(s||'ok'):'failed'+(s?' · '+s:'')))+'</span>'}
function runList(){
  if(!runs)return '<div class="mut gmh">'+esc(runsErr||'Reading the runs…')+'</div>';
  var o='<div class="mut gmh">Recent runs'+(runs.waiting?' · <b>'+(+runs.waiting)+' builder branch'+(runs.waiting>1?'es':'')+' waiting for review</b>':'')+'</div>';
  if(runsErr)o+='<div class="mut">'+esc(runsErr)+'</div>';
  if(!runs.runs.length)return o+'<div class="mut">No finished runs yet.</div>';
  return o+'<div class="gml">'+runs.runs.map(function(r){
    return '<button type="button" class="gmr" data-g="'+esc(r.id)+'"><span class="n"><b>'+esc(r.kind)+'</b> '+esc(r.project)+'</span>'+chip(r)+'<span class="m">'+esc(meta(r))+'</span></button>'}).join('')+'</div>'}
function part(title,body){return body?'<h4>'+title+'</h4>'+body:''}
function prose(t){return t?'<div class="gmx">'+esc(t)+'</div>':''}
function ul(a){return a&&a.length?'<ul class="gmx">'+a.map(function(x){return '<li>'+esc(x)+'</li>'}).join('')+'</ul>':''}
function runView(){
  var o='<button type="button" class="chip gmback" data-gback>&#8249; Back to Usage</button>';
  if(gerr)return o+'<div class="pc">'+esc(gerr)+'</div>';
  if(!gd)return o+'<div class="mut">Reading the result…</div>';
  var r=gd,row=runs&&runs.runs.filter(function(x){return x.id===r.id})[0],state=row&&row.state||r.state;
  o+='<h4>Gemini '+esc(r.kind)+(r.project?' · '+esc(r.project):'')+'</h4><div class="mut">'+esc(meta(r))+' · '+(r.ok?'ok':'failed ('+esc(String(r.status||'error').toLowerCase().replace(/_/g,' '))+')')+(r.confidence?' · confidence '+esc(r.confidence):'')+'</div>';
  if(r.gone)return o+'<div class="pc gmgap">The result of this run is no longer kept.</div>';
  if(r.error)o+='<div class="pc gmgap gmx" style="border-color:var(--need)">'+esc(r.error)+'</div>';
  if(r.branch){
    o+='<h4>Builder branch</h4><div class="pc"><b>'+esc(STATE[state]||state||'')+'</b><div class="gmx">'+esc(r.branch)+(r.diffstat?'\n'+esc(r.diffstat):'')+'</div>'+
      (r.pruned?'<div class="mut">The build copy has been pruned'+(state==='pruned'?', so whether it was merged cannot be told.':'.')+'</div>':'')+'</div>';
    if(r.review_flags&&r.review_flags.length)o+='<div class="pc gmgap" style="border-color:var(--warn)"><b>Check before merging</b>'+ul(r.review_flags)+'</div>';
    if(r.review_command&&!r.pruned)o+='<pre class="gmcmd" tabindex="0" aria-label="Review command">'+esc(r.review_command)+'</pre><button type="button" class="chip gmback" data-gcopy>Copy the review command</button>'}
  o+=part('Summary',prose(r.summary));
  o+=part('Findings',(r.findings||[]).map(function(f){return '<div class="pc gmx">'+(f.severity?'<span class="gms">'+esc(f.severity)+'</span> ':'')+'<b>'+esc(f.title)+'</b>'+(f.detail?'<div>'+esc(f.detail)+'</div>':'')+(f.evidence?'<div class="mut">'+esc(f.evidence)+'</div>':'')+'</div>'}).join(''));
  o+=part('Recommendations',ul(r.recommendations))+part('Risks',ul(r.risks))+part('Open questions',ul(r.open_questions));
  o+=part('Notes',prose(r.notes))+part('Report',prose(r.report))+part('Response',prose(r.response));
  if(r.patch)o+='<details class="gmgap"><summary>Proposed patch</summary><pre class="gmcmd">'+esc(r.patch)+'</pre></details>';
  if(!(r.error||r.branch||r.summary||r.report||r.response||r.patch||(r.findings||[]).length))o+='<div class="pc gmgap">No result text was kept for this run.</div>';
  if(r.cut)o+='<p class="mut">Long parts are cut short here.</p>';
  return o}
function focusOn(sel){var el=box.querySelector(sel);if(el)try{el.focus({preventScroll:true})}catch(e){}}
function openRun(id){var ub=box.querySelector('.ub');gtop=ub?ub.scrollTop:0;gid=id;gd=null;gerr='';draw();box.querySelector('.ub').scrollTop=0;focusOn('[data-gback]');
  askRuns({id:id}).then(function(j){if(gid!==id)return;gd=j.run;draw();focusOn('[data-gback]')},
    function(e){if(gid!==id)return;gerr='Could not read this run: '+(e&&e.message||'');draw();focusOn('[data-gback]')})}
function closeRun(){var id=gid;gid=gd=null;gerr='';draw();box.querySelector('.ub').scrollTop=gtop;focusOn('[data-g="'+id+'"]')}
function copyCmd(btn){var t=gd&&gd.review_command,pre=box.querySelector('.gmcmd');
  var no=function(){var s=window.getSelection(),g=document.createRange();g.selectNodeContents(pre);s.removeAllRanges();s.addRange(g);btn.textContent='Selected: copy it from here'};
  try{navigator.clipboard.writeText(t).then(function(){btn.textContent='Copied'},no)}catch(e){no()}}
/* The result view is left alone while nothing in it changed, so the 30 s refresh never drops a text selection */
function drawRun(){var head=box.querySelector('.uh');
  var o='<div class="dlg" role="dialog" aria-label="Usage details"><div class="pbar uh"><button class="pb-i" type="button" data-bm-x aria-label="Close"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button><div class="pb-t"><h3>Usage</h3><div class="sub">'+(A.state().demo?'demo data · ':'')+'Gemini run</div></div></div><div class="ub">'+runView()+'</div></div>';
  if(head&&o===drawn&&box.querySelector('[data-gback]'))return;
  var keep=(box.querySelector('.ub')||{}).scrollTop||0,had=box.contains(document.activeElement)&&document.activeElement.hasAttribute('data-gback');
  drawn=o;box.innerHTML=o;box.querySelector('.ub').scrollTop=keep;if(had)focusOn('[data-gback]')}
function draw(){
  if(gid)return drawRun();
  var had=box.contains(document.activeElement)&&document.activeElement.getAttribute('data-g');
  var S=A.state(),L=S.limits||{},W=win(),t=now(),far=tab==='sd';
  var age=data&&data.age!=null?data.age:(L.record_age_sec!=null?L.record_age_sec+(t-(L.at||t)):null);
  var sub=(S.demo?'demo data · ':'')+'every session on @@HOST@@'+(age!=null?' · reading '+(age<90?'just now':dur(age)+' old'):'')+(age>1800?' (old)':'');
  var o='<div class="dlg" role="dialog" aria-label="Usage details"><div class="pbar uh"><button class="pb-i" type="button" data-bm-x aria-label="Close"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button><div class="pb-t"><h3>Usage'+(plan?'<span class="plan" id="usage-plan">'+esc(plan)+'</span>':planKnown?'<span class="plan none" id="usage-plan">No subscription detected</span>':'')+'</h3><div class="sub">'+esc(sub)+'</div></div></div><div class="ub">';
  o+='<div class="seg" role="group" aria-label="Which limit"><button type="button" data-tab="fh" aria-pressed="'+(tab==='fh')+'">5-hour '+pc(L.fh_pct)+'</button><button type="button" data-tab="sd" aria-pressed="'+(tab==='sd')+'">Weekly '+pc(L.sd_pct)+'</button></div>';
  if(err)o+='<div class="pc" style="margin-top:10px;border-color:var(--warn)">'+esc(err)+'</div>';
  if(!W)o+='<div class="pc" style="margin-top:10px">No reading yet.</div>';
  else{
    o+='<div class="row1"><div class="big">'+bigRing(W.pct)+'<b>'+pc(W.pct)+'</b></div><div class="facts"><div class="h">'+pc(W.pct)+' of the '+(far?'weekly':'5-hour')+' limit used</div>'+
      (W.reset?'<div>Resets <b>'+esc(far?fDDH.format(new Date(W.reset*1000)):at(W.reset))+'</b> · in '+dur(W.reset-t)+'</div>':'')+
      (W.start?'<div>Window '+esc(far?fDDH.format(new Date(W.start*1000)):at(W.start))+' to '+esc(far?fDDH.format(new Date(W.reset*1000)):at(W.reset))+'</div>':'')+'</div></div>';
    o+='<div class="tiles">'+tiles(W)+'</div>';
    o+='<div class="chart" id="usage-chart"></div><div class="key"><span style="--c:var(--'+col(W.pct)+')">used</span><span class="d" style="--c:var(--idle)">even pace</span>'+(W.eta||W.at_reset!=null?'<span class="d" style="--c:'+(W.eta?'var(--need)':'var(--'+col(W.pct)+')')+'">at this rate</span>':'')+'<span class="d" style="--c:var(--warn)">70%</span><span class="d" style="--c:var(--need)">90%</span><span class="b" style="--c:var(--h3)">output tokens</span></div>'}
  var G=S.gemini;
  if(G&&G.gemini){var gw=((G.quota||{}).windows||[]);
    o+='<h4>Gemini helpers</h4><div class="tiles">'+['5h','weekly'].map(function(k){var w=gw.filter(function(x){return x.window===k})[0];
      return '<div class="t"><div class="k">'+(k==='5h'?'5-hour':'Weekly')+' quota left</div><div class="v">'+(w?w.left_pct+'%':'–')+'</div><div class="s">'+(!w?'not read yet':w.left_pct>=100?'full':w.reset>t?'resets in '+dur(w.reset-t):'')+'</div></div>'}).join('')+
      '<div class="t"><div class="k">Tasks today</div><div class="v">'+G.runs+'</div><div class="s">'+ktok(G.tokens)+' tokens'+(G.failed?' · '+G.failed+' failed':'')+(G.running?' · '+G.running+' running':'')+'</div></div></div>';
    var M=G.models||{},names=Object.keys(M);
    if(names.length)o+='<div class="mut">By model today: '+names.map(function(n){return esc(n)+' '+M[n].runs+' · '+ktok(M[n].tokens)}).join(' &nbsp;|&nbsp; ')+'</div>';
    o+=runList()}
  if(G&&G.colab){var C=G.compute;
    o+='<h4>Google compute units (Colab)</h4><div class="tiles"><div class="t"><div class="k">Balance</div><div class="v">'+(C&&C.balance!=null?Math.round(C.balance)+' CU':'–')+'</div><div class="s">'+(C?'read '+dur(Math.max(0,t-C.at))+' ago':'not read yet')+'</div></div>'+
      '<div class="t"><div class="k">In use now</div><div class="v">'+(C?C.active||0:'–')+'</div><div class="s">'+(C&&C.active?(C.rate!=null?C.rate+' CU/h':'running')+(C.left_h!=null?' · '+Math.round(C.left_h)+' h left':''):'no GPU running')+'</div></div></div>'+
      '<div class="mut">About 200 units a month with AI Pro, kept for 90 days. Hard cap: it pauses when used up and never bills.</div>'+
      ''}
  var tk=data&&data.tokens,sh=tk&&tk[share];
  o+='<h4>Where the tokens went<span class="seg" role="group" aria-label="Over which period"><button type="button" data-share="fh" aria-pressed="'+(share==='fh')+'">This 5-hour window</button><button type="button" data-share="day" aria-pressed="'+(share==='day')+'">Last 24 h</button></span></h4>';
  o+=tk?'<div class="cols"><div><div class="mut" style="margin-bottom:4px">By project · '+ktok(sh.total)+' output tokens'+(sh.nprojects>sh.projects.length?' · top '+sh.projects.length+' of '+sh.nprojects:'')+'</div>'+bars(sh.projects,'p')+'</div><div><div class="mut" style="margin-bottom:4px">By model</div>'+bars(sh.models,'m')+'</div></div>'
       :'<div class="mut">'+(err?'Not available.':'Reading the transcripts…')+'</div>';
  o+='<h4>Context now</h4>'+ctxList();
  o+='<h4>On this computer</h4>'+thisComputer();
  o+='<p class="mut" style="margin:14px 0 0">Percentages are Claude Code’s own readings; token shares are a guide. UK time.</p>';
  var keep=(box.querySelector('.ub')||{}).scrollTop||0;
  box.innerHTML=o+'</div></div>';
  var ub=box.querySelector('.ub');if(ub)ub.scrollTop=keep;if(had)focusOn('[data-g="'+had+'"]');
  var ch=document.getElementById('usage-chart');if(ch&&W)ch.innerHTML=chart(W,ch.clientWidth||600)}
box.addEventListener('click',function(ev){var e=ev.target;
  var b=e.closest('[data-tab]');if(b){tab=b.getAttribute('data-tab');put('board-usage-tab',tab);return draw()}
  b=e.closest('[data-g]');if(b)return openRun(b.getAttribute('data-g'));
  if(e.closest('[data-gback]'))return closeRun();
  b=e.closest('[data-gcopy]');if(b)return copyCmd(b);
  b=e.closest('[data-share]');if(b){share=b.getAttribute('data-share');return draw()}
  if(e.closest('#usage-win')){close();setTimeout(function(){try{window.boardMenu.open('app-cc')}catch(x){}},60)}});
box.addEventListener('change',function(ev){if(ev.target.id==='usage-badge')setMode(ev.target.value)});
var rz=null;window.addEventListener('resize',function(){if(box.hidden)return;clearTimeout(rz);rz=setTimeout(draw,120)});

/* the rings open it (the tiles on the overview, the chips on a project page) */
[['k-fh','fh'],['k-sd','sd'],['k-gm',''],['k-cu','']].forEach(function(p){var el=document.getElementById(p[0]);if(!el)return;
  el.setAttribute('role','button');el.setAttribute('tabindex','0');el.setAttribute('aria-label',(p[1]==='fh'?'5-hour':p[1]==='sd'?'Weekly':p[0]==='k-gm'?'Gemini':'Compute unit')+' usage: open the details');
  var go=function(){open(p[1]);if(!p[1]){var word=p[0]==='k-gm'?'Gemini':'compute units';if(!runs)gwant=word;setTimeout(function(){heading(word)},0)}};
  el.addEventListener('click',go);el.addEventListener('keydown',function(ev){if(ev.key==='Enter'||ev.key===' '){ev.preventDefault();go()}})});
document.addEventListener('click',function(ev){var c=ev.target.closest&&ev.target.closest('#crumbr .chip.use');if(!c)return;
  var all=Array.prototype.slice.call(document.querySelectorAll('#crumbr .chip.use'));open(all.indexOf(c)===1?'sd':'fh')});
(window.boardCommands=window.boardCommands||[]).push(function(){
  return {ic:'usage',d:'M4 19V10M9 19V5M14 19v-7M19 19V8',t:'Usage details',h:'5-hour and weekly limits, history and burn rate',run:function(){open()},w:'usage limit limits tokens burn rate weekly 5-hour tray badge quota'}});
loadPlan();setInterval(loadPlan,600000);
document.addEventListener('board:names',function(){if(!box.hidden)draw()});
A.on(function(S){presence(S);if(!box.hidden&&!data)draw()});
window.boardUsage={open:open,close:close,data:function(){return data},plan:function(){return plan},setPlan:function(j){setPlan(j);if(!box.hidden)draw()},mode:function(){return mode},setMode:setMode,iconURL:iconURL};
if(location.hash==='#usage'){try{history.replaceState(history.state,'',location.pathname+location.search)}catch(e){}open()}
})();
