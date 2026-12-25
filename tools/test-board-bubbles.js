#!/usr/bin/env node
// The map's speech-bubble solver (board_overview.js: layoutSky, bubFit, figBox, figSides, waitShort, placeBubbles, skyHit),
// run in Node with no browser: the functions are cut out of the source by their markers and given a stub canvas whose
// measureText is a fixed table of character widths, so every run lays out the same. No board, no port, no tmux.
// Proves: (1) no NaN, no negative size, nothing off the map, over a sweep of sizes, counts and awkward words; (2) 30 sessions:
// no two bubbles overlap; (3) a waited-on reason that would be cut says the reason alone (the shorter wording), in the wide
// shapes as in a column, and others are never made to give way for a cut one; (4) the kept answer is keyed on where the
// figures are going: a glide replays it with no search and no measuring, and it equals the answer found at rest; (5) the
// key sees figures that have no bubble (a note on an idle one); (6) step 2 stops at its budget of tries and step 1's places
// stand; (7) a close button under another figure's bubble is not pressed; (8) a full search of 30 sessions stays fast.
const fs=require('fs'),path=require('path');
const SRC=fs.readFileSync(path.join(__dirname,'../server/bin/board_overview.js'),'utf8');
let fails=0;const check=(n,c,x)=>{console.log((c?'  PASS ':'  FAIL ')+n+(x!==undefined&&!c?'  ('+(typeof x==='string'?x:JSON.stringify(x))+')':''));if(!c)fails++};
function cut(from,to){const a=SRC.indexOf(from),b=SRC.indexOf(to,a+1);if(a<0||b<0){console.log('  FAIL extract: marker not found: '+(a<0?from:to));process.exit(1)}return SRC.slice(a,b)}
let CODE=cut('function layoutSky(){','function moonPos(')+cut('function clip(text,max){','\n')+'\n'+cut('var BQ=[],bubMemo=','var packets=[];')+cut('function skyHit(ev){','function skyTip(ev){');
// test-only probes: every giveWay call records whether the bubble asking was whole; every search is counted
const GW='function giveWay(x,y){',SV='function solve(){';
if(CODE.indexOf(GW)<0||CODE.indexOf(SV)<0){console.log('  FAIL extract: giveWay/solve not found');process.exit(1)}
CODE=CODE.replace(GW,GW+'PROBE.gw.push(b.full?1:0);').replace(SV,SV+'PROBE.solves++;');
let MT=0;const PROBE={gw:[],solves:0};
const g={font:'',measureText(t){MT++;let w=0;for(const ch of String(t))w+=(ch===' '?3.2:ch==='…'?11:/[A-Z]/.test(ch)?7.6:/[iljt.,:']/.test(ch)?3.4:6.3);return{width:w}},
  setTransform(){},clearRect(){},beginPath(){},moveTo(){},lineTo(){},arc(){},fill(){},stroke(){},setLineDash(){},arcTo(){},closePath(){},fillText(){},save(){},restore(){},translate(){},scale(){}};
function mk(opts){
  const box={clientWidth:opts.W,clientHeight:opts.H},S={sessions:opts.sessions},perf=opts.perf||{now:()=>0};
  const f=new Function('g','S','$','cv','window','performance','SOLO','skyMode','YOU_BAND','ctxFrac','noteOf','longOp','now','dur','STATE','C','RM','rgba','rr','cico','matchMedia','PROBE',
    '"use strict";var FONT="x",orbs={},skyW=0,skyH=0,skyCompact=false;'+(opts.ops?CODE.replace(/BUB_OPS=\d+/,'BUB_OPS='+opts.ops):CODE)+
    ';return {layoutSky:layoutSky,placeBubbles:placeBubbles,bubble:bubble,waitShort:waitShort,skyHit:skyHit,orbs:function(){return orbs},BQ:function(){return BQ},clearBQ:function(){BQ=[]},memo:function(){return bubMemo},rects:function(){return bubRects},budget:function(){return BUB_OPS},st:function(){return {skyW:skyW,skyH:skyH,skyCompact:skyCompact}}}');
  return f(g,S,()=>box,{width:0,height:0,getBoundingClientRect:()=>({left:0,top:0})},{devicePixelRatio:1},perf,!!opts.SOLO,opts.mode||'orbits',46,()=>0.3,s=>s.note||'',s=>s.long||null,()=>1000,s=>s+'s',
    {'needs-input':{c:'need'},working:{c:'work'},idle:{c:'idle'}},{need:'#ff0000',work:'#00ff00',idle:'#888888',line:'#444444',warn:'#ffaa00',fg:'#fff',fg2:'#ccc',panel2:'#222'},false,
    ()=>'rgba()',()=>{},()=>{},()=>({matches:false}),PROBE);
}
// one frame's bubbles, as drawSky queues them. rest: the figures stand at their targets
function queue(m,o2){o2=o2||{};const orbs=m.orbs();m.clearBQ();
  Object.keys(orbs).forEach(id=>{const o=orbs[id],s=o.s;if(o2.rest!==false){o.x=o.tx;o.y=o.ty}
    o.lab=Math.round(60*o.k+16);o.tb=null;o.xb=o2.xb&&s.state==='idle'?{x:o.x+o.r*0.76,y:o.y-o.r*0.76,r:Math.max(9,11*o.k)}:null;
    if(s.state==='needs-input')m.bubble(o,'Waiting on you'+(s.wait_what?': '+s.wait_what:''),'#ff0000',false,'perm',3,m.waitShort(s));
    else if(s.state==='working')m.bubble(o,s.doing||'working',null,true,'',0)})}
function frame(opts,o2){const m=mk(opts);m.layoutSky();queue(m,o2);m.placeBubbles(0);return m}
const LONG='asked: Do you want me to go ahead and merge the helper branch into main, then run the full selftest and publish the release to the Windows and Android apps?';
const PERM='Claude needs your permission to use Bash';
function sess(n,o){o=o||{};const a=[];for(let i=0;i<n;i++){const need=o.spread?(i*7%n)<n*(o.need||0):i<n*(o.need||0),idle=!need&&o.idle&&i%o.idle===0;
  a.push({id:'s'+i,project:'p'+String(i).padStart(2,'0'),state:need?'needs-input':idle?'idle':'working',wait_what:need?(o.long===true||(o.long==='half'&&i%2)?LONG:PERM):'',doing:'Bash · npm run build && tools/check --all '+i,
    helpers:Array.from({length:o.helpers==='mix'?i%6:o.helpers||0},(_,j)=>({aid:'a'+i+'_'+j}))})}return a}
function overlaps(BQ){let n=0;for(let i=0;i<BQ.length;i++)for(let j=i+1;j<BQ.length;j++){const a=BQ[i],b=BQ[j];if(Math.abs(a.x-b.x)<(a.w+b.w)/2&&Math.abs(a.y-b.y)<(a.h+b.h)/2)n++}return n}
const snap=BQ=>BQ.map(b=>[b.o.s.id,b.mode,b.l1,b.l2,+(b.x-b.o.x).toFixed(2),+(b.y-b.top).toFixed(2),b.w,b.h].join('~')).join('\n');

// (1) nothing broken, whatever the size and the words
(function(){const cases={empty:'',spaces:'     ',oneword:'x'.repeat(200),url:'Bash · https://example.com/'+'a'.repeat(150),normal:'Edit · server/bin/board_overview.js',long:LONG},bad=[];let runs=0;
  for(const mode of ['orbits','office'])for(const [W,H] of [[120,90],[200,140],[300,200],[430,300],[800,600],[1280,500],[1920,1000]])for(const n of [1,2,3,6,12])for(const k of Object.keys(cases))for(const SOLO of [false,true]){
    if(SOLO&&n>1)continue;const ss=[];for(let i=0;i<n;i++)ss.push({id:'s'+i,project:'p'+i,state:i%2?'needs-input':'working',wait_what:i%2?cases[k]:'',doing:cases[k],helpers:Array.from({length:i%6},(_,j)=>({aid:'a'+j})),note:i===1?'note':''});
    const tag=[mode,W,H,n,k,SOLO].join(' ');runs++;
    try{const m=mk({W,H,mode,sessions:ss,SOLO});m.layoutSky();queue(m);m.placeBubbles(0);queue(m);m.placeBubbles(0);
      m.BQ().forEach(b=>{for(const f of ['x','y','w','h'])if(typeof b[f]!=='number'||!isFinite(b[f]))bad.push(tag+': '+f+'='+b[f]);if(b.w<0||b.h<=0)bad.push(tag+': size '+b.w+'x'+b.h);
        if(b.x-b.w/2<-1||b.x+b.w/2>W+1)bad.push(tag+': off the side '+(b.x-b.w/2).toFixed(0)+'..'+(b.x+b.w/2).toFixed(0));if(b.y-b.h/2<0)bad.push(tag+': off the top '+b.y)});
      Object.values(m.orbs()).forEach(o=>{if(!isFinite(o.ty)||!isFinite(o.top))bad.push(tag+': figure NaN')})}catch(e){bad.push(tag+': THROW '+e.message)}}
  check('sweep of '+runs+' maps: every bubble has a finite place and size, on the map',!bad.length,bad.slice(0,4))})();

// (2) 30 sessions: no two bubbles overlap
(function(){const bad=[];let seen=0;
  for(const mode of ['orbits','office'])for(const [W,H] of [[1280,500],[1280,800],[1920,1000],[2560,1200]])for(const need of [0,0.3,0.5])for(const helpers of [0,3]){
    const m=frame({W,H,mode,sessions:sess(30,{need,long:true,helpers})}),BQ=m.BQ(),ov=overlaps(BQ);seen+=BQ.length;if(BQ.length!==30)bad.push([mode,W,H,need,helpers,'bubbles '+BQ.length].join(' '));if(ov)bad.push([mode,W,H,need,helpers,'overlaps '+ov].join(' '))}
  check('30 sessions: no two bubbles overlap ('+seen+' bubbles placed)',!bad.length&&seen>0,bad.slice(0,5))})();

// (3) a cut reason says the reason alone; nobody gives way for a cut one
(function(){const bad=[],said=[];PROBE.gw=[];let wide=0,alt=0;
  for(const mode of ['orbits','office'])for(const [W,H] of [[1280,500],[1920,1000],[800,600],[600,400]])for(const n of [1,3,5,8,14,30])for(const need of [1/n,0.3,0.6]){
    for(const long of [true,'half',false]){const m=frame({W,H,mode,sessions:sess(n,{need,long,spread:true,helpers:n%3})});if(m.st().skyCompact)continue;
    m.BQ().forEach(b=>{if(b.pri!==3)return;const tag=[mode,W,H,n,b.o.s.id,b.mode].join(' ');if(b.mode==='w1'||b.mode==='w2')wide++;if(b.short)alt++;
      /* (a column too narrow for even the first word of the reason keeps the long wording: that is meant, see bubFit) */
      if(!b.full&&!b.short&&b.l1&&(b.mode==='w1'||b.mode==='w2'||b.mw>=100))bad.push(tag+': long wording cut: '+b.l1+' / '+b.l2);
      if(b.short&&/^Waiting on you/.test(b.l1))bad.push(tag+': short wording still starts "Waiting on you"');
      if(b.short&&b.l1&&!/^(Do\b|Permi)/.test(b.l1+' '+b.l2))bad.push(tag+': short wording is not the reason: '+b.l1+' / '+b.l2);
      if((b.mode==='w1'||b.mode==='w2')&&b.short)said.push(b.l1+' / '+b.l2)})}}
  check('a waited-on reason that does not fit is never shown as its long wording cut',!bad.length,bad.slice(0,4));
  check('the reason alone is used in the wide shapes too (seen '+said.length+' of '+wide+' wide, '+alt+' short in all)',said.length>0&&alt>said.length,said.slice(0,2));
  check('others give way only for a reason shown whole ('+PROBE.gw.length+' giveWay calls)',PROBE.gw.length>0&&PROBE.gw.every(v=>v===1),PROBE.gw.filter(v=>!v).length+' cut');
  /* the reviewer's case: one waited-on session with a 140-character question, alone and among quiet neighbours */
  for(const n of [1,3,5]){const ss=sess(n,{need:1/n,long:true}),m=frame({W:1280,H:500,sessions:ss}),b=m.BQ().find(q=>q.pri===3);
    check(n+' session(s), 140-character question: reads "'+b.l1.slice(0,28)+'…" ('+b.mode+(b.short?', reason alone':'')+')',b.full||(b.short&&/^Do you want me to go ahead/.test(b.l1)),b.l1+' / '+b.l2)}
  const m=mk({W:800,H:600,sessions:[]});check('waitShort: permission',m.waitShort({wait_what:PERM})==='Permission to use Bash',m.waitShort({wait_what:PERM}));
  check('waitShort: question',m.waitShort({wait_what:'Claude has a question: asked: do it?'})==='Do it?',m.waitShort({wait_what:'Claude has a question: asked: do it?'}));
  check('waitShort: nothing',m.waitShort({})==='')})();

// (4) the kept answer follows the figures as they glide: no search, no measuring, the same answer as at rest
(function(){const opts={W:1280,H:800,mode:'office',sessions:sess(20,{need:0.3,long:'half',helpers:'mix',idle:4})};
  const m=mk(opts);m.layoutSky();queue(m,{xb:1});PROBE.solves=0;m.placeBubbles(0);const rest=snap(m.BQ()),sol=m.memo().sol;
  check('first frame: one search',PROBE.solves===1,PROBE.solves);
  MT=0;queue(m,{xb:1});const t0=process.hrtime.bigint();m.placeBubbles(0);const ms=Number(process.hrtime.bigint()-t0)/1e6;
  check('same frame again: the kept answer, no search, nothing measured',PROBE.solves===1&&m.memo().sol===sol&&MT===0&&snap(m.BQ())===rest,{solves:PROBE.solves,measured:MT});
  /* a glide: every figure away from its target by a different amount, moving closer each frame */
  let ok=true,worst=0,same=true,total=0;const orbs=m.orbs(),ids=Object.keys(orbs);
  for(let f=0;f<40;f++){const e=Math.pow(0.88,f);ids.forEach((id,i)=>{const o=orbs[id];o.x=o.tx+e*(120+i*17)*(i%2?1:-1);o.y=o.ty+e*(60+i*9)*(i%3?1:-1)});
    MT=0;queue(m,{xb:1,rest:false});const t=process.hrtime.bigint();m.placeBubbles(0);const d=Number(process.hrtime.bigint()-t)/1e6;worst=Math.max(worst,d);total+=d;
    if(PROBE.solves!==1||MT!==0||m.memo().sol!==sol)ok=false;
    m.BQ().forEach(b=>{const s=sol[b.o.s.id];if(b.l1!==s.l1||b.l2!==s.l2||b.w!==s.w||Math.abs(b.y-(Math.max(b.h/2+2,b.top+s.dy)))>1e-6||!isFinite(b.x))same=false})}
  check('40 frames of a glide: no search and nothing measured (worst frame '+worst.toFixed(2)+' ms, was a full search each)',ok,{solves:PROBE.solves,measured:MT});
  check('gliding bubbles keep their words and their offset from their figure',same);
  check('replaying the kept answer is near free (40 frames in '+total.toFixed(1)+' ms)',total<40,total);
  /* a search that happens in mid-glide is made where the figures are going: the same answer as at rest */
  const m2=mk(opts);m2.layoutSky();const o2=m2.orbs();Object.keys(o2).forEach((id,i)=>{const o=o2[id];o.x=o.tx+(200+i*23)*(i%2?1:-1);o.y=o.ty+90});
  queue(m2,{xb:1,rest:false});const xbBefore=Object.values(o2).filter(o=>o.xb).map(o=>o.xb.x+','+o.xb.y).join(';');m2.placeBubbles(0);
  const moved=Object.values(o2).every(o=>o.x!==o.tx&&o.y!==o.ty),xbAfter=Object.values(o2).filter(o=>o.xb).map(o=>o.xb.x+','+o.xb.y).join(';');
  check('a search in mid-glide leaves the figures and their buttons where they were',moved&&xbBefore===xbAfter&&xbBefore.length>0);
  Object.values(o2).forEach(o=>{o.x=o.tx;o.y=o.ty});queue(m2,{xb:1});m2.placeBubbles(0);
  check('and gives the answer found at rest',snap(m2.BQ())===rest&&PROBE.solves===2,PROBE.solves);
  /* a long step's clock ticks under the same key: fitted again, not searched again */
  const ss=sess(4,{});ss[0].long={since:0,what:'npm run build'};const m3=mk({W:1280,H:500,sessions:ss});m3.layoutSky();
  const q3=text=>{const orbs=m3.orbs();m3.clearBQ();Object.keys(orbs).forEach(id=>{const o=orbs[id];o.x=o.tx;o.y=o.ty;o.lab=Math.round(60*o.k+16);o.xb=o.tb=null;if(o.s.long)m3.bubble(o,text,'#ffaa00',false,'long',1);else m3.bubble(o,o.s.doing,null,true,'',0)})};
  q3('7m · npm run build');PROBE.solves=0;m3.placeBubbles(0);q3('8m · npm run build');m3.placeBubbles(0);const lb=m3.BQ().find(b=>b.pri===1);
  check('a long step\'s clock moves on without a search',PROBE.solves===1&&/^8m/.test(lb.l1),{solves:PROBE.solves,l1:lb.l1});
  q3('8m · npm run build and then something else entirely');m3.placeBubbles(0);check('different words: searched again',PROBE.solves===2,PROBE.solves)})();

// (5) the key sees figures with no bubble: a note, a helper or a close button on an idle one
(function(){const ss=sess(8,{need:0.25,long:true,idle:2}),m=mk({W:1280,H:800,sessions:ss});m.layoutSky();queue(m);PROBE.solves=0;m.placeBubbles(0);
  const idle=ss.find(s=>s.state==='idle');check('fixture has an idle session without a bubble',!!idle&&!m.BQ().some(b=>b.o.s===idle));
  queue(m);m.placeBubbles(0);check('nothing changed: no search',PROBE.solves===1,PROBE.solves);
  idle.note='remember this';queue(m);m.placeBubbles(0);check('a note on an idle session: searched again',PROBE.solves===2,PROBE.solves);
  queue(m,{xb:1});m.placeBubbles(0);check('a close button appears on it: searched again',PROBE.solves===3,PROBE.solves);
  m.orbs()[idle.id].h={h1:{d:{}}};queue(m,{xb:1});m.placeBubbles(0);check('it sends out a helper: searched again',PROBE.solves===4,PROBE.solves)})();

// (6) step 2 has a budget of tries (counted, not timed, so the same map always gets the same answer): when it runs out,
// step 1's places stand
(function(){const ss=sess(20,{need:0.5,long:true,helpers:3}),at={W:1280,H:800,mode:'office',sessions:ss};
  const free=frame(at),nWide=free.BQ().filter(b=>b.mode==='w1'||b.mode==='w2').length;
  const m=frame(Object.assign({ops:40},at)),BQ=m.BQ(),again=frame(Object.assign({ops:40},at));
  check('with budget, some bubbles get a wide shape ('+nWide+' of 20)',nWide>0);
  check('out of budget: every bubble keeps its column, whole and finite',BQ.length===20&&BQ.every(b=>(b.mode==='c2'||b.mode==='c1')&&isFinite(b.x)&&isFinite(b.y)&&b.w>=0),BQ.filter(b=>b.mode!=='c2'&&b.mode!=='c1').length+' wide');
  check('out of budget: still no overlap',overlaps(BQ)===0,overlaps(BQ));
  check('out of budget: the same answer every time (the budget counts work, not time)',snap(BQ)===snap(again.BQ()));
  const mid=frame(Object.assign({ops:40000},at)).BQ().filter(b=>b.mode==='w1'||b.mode==='w2').length;
  check('two thirds of the budget still finds wide shapes ('+mid+' of '+nWide+')',mid>0&&mid<=nWide,mid);
  check('the budget is set, and finite ('+free.budget()+' tries)',free.budget()>=10000&&free.budget()<=200000,free.budget())})();

// (7) a close button under another figure's bubble is not pressed
(function(){const ss=sess(3,{});ss[1].state='idle';const m=mk({W:1280,H:500,sessions:ss});m.layoutSky();queue(m,{xb:1});m.placeBubbles(0);
  const orbs=m.orbs(),o=orbs.s1,ev={clientX:o.xb.x,clientY:o.xb.y};let h=m.skyHit(ev);
  check('a close button in the open is pressed',!!h&&h.close===true&&h.o===o);
  check('each bubble\'s drawn rectangle is kept ('+m.rects().length+')',m.rects().length===2&&m.rects().every(r=>r.x1>r.x0&&r.y1>r.y0));
  m.rects().push({id:'s0',x0:o.xb.x-40,x1:o.xb.x+40,y0:o.xb.y-12,y1:o.xb.y+12});h=m.skyHit(ev);
  check('under a neighbour\'s bubble it is not',!h||!h.close,h&&h.o.s.id);
  m.rects().pop();m.rects().push({id:'s1',x0:o.xb.x-40,x1:o.xb.x+40,y0:o.xb.y-12,y1:o.xb.y+12});h=m.skyHit(ev);
  check('its own bubble does not disarm it',!!h&&h.close===true);
  m.clearBQ();m.placeBubbles(0);check('no bubbles this frame: no rectangles kept',m.rects().length===0)})();

// (8) time: a full search of 30 sessions, with the real clock (the median of 9, after a warm-up)
(function(){const real={now:()=>Number(process.hrtime.bigint())/1e6},res=[];
  for(const [W,H,mode,need] of [[1280,500,'orbits',0.3],[1280,500,'office',0.3],[1920,1000,'orbits',0.5],[1280,800,'office',0.5]]){const ts=[];
    for(let it=0;it<12;it++){const ss=sess(30,{need,long:true,helpers:3});ss.forEach(s=>{s.doing='Bash · step '+it+' '+s.id});const m=mk({W,H,mode,sessions:ss,perf:real});m.layoutSky();queue(m);
      const t0=process.hrtime.bigint();m.placeBubbles(0);if(it>=3)ts.push(Number(process.hrtime.bigint()-t0)/1e6)}
    ts.sort((a,b)=>a-b);res.push({at:mode+' '+W+'x'+H,med:+ts[4].toFixed(1),max:+ts[8].toFixed(1)})}
  const worst=Math.max.apply(null,res.map(r=>r.med));
  check('a full search of 30 sessions takes under 40 ms (medians: '+res.map(r=>r.at+' '+r.med).join(', ')+' ms)',worst<40,res)})();

console.log(fails?'  bubbles: '+fails+' FAILED':'  bubbles: all passed');process.exit(fails?1:0);
