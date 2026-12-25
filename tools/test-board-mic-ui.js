#!/usr/bin/env node
// Browser test: ONE microphone owner (server/bin/board_mic.py). Chromium's fake audio device stands in for the mic, and
// getUserMedia is wrapped to behave like an Android phone: it counts live tracks and rejects with NotReadableError
// ("Could not start audio source") if a capture is still live when another opens. Proves: Ask's mic, Listen (the
// dictation entry) and Conversation's own acquire never overlap (at most one live capture at any moment, no busy
// error), a first NotReadableError is retried once after releasing, and the busy message says what to do.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP mic UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP mic UI: no cached Chromium');process.exit(0)}
let fails=0;const check=(n,c,x)=>{console.log((c?'  PASS ':'  FAIL ')+n+(x&&!c?'  ('+x+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','mic-ui-'));fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const srv=cp.spawn(path.join(__dirname,'../server/bin/board'),['--serve','127.0.0.1:'+port],{env:Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',BOARD_USAGE_SAMPLER:'0',CLAUDE_ACTIVITY_DIR:path.join(home,'act'),TMUX_TMPDIR:path.join(home,'tmux'),HANDOFF_DIR:path.join(home,'handoff'),HANDOFF_NO_START:'1',HANDOFF_NO_LIVE:'1'}),stdio:'ignore'});
  process.on('exit',()=>{try{srv.kill('SIGKILL')}catch(e){}});
  const base='http://127.0.0.1:'+port;for(let i=0;i<60;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  const browser=await chromium.launch({executablePath:findChromium(),args:['--no-sandbox','--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream']});
  const ctx=await browser.newContext({viewport:{width:1200,height:800},permissions:['microphone'],extraHTTPHeaders:{'Tailscale-User-Login':'owner@test'}});
  await ctx.addInitScript(()=>{
    var real=navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices),all=[];window.__gum={calls:0,busy:0,max:0,failFirst:false,log:[]};
    var live=function(){return all.reduce(function(n,s){return n+s.getAudioTracks().filter(function(t){return t.readyState==='live'}).length},0)};window.__live=live;
    navigator.mediaDevices.getUserMedia=function(c){var g=window.__gum;g.calls++;
      if(g.failFirst){g.failFirst=false;var e=new Error('Could not start audio source');e.name='NotReadableError';return Promise.reject(e)}
      if(live()>0){g.busy++;var e2=new Error('Could not start audio source');e2.name='NotReadableError';return Promise.reject(e2)}
      return real(c).then(function(s){all.push(s);g.max=Math.max(g.max,live());return s})}});
  const p=await ctx.newPage();const errs=[];p.on('pageerror',e=>errs.push(String(e)));
  await p.goto(base+'/?demo=1',{waitUntil:'domcontentloaded'});
  for(let i=0;i<40&&!(await p.evaluate(()=>!!window.boardMic&&!!window.boardAsk&&!!window.boardControl));i++)await sleep(150);
  check('the shared microphone owner is on the page',await p.evaluate(()=>!!window.boardMic));
  // 1. Ask's mic, then Listen (dictation) takes over, then Conversation's acquire: never two live, never a busy error
  await p.click('#ask-mic');await sleep(700);
  check('Ask: one live capture',await p.evaluate(()=>window.__live()===1));
  await p.evaluate(()=>{window.boardControl.listen(function(){})});await sleep(900);
  check('Listen takes the mic from Ask: still one live capture',await p.evaluate(()=>window.__live()===1&&window.boardMic.owner()==='listen'),await p.evaluate(()=>window.__live()+' '+window.boardMic.owner()));
  check('Ask recorder was stopped when it lost the mic',await p.evaluate(()=>!document.getElementById('ask-mic').classList.contains('rec')));
  await p.evaluate(()=>{window.__flowStream=null;window.boardMic.open('flow').then(function(s){window.__flowStream=s})});await sleep(900);
  check('Conversation takes it from Listen: one live capture',await p.evaluate(()=>window.__live()===1&&window.boardMic.owner()==='flow'));
  await p.evaluate(()=>{window.boardMic.release(window.__flowStream)});await sleep(200);
  check('released: nothing live',await p.evaluate(()=>window.__live()===0&&window.boardMic.live()===0));
  check('never two live at once, never a busy refusal',await p.evaluate(()=>window.__gum.max===1&&window.__gum.busy===0),await p.evaluate(()=>JSON.stringify(window.__gum)));
  // 2. a stuck first attempt is retried once
  const r=await p.evaluate(async()=>{window.__gum.failFirst=true;var c0=window.__gum.calls;try{var s=await window.boardMic.open('ask');var ok=s.getAudioTracks()[0].readyState==='live';window.boardMic.release(s);return {ok:ok,calls:window.__gum.calls-c0}}catch(e){return {err:e.name}}});
  check('NotReadableError is retried once and then works',r.ok===true&&r.calls===2,JSON.stringify(r));
  check('the busy message says what to do',await p.evaluate(()=>{var e=new Error('Could not start audio source');e.name='NotReadableError';var m=window.boardMic.msg(e);return /Microphone busy/.test(m)&&/close the other app/.test(m)&&!/Could not start audio source/.test(m)}));
  // 3. simultaneous starts: at most one live stream ever, the last asker owns it
  const sim=await p.evaluate(async()=>{window.__gum.max=0;window.__gum.busy=0;var lost=[];
    var a=window.boardMic.open('ask',{onLost:function(){lost.push('ask')}}),b=window.boardMic.open('listen',{onLost:function(){lost.push('listen')}}),c=window.boardMic.open('flow');
    var rs=await Promise.all([a,b,c]);await new Promise(function(r){setTimeout(r,300)});
    return {live:window.__live(),mic:window.boardMic.live(),owner:window.boardMic.owner(),max:window.__gum.max,busy:window.__gum.busy,lost:lost.join(',')}});
  check('three captures started at once: exactly one live, the last owns it, no busy error',sim.live===1&&sim.mic===1&&sim.owner==='flow'&&sim.max===1&&sim.busy===0,JSON.stringify(sim));
  check('the earlier owners were told they lost it',sim.lost==='ask,listen',sim.lost);
  await p.evaluate(()=>window.boardMic.reset());
  check('no page errors',errs.length===0,errs.join('|'));
  await browser.close();console.log(fails?'FAILED':'all passed');process.exit(fails?1:0)})();
