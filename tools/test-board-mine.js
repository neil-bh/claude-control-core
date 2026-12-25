#!/usr/bin/env node
// Browser test for the terminal panel on Nell's screens: his own messages in the History view (17 Nov: "the 'you' badge is so
// small"). A throwaway board and ttyd on a private tmux server (Nell's tmux is never touched); the history
// Also: on a phone the title bar keeps its buttons at the right edge with Close last, inside the panel.
// reply is stubbed with a conversation shaped exactly as board_control.history() writes it as text: since 0.42.0 that is
// the fallback (a page that did not ask for the chat view); the chat itself is tools/test-board-history-chat.js.
// Proves: his picture is drawn at a readable size (it was about 11px), his message (all its lines and its
// attached picture) sits in one tinted block, the wrapped lines line up under his text, and Claude's reply
// stays outside the block.
// Needs remote-browser's playwright (RB=), ttyd and tmux; prints SKIP and exits 0 without them.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net'),http=require('http');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP mine UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP mine UI: no cached Chromium');process.exit(0)}
for(const b of ['ttyd','tmux','python3']){try{cp.execFileSync('which',[b],{stdio:'ignore'})}catch(e){console.log('  SKIP mine UI: no '+b);process.exit(0)}}
const BOARD=process.env.BOARD||path.join(__dirname,'../server/bin/board');
const OUT=process.env.OUT||'';
const shot=(page,name)=>OUT?page.screenshot({path:path.join(OUT,name)}):null;
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||6000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(120)}return false}
async function untilN(fn,ms){const end=Date.now()+(ms||6000);while(Date.now()<end){const v=fn();if(v)return v;await sleep(120)}return fn()}
const freePort=()=>new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
// a pane that just sits there, like an idle Claude
const FAKE='import time,sys\nprint("\\u23fa Ready when you are.")\nsys.stdout.flush()\ntime.sleep(3600)\n';
(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','board-mine-'));
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});fs.mkdirSync(path.join(home,'.config/claude-board'),{recursive:true});
  fs.writeFileSync(path.join(home,'.config/claude-board/avatar.png'),process.env.AVATAR?fs.readFileSync(process.env.AVATAR):Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==','base64'));fs.mkdirSync(path.join(home,'projects/claude-bridge/inbox'),{recursive:true});
  const sock='board-mine-test-'+process.pid, tmux=(...a)=>cp.execFileSync('tmux',['-L',sock,'-f','/dev/null',...a],{stdio:['ignore','pipe','ignore']}).toString();
  const fake=path.join(home,'fake_claude.py');fs.writeFileSync(fake,FAKE);
  const BOX='zz-mine-box',MENU='zz-attach-menu',boxLog=path.join(home,'box.log'),menuLog=path.join(home,'menu.log');
  const wrap=path.join(home,'attach.sh');fs.writeFileSync(wrap,'#!/bin/sh\nexec tmux -L '+sock+' attach-session -t "=$1"\n',{mode:0o755});
  let srv,ttyd,prox,browser;
  const lines=f=>{try{return fs.readFileSync(f,'utf8').split('\n').filter(Boolean).map(l=>JSON.parse(l))}catch(e){return []}};
  try{
    tmux('new-session','-d','-s',BOX,'-x','110','-y','30','python3',fake,boxLog,'box');
    tmux('set-option','-g','status','off');
    const [bport,tport,pport]=[await freePort(),await freePort(),await freePort()];
    // the board looks sessions up with tmux: point it at an empty tmux dir so it cannot even read Nell's server
    const benv=Object.assign({},process.env);delete benv.TMUX;delete benv.TMUX_PANE;const tenv=Object.assign({},benv);fs.mkdirSync(path.join(home,'tmuxdir'));
    srv=cp.spawn(BOARD,['--serve','127.0.0.1:'+bport],{env:Object.assign(benv,{TMUX_TMPDIR:path.join(home,'tmuxdir'),HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',CLAUDE_ACTIVITY_DIR:path.join(home,'act'),BOARD_CONTROL_AUDIT:path.join(home,'audit.log')}),stdio:'ignore'});
    process.on('exit',()=>{for(const c of [srv])try{if(c)c.kill('SIGKILL')}catch(e){}});  // every exit path stops what this test started (a board left per selftest run, 18 Nov)
    ttyd=cp.spawn('ttyd',['-i','127.0.0.1','-p',String(tport),'-W','-a','-b','/term','-t','disableLeaveAlert=true',wrap],{stdio:'ignore',env:tenv});
    process.on('exit',()=>{for(const c of [ttyd])try{if(c)c.kill('SIGKILL')}catch(e){}});  // every exit path stops what this test started (a board left per selftest run, 18 Nov)
    // one origin, as tailscale serve gives the real board: /term -> ttyd (and its websocket), the rest -> the board
    const to=u=>u.startsWith('/term')?tport:bport;
    prox=http.createServer((q,r)=>{const u=http.request({host:'127.0.0.1',port:to(q.url),path:q.url,method:q.method,headers:q.headers},x=>{r.writeHead(x.statusCode,x.headers);x.pipe(r)});u.on('error',()=>{try{r.writeHead(502);r.end()}catch(e){}});q.pipe(u)});
    prox.on('upgrade',(q,s,head)=>{const c=net.connect(to(q.url),'127.0.0.1',()=>{c.write(q.method+' '+q.url+' HTTP/1.1\r\n'+Object.entries(q.headers).map(([k,v])=>k+': '+v).join('\r\n')+'\r\n\r\n');if(head&&head.length)c.write(head);s.pipe(c).pipe(s)});c.on('error',()=>s.destroy());s.on('error',()=>c.destroy())});
    await new Promise(r=>prox.listen(pport,'127.0.0.1',r));
    const base='http://127.0.0.1:'+pport;
    for(let i=0;i<60;i++){try{await fetch('http://127.0.0.1:'+bport+'/api/control/whoami');await fetch('http://127.0.0.1:'+tport+'/term/');break}catch(e){await sleep(200)}}
    browser=await require('./lib/pw-shared').launch(chromium,findChromium);
    const ctx=await browser.newContext({viewport:{width:1400,height:900},extraHTTPHeaders:{'Tailscale-User-Login':'owner@test'}});
    const E='\x1b[',R='\x1b[0m',U=E+'1;38;2;236;138;99m',T=Math.floor(Date.now()/1000);
    const text=['\x1b]7770;'+T+'\x07'+U+'\u276f '+R+E+'1mcan you improve the clarity of the you badge in the terminal history window, it is so small'+R,
      U+'  '+R+E+'1mand a second line of the same message'+R,'  \x1b]7771;0123abcd\x07','',
      '\u23fa Yes. I will make the picture bigger.','  \u23bf  done'].join('\n');
    await ctx.route('**/api/control/history',r=>r.fulfill({status:200,contentType:'application/json',body:JSON.stringify({ok:true,src:'conversation',text:text,at:T})}));
    const page=await ctx.newPage();const errs=[];page.on('pageerror',e=>errs.push(e.message));
    await page.goto(base+'/');await until(page,()=>!!window.boardTerm,null,10000);
    const P='.ctl-term[data-s="'+BOX+'"]';
    await page.evaluate(s=>window.boardTerm.open(s),BOX);
    await page.waitForSelector('.ctl-term iframe[title="Terminal: '+BOX+'"]');
    await page.evaluate(s=>{[].forEach.call(document.querySelectorAll('.ctl-term'),p=>{if(p.querySelector('iframe[title="Terminal: '+s+'"]'))p.dataset.s=s})},BOX);
    await sleep(1500);
    await page.click(P+' button[data-a="more"]');await page.click(P+' button[data-a="hist"]');
    check('history opens',await until(page,P=>{const h=document.querySelector(P+' .ctl-term-hist');return h&&h.classList.contains('on')&&!h.classList.contains('loading')&&h.querySelector('.ln')},P,8000));
    await sleep(400);
    const r=await page.evaluate(P=>{const h=document.querySelector(P+' .ctl-term-hist'),me=h.querySelector('.me'),ls=[].slice.call(h.querySelectorAll('pre > .ln'));
      const txtLeft=(ln,skip)=>{const w=document.createTreeWalker(ln,NodeFilter.SHOW_TEXT);let n;while((n=w.nextNode())){const s=n.data;let i=0;while(i<s.length&&s[i]===' ')i++;if(i<s.length){const rg=document.createRange();rg.setStart(n,i);rg.setEnd(n,i+1);return rg.getBoundingClientRect().left}}return null};
      const mine=ls.filter(l=>l.classList.contains('mine'));const reply=ls.find(l=>/Yes\. I will/.test(l.textContent));
      const mr=me&&me.getBoundingClientRect();
      return {me:!!me,w:mr&&mr.width,h:mr&&mr.height,n:mine.length,first:mine[0]&&!mine[0].classList.contains('more'),end:mine.length&&mine[mine.length-1].classList.contains('end'),
        thumb:mine.some(l=>l.querySelector('.thumb')),replyMine:reply?reply.classList.contains('mine'):null,
        l1:mine[0]&&txtLeft(mine[0]),l2:mine[1]&&txtLeft(mine[1]),thumbLeft:(h.querySelector('.thumb')||{getBoundingClientRect:()=>({left:0})}).getBoundingClientRect().left,
        bg:mine[0]&&getComputedStyle(mine[0]).backgroundColor}},P);
    check('his picture is shown',r.me);
    check('his picture is at least 24px (it was about 11px)',r.w>=24&&r.h>=24,JSON.stringify(r));
    check('his message, its second line and its picture form one block',r.n===3&&r.first&&r.end&&r.thumb,JSON.stringify(r));
    check('the block is tinted',r.bg&&r.bg!=='rgba(0, 0, 0, 0)',r.bg);
    check('the second line lines up under his text',r.l1!=null&&Math.abs(r.l1-r.l2)<=2,JSON.stringify(r));
    check('the picture lines up under his text',Math.abs(r.l1-r.thumbLeft)<=2,JSON.stringify(r));
    check("Claude's reply stays outside the block",r.replyMine===false,JSON.stringify(r));
    await shot(page,'mine-history.png');
    check('no page errors',errs.length===0,errs.join(' | '));
    await ctx.close();
    // the title bar on a phone (17 Nov): like a normal window, its buttons sit at the right edge with Close last,
    // all inside the panel (0.28's sheet style 'ovl' had leaked onto the phone panel and pushed Close off screen)
    for(const vp of [{width:390,height:844},{width:320,height:700}]){
      const pc=await browser.newContext({viewport:vp,isMobile:true,hasTouch:true,deviceScaleFactor:2,extraHTTPHeaders:{'Tailscale-User-Login':'owner@test'}});
      const pp=await pc.newPage();const perr=[];pp.on('pageerror',e=>perr.push(e.message));
      await pp.goto(base+'/');await until(pp,()=>!!window.boardTerm,null,10000);
      await pp.evaluate(s=>window.boardTerm.open(s),BOX);await pp.waitForSelector('.ctl-term .ctl-term-bar [data-a=x]');await sleep(800);
      const g=await pp.evaluate(()=>{const p=document.querySelector('.ctl-term'),bar=p.querySelector('.ctl-term-bar'),R=e=>e.getBoundingClientRect();
        const vis=[].filter.call(bar.querySelectorAll(':scope>button'),b=>getComputedStyle(b).display!=='none');const x=bar.querySelector('[data-a=x]');
        return {pr:R(p).right,br:R(bar).right,bw:bar.scrollWidth,bcw:bar.clientWidth,xr:R(x).right,last:vis[vis.length-1]===x,gap:R(bar).right-R(x).right,vw:innerWidth}});
      const tag='phone '+vp.width+': ';
      check(tag+'the title bar fits inside the panel',g.br<=g.pr+0.5&&g.bw<=g.bcw+1,JSON.stringify(g));
      check(tag+'Close is the last button, on screen',g.last&&g.xr<=g.vw+0.5,JSON.stringify(g));
      check(tag+'the buttons sit at the right edge',g.gap>=0&&g.gap<=12,JSON.stringify(g));
      await shot(pp,'mine-phone-'+vp.width+'.png');
      check(tag+'no page errors',perr.length===0,perr.join(' | '));
      await pc.close()}
  }finally{
    try{browser&&await browser.close()}catch(e){}
    try{srv&&srv.kill()}catch(e){}try{ttyd&&ttyd.kill()}catch(e){}try{prox&&prox.close()}catch(e){}
    try{cp.execFileSync('tmux',['-L',sock,'kill-server'],{stdio:'ignore'})}catch(e){}
    fs.rmSync(home,{recursive:true,force:true});
  }
  console.log(fails?`FAIL: ${fails} check(s)`:'OK: all history you-badge checks passed');process.exit(fails?1:0);
})().catch(e=>{console.error(e);process.exit(2)});
