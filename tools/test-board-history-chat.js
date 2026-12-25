#!/usr/bin/env node
// The terminal panel's Conversation view as a chat (0.42.0, Nell 17 Nov 2026): "read more like a chat between him and
// Claude", handoffs shown "occasionally", code blocks "shown differently", and a smooth switch from the live view.
// The real stack, all throwaway (as test-board-links.js): a private tmux server (TMUX_TMPDIR in a temp dir), a real
// ttyd running term-attach, the real board with a fake HOME holding a fixture transcript, and a proxy for /term/.
// Nothing touches Nell's tmux server, real sessions or the live board.
// Proves, on a laptop and a phone, light and dark:
//  - Nell's messages sit right with his picture, Claude's left with its mark; Markdown (headings, lists, a table,
//    links, inline code) is drawn; times are Europe/London; days are separated;
//  - tool calls are folded into one-line chips ("Read 3 files", "Edited board_control.py", "Ran …") that open on a tap;
//  - a note from another session, a helper's hand-back and a handoff are small centred cards, not Nell's messages;
//    system reminders and task notifications are hidden until "Show system messages";
//  - a code block has its language, Copy (which copies) and "Show all" past 15 lines, and scrolls sideways inside
//    itself, never the page, at phone width;
//  - opening History never shows a blank "loading" frame (each animation frame is sampled: the terminal or the
//    history's content is always in view), the second look shows at once from the copy, a new message arrives
//    with the view still at the bottom, and Live fades back without a blank frame; no page errors.
// Needs remote-browser's playwright (RB=) and ttyd; prints SKIP and exits 0 without them. Screenshots to OUT= when set.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net'),http=require('http');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP history chat: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP history chat: no cached Chromium');process.exit(0)}
const TTYD=['/usr/bin/ttyd','/usr/local/bin/ttyd'].find(p=>fs.existsSync(p));
if(!TTYD){console.log('  SKIP history chat: no ttyd');process.exit(0)}
const BIN=path.join(__dirname,'../server/bin'),BOARD=process.env.BOARD||path.join(BIN,'board');
const OUT=process.env.OUT||'';
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+String(extra).slice(0,400)+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const freeport=()=>new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
async function until(page,fn,arg,ms){const end=Date.now()+(ms||8000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(80)}return false}

/* ---------- the fixture transcript ---------- */
const now=Date.now();
// London midnight today: "yesterday" sits 12 h before it and "today" never before it, so the day separators hold
// whatever time the test runs (it used to fail for the first two hours after midnight)
const M=(()=>{const p={};new Intl.DateTimeFormat('en-GB',{timeZone:'Europe/London',hour:'numeric',minute:'numeric',second:'numeric',hourCycle:'h23'}).formatToParts(new Date(now)).forEach(x=>p[x.type]=+x.value);return now-((p.hour*3600+p.minute*60+p.second)*1000+now%1000)})();
const Y=M-12*3600e3+(now-M)%3600e3;  // yesterday's exchange, then today's
const T=k=>Math.max(now-k,M+(3600e3-k)/100);  // k ms ago, but never before midnight (order kept)
const iso=ms=>new Date(ms).toISOString();
const CODE=Array.from({length:30},(_,i)=>'    total += step('+i+')  # line '+(i+1)).join('\n');
const LONG='curl -s https://example.com/'+'a'.repeat(260)+' | jq .';
const AI1=['## Board layout','','The board has **three** parts:','','- the header, with `Open` and `New`','- the session cards','  - each with its own terminal','- the drawer','',
  '| Part | File | Lines |','|:-----|:-----|------:|','| Header | `board` | 120 |','| Terminal | board_control.py | 1658 |','',
  'See [the plan](https://example.com/plan) for more.','','```python','def total(n):','    total = 0',CODE,'    return total','```'].join('\n');
