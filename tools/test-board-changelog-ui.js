#!/usr/bin/env node
// Browser test for "What's new" (server/bin/board_menu.py + board_changelog.py, 0.57.0) on a throwaway board (fake HOME,
// BOARD_NO_PUSH, stand-in releases and changelogs; the real ~/.local/share and the live Tunnel/RBV files are never read).
// Proves, on a desktop and a phone, light and dark: every app page has a "What's new" row with its newest version and title;
// the row opens that app's changelog (version, date as a calendar day, title, notes, newest first) and Back returns to the
// app page at the row; ten entries then "Show older"; a server-only entry is marked; an app with no changelog says so and
// shows its release notes; About has one simple What's new (Claude Control's), no "Changelog: all apps" (0.63.0); every app's What's new sits behind its Details page; where the board
// knows THIS device's version (the Android app's or the Windows app's own User-Agent) the newer entries are marked "New";
// a visitor gets none of it (no row, 403 from the API); nothing scrolls sideways; no page errors.
// Needs remote-browser's playwright (RB=); prints SKIP and exits 0 without it. Screenshots go to OUT= when set.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net'),crypto=require('crypto');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP changelog UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP changelog UI: no cached Chromium');process.exit(0)}
const BOARD=path.join(__dirname,'../server/bin/board');
const OUT=process.env.OUT||'';if(OUT)fs.mkdirSync(OUT,{recursive:true});
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||6000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(120)}return false}
const PHONE='Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Mobile Safari/537.36';
const DESK='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36';
const MAC='Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36';
process.on('unhandledRejection',e=>{console.log('  FAIL unhandled: '+String(e&&e.stack||e).split('\n')[0]);process.exit(1)});
(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','changelog-ui-'));
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
  for(const d of ['tunnel','rbv','companion','windows','.local/state/claude-board'])fs.mkdirSync(path.join(home,d),{recursive:true});
  const tun=path.join(home,'tunnel/release.json'),rbv=path.join(home,'rbv/RBVControl.json');
  const TEX=Buffer.concat([Buffer.from('MZ'),crypto.randomBytes(3000)]),APK=Buffer.concat([Buffer.from('PK\x03\x04','binary'),crypto.randomBytes(2000)]),WEX=Buffer.concat([Buffer.from('MZ'),crypto.randomBytes(5000)]);
  fs.writeFileSync(path.join(home,'tunnel/TunnelControl.exe'),TEX);
  fs.writeFileSync(tun,JSON.stringify({version:'1.7.1',sha256:sha(TEX)}));
  // Tunnel: a changelog of its own beside the release (12 entries, one server-only), in the contract's shape
  const TE=[];for(let i=12;i>=1;i--)TE.push({version:'1.'+i+'.0',date:'2026-11-'+String(6+i).padStart(2,'0'),title:i===5?'Reads pages for Claude (server only)':'Tunnel release '+i,notes:['What changed in release '+i+'.','A second line about it.']});
  fs.writeFileSync(path.join(home,'tunnel/changelog.json'),JSON.stringify({app:'tunnel',entries:TE}));
  // RBV: a release with notes and no changelog yet
  fs.writeFileSync(rbv,JSON.stringify({version:'1.3.0',sha256:'0'.repeat(64),notes:'Old copies cleaned up.'}));
  // Companion 0.4.0 published (no changelog beside it: the repo's is used), and a phone seen at 0.3
  fs.writeFileSync(path.join(home,'companion/ClaudeControlCompanion-0.4.0.apk'),APK);
  fs.writeFileSync(path.join(home,'companion/companion.json'),JSON.stringify({version:'0.4.0',version_code:4,file:'ClaudeControlCompanion-0.4.0.apk',size:APK.length,sha256:sha(APK)}));
  const now=Math.round(Date.now()/1000);
  fs.writeFileSync(path.join(home,'.local/state/claude-board/apps-seen.json'),JSON.stringify({companion:{'pixel-8':{version:'0.3',seen:now,first:now}}}));
  // Windows 1.1.0 published (the repo's changelog, up to 1.1.0)
  fs.writeFileSync(path.join(home,'windows/ClaudeControl-1.1.0.exe'),WEX);
  fs.writeFileSync(path.join(home,'windows/windows.json'),JSON.stringify({version:'1.1.0',file:'ClaudeControl-1.1.0.exe',size:WEX.length,sha256:sha(WEX),built:'18 Nov 2026 10:00'}));
  const freePort=()=>new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const port=await freePort(),rbvPort=await freePort();
  const srv=cp.spawn(BOARD,['--serve','127.0.0.1:'+port],{env:Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',BOARD_APP_RELEASES_DIR:path.join(home,'no-app-releases'),
    BOARD_COMPANION_DIR:path.join(home,'companion'),BOARD_WINDOWS_DIR:path.join(home,'windows'),BOARD_TUNNEL_RELEASE:tun,BOARD_RBV_RELEASE:rbv,BOARD_RBV_PORT:String(rbvPort),
    BOARD_APPS_SEEN:path.join(home,'.local/state/claude-board/apps-seen.json'),CLAUDE_ACTIVITY_DIR:path.join(home,'act'),BOARD_CONTROL_AUDIT:path.join(home,'audit.log'),TMUX_TMPDIR:path.join(home,'tmux')}),stdio:'ignore'});
  process.on('exit',()=>{try{srv.kill('SIGKILL')}catch(e){}});
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<60;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  const browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  const errs=[];
  async function open(ua,w,h,owner,scheme){
    const ctx=await browser.newContext({userAgent:ua,viewport:{width:w,height:h},hasTouch:ua===PHONE,isMobile:ua===PHONE,colorScheme:scheme||'dark',
      extraHTTPHeaders:owner?{'Tailscale-User-Login':'owner@test'}:{}});
    const page=await ctx.newPage();page.on('pageerror',e=>errs.push(String(e)));
    await page.goto(base+'/?demo=1',{waitUntil:'domcontentloaded'});
    await until(page,()=>!!window.boardApp&&!!window.boardMenu);
    if(owner)await until(page,()=>!!document.getElementById('ctl-new'));
    return page}
  async function shot(p,name){if(!OUT)return;await sleep(300);await p.screenshot({path:path.join(OUT,name)})}
  const pg=p=>p.evaluate(()=>window.boardMenu.page());
  const txt=p=>p.evaluate(()=>document.querySelector('#menud .mnsb').textContent);
  const entries=p=>p.evaluate(()=>[].map.call(document.querySelectorAll('#menud .mnsb .mcle'),e=>({v:e.querySelector('.mclv').textContent,d:(e.querySelector('.mcld')||{}).textContent||'',
    t:e.querySelector('.mclt').textContent,app:(e.querySelector('.mcla')||{}).textContent||'',nw:e.classList.contains('new'),srv:!!e.querySelector('.mclp.srv'),n:e.querySelectorAll('.mcln li').length})));
  // the drawer and its page never scroll sideways (and, on a phone, nor does the page: the board's own wide header on a
