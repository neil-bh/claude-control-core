#!/usr/bin/env node
// ONE pane title bar everywhere (0.111.x). Nell, 22 Nov 2026: "a design style should be kept throughout the app and these
// keep getting missed"; "the hamburger menu's title bar would be a good design style to follow throughout the entire app".
// The shared bar is `.pbar` (board_appbar.PBAR_CSS): a bare round icon button at the left (X on a popup, back arrow in a
// sub-page), the title (16px / 650), optional actions at the right, a 1 px divider under it, 56 px minimum height.
// Throwaway board (fake HOME, ?demo=1, terminals stubbed), real headless Chromium. For every pane type (Needs, End, Key,
// Notes, Rename, Keys, Usage, New project, Open a session, Pick from Files, Android sheet, Focus mode, Files sheet and
// viewer, Secrets help sheet, the Files and Secrets app pages) it opens the pane at 278, 311, 390, 436 and 1440 px, dark
// and light, and asserts: a `.pbar` (or the app header `.abar`) with a left icon button, a title and a 1 px divider; the
// title is 16px/650 (the app pages keep the 21 px app title: they are pages, not popups); the left button is at least 44 px
// on a coarse pointer; nothing overflows sideways. OUT=<dir> saves a screenshot of each pane at 436 and 1440.
// Needs remote-browser's playwright (RB=); prints SKIP and exits 0 without it.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP pane bar: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP pane bar: no cached Chromium');process.exit(0)}
const BOARD=process.env.BOARD||path.join(__dirname,'../server/bin/board');
const OUT=process.env.OUT||'';
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||6000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(100)}return false}
const ANDROID='Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Mobile Safari/537.36';