const L=[];let n=0;
const add=(o,ms)=>{L.push(JSON.stringify(Object.assign({uuid:'u'+(n++),timestamp:iso(ms),sessionId:'x'},o)))};
const tu=(id,name,input)=>({type:'tool_use',id,name,input});
const tr=(id,text,err)=>({type:'tool_result',tool_use_id:id,content:text,is_error:!!err});
add({type:'user',origin:{kind:'human'},message:{role:'user',content:'Can you show me the board layout?\nAnd the files behind it.'}},Y);
add({type:'assistant',message:{role:'assistant',content:[tu('t1','Read',{file_path:'/x/board_control.py'}),tu('t2','Read',{file_path:'/x/board_chat.py'}),tu('t3','Read',{file_path:'/x/board'})]}},Y+2000);
add({type:'user',message:{role:'user',content:[tr('t1','1\tline one\n2\tline two'),tr('t2','1\tfoo'),tr('t3','1\tbar')]}},Y+3000);
add({type:'assistant',message:{role:'assistant',content:[tu('t4','Bash',{command:'tools/selftest',description:'Run the selftest'})]}},Y+4000);
add({type:'user',message:{role:'user',content:[tr('t4','selftest: all 12 checks passed')]}},Y+9000);
add({type:'assistant',message:{role:'assistant',content:[tu('t5','Edit',{file_path:'/x/board_control.py',old_string:'a',new_string:'b'})]}},Y+10000);
add({type:'user',message:{role:'user',content:[tr('t5','The file has been updated.')]}},Y+11000);
add({type:'assistant',message:{role:'assistant',content:[{type:'text',text:AI1}]}},Y+12000);
add({type:'user',isMeta:true,message:{role:'user',content:[{type:'text',text:'<system-reminder>\nREMINDER-NOISE-1 the date changed.\n</system-reminder>'}]}},Y+13000);
add({type:'user',origin:{kind:'task-notification',producer:'session-task'},message:{role:'user',content:'<task-notification>\n<task-id>b1</task-id>\n<status>completed</status>\n<summary>Background command "build" completed</summary>\n</task-notification>'}},Y+14000);
add({type:'user',isMeta:true,origin:{kind:'peer',from:'uds:/run/x.sock',name:'ai-financial-planner'},message:{role:'user',content:'Another Claude session sent a message:\n<cross-session-message from="uds:/run/x.sock" from-name="ai-financial-planner" from-mode="prompting">\nPEER-NOTE the budget numbers are in.\nSecond line.\n</cross-session-message>'}},T(3600e3));
add({type:'assistant',message:{role:'assistant',content:[{type:'text',text:'Noted.'}]}},T(3590e3));
add({type:'user',isMeta:true,origin:{kind:'peer',from:'af00',name:'general-purpose'},message:{role:'user',content:'Another Claude session sent a message:\n<agent-message from="af00">\n[Subagent hand-back] The text below is the final report of a subagent. The report follows:\n  HANDBACK-REPORT all three files checked.\n  Nothing else.\n</agent-message>'}},T(3000e3));
add({type:'user',isMeta:true,origin:{kind:'peer',from:'uds:/run/y.sock'},message:{role:'user',content:'Another Claude session sent a message:\n[handoff from project-improver] HANDOFF-NOTE please re-run the scan.'}},T(2900e3));
add({type:'user',origin:{kind:'human'},message:{role:'user',content:'Thanks! One more: the long command?'}},T(600e3));
add({type:'assistant',message:{role:'assistant',content:[{type:'text',text:'Here it is:\n\n```bash\n'+LONG+'\n```\n\nRun it from `~/projects`.'}]}},T(590e3));
const FIXTURE=L.join('\n')+'\n';

