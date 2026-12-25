#!/usr/bin/env node
// Browser test for a shared .md in Files (/files/, 0.52.0), desktop and phone, light and dark: a throwaway board (fake
// HOME, spare port, no real project, session or tmux). Proves: the viewer opens the formatted page (headings,
// tables, code rendered; nothing ran inside it); the page never scrolls sideways on a phone; the raw / formatted
// chip swaps the frame and "open in new tab" with it; no page errors or CSP complaints on Files or the board.
// Needs remote-browser's playwright (RB=); prints SKIP and exits 0 without it. Screenshots go to OUT= when set.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP markdown UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP markdown UI: no cached Chromium');process.exit(0)}
const BOARD=process.env.BOARD||path.join(__dirname,'../server/bin/board');
const OUT=process.env.OUT||'';
const shot=(page,name)=>OUT?page.screenshot({path:path.join(OUT,name)}):null;
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||8000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(120)}return false}
const SAMPLE=`---
title: Board load-time review
author: legacy-bridge session
date: 2026-11-17
status: draft
---
# Board load-time review

The board took **2.4 s** to first paint on the phone last week. This note says where the time went and what
changed. Raw numbers are in \`perf/2026-11-17.tsv\`; the method is in [the plan](#method).

## Summary
- First paint is down to **0.9 s** on the phone (from 2.4 s).
- The live stream now sends changes, not whole snapshots:
  - 38 KB → 1.2 KB per update on a busy evening
  - no change to what the page shows
- [x] Fonts subset and cached for a day
- [x] Snapshot gzip above 2 KB
- [ ] Lazy-load the 24 h charts

## Numbers

| Step | Before | After | Change |
|:-----|-------:|------:|-------:|
| HTML + inline CSS | 610 ms | 240 ms | −61% |
| First snapshot (\`/api/state\`) | 1,180 ms | 410 ms | −65% |
| Fonts (\`board-sans.woff2\`, \`board-mono.woff2\`) | 520 ms | 180 ms | −65% |
| Robots animating | 60 layouts/s | 4 layouts/s | −93% |

## Method

Measured on the Pixel over Tailscale, five cold loads each, median shown:

\`\`\`bash
for i in 1 2 3 4 5; do
  rbv render "https://board.example.ts.net/?p=demo" /tmp/shot-$i.png --w 412 --h 915 --dsf 2.625 --timing >> perf/2026-11-17.tsv
done
python3 tools/median.py perf/2026-11-17.tsv --by step --format markdown --round 10 --include-header-row
\`\`\`

> Cold loads only: a warm service worker makes everything look instant and hides the regressions.

<details><summary>Raw output of the last run</summary>

step=html ms=241 step=state ms=405 step=fonts ms=176

</details>

---

Next: the charts. Inline HTML a session might write stays inert: <script>document.title='ran'</script><img src=x onerror="document.title='ran'">
[a link that must not run](javascript:document.title='ran') · <a href="https://example.com/">an outside link</a>
`;
(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','board-md-ui-'));
  const proj=path.join(home,'projects/zz-md'),tdir=path.join(home,'.claude/projects/zz-md');
  [proj,tdir,path.join(home,'.claude/sessions')].forEach(d=>fs.mkdirSync(d,{recursive:true}));
  fs.writeFileSync(path.join(proj,'load-time review.md'),SAMPLE);
  const ts=new Date().toISOString();
  fs.writeFileSync(path.join(tdir,'33333333-md.jsonl'),[
    {cwd:proj,timestamp:ts,message:{content:[{type:'tool_use',id:'t1',name:'Bash',input:{command:`tell-owner "${proj}/load-time review.md" "Board load-time review"`}}]}},
    {cwd:proj,message:{content:[{type:'tool_result',tool_use_id:'t1',content:'DELIVERED: load-time review.md'}]}}].map(r=>JSON.stringify(r)).join('\n')+'\n');
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const srv=cp.spawn(BOARD,['--serve','127.0.0.1:'+port],{env:Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',CLAUDE_ACTIVITY_DIR:path.join(home,'act'),BOARD_CONTROL_AUDIT:path.join(home,'audit.log')}),stdio:'ignore'});
  process.on('exit',()=>{for(const c of [srv])try{if(c)c.kill('SIGKILL')}catch(e){}});  // every exit path stops what this test started (a board left per selftest run, 18 Nov)
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<60;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  // the share list is gathered in the background: wait until the board knows the file
  for(let i=0;i<60;i++){try{const st=await (await fetch(base+'/api/state')).json();if((st.shares.items||[]).some(x=>x.available))break}catch(e){}await sleep(300)}
  const browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  async function run(label,opts,scheme){
    const ctx=await browser.newContext(Object.assign({extraHTTPHeaders:{'Tailscale-User-Login':'owner@test'},colorScheme:scheme},opts));
    await ctx.route('**/term/**',r=>r.fulfill({status:200,contentType:'text/html',body:'<html><body></body></html>'}));
    const page=await ctx.newPage();const errs=[];page.on('pageerror',e=>errs.push(e.message+' @ '+String(e.stack||'').split('\n').slice(1,3).join(' | ').trim()));
    page.on('console',m=>{if(m.type()==='error'&&/Content Security Policy|Refused to/.test(m.text()))errs.push(m.text())});
    await page.goto(base+'/files/');
    const L=label+' '+scheme+': ';
    const ROW='#flist [data-id]:has-text("load-time review")';
    const openIt=async()=>{if(label==='desktop')await page.dblclick(ROW+' .nm');else await page.click(ROW+' .nm')};
    check(L+'the shared .md is listed',await until(page,()=>[].some.call(document.querySelectorAll('#flist [data-id]'),r=>/load-time review/.test(r.textContent)),null,20000));
    await openIt();
    check(L+'viewer frames the formatted page',await until(page,()=>{const f=document.querySelector('#shview iframe');return f&&/\?view=frame/.test(f.src)}));
    let fr;for(let i=0;i<50&&!fr;i++){fr=page.frames().find(f=>/view=frame/.test(f.url()));if(!fr)await sleep(100)}
    let ok=false;for(let i=0;i<40&&!ok;i++){try{ok=await fr.locator('h1').first().textContent({timeout:500})==='Board load-time review'}catch(e){}if(!ok)await sleep(150)}
    check(L+'headings rendered inside the frame',ok);
    check(L+'table and code rendered',await fr.locator('table td').count()>=12&&await fr.locator('pre code.language-bash').count()===1);
    check(L+'front-matter shown as a key/value box',(await fr.locator('dl.fm dt').allTextContents()).join(',')==='title,author,date,status');
    check(L+'inline HTML in the file did not run, the javascript: link has no href',
      await page.title()!=='ran'&&await fr.locator('a.nolink').count()===1&&await fr.locator('a.nolink').getAttribute('href')===null&&await fr.locator('script').count()===0);
    // no sideways scroll for the page itself; wide tables and code scroll inside their own boxes
    const box=await page.$eval('#shview iframe',f=>{const r=f.getBoundingClientRect();return {w:r.width,h:r.height}});
    const mainBox=await fr.locator('main').boundingBox(),tbl=await fr.locator('.tbl').boundingBox(),pre=await fr.locator('pre').boundingBox();
    check(L+'nothing wider than the frame (tables and code scroll in their own box)',
      mainBox.width<=box.w+0.5&&tbl.x+tbl.width<=box.w+0.5&&pre.x+pre.width<=box.w+0.5,JSON.stringify({box,mainBox,tbl,pre}));
    await sleep(300);await shot(page,'md-'+label+'-'+scheme+'-1-formatted.png');
    await fr.locator('#method').scrollIntoViewIfNeeded();await sleep(200);await shot(page,'md-'+label+'-'+scheme+'-2-method.png');
    // raw / formatted toggle
    const newTab=async()=>{await page.evaluate(()=>{window.__nt=null;window.open=u=>{window.__nt=u;return null}});
      await page.click('#shview [data-vw=more]');await page.click('#shview .vmenu [data-vw=tab]');return page.evaluate(()=>window.__nt||'')};
    check(L+'"open in new tab" opens the formatted page',/\?view=1/.test(await newTab()));
    check(L+'#links in the frame open a new tab (a jump inside it would eat a Back)',await fr.locator('a[href="#method"]').getAttribute('target')==='_blank');
    const h0=await page.evaluate(()=>history.length);
    await page.click('#shview .vmode');
    check(L+'raw chip shows the file as written; "new tab" is then the file itself',await until(page,()=>{const f=document.querySelector('#shview iframe'),b=document.querySelector('#shview .vmode');
      return f&&/\?view=src/.test(f.src)&&b.textContent==='Show formatted'&&b.getAttribute('aria-pressed')==='true'})&&/(^|\/)api\/share\/[0-9a-f]+$/.test(await newTab()));
    await sleep(500);
    let rf;for(let i=0;i<50&&!rf;i++){rf=page.frames().find(f=>/view=src/.test(f.url()));if(!rf)await sleep(100)}
    let rawText='';try{rawText=await rf.locator('body').textContent({timeout:3000})}catch(e){}
    check(L+'raw frame holds the Markdown source, front-matter and inline HTML as text',rawText.startsWith('---\ntitle: Board load-time review')&&rawText.includes("<script>document.title='ran'</script>")&&await page.title()!=='ran',rawText.slice(0,60));
    await sleep(300);await shot(page,'md-'+label+'-'+scheme+'-3-raw.png');
    await page.click('#shview .vmode');
    check(L+'and back to formatted',await until(page,()=>/view=frame/.test(document.querySelector('#shview iframe').src)&&document.querySelector('#shview .vmode').textContent==='Show as written'));
    await sleep(400);
    check(L+'toggling adds no history step (Back still closes the viewer)',await page.evaluate(()=>history.length)===h0,(await page.evaluate(()=>history.length))+' vs '+h0);
    await page.goBack().catch(()=>{});
    check(L+'Back closes the viewer, the list stays',await until(page,s=>{const v=document.getElementById('shview');return (!v||v.hidden||getComputedStyle(v).display==='none')&&!!document.querySelector('#flist [data-id]')&&/\/files\//.test(location.pathname)}));
    await openIt();await until(page,()=>{const v=document.getElementById('shview');return !!v&&!v.hidden&&!!v.querySelector('.vx')});
    await page.click('#shview .vx');
    check(L+'close returns to the list',await until(page,()=>{const v=document.getElementById('shview');return (!v||v.hidden||getComputedStyle(v).display==='none')&&!!document.querySelector('#flist [data-id]')}));
    check(L+'no page errors or CSP complaints on Files',errs.length===0,errs.join(' | '));
    // the board's terminal Conversation view still opens pictures through openViewer(id,name,url): no toggle, no ?view
    await page.goto(base+'/');await until(page,()=>typeof window.openViewer==='function');
    await page.evaluate(()=>openViewer('','picture.png','/api/control/img/x'));
    check(L+'a picture through openViewer(…,url) is unchanged (no toggle, no ?view=1)',
      await until(page,()=>{const v=document.getElementById('shview');const i=v&&v.querySelector('.pic img');return v&&!v.querySelector('.vmode')&&!!i&&/\/api\/control\/img\/x$/.test(i.getAttribute('src'))}));
    await page.keyboard.press('Escape');
    check(L+'no page errors or CSP complaints',errs.length===0,errs.join(' | '));
    await ctx.close();
  }
  try{
    for(const scheme of ['light','dark']){
      await run('desktop',{viewport:{width:1366,height:900}},scheme);
      await run('phone',{viewport:{width:412,height:915},deviceScaleFactor:2,isMobile:true,hasTouch:true},scheme);
    }
  }catch(e){check('ran to the end',false,e.stack)}
  finally{await browser.close();srv.kill();fs.rmSync(home,{recursive:true,force:true})}
  process.exit(fails?1:0);
})();