// Each pane: how to open it, the element that holds it, where its bar is, the title and the left button.
// bar: selector of the bar inside `sel`; btn: the left icon button; title: the title element (null = a title of its own kind, not checked for size)
const PANES=[
  {n:'Needs',sel:'#needsd',bar:'.pbar',open:()=>window.boardNeeds.open()},
  {n:'End',sel:'#endsheet',bar:'.pbar',open:()=>{const s=window.boardApp.state().sessions.find(x=>x.tmux);window.boardEnd.one(s.tmux.split(':')[0])}},
  {n:'Key to Claude Control',sel:'#legend',bar:'.pbar',open:()=>window.boardApp.legend()},
  {n:'Notes',sel:'#notesheet',bar:'.pbar',open:()=>{const s=window.boardApp.state().sessions.find(x=>x.tmux);window.boardNotes.edit(s.tmux.split(':')[0])}},
  {n:'Rename',sel:'#namesheet',bar:'.pbar',open:()=>{const s=window.boardApp.state().sessions.find(x=>x.tmux);window.boardNames.edit(s.tmux.split(':')[0])}},
  {n:'Keyboard shortcuts',sel:'#keys',bar:'.pbar',open:()=>window.boardKeys.open(),wide:true},
  {n:'Usage',sel:'#usage',bar:'.pbar',open:()=>window.boardUsage.open()},
  {n:'New project',sel:'.ctl-modal',bar:'.pbar',open:()=>document.getElementById('ctl-new').click()},
  {n:'Open a session',sel:'.ctl-modal',bar:'.pbar',open:()=>document.getElementById('ctl-adhoc').click()},
  {n:'Pick from Files',sel:'.ctl-pickf',bar:'.pbar',open:()=>window.boardPickFromFiles(()=>{})},
  {n:'Android app sheet',sel:'#cccc',bar:'.pbar',open:()=>window.boardCompanion.open(),android:true},
  {n:'Focus mode',sel:'#focus',bar:'.pbar',open:()=>window.boardFocus.open(),titleSel:'.fx-who b',noSize:true},
];
(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','board-panebar-'));
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const srv=cp.spawn(BOARD,['--serve','127.0.0.1:'+port],{env:Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',BOARD_COMPANION_DIR:path.join(home,'companion'),CLAUDE_ACTIVITY_DIR:path.join(home,'act'),BOARD_CONTROL_AUDIT:path.join(home,'audit.log'),TMUX_TMPDIR:path.join(home,'tmux')}),stdio:'ignore'});
  process.on('exit',()=>{try{srv.kill('SIGKILL')}catch(e){}});
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<60;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  const browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  // what one bar looks like, measured in the page
  const measure=(a)=>{const root=document.querySelector(a.sel);if(!root)return {missing:'pane'};
    const bar=root.querySelector(a.bar);if(!bar)return {missing:'bar'};
    const btn=bar.querySelector(a.btn),t=bar.querySelector(a.titleSel);
    if(!btn)return {missing:'button'};if(!t)return {missing:'title'};
    const cs=getComputedStyle(bar),ts=getComputedStyle(t),br=btn.getBoundingClientRect(),bb=bar.getBoundingClientRect(),first=[...bar.querySelectorAll('button,a')].find(e=>e.getClientRects().length);
    const pr=(root.querySelector('.dlg,.nt-dlg,.es-dlg,.nds,.lgb,.ctl-box,.ctl-pickf>div,.sheet,#focus,#shview')||root).getBoundingClientRect();
    return {border:cs.borderBottomWidth,borderStyle:cs.borderBottomStyle,fs:ts.fontSize,fw:ts.fontWeight,txt:(t.textContent||'').trim(),btnW:btn.offsetWidth,btnH:btn.offsetHeight,iw:innerWidth,
      left:first===btn,btnLeft:Math.round(br.left-bb.left),h:bar.offsetHeight,over:Math.max(0,Math.round(Math.max(bar.scrollWidth-bar.clientWidth,pr.right-innerWidth,-pr.left))),
      pageOver:document.documentElement.scrollWidth-innerWidth,btnRight:Math.round(br.right)<=Math.round(bb.right)}};
  const verdict=(tag,a,m,coarse,w)=>{
    if(m.missing){check(tag+'has a '+m.missing,false);return}
    // a phone is laid out zoomed (the pages set the viewport scale 1.4 under 500 px): sizes below are CSS px of that layout, scaled back to screen px
    const z=w/m.iw;m.zBtn=Math.round(m.btnW*z);m.zBar=Math.round(m.h*z);
    check(tag+'a bar with the left icon button first, a title, a 1 px divider',m.left&&m.border==='1px'&&m.borderStyle==='solid'&&m.txt.length>0,JSON.stringify(m));
    if(!a.noSize&&!a.page)check(tag+'the title is 16px / 650',m.fs==='16px'&&m.fw==='650',m.fs+' '+m.fw);
    if(a.page)check(tag+'the app page keeps its app title size (21px, 17px on a very narrow layout)',m.fs==='21px'||(m.iw<=340&&m.fs==='17px'),m.fs);
    check(tag+'the bar is at least 56 px high, the button '+(coarse?'at least 44 px':'at least 36 px'),m.h>=56&&m.zBtn>=(coarse?44:36)&&m.btnH*z>=(coarse?43:36),JSON.stringify(m));
    check(tag+'nothing overflows sideways',m.over<=1&&m.pageOver<=1&&m.btnRight,JSON.stringify(m))};
  try{
    for(const [w,h,coarse] of [[278,640,true],[311,700,true],[390,844,true],[436,915,true],[1440,900,false]]){
      for(const scheme of (w===436||w===1440||w===278)?['dark','light']:['dark']){
        for(const android of [false,true]){
          const ctx=await browser.newContext({viewport:{width:w,height:h},isMobile:coarse,hasTouch:coarse,deviceScaleFactor:coarse?2:1,colorScheme:scheme,userAgent:android?ANDROID:undefined,extraHTTPHeaders:{'Tailscale-User-Login':'owner@test'}});
          await ctx.route('**/term/**',r=>r.fulfill({status:200,contentType:'text/html',body:'<html><body></body></html>'}));
          await ctx.route(/\/events(\?|$)/,r=>r.abort());
          const page=await ctx.newPage();const errs=[];page.on('pageerror',e=>errs.push(e.message));
          await page.goto(base+'/?demo=1');
          await until(page,()=>!!(window.boardApp&&window.boardControl&&window.boardNotes&&window.boardEnd&&window.boardModal&&window.boardMenu&&window.boardUsage&&window.boardNames),null,12000);
          await sleep(600);
          for(const a of PANES){
            if(!!a.android!==android)continue;
            const tag=w+' '+scheme+' · '+a.n+': ';
            a.btn=a.btn||'.pb-i,[data-f=close]';a.titleSel=a.titleSel||'.pb-t h3,.pb-t b';
            await page.evaluate(o=>{(new Function('return '+o))()()},a.open.toString());
            const opened=await until(page,s=>{const e=document.querySelector(s);return !!e&&!e.hidden&&e.getClientRects().length>0},a.sel,6000);
            check(tag+'opens',opened);if(!opened){await page.keyboard.press('Escape');continue}
            await sleep(450);
            verdict(tag,a,await page.evaluate(measure,{sel:a.sel,bar:a.bar,btn:a.btn,titleSel:a.titleSel}),coarse,w);
            if(OUT&&(w===436||w===1440))await page.screenshot({path:path.join(OUT,'panebar-'+w+'-'+scheme+'-'+a.n.replace(/[^a-z]+/gi,'-').toLowerCase()+'.png')});
            await page.keyboard.press('Escape');await sleep(250);
            // Focus mode is not on the overlay manager: close it by its own X
            await page.evaluate(()=>{const f=document.getElementById('focus');if(f&&!f.hidden){const b=f.querySelector('[data-f=close]');if(b)b.click()}});await sleep(150);
            await page.evaluate(()=>{document.querySelectorAll('.ctl-modal,.ctl-pickf').forEach(e=>e.remove());if(window.boardModal)while(window.boardModal.count())window.boardModal.close(window.boardModal.top())});await sleep(150)}
          check(w+' '+scheme+(android?' android':'')+': no page errors',errs.length===0,errs.join(' | '));
          await ctx.close()}}
    }
    // the Files and Secrets app pages, their sheets and the viewer (their own pages, the app header)
    for(const [w,h,coarse] of [[278,640,true],[390,844,true],[436,915,true],[1440,900,false]]){
      for(const scheme of ['dark','light']){
        const ctx=await browser.newContext({viewport:{width:w,height:h},isMobile:coarse,hasTouch:coarse,deviceScaleFactor:coarse?2:1,colorScheme:scheme,extraHTTPHeaders:{'Tailscale-User-Login':'owner@test'}});
        const page=await ctx.newPage();const errs=[];page.on('pageerror',e=>errs.push(e.message));
        await page.goto(base+'/files/?demo=1',{waitUntil:'domcontentloaded'});
        await until(page,()=>!!window.boardFilesPage&&document.querySelectorAll('#flist [data-id]').length>0,null,12000);
        const nm=(s,t)=>w+' '+scheme+' · '+s+': ';
        verdict(nm('Files page'),{sel:'body',bar:'.abar',btn:'.ab-i',titleSel:'.ab-name',page:true},await page.evaluate(measure,{sel:'body',bar:'.abar',btn:'.ab-i',titleSel:'.ab-name'}),coarse,w);
        if(OUT&&(w===436||w===1440))await page.screenshot({path:path.join(OUT,'panebar-'+w+'-'+scheme+'-files-page.png')});
        // a titled sheet: Delete this file? (long-press menus are not panes)
        await page.evaluate(()=>{const it=window.boardFilesPage.items&&window.boardFilesPage.items()[0];});
        const sheet=await page.evaluate(()=>{const b=document.querySelector('#flist [data-id]');if(!b)return false;b.dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,clientX:40,clientY:40}));return true});
        // the "send files" sheet is the one with a title on every width: the + menu on a phone, the Upload sheet via the header
        const opened=await (async()=>{await page.evaluate(()=>{const b=document.querySelector('[data-f=add]');if(b)b.click()});return until(page,()=>!!document.querySelector('#fov .sheet'),null,3000)})();
        if(opened&&await page.evaluate(()=>!!document.querySelector('#fov .sheet .pbar'))){
          verdict(nm('Files sheet'),{sel:'#fov',bar:'.pbar',btn:'.pb-i',titleSel:'.pb-t h2'},await page.evaluate(measure,{sel:'#fov',bar:'.pbar',btn:'.pb-i',titleSel:'.pb-t h2'}),coarse,w);
          if(OUT&&(w===436||w===1440))await page.screenshot({path:path.join(OUT,'panebar-'+w+'-'+scheme+'-files-sheet.png')});
          await page.keyboard.press('Escape');await sleep(150);await page.evaluate(()=>{const o=document.getElementById('fov');if(o)o.remove()})}
        else{await page.evaluate(()=>{const o=document.getElementById('fov');if(o)o.remove()})}
        // the viewer
        await page.evaluate(()=>window.fileViewer.open([{id:'x1',name:'notes.txt',title:'notes.txt',url:'data:text/plain,hello',store:false,it:{inline:'hello'}}],0,{}));
        if(await until(page,()=>!!document.querySelector('#shview .pbar'),null,6000)){
          await sleep(300);
          verdict(nm('Viewer'),{sel:'#shview',bar:'.pbar',btn:'.pb-i',titleSel:'.pb-t b'},await page.evaluate(measure,{sel:'#shview',bar:'.pbar',btn:'.pb-i',titleSel:'.pb-t b'}),coarse,w);
          if(OUT&&(w===436||w===1440))await page.screenshot({path:path.join(OUT,'panebar-'+w+'-'+scheme+'-viewer.png')})}
        else check(nm('Viewer')+'opens with a pane bar',false);
        check(w+' '+scheme+' files: no page errors',errs.length===0,errs.join(' | '));
        await ctx.close();
        // Secrets
        const c2=await browser.newContext({viewport:{width:w,height:h},isMobile:coarse,hasTouch:coarse,deviceScaleFactor:coarse?2:1,colorScheme:scheme,extraHTTPHeaders:{'Tailscale-User-Login':'owner@test'}});
        const p2=await c2.newPage();const e2=[];p2.on('pageerror',e=>e2.push(e.message));
        await p2.goto(base+'/secrets/?demo=1',{waitUntil:'domcontentloaded'});
        await until(p2,()=>!!document.querySelector('.abar'),null,12000);await sleep(400);
        verdict(nm('Secrets page'),{sel:'body',page:true},await p2.evaluate(measure,{sel:'body',bar:'.abar',btn:'.ab-i',titleSel:'.ab-name'}),coarse,w);
        if(OUT&&(w===436||w===1440))await p2.screenshot({path:path.join(OUT,'panebar-'+w+'-'+scheme+'-secrets-page.png')});
        await p2.click('#helpbtn');
        if(await until(p2,()=>!!document.querySelector('#hov .pbar'),null,4000)){
          await sleep(300);
          verdict(nm('Secrets help sheet'),{sel:'#hov',bar:'.pbar',btn:'.pb-i',titleSel:'.pb-t h3'},await p2.evaluate(measure,{sel:'#hov',bar:'.pbar',btn:'.pb-i',titleSel:'.pb-t h3'}),coarse,w);
          if(OUT&&(w===436||w===1440))await p2.screenshot({path:path.join(OUT,'panebar-'+w+'-'+scheme+'-secrets-help.png')})}
        else check(nm('Secrets help sheet')+'opens with a pane bar',false);
        check(w+' '+scheme+' secrets: no page errors',e2.length===0,e2.join(' | '));
        await c2.close()}
    }
  }catch(e){check('the test ran to the end',false,String(e&&e.stack||e))}
  await browser.close();
  console.log(fails?'FAIL: pane bar ('+fails+' failed)':'OK: pane bar');
  process.exit(fails?1:0)})();
