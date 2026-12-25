#!/usr/bin/env node
// Browser test (0.99.0): settings saved with the profile, and the owner's name used for "You".
// Throwaway board (fake HOME, own auth state, demo data). Two browser contexts are two devices (separate localStorage).
// Proves: (1) the page is seeded with the owner's name before its own scripts (boardMe), the header picture's title and the
// Orbits use it; a profile name replaces the sign-in first name; (2) a change on device A (theme, a folded panel) is pushed
// within the debounce and device B, opened afterwards, starts with the same values already applied (data-theme, folded panel);
// (3) last write wins: B changes the theme, A picks it up on its next sync; (4) localStorage stays the offline cache: with the settings
// routes blocked the page works, changes stay in localStorage and no script error occurs; (5) keys outside the allow-list
// (a device-local dismissal) never reach the server.
// Needs remote-browser's playwright (RB=); prints SKIP and exits 0 without it.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP settings UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP settings UI: no cached Chromium');process.exit(0)}
const BOARD=process.env.BOARD||path.join(__dirname,'../server/bin/board');
let fails=0;const check=(n,c,x)=>{console.log((c?'  PASS ':'  FAIL ')+n+(x&&!c?'  ('+(typeof x==='string'?x:JSON.stringify(x))+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||8000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(100)}return false}
const tmp=process.env.TMPDIR||'/tmp';
const home=fs.mkdtempSync(path.join(tmp,'board-setui-'));
let srv=null,browser=null;
function cleanup(){try{if(srv&&srv.exitCode===null)srv.kill('SIGKILL')}catch(e){}try{fs.rmSync(home,{recursive:true,force:true})}catch(e){}}
process.on('exit',cleanup);for(const sg of ['SIGINT','SIGTERM','SIGHUP'])process.on(sg,()=>{cleanup();process.exit(130)});
const H={'Tailscale-User-Login':'nell.smith@example.com'};

(async()=>{
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const authDir=path.join(home,'auth'),cfgDir=path.join(home,'cfg');
  fs.mkdirSync(cfgDir,{recursive:true});fs.writeFileSync(path.join(cfgDir,'local.token'),'t'.repeat(10)+'0123456789abcdefghijklmnopqrstuvwxyz',{mode:0o600});
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  srv=cp.spawn(BOARD,['--serve','127.0.0.1:'+port],{env:Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'nell.smith@example.com',BOARD_NO_PUSH:'1',BOARD_USAGE_SAMPLER:'0',BOARD_AUTH_DIR:authDir,BOARD_CONFIG_DIR:cfgDir,BOARD_TTYD:'127.0.0.1:1',BOARD_NAMES_FILE:path.join(home,'names.json'),CLAUDE_ACTIVITY_DIR:path.join(home,'act')}),stdio:'ignore'});
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<100;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  async function device(opts){const ctx=await browser.newContext(Object.assign({extraHTTPHeaders:H,viewport:{width:1440,height:900}},opts||{}));
    await ctx.route(/\/events(\?|$)/,r=>r.abort());await ctx.route('**/term/**',r=>r.abort());
    const page=await ctx.newPage();const errs=[];page.on('pageerror',e=>errs.push(e.message));return {ctx,page,errs}}
  const server=async()=>(await (await fetch(base+'/api/auth/settings',{headers:H})).json());
  const OVL='/?demo=1';

  // ---- 1. the name
  const A=await device();await A.page.goto(base+OVL,{waitUntil:'domcontentloaded'});
  await until(A.page,()=>window.boardMe&&window.boardApp&&window.boardApp.state().sessions.length>0);
  const me=await A.page.evaluate(()=>window.boardMe());
  check('boardMe: the sign-in first name is the default name',me.name==='Nell'&&me.login==='nell.smith@example.com'&&!me.set,me);
  check('the header picture is titled with it',await A.page.evaluate(()=>{const e=document.getElementById('me');return e&&e.title==='Nell'||(e&&e.getAttribute('aria-label')==='Nell')})||await until(A.page,()=>{const e=document.getElementById('me');return e&&e.title==='Nell'},0,4000));
  await A.page.evaluate(()=>{window.boardApp.legend()});
  check('the "Key" legend names the owner, not "You"',await A.page.evaluate(()=>/Nell and your devices/.test(document.querySelector('#legend .lgb').textContent)&&!/>You</.test(document.querySelector('#legend .lgb').innerHTML)));
  await A.page.keyboard.press('Escape');

  // ---- 2. a change on device A reaches the server, then device B
  await A.page.evaluate(()=>{localStorage.setItem('board-theme','dark');localStorage.setItem('board-pwa-seen','1')});
  await A.page.evaluate(()=>{const b=document.querySelector('#p-feed .pchev');if(b)b.click()});
  await sleep(2600);
  let doc=await server();
  check('theme reached the server within the debounce',doc.keys['board-theme']&&doc.keys['board-theme'].v==='dark',doc);
  check('a folded panel (board-cc-*) reached the server',Object.keys(doc.keys).some(k=>/^board-cc-ov-/.test(k)),Object.keys(doc.keys));
  check('a device-local key (board-pwa-seen) did NOT',!('board-pwa-seen' in doc.keys),Object.keys(doc.keys));
  const B=await device();
  await B.page.addInitScript(()=>{window.__at0=[document.readyState]});
  await B.page.goto(base+OVL,{waitUntil:'domcontentloaded'});
  check('device B: localStorage already holds the theme and the fold at first script',await B.page.evaluate(()=>localStorage.getItem('board-theme')==='dark'&&Object.keys(localStorage).some(k=>/^board-cc-ov-/.test(k))));
  await until(B.page,()=>window.boardApp&&window.boardApp.state().sessions.length>0);
  check('device B: the theme is applied',await B.page.evaluate(()=>document.documentElement.dataset.theme==='dark'));
  check('device B: the panel is folded',await until(B.page,()=>{const p=document.querySelector('#p-feed');return p&&p.classList.contains('cc')},0,4000));
  check('device B does not get the device-local key',await B.page.evaluate(()=>localStorage.getItem('board-pwa-seen')===null));

  // ---- 3. last write wins
  await sleep(1200);
  await B.page.evaluate(()=>localStorage.setItem('board-theme','light'));
  await sleep(2600);
  doc=await server();
  check('B\'s newer theme replaced A\'s on the server',doc.keys['board-theme'].v==='light',doc);
  await A.page.evaluate(()=>window.boardSettings.sync());
  check('A picks it up on its next sync and applies it',await until(A.page,()=>localStorage.getItem('board-theme')==='light'&&document.documentElement.dataset.theme==='light',0,5000));

  // ---- 4. offline: the settings routes blocked, the page still works from localStorage
  const C=await device();
  await C.ctx.route(/\/api\/auth\/settings/,r=>r.abort());
  await C.page.goto(base+OVL,{waitUntil:'domcontentloaded'});
  await until(C.page,()=>window.boardApp&&window.boardApp.state().sessions.length>0);
  await C.page.evaluate(()=>localStorage.setItem('board-theme','dark'));
  await sleep(2200);
  check('offline: the choice stays in localStorage and the page has no script error',await C.page.evaluate(()=>localStorage.getItem('board-theme')==='dark')&&C.errs.length===0,C.errs);
  check('offline: the change is remembered as unsent',await C.page.evaluate(()=>window.boardSettings.dirty().indexOf('board-theme')>=0));
  doc=await server();
  check('offline: the server still has the older value',doc.keys['board-theme'].v==='light',doc);

  // ---- 5. a profile name replaces the default
  const tok=fs.readFileSync(path.join(cfgDir,'local.token'),'utf8').trim();
  const pr=await fetch(base+'/api/auth/profile',{method:'POST',headers:Object.assign({'Content-Type':'application/json','X-Board':'1','X-Board-Local':tok},H),body:JSON.stringify({name:'Alex',colour:'#336699'})});
  check('profile saved with the local token',pr.status===200,pr.status);
  await A.page.reload({waitUntil:'domcontentloaded'});await until(A.page,()=>window.boardMe&&window.boardApp.state().sessions.length>0);
  const me2=await A.page.evaluate(()=>({m:window.boardMe(),v:getComputedStyle(document.documentElement).getPropertyValue('--me').trim(),t:document.getElementById('me').title}));
  check('the profile name and colour replace the default',me2.m.name==='Alex'&&me2.m.colour==='#336699'&&me2.v==='#336699'&&me2.t==='Alex',me2);
  check('no script errors on any device',A.errs.length===0&&B.errs.length===0&&C.errs.length===0,[A.errs,B.errs,C.errs]);
  await browser.close();
  console.log(fails?fails+' FAILED':'OK');process.exit(fails?1:0)
})().catch(e=>{console.log('  FAIL settings UI crashed: '+(e&&e.stack||e));try{browser&&browser.close()}catch(x){}process.exit(1)});
