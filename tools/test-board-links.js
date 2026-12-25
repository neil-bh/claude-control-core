#!/usr/bin/env node
// Links and History in the board's terminal panel (Nell, 17 Nov: "URLs shown in the terminal window look like links
// but clicking them does nothing" and "the history / conversation mode no longer works").
// The real stack, all throwaway: a private tmux server (TMUX_TMPDIR in a temp dir, mouse on), a real ttyd running
// the real term-attach, the real board, and a small proxy that sends /term/ to ttyd as tailscale serve does.
// Nothing touches Nell's tmux server, real sessions or the live board.
// Proves:
//  - an OSC 8 link (how Claude Code draws links under tmux 3.4: label shown, address hidden) reaches the browser
//    through tmux, because term-attach attaches with -T hyperlinks; a click opens it, with no confirm box;
//  - a plain URL still opens; a file:// link copies its path and opens nothing;
//  - History finds the conversation when Claude's registry entry names the viewer's grouped session
//    (webview_<session>_<pid>) instead of the session itself, and a message from the board reaches that pane.
// Needs remote-browser's playwright (RB=) and ttyd; prints SKIP and exits 0 without them.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net'),http=require('http');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP terminal links: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP terminal links: no cached Chromium');process.exit(0)}
const TTYD=['/usr/bin/ttyd','/usr/local/bin/ttyd'].find(p=>fs.existsSync(p));
if(!TTYD){console.log('  SKIP terminal links: no ttyd');process.exit(0)}
const BIN=path.join(__dirname,'../server/bin'),BOARD=process.env.BOARD||path.join(BIN,'board');
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const freeport=()=>new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','board-links-'));
  const ttmp=path.join(home,'tmux');fs.mkdirSync(ttmp);fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const env=Object.assign({},process.env,{HOME:home,TMUX_TMPDIR:ttmp,XDG_RUNTIME_DIR:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',
    CLAUDE_ACTIVITY_DIR:path.join(home,'act'),BOARD_CONTROL_AUDIT:path.join(home,'audit.log')});
  delete env.TMUX;delete env.TMUX_PANE;
  const tmux=(...a)=>cp.execFileSync('tmux',['-f',path.join(home,'tmux.conf'),...a],{env,encoding:'utf8'}).trim();
  fs.writeFileSync(path.join(home,'tmux.conf'),'set -g mouse on\n');
  /* the "Claude" in the pane: the alternate screen (as Claude Code), an OSC 8 link, a plain URL, a file link */
  const inner=path.join(home,'inner.sh');
  fs.writeFileSync(inner,"#!/bin/bash\nprintf '\\e[?1049h'\necho 'Visit https://example.com/plain for details'\n"+
    "printf 'See \\e]8;;https://example.com/osc8\\e\\\\the docs\\e]8;;\\e\\\\ here\\n'\n"+
    "printf 'File \\e]8;;file:///home/user/x/notes.md\\e\\\\notes.md\\e]8;;\\e\\\\ end\\n'\nexec sleep 600\n",{mode:0o755});
  const S='linktest';
  tmux('new-session','-d','-s',S,'-x','120','-y','30',inner);
  const pane=tmux('display-message','-p','-t','='+S+':','#{pane_id}');
  /* Claude's registry, naming the viewer's grouped session as Claude Code does once the browser has it open */
  const sid='0d75b2db-0000-4000-8000-00000000abcd',tdir=path.join(home,'.claude/projects/-tmp-linktest');fs.mkdirSync(tdir,{recursive:true});
  fs.writeFileSync(path.join(tdir,sid+'.jsonl'),JSON.stringify({type:'user',timestamp:new Date().toISOString(),message:{role:'user',content:'history marker question'}})+'\n'+
    JSON.stringify({type:'assistant',timestamp:new Date().toISOString(),message:{role:'assistant',content:[{type:'text',text:'history marker answer'}]}})+'\n');
  const [bp,tp,pp]=[await freeport(),await freeport(),await freeport()];
  const procs=[];
  procs.push(cp.spawn(BOARD,['--serve','127.0.0.1:'+bp],{env,stdio:'ignore'}));
  procs.push(cp.spawn(TTYD,['-i','lo','-p',String(tp),'-W','-a','-b','/term','-t','disableLeaveAlert=true',path.join(BIN,'term-attach')],{env,stdio:'ignore'}));
  process.on('exit',()=>{procs.forEach(c=>{try{c.kill('SIGKILL')}catch(e){}})});  // every exit path stops what this test started (a board left per selftest run, 18 Nov)
  fs.writeFileSync(path.join(home,'.claude/sessions',procs[1].pid+'.json'),JSON.stringify({pid:procs[1].pid,sessionId:sid,kind:'interactive',status:'idle',
    tmux:'webview_'+S+'_99999:@1.'+pane}));
  const target=u=>u.startsWith('/term')?tp:bp;
  const px=http.createServer((q,s)=>{const r=http.request({host:'127.0.0.1',port:target(q.url),path:q.url,method:q.method,headers:Object.assign({},q.headers,{'Tailscale-User-Login':'owner@test'})},
    rr=>{s.writeHead(rr.statusCode,rr.headers);rr.pipe(s)});r.on('error',()=>s.end());q.pipe(r)});
  px.on('upgrade',(q,sock,head)=>{const c=net.connect(target(q.url),'127.0.0.1',()=>{let h=q.method+' '+q.url+' HTTP/1.1\r\n';
    for(let i=0;i<q.rawHeaders.length;i+=2)h+=q.rawHeaders[i]+': '+q.rawHeaders[i+1]+'\r\n';c.write(h+'\r\n');c.write(head);sock.pipe(c);c.pipe(sock)});
    c.on('error',()=>sock.destroy());sock.on('error',()=>c.destroy())});
  px.listen(pp,'127.0.0.1');
  const base='http://127.0.0.1:'+pp;
  for(let i=0;i<60;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  const browser=await chromium.launch({executablePath:findChromium(),args:['--no-sandbox']});
  try{
    const ctx=await browser.newContext({viewport:{width:1500,height:900}});
    await ctx.route(/\/events(\?|$)/,r=>r.abort());
    const page=await ctx.newPage();const errs=[],dialogs=[],pops=[];
    page.on('pageerror',e=>errs.push(e.message));page.on('dialog',d=>{dialogs.push(d.message());d.dismiss()});ctx.on('page',p=>pops.push(p));
    await page.goto(base+'/?demo=1');
    for(let i=0;i<50;i++){if(await page.evaluate(()=>!!(window.boardApp&&window.boardControl)))break;await sleep(200)}
    await page.evaluate(s=>window.boardControl.term(s),S);
    let fr=null;
    for(let i=0;i<75&&!fr;i++){const f=page.frames().find(f=>/\/term\//.test(f.url()));
      if(f){try{if(await f.evaluate(()=>{const t=window.term;if(!t)return false;for(let i=0;i<t.rows;i++){const l=t.buffer.active.getLine(i);if(l&&/the docs/.test(l.translateToString()))return true}return false}))fr=f}catch(e){}}
      if(!fr)await sleep(200)}
    check('the terminal shows the session through term-attach',!!fr);
    if(fr){
      await sleep(800);
      const fb=await (await page.$('.ctl-term iframe')).boundingBox();
      const g=await fr.evaluate(()=>{const t=window.term,r=document.querySelector('.xterm-screen').getBoundingClientRect(),L=[];
        for(let i=0;i<t.rows;i++)L.push(t.buffer.active.getLine(t.buffer.active.viewportY+i).translateToString());return {cw:r.width/t.cols,ch:r.height/t.rows,x:r.left,y:r.top,L}});
      async function click(needle){const row=g.L.findIndex(s=>s.includes(needle));if(row<0)return 'not on screen';
        const x=fb.x+g.x+(g.L[row].indexOf(needle)+2)*g.cw+g.cw/2,y=fb.y+g.y+row*g.ch+g.ch/2,n=pops.length;
        await page.mouse.move(x-4,y);await sleep(150);await page.mouse.move(x,y);await sleep(350);await page.mouse.click(x,y);await sleep(1000);
        const p=pops.slice(n)[0];if(!p)return 'nothing';try{await p.waitForURL(/example|about/,{timeout:3000})}catch(e){}return p.url()}
      check('an OSC 8 link (label only, as Claude Code draws it) opens its address',(await click('the docs'))==='https://example.com/osc8');
      check('…with no "do you want to navigate" box',dialogs.length===0,dialogs.join(' | '));
      check('a plain URL still opens',(await click('example.com/plain'))==='https://example.com/plain');
      const r=await click('notes.md');
      check('a file link opens nothing (a path on this computer)',r==='nothing',r);
      check('…and says its path was copied',await page.evaluate(()=>/path copied: \/home\/user\/x\/notes\.md/.test(document.body.innerText)));
    }
    /* History: the registry names the viewer's grouped session, not "linktest" */
    await page.evaluate(()=>document.querySelector('.ctl-term [data-a=hist]').click());
    let h=null;for(let i=0;i<40;i++){h=await page.evaluate(()=>{const e=document.querySelector('.ctl-term-hist');return {on:e.classList.contains('on'),conv:e.classList.contains('conv'),txt:e.querySelector('pre').textContent}});if(h.conv)break;await sleep(150)}  /* 0.42.0: the terminal stays in view (not 'on') until the history is ready */
    check('History opens the conversation from the transcript',h.on&&h.conv&&/history marker answer/.test(h.txt),JSON.stringify(h).slice(0,200));
    const j=await fetch(base+'/api/control/prompt',{method:'POST',headers:{'X-Board':'1','Content-Type':'application/json','Tailscale-User-Login':'owner@test'},
      body:JSON.stringify({session:S,text:'typed-from-board',enter:false})}).then(r=>r.json());
    await sleep(300);
    check('a message from the board reaches that pane (no 404)',j.ok&&/typed-from-board/.test(tmux('capture-pane','-p','-t',pane)),JSON.stringify(j));
    const j2=await fetch(base+'/api/control/history',{method:'POST',headers:{'X-Board':'1','Content-Type':'application/json','Tailscale-User-Login':'owner@test'},
      body:JSON.stringify({session:'other'})}).then(r=>r.json());
    check('another session does not borrow that conversation',!j2.text||!/history marker/.test(j2.text),JSON.stringify(j2).slice(0,120));
    check('no page errors',errs.length===0,errs.join(' | '));
  }finally{
    await browser.close();px.close();procs.forEach(p=>{try{p.kill()}catch(e){}});
    try{tmux('kill-server')}catch(e){}
    fs.rmSync(home,{recursive:true,force:true})}
  console.log(fails?'FAIL: '+fails+' terminal link/history checks failed':'OK: terminal links and History');process.exit(fails?1:0)
})().catch(e=>{console.log('  FAIL terminal links: '+e.stack);process.exit(1)});
