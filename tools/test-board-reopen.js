#!/usr/bin/env node
// Browser test for reopening a session that was closed from the board (Nell, 18 Nov: "sometimes I'm left at the
// server prompt rather than taken into the resumed claude cli session"). End types /exit: Claude quits, its tmux
// session and shell stay. Throwaway board, fake HOME; `tmux`, `projid` and `claude-session` are stubs on its PATH
// (the stub tmux reports zz-ended with only bash in its pane, zz-live running claude), and the web terminal is
// stubbed in the browser, so no real tmux session is ever touched.
// Proves: the Open picker calls an ended session "ended · resumes it", not "running", and clicking it runs ensure
// before the terminal opens; a terminal opened from anywhere else (a session card, the menu) runs ensure first and
// attaches only once it answers, showing "Resuming…" meanwhile; a running session does not wait; a non-project tmux
// session still opens (ensure refused); fronting an open panel runs nothing; End closing a session closes its panel.
// Needs remote-browser's playwright (RB=); prints SKIP and exits 0 without it.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP reopen UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP reopen UI: no cached Chromium');process.exit(0)}
const BOARD=process.env.BOARD||path.join(__dirname,'../server/bin/board');
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||6000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(100)}return false}
const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','board-reopen-'));
let srv=null,browser=null;
// every exit path stops the board it started (a leaked `board --serve` per run is how selftest leaked, 18 Nov)
function cleanup(){try{if(srv&&srv.exitCode===null)srv.kill('SIGKILL')}catch(e){}try{fs.rmSync(home,{recursive:true,force:true})}catch(e){}}
process.on('exit',cleanup);for(const sg of ['SIGINT','SIGTERM','SIGHUP'])process.on(sg,()=>{cleanup();process.exit(130)});
const ELOG=path.join(home,'ensure.log');
const stub=(n,body)=>{fs.writeFileSync(path.join(home,'.local/bin',n),'#!/bin/sh\n'+body);fs.chmodSync(path.join(home,'.local/bin',n),0o755)};
(async()=>{
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});fs.mkdirSync(path.join(home,'.local/bin'),{recursive:true});
  // the board puts $HOME/.local/bin first on its PATH, so these stubs win over the real commands
  stub('tmux','case "$*" in *list-panes*-a*) printf "zz-ended\\tbash\\nzz-live\\tclaude\\nplain-tmux\\tbash\\n";; *) exit 1;; esac\n');
  stub('projid','[ "$1" = list ] && echo "zz-ended zz-live zz-off"\n');
  stub('claude-session','echo "start $2 $(date +%s%3N)" >> "'+ELOG+'"\ncase "$2" in\n'+
    '  zz-ended) sleep 1.5; echo "done $2 $(date +%s%3N)" >> "'+ELOG+'"; echo \'{"project":"zz-ended","ok":true,"action":"relaunched","alive":true}\';;\n'+
    '  zz-live) echo "done $2 $(date +%s%3N)" >> "'+ELOG+'"; echo \'{"project":"zz-live","ok":true,"action":"alive","alive":true}\';;\n'+
    '  *) echo "done $2 $(date +%s%3N)" >> "'+ELOG+'"; echo \'{"ok":false,"error":"unknown project"}\'; exit 1;;\nesac\n');
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  srv=cp.spawn(BOARD,['--serve','127.0.0.1:'+port],{env:Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',CLAUDE_ACTIVITY_DIR:path.join(home,'act'),BOARD_CONTROL_AUDIT:path.join(home,'audit.log')}),stdio:'ignore'});
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<100;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  const ctx=await browser.newContext({extraHTTPHeaders:{'Tailscale-User-Login':'owner@test'},viewport:{width:1500,height:900}});
  const attached=[];  // [session, ms] each time a terminal iframe asks for the web terminal
  await ctx.route('**/term/**',r=>{attached.push([new URL(r.request().url()).searchParams.get('arg'),Date.now()]);r.fulfill({status:200,contentType:'text/html',body:'<html><body></body></html>'})});
  await ctx.route(/\/events(\?|$)/,r=>r.abort());
  const page=await ctx.newPage();const errs=[];page.on('pageerror',e=>errs.push(e.message));
  const elog=()=>{try{return fs.readFileSync(ELOG,'utf8').trim().split('\n').filter(Boolean).map(l=>l.split(' '))}catch(e){return []}};
  const starts=s=>elog().filter(l=>l[0]==='start'&&l[1]===s);
  const done=s=>{const d=elog().filter(l=>l[0]==='done'&&l[1]===s);return d.length?+d[d.length-1][2]:0};
  const att=s=>attached.filter(a=>a[0]===s);
  const src=s=>page.evaluate(s=>{const p=document.querySelector('.ctl-term[data-s="'+s+'"]');if(!p)return null;const f=p.querySelector('iframe');return {src:f.getAttribute('src')||'',resuming:p.classList.contains('resuming'),label:(p.querySelector('.ctl-rpend')||{}).textContent||''}},s);
  try{
    await page.goto(base+'/');
    check('the owner gets the controls',await until(page,()=>!!(window.boardControl&&window.boardTerm),null,20000));
    // 1. the Open picker
    await page.click('#ctl-adhoc');
    check('the picker lists the projects',await until(page,()=>document.querySelectorAll('.ctl-proj').length>=3,null,10000));
    const labels=await page.evaluate(()=>{const o={};document.querySelectorAll('.ctl-proj').forEach(b=>{const n=b.querySelector('span');o[n.firstChild.textContent]=n.querySelector('small').textContent});return o});
    check('picker: an ended session (tmux + bash, no Claude) is not called running',labels['zz-ended']&&!/running/.test(labels['zz-ended'].replace('not running','')),JSON.stringify(labels));
    const shape=await page.evaluate(()=>({th:[].map.call(document.querySelectorAll('.ctl-th span,.ctl-th button'),x=>x.textContent.replace(/ [\u25b2\u25bc]/,'')).join('|'),tiles:document.querySelectorAll('.ctl-proj i.pic').length,cells:document.querySelectorAll('.ctl-proj')[0].querySelectorAll('.pm .pc').length,sort:document.querySelectorAll('.ctl-sort button').length,count:document.querySelector('.ctl-count').textContent}));
    check('picker: a table header, one icon tile and four cells per row, a sort toggle and a count',shape.th==='|Session|Template|GitHub|Started|Last active'&&shape.tiles>=3&&shape.cells===4&&shape.sort===5&&/sessions/.test(shape.count),JSON.stringify(shape));
    check('picker: it reads "ended · resumes it"',labels['zz-ended']==='ended · resumes it',JSON.stringify(labels));
    check('picker: a session with Claude in it reads running',labels['zz-live']==='running',JSON.stringify(labels));
    check('picker: no tmux session reads "not running · starts it"',labels['zz-off']==='not running · starts it',JSON.stringify(labels));
    await page.evaluate(()=>{[].slice.call(document.querySelectorAll('.ctl-proj')).filter(b=>b.querySelector('span').firstChild.textContent==='zz-ended')[0].click()});
    check('picker: clicking the ended session runs ensure for it',await until(page,()=>!!document.querySelector('.ctl-term[data-s="zz-ended"] iframe[src]'),null,8000)&&starts('zz-ended').length===1,JSON.stringify(elog()));
    const a1=att('zz-ended');
    check('picker: the terminal attaches only after ensure answered',a1.length===1&&done('zz-ended')&&a1[0][1]>=done('zz-ended'),JSON.stringify({a1,done:done('zz-ended')}));
    check('picker: ensure ran once, not again by the panel',starts('zz-ended').length===1,JSON.stringify(elog()));
    // 2. End closes the session: its panel goes, so the next open is a new panel that resumes Claude
    await page.evaluate(()=>document.dispatchEvent(new CustomEvent('board:session-ended',{detail:{session:'zz-ended'}})));
    check('a session End confirmed closed has its terminal panel closed',await until(page,()=>!document.querySelector('.ctl-term[data-s="zz-ended"]')));
    // 3. a terminal opened from a session card / the menu (boardControl.term) for the ended session
    const t0=Date.now();await page.evaluate(()=>window.boardControl.term('zz-ended'));
    await sleep(300);
    const mid=await src('zz-ended');
    check('card: the new panel shows "Resuming…" and is not attached yet',mid&&mid.resuming&&!mid.src&&/Resuming/.test(mid.label),JSON.stringify(mid));
    check('card: ensure was called for it',starts('zz-ended').length===2,JSON.stringify(elog()));
    check('card: then it attaches, after ensure answered',await until(page,()=>{const f=document.querySelector('.ctl-term[data-s="zz-ended"] iframe');return f&&f.getAttribute('src')},null,8000));
    const a2=att('zz-ended');await sleep(200);const end2=await src('zz-ended');
    check('card: attach came after the relaunch finished',a2.length===2&&a2[1][1]>=done('zz-ended')&&a2[1][1]-t0>=1400,JSON.stringify({a2,done:done('zz-ended'),t0}));
    check('card: "Resuming…" is gone once attached',end2&&!end2.resuming,JSON.stringify(end2));
    // 4. a running session does not wait
    const t1=Date.now();await page.evaluate(()=>window.boardControl.term('zz-live'));
    check('running: attaches at once (ensure answers alive)',await until(page,()=>{const f=document.querySelector('.ctl-term[data-s="zz-live"] iframe');return f&&f.getAttribute('src')},null,3000)&&att('zz-live').length===1&&att('zz-live')[0][1]-t1<1200,JSON.stringify({att:att('zz-live'),t1}));
    check('running: ensure was asked and said alive (nothing relaunched)',starts('zz-live').length===1);
    // 5. fronting an open panel runs nothing
    await page.evaluate(()=>window.boardControl.term('zz-live'));await sleep(400);
    check('fronting an open panel runs no ensure and no new attach',starts('zz-live').length===1&&att('zz-live').length===1,JSON.stringify({e:starts('zz-live'),a:att('zz-live')}));
    // 6. not a project: ensure refuses, the terminal opens anyway (as before)
    await page.evaluate(()=>window.boardControl.term('plain-tmux'));
    check('not a project: ensure refused, the terminal still opens',await until(page,()=>{const f=document.querySelector('.ctl-term[data-s="plain-tmux"] iframe');return f&&f.getAttribute('src')},null,4000)&&starts('plain-tmux').length===1&&att('plain-tmux').length===1);
    check('no page errors',errs.length===0,errs.join(' | '));
  }finally{try{await browser.close()}catch(e){}}
  console.log(fails?`FAIL: ${fails} check(s)`:'OK: all reopen checks passed');process.exit(fails?1:0);
})().catch(e=>{console.error(e);try{browser&&browser.close()}catch(x){}process.exit(2)});
