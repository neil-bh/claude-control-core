#!/usr/bin/env node
// Browser test for app-releases on the menu and the Companion sheet (board_releases.py, board_menu.py, board_companion.py;
// 0.58.0), on a throwaway board (fake HOME, BOARD_NO_PUSH=1) whose "GitHub" is a local stand-in (BOARD_APP_RELEASES_BASE):
// nothing reaches GitHub. Tunnel Control and the Companion have newer builds on the stand-in than on this server, RBV
// Control has nothing there. Proves: the app page says "from app-releases" with a link to the app's README, Download
// goes to the release's URL with "From this computer" beside it; RBV Control says "from this server" and why; the Companion
// sheet's Download goes to the release with this computer's copy beside it; Claude Control for Windows from GitHub; no page errors.
// Needs remote-browser's playwright (RB=); prints SKIP and exits 0 without it.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net'),http=require('http'),crypto=require('crypto');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP app-releases UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP app-releases UI: no cached Chromium');process.exit(0)}
const BOARD=path.join(__dirname,'../server/bin/board');
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||8000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(120)}return false}
const PHONE='Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Mobile Safari/537.36';
const DESK='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36';
process.on('unhandledRejection',e=>{console.log('  FAIL unhandled: '+String(e&&e.stack||e).split('\n')[0]);process.exit(1)});
(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','releases-ui-'));
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
  for(const d of ['tunnel','rbv','companion','windows'])fs.mkdirSync(path.join(home,d));
  const tun=path.join(home,'tunnel/release.json'),rbv=path.join(home,'rbv/RBVControl.json');
  const TEX=Buffer.concat([Buffer.from('MZ'),crypto.randomBytes(3000)]),REX=Buffer.concat([Buffer.from('MZ'),crypto.randomBytes(4000)]),APK=Buffer.concat([Buffer.from('PK\x03\x04','binary'),crypto.randomBytes(2000)]);
  fs.writeFileSync(path.join(home,'tunnel/TunnelControl.exe'),TEX);fs.writeFileSync(path.join(home,'rbv/RBVControl.exe'),REX);
  fs.writeFileSync(tun,JSON.stringify({version:'1.7.1',sha256:sha(TEX)}));
  fs.writeFileSync(rbv,JSON.stringify({version:'1.3.0',sha256:sha(REX),size:REX.length}));
  fs.writeFileSync(path.join(home,'companion/ClaudeControlCompanion-0.4.0.apk'),APK);
  fs.writeFileSync(path.join(home,'companion/companion.json'),JSON.stringify({version:'0.4.0',version_code:4,file:'ClaudeControlCompanion-0.4.0.apk',size:APK.length,sha256:sha(APK)}));
  // the stand-in for raw.githubusercontent.com
  const hits=[];let gbase='';
  const rel=(id,v,asset)=>{const tag=id+'-v'+v;return JSON.stringify({app:id,version:v,tag,asset,url:gbase+'/releases/download/'+tag+'/'+asset,sha256:'cd'.repeat(32),size:4321,date:'2026-11-18',notes_title:'Test'})};
  const gh=http.createServer((q,r)=>{hits.push(q.url);const m=/^\/apps\/([^/]+)\/latest\.json$/.exec(q.url),id=m&&m[1];
    const body=id==='tunnel-control'?rel(id,'1.8.0','TunnelControl-1.8.0.exe'):id==='claude-control-android'?rel(id,'0.5.0','ClaudeControlCompanion-0.5.0.apk'):id==='claude-control-windows'?rel(id,'1.2.0','ClaudeControl-1.2.0.exe'):null;
    if(!body){r.writeHead(404);r.end('404: Not Found');return}r.writeHead(200,{'Content-Type':'text/plain'});r.end(body)});
  await new Promise(r=>gh.listen(0,'127.0.0.1',r));gbase='http://127.0.0.1:'+gh.address().port;
  const DL=gbase+'/releases/download/';
  const freePort=()=>new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const port=await freePort(),rbvPort=await freePort();
  const srv=cp.spawn(BOARD,['--serve','127.0.0.1:'+port],{env:Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',
    BOARD_APP_RELEASES_BASE:gbase,BOARD_COMPANION_DIR:path.join(home,'companion'),BOARD_WINDOWS_DIR:path.join(home,'windows'),BOARD_TUNNEL_RELEASE:tun,BOARD_RBV_RELEASE:rbv,
    BOARD_RBV_PORT:String(rbvPort),CLAUDE_ACTIVITY_DIR:path.join(home,'act'),BOARD_CONTROL_AUDIT:path.join(home,'audit.log'),TMUX_TMPDIR:path.join(home,'tmux')}),stdio:'ignore'});
  process.on('exit',()=>{try{srv.kill('SIGKILL')}catch(e){}try{gh.close()}catch(e){}});  // every exit path stops what this test started
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<60;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  const browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  const errs=[];
  async function open(ua,w,h){
    const ctx=await browser.newContext({userAgent:ua,viewport:{width:w,height:h},hasTouch:ua===PHONE,isMobile:ua===PHONE,extraHTTPHeaders:{'Tailscale-User-Login':'owner@test'}});
    await ctx.addInitScript(()=>{try{localStorage.setItem('claude-controls-seen','0');localStorage.setItem('board-dev','1')}catch(e){}});
    const page=await ctx.newPage();page.on('pageerror',e=>errs.push(String(e)));
    await page.goto(base+'/?demo=1',{waitUntil:'domcontentloaded'});
    await until(page,()=>!!window.boardApp&&!!window.boardMenu);
    return page}
  async function pageOf(p,id){await p.evaluate(id=>{window.boardMenu.close();window.boardMenu.open(id)},id);return until(p,id=>window.boardMenu.page()===id&&!!document.querySelector('#menud .mnsb .mdh'),id)}
  const body=p=>p.evaluate(()=>document.querySelector('#menud .mnsb').textContent);
  const links=p=>p.evaluate(()=>Array.prototype.map.call(document.querySelectorAll('#menud .mnsb .mda a'),a=>[a.textContent,a.getAttribute('href')]));
  try{
    let p=await open(DESK,1400,900);
    const j=await p.evaluate(()=>fetch('/api/control/apps').then(r=>r.json()));
    check('the board asked the stand-in, never GitHub (BOARD_APP_RELEASES_BASE)',hits.some(h=>h==='/apps/tunnel-control/latest.json'),JSON.stringify(hits));
    check('apps API: Tunnel Control 1.8.0 from app-releases, this computer copy kept',j.tunnel.source==='app-releases'&&j.tunnel.version==='1.8.0'&&j.tunnel.download===DL+'tunnel-control-v1.8.0/TunnelControl-1.8.0.exe'&&j.tunnel.server_download==='/api/control/apps/TunnelControl.exe',JSON.stringify(j.tunnel));
    await pageOf(p,'det-tunnel');
    await until(p,()=>/from app-releases/.test(document.querySelector('#menud .mnsb').textContent));
    let t=await body(p),L=await links(p);
    check('Tunnel Control details: v1.8.0, "from app-releases" with the release date',/v1\.8\.0/.test(t)&&/from app-releases · 2026-11-18/.test(t),t);
    check('Tunnel Control details: a link to apps/tunnel-control/README.md on GitHub, opening a new tab',await p.evaluate(()=>{var a=document.querySelector('#menud .mnsb .mdl a[href$="/apps/tunnel-control/README.md"]');return !!a&&a.getAttribute('href')==='https://github.com/owner/app-releases/blob/main/apps/tunnel-control/README.md'&&a.target==='_blank'&&/rel/.test(a.outerHTML)}));
    check('Tunnel Control details: Download goes to the release, "From this computer" to this computer copy',L.some(x=>x[1]===DL+'tunnel-control-v1.8.0/TunnelControl-1.8.0.exe')&&L.some(x=>x[0]==='From this computer'&&x[1]==='/api/control/apps/TunnelControl.exe'),JSON.stringify(L));
    await pageOf(p,'det-rbv');
    await until(p,()=>/from this computer/.test(document.querySelector('#menud .mnsb').textContent));
    t=await body(p);L=await links(p);
    check('RBV Control details (nothing on app-releases): "from this server", why, the README link, and this computer download only',/from this computer/.test(t)&&/app-releases: nothing published there yet/.test(t)&&/apps\/rbv-control\/README\.md/.test(t)&&!L.some(x=>x[0]==='From this computer')&&L.some(x=>x[1]==='/api/control/apps/RBVControl.exe'),t+' '+JSON.stringify(L));
    await pageOf(p,'det-windows');
    await until(p,()=>/from app-releases/.test(document.querySelector('#menud .mnsb').textContent));
    t=await body(p);L=await links(p);
    check('Claude Control for Windows details: the Windows app 1.2.0 from app-releases, its download the release',/1\.2\.0/.test(t)&&/from app-releases/.test(t)&&L.some(x=>x[1]===DL+'claude-control-windows-v1.2.0/ClaudeControl-1.2.0.exe'),t+' '+JSON.stringify(L));
    await p.context().close();

    // the Companion sheet, on a phone
    p=await open(PHONE,412,915);
    await p.click('#menubtn');await until(p,()=>!!document.querySelector('[data-mi="about"]>.mnr'));
    await pageOf(p,'det-companion');await until(p,()=>/from app-releases/.test(document.querySelector('#menud .mnsb').textContent));
    t=await body(p);L=await links(p);
    check('Companion details: 0.5.0 from app-releases, Download the release, "From this computer" this computer APK',/from app-releases/.test(t)&&L.some(x=>x[1]===DL+'claude-control-android-v0.5.0/ClaudeControlCompanion-0.5.0.apk')&&L.some(x=>x[0]==='From this computer'&&x[1]==='/api/control/companion/apk'),t+' '+JSON.stringify(L));
    await p.evaluate(()=>{window.boardMenu.close();window.boardCompanion.open()});
    check('Companion sheet: Download goes to the release on app-releases',await until(p,()=>{var a=document.getElementById('cccc-dl');return !document.getElementById('cccc').hidden&&a&&a.getAttribute('href').indexOf('/releases/download/claude-control-android-v0.5.0/ClaudeControlCompanion-0.5.0.apk')>0}),await p.evaluate(()=>{var a=document.getElementById('cccc-dl');return a&&a.outerHTML}));
    check('Companion sheet: "From this computer" offers this computer copy, and the sheet says where its build is from',await p.evaluate(()=>{var a=document.getElementById('cccc-server'),d=document.getElementById('cccc');return !!a&&a.getAttribute('href')==='/api/control/companion/apk'&&/from app-releases/.test(d.textContent)&&/0\.5\.0/.test(d.textContent)}),await p.evaluate(()=>document.getElementById('cccc').textContent));
    check('the sheet fits a phone (no sideways scroll)',await p.evaluate(()=>document.scrollingElement.scrollWidth<=innerWidth+1));
    await p.context().close();
    check('no page errors',errs.length===0,errs.join(' | '));
  }finally{await browser.close();srv.kill('SIGKILL');gh.close()}
  console.log((fails?'FAIL':'ok')+': app-releases UI ('+fails+' failing)');process.exit(fails?1:0)
})();