// 1400 px demo is not this test's business)
const noSide=(p,whole)=>p.evaluate(w=>{var b=document.querySelector('#menud .mnsb'),n=document.querySelector('#menud .mnp');return (!w||document.scrollingElement.scrollWidth<=innerWidth+1)&&(!b||b.scrollWidth<=b.clientWidth+1)&&!!n},!!whole);  // (.mnp clips the page sliding in: its scrollWidth is not a scroll)
  const repo=JSON.parse(cp.execFileSync('python3',['-c','import json,sys;sys.path.insert(0,"server/bin");import board_changelog as b,board_files as f;print(json.dumps({"cc":b.changelog("claude_control")["entries"][:1],"files":f.FILES_CHANGELOG[0]}))'],{cwd:path.join(__dirname,'..'),env:Object.assign({},process.env,{HOME:home})}).toString());
  async function openApp(p,id){await p.evaluate(i=>window.boardMenu.open(i),id);return until(p,i=>window.boardMenu.page()===i&&!!document.querySelector('#menud .mnsb .mlr'),id)}
  try{
    for(const scheme of ['dark','light']){
      // ---------------- desktop, owner (a Windows PC in the browser) ----------------
      let p=await open(DESK,1400,900,true,scheme);
      await openApp(p,'app-shares');
      check(scheme+', desktop: Files’ page has a What’s new row with its newest version and title',await until(p,f=>{var r=document.querySelector('#menud .mnsb .mlr[data-mg="cl-files"]');return r&&/What’s new/.test(r.textContent)&&r.querySelector('small').textContent==='v'+f.version+' · '+f.title},repo.files),
        await p.evaluate(()=>(document.querySelector('#menud .mnsb .mlk')||{}).textContent));
      check(scheme+', desktop: the version sits beside the title as a chip ("Files v1.x", 11px pill), same data as the What’s new row',await p.evaluate(()=>{var c=document.querySelector('#menud .mdh .mdt b .mver'),b=c&&c.parentNode;return !!c&&/^v\d+\.\d+\.\d+$/.test(c.textContent)&&c.textContent==('v'+((document.querySelector('#menud .mnsb [data-mg="cl-files"] small')||{}).textContent||'').replace(/^v/,'').split(' ')[0])&&/^Files/.test(b.textContent)&&getComputedStyle(c).fontSize==='11px'&&parseFloat(getComputedStyle(c).borderRadius)>=9}),await p.evaluate(()=>(document.querySelector('#menud .mdh')||{}).outerHTML));
      await shot(p,'desktop-files-page-'+scheme+'.png');

      await p.click('#menud .mnsb [data-mg="cl-files"]');
      check(scheme+': the row opens Files’ changelog, newest first, with dates as days and notes',await until(p,()=>window.boardMenu.page()==='cl-files'&&document.querySelectorAll('#menud .mnsb .mcle').length>=3));
      let E=await entries(p);
      check(scheme+': …newest first, ending 1.2.0, 1.1.0, 1.0.0 (dated 18 Nov 2026), each with its notes, nothing marked New (Files is built in)',/v1\.2\.0,v1\.1\.0,v1\.0\.0$/.test(E.map(e=>e.v).join())&&E.every(e=>e.n>0&&!e.nw)&&E.slice(-3).every(e=>e.d==='18 Nov 2026'),JSON.stringify(E));
      check(scheme+': …the header says What’s new and the hero names the app',await p.evaluate(()=>document.getElementById('mnsttl').textContent==='What’s new'&&/Files/.test(document.querySelector('#menud .mnsb .mdt b').textContent)));
      await shot(p,'desktop-files-changelog-'+scheme+'.png');
      await p.keyboard.press('Escape');
      check(scheme+': Esc goes back to Files’ page, focus on the What’s new row',await until(p,()=>window.boardMenu.page()==='app-shares'&&document.activeElement===document.querySelector('#menud .mnsb [data-mg="cl-files"]')));
      await p.keyboard.press('Escape');
      check(scheme+': …and Esc again to About (0.111.0: the apps live under About)',await until(p,()=>window.boardMenu.page()==='about'&&!document.getElementById('menud').hidden));
      await p.keyboard.press('Escape');
      check(scheme+': …and once more to the list',await until(p,()=>window.boardMenu.page()===null&&!document.getElementById('menud').hidden));
      // Claude Control: many entries: ten, then Show older
      await openApp(p,'det-cc');
      check(scheme+': Claude Control’s Details page: What’s new (the board) only; the Windows app’s is on its own Details',await until(p,()=>!!document.querySelector('#menud .mnsb [data-mg="cl-claude_control"]')&&!document.querySelector('#menud .mnsb [data-mg="cl-windows"]')));
      await p.click('#menud .mnsb [data-mg="cl-claude_control"]');
      check(scheme+': Claude Control’s changelog: the newest ten, then Show older',await until(p,v=>{var L=document.querySelectorAll('#menud .mnsb .mcle');return L.length===10&&L[0].querySelector('.mclv').textContent==='v'+v&&/Show older \(\d+\)/.test(document.querySelector('#menud .mnsb .mda').textContent)},repo.cc[0].version));
      await p.click('#menud .mnsb .mda button');
      check(scheme+': Show older adds ten more and keeps the page',await until(p,()=>document.querySelectorAll('#menud .mnsb .mcle').length===20&&window.boardMenu.page()==='cl-claude_control'));
      E=await entries(p);
      check(scheme+': …no markdown or code shows in a title or note',await p.evaluate(()=>!/\*\*|`/.test(document.querySelector('#menud .mnsb .mcls').textContent)));
      check(scheme+': …versions newest first',E.every((e,i)=>!i||e.v.localeCompare(E[i-1].v,undefined,{numeric:true})<0),E.map(e=>e.v).join());
      if(scheme==='dark')await shot(p,'desktop-cc-changelog-dark.png');
      await p.click('#menud .mnsb .mnbk, #menud .mnsp .mnbk');
      check(scheme+': the back arrow returns to Claude Control’s page',await until(p,()=>window.boardMenu.page()==='det-cc'));
      await openApp(p,'det-windows');await p.click('#menud .mnsb [data-mg="cl-windows"]');
      await until(p,()=>window.boardMenu.page()==='cl-windows'&&document.querySelectorAll('#menud .mnsb .mcle').length>0);
      E=await entries(p);
      check(scheme+': Windows app (1.1.0 published, no changelog beside it): the repo’s entries up to 1.1.0 only',E.length&&E[0].v==='v1.1.0'&&E.every(e=>e.v.localeCompare('v1.1.0',undefined,{numeric:true})<=0),E.map(e=>e.v).join());
      // Companion: on a Windows PC the app is not for this device; its What's new still opens and counts nothing (only this device's own version counts)
      await p.evaluate(()=>window.boardMenu.close());
      await openApp(p,'det-companion');
      check(scheme+': Claude Control for Android’s What’s new row: on a Windows PC it counts nothing (never another device’s version)',await until(p,()=>{var r=document.querySelector('#menud .mnsb [data-mg="cl-companion"]');return r&&!r.querySelector('.mrm.need')}));

      await p.click('#menud .mnsb [data-mg="cl-companion"]');
      await until(p,()=>window.boardMenu.page()==='cl-companion'&&document.querySelectorAll('#menud .mnsb .mcle').length>0);
      E=await entries(p);
      check(scheme+': …no "New since" banner without this device’s version, no entry marked New',!/New since your/.test(await txt(p))&&E.every(e=>!e.nw),JSON.stringify(E));
      await shot(p,'desktop-companion-new-since-'+scheme+'.png');
      // Tunnel: its own changelog; server-only marked
      await p.evaluate(()=>window.boardMenu.close());
      await openApp(p,'det-tunnel');
      check(scheme+': Tunnel Control’s row: v1.12.0 · Tunnel release 12',await until(p,()=>{var r=document.querySelector('#menud .mnsb [data-mg="cl-tunnel"] small');return r&&r.textContent==='v1.12.0 · Tunnel release 12'}));
      await p.click('#menud .mnsb [data-mg="cl-tunnel"]');
      await until(p,()=>window.boardMenu.page()==='cl-tunnel'&&document.querySelectorAll('#menud .mnsb .mcle').length===10);
      await p.click('#menud .mnsb .mda button');await until(p,()=>document.querySelectorAll('#menud .mnsb .mcle').length===12);
      E=await entries(p);
      const srvE=E.filter(e=>e.srv);
      check(scheme+': …a server-only release is marked "Server only", its title without "(server only)"',srvE.length===1&&srvE[0].v==='v1.5.0'&&srvE[0].t==='Reads pages for Claude',JSON.stringify(srvE));
      check(scheme+': …no Show older once all are shown',await p.evaluate(()=>!/Show older/.test((document.querySelector('#menud .mnsb .mda')||{}).textContent||'')));
      if(scheme==='light')await shot(p,'desktop-tunnel-server-only-light.png');
      // RBV: no changelog: says so, with the release notes
      await p.evaluate(()=>window.boardMenu.close());
      await openApp(p,'det-rbv');
      check(scheme+': RBV Control’s row: No changelog published yet',await until(p,()=>{var r=document.querySelector('#menud .mnsb [data-mg="cl-rbv"] small');return r&&r.textContent==='No changelog published yet'}));
      await p.click('#menud .mnsb [data-mg="cl-rbv"]');
      check(scheme+': …its page says so and shows the release notes instead',await until(p,()=>window.boardMenu.page()==='cl-rbv'&&/No changelog published yet/.test(document.querySelector('#menud .mnsb').textContent)&&/Release notes · v1\.3\.0/.test(document.querySelector('#menud .mnsb').textContent)&&/Old copies cleaned up/.test(document.querySelector('#menud .mnsb').textContent)));
      if(scheme==='dark')await shot(p,'desktop-rbv-none-dark.png');
      // About: one simple What's new, no all-apps changelog
      await p.evaluate(()=>window.boardMenu.close());await p.click('#menubtn');
      check(scheme+': the list has no "Changelog: all apps"; About is one row',await until(p,()=>!document.querySelector('[data-mi="cl-all"]')&&!!document.querySelector('[data-mi="about"]')&&!/Changelog: all apps/.test(document.getElementById('menud').textContent)));
      await p.click('[data-mi="about"]>.mnr');
      check(scheme+': About has a single What’s new row (Claude Control’s) with its newest version',await until(p,r=>{var l=document.querySelectorAll('#menud .mnsb .mlk li'),b=document.querySelector('#menud .mnsb [data-mg="cl-claude_control"]');return l.length===1&&b&&/What’s new/.test(b.textContent)&&/v\d/.test(b.querySelector('small').textContent)}));
      await p.click('#menud .mnsb [data-mg="cl-claude_control"]');
      await until(p,()=>window.boardMenu.page()==='cl-claude_control'&&document.querySelectorAll('#menud .mnsb .mcle').length>0);
      await p.keyboard.press('Escape');
      check(scheme+': Esc from What’s new returns to About',await until(p,()=>window.boardMenu.page()==='about'));
      check(scheme+', desktop: the drawer never scrolls sideways',await noSide(p),await p.evaluate(()=>{var b=document.querySelector('#menud .mnsb');return document.scrollingElement.scrollWidth+'/'+innerWidth+' '+(b&&b.scrollWidth+'/'+b.clientWidth)+' '+[].filter.call(document.querySelectorAll('#menud .mnsb *'),e=>e.getBoundingClientRect().right>b.getBoundingClientRect().right+1).map(e=>e.className||e.tagName).slice(0,5).join()}));
      await p.context().close();

      // ---------------- phone, owner: inside Claude Control for Android 0.3.0 (its own version is known) ----------------
      p=await open(PHONE+' ClaudeControlAndroid/0.3.0',412,915,true,scheme);
      await openApp(p,'det-companion');
      check(scheme+', phone: Claude Control for Android’s Details have What’s new with its count (new since this app’s 0.3.0)',await until(p,()=>!!document.querySelector('#menud .mnsb [data-mg="cl-companion"] .mrm.need')));
      await shot(p,'phone-companion-page-'+scheme+'.png');
      await p.click('#menud .mnsb [data-mg="cl-companion"]');
      await until(p,()=>window.boardMenu.page()==='cl-companion'&&document.querySelectorAll('#menud .mnsb .mcle').length>0);
      E=await entries(p);
      check(scheme+', phone: …"New since your v0.3.0": only 0.4.0 is marked New',/New since your v0\.3\.0/.test(await txt(p))&&E.filter(e=>e.nw).map(e=>e.v).join()==='v0.4.0',JSON.stringify(E));
      check(scheme+', phone: the changelog fits, no sideways scroll',await noSide(p,true));
      await shot(p,'phone-companion-changelog-'+scheme+'.png');
      await p.evaluate(()=>window.boardMenu.close());await p.click('#menubtn');await until(p,()=>!!document.querySelector('[data-mi="about"]'));
      await p.click('[data-mi="about"]>.mnr');
      check(scheme+', phone: About’s What’s new row fits, no sideways scroll',await until(p,()=>window.boardMenu.page()==='about')&&await noSide(p,true));
      await shot(p,'phone-about-'+scheme+'.png');
      await p.keyboard.press('Escape');
      check(scheme+', phone: opened from the list, Esc returns to the list',await until(p,()=>window.boardMenu.page()===null));
      await p.context().close()}

    // ---------------- inside Claude Control for Windows 1.0.0: the newer Windows versions are New ----------------
    {const p=await open(DESK+' ClaudeControlWindows/1.0.0',1400,900,true,'dark');
      await openApp(p,'det-windows');await until(p,()=>!!document.querySelector('#menud .mnsb [data-mg="cl-windows"] .mrm.need'));
      await p.click('#menud .mnsb [data-mg="cl-windows"]');
      await until(p,()=>window.boardMenu.page()==='cl-windows'&&document.querySelectorAll('#menud .mnsb .mcle').length>0);
      const E=await entries(p);
      check('inside the Windows app 1.0.0: "New since your v1.0.0", 1.1.0 New, 1.0.0 not',/New since your v1\.0\.0/.test(await txt(p))&&E.filter(e=>e.nw).map(e=>e.v).join()==='v1.1.0',JSON.stringify(E));
      await shot(p,'winapp-new-since-dark.png');
      await p.context().close()}
    // ---------------- a Mac: no Windows link on Claude Control's page ----------------
    {const p=await open(MAC,1400,900,true,'dark');await openApp(p,'det-cc');
      check('not on Windows: Claude Control’s page has its own What’s new only',await p.evaluate(()=>!!document.querySelector('#menud .mnsb [data-mg="cl-claude_control"]')&&!document.querySelector('#menud .mnsb [data-mg="cl-windows"]')));
      await p.context().close()}

    // ---------------- visitors ----------------
    {const p=await open(DESK,1400,900,false,'dark');await p.click('#menubtn');await until(p,()=>!document.getElementById('menud').hidden);
      check('visitor: no Changelog row, and About links nowhere',await p.evaluate(()=>!document.querySelector('[data-mi^="cl-"]')&&!/changelog/i.test(document.documentElement.innerHTML.replace(/<style[\s\S]*?<\/style>/g,''))));
      await p.click('[data-mi="about"]>.mnr');await until(p,()=>window.boardMenu.page()==='about');
      check('visitor: About has no changelog link',await p.evaluate(()=>!document.querySelector('#menud .mnsb .mlk')));
      check('visitor: the changelog API is refused (403)',await p.evaluate(()=>fetch('/api/control/apps/changelog?app=all',{headers:{'X-Board':'1'}}).then(r=>r.status===403)));
      await p.context().close()}
    {const c=await browser.newContext({extraHTTPHeaders:{'Tailscale-User-Login':'owner@test'}});
      check('owner without X-Board: 403',(await c.request.get(base+'/api/control/apps/changelog?app=all')).status()===403);
      check('owner from another site: 403',(await c.request.get(base+'/api/control/apps/changelog?app=all',{headers:{'X-Board':'1',Origin:'https://evil.example'}})).status()===403);
      const r=await c.request.get(base+'/api/control/apps/changelog?app=all',{headers:{'X-Board':'1'}});const j=await r.json();
      check('owner, X-Board: every app',r.status()===200&&Object.keys(j.apps).length===7);await c.close()}
    check('no page errors',errs.length===0,errs.join(' | '));
  }catch(e){check('ran without throwing',false,String(e&&e.stack||e))}
  finally{try{await browser.close()}catch(e){}srv.kill();try{fs.rmSync(home,{recursive:true,force:true})}catch(e){}}
  console.log(fails?'  '+fails+' FAILED':'  all passed');process.exit(fails?1:0)})();
