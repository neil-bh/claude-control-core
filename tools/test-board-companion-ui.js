#!/usr/bin/env node
// Browser test for the board's "Android app" (Claude Control Companion) entry (server/bin/board_companion.py), on a throwaway board (fake
// HOME, demo data, a stand-in APK in a temporary folder). Proves: on an Android phone the owner finds it in the
// menu (Apps, 0.47.0) and the palette, the sheet shows the published version, the download and a setup link that
// carries this page's own origin and nothing else; a car-sized screen and a desktop get no entry; a board with
// nothing published says so and offers no download; /#companion opens the sheet; no page errors.
// Needs remote-browser's playwright (RB=); prints SKIP and exits 0 without it. Screenshots go to OUT= when set.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP companion UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP companion UI: no cached Chromium');process.exit(0)}
const BOARD=path.join(__dirname,'../server/bin/board'),PUBLISH=path.join(__dirname,'../android-auto/tools/publish');
const OUT=process.env.OUT||'';
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||6000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(120)}return false}
const PHONE='Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Mobile Safari/537.36';
const DESK='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36';
(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','cccc-ui-'));
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const store=path.join(home,'companion');
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const srv=cp.spawn(BOARD,['--serve','127.0.0.1:'+port],{env:Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',BOARD_COMPANION_DIR:store,
    CLAUDE_ACTIVITY_DIR:path.join(home,'act'),BOARD_CONTROL_AUDIT:path.join(home,'audit.log'),TMUX_TMPDIR:path.join(home,'tmux')}),stdio:'ignore'});
  process.on('exit',()=>{for(const c of [srv])try{if(c)c.kill('SIGKILL')}catch(e){}});  // every exit path stops what this test started (a board left per selftest run, 18 Nov)
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<60;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  const browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  const errs=[];
  async function open(ua,w,h,owner,hash){
    const ctx=await browser.newContext({userAgent:ua,viewport:{width:w,height:h},hasTouch:ua===PHONE,extraHTTPHeaders:owner?{'Tailscale-User-Login':'owner@test'}:{}});
    const page=await ctx.newPage();page.on('pageerror',e=>errs.push(String(e)));
    await page.goto(base+'/?demo=1'+(hash||''),{waitUntil:'domcontentloaded'});
    await until(page,()=>!!window.boardApp&&!!window.boardPalette);
    return page}
  // 0.47.0: the entry is in the menu (Apps › Claude Control for Android), not the header
  // 0.49.0: Apps › Claude Control for Android is a row that opens its page; the page has the button
  async function viaMenu(p){await p.click('#menubtn');await until(p,()=>!!document.querySelector('[data-mi="about"]>.mnr'));
    await p.click('[data-mi="about"]>.mnr');await until(p,()=>!!document.querySelector('#menud .mnsb li[data-fpg="app-companion"]'));  // 0.111.0: the apps live under About
    await p.click('#menud .mnsb li[data-fpg="app-companion"]');if(!await until(p,()=>window.boardMenu.page()==='app-companion'))return false;
    await p.click('#menud .mnsb [data-mg="det-companion"]');if(!await until(p,()=>window.boardMenu.page()==='det-companion'&&/Open or set up/.test(document.querySelector('#menud .mnsb').textContent)))return false;  // 0.63.0: the sheet is behind Details
    await p.click('#menud .mnsb button[data-ma]');return until(p,()=>document.getElementById('menud').hidden&&!document.getElementById('cccc').hidden)}  // 0.50.0: once published, the first button is the APK download link
  try{
    // nothing published yet
    let p=await open(PHONE,412,915,true);
    check('phone, owner: the menu’s Apps has Claude Control for Android, and its Details open the sheet (Open or set up) (0.47.0: no header button)',await viaMenu(p));
    check('nothing published: the sheet says so and the download is off',await until(p,()=>{var d=document.getElementById('cccc');return !d.hidden&&/No build has been published/.test(d.textContent)&&document.getElementById('cccc-dl').getAttribute('aria-disabled')==='true'}));
    await p.context().close();
    fs.writeFileSync(path.join(home,'stand-in.apk'),Buffer.concat([Buffer.from('PK\x03\x04'),Buffer.alloc(3*1048576,7)]));
    cp.execFileSync(PUBLISH,['--apk',path.join(home,'stand-in.apk'),'--version','0.2.0','--code','2','--dest',store]);

    p=await open(PHONE,412,915,true);
    await viaMenu(p);
    check('the sheet names the app and the published version',await until(p,()=>{var d=document.getElementById('cccc');return !d.hidden&&/Claude Control for Android/.test(d.textContent)&&d.querySelector('h3').textContent==='Claude Control for Android'&&/Version 0\.2\.0/.test(d.textContent)&&/3\.0 MB/.test(d.textContent)&&/sha256 [0-9a-f]{64}/.test(d.textContent)}));
    check('the sheet lists what the app does: usage notification and widgets, Android Auto, setup',await p.evaluate(()=>{var t=document.querySelector('#cccc ul.does').textContent;return /Usage notification and widgets/.test(t)&&/Android Auto/.test(t)&&/Setup/.test(t)}));
    check('Download points at the owner-only route',await p.evaluate(()=>{var a=document.getElementById('cccc-dl');return a.getAttribute('href')==='/api/control/companion/apk'&&a.hasAttribute('download')&&a.getAttribute('aria-disabled')!=='true'}));
    check('Set up carries this page’s own origin and nothing else',await p.evaluate(()=>document.getElementById('cccc-setup').getAttribute('href')==='cccc://setup?board='+encodeURIComponent(location.origin)));
    check('the sheet fits a phone screen',await p.evaluate(()=>{var r=document.querySelector('#cccc .dlg').getBoundingClientRect();return r.left>=0&&r.right<=innerWidth+1&&r.bottom<=innerHeight+1&&r.width>300}),await p.evaluate(()=>JSON.stringify(document.querySelector('#cccc .dlg').getBoundingClientRect())+' '+innerWidth+'x'+innerHeight));
    if(OUT)await p.screenshot({path:path.join(OUT,'companion-board-sheet-phone.png')});
    await p.click('#cccc [data-bm-x]');
    check('its X closes it (0.69.0: the one close control, no "close" text button)',await until(p,()=>document.getElementById('cccc').hidden));
    if(OUT)await p.screenshot({path:path.join(OUT,'companion-board-closed-phone.png')});
    await p.evaluate(()=>window.boardPalette.open('Install Claude Control'));
    check('the palette lists the Android app',await until(p,()=>/Install Claude Control for Android/.test(document.getElementById('pal').textContent)));
    await p.keyboard.press('Enter');
    check('choosing it opens the sheet',await until(p,()=>!document.getElementById('cccc').hidden&&document.getElementById('pal').hidden));
    await p.context().close();

    p=await open(PHONE,412,915,true,'#companion');
    check('/#companion (the app’s "Get the update") opens the sheet',await until(p,()=>!document.getElementById('cccc').hidden&&location.hash===''));
    await p.context().close();

    p=await open(PHONE,1920,720,true);
    check('a car-sized screen: no button, and the entry will not open',await p.evaluate(()=>{window.boardCompanion.open();return !document.getElementById('cccc-btn')&&document.getElementById('cccc').hidden&&!window.boardCompanion.fits()}));
    await p.evaluate(()=>window.boardMenu.open('app-companion'));await sleep(300);
    check('a car-sized screen: the menu entry’s page offers no install',await p.evaluate(()=>{var e=document.querySelector('#menud .mnsb');return window.boardMenu.page()==='app-companion'&&!/Install or set up|Open or set up/.test(e.textContent)}));
    await p.evaluate(()=>window.boardMenu.close());
    await p.evaluate(()=>window.boardPalette.open('companion'));await sleep(200);
    check('a car-sized screen: its Android app command is not in the palette either (the menu’s App entry may be)',await p.evaluate(()=>!/Install Claude Control for Android/.test(document.getElementById('pal').textContent)));
    await p.context().close();

    p=await open(DESK,1400,900,true);
    check('a desktop: no entry at all',await p.evaluate(()=>!document.getElementById('cccc-btn')&&!document.getElementById('cccc')&&!window.boardCompanion));
    await p.evaluate(()=>window.boardPalette.open('companion'));await sleep(200);
    check('a desktop: the palette still works and has no Android app command (only the menu’s App entry)',await p.evaluate(()=>!document.getElementById('pal').hidden&&!/Install Claude Control for Android/.test(document.getElementById('pal').textContent)&&/App: Claude Control for Android/.test(document.getElementById('pal').textContent)));
    await p.context().close();

    p=await open(PHONE,412,915,false);
    check('a phone that is not the owner’s: no entry',await p.evaluate(()=>!document.getElementById('cccc-btn')&&!window.boardCompanion));
    await p.context().close();
    check('no page errors',errs.length===0,errs.join(' | '));
  }catch(e){check('the test ran to the end',false,String(e&&e.stack||e))}
  finally{await browser.close();srv.kill();try{fs.rmSync(home,{recursive:true,force:true})}catch(e){}}
  process.exit(fails?1:0);
})();