(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','board-chat-'));
  const ttmp=path.join(home,'tmux');fs.mkdirSync(ttmp);fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  fs.mkdirSync(path.join(home,'.config/claude-board'),{recursive:true});
  fs.writeFileSync(path.join(home,'.config/claude-board/avatar.png'),Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==','base64'));
  const env=Object.assign({},process.env,{HOME:home,TMUX_TMPDIR:ttmp,XDG_RUNTIME_DIR:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',
    CLAUDE_ACTIVITY_DIR:path.join(home,'act'),BOARD_CONTROL_AUDIT:path.join(home,'audit.log')});
  delete env.TMUX;delete env.TMUX_PANE;
  fs.writeFileSync(path.join(home,'tmux.conf'),'set -g mouse on\n');
  const tmux=(...a)=>cp.execFileSync('tmux',['-f',path.join(home,'tmux.conf'),...a],{env,encoding:'utf8'}).trim();
  /* the "Claude" in the pane: on the alternate screen, as Claude Code is, with a line to see */
  const inner=path.join(home,'inner.sh');
  fs.writeFileSync(inner,"#!/bin/bash\nprintf '\\e[?1049h'\necho 'LIVE-TERMINAL-SCREEN ready'\nexec sleep 600\n",{mode:0o755});
  const S='chattest';
  tmux('new-session','-d','-s',S,'-x','120','-y','30',inner);
  const pane=tmux('display-message','-p','-t','='+S+':','#{pane_id}');
  const sid='0d75b2db-0000-4000-8000-00000000c4a7',tdir=path.join(home,'.claude/projects/-tmp-chattest');fs.mkdirSync(tdir,{recursive:true});
  const tfile=path.join(tdir,sid+'.jsonl');fs.writeFileSync(tfile,FIXTURE);
  const [bp,tp,pp]=[await freeport(),await freeport(),await freeport()];
  const procs=[];
  procs.push(cp.spawn(BOARD,['--serve','127.0.0.1:'+bp],{env,stdio:'ignore'}));
  procs.push(cp.spawn(TTYD,['-i','lo','-p',String(tp),'-W','-a','-b','/term','-t','disableLeaveAlert=true',path.join(BIN,'term-attach')],{env,stdio:'ignore'}));
  process.on('exit',()=>{procs.forEach(c=>{try{c.kill('SIGKILL')}catch(e){}})});  // every exit path stops what this test started (a board left per selftest run, 18 Nov)
  fs.writeFileSync(path.join(home,'.claude/sessions',procs[1].pid+'.json'),JSON.stringify({pid:procs[1].pid,sessionId:sid,kind:'interactive',status:'idle',tmux:S+':@1.'+pane}));
  const target=u=>u.startsWith('/term')?tp:bp;
  const px=http.createServer((q,s)=>{const r=http.request({host:'127.0.0.1',port:target(q.url),path:q.url,method:q.method,headers:Object.assign({},q.headers,{'Tailscale-User-Login':'owner@test'})},
    rr=>{s.writeHead(rr.statusCode,rr.headers);rr.pipe(s)});r.on('error',()=>s.end());q.pipe(r)});
  px.on('upgrade',(q,sock,head)=>{const c=net.connect(target(q.url),'127.0.0.1',()=>{let h=q.method+' '+q.url+' HTTP/1.1\r\n';
    for(let i=0;i<q.rawHeaders.length;i+=2)h+=q.rawHeaders[i]+': '+q.rawHeaders[i+1]+'\r\n';c.write(h+'\r\n');c.write(head);sock.pipe(c);c.pipe(sock)});
    c.on('error',()=>sock.destroy());sock.on('error',()=>c.destroy())});
  px.listen(pp,'127.0.0.1');
  const base='http://127.0.0.1:'+pp;
  /* wait for the board on its OWN port: the proxy answers an empty 200 when the board is not up yet, so a wait through it passes too early */
  for(let i=0,up=false;i<150&&!up;i++){try{const r=await fetch('http://127.0.0.1:'+bp+'/api/control/whoami',{headers:{'Tailscale-User-Login':'owner@test'}});up=r.status>0}catch(e){await sleep(200)}}
  const browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  /* the server side first: chat items, and "anything new?" by key */
  const post=b=>fetch(base+'/api/control/history',{method:'POST',headers:{'X-Board':'1','Content-Type':'application/json','Tailscale-User-Login':'owner@test'},body:JSON.stringify(b)}).then(r=>r.json());
  const j1=await post({session:S,chat:1});
  const kinds=(j1.items||[]).map(i=>i.k+(i.c?':'+i.c:''));
  check('server: chat items with a key',j1.ok&&j1.key&&kinds.length>5,JSON.stringify(j1).slice(0,300));
  check('server: notes from other sessions are cards, not Nell\'s',kinds.filter(k=>k==='me').length===2&&kinds.includes('card:peer')&&kinds.includes('card:back'),kinds.join(','));
  check('server: reminder and task notification are system items',kinds.filter(k=>k==='sys').length===2,kinds.join(','));
  const j2=await post({session:S,chat:1,have:j1.key});
  check('server: the same key answers "same" (nothing sent again)',j2.ok&&j2.same&&!j2.items,JSON.stringify(j2).slice(0,200));
  const j3=await post({session:S});
  check('server: a page that does not ask for chat still gets the text',j3.ok&&typeof j3.text==='string'&&/PEER-NOTE/.test(j3.text),JSON.stringify(j3).slice(0,200));

  async function run(label,vp,scheme,mobile){
    fs.writeFileSync(tfile,FIXTURE);  /* each run starts from the fixture (the last one added a message) */
    const ctx=await browser.newContext({viewport:vp,colorScheme:scheme,isMobile:!!mobile,hasTouch:!!mobile,deviceScaleFactor:mobile?2:1});
    try{await ctx.grantPermissions(['clipboard-read','clipboard-write'],{origin:base})}catch(e){}
    await ctx.route(/\/events(\?|$)/,r=>r.abort());
    let delay=0;
    await ctx.route('**/api/control/history',async r=>{if(delay)await sleep(delay);r.continue()});
    const page=await ctx.newPage();const errs=[];page.on('pageerror',e=>errs.push(e.message));
    await page.goto(base+'/?demo=1');
    await until(page,()=>!!(window.boardApp&&window.boardControl),null,10000);
    await page.evaluate(s=>window.boardControl.term(s),S);
    await page.waitForSelector('.ctl-term iframe');
    let fr=null;
    for(let i=0;i<75&&!fr;i++){const f=page.frames().find(f=>/\/term\//.test(f.url()));
      if(f){try{if(await f.evaluate(()=>{const t=window.term;if(!t)return false;for(let i=0;i<t.rows;i++){const l=t.buffer.active.getLine(i);if(l&&/LIVE-TERMINAL/.test(l.translateToString()))return true}return false}))fr=f}catch(e){}}
      if(!fr)await sleep(200)}
    check(label+'the live terminal is showing',!!fr);
    await sleep(600);
    await page.evaluate(()=>{const p=document.querySelector('.ctl-term'),fr=p.querySelector('iframe');if(fr.__ahead)fr.__ahead=function(){}});  /* no fetch ahead: the first look must load */
    /* sample every animation frame while History opens: the terminal or the history's content is always in view */
    const startSampler=()=>page.evaluate(()=>{window.__fr=[];window.__go=1;(function f(){if(!window.__go)return;const p=document.querySelector('.ctl-term'),h=p.querySelector('.ctl-term-hist'),cs=getComputedStyle(h);
      const ld=h.querySelector('.hload');window.__fr.push({on:h.classList.contains('on'),op:+cs.opacity,vis:cs.visibility,content:!!h.querySelector('pre .cm,pre .ln'),wait:p.classList.contains('hwait'),
        load:getComputedStyle(ld).display!=='none'});requestAnimationFrame(f)})()});
    const stopSampler=()=>page.evaluate(()=>{window.__go=0;return window.__fr});
    const blank=f=>f.vis==='visible'&&f.op>0.5&&!f.content;
    const docW0=await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);  /* the page before History (a floating panel may already reach past it) */
    delay=700;await startSampler();
    await page.click('.ctl-term [data-a=more]');await page.click('.ctl-term [data-a=hist]');
    const opened=await until(page,()=>{const h=document.querySelector('.ctl-term-hist');return h.classList.contains('on')&&h.classList.contains('chat')&&h.querySelector('.cm')},null,10000);
    await sleep(350);let F=await stopSampler();
    check(label+'History opens as a chat',opened);
    check(label+'no blank frame while it loads ('+F.length+' frames sampled)',F.length>5&&!F.some(blank)&&!F.some(f=>f.load),JSON.stringify(F.filter(f=>blank(f)||f.load).slice(0,3)));
    check(label+'the terminal stays in view with a small "Loading history" pill until it is ready',F.some(f=>f.wait&&!f.on),JSON.stringify(F.slice(0,3)));
    check(label+'it fades in (frames between hidden and shown)',F.some(f=>f.on&&f.op>0.02&&f.op<0.98),JSON.stringify(F.filter(f=>f.on).slice(0,4).map(f=>f.op)));
    const r=await page.evaluate(()=>{const h=document.querySelector('.ctl-term-hist'),pre=h.querySelector('pre'),R=e=>e.getBoundingClientRect(),cv=h.querySelector('.cv');
      const me=[].slice.call(h.querySelectorAll('.cm.you')),ai=[].slice.call(h.querySelectorAll('.cm.ai'));
      const chips=[].map.call(h.querySelectorAll('.chip2'),b=>b.textContent);
      const sys=[].slice.call(h.querySelectorAll('.ccard.sys'));
      return {geo:me.map(m=>[R(m).left,R(m).right,R(m.querySelector('.cb')).left,R(m.querySelector('.cb')).right,R(m.querySelector('.cav')).width,R(cv).left].map(Math.round)),me:me.length,ai:ai.length,meRight:me.every(m=>Math.abs(R(m.querySelector('.cb')).right-R(m).right)<=40&&R(m.querySelector('.cb')).left-R(cv).left>=0.12*R(cv).width),
        meAv:me.every(m=>m.querySelector('.cav')&&R(m.querySelector('.cav')).width>=24),aiLeft:ai.every(a=>a.querySelector('.cmk')&&R(a.querySelector('.cmk')).left-R(cv).left<=4),
        meText:me.map(m=>m.textContent),cards:[].map.call(h.querySelectorAll('.ccard:not(.sys)'),c=>c.className+'|'+c.querySelector('button').textContent),
        cardsCentred:[].every.call(h.querySelectorAll('.ccard:not(.sys)'),c=>Math.abs((R(c).left+R(c).right)/2-(R(cv).left+R(cv).right)/2)<=3),
        cardBodiesHidden:[].every.call(h.querySelectorAll('.ccard .cbody'),b=>b.hidden),
        sysN:sys.length,sysHidden:sys.every(s=>getComputedStyle(s).display==='none'),sysBtn:(()=>{const b=h.querySelector('.hsys');return b&&getComputedStyle(b).display!=='none'&&!b.hidden?b.textContent:''})(),
        chips,chipsClosed:[].every.call(h.querySelectorAll('.chipd'),d=>d.hidden),
        md:{h2:!!h.querySelector('.md h2'),li:h.querySelectorAll('.md ul li').length,nested:!!h.querySelector('.md li ul li'),table:!!h.querySelector('.md .ctbl table td'),right:!!h.querySelector('.md td.al-r'),
          link:(()=>{const a=h.querySelector('.md a[href="https://example.com/plan"]');return !!a&&a.target==='_blank'&&/noopener/.test(a.rel)})(),code:!!h.querySelector('.md p code'),strong:!!h.querySelector('.md strong')},
        days:[].map.call(h.querySelectorAll('.cday'),d=>d.textContent),
        ct:(()=>{const m=h.querySelector('.cm.you');const t=+m.dataset.t;return {txt:m.querySelector('.ct').textContent,t:t}})(),
        bottom:pre.scrollHeight-pre.clientHeight-pre.scrollTop,
        codes:[].map.call(h.querySelectorAll('.ccode'),c=>({lang:c.querySelector('.lang').textContent,copy:!!c.querySelector('.ccopy'),fold:c.classList.contains('fold'),
          more:(c.querySelector('.cmore2')||{}).textContent||'',ff:getComputedStyle(c.querySelector('pre')).fontFamily,sw:c.querySelector('pre').scrollWidth,cw:c.querySelector('pre').clientWidth,
          bg:getComputedStyle(c).backgroundColor})),
        noRaw:!/```|\*\*three\*\*/.test(h.textContent),
        hScroll:{pre:pre.scrollWidth-pre.clientWidth,doc:document.documentElement.scrollWidth-innerWidth,wide:[].filter.call(document.querySelectorAll('body *'),e=>e.getBoundingClientRect().right>innerWidth+1&&getComputedStyle(e).position!=='fixed').slice(0,4).map(e=>e.tagName+'.'+e.className+':'+Math.round(e.getBoundingClientRect().right))},
        noisy:/REMINDER-NOISE/.test(me.map(m=>m.textContent).join(' '))}});
    check(label+"Nell's two messages sit right, with his picture",r.me===2&&r.meRight&&r.meAv,JSON.stringify({me:r.me,meRight:r.meRight,meAv:r.meAv,geo:r.geo}));
    check(label+"Claude's replies sit left with its mark",r.ai>=3&&r.aiLeft,JSON.stringify({ai:r.ai,aiLeft:r.aiLeft}));
    check(label+'Markdown is drawn: heading, nested list, table (right-aligned column), link in a new tab, inline code, bold',
      r.md.h2&&r.md.li>=3&&r.md.nested&&r.md.table&&r.md.right&&r.md.link&&r.md.code&&r.md.strong&&r.noRaw,JSON.stringify(r.md));
    check(label+'tool calls are folded into chips',r.chips.some(c=>/^Read 3 files/.test(c))&&r.chips.some(c=>/^Ran Run the selftest\s*✓/.test(c))&&r.chips.some(c=>/^Edited board_control\.py/.test(c))&&r.chipsClosed,JSON.stringify(r.chips));
    check(label+'other sessions are centred one-line cards, never Nell\'s',r.cards.length===3&&r.cardsCentred&&r.cardBodiesHidden&&r.cards.some(c=>/peer\|.*from ai-financial-planner.*PEER-NOTE/.test(c))&&
      r.cards.some(c=>/back\|.*helper finished: HANDBACK-REPORT/.test(c))&&r.cards.some(c=>/from project-improver.*HANDOFF-NOTE/.test(c))&&!r.meText.some(t=>/PEER-NOTE|HANDBACK|HANDOFF-NOTE/.test(t)),JSON.stringify(r.cards));
    check(label+'system messages are hidden by default, with a toggle',r.sysN===2&&r.sysHidden&&/Show system messages \(2\)/.test(r.sysBtn)&&!r.noisy,JSON.stringify({n:r.sysN,h:r.sysHidden,b:r.sysBtn}));
    check(label+'a day separator for yesterday and today',r.days.length===2&&r.days[0]==='Yesterday'&&r.days[1]==='Today',JSON.stringify(r.days));
    const want=new Intl.DateTimeFormat('en-GB',{timeZone:'Europe/London',hour:'2-digit',minute:'2-digit',hour12:false}).format(new Date(r.ct.t*1000));
    /* the label reads "<name> · HH:MM": compare the time part only (a fixed London time, not UTC: they differ by an hour in summer) */
    const gotT=(r.ct.txt.match(/(\d{2}:\d{2})\s*$/)||[])[1];
    check(label+'message times are Europe/London',gotT===want,r.ct.txt+' vs '+want);
    check(label+'opens anchored at the newest message',r.bottom<=2,r.bottom);
    const py=r.codes.find(c=>c.lang==='python'),sh=r.codes.find(c=>c.lang==='bash');
    check(label+'code blocks: language label, Copy, monospace, dark panel',py&&sh&&py.copy&&sh.copy&&/mono/i.test(py.ff)&&/rgb\(13, 17, 23\)/.test(py.bg),JSON.stringify(r.codes));
    check(label+'a block over 15 lines is folded with "Show all"',py&&py.fold&&/Show all 33 lines/.test(py.more)&&sh&&!sh.fold,JSON.stringify(r.codes));
    check(label+'a long line scrolls inside its block, never the page',sh&&sh.sw>sh.cw&&r.hScroll.pre<=1&&r.hScroll.doc<=Math.max(1,docW0)&&(!mobile||r.hScroll.doc<=1),JSON.stringify({sh:sh&&[sh.sw,sh.cw],h:r.hScroll,docW0}));
    /* interactions */
    await page.evaluate(()=>{[].find.call(document.querySelectorAll('.chip2'),b=>/^Read 3/.test(b.textContent)).click()});
    check(label+'a chip opens its detail on a tap',await page.evaluate(()=>{const b=[].find.call(document.querySelectorAll('.chip2'),b=>/^Read 3/.test(b.textContent));return b.getAttribute('aria-expanded')==='true'&&!b.nextElementSibling.hidden&&/board_chat\.py/.test(b.nextElementSibling.textContent)}));
    await page.evaluate(()=>document.querySelector('.ccard.back>button').click());
    check(label+'a card opens to its full text',await page.evaluate(()=>{const c=document.querySelector('.ccard.back .cbody');return !c.hidden&&/Nothing else/.test(c.textContent)}));
    await page.evaluate(()=>document.querySelector('.ctl-term-hist .hsys').click());
    check(label+'"Show system messages" shows them',await page.evaluate(()=>{const s=[].slice.call(document.querySelectorAll('.ccard.sys'));return s.length===2&&s.every(x=>getComputedStyle(x).display!=='none')&&/Background command "build" completed/.test(s.map(x=>x.textContent).join(' '))&&/^Hide/.test(document.querySelector('.hsys').textContent)}));
    await page.evaluate(()=>document.querySelector('.ctl-term-hist .hsys').click());
    await page.evaluate(()=>[].find.call(document.querySelectorAll('.ccode'),c=>c.querySelector('.lang').textContent==='python').querySelector('.cmore2').click());
    check(label+'"Show all" unfolds the block',await page.evaluate(()=>{const c=[].find.call(document.querySelectorAll('.ccode'),c=>c.querySelector('.lang').textContent==='python');return !c.classList.contains('fold')&&/Show less/.test(c.querySelector('.cmore2').textContent)}));
    await page.evaluate(()=>[].find.call(document.querySelectorAll('.ccode'),c=>c.querySelector('.lang').textContent==='bash').querySelector('.ccopy').click());
    await sleep(250);
    const copied=await page.evaluate(()=>{const b=[].find.call(document.querySelectorAll('.ccode'),c=>c.querySelector('.lang').textContent==='bash').querySelector('.ccopy');return b.textContent});
    let clip='';try{clip=await page.evaluate(()=>navigator.clipboard.readText())}catch(e){clip='(unreadable)'}
    check(label+'Copy copies the code',copied==='Copied'&&(clip==='(unreadable)'||clip.startsWith('curl -s https://example.com/aaa')),copied+' / '+clip.slice(0,40));
    await page.evaluate(()=>{const p=document.querySelector('.ctl-term-hist pre');p.scrollTop=p.scrollHeight});await sleep(150);
    if(OUT)await page.screenshot({path:path.join(OUT,'chat-'+label.replace(/[^a-z0-9]+/gi,'-').replace(/-+$/,'')+'.png')});
    if(OUT){await page.evaluate(()=>{const p=document.querySelector('.ctl-term-hist pre'),c=document.querySelector('.ctl-term-hist .ctools');p.scrollTop=Math.max(0,c.offsetTop-20)});await sleep(150);
      await page.screenshot({path:path.join(OUT,'chat-'+label.replace(/[^a-z0-9]+/gi,'-').replace(/-+$/,'')+'-top.png')})}
    /* back to live: fades out, never a blank frame */
    await startSampler();
    await page.click('.ctl-term-hist .live');await sleep(400);F=await stopSampler();
    check(label+'Live fades back to the terminal without a blank frame',!F.some(blank)&&F.length&&!F[F.length-1].on,JSON.stringify(F.filter(blank).slice(0,3)));
    /* the second look: at once from the copy, then the new message from this computer, still at the bottom */
    fs.appendFileSync(tfile,JSON.stringify({type:'user',uuid:'new1',origin:{kind:'human'},timestamp:iso(Date.now()),message:{role:'user',content:'NEWEST-MESSAGE '+label}})+'\n');
    delay=1200;await startSampler();
    const t0=Date.now();await page.click('.ctl-term [data-a=more]');await page.click('.ctl-term [data-a=hist]');
    const quick=await until(page,()=>{const h=document.querySelector('.ctl-term-hist');return h.classList.contains('on')&&h.querySelector('.cm')},null,1000);
    const qt=Date.now()-t0;
    check(label+'the second look shows at once from the copy (before this computer answers)',quick&&qt<900,qt+'ms');
    const fresh=await until(page,l=>/NEWEST-MESSAGE/.test(document.querySelector('.ctl-term-hist pre').textContent),label,6000);
    await sleep(200);F=await stopSampler();
    const b2=await page.evaluate(()=>{const p=document.querySelector('.ctl-term-hist pre');return p.scrollHeight-p.clientHeight-p.scrollTop});
    check(label+'then the new message arrives, the view still at the newest',fresh&&b2<=2,JSON.stringify({fresh,b2}));
    check(label+'no blank frame on the second look either',!F.some(blank),JSON.stringify(F.filter(blank).slice(0,3)));
    delay=0;
    await page.click('.ctl-term-hist .live');await sleep(300);
    check(label+'no page errors',errs.length===0,errs.join(' | '));
    await ctx.close()}
  try{
    await run('desktop light: ',{width:1400,height:900},'light');
    await run('desktop dark: ',{width:1400,height:900},'dark');
    await run('phone dark: ',{width:390,height:844},'dark',true);
    await run('phone light: ',{width:390,height:844},'light',true);
  }finally{
    await browser.close();px.close();procs.forEach(p=>{try{p.kill()}catch(e){}});
    try{tmux('kill-server')}catch(e){}
    fs.rmSync(home,{recursive:true,force:true})}
  console.log(fails?'FAIL: '+fails+' history chat checks failed':'OK: history chat');process.exit(fails?1:0)
})().catch(e=>{console.error(e);process.exit(2)});
