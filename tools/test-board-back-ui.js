#!/usr/bin/env node
// Back (the phone's swipe / the browser's Back button) on the board page. Throwaway board (fake HOME, BOARD_NO_PUSH, demo data, /events aborted).
// Proves, at the real phone width (436x897) and at 1440: Back closes the newest thing on top and nothing else: the menu's sub-page, then the
// menu; a modal sheet closed by its own button leaves no extra history entry behind (the next Back leaves the page, it does not "do nothing");
// opening and closing things never grows or shrinks the page's own history depth; Files -> Back lands on the Overview; inside the Android
// app the menu has a "Close app" row (and a browser has none) that calls the app's exit.
// Needs remote-browser's playwright (RB=); SKIP without it.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP back UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP back UI: no cached Chromium');process.exit(0)}
const BIN=path.join(__dirname,'../server/bin');
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||6000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(100)}return false}
const AND='Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0 Mobile Safari/537.36 ClaudeControlAndroid/1.11.0';
(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','board-back-ui-'));
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const env=Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',BOARD_USAGE_SAMPLER:'0',CLAUDE_ACTIVITY_DIR:path.join(home,'act'),
    BOARD_CONTROL_AUDIT:path.join(home,'audit.log'),BOARD_SHARES_DIR:path.join(home,'shares'),BOARD_BRIDGE_INBOX:path.join(home,'inbox')});
  delete env.BOARD_BRIDGE_OUTBOX;
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const srv=cp.spawn(path.join(BIN,'board'),['--serve','127.0.0.1:'+port],{env,stdio:'ignore'});
  process.on('exit',()=>{try{srv.kill('SIGKILL')}catch(e){}});
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<60;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  const browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  const idx=p=>p.evaluate(()=>navigation.currentEntry.index);
  const back=async p=>{const i=await idx(p);await p.evaluate(()=>history.back());await until(p,i=>navigation.currentEntry.index!==i,i,1500);await sleep(250)};
  const menuOpen=p=>p.evaluate(()=>window.boardMenu.isOpen());
  const sub=p=>p.evaluate(()=>window.boardMenu.page());
  const closeRow=()=>[].find.call(document.querySelectorAll('#menud *'),e=>e.children.length===0&&/^Close app$/.test(e.textContent.trim()));
  try{
    for(const [label,opts,ua] of [['phone 436',{viewport:{width:436,height:897},isMobile:true,hasTouch:true,deviceScaleFactor:2},false],['desktop 1440',{viewport:{width:1440,height:900}},false],['Android app 436',{viewport:{width:436,height:897},isMobile:true,hasTouch:true,deviceScaleFactor:2,userAgent:AND},true]]){
      const tag=label+': ';
      const ctx=await browser.newContext(Object.assign({extraHTTPHeaders:{'Tailscale-User-Login':'owner@test'}},opts));
      await ctx.route(/\/events(\?|$)/,r=>r.abort());await ctx.route('**/term/**',r=>r.fulfill({status:200,contentType:'text/html',body:'<html></html>'}));
      const page=await ctx.newPage();const errs=[];page.on('pageerror',e=>errs.push(e.message));
      if(ua)await page.addInitScript(()=>{window.__exits=0;window.ClaudeControlAndroid={version:()=>'1.11.0',platform:()=>'android',capabilities:()=>'{"closeApp":1}',closeApp(){window.__exits++}}});
      await page.goto(base+'/?demo=1');await until(page,()=>!!window.boardMenu&&!!window.boardModal);await sleep(1200);
      const i0=await idx(page);
      await page.click('#menubtn');
      check(tag+'the menu opens',await until(page,()=>window.boardMenu.isOpen()));
      const i1=await idx(page);
      check(tag+'opening the menu adds exactly one history entry',i1===i0+1,i0+' -> '+i1);
      await page.evaluate(()=>window.boardMenu.open('about'));await sleep(500);
      check(tag+'About is open inside the menu',(await sub(page))==='about',String(await sub(page)));
      const i2=await idx(page);
      await back(page);
      check(tag+'Back 1 returns from About to the menu list (menu still open)',(await menuOpen(page))&&(await sub(page))===null,(await menuOpen(page))+'/'+(await sub(page)));
      check(tag+'...and the history depth is unchanged by that step',(await idx(page))===i2,i2+' -> '+(await idx(page)));
      await back(page);
      check(tag+'Back 2 closes the menu',await until(page,()=>!window.boardMenu.isOpen()));
      check(tag+'...and the history is back where it started',(await idx(page))===i0,i0+' vs '+(await idx(page)));
      check(tag+'...with nothing left on the page Back stack',(await page.evaluate(()=>window.boardBack.pending()))===0);
      await page.click('#menubtn');await until(page,()=>window.boardMenu.isOpen());
      await page.evaluate(()=>window.boardMenu.close());await sleep(900);
      check(tag+'closing the menu with its own button takes its entry off again',(await idx(page))===i0,i0+' vs '+(await idx(page)));
      for(const name of ['boardKeys','boardPalette']){
        if(!await page.evaluate(n=>!!window[n],name))continue;
        await page.evaluate(n=>window[n].open(),name);await sleep(500);
        const ib=await idx(page);
        check(tag+name+' adds one history entry',ib===i0+1,i0+' -> '+ib);
        await page.keyboard.press('Escape');await sleep(900);
        check(tag+name+' closed by Escape leaves no extra entry',(await idx(page))===i0,i0+' vs '+(await idx(page)));
      }
      await page.click('#menubtn');await until(page,()=>window.boardMenu.isOpen());
      await page.evaluate(()=>window.boardMenu.open('about'));await sleep(400);
      await page.evaluate(()=>{const b=document.querySelector('.mnsp .mnbk');if(b)b.click()});await sleep(500);
      check(tag+"the menu page's own arrow goes back to the list",(await menuOpen(page))&&(await sub(page))===null);
      await back(page);
      check(tag+'...then ONE Back closes the menu (the arrow left no stray entry)',(await until(page,()=>!window.boardMenu.isOpen()))&&(await idx(page))===i0,i0+' vs '+(await idx(page)));
      await page.click('#menubtn');await until(page,()=>window.boardMenu.isOpen());
      const row=await page.evaluate(r=>!!(new Function('return ('+r+')()'))(),closeRow.toString());
      if(ua){
        check(tag+'the menu has a Close app row inside the app',row);
        if(row){await page.evaluate(r=>{const e=(new Function('return ('+r+')()'))();(e.closest('button,[role=button],a,[data-mi]')||e).click()},closeRow.toString());
          check(tag+"...and tapping it calls the app's closeApp",await until(page,()=>window.__exits===1))}
      }else check(tag+'a browser has no Close app row',!row);
      await page.evaluate(()=>window.boardMenu.close());await sleep(600);
      await page.goto(base+'/files/?demo=1');await until(page,()=>!!window.boardFilesPage);
      await page.evaluate(()=>history.back());
      check(tag+'Back from Files lands on the Overview',await until(page,()=>location.pathname==='/'&&!!window.boardMenu,null,8000),page.url());
      check(tag+'no page errors',errs.length===0,errs.join(' | '));
      await ctx.close();
    }
  }catch(e){console.log('  FAIL crashed: '+(e&&e.stack||e));fails++}
  await browser.close();try{srv.kill('SIGKILL')}catch(e){}
  console.log(fails?'FAIL: '+fails+' back UI check(s)':'OK: all back UI checks passed');process.exit(fails?1:0);
})();
