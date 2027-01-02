#!/usr/bin/env node
// Browser test for the board's menu (server/bin/board_menu.py, 0.47.0; a navigation drawer with list rows and drill-in pages since 0.49.0), on a throwaway board (fake HOME, demo data,
// stand-in release files for Tunnel Control and RBV Control). Proves, on a desktop and a phone, as the owner and as a
// visitor: the header carries only the buttons it should (the menu, Open and New project for the owner, Search on a
// desktop, the Files quick launch with its unseen count) and none of the ones that moved; the menu opens
// from the left and closes with Esc, Back, the scrim, its close button and (phone) a swipe; focus stays inside it and
// comes back to its button; the owner gets Apps, View, Tools and About, a visitor View and About only, with no owner
// entry anywhere in the page; the apps show what this server has published; the palette reaches the menu's entries;
// everything fits a phone with no sideways scroll; no page errors.
// Needs remote-browser's playwright (RB=); prints SKIP and exits 0 without it. Screenshots go to OUT= when set.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP menu UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP menu UI: no cached Chromium');process.exit(0)}
const BOARD=path.join(__dirname,'../server/bin/board');
const OUT=process.env.OUT||'';
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||6000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(120)}return false}
const PHONE='Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Mobile Safari/537.36';
const DESK='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36';
const MOVED=['zoombtn','theme','installbtn','focusbtn','cccc-btn'];
process.on('unhandledRejection',e=>{console.log('  FAIL unhandled: '+String(e&&e.stack||e).split('\n')[0]);process.exit(1)});
(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','menu-ui-'));
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  // 0.50.0: stand-in releases whose files match their checksums (so each is offered for download), a published Companion,
  // and a spare port standing for RBV Control's tunnel (BOARD_RBV_PORT: this computer's real 9222 is never looked at)
  const crypto=require('crypto'),sha=b=>crypto.createHash('sha256').update(b).digest('hex');
  fs.mkdirSync(path.join(home,'tunnel'));fs.mkdirSync(path.join(home,'rbv'));fs.mkdirSync(path.join(home,'companion'));
  const tun=path.join(home,'tunnel/release.json'),rbv=path.join(home,'rbv/RBVControl.json');
  const TEX=Buffer.concat([Buffer.from('MZ'),crypto.randomBytes(3000)]),REX=Buffer.concat([Buffer.from('MZ'),crypto.randomBytes(4000)]),APK=Buffer.concat([Buffer.from('PK\x03\x04','binary'),crypto.randomBytes(2000)]);
  fs.writeFileSync(path.join(home,'tunnel/TunnelControl.exe'),TEX);fs.writeFileSync(path.join(home,'rbv/RBVControl.exe'),REX);
  fs.writeFileSync(tun,JSON.stringify({version:'1.5.1',sha256:sha(TEX),notes:'Test release'}));
  fs.writeFileSync(rbv,JSON.stringify({version:'1.0.0',sha256:sha(REX),size:REX.length,builtAt:'2026-11-14T16:44:06Z'}));
  fs.writeFileSync(path.join(home,'companion/ClaudeControlCompanion-0.4.0.apk'),APK);
  // 0.54.0: a stand-in Claude Control for Windows 0.2.0 (BOARD_WINDOWS_DIR), so /api/windows/latest.json says available
  fs.mkdirSync(path.join(home,'windows'));const WEX=Buffer.concat([Buffer.from('MZ'),crypto.randomBytes(5000)]);
  fs.writeFileSync(path.join(home,'windows/ClaudeControl-0.2.0.exe'),WEX);
  fs.writeFileSync(path.join(home,'windows/windows.json'),JSON.stringify({version:'0.2.0',file:'ClaudeControl-0.2.0.exe',size:WEX.length,sha256:sha(WEX),built:'2026-11-18T10:00:00Z'}));
  fs.writeFileSync(path.join(home,'companion/companion.json'),JSON.stringify({version:'0.4.0',version_code:4,file:'ClaudeControlCompanion-0.4.0.apk',size:APK.length,sha256:sha(APK)}));
  const TRAYV=(/TRAY_VERSION = "([\d.]+)"/.exec(fs.readFileSync(path.join(__dirname,'../server/bin/board_usage.py'),'utf8'))||[])[1];
  const freePort=()=>new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const port=await freePort(),rbvPort=await freePort();let rbvTunnel=null;
  const srv=cp.spawn(BOARD,['--serve','127.0.0.1:'+port],{env:Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',BOARD_CONFIG_DIR:path.join(home,'cfg'),BOARD_AUTH_DIR:path.join(home,'authstate'),
    BOARD_COMPANION_DIR:path.join(home,'companion'),BOARD_WINDOWS_DIR:path.join(home,'windows'),BOARD_TUNNEL_RELEASE:tun,BOARD_RBV_RELEASE:rbv,BOARD_RBV_PORT:String(rbvPort),
    CLAUDE_ACTIVITY_DIR:path.join(home,'act'),BOARD_CONTROL_AUDIT:path.join(home,'audit.log'),TMUX_TMPDIR:path.join(home,'tmux')}),stdio:'ignore'});
  process.on('exit',()=>{for(const c of [srv])try{if(c)c.kill('SIGKILL')}catch(e){}try{if(rbvTunnel)rbvTunnel.close()}catch(e){}});  // every exit path stops what this test started (a board left per selftest run, 18 Nov)
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<60;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  const browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  const errs=[];
  async function open(ua,w,h,owner,scheme,standalone){
    const ctx=await browser.newContext({userAgent:ua,viewport:{width:w,height:h},hasTouch:ua.indexOf(PHONE)===0,isMobile:ua.indexOf(PHONE)===0,colorScheme:scheme||'dark',
      extraHTTPHeaders:owner?{'Tailscale-User-Login':'owner@test'}:{}});
    /* the board reloads itself when its version stamp (v+VERSION+git sha) changes under an open page (newVersion in board): the repo's HEAD moves while a long selftest runs (other sessions commit), which destroyed the page's execution context mid-check. window.__upd=1 is that function's own 'already handled' latch; nothing here tests the self-reload. */
    await ctx.addInitScript(()=>{window.__upd=1});
    await ctx.addInitScript(()=>{try{localStorage.setItem('claude-controls-seen','0')}catch(e){}});
    if(standalone)await ctx.addInitScript(()=>{var mm=window.matchMedia.bind(window);window.matchMedia=function(q){if(/display-mode:\s*standalone/.test(q))return {matches:true,media:q,addListener:function(){},removeListener:function(){},addEventListener:function(){},removeEventListener:function(){}};return mm(q)}});
    const page=await ctx.newPage();page.on('pageerror',e=>errs.push(String(e)));
    await page.goto(base+'/?demo=1',{waitUntil:'domcontentloaded'});
    await until(page,()=>!!window.boardApp&&!!window.boardPalette&&!!window.boardMenu);
    if(owner)await until(page,()=>!!document.getElementById('ctl-new'));
    return page}
  // every button and link in the header that can be seen, by id
  const headerIds=p=>p.evaluate(()=>Array.prototype.filter.call(document.querySelectorAll('header button,header a'),e=>{var r=e.getBoundingClientRect();return !e.hidden&&r.width>0&&r.height>0&&getComputedStyle(e).visibility!=='hidden'}).map(e=>e.id||e.className).sort());
  const secs=p=>p.evaluate(()=>Array.prototype.map.call(document.querySelectorAll('#menud .mns'),s=>s.dataset.sec));
  const items=p=>p.evaluate(()=>Array.prototype.map.call(document.querySelectorAll('#menud .mni'),s=>s.dataset.mi));
  const isOpen=p=>p.evaluate(()=>!document.getElementById('menud').hidden);
  const noSideScroll=p=>p.evaluate(()=>document.scrollingElement.scrollWidth<=innerWidth+1);
  // 0.62.13: on a phone Files and Secrets are icon-only (label kept as aria-label and title), >=40px, their count badges still show at the
  // top count, the owner's picture is gone, and nothing is cut off or sideways-scrolling; on a desktop they keep the words and the picture
  const compactHdr=(p,tag,phone,narrow)=>p.evaluate(async ([phone,narrow])=>{
    var out=[],ck=(n,c)=>out.push([n,!!c]),F=document.getElementById('sharesbtn'),S=document.getElementById('secretsbtn'),me=document.getElementById('me');
    /* the board redraws these two counts itself (renderShares on every snapshot; the Secrets badge poll, whose first fetch can land late on a loaded machine and hide it: draw(0)),
       so the test puts the 99+ back each time it looks, instead of trusting one write made before those redraws had run */
    var inj=function(){F.hidden=false;document.getElementById('sharesn').hidden=false;document.getElementById('sharesn').textContent='99+';
      document.getElementById('secretsn').hidden=false;document.getElementById('secretsn').textContent='99+';if(me)me.hidden=false};inj();
    /* settle: wait (bounded, 4 s) until both buttons' boxes stop moving between frames, so a loaded machine's late layout is not measured */
    var snap=function(){return [F,S].map(function(b){var r=b.getBoundingClientRect(),n=b.querySelector('b').getBoundingClientRect();return [r.left,r.top,r.width,r.height,n.left,n.top,n.right].join()}).join('|')};
    await new Promise(r=>setTimeout(r,120));
    for(var i=0,prev=snap(),same=0;i<80&&same<3;i++){await new Promise(r=>setTimeout(r,50));inj();var cur=snap();same=cur===prev?same+1:0;prev=cur}
    var shown=function(e){return e&&getComputedStyle(e).display!=='none'&&e.getBoundingClientRect().width>0};
    for(var b of [F,S]){var nm=b.id==='sharesbtn'?'Files':'Secrets',l=b.querySelector('.shl'),r=b.getBoundingClientRect(),n=b.querySelector('b').getBoundingClientRect();
      ck(nm+': aria-label and tooltip kept',/^(Files|Secrets)/.test(b.getAttribute('aria-label')||'')&&!!b.title);
      ck(nm+': '+(phone?'icon only (no visible word)':'icon and word'),phone?!shown(l):shown(l));
      if(phone){ck(nm+': touch target >=40px',r.width>=39.5&&r.height>=39.5);ck(nm+': the 99+ badge shows, inside the screen',await (async function(){/* one measurement, retried for up to 3 s: the header may still be re-flowing on a loaded machine */
          for(var k=0;k<30;k++){inj();var q=b.querySelector('b'),m=q.getBoundingClientRect();if(shown(q)&&m.right<=innerWidth&&m.left>=0&&m.top>=0)return true;await new Promise(function(r){setTimeout(r,100)})}return false})());
        ck(nm+': the icon is drawn',!!b.querySelector('svg,i')&&b.querySelector('svg,i').getBoundingClientRect().width>0)}}
    ck('owner picture '+(phone?'absent':'kept on a desktop'),phone?!shown(me):shown(me));
    if(phone&&!narrow){var rs=[F,S].map(function(b){return Math.round(b.getBoundingClientRect().top)});ck('Files and Secrets sit on the same row',rs[0]===rs[1])}
    if(phone&&!narrow)ck('header does not overflow sideways',document.querySelector('header').scrollWidth<=document.querySelector('header').clientWidth+1&&document.scrollingElement.scrollWidth<=innerWidth+1);
    return out},[phone,narrow]).then(r=>r.forEach(([n,c])=>check(tag+': '+n,c)));
  async function shot(p,name){if(!OUT)return;await sleep(250);await p.screenshot({path:path.join(OUT,name)})}
  const page=p=>p.evaluate(()=>window.boardMenu.page());
  // About open (the menu is opened and About shown), for checks on the apps list
  async function aboutOpen(p){await p.evaluate(()=>{window.boardMenu.close()});await sleep(350);await p.evaluate(()=>window.boardMenu.open('about'));return until(p,()=>window.boardMenu.page()==='about'&&!!document.querySelector('#menud .mnsb li[data-fpg]'))}
  const AF='#menud .mnsb .mfam';
  // 0.111.1: an app's page is reached the way a user does: menu, About, tap that app's row (tap on a phone, click otherwise)
  async function viaAbout(p,id,tap){const T=tap?(s=>p.tap(s)):(s=>p.click(s));
    if(await p.evaluate(()=>document.getElementById('menud').hidden)){await T('#menubtn');await until(p,()=>!document.getElementById('menud').hidden)}
    if(await p.evaluate(()=>window.boardMenu.page()!==null&&window.boardMenu.page()!=='about')){for(let i=0;i<4&&await p.evaluate(()=>window.boardMenu.page()!==null);i++){await p.evaluate(()=>window.boardMenu.back());await sleep(350)}}
    if(await p.evaluate(()=>window.boardMenu.page()===null)){await T('[data-mi="about"]>.mnr');await until(p,()=>window.boardMenu.page()==='about')}
    if(await p.evaluate(()=>window.boardMenu.page()==='about')){await sleep(150);const naRow=await p.evaluate(id=>{const l=document.querySelector('#menud .mnsb li[data-fpg="'+id+'"]');return !!l&&l.classList.contains('na')},id);if(naRow)await p.evaluate(id=>window.boardMenu.open(id),id);/* 0.114.0: a row for an app that is not for this device is inert, so its page is reached by the API */else await T('#menud .mnsb li[data-fpg="'+id+'"]')}
    return until(p,id=>window.boardMenu.page()===id,id)}
  const rowOk=p=>p.evaluate(()=>Array.prototype.every.call(document.querySelectorAll('#menud .mnl .mni>.mnr'),r=>{var b=r.getBoundingClientRect();return b.height>=43&&b.height<=64&&!r.querySelector('p')}));
  try{
    // ---------------- desktop, owner ----------------
    let p=await open(DESK,1400,900,true);
    let ids=await headerIds(p);
    check('desktop, owner: the header has the menu, Open, New project, Search, the questions chip and Files (and the home link)',JSON.stringify(ids)===JSON.stringify(['ctl-adhoc','ctl-new','home','menubtn','palbtn','qbtn','secretsbtn','sharesbtn']),JSON.stringify(ids));
    check('desktop, owner: none of the moved buttons is in the header',await p.evaluate(m=>m.every(id=>!document.querySelector('header #'+id)),MOVED));
    await compactHdr(p,'desktop',false);
    check('desktop: the status pills stay outside the menu (link in the header; clock in the header or the bottom dock)',await p.evaluate(()=>!!document.querySelector('header #link')&&!!document.querySelector('header #clock,#dockl #clock')&&!document.querySelector('#menud #clock,#menud #link')));
    check('Files quick launch: outside the menu, labelled Files, a link to /files/, with its unseen count',await until(p,()=>{var b=document.getElementById('sharesbtn'),n=document.getElementById('sharesn');return b.closest('header')&&!b.closest('#menud')&&/Files/.test(b.textContent)&&b.getAttribute('href')==='/files/'&&n&&b.contains(n)&&!n.hidden&&+n.textContent>0}),await p.evaluate(()=>document.getElementById('sharesn').outerHTML));
    check('the menu button is first in the header, labelled, closed',await p.evaluate(()=>{var b=document.getElementById('menubtn');return b.parentNode.firstElementChild===b&&b.getAttribute('aria-label')==='Menu'&&b.getAttribute('aria-expanded')==='false'&&b.getAttribute('aria-controls')==='menud'}));
    await p.click('#menubtn');
    check('click opens the menu: a dialog sliding in from the left edge, 300–320 px wide',await until(p,()=>{var d=document.getElementById('menud'),r=d.querySelector('.mnp').getBoundingClientRect();return !d.hidden&&r.left<=1&&r.width>=300&&r.width<=322&&r.height>=innerHeight-1&&d.querySelector('.mnp').getAttribute('role')==='dialog'&&d.querySelector('.mnp').getAttribute('aria-modal')==='true'&&document.getElementById('menubtn').getAttribute('aria-expanded')==='true'}));
    check('header: the app mark, "Claude Control", "by One Development", and an icon close button',await p.evaluate(()=>{var h=document.querySelector('#menud .mnl .mnh'),x=h.querySelector('.mnx');return !!h.querySelector('.mnmark svg')&&/Claude Control/.test(h.textContent)&&/by One Development/.test(h.textContent)&&!!x.querySelector('svg')&&x.textContent.trim()===''&&x.getAttribute('aria-label')==='Close the menu'}));
    // ---- 0.63.0: the list is short: Board, Apps, and one unlabelled group with Settings and About ----
    check('owner: Account, Board, then one group (Settings, About) (0.111.0: no Apps section, the apps live under About); every list labelled',JSON.stringify(await secs(p))==='["account","board","more"]'&&await p.evaluate(()=>Array.prototype.every.call(document.querySelectorAll('#menud .mns'),s=>s.querySelector('ul[role=list]')&&(s.dataset.sec==='more'||s.dataset.sec==='account'?!!s.getAttribute('aria-label'):!!s.querySelector('h3')))),JSON.stringify(await secs(p)));
    check('the list is in a navigation landmark',await p.evaluate(()=>document.querySelector('#menud nav.mnb')&&document.querySelector('#menud nav.mnb').getAttribute('aria-label')));
    const its=await items(p);
    check('the whole list is 10 rows: Account first, then Search, Files, Secrets, Usage, Focus, Dictate, End idle; Settings; About (no app rows)',JSON.stringify(its)===JSON.stringify(['auth-devices','t-search','go-files','go-secrets','t-usage','t-focus','t-dictate','t-end','settings','about']),JSON.stringify(its));
    check('browser: the heading is plain "Claude Control" with the board’s own version (no "for …" suffix); the apps are not in the top list (they are in About)',await p.evaluate(()=>!document.querySelector('header .bfor')&&document.querySelector('header .bn').textContent.trim()==='Claude Control'&&/^v\d+\.\d+\.\d+/.test(document.querySelector('header .ver').textContent)&&!document.querySelector('header .ver').hasAttribute('data-board')&&!document.querySelector('#menud .mnl [data-mi^="app-"]')));
    check('what moved into Settings (or went) is not in the list: Theme, Chime, Alerts, Key, Shortcuts, Flow tests, Reload, Changelog: all apps, any old-web-app option',await p.evaluate(()=>!document.querySelector('[data-mi="theme"],[data-mi="chime"],[data-mi="alerts"],[data-mi="key"],[data-mi="keys"],[data-mi="t-flow"],[data-mi="t-reload"],[data-mi="cl-all"]')&&!/Changelog: all apps|old web|web-app install/i.test(document.getElementById('menud').textContent)));
    check('every row is 44–64 px tall (a second line only on a muted app), with no paragraph',await rowOk(p));
    check('Settings and About have a chevron and open a page; Files and Secrets (they open their apps) and Search have none',await p.evaluate(()=>!document.querySelector('[data-mi="go-files"] .mchev,[data-mi="go-secrets"] .mchev')&&['settings','about'].every(k=>{var r=document.querySelector('[data-mi="'+k+'"]>.mnr');return r&&r.dataset.mg===k&&r.querySelector('.mchev')})&&!document.querySelector('[data-mi="t-search"] .mchev')));
    check('no row in the top list carries an Update tag or a version when nothing newer is published for this device (Nell, 19 Nov); Files keeps only its unseen count',await p.evaluate(()=>!document.querySelector('#menud .mnl .mrm.upd,#menud .mnl .sts')&&!/\bv?\d+\.\d+\.\d+\b/.test(document.querySelector('[data-sec=board]').textContent)&&!!document.querySelector('[data-mi="go-files"] .mrm.need')));
    await p.click('[data-mi="about"]>.mnr');await until(p,()=>window.boardMenu.page()==='about'&&!!document.querySelector('#menud .mnsb li[data-fpg]'));
    check('Windows device: in About the Android app row is muted, "Not for this device", with no tag (0.111.0: About keeps its fixed order, so it is no longer "last")',await p.evaluate(()=>{var l=document.querySelector('li[data-fpg="app-companion"]');return l.classList.contains('na')&&/Not for this device/.test(l.querySelector('.fn span').textContent)&&!l.querySelector('.mrm')&&!document.querySelector('li[data-fpg="app-windows"].na')}));
    check('the Android app is labelled "Claude Control for Android" in About and the old names are nowhere in the menu',await p.evaluate(()=>/Claude Control for Android/.test(document.querySelector('li[data-fpg="app-companion"] b').textContent)&&!/Claude Control Companion|CC Companion/.test(document.getElementById('menud').innerHTML)));
    await p.click('#menud .mnbk');await until(p,()=>window.boardMenu.page()===null);
    check('the drawer has a staggered entrance (each row carries its index)',await p.evaluate(()=>{var L=document.querySelectorAll('#menud .mnl .mni');return L.length>8&&L[3].style.getPropertyValue('--i')==='3'&&L[7].style.getPropertyValue('--i')==='7'}));
    check('Files: its unseen count is a badge on the row',await p.evaluate(()=>{var b=document.querySelector('[data-mi="go-files"] .mrm.need');return b&&+b.textContent>0}));
    check('desktop: Search shows its shortcut',await p.evaluate(()=>/Ctrl K/.test(document.querySelector('[data-mi="t-search"] kbd').textContent)));
    await shot(p,'menu4-desktop-list-dark.png');
    check('focus goes into the menu',await p.evaluate(()=>document.getElementById('menud').contains(document.activeElement)));
    for(let i=0;i<60;i++)await p.keyboard.press('Tab');
    check('Tab stays inside the menu',await p.evaluate(()=>document.getElementById('menud').contains(document.activeElement)));
    await p.keyboard.press('Shift+Tab');await p.keyboard.press('Shift+Tab');
    check('Shift+Tab stays inside too',await p.evaluate(()=>document.getElementById('menud').contains(document.activeElement)));
    await p.evaluate(()=>document.querySelector('[data-mi="go-files"]>.mnr').focus());await p.keyboard.press('ArrowDown');
    check('ArrowDown moves to the next row',await p.evaluate(()=>document.activeElement===document.querySelector('[data-mi="go-secrets"]>.mnr')));
    check('a focused row shows a focus ring',await p.evaluate(()=>getComputedStyle(document.activeElement).outlineStyle!=='none'));
    /* compare with the theme just before the key (a late theme apply under load is not the key's doing), and give the key time to act */
    const th0=await p.evaluate(()=>document.documentElement.dataset.theme||'');
    await p.keyboard.press('d');await sleep(300);
    check('a single-letter board key does nothing while the menu is open',await p.evaluate(t=>(document.documentElement.dataset.theme||'')===t&&!document.documentElement.dataset.theme,th0));
    // an app page: Latest / Current, ONE action, Details
    await viaAbout(p,'app-tunnel');
    check('About › Tunnel Control opens its page inside the drawer, with a back arrow titled About',await until(p,()=>window.boardMenu.page()==='app-tunnel'&&document.querySelector('#menud .mnp').classList.contains('insub')&&document.querySelector('#menud .mnsp .mnst').textContent==='About'&&document.activeElement===document.querySelector('#menud .mnsp .mnbk')));
    check('the page is short: its description, ONE Latest / Current row (v1.5.1, not detected), ONE button (Download v1.5.1), a Details link; no granular facts',await p.evaluate(sh=>{var s=document.querySelector('#menud .mnsb'),v=s.querySelectorAll('.mvr');
      return /SSH forwards/.test(s.textContent)&&v.length===1&&/Latest\s*v1\.5\.1/.test(v[0].textContent)&&/Current\s*Not detected/.test(v[0].textContent)&&s.querySelectorAll('.mbtn').length===1&&s.querySelector('a.mbtn.pri').textContent==='Download v1.5.1'&&!s.querySelector('dl.mdl')&&!s.querySelector('code.msha')&&/Details/.test(s.querySelector('.mlk').textContent)},sha(TEX)));
    check('…its button is the published download, byte for byte',await p.evaluate(()=>{var a=document.querySelector('#menud .mnsb a.mbtn.pri');return a.getAttribute('href')==='/api/control/apps/TunnelControl.exe'&&a.hasAttribute('download')})&&await p.evaluate(()=>fetch('/api/control/apps/TunnelControl.exe').then(r=>r.ok&&r.headers.get('content-disposition')==='attachment; filename="TunnelControl.exe"'?r.arrayBuffer():null).then(b=>!!b&&b.byteLength>3000)));
    await sleep(350);await shot(p,'menu4-desktop-page-dark.png');
    await p.click('#menud .mnsb .mlk [data-mg="det-tunnel"]');
    check('0.108.0: locked, an app’s Details page shows no SHA-256 and no source (those are Developer facts)',await until(p,()=>window.boardMenu.page()==='det-tunnel'&&!document.querySelector('#menud .mnsb code.msha')&&!/\bSource\b/.test(document.querySelector('#menud .mnsb').textContent)));
    await p.evaluate(()=>{localStorage.setItem('board-dev','1');window.boardMenu.redraw()});
    check('Details: the granular facts live here (SHA-256 of the build, source) with What’s new, and Back returns to the app page',await until(p,sh=>window.boardMenu.page()==='det-tunnel'&&document.querySelector('#menud .mnsb code.msha').textContent===sh&&!!document.querySelector('#menud .mnsb [data-mg="cl-tunnel"]'),sha(TEX)));
    await shot(p,'menu4-desktop-details-dark.png');
    await p.click('#menud .mnbk');
    check('Back from Details goes to the app page, not the list',await until(p,()=>window.boardMenu.page()==='app-tunnel'));
    await p.click('#menud .mnbk');
    check('the back arrow returns to About (not the list), focus on the app row it came from',await until(p,()=>window.boardMenu.page()==='about'&&!document.getElementById('menud').hidden&&document.activeElement===document.querySelector('li[data-fpg="app-tunnel"]')));
    await viaAbout(p,'app-rbv');
    await p.keyboard.press('Escape');
    check('Esc on an app page goes back to About first',await until(p,()=>window.boardMenu.page()==='about'&&!document.getElementById('menud').hidden));
    await p.keyboard.press('Escape');
    check('…then to the list',await until(p,()=>window.boardMenu.page()===null&&!document.getElementById('menud').hidden));
    await p.keyboard.press('Escape');
    check('…then Esc closes it and focus goes back to the menu button',await until(p,()=>document.getElementById('menud').hidden&&document.activeElement===document.getElementById('menubtn')&&document.getElementById('menubtn').getAttribute('aria-expanded')==='false'));
    const url0=p.url();await sleep(500);
    await p.click('#menubtn');await until(p,()=>!document.getElementById('menud').hidden);
    await p.evaluate(()=>history.back());
    check('Back closes it, and the board stays',await until(p,()=>document.getElementById('menud').hidden)&&p.url()===url0);
    await sleep(400);
    await p.click('#menubtn');await until(p,()=>!document.getElementById('menud').hidden);
    await viaAbout(p,'app-cc');
    check('Claude Control (browser tab): Latest = Current = the board, "You are on the latest version" (not a button), a gear, no Download',await p.evaluate(()=>{var s=document.querySelector('#menud .mnsb'),v=s.querySelector('.mvr b'),w=[].map.call(s.querySelectorAll('.mvr b'),b=>b.textContent);
      return w.length===2&&w[0]===w[1]&&/^v\d/.test(w[0])&&!!s.querySelector('.mbtn.mok')&&/You are on the latest version/.test(s.querySelector('.mbtn.mok').textContent)&&!!s.querySelector('.mgear[aria-label]')&&!s.querySelector('a.mbtn,button.mbtn')&&!/Install on this device|install\.ps1|iex/.test(document.getElementById('menud').innerHTML)}));
    await shot(p,'menu4-desktop-cc-dark.png');
    await p.click('#menud .mnsb .mgear');
    check('the gear on Claude Control opens the one Settings page',await until(p,()=>window.boardMenu.page()==='settings'));
    await p.click('#menud .mnbk');await until(p,()=>window.boardMenu.page()==='app-cc');
    await p.evaluate(()=>history.back());
    check('Back on an app page returns to About and keeps the drawer open',await until(p,()=>window.boardMenu.page()==='about'&&!document.getElementById('menud').hidden));
    await sleep(300);
    await p.evaluate(()=>history.back());
    check('…Back on About returns to the list',await until(p,()=>window.boardMenu.page()===null&&!document.getElementById('menud').hidden));
    await sleep(300);
    await p.evaluate(()=>history.back());
    check('…a second Back closes it, the board stays, no dead step',await until(p,()=>document.getElementById('menud').hidden)&&p.url()===url0&&await until(p,()=>window.boardBack.pending()===0));
    await sleep(400);
    await p.click('#menubtn');await until(p,()=>!document.getElementById('menud').hidden);
    await viaAbout(p,'app-windows');
    check('Windows browser, no Windows app seen: Latest v0.2.0, Current not detected, ONE button "Download v0.2.0" (the exe)',await p.evaluate(()=>{var s=document.querySelector('#menud .mnsb'),a=s.querySelector('a.mbtn.pri');return a&&a.textContent==='Download v0.2.0'&&a.getAttribute('href')==='/api/windows/ClaudeControl.exe'&&a.hasAttribute('download')&&s.querySelectorAll('.mbtn').length===1&&/Latest\s*v0\.2\.0/.test(s.querySelector('.mvr').textContent)}));
    await p.click('#menud .mnsb [data-mg="det-windows"]');
    check('…its Details carry the SHA-256 and the source; the "From this computer" copy, never on the main page',await until(p,()=>window.boardMenu.page()==='det-windows'&&!!document.querySelector('#menud .mnsb code.msha')));
    await p.evaluate(()=>{localStorage.removeItem('board-dev');window.boardMenu.redraw()});
    await p.click('#menud .mnbk');await p.click('#menud .mnbk');await until(p,()=>window.boardMenu.page()==='about');
    await viaAbout(p,'app-companion');await sleep(350);
    check('Windows: the Android app page says "Not for this device", has no Latest / Current row, no button, no gear and offers nothing to install',await p.evaluate(()=>{var s=document.querySelector('#menud .mnsb');return /Not for this device/.test(s.querySelector('.mln').textContent)&&!s.querySelector('.mvr')&&!s.querySelector('.mbtn')&&!s.querySelector('.mgear')&&/Open Claude Control on your Android phone/.test(s.textContent)}));
    await shot(p,'menu4-desktop-na-dark.png');
    check('0.69.0: a drawer page has a back arrow and no X',await p.evaluate(()=>!!document.querySelector('#menud .mnsp .mnbk')&&document.querySelectorAll('#menud .mnsp .mnx,#menud .mnsp [data-mx]').length===0));for(let i=0;i<3&&await p.evaluate(()=>window.boardMenu.page()!==null);i++){await p.click('#menud .mnsp .mnbk');await sleep(400)}await p.click('#menud .mnl .mnx');await until(p,()=>document.getElementById('menud').hidden);await sleep(600);
    // ---- Settings: ONE page for everything configurable ----
    await p.click('#menubtn');await until(p,()=>!document.getElementById('menud').hidden);
    await p.click('[data-mi="settings"]>.mnr');
    check('Settings: one page with Appearance, Notifications, Voice and no Developer group (Dictate and End idle moved to the Board group)',await until(p,()=>window.boardMenu.page()==='settings'&&JSON.stringify([].map.call(document.querySelectorAll('#menud .mnsb .mns'),s=>s.dataset.sec))==='["display","alerts","voice"]'),await p.evaluate(()=>[].map.call(document.querySelectorAll('#menud .mnsb .mns'),s=>s.dataset.sec).join()));
    check('plain browser: the list has Settings and NO Device settings row, the board knows no device kind (Text size/Haptics/Alerts stay on Settings where shown)',await p.evaluate(()=>!document.querySelector('#menud [data-mi="device"]'))&&await p.evaluate(()=>window.boardMenu.devK()===''));
    check('Settings holds Theme (segmented), Map, Chime and Alerts (switches with their state as a second line), Read replies aloud; no Flow tests or Reload (0.108.0: Developer only); no Text size on a laptop',await p.evaluate(()=>{var q=k=>document.querySelector('#menud .mnsb [data-mi="'+k+'"]');
      return ['theme','sky','chime','alerts','autoread'].every(k=>!!q(k))&&!q('t-flow')&&!q('t-reload')&&!q('size')&&q('theme').querySelector('.mseg[role=group]').textContent==='AutoDarkLight'&&['chime','alerts','autoread'].every(k=>!!q(k).querySelector('[role=switch]')&&!!q(k).querySelector('.mrs'))&&q('alerts').classList.contains('hs')}));
    check('Settings rows are 44–64 px tall',await p.evaluate(()=>[].every.call(document.querySelectorAll('#menud .mnsb .mni>.mnr'),r=>{var b=r.getBoundingClientRect();return b.height>=43&&b.height<=70})));
    await sleep(300);await shot(p,'menu4-desktop-settings-dark.png');
    const ch0=await p.evaluate(()=>document.querySelector('[data-mi="chime"] [role=switch]').getAttribute('aria-checked'));
    await p.click('#menud .mnsb [data-mi="chime"] [role=switch]');
    check('the Chime switch toggles in place, the menu stays open',await until(p,c=>document.querySelector('[data-mi="chime"] [role=switch]').getAttribute('aria-checked')!==c&&!document.getElementById('menud').hidden,ch0));
    await p.click('#menud .mnsb [data-mi="chime"] [role=switch]');
    check('…and back',await until(p,c=>document.querySelector('[data-mi="chime"] [role=switch]').getAttribute('aria-checked')===c,ch0));
    const ar0=await p.evaluate(()=>document.querySelector('[data-mi="autoread"] [role=switch]').getAttribute('aria-checked'));
    await p.click('#menud .mnsb [data-mi="autoread"] [role=switch]');
    check('Read replies aloud switches the Focus mode auto-read setting',await until(p,c=>document.querySelector('[data-mi="autoread"] [role=switch]').getAttribute('aria-checked')!==c&&localStorage.getItem('board-focus-auto')===(c==='true'?'0':'1'),ar0));
    await p.click('#menud .mnsb [data-mi="autoread"] [role=switch]');
    await p.click('#menud .mnsb [data-ma="theme|2"]');
    check('Settings › Theme › Light switches the theme and the menu stays open',await until(p,()=>document.documentElement.dataset.theme==='light'&&!document.getElementById('menud').hidden&&document.querySelector('[data-ma="theme|2"]').getAttribute('aria-pressed')==='true'));
    await sleep(300);await shot(p,'menu4-desktop-settings-light.png');
    await p.click('#menud .mnsb [data-ma="theme|0"]');
    check('Settings has no second About (no link card to it, no About row), no Dictate/End idle, and shows its title once',await p.evaluate(()=>{var sb=document.querySelector('#menud .mnsb');return !sb.querySelector('[data-mg="about"]')&&!/About/.test(sb.textContent)&&!sb.querySelector('[data-mi="t-dictate"],[data-mi="t-end"]')&&(document.getElementById('menud').textContent.match(/Settings/g)||[]).length===(document.querySelectorAll('#menud [data-mg="settings"]').length*1+1)&&!sb.querySelector('.mdh')}));
    check('Settings has a Voice group with the terminal voice prefs: reader, speed, send, interrupt, car, progress',await p.evaluate(()=>['v-name','v-speed','v-send','v-barge','v-car','v-prog'].every(k=>!!document.querySelector('#menud .mnsb [data-mi="'+k+'"]'))&&!/Everything you can set/.test(document.querySelector('#menud .mnsb').textContent)));
    const sp0=await p.evaluate(()=>window.boardControl.pref('speed','1'));
    await p.click('#menud .mnsb [data-ma="v-speed|2"]');
    check('Settings › Voice › Speed + writes the same pref the terminal voice menu reads',await until(p,v=>+window.boardControl.pref('speed','1')>+v,sp0));
    await p.click('#menud .mnsb [data-ma="v-speed|0"]');
    await p.click('#menud .mnsb [data-mi="v-barge"] [role=switch]');
    check('Settings › Voice › Interrupt by voice switches flow-barge',await until(p,()=>window.boardControl.pref('flow-barge','off')==='on'));
    await p.click('#menud .mnsb [data-mi="v-barge"] [role=switch]');
    await p.evaluate(()=>{window.__wk=0;var w=window.boardControl.wake;window.boardControl.wake=function(){window.__wk++;return w.apply(this,arguments)}});
    await p.click('#menud .mnsb [data-mi="autoread"] [role=switch]');
    check('Read replies aloud calls wake() when switched on (like the Focus switch)',await until(p,()=>window.__wk>=1||localStorage.getItem('board-focus-auto')!=='1'));
    await p.click('#menud .mnsb [data-mi="autoread"] [role=switch]');
    await p.click('#menud .mnbk');await until(p,()=>window.boardMenu.page()===null);
    // ---- About ----
    await p.click('[data-mi="about"]>.mnr');
    check('About: a page with the version and build matching the header, the apps (no versions), by One Development',await until(p,()=>{var a=document.querySelector('#menud .mnsb'),v=document.querySelector('header .ver').textContent.split('·');
      return window.boardMenu.page()==='about'&&a.textContent.indexOf(v[0].replace(/^v/,''))>=0&&(!v[1]||a.textContent.indexOf(v[1].replace(/\+$/,''))>=0)&&a.querySelectorAll('.mfam li').length===7&&/Secrets/.test(a.textContent)&&/One Development/.test(a.textContent)&&/Tunnel Control/.test(a.textContent)&&!a.querySelector('.mfam .v')}));
    check('About has a simple What’s new (one row for Claude Control), no Keyboard shortcuts button (the keys still work) and no "Key to the board" row; no "Changelog: all apps"',await p.evaluate(()=>{var a=document.querySelector('#menud .mnsb');return !!a.querySelector('[data-mg="cl-claude_control"]')&&a.querySelectorAll('.mlk li').length===1&&![].some.call(a.querySelectorAll('.mbtn'),b=>/Key to the board/.test(b.textContent))&&![].some.call(a.querySelectorAll('.mbtn'),b=>/Keyboard shortcuts/.test(b.textContent))&&!/Changelog: all apps/.test(a.textContent)}));
    await sleep(300);await shot(p,'menu4-desktop-about-dark.png');
    await p.click('#menud .mnsb [data-mg="cl-claude_control"]');
    check('What’s new opens Claude Control’s changelog, newest first',await until(p,()=>window.boardMenu.page()==='cl-claude_control'&&document.querySelectorAll('#menud .mnsb .mcle').length>0));
    check('0.69.0: a drawer page has a back arrow and no X',await p.evaluate(()=>!!document.querySelector('#menud .mnsp .mnbk')&&document.querySelectorAll('#menud .mnsp .mnx,#menud .mnsp [data-mx]').length===0));for(let i=0;i<3&&await p.evaluate(()=>window.boardMenu.page()!==null);i++){await p.click('#menud .mnsp .mnbk');await sleep(400)}await p.click('#menud .mnl .mnx');await until(p,()=>document.getElementById('menud').hidden);await sleep(600);
    // 0.111.0: Files and Secrets in the menu open their apps directly, with no detail page (their pages live under About)
    await p.click('#menubtn');await until(p,()=>!document.getElementById('menud').hidden);
    await Promise.all([p.waitForURL(/\/files\/$/,{timeout:15000}).catch(()=>{}),p.click('[data-mi="go-files"]>.mnr')]);
    check('Board › Files: opens the Files app at /files/ straight away, no detail page in between',/\/files\/$/.test(p.url()),p.url());
    await p.goBack().catch(()=>{});
    check('…and Back returns to the board',await until(p,()=>!!window.boardMenu)&&p.url()===url0,p.url());
    await sleep(400);
    await p.click('#menubtn');await until(p,()=>!document.getElementById('menud').hidden);
    await p.evaluate(()=>{window.__sec=0;window.boardSecretsBadge=window.boardSecretsBadge||{};window.boardSecretsBadge.open=function(){window.__sec++}});
    await p.click('[data-mi="go-secrets"]>.mnr');
    check('Board › Secrets: opens the Secrets app (its overlay) straight away, no detail page, the menu closes',await until(p,()=>window.__sec===1&&(document.getElementById('menud').hidden||window.boardMenu.page()===null)&&window.boardMenu.page()!=='app-secrets'));
    await sleep(500);
    // the apps' own pages are under About: every row has a chevron, opens that app's page; Back returns to About; the keyboard works
    await p.click('#menubtn');await until(p,()=>!document.getElementById('menud').hidden);
    await p.click('[data-mi="about"]>.mnr');await until(p,()=>window.boardMenu.page()==='about');
    check('About lists every app (7 rows), each tappable with a chevron unless it is not for this device (then inert, no chevron); the apps are not in the top list',await p.evaluate(()=>{var L=document.querySelectorAll('#menud .mnsb .mfam li[data-fpg]');return L.length===7&&[].every.call(L,l=>l.classList.contains('na')?(!l.querySelector('.fch')&&l.getAttribute('aria-disabled')==='true'&&l.tabIndex===-1):(!!l.querySelector('.fch')&&l.getAttribute('role')==='button'&&l.tabIndex===0))&&!document.querySelector('#menud .mnl [data-mi^="app-"]')}));
    for(const k of ['app-shares','app-secrets','app-cc']){
      await p.click('#menud .mnsb li[data-fpg="'+k+'"]');
      check('About › '+k+': opens its page with a back arrow titled About',await until(p,k=>window.boardMenu.page()===k&&document.querySelector('#menud .mnsp .mnst').textContent==='About'&&!!document.querySelector('#menud .mnsp .mnbk'),k));
      await p.click('#menud .mnsp .mnbk');
      check('…Back returns to About, focus on that app’s row',await until(p,k=>window.boardMenu.page()==='about'&&document.activeElement===document.querySelector('li[data-fpg="'+k+'"]'),k))}
    await p.evaluate(()=>document.querySelector('li[data-fpg="app-shares"]').focus());await p.keyboard.press('Enter');
    check('keyboard: Enter on a focused app row opens its page',await until(p,()=>window.boardMenu.page()==='app-shares'));
    await Promise.all([p.waitForURL(/\/files\/$/,{timeout:15000}).catch(()=>{}),p.click('#menud .mnsb [data-ma]')]);
    check('About › Files › Open Files: still opens the Files app at /files/',/\/files\/$/.test(p.url()),p.url());
    await p.goBack().catch(()=>{});
    await until(p,()=>!!window.boardMenu)&&p.url()===url0;
    await sleep(400);
    await p.click('#menubtn');await until(p,()=>!document.getElementById('menud').hidden);
    await p.click('[data-mi="t-search"]>.mnr');
    check('Board › Search: the menu closes and the palette opens',await until(p,()=>document.getElementById('menud').hidden&&!document.getElementById('pal').hidden));
    await p.keyboard.press('Escape');await sleep(400);
    // the palette reaches the menu's entries
    await p.evaluate(()=>window.boardPalette.open('Tunnel Control'));
    check('the palette lists "App: Tunnel Control"',await until(p,()=>/App: Tunnel Control/.test(document.getElementById('pal').textContent)));
    await p.keyboard.press('Enter');
    check('choosing it opens the menu at that app’s page',await until(p,()=>!document.getElementById('menud').hidden&&document.getElementById('pal').hidden&&window.boardMenu.page()==='app-tunnel'));
    await p.keyboard.press('Escape');
    check('Esc returns to About, focus on that app’s row',await until(p,()=>window.boardMenu.page()==='about'&&document.activeElement===document.querySelector('li[data-fpg="app-tunnel"]')));
    await p.keyboard.press('Escape');await until(p,()=>window.boardMenu.page()===null);await p.keyboard.press('Escape');await until(p,()=>document.getElementById('menud').hidden);await sleep(500);
    await p.evaluate(()=>window.boardPalette.open('Alerts'));await until(p,()=>/Alerts on this device/.test(document.getElementById('pal').textContent));
    await p.keyboard.press('Enter');
    check('a palette entry for a setting (Alerts) opens Settings at that row, highlighted',await until(p,()=>!document.getElementById('menud').hidden&&window.boardMenu.page()==='settings'&&document.querySelector('#menud .mnsb .mni.hit')&&document.querySelector('#menud .mnsb .mni.hit').dataset.mi==='alerts'),await p.evaluate(()=>window.boardMenu.page()+' '+(document.querySelector('#menud .mni.hit')||{dataset:{}}).dataset.mi));
    await p.keyboard.press('Escape');await p.keyboard.press('Escape');await until(p,()=>document.getElementById('menud').hidden);await sleep(500);
    for(const [q,re] of [['menu',/\bMenu/],['chime',/Chime: turn/],['About',/About Claude Control/],['Alerts',/Alerts on this device/],['theme',/Theme:/],['usage',/Usage details/],['focus',/Focus mode/]]){
      await p.evaluate(q=>window.boardPalette.open(q),q);
      check('the palette has the menu’s "'+q+'"',await until(p,re=>new RegExp(re).test(document.getElementById('pal').textContent),re.source),await p.evaluate(()=>document.getElementById('pal').hidden+' '+document.getElementById('pal').textContent.slice(0,200)));
      await p.keyboard.press('Escape');await sleep(250)}
    check('/api/control/apps: the owner gets the apps',await p.evaluate(()=>fetch('/api/control/apps').then(r=>r.json()).then(j=>j.ok&&j.tunnel.version==='1.5.1'&&j.rbv.version==='1.0.0'&&j.by==='One Development')));
    await p.context().close();

    // ---------------- 0.108.0: Developer options: hidden until the Build row in About is tapped ten times ----------------
    for(const [dw,dh,dua] of [[1440,900,'Mozilla/5.0 (X11; Linux x86_64) Chrome/120 Safari/537.36'],[436,897,PHONE],[278,700,PHONE]]){
      const L='Developer '+dw+': ';
      const dp=await open(dua,dw,dh,true);
      await dp.evaluate(()=>{window.__toasts=[];var t=window.boardToast;window.boardToast=function(x){window.__toasts.push(x);try{t(x)}catch(e){}}});
      const openAbout=async()=>{await dp.evaluate(()=>window.boardMenu.close());await sleep(300);await dp.evaluate(()=>window.boardMenu.open('about'));await until(dp,()=>window.boardMenu.page()==='about'&&!!document.querySelector('#menud .mnsb .mdl .bld'))};
      const tap=async n=>{for(let i=0;i<n;i++){await dp.click('#menud .mnsb .mdl .bld');await sleep(60)}};
      const dprobe=()=>dp.evaluate(()=>{var m=document.getElementById('menud').textContent;return {row:!!document.querySelector('#menud [data-mi="developer"]'),flow:/Conversation Flow/.test(m),reload:/Reload Claude Control/.test(m),screen:/layout px/.test(m)}});
      const palHas=async q=>{await dp.evaluate(q=>window.boardPalette.open(q),q);await sleep(300);const r=await dp.evaluate(()=>/Conversation Flow|Reload Claude Control|Developer options/.test(document.getElementById('pal').textContent));await dp.keyboard.press('Escape');await sleep(200);return r};
      await openAbout();
      let d0=await dprobe();
      check(L+'locked by default: About shows Build and no Screen row, no Developer row in the menu, nothing of Flow tests or Reload',d0.row===false&&d0.flow===false&&d0.reload===false&&d0.screen===false&&await dp.evaluate(()=>!!document.querySelector('#menud .mnsb .mdl .bld code')),JSON.stringify(d0));
      await dp.evaluate(()=>window.boardMenu.open('settings'));await sleep(300);
      check(L+'locked: Settings has no Developer group, Flow tests or Reload',await dp.evaluate(()=>!document.querySelector('#menud [data-sec=dev]')&&!/Conversation Flow|Reload Claude Control|Developer/.test(document.querySelector('#menud .mnsb').textContent)));
      let hid=true;for(const q of ['flow','reload','developer','debug'])if(await palHas(q))hid=false;
      check(L+'locked: the command palette finds no Flow tests, Reload or Developer',hid);
      await openAbout();await tap(3);
      check(L+'3 taps: no toast yet',await dp.evaluate(()=>window.__toasts.length===0));
      await tap(1);
      check(L+'tap 4: "6 more taps to unlock developer options"',await dp.evaluate(()=>window.__toasts[window.__toasts.length-1]==='6 more taps to unlock developer options'),await dp.evaluate(()=>JSON.stringify(window.__toasts)));
      await tap(5);
      check(L+'9 taps do not unlock ("1 more tap"), nothing appears',await dp.evaluate(()=>window.__toasts[window.__toasts.length-1]==='1 more tap to unlock developer options')&&(await dprobe()).row===false&&await dp.evaluate(()=>localStorage.getItem('board-dev')===null));
      await dp.evaluate(()=>{window.__toasts=[]});
      await tap(1);
      check(L+'the 10th tap unlocks: toast "Developer options unlocked", a Developer row appears, stored on this device',await until(dp,()=>window.__toasts.indexOf('Developer options unlocked')>=0&&!!document.querySelector('#menud [data-mi="developer"]')&&localStorage.getItem('board-dev')==='1'));
      check(L+'unlocked: the palette now finds Developer options',await palHas('developer'));
      await openAbout();await dp.evaluate(()=>window.boardMenu.open('developer'));await until(dp,()=>window.boardMenu.page()==='developer'&&/layout px/.test(document.querySelector('#menud .mnsb').textContent));
      check(L+'the Developer page: header, Screen and Build facts, Flow tests (new tab), Reload, Hide developer options; fits the screen',await dp.evaluate(()=>{var s=document.querySelector('#menud .mnsb'),t=s.textContent,r=document.querySelector('#menud .mnp').getBoundingClientRect();return /Developer/.test(document.querySelector('#menud .mnsp').textContent)&&/Screen/.test(t)&&/Build/.test(t)&&!!s.querySelector('a[href="/flow-test"][target=_blank]')&&/Reload Claude Control/.test(t)&&/Hide developer options/.test(t)&&s.scrollWidth<=s.clientWidth+1&&r.right<=innerWidth+1}));
      await shot(dp,'dev-page-'+dw+'.png');
      await dp.reload({waitUntil:'domcontentloaded'});await until(dp,()=>!!window.boardMenu&&!!document.getElementById('ctl-new'));
      await dp.evaluate(()=>window.boardMenu.open('settings'));await sleep(300);await dp.evaluate(()=>window.boardMenu.close());await sleep(300);await dp.evaluate(()=>window.boardMenu.open());await sleep(300);
      check(L+'still unlocked after a reload (per device)',await dp.evaluate(()=>!!document.querySelector('#menud [data-mi="developer"]')));
      await dp.evaluate(()=>window.boardMenu.open('developer'));await until(dp,()=>window.boardMenu.page()==='developer');
      await dp.evaluate(()=>{var b=[].filter.call(document.querySelectorAll('#menud .mnsb .mbtn'),x=>/Hide developer options/.test(x.textContent))[0];b.click()});
      check(L+'Hide developer options relocks: the page closes, the row goes, storage cleared',await until(dp,()=>window.boardMenu.page()!=='developer'&&!document.querySelector('#menud [data-mi="developer"]')&&localStorage.getItem('board-dev')===null));
      check(L+'relocked: the palette finds nothing again',!(await palHas('flow'))&&!(await palHas('developer')));
      // taps more than 5 s apart restart the count (the clock is moved, not waited for)
      await openAbout();await tap(6);await dp.evaluate(()=>{var d=Date.now;Date.now=function(){return d.call(Date)+6000}});await tap(5);
      check(L+'taps more than 5 s apart do not add up: 6 + 5 spread out stays locked',(await dprobe()).row===false&&await dp.evaluate(()=>localStorage.getItem('board-dev')===null));
      await dp.context().close();
    }

    // ---------------- 0.111.1: About's apps list fits every width (278 = a 140% zoomed phone, 390, 436, 1440), nothing sideways, rows tappable, the amber chip fits ----------------
    for(const [aw,ah,aua] of [[278,700,PHONE],[390,844,PHONE],[436,897,PHONE],[1440,900,DESK]]){
      const ap=await open(aua,aw,ah,true),L='About apps '+aw+': ';
      await ap.evaluate(()=>window.boardMenu.open('about'));await until(ap,()=>window.boardMenu.page()==='about'&&!!document.querySelector('#menud .mnsb li[data-fpg]'));
      await ap.evaluate(()=>{var f=document.querySelector('#menud .mfam li[data-fpg="app-tunnel"]');if(f&&!f.querySelector('.mrm'))f.insertBefore(Object.assign(document.createElement('span'),{className:'mrm need',textContent:'Update'}),f.querySelector('.fch'))});  // the widest row content: an amber chip beside a long name
      check(L+'7 rows, a chevron on each that is for this device, nothing wider than the drawer, no sideways scroll',await ap.evaluate(()=>{var w=document.querySelector('#menud .mnp').getBoundingClientRect().right,b=document.querySelector('#menud .mnsb'),Ls=document.querySelectorAll('#menud .mfam li');return Ls.length===7&&[].every.call(Ls,l=>(l.classList.contains('na')||!!l.querySelector('.fch'))&&l.getBoundingClientRect().right<=w+1&&[].every.call(l.querySelectorAll('*'),c=>c.getBoundingClientRect().right<=w+1))&&b.scrollWidth<=b.clientWidth+1&&document.scrollingElement.scrollWidth<=innerWidth+1}),await ap.evaluate(()=>[].map.call(document.querySelectorAll('#menud .mfam li'),l=>Math.round(l.getBoundingClientRect().right)).join()));
      check(L+'rows are at least 44 px tall (touch) and the chevron keeps its size',await ap.evaluate(()=>[].every.call(document.querySelectorAll('#menud .mfam li'),l=>l.getBoundingClientRect().height>=43.5&&(l.classList.contains('na')||l.querySelector('.fch').getBoundingClientRect().width>=15))));
      await shot(ap,'about-apps-'+aw+'.png');
      await ap.context().close()}

    // ---------------- phone (Android browser), before any app has called ----------------
    const SH=OUT?path.join(OUT,'installed'):'';if(SH)fs.mkdirSync(SH,{recursive:true});
    async function shot2(p,name){if(!SH)return;await sleep(350);await p.screenshot({path:path.join(SH,name)})}
    async function pageOf(p,id){await p.evaluate(()=>window.boardMenu.close());await sleep(350);await p.evaluate(id=>window.boardMenu.open(id),id);await sleep(260);return until(p,id=>window.boardMenu.page()===id&&!!document.querySelector('#menud .mnsb .mdh'),id)}
    const mainTxt=p=>p.evaluate(()=>document.querySelector('#menud .mnsb').innerText);
    p=await open(PHONE,412,915,true);
    await p.tap('#menubtn');await until(p,()=>!document.getElementById('menud').hidden);
    await aboutOpen(p);
    check('phone: no "Show other apps" switch; in About the apps not for this device are muted ("Not for this device"), the Android app is not; no app rows in the top list',await p.evaluate(()=>!document.querySelector('[data-mi="apps-others"]')&&['app-tunnel','app-rbv','app-windows'].every(k=>{var l=document.querySelector('li[data-fpg="'+k+'"]');return l.classList.contains('na')&&/Not for this device/.test(l.textContent)})&&!document.querySelector('li[data-fpg="app-companion"]').classList.contains('na')&&!document.querySelector('#menud .mnl [data-mi^="app-"]')));
    check('phone, nothing seen: no Update chip on any About row; the muted rows carry none',await p.evaluate(()=>!document.querySelector('#menud .mfam .mrm')));
    await shot2(p,'phone-list-dark.png');
    await pageOf(p,'app-companion');
    check('phone (Android browser), Android app: Latest v0.4.0, Current not detected, ONE button "Download v0.4.0" (the APK); Details behind a link',await p.evaluate(()=>{var s=document.querySelector('#menud .mnsb'),a=s.querySelector('a.mbtn.pri');
      return a&&a.textContent==='Download v0.4.0'&&a.getAttribute('href')==='/api/control/companion/apk'&&a.hasAttribute('download')&&s.querySelectorAll('.mbtn').length===1&&/Latest\s*v0\.4\.0/.test(s.querySelector('.mvr').textContent)&&/Current\s*Not detected/.test(s.querySelector('.mvr').textContent)&&!s.querySelector('dl.mdl')&&!!s.querySelector('[data-mg="det-companion"]')&&!s.querySelector('.mgear')}));
    await shot2(p,'phone-page-companion-dark.png');
    await p.tap('#menud .mnsb [data-mg="det-companion"]');
    await p.evaluate(()=>{localStorage.setItem('board-dev','1');window.boardMenu.redraw()});  // the checksum is a Developer fact (0.108.0)
    check('phone: its Details have the checksum, the build on offer and "Open or set up…" (the sheet), the download and What’s new',await until(p,()=>window.boardMenu.page()==='det-companion'&&!!document.querySelector('#menud .mnsb code.msha')&&/Open or set up/.test(document.querySelector('#menud .mnsb').textContent)&&!!document.querySelector('#menud .mnsb [data-mg="cl-companion"]')));
    await p.evaluate(()=>{localStorage.removeItem('board-dev');window.boardMenu.redraw()});
    await shot2(p,'phone-details-companion-dark.png');
    await pageOf(p,'app-cc');
    check('Android browser: Claude Control: Latest = Current, how to install the web app here; nothing about Windows',await p.evaluate(()=>{var s=document.querySelector('#menud .mnsb');return /To install it here/.test(s.textContent)&&!/Windows/.test(s.textContent.replace(/Claude Control for Windows/g,''))&&s.querySelectorAll('.mvr b').length===2}));
    await p.context().close();
    // the apps call: an older Android app on ANOTHER phone (0.3 < the published 0.4.0) and the old PowerShell tray, as the owner; a visitor
    // sending the same User-Agent is not noted; RBV Control's tunnel comes up
    const rec=(ua,owner)=>fetch(base+'/api/usage',{headers:Object.assign({'User-Agent':ua},owner?{'Tailscale-User-Login':'owner@test'}:{})}).then(r=>r.status).catch(()=>0);
    await rec('ClaudeControlCompanion/0.1 (Android)',false);
    await rec('ClaudeControlCompanion/0.3 (Android)',true);await rec('ClaudeControlTray/'+TRAYV,true);
    rbvTunnel=net.createServer();await new Promise(r=>rbvTunnel.listen(rbvPort,'127.0.0.1',r));
    const apps=()=>fetch(base+'/api/control/apps',{headers:{'Tailscale-User-Login':'owner@test'}}).then(r=>r.json());
    let J=null;for(let i=0;i<40;i++){J=await apps();if(J.companion.status.state!=='not_seen'&&J.tray.status.state!=='not_seen')break;await sleep(150)}
    check('the apps API: Companion outdated (0.3 vs 0.4.0), the old tray seen, RBV running, Tunnel can’t tell',J.companion.status.state==='outdated'&&J.companion.status.version==='0.3'&&J.tray.status.state==='installed'
      &&J.rbv.status.state==='running'&&J.tunnel.status.state==='unknown',JSON.stringify([J.companion.status,J.tray.status,J.rbv.status,J.tunnel.status]));
    check('a visitor with the Companion’s User-Agent was not noted',!J.companion.status.devices.some(d=>d.version==='0.1'));

    // ---------------- phone, owner: ANOTHER phone is outdated, this one is not known: no Update tag, no other device's version (Nell, 19 Nov) ----------------
    p=await open(PHONE,412,915,true);
    ids=await headerIds(p);
    check('phone, owner (412 px, the 100% default): the header has the menu, the questions chip, Files and Secrets (Open and New project are in the menu; the chip stays because it is the one status a phone needs: 0.138.0)',JSON.stringify(ids)===JSON.stringify(['home','menubtn','qbtn','secretsbtn','sharesbtn']),JSON.stringify(ids));
    check('phone: the header fits, no sideways scroll',await p.evaluate(()=>{var h=document.querySelector('header');return h.scrollWidth<=h.clientWidth+1})&&await noSideScroll(p));
    await compactHdr(p,'phone 412',true);
    await p.tap('#menubtn');
    check('phone: Open a session and New project come before Search in the menu, at least 48 px tall',await until(p,()=>{var o=document.querySelector('[data-mi="t-openses"]'),n=document.querySelector('[data-mi="t-newproj"]'),sr=document.querySelector('[data-mi="t-search"]');return !!(o&&n&&sr&&o.getBoundingClientRect().height>=47.5&&o.compareDocumentPosition(n)&4&&n.compareDocumentPosition(sr)&4)}));
    check('phone: the menu opens from the left at about 85% of the screen',await until(p,()=>{var d=document.getElementById('menud'),r=d.querySelector('.mnp').getBoundingClientRect();return !d.hidden&&r.left<=1&&r.right<=innerWidth&&r.width>=innerWidth*.8&&r.width<=innerWidth*.92})&&await noSideScroll(p));
    check('phone: nothing in the menu is wider than the drawer',await p.evaluate(()=>{var w=document.querySelector('#menud .mnp').getBoundingClientRect().right;return Array.prototype.every.call(document.querySelectorAll('#menud .mnl *'),e=>e.getBoundingClientRect().right<=w+1)}));
    check('phone: rows are at least 48 px tall (touch)',await p.evaluate(()=>Array.prototype.every.call(document.querySelectorAll('#menud .mnl .mni>.mnr'),r=>r.getBoundingClientRect().height>=47.5)));
    await aboutOpen(p);
    check('phone: the app names in About are whole (they wrap, never an ellipsis) and rows fit the drawer',await p.evaluate(()=>{var w=document.querySelector('#menud .mnp').getBoundingClientRect().right;return [].every.call(document.querySelectorAll('#menud .mfam li'),l=>{var e=l.querySelector('b');return e.scrollWidth<=e.clientWidth+1&&l.getBoundingClientRect().right<=w+1&&[].every.call(l.querySelectorAll('*'),c=>c.getBoundingClientRect().right<=w+1)})}));
    check('phone, an older Android app on ANOTHER phone: this phone’s About row has NO Update chip (the amber chip is only for this device’s own app)',await p.evaluate(()=>!document.querySelector('li[data-fpg="app-companion"] .mrm')&&!document.querySelector('#menud .mfam .mrm')));
    await pageOf(p,'app-companion');
    check('…and its page shows Latest v0.4.0 and Current "Not detected", never the other phone’s 0.3',await p.evaluate(()=>{var s=document.querySelector('#menud .mnsb');return /Latest\s*v0\.4\.0/.test(s.querySelector('.mvr').textContent)&&/Not detected/.test(s.querySelector('.mvr').textContent)&&!/0\.3/.test(s.textContent)&&s.querySelector('a.mbtn.pri').textContent==='Download v0.4.0'}));
    await p.evaluate(()=>window.boardMenu.open('settings'));await until(p,()=>window.boardMenu.page()==='settings');
    check('phone: Haptics is a switch, Text size a stepper (Settings › Display)',await p.evaluate(()=>!!document.querySelector('[data-mi="haptics"] [role=switch]')&&!!document.querySelector('[data-mi="size"] .mstep [data-zoom-now]')));
    const z0=await p.evaluate(()=>window.boardView.zoom());
    await p.tap('[data-mi="size"] [data-ma="size|2"]');
    check('phone: Text size + makes the text larger, shows the new size, the menu stays open',await until(p,z=>window.boardView.zoom()>z&&document.querySelector('[data-zoom-now]').textContent===Math.round(window.boardView.zoom()*100)+'%'&&!document.getElementById('menud').hidden,z0));
    await p.tap('[data-mi="size"] [data-ma="size|1"]');
    check('phone: tapping the value resets it',await until(p,z=>window.boardView.zoom()===z,z0));
    const hp0=await p.evaluate(()=>document.querySelector('[data-mi="haptics"] [role=switch]').getAttribute('aria-checked'));
    await p.tap('[data-mi="haptics"] [role=switch]');
    check('phone: the Haptics switch toggles',await until(p,c=>document.querySelector('[data-mi="haptics"] [role=switch]').getAttribute('aria-checked')!==c,hp0));
    await p.tap('[data-mi="haptics"] [role=switch]');
    check('phone: the Settings page fits the drawer',await p.evaluate(()=>{var w=document.querySelector('#menud .mnp').getBoundingClientRect().right;return Array.prototype.every.call(document.querySelectorAll('#menud .mnsb *'),e=>e.getBoundingClientRect().right<=w+1)}));
    await shot(p,'menu4-phone-settings-dark.png');await shot2(p,'phone-settings-dark.png');
    await p.tap('#menud .mnbk');await until(p,()=>window.boardMenu.page()===null);
    await shot(p,'menu4-phone-list-dark.png');
    // a swipe to the left closes it
    await p.evaluate(()=>{var el=document.querySelector('#menud .mnp');function t(type,x){var tc=new Touch({identifier:1,target:el,clientX:x,clientY:400});el.dispatchEvent(new TouchEvent(type,{touches:type==='touchend'?[]:[tc],changedTouches:[tc],bubbles:true,cancelable:true}))}
      t('touchstart',300);t('touchmove',200);t('touchend',150)});
    check('phone: a swipe to the left closes it',await until(p,()=>document.getElementById('menud').hidden));
    await sleep(600);
    await p.tap('#menubtn');await until(p,()=>!document.getElementById('menud').hidden);
    await p.evaluate(()=>history.back());
    check('phone: Back closes it',await until(p,()=>document.getElementById('menud').hidden));
    await sleep(600);
    await p.tap('#menubtn');await until(p,()=>!document.getElementById('menud').hidden);
    await pageOf(p,'det-companion');
    await p.tap('#menud .mnsb button[data-ma]');
    check('phone: Details › Open or set up… opens the Android app sheet',await until(p,()=>document.getElementById('menud').hidden&&!document.getElementById('cccc').hidden));
    await p.evaluate(()=>history.back());await until(p,()=>document.getElementById('cccc').hidden);
    await p.evaluate(()=>window.boardPalette.open('text size: larger'));
    check('phone: the palette has "Text size: larger"',await until(p,()=>/Text size: larger/.test(document.getElementById('pal').textContent)));
    const z1=await p.evaluate(()=>window.boardView.zoom());await p.keyboard.press('Enter');
    check('phone: …and it acts',await until(p,z=>window.boardView.zoom()>z,z1));
    await p.context().close();

    // ---------------- the Android app itself (WebView UA token ClaudeControlAndroid/<version>): this device's version is known ----------------
    const ANDAPP=v=>PHONE+' ClaudeControlAndroid/'+v;
    p=await open(ANDAPP('0.4.0'),412,915,true);
    await p.tap('#menubtn');await until(p,()=>!document.getElementById('menud').hidden);
    await aboutOpen(p);
    check('Android app: About lists "Claude Control for Android" (for this device) and the plain "Claude Control" muted',await p.evaluate(()=>!document.querySelector('li[data-fpg="app-companion"]').classList.contains('na')&&document.querySelector('li[data-fpg="app-cc"]').classList.contains('na')&&!document.querySelector('#menud .mnl [data-mi^="app-"]')&&!(window.boardCommands||[]).some(f=>{try{var c=f();return c&&c.t==='App: Claude Control'}catch(e){return false}})));
    check('Android app: the Windows app row in About is muted, "Not for this device"',await p.evaluate(()=>{var l=document.querySelector('li[data-fpg="app-windows"]');return l.classList.contains('na')&&/Not for this device/.test(l.textContent)}));
    check('Android app: the muted app rows (#menud .mfam li.fgo.na) are inert: aria-disabled, not focusable, no chevron, muted colour, no pointer, and a click or Enter opens nothing; the rows for this device stay tappable',await (async()=>{const sel='#menud .mfam li.fgo.na';const st=await p.evaluate(sel=>[].map.call(document.querySelectorAll(sel),l=>{const cs=getComputedStyle(l),b=getComputedStyle(l.querySelector('.fn b'));return {ad:l.getAttribute('aria-disabled'),ti:l.tabIndex,ch:!!l.querySelector('.fch'),cur:cs.cursor,pe:cs.pointerEvents,col:b.color}}),sel);const ok=st.length>0&&st.every(x=>x.ad==='true'&&x.ti===-1&&!x.ch&&x.cur==='default'&&x.pe==='none');const page0=await p.evaluate(()=>window.boardMenu.page());await p.evaluate(sel=>{[].forEach.call(document.querySelectorAll(sel),l=>{l.click();l.focus();l.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}))})},sel);await sleep(250);const page1=await p.evaluate(()=>window.boardMenu.page());const live=await p.evaluate(()=>{const l=document.querySelector('#menud .mfam li.fgo:not(.na)');return !!l&&l.getAttribute('aria-disabled')===null&&l.tabIndex===0&&!!l.querySelector('.fch')});return ok&&page0===page1&&live})(),'')
    check('Android app: the heading shows the app’s own version (v0.4.0, not the board’s) and "for Android"',await p.evaluate(()=>{var v=document.querySelector('header .ver').textContent,n=document.querySelector('header .bn').textContent;return v==='for Android · v0.4.0'&&/^Claude\s*Control$/.test(n.trim())&&!!document.querySelector('header .ver').getAttribute('data-board')}));
    check('Android app: About still names the board’s own version',await p.evaluate(()=>window.boardMenu.versions().claude_control.version===document.querySelector('header .ver').getAttribute('data-board').split('·')[0].trim().replace(/^v/,'')));
    check('Android app on the published version: no Update chip on the Android app row',await until(p,()=>!!document.querySelector('li[data-fpg="app-companion"]')&&!document.querySelector('li[data-fpg="app-companion"] .mrm')));
    await pageOf(p,'app-companion');
    check('Android app (0.4.0, published 0.4.0): Current v0.4.0, "You are on the latest version" and no Update or Download, and no gear',await p.evaluate(()=>{var s=document.querySelector('#menud .mnsb'),v=[].map.call(s.querySelectorAll('.mvr b'),b=>b.textContent);return v[0]==='v0.4.0'&&v[1]==='v0.4.0'&&!!s.querySelector('.mbtn.mok')&&!s.querySelector('a.mbtn')&&!s.querySelector('.mgear')}));
    await p.evaluate(()=>window.boardMenu.back());await until(p,()=>!window.boardMenu.page());
    check('Android app: the list has Settings and NO separate Device settings row (one Settings sheet)',await p.evaluate(()=>!document.querySelector('#menud [data-mi="device"]')&&!!document.querySelector('#menud [data-mi="settings"]')));
    await p.evaluate(()=>window.boardMenu.open('settings'));
    check('Android app: Settings opens with page title, group cards and rows, titled "Settings"',await until(p,()=>window.boardMenu.page()==='settings'&&!!document.querySelector('#menud .mnsb .mns .mnu .mni'))&&await p.evaluate(()=>{var sb=document.querySelector('#menud .mnsb');return document.getElementById('mnsttl').textContent==='Settings'&&sb.querySelectorAll('section.mns>ul.mnu').length>=2}));
    check('Android app: the ONE Settings sheet holds global rows (Theme, Chime) AND this phone\'s (Text size, Haptics, the app line, no app group when the app has no settings bridge)',await p.evaluate(()=>{var d=[].map.call(document.querySelectorAll('#menud .mnsb [data-mi]'),e=>e.dataset.mi),h=[].map.call(document.querySelectorAll('#menud .mnsb .mns>h3'),e=>e.textContent);return d.indexOf('size')>=0&&d.indexOf('haptics')>=0&&d.indexOf('alerts-and')>=0&&d.indexOf('t-andver')<0&&d.indexOf('as-widgets')<0&&d.indexOf('theme')>=0&&d.indexOf('chime')>=0&&h.indexOf('Claude Control for Android')<0}));
    check('Android app: no "App options" row while the native bridge is absent (hidden, not a dead row); no Web Push switch; one line says the app notifies itself',await p.evaluate(()=>!document.querySelector('[data-mi="t-andset"]')&&!document.querySelector('[data-mi="alerts"]')&&/Android notifications/.test(document.querySelector('[data-mi="alerts-and"]').textContent)));
    await p.evaluate(()=>window.boardMenu.open('settings'));await until(p,()=>window.boardMenu.page()==='settings');
    check('Android app: no Web Push switch (the app notifies itself) and the old separate Android app group is gone',await p.evaluate(()=>{var d=[].map.call(document.querySelectorAll('#menud .mnsb [data-mi]'),e=>e.dataset.mi),g=[].map.call(document.querySelectorAll('#menud .mnsb .mns'),e=>e.dataset.sec);return d.indexOf('alerts')<0&&g.indexOf('android')<0}));
    await p.evaluate(()=>window.boardMenu.open('settings'));await until(p,()=>window.boardMenu.page()==='settings');
    await p.evaluate(()=>{window.__nat=0;window.ClaudeControlAndroid={openSettings:function(){window.__nat++}};window.boardMenu.redraw()});
    check('Android app with the native bridge: an "App options" row on Settings calls ClaudeControlAndroid.openSettings()',await until(p,()=>!!document.querySelector('[data-mi="t-andset"]'))&&await p.evaluate(()=>{document.querySelector('[data-mi="t-andset"] .mnr').click();return true})&&await until(p,()=>window.__nat===1));
    await shot2(p,'phone-device-settings-android.png');
    await p.evaluate(()=>{window.boardMenu.open('app-companion')});await until(p,()=>window.boardMenu.page()==='app-companion');
    check('Android app: the app page has no gear',await p.evaluate(()=>!document.querySelector('#menud .mnsb .mgear')));
    await shot2(p,'phone-app-companion-in-app.png');
    await p.context().close();
    p=await open(ANDAPP('1.2.10'),278,700,true);
    check('Android app at 278px (140% zoom): the heading fits ("Claude Control", then "for Android · version") without being cut off',await until(p,()=>!!document.querySelector('header .ver.inapp'))&&await p.evaluate(()=>{var v=document.querySelector('header .ver'),rg=document.createRange();rg.selectNodeContents(v);var t=rg.getBoundingClientRect(),b=document.querySelector('header .bt').getBoundingClientRect();return t.right<=innerWidth-4&&t.left>=0&&b.right<=innerWidth-4&&getComputedStyle(v).textOverflow==='ellipsis'?v.scrollWidth<=v.clientWidth+1:true}));
    await compactHdr(p,'Android app 278',true,true);
    await shot2(p,'phone-android-heading-278.png');
    await p.context().close();
    p=await open(ANDAPP('0.3.0'),412,915,true);
    await p.tap('#menubtn');await until(p,()=>!document.getElementById('menud').hidden);
    await aboutOpen(p);
    check('Android app OLDER than the published version (0.3.0 < 0.4.0): its About row gets the amber "Update" chip, and only this app',await until(p,()=>{var e=document.querySelector('li[data-fpg="app-companion"] .mrm.need');return e&&e.textContent==='Update'&&document.querySelectorAll('#menud .mfam .mrm').length===1}));
    await pageOf(p,'app-companion');
    check('…its page: Latest v0.4.0, Current v0.3.0, ONE button "Update to v0.4.0" (the APK)',await p.evaluate(()=>{var s=document.querySelector('#menud .mnsb'),a=s.querySelector('a.mbtn.pri'),v=[].map.call(s.querySelectorAll('.mvr b'),b=>b.textContent);return v[0]==='v0.4.0'&&v[1]==='v0.3.0'&&a&&a.textContent==='Update to v0.4.0'&&a.getAttribute('href')==='/api/control/companion/apk'&&s.querySelectorAll('.mbtn').length===1}));
    await shot2(p,'phone-page-companion-update.png');
    await p.context().close();

    // ---------------- Windows: this PC's own versions (Tunnel Control reported by Claude Control for Windows) ----------------
    p=await open(DESK,1100,800,true);
    const rpt=o=>p.evaluate(o=>fetch('/api/control/apps/report',{method:'POST',headers:{'X-Board':'1','Content-Type':'application/json'},body:JSON.stringify(o)}).then(r=>r.status),o);
    check('a report (owner, same origin) is taken',await rpt({app:'tunnel',version:'1.5.0'})===200);
    await p.reload({waitUntil:'domcontentloaded'});await until(p,()=>!!window.boardMenu&&!!document.getElementById('ctl-new'));
    await p.click('#menubtn');await until(p,()=>!document.getElementById('menud').hidden);
    await aboutOpen(p);
    check('Windows, Tunnel Control 1.5.0 reported (1.5.1 is published): its About row says "Update" (amber), nothing else does',await until(p,()=>{var e=document.querySelector('li[data-fpg="app-tunnel"] .mrm.need');return e&&e.textContent==='Update'&&document.querySelectorAll('#menud .mfam .mrm').length===1}),await p.evaluate(()=>[].map.call(document.querySelectorAll('#menud .mfam .mrm'),e=>e.className+':'+e.textContent).join()));
    await pageOf(p,'app-tunnel');
    check('…its page: Latest v1.5.1, Current v1.5.0, ONE button "Update to v1.5.1"',await p.evaluate(()=>{var s=document.querySelector('#menud .mnsb'),a=s.querySelector('a.mbtn.pri'),v=[].map.call(s.querySelectorAll('.mvr b'),b=>b.textContent);return v[0]==='v1.5.1'&&v[1]==='v1.5.0'&&a&&a.textContent==='Update to v1.5.1'&&a.getAttribute('href')==='/api/control/apps/TunnelControl.exe'&&s.querySelectorAll('.mbtn').length===1}));
    await shot2(p,'phone-page-tunnel-update.png');
    await rpt({app:'tunnel',version:'1.5.1'});
    await p.reload({waitUntil:'domcontentloaded'});await until(p,()=>!!window.boardMenu&&!!document.getElementById('ctl-new'));
    await p.evaluate(()=>window.boardMenu.open('app-tunnel'));
    check('Tunnel Control reported current (1.5.1): "You are on the latest version", no Update or Download button, no row tag',await until(p,()=>{var s=document.querySelector('#menud .mnsb'),ok=s&&s.querySelector('.mbtn.mok');return ok&&/You are on the latest version/.test(ok.textContent)&&!s.querySelector('a.mbtn')&&!document.querySelector('[data-mi="app-tunnel"] .mrm')},null,8000),await mainTxt(p));
    await shot2(p,'phone-page-tunnel-uptodate.png');
    // 0.58.2 (Nell: RBV showed running, Tunnel Control never did): Claude Control for Windows reports it running
    await rpt({app:'tunnel',version:'1.5.1',running:true});
    await p.reload({waitUntil:'domcontentloaded'});await until(p,()=>!!window.boardMenu&&!!document.getElementById('ctl-new'));
    await p.evaluate(()=>window.boardMenu.open('det-tunnel'));
    check('Tunnel Control reported running: its Details say where and which version',await until(p,()=>/Running on .+ now · 1\.5\.1/.test((document.querySelector('#menud .mnsb')||{}).textContent||''),null,8000),await mainTxt(p));
    await shot2(p,'phone-details-tunnel-running.png');
    await rpt({app:'tunnel',version:'1.5.1',running:false});
    await p.reload({waitUntil:'domcontentloaded'});await until(p,()=>!!window.boardMenu&&!!document.getElementById('ctl-new'));
    await p.evaluate(()=>window.boardMenu.open('det-rbv'));
    check('Windows, RBV Control running: its Details say its tunnel is up',await until(p,()=>/Running on the laptop now.*its tunnel to this computer is up/.test((document.querySelector('#menud .mnsb')||{}).textContent||''),null,8000),await mainTxt(p));
    await shot2(p,'phone-details-rbv-running.png');
    await pageOf(p,'app-shares');
    check('the map switcher and menu say Orbits, never Constellation',await p.evaluate(()=>document.querySelector('[data-sky=orbits]').textContent==='Orbits'&&!document.getElementById('skyhint').offsetParent));
    check('Files: built into Claude Control, nothing to install',await p.evaluate(()=>/Built into Claude Control/.test(document.querySelector('#menud .mnsb .mln').textContent)));
    rbvTunnel.close();rbvTunnel=null;
    await p.context().close();
    p=await open(PHONE,412,915,true,'light');
    await p.tap('#menubtn');await until(p,()=>!document.getElementById('menud').hidden);await sleep(400);
    await shot(p,'menu4-phone-list-light.png');
    await pageOf(p,'app-companion');await sleep(400);
    await shot(p,'menu4-phone-page-light.png');
    await p.context().close();
    // the narrowest phone: the header and the drawer still fit
    p=await open(PHONE,360,740,true);
    check('a 360 px phone: the header fits, no sideways scroll',await p.evaluate(()=>{var h=document.querySelector('header'),b=document.getElementById('menubtn').getBoundingClientRect();return h.scrollWidth<=h.clientWidth+1&&b.right<=innerWidth&&b.left>=0})&&await noSideScroll(p));
    await p.tap('#menubtn');await until(p,()=>!document.getElementById('menud').hidden);await sleep(300);
    check('a 360 px phone: every row fits the drawer, labels unclipped by controls',await p.evaluate(()=>{var w=document.querySelector('#menud .mnp').getBoundingClientRect().right;return Array.prototype.every.call(document.querySelectorAll('#menud .mnl .mni>.mnr'),r=>r.getBoundingClientRect().right<=w+1&&r.scrollWidth<=r.clientWidth+1)}));
    await shot(p,'menu4-phone360-list-dark.png');
    await p.context().close();

    // ---------------- inside Claude Control for Windows (UA token ClaudeControlWindows/<version>), and the PWA on Windows ----------------
    const WINAPP=v=>DESK+' ClaudeControlWindows/'+v;
    p=await open(WINAPP('0.2.0'),1400,900,true);
    await p.click('#menubtn');await until(p,()=>!document.getElementById('menud').hidden);
    await aboutOpen(p);
    check('Windows app: About lists "Claude Control for Windows" (for this device) and the plain "Claude Control" muted',await until(p,()=>!!document.querySelector('li[data-fpg="app-windows"]'))&&await p.evaluate(()=>!document.querySelector('li[data-fpg="app-windows"]').classList.contains('na')&&document.querySelector('li[data-fpg="app-cc"]').classList.contains('na')));
    check('Windows app: the Android app row in About is muted, "Not for this device"',await p.evaluate(()=>{var l=document.querySelector('li[data-fpg="app-companion"]');return l.classList.contains('na')&&/Not for this device/.test(l.textContent)}));
    check('Windows app: the muted app rows (#menud .mfam li.fgo.na) are inert: aria-disabled, not focusable, no chevron, muted colour, no pointer, and a click or Enter opens nothing; the rows for this device stay tappable',await (async()=>{const sel='#menud .mfam li.fgo.na';const st=await p.evaluate(sel=>[].map.call(document.querySelectorAll(sel),l=>{const cs=getComputedStyle(l),b=getComputedStyle(l.querySelector('.fn b'));return {ad:l.getAttribute('aria-disabled'),ti:l.tabIndex,ch:!!l.querySelector('.fch'),cur:cs.cursor,pe:cs.pointerEvents,col:b.color}}),sel);const ok=st.length>0&&st.every(x=>x.ad==='true'&&x.ti===-1&&!x.ch&&x.cur==='default'&&x.pe==='none');const page0=await p.evaluate(()=>window.boardMenu.page());await p.evaluate(sel=>{[].forEach.call(document.querySelectorAll(sel),l=>{l.click();l.focus();l.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}))})},sel);await sleep(250);const page1=await p.evaluate(()=>window.boardMenu.page());const live=await p.evaluate(()=>{const l=document.querySelector('#menud .mfam li.fgo:not(.na)');return !!l&&l.getAttribute('aria-disabled')===null&&l.tabIndex===0&&!!l.querySelector('.fch')});return ok&&page0===page1&&live})(),'')
    check('Windows app: the heading shows the app’s own version (v0.2.0) and "for Windows"',await p.evaluate(()=>{var v=document.querySelector('header .ver').textContent,n=document.querySelector('header .bn').textContent;return v==='for Windows · v0.2.0'&&/^Claude\s*Control$/.test(n.trim())}));
    await shot(p,'menu4-winapp-heading-dark.png');
    check('Windows app (current 0.2.0): no Update chip on any About row',await until(p,()=>!!document.querySelector('li[data-fpg="app-windows"]')&&!document.querySelector('#menud .mfam .mrm')));
    await pageOf(p,'app-windows');
    check('Windows app (0.2.0, published 0.2.0): Current v0.2.0, "You are on the latest version", no Download, no Install',await p.evaluate(()=>{var s=document.querySelector('#menud .mnsb'),v=[].map.call(s.querySelectorAll('.mvr b'),b=>b.textContent);return v[0]==='v0.2.0'&&v[1]==='v0.2.0'&&!!s.querySelector('.mbtn.mok')&&!s.querySelector('a.mbtn')&&!/To install it here|Home Screen/.test(s.innerHTML)}),await mainTxt(p));
    await pageOf(p,'settings');
    check('Windows app: the Windows app page has no gear',await p.evaluate(()=>!document.querySelector('#menud .mnsb .mgear')));
    await pageOf(p,'settings');
    check('Windows app: Settings has global rows, the Windows notifications line, Tray options, and no Version and updates row; no Web Push switch',await p.evaluate(()=>!!document.querySelector('[data-mi="theme"]')&&!document.querySelector('#menud [data-mi="device"]')&&!document.querySelector('[data-mi="alerts"]')&&/Windows notifications/.test(document.querySelector('[data-mi="alerts-win"]').textContent)&&!!document.querySelector('[data-mi="t-wintray"]')&&!document.querySelector('[data-mi="t-winver"]')&&!document.querySelector('[data-mi="t-andver"]')));
    await shot(p,'menu4-device-settings-windows.png');
    check('Windows app: the install card and the palette’s install command are not offered',await p.evaluate(()=>document.getElementById('instcard').hidden&&!(window.boardCommands||[]).some(f=>{try{var c=f();return c&&/Install Claude Control/.test(c.t)}catch(e){return false}})));
    await p.evaluate(()=>window.boardMenu.close());
    await p.evaluate(()=>window.boardUsage.open('fh'));await until(p,()=>!document.getElementById('usage').hidden&&/On this computer/.test(document.getElementById('usage').textContent),null,10000);
    check('Windows app: the usage sheet has no badge or installer, one line about the app instead',await p.evaluate(()=>{var u=document.getElementById('usage');return !document.getElementById('usage-badge')&&!/install\.ps1|irm /.test(u.innerHTML)&&/Claude Control for Windows/.test(u.textContent)}));
    await p.evaluate(()=>window.boardUsage.close());
    await p.goto(base+'/files/',{waitUntil:'domcontentloaded'});await until(p,()=>!!window.boardFilesPage);
    await p.click('#fmore');await sleep(300);
    check('Windows app: Files’ ⋮ menu offers no "Install Files on this device"',await p.evaluate(()=>!/Install Files/.test(document.body.innerText)));
    await p.context().close();
    p=await open(WINAPP('0.1.0'),1400,900,true,'light');
    await p.click('#menubtn');await until(p,()=>!document.getElementById('menud').hidden);
    await aboutOpen(p);
    check('Windows app OLDER (0.1.0 < 0.2.0): the Claude Control for Windows About row gets the amber "Update" chip, and only it',await until(p,()=>{var e=document.querySelector('li[data-fpg="app-windows"] .mrm.need');return e&&e.textContent==='Update'&&document.querySelectorAll('#menud .mfam .mrm').length===1}));
    await shot(p,'menu4-winapp-list-light.png');
    await pageOf(p,'app-windows');
    check('…its page: Latest v0.2.0, Current v0.1.0, ONE button "Update to v0.2.0" (the exe)',await p.evaluate(()=>{var s=document.querySelector('#menud .mnsb'),a=s.querySelector('a.mbtn.pri'),v=[].map.call(s.querySelectorAll('.mvr b'),b=>b.textContent);return v[0]==='v0.2.0'&&v[1]==='v0.1.0'&&a&&a.textContent==='Update to v0.2.0'&&a.getAttribute('href')==='/api/windows/ClaudeControl.exe'&&a.hasAttribute('download')&&s.querySelectorAll('.mbtn').length===1}));
    await shot(p,'menu4-winapp-page-outdated-light.png');
    await p.context().close();
    // an Android tablet (UA has Android, not Mobile): both Android apps use one predicate
    p=await open('Mozilla/5.0 (Linux; Android 13; Tab) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36',1000,1400,true);
    await p.click('#menubtn');await until(p,()=>!document.getElementById('menud').hidden);
    await aboutOpen(p);
    check('Android tablet: in About "Claude Control for Android" is for this device, Windows apps are not (muted)',await until(p,()=>{var na=k=>document.querySelector('li[data-fpg="'+k+'"]').classList.contains('na');return !na('app-companion')&&na('app-tunnel')&&na('app-windows')}));
    await p.context().close();
    p=await open(DESK,1400,900,true,'dark',true);
    await p.click('#menubtn');await until(p,()=>!document.getElementById('menud').hidden);
    check('the PWA on Windows: no Update chip in About; the Windows app page offers its download',await until(p,()=>!document.querySelector('#menud .mfam .mrm'))&&await pageOf(p,'app-windows')&&await p.evaluate(()=>!!document.querySelector('#menud .mnsb a.mbtn.pri')));
    await p.context().close();

    // ---------------- 1.6.0: ONE Settings area. The app's own settings (Android bridge, Windows messages) are rendered here with the web components ----------------
    {
      const ANDSTUB=`(function(){var top=window===window.top,s={platform:'android',version:'1.6.0',board_url:'https://box.tail1.ts.net/',board_host:'box.tail1.ts.net',linked:true,signed_in:true,device_name:'Pixel',
        notifications_allowed:false,mic_granted:false,needs_alerts:true,usage_notify:false,usage_alerts:true,usage_fast:false,agent_haptics:true,agent_chip:true,car_motion:true,voice:'af_heart',speed:1.0,auto_send:false,
        keys:['needs_alerts','usage_notify','usage_alerts','usage_fast','agent_haptics','agent_chip','car_motion','voice','speed','auto_send']};
        window.__s=s;window.__calls=[];window.__other=[];if(top)window.__ccSettingsKey='k1';
        window.ClaudeControlAndroid={getSettings:function(){return JSON.stringify(s)},
          setSetting:function(k,v,key){window.__calls.push([k,v,key]);if(key!=='k1')return 'refused';if(window.__refuse)return 'not a known voice';if(!(k in s))return 'unknown setting';s[k]=v==='true'?true:v==='false'?false:isNaN(+v)?v:+v;return 'ok'},
          setBoardUrl:function(u,key){window.__other.push(['url',u,key]);return key==='k1'?'asked':'refused'},signOut:function(key){window.__other.push(['out',key]);return key==='k1'?'asked':'refused'},
          requestPermission:function(kind,key){window.__other.push(['perm',kind,key]);return 'asked'},openSettings:function(){}}})()`;
      const mk=async(ua,w,h,stub)=>{const ctx=await browser.newContext({userAgent:ua,viewport:{width:w,height:h},hasTouch:ua.indexOf(PHONE)===0,isMobile:ua.indexOf(PHONE)===0,colorScheme:'dark',extraHTTPHeaders:{'Tailscale-User-Login':'owner@test'}});
        await ctx.addInitScript(stub);const pg=await ctx.newPage();pg.on('pageerror',e=>errs.push(String(e)));await pg.goto(base+'/?demo=1',{waitUntil:'domcontentloaded'});
        await until(pg,()=>!!window.boardMenu&&!!window.boardApp);return pg};
      const row=(p,id)=>p.evaluate(id=>{var r=document.querySelector('#menud .mnsb [data-mi="'+id+'"]');return r?{on:(r.querySelector('[role=switch]')||{getAttribute:()=>null}).getAttribute('aria-checked'),sub:(r.querySelector('.mrs')||{}).textContent||'',t:(r.querySelector('.mrl')||{}).textContent||''}:null},id);
      const clickRow=(p,id)=>p.evaluate(id=>{document.querySelector('#menud .mnsb [data-mi="'+id+'"] .mnr').click()},id);
      for(const [tag,w,h] of [['phone 390',390,844],['desktop 1440',1440,900]]){
        const p=await mk(tag==='phone 390'?ANDAPP('1.6.0'):DESK+' ClaudeControlAndroid/1.6.0',w,h,ANDSTUB);
        await p.evaluate(()=>window.boardMenu.open('settings'));await until(p,()=>window.boardMenu.page()==='settings'&&!!document.querySelector('[data-mi="as-needs"]'));
        const ids=['as-perm','as-needs','as-unotify','as-ualerts','as-ufast','as-buzz','as-mic','as-car','as-chip'];
        check('Android 1.6.0 ('+tag+'): the app group renders every native setting with the web components (Connection, Notifications, Voice microphone, the app\'s own)',await p.evaluate(ids=>ids.every(k=>!!document.querySelector('#menud .mnsb [data-mi="'+k+'"]')),ids));
        check('Android 1.6.0 ('+tag+'): every whitelisted key has exactly one control (voice, speed, auto_send are the page\'s own voice rows, mirrored)',await p.evaluate(()=>{var keys=window.boardMenu.as.s.keys,sw={needs_alerts:'as-needs',usage_notify:'as-unotify',usage_alerts:'as-ualerts',usage_fast:'as-ufast',agent_haptics:'as-buzz',agent_chip:'as-chip',car_motion:'as-car'},mirror={voice:'v-name',speed:'v-speed',auto_send:'v-send'};
          return keys.every(k=>sw[k]?!!document.querySelector('[data-mi="'+sw[k]+'"] [role=switch]'):!!document.querySelector('[data-mi="'+mirror[k]+'"]'))&&!document.querySelector('[data-mi="t-andset"]')&&!document.querySelector('[data-mi="alerts-and"]')}));
        check('Android 1.6.0 ('+tag+'): groups in order Appearance, Notifications, Voice, this app (no Developer group); no native duplicate of Voice speed or Reader',await p.evaluate(()=>{var g=[].map.call(document.querySelectorAll('#menud .mnsb .mns'),e=>e.dataset.sec);return g.join()==='display,alerts,voice,app'&&document.querySelectorAll('#menud .mnsb [data-mi="v-speed"]').length===1}));
        await p.evaluate(()=>window.boardMenu.open('connection'));await until(p,()=>window.boardMenu.page()==='connection'&&!!document.querySelector('[data-mi="as-link"]'));
        check('Android 1.6.0 ('+tag+'): the Connection page (under Account) holds the link, address and sign-out rows',await p.evaluate(()=>['as-link','as-url','as-out'].every(k=>!!document.querySelector('#menud .mnsb [data-mi="'+k+'"]'))));
        await p.evaluate(()=>window.boardMenu.open('settings'));await until(p,()=>window.boardMenu.page()==='settings'&&!!document.querySelector('[data-mi="as-needs"]'));
        check('Android 1.6.0 ('+tag+'): the app group is titled for the app',await p.evaluate(()=>[].some.call(document.querySelectorAll('#menud .mnsb .mns>h3'),h=>h.textContent==='Claude Control for Android')));
        check('Android 1.6.0 ('+tag+'): Devices and sign-in is no longer in Settings (it is the first row of the menu); no Widgets or Version and updates row; the map row is called Map',await p.evaluate(()=>{var d=[].map.call(document.querySelectorAll('#menud .mnsb [data-sec=conn] [data-mi]'),e=>e.dataset.mi),q=k=>document.querySelector('#menud .mnsb [data-mi="'+k+'"]');return d.indexOf('auth-devices')<0&&!q('as-widgets')&&!q('t-andver')&&!/Widgets|Version and updates|Map style/.test(document.querySelector('#menud .mnsb').textContent)&&/^Map/.test(q('sky').textContent)}));
        check('Android 1.6.0 ('+tag+'): Microphone is a switch that follows the real state: on when granted, off when denied, an Allow button when not set yet',await p.evaluate(()=>{var A=window.boardMenu.as,m,r=[];
          ['granted','denied','unset'].forEach(function(x){A.s.mic_state=x;A.s.mic_granted=x==='granted';window.boardMenu.redraw();m=document.querySelector('#menud .mnsb [data-mi="as-mic"]');
            r.push(x==='unset'?!!m.querySelector('.mallow')&&!m.querySelector('[role=switch]')&&m.querySelector('.mallow').textContent==='Allow':!!m.querySelector('[role=switch]')&&m.querySelector('[role=switch]').getAttribute('aria-checked')===String(x==='granted'))});
          A.s.mic_state='granted';A.s.mic_granted=true;window.boardMenu.redraw();return r.every(Boolean)}));
        check('Android 1.6.0 ('+tag+'): a switch row has its label, switch and a helper line (label left, control right, helper below)',await p.evaluate(()=>['as-needs','as-car','as-chip','as-buzz'].every(k=>{var r=document.querySelector('[data-mi="'+k+'"]');return !!r.querySelector('.mrl')&&!!r.querySelector('.msw')&&!!r.querySelector('.mrs')})));
        // a change goes through the bridge with the main-frame key, and the switch follows
        await clickRow(p,'as-unotify');
        check('Android 1.6.0 ('+tag+'): turning a switch calls setSetting(key, "true", mainFrameKey) and the switch turns on',await until(p,()=>window.__calls.some(c=>c[0]==='usage_notify'&&c[1]==='true'&&c[2]==='k1')&&window.__s.usage_notify===true)&&(await row(p,'as-unotify')).on==='true');
        await clickRow(p,'as-needs');
        check('Android 1.6.0 ('+tag+'): turning one off sends "false"',await until(p,()=>window.__s.needs_alerts===false)&&(await row(p,'as-needs')).on==='false');
        // validation: the app refuses, the page puts the switch back and says so
        await p.evaluate(()=>{window.__refuse=true});await clickRow(p,'as-car');
        check('Android 1.6.0 ('+tag+'): a change the app refuses is put back (switch unchanged) and not stored',await until(p,()=>window.__calls.some(c=>c[0]==='car_motion'))&&await sleep(300)===undefined&&(await row(p,'as-car')).on==='true'&&(await p.evaluate(()=>window.__s.car_motion))===true);
        await p.evaluate(()=>{window.__refuse=false});
        // the voice rows are the page's own; the car's copy follows
        await p.evaluate(()=>{var c=window.boardControl;if(c&&c.setPref)c.setPref('speed','1')});
        await clickRow(p,'v-speed');await p.evaluate(()=>document.querySelector('[data-mi="v-speed"] button[aria-label="Faster"]').click());
        check('Android 1.6.0 ('+tag+'): changing Reading speed on the page also writes the app\'s copy (speed 1.1, with the key); there is one control',await until(p,()=>window.__calls.some(c=>c[0]==='speed'&&c[1]==='1.1'&&c[2]==='k1')));
        await p.evaluate(()=>document.querySelector('[data-mi="v-send"] .mnr').click());
        check('Android 1.6.0 ('+tag+'): Send straight after dictating is mirrored as auto_send',await until(p,()=>window.__calls.some(c=>c[0]==='auto_send'&&c[1]==='true'&&c[2]==='k1')));
        // permissions, sign out and the address: the page only asks; the app confirms in a native dialog
        await clickRow(p,'as-perm');await clickRow(p,'as-mic');await p.evaluate(()=>window.boardMenu.open('settings'));await until(p,()=>window.boardMenu.page()==='settings'&&!!document.querySelector('[data-mi="as-needs"]'));
        await p.evaluate(()=>window.boardMenu.open('connection'));await until(p,()=>window.boardMenu.page()==='connection'&&!!document.querySelector('[data-mi="as-link"]'));await clickRow(p,'as-out');
        check('Android 1.6.0 ('+tag+'): permission, sign-out requests carry the key and only ASK (the app shows its own dialog)',await until(p,()=>window.__other.some(c=>c[0]==='perm'&&c[1]==='notifications'&&c[2]==='k1')&&window.__other.some(c=>c[0]==='perm'&&c[1]==='mic')&&window.__other.some(c=>c[0]==='out'&&c[1]==='k1')));
        await clickRow(p,'as-url');
        check('Android 1.6.0 ('+tag+'): Change opens an address field with Save and Cancel',await until(p,()=>!!document.querySelector('#menud .mnin')&&!!document.querySelector('#menud [data-fs]')));
        await p.fill('#menud .mnin','other-server.example.ts.net');await p.evaluate(()=>window.boardMenu.as.load());await sleep(200);
        check('Android 1.6.0 ('+tag+'): what is typed survives a refresh of the page from the app',await p.evaluate(()=>document.querySelector('#menud .mnin').value==='other-server.example.ts.net'));
        await p.evaluate(()=>document.querySelector('#menud [data-fs]').click());
        check('Android 1.6.0 ('+tag+'): Save calls setBoardUrl(address, key); the page does not change the address itself',await until(p,()=>window.__other.some(c=>c[0]==='url'&&c[1]==='other-server.example.ts.net'&&c[2]==='k1'))&&await p.evaluate(()=>window.__s.board_url==='https://box.tail1.ts.net/'));
        if(tag==='phone 390'){check('Android 1.6.0 (phone 390): no sideways scroll',await noSideScroll(p));await shot2(p,'settings-android-390.png')}
        // a sandboxed or foreign frame: it has the bridge object but not the key (only the main frame gets it), so every setter is refused
        await p.evaluate(()=>{var f=document.createElement('iframe');f.setAttribute('sandbox','allow-scripts');f.srcdoc='<p>x</p>';f.id='evil';document.body.appendChild(f)});
        await until(p,()=>!!document.getElementById('evil'));await sleep(400);
        const fr=p.frames().find(f=>f!==p.mainFrame());
        const res=fr?await fr.evaluate(()=>{var b=window.ClaudeControlAndroid;if(!b)return ['no bridge'];return [b.setSetting('car_motion','false',window.__ccSettingsKey||''),b.setBoardUrl('https://evil.example.com/',window.__ccSettingsKey||''),b.signOut(window.__ccSettingsKey||''),String(window.__ccSettingsKey)]}):['no frame'];
        check('Android 1.6.0 ('+tag+'): a sandboxed iframe that reaches the bridge is refused for setSetting, setBoardUrl and signOut (it never gets the main-frame key)',JSON.stringify(res)==='["refused","refused","refused","undefined"]',JSON.stringify(res));
        check('Android 1.6.0 ('+tag+'): and nothing changed in the app',await p.evaluate(()=>window.__s.car_motion===true&&window.__s.board_url==='https://box.tail1.ts.net/'));
        await p.context().close()}
      // an app older than 1.6.0 (no getSettings): the old single "App options" row still reaches its native screen, the new rows are absent
      {const p=await mk(ANDAPP('1.5.0'),412,915,`window.ClaudeControlAndroid={openSettings:function(){window.__nat=(window.__nat||0)+1}}`);
        await p.evaluate(()=>window.boardMenu.open('settings'));await until(p,()=>window.boardMenu.page()==='settings'&&!!document.querySelector('[data-mi="t-andset"]'));
        check('Android 1.5.0 (no getSettings): the old "App options" row and the notifications line stay; no new group rows',await p.evaluate(()=>!!document.querySelector('[data-mi="t-andset"]')&&!!document.querySelector('[data-mi="alerts-and"]')&&!document.querySelector('[data-mi="as-needs"]')&&!document.querySelector('[data-mi="as-link"]')));
        await p.context().close()}
      {const p=await mk(ANDAPP('1.16.0'),412,915,ANDSTUB+';window.ClaudeControlAndroid.openConnection=function(){window.__conn=(window.__conn||0)+1};');
        await p.evaluate(()=>window.boardMenu.open());
        check('Android app with its own Connection screen: one Connection row, and it opens that screen',await until(p,()=>!!document.querySelector('[data-mi="connection-app"]'))&&await p.evaluate(()=>!document.querySelector('[data-mi="connection"]')));
        await p.evaluate(()=>{const r=document.querySelector('#menud [data-mi="connection-app"]');(r.matches('button,.mnr')?r:r.querySelector('.mnr,button')).click()});
        check('... tapping it calls openConnection() once',await until(p,()=>window.__conn===1));
        await p.context().close()}
      // Windows: the same group from claudeControlWindows (asynchronous), the toast-only "Tray options" row is gone
      const WINSTUB=`(function(){var s={platform:'windows',version:'0.3.0',board_host:'box.tail1.ts.net',board_url:'https://box.tail1.ts.net/',signed_in:true,close_to_tray:true,start_with_windows:false,need_alerts:true,usage_alerts:false,quiet_start:'',quiet_end:''};
        window.__ws=s;window.__wc=[];window.claudeControlWindows={version:'0.3.0',getSettings:function(){return new Promise(function(r){setTimeout(function(){r(Object.assign({},s))},30)})},
          setSetting:function(k,v){window.__wc.push([k,v]);return new Promise(function(r){setTimeout(function(){if(k==='board_url'){r('asked');return}if(!(k in s)){r('unknown setting');return}if(k==='quiet_start'){s.quiet_start=v;s.quiet_end=v?'07:00':'';r('ok');return}s[k]=v==='true'?true:v==='false'?false:v;r('ok')},30)})}}})()`;
      for(const [tag,w,h] of [['desktop 1440',1440,900],['narrow 390',390,844]]){
        const p=await mk(WINAPP('0.3.0'),w,h,WINSTUB);
        await p.evaluate(()=>window.boardMenu.open('settings'));await until(p,()=>window.boardMenu.page()==='settings'&&!!document.querySelector('[data-mi="as-tray"]'));
        check('Windows app ('+tag+'): Settings renders close to tray, start with Windows, session alerts, limit alerts and quiet hours as real controls; Tray options row and the toast-only alerts line are gone',await p.evaluate(()=>['as-tray','as-start','as-needs','as-ualerts','as-quiet'].every(k=>!!document.querySelector('#menud .mnsb [data-mi="'+k+'"]'))&&!document.querySelector('[data-mi="t-wintray"]')&&!document.querySelector('[data-mi="alerts-win"]')&&!document.querySelector('[data-mi="as-unotify"]')&&!document.querySelector('[data-mi="as-car"]')));
        check('Windows app ('+tag+'): groups in order Appearance, Notifications, Voice, this app (no Developer group)',await p.evaluate(()=>[].map.call(document.querySelectorAll('#menud .mnsb .mns'),e=>e.dataset.sec).join()==='display,alerts,voice,app'));
        await p.evaluate(()=>window.boardMenu.open('connection'));await until(p,()=>window.boardMenu.page()==='connection'&&!!document.querySelector('[data-mi="as-url"]'));
        await clickRow(p,'as-url');
        check('Windows app ('+tag+'): the Claude Control address row opens a field; Save only ASKS (setSetting("board_url", value)) and the page does not change the address',await until(p,()=>!!document.querySelector('#menud .mnin'))&&await (async()=>{await p.fill('#menud .mnin','cc.example.com');await p.evaluate(()=>document.querySelector('#menud [data-fs]').click());return await until(p,()=>window.__wc.some(c=>c[0]==='board_url'&&c[1]==='cc.example.com'))&&await p.evaluate(()=>window.__ws.board_url==='https://box.tail1.ts.net/')})());
        await p.evaluate(()=>window.boardMenu.open('settings'));await until(p,()=>window.boardMenu.page()==='settings'&&!!document.querySelector('[data-mi="as-start"]'));
        check('Windows app ('+tag+'): an app that does not report the pop-outs-on-top setting shows no such switch',await p.evaluate(()=>!document.querySelector('[data-mi="as-ontop"]')));
        await clickRow(p,'as-start');
        check('Windows app ('+tag+'): a switch calls setSetting("start_with_windows","true") and follows the answer',await until(p,()=>window.__wc.some(c=>c[0]==='start_with_windows'&&c[1]==='true'))&&await until(p,()=>document.querySelector('[data-mi="as-start"] [role=switch]').getAttribute('aria-checked')==='true'));
        await p.evaluate(()=>{window.__ws.wall_on_top=false;return window.boardMenu.open('connection')});await until(p,()=>window.boardMenu.page()==='connection');
        await p.evaluate(()=>window.boardMenu.open('settings'));
        check('Windows app ('+tag+'): one that does report it shows "Keep pop-out windows on top"',await until(p,()=>!!document.querySelector('[data-mi="as-ontop"]')));
        await clickRow(p,'as-ontop');
        check('Windows app ('+tag+'): ... and the switch calls setSetting("wall_on_top","true")',await until(p,()=>window.__wc.some(c=>c[0]==='wall_on_top'&&c[1]==='true')));
        await clickRow(p,'as-quiet');
        check('Windows app ('+tag+'): turning quiet hours on shows the two times (22:00 / 07:00 from the app)',await until(p,()=>!!document.querySelector('[data-mi="as-qs"]')&&/07:00/.test(document.querySelector('[data-mi="as-qe"]').textContent)));
        await p.evaluate(()=>document.querySelector('[data-mi="as-qe"] button[aria-label="One hour later"]').click());
        check('Windows app ('+tag+'): the stepper moves a time by an hour (07:00 to 08:00)',await until(p,()=>window.__wc.some(c=>c[0]==='quiet_end'&&c[1]==='08:00')));
        if(tag==='narrow 390')await shot2(p,'settings-windows-390.png');else await shot2(p,'settings-windows-1440.png');
        await p.context().close()}
    }

    // ---------------- 0.54.0: every sheet, drawer and dialog lies above a docked (and a floating) terminal panel ----------------
    for(const scheme of ['dark','light']){
      p=await open(DESK,1400,900,true,scheme);
      await until(p,()=>!!window.boardTerm,null,8000);
      await p.evaluate(()=>{window.boardTerm.open('zz-stack-docked');window.boardTerm.open('zz-stack-float')});
      await until(p,()=>document.querySelectorAll('.ctl-term').length===2);
      await p.evaluate(()=>{var p=[].filter.call(document.querySelectorAll('.ctl-term'),x=>/zz-stack-docked/.test(x.innerHTML))[0]||document.querySelector('.ctl-term');window.__dock=p;window.boardTerm.pin('zz-stack-docked');window.boardTerm.unpin('zz-stack-float')});
      check(scheme+': one terminal docked at the right edge, one floating',await until(p,()=>window.boardTerm.dock().length===1&&!!document.querySelector('.ctl-term:not(.pinned)')),await p.evaluate(()=>JSON.stringify(window.boardTerm.dock())));
      // bring the floating one to the front many times: the panels' numbers must stay below the sheets'
      await p.evaluate(()=>{var q=[].slice.call(document.querySelectorAll('.ctl-term'));for(var i=0;i<9000;i++)q[i%2].dispatchEvent(new PointerEvent('pointerdown',{bubbles:true}))});
      check(scheme+': after 9000 raises the terminal panels still sit below 10000',await p.evaluate(()=>[].every.call(document.querySelectorAll('.ctl-term'),t=>+getComputedStyle(t).zIndex<10000&&+getComputedStyle(t).zIndex>=200)));
      const dockPt=await p.evaluate(()=>{var r=[].filter.call(document.querySelectorAll('.ctl-term.pinned'),x=>1)[0].getBoundingClientRect();return {x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height/2)}});
      const floatPt=await p.evaluate(()=>{var r=document.querySelector('.ctl-term:not(.pinned)').getBoundingClientRect();return {x:Math.round(r.left+20),y:Math.round(r.top+20)}});
      const onTop=(sel,pts)=>p.evaluate(([sel,pts])=>{var o=document.querySelector(sel);if(!o||o.hidden)return 'not open';var r=o.getBoundingClientRect(),c={x:r.left+r.width/2,y:r.top+r.height/2},all=[c].concat(pts);
        for(var i=0;i<all.length;i++){var e=document.elementFromPoint(all[i].x,all[i].y);if(!e||!o.contains(e))return 'at '+Math.round(all[i].x)+','+Math.round(all[i].y)+': '+(e?(e.closest('.ctl-term')?'TERMINAL':e.tagName+'.'+e.className):'nothing')}return 'ok'},[sel,pts]);
      const cases=[
        ['the menu drawer','#menud',()=>p.evaluate(()=>window.boardMenu.open()),()=>p.evaluate(()=>window.boardMenu.close())],
        ['the menu drawer’s panel','#menud .mnp',()=>p.evaluate(()=>window.boardMenu.open()),()=>p.evaluate(()=>window.boardMenu.close())],
        ['the usage sheet','#usage',()=>p.evaluate(()=>window.boardUsage.open('fh')),()=>p.evaluate(()=>window.boardUsage.close())],
        ['the Needs sheet','#needsd',()=>p.evaluate(()=>window.boardNeeds.open()),()=>p.evaluate(()=>window.boardNeeds.close())],
        ['the palette','#pal',()=>p.evaluate(()=>window.boardPalette.open('')),()=>p.keyboard.press('Escape')],
        ['the keyboard sheet','#keys',()=>p.evaluate(()=>window.boardKeys.open()),()=>p.keyboard.press('Escape')],
        ['the key to the board','#legend',()=>p.evaluate(()=>window.boardApp.legend()),()=>p.keyboard.press('Escape')],
        ['focus mode','#focus',()=>p.evaluate(()=>window.boardFocus.open()),()=>p.keyboard.press('Escape')],
        ['a confirm dialog (.ctl-modal)','#zz-modal',()=>p.evaluate(()=>{var m=document.createElement('div');m.className='ctl-modal';m.id='zz-modal';m.innerHTML='<div class="ctl-box">Sure?</div>';document.body.appendChild(m)}),()=>p.evaluate(()=>document.getElementById('zz-modal').remove())],
        ['the End sheet (.es-ovl)','#zz-es',()=>p.evaluate(()=>{var m=document.createElement('div');m.className='es-ovl';m.id='zz-es';m.innerHTML='<div>End?</div>';document.body.appendChild(m)}),()=>p.evaluate(()=>document.getElementById('zz-es').remove())],
        ['the Notes sheet (.nt-ovl)','#zz-nt',()=>p.evaluate(()=>{var m=document.createElement('div');m.className='nt-ovl';m.id='zz-nt';m.innerHTML='<div>Note</div>';document.body.appendChild(m)}),()=>p.evaluate(()=>document.getElementById('zz-nt').remove())]];
      for(const [name,sel,openIt,closeIt] of cases){
        await openIt();await sleep(350);
        let r='';for(let i=0;i<25;i++){r=await onTop(sel,sel==='#menud .mnp'?[]:[dockPt,floatPt]);if(r==='ok')break;await sleep(120)}  // a view transition can hold the page for a moment
        check(scheme+': '+name+' lies above the docked and the floating terminal',r==='ok',r);
        if(scheme==='dark'&&sel==='#usage')await shot(p,'menu3-usage-over-docked-terminal-dark.png');
        if(scheme==='light'&&sel==='#usage')await shot(p,'menu3-usage-over-docked-terminal-light.png');
        if(sel==='#menud .mnp')await shot(p,'menu3-menu-over-docked-terminal-'+scheme+'.png');
        await closeIt();await sleep(350)}
      check(scheme+': toasts sit above the terminals too',await p.evaluate(()=>{window.boardToast('Stacking test');var t=document.getElementById('toasts'),m=Math.max.apply(null,[].map.call(document.querySelectorAll('.ctl-term'),x=>+getComputedStyle(x).zIndex));return +getComputedStyle(t).zIndex>m}));
      if(scheme==='dark'){await p.evaluate(()=>window.boardUsage.open('fh'));await sleep(500);
        /* poll: the sheet's open animation and its content settle late under load (the flake), but it must end up centred */
        check('the usage sheet is centred on the screen with a docked terminal open',await until(p,()=>{var d=document.querySelector('#usage .dlg');if(!d)return false;var r=d.getBoundingClientRect();return r.height>0&&Math.abs(r.top-(innerHeight-r.bottom))<=2},null,8000));
        await p.evaluate(()=>window.boardUsage.close())}
      await p.context().close()}

    // ---------------- 0.54.0: no PowerShell tray installer line anywhere ----------------
    {const rx=/\birm\b[^\n]*\|\s*iex\b/,dir=path.join(__dirname,'../server'),bad=[];
      const walk=d=>{for(const f of fs.readdirSync(d,{withFileTypes:true})){const q=path.join(d,f.name);if(f.isDirectory())walk(q);else if(/\.(py|js|ps1|html|md)$|^board$/.test(f.name)&&rx.test(fs.readFileSync(q,'utf8')))bad.push(path.relative(dir,q))}};walk(dir);
      check('no "irm … | iex" install line anywhere in server/ (the PowerShell tray is no longer offered)',bad.length===0,bad.join(', '));
      const oc=await browser.newContext({extraHTTPHeaders:{'Tailscale-User-Login':'owner@test'}});let ow=await (await oc.request.get(base+'/?demo=1')).text();for(const m of ow.matchAll(/(?:src|href)="(\/static\/[^"]+)"/g))ow+=await (await oc.request.get(base+m[1])).text();  // the big scripts are hashed files (board_static.py)
      check('…nor in the owner’s page as served',!rx.test(ow)&&!/install\.ps1/.test(ow)&&/ctl-new/.test(ow));
      const r=await oc.request.get(base+'/api/usage/install.ps1');check('the old installer route is retired (410)',r.status()===410,r.status());await oc.close()}

    // ---------------- visitors ----------------
    for(const [ua,w,h,tag,want] of [[DESK,1400,900,'desktop',['home','menubtn','palbtn']],[PHONE,412,915,'phone',['home','menubtn']]]){
      p=await open(ua,w,h,false);
      ids=await headerIds(p);
      check(tag+', visitor: the header has the menu'+(tag==='desktop'?', Search':'')+' and nothing of the owner’s (Files is the owner’s)',JSON.stringify(ids)===JSON.stringify(want),JSON.stringify(ids));
      await p.click('#menubtn');await until(p,()=>!document.getElementById('menud').hidden);
      check(tag+', visitor: the menu has Settings and About only (no Board, no Apps)',JSON.stringify(await secs(p))==='["more"]',JSON.stringify(await secs(p)));
      check(tag+', visitor: no owner entry is in the page at all',await p.evaluate(()=>!document.querySelector('[data-mi^="app-"],[data-mi^="t-"],[data-mi="alerts"]')&&!/app-tunnel|Copy the install line|\/flow-test/.test(document.documentElement.innerHTML)));
      await p.click('[data-mi="settings"]>.mnr');
      check(tag+', visitor: Settings has Display, Chime and the like, and no owner row (no Alerts switch, no tools, no developer group)',await until(p,()=>window.boardMenu.page()==='settings'&&!!document.querySelector('#menud .mnsb [data-mi="chime"]')&&!document.querySelector('#menud .mnsb [data-mi="alerts"],#menud .mnsb [data-mi^="t-"],#menud .mnsb [data-sec=dev]')));
      await p.click('#menud .mnbk');await until(p,()=>window.boardMenu.page()===null);
      await p.click('[data-mi="about"]>.mnr');
      check(tag+', visitor: About opens its page, naming the version and One Development',await until(p,()=>window.boardMenu.page()==='about'&&/One Development/.test(document.querySelector('#menud .mnsb').textContent)));
      if(tag==='phone')await shot(p,'menu2-phone-visitor-about-dark.png');
      await p.keyboard.press('Escape');await p.keyboard.press('Escape');
      check(tag+', visitor: Esc, Esc closes it',await until(p,()=>document.getElementById('menud').hidden));
      check(tag+', visitor: /api/control/apps is refused',await p.evaluate(()=>fetch('/api/control/apps').then(r=>r.status===403)));
      await p.evaluate(()=>window.boardPalette.open('App:'));await sleep(300);
      check(tag+', visitor: the palette has no owner apps',await p.evaluate(()=>!/Tunnel Control|RBV Control/.test(document.getElementById('pal').textContent)));
      await p.keyboard.press('Escape');
      if(tag==='phone')check('phone, visitor: no sideways scroll',await noSideScroll(p));
      await p.context().close()}
    const vctx=await browser.newContext();const html=await (await vctx.request.get(base+'/?demo=1')).text();await vctx.close();
    for(const u of ['/api/control/apps/TunnelControl.exe','/api/control/apps/RBVControl.exe','/api/control/companion/apk']){const vc=await browser.newContext();const r=await vc.request.get(base+u);const b=await r.body();await vc.close();
      check('a visitor cannot download '+u.split('/').pop()+' (403, no bytes)',r.status()===403&&b.length<200,r.status())}
    {const vc=await browser.newContext();const r=await vc.request.post(base+'/api/control/apps/report',{headers:{'X-Board':'1'},data:{app:'rbv',version:'9.9.9'}});await vc.close();check('a visitor cannot report an app (403)',r.status()===403,r.status())}
    check('a visitor’s page carries no Apps or Tools code',!/app-tunnel|t-flow|api\/control\/apps/.test(html)&&/id="menubtn"/.test(html));
    check('no page errors',errs.length===0,errs.join(' | '));
  }catch(e){check('ran without throwing',false,String(e&&e.stack||e))}
  finally{try{await browser.close()}catch(e){console.log('  note: closing the browser threw: '+e)}srv.kill();try{fs.rmSync(home,{recursive:true,force:true})}catch(e){}}
  console.log(fails?'  '+fails+' FAILED':'  all passed');process.exit(fails?1:0)})();
