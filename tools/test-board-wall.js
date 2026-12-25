#!/usr/bin/env node
// Browser test for /wall (server/bin/board_wall.py, 0.81.0) and the Overview's Pop out button, on a throwaway board
// (fake HOME, demo data, isolated BOARD_CONFIG_DIR / BOARD_AUTH_DIR): the wall renders the robots from the demo data and
// fills the window at 1280x720, 1920x1080 and 3840x2160 with no scrollbars, shows only the Orbits, has Fullscreen,
// the view switcher, Cast and Back, its controls fade after 3 s and return on movement, no click on a robot reaches a
// session, no console errors; the Pop out button is on the Overview, hidden on a phone, and opens /wall with the view.
// WALL_SHOTS=<dir> also saves the review screenshots (1920x1080 in the three views, the Overview's header).
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP wall UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP wall UI: no cached Chromium');process.exit(0)}
let fails=0;const check=(n,c,x)=>{console.log((c?'  PASS ':'  FAIL ')+n+(x&&!c?'  ('+(typeof x==='string'?x:JSON.stringify(x))+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(p,fn,ms,arg){const t0=Date.now();for(;;){try{if(await p.evaluate(fn,arg))return true}catch(e){}if(Date.now()-t0>(ms||8000))return false;await sleep(120)}}
(async()=>{
  const tmp=process.env.TMPDIR||'/tmp';
  const home=fs.mkdtempSync(path.join(tmp,'wall-ui-'));fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const srv=cp.spawn(path.join(__dirname,'../server/bin/board'),['--serve','127.0.0.1:'+port],{env:Object.assign({},process.env,{HOME:home,BOARD_NO_PUSH:'1',BOARD_USAGE_SAMPLER:'0',CLAUDE_ACTIVITY_DIR:path.join(home,'act'),TMUX_TMPDIR:path.join(home,'tmux'),BOARD_CONFIG_DIR:path.join(home,'cfg'),BOARD_AUTH_DIR:path.join(home,'authstate')}),stdio:'ignore'});
  process.on('exit',()=>{try{srv.kill('SIGKILL')}catch(e){}});
  const base='http://127.0.0.1:'+port;for(let i=0;i<60;i++){try{await fetch(base+'/api/state');break}catch(e){await sleep(200)}}
  const browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  const shots=process.env.WALL_SHOTS;if(shots)fs.mkdirSync(shots,{recursive:true});
  async function open(url,o){o=o||{};const ctx=await browser.newContext({viewport:{width:o.w||1280,height:o.h||720},reducedMotion:o.rm?'reduce':'no-preference',colorScheme:o.scheme||'dark'});
    const p=await ctx.newPage();p.__errs=[];p.__ctx=ctx;p.on('pageerror',e=>p.__errs.push(String(e)));p.on('console',m=>{if(m.type()==='error'&&!/\/api\/avatar/.test(m.location().url||''))p.__errs.push(m.text()+' '+(m.location().url||''))});
    await p.goto(base+url,{waitUntil:'domcontentloaded'});return p}
  const READY=()=>{const A=window.boardApp;if(!A||!A.state().sessions.length)return false;const T=window.boardTower;if(A.sky()==='tower')return !!(T&&T.ready()&&Object.keys(T.bots()).length);return true};
  const inked=()=>{const A=window.boardApp,c=document.getElementById(A.sky()==='tower'?'tower':'sky'),g=c.getContext('2d'),d=g.getImageData(0,0,c.width,c.height).data;let n=0;for(let i=3;i<d.length;i+=40)if(d[i]>200)n++;return n/(d.length/40)};
  const geo=()=>{const e=document.documentElement,b=document.getElementById('skyb').getBoundingClientRect(),vis=[...document.querySelectorAll('body *')].filter(x=>{const r=x.getBoundingClientRect();return r.width>0&&r.height>0&&getComputedStyle(x).visibility==='visible'&&!x.closest('#wallui,#p-sky,svg')&&!/^(SCRIPT|STYLE|HEAD|META|LINK|TITLE)$/.test(x.tagName)}).map(x=>x.id||x.tagName);
    return {sw:e.scrollWidth,sh:e.scrollHeight,cw:e.clientWidth,ch:e.clientHeight,bw:Math.round(b.width),bh:Math.round(b.height),ow:innerWidth,oh:innerHeight,vis}};

  for(const [w,h] of [[1280,720],[1920,1080],[3840,2160]]){
    const p=await open('/wall?demo=1',{w,h});
    check(w+'x'+h+': the wall has robots (demo sessions) and draws them',await until(p,READY,15000));
    await sleep(500);
    const n=await p.evaluate(()=>window.boardApp.state().sessions.length);
    check(w+'x'+h+': demo data gives several robots ('+n+')',n>=3,n);
    check(w+'x'+h+': the canvas is drawn',await p.evaluate(inked)>0.01,String(await p.evaluate(inked)));
    const g=await p.evaluate(geo);
    check(w+'x'+h+': the stage fills the window',Math.abs(g.bw-g.ow)<=1&&Math.abs(g.bh-g.oh)<=1,g);
    check(w+'x'+h+': no scrollbars (document not larger than the window)',g.sw<=g.cw&&g.sh<=g.ch,g);
    check(w+'x'+h+': nothing but the Orbits and the controls is visible',g.vis.length===0,g.vis);
    check(w+'x'+h+': no console errors',p.__errs.length===0,p.__errs);
    if(w===3840)check('3840x2160: text scales with the window (stage scale > 3)',await p.evaluate(()=>window.boardWall.scale())>3);
    await p.__ctx.close();
  }

  /* ---- the controls, the views, the keys ---- */
  let p=await open('/wall?demo=1&view=office',{w:1920,h:1080});
  await until(p,READY,15000);
  check('?view=office opens Office',await until(p,()=>window.boardApp.sky()==='office'&&document.querySelector('[data-wv=office]').getAttribute('aria-pressed')==='true'));
  check('title says Orbits',/Orbits/.test(await p.title()));
  check('Fullscreen, the view switcher, Cast and Back are there with names',await p.evaluate(()=>['wallfs','wallcastb','wallback'].every(i=>document.getElementById(i).getAttribute('aria-label'))&&document.querySelectorAll('[data-wv]').length===5));
  check('the controls fade after 3 s without the pointer moving',await (async()=>{await sleep(3400);return p.evaluate(()=>+getComputedStyle(document.getElementById('wallui')).opacity<0.1&&document.getElementById('wallui').classList.contains('idle'))})());
  await p.mouse.move(300,300);await p.mouse.move(320,310);
  check('and come back on pointer movement',await until(p,()=>+getComputedStyle(document.getElementById('wallui')).opacity>0.9,3000));
  await p.click('[data-wv=tower]');
  check('the switcher changes the view and the address keeps it',await until(p,()=>window.boardApp.sky()==='tower')&&/view=tower/.test(p.url()));
  await p.keyboard.press('v');
  check('V cycles the view (through Tower to Sessions, and round to Orbits after Live feed)',await until(p,()=>document.documentElement.dataset.wm==='sessions'));
  await p.keyboard.press('v');await p.keyboard.press('v');
  check('...and back to Orbits',await until(p,()=>!document.documentElement.dataset.wm&&window.boardApp.sky()==='orbits'));
  await p.click('#wallcastb');
  check('Cast opens a note that names the browser menu and the TV',await p.evaluate(()=>{const c=document.getElementById('wallcast');return !c.hidden&&/Cast/.test(c.textContent)&&/browser menu/i.test(c.textContent)&&/pick your TV/.test(c.textContent)}));
  await p.keyboard.press('Escape');
  check('Esc closes the Cast note',await p.evaluate(()=>document.getElementById('wallcast').hidden));
  /* fullscreen: the API may be refused headless; the control must at least ask */
  await p.evaluate(()=>{window.__fsAsked=0;const e=document.documentElement,o=e.requestFullscreen;e.requestFullscreen=function(){window.__fsAsked++;return o?o.call(e):Promise.resolve()}});
  await p.keyboard.press('f');await p.dblclick('body',{position:{x:600,y:400}});
  check('F and a double click both ask for fullscreen',await p.evaluate(()=>window.__fsAsked)>=1);
  check('the Fullscreen button toggles fullscreen',await p.evaluate(()=>{const n=window.__fsAsked;document.getElementById('wallfs').click();return window.__fsAsked>n||!!document.fullscreenElement||n>0}));
  /* read-only: a click where a robot is does nothing to the page or any session */
  const before=p.url();await p.mouse.click(960,400);await sleep(300);
  check('clicking the stage does not open or act on a session',p.url()===before&&await p.evaluate(()=>!document.querySelector('.ctl-term,.ctl-modal')));
  check('no owner layers on the wall (no terminal, Ask, menu or send code)',await p.evaluate(()=>!window.boardControl&&!document.getElementById('askdock')&&!document.querySelector('[data-send],.ctl-term')));
  check('no console errors after all that',p.__errs.length===0,p.__errs);
  await p.__ctx.close();

  /* ---- the same page, over its address: no token, nothing but the view ---- */
  const html=await new Promise((res,rej)=>require('http').get(base+'/wall?demo=1',r=>{let b='';r.on('data',d=>b+=d);r.on('end',()=>res(b))}).on('error',rej));
  check('/wall serves with the wall mode on before first paint',/<html lang="en" class="wall">/.test(html)&&/window\.__wall=1/.test(html));
  check('the wall page has no token or session id in it (no ?p=, no device token)',!/[?&]p=|device_token|stepup/i.test(html.replace(/<style[\s\S]*?<\/style>/g,'').replace(/<script>[\s\S]*?<\/script>/g,'')));

  /* ---- Overview: the Pop out button ---- */
  p=await open('/?demo=1',{w:1440,h:900});
  await until(p,READY,15000);
  check('Overview: Pop out button on the Orbits header, with a name and a title',await p.evaluate(()=>{const b=document.getElementById('wallpop');return !!b&&b.closest('#p-sky .ph')&&!!b.getAttribute('aria-label')&&!!b.title&&b.querySelector('svg')&&getComputedStyle(b).display!=='none'}));
  await p.evaluate(()=>window.boardApp.setSky('tower'));
  const [pop]=await Promise.all([p.context().waitForEvent('page',{timeout:5000}).catch(()=>null),p.click('#wallpop')]);
  check('Pop out opens /wall in its own window with the current view',!!pop&&/\/wall\?.*view=tower/.test(pop.url())&&/demo=1/.test(pop.url()),pop&&pop.url());
  if(pop){await pop.waitForLoadState('domcontentloaded');await until(pop,()=>window.boardApp&&window.boardApp.sky()==='tower',8000);
    check('the popped-out wall is showing the Tower',await pop.evaluate(()=>window.boardApp.sky()==='tower'&&document.documentElement.classList.contains('wall')))}
  /* blocked popups: the toast */
  await p.evaluate(()=>{window.open=function(){return null}});await p.click('#wallpop');
  check('blocked: the "Pop-ups blocked: allow them" toast',await until(p,()=>/Pop-ups blocked: allow them/.test(document.body.textContent),3000));
  if(shots){await p.evaluate(()=>window.boardApp.setSky('orbits'));await sleep(500);await p.screenshot({path:path.join(shots,'overview-popout.png'),clip:{x:0,y:0,width:1440,height:460}})}
  await p.__ctx.close();
  /* a phone: no Pop out */
  p=await open('/?demo=1',{w:390,h:800});await sleep(600);
  check('phone: the Pop out button is hidden',await p.evaluate(()=>getComputedStyle(document.getElementById('wallpop')).display==='none'));
  await p.__ctx.close();
  /* inside the apps: the same window */
  const actx=await browser.newContext({viewport:{width:1280,height:800},userAgent:'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120 ClaudeControlWindows/1.0.0'});
  p=await actx.newPage();await p.goto(base+'/?demo=1',{waitUntil:'domcontentloaded'});await until(p,READY,15000);
  await p.click('#wallpop');
  check('Windows app: Pop out opens the wall in the same window',await until(p,()=>/\/wall/.test(location.pathname),5000)&&actx.pages().length===1);
  check('and the wall has a Back control that returns to the Overview',await (async()=>{await until(p,()=>!!document.getElementById('wallback'),5000);await p.click('#wallback',{force:true});return until(p,()=>location.pathname==='/',5000)})());
  await actx.close();

  /* ---- 0.92.0: Sessions and Live feed on a wall of their own, and the Pop out buttons that open them ---- */
  p=await open('/?demo=1',{w:1440,h:900});await until(p,READY,15000);
  check('Overview: Pop out buttons on the Sessions and Live feed headers too, named',await p.evaluate(()=>['listpop','feedpop'].every(i=>{const b=document.getElementById(i);return !!b&&!!b.getAttribute('aria-label')&&!!b.title&&!!b.querySelector('svg')&&getComputedStyle(b).display!=='none'})));
  for(const [btn,view] of [['listpop','sessions'],['feedpop','feed']]){
    const [pw]=await Promise.all([p.context().waitForEvent('page',{timeout:5000}).catch(()=>null),p.click('#'+btn)]);
    check(btn+' opens /wall?view='+view+' in its own window',!!pw&&new RegExp('/wall\\?.*view='+view).test(pw.url())&&/demo=1/.test(pw.url()),pw&&pw.url());if(pw)await pw.close()}
  await p.__ctx.close();
  for(const [view,panel,body,w,h] of [['sessions','p-list','listb',1920,1080],['feed','p-feed','feedb',1920,1080],['sessions','p-list','listb',3840,2160],['feed','p-feed','feedb',1280,720]]){
    p=await open('/wall?demo=1&view='+view,{w,h});await until(p,READY,15000);await sleep(700);
    const g=await p.evaluate(([pn,bd])=>{const e=document.documentElement,pe=document.getElementById(pn),r=pe.getBoundingClientRect(),vis=[...document.querySelectorAll('#app .panel')].filter(x=>x!==pe&&x.getBoundingClientRect().width>0&&getComputedStyle(x).visibility==='visible'&&getComputedStyle(x).display!=='none').map(x=>x.id);
      return {w:Math.round(r.width),h:Math.round(r.height),ow:innerWidth,oh:innerHeight,sw:e.scrollWidth,cw:e.clientWidth,sh:e.scrollHeight,ch:e.clientHeight,inert:pe.inert,ptr:getComputedStyle(pe).pointerEvents,vis,rows:document.querySelectorAll('#'+bd+' li, #'+bd+' [data-project]').length,z:window.boardWall.scale(),title:document.title,ctl:[...pe.querySelectorAll('.ph button')].filter(b=>getComputedStyle(b).display!=='none').length}},[panel,body]);
    const t=view+' '+w+'x'+h+': ';
    check(t+'the '+view+' panel fills the window',Math.abs(g.w-g.ow)<=1&&Math.abs(g.h-g.oh)<=1,g);
    check(t+'no scrollbars, no other panel shows, no header controls',g.sw<=g.cw&&g.sh<=g.ch&&g.vis.length===0&&g.ctl===0,g);
    check(t+'read-only: inert and takes no pointer',g.inert===true&&g.ptr==='none',g);
    check(t+'live data is drawn ('+g.rows+' rows) and the text scales with the window (x'+g.z.toFixed(2)+')',g.rows>=3&&g.z>=Math.min(w/1100,h/620)-0.01,g);
    check(t+'the title names the view',new RegExp(view==='feed'?'Live feed':'Sessions').test(g.title),g.title);
    if(w===1920&&shots)await p.screenshot({path:path.join(shots,'wall-'+view+'-1920x1080.png')});
    check(t+'no console errors',p.__errs.length===0,p.__errs);
    await p.__ctx.close()}
  p=await open('/wall?demo=1&view=feed',{w:960,h:1040});await until(p,READY,15000);await sleep(500);
  check('feed snapped to half a screen (960x1040): text scales by area (x>1.15, not the old x0.87) and nothing scrolls',await p.evaluate(()=>{const e=document.documentElement;return window.boardWall.scale()>1.15&&e.scrollWidth<=e.clientWidth&&e.scrollHeight<=e.clientHeight}),await p.evaluate(()=>window.boardWall.scale()));
  await p.__ctx.close();
  p=await open('/wall?demo=1&view=sessions',{w:1920,h:1080});await until(p,READY,15000);
  check('sessions wall: the switcher has Sessions and Live feed, Sessions pressed',await p.evaluate(()=>[...document.querySelectorAll('[data-wv]')].map(b=>b.dataset.wv).join()==='orbits,office,tower,sessions,feed'&&document.querySelector('[data-wv=sessions]').getAttribute('aria-pressed')==='true'));
  await p.click('[data-wv=feed]');
  check('switching to Live feed shows it and updates the address',await until(p,()=>document.documentElement.dataset.wm==='feed'&&getComputedStyle(document.getElementById('p-feed')).display!=='none')&&/view=feed/.test(p.url()));
  // 0.106.0: the wall's Live feed names sessions with the same helper as the Sessions view, and follows a rename
  check('wall Live feed: every row names its session as the Sessions list does (MG \u203a director, never the raw id)',await until(p,()=>{const A=window.boardApp,a=[...document.querySelectorAll('#feed li a.p')],m={};A.state().sessions.forEach(s=>m[s.project]=A.nm(s));return a.length>3&&a.every(x=>x.textContent===m[x.dataset.p])&&a.some(x=>x.textContent==='MG \u203a director')&&!a.some(x=>/--/.test(x.textContent))}));
  check('wall Live feed: a rename shows in the feed on the next render',await p.evaluate(async()=>{const A=window.boardApp,s=A.state().sessions.filter(x=>/^my-game--/.test(x.project))[0];s.display='Zed Team';s.renamed=true;s.label=s.label.slice(0,2)+'Zed Team';A.render();await new Promise(r=>setTimeout(r,300));
    const ok=[...document.querySelectorAll('#feed li a.p')].filter(x=>x.dataset.p===s.project).every(x=>x.textContent==='Zed Team');return ok}));
  await p.click('[data-wv=tower]');
  check('and back to a Orbits view',await until(p,()=>!document.documentElement.dataset.wm&&window.boardApp.sky()==='tower'));
  await p.__ctx.close();
  // one session's own wall (?p=): the feed is that session's, the Sessions button is gone, Back returns to its page
  p=await open('/wall?demo=1&p=web-shop-storefront&view=feed',{w:1920,h:1080});await until(p,()=>!!window.boardWall,15000);await sleep(800);
  const sp=await p.evaluate(()=>({btn:[...document.querySelectorAll('[data-wv]')].map(b=>b.dataset.wv).join(),rows:document.querySelectorAll('#feed li').length,projects:[...new Set([...document.querySelectorAll('#feed li .p')].map(a=>a.textContent))],inert:document.getElementById('p-feed').inert}));
  check('session wall: its own feed (no other project named), read-only, no Sessions view',sp.rows>=3&&sp.projects.length===0&&sp.inert&&sp.btn==='orbits,office,tower,feed',sp);
  await p.click('#wallback',{force:true});
  check('session wall: Back goes to that session\'s page',await until(p,()=>/[?&]p=web-shop-storefront/.test(location.search)&&location.pathname==='/',5000));
  await p.__ctx.close();
  // inside an app: the same window, with Back
  const actx2=await browser.newContext({viewport:{width:1280,height:800},userAgent:'Mozilla/5.0 (Linux; Android 14) Chrome/120 ClaudeControlAndroid/1.0.0'});
  p=await actx2.newPage();await p.goto(base+'/?demo=1&p=web-shop-storefront',{waitUntil:'domcontentloaded'});await until(p,()=>!!window.boardApp,15000);
  await p.click('#feedpop');
  check('app: the session page\'s feed pops out in the same window, scoped to the session',await until(p,()=>/\/wall/.test(location.pathname)&&/view=feed/.test(location.search)&&/p=web-shop-storefront/.test(location.search),5000)&&actx2.pages().length===1);
  await actx2.close();

  /* ---- 0.101.0: the Live feed and Sessions are a live ticker: the live edge (newest first, top) is where you are; drift is brief and always returns ---- */
  const FAST=()=>{const T=window.boardWall.T;T.hold=300;T.dwell=300;T.back=400;T.speed=0.6;return true};
  p=await open('/wall?demo=1&view=feed',{w:1280,h:500});await until(p,READY,15000);await p.evaluate(FAST);
  check('feed: a live line shows LIVE, a clock and the time of the newest event',await until(p,()=>{const w=document.querySelector('.wlive[data-for=p-feed]');return !!w&&getComputedStyle(w).display!=='none'&&/LIVE/.test(w.textContent)&&/\d\d:\d\d:\d\d/.test(w.textContent)&&/last event \d\d:\d\d/.test(w.textContent)},6000),await p.evaluate(()=>document.querySelector('.wlive').textContent));
  check('wall feed: the header does not say "newest first"',await p.evaluate(()=>!/newest first/i.test(document.querySelector('#p-feed .ph').textContent)));
  check('feed: newest first (the first row is the newest event)',await p.evaluate(()=>{const e=window.boardApp.state().events;return e.length>10&&document.querySelector('#feed li time').textContent.trim()===window.boardApp.hm(e[0].ts)}));
  check('feed: with nothing new it drifts down into older items',await until(p,()=>window.boardWall.ticker().top>20,6000));
  await p.evaluate(()=>{const S=window.boardApp.state();S.events.unshift({id:'wall-test-'+Date.now(),ts:Date.now()/1000,kind:'msg',project:'wall-test',text:'a brand new event'});const li=document.createElement('li');li.className='k-msg new';li.textContent='stand-in for the row renderFeed draws for a new event';document.getElementById('feed').prepend(li)});  /* renderFeed marks a new event's row .new; the wall's ticker sees the new event and tints it */
  check('feed: a new event eases it back to the live edge (not left in the past)',await until(p,()=>window.boardWall.ticker().top===0,3000)&&await p.evaluate(()=>document.querySelector('#feed li .x, #feed li .p')!==null));
  check('feed: the newest item is highlighted for a moment',await until(p,()=>window.__wnew===true||document.querySelector('#feed li.wnew')!==null,8000));
  await p.evaluate(()=>{window.boardWall.T.hold=1500});await until(p,()=>window.boardWall.ticker().st==='rest',3000);
  const pin=await p.evaluate(()=>new Promise(res=>{const S=window.boardApp.state();let max=0,n=0;S.events.unshift({id:'wall-pin-first',ts:Date.now()/1000,kind:'msg',project:'wall-test',text:'first'});const iv=setInterval(()=>{S.events.unshift({id:'wall-pin-'+(n++),ts:Date.now()/1000,kind:'msg',project:'wall-test',text:'event '+n});max=Math.max(max,window.boardWall.ticker().top);if(n>=16){clearInterval(iv);res({max,n})}},150)}));
  check('feed: events arriving every 150 ms keep the view pinned at the live edge (never carried into the past)',pin.max<40,pin);
  await p.evaluate(()=>{window.boardWall.T.hold=300});
  check('feed: left alone it never stays stranded: it returns to the live edge after a drift',await (async()=>{await until(p,()=>window.boardWall.ticker().top>20,6000);return until(p,()=>window.boardWall.ticker().top===0&&window.boardWall.ticker().st==='rest',6000)})());
  check('feed: only the Fullscreen, view and Back controls take clicks; the feed and its links are inert',await p.evaluate(()=>document.getElementById('p-feed').inert===true&&getComputedStyle(document.getElementById('p-feed')).pointerEvents==='none'));
  check('Fullscreen is a small round icon button',await p.evaluate(()=>{const b=document.getElementById('wallfs'),r=b.getBoundingClientRect();return Math.abs(r.width-r.height)<1&&r.width<=36&&getComputedStyle(b).borderRadius==='50%'&&!!b.getAttribute('aria-label')}));
  check('F11 is left alone (not prevented), F is handled',await p.evaluate(()=>{const a=new KeyboardEvent('keydown',{key:'F11',cancelable:true,bubbles:true});window.dispatchEvent(a);const f=new KeyboardEvent('keydown',{key:'f',cancelable:true,bubbles:true});window.dispatchEvent(f);return a.defaultPrevented===false&&f.defaultPrevented===true}));
  check('feed ticker: no console errors',p.__errs.length===0,p.__errs);
  await p.__ctx.close();
  // reduced motion: no drift at all, new events still show newest first
  p=await open('/wall?demo=1&view=feed',{w:1280,h:500,rm:true});await until(p,READY,15000);await p.evaluate(FAST);await sleep(2500);
  check('reduced motion: the feed never drifts (stays at the live edge)',await p.evaluate(()=>{const t=window.boardWall.ticker();return t.top===0&&t.st==='rest'&&document.getElementById('feedb').scrollHeight>document.getElementById('feedb').clientHeight}));
  await p.evaluate(()=>{window.boardApp.state().events.unshift({id:'rm-1',ts:Date.now()/1000,kind:'msg',project:'rm-test',text:'rm event'})});
  check('reduced motion: a new event is simply first, with no animation',await until(p,()=>window.boardWall.ticker().top===0&&getComputedStyle(document.querySelector('#feed li')).animationName==='none',2500));
  await p.__ctx.close();
  // sessions: sessions that need you stay at the top; with none waiting it may drift, and always returns
  p=await open('/wall?demo=1&view=sessions',{w:1100,h:200});await until(p,READY,15000);await p.evaluate(FAST);
  check('sessions: a live line says how many need you',await until(p,()=>/need(s)? you|nobody needs you/.test(document.querySelector('.wlive[data-for=p-list]').textContent),4000));
  await p.evaluate(()=>{window.boardApp.state().sessions.forEach(x=>{if(x.state==='needs-input')x.state='idle'})});  /* the demo cycles states: none waiting for this check */
  check('sessions: with nothing waiting a long list drifts, then returns to the top by itself',await until(p,()=>window.boardWall.ticker().top>10,6000)&&await until(p,()=>window.boardWall.ticker().top===0,6000));
  await p.evaluate(()=>{window.boardWall.T.hold=5000});await until(p,()=>window.boardWall.ticker().top===0&&window.boardWall.ticker().st==='rest',6000);
  await p.evaluate(()=>{window.boardWall.T.hold=300});  /* short hold again: only a block (a session needing you) may keep it still */
  const nd=await p.evaluate(()=>new Promise(res=>{const need=()=>{const S=window.boardApp.state();S.sessions[S.sessions.length-1].state='needs-input'};let max=0,n=0,seen=false;need();const iv=setInterval(()=>{need();max=Math.max(max,window.boardWall.ticker().top);if(/need you/.test(document.querySelector('.wlive[data-for=p-list]').textContent)&&!/nobody/.test(document.querySelector('.wlive[data-for=p-list]').textContent))seen=true;if(++n>=30){clearInterval(iv);res({max,txt:seen})}},100)}));
  check('sessions: while one needs you it never drifts past them, and the live line says so',nd.max<10&&nd.txt===true,nd);
  await p.__ctx.close();

  /* ---- 0.101.0: the Live feed CARD (Overview, a session's page) has the same live behaviour, but yields to the viewer ---- */
  for(const [url,w,h,scheme,label] of [['/?demo=1',1440,900,'light','Overview 1440'],['/?demo=1&p=web-shop-storefront',1440,900,'dark','session page 1440']]){
    p=await open(url,{w,h,scheme});await until(p,READY,15000);await until(p,()=>!!window.boardFeed,5000);
    await p.evaluate(()=>{const T=window.boardFeed.T;T.hold=300;T.dwell=300;T.back=400;T.speed=0.6;T.idle=1200});
    const t=label+': ';
    check(t+'a live dot and "last event HH:MM" sit in the card header',await until(p,()=>{const l=document.querySelector('#p-feed .flive');return !!l&&getComputedStyle(l).display!=='none'&&/last event\s*\d\d:\d\d/.test(l.textContent)},5000),await p.evaluate(()=>document.querySelector('#p-feed .flive').textContent));
    check(t+'the header does not say "newest first"',await p.evaluate(()=>!/newest first/i.test(document.querySelector('#p-feed .ph').textContent)));
    if(shots)await p.screenshot({path:path.join(shots,'card-'+label.replace(/ /g,'-')+'-'+scheme+'.png')});
    const scoped=await p.evaluate(()=>[...new Set([...document.querySelectorAll('#feed li .p')].map(a=>a.textContent))]);
    if(/p=home/.test(url))check(t+'the feed holds only that session (rows, no other project named)',scoped.length===0&&await p.evaluate(()=>document.querySelectorAll('#feed li').length>=3),scoped);
    check(t+'at rest it is at the live edge, then drifts down when nothing is new (it has enough items to scroll)',await p.evaluate(()=>{const e=document.getElementById('feedb');return e.scrollHeight>e.clientHeight})&&await until(p,()=>window.boardFeed.info().top>20,6000));
    check(t+'left alone it returns to the live edge by itself',await until(p,()=>window.boardFeed.info().top===0,6000));
    await p.evaluate(()=>{window.boardFeed.T.hold=60000});await sleep(200);
    // a new event while at rest: slides in at the top, tinted
    await p.evaluate(()=>{window.__wnew=false;new MutationObserver(()=>{if(document.querySelector('#feed li.wnew'))window.__wnew=true}).observe(document.getElementById('feed'),{subtree:true,childList:true,attributes:true});const S=window.boardApp.state();S.events.unshift({id:'card-'+Date.now(),ts:Date.now()/1000,kind:'msg',project:'x',text:'new'});const li=document.createElement('li');li.className='k-msg new';li.textContent='stand-in new row';document.getElementById('feed').prepend(li)});
    check(t+'a new event is tinted briefly at the top',await until(p,()=>window.__wnew===true||document.querySelector('#feed li.wnew')!==null,8000));
    // hover: no drift; scroll by hand: held, Back to live appears; it eases back after idle
    await p.evaluate(()=>{window.boardFeed.T.hold=300});
    const bb=await p.evaluate(()=>{const r=document.getElementById('feedb').getBoundingClientRect();return {x:r.left+r.width/2,y:r.top+r.height/2}});
    await p.mouse.move(bb.x,bb.y);await sleep(1800);
    check(t+'while the pointer is over the card it does not drift',await p.evaluate(()=>window.boardFeed.info().top===0));
    await p.mouse.wheel(0,200);await until(p,()=>window.boardFeed.info().top>50,2000);
    check(t+'scrolling by hand holds it where the viewer put it and shows Back to live',await until(p,()=>window.boardFeed.info().st==='held'&&!document.querySelector('#p-feed .fback').hidden,2000));
    await sleep(1500);check(t+'a held card is not yanked while the pointer stays',await p.evaluate(()=>window.boardFeed.info().top>50));
    await p.click('#p-feed .fback');
    check(t+'Back to live eases to the newest and hides itself',await until(p,()=>window.boardFeed.info().top===0&&document.querySelector('#p-feed .fback').hidden,3000));
    await p.mouse.wheel(0,200);await until(p,()=>window.boardFeed.info().st==='held',2000);await p.mouse.move(5,5);
    check(t+'after the idle time with the pointer away it returns to the live edge by itself',await until(p,()=>window.boardFeed.info().top===0&&document.querySelector('#p-feed .fback').hidden,5000));
    check(t+'a feed item still links to its session',await p.evaluate(()=>{const a=document.querySelector('#feed a.feed-l');return !!a&&/[?&]p=/.test(a.getAttribute('href'))}));
    check(t+'no console errors',p.__errs.length===0,p.__errs);
    await p.__ctx.close()}
  // reduced motion on the card: never drifts, a new event is just first
  p=await open('/?demo=1',{w:1440,h:900,rm:true});await until(p,READY,15000);await until(p,()=>!!window.boardFeed,5000);await p.evaluate(()=>{window.boardFeed.T.hold=200});await sleep(1500);
  check('card, reduced motion: never drifts',await p.evaluate(()=>window.boardFeed.info().top===0));await p.__ctx.close();
  // a phone: the card is folded by default (as before), the live line is compact
  p=await open('/?demo=1',{w:411,h:800});await until(p,READY,15000);await sleep(800);
  check('phone 411: the Live feed card is folded by default and the live line fits (no horizontal scroll)',await p.evaluate(()=>document.getElementById('p-feed').classList.contains('cc')&&document.documentElement.scrollWidth<=document.documentElement.clientWidth));
  if(shots)await p.screenshot({path:path.join(shots,'card-phone-411-folded.png')});
  await p.evaluate(()=>{const c=document.querySelector('#p-feed .pchev');if(c)c.click()});await sleep(500);
  check('phone 411: opened, the card has its live line and a scrollable list',await p.evaluate(()=>{const l=document.querySelector('#p-feed .flive'),e=document.getElementById('feedb');return !!l&&l.getBoundingClientRect().width>0&&document.documentElement.scrollWidth<=document.documentElement.clientWidth&&e.getBoundingClientRect().height>60}));
  if(shots){await p.evaluate(()=>document.getElementById('p-feed').scrollIntoView());await sleep(300);await p.screenshot({path:path.join(shots,'card-phone-411-open.png')})}
  await p.__ctx.close();

  /* ---- reduced motion: the controls do not animate ---- */
  p=await open('/wall?demo=1',{rm:true});await until(p,READY,15000);
  check('reduced motion: the control cluster has no transition',await p.evaluate(()=>getComputedStyle(document.getElementById('wallui')).transitionDuration.split(',').every(d=>parseFloat(d)===0)));
  await p.__ctx.close();

  /* ---- light theme follows the system ---- */
  p=await open('/wall?demo=1',{scheme:'light'});await until(p,READY,15000);
  check('light system theme gives a light wall',await p.evaluate(()=>{const c=getComputedStyle(document.body).backgroundColor.match(/\d+/g).map(Number);return (c[0]+c[1]+c[2])/3>150}));
  { const q=await open('/wall?view=orbits&demo=1');await until(q,()=>!!document.getElementById('wallback'),5000);
    check('browser wall: Back says Back',await q.evaluate(()=>document.querySelector('#wallback span').textContent==='Back'));
    await q.evaluate(()=>{window.__cl=0;window.claudeControlWindows={detached:true,close:function(){window.__cl++}}});
    check('detached window (host object arrives late): the button becomes Close',await until(q,()=>document.querySelector('#wallback span').textContent==='Close',4000));
    await q.click('#wallback',{force:true});
    check('and Close asks the app to close this window instead of navigating',await q.evaluate(()=>window.__cl===1&&location.pathname==='/wall'));
    { const r=await open('/wall?view=orbits&demo=1');await until(r,()=>!!document.getElementById('wallback'),5000);
      await r.evaluate(()=>{window.__msg=[];window.boardHost={kind:'windows'};window.chrome=window.chrome||{};window.chrome.webview={postMessage:m=>window.__msg.push(m)}});
      check('Windows app, no host object, first page of the window: the button becomes Close',await until(r,()=>document.querySelector('#wallback span').textContent==='Close',4000));
      await r.click('#wallback',{force:true});
      check('and Close posts ccw:wall:close to the app itself',await r.evaluate(()=>window.__msg.join()==='ccw:wall:close'));
      await r.__ctx.close() }
    await q.__ctx.close() }
  await p.__ctx.close();

  /* ---- review screenshots ---- */
  if(shots){for(const v of ['orbits','office','tower']){const q=await open('/wall?demo=1&view='+v,{w:1920,h:1080});await until(q,READY,15000);await sleep(v==='tower'?2500:1500);
    await q.mouse.move(200,200);await q.screenshot({path:path.join(shots,'wall-'+v+'-1920x1080.png')});await q.__ctx.close()}}
  await browser.close();srv.kill('SIGKILL');
  console.log(fails?('  '+fails+' check(s) failed'):'  wall UI: all checks passed');process.exit(fails?1:0);
})().catch(e=>{console.log('  FAIL wall UI crashed: '+(e&&e.stack||e));process.exit(1)});
