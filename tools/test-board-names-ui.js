#!/usr/bin/env node
// Browser test (0.99.0): session display names. Throwaway board (fake HOME, own names file, demo data; no real tmux or project).
// Proves: every session row shows its tmux session name by default; right-click a row -> "Rename…" opens the sheet, which says what it
// does not rename; Save shows the new name in the row at once and on the next snapshot, and the session's id/tmux name do not change;
// a session's own page has a Rename button; "Use the tmux name" goes back; "Reset every session…" (confirmed) clears all;
// a name is shown as text, never as markup; a visitor's page has no Rename.
// Needs remote-browser's playwright (RB=); prints SKIP and exits 0 without it.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP names UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP names UI: no cached Chromium');process.exit(0)}
const BOARD=process.env.BOARD||path.join(__dirname,'../server/bin/board');
let fails=0;const check=(n,c,x)=>{console.log((c?'  PASS ':'  FAIL ')+n+(x&&!c?'  ('+(typeof x==='string'?x:JSON.stringify(x))+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||8000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(100)}return false}
const tmp=process.env.TMPDIR||'/tmp';
const home=fs.mkdtempSync(path.join(tmp,'board-namesui-'));
let srv=null,browser=null;
function cleanup(){try{if(srv&&srv.exitCode===null)srv.kill('SIGKILL')}catch(e){}try{fs.rmSync(home,{recursive:true,force:true})}catch(e){}}
process.on('exit',cleanup);for(const sg of ['SIGINT','SIGTERM','SIGHUP'])process.on(sg,()=>{cleanup();process.exit(130)});
const H={'Tailscale-User-Login':'owner@test'};

(async()=>{
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  srv=cp.spawn(BOARD,['--serve','127.0.0.1:'+port],{env:Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',BOARD_USAGE_SAMPLER:'0',BOARD_AUTH_DIR:path.join(home,'auth'),BOARD_CONFIG_DIR:path.join(home,'cfg'),BOARD_TTYD:'127.0.0.1:1',BOARD_NAMES_FILE:path.join(home,'names.json'),CLAUDE_ACTIVITY_DIR:path.join(home,'act')}),stdio:'ignore'});
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<100;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  const ctx=await browser.newContext({extraHTTPHeaders:H,viewport:{width:1440,height:900}});
  await ctx.route(/\/events(\?|$)/,r=>r.abort());await ctx.route('**/term/**',r=>r.abort());
  const page=await ctx.newPage();const errs=[];page.on('pageerror',e=>errs.push(e.message));
  await page.goto(base+'/?demo=1',{waitUntil:'domcontentloaded'});
  await until(page,()=>window.boardApp&&window.boardApp.state().sessions.length>2&&window.boardNames&&window.boardControl);
  const first=await page.evaluate(()=>{const s=window.boardApp.state().sessions[0];return {id:s.id,tmux:String(s.tmux).split(':')[0],project:s.project,display:s.display,label:s.label}});
  check('default: the display name is the tmux session name',first.display===first.tmux&&first.label.endsWith(first.tmux),first);
  check('no session has an empty name',await page.evaluate(()=>window.boardApp.state().sessions.every(s=>s.display&&s.label.trim().length>2)));
  // 0.106.0: ONE name everywhere. Before any rename, the same session reads the same in the Sessions list, the Live feed, the timeline,
  // the palette's rows and (below, usage-ui) Usage; a group session reads "MG › director", never its raw id.
  const same=()=>{const A=window.boardApp,S=A.state(),out=[];S.sessions.forEach(s=>{const n=A.nm(s),row=document.querySelector('#listb .srow[data-id="'+s.id.replace(/"/g,'')+'"]'),feed=[...document.querySelectorAll('#feed a.p[data-p="'+s.project+'"]')];
      if(!row||row.textContent.indexOf(n)<0)out.push('list:'+s.project+'!='+n);feed.forEach(a=>{if(a.textContent!==n)out.push('feed:'+a.textContent+'!='+n)})});return out};
  check('before a rename: Sessions and Live feed name every session the same (feed rows seen: '+await page.evaluate(()=>document.querySelectorAll('#feed a.p').length)+')',await until(page,()=>document.querySelectorAll('#feed a.p').length>3)&&(await page.evaluate(same)).length===0,await page.evaluate(same));
  check('a group session reads "MG \u203a director" in the feed, not my-game--director',await page.evaluate(()=>{const a=[...document.querySelectorAll('#feed a.p')].filter(x=>x.dataset.p==='my-game--director');return a.length>0&&a.every(x=>x.textContent==='MG \u203a director')}));
  check('and the palette rows say the same',await page.evaluate(async()=>{window.boardPalette.open();await new Promise(r=>setTimeout(r,300));const t=[...document.querySelectorAll('#pal .pi .pt b')].map(b=>b.textContent);window.boardPalette.close&&window.boardPalette.close();return t.indexOf('MG \u203a director')>=0&&t.indexOf('my-game--director')<0}));
  const rowSel='#listb .srow[data-id="'+first.id+'"]';
  await page.waitForSelector(rowSel);
  await page.dispatchEvent(rowSel,'contextmenu',{clientX:300,clientY:300,bubbles:true,cancelable:true});
  await page.waitForSelector('.es-menu [data-m=rename]',{timeout:4000});
  check('the row menu has Rename…',true);
  await page.evaluate(()=>document.querySelector('.es-menu [data-m=rename]').click());
  await page.waitForSelector('#namesheet:not([hidden])',{timeout:4000});
  const sheet=await page.evaluate(()=>document.getElementById('namesheet').textContent);
  check('the sheet says only the display name changes',/Only the display name changes/.test(sheet),sheet.slice(0,200));
  await page.fill('#namesheet .rn-in','Sam <b>game</b>');
  await page.click('#namesheet [data-r=save]');
  await until(page,()=>document.getElementById('namesheet').hidden);
  check('saved: the row shows the new name at once, as text',await until(page,(id)=>{const r=document.querySelector('#listb .srow[data-id="'+id+'"]');return r&&r.textContent.indexOf('Sam <b>game</b>')>=0&&!r.querySelector('b.x')},first.id,5000));
  const after=await page.evaluate(()=>{const s=window.boardApp.state().sessions[0];return {id:s.id,tmux:s.tmux,project:s.project,display:s.display,renamed:s.renamed}});
  check('id, project and tmux name did not change',after.id===first.id&&after.project===first.project&&String(after.tmux).split(':')[0]===first.tmux&&after.renamed,after);
  check('after the rename: the Live feed shows the new name for that session too, at once (as text)',await until(page,(pr)=>{const a=[...document.querySelectorAll('#feed a.p[data-p="'+pr+'"]')];return a.every(x=>x.textContent==='Sam <b>game</b>')&&!document.querySelector('#feed b.x')},first.project,5000));
  check('and a session with many feed rows (MG \u203a director) follows a rename in every row, on the board:names event',await page.evaluate(async()=>{const A=window.boardApp,s=A.state().sessions.filter(x=>x.project==='my-game--director')[0],before=document.querySelectorAll('#feed a.p[data-p="my-game--director"]').length;s.display='Zed Team';s.renamed=true;s.label=s.label.slice(0,2)+'Zed Team';document.dispatchEvent(new CustomEvent('board:names',{detail:{session:s.tmux}}));A.render();await new Promise(r=>setTimeout(r,300));
    const a=[...document.querySelectorAll('#feed a.p[data-p="my-game--director"]')],ok=before>0&&a.length>0&&a.every(x=>x.textContent==='Zed Team');s.display=s.tmux;s.renamed=false;s.label=s.label.slice(0,2)+s.tmux;return ok}));
  check('after the rename: the timeline, the palette and the feed agree with the Sessions list',await page.evaluate(async()=>{const A=window.boardApp,s=A.state().sessions[0];window.boardPalette.open();await new Promise(r=>setTimeout(r,300));const t=[...document.querySelectorAll('#pal .pi .pt b')].map(b=>b.textContent);window.boardPalette.close&&window.boardPalette.close();return A.nm(s)==='Sam <b>game</b>'&&t.indexOf('Sam <b>game</b>')>=0&&A.nameOfProject(s.project)==='Sam <b>game</b>'&&A.nameOfProject('my-game--gone')==='MG \u203a gone'}));
  check('the server holds it',(await (await fetch(base+'/api/control/session-names',{method:'POST',headers:Object.assign({'Content-Type':'application/json','X-Board':'1'},H),body:'{}'})).json()).names[first.tmux].name==='Sam <b>game</b>');
  // a session's own page: Rename button; the title follows the name
  await page.goto(base+'/?demo=1&p='+encodeURIComponent(first.project),{waitUntil:'domcontentloaded'});
  await until(page,()=>window.boardNames&&window.boardControl&&document.querySelector('#crumb .pn-name'));
  check('a session\'s own page has a Rename button',await until(page,()=>!!document.querySelector('#crumb .pn-name'),0,5000));
  check('the template diamond sits before the name, small (<=16px), with no chip text',await page.evaluate(()=>{const t=document.querySelector('#crumb .pn-tpl .tm'),n=document.querySelector('#crumb .pn-name');return !!t&&!!n&&t.getBoundingClientRect().width<=16&&t.getBoundingClientRect().right<=n.getBoundingClientRect().left+1&&document.querySelector('#crumb .pn-tpl').textContent.trim()===''}));
  check('and its heading uses the new name',await page.evaluate(()=>document.getElementById('crumbl').textContent.indexOf('Sam <b>game</b>')>=0||document.body.textContent.indexOf('Sam <b>game</b>')>=0));
  await page.click('#crumb .pn-name');
  await page.waitForSelector('#namesheet:not([hidden])');
  check('the sheet opens with the current name',await page.evaluate(()=>document.querySelector('#namesheet .rn-in').value==='Sam <b>game</b>'));
  await page.click('#namesheet [data-r=default]');
  check('"Use the tmux name" goes back',await until(page,(t)=>{const s=window.boardApp.state().sessions.find(x=>String(x.tmux).split(':')[0]===t);return s&&!s.renamed&&s.display===t},first.tmux,5000));
  // reset all
  await page.evaluate(async()=>{for(const s of window.boardApp.state().sessions.slice(0,2)){await fetch('/api/control/session-name',{method:'POST',headers:{'X-Board':'1','Content-Type':'application/json'},body:JSON.stringify({session:String(s.tmux).split(':')[0],name:'X '+s.project})})}});
  await sleep(2600);
  await page.evaluate(()=>window.boardNames.edit(window.boardApp.state().sessions[0].tmux));
  await page.waitForSelector('#namesheet:not([hidden])');
  await page.click('#namesheet [data-r=all]');
  await page.waitForSelector('[data-y]',{timeout:4000});
  await page.evaluate(()=>document.querySelector('[data-y]').click());
  await sleep(800);
  check('reset all: nothing is renamed any more',await until(page,()=>window.boardApp.state().sessions.every(s=>!s.renamed),0,6000));
  const names=(await (await fetch(base+'/api/control/session-names',{method:'POST',headers:Object.assign({'Content-Type':'application/json','X-Board':'1'},H),body:'{}'})).json()).names;
  check('and the server file is empty',Object.keys(names).length===0,names);
  // a visitor has no Rename
  const v=await browser.newContext({extraHTTPHeaders:{'Tailscale-User-Login':'x@y'},viewport:{width:1440,height:900}});
  const vp=await v.newPage();await vp.route(/\/events(\?|$)/,r=>r.abort());await vp.goto(base+'/?demo=1',{waitUntil:'domcontentloaded'});await sleep(1500);
  check('a visitor\'s page has no rename sheet',await vp.evaluate(()=>!document.getElementById('namesheet')&&!window.boardNames));
  check('no script errors',errs.length===0,errs);
  await browser.close();
  console.log(fails?fails+' FAILED':'OK');process.exit(fails?1:0)
})().catch(e=>{console.log('  FAIL names UI crashed: '+(e&&e.stack||e));try{browser&&browser.close()}catch(x){}process.exit(1)});
