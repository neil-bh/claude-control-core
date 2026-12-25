#!/usr/bin/env node
// Browser test for the 0.88.0 web fixes (throwaway board, demo data, no real tmux/projects):
// (1) phone session rows wrap instead of ending in an ellipsis; wide rows unchanged
// (2) /wall toolbar wraps, stays inside a 411 px screen and clear of the top
// (3) a refused terminal connection shows "Can't connect to the terminal" + Retry (and Retry reloads it)
// (4) <main> + skip link, seg controls >= 24 px (44 px on touch), AA contrast for amber / green / version text, pinch zoom allowed.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP a11y UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP a11y UI: no cached Chromium');process.exit(0)}
const BOARD=process.env.BOARD||path.join(__dirname,'../server/bin/board');
let fails=0;const check=(n,c,x)=>{console.log((c?'  PASS ':'  FAIL ')+n+(x&&!c?'  ('+x+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||6000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(100)}return false}
const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','board-a11y-'));
let srv=null,browser=null;
function cleanup(){try{if(srv&&srv.exitCode===null)srv.kill('SIGKILL')}catch(e){}try{fs.rmSync(home,{recursive:true,force:true})}catch(e){}}
process.on('exit',cleanup);for(const sg of ['SIGINT','SIGTERM','SIGHUP'])process.on(sg,()=>{cleanup();process.exit(130)});
const lum=h=>{const c=[1,3,5].map(i=>parseInt(h.slice(i,i+2),16)/255).map(x=>x<=.03928?x/12.92:Math.pow((x+.055)/1.055,2.4));return .2126*c[0]+.7152*c[1]+.0722*c[2]};
const cr=(a,b)=>{let x=lum(a),y=lum(b);if(x<y)[x,y]=[y,x];return (x+.05)/(y+.05)};

(async()=>{
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});fs.mkdirSync(path.join(home,'tmux'),{recursive:true});
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  srv=cp.spawn(BOARD,['--serve','127.0.0.1:'+port],{env:Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',BOARD_USAGE_SAMPLER:'0',TMUX_TMPDIR:path.join(home,'tmux'),BOARD_CONFIG_DIR:path.join(home,'c'),BOARD_AUTH_DIR:path.join(home,'a'),CLAUDE_ACTIVITY_DIR:path.join(home,'act'),BOARD_CONTROL_AUDIT:path.join(home,'audit.log')}),stdio:'ignore'});
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<100;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  async function open(url,o){o=o||{};
    const ctx=await browser.newContext({extraHTTPHeaders:{'Tailscale-User-Login':'owner@test'},viewport:{width:o.w||1440,height:o.h||900},hasTouch:!!o.touch,isMobile:false,colorScheme:o.scheme||'light'});
    if(o.term403){await ctx.route('**/term/**',r=>r.fulfill({status:403,contentType:'text/html',body:'<html><body>Forbidden</body></html>'}));
      await ctx.route('**/api/control/ensure',r=>r.fulfill({status:200,contentType:'application/json',body:'{"ok":true,"action":"alive"}'}))}
    await ctx.route(/\/events(\?|$)/,r=>r.abort());
    const page=await ctx.newPage();await page.goto(base+url);page.__ctx=ctx;return page}
  try{
    // ---- (1) session rows ----
    for(const w of [293,320,360,411]){
      const p=await open('/?demo=1',{w,h:900,touch:true});
      await until(p,()=>document.querySelectorAll('.srow').length>=3,null,15000);
      const r=await p.evaluate(()=>[...document.querySelectorAll('.srow .n,.srow .t')].map(e=>{const c=getComputedStyle(e);return {nw:c.whiteSpace,to:c.textOverflow,clip:e.scrollWidth>e.clientWidth+1}}));
      check('phone rows '+w+'px: names and status lines wrap, none truncated',r.length>0&&r.every(x=>x.nw==='normal'&&!x.clip),JSON.stringify(r.filter(x=>x.nw!=='normal'||x.clip)).slice(0,200));
      await p.__ctx.close()}
    {const p=await open('/?demo=1',{w:1440,h:900});await until(p,()=>document.querySelectorAll('.srow').length>=3,null,15000);
      check('wide layout keeps single-line ellipsis rows',await p.evaluate(()=>getComputedStyle(document.querySelector('.srow .n')).whiteSpace==='nowrap'));
      const d=await p.evaluate(()=>{const row=[...document.querySelectorAll('#listb .srow')];return row.map(e=>{const w=e.querySelector('.sl2'),st=e.querySelector('.st');if(!w||!st)return {none:true};
        const a=w.getBoundingClientRect(),b=st.getBoundingClientRect(),r=e.getBoundingClientRect();return {below:a.top>=b.bottom-1,wide:a.width/r.width}})});
      check('desktop narrow list: the tool or wait text has its own line under the state, across most of the row',d.length>0&&d.every(x=>x.below&&x.wide>0.65),JSON.stringify(d).slice(0,200));
      const k=await p.evaluate(()=>[...document.querySelectorAll('.kpis .tile .s')].filter(e=>e.offsetParent).map(e=>({cut:e.scrollWidth>e.clientWidth+1||e.scrollHeight>e.clientHeight+2,tip:e.parentElement.title===e.textContent})));
      check('desktop KPI subtitles wrap instead of ending in an ellipsis, and each tile has it as a tooltip',k.length===5&&k.every(x=>!x.cut)&&k.filter(x=>x.tip).length===5,JSON.stringify(k));await p.__ctx.close()}
    // ---- (2) /wall ----
    for(const [w,h] of [[411,800],[360,700],[1440,900]]){
      const p=await open('/wall?demo=1',{w,h,touch:w<600});await until(p,()=>!!document.getElementById('wallui'),null,15000);
      const r=await p.evaluate(()=>{const u=document.getElementById('wallui');u.classList.remove('idle');const b=u.getBoundingClientRect();return {l:b.left,t:b.top,r:b.right,b:b.bottom,w:innerWidth,h:innerHeight}});
      check('wall toolbar at '+w+'px stays on screen and below the top robots',r.l>=0&&r.r<=r.w&&r.b<=r.h&&r.t>r.h*0.5,JSON.stringify(r));
      const clip=await p.evaluate(()=>[...document.querySelectorAll('#wallui button')].every(b=>{const x=b.getBoundingClientRect();return x.left>=0&&x.right<=innerWidth}));
      check('wall buttons at '+w+'px all visible',clip);await p.__ctx.close()}
    // ---- (4) a11y ----
    {const p=await open('/?demo=1&p=my-app',{w:1440,h:900});await until(p,()=>!!document.querySelector('.seg button'),null,15000);
      const r=await p.evaluate(()=>({main:document.querySelectorAll('main').length,skip:(document.querySelector('a.skip')||{}).getAttribute&&document.querySelector('a.skip').getAttribute('href'),target:!!document.querySelector('main#main'),
        seg:[...document.querySelectorAll('.seg button')].map(b=>b.getBoundingClientRect().height),vp:document.querySelector('meta[name=viewport]').content,
        warn:getComputedStyle(document.documentElement).getPropertyValue('--warn').trim(),work:getComputedStyle(document.documentElement).getPropertyValue('--work').trim(),ver:getComputedStyle(document.querySelector('.ver')).color,bg:getComputedStyle(document.documentElement).getPropertyValue('--bg').trim()}));
      check('one <main> landmark and a skip link to it',r.main===1&&r.skip==='#main'&&r.target,JSON.stringify(r));
      check('the six view/zoom controls are at least 24px tall',r.seg.length>=6&&r.seg.every(h=>h>=24),JSON.stringify(r.seg));
      check('light amber and green are AA (4.5:1) on the page and panel backgrounds',[r.warn,r.work].every(c=>[r.bg,'#ffffff','#eaedf4'].every(b=>cr(c,b)>=4.5)),JSON.stringify([r.warn,r.work]));
      const rgb=r.ver.match(/\d+/g).map(n=>(+n).toString(16).padStart(2,'0')).join('');
      check('version text is AA on the page background',cr('#'+rgb,r.bg)>=4.5,r.ver);
      check('pinch zoom is not disabled',!/user-scalable|maximum-scale/.test(r.vp),r.vp);
      // under load a live re-render can drop focus or land Tab elsewhere: retry from the top of the page
      let skipShown=false; // read at the moment it is true: a live re-render under load can drop focus a moment later
      for(let i=0;i<5&&!skipShown;i++){
        // blur() leaves Chromium's Tab starting point where focus was, so Tab could land past the skip link: start from a throwaway element at the very top of the page instead
        await p.evaluate(()=>{window.scrollTo(0,0);const t=document.createElement('span');t.tabIndex=-1;document.body.prepend(t);t.focus();t.remove()});
        await p.keyboard.press('Tab');
        skipShown=await until(p,()=>document.activeElement===document.querySelector('a.skip')&&document.querySelector('a.skip').getBoundingClientRect().top>=0,null,1500);
      }
      check('the skip link shows on focus',skipShown);
      await p.__ctx.close()}
    {const p=await open('/?demo=1&p=my-app',{w:411,h:800,touch:true});await until(p,()=>!!document.querySelector('.seg button'),null,15000);
      check('on touch the segmented controls are 44px tall',await p.evaluate(()=>[...document.querySelectorAll('.seg button')].filter(b=>b.offsetHeight).every(b=>b.getBoundingClientRect().height>=44)));await p.__ctx.close()}
    {const p=await open('/',{w:1440,h:900});
      check('no sessions: CC, one line of help and one action',await until(p,()=>{const e=document.querySelector('#listb .empty.none');return !!e&&!!e.querySelector('img')&&e.querySelectorAll('.eh').length===1&&e.querySelectorAll('button,a').length===1},null,15000));
      await until(p,()=>!!document.querySelector('[data-opensession]'),null,15000);await p.click('[data-opensession]');
      check('its Open a session button opens the project picker',await until(p,()=>!!document.querySelector('.ctl-modal'),null,6000));await p.__ctx.close()}
    // ---- (3) terminal failure ----
    {const p=await open('/?demo=1&p=web-shop-storefront',{w:1500,h:900,term403:true});
      await until(p,()=>!!document.querySelector('.ctl-term iframe[src]'),null,20000);
      check('a refused terminal shows the failure message with Retry',await until(p,()=>{const e=document.querySelector('.ctl-term.failed .ctl-tfail');return !!e&&getComputedStyle(e).display!=='none'&&/connect to the terminal/.test(e.textContent)&&!!e.querySelector('button')},null,25000));
      let loads=0;p.on('framenavigated',()=>loads++);
      await p.click('.ctl-tfail button');
      check('Retry hides the message and reloads the terminal',await until(p,()=>!document.querySelector('.ctl-term.failed'),null,3000)&&await until(p,()=>!!document.querySelector('.ctl-term.failed'),null,25000)||loads>0);
      await p.__ctx.close()}
  }catch(e){check('crashed: '+(e&&e.stack||e),false)}
  await browser.close();srv.kill('SIGKILL');
  console.log(fails?('  '+fails+' check(s) failed'):'  a11y UI: all checks passed');process.exit(fails?1:0);
})();
