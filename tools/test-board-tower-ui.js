#!/usr/bin/env node
// Browser test for the Tower map style (server/bin/pwa/tower/tower.js, 0.68.0) on a throwaway board (fake HOME, demo data):
// it loads without errors, shows one robot per demo session in the room its state belongs to, says the same in a hidden
// list, switches with Orbits and Office and is remembered, sleeps while the tab is hidden or another style is chosen,
// stands still under reduced motion (and ?still=1, where two frames are identical), carries a robot by lift when its
// state changes, opens the session on a click, and fits a phone (390) and a very narrow screen (278), light and dark.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP tower UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP tower UI: no cached Chromium');process.exit(0)}
let fails=0;const check=(n,c,x)=>{console.log((c?'  PASS ':'  FAIL ')+n+(x&&!c?'  ('+(typeof x==='string'?x:JSON.stringify(x))+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(p,fn,ms,arg){const t0=Date.now();for(;;){try{if(await p.evaluate(fn,arg))return true}catch(e){}if(Date.now()-t0>(ms||8000))return false;await sleep(120)}}
(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','tower-ui-'));fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const srv=cp.spawn(path.join(__dirname,'../server/bin/board'),['--serve','127.0.0.1:'+port],{env:Object.assign({},process.env,{HOME:home,BOARD_NO_PUSH:'1',BOARD_USAGE_SAMPLER:'0',CLAUDE_ACTIVITY_DIR:path.join(home,'act'),TMUX_TMPDIR:path.join(home,'tmux')}),stdio:'ignore'});
  process.on('exit',()=>{try{srv.kill('SIGKILL')}catch(e){}});
  const base='http://127.0.0.1:'+port;for(let i=0;i<60;i++){try{await fetch(base+'/api/state');break}catch(e){await sleep(200)}}
  const browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  async function open(q,o){o=o||{};const ctx=o.ctx||await browser.newContext({viewport:{width:o.w||1440,height:o.h||900},reducedMotion:o.rm?'reduce':'no-preference',hasTouch:!!o.touch});const p=await ctx.newPage();p.__errs=[];p.__out=[];
    p.on('pageerror',e=>p.__errs.push(String(e)));p.on('request',r=>{if(!r.url().startsWith(base)&&!/^(data|blob|about):/.test(r.url()))p.__out.push(r.url())});
    await p.goto(base+'/?demo=1'+(q||''),{waitUntil:'domcontentloaded'});
    if((o.w||1440)<700)await p.evaluate(()=>window.boardApp.setTab('sky'));
    p.__ctx=ctx;return p}
  const READY=()=>!!(window.boardTower&&window.boardTower.ready()&&Object.keys(window.boardTower.bots()).length);
  /* what the page itself knows, to compare the robots with */
  const facts=()=>{const A=window.boardApp,T=window.boardTower,S=A.state(),B=T.bots(),want={'needs-input':'control',working:'workshop',ended:'dock'};
    return {n:S.sessions.length,bots:Object.keys(B).length,layout:T.layout(),theme:T.theme(),
      wrong:S.sessions.filter(s=>{const b=B[s.id];if(!b)return true;const r=want[s.state]||(A.now()-s.since>600?'dock':'lounge');return b.want!==r||(b.st==='home'&&b.room!==r)}).map(s=>s.project+':'+s.state+'>'+(B[s.id]?B[s.id].room:'none')),
      rooms:Object.values(B).map(b=>b.room),home:Object.values(B).every(b=>b.st==='home'),
      helpers:S.sessions.reduce((a,s)=>a+Math.min(3,s.helpers.length),0),drawnHelpers:Object.values(B).reduce((a,b)=>a+b.helpers,0)}};
  const inked=()=>{const c=document.getElementById('tower'),g=c.getContext('2d'),d=g.getImageData(0,0,c.width,c.height).data;let n=0;for(let i=3;i<d.length;i+=40)if(d[i]>200)n++;return n/(d.length/40)};

  /* ---- desktop, dark, a single snapshot so nothing changes under the test ---- */
  let p=await open('&sky=tower&theme=dark&static=1');
  check('the tower opens (its pictures arrive, the robots are placed)',await until(p,READY,15000));
  let f=await p.evaluate(facts);
  check('one robot per demo session',f.n>0&&f.bots===f.n,f);
  check('every robot is in the room its state belongs to',f.wrong.length===0&&f.home,f);
  check('helpers are drawn as small robots (three at most each)',f.helpers===f.drawnHelpers,f);
  check('a wide panel gets the wide building, the dark theme its night picture',f.layout==='wide'&&f.theme==='night',f);
  check('the canvas is drawn (the building covers a good part of the panel)',await p.evaluate(inked)>0.25,String(await p.evaluate(inked)));
  check('this canvas shows and the constellation canvas is hidden',await p.evaluate(()=>getComputedStyle(document.getElementById('tower')).display==='block'&&getComputedStyle(document.getElementById('sky')).display==='none'));
  check('heading and button say Tower',await p.evaluate(()=>document.getElementById('skyh').textContent==='Tower'&&document.querySelector('.seg button[data-sky=tower]').getAttribute('aria-pressed')==='true'&&document.querySelector('.seg button[data-sky=orbits]').getAttribute('aria-pressed')==='false'));
  let f0=await p.evaluate(()=>window.boardTower.frames());await sleep(700);let f1=await p.evaluate(()=>window.boardTower.frames());
  check('it animates while on screen (about 30 frames a second, never more)',f1-f0>=8&&f1-f0<=26&&await p.evaluate(()=>window.boardTower.running()),(f1-f0)+' frames in 0.7 s');
  check('the same in words: a hidden list with a link per session, its state and room',await p.evaluate(()=>{const S=window.boardApp.state(),l=document.getElementById('towerlist'),a=[...l.querySelectorAll('li a')],r=l.getBoundingClientRect();
    return a.length===S.sessions.length&&r.width<=2&&r.height<=2&&S.sessions.every(s=>a.some(x=>x.dataset.id===s.id&&x.textContent.indexOf(s.label+': ')===0&&/ in the (control room|workshop|lounge|charging bay)/.test(x.textContent)&&x.getAttribute('href').indexOf('p='+s.project)>=0))&&document.getElementById('tower').getAttribute('role')==='img'&&!!document.getElementById('tower').getAttribute('aria-label')}));
  check('a needs-input session reads as such in the list',await p.evaluate(()=>{const S=window.boardApp.state(),n=S.sessions.filter(s=>s.state==='needs-input');return !n.length||n.every(s=>[...document.querySelectorAll('#towerlist a')].some(a=>a.dataset.id===s.id&&/needs input, in the control room/.test(a.textContent)))}));
  check('focusing a list link is safe and marks its robot',await p.evaluate(()=>{const a=document.querySelector('#towerlist a');a.focus();return document.activeElement===a}));
  check('nothing is fetched from outside the board',p.__out.length===0,p.__out);

  /* ---- what a robot wears: the wear pass painted in the session's colour (its own when the state gives one, else the accent) ---- */
  const wearPx=()=>p.evaluate(()=>{const c=document.getElementById('tower'),T=window.boardTower,r=c.getBoundingClientRect(),g=c.getContext('2d'),d=c.width/r.width;let n=0;
    Object.values(T.bots()).forEach(b=>{if(b.cx==null)return;const im=g.getImageData(Math.round((b.cx-r.left-26)*d),Math.round((b.cy-r.top-40)*d),Math.round(52*d),Math.round(80*d)).data;
      for(let i=0;i<im.length;i+=4)if(im[i]>215&&im[i+1]<95&&im[i+2]>170)n++});return n});
  const w0=await wearPx();
  await p.evaluate(()=>{window.boardApp.state().sessions.forEach(s=>{s.colour='#ff2bd6'});window.boardTower.render()});await sleep(500);
  const w1=await wearPx();
  check('a session with a colour of its own wears it (ear pods and sleeves are painted from the wear pass)',w0<10&&w1>60,[w0,w1]);
  await p.evaluate(()=>{window.boardApp.state().sessions.forEach(s=>{delete s.colour});window.boardTower.render()});await sleep(400);
  check('without one it wears the page accent again',await wearPx()<10);

  /* ---- the owner is part of the workforce (0.100.0): a figure in the control room, not a session ---- */
  const ow=await p.evaluate(()=>{const T=window.boardTower,o=T.owner(),B=T.bots(),A=window.boardApp,S=A.state();
    return {o:o,me:window.boardMe?window.boardMe().name:'You',sessions:S.sessions.length,bots:Object.keys(B).length,need:S.sessions.filter(s=>s.state==='needs-input').length,
      apart:Object.values(B).every(b=>b.cx==null||Math.hypot(b.cx-o.cx,b.cy-o.cy)>26),
      list:[...document.querySelectorAll('#towerlist li')].filter(l=>!l.querySelector('a')).map(l=>l.textContent)}});
  check('the owner is drawn in the control room, named from the profile, and is not a session',!!ow.o&&ow.o.room==='control'&&ow.o.name===ow.me&&ow.o.cx!=null&&ow.o.tagx!=null&&ow.bots===ow.sessions,ow);
  check('the owner stands clear of every robot (none is covered)',ow.apart,ow);
  check('the count of sessions waiting on you is the page\'s own',ow.o.waiting===ow.need,ow);
  check('the owner is in the hidden list too, as text',ow.list.length===1&&ow.list[0].indexOf(ow.me+': ')===0&&/waiting on you/.test(ow.list[0]),ow.list);
  check('the owner is the modelled boss (the sheet is loaded, a move is chosen) and needs no picture',ow.o.boss===true&&/^[a-z]+\d$/.test(ow.o.frame)&&!!ow.o.act&&ow.o.img===undefined&&ow.o.initials===undefined,ow.o);
  const sig=async()=>p.evaluate(()=>{const c=document.getElementById('tower'),o=window.boardTower.owner(),g=c.getContext('2d'),d=window.devicePixelRatio||1,im=g.getImageData(Math.round((o.cx-c.getBoundingClientRect().left-14)*d),Math.round((o.cy-c.getBoundingClientRect().top-60)*d),Math.round(28*d),Math.round(120*d)).data;let h=0;for(let i=0;i<im.length;i+=4)h=(h*31+im[i]+im[i+1]*3+im[i+2]*7)|0;return h});
  const sFig=await sig();
  await p.evaluate(()=>{const A=window.boardApp,S=A.state();S.sessions.filter(s=>s.state!=='needs-input').slice(0,1).forEach(s=>{s.state='needs-input';s.since=A.now()});window.boardTower.render()});await sleep(900);
  const w2=await p.evaluate(()=>window.boardTower.owner().waiting);
  check('one more session needs you: the owner says so (N waiting), and the figure is drawn differently',w2===ow.need+1&&await sig()!==sFig,[w2,ow.need]);
  const urg=await p.evaluate(()=>window.boardTower.owner().act);
  check('while sessions wait the boss only does urgent things (watch, phone, pace, alarm, facepalm, point, cheer)',/^(watch|phone|pace|alarm|facepalm|point|cheer)$/.test(urg),urg);
  const op=await p.evaluate(()=>{const o=window.boardTower.owner();return {x:o.cx,y:o.cy}});
  await p.mouse.move(op.x-2,op.y);await p.mouse.move(op.x,op.y);await sleep(300);
  check('pointing at the owner shows the name and who is waiting on you',await p.evaluate(()=>[...document.querySelectorAll('body > div,#tip')].some(e=>getComputedStyle(e).display==='block'&&/waiting on you: \d|nobody is waiting on you/.test(e.textContent))));
  const u0=p.url();await p.mouse.click(op.x,op.y);await sleep(500);
  check('clicking the owner opens nothing',p.url()===u0,p.url());
  /* the boss does not depend on the picture: with /api/avatar blocked it is drawn all the same, and ?boss= pins a move */
  const pf=await open('&sky=tower&static=1&still=1&theme=dark&boss=conduct');await pf.route('**/api/avatar*',r=>r.abort());await pf.reload({waitUntil:'domcontentloaded'});await until(pf,READY,15000);await sleep(500);
  const of=await pf.evaluate(()=>window.boardTower.owner());
  check('no picture needed: the boss is drawn (reduced to its still frame under ?still=1)',of.cx!=null&&of.act==='idle'&&of.frame==='idle0'&&await pf.evaluate(inked)>0.25,of);
  const pm=await open('&sky=tower&theme=dark&boss=conduct');await until(pm,READY,15000);await sleep(1200);
  const fa=await pm.evaluate(()=>window.boardTower.owner().frame);await sleep(350);const fb=await pm.evaluate(()=>window.boardTower.owner().frame);
  check('?boss=conduct pins the conducting move and its frames play',/^conduct\d$/.test(fa)&&/^conduct\d$/.test(fb)&&fa!==fb,[fa,fb]);
  const ph=await pm.evaluate(()=>{const o=window.boardTower.owner(),r=document.getElementById('tower').getBoundingClientRect();return o.cx>r.left&&o.cx<r.right&&o.cy-0>r.top&&o.cy<r.bottom});
  check('the boss stays inside the canvas',ph);
  check('no page errors (boss)',pm.__errs.length===0&&pf.__errs.length===0,pm.__errs.concat(pf.__errs).join('|'));

  /* ---- the boss walks the building (0.104.0): a calm round by the lift, a walk to a robot that needs you, never stranded ---- */
  const calmUp=()=>{const A=window.boardApp,S=A.state();S.sessions.forEach(s=>{if(s.state==='needs-input'){s.state='idle';s.since=A.now()}});window.boardTower.render()};
  const needUp=(k)=>{const A=window.boardApp,S=A.state();S.sessions.filter(s=>s.state!=='needs-input').slice(0,k).forEach(s=>{s.state='needs-input';s.since=A.now()});window.boardTower.render()};
  const insideNow=()=>{const o=window.boardTower.owner(),r=document.getElementById('tower').getBoundingClientRect();return o.cx!=null&&o.cx>r.left&&o.cx<r.right&&o.cy>r.top&&o.cy<r.bottom};
  /* a round: sample the boss every 150 ms until he is back at the desk after at least one round */
  async function round(pg,ms){const seen={rooms:new Set(),ride:false,off:0,floors:new Set(),dwell:0,acts:new Set()};const t0=Date.now();let o;
    for(;;){o=await pg.evaluate(()=>{const o=window.boardTower.owner(),r=document.getElementById('tower').getBoundingClientRect();o.inside=o.cx!=null&&o.cx>r.left&&o.cx<r.right&&o.cy>r.top&&o.cy<r.bottom;return o});
      if(o.mode==='route'){seen.rooms.add(o.room);if(o.phase==='ride')seen.ride=true;seen.floors.add(Math.round(o.wz*100)/100);if(!o.inside)seen.off++;if(o.phase==='dwell'){seen.dwell++;seen.acts.add(o.act)}}
      if(o.mode==='desk'&&o.returns>0)return Object.assign({done:true,o:o},seen);
      if(Date.now()-t0>ms)return Object.assign({done:false,o:o},seen);await sleep(150)}}
  let pc=await open('&sky=tower&theme=dark&static=1&bossround=3');await until(pc,READY,15000);await pc.evaluate(calmUp);
  let rd=await round(pc,70000);
  check('calm round (wide, night): he leaves the desk, rides the lift, visits other rooms and is back at the desk',rd.done&&rd.ride&&[...rd.rooms].some(r=>r!=='control')&&rd.o.room==='control'&&rd.o.kind==='desk'&&rd.o.rounds>=1,JSON.stringify([rd.done,rd.ride,[...rd.rooms],rd.o]));
  check('the round stopped beside robots (tablet, point or cheer) in at least two other rooms',rd.dwell>8&&[...rd.acts].every(a=>/^(tablet|point|cheer)$/.test(a))&&rd.o.visits.filter(r=>r!=='control').length>=2,JSON.stringify([rd.dwell,[...rd.acts],rd.o.visits]));
  check('he was on two floors during the round and always inside the canvas',rd.floors.size>=2&&rd.off===0,JSON.stringify([[...rd.floors],rd.off]));
  const back=await pc.evaluate(()=>{const o=window.boardTower.owner();return {x:o.wx,room:o.room,mode:o.mode}});await sleep(300);
  const back2=await pc.evaluate(()=>{const o=window.boardTower.owner();return {x:o.wx,room:o.room,mode:o.mode}});
  check('back on the desk he is in the control room, in his usual place',back2.room==='control'&&back2.mode==='desk'&&Math.abs(back2.x-back.x)<0.5,[back,back2]);
  check('no page errors (calm round)',pc.__errs.length===0,pc.__errs.join('|'));
  /* a round that asks for a room (?bossat=) goes there */
  const pa=await open('&sky=tower&theme=dark&static=1&bossround=3&bossat=dock');await until(pa,READY,15000);await pa.evaluate(calmUp);
  let hasDock=false;{const t0=Date.now();while(Date.now()-t0<40000&&!hasDock){hasDock=await pa.evaluate(()=>{const o=window.boardTower.owner();return o.mode==='route'&&o.visits.indexOf('dock')>=0});await sleep(200)}}
  check('?bossat=dock: the round includes the charging bay',hasDock);
  /* a session needs you in the middle of a round: he turns round to the desk and is not stranded */
  const pb=await open('&sky=tower&theme=dark&static=1&bossround=3');await until(pb,READY,15000);await pb.evaluate(calmUp);
  check('a round starts and gets under way',await until(pb,()=>{const o=window.boardTower.owner();return o.mode==='route'&&o.kind==='calm'&&(o.room!=='control'||o.phase==='ride'||o.phase==='wait')},40000));
  await pb.evaluate(needUp,1);
  check('someone needs you mid-round: the round is called off at the next tick (kind "back", never carried on)',await until(pb,()=>{const o=window.boardTower.owner();return o.kind==='back'||(o.mode==='desk'&&o.room==='control')},2000));
  check('and he is back in the control room, not stranded in the lift or another room',await until(pb,()=>{const o=window.boardTower.owner();return o.room==='control'&&(o.mode==='desk'||o.kind==='wait')&&o.phase!=='ride'},40000));
  /* waiting: he walks to the nearest robot that needs input, stands beside it, hit box and tag follow, then back to the desk */
  const pw=await open('&sky=tower&theme=dark&static=1');await until(pw,READY,15000);await pw.evaluate(calmUp);await pw.evaluate(needUp,2);
  const deskAt=await pw.evaluate(()=>{const o=window.boardTower.owner();return {x:o.wx,y:o.wy}});
  check('waiting on you: he walks to a robot that needs input and stands beside it with the alarm or point pose',await until(pw,()=>{const o=window.boardTower.owner();return o.mode==='route'&&o.kind==='wait'&&o.phase==='dwell'&&/^(alarm|point)$/.test(o.act)},25000));
  const bs=await pw.evaluate(()=>{const o=window.boardTower.owner(),B=window.boardTower.bots(),S=window.boardApp.state(),need=S.sessions.filter(s=>s.state==='needs-input').map(s=>B[s.id]);
    let best=null;need.forEach(b=>{const d=Math.hypot(b.x-o.wx,b.y-o.wy);if(!best||d<best.d)best={d:d,dx:Math.abs(b.x-o.wx)}});const r=document.getElementById('tower').getBoundingClientRect();
    return {o:o,best:best,inside:o.cx>r.left&&o.cx<r.right&&o.cy>r.top&&o.cy<r.bottom}});
  check('he stands beside that robot (close, but not on top of it), in the control room, away from the desk',!!bs.best&&bs.best.d<1.5&&bs.best.dx>0.45&&bs.o.room==='control'&&Math.hypot(bs.o.wx-deskAt.x,bs.o.wy-deskAt.y)>1.0,JSON.stringify(bs));
  check('the "N waiting" count stays right, his tag follows and he is inside the canvas',bs.o.waiting>=2&&bs.inside&&bs.o.tagx!=null,JSON.stringify(bs.o));
  await pw.mouse.move(bs.o.cx-3,bs.o.cy);await pw.mouse.move(bs.o.cx,bs.o.cy);await sleep(350);
  check('the hit box follows him: pointing at him where he stands shows his tip',await pw.evaluate(()=>[...document.querySelectorAll('body > div,#tip')].some(e=>getComputedStyle(e).display==='block'&&/waiting on you: \d/.test(e.textContent))));
  const u1=pw.url();await pw.mouse.click(bs.o.cx,bs.o.cy);await sleep(400);
  check('a click on him opens nothing, wherever he is',pw.url()===u1);
  check('then back to the desk, and later to the next robot (cycling)',await until(pw,()=>{const o=window.boardTower.owner();return o.returns>=1&&o.mode==='desk'},25000)&&await until(pw,()=>window.boardTower.owner().mode==='route'&&window.boardTower.owner().kind==='wait',20000));
  await pw.evaluate(calmUp);
  check('nobody needs you any more: he is back at the desk',await until(pw,()=>{const o=window.boardTower.owner();return o.mode==='desk'&&o.room==='control'},25000));
  check('no page errors (waiting walk)',pw.__errs.length===0,pw.__errs.join('|'));
  /* the layout switches under a walking boss (wide to tall): he is put back on the desk, inside the canvas */
  const pr=await open('&sky=tower&theme=dark&static=1&bossround=3');await until(pr,READY,15000);await pr.evaluate(calmUp);
  await until(pr,()=>window.boardTower.owner().mode==='route',30000);
  await pr.setViewportSize({width:390,height:844});await pr.evaluate(()=>window.boardApp.setTab('sky'));
  check('the layout switches wide to tall mid-round: the boss is in the control room, inside the canvas',await until(pr,()=>{const t=window.boardTower;if(t.layout()!=='tall')return false;const o=t.owner(),r=document.getElementById('tower').getBoundingClientRect();return o.room==='control'&&o.cx>r.left&&o.cx<r.right&&o.cy>r.top&&o.cy<r.bottom},15000),JSON.stringify(await pr.evaluate(()=>window.boardTower.owner())));
  check('no page errors (layout switch)',pr.__errs.length===0,pr.__errs.join('|'));
  /* a tab hidden for a long time: on return he is on the desk, not frozen mid-lift */
  const ph2=await open('&sky=tower&theme=dark&static=1&bossround=3');await until(ph2,READY,15000);await ph2.evaluate(calmUp);
  await until(ph2,()=>window.boardTower.owner().mode==='route',30000);
  await ph2.evaluate(()=>{Object.defineProperty(document,'hidden',{get:()=>true,configurable:true});document.dispatchEvent(new Event('visibilitychange'))});await sleep(6500);
  await ph2.evaluate(()=>{Object.defineProperty(document,'hidden',{get:()=>false,configurable:true});document.dispatchEvent(new Event('visibilitychange'))});
  check('hidden for a long time: back in view he is in the control room, not in the lift',await until(ph2,()=>{const o=window.boardTower.owner();return o.room==='control'&&o.phase!=='ride'&&o.cx!=null},8000)&&ph2.__errs.length===0,ph2.__errs.join('|'));
  /* the tall phone layout: the lift is the only way between four floors, and the round still comes home */
  const pt=await open('&sky=tower&theme=light&static=1&bossround=3',{w:390,h:844,touch:true});await until(pt,READY,15000);await pt.evaluate(calmUp);
  const rt=await round(pt,90000);
  check('phone (tall, day): the round rides the lift between floors, visits other rooms, gets home, always inside the canvas',rt.done&&rt.ride&&rt.floors.size>=2&&[...rt.rooms].some(r=>r!=='control')&&rt.off===0&&rt.o.room==='control',JSON.stringify([rt.done,rt.ride,[...rt.floors],[...rt.rooms],rt.off,rt.o]));
  check('no page errors (phone round)',pt.__errs.length===0,pt.__errs.join('|'));
  /* reduced motion: he stays at the desk, on the still frame, whatever the clock says */
  const prm=await open('&sky=tower&theme=dark&static=1&bossround=2',{rm:true});await until(prm,READY,15000);await sleep(7000);
  const orm=await prm.evaluate(()=>window.boardTower.owner());
  check('reduced motion: no round, no walking: at the desk on the idle frame',orm.mode==='desk'&&orm.rounds===0&&orm.room==='control'&&orm.frame==='idle0'&&orm.act==='idle',orm);
  await prm.evaluate(()=>{window.boardApp.state().sessions.slice(0,2).forEach(s=>{s.state='needs-input'});window.boardTower.render()});await sleep(5500);
  check('reduced motion with sessions waiting: he still stays at the desk',await prm.evaluate(()=>{const o=window.boardTower.owner();return o.mode==='desk'&&o.rounds===0&&o.waiting>=2}));
  check('no page errors (reduced motion round)',prm.__errs.length===0,prm.__errs.join('|'));
  const ppin=await open('&sky=tower&theme=dark&static=1&bossround=2&boss=watch');await until(ppin,READY,15000);await sleep(7000);
  check('?boss=watch keeps him at the desk doing that move (no round)',await ppin.evaluate(()=>{const o=window.boardTower.owner();return o.mode==='desk'&&o.rounds===0&&/^watch\d$/.test(o.frame)}));

  /* ---- sleeps when the tab is hidden, wakes when it is back ---- */
  await p.evaluate(()=>{Object.defineProperty(document,'hidden',{get:()=>true,configurable:true});document.dispatchEvent(new Event('visibilitychange'))});await sleep(250);
  f0=await p.evaluate(()=>window.boardTower.frames());await sleep(600);f1=await p.evaluate(()=>window.boardTower.frames());
  check('hidden tab: no frames are drawn',f1===f0&&await p.evaluate(()=>!window.boardTower.running()),(f1-f0)+' frames');
  await p.evaluate(()=>{Object.defineProperty(document,'hidden',{get:()=>false,configurable:true});document.dispatchEvent(new Event('visibilitychange'))});await sleep(500);
  check('back in view: it runs again',await p.evaluate(()=>window.boardTower.running())&&await p.evaluate(()=>window.boardTower.frames())>f1);

  /* ---- a state change is a walk to the lift, a ride and a walk to the new room ---- */
  const moved=await p.evaluate(()=>{const S=window.boardApp.state(),T=window.boardTower,s=S.sessions.filter(q=>q.state==='idle')[0];if(!s)return null;const from=T.bots()[s.id].room;s.state='working';s.since=window.boardApp.now();T.render();return {id:s.id,from:from,st:T.bots()[s.id].st}});
  check('an idle session set to working: its robot sets off for the lift',!!moved&&moved.st==='toland'&&moved.from!=='workshop',moved);
  let rode=false;if(moved){for(let i=0;i<120&&!rode;i++){rode=await p.evaluate(id=>window.boardTower.bots()[id].st==='ride',moved.id);await sleep(100)}}
  check('it rides the lift',rode);
  check('and arrives at home in the workshop',!!moved&&await until(p,id=>{const b=window.boardTower.bots()[id];return b.room==='workshop'&&b.st==='home'},20000,moved.id));
  check('no page errors (desktop, dark, moving)',p.__errs.length===0,p.__errs.join('|'));

  /* ---- switching, the address, the remembered choice, the V key ---- */
  await p.click('.seg button[data-sky=office]');await sleep(300);
  f0=await p.evaluate(()=>window.boardTower.frames());await sleep(500);
  check('Office: the tower stops and the other canvas is back',await p.evaluate(()=>window.boardApp.sky()==='office'&&!window.boardTower.running()&&getComputedStyle(document.getElementById('tower')).display==='none'&&getComputedStyle(document.getElementById('sky')).display==='block'&&document.getElementById('skyh').textContent==='Office')&&await p.evaluate(()=>window.boardTower.frames())===f0);
  await p.click('.seg button[data-sky=tower]');
  check('Tower again: it runs, the address says sky=tower',await until(p,()=>window.boardTower.running()&&/[?&]sky=tower/.test(location.search)));
  check('links to a session keep the style',await p.evaluate(()=>/sky=tower/.test(window.boardApp.link({p:['x']}))));
  const ctx=p.__ctx;let p2=await open('',{ctx:ctx});
  check('remembered on this device: a later visit without ?sky= opens the tower',await until(p2,()=>window.boardApp.sky()==='tower'&&!!window.boardTower&&window.boardTower.ready(),12000));
  await p2.keyboard.press('v');
  check('V steps on to Orbits',await until(p2,()=>window.boardApp.sky()==='orbits'));
  await p2.keyboard.press('v');await until(p2,()=>window.boardApp.sky()==='office');await p2.keyboard.press('v');
  check('and round to Office, then Tower',await until(p2,()=>window.boardApp.sky()==='tower'));
  check('no page errors (switching)',p2.__errs.length===0,p2.__errs.join('|'));

  /* ---- a click opens the session, exactly as the other styles do ---- */
  p=await open('&sky=tower&static=1&still=1');await until(p,READY,15000);
  const spot=await p.evaluate(()=>{const B=window.boardTower.bots(),S=window.boardApp.state(),s=S.sessions[0],b=B[s.id];return {x:b.cx,y:b.cy,project:s.project}});
  await p.mouse.move(spot.x-3,spot.y-3);await p.mouse.move(spot.x,spot.y);await sleep(400);
  check('pointing at a robot shows the page\'s own tooltip',await p.evaluate(()=>{const t=[...document.querySelectorAll('body > div,#tip')].filter(e=>getComputedStyle(e).display==='block'&&/click to open|helper for/.test(e.textContent));return t.length>0&&getComputedStyle(document.getElementById('tower')).cursor==='pointer'}));
  await Promise.all([p.waitForNavigation({waitUntil:'domcontentloaded'}).catch(()=>{}),p.mouse.click(spot.x,spot.y)]);
  check('clicking a robot opens that session\'s page',new RegExp('[?&]p='+spot.project.replace(/[^a-z0-9-]/gi,'.')).test(p.url())&&/sky=tower/.test(p.url()),p.url());

  /* ---- reduced motion and ?still=1: a still frame ---- */
  p=await open('&sky=tower&static=1',{rm:true});
  check('reduced motion: the tower still opens',await until(p,READY,15000));
  await sleep(600);
  check('reduced motion: nothing runs, no frame loop, every robot at home',await p.evaluate(()=>!window.boardTower.running()&&window.boardTower.frames()===0&&window.boardTower.still()&&Object.values(window.boardTower.bots()).every(b=>b.st==='home')));
  check('reduced motion: the still frame is drawn',await p.evaluate(inked)>0.25);
  const mv=await p.evaluate(()=>{const S=window.boardApp.state(),T=window.boardTower,s=S.sessions.filter(q=>q.state==='idle')[0];if(!s)return true;s.state='needs-input';T.render();const b=T.bots()[s.id];return b.room==='control'&&b.st==='home'});
  check('reduced motion: a state change moves the robot at once, no walk',mv);
  check('no page errors (reduced motion)',p.__errs.length===0,p.__errs.join('|'));
  p=await open('&sky=tower&static=1&still=1');await until(p,READY,15000);await sleep(400);
  const a1=await p.evaluate(()=>document.getElementById('tower').toDataURL());await sleep(500);const a2=await p.evaluate(()=>{window.boardTower.render();return document.getElementById('tower').toDataURL()});
  check('?still=1: two frames half a second apart are the same picture',a1===a2&&a1.length>20000&&await p.evaluate(()=>window.boardTower.frames()===0));

  /* ---- phone, narrow, light ---- */
  p=await open('&sky=tower&theme=light&static=1',{w:390,h:844,touch:true});
  check('phone: the tower opens on the Map tab',await until(p,READY,15000));await sleep(400);
  f=await p.evaluate(facts);
  check('phone: the tall building, the day picture, a robot per session in its room',f.layout==='tall'&&f.theme==='day'&&f.bots===f.n&&f.wrong.length===0,f);
  check('phone: drawn, and the page does not scroll sideways',await p.evaluate(inked)>0.2&&await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),JSON.stringify([await p.evaluate(inked),await p.evaluate(()=>[document.documentElement.scrollWidth,innerWidth])]));
  check('no page errors (phone, light)',p.__errs.length===0,p.__errs.join('|'));
  p=await open('&sky=tower&theme=dark&static=1',{w:278,h:600,touch:true});
  const up278=await until(p,READY,15000);await sleep(400);
  check('278 px: the tower opens and is drawn',up278&&await p.evaluate(inked)>0.15,String(await p.evaluate(inked)));
  f=await p.evaluate(facts);
  check('278 px: still one robot per session, no sideways scroll',f.bots===f.n&&f.wrong.length===0&&await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),f);
  check('no page errors (278 px)',p.__errs.length===0,p.__errs.join('|'));
  /* 0.110.0: a small tower still names the robots that need you (and whichever is hovered), the roof sign is whole, the room label is off the screens */
  const small=await p.evaluate(()=>{const A=window.boardApp,S=A.state(),T=window.boardTower,s=S.sessions.filter(q=>q.state!=='needs-input')[0];if(!s)return null;s.state='needs-input';T.render();window.__nid=s.id;return true});
  await sleep(700);
  const small2=await p.evaluate(()=>{const T=window.boardTower,R=T.tagRects(),sc=T.scale();return {K:sc.K,layout:sc.layout,has:R.some(q=>q.id.split('/').pop()===window.__nid||q.id===window.__nid),n:R.length,ids:R.map(q=>q.id)}});
  check('small tower: a needs-input robot has a name tag',!small||small2.has,JSON.stringify(small2));

  /* ---- a session page (one session): the style carries over and still draws ---- */
  p=await open('&sky=tower&static=1&p=web-shop-storefront');
  check('a session\'s own page: the tower draws its one robot',await until(p,()=>!!window.boardTower&&window.boardTower.ready()&&Object.keys(window.boardTower.bots()).length===1,15000)&&p.__errs.length===0,p.__errs.join('|'));

  /* ---- 0.106.0: name tags never cover each other (wide and tall, demo data and ~8 sessions, at rest and while robots ride the lift) ---- */
  const overlaps=()=>{const R=window.boardTower.tagRects(),o=[];for(let i=0;i<R.length;i++)for(let j=i+1;j<R.length;j++){const a=R[i],b=R[j],w=Math.min(a.x1,b.x1)-Math.max(a.x0,b.x0),h=Math.min(a.y1,b.y1)-Math.max(a.y0,b.y0);if(w>0.5&&h>0.5)o.push(a.id+'/'+a.txt+' x '+b.id+'/'+b.txt)}return {n:R.length,o}};
  const more=(k)=>{const A=window.boardApp,S=A.state(),T=window.boardTower,names=['my-game--integrator','my-game--director','my-game--visual','card-game','my-app','web-shop-storefront','claude-control','new-project-template'],st=['needs-input','working','idle','working','needs-input','idle','working','idle'],base=S.sessions[0];
    S.sessions.length=0;for(let i=0;i<k;i++){const n=names[i%names.length];S.sessions.push(Object.assign({},base,{id:n+'/z'+i,project:n,label:'◆ '+n,display:n,renamed:false,state:st[i%st.length],since:A.now()-(st[i%st.length]==='idle'?60:3000),helpers:[]}))}T.render();return S.sessions.length};
  for(const [w,h,k,nm] of [[1440,900,0,'wide demo'],[1440,900,8,'wide 8 sessions'],[390,844,0,'tall demo'],[390,844,8,'tall 8 sessions']]){
    p=await open('&sky=tower&theme=dark&static=1',{w,h,touch:w<700});await until(p,READY,15000);await sleep(300);
    if(k)await p.evaluate(more,k);await sleep(300);const ov=await p.evaluate(overlaps);
    check('tags: '+nm+' at '+w+' px, no two name tags overlap ('+ov.n+' tags)',ov.n>0&&ov.o.length===0,ov);
    if(k){await p.evaluate(()=>{const S=window.boardApp.state();S.sessions.forEach((s,i)=>{s.state=s.state==='idle'?'working':s.state==='working'?'needs-input':'idle';s.since=window.boardApp.now()});window.boardTower.render()});}
    await p.close()}
  /* in motion: states flip, robots ride the lift, tags are sampled for several seconds */
  for(const [w,h] of [[1440,900],[390,844]]){
    p=await open('&sky=tower&theme=dark',{w,h,touch:w<700});await until(p,READY,15000);await p.evaluate(more,8);await sleep(500);
    await p.evaluate(()=>{const S=window.boardApp.state();S.sessions.forEach((s,i)=>{s.state=['working','needs-input','idle'][(i+1)%3];s.since=window.boardApp.now()});window.boardTower.render()});
    let bad=[],moving=0,n=0;for(let i=0;i<24;i++){const r=await p.evaluate(()=>({o:((()=>{const R=window.boardTower.tagRects(),o=[];for(let i=0;i<R.length;i++)for(let j=i+1;j<R.length;j++){const a=R[i],b=R[j],w=Math.min(a.x1,b.x1)-Math.max(a.x0,b.x0),h=Math.min(a.y1,b.y1)-Math.max(a.y0,b.y0);if(w>0.5&&h>0.5)o.push(a.txt+' x '+b.txt)}return o})()),m:Object.values(window.boardTower.bots()).filter(b=>b.st!=='home').length}));n++;if(r.m)moving++;if(r.o.length)bad.push(r.o)}
    check('tags: '+w+' px, robots riding the lift, no overlap in '+n+' samples ('+moving+' with a robot on the move)',bad.length===0,bad.slice(0,2));
    await p.close()}
  await browser.close();console.log(fails?'FAILED':'all passed');process.exit(fails?1:0)})();
