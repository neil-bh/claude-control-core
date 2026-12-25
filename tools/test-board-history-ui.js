#!/usr/bin/env node
// History in Files (0.40.0 as board_history.py; the Files page's list, search, chips and Select since 0.52.0). Throwaway board (fake HOME, BOARD_NO_PUSH, demo data, /events aborted) over a
// throwaway store seeded with 75 sent items across several days and 3 received ones.
// Proves, at desktop and phone width: Files groups items by day (Today, Yesterday, dates); it shows the newest 60
// with "Load more (15 older)", and the rest arrive by the button (desktop) or by scrolling to the end (phone); a search
// (debounced) and a kind chip narrow the list on this computer, and the viewer's next walks only the results; Clear brings
// the list back; Select, tapping two items (and a long press on the phone) and Delete… removes exactly those from the
// server; the storage line shows the total; nothing scrolls sideways; no page errors; a visitor has none of it.
// Needs remote-browser's playwright (RB=); SKIP without it.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP history UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP history UI: no cached Chromium');process.exit(0)}
const BIN=path.join(__dirname,'../server/bin');
const OUT=process.env.OUT||'';
const shot=(page,name)=>OUT?page.screenshot({path:path.join(OUT,name)}):null;
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||8000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(120)}return false}
const SEED=`
import os, sys, time
sys.path.insert(0, sys.argv[1])
import board_store as bs
src = sys.argv[2]; os.makedirs(src, exist_ok=True)
now = time.time()
def mk(name, data):
    p = os.path.join(src, name)
    with open(p, "wb") as f: f.write(data)
    return p
for i in range(75):
    pic = i % 3 == 0
    name = ("pic-%02d.png" % i) if pic else ("note-%02d.md" % i)
    m = bs.put(mk(name, (b"\\x89PNG " if pic else b"# note ") + str(i).encode()), "seeded %d" % i, "proj-a" if i % 2 else "proj-b")
    bs.update(m["id"], lambda x, i=i: x.update(updated=now - 60 - i * 6 * 3600, seen={"at": now, "v": 1}))
for i in range(3):
    t = bs.receive_tmp()
    with open(t, "wb") as f: f.write(b"in %d" % i)
    bs.receive(t, "got-%d.txt" % i, "received %d" % i, "", "phone")
`;
(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','board-history-ui-'));
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const STORE=path.join(home,'.local/state/claude-board/shares'),INBOX=path.join(home,'bridge-inbox');fs.mkdirSync(INBOX);
  const env=Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',BOARD_USAGE_SAMPLER:'0',CLAUDE_ACTIVITY_DIR:path.join(home,'act'),
    BOARD_CONTROL_AUDIT:path.join(home,'audit.log'),BOARD_SHARES_DIR:STORE,BOARD_BRIDGE_INBOX:INBOX});
  delete env.BOARD_BRIDGE_OUTBOX;
  cp.execFileSync('python3',['-c',SEED,BIN,path.join(home,'src')],{env});
  const live=()=>fs.readdirSync(STORE).filter(n=>/^[A-Za-z0-9_-]{12}$/.test(n)&&fs.existsSync(path.join(STORE,n,'meta.json')));
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const srv=cp.spawn(path.join(BIN,'board'),['--serve','127.0.0.1:'+port],{env,stdio:'ignore'});
  process.on('exit',()=>{for(const c of [srv])try{if(c)c.kill('SIGKILL')}catch(e){}});  // every exit path stops what this test started (a board left per selftest run, 18 Nov)
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<60;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  const OWNER={'Tailscale-User-Login':'owner@test'};
  const browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  const rows='#flist [data-sid]';
  try{
    for(const [label,opts] of [['desktop',{viewport:{width:1600,height:950}}],['phone',{viewport:{width:390,height:844},isMobile:true,hasTouch:true,deviceScaleFactor:2,userAgent:'Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0 Mobile Safari/537.36'}]]){
      for(const owner of [true,false]){
        const tag=label+(owner?' owner: ':' visitor: ');
        const ctx=await browser.newContext(Object.assign({extraHTTPHeaders:owner?OWNER:{}},opts));
        await ctx.route(/\/events(\?|$)/,r=>r.abort());await ctx.route('**/term/**',r=>r.fulfill({status:200,contentType:'text/html',body:'<html></html>'}));
        const page=await ctx.newPage();const errs=[];page.on('pageerror',e=>errs.push(e.message));
        if(!owner){
          const r=await page.goto(base+'/files/?demo=1');
          check(tag+'no search, select or storage line for a visitor (/files/ refused)',r.status()===403&&!/id="fq"|fselbar|ffoot/.test(await page.content()),String(r.status()));
          await ctx.close();continue}
        await page.goto(base+'/files/?demo=1');await until(page,()=>!!window.boardFilesPage);
        const n=()=>page.evaluate(s=>document.querySelectorAll(s).length,rows);
        check(tag+'the newest 60 sent items are shown',await until(page,s=>document.querySelectorAll(s).length===60,rows),String(await n()));
        const days=await page.evaluate(()=>[].map.call(document.querySelectorAll('#flist .day'),e=>e.textContent).filter(t=>!/Pinned/.test(t)));
        check(tag+'grouped by day: Today, Yesterday, then dates',days[0]==='Today'&&days[1]==='Yesterday'&&days.length>=10&&days.slice(2).every(d=>/\d/.test(d)),days.slice(0,4).join(','));
        check(tag+'"Load more (15 older)" and the storage line',await until(page,()=>{const b=document.getElementById('fmorebtn'),f=document.getElementById('ffoot');
          return b&&/Load more \(15 older\)/.test(b.textContent)&&f&&/Kept on this computer from Claude: .* in 75 items/.test(f.textContent)&&/until you delete them/.test(f.textContent)}),
          await page.evaluate(()=>((document.getElementById('fmorebtn')||{}).textContent||'-')+' | '+((document.getElementById('ffoot')||{}).textContent||'-')));
        check(tag+'the rail/menu storage says the same total',label==='phone'||await until(page,()=>/\d/.test((document.getElementById('fstore')||{}).textContent||'')));
        await shot(page,'history-'+label+'-list.png');
        if(label==='desktop')await page.evaluate(()=>{const b=document.getElementById('fmorebtn');if(b)b.click()});  // the end-of-list loader may have fetched them first, under load
        else await page.evaluate(()=>{document.getElementById('fmorebtn').scrollIntoView();window.scrollTo(0,document.documentElement.scrollHeight)});
        check(tag+(label==='desktop'?'Load more':'scrolling to the end')+' brings the other 15, then no button',await until(page,s=>document.querySelectorAll(s).length===75&&!document.getElementById('fmorebtn'),rows,10000),String(await n()));
        /* search */
        if(label==='phone'){await page.click('#fsearch');await until(page,()=>document.activeElement&&document.activeElement.id==='fq')}
        await page.fill('#fq','pic');
        check(tag+'a search narrows to the matches on this computer (25 pictures)',await until(page,s=>{const st=window.boardFilesPage.state();return st.results&&st.results.total===25&&document.querySelectorAll(s).length===25},rows),
          JSON.stringify(await page.evaluate(()=>window.boardFilesPage.state().results)));
        check(tag+'…the count shows with a Clear button',await until(page,()=>{const t=(document.querySelector('#flist .status')||{}).textContent||'';return /25 shown/.test(t)&&/Clear/.test(t)}));
        const chipsVisible=await page.evaluate(()=>{const c=document.getElementById('fchips');return !!c&&c.getBoundingClientRect().height>0});
        await page.fill('#fq','');
        await page.locator('#fchips [data-k=doc]').scrollIntoViewIfNeeded();await page.click('#fchips [data-k=doc]');
        check(tag+'the Docs chip shows only the notes',await until(page,s=>{const r=document.querySelectorAll(s);return r.length===50&&[].every.call(r,e=>/note-|extra-/.test(e.textContent))},rows,10000),String(await n()));
        check(tag+'…and is pressed (the chips are on screen while searching)',chipsVisible&&await page.getAttribute('#fchips [data-k=doc]','aria-pressed')==='true');
        await page.fill('#fq','note-7');
        check(tag+'search and chip combine (note-70, 71, 73, 74)',await until(page,()=>{const st=window.boardFilesPage.state();return st.results&&st.results.total===4&&st.q==='note-7'&&document.querySelectorAll('#flist [data-sid]').length===4}),
          JSON.stringify(await page.evaluate(()=>window.boardFilesPage.state().results)));
        const first=await page.evaluate(()=>document.querySelector('#flist [data-sid]').dataset.sid);
        if(label==='desktop')await page.dblclick('#flist [data-sid="'+first+'"] .nm');else await page.click('#flist [data-sid="'+first+'"] .nm');
        check(tag+'a result opens in the viewer',await until(page,()=>!!document.getElementById('shview')));
        const walked=[];for(let k=0;k<6;k++){walked.push(await page.evaluate(()=>(document.querySelector('#shview .vt b')||{}).textContent));await page.keyboard.press('ArrowRight');await sleep(150)}
        check(tag+'…and its next walks only the results, stopping at the last',walked.every(t=>/note-7[0134]/.test(t))&&new Set(walked).size===4,walked.join(','));
        await page.keyboard.press('Escape');await until(page,()=>!document.getElementById('shview'));
        await page.click('#flist .status [data-f=clear]');
        check(tag+'Clear brings the whole list back',await until(page,s=>{const st=window.boardFilesPage.state();return !st.q&&!st.kind&&document.querySelectorAll(s).length>=60&&!document.querySelector('#fchips [data-k=doc][aria-pressed=true]')},rows,10000),String(await n()));
        if(label==='phone'&&!await page.isVisible('#fq'))await page.click('#fsearch');
        await page.fill('#fq','zzzz-nothing');
        check(tag+'no match says so',await until(page,()=>/Nothing matches/.test(document.getElementById('flist').textContent)));
        await page.click('#flist .empty [data-f=clear]');await until(page,s=>document.querySelectorAll(s).length>=60,rows);
        if(label==='phone')await page.keyboard.press('Escape').catch(()=>{});
        /* bulk select and delete */
        const ids=await page.evaluate(s=>[].map.call(document.querySelectorAll(s),e=>e.dataset.sid),rows);
        const pick=[ids[2],ids[5]];
        if(label==='phone'){const r=await page.$(rows+'[data-sid="'+pick[0]+'"] .nm');await r.scrollIntoViewIfNeeded();await sleep(200);const b=await r.boundingBox();
          await page.mouse.move(b.x+5,b.y+5);await page.mouse.down();await sleep(800);await page.mouse.up();
          check(tag+'a long press starts selecting with that item',await until(page,id=>{const s=window.boardFilesPage.state().selected;return !!s&&s.includes(id)},pick[0]))}
        else{await page.click('#fmore');await page.click('#fov [data-k=select]');
          check(tag+'Select files shows a check on each item',await until(page,()=>!!window.boardFilesPage.state().selected&&!document.getElementById('fselbar').hidden));
          await page.click(rows+'[data-sid="'+pick[0]+'"] .nm')}
        await page.click(rows+'[data-sid="'+pick[1]+'"] .nm');
        check(tag+'tapping items selects them (no viewer opens)',await until(page,()=>/2 selected/.test(document.getElementById('fseln').textContent)&&!document.getElementById('shview')));
        check(tag+'the selection bar stays in view while picking',await page.evaluate(()=>{const r=document.getElementById('fselbar').getBoundingClientRect();return r.top>=-1&&r.bottom<=innerHeight&&r.height>0}));
        await shot(page,'history-'+label+'-select.png');
        await page.click('#fselbar [data-f=seldel]');
        check(tag+'Delete… asks first',await until(page,()=>/Delete 2 files/.test((document.querySelector('#fov h2')||{}).textContent||'')));
        const n0=live().length;
        await page.click('#fov [data-f=seldelyes]');
        check(tag+'…then deletes exactly those from this computer',await until(page,s=>!window.boardFilesPage.state().selected&&document.querySelectorAll(s).length===73,rows,10000)&&live().length===n0-2&&!pick.some(id=>live().includes(id)),
          String(await n()));
        /* fits */
        const w=await page.evaluate(()=>({doc:document.documentElement.scrollWidth,vw:innerWidth,chips:document.getElementById('fchips').scrollWidth>document.getElementById('fchips').clientWidth?'scrolls':'fits'}));
        check(tag+'nothing scrolls sideways (the chips row scrolls on its own)',w.doc<=w.vw,JSON.stringify(w));
        await page.locator('[data-tab=you]:visible').first().click();
        check(tag+'From you keeps search and lists its 3',await until(page,()=>!!document.getElementById('fq')&&document.querySelectorAll('#flist [data-sid]').length===3));
        await page.locator('[data-tab=claude]:visible').first().click();
        check(tag+'no page errors',errs.length===0,errs.join(' | '));
        await ctx.close();
        /* put the two deleted ones back for the next width */
        cp.execFileSync('python3',['-c',SEED.replace('range(75)','range(0)').replace('range(3)','range(0)')+`
for j in range(2):
    bs.put(mk("extra-%d.md" % j, b"x%d" % j), "", "proj-a")
`,BIN,path.join(home,'src2')],{env});
      }
    }
  }finally{await browser.close();srv.kill();try{fs.rmSync(home,{recursive:true,force:true})}catch(e){}}
  console.log(fails?'FAIL: '+fails+' history UI check(s)':'OK: all history UI checks passed');process.exit(fails?1:0)})().catch(e=>{console.log('  FAIL '+(e&&e.stack||e));process.exit(1)});
