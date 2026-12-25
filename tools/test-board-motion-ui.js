#!/usr/bin/env node
// Browser test for round 2 of the motion layer (server/bin/board_work.py) on a throwaway board (fake HOME, demo data):
// the gate (driven browser off, ?motion=1 on, ?still=1 off, reduced motion off), the at-work strip (hidden idle, counts
// working), the leave ghost and the panel close (animated only when the gate is open, immediate otherwise), ring count-up.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP motion UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP motion UI: no cached Chromium');process.exit(0)}
let fails=0;const check=(n,c,x)=>{console.log((c?'  PASS ':'  FAIL ')+n+(x&&!c?'  ('+x+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','motion-ui-'));fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const srv=cp.spawn(path.join(__dirname,'../server/bin/board'),['--serve','127.0.0.1:'+port],{env:Object.assign({},process.env,{HOME:home,BOARD_NO_PUSH:'1',BOARD_USAGE_SAMPLER:'0',CLAUDE_ACTIVITY_DIR:path.join(home,'act'),TMUX_TMPDIR:path.join(home,'tmux')}),stdio:'ignore'});
  process.on('exit',()=>{try{srv.kill('SIGKILL')}catch(e){}});
  const base='http://127.0.0.1:'+port;for(let i=0;i<60;i++){try{await fetch(base+'/api/state');break}catch(e){await sleep(200)}}
  const browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  async function open(q,rm){const ctx=await browser.newContext({viewport:{width:1200,height:800},reducedMotion:rm?'reduce':'no-preference'});const p=await ctx.newPage();p.__errs=[];p.on('pageerror',e=>p.__errs.push(String(e)));
    await p.goto(base+'/?demo=1'+(q||''),{waitUntil:'domcontentloaded'});await sleep(2800);return p}
  let p=await open('');
  check('gate closed in a driven browser',await p.evaluate(()=>window.mxOn()===false));
  check('strip shows the working count',await p.evaluate(()=>{var e=document.getElementById('mxwork');return !!e&&!e.hidden&&/at work/.test(e.textContent)&&e.getAttribute('aria-label').indexOf('working')>0}));
  check('strip hides when nothing works',await p.evaluate(()=>{window.mxWork(0,0);var e=document.getElementById('mxwork');return e.hidden&&!e.classList.contains('on')}));
  check('closed gate: panel removed at once',await p.evaluate(()=>{var d=document.createElement('div');document.body.appendChild(d);window.mxClose(d);return !d.isConnected}));
  check('closed gate: no ghost',await p.evaluate(()=>{var c=document.querySelector('.srow,.card');window.mxLeave(c);return !document.querySelector('.mx-ghost')}));
  check('no page errors (gate closed)',p.__errs.length===0,p.__errs.join('|'));
  p=await open('&motion=1');
  check('?motion=1 opens the gate',await p.evaluate(()=>window.mxOn()===true));
  check('open gate: a leaving row leaves a ghost that goes away',await p.evaluate(async()=>{var c=document.querySelector('.srow,.card');window.mxLeave(c);var g=document.querySelector('.mx-ghost');var had=!!g&&g.getAttribute('aria-hidden')==='true';await new Promise(r=>setTimeout(r,900));return had&&!document.querySelector('.mx-ghost')}));
  check('open gate: a panel fades before it goes',await p.evaluate(async()=>{var d=document.createElement('div');document.body.appendChild(d);window.mxClose(d);var still=d.isConnected;await new Promise(r=>setTimeout(r,700));return still&&!d.isConnected}));
  check('open gate: the ring counts up to the reading',await p.evaluate(async()=>{var L=window.boardApp.state().limits||{},t=document.querySelector('#k-fh text');if(!t||L.fh_pct==null)return true;
    window.mxRings({fh_pct:10,sd_pct:L.sd_pct});var a=t.textContent;await new Promise(r=>setTimeout(r,1500));window.mxRings(L);await new Promise(r=>setTimeout(r,4000));return /%$/.test(a)&&t.textContent===Math.round(L.fh_pct)+'%'}));
  check('no page errors (gate open)',p.__errs.length===0,p.__errs.join('|'));
  p=await open('&motion=1&still=1');
  check('?still=1 closes the gate',await p.evaluate(()=>window.mxOn()===false));
  p=await open('&motion=1',true);
  check('reduced motion closes the gate',await p.evaluate(()=>window.mxOn()===false));
  await browser.close();console.log(fails?'FAILED':'all passed');process.exit(fails?1:0)})();
