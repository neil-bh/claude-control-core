#!/usr/bin/env node
// Browser test for the One Development intro and signature (0.64.1; server/bin/board_intro.py, board_menu.py) on a throwaway board.
// Proves: the owner's cold load plays the clip once (video muted, playsinline, no loop, no controls, aria-hidden), the splash is gone in
// under 3 s and never blocks; a second view in the same browser session and a reload show nothing; under reduced motion, Save-Data
// and for a visitor only the still is shown and no clip is ever created; a tap skips; the signature (badge img alt "One Development" +
// the name as text) is in About and the menu footer; the assets are served (Range works for the clip). Needs remote-browser's
// playwright (RB=); prints SKIP and exits 0 without it.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP intro UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP intro UI: no cached Chromium');process.exit(0)}
const BOARD=path.join(__dirname,'../server/bin/board');
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
process.on('unhandledRejection',e=>{console.log('  FAIL unhandled: '+String(e&&e.stack||e).split('\n')[0]);process.exit(1)});
(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','intro-ui-'));fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const srv=cp.spawn(BOARD,['--serve','127.0.0.1:'+port],{env:Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',CLAUDE_ACTIVITY_DIR:path.join(home,'act'),BOARD_CONTROL_AUDIT:path.join(home,'audit.log'),TMUX_TMPDIR:path.join(home,'tmux')}),stdio:'ignore'});
  process.on('exit',()=>{try{srv.kill('SIGKILL')}catch(e){}});
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<60;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  const browser=await chromium.launch({executablePath:findChromium(),args:['--no-sandbox','--autoplay-policy=no-user-gesture-required']});
  const errs=[];
  // records every video the page plays
  const REC=()=>{window.__vids=[];var P=HTMLMediaElement.prototype.play;HTMLMediaElement.prototype.play=function(){window.__vids.push({muted:this.muted,pi:this.hasAttribute('playsinline'),loop:this.loop,controls:this.controls,aria:this.getAttribute('aria-hidden'),src:this.getAttribute('src')});return P.apply(this,arguments)}};
  async function ctxOf(o){const c=await browser.newContext(Object.assign({viewport:{width:390,height:760},extraHTTPHeaders:o.owner===false?{}:{'Tailscale-User-Login':'owner@test'}},o.ctx||{}));
    await c.addInitScript(REC);if(o.init)await c.addInitScript(o.init);return c}
  const gone=async(p,ms)=>{const t=Date.now();while(Date.now()-t<ms){if(!(await p.evaluate(()=>!!document.getElementById('ccintro'))))return Date.now()-t;await sleep(60)}return -1};
  const vids=p=>p.evaluate(()=>window.__vids);
  // 1. the owner's cold load (the real rules: ?intro=cold in a driven browser)
  let c=await ctxOf({}),p=await c.newPage();p.on('pageerror',e=>errs.push(String(e)));
  await p.goto(base+'/?demo=1&intro=cold',{waitUntil:'commit'});
  await p.waitForSelector('#ccintro',{timeout:3000});
  check('owner cold load: the splash shows the still first (img alt One Development)',await p.evaluate(()=>{var i=document.querySelector('#ccintro img');return !!i&&i.alt==='One Development'}));
  await sleep(500);
  let v=await vids(p);
  check('owner cold load: one clip, muted, playsinline, no loop, no controls, aria-hidden',v.length===1&&v[0].muted&&v[0].pi&&!v[0].loop&&!v[0].controls&&v[0].aria==='true'&&/one-development-intro\.mp4$/.test(v[0].src),JSON.stringify(v));
  check('owner cold load: the video is out of the accessibility tree (aria-hidden, not focusable)',await p.evaluate(()=>{var x=document.querySelector('#ccintro video');return !x||(x.getAttribute('aria-hidden')==='true'&&!x.controls&&x.tabIndex===-1)}));
  const took=await gone(p,4000);
  check('owner cold load: the splash ends by itself within 3 s (never blocks longer)',took>=0&&took<2600,took);
  check('owner cold load: the app is there behind it',await p.evaluate(()=>!!document.getElementById('menubtn')));
  // 2. same tab, second view, then reload: nothing
  await p.goto(base+'/?demo=1&intro=cold',{waitUntil:'domcontentloaded'});await sleep(300);
  check('second view in the same browser session: no splash',!(await p.evaluate(()=>!!document.getElementById('ccintro'))));
  await p.reload({waitUntil:'domcontentloaded'});await sleep(300);
  check('a reload: no splash, no clip',!(await p.evaluate(()=>!!document.getElementById('ccintro')))&&(await vids(p)).length===0);
  // 3. a driven browser with no ?intro skips it (so the other suites are never held up)
  const q=await c.newPage();await q.goto(base+'/?demo=1',{waitUntil:'domcontentloaded'});await sleep(200);
  check('a driven browser without ?intro: no splash',!(await q.evaluate(()=>!!document.getElementById('ccintro'))));await q.close();await c.close();
  // 4. skip by tap
  c=await ctxOf({});p=await c.newPage();await p.goto(base+'/?demo=1&intro=1',{waitUntil:'commit'});await p.waitForSelector('#ccintro');await sleep(250);
  await p.mouse.click(195,380);const sk=await gone(p,1500);
  check('a tap skips the intro (gone within a second)',sk>=0&&sk<1000,sk);await c.close();
  // 5. reduced motion: the still only, no clip is ever created
  c=await ctxOf({ctx:{reducedMotion:'reduce'}});p=await c.newPage();await p.goto(base+'/?demo=1&intro=1',{waitUntil:'commit'});await p.waitForSelector('#ccintro');await sleep(400);
  check('reduced motion: the still shows, no clip',(await p.evaluate(()=>!!document.querySelector('#ccintro img')&&!document.querySelector('#ccintro video')))&&(await vids(p)).length===0);
  const rg=await gone(p,2000);check('reduced motion: gone within 1.2 s',rg>=0&&rg<1300,rg);await c.close();
  // 6. Save-Data and a slow connection
  for(const [n,ini] of [['Save-Data',()=>Object.defineProperty(navigator,'connection',{value:{saveData:true,effectiveType:'4g'}})],['a 2g connection',()=>Object.defineProperty(navigator,'connection',{value:{saveData:false,effectiveType:'2g'}})]]){
    c=await ctxOf({init:ini});p=await c.newPage();await p.goto(base+'/?demo=1&intro=1',{waitUntil:'commit'});await p.waitForSelector('#ccintro');await sleep(400);
    check(n+': still only, no clip',(await p.evaluate(()=>!document.querySelector('#ccintro video')))&&(await vids(p)).length===0);await c.close()}
  // 7. a visitor (no owner login) never gets the clip: the still, then gone
  c=await ctxOf({owner:false});p=await c.newPage();await p.goto(base+'/?demo=1&intro=1',{waitUntil:'commit'});await p.waitForSelector('#ccintro');await sleep(400);
  check('visitor: the still shows, no clip is created',(await p.evaluate(()=>!!document.querySelector('#ccintro img')&&!document.querySelector('#ccintro video')&&document.getElementById('ccintro').dataset.owner==='0'))&&(await vids(p)).length===0);
  check('visitor: the splash is gone within 2 s',(await gone(p,2500))>=0);
  await c.close();
  // 7b. inside the Android or Windows app (their own loading screen is there): no web intro at all, even when forced
  c=await ctxOf({ctx:{userAgent:'Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/130 Mobile Safari/537.36 ClaudeControlAndroid/1.3.3'}});p=await c.newPage();await p.goto(base+'/?demo=1&intro=1',{waitUntil:'domcontentloaded'});await sleep(300);
  check('inside the Android app: no web intro (not even forced)',!(await p.evaluate(()=>!!document.getElementById('ccintro')))&&(await vids(p)).length===0);await c.close();
  // 8. the signature: the menu footer and About (owner; a visitor's menu has them too)
  c=await ctxOf({});p=await c.newPage();await p.goto(base+'/?demo=1',{waitUntil:'domcontentloaded'});await sleep(800);
  await p.click('#menubtn');await sleep(500);
  check('menu footer: the badge (alt One Development) and the name as text, no link',await p.evaluate(()=>{var f=document.querySelector('#menud .mnft .odsig');return !!f&&f.querySelector('img').alt==='One Development'&&/One Development/.test(f.querySelector('.odt').textContent)&&!f.closest('a')&&!f.querySelector('a')}));
  await p.click('[data-mg="about"]');await sleep(700);
  check('About: the signature with the badge and the name as text',await p.evaluate(()=>{var f=document.querySelector('#menud .mnsb .odsig');return !!f&&f.querySelector('img').alt==='One Development'&&/One Development/.test(f.querySelector('.odt').textContent)&&f.querySelector('img').naturalWidth>0}));
  check('About: the badge sits on a dark disc (reads on a light surface too)',await p.evaluate(()=>{var b=document.querySelector('#menud .mnsb .odb'),s=getComputedStyle(b);return s.borderRadius.indexOf('50%')>=0&&/rgb\(7, 7, 7\)/.test(s.backgroundColor)}));
  await c.close();
  // 9. assets served, with Range
  const r=await fetch(base+'/pwa/one-development-intro.mp4',{headers:{Range:'bytes=0-99'}});
  check('the clip is served with Range (206, 100 bytes, video/mp4)',r.status===206&&r.headers.get('content-type')==='video/mp4'&&(await r.arrayBuffer()).byteLength===100);
  const r2=await fetch(base+'/pwa/one-development-64.webp');check('the badge WebP is served',r2.status===200&&r2.headers.get('content-type')==='image/webp');
  const r3=await fetch(base+'/pwa/one-development-64.png');check('the badge PNG fallback is served',r3.status===200&&r3.headers.get('content-type')==='image/png');
  check('no page errors',errs.length===0,errs.join(' | ').slice(0,200));
  await browser.close();try{srv.kill('SIGKILL')}catch(e){}
  console.log(fails?'FAIL: '+fails:'OK');process.exit(fails?1:0);
})();
