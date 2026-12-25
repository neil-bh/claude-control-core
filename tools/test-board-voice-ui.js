#!/usr/bin/env node
// Browser test for Claude Control's voice, desktop and phone sizes: a throwaway board (fake HOME, no real
// session or tmux; the terminal frame is stubbed), headless Chromium whose fake microphone "says" a sentence
// made by the speech service. Proves: the mic records and the words land in the message box; the speaker
// reads the reply in pieces and a second tap stops it; the voice menu works; "Read new replies aloud" reads a
// newly finished reply with no tap; no page errors. Needs remote-browser's playwright (RB=) and claude-speech;
// prints SKIP and exits 0 without them. Screenshots go to OUT= when set.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP voice UI: no playwright at '+RB);process.exit(0)}
const BOARD=process.env.BOARD||path.join(__dirname,'../server/bin/board');  // this checkout's board, not the main one
const OUT=process.env.OUT||'', SPEECH=process.env.CLAUDE_SPEECH_ADDR||'127.0.0.1:8791';
const shot=(page,name)=>OUT?page.screenshot({path:path.join(OUT,name)}):null;
async function sayTap(page,P){await page.$eval(P+' .ctl-term-bar .say',b=>b.click())}
const S='zz-voice-test', SID='0000aaaa-1111-2222-3333-444455556666';
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+ms;while(Date.now()<end){if(await page.evaluate(fn,arg))return true;await sleep(150)}return false}
function rec(o){return JSON.stringify(Object.assign({timestamp:new Date().toISOString()},o))}
(async()=>{
  let wav;
  try{
    const r=await fetch('http://'+SPEECH+'/tts',{method:'POST',headers:{'Content-Type':'application/json','X-Claude-Speech':'1'},body:JSON.stringify({text:'Please check the tmux status bar and then run the self test.',voice:'am_michael',fmt:'wav'})});
    if(!r.ok)throw new Error(r.status);wav=Buffer.from(await r.arrayBuffer());
  }catch(e){console.log('  SKIP voice UI: claude-speech is not running');process.exit(0)}
  if(!findChromium()){console.log('  SKIP voice UI: no cached Chromium');process.exit(0)}
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','voice-ui-'));
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});fs.mkdirSync(path.join(home,'.claude/projects/zz'),{recursive:true});
  fs.writeFileSync(path.join(home,'.claude/sessions/1.json'),JSON.stringify({pid:process.pid,sessionId:SID,cwd:home,tmux:S+':@1.%1'}));
  const tp=path.join(home,'.claude/projects/zz',SID+'.jsonl');
  fs.writeFileSync(tp,[rec({type:'user',message:{role:'user',content:'How did the build go?'}}),
    rec({type:'assistant',message:{stop_reason:'tool_use',content:[{type:'text',text:'Let me check the log first.'},{type:'tool_use',id:'t1',name:'Bash',input:{command:'make'}}]}}),
    rec({type:'user',message:{role:'user',content:[{type:'tool_result',tool_use_id:'t1',content:'ok'}]}}),
    rec({type:'assistant',message:{stop_reason:'end_turn',content:[{type:'text',text:'## Build\nThe build **passed** in 42 seconds. See `/home/user/x/build.log:12`.\n\n```bash\nmake all\n```\n\nNext I will publish it.'}]}})].join('\n')+'\n');
  const START=fs.readFileSync(tp);
  fs.writeFileSync(path.join(home,'raw.wav'),wav);const WAV=path.join(home,'said.wav');
  cp.execFileSync('ffmpeg',['-v','error','-y','-i',path.join(home,'raw.wav'),'-af','adelay=600,apad=pad_dur=1.5','-ar','48000','-ac','1','-c:a','pcm_s16le',WAV]);
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const srv=cp.spawn(BOARD,['--serve','127.0.0.1:'+port],{env:Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',CLAUDE_ACTIVITY_DIR:path.join(home,'act'),BOARD_CONTROL_AUDIT:path.join(home,'audit.log')}),stdio:'ignore'});
  process.on('exit',()=>{for(const c of [srv])try{if(c)c.kill('SIGKILL')}catch(e){}});  // every exit path stops what this test started (a board left per selftest run, 18 Nov)
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<50;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  const browser=await chromium.launch({executablePath:findChromium(),args:['--no-sandbox','--use-fake-ui-for-media-stream','--use-fake-device-for-media-stream','--use-file-for-fake-audio-capture='+WAV,'--autoplay-policy=no-user-gesture-required']});
  const spy=()=>{window.__streams=[];const g=navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);navigator.mediaDevices.getUserMedia=c=>g(c).then(st=>{window.__streams.push(st);return st});window.__played=[];const o=AudioBufferSourceNode.prototype.start;AudioBufferSourceNode.prototype.start=function(){window.__played.push(this.buffer?this.buffer.duration:0);return o.apply(this,arguments)}};
  async function run(label,ctxOpts,useBarMic){
    fs.writeFileSync(tp,START);
    const ctx=await browser.newContext(Object.assign({extraHTTPHeaders:{'Tailscale-User-Login':'owner@test'},permissions:['microphone']},ctxOpts));
    await ctx.route('**/term/**',r=>r.fulfill({status:200,contentType:'text/html',body:'<html><body style="background:#111"></body></html>'}));
    const page=await ctx.newPage();await page.addInitScript(spy);
    const errs=[];page.on('pageerror',e=>errs.push(e.message));
    await page.goto(base+'/');await until(page,()=>!!window.boardTerm,null,10000);
    await page.evaluate(s=>{try{localStorage.clear()}catch(e){};window.boardTerm.open(s)},S);
    const P='.ctl-term';await page.waitForSelector(P+' .ctl-term-bar .say',{state:'attached'});
    await sleep(800);await shot(page,label+'-1-panel.png');
    // dictation
    const mic=P+' .ctl-term-compose .mic';  // later steps stop / restart dictation with the compose box's mic (the same dictate control)
    // 0.140.1: the bar has no separate Dictate button; on a wide screen dictation starts from the Voice menu's Tap to talk
    if(useBarMic){await page.click(P+' .ctl-term-bar .voice');await sleep(300);await page.click(P+' .ctl-term-vmenu .vtalk');await sleep(500);if(await page.$eval(P+' .ctl-term-vmenu',m=>!m.hidden))await page.click(P+' .ctl-term-bar .voice')}
    else{await page.click(P+' .ctl-term-compose .mic');await sleep(500)}
    check(label+': mic shows recording',await page.$eval(P+' .ctl-term-compose .mic',b=>b.classList.contains('rec')));
    await sleep(500);await shot(page,label+'-2-recording.png');
    await sleep(4800);await page.click(mic);
    const t0=Date.now();
    await until(page,()=>{const t=document.querySelector('.ctl-term-compose textarea');return t&&t.value.length>5},null,60000);
    const said=await page.$eval(P+' .ctl-term-compose textarea',t=>t.value);
    check(label+': dictated words land in the message box',/tmux status bar/i.test(said),JSON.stringify(said)+' in '+(Date.now()-t0)+'ms');
    await shot(page,label+'-3-dictated.png');
    // read aloud
    await sayTap(page,P);const t1=Date.now();
    await until(page,()=>window.__played.length>0,null,30000);
    check(label+': speaker starts playing',(await page.evaluate(()=>window.__played.length))>0,'first audio after '+(Date.now()-t1)+'ms');
    check(label+': speaker shows stop while playing',await page.$eval(P+' .ctl-term-bar .say',b=>b.classList.contains('play')));
    await shot(page,label+'-4-reading.png');
    await sleep(6000);
    const played=await page.evaluate(()=>window.__played);
    check(label+': whole reply spoken in pieces',played.length>=2,played.map(d=>d.toFixed(1)).join('+')+'s');
    await sayTap(page,P);await sleep(300);
    check(label+': second tap stops',!(await page.$eval(P+' .ctl-term-bar .say',b=>b.classList.contains('play'))));
    // menu
    await page.click(P+' .ctl-term-bar [data-a=voice]');await sleep(300);
    check(label+': one voice button opens a sheet with the three modes',await page.$$eval(P+' .ctl-term-vmenu button.vtalk,.ctl-term-vmenu button.say,.ctl-term-vmenu button.flow',b=>b.length===3&&b.every(x=>x.offsetParent)));
    await shot(page,label+'-5-menu.png');
    // Conversation running for ANOTHER session locks Listen to replies in this sheet too (review 19 Nov)
    await page.evaluate(()=>{window.__bf=window.boardFlow;window.boardFlow={state:()=>({session:'some-other-session',state:'listening'}),on:()=>false,toggle(){}};document.dispatchEvent(new CustomEvent('board:flow',{detail:{session:'some-other-session'}}))});
    check(label+': Conversation on elsewhere locks Listen to replies here, with the reason',await page.$eval(P+' .ctl-term-vmenu .say',b=>b.classList.contains('lock')&&b.getAttribute('aria-disabled')==='true'&&/another session/.test(b.querySelector('small').textContent)));
    await page.evaluate(()=>{window.boardFlow=window.__bf;document.dispatchEvent(new CustomEvent('board:flow',{detail:{}}))});
    check(label+': and unlocks when it stops',await page.$eval(P+' .ctl-term-vmenu .say',b=>!b.classList.contains('lock')&&b.getAttribute('aria-disabled')==='false'));
    await page.click(P+' .ctl-term-menu [data-a=vv]');
    check(label+': voice choice cycles',(await page.$eval(P+' .ctl-term-menu .vv',b=>b.textContent)).startsWith('Bella'));
    await page.click(P+' .ctl-term-menu [data-a=vv]');for(let i=0;i<8;i++)await page.click(P+' .ctl-term-menu [data-a=vv]');
    await page.click(P+' .ctl-term-vmenu .say');
    check(label+': auto-read toggles on',await page.$eval(P+' .ctl-term-vmenu .say',b=>b.classList.contains('on')));
    await page.click(P+' .ctl-term-bar [data-a=voice]');
    await sleep(3500);const before=(await page.evaluate(()=>window.__played.length));
    fs.appendFileSync(tp,[rec({type:'user',message:{role:'user',content:'And now?'}}),rec({type:'assistant',message:{stop_reason:'end_turn',content:[{type:'text',text:'Published. Version '+label+' is live.'}]}})].join('\n')+'\n');
    await until(page,n=>window.__played.length>n,before,20000);
    check(label+': a new finished reply is read without a tap',(await page.evaluate(()=>window.__played.length))>before);
    await page.click(P+' .ctl-term-bar [data-a=voice]');await page.click(P+' .ctl-term-vmenu .say');
    await page.click(P+' .ctl-term-bar [data-a=voice]');
    check(label+': turning auto-read off in the menu unlights the speaker',!(await page.$eval(P+' .ctl-term-bar .say',b=>b.classList.contains('on'))));
    // the speaker as a latch (17 Nov): pressed before the reply exists, it reads it when it lands, and every one after
    await until(page,()=>!document.querySelector('.ctl-term-bar .say.play'),null,20000);
    fs.appendFileSync(tp,rec({type:'user',message:{role:'user',content:'Ship the next one?'}})+'\n');
    await sleep(500);let n0=await page.evaluate(()=>window.__played.length);
    await sayTap(page,P);await sleep(300);
    check(label+': pressed ahead of a reply, the speaker stays lit',await page.$eval(P+' .ctl-term-bar .say',b=>b.classList.contains('on')&&b.getAttribute('aria-pressed')==='true'));
    await sleep(4000);
    check(label+': nothing is read while there is no reply yet',(await page.evaluate(()=>window.__played.length))===n0);
    fs.appendFileSync(tp,rec({type:'assistant',message:{stop_reason:'tool_use',content:[{type:'text',text:'Working on it.'},{type:'tool_use',id:'t9',name:'Bash',input:{command:'make'}}]}})+'\n');
    await sleep(4000);
    check(label+': nor while Claude is still working',(await page.evaluate(()=>window.__played.length))===n0);
    fs.appendFileSync(tp,[rec({type:'user',message:{role:'user',content:[{type:'tool_result',tool_use_id:'t9',content:'ok'}]}}),rec({type:'assistant',message:{stop_reason:'end_turn',content:[{type:'text',text:'Shipped the next one.'}]}})].join('\n')+'\n');
    check(label+': the reply is read as soon as it lands',await until(page,n=>window.__played.length>n,n0,20000));
    await until(page,()=>!document.querySelector('.ctl-term-bar .say.play'),null,20000);await sleep(500);
    check(label+': after reading, the speaker is still lit',await page.$eval(P+' .ctl-term-bar .say',b=>b.classList.contains('on')));
    n0=await page.evaluate(()=>window.__played.length);
    fs.appendFileSync(tp,[rec({type:'user',message:{role:'user',content:'And the one after?'}}),rec({type:'assistant',message:{stop_reason:'end_turn',content:[{type:'text',text:'That one is done too.'}]}})].join('\n')+'\n');
    check(label+': and the next reply is read too',await until(page,n=>window.__played.length>n,n0,20000));
    await until(page,()=>!document.querySelector('.ctl-term-bar .say.play'),null,20000);
    await sayTap(page,P);await sleep(300);
    check(label+': pressed again, the speaker goes off',!(await page.$eval(P+' .ctl-term-bar .say',b=>b.classList.contains('on')))&&!(await page.evaluate(s=>window.boardControl&&localStorage.getItem('board-voice-auto-'+s)==='1',S)));
    n0=await page.evaluate(()=>window.__played.length);
    fs.appendFileSync(tp,[rec({type:'user',message:{role:'user',content:'Quiet now?'}}),rec({type:'assistant',message:{stop_reason:'end_turn',content:[{type:'text',text:'Yes, quiet.'}]}})].join('\n')+'\n');
    await sleep(5000);
    check(label+': once off, new replies are not read',(await page.evaluate(()=>window.__played.length))===n0);
    // closing a panel while it records lets go of the microphone and types nothing
    await page.$eval(mic,b=>b.click());await sleep(1500);
    await page.evaluate(s=>window.boardTerm.close(s),S);await sleep(1500);
    check(label+': closing the panel mid-recording releases the microphone',await page.evaluate(()=>window.__streams.every(st=>st.getTracks().every(t=>t.readyState==='ended'))));
    check(label+': no page errors',errs.length===0,errs.join(' | '));
    await ctx.close();
  }
  try{
    await run('desktop',{viewport:{width:1400,height:900}},true);
    // a fresh transcript tail for the phone run: the auto-read check appends again
    await run('phone',{viewport:{width:390,height:844},isMobile:true,hasTouch:true,deviceScaleFactor:2},false);
  }finally{await browser.close();srv.kill();}
  const audit=fs.readFileSync(path.join(home,'audit.log'),'utf8');fs.rmSync(home,{recursive:true,force:true});
  check('stt and speak are audited',/\tstt\t/.test(audit)&&/\tspeak\t/.test(audit));
  console.log(fails?`FAIL: ${fails} check(s)`:'OK: all voice UI checks passed');process.exit(fails?1:0);
})().catch(e=>{console.error(e);process.exit(2)});
