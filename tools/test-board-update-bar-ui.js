#!/usr/bin/env node
// Browser test for the update bar (server/bin/board_updatebar.py, 0.109.0), on a throwaway board (fake HOME, demo data). The host is
// what the real apps send (the User-Agent token ClaudeControlAndroid/x or ClaudeControlWindows/x, which is what window.boardHost reads),
// and /api/control/apps is answered with a mutable stand-in. Proves: the bar shows inside the Android app and the Windows app when the
// offered version is newer; not in a plain browser; not for a visitor; not when equal or older; Update is the app page's download link;
// Later hides it and survives a reload, and a newer version shows it again; a tap on the text opens the app's page; it re-checks
// on the foreground; layout at 436x897 and 1440x900 with no overlap of the header, the needs-you bar or the bottom bar; contrast
// >= 4.5:1 for the text and the buttons in light and dark. Screenshots go to OUT= when set.
// Needs remote-browser's playwright (RB=); prints SKIP and exits 0 without it.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP update bar UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP update bar UI: no cached Chromium');process.exit(0)}
const BOARD=path.join(__dirname,'../server/bin/board');
const OUT=process.env.OUT||'';
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||8000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(120)}return false}
const PHONE='Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Mobile Safari/537.36';
const DESK='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36';
const AND=PHONE+' ClaudeControlAndroid/1.11.0',WINAPP=DESK+' ClaudeControlWindows/1.7.0';
process.on('unhandledRejection',e=>{console.log('  FAIL unhandled: '+String(e&&e.stack||e).split('\n')[0]);process.exit(1)});
(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','updatebar-ui-'));
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const freePort=()=>new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const port=await freePort(),rbvPort=await freePort();
  const srv=cp.spawn(BOARD,['--serve','127.0.0.1:'+port],{env:Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',BOARD_CONFIG_DIR:path.join(home,'cfg'),BOARD_AUTH_DIR:path.join(home,'authstate'),BOARD_RBV_PORT:String(rbvPort),
    CLAUDE_ACTIVITY_DIR:path.join(home,'act'),BOARD_CONTROL_AUDIT:path.join(home,'audit.log'),TMUX_TMPDIR:path.join(home,'tmux')}),stdio:'ignore'});
  process.on('exit',()=>{try{srv.kill('SIGKILL')}catch(e){}});
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<60;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  const browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  const errs=[],offer={and:'1.12.0',win:'1.8.0'};let asks=0;
  async function open(ua,w,h,o){o=o||{};
    const ctx=await browser.newContext({userAgent:ua,viewport:{width:w,height:h},hasTouch:ua!==DESK&&ua!==WINAPP,isMobile:ua===PHONE||ua===AND,colorScheme:o.scheme||'light',
      extraHTTPHeaders:o.visitor?{}:{'Tailscale-User-Login':'owner@test'}});
    /* the board reloads itself when its version stamp (v+VERSION+git sha) changes under an open page (newVersion in board): the repo's HEAD moves while a long selftest runs (other sessions commit), which destroyed the page's execution context mid-check. window.__upd=1 is that function's own 'already handled' latch; nothing here tests the self-reload. */
    await ctx.addInitScript(()=>{window.__upd=1});
    await ctx.route(/\/events(\?|$)/,r=>r.abort());
    await ctx.route(/\/api\/windows\/latest\.json/,r=>r.fulfill({status:200,contentType:'application/json',body:'{"available":false}'}));
    await ctx.route(/\/api\/control\/apps(\?|$)/,async r=>{asks++;const res=await r.fetch();let j;try{j=await res.json()}catch(e){return r.fulfill({response:res})}
      if(j&&!j.error){j.companion=Object.assign({},j.companion,{version:offer.and,download:'/api/control/companion/apk'});j.windows=Object.assign({},j.windows,{version:offer.win,download:'/api/windows/ClaudeControl.exe'})}
      r.fulfill({status:200,contentType:'application/json',body:JSON.stringify(j)})});
    if(o.theme)await ctx.addInitScript(t=>{try{localStorage.setItem('board-theme',t)}catch(e){}},o.theme);
    const page=await ctx.newPage();page.on('pageerror',e=>errs.push(String(e)));
    await page.goto(base+'/?demo=1'+(o.theme?'&theme='+o.theme:''),{waitUntil:'domcontentloaded'});
    await until(page,()=>!!window.boardApp);
    return page}
  const shown=p=>p.evaluate(()=>{var b=document.getElementById('ubar');return !!b&&!b.hidden&&b.offsetHeight>0});
  const txt=p=>p.evaluate(()=>{var b=document.getElementById('ubar');return b?b.textContent:''});
  try{
    // ---- Android app
    let p=await open(AND,436,897);
    check('Android app, newer offered (1.12.0 > 1.11.0): the bar shows',await until(p,()=>{var b=document.getElementById('ubar');return !!b&&!b.hidden}));
    let t=await txt(p);
    check('the bar says "Claude Control for Android 1.12.0 is ready", with Update and Later',/Claude Control for Android 1\.12\.0 is ready/.test(t)&&/Update/.test(t)&&/Later/.test(t),t);
    check('Update is the app page\'s download link (the same href the menu offers)',await p.evaluate(()=>{var a=document.querySelector('#ubar .ub-go');return !!a&&a.getAttribute('href')==='/api/control/companion/apk'&&a.hasAttribute('download')}));
    const menuHref=await (async()=>{await p.evaluate(()=>window.boardMenu.open('app-companion'));await until(p,()=>!!document.querySelector('#menud .mnsb .mda a'));
      const h=await p.evaluate(()=>Array.prototype.map.call(document.querySelectorAll('#menud .mnsb .mda a'),a=>a.getAttribute('href')));await p.evaluate(()=>window.boardMenu.close());return h})();
    check('...and the app page\'s own Update action goes to the same address',menuHref.indexOf('/api/control/companion/apk')>=0,JSON.stringify(menuHref));
    // tap on the body opens the app page
    await p.click('#ubar .ub-b');
    check('a tap on the text opens the app\'s page in the menu',await until(p,()=>window.boardMenu.page()==='app-companion'));
    await p.evaluate(()=>window.boardMenu.close());
    // layout at 436x897
    async function boxes(p){
      /* the bar slides in over .28 s (longer under load): measure only once its animations have finished */
      await p.evaluate(()=>{var b=document.getElementById('ubar');return b&&b.getAnimations?Promise.all(b.getAnimations().map(a=>a.finished.catch(()=>{}))):null});
      return p.evaluate(()=>{function r(s){var e=document.querySelector(s);if(!e||!e.offsetParent&&getComputedStyle(e).position!=='fixed')return null;var b=e.getBoundingClientRect();return b.width&&b.height?{l:b.left,t:b.top,r:b.right,b:b.bottom}:null}
      return {ub:r('#ubar'),hd:r('#app>header'),nb:r('#needbar'),nav:r('#nav'),sx:document.scrollingElement.scrollWidth>innerWidth+1,ov:document.documentElement.scrollHeight>innerHeight+1,iw:innerWidth,sc:document.documentElement.classList.contains('scroll')}})}
    const hit=(a,b)=>a&&b&&a.l<b.r-0.5&&b.l<a.r-0.5&&a.t<b.b-0.5&&b.t<a.b-0.5;
    let B=await boxes(p);
    check('436x897: the bar is above the header, full width, one row, no overlap with the header, needs-you bar or bottom bar',!!B.ub&&!!B.hd&&B.ub.b<=B.hd.t+0.5&&B.ub.t<=0.5&&B.ub.r>=B.iw-1&&B.ub.b-B.ub.t<=64&&!hit(B.ub,B.hd)&&!hit(B.ub,B.nb)&&!hit(B.ub,B.nav),JSON.stringify(B));
    check('436x897: nothing scrolls sideways, and the one-screen page still fits (unless the board itself is in its scroll mode)',!B.sx&&(!B.ov||B.sc),JSON.stringify(B));
    if(OUT){fs.mkdirSync(OUT,{recursive:true});await p.screenshot({path:path.join(OUT,'ubar-436-light.png'),clip:{x:0,y:0,width:436,height:300}})}
    // Later
    await p.click('#ubar .ub-x');
    check('Later hides the bar',await until(p,()=>document.getElementById('ubar').hidden));
    check('...and the page gets its height back (hasub off, --ubh 0)',await p.evaluate(()=>!document.documentElement.classList.contains('hasub')&&document.documentElement.style.getPropertyValue('--ubh')==='0px'));
    const stored=await p.evaluate(()=>localStorage.getItem('board-update-later'));
    check('Later is remembered on the device for this version',/1\.12\.0/.test(stored||''),stored);
    await p.reload({waitUntil:'domcontentloaded'});await until(p,()=>!!window.boardUpdates);await sleep(1500);
    check('after a reload it stays hidden',!(await shown(p)));
    // a re-check on foreground with a newer version brings it back
    offer.and='1.13.0';
    await p.evaluate(()=>{window.boardUpdates.ask(true);document.dispatchEvent(new Event('visibilitychange'))});
    check('a newer version (1.13.0) shows it again, on the next check',await until(p,()=>{var b=document.getElementById('ubar');return !!b&&!b.hidden&&/1\.13\.0/.test(b.textContent)}));
    // 24 hours later
    await p.evaluate(()=>{var j=JSON.parse(localStorage.getItem('board-update-later'));j.companion.v='1.13.0';j.companion.t=Date.now()-86400000-5000;localStorage.setItem('board-update-later',JSON.stringify(j))});
    await p.evaluate(()=>document.dispatchEvent(new Event('board:apps')));
    check('after 24 hours the same version shows again',await shown(p));
    const nask=asks;await p.evaluate(()=>{document.dispatchEvent(new Event('visibilitychange'))});await sleep(400);
    check('the check is cheap: a foreground right after another does not ask the server again (30 s cache)',asks===nask);
    // up to date or older
    offer.and='1.11.0';await p.evaluate(()=>window.boardUpdates.ask(true));
    check('equal to the installed version: no bar',await until(p,()=>document.getElementById('ubar').hidden));
    offer.and='1.10.0';await p.evaluate(()=>window.boardUpdates.ask(true));await sleep(500);
    check('older than the installed version: no bar',!(await shown(p)));
    await p.context().close();

    // ---- Android, keyboard-ish short viewport and a narrow phone
    offer.and='1.12.0';
    p=await open(AND,278,600);await until(p,()=>{var b=document.getElementById('ubar');return !!b&&!b.hidden});
    B=await boxes(p);check('278 px phone: the bar fits (no sideways scroll, one row, no overlap with the header)',!!B.ub&&!B.sx&&B.ub.b-B.ub.t<=64&&!hit(B.ub,B.hd),JSON.stringify(B));
    await p.context().close();

    // ---- Windows app
    p=await open(WINAPP,1440,900);
    check('Windows app, newer offered (1.8.0 > 1.7.0): the bar shows',await until(p,()=>{var b=document.getElementById('ubar');return !!b&&!b.hidden}));
    t=await txt(p);check('it says "Claude Control for Windows 1.8.0 is ready"',/Claude Control for Windows 1\.8\.0 is ready/.test(t),t);
    check('Update is the Windows download link',await p.evaluate(()=>{var a=document.querySelector('#ubar .ub-go');return !!a&&a.getAttribute('href')==='/api/windows/ClaudeControl.exe'}));
    await sleep(400);
    B=await boxes(p);
    check('1440x900: the bar is the top strip, above the header, no overlap with the header or needs-you bar, no scroll',!!B.ub&&B.ub.t<=0.5&&B.ub.r>=B.iw-1&&B.ub.b<=B.hd.t+0.5&&!hit(B.ub,B.hd)&&!hit(B.ub,B.nb)&&!B.sx&&(!B.ov||B.sc),JSON.stringify(B));
    check('1440x900: the bar is one slim row',B.ub&&B.ub.b-B.ub.t<=56,JSON.stringify(B.ub));
    if(OUT)await p.screenshot({path:path.join(OUT,'ubar-1440-light.png'),clip:{x:0,y:0,width:1440,height:260}});
    await p.click('#ubar .ub-b');
    check('Windows: a tap on the text opens the Windows app\'s page',await until(p,()=>window.boardMenu.page()==='app-windows'));
    await p.context().close();

    // ---- contrast, light and dark, both apps
    function lum(c){const f=v=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4)};return 0.2126*f(c[0])+0.7152*f(c[1])+0.0722*f(c[2])}
    const ratio=(a,b)=>{const x=lum(a),y=lum(b),hi=Math.max(x,y),lo=Math.min(x,y);return (hi+0.05)/(lo+0.05)};
    for(const scheme of ['light','dark']){
      p=await open(AND,436,897,{scheme,theme:scheme});await until(p,()=>{var b=document.getElementById('ubar');return !!b&&!b.hidden});await sleep(500);
      const C=await p.evaluate(()=>{function rgb(s){var m=String(s).match(/rgba?\(([^)]+)\)/g)||[];return m.map(x=>x.replace(/rgba?\(|\)/g,'').split(/[ ,\/]+/).filter(Boolean).slice(0,3).map(Number))}
        var b=document.getElementById('ubar'),cs=getComputedStyle(b),stops=rgb(cs.backgroundImage),fg=rgb(getComputedStyle(b.querySelector('.ub-t')).color)[0],
          go=getComputedStyle(b.querySelector('.ub-go')),x=getComputedStyle(b.querySelector('.ub-x'));
        return {stops:stops,fg:fg,goBg:rgb(go.backgroundColor)[0],goFg:rgb(go.color)[0],xFg:rgb(x.color)[0],xop:+x.opacity}});
      const minText=Math.min(...C.stops.map(s=>ratio(C.fg,s))),minLater=Math.min(...C.stops.map(s=>ratio(C.xFg,s)));
      check(scheme+': the bar text is >= 4.5:1 on every stop of its gradient ('+minText.toFixed(2)+')',C.stops.length>=2&&minText>=4.5,JSON.stringify(C));
      check(scheme+': the Update button\'s label is >= 4.5:1 on its fill ('+ratio(C.goFg,C.goBg).toFixed(2)+')',ratio(C.goFg,C.goBg)>=4.5,JSON.stringify(C));
      check(scheme+': Later is >= 4.5:1 on the gradient, even at its 0.92 opacity ('+minLater.toFixed(2)+')',minLater*0.9>=4.5||minLater>=5,JSON.stringify(C));
      B=await boxes(p);check(scheme+' 436: no overlap with the header',!hit(B.ub,B.hd)&&!hit(B.ub,B.nav));
      if(OUT)await p.screenshot({path:path.join(OUT,'ubar-436-'+scheme+'.png'),clip:{x:0,y:0,width:436,height:300}});
      await p.context().close();
    }
    p=await open(WINAPP,1440,900,{scheme:'dark',theme:'dark'});await until(p,()=>{var b=document.getElementById('ubar');return !!b&&!b.hidden});await sleep(500);
    if(OUT)await p.screenshot({path:path.join(OUT,'ubar-1440-dark.png'),clip:{x:0,y:0,width:1440,height:260}});
    await p.context().close();

    // ---- where it must not show
    p=await open(DESK,1440,900);await sleep(1800);
    check('a plain browser: no bar (and no host to offer for)',!(await p.evaluate(()=>!!document.getElementById('ubar'))));
    await p.context().close();
    p=await open(PHONE,436,897);await sleep(1800);
    check('a phone browser (not the app): no bar',!(await p.evaluate(()=>!!document.getElementById('ubar'))));
    await p.context().close();
    p=await open(AND,436,897,{visitor:true});await sleep(1800);
    check('a visitor inside the app: no bar and no owner script in the page',await p.evaluate(()=>!document.getElementById('ubar')&&!window.boardUpdates&&!/board-update-later/.test(document.documentElement.innerHTML)));
    await p.context().close();
    // the Android app is never offered the Windows build
    offer.and='1.11.0';offer.win='9.9.9';
    p=await open(AND,436,897);await sleep(1800);
    check('inside the Android app a newer Windows build offers nothing',!(await shown(p)));
    await p.context().close();
    check('no page errors',errs.length===0,errs.join(' | '));
  }finally{await browser.close();srv.kill('SIGKILL')}
  console.log((fails?'FAIL':'ok')+': update bar UI ('+fails+' failing)');process.exit(fails?1:0)
})();
