#!/usr/bin/env node
// Browser test for CC Conversation Flow (board_flow.py FLOW_JS; 17 Nov): a throwaway board (fake HOME, no real
// tmux; the terminal frame and the prompt route are stubbed, so nothing is typed anywhere), headless Chromium
// whose fake microphone "says" a sentence made by the speech service. Proves the hands-free loop: turned on from
// the panel menu, it hears the sentence with no tap, waits out the grace window, sends it with the spoken-part
// request, goes quiet while Claude works, reads only the spoken part when the reply lands, offers the details,
// reopens the mic; a risky prompt ("delete … push") is read back and NOT sent; off stops the mic. SKIP (exit 0)
// without playwright or claude-speech. Screenshots go to OUT= when set.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP conversation flow: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP conversation flow: no cached Chromium');process.exit(0)}
const BOARD=process.env.BOARD||path.join(__dirname,'../server/bin/board');
const OUT=process.env.OUT||'',SPEECH=process.env.CLAUDE_SPEECH_ADDR||'127.0.0.1:8791';
const S='zz-flow-test',SID='0000aaaa-1111-2222-3333-444455557777';
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+ms;while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(150)}return false}
function rec(o){return JSON.stringify(Object.assign({timestamp:new Date().toISOString()},o))}
async function tts(text){const r=await fetch('http://'+SPEECH+'/tts',{method:'POST',headers:{'X-Claude-Speech':'1'},body:JSON.stringify({text,voice:'am_michael',fmt:'wav'})});if(!r.ok)throw new Error(r.status);return Buffer.from(await r.arrayBuffer())}
(async()=>{
  let said,risky;
  let stopw,mmhm,stop1,gosay,draft,sendit;
  try{said=await tts('Please run the tests and tell me what fails.');risky=await tts('Delete the old branch and push it to the server.');stopw=await tts('Stop, stop, please stop.');mmhm=await tts('Mm-hm.');stop1=await tts('Stop.');gosay=await tts('Tell me where the log files go.');draft=await tts('Draft a reply to the client about the invoice.');sendit=await tts('Send it.')}catch(e){console.log('  SKIP conversation flow: claude-speech is not running');process.exit(0)}
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','board-flow-'));
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});fs.mkdirSync(path.join(home,'.claude/projects/zz'),{recursive:true});
  fs.writeFileSync(path.join(home,'.claude/sessions/1.json'),JSON.stringify({pid:process.pid,sessionId:SID,cwd:home,tmux:S+':@1.%1'}));
  const tp=path.join(home,'.claude/projects/zz',SID+'.jsonl');
  const START=[rec({type:'user',message:{role:'user',content:'Hello'}}),rec({type:'assistant',message:{stop_reason:'end_turn',content:[{type:'text',text:'Hello. Ready.'}]}})].join('\n')+'\n';
  function mic(buf,name){const raw=path.join(home,name+'.raw.wav'),out=path.join(home,name+'.wav');fs.writeFileSync(raw,buf);
    cp.execFileSync('ffmpeg',['-v','error','-y','-i',raw,'-af','adelay=1500,apad=pad_dur=9','-ar','48000','-ac','1','-c:a','pcm_s16le',out]);return out}
  /* "Draft a reply…", a 1.6 s pause (a separate utterance), then "Send it." */
  fs.writeFileSync(path.join(home,'draft.raw.wav'),draft);fs.writeFileSync(path.join(home,'sendit.raw.wav'),sendit);
  const dlen=parseFloat(cp.execFileSync('ffprobe',['-v','error','-show_entries','format=duration','-of','csv=p=0',path.join(home,'draft.raw.wav')]).toString());
  const WAV5=path.join(home,'sendit.wav');
  cp.execFileSync('ffmpeg',['-v','error','-y','-i',path.join(home,'draft.raw.wav'),'-i',path.join(home,'sendit.raw.wav'),'-filter_complex',
    '[0]adelay=1500[a];[1]adelay='+Math.round(1500+dlen*1000+1600)+'[b];[a][b]amix=inputs=2:duration=longest:normalize=0,apad=pad_dur=12','-ar','48000','-ac','1','-c:a','pcm_s16le',WAV5]);
  const WAV1=mic(said,'said'),WAV2=mic(risky,'risky'),WAV4=mic(gosay,'gosay');
  /* the barge mic, over digital silence: "Mm-hm." at 6 s, "Stop." at 10 s, "Stop, stop, please stop." at 18 s, then 16 s of silence */
  const WAV3=path.join(home,'stop.wav');[['mm',mmhm],['s1',stop1],['s3',stopw]].forEach(([n,b])=>fs.writeFileSync(path.join(home,n+'.raw.wav'),b));
  cp.execFileSync('ffmpeg',['-v','error','-y','-i',path.join(home,'mm.raw.wav'),'-i',path.join(home,'s1.raw.wav'),'-i',path.join(home,'s3.raw.wav'),'-filter_complex',
    '[0]adelay=6000[a];[1]adelay=10000[b];[2]adelay=18000[c];[a][b][c]amix=inputs=3:duration=longest:normalize=0,apad=pad_dur=16','-ar','48000','-ac','1','-c:a','pcm_s16le',WAV3]);
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const srv=cp.spawn(BOARD,['--serve','127.0.0.1:'+port],{env:Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',CLAUDE_SPEECH_ADDR:SPEECH,CLAUDE_ACTIVITY_DIR:path.join(home,'act'),BOARD_CONTROL_AUDIT:path.join(home,'audit.log')}),stdio:'ignore'});
  process.on('exit',()=>{for(const c of [srv])try{if(c)c.kill('SIGKILL')}catch(e){}});  // every exit path stops what this test started (a board left per selftest run, 18 Nov)
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<50;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  const spy=()=>{window.__streams=[];const g=navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);navigator.mediaDevices.getUserMedia=c=>g(c).then(st=>{window.__streams.push(st);return st});
    window.__played=[];const o=AudioBufferSourceNode.prototype.start;AudioBufferSourceNode.prototype.start=function(){window.__played.push(this.buffer?this.buffer.duration:0);return o.apply(this,arguments)}};
  const page0hook={};
  async function session(wavFile,label,body,bargeOn,carOn){
    fs.writeFileSync(tp,START);
    const browser=await chromium.launch({executablePath:findChromium(),args:['--no-sandbox','--use-fake-ui-for-media-stream','--use-fake-device-for-media-stream','--use-file-for-fake-audio-capture='+wavFile,'--autoplay-policy=no-user-gesture-required']});
    try{
      const ctx=await browser.newContext({extraHTTPHeaders:{'Tailscale-User-Login':'owner@test'},permissions:['microphone'],viewport:{width:390,height:844},isMobile:true,hasTouch:true,deviceScaleFactor:2});
      await ctx.route('**/term/**',r=>r.fulfill({status:200,contentType:'text/html',body:'<html><body style="background:#111"></body></html>'}));
      const sent=[],speaks=[];let sttDelay=0;
      await ctx.route('**/api/control/stt',async r=>{if(sttDelay)await sleep(sttDelay);r.continue()});
      page0hook.delay=v=>{sttDelay=v};
      await ctx.route('**/api/control/prompt',r=>{sent.push(JSON.parse(r.request().postData()));r.fulfill({status:200,contentType:'application/json',body:'{"ok":true}'})});
      const page=await ctx.newPage();await page.addInitScript(spy);
      page.on('request',q=>{if(q.url().endsWith('/api/control/speak')&&q.method()==='POST')speaks.push(JSON.parse(q.postData()||'{}'))});
      const errs=[];page.on('pageerror',e=>errs.push(e.message));
      await page.goto(base+'/');await until(page,()=>!!window.boardTerm&&!!window.boardFlow,null,10000);
      await page.evaluate(([s,b,c])=>{try{localStorage.clear();localStorage.setItem('board-voice-flow-barge',b?'on':'off');if(c)localStorage.setItem('board-voice-flow-car','on')}catch(e){};window.boardTerm.open(s)},[S,!!bargeOn,!!carOn]);
      const P='.ctl-term';await page.waitForSelector(P+' .ctl-term-bar .say',{state:'attached'});await sleep(600);
      await page.click(P+' .ctl-term-bar [data-a=voice]');await sleep(250);
      check(label+': the voice sheet offers Conversation, off',(await page.$eval(P+' .ctl-term-vmenu .flow',b=>b.getAttribute('aria-pressed')))==='false');
      check(label+': the menu shows "Interrupt by voice" as set',(await page.$eval(P+' .ctl-term-menu .vbarge',b=>b.textContent))===(bargeOn?'On':'Off (louder)'));
      await page.click(P+' .ctl-term-menu [data-a=vbarge]');
      check(label+': "Interrupt by voice" toggles and is remembered',(await page.$eval(P+' .ctl-term-menu .vbarge',b=>b.textContent))===(bargeOn?'Off (louder)':'On')&&
        (await page.evaluate(()=>localStorage.getItem('board-voice-flow-barge')))===(bargeOn?'off':'on'));
      await page.click(P+' .ctl-term-menu [data-a=vbarge]');
      /* In the car (0.58.7): a row of its own, toggles and is remembered */
      check(label+': the menu shows "In the car" as set',(await page.$eval(P+' .ctl-term-menu .vcar',b=>b.textContent))===(carOn?'On':'Off'));
      await page.click(P+' .ctl-term-menu [data-a=vcar]');
      check(label+': "In the car" toggles and is remembered',(await page.$eval(P+' .ctl-term-menu .vcar',b=>b.textContent))===(carOn?'Off':'On')&&
        (await page.evaluate(()=>localStorage.getItem('board-voice-flow-car')))===(carOn?'off':'on'));
      await page.click(P+' .ctl-term-menu [data-a=vcar]');
      check(label+': ... and back',(await page.evaluate(()=>localStorage.getItem('board-voice-flow-car')))===(carOn?'on':'off'));
      await page.click(P+' .ctl-term-menu [data-a=vprog]');
      check(label+': "Progress lines" toggles Spoken/Quiet',(await page.$eval(P+' .ctl-term-menu .vprog',b=>b.textContent))==='Quiet'&&(await page.evaluate(()=>localStorage.getItem('board-voice-flow-progress')))==='quiet');
      await page.click(P+' .ctl-term-menu [data-a=vprog]');
      if(OUT)await page.screenshot({path:path.join(OUT,'flow-menu-'+label+'.png')});
      await page.click(P+' .ctl-term-vmenu .say');await sleep(200);   // Listen to replies on first: Conversation must take it over and hand it back
      check(label+': Listen to replies is on before Conversation',await page.$eval(P+' .ctl-term-vmenu .say',b=>b.classList.contains('on')));
      await page.click(P+' .ctl-term-vmenu .flow');
      check(label+': turned on, the Flow bar shows and the menu says On',await until(page,()=>{var e=document.getElementById('cflow');return e&&!e.hidden},null,3000)&&(await page.$eval(P+' .ctl-term-vmenu .flow',b=>b.getAttribute('aria-pressed')))==='true');
      await page.click(P+' .ctl-term-bar [data-a=voice]').catch(()=>{});
      check(label+': while Conversation is on, Listen is locked and the reader pref is off',await page.evaluate(([P,S])=>document.querySelector(P+' .say').classList.contains('lock')&&localStorage.getItem('board-voice-auto-'+S)==='0',[P,S]));
      await page.$eval(P+' .ctl-term-compose .mic',b=>b.click());await sleep(300);
      check(label+': the mic will not record while Conversation listens',await page.$eval(P+' .ctl-term-compose .mic',b=>!b.classList.contains('rec')&&!b.classList.contains('busy')));
      check(label+': the voice button says Conversation',await page.$eval(P+' .ctl-term-bar .voice',b=>b.dataset.mode==='conv'&&/Conversation/.test(b.getAttribute('aria-label'))));
      check(label+': it is listening without a tap',await until(page,()=>/listening|capturing/.test(window.boardFlow.state().state),null,5000),await page.evaluate(()=>window.boardFlow.state().state));
      await body(page,sent,speaks,errs);
      await page.click('#cflow .cf-x');
      check(label+': Listen to replies is handed back when Conversation ends',await until(page,([P,S])=>document.querySelector(P+' .say').classList.contains('on')&&localStorage.getItem('board-voice-auto-'+S)==='1',[P,S],3000));
      check(label+': off hides the bar and releases the microphone',await until(page,()=>document.getElementById('cflow').hidden&&window.__streams.every(s=>s.getTracks().every(t=>t.readyState==='ended')),null,3000));
      check(label+': no page errors',errs.length===0,errs.join(' | '));
    }finally{await browser.close()}
  }
  /* one tap (0.58.6, Nell 18 Nov): the headset in the session's terminal title bar and on its card starts and stops Flow */
  async function oneTap(label,opts){
    fs.writeFileSync(tp,START);
    const browser=await chromium.launch({executablePath:findChromium(),args:['--no-sandbox','--use-fake-ui-for-media-stream','--use-fake-device-for-media-stream','--use-file-for-fake-audio-capture='+WAV1,'--autoplay-policy=no-user-gesture-required']});
    try{
      const ctx=await browser.newContext(Object.assign({extraHTTPHeaders:{'Tailscale-User-Login':'owner@test'},permissions:['microphone']},opts));
      await ctx.route('**/term/**',r=>r.fulfill({status:200,contentType:'text/html',body:'<html><body style="background:#111"></body></html>'}));
      const sent=[];await ctx.route('**/api/control/prompt',r=>{sent.push(1);r.fulfill({status:200,contentType:'application/json',body:'{"ok":true}'})});
      const page=await ctx.newPage();await page.addInitScript(spy);
      const errs=[];page.on('pageerror',e=>errs.push(e.message));
      /* the session's own page (?p= the throwaway project, never a real one): its card, its terminal opened beside it */
      fs.mkdirSync(path.join(home,'act'),{recursive:true});
      fs.writeFileSync(path.join(home,'act',S+'.jsonl'),JSON.stringify({ts:Date.now()/1000,ev:'SessionStart',sid:SID.slice(0,8),tmux:S,tp})+'\n');
      await page.goto(base+'/?p='+S);await until(page,()=>!!window.boardTerm&&!!window.boardFlow,null,10000);
      await page.evaluate(()=>{try{localStorage.clear()}catch(e){}});
      const C='.slot[data-slot=session-actions] .ctl-flow',T='.ctl-term .ctl-term-bar [data-a=flow]';
      const L=label+' one tap: ';
      check(L+'the session card has a Conversation Flow button',await until(page,s=>{const b=document.querySelector('.slot[data-slot=session-actions] .ctl-flow');return !!b&&b.dataset.flow===s},S,10000)&&
        (await page.$eval(C,b=>b.getAttribute('aria-label')))==='Conversation Flow'&&(await page.$eval(C,b=>b.getAttribute('aria-pressed')))==='false');
      await page.waitForSelector(T,{state:'attached'});await sleep(500);
      const tapT=()=>page.$eval(T,b=>b.click());
      const fit=()=>{const b=document.querySelector('.ctl-term .ctl-term-bar [data-a=voice]'),r=b.getBoundingClientRect(),x=b.closest('.ctl-term-bar').querySelector('[data-a=x]').getBoundingClientRect();
        return /^Voice/.test(b.getAttribute('aria-label'))&&r.width>0&&x.width>0&&x.right<=b.closest('.ctl-term').getBoundingClientRect().right+0.5&&r.right<=x.left};  /* Close inside its own window (a pinned panel sits beside the page) */
      check(L+'the open terminal\'s title bar has the voice button, and Close still fits',await until(page,fit,null,4000),JSON.stringify(await page.evaluate(()=>{const x=document.querySelector('.ctl-term-bar [data-a=x]').getBoundingClientRect();return [x.left,x.right,x.width,innerWidth,document.querySelector('.ctl-term').getBoundingClientRect().right]})));
      if(OUT)await page.screenshot({path:path.join(OUT,'flow-onetap-'+label+'-off.png')});
      await tapT();
      check(L+'a tap turns Flow on for that session',await until(page,s=>window.boardFlow.on(s),S,3000)&&await until(page,()=>{var e=document.getElementById('cflow');return e&&!e.hidden},null,3000));
      check(L+'every Flow button (the one in the terminal bar, the hidden card one) shows it is on',await until(page,()=>{const a=[...document.querySelectorAll('[data-flow]')];return a.length===2&&!document.querySelector('#crumb [data-pn=flow]')&&a.every(b=>b.classList.contains('on')&&b.getAttribute('aria-pressed')==='true')},null,2000));
      check(L+'it listens without another tap',await until(page,()=>/listening|capturing|grace/.test(window.boardFlow.state().state),null,5000),await page.evaluate(()=>window.boardFlow.state().state));
      if(OUT)await page.screenshot({path:path.join(OUT,'flow-onetap-'+label+'-on.png')});
      await tapT();
      check(L+'a second tap turns it off, unlights both and releases the microphone',await until(page,s=>!window.boardFlow.on(s)&&document.getElementById('cflow').hidden&&
        [...document.querySelectorAll('[data-flow]')].every(b=>!b.classList.contains('on')&&b.getAttribute('aria-pressed')==='false')&&window.__streams.every(st=>st.getTracks().every(t=>t.readyState==='ended')),S,3000));
      /* the card's button, with the terminal closed (on a phone the terminal covers the card) */
      await page.evaluate(s=>window.boardTerm.close(s),S);await sleep(300);
      await page.evaluate(()=>document.querySelector('.slot[data-slot=session-actions] .ctl-flow').click());
      check(L+'the card button turns it on',await until(page,s=>window.boardFlow.on(s)&&document.querySelector('.slot[data-slot=session-actions] .ctl-flow').classList.contains('on'),S,3000));
      if(OUT)await page.screenshot({path:path.join(OUT,'flow-onetap-'+label+'-card.png')});
      await page.click('#cflow .cf-x');
      check(L+'off from the Flow bar unlights the card button',await until(page,s=>!window.boardFlow.on(s)&&document.querySelector('.slot[data-slot=session-actions] .ctl-flow').getAttribute('aria-pressed')==='false',S,3000));
      check(L+'nothing was sent',sent.length===0);
      check(L+'no page errors',errs.length===0,errs.join(' | '));
    }finally{await browser.close()}
  }
  try{
    await oneTap('phone',{viewport:{width:390,height:844},isMobile:true,hasTouch:true,deviceScaleFactor:2});
    await oneTap('desktop',{viewport:{width:1440,height:900}});
    await session(WAV1,'phone',async(page,sent,speaks)=>{
      const got=await until(page,()=>/heard/.test(JSON.stringify(window.__flowlog||[])),null,15000);
      check('it hears the sentence and ticks "heard"',got);
      await until(page,()=>window.boardFlow.state().state==='grace',null,5000);
      if(OUT)await page.screenshot({path:path.join(OUT,'flow-grace.png')});
      const t0=Date.now();
      check('after the grace window it sends the sentence',await (async()=>{const end=Date.now()+15000;while(Date.now()<end){if(sent.length)return true;await sleep(100)}return false})(),JSON.stringify(sent));
      const p=sent[0]||{};
      check('the prompt is what was said',/please run the tests and tell me what fails/i.test(p.text||''),p.text);
      check('it asks Claude for a short spoken part first',/Spoken via Conversation Flow/.test(p.text||'')&&/---/.test(p.text||''),p.text);
      check('it goes to the right session',p.session===S,p.session);
      check('then it is quiet while Claude works',await until(page,()=>window.boardFlow.state().state==='working',null,4000),await page.evaluate(()=>window.boardFlow.state().state));
      if(OUT)await page.screenshot({path:path.join(OUT,'flow-working.png')});
      const n0=await page.evaluate(()=>window.__played.length);await sleep(3000);
      check('nothing is said in the first seconds of work, and the mic does not send again',(await page.evaluate(()=>window.__played.length))===n0&&sent.length===1);
      fs.appendFileSync(tp,[rec({type:'user',message:{role:'user',content:p.text}}),rec({type:'assistant',message:{stop_reason:'end_turn',content:[{type:'text',text:'Two tests fail, both in the shop module.\n\n---\n\n## Details\nThe `test_shop_price` and `test_shop_stock` tests fail with a KeyError at line 42.'}]}})].join('\n')+'\n');
      check('when the reply lands it is read without a tap',await until(page,()=>window.boardFlow.state().state==='speaking',null,6000));
      check('it offers the details, then the mic reopens',await until(page,()=>/say Want the details/.test(JSON.stringify(window.__flowlog))&&/listening|capturing|grace/.test(window.boardFlow.state().state),null,30000),
        JSON.stringify((await page.evaluate(()=>window.__flowlog)).slice(-6)));
      check('car off: the mic is closed while the reply is read (louder)',/mic closed while speaking/.test(await page.evaluate(()=>JSON.stringify(window.__flowlog))));
      check('only the spoken part is asked for',speaks.some(b=>b.part==='spoken'&&!b.peek),JSON.stringify(speaks.slice(-3)));
      if(OUT)await page.screenshot({path:path.join(OUT,'flow-listening.png')});
    });
    /* In the car (0.58.7, Nell 18 Nov): the car plays only the call route, so the mic stays open while a reply is read */
    await session(WAV1,'car',async(page,sent)=>{
      const L=()=>page.evaluate(()=>JSON.stringify(window.__flowlog));
      check('car: the Flow bar\'s car button shows it on',await page.$eval('#cflow .cf-car',b=>b.classList.contains('on')&&b.getAttribute('aria-pressed')==='true'));
      check('car: the message is sent as usual',await (async()=>{for(let i=0;i<300;i++){if(sent.length)break;await sleep(100)}return sent.length===1})(),(await L()).slice(-400));
      await until(page,()=>window.boardFlow.state().state==='working',null,4000);
      fs.appendFileSync(tp,[rec({type:'user',message:{role:'user',content:sent[0].text}}),rec({type:'assistant',message:{stop_reason:'end_turn',content:[{type:'text',text:'Two tests fail, both in the shop module.\n\n---\n\nDetails.'}]}})].join('\n')+'\n');
      check('car: the reply is read',await until(page,()=>window.boardFlow.state().state==='speaking'&&window.__played.length>0,null,8000),(await L()).slice(-400));
      check('car: the mic stays open while it is read',await page.evaluate(()=>window.__streams.some(s=>s.getTracks().some(t=>t.readyState==='live'))));
      await until(page,()=>/say Want the details/.test(JSON.stringify(window.__flowlog)),null,30000);
      const lg=await L();
      check('car: the log says the mic was kept open, never closed',/mic kept open while speaking \(in the car\)/.test(lg)&&!/mic closed while speaking/.test(lg),lg.slice(-600));
      check('car: barge-in still follows its own setting (off)',await page.evaluate(()=>window.boardFlow.state().car===true&&window.boardFlow.state().barge===false));
      await page.click('#cflow .cf-car');
      check('car: the Flow bar button turns it off and it is remembered',await page.evaluate(()=>!document.querySelector('#cflow .cf-car').classList.contains('on')&&localStorage.getItem('board-voice-flow-car')==='off'&&window.boardFlow.state().car===false));
      if(OUT)await page.screenshot({path:path.join(OUT,'flow-car.png')});
    },false,true);
    await session(WAV2,'risky',async(page,sent)=>{
      check('a risky prompt is read back for confirmation',await until(page,()=>window.boardFlow.state().state==='confirm',null,20000),JSON.stringify(await page.evaluate(()=>(window.__flowlog||[]).slice(-5))));
      check('the read-back names the risky word',await until(page,()=>/say That mentions (delete|push)/.test(JSON.stringify(window.__flowlog)),null,3000));
      await sleep(4000);
      check('and it is not sent without "send"',sent.length===0,JSON.stringify(sent));
      if(OUT)await page.screenshot({path:path.join(OUT,'flow-confirm.png')});
    });
    await session(WAV3,'barge',async(page,sent)=>{
      const LONG='The tests ran and two of them failed, both in the shop module. The price test expected twelve pounds and got ten. The stock test could not find the warehouse key, which looks like the same missing setting. I can fix the setting and run them again if you want. That should only take a minute or two.';
      fs.appendFileSync(tp,[rec({type:'user',message:{role:'user',content:'Run the tests'}}),rec({type:'assistant',message:{stop_reason:'end_turn',content:[{type:'text',text:LONG+'\n\n---\n\nDetails here.'}]}})].join('\n')+'\n');
      await sleep(500);await page.evaluate(()=>window.boardFlow.repeat());
      check('barge: the reply is being read',await until(page,()=>window.boardFlow.state().state==='speaking'&&window.__played.length>0,null,8000),JSON.stringify(await page.evaluate(()=>window.boardFlow.state())));
      const L=()=>page.evaluate(()=>JSON.stringify(window.__flowlog));
      check('barge: "mm-hm" over the reply ducks it, then it carries on',await until(page,()=>/barge resume/.test(JSON.stringify(window.__flowlog)),null,12000)&&!/barge stop/.test(await L())&&
        (await page.evaluate(()=>window.boardFlow.state().state))==='speaking',(await L()).slice(-600));
      check('barge: a short "Stop." stops the reading',await until(page,()=>/barge stop/.test(JSON.stringify(window.__flowlog)),null,8000),(await L()).slice(-600));
      check('barge: it listens again, nothing sent',await until(page,()=>/Stopped/.test(JSON.stringify(window.__flowlog))&&window.boardFlow.state().state==='listening',null,8000)&&sent.length===0,(await L()).slice(-600));
      await page.evaluate(()=>{window.__flowlog=[];window.boardFlow.repeat()});
      check('barge: talking over it for a second stops the reading',await until(page,()=>/barge stop/.test(JSON.stringify(window.__flowlog))&&!/barge short/.test(JSON.stringify(window.__flowlog)),null,14000),(await L()).slice(-600));
      check('barge: "stop, stop, please stop" is taken as stop, not sent, and it listens again',await until(page,()=>/Stopped/.test(JSON.stringify(window.__flowlog))&&window.boardFlow.state().state==='listening',null,10000)&&sent.length===0,
        JSON.stringify((await page.evaluate(()=>window.__flowlog)).slice(-6))+' sent='+sent.length);
      if(OUT)await page.screenshot({path:path.join(OUT,'flow-barge.png')});
      /* the locked phone: page hidden and the mic hands over exact zeros (the WAV's silence) */
      await page.evaluate(()=>{Object.defineProperty(document,'hidden',{configurable:true,get:()=>true});document.dispatchEvent(new Event('visibilitychange'))});
      check('screen off: a silenced mic pauses listening',await until(page,()=>window.boardFlow.state().silenced&&window.boardFlow.state().state==='lapsed',null,5000),JSON.stringify(await page.evaluate(()=>window.boardFlow.state())));
      await page.evaluate(()=>{Object.defineProperty(document,'hidden',{configurable:true,get:()=>false});document.dispatchEvent(new Event('visibilitychange'))});
      check('screen on: it says why it stopped and listens again',await until(page,()=>/say The screen went off/.test(JSON.stringify(window.__flowlog))&&window.boardFlow.state().state==='listening'&&!window.boardFlow.state().silenced,null,15000),
        JSON.stringify((await page.evaluate(()=>window.__flowlog)).slice(-5)));
      check('nothing was sent in the barge session',sent.length===0);
    },true);
    await session(WAV5,'send it',async(page,sent)=>{
      check('"send it" said on its own sends the message without those words',await (async()=>{for(let i=0;i<200;i++){if(sent.length)break;await sleep(100)}return sent.length===1&&/draft a reply to the client about the invoice/i.test(sent[0].text)&&!/send it/i.test(sent[0].text.split('[Spoken')[0])})(),
        JSON.stringify(sent)+' '+JSON.stringify((await page.evaluate(()=>window.__flowlog)).slice(-8)));
    });
    await session(WAV4,'guards',async(page,sent)=>{
      const L=()=>page.evaluate(()=>JSON.stringify(window.__flowlog));
      /* a sentence that ends in "go" is a sentence, not a command: it waits out the grace window and is sent whole */
      check('guards: a sentence ending in "go" is not sent early',await until(page,()=>window.boardFlow.state().state==='grace'&&/files go/i.test(window.boardFlow.state().text),null,15000)&&sent.length===0,(await L()).slice(-400));
      await until(page,()=>false,null,1200);
      check('guards: ... and is sent whole after the grace window',await (async()=>{for(let i=0;i<60;i++){if(sent.length)break;await sleep(100)}return sent.length===1&&/log files go/i.test(sent[0].text)})(),JSON.stringify(sent));
      /* off while capturing, then on again: nothing from before is heard or sent */
      await page.evaluate(()=>window.boardFlow.off());await sleep(300);
      await page.evaluate(()=>{window.__flowlog=[]});
      await page.evaluate(s=>window.boardFlow.start(s),S);
      await until(page,()=>window.boardFlow.state().state==='capturing',null,6000);
      await page.evaluate(()=>window.boardFlow.off());await sleep(200);await page.evaluate(()=>{window.__flowlog=[]});
      await page.evaluate(s=>window.boardFlow.start(s),S);await sleep(900);
      check('guards: speech cut off by Flow off is not heard after it is turned on again',!/heard/.test(await L()),(await L()).slice(-300));
      /* the screen goes off while a sentence is still being transcribed: it is held, not sent; back on, it is read back */
      page0hook.delay(2500);
      await until(page,()=>/ear heard/.test(JSON.stringify(window.__flowlog)),null,10000);
      await page.evaluate(()=>{Object.defineProperty(document,'hidden',{configurable:true,get:()=>true});document.dispatchEvent(new Event('visibilitychange'))});
      check('guards: screen off mid-transcription holds the words',await until(page,()=>window.boardFlow.state().state==='lapsed'&&/log files go/i.test(window.boardFlow.state().text),null,8000),JSON.stringify(await page.evaluate(()=>window.boardFlow.state())));
      await sleep(3500);
      check('guards: ... and sends nothing while the screen is off',sent.length===1,JSON.stringify(sent.slice(1)));
      page0hook.delay(0);
      await page.evaluate(()=>{Object.defineProperty(document,'hidden',{configurable:true,get:()=>false});document.dispatchEvent(new Event('visibilitychange'))});
      check('guards: back on, the held message is read back for send or cancel',await until(page,()=>window.boardFlow.state().state==='confirm'&&/held your message/.test(JSON.stringify(window.__flowlog)),null,10000),(await L()).slice(-300));
      await sleep(6000);  /* the fake mic repeats its sentence: talk that is not "send" never sends */
      check('guards: other talk during the read-back does not send it',sent.length===1,JSON.stringify(sent.slice(1)));
      await page.evaluate(()=>window.__streams.forEach(st=>st.getTracks().forEach(t=>t.stop())));  /* then the room goes quiet */
      check('guards: unanswered, the read-back pauses with the message held, never sent',await until(page,()=>window.boardFlow.state().state==='lapsed',null,30000)&&sent.length===1&&/log files go/i.test(await page.evaluate(()=>window.boardFlow.state().text)),
        JSON.stringify(await page.evaluate(()=>window.boardFlow.state()))+' sent='+sent.length);
    });
  }finally{srv.kill();fs.rmSync(home,{recursive:true,force:true})}
  console.log(fails?'FAIL: '+fails+' conversation flow check(s)':'OK: all conversation flow checks passed');process.exit(fails?1:0)
})().catch(e=>{console.error(e);process.exit(1)});
