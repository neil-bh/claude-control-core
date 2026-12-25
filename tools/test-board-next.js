#!/usr/bin/env node
// Browser test for Claude Control 0.28.0's new layer, on a throwaway board (fake HOME, demo data, no real
// session or tmux; the terminal frame and the prompt route are stubbed). Proves, at desktop, car and phone
// sizes: no page errors; the command palette (Ctrl+K, filter, Enter, Esc); the ? sheet; focus mode with and
// without the owner; the "needs you" bar and its one tap; stacked toasts; a prompt shown as sent at once and
// put back when this computer refuses it; the phone's bottom bar and feed line; the live stream's deltas keeping the
// page equal to /api/state; the robots animating without forcing layout; the overview fitting the new sizes;
// one project's page leading with its Now stage at every size, and its card and facts reading at a glance.
// Needs remote-browser's playwright (RB=); prints SKIP and exits 0 without it. Screenshots go to OUT= when set.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP board UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP board UI: no cached Chromium');process.exit(0)}
const BOARD=process.env.BOARD||path.join(__dirname,'../server/bin/board');
const OUT=process.env.OUT||'';
const shot=(page,name)=>OUT?page.screenshot({path:path.join(OUT,name)}):null;
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
// under the board's CSP page.waitForFunction cannot run (no unsafe-eval): poll with evaluate
async function until(page,fn,arg,ms){const end=Date.now()+(ms||6000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(120)}return false}
(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','board-next-'));
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const srv=cp.spawn(BOARD,['--serve','127.0.0.1:'+port],{env:Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',CLAUDE_ACTIVITY_DIR:path.join(home,'act'),BOARD_CONTROL_AUDIT:path.join(home,'audit.log')}),stdio:'ignore'});
  process.on('exit',()=>{for(const c of [srv])try{if(c)c.kill('SIGKILL')}catch(e){}});  // every exit path stops what this test started (a board left per selftest run, 18 Nov)
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<60;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  const browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  const OWNER={'Tailscale-User-Login':'owner@test'};
  async function open(opts,owner,q){
    const ctx=await browser.newContext(Object.assign({extraHTTPHeaders:owner?OWNER:{}},opts));
    await ctx.route('**/term/**',r=>r.fulfill({status:200,contentType:'text/html',body:'<html><body style="background:#111"></body></html>'}));
    const page=await ctx.newPage();const errs=[];page.on('pageerror',e=>errs.push(e.message));
    page.on('console',m=>{if(m.type()==='error'&&/Content Security Policy|Refused to/.test(m.text()))errs.push(m.text())});
    await page.goto(base+'/?demo=1'+(q||''));await until(page,()=>!!window.boardApp&&!!window.boardPalette);
    if(owner)await until(page,()=>!!window.boardControl);
    return {ctx,page,errs}}
  // End session (0.29.0): this computer's answers are stubbed; the state of each session comes from its place in the list
  let END_NAMES=null;
  const END_KINDS=[['idle',3],['working'],['needs-input'],['typed'],['idle',0]];
  const endState=(i,t)=>{const k=END_KINDS[i%END_KINDS.length];return k[0]==='idle'?{idle:true,state:'idle',reason:'idle at its input box',dirty:k[1],worktrees:k[1]?[{path:'.claude/worktrees/h',dirty:1}]:[],path:'~/projects/'+t,git:true}:
    {idle:false,state:k[0],reason:k[0]==='working'?'it is working':k[0]==='needs-input'?'its input box is not on screen (a dialog, a menu or a question is showing)':'it has unsent text in its input box',dirty:0,worktrees:[],path:'',git:true}};
  async function stubEnd(ctx,refuse){const calls=[];
    await ctx.route('**/api/control/end-check',r=>{const b=JSON.parse(r.request().postData()),S={};b.sessions.forEach((t,i)=>{const k=END_NAMES?END_NAMES.indexOf(t):-1;S[t]=endState(k<0?i:k,t)});r.fulfill({status:200,contentType:'application/json',body:JSON.stringify({ok:true,sessions:S})})});
    await ctx.route('**/api/control/end',async r=>{const b=JSON.parse(r.request().postData());calls.push(b.session);await sleep(250);
      r.fulfill(refuse&&refuse.has(b.session)?{status:409,contentType:'application/json',body:'{"ok":false,"error":"not ended: it is working"}'}:{status:200,contentType:'application/json',body:JSON.stringify({ok:true,ended:true,session:b.session})})});
    return calls}
  // a session that waits on you, whatever the demo's clock says: the page's own data, one field changed
  const makeNeed=(asks)=>{const S=JSON.parse(JSON.stringify(window.boardApp.state()));const s=S.sessions[1];S.sessions.forEach(x=>{if(x.state==='needs-input'){x.state='idle';x.wait_what=''}});
    s.state='needs-input';s.wait_what=asks?'asked: Shall I publish it now?':'Claude needs your permission to use Bash';s.since=S.now-65;S.kpi.needs=1;window.__need=s.id;window.boardApp.take(S);return s.project};
  try{
    // ---------- desktop, owner ----------
    let {ctx,page,errs}=await open({viewport:{width:1504,height:900}},true,'&static=1');
    check('desktop: the overview still fits one screen',await page.evaluate(()=>document.documentElement.dataset.fit==='ok'&&document.documentElement.scrollWidth<=innerWidth));
    check('robots: moving parts are layers of their own',await page.evaluate(()=>document.querySelectorAll('.bot.working svg.bl').length>0&&!document.querySelector('.bot svg svg, .bot path.arml')));
    // measured, not assumed: with every animation running, the page is not laid out again frame after frame
    const cdp=await ctx.newCDPSession(page);await cdp.send('Performance.enable');
    const lc=async()=>(await cdp.send('Performance.getMetrics')).metrics.find(m=>m.name==='LayoutCount').value;
    const l0=await lc();await sleep(3000);const lps=((await lc())-l0)/3;
    check('animations do not force a layout every frame (under 12 a second; it was 60)',lps<12,lps.toFixed(1)+' layouts/s');
    await page.keyboard.press('Control+k');
    check('palette: Ctrl+K opens it with every session listed',await until(page,()=>!document.getElementById('pal').hidden&&document.querySelectorAll('#pal .pi .pa').length===window.boardApp.state().sessions.length));
    await shot(page,'next-1-palette.png');
    await page.keyboard.type('bridge');
    check('palette: typing filters to the match',await until(page,()=>{const r=document.querySelector('#pal .pi.on b');return r&&/legacy-bridge/.test(r.textContent)}));
    await page.keyboard.press('Escape');
    check('palette: Esc closes it',await until(page,()=>document.getElementById('pal').hidden));
    await page.keyboard.press('Control+k');await page.keyboard.type('shortcuts');await page.keyboard.press('Enter');
    check('palette: Enter runs a command (the shortcuts sheet opens)',await until(page,()=>!document.getElementById('keys').hidden&&document.getElementById('pal').hidden));
    await page.keyboard.press('Escape');
    await page.keyboard.press('?');check('?: opens the shortcuts sheet',await until(page,()=>!document.getElementById('keys').hidden));
    await page.keyboard.press('?');check('?: closes it again',await until(page,()=>document.getElementById('keys').hidden));
    await page.keyboard.press('j');await page.keyboard.press('j');
    check('j/k: a session row is selected and survives a redraw',await page.evaluate(()=>{window.boardApp.render();const k=document.querySelectorAll('#listb .kb');return k.length===1&&k[0]===document.querySelectorAll('#listb .srow')[1]}));
    await page.keyboard.press('Escape');
    // toasts
    await page.evaluate(()=>{window.boardToast('one');window.boardToast('two',{kind:'ok'});window.boardToast('three',{kind:'err',action:{label:'Undo',fn:()=>{window.__undone=1}}})});
    check('toasts: three at once stack, none replaces another',await page.evaluate(()=>{const t=[...document.querySelectorAll('#toasts .toast')];return t.length===3&&t[0].getBoundingClientRect().bottom<=t[1].getBoundingClientRect().top+1}));
    await page.click('#toasts .toast button');check('toasts: an action button acts and dismisses its toast',await until(page,()=>window.__undone===1&&document.querySelectorAll('#toasts .toast').length===2));
    // needs you
    const proj=await page.evaluate(makeNeed,false);
    check('needs you: the bar names the session and what it waits on',await until(page,p=>{const b=document.getElementById('needbar');return !b.hidden&&b.textContent.includes(p.replace(/^.*--/,''))&&/permission/.test(b.textContent)},proj));
    check('needs you: the tab title carries the count',await page.evaluate(()=>/^\(1\) /.test(document.title)));
    check('needs you: the overview still fits with the bar showing',await until(page,()=>document.documentElement.dataset.fit==='ok'));
    await shot(page,'next-2-needbar.png');
    await page.click('#needbar [data-nb=term]');
    check('needs you: one tap opens that session’s terminal',await until(page,()=>!!document.querySelector('.ctl-term')));
    const th=await page.evaluate(()=>document.documentElement.dataset.theme||'auto');await page.evaluate(()=>{if(document.activeElement)document.activeElement.blur()});await page.keyboard.press('d');await sleep(350);
    check('with a terminal open on the page, single-letter shortcuts are off',await page.evaluate(t=>(document.documentElement.dataset.theme||'auto')===t,th));
    await page.evaluate(()=>window.boardTerm.dock().concat([...document.querySelectorAll('.ctl-term')].map(p=>p.dataset.s)).forEach(s=>{try{window.boardTerm.close(s)}catch(e){}}));
    await page.evaluate(()=>[...document.querySelectorAll('.ctl-term')].forEach(p=>p.remove()));
    // a question at the end of a reply: Answer opens focus mode with quick replies; the prompt goes out optimistically
    let sentBody=null,answer={status:200,body:'{"ok":true,"pane":"%1"}'},delay=700;
    await ctx.route('**/api/control/prompt',async r=>{sentBody=JSON.parse(r.request().postData());await sleep(delay);r.fulfill({status:answer.status,contentType:'application/json',body:answer.body})});
    await ctx.route('**/api/control/speak',r=>r.fulfill({status:200,contentType:'application/json',body:'{"ok":false,"error":"demo"}'}));
    await page.evaluate(makeNeed,true);
    check('needs you: a question offers Answer',await until(page,()=>!!document.querySelector('#needbar [data-nb=answer]')));
    await page.click('#needbar [data-nb=answer]');
    check('focus mode: opens on the session that asked, with its question and quick replies',await until(page,()=>{const f=document.getElementById('focus');return !f.hidden&&/Shall I publish/.test(f.querySelector('.fx-wait').textContent)&&f.querySelectorAll('.fx-quick button').length===3}));
    check('focus mode: the owner gets the microphone, the speaker and a message box',await page.evaluate(()=>!document.querySelector('#focus .fx-side').hidden&&!document.querySelector('#focus .fx-say').hidden&&document.querySelector('#focus .fx-ro').hidden));
    await shot(page,'next-3-focus.png');
    await page.fill('#focus textarea','Yes, publish it');await page.click('#focus .fx-send');
    check('send: the box clears and a "Sending" toast shows before this computer has answered',await page.evaluate(()=>document.querySelector('#focus textarea').value===''&&/Sending to/.test(document.getElementById('toasts').textContent)));
    check('send: the toast turns into "Sent" when it lands',await until(page,()=>/Sent to/.test(document.getElementById('toasts').textContent)&&!/Sending to/.test(document.getElementById('toasts').textContent)));
    check('send: the text reached the prompt route as typed',sentBody&&sentBody.text==='Yes, publish it'&&/^[A-Za-z0-9._-]+$/.test(sentBody.session));
    answer={status:404,body:'{"ok":false,"error":"no running Claude session there"}'};
    await page.fill('#focus textarea','second try');await page.click('#focus .fx-send');
    check('send refused: the text comes back and the toast says why',await until(page,()=>document.querySelector('#focus textarea').value==='second try'&&/Not sent/.test(document.getElementById('toasts').textContent)));
    await page.keyboard.press('Escape');await page.evaluate(()=>document.activeElement&&document.activeElement.blur());await page.keyboard.press('Escape');
    check('focus mode: Esc closes it',await until(page,()=>document.getElementById('focus').hidden));
    // ---------- End session: row menu, one-session sheet, palette, bulk sheet, X ----------
    const T=await page.evaluate(()=>[...new Set(window.boardApp.state().sessions.map(s=>String(s.tmux||'').split(':')[0]).filter(Boolean))]);
    END_NAMES=T;    const endCalls=await stubEnd(ctx,new Set([T[4]]));
    await page.keyboard.press('Control+k');
    check('end: the palette has End beside every session with a terminal, and "End idle sessions…"',await until(page,()=>document.querySelectorAll('#pal [data-a=end]').length===document.querySelectorAll('#pal .pi .pa').length&&/End idle sessions/.test(document.getElementById('pal').textContent)));
    await page.keyboard.press('Escape');await until(page,()=>document.getElementById('pal').hidden);
    const row0=await page.evaluate(()=>{const r=document.querySelector('#listb .srow');return {t:String(window.boardApp.state().sessions.find(s=>s.id===r.dataset.id).tmux).split(':')[0]}});
    // (the terminal panels opened above leave the dock reflowing the list, so the event goes to the row itself; a
    // real right-click on a fresh page is the phone check below's twin)
    await page.evaluate(()=>{const r=document.querySelector('#listb .srow .n');const b=r.getBoundingClientRect();r.dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true,button:2,clientX:b.left+10,clientY:b.top+5}))});
    check('end: right-click on a session row opens its menu, with End session',await until(page,()=>{const m=document.querySelector('.es-menu');return m&&!m.hidden&&/End session/.test(m.textContent)}));
    await shot(page,'end-1-row-menu.png');
    await page.click('.es-menu [data-m=end]');
    check('end: the sheet names the session and warns about uncommitted changes, without blocking',await until(page,()=>{const o=document.getElementById('endsheet');return !o.hidden&&/^End .+\?$/.test(o.querySelector('h3').textContent)&&/3 uncommitted changes/.test(o.textContent)&&/nothing is lost/.test(o.textContent)&&!o.querySelector('[data-es=go]').disabled}));
    await shot(page,'end-2-confirm.png');
    check('end: nothing is sent before you confirm',endCalls.length===0);
    await page.keyboard.press('Enter');
    check('end: Enter confirms; "Ending…" until this computer answers, never "ended" before',await until(page,()=>document.querySelector('#endsheet [data-es=go]').textContent==='Ending…'&&!/Ended /.test((document.getElementById('toasts')||{}).textContent||''),0,1500));
    check('end: then the sheet closes, a toast says it ended, the row greys',await until(page,()=>document.getElementById('endsheet').hidden&&/Ended /.test(document.getElementById('toasts').textContent)&&!!document.querySelector('#listb .srow.es-gone'))&&endCalls[0]===row0.t,JSON.stringify(endCalls));
    await page.evaluate(()=>{window.boardEnd.one(String(window.boardApp.state().sessions[1].tmux).split(':')[0])});
    check('end: a busy session cannot be confirmed; the sheet says why',await until(page,()=>{const o=document.getElementById('endsheet');return !o.hidden&&o.querySelector('[data-es=go]').disabled&&/Not now: it is working/.test(o.textContent)}));
    await page.keyboard.press('Escape');
    check('end: Esc cancels',await until(page,()=>document.getElementById('endsheet').hidden)&&endCalls.length===1);
    // one idle session has a helper still running: listed, not ticked
    await page.evaluate(t=>{const S=JSON.parse(JSON.stringify(window.boardApp.state()));S.sessions.forEach(s=>{if(String(s.tmux).split(':')[0]===t)s.helpers=[{type:'implementer',start:S.now-90,stale:false}];else if(s.helpers)s.helpers=s.helpers.filter(()=>false)});window.boardApp.take(S)},T[0]);
    await page.keyboard.press('Control+k');await page.keyboard.type('end idle');await page.keyboard.press('Enter');
    const expIdle=T.filter((t,i)=>endState(i,t).idle);  // what "All idle" ticks
    const busyT=await page.evaluate(()=>window.boardApp.state().sessions.filter(s=>(s.helpers||[]).some(h=>!h.stale)).map(s=>String(s.tmux).split(':')[0]));
    const expTick=expIdle.filter(t=>!busyT.includes(t));  // ticked at first: idle with no helper running
    check('end: "End idle sessions…" lists every session, idle ones ticked (not those with helpers running), the rest greyed with why',await until(page,n=>{const r=[...document.querySelectorAll('#endsheet .es-row')];if(r.length!==n.all||!r.length)return false;
      const on=r.filter(e=>e.querySelector('input').checked&&!e.querySelector('input').disabled).length,off=r.filter(e=>e.querySelector('input').disabled).length;
      return on===n.tick&&off===n.all-n.idle&&/waiting on you/.test(document.getElementById('endsheet').textContent)&&/unsent text/.test(document.getElementById('endsheet').textContent)&&(n.tick===n.idle||/helpers? running: not ticked/.test(document.getElementById('endsheet').textContent))&&
        (n.tick?document.querySelector('#endsheet [data-es=go]').textContent==='End '+n.tick+' session'+(n.tick===1?'':'s'):document.querySelector('#endsheet [data-es=go]').disabled)},{all:T.length,idle:expIdle.length,tick:expTick.length}));
    await shot(page,'end-3-bulk.png');
    check('end: an idle session with a helper running is listed, not ticked, and says why',await page.evaluate(t=>{const r=document.querySelector('#endsheet .es-row[data-t="'+t+'"]');const i=r.querySelector('input');return !i.disabled&&!i.checked&&/1 helper running: not ticked/.test(r.textContent)},T[0]));
    await page.click('#endsheet [data-es=none]');
    check('end: None clears the ticks and the button',await page.evaluate(()=>document.querySelector('#endsheet [data-es=go]').disabled));
    await page.click('#endsheet [data-es=all]');
    check('end: All idle ticks every idle one, helpers or not',await page.evaluate(n=>document.querySelector('#endsheet [data-es=go]').textContent==='End '+n+' session'+(n===1?'':'s'),expIdle.length));
    endCalls.length=0;await page.keyboard.press('Enter');
    check('end: confirmed, they end one after another with progress per row',await until(page,()=>document.querySelectorAll('#endsheet .es-r.run').length===1&&/ending/.test(document.querySelector('#endsheet .es-r.run').textContent),0,2000));
    check('end: each row reports ended or refused with the reason; when it is over the sheet offers its X (0.69.0: no "Done" or "Close" button)',await until(page,n=>{const t=document.getElementById('endsheet').textContent;return document.querySelector('#endsheet [data-es=go]').hidden&&!document.querySelector('#endsheet .es-x').hidden&&(t.match(/ended/g)||[]).length>=n-1&&/refused: it is working/.test(t)},expIdle.length,8000)&&endCalls.join()===expIdle.join(),JSON.stringify(endCalls));
    await shot(page,'end-4-bulk-done.png');
    await page.keyboard.press('Enter');await until(page,()=>document.getElementById('endsheet').hidden);
    await page.keyboard.press('j');await page.keyboard.press('j');await page.keyboard.press('x');
    check('end: X on the selected session asks first',await until(page,()=>!document.getElementById('endsheet').hidden&&/^End /.test(document.querySelector('#endsheet h3').textContent)));
    await page.keyboard.press('Escape');await page.keyboard.press('Escape');
    await page.keyboard.press('?');check('end: the shortcuts sheet lists X',await until(page,()=>/End it \(asks first\)/.test(document.getElementById('keys').textContent)));
    await page.keyboard.press('?');
    await page.keyboard.press('f');check('end: focus mode has an End button for the owner',await until(page,()=>{const b=document.querySelector('#focus .fx-end');return !document.getElementById('focus').hidden&&b&&!b.hidden&&b.getBoundingClientRect().width>=38}));
    await page.click('#focus .fx-end');check('end: it opens the same sheet over focus mode',await until(page,()=>!document.getElementById('endsheet').hidden&&!document.getElementById('focus').hidden));
    await page.keyboard.press('Escape');await page.keyboard.press('Escape');await until(page,()=>document.getElementById('focus').hidden);
    check('desktop: no page errors',errs.length===0,errs.join(' | '));
    await ctx.close();
    // ---------- desktop, not the owner: read-only everywhere ----------
    ({ctx,page,errs}=await open({viewport:{width:1504,height:900}},false,'&static=1'));
    await page.keyboard.press('f');
    check('not the owner: focus mode is read-only (no microphone, speaker or message box)',await until(page,()=>{const f=document.getElementById('focus');return !f.hidden&&f.querySelector('.fx-side').hidden&&f.querySelector('.fx-say').hidden&&!f.querySelector('.fx-ro').hidden}));
    await page.keyboard.press('ArrowRight');
    check('focus mode: the arrow keys move to the next session',await until(page,()=>{const S=window.boardApp.state().sessions;return document.querySelector('#focus .fx-who b').textContent===S[1].label.replace(/^[^ ]+ /,'')||document.querySelector('#focus .fx-dots i.cur')!==document.querySelector('#focus .fx-dots i')}));
    await page.keyboard.press('Escape');
    await page.keyboard.press('/');
    check('not the owner: the palette has no terminal or message buttons',await until(page,()=>!document.getElementById('pal').hidden&&!document.querySelector('#pal [data-a=term],#pal [data-a=msg]')&&!!document.querySelector('#pal [data-a=focus]')));
    await page.keyboard.press('Escape');
    await page.evaluate(makeNeed,false);
    check('not the owner: the needs-you bar links to the project page, no control',await until(page,()=>{const b=document.getElementById('needbar');return !b.hidden&&!b.querySelector('button.nb-b')&&/[?&]p=/.test(b.querySelector('a.nb-b').getAttribute('href'))}));
    // a tab nobody is looking at still counts who needs you in its title
    await page.evaluate(()=>{const S=JSON.parse(JSON.stringify(window.boardApp.state()));S.sessions.forEach(x=>{if(x.state==='needs-input'){x.state='idle';x.wait_what=''}});S.kpi.needs=0;window.boardApp.take(S)});
    check('title: the count goes when nobody waits',await until(page,()=>!/^\(\d+\) /.test(document.title)));
    await page.evaluate(()=>Object.defineProperty(document,'hidden',{configurable:true,get:()=>true}));
    await page.evaluate(makeNeed,false);
    check('title: a hidden tab still gets the count when a session starts waiting',await page.evaluate(()=>/^\(1\) /.test(document.title)));
    await page.evaluate(()=>{delete document.hidden});
    check('not the owner: no End anywhere (no sheet, no palette entry, no row menu, no focus button)',await page.evaluate(async()=>{
      const r=document.querySelector('#listb .srow');r.dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true,clientX:20,clientY:20}));
      window.boardPalette.open();await new Promise(z=>setTimeout(z,150));const pal=document.getElementById('pal').textContent,ends=document.querySelectorAll('#pal [data-a=end]').length;window.boardPalette.close();
      const fe=document.querySelector('#focus .fx-end');
      return !document.getElementById('endsheet')&&!document.querySelector('.es-menu')&&!window.boardEnd&&ends===0&&!/End idle/.test(pal)&&(!fe||fe.hidden||!!fe.closest('[hidden]'))}));
    check('not the owner: no page errors',errs.length===0,errs.join(' | '));
    await ctx.close();
    // ---------- the live stream: deltas keep the page equal to the server ----------
    ({ctx,page,errs}=await open({viewport:{width:1504,height:900}},false,''));
    await sleep(7000);
    const cmp=await page.evaluate(async()=>{const r=await (await fetch('api/state?demo=1',{cache:'no-store'})).json(),S=window.boardApp.state();
      const ids=a=>a.sessions.map(s=>s.id).join();const near=Math.abs(S.now-r.now)<6;
      return {ids:ids(S)===ids(r),keys:Object.keys(r).filter(k=>!(k in S)),near,ev:S.events.length===r.events.length,spark:S.sessions.every(s=>Array.isArray(s.spark)&&Array.isArray(s.spans)&&s.spans.length>0)}});
    check('live stream: after several deltas the page holds the same sessions, parts and history as /api/state',cmp.ids&&!cmp.keys.length&&cmp.near&&cmp.ev&&cmp.spark,JSON.stringify(cmp));
    // a poll that was in flight when the stream came back must not put an older snapshot over the stream's
    const stale=await page.evaluate(async()=>{const now=window.boardApp.state().now;const of=window.fetch;
      window.fetch=(u,o)=>/api\/state/.test(String(u))?Promise.resolve({json:()=>Promise.resolve(Object.assign(JSON.parse(JSON.stringify(window.boardApp.state())),{now:now-500,sessions:[]}))}):of(u,o);
      window.boardApp.poll&&window.boardApp.poll();await new Promise(r=>setTimeout(r,300));window.fetch=of;return {has:!!window.boardApp.poll,n:window.boardApp.state().sessions.length,now:window.boardApp.state().now>=now}});
    check('live stream: a late poll result does not replace the stream\u2019s newer snapshot',stale.has&&stale.n>0&&stale.now,JSON.stringify(stale));
    check('live stream: no page errors',errs.length===0,errs.join(' | '));
    await ctx.close();
    // ---------- wide and short (a car's screen) and the roomy desktop ----------
    for(const [name,w,h] of [['car 1920x720',1920,720],['desktop 1920x1080',1920,1080]]){
      ({ctx,page,errs}=await open({viewport:{width:w,height:h}},true,'&static=1'));
      /* the demo's states follow the wall clock: in some slots a session is waiting, its strip takes ~53px and the car's
         7th row scrolls out of sight. Measure the layout with nobody waiting, so the result does not depend on the time. */
      await page.evaluate(()=>{const S=JSON.parse(JSON.stringify(window.boardApp.state()));S.sessions.forEach(x=>{if(x.state==='needs-input'){x.state='working';x.wait_what=''}});if(S.kpi){S.kpi.working+=S.kpi.needs;S.kpi.needs=0}S.needs=[];window.boardApp.take(S)});await sleep(900);
      const r=await page.evaluate(()=>{const b=id=>document.getElementById(id).getBoundingClientRect();return {fit:document.documentElement.dataset.fit,list:b('p-list'),sky:b('p-sky'),rows:document.querySelectorAll('#listb .srow').length,
        seen:[...document.querySelectorAll('#listb .srow')].filter(e=>e.getBoundingClientRect().bottom<=b('listb').bottom+1).length}});
      check(name+': fits, the sessions have a column of their own and every row shows',r.fit==='ok'&&r.list.left>r.sky.right&&r.list.height>h*0.6&&r.rows===r.seen&&r.rows>0,JSON.stringify(r));
      await page.keyboard.press('f');await until(page,()=>!document.getElementById('focus').hidden);await sleep(400);
      check(name+': focus mode puts the reply beside big buttons',await page.evaluate(()=>{const m=document.querySelector('#focus .mic').getBoundingClientRect(),r=document.querySelector('#focus .fx-reply').getBoundingClientRect();return m.width>=88&&m.left>r.right&&parseFloat(getComputedStyle(document.querySelector('#focus .fx-reply')).fontSize)>=22}));
      await shot(page,'next-4-focus-'+w+'.png');
      check(name+': no page errors',errs.length===0,errs.join(' | '));await ctx.close()}
    // a group's children use the very same card as one project's page (0.62.11): headline, progress line, Details, no old layout
    for(const [name,w,h,phone] of [['desktop 1440',1440,900],['phone 390',390,844,true],['zoomed 278',278,700,true]]){
      ({ctx,page,errs}=await open(Object.assign({viewport:{width:w,height:h}},phone?{isMobile:true,hasTouch:true}:{}),false,'&static=1&g=my-game'));
      await sleep(700);
      const g=await page.evaluate(()=>{const cs=[...document.querySelectorAll('#cards .card')];return {n:cs.length,solo:document.documentElement.classList.contains('solo'),
        same:cs.every(c=>c.querySelector('.cbody .r1 .pill')&&c.querySelector('.cbody details.more')&&c.querySelector('.cbody .cxr')&&!c.querySelector('.cbody .cxl')),
        hl:cs.every(c=>c.querySelector('.cbody .hl, .cbody .task')),named:cs.every(c=>/ › /.test(c.querySelector('h3').textContent)),
        states:cs.every(c=>c.classList.contains('working')||c.classList.contains('idle')||c.classList.contains('needs-input')),
        pad:getComputedStyle(cs[0]).paddingLeft,wide:document.documentElement.scrollWidth<=document.documentElement.clientWidth+1,
        old:!!document.querySelector('#cards .card .cbody>.task:not(.hl)')&&!!document.querySelector('#cards .card .cbody>.steps')}});
      check('group page, '+name+': every child is the one-project card (pill, headline, context gauge, Details), short MG › name, state class kept',g.n>=3&&!g.solo&&g.same&&g.hl&&g.named&&g.states&&g.pad==='14px'&&!g.old,JSON.stringify(g));
      if(!phone||w>=390)check('group page, '+name+': no sideways overflow',g.wide,JSON.stringify(g));
      check('group page, '+name+': no page errors',errs.length===0,errs.join(' | '));await ctx.close()}
    // ---------- phone ----------
    ({ctx,page,errs}=await open({viewport:{width:390,height:844},isMobile:true,hasTouch:true,deviceScaleFactor:2},true,'&static=1'));
    check('phone: the bottom bar replaces the tab strip and the overview fits',await until(page,()=>{const n=document.getElementById('nav'),t=document.querySelector('.tabs');return getComputedStyle(n).display==='flex'&&getComputedStyle(t).display==='none'&&n.getBoundingClientRect().bottom<=innerHeight+1&&/^(ok|overflow:list:squeezed)$/.test(document.documentElement.dataset.fit)}));
    check('phone: the five counts are one line',await page.evaluate(()=>{const t=['k-needs','k-working','k-idle','k-helpers','k-out'].map(i=>document.getElementById(i).getBoundingClientRect().top);return Math.max(...t)-Math.min(...t)<2}));
    {const hh=await page.evaluate(()=>[document.getElementById('p-feed').getBoundingClientRect().height,document.getElementById('p-list').getBoundingClientRect().height,document.getElementById('p-feed').classList.contains('cc')]);check('phone: the Live feed starts folded to its header (one behaviour: the chevron), so the sessions get the room '+JSON.stringify(hh),hh[0]<60&&hh[1]>150&&hh[2])}
    check('phone: the Live feed has no "close" chip and no tick line (no ::after text, no #feedtog)',await page.evaluate(()=>{const c=getComputedStyle(document.querySelector('#p-feed .ph'),'::after').content;return (c==='none'||c==='normal'||c==='""')&&!document.getElementById('feedtog')}));
    check('phone: the bottom bar sits on the screen edge',await page.evaluate(()=>{const n=document.getElementById('nav').getBoundingClientRect();return Math.abs(n.bottom-innerHeight)<1.5}));
    await shot(page,'next-5-phone.png');
    await page.tap('#p-feed .pchev');
    check('phone: the chevron opens the feed (and the page still fits); tapping an item opens its session; the chevron folds it again',await until(page,()=>document.getElementById('p-feed').getBoundingClientRect().height>90&&/^(ok|overflow:list:squeezed)$/.test(document.documentElement.dataset.fit))&&await page.evaluate(()=>!!document.querySelector('#feed li a.feed-l[href]'))&&(await page.tap('#p-feed .pchev'),await until(page,()=>document.getElementById('p-feed').getBoundingClientRect().height<60)));
    await page.tap('#p-feed .pchev');await until(page,()=>document.getElementById('p-feed').getBoundingClientRect().height>90);
    await page.tap('#nav [data-navtab=sky]');
    check('phone: the bar switches panel',await until(page,()=>document.getElementById('main').dataset.tab==='sky'&&document.querySelector('#nav [data-navtab=sky]').getAttribute('aria-pressed')==='true'&&document.getElementById('p-sky').getBoundingClientRect().height>150));
    await page.tap('#nav [data-nav=pal]');
    check('phone: Search opens the palette',await until(page,()=>!document.getElementById('pal').hidden));
    await page.evaluate(()=>window.boardPalette.close());
    await page.tap('#nav [data-nav=focus]');
    check('phone: Focus opens with buttons a thumb can hit (72px or more, in the lower half)',await until(page,()=>{const f=document.getElementById('focus');if(f.hidden)return false;const m=f.querySelector('.mic').getBoundingClientRect();return m.width>=72&&m.top>innerHeight*0.5}));
    await shot(page,'next-6-phone-focus.png');
    await page.evaluate(()=>window.boardFocus.close());await until(page,()=>document.getElementById('focus').hidden);
    await page.tap('#nav [data-navtab=now]');await until(page,()=>document.getElementById('main').dataset.tab==='now');
    await stubEnd(ctx);await page.evaluate(()=>window.boardControl.endIdle());
    check('phone: "End idle sessions" is a bottom sheet with thumb-sized rows and buttons',await until(page,()=>{const d=document.querySelector('#endsheet .es-dlg');if(!d||document.getElementById('endsheet').hidden)return false;const b=d.getBoundingClientRect(),rows=[...d.querySelectorAll('.es-row')],go=d.querySelector('[data-es=go]').getBoundingClientRect();
      return Math.abs(b.bottom-innerHeight)<2&&b.width>=innerWidth-1&&rows.length>0&&rows.every(r=>r.getBoundingClientRect().height>=52)&&go.height>=48&&!d.querySelector('[data-es=go]').disabled}));
    await shot(page,'end-5-phone-bulk.png');
    await page.evaluate(()=>window.boardEnd.close());await sleep(500);  /* let the sheet's history step land */
    await until(page,()=>{const r=document.querySelector('#listb .srow .n');return r&&r.getBoundingClientRect().height>0});
    await page.evaluate(()=>{const r=document.querySelector('#listb .srow .n'),b=r.getBoundingClientRect();r.dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true,clientX:b.left+10,clientY:b.top+5}))});
    check('phone: a long press (contextmenu) on a row opens its menu as a bottom sheet',await until(page,()=>{const m=document.querySelector('.es-menu');if(!m||m.hidden)return false;const b=m.getBoundingClientRect();return Math.abs(b.bottom-innerHeight)<2&&m.querySelector('[data-m=end]').getBoundingClientRect().height>=48}));
    await shot(page,'end-6-phone-menu.png');
    check('phone: no page errors',errs.length===0,errs.join(' | '));
    await ctx.close();
    // ---------- one project's page: the Now stage leads, the card reads at a glance ----------
    const demoP=(await (await fetch(base+'/api/state?demo=1')).json()).sessions[0].project,sq='&static=1&p='+encodeURIComponent(demoP);
    const stage=()=>{const vis=el=>{const b=el.getBoundingClientRect(),w=Math.min(b.right,innerWidth)-Math.max(b.left,0),h=Math.min(b.bottom,innerHeight)-Math.max(b.top,0);return w>0&&h>0?w*h:0};
      const all=[...document.querySelectorAll('#app .panel, #app .card')].filter(e=>e.offsetParent).map(e=>[e.id||e.className,Math.round(vis(e))]).sort((x,y)=>y[1]-x[1]);
      const sky=document.getElementById('p-sky').getBoundingClientRect(),feed=document.getElementById('p-feed').getBoundingClientRect();
      return {solo:document.documentElement.classList.contains('solo'),top:all[0],next:all[1],skyA:sky.width*sky.height,feedA:feed.width*feed.height,skyTop:sky.top,skyBottom:sky.bottom,skyH:sky.height,feedH:feed.height,feedLeft:feed.left,skyRight:sky.right,vh:innerHeight,wide:document.documentElement.scrollWidth<=document.documentElement.clientWidth+1}};
    for(const [name,w,h,owner,phone] of [['desktop 1440x900 beside its terminal',1440,900,true],['desktop 1440x900',1440,900,false],['wide 1920x1080',1920,1080,false],['car 1920x720',1920,720,false],['phone 412x915',412,915,false,true]]){
      ({ctx,page,errs}=await open(Object.assign({viewport:{width:w,height:h}},phone?{isMobile:true,hasTouch:true,deviceScaleFactor:2}:{}),owner,sq));
      await sleep(900);const r=await page.evaluate(stage);
      // sideways overflow is judged without a docked terminal and off the phone, whose text-size zoom makes the layout viewport wider than the visual one (the same at 0.28.0)
      check('session page, '+name+': the Now stage is the largest panel on the first screen, wholly above the fold',r.solo&&r.top[0]==='p-sky'&&r.skyTop>=0&&r.skyBottom<=r.vh+1&&r.skyH>=r.vh*0.3&&(phone||owner||r.wide),JSON.stringify(r));
      if(!phone)check('session page, '+name+': the feed is the smaller panel ('+(w>=1900?'a column beside the stage':'the strip under it')+')',r.feedA<r.skyA*0.85&&(w>=1900?r.feedLeft>=r.skyRight:r.feedH<r.skyH),JSON.stringify(r));
      if(name==='car 1920x720')check('session page, car: nothing is cut off at the bottom (timeline whole; helper runs wait behind "24 h charts")',await page.evaluate(()=>{const t=document.getElementById('p-tl').getBoundingClientRect();return t.bottom<=innerHeight+1&&t.height>90&&getComputedStyle(document.getElementById('morebtn')).display!=='none'&&!document.getElementById('p-runs').offsetParent}));
      if(phone){
        check('session page, phone: the feed starts folded, below the stage, with a chevron and no extra button',await page.evaluate(()=>{const f=document.getElementById('p-feed'),b=f.querySelector('.pchev');return f.getBoundingClientRect().height<60&&b.getAttribute('aria-expanded')==='false'&&!document.getElementById('feedtog')&&f.getBoundingClientRect().top>document.getElementById('p-sky').getBoundingClientRect().bottom}));
        await page.tap('#p-feed .pchev');
        check('session page, phone: the chevron opens the feed, and folds it again',await until(page,()=>document.getElementById('p-feed').getBoundingClientRect().height>120&&document.querySelector('#p-feed .pchev').getAttribute('aria-expanded')==='true')&&(await page.tap('#p-feed .pchev'),await until(page,()=>document.getElementById('p-feed').getBoundingClientRect().height<60)));
        check('session page, phone: the bottom bar sits on the screen edge, even with every card folded',await (async()=>{await page.evaluate(()=>document.querySelectorAll('.panel .pchev').forEach(b=>b.closest('.panel').classList.contains('cc')||b.click()));await sleep(500);return page.evaluate(()=>{const n=document.getElementById('nav').getBoundingClientRect();return Math.abs(n.bottom-innerHeight)<1.5})})())}
      if(name==='desktop 1440x900'){
        // the card: a wordy session (progress, a Markdown reply, four helpers of one type, ten compactions) and a project with gaps and no STATUS.md
        await page.evaluate(()=>{const S=JSON.parse(JSON.stringify(window.boardApp.state())),s=S.sessions[0],n=S.now;
          Object.assign(s,{state:'idle',since:n-102,task:'make the Now panel bigger',wait_what:'',doing:null,say:{ts:n-100,text:"Started: the **Now** panel is `bigger`. See [the plan](docs/plan.md)."},
            progress:{set:n-39,kind:'run',eta:n+10680,step:'3/6',text:'app tests + build'},compact:{n:10,last:{ts:n-15840,trigger:'idle'}},turns:{last_dur:32,last_start:n-134,median:82},handoff:null,
            helpers:[1,2,3,4].map(i=>({aid:'x'+i,type:'general-purpose',start:n-60*i,tokens:1000000*i,what:'',stale:false,doing:null,model:'claude-opus-5-5'}))});
          const P=S.detail.projects,k=Object.keys(P)[0];Object.assign(P[k],{status:[],status_at:null,gaps_known:true,exists:true,gaps:['.baseline marker','docs/STATUS.md','tools/check gate']});window.boardApp.take(S)});
        const c=await page.evaluate(()=>{const b=document.querySelector('#cards .card .cbody'),f=document.querySelector('#metas .facts'),tx=b.textContent;
          return {hl:b.querySelector('.hl').textContent,md:/\*\*|`|\]\(/.test(b.querySelector('.nowl:not(.one)').textContent),said:/the Now panel is bigger\. See the plan\./.test(tx),step:b.querySelector('.prog b').textContent,eta:/ETA/.test(b.querySelector('.prog').textContent),
            hg:b.querySelector('details.hg summary').textContent,hgOpen:b.querySelector('details.hg').open,chips:b.querySelectorAll('details.hg .hc').length,more:!!b.querySelector('details.more'),moreOpen:b.querySelector('details.more').open,
            tail:/typical/.test(b.querySelector('details.more').textContent)&&/compacted 10/.test(b.querySelector('details.more').textContent)&&/Session tip/.test(b.querySelector('details.more').textContent)&&/set .* ago/.test(b.querySelector('details.more').textContent),
            gaps:f.querySelector('details.flag summary').textContent,gapsOpen:f.querySelector('details.flag').open,li:f.querySelectorAll('details.flag li').length,para:!!f.querySelector('p'),fine:f.querySelector('.fine').textContent}});
        check('session card: one headline (the step it is on), its progress bar carrying the step and the ETA',c.hl==='app tests + build'&&c.step==='3/6'&&c.eta,JSON.stringify(c));
        check('session card: the reply reads as plain text (no Markdown marks)',!c.md&&c.said,JSON.stringify(c));
        check('session card: four helpers of one type fold into one chip that names the type once',/^4 general-purpose helpers · 10\.0M$/.test(c.hg.trim())&&!c.hgOpen&&c.chips===4,JSON.stringify(c));
        check('session card: the long tail (typical time, compactions, the tip, set-ago) waits under Details, closed',c.more&&!c.moreOpen&&c.tail,JSON.stringify(c));
        check('project facts: the gaps are one line that opens to a list; empty lines are one muted line',/^3 baseline gaps$/.test(c.gaps.trim())&&!c.gapsOpen&&c.li===3&&!c.para&&/No docs\/STATUS\.md · no handoff notes waiting/.test(c.fine),JSON.stringify(c));
        await page.click('#cards .card .cxchip.tipc');await page.click('#metas details.flag summary');await page.click('#cards details.hg summary');
        check('session card: the tip chip opens Details',await until(page,()=>document.querySelector('#cards details.more').open&&document.querySelector('#cards details.hg').open&&document.querySelector('#metas details.flag').open));
        await page.evaluate(()=>{const S=JSON.parse(JSON.stringify(window.boardApp.state()));S.sessions[0].ctx_n+=5000;S.detail.projects[Object.keys(S.detail.projects)[0]].gaps.push('one more');window.boardApp.take(S)});
        check('disclosures stay open when the card and the facts are redrawn',await until(page,()=>document.querySelectorAll('#metas details.flag li').length===4&&document.querySelector('#metas details.flag').open&&document.querySelector('#cards details.more').open&&document.querySelector('#cards details.hg').open));
        check('session card: keyboard focus on Details survives a redraw',await page.evaluate(()=>{document.querySelector('#cards details.more>summary').focus();const S=JSON.parse(JSON.stringify(window.boardApp.state()));S.sessions[0].ctx_n+=5000;window.boardApp.take(S);const a=document.activeElement;return a.tagName==='SUMMARY'&&a.isConnected&&a.parentNode.classList.contains('more')}));
        check('plain text keeps globs, powers and snake_case',await page.evaluate(()=>{const S=JSON.parse(JSON.stringify(window.boardApp.state()));S.sessions[0].say={ts:S.now,text:'Ran `*.py` on my_file, 2**10 = 1024, issue # 12, *done* and **bold'};window.boardApp.take(S);return /Ran \*\.py on my_file, 2\*\*10 = 1024, issue # 12, done and bold$/.test(document.querySelector('#cards .nowl:not(.one)').textContent)}));
        await shot(page,'next-7-session-card.png')}
      await shot(page,'next-7-session-'+w+'x'+h+(owner?'-owner':'')+'.png');
      check('session page, '+name+': no page errors',errs.length===0,errs.join(' | '));await ctx.close()}
    // remembered: the tab chosen on this device is the tab it opens on
    ({ctx,page,errs}=await open({viewport:{width:390,height:844},isMobile:true,hasTouch:true},false,'&static=1'));
    await page.tap('#nav [data-navtab=tl]');await until(page,()=>document.getElementById('main').dataset.tab==='tl');
    await page.reload();await until(page,()=>!!window.boardApp);
    check('phone: the panel you were on is remembered',await until(page,()=>document.getElementById('main').dataset.tab==='tl'));
    await ctx.close();
    // phone session rows (390 px): the name and state are readable and the targets are 40 px
    ({ctx,page,errs}=await open({viewport:{width:390,height:844},hasTouch:true},true,'&static=1'));
    await page.evaluate(()=>{window.boardApp.setTab('now')});  // 0.99.0: the tab choice is saved with the profile, so this fresh page opened on the tab an earlier phase chose
    await page.evaluate(()=>{const l=document.getElementById('listb');l&&l.scrollIntoView()});await sleep(500);
    const rw=await page.evaluate(()=>{const rows=[].slice.call(document.querySelectorAll('#listb .srow')),R=[];
      rows.forEach(r=>{const g=q=>{const e=r.querySelector(q);return e&&e.getBoundingClientRect()},n=g('.n'),st=r.querySelector('.st'),sb=g('.st'),pk=g('.pick'),ex=g('.endx'),mm=g('.m'),rr=r.getBoundingClientRect();
        R.push({nw:n.width,stClip:st.scrollWidth>st.clientWidth+1,stR:sb.right,pk:pk&&[pk.width,pk.height,pk.right],ex:ex&&[ex.width,ex.height,ex.right],rowR:rr.right,mR:mm.right,mOverSt:!!(mm&&sb&&mm.top<sb.bottom-1&&mm.bottom>sb.top+1&&mm.right>sb.left&&mm.left<sb.right)})});
      return {n:rows.length,sw:document.documentElement.scrollWidth,vw:innerWidth,R}});
    check('phone rows: the list is shown with rows and no sideways scroll',rw.n>0&&rw.sw<=rw.vw,JSON.stringify(rw));
    check('phone rows: every name has room (>= 80 px) and no state is clipped',rw.R.every(r=>r.nw>=80&&!r.stClip),JSON.stringify(rw.R));
    check('phone rows: no tick box and no end button take a column (the row uses the full width)',rw.R.every(r=>!r.pk&&(!r.ex||r.ex[0]===0)),JSON.stringify(rw.R));
    check('phone rows: the stat column reaches the row edge (within 12 px)',rw.R.every(r=>r.rowR-r.mR<=12),JSON.stringify(rw.R));
    check('phone rows: tokens and state do not overlap',rw.R.every(r=>!r.mOverSt),JSON.stringify(rw.R));
    await shot(page,'next-phone-rows-390.png');
    check('template mark: every diamond (rows, badge) is the same 12px svg, no text glyph is left in a row name; filled when on the template, an outline when not',await page.evaluate(()=>{const t=[...document.querySelectorAll('.tm')].filter(e=>e.getBoundingClientRect().width>0),sz=new Set(t.map(e=>Math.round(e.getBoundingClientRect().width)+'x'+Math.round(e.getBoundingClientRect().height)));
      const on=t.some(e=>e.classList.contains('on')&&e.querySelector('path').getAttribute('fill')==='currentColor'),off=t.some(e=>!e.classList.contains('on')&&parseFloat(e.querySelector('path').getAttribute('fill-opacity'))<1);
      return t.length>2&&sz.size===1&&sz.has('12x12')&&on&&off&&![...document.querySelectorAll('.srow .n')].some(n=>/[\u25c6\u00b7]/.test(n.textContent))}));
    check('icon style: the menu button is a circle of the one icon-button size (40px on a phone)',await page.evaluate(()=>{const b=document.getElementById('menubtn').getBoundingClientRect(),c=getComputedStyle(document.getElementById('menubtn'));return Math.round(b.width)===40&&Math.round(b.height)===40&&parseFloat(c.borderTopLeftRadius)>=20}));
    check('icon style: header icon buttons (Files, Secrets) match it',await page.evaluate(()=>[...document.querySelectorAll('#sharesbtn,#secretsbtn,#menubtn')].filter(e=>e.offsetParent).every(e=>{const b=e.getBoundingClientRect(),r=parseFloat(getComputedStyle(e).borderTopLeftRadius);return Math.round(b.width)===40&&Math.round(b.height)===40&&r>=19})));
    check('phone rows: no page errors',errs.length===0,errs.join(' | '));await ctx.close();
    // 0.91.0 multi-select: long press on a row (owner: row menu > Select; visitor: the press itself), tap toggles, Done ends; Select chip and Space are the non-long-press routes
    const longPress=async(page,ctx,sel)=>{const cdp=await ctx.newCDPSession(page);const bx=await (await page.$(sel)).boundingBox();const x=bx.x+bx.width/2,y=bx.y+bx.height/2;
      await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x,y}]});await sleep(800);await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});await sleep(500)};
    for(const owner of [true,false]){
      ({ctx,page,errs}=await open({viewport:{width:411,height:900},hasTouch:true},owner,'&static=1'));const T='multi-select ('+(owner?'owner':'visitor')+'): ';
      await page.evaluate(()=>{window.boardApp.setTab('now')});
      await page.evaluate(()=>{const l=document.getElementById('listb');l&&l.scrollIntoView()});await sleep(400);
      const url0=page.url();
      check(T+'rows carry no tick box',await page.evaluate(()=>!document.querySelector('#listb .pick')));
      await longPress(page,ctx,'#listb .srow:nth-child(2)');
      if(owner){check(T+'the long press opens the row menu with Select',await page.evaluate(()=>!!document.querySelector('.es-menu:not([hidden]) [data-m=sel]')));await page.click('.es-menu [data-m=sel]');await sleep(700)}
      check(T+'multi-select is on, with that row selected',await page.evaluate(()=>window.boardApp.selMode()&&document.querySelectorAll('#listb .srow.sel').length===1));
      check(T+'it did not open the session',page.url()===url0,page.url());
      await page.tap('#listb .srow:nth-child(3)');await sleep(300);
      check(T+'the check is a ring at the row\'s right edge, never over the robot; picked rows are outlined',await page.evaluate(()=>{const r=document.querySelector('#listb .srow.sel'),ck=r.querySelector('.ck').getBoundingClientRect(),bot=r.querySelector('.dot svg').getBoundingClientRect(),rr=r.getBoundingClientRect();
        const ov=!(ck.right<=bot.left||ck.left>=bot.right||ck.bottom<=bot.top||ck.top>=bot.bottom);return !ov&&rr.right-ck.right<=14&&ck.width>=20&&getComputedStyle(r).boxShadow!=='none'&&parseFloat(getComputedStyle(r.querySelector('.dot').firstElementChild).opacity)===1}));
      check(T+'a tap toggles a second row and shows the action bar',await page.evaluate(()=>document.querySelectorAll('#listb .srow.sel').length===2&&!document.getElementById('selact').hidden&&/2 selected/.test(document.getElementById('selact').textContent)&&!!document.getElementById('opensel')));
      check(T+'the action bar sits inside the screen and above the nav',await page.evaluate(()=>{const r=document.getElementById('selact').getBoundingClientRect(),n=document.getElementById('nav'),nr=n&&n.getBoundingClientRect();return r.bottom<=innerHeight&&r.left>=0&&r.right<=innerWidth&&(!nr||!nr.height||r.bottom<=nr.top+1)}));
      await shot(page,'next-multiselect-'+(owner?'owner':'visitor')+'.png');
      await page.tap('#listb .srow:nth-child(3)');await sleep(300);
      check(T+'a tap on a selected row deselects it',await page.evaluate(()=>document.querySelectorAll('#listb .srow.sel').length===1));
      await page.tap('#clearsel2');await sleep(300);
      check(T+'Done clears the selection and the mode',await page.evaluate(()=>!window.boardApp.selMode()&&!document.querySelector('#listb .srow.sel')&&document.getElementById('selact').hidden));
      await page.tap('#selgo');await sleep(300);
      check(T+'the Select chip starts it without a long press',await page.evaluate(()=>window.boardApp.selMode()));
      await page.keyboard.press('Escape');await sleep(300);
      check(T+'Escape ends it',await page.evaluate(()=>!window.boardApp.selMode()));
      check(T+'no page errors',errs.length===0,errs.join(' | '));await ctx.close()}
    // 0.98.0 template mark: the PAINTED diamond (not just its box) is the same size in every variant and every place; measured on a 4x screenshot
    for(const [w,h,scheme] of [[1440,900,'light'],[1440,900,'dark'],[411,900,'light']]){
      ({ctx,page,errs}=await open({viewport:{width:w,height:h},deviceScaleFactor:4,colorScheme:scheme,hasTouch:w<700},true,'&static=1'));const T='template mark painted ('+w+' '+scheme+'): ';
      const marks=[];
      for(const u of ['','&p=my-app','&p=legacy-bridge']){
        if(u)await page.goto(base+'/?demo=1&static=1'+u);await sleep(1200);
        const n=await page.evaluate(()=>{document.querySelectorAll('#nav,#ask,.ctl-card,.ctl-term,#selact').forEach(e=>e.style.display='none');return [...document.querySelectorAll('svg.tm')].filter(e=>e.getBoundingClientRect().width>0).length});   // fixed bars would cover a mark near the bottom
        for(let i=0;i<n;i++){
          await page.evaluate(i=>{document.documentElement.style.scrollBehavior='auto';[...document.querySelectorAll('svg.tm')].filter(e=>e.getBoundingClientRect().width>0)[i].scrollIntoView({block:'center'})},i);await sleep(80);
          const r=await page.evaluate(i=>{const e=[...document.querySelectorAll('svg.tm')].filter(e=>e.getBoundingClientRect().width>0)[i];const b=e.getBoundingClientRect();
            return {x:b.x,y:b.y,w:b.width,h:b.height,on:e.classList.contains('on'),gap:e.classList.contains('gap'),where:(e.parentElement.className||e.parentElement.tagName)+'',vb:e.getAttribute('viewBox'),d:e.querySelector('path').getAttribute('d'),sw:e.querySelector('path').getAttribute('stroke-width')}},i);
          if(r.where==='H4'||r.where==='ti')continue;   // a heading or badge has text/pill edges inside the clip: geometry only
          const png=await page.screenshot({clip:{x:r.x-3,y:r.y-3,width:r.w+6,height:r.h+6}});
          const ext=await page.evaluate(async b64=>{const im=await createImageBitmap(new Blob([Uint8Array.from(atob(b64),ch=>ch.charCodeAt(0))],{type:'image/png'})),c=document.createElement('canvas');c.width=im.width;c.height=im.height;const g=c.getContext('2d');g.drawImage(im,0,0);const d=g.getImageData(0,0,c.width,c.height).data,bg=[d[0],d[1],d[2]];
            let x0=1e9,x1=-1,y0=1e9,y1=-1;for(let y=0;y<c.height;y++)for(let x=0;x<c.width;x++){const o=(y*c.width+x)*4,df=Math.abs(d[o]-bg[0])+Math.abs(d[o+1]-bg[1])+Math.abs(d[o+2]-bg[2]);if(df>80){x0=Math.min(x0,x);x1=Math.max(x1,x);y0=Math.min(y0,y);y1=Math.max(y1,y)}}
            return {w:(x1-x0+1)/4,h:(y1-y0+1)/4}},png.toString('base64'));
          marks.push(Object.assign(r,ext))}}
      const kinds=new Set(marks.map(m=>m.on?(m.gap?'amber':'green'):'outline'));
      check(T+'filled, outline (and, where present, amber) were all measured ('+marks.length+' marks)',marks.length>=4&&kinds.has('green')&&kinds.has('outline'),[...kinds].join());
      check(T+'every variant is the same drawing: viewBox, path and stroke',marks.every(m=>m.vb==='0 0 12 12'&&m.d==='M6 .75L11.25 6 6 11.25.75 6z'&&m.sw==='1.5'));
      check(T+'every painted diamond is 12 x 12 px within a quarter pixel, filled or outline',marks.every(m=>Math.abs(m.w-12)<=.3&&Math.abs(m.h-12)<=.3),JSON.stringify(marks.filter(m=>Math.abs(m.w-12)>.3||Math.abs(m.h-12)>.3)));
      check(T+'no page errors',errs.length===0,errs.join(' | '));await ctx.close()}
    // 0.98.0 desktop (mouse; the Windows app window is ~1000-1400px): the Select chip is discoverable and the bulk-action bar is plain to see
    for(const w of [1100,1440]){
      ({ctx,page,errs}=await open({viewport:{width:w,height:900}},true,'&static=1'));const T='multi-select desktop '+w+': ';
      check(T+'the Select chip is visible in the Sessions panel header and carries an icon',await page.evaluate(()=>{const b=document.getElementById('selgo'),r=b&&b.getBoundingClientRect();return !!r&&r.width>0&&r.right<=innerWidth&&!!b.querySelector('svg.selic')}));
      await page.click('#selgo');await sleep(300);await page.click('#listb .srow:nth-child(1)');await page.click('#listb .srow:nth-child(2)');await sleep(300);
      const sb=await page.evaluate(()=>{const a=document.getElementById('selact'),r=a.getBoundingClientRect(),o=document.getElementById('opensel'),or=o&&o.getBoundingClientRect(),k=document.getElementById('ask'),kr=k&&k.getBoundingClientRect();
        return {hid:a.hidden,l:r.left,rt:r.right,t:r.top,b:r.bottom,w:r.width,br:getComputedStyle(a).borderRadius,bw:getComputedStyle(a).borderTopWidth,txt:a.textContent,ow:or&&or.width,ob:o&&getComputedStyle(o).backgroundColor,ask:kr&&{t:kr.top,b:kr.bottom},H:innerHeight,W:innerWidth,sa:document.getElementById('listb').getBoundingClientRect().width>0}});
      check(T+'the action bar is a rectangular bar (not a pill) inside the window, with "2 selected", an accent Open 2 as a view and Done',!sb.hid&&sb.l>=0&&sb.rt<=sb.W&&sb.b<=sb.H&&parseFloat(sb.br)<=20&&parseFloat(sb.br)>=10&&parseFloat(sb.bw)>=2&&/2 selected/.test(sb.txt)&&/Open 2 as a view/.test(sb.txt)&&/Done/.test(sb.txt)&&sb.ow>100&&sb.ob!=='rgba(0, 0, 0, 0)',JSON.stringify(sb));
      check(T+'it sits clear above the ask bar',!sb.ask||sb.b<=sb.ask.t+1,JSON.stringify(sb));
      await shot(page,'next-multiselect-desktop-'+w+'.png');
      check(T+'no page errors',errs.length===0,errs.join(' | '));await ctx.close()}
    // focus mode: one button design, a visible Next, a one-time hint
    ({ctx,page,errs}=await open({viewport:{width:411,height:800},hasTouch:true},true,'&static=1&focus=1'));
    await until(page,()=>!!document.querySelector('#focus:not([hidden]) .fx-hint:not([hidden])'),null,4000);
    const fx=await page.evaluate(()=>{const v=e=>{const b=e.getBoundingClientRect();return {h:Math.round(b.height),w:Math.round(b.width),vis:b.width>0}};const bs=[].slice.call(document.querySelectorAll('#focus button.fx-nav,#focus button.fx-big,#focus button.fx-send')).filter(e=>e.offsetParent!==null);
      return {hs:bs.map(e=>v(e).h),next:v(document.querySelector('#focus [data-f=next]')),hint:!document.querySelector('#focus .fx-hint').hidden,x:document.documentElement.scrollWidth<=innerWidth}});
    check('focus (phone): every button is the same height',fx.hs.length>=6&&fx.hs.every(h=>h===fx.hs[0]),JSON.stringify(fx));
    check('focus (phone): the Next control is visible',fx.next.vis&&fx.next.w>=44,JSON.stringify(fx));
    check('focus (phone): the one-time hint shows',fx.hint,JSON.stringify(fx));
    await shot(page,'next-focus-phone.png');
    await page.tap('#focus [data-f=next]');await sleep(500);
    check('focus (phone): Next changes the session and drops the hint',await page.evaluate(()=>document.querySelector('#focus .fx-hint').hidden&&document.querySelectorAll('#focus .fx-dots i').length>1));
    await page.tap('#focus [data-f=close]');await sleep(400);await page.evaluate(()=>window.boardFocus.open());await sleep(900);
    check('focus: the hint is once only (not shown on the next opening)',await page.evaluate(()=>document.querySelector('#focus .fx-hint').hidden));
    check('focus (phone): no page errors',errs.length===0,errs.join(' | '));await ctx.close();
    ({ctx,page,errs}=await open({viewport:{width:1440,height:900}},true,'&static=1&focus=1'));await sleep(1200);
    check('focus (desktop): every button is the same height',await page.evaluate(()=>{const bs=[].slice.call(document.querySelectorAll('#focus button.fx-nav,#focus button.fx-big,#focus button.fx-send')).filter(e=>e.offsetParent!==null).map(e=>Math.round(e.getBoundingClientRect().height));return bs.length>=6&&bs.every(h=>h===bs[0])}));
    await shot(page,'next-focus-desktop.png');await ctx.close();
    // 0.113.0: a session's page on a phone: ONE pinned name row (small template diamond, name, one joined group: Note, headphones, power; the robot opens the terminal); no prompt box on the card; the quick-prompt row at the bottom is gone
    ({ctx,page,errs}=await open({viewport:{width:411,height:800},hasTouch:true},true,'&p=my-app&static=1'));
    await until(page,()=>!!document.querySelector('#crumb .pn-end')&&!!document.querySelector('.ctl-card'));
    await page.evaluate(()=>{document.querySelectorAll('.slot[data-term]').forEach(e=>e.removeAttribute('data-term'));document.querySelectorAll('.ctl-term [data-a=x]').forEach(e=>e.click())});await sleep(500);
    const sp=await page.evaluate(()=>{const vis=e=>!!e&&e.offsetParent!==null&&e.getBoundingClientRect().width>0,q=s=>document.querySelector(s),c=q('.ctl-card'),r=q('#crumb').getBoundingClientRect(),R=e=>{const b=e.getBoundingClientRect();return [Math.round(b.width),Math.round(b.height)]};
      return {pos:getComputedStyle(q('#crumb')).position,h:Math.round(r.height),name:vis(q('#crumb .pn-name')),tpl:vis(q('#crumb .pn-tpl')),tplW:Math.round(q('#crumb .pn-tpl .tm').getBoundingClientRect().width),tplBefore:q('#crumb .pn-tpl .tm').getBoundingClientRect().right<=q('#crumb .pn-name').getBoundingClientRect().left+1,tplLabel:!!q('#crumb .pn-tpl').getAttribute('aria-label')&&!!q('#crumb .pn-tpl').title,tplText:q('#crumb .pn-tpl').textContent.trim(),nb:vis(q('#crumb [data-pn=note]')),term:vis(q('#crumb [data-pn=term]')),cap:true,flow:!q('#crumb [data-pn=flow]'),end:vis(q('#crumb [data-pn=end]')),
        sizes:[...document.querySelectorAll('#crumb .pn-b')].map(R),joined:(()=>{const a=q('#crumb .pn-acts'),b=[...a.querySelectorAll('.pn-b')].map(x=>x.dataset.pn);return b.join()==='term,end'&&Math.round(a.getBoundingClientRect().height)>=40})(),noInput:!q('.ctl-card input')&&!q('#p-session input'),noteIn:!!q('#crumb .pn-ni'),strip:!!q('#crumb .pn-ns'),qp:!!q('.ctl-qp')||/Quick prompt/i.test(document.body.innerText),cardPos:c?getComputedStyle(c).position:'none',cardBtns:[...c.querySelectorAll('.ctl-btn')].filter(vis).length,
        oldTb:vis(q('.nt-tb')),dupTerm:[...document.querySelectorAll('[aria-label=Terminal]')].filter(e=>!e.closest('#crumb')).filter(vis).length,
        icons:[q('#crumb .pn-name svg path').getAttribute('d'),q('#crumb .pn-ns svg path').getAttribute('d')],x:document.documentElement.scrollWidth<=innerWidth}});
    check('session page (phone): the pinned row shows the name, the template mark, and the note strip, the Terminal and power buttons (no headphones; Conversation Flow lives in the terminal Voice menu), and NO Note button',sp.name&&sp.tpl&&sp.nb&&sp.term&&sp.flow&&sp.end,JSON.stringify(sp));
    check('session page (phone): the template mark is a small diamond (<=16px) before the name, no chip text, its tooltip and label kept',sp.tplW<=16&&sp.tplW>=10&&sp.tplBefore&&sp.tplText===''&&sp.tplLabel,JSON.stringify(sp));
    check('session page (phone): the two buttons (terminal, power) are one joined group; no prompt box on the card; the note strip is always there (the note or Add a note) and the input is closed',sp.joined&&sp.noInput&&!sp.noteIn&&sp.strip,JSON.stringify(sp));
    check('session page (phone): the row is sticky, at least 48px tall, with 44px wide buttons in the group',sp.pos==='sticky'&&sp.h>=48&&sp.sizes.length===2&&sp.sizes.every(s=>s[0]>=44&&s[1]>=40),JSON.stringify(sp));
    check('session page (phone): the quick prompt row is gone (no Quick prompt anywhere, the card is not pinned to the bottom, no button repeated in it)',!sp.qp&&sp.cardPos!=='fixed'&&sp.cardBtns===0&&!sp.oldTb&&!sp.dupTerm,JSON.stringify(sp));
    check('session page (phone): Rename and Note have different icons, and nothing overflows sideways',sp.icons[0]!==sp.icons[1]&&sp.x,JSON.stringify(sp));
    await page.evaluate(()=>{window.scrollTo(0,1e6);document.body.scrollTop=1e6;document.scrollingElement.scrollTop=1e6});await sleep(500);
    const ep=await page.evaluate(()=>{const c=document.querySelector('#crumb').getBoundingClientRect(),n=document.getElementById('nav').getBoundingClientRect(),k=document.querySelector('.ctl-card').getBoundingClientRect();return {crumbTop:c.top,crumbBottom:c.bottom,navTop:n.top,navBottom:n.bottom,cardBottom:k.bottom,h:innerHeight}});
    check('session page (phone): scrolled to the end the name row is still pinned at the top and the nav is fully on screen',ep.crumbTop<=1&&ep.crumbBottom>=48&&ep.navBottom<=ep.h+1&&ep.cardBottom<=ep.navTop+1,JSON.stringify(ep));
    await shot(page,'next-session-phone.png');
    check('session page (phone): the way back is the first step of the breadcrumb (chevron and "Overview", 44px touch target, no border or fill)',await page.evaluate(()=>{const b=document.querySelector('.crumb .bk'),r=b.getBoundingClientRect(),v=b.querySelector('svg'),sr=v.getBoundingClientRect(),c=getComputedStyle(b);
      return Math.round(r.height)===44&&r.width>=80&&parseFloat(c.borderTopWidth)===0&&c.backgroundColor==='rgba(0, 0, 0, 0)'&&Math.round(sr.width)===16&&v.querySelector('path').getAttribute('d')==='M14.5 5.5L8 12l6.5 6.5'&&b.textContent.trim()==='Overview'&&!!b.getAttribute('aria-label')}));
    await page.evaluate(()=>window.scrollTo(0,0));
    await page.tap('#crumb .pn-ns');check('session page (phone): the Note button reveals an input, focused',await until(page,()=>{const i=document.querySelector('#crumb .pn-ni');return !!i&&document.activeElement===i&&i.getBoundingClientRect().height>=40}));await page.keyboard.press('Escape');check('session page (phone): Esc closes it again',await until(page,()=>!document.querySelector('#crumb .pn-ni')));await sleep(200);
    await page.tap('#crumb .pn-name');check('session page (phone): tapping the name opens Rename',await until(page,()=>window.boardNames&&window.boardNames.isOpen()));await page.evaluate(()=>window.boardNames.close());await sleep(300);
    await page.tap('#sky');check('session page (phone): tapping the robot opens the terminal',await until(page,()=>document.querySelectorAll('.ctl-term').length>=1,null,5000));
    await page.evaluate(()=>{document.querySelectorAll('.ctl-term [data-a=x]').forEach(e=>e.click())});
    check('session page (phone): there is no prompt box anywhere on the session page',await page.evaluate(()=>!document.querySelector('.ctl-card input')&&![...document.querySelectorAll('input,textarea')].some(i=>i.offsetParent!==null&&/prompt/i.test(i.placeholder||''))));
    check('session page (phone): no page errors',errs.length===0,errs.join(' | '));await ctx.close();
  }finally{await browser.close();srv.kill();fs.rmSync(home,{recursive:true,force:true})}
  console.log(fails?`FAIL: ${fails} check(s)`:'OK: all board UI checks passed');process.exit(fails?1:0);
})().catch(e=>{console.error(e);process.exit(2)});
