#!/usr/bin/env node
// Browser test for the Conversation Flow device-test page (/flow-test, board_flow.py; 17 Nov). Throwaway board,
// a fake microphone that "says" known words (Chromium plays a WAV made by the speech service as the mic), and the
// real speech service for dictation. Proves: owner only; the echo test plays the board's voice both ways,
// transcribes what the mic heard and saves its result; the locked-screen test records, sends heartbeats, finds the
// spoken markers and saves its result. SKIP (exit 0) without playwright or without claude-speech running.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP flow test page: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP flow test page: no cached Chromium');process.exit(0)}
const BOARD=process.env.BOARD||path.join(__dirname,'../server/bin/board');
const SPEECH=process.env.CLAUDE_SPEECH_ADDR||'127.0.0.1:8791';
const OUT=process.env.OUT||'';
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||6000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(250)}return false}
(async()=>{
  let wav;
  try{const r=await fetch('http://'+SPEECH+'/tts',{method:'POST',headers:{'X-Claude-Speech':'1'},body:JSON.stringify({text:'Marker one. Marker two. Marker three. Stop, stop, stop.',voice:'bm_george',fmt:'wav'})});
    if(!r.ok)throw new Error(r.status);wav=Buffer.from(await r.arrayBuffer())}catch(e){console.log('  SKIP flow test page: claude-speech is not running');process.exit(0)}
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','board-flowtest-'));
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const raw=path.join(home,'raw.wav'),mic=path.join(home,'mic.wav');fs.writeFileSync(raw,wav);
  cp.execFileSync('ffmpeg',['-v','error','-y','-i',raw,'-ar','48000','-ac','1','-af','apad=pad_dur=1.5','-c:a','pcm_s16le',mic]);
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const srv=cp.spawn(BOARD,['--serve','127.0.0.1:'+port],{env:Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',CLAUDE_SPEECH_ADDR:SPEECH,CLAUDE_ACTIVITY_DIR:path.join(home,'act'),BOARD_CONTROL_AUDIT:path.join(home,'audit.log')}),stdio:'ignore'});
  process.on('exit',()=>{for(const c of [srv])try{if(c)c.kill('SIGKILL')}catch(e){}});  // every exit path stops what this test started (a board left per selftest run, 18 Nov)
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<60;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  const browser=await chromium.launch({executablePath:findChromium(),args:['--no-sandbox','--use-fake-ui-for-media-stream','--use-fake-device-for-media-stream','--use-file-for-fake-audio-capture='+mic,'--autoplay-policy=no-user-gesture-required']});
  const saved=()=>{const d=path.join(home,'.local/state/claude-board/flow-tests');return fs.existsSync(d)?fs.readdirSync(d).map(f=>JSON.parse(fs.readFileSync(path.join(d,f)))):[]};
  try{
    const v=await browser.newContext();const vp=await v.newPage();
    const vr=await vp.goto(base+'/flow-test');check('a visitor gets no test page (404)',vr.status()===404,vr.status());
    check('a visitor cannot save results (403)',(await fetch(base+'/api/control/flow-result',{method:'POST',headers:{'X-Board':'1','Content-Type':'application/json'},body:'{"run":"abcd1234","kind":"echo"}'})).status===403);
    await v.close();
    const ctx=await browser.newContext({extraHTTPHeaders:{'Tailscale-User-Login':'owner@test'},viewport:{width:390,height:844},isMobile:true,hasTouch:true,permissions:['microphone']});
    const page=await ctx.newPage();const errs=[];page.on('pageerror',e=>errs.push(String(e)));
    const r=await page.goto(base+'/flow-test');check('the owner gets the test page',r.status()===200);
    check('the page fits a phone (no sideways scroll)',await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    await page.click('#e-go');
    const done=await until(page,()=>/^Done\./.test(document.getElementById('e-st').textContent)||/Stopped/.test(document.getElementById('e-st').textContent),null,150000);
    const st=await page.$eval('#e-st',e=>e.textContent);
    check('the echo test runs all three rounds and reports',done&&/^Done\./.test(st),st);
    let ec=saved().find(x=>x.kind==='echo');
    check('the echo result is saved on this computer with every round',ec&&['webaudio','element','bargein'].every(k=>ec.rounds&&ec.rounds[k]&&typeof ec.rounds[k].leak_pct==='number'),JSON.stringify(ec&&ec.rounds));
    check('the mic\'s own words come back through dictation ("stop" heard)',ec&&ec.rounds.bargein.said_stop,ec&&ec.rounds.bargein.heard);
    check('the browser\'s echo-cancellation setting is recorded',ec&&ec.settings&&'echoCancellation' in ec.settings,JSON.stringify(ec&&ec.settings));
    if(OUT)await page.screenshot({path:path.join(OUT,'flowtest-echo.png'),fullPage:true});
    await page.click('#l-go');await sleep(12000);
    await page.click('#l-end');
    const ld=await until(page,()=>/heartbeats/.test(document.getElementById('l-st').textContent),null,90000);
    const ls=await page.$eval('#l-st',e=>e.textContent);
    check('the locked-screen test records, transcribes and reports',ld,ls);
    const lk=saved().find(x=>x.kind==='locked');
    check('its result is saved with heartbeats this computer received',lk&&lk.server_pings&&lk.server_pings.length>=1&&lk.pings_ok>=1,JSON.stringify(lk&&lk.server_pings));
    check('the spoken markers are found in what was recorded',lk&&lk.markers&&lk.markers.one&&lk.markers.two,lk&&lk.heard);
    check('a result over the size limit is not saved silently',(await page.evaluate(()=>fetch('/api/control/flow-result',{method:'POST',headers:{'X-Board':'1','Content-Type':'application/json'},body:JSON.stringify({run:'abcd1234',kind:'echo',pad:'x'.repeat(30000)})}).then(r=>r.status)))===400);
    if(OUT)await page.screenshot({path:path.join(OUT,'flowtest-locked.png'),fullPage:true});
    check('no page errors',errs.length===0,errs.join(' | '));
    check('flow results are audited',/\tflow-test\t/.test(fs.readFileSync(path.join(home,'audit.log'),'utf8')));
  }finally{await browser.close();srv.kill();fs.rmSync(home,{recursive:true,force:true})}
  console.log(fails?'FAIL: '+fails+' flow test page check(s)':'OK: all flow test page checks passed');process.exit(fails?1:0)
})().catch(e=>{console.error(e);process.exit(1)});
