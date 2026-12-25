#!/usr/bin/env node
// Browser test (Nell, 1 Dec): /exit inside the session being viewed sends the page back to the Overview (with a note)
// instead of leaving a blank session; a session page opened on an already-ended session stays put (history reading).
// Throwaway board, demo data, the live feed held still so the test sets each state itself.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP exit-home: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP exit-home: no cached Chromium');process.exit(0)}
const BOARD=process.env.BOARD||path.join(__dirname,'../server/bin/board');
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||6000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(120)}return false}
(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','board-exithome-'));
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const srv=cp.spawn(BOARD,['--serve','127.0.0.1:'+port],{env:Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',CLAUDE_ACTIVITY_DIR:path.join(home,'act'),BOARD_CONTROL_AUDIT:path.join(home,'audit.log')}),stdio:'ignore'});
  process.on('exit',()=>{try{srv.kill('SIGKILL')}catch(e){}});
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<60;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  const browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  try{
    const st=await (await fetch(base+'/api/state?demo=1')).json();
    const proj=st.sessions[0].project;
    for(const [label,startEnded] of [['live session, then /exit',false],['already-ended session opened',true]]){
      const ctx=await browser.newContext({viewport:{width:1400,height:900},extraHTTPHeaders:{'Tailscale-User-Login':'owner@test'}});
      await ctx.route(/\/events(\?|$)/,r=>r.abort());let frozen=false;await ctx.route(/\/api\/state(\?|$)/,r=>frozen?r.abort():r.continue());
      const page=await ctx.newPage();const errs=[];page.on('pageerror',e=>errs.push(e.message));
      await page.goto(base+'/?demo=1&p='+encodeURIComponent(proj));await until(page,()=>!!window.boardApp&&window.boardApp.SOLO!==undefined);await sleep(1500);frozen=true;
      const solo=await page.evaluate(()=>!!document.documentElement.classList.contains('solo'));
      check(label+': the page is a session page',solo);
      const set=ended=>page.evaluate(e=>{const S=JSON.parse(JSON.stringify(window.boardApp.state()));S.sessions.forEach(x=>{x.state=e?'ended':'idle'});window.boardApp.take(S)},ended);
      if(!startEnded){await set(false);await sleep(800);await set(true);
        check(label+': it does not jump at once (a restart brings it straight back)',await page.evaluate(()=>/[?&]p=/.test(location.search)));
        check(label+': a bar says it ended, with a countdown and Stay',await until(page,()=>{const b=document.getElementById('endbar');return !!b&&/ended/.test(b.textContent)&&/Overview in \d s/.test(b.textContent)&&!!b.querySelector('[data-eb=stay]')},null,3000));
        const gone=await until(page,()=>!/[?&]p=/.test(location.search),null,14000);
        check(label+': a few seconds after the exit it is on the Overview',gone,await page.evaluate(()=>location.href));
        if(gone){const t=await until(page,()=>!!document.querySelector('.toast,#toasts *,[class*=toast]')&&/ended/.test(document.body.innerText),null,5000);check(label+': the Overview says which session ended',t)}
        // a restart inside the grace keeps the page
        await page.goto(base+'/?demo=1&p='+encodeURIComponent(proj));await until(page,()=>!!window.boardApp);await sleep(1200);frozen=true;
        await set(false);await sleep(500);await set(true);await sleep(1200);await set(false);await sleep(7500);
        check(label+': ended then back within the grace: it stays, and the bar is gone',await page.evaluate(()=>/[?&]p=/.test(location.search)&&!document.getElementById('endbar')));
        await set(true);await until(page,()=>!!document.getElementById('endbar'),null,3000);await page.click('#endbar [data-eb=stay]');await set(true);await sleep(7500);
        check(label+': Stay keeps the page on the ended session',await page.evaluate(()=>/[?&]p=/.test(location.search)&&!document.getElementById('endbar')));
        await set(false);await sleep(500);await set(true);await until(page,()=>!!document.getElementById('endbar'),null,3000);await page.click('#endbar [data-eb=go]');
        check(label+': Overview now goes at once',await until(page,()=>!/[?&]p=/.test(location.search),null,3000));
      }else{/* a page that never saw the session up (opened on an ended session): forget what this one saw, then end it */await page.evaluate(()=>{window.boardApp.EW.live=false});await set(true);await sleep(6500);
        check(label+': it stays put',await page.evaluate(()=>/[?&]p=/.test(location.search)))}
      check(label+': no page errors',errs.length===0,errs.join(' | '));
      await ctx.close();
    }
  }finally{await browser.close();srv.kill('SIGKILL')}
  console.log(fails?'FAIL: '+fails+' check(s)':'OK: all exit-home checks passed');process.exit(fails?1:0);
})().catch(e=>{console.log('  FAIL crashed: '+e.stack);process.exit(1)});
