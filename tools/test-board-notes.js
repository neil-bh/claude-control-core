#!/usr/bin/env node
// Session notes (board_notes.py, 0.33.0; Nell, 17 Nov: "a small note on a terminal session ... to remind myself at a
// glance what the session is doing or what my thinking is or what I want to do next"). Throwaway board (fake HOME,
// BOARD_NO_PUSH), demo data frozen in place, terminals stubbed: nothing touches a real session or real tmux.
// Proves: the routes are owner only, clean the text (one line, 280 characters, no control or bidi characters), keep
// it on disk mode 600, audit without the note's words, and refuse a save over a note changed on another screen;
// the owner sees the note on the row, card, robot label, focus mode and the terminal title bar, and can add, change
// and clear it from each place; a note is text, never HTML; a visitor's page has no notes at all.
// Needs remote-browser's playwright (RB=); prints SKIP and exits 0 without it. Screenshots go to OUT= when set.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP session notes: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP session notes: no cached Chromium');process.exit(0)}
const BOARD=process.env.BOARD||path.join(__dirname,'../server/bin/board');
const OUT=process.env.OUT||'';
const shot=(page,name)=>OUT?page.screenshot({path:path.join(OUT,name)}):null;
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||6000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(120)}return false}
(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','board-notes-'));
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const NOTES=path.join(home,'.local/state/claude-board/notes.json'),AUDIT=path.join(home,'audit.log');
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const srv=cp.spawn(BOARD,['--serve','127.0.0.1:'+port],{env:Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',CLAUDE_ACTIVITY_DIR:path.join(home,'act'),BOARD_CONTROL_AUDIT:AUDIT}),stdio:'ignore'});
  process.on('exit',()=>{for(const c of [srv])try{if(c)c.kill('SIGKILL')}catch(e){}});  // every exit path stops what this test started (a board left per selftest run, 18 Nov)
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<60;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  const OWNER={'Tailscale-User-Login':'owner@test'};
  const post=(p,b,who)=>fetch(base+p,{method:'POST',headers:Object.assign({'X-Board':'1','Content-Type':'application/json'},who===undefined?OWNER:who),body:JSON.stringify(b||{})}).then(async r=>{let j={};try{j=await r.json()}catch(e){}j.status=r.status;return j});
  const disk=()=>{try{return JSON.parse(fs.readFileSync(NOTES,'utf8'))}catch(e){return null}};
  const browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  try{
    /* ---------- the routes ---------- */
    check('a visitor cannot read notes (403)',(await post('/api/control/notes',{},{})).status===403);
    check('a visitor cannot write a note (403)',(await post('/api/control/note',{session:'demo-x',text:'hi'},{})).status===403);
    check('another Tailscale user cannot either (403)',(await post('/api/control/note',{session:'demo-x',text:'hi'},{'Tailscale-User-Login':'someone@else'})).status===403);
    let j=await post('/api/control/note',{session:'../etc',text:'x'});check('a bad session name is refused (400)',j.status===400,JSON.stringify(j));
    j=await post('/api/control/note',{session:'alpha',text:{a:1}});check('a note that is not text is refused (400)',j.status===400,JSON.stringify(j));
    j=await post('/api/control/note',{session:'alpha',text:'  Next:\tfix the\r\nlogin \u0007page‮  '});
    check('a note is saved as one clean line',j.ok&&j.note&&j.note.text==='Next: fix the login page',JSON.stringify(j));
    const at1=j.note.at;
    j=await post('/api/control/note',{session:'beta',text:'y'.repeat(400)});check('a long note is cut at 280 characters',j.ok&&j.note.text.length===280,j.note&&j.note.text.length);
    j=await post('/api/control/note',{session:'beta',text:'y'.repeat(5000)});check('an absurdly long one is refused (400)',j.status===400,j.status);
    j=await post('/api/control/notes',{});check('all notes come back to the owner',j.ok&&j.notes.alpha.text==='Next: fix the login page'&&j.notes.beta&&j.max===280,JSON.stringify(j).slice(0,200));
    check('notes live on this computer, readable by Nell only (mode 600)',disk()&&disk().alpha&&(fs.statSync(NOTES).mode&0o777)===0o600,(fs.statSync(NOTES).mode&0o777).toString(8));
    j=await post('/api/control/note',{session:'alpha',text:'mine',base:at1-5});
    check('saving over a note changed on another screen is refused (409) and says what it is now',j.status===409&&j.changed&&j.note&&j.note.text==='Next: fix the login page',JSON.stringify(j));
    j=await post('/api/control/note',{session:'alpha',text:'mine',base:at1-5,force:true});check('…unless told to (force)',j.ok&&j.note.text==='mine',JSON.stringify(j));
    check('each save gets a newer stamp',j.note.at>at1,j.note.at+' vs '+at1);
    j=await post('/api/control/note',{session:'beta',text:'   '});check('an empty note clears it',j.ok&&j.note===null&&!('beta' in disk()),JSON.stringify(disk()));
    const audit=fs.readFileSync(AUDIT,'utf8');
    check('notes are audited',/\tnote\talpha: \d+ chars -> 200/.test(audit)&&/\tnote\tbeta: 0 chars \(cleared\) -> 200/.test(audit),audit.split('\n').filter(l=>/\tnote\t/.test(l)).join(' | '));
    check('the audit log never holds the note\'s words',!/login page|mine/.test(audit));
    const st=await fetch(base+'/api/state?demo=1',{headers:OWNER}).then(r=>r.text());check('notes are never in the shared state a visitor reads',!/"mine"|login page/.test(st)&&!/note"\s*:\s*\{/.test(st));
    await post('/api/control/note',{session:'alpha',text:''});

    /* ---------- the page ---------- */
    for(const [label,opts] of [['desktop',{viewport:{width:1600,height:950}}],['phone',{viewport:{width:390,height:844},isMobile:true,hasTouch:true,deviceScaleFactor:2}]]){
      for(const owner of [true,false]){
        const ctx=await browser.newContext(Object.assign({extraHTTPHeaders:owner?OWNER:{}},opts));
        await ctx.route('**/term/**',r=>r.fulfill({status:200,contentType:'text/html',body:'<html><body></body></html>'}));
        let frozen=false;await ctx.route(/\/events(\?|$)/,r=>r.abort());await ctx.route(/\/api\/state(\?|$)/,r=>frozen?r.abort():r.continue());
        const page=await ctx.newPage();const errs=[];page.on('pageerror',e=>errs.push(e.message));
        await page.goto(base+'/?demo=1');await until(page,()=>!!window.boardApp);if(owner)await until(page,()=>!!(window.boardNotes&&window.boardControl));
        await sleep(1200);frozen=true;
        await page.evaluate(()=>{const S=JSON.parse(JSON.stringify(window.boardApp.state()));S.sessions.forEach((x,i)=>{x.state=i%2?'working':'idle';x.wait_what=''});window.boardApp.take(S)});await sleep(500);
        const tag=label+(owner?' owner: ':' visitor: ');
        const t0=await page.evaluate(()=>{const s=window.boardApp.state().sessions.find(x=>x.tmux);return s&&{id:s.id,t:String(s.tmux).split(':')[0],label:s.label}});
        if(!t0){check(tag+'the demo has a session with a terminal',false);await ctx.close();continue}
        if(!owner){
          await post('/api/control/note',{session:t0.t,text:'Visitor must not see this'});await page.evaluate(()=>window.boardApp.render());await sleep(400);
          const v=await page.evaluate(()=>({api:!!window.boardNotes,html:document.body.innerHTML.indexOf('Visitor must not see')>=0,un:document.querySelectorAll('.un,.unote,.ctl-term-note').length}));
          check(tag+'no notes anywhere on a visitor\'s page',!v.api&&!v.html&&v.un===0,JSON.stringify(v));
          await post('/api/control/note',{session:t0.t,text:''});check(tag+'no page errors',errs.length===0,errs.join(' | '));await ctx.close();continue}
        /* a note set elsewhere (the other screen) shows up here */
        await post('/api/control/note',{session:t0.t,text:'Next: <img src=x onerror="window.__xss=1"> check the logs & reply'});
        await page.evaluate(()=>window.boardNotes.reload());
        const listShown=await page.evaluate(()=>{const l=document.getElementById('listb');return !!l&&l.offsetParent!==null});
        if(listShown){
          check(tag+'the note shows on its row',await until(page,id=>{const r=document.querySelector('#listb .srow[data-id="'+id+'"] .un');return r&&/check the logs & reply/.test(r.textContent)},t0.id));
          check(tag+'as text, never HTML',await page.evaluate(()=>!document.querySelector('#listb img[src="x"]')&&!window.__xss));
          const fits=await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1);check(tag+'the list still fits the screen',fits);
          await shot(page,'notes-'+label+'-row.png');
        }
        check(tag+'the robot gets the note under its name',await until(page,()=>!!window.boardNotes.text(window.boardApp.state().sessions.find(x=>x.tmux)),null,15000)||await page.evaluate(()=>!!window.boardNotes.text(window.boardApp.state().sessions.find(x=>x.tmux))));
        /* focus mode */
        await page.evaluate(id=>window.boardFocus.open(id),t0.id);
        check(tag+'focus mode shows the note',await until(page,()=>{const b=document.querySelector('#focus .fx-note');return b&&/check the logs/.test(b.textContent)}));
        await shot(page,'notes-'+label+'-focus.png');
        await page.click('#focus .fx-note');
        check(tag+'tapping it there opens the note editor with the note in it',await until(page,()=>{const o=document.getElementById('notesheet');return o&&!o.hidden&&/check the logs/.test(o.querySelector('textarea').value)}));
        await sleep(350);const sheetFit=await page.evaluate(()=>{const d=document.querySelector('#notesheet .nt-dlg').getBoundingClientRect();return {l:d.left,r:d.right,b:d.bottom,w:innerWidth,h:innerHeight}});check(tag+'the editor fits the screen',sheetFit.l>=-1&&sheetFit.r<=sheetFit.w+1&&sheetFit.b<=sheetFit.h+1,JSON.stringify(sheetFit));
        const iw=await page.evaluate(()=>innerWidth);const btns=await page.evaluate(()=>[].map.call(document.querySelectorAll('#notesheet .nt-ft .nt-b:not([hidden])'),b=>{const r=b.getBoundingClientRect();return {t:b.textContent,l:r.left,r:r.right,w:r.width,fit:b.scrollWidth<=b.clientWidth+1}}));
        check(tag+'all its buttons are on screen, their words whole',btns.length>=3&&btns.every(b=>b.l>=0&&b.r<=iw+1&&b.w>=40&&b.fit),JSON.stringify(btns));
        check(tag+'focus mode gives the note the full width',await page.evaluate(()=>{const n=document.querySelector('#focus .fx-note');return !!n&&n.getBoundingClientRect().width>=innerWidth*0.8}));
        await shot(page,'notes-'+label+'-sheet.png');
        await page.fill('#notesheet textarea','Thinking: try the cache first');await page.keyboard.press('Enter');
        check(tag+'Enter saves it, on this computer',await (async()=>{for(let i=0;i<40;i++){const d=disk();if(d&&d[t0.t]&&d[t0.t].text==='Thinking: try the cache first')return true;await sleep(100)}return false})(),JSON.stringify(disk()));
        check(tag+'the editor closes and focus mode shows the new note',await until(page,()=>document.getElementById('notesheet').hidden&&/try the cache/.test(document.querySelector('#focus .fx-note').textContent)));
        await page.evaluate(()=>window.boardFocus.close());await sleep(400);
        /* the terminal title bar */
        await page.evaluate(t=>window.boardControl.term(t),t0.t);
        check(tag+'the terminal shows the note on a strip under its title bar, the full width',await until(page,t=>{const p=[].find.call(document.querySelectorAll('.ctl-term'),x=>x.dataset.s===t);const st=p&&p.querySelector('.ctl-term-nstrip'),b=p&&p.querySelector('.ctl-term-note');
          return st&&!st.hidden&&/try the cache/.test(st.textContent)&&st.querySelector('span').offsetWidth>150&&b&&b.classList.contains('has')},t0.t));
        const barFit=await page.evaluate(t=>{const p=[].find.call(document.querySelectorAll('.ctl-term'),x=>x.dataset.s===t),bar=p.querySelector('.ctl-term-bar'),x=p.querySelector('[data-a=x]').getBoundingClientRect();return x.right<=bar.getBoundingClientRect().right+1&&x.width>10},t0.t);
        check(tag+'the bar\'s own buttons are all still there (Close is not pushed off)',barFit);
        await shot(page,'notes-'+label+'-term.png');
        /* a change from the other screen while the editor is open: no silent overwrite */
        await page.evaluate(t=>{[].find.call(document.querySelectorAll('.ctl-term'),x=>x.dataset.s===t).querySelector('.ctl-term-note').click()},t0.t);
        check(tag+'tapping the bar\'s note opens the editor',await until(page,()=>!document.getElementById('notesheet').hidden));
        await post('/api/control/note',{session:t0.t,text:'Set on the laptop'});
        await page.fill('#notesheet textarea','Set on the phone');await page.click('#notesheet [data-n=save]');
        check(tag+'a note changed on another screen meanwhile is not overwritten: it says so',await until(page,()=>{const m=document.querySelector('#notesheet .nt-msg');return !m.hidden&&/another screen/.test(m.textContent)&&/Set on the laptop/.test(m.textContent)}));
        check(tag+'nothing was overwritten yet',disk()[t0.t].text==='Set on the laptop');
        check(tag+'saving again replaces it, deliberately',await (async()=>{for(let i=0;i<150;i++){if(i%20===0)await page.click('#notesheet [data-n=save]').catch(()=>{});if(disk()[t0.t].text==='Set on the phone')return true;await sleep(100)}return false})());
        check(tag+'the strip follows',await until(page,t=>/Set on the phone/.test([].find.call(document.querySelectorAll('.ctl-term'),x=>x.dataset.s===t).querySelector('.ctl-term-nstrip').textContent),t0.t));
        await page.evaluate(()=>{[].forEach.call(document.querySelectorAll('.ctl-term [data-a=x]'),b=>b.click())});await sleep(300);
        /* the row menu, then Clear */
        const items=await page.evaluate(id=>{const s=window.boardApp.state().sessions.find(x=>x.id===id);window.boardEnd.menu(s,60,60);return [].map.call(document.querySelectorAll('.es-menu button'),b=>b.textContent)},t0.id);
        check(tag+'the session menu (right-click, long press) offers the note',items.includes('Edit note…'),JSON.stringify(items));
        await sleep(250);await shot(page,'notes-'+label+'-menu.png');
        await page.evaluate(()=>{[].find.call(document.querySelectorAll('.es-menu button'),b=>b.dataset.m==='note').click()});
        check(tag+'which opens the editor',await until(page,()=>!document.getElementById('notesheet').hidden&&!document.querySelector('#notesheet [data-n=clear]').hidden));
        await page.click('#notesheet [data-n=clear]');
        check(tag+'Clear removes the note',await (async()=>{for(let i=0;i<40;i++){if(!(t0.t in disk()))return true;await sleep(100)}return false})());
        check(tag+'and it goes from the row and the focus line',await until(page,id=>!document.querySelector('#listb .srow[data-id="'+id+'"] .un'),t0.id));
        const items2=await page.evaluate(id=>{const s=window.boardApp.state().sessions.find(x=>x.id===id);window.boardEnd.menu(s,60,60);const r=[].map.call(document.querySelectorAll('.es-menu button'),b=>b.textContent);document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));return r},t0.id);
        check(tag+'with no note the menu says "Add a note"',items2.includes('Add a note…'),JSON.stringify(items2));
        await page.evaluate(()=>{const m=document.querySelector('.es-menu');if(m)m.hidden=true});
        /* Esc cancels without saving; the chips start a line */
        await page.evaluate(t=>window.boardNotes.edit(t),t0.t);await until(page,()=>!document.getElementById('notesheet').hidden);
        await page.click('#notesheet [data-p="Next: "]');
        check(tag+'a starter chip begins the line',await page.evaluate(()=>document.querySelector('#notesheet textarea').value==='Next: '));
        await page.keyboard.type('nothing');await page.keyboard.press('Escape');await sleep(300);
        check(tag+'Esc closes without saving',await page.evaluate(()=>document.getElementById('notesheet').hidden)&&!(t0.t in disk()));
        /* full cards (a project's own page): the note on the card and a Note button */
        await post('/api/control/note',{session:t0.t,text:'Card note here'});
        await page.goto(base+'/?demo=1&p='+encodeURIComponent((await page.evaluate(id=>window.boardApp.state().sessions.find(x=>x.id===id).project,t0.id))));frozen=false;
        await until(page,()=>!!(window.boardNotes&&window.boardNotes.loaded()));await sleep(800);
        check(tag+'a project\'s page shows the note in the header strip only, not again on its card',await until(page,()=>/Card note here/.test((document.querySelector('#crumb .pn-ns')||{}).textContent||'')&&!document.querySelector('.card .unote')));
        check(tag+'and the pinned row shows it as a thin one-line strip (<=28px, 12px text), tap to edit',await until(page,()=>{const n=document.querySelector('#crumb .pn-ns');if(!n||n.offsetParent===null||n.textContent.indexOf('Card note here')<0)return false;const h=n.getBoundingClientRect().height;return h<=28&&h>=20&&parseFloat(getComputedStyle(n.firstChild).fontSize)<=12.5&&!document.querySelector('#crumb .pn-ni')}));
        await shot(page,'notes-'+label+'-card.png');
        await page.addStyleTag({content:'.ctl-term{display:none!important}'});
        await page.click('#crumb .pn-ns');
        check(tag+'tapping the strip opens an inline input (focused, with the note), not the sheet',await until(page,()=>{const i=document.querySelector('#crumb .pn-ni');return !!i&&document.activeElement===i&&i.value==='Card note here'&&document.getElementById('notesheet').hidden}));
        await shot(page,'notes-'+label+'-inline.png');
        await page.keyboard.press('Escape');
        check(tag+'Esc closes it and keeps the note',await until(page,()=>!document.querySelector('#crumb .pn-ni')&&!!document.querySelector('#crumb .pn-ns'))&&disk()[t0.t].text==='Card note here');
        await page.click('#crumb .pn-ns');await until(page,()=>!!document.querySelector('#crumb .pn-ni'));
        await post('/api/control/note',{session:t0.t,text:'Set on the laptop'});
        await page.fill('#crumb .pn-ni','Set on the phone');await page.click('#crumb .pn-nbtn.go');
        check(tag+'a note changed on another screen meanwhile is not overwritten: the inline editor says so',await until(page,()=>{const m=document.querySelector('#crumb .pn-nm');return !!m&&/another screen/.test(m.textContent)&&/Set on the laptop/.test(m.textContent)})&&disk()[t0.t].text==='Set on the laptop');
        await page.click('#crumb .pn-nbtn.go');
        check(tag+'saving again replaces it, deliberately, and the strip follows',await until(page,()=>/Set on the phone/.test((document.querySelector('#crumb .pn-ns')||{}).textContent||'')&&!document.querySelector('#crumb .pn-ni'))&&disk()[t0.t].text==='Set on the phone');
        await page.click('#crumb .pn-ns');await until(page,()=>!!document.querySelector('#crumb .pn-ni'));await page.fill('#crumb .pn-ni','');await page.keyboard.press('Enter');
        check(tag+'saving it empty clears the note and the strip reads Add a note',await until(page,()=>!!document.querySelector('#crumb .pn-ns.empty')&&!document.querySelector('#crumb .pn-ni'))&&!(t0.t in disk()));
        await post('/api/control/note',{session:t0.t,text:''});
        check(tag+'no page errors',errs.length===0,errs.join(' | '));
        await ctx.close();
      }
    }
  }finally{await browser.close();srv.kill();fs.rmSync(home,{recursive:true,force:true})}
  console.log(fails?'FAIL: '+fails+' session note check(s)':'OK: all session note checks passed');process.exit(fails?1:0)
})().catch(e=>{console.error(e);process.exit(1)});
