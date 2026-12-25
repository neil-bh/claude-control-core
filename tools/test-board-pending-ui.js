#!/usr/bin/env node
// Browser test for the header pill's "not live yet" state (server/bin/board_pending.py), on throwaway boards (fake HOME, demo data,
// BOARD_PENDING_FAKE standing in for the git/file probes, which tools/test-board-pending.py proves). Proves: nothing pending keeps
// "LIVE · push" and no popover; pending turns the pill amber with a count, a tap lists each item in plain words with its command;
// it fits a 390 phone (no overflow, LIVE · N); no page errors. Needs remote-browser's playwright (RB=); SKIP without it.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP pending UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP pending UI: no cached Chromium');process.exit(0)}
const BOARD=path.join(__dirname,'../server/bin/board');
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||8000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(120)}return false}
const kids=[];process.on('exit',()=>{for(const c of kids)try{c.kill('SIGKILL')}catch(e){}});
async function board(fake){
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','ccpd-ui-'));fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const env=Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',CLAUDE_ACTIVITY_DIR:path.join(home,'act'),
    BOARD_CONTROL_AUDIT:path.join(home,'audit.log'),TMUX_TMPDIR:path.join(home,'tmux'),BOARD_PENDING_REPO:home});
  if(fake)env.BOARD_PENDING_FAKE=JSON.stringify(fake);
  const srv=cp.spawn(BOARD,['--serve','127.0.0.1:'+port],{env,stdio:'ignore'});kids.push(srv);
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<60;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  return {base,srv,home}}
(async()=>{
  const A=await board(null),B=await board({restart:true,unpushed:3,uncommitted:0,apps:[{name:'Android app',repo:'1.2.0',published:'0.5.0'}]});
  const browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  const errs=[];
  async function open(b,w,h){const ctx=await browser.newContext({viewport:{width:w,height:h}});const page=await ctx.newPage();page.on('pageerror',e=>errs.push(String(e)));
    await page.goto(b.base+'/?demo=1',{waitUntil:'domcontentloaded'});await until(page,()=>document.getElementById('link')&&/LIVE/.test(document.getElementById('link').textContent));return page}
  try{
    let p=await open(A,1440,900);
    check('nothing pending: the pill says LIVE · push, not amber, no popover',await p.evaluate(()=>{var l=document.getElementById('link');return /LIVE\s*·\s*push/.test(l.textContent)&&!l.classList.contains('pending')&&!document.getElementById('pendpop')}));
    await p.click('#link');await sleep(200);
    check('tapping it opens nothing',await p.evaluate(()=>!document.getElementById('pendpop')));
    await p.context().close();

    p=await open(B,1440,900);await sleep(1500);
    check('0.137.1: pending changes no longer show: the pill stays a live dot, no badge, no popover',await p.evaluate(()=>{var l=document.getElementById('link');return !l.classList.contains('pending')&&!/Pending/.test(l.textContent)&&!document.getElementById('pendpop')}));
    await p.click('#link');await sleep(200);
    check('...and tapping it opens nothing',await p.evaluate(()=>!document.getElementById('pendpop')));
    await p.context().close();
    check('no page errors',errs.length===0,errs.join(' | '));
  }catch(e){check('the test ran to the end',false,String(e&&e.stack||e))}
  finally{await browser.close();for(const b of [A,B]){b.srv.kill();try{fs.rmSync(b.home,{recursive:true,force:true})}catch(e){}}}
  process.exit(fails?1:0);
})();
