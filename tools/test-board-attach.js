#!/usr/bin/env node
// Browser test for the terminal panel's attachments (the paperclip / paste / drop tray), against a REAL web
// terminal: a throwaway board, its own ttyd, and fake Claude panes on a private tmux server (tmux -L <own
// socket>; Nell's tmux is never touched). One fake pane draws Claude Code's input box (the ─ rules around ❯)
// and logs each line submitted with Enter; it honours Ctrl+E (end of line) like Claude's input. The other draws
// a permission menu and logs the raw keys it gets.
// Proves: an attachment goes with a message typed in the terminal itself and sent with Enter there (the
// 17 Nov bug: the path was dropped and the tray stayed up); the tray then goes and the panel returns to its
// normal look; Enter pressed while the file is still uploading is held until it arrives; the message box
// path still works; Enter in a permission menu answers the menu and never gets the paths typed into it.
// Needs remote-browser's playwright (RB=), ttyd and tmux; prints SKIP and exits 0 without them.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net'),http=require('http');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP attach UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP attach UI: no cached Chromium');process.exit(0)}
for(const b of ['ttyd','tmux','python3']){try{cp.execFileSync('which',[b],{stdio:'ignore'})}catch(e){console.log('  SKIP attach UI: no '+b);process.exit(0)}}
const BOARD=process.env.BOARD||path.join(__dirname,'../server/bin/board');
const OUT=process.env.OUT||'';
const shot=(page,name)=>OUT?page.screenshot({path:path.join(OUT,name)}):null;
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||6000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(120)}return false}
async function untilN(fn,ms){const end=Date.now()+(ms||6000);while(Date.now()<end){const v=await fn();if(v)return v;await sleep(120)}return await fn()}
const freePort=()=>new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
// the fake Claude Code: mode "box" (input box, logs submitted lines) or "menu" (a permission question, logs raw keys)
const FAKE=String.raw`
import sys, os, json, tty, termios, shutil, codecs, signal
log, mode = sys.argv[1], sys.argv[2]
buf, cur = '', 0
def out(s): os.write(1, s.encode())
def draw(*_):
    cols, rows = shutil.get_terminal_size()
    if mode == 'box':
        body = ['⏺ Ready when you are.'] + [''] * (rows - 6) + ['─' * cols, '❯ ' + buf, '─' * cols, '  ? for shortcuts']
        out('\x1b[2J\x1b[H' + '\r\n'.join(body) + '\x1b[%d;%dH' % (rows - 2, 3 + cur))
    else:
        # laid out like Claude Code's real permission prompt: a rule above, the question, a ❯ menu, a footer
        body = ['⏺ Bash(rm -rf build)'] + [''] * (rows - 10) + ['─' * cols, ' Bash command', '', '   rm -rf build', '', ' Do you want to proceed?', ' ❯ 1. Yes', '   2. No', '', ' Esc to cancel']
        out('\x1b[2J\x1b[H' + '\r\n'.join(body))
signal.signal(signal.SIGWINCH, draw)
fd = 0; old = termios.tcgetattr(fd); tty.setraw(fd)
dec = codecs.getincrementaldecoder('utf-8')('replace')
draw()
try:
    pend = ''
    while True:
        try: data = os.read(fd, 4096)
        except InterruptedError: continue
        if not data: break
        s = pend + dec.decode(data); pend = ''
        with open(log + '.raw', 'a') as f: f.write(json.dumps(s) + '\n')
        if mode != 'box': continue
        i = 0
        while i < len(s):
            c = s[i]
            if c == '\x1b':
                for seq, act in (('\x1b[200~', ''), ('\x1b[201~', ''), ('\x1b[D', 'L'), ('\x1b[C', 'R'), ('\x1b[I', ''), ('\x1b[O', '')):
                    if s.startswith(seq, i):
                        if act == 'L': cur = max(0, cur - 1)
                        if act == 'R': cur = min(len(buf), cur + 1)
                        i += len(seq); break
                else: i += 1
                continue
            if c == '\x05': cur = len(buf)
            elif c == '\x01': cur = 0
            elif c == '\r':
                with open(log, 'a') as f: f.write(json.dumps(buf) + '\n')
                buf, cur = '', 0
            elif c == '\x7f':
                if cur: buf = buf[:cur - 1] + buf[cur:]; cur -= 1
            elif c >= ' ':
                buf = buf[:cur] + c + buf[cur:]; cur += 1
            i += 1
        draw()
finally:
    termios.tcsetattr(fd, termios.TCSADRAIN, old)
`;
(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','board-attach-'));
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});fs.mkdirSync(path.join(home,'projects/legacy-bridge/inbox'),{recursive:true});
  const INBOX=path.join(home,'files/inbox'),STORE=path.join(home,'store');
  const sock='board-attach-test-'+process.pid, tmux=(...a)=>cp.execFileSync('tmux',['-L',sock,'-f','/dev/null',...a],{stdio:['ignore','pipe','ignore']}).toString();
  const fake=path.join(home,'fake_claude.py');fs.writeFileSync(fake,FAKE);
  const BOX='zz-attach-box',MENU='zz-attach-menu',boxLog=path.join(home,'box.log'),menuLog=path.join(home,'menu.log');
  const wrap=path.join(home,'attach.sh');fs.writeFileSync(wrap,'#!/bin/sh\nexec tmux -L '+sock+' attach-session -t "=$1"\n',{mode:0o755});
  let srv,ttyd,prox,browser;
  const lines=f=>{try{return fs.readFileSync(f,'utf8').split('\n').filter(Boolean).map(l=>JSON.parse(l))}catch(e){return []}};
  try{
    tmux('new-session','-d','-s',BOX,'-x','110','-y','30','python3',fake,boxLog,'box');
    tmux('new-session','-d','-s',MENU,'-x','110','-y','30','python3',fake,menuLog,'menu');
    tmux('set-option','-g','status','off');
    var [bport,tport,pport]=[await freePort(),await freePort(),await freePort()];
    // the board looks sessions up with tmux: point it at an empty tmux dir so it cannot even read Nell's server
    const benv=Object.assign({},process.env);delete benv.TMUX;delete benv.TMUX_PANE;const tenv=Object.assign({},benv);fs.mkdirSync(path.join(home,'tmuxdir'));
    srv=cp.spawn(BOARD,['--serve','127.0.0.1:'+bport],{env:Object.assign(benv,{TMUX_TMPDIR:path.join(home,'tmuxdir'),HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',BOARD_USAGE_SAMPLER:'0',BOARD_SHARES_DIR:STORE,BOARD_FILES_INBOX:INBOX,CLAUDE_ACTIVITY_DIR:path.join(home,'act'),BOARD_CONTROL_AUDIT:path.join(home,'.local/state/claude-activity/control-audit.log')}),stdio:'ignore'});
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
    // 0.56.0: attachments go up through Files' chunked uploads: a slowed PATCH is a slow attachment
    let slow=0;const slowRoute=async r=>{if(slow&&r.request().method()==='PATCH')await sleep(slow);r.continue()};await ctx.route(/\/api\/files\/uploads\//,slowRoute);
    let page=await ctx.newPage();const errs=[];page.on('pageerror',e=>errs.push(e.message));
    await page.goto(base+'/');await until(page,()=>!!window.boardTerm,null,10000);
    const PNG=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==','base64');
    const P=s=>'.ctl-term[data-s="'+s+'"]';
    async function openTerm(s){
      await page.evaluate(s=>{try{localStorage.setItem('board-cbox','0')}catch(e){};window.boardTerm.open(s)},s);  /* these checks are about the on-demand box; 0.140.2 shows it by default on wide windows */
      await page.waitForSelector('.ctl-term iframe[title="Terminal: '+s+'"]');
      await page.evaluate(s=>{[].forEach.call(document.querySelectorAll('.ctl-term'),p=>{if(p.querySelector('iframe[title="Terminal: '+s+'"]'))p.dataset.s=s})},s);
      const ok=await until(page,s=>{const fr=document.querySelector('.ctl-term[data-s="'+s+'"] iframe'),t=fr&&fr.contentWindow&&fr.contentWindow.term;
        if(!t)return false;const b=t.buffer.active;for(let r=0;r<t.rows;r++){const l=b.getLine(b.viewportY+r);if(l&&/Ready when|proceed\?/.test(l.translateToString(true)))return true}return false},s,15000);
      check(s+': the web terminal shows the fake pane',ok);
      await until(page,s=>{const p=document.querySelector('.ctl-term[data-s="'+s+'"]');return p&&!p.classList.contains('booting')},s,6000);await sleep(600)}
    const attach=async s=>{await page.setInputFiles(P(s)+' .ctl-term-compose .att-in',{name:'shot.png',mimeType:'image/png',buffer:PNG})};
    const uploaded=s=>until(page,s=>{const t=document.querySelector('.ctl-term[data-s="'+s+'"] .tray');return t&&!t.hidden&&t.querySelector('.ti')&&!t.querySelector('.ti.up')},s,8000);
    const trayGone=s=>page.evaluate(s=>{const p=document.querySelector('.ctl-term[data-s="'+s+'"]'),t=p.querySelector('.tray');return t.hidden&&!t.querySelector('.ti')},s);
    const typeInTerm=async(s,txt)=>{const fr=page.frameLocator(P(s)+' iframe');await fr.locator('.xterm-screen').click();await sleep(200);await page.keyboard.type(txt,{delay:15});
      /* wait (bounded, 10 s) until the terminal has echoed what was typed: the board reads the line on Enter, and a loaded machine echoes late */
      for(let i=0;i<50;i++){let seen=false;try{seen=await fr.locator('.xterm-screen').first().evaluate((el,t)=>{const x=window.term;if(!x)return true;for(let r=0;r<x.rows;r++){const l=x.buffer.active.getLine(r);if(l&&l.translateToString().indexOf(t)>=0)return true}return false},txt)}catch(e){seen=true}if(seen)break;await sleep(200)}};
    const inbox=()=>{const out=[];const walk=d=>{let es=[];try{es=fs.readdirSync(d,{withFileTypes:true})}catch(e){}for(const e of es){const f=path.join(d,e.name);if(e.isDirectory())walk(f);else out.push(f)}};walk(INBOX);return out};

    // 1. the bug: attach, then type in the terminal itself and press Enter there
    await openTerm(BOX);
    await attach(BOX);check('terminal Enter: the picture uploads and shows in the tray',await uploaded(BOX));
    await typeInTerm(BOX,'look at this');
    check('terminal focused with a waiting attachment: the hint says it goes with the next message',await page.evaluate(s=>{const h=document.querySelector('.ctl-term[data-s="'+s+'"] .tray .hint');return !!h&&h.offsetParent!==null&&/next message/.test(h.textContent)},BOX));
    await shot(page,'attach-1-waiting.png');
    for(let i=0;i<4;i++){await page.keyboard.press('ArrowLeft');await sleep(30)}   // cursor mid-line: the paths still go at the end
    await page.keyboard.press('Enter');
    let got=await untilN(()=>lines(boxLog)[0],6000);const f1=inbox()[0]||'?';
    check('terminal Enter: the message reached Claude with the [attached: path] reference at its end',
      typeof got==='string'&&got.startsWith('look at this ')&&got.endsWith('[attached: '+f1+']')&&/\/files\/inbox\/\d{4}-\d\d-\d\d\/shot\.png$/.test(f1),JSON.stringify(got));
    check('terminal Enter: sent exactly once',await untilN(()=>lines(boxLog).length>1,800)===false||lines(boxLog).length===1,JSON.stringify(lines(boxLog)));
    check('terminal Enter: the tray goes once it is sent',await until(page,s=>{const t=document.querySelector('.ctl-term[data-s="'+s+'"] .tray');return t.hidden&&!t.querySelector('.ti')},BOX,3000));
    check('terminal Enter: the panel returns to its normal look (message box put away)',await page.evaluate(s=>!document.querySelector('.ctl-term[data-s="'+s+'"]').classList.contains('compose'),BOX));
    check('terminal Enter: the sent file is kept on this computer',inbox().length===1);
    await shot(page,'attach-2-sent.png');

    // 2. Enter pressed while it is still uploading: held until the file is there, then sent with it
    slow=1800;await attach(BOX);await sleep(150);
    await typeInTerm(BOX,'slow one');await page.keyboard.press('Enter');
    await sleep(600);slow=0;check('still uploading: Enter is held, nothing sent yet',lines(boxLog).length===1,JSON.stringify(lines(boxLog)));
    got=await untilN(()=>lines(boxLog)[1],8000);
    check('still uploading: sent with the reference once the upload finished',typeof got==='string'&&/^slow one \[attached: .+\]$/.test(got),JSON.stringify(got));
    check('still uploading: the tray goes after that send',await until(page,s=>{const t=document.querySelector('.ctl-term[data-s="'+s+'"] .tray');return t.hidden&&!t.querySelector('.ti')},BOX,3000));

    // 3. the message box path is unchanged
    await attach(BOX);await uploaded(BOX);
    await page.fill(P(BOX)+' .ctl-term-compose textarea','from the box');await page.press(P(BOX)+' .ctl-term-compose textarea','Enter');
    got=await untilN(()=>lines(boxLog)[2],6000);
    check('message box: sent with the reference',typeof got==='string'&&/^from the box \[attached: .+\]$/.test(got),JSON.stringify(got));
    check('message box: the tray goes and the box is put away',await until(page,s=>{const p=document.querySelector('.ctl-term[data-s="'+s+'"]'),t=p.querySelector('.tray');return t.hidden&&!p.classList.contains('compose')},BOX,3000));
    // ... and from the box while still uploading: held, then sent with it (it used to refuse: "send again")
    slow=1800;await attach(BOX);await sleep(150);
    await page.fill(P(BOX)+' .ctl-term-compose textarea','box slow');await page.press(P(BOX)+' .ctl-term-compose textarea','Enter');
    await sleep(600);slow=0;check('message box, still uploading: held, nothing sent yet',lines(boxLog).length===3,JSON.stringify(lines(boxLog)));
    got=await untilN(()=>lines(boxLog)[3],8000);
    check('message box, still uploading: sent with the reference once it finished',typeof got==='string'&&/^box slow \[attached: .+\]$/.test(got),JSON.stringify(got));
    check('no message was sent twice',await untilN(()=>lines(boxLog).length>4,800)===false&&lines(boxLog).length===4,JSON.stringify(lines(boxLog)));
    const trayUp=s=>page.evaluate(s=>{const t=document.querySelector('.ctl-term[data-s="'+s+'"] .tray');return !t.hidden&&!!t.querySelector('.ti')},s);
    // 3b. Enter twice in quick succession: one message, with the picture (it used to split in two)
    await attach(BOX);await uploaded(BOX);await typeInTerm(BOX,'dbl');await page.keyboard.press('Enter');await page.keyboard.press('Enter');
    await sleep(1200);let tail=lines(boxLog).slice(4);
    check('double Enter: one message, with the reference, never split',tail.length===1&&/^dbl \[attached: .+\]$/.test(tail[0]),JSON.stringify(tail));
    // 3c. Shift+Enter sends in xterm too: the picture goes with it
    await attach(BOX);await uploaded(BOX);await typeInTerm(BOX,'shifty');await page.keyboard.press('Shift+Enter');
    got=await untilN(()=>lines(boxLog)[5],6000);
    check('Shift+Enter: sent with the reference',typeof got==='string'&&/^shifty \[attached: .+\]$/.test(got),JSON.stringify(got));
    // 3d. an Enter Claude uses for something else is left alone and the picture waits: a line ending in \, a /command being typed
    await attach(BOX);await uploaded(BOX);await typeInTerm(BOX,'line one\\');await page.keyboard.press('Enter');
    got=await untilN(()=>lines(boxLog)[6],4000);
    check('a line ending in \\ (new line): Enter left alone, no paths added',got==='line one\\',JSON.stringify(got));
    check('a line ending in \\: the attachment still waits',await trayUp(BOX));
    await typeInTerm(BOX,'/comp');await page.keyboard.press('Enter');
    got=await untilN(()=>lines(boxLog)[7],4000);
    check('a /command being typed: Enter left alone, no paths added',got==='/comp',JSON.stringify(got));
    check('a /command: the attachment still waits',await trayUp(BOX));
    await typeInTerm(BOX,'then this');await page.keyboard.press('Enter');
    got=await untilN(()=>lines(boxLog)[8],6000);
    check('...and it goes with the next real message',typeof got==='string'&&/^then this \[attached: .+\]$/.test(got),JSON.stringify(got));

    // 4. Claude is NOT at its input box (a permission menu): Enter answers the menu, the paths are not typed into it
    await page.evaluate(s=>window.boardTerm.close(s),BOX);
    await openTerm(MENU);await attach(MENU);await uploaded(MENU);
    const fr=page.frameLocator(P(MENU)+' iframe');await fr.locator('.xterm-screen').click();await sleep(300);
    const before=lines(menuLog+'.raw').length;
    await page.keyboard.press('Enter');await sleep(1200);
    const keys=lines(menuLog+'.raw').slice(before).join('');
    check('permission menu: Enter still reaches it (the menu is answered)',keys.indexOf('\r')>=0,JSON.stringify(keys));
    check('permission menu: no attachment paths or Ctrl+E typed into it',!/attached|\x05/.test(keys),JSON.stringify(keys));
    check('permission menu: the attachment stays in the tray for the next message',!(await trayGone(MENU)));
    check('permission menu: a note says the attachment is still waiting',await until(page,()=>[].some.call(document.querySelectorAll('.ctl-toast,.toast,#toasts *,[class*=toast]'),e=>/attach/i.test(e.textContent)),null,2000));
    await shot(page,'attach-3-menu.png');
    check('no page errors',errs.length===0,errs.join(' | '));
    await ctx.close();

    // 5. (0.56.0) attachments are Files uploads: progress chips, a send that waits, cancel, a dropped link that
    //    carries on, a file dropped or pasted on the terminal, Pick from Files, a reload mid-upload, a >100 MB file.
    //    Desktop and phone, light and dark.
    const OWN={'Tailscale-User-Login':'owner@test'};
    const partials=async()=>{const r=await fetch('http://127.0.0.1:'+bport+'/api/files/uploads',{headers:Object.assign({'X-Board':'1'},OWN)});return (await r.json()).uploads||[]};
    const shares=async q=>{const r=await fetch('http://127.0.0.1:'+bport+'/api/control/shares',{method:'POST',headers:Object.assign({'X-Board':'1','Content-Type':'application/json'},OWN),body:JSON.stringify(q||{})});return (await r.json()).items||[]};
    const MB=1048576,src=path.join(home,'src');fs.mkdirSync(src);
    const mk=(name,n)=>{const f=path.join(src,name),fd=fs.openSync(f,'w'),b=require('crypto').randomBytes(MB);for(let i=0;i<n;i+=MB){b[0]=i/MB&255;fs.writeSync(fd,b,0,Math.min(MB,n-i))}fs.closeSync(fd);return f};
    const shaF=f=>{const h=require('crypto').createHash('sha256'),fd=fs.openSync(f,'r'),b=Buffer.alloc(MB);let n;while((n=fs.readSync(fd,b,0,MB,null))>0)h.update(b.subarray(0,n));fs.closeSync(fd);return h.digest('hex')};
    const fClip=mk('clip.mp4',10*MB),fCancel=mk('cancel-me.bin',16*MB),fDrop=mk('flaky link.bin',14*MB),fRel=mk('reload.bin',6*MB),fBig=mk('big backup.tar',120*MB);
    const PHONE={viewport:{width:390,height:844},isMobile:true,hasTouch:true,deviceScaleFactor:2,userAgent:'Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0 Mobile Safari/537.36'};
    const chipSel=(s,name)=>P(s)+' .tray .ti[title^="'+name+'"]';
    const chipInfo=(s,name)=>page.evaluate(([s,n])=>{const e=[].filter.call(document.querySelectorAll('.ctl-term[data-s="'+s+'"] .tray .ti'),x=>(x.title||'').indexOf(n)===0)[0];
      if(!e)return null;return {cls:e.className,pc:(e.querySelector('.pc')||{}).textContent||'',bar:parseFloat((e.querySelector('.pg s')||{style:{}}).style.width)||0,title:e.title}},[s,name]);
    const newLine=async(n0,ms)=>untilN(()=>lines(boxLog)[n0],ms||8000);
    let cdp=null;
    async function netw(bps,offline){if(!cdp){cdp=await page.context().newCDPSession(page);await cdp.send('Network.enable')}
      await cdp.send('Network.emulateNetworkConditions',{offline:!!offline,latency:offline?0:10,downloadThroughput:-1,uploadThroughput:bps||-1})}
    const sendBox=async(s,txt)=>{await page.fill(P(s)+' .ctl-term-compose textarea',txt);await page.press(P(s)+' .ctl-term-compose textarea','Enter')};
    const done=(s,name,ms)=>until(page,([s,n])=>{const e=[].filter.call(document.querySelectorAll('.ctl-term[data-s="'+s+'"] .tray .ti'),x=>(x.title||'').indexOf(n)===0)[0];return !!e&&!e.classList.contains('up')&&!e.classList.contains('bad')},[s,name],ms||30000);
    const ATT=/\[attached: (\/[^\]]+)\]/;
    let clipPath='';
    for(const [label,opts] of [['desktop',{viewport:{width:1400,height:900}}],['phone',PHONE]]){
      for(const scheme of ['light','dark']){
        const tag=label+' '+scheme+': ',sh=n=>shot(page,'attach-'+label+'-'+scheme+'-'+n+'.png'),desk=label==='desktop';
        if(process.env.ATT_COMBO&&process.env.ATT_COMBO!==label+'-'+scheme)continue;
        const c2=await browser.newContext(Object.assign({extraHTTPHeaders:OWN,colorScheme:scheme},opts));
        page=await c2.newPage();cdp=null;const e2=[],unat=[];page.on('pageerror',e=>e2.push(e.message));
        page.on('response',r=>{if(/unattach/.test(r.url()))r.text().then(t=>unat.push(r.status()+' '+t)).catch(()=>{})});
        await page.goto(base+'/');await until(page,()=>!!window.boardTerm&&!!window.BoardUpload,null,10000);
        await openTerm(BOX);
        // a) the paperclip: the chip shows the upload's progress; Send waits for it; the message gets this computer path
        await netw(1.2*MB);
        await page.setInputFiles(P(BOX)+' .ctl-term-compose .att-in',fClip);
        const moving=await until(page,([s,n])=>{const e=[].filter.call(document.querySelectorAll('.ctl-term[data-s="'+s+'"] .tray .ti'),x=>(x.title||'').indexOf(n)===0)[0];
          return !!e&&e.classList.contains('up')&&/^\d+%$/.test(e.querySelector('.pc').textContent)&&parseInt(e.querySelector('.pc').textContent)>=10&&parseFloat(e.querySelector('.pg s').style.width)>=10},[BOX,'clip.mp4'],15000);
        check(tag+'paperclip: a chip with the upload\'s % and a moving bar',moving,JSON.stringify(await chipInfo(BOX,'clip.mp4')));
        check(tag+'paperclip: the tray counts it as uploading, and Send shows it is waiting',await page.evaluate(s=>{const p=document.querySelector('.ctl-term[data-s="'+s+'"]');return /uploading · \d+%/.test(p.querySelector('.tray .tn').textContent)&&p.querySelector('.snd').classList.contains('wait')},BOX));
        await sh('1-progress');
        let n0=lines(boxLog).length;await sendBox(BOX,'see clip');await sleep(400);
        check(tag+'Send while uploading: nothing sent yet, and the note names the file still going',lines(boxLog).length===n0&&await until(page,()=>[].some.call(document.querySelectorAll('.ctl-toast,[class*=toast]'),e=>/clip\.mp4 \(\d+%\)/.test(e.textContent)),null,2000));
        check(tag+'Send while uploading: the tray says it sends when the upload finishes',await page.evaluate(s=>{const t=document.querySelector('.ctl-term[data-s="'+s+'"] .tray');return t.classList.contains('hold')&&/Sends when/.test(t.querySelector('.hint').textContent)},BOX));
        await sh('2-waiting');
        await netw(-1);
        got=await newLine(n0,30000);const m=typeof got==='string'&&got.match(ATT);
        check(tag+'...then sent once it arrived, with "[attached: <server path>]" in the old format',!!m&&got.startsWith('see clip [attached: ')&&/\/files\/inbox\/\d{4}-\d\d-\d\d\/clip( \(\d+\))?\.mp4$/.test(m[1]),JSON.stringify(got));
        if(m){check(tag+'the file at that path is the one sent (sha256)',fs.existsSync(m[1])&&shaF(m[1])===shaF(fClip));if(!clipPath)clipPath=m[1]}
        const its=await shares({dir:'in',project:BOX});
        check(tag+'the attachment is in Files\' From you, tagged with the session\'s project',its.some(i=>/^clip( \(\d+\))?\.mp4$/.test(i.name)&&i.project===BOX),JSON.stringify(its.map(i=>i.name+'/'+i.project)).slice(0,300));
        // b) cancel mid-upload: the chip goes, the partial goes from this computer, nothing lands in Files
        await netw(1*MB);
        await page.setInputFiles(P(BOX)+' .ctl-term-compose .att-in',fCancel);
        await until(page,([s,n])=>{const e=[].filter.call(document.querySelectorAll('.ctl-term[data-s="'+s+'"] .tray .ti'),x=>(x.title||'').indexOf(n)===0)[0];return !!e&&parseInt(e.querySelector('.pc').textContent)>=5},[BOX,'cancel-me.bin'],15000);
        const had=(await partials()).some(u=>u.name==='cancel-me.bin');
        await page.click(chipSel(BOX,'cancel-me.bin')+' .tx');
        let pend=true;for(let i=0;i<120&&pend;i++){pend=(await partials()).some(u=>u.name==='cancel-me.bin');if(pend)await sleep(150)}
        check(tag+'cancel (x on the chip mid-upload): the chip goes and this computer drops the partial',had&&!pend&&!(await chipInfo(BOX,'cancel-me.bin')),'had '+had+' pend '+pend);
        check(tag+'cancel: nothing of it lands in Files',!(await shares({dir:'in'})).some(i=>/cancel-me/.test(i.name)));
        await netw(-1);
        // c) a file dropped on the terminal: uploads, and goes with an Enter typed in the terminal (desktop) or the box
        await page.evaluate(s=>{const fr=document.querySelector('.ctl-term[data-s="'+s+'"] iframe'),d=fr.contentDocument,t=d.querySelector('.xterm-screen')||d.body,dt=new DataTransfer();
          dt.items.add(new File(['notes from the laptop\n'],'dropped notes.txt',{type:'text/plain'}));
          t.dispatchEvent(new DragEvent('dragover',{dataTransfer:dt,bubbles:true,cancelable:true}));t.dispatchEvent(new DragEvent('drop',{dataTransfer:dt,bubbles:true,cancelable:true}))},BOX);
        check(tag+'drop on the terminal: a chip appears and finishes uploading',await done(BOX,'dropped notes.txt',10000));
        n0=lines(boxLog).length;
        if(desk){await typeInTerm(BOX,'dropped');await page.keyboard.press('Enter')}else await sendBox(BOX,'dropped');
        got=await newLine(n0);
        check(tag+'drop on the terminal: this computer path went into the terminal with the message',typeof got==='string'&&/^dropped \[attached: \/.+\/files\/inbox\/\d{4}-\d\d-\d\d\/dropped notes( \(\d+\))?\.txt\]$/.test(got),JSON.stringify(got));
        // d) a picture pasted into the terminal (Ctrl+V of a copied image)
        await page.evaluate(([s,b64])=>{const fr=document.querySelector('.ctl-term[data-s="'+s+'"] iframe'),d=fr.contentDocument,dt=new DataTransfer(),bin=atob(b64),u=new Uint8Array(bin.length);for(let i=0;i<bin.length;i++)u[i]=bin.charCodeAt(i);
          dt.items.add(new File([u],'image.png',{type:'image/png'}));const t=d.querySelector('textarea')||d.body;t.dispatchEvent(new ClipboardEvent('paste',{clipboardData:dt,bubbles:true,cancelable:true}))},[BOX,PNG.toString('base64')]);
        check(tag+'paste into the terminal: the picture becomes a chip and uploads',await done(BOX,'pasted-',10000));
        n0=lines(boxLog).length;await sendBox(BOX,'pasted');got=await newLine(n0);
        check(tag+'paste into the terminal: its server path goes with the message',typeof got==='string'&&/^pasted \[attached: \/.+\/files\/inbox\/\d{4}-\d\d-\d\d\/pasted-[\d-T]+\.png\]$/.test(got),JSON.stringify(got));
        // e) Pick from Files: the paperclip's menu, the picker, the item's path into the message
        if(desk){await page.click(P(BOX)+' .ctl-term-bar [data-a=more]');await page.click(P(BOX)+' .ctl-term-bar [data-a=att]');
          check(tag+'the title bar\'s clip brings up the message box with the attach menu',await until(page,s=>!!document.querySelector('.ctl-term[data-s="'+s+'"] .ctl-attm [data-m=files]'),BOX,3000));
          await page.click(P(BOX)+' .ctl-term-compose .att');await sleep(150)}  /* a second click on the clip closes the menu */
        await page.click(P(BOX)+' .ctl-term-compose .att');
        check(tag+'the paperclip opens its menu: Upload from this device, Pick from Files',await until(page,s=>{const m=document.querySelector('.ctl-term[data-s="'+s+'"] .ctl-attm');return !!m&&/Upload from this device/.test(m.textContent)&&/Pick from Files/.test(m.textContent)},BOX,3000));
        await sh('3-menu');
        await page.click(P(BOX)+' .ctl-attm [data-m=files]');
        check(tag+'Pick from Files: the picker lists Files items',await until(page,()=>{const o=document.querySelector('.ctl-pickf');return !!o&&[].some.call(o.querySelectorAll('[data-id]'),b=>/clip/.test(b.dataset.n))},null,6000));
        const fits=await page.evaluate(()=>{const o=document.querySelector('.ctl-pickf'),b=o.firstElementChild.getBoundingClientRect(),w=[].filter.call(o.querySelectorAll('*'),e=>{const r=e.getBoundingClientRect();return r.width&&(r.right>b.right+0.5||r.left<b.left-0.5)}).map(e=>e.tagName+'.'+e.className).slice(0,4);
          const v=o.getBoundingClientRect();return {ok:b.left>=v.left-0.5&&b.right<=v.right+0.5&&!w.length,box:[b.left,b.right,v.left,v.right],w:w}});
        check(tag+'Pick from Files: the picker fits the screen (nothing sticks out of it)',fits.ok,JSON.stringify(fits));
        await sh('4-pick');
        await page.locator('.ctl-pickf [data-id]',{hasText:'clip.mp4'}).first().click();
        check(tag+'Pick from Files: the item becomes a chip (already on this computer, nothing to upload)',await until(page,s=>{const e=document.querySelector('.ctl-term[data-s="'+s+'"] .tray .ti.fl');return !!e&&!e.classList.contains('up')},BOX,4000));
        await sh('5-picked');
        n0=lines(boxLog).length;await sendBox(BOX,'picked');got=await newLine(n0);const pm=typeof got==='string'&&got.match(ATT);
        const want=(await shares({dir:'in',q:'clip'})).length;
        check(tag+'Pick from Files: the message carries that item\'s server path',!!pm&&got.startsWith('picked [attached: ')&&/\/clip( \(\d+\))?\.mp4$/.test(pm[1])&&fs.existsSync(pm[1]),JSON.stringify(got));
        // f) the link drops mid-upload: the chip says so, then carries on from this computer's offset once it is back
        if(label==='desktop'&&scheme==='light'||label==='phone'&&scheme==='dark'){
          await netw(0.6*MB);await page.setInputFiles(P(BOX)+' .ctl-term-compose .att-in',fDrop);await page.evaluate(()=>{window.__retry=false;new MutationObserver(()=>{var e=document.querySelector('.tray .ti.wt');if(e&&/Retrying/.test((e.querySelector('.pc')||{}).textContent||''))window.__retry=true}).observe(document.body,{subtree:true,childList:true,attributes:true,characterData:true})});
          await until(page,([s,n])=>{const e=[].filter.call(document.querySelectorAll('.ctl-term[data-s="'+s+'"] .tray .ti'),x=>(x.title||'').indexOf(n)===0)[0];return !!e&&parseInt(e.querySelector('.pc').textContent)>=40},[BOX,'flaky link.bin'],20000);
          await netw(0,true);
          check(tag+'link down: the chip says it is retrying',await until(page,([s,n])=>{if(window.__retry)return true;const e=[].filter.call(document.querySelectorAll('.ctl-term[data-s="'+s+'"] .tray .ti'),x=>(x.title||'').indexOf(n)===0)[0];return !!e&&e.classList.contains('wt')&&/Retrying/.test(e.querySelector('.pc').textContent)},[BOX,'flaky link.bin'],15000),JSON.stringify(await chipInfo(BOX,'flaky link.bin')));
          await sh('6-retrying');
          const kept=(await (async()=>{await netw(-1);await sleep(300);return (await partials()).filter(u=>u.name==='flaky link.bin')[0]})());
          check(tag+'link down: what arrived was kept on this computer (it carries on, not from 0)',!!kept&&kept.offset>=4*MB,JSON.stringify(kept));
          check(tag+'link back: the upload finishes',await done(BOX,'flaky link.bin',40000));
          const it=(await shares({dir:'in',q:'flaky'}))[0];
          const fp=it&&(await (await fetch('http://127.0.0.1:'+bport+'/api/control/files/path',{method:'POST',headers:Object.assign({'X-Board':'1','Content-Type':'application/json'},OWN),body:JSON.stringify({id:it.id})})).json()).path;
          check(tag+'link back: the file on this computer is the one sent (sha256)',!!fp&&shaF(fp)===shaF(fDrop));
          const jst=await page.evaluate(()=>JSON.stringify((window.boardAttach.jobs||[]).filter(j=>/flaky/.test(j.name)).map(j=>({st:j.st,item:!!j.item,path:j.path}))));
          await page.click(chipSel(BOX,'flaky link.bin')+' .tx');
          check(tag+'x on a finished attachment (before sending): deleted from this computer and Files',await untilN(async()=>!fs.existsSync(fp)&&!(await shares({dir:'in',q:'flaky'})).length,6000),
            (()=>{try{return fs.readFileSync(path.join(home,'audit.log'),'utf8').split('\n').filter(l=>/unattach/.test(l)).slice(-3).join(' | ')}catch(e){return 'no audit'}})()+' chip:'+JSON.stringify(await chipInfo(BOX,'flaky link.bin'))+' unattach:'+unat.join(',')+' jobs:'+jst)}
        // g) a reload mid-upload: the chip comes back in its panel and the upload carries on by itself (small file)
        if(label==='desktop'&&scheme==='dark'){
          await netw(0.6*MB);await page.setInputFiles(P(BOX)+' .ctl-term-compose .att-in',fRel);
          await until(page,([s,n])=>{const e=[].filter.call(document.querySelectorAll('.ctl-term[data-s="'+s+'"] .tray .ti'),x=>(x.title||'').indexOf(n)===0)[0];return !!e&&parseInt(e.querySelector('.pc').textContent)>=10},[BOX,'reload.bin'],20000);
          await page.reload();await until(page,()=>!!window.boardTerm,null,10000);  /* still on the slow link: it must carry on after */
          await until(page,s=>!!document.querySelector('.ctl-term[data-s="'+s+'"]')||[].some.call(document.querySelectorAll('.ctl-term iframe'),f=>f.title==='Terminal: '+s),BOX,8000);
          await page.evaluate(s=>{[].forEach.call(document.querySelectorAll('.ctl-term'),p=>{if(p.querySelector('iframe[title="Terminal: '+s+'"]'))p.dataset.s=s})},BOX);
          check(tag+'reload mid-upload: the chip is back in its panel',await until(page,([s,n])=>[].some.call(document.querySelectorAll('.ctl-term[data-s="'+s+'"] .tray .ti'),x=>(x.title||'').indexOf(n)===0),[BOX,'reload.bin'],15000));
          await netw(-1);  /* the cut-off chunk holds the upload until this computer's 60 s stall timeout frees it: it then carries on */
          check(tag+'reload mid-upload: ...and finishes by itself',await done(BOX,'reload.bin',100000),JSON.stringify(await chipInfo(BOX,'reload.bin'))+' '+JSON.stringify(await page.evaluate(()=>(window.boardAttach.jobs||[]).map(j=>[j.name,j.st,j.off,j.size,!!j.f,j.err]))));
          const it=(await shares({dir:'in',q:'reload'}))[0];
          check(tag+'reload mid-upload: one file in Files, tagged with the project (not sent twice)',(await shares({dir:'in',q:'reload'})).length===1&&it&&it.project===BOX);
          await page.click(chipSel(BOX,'reload.bin')+' .tx')}
        // h) a file over 100 MB through the paperclip (bounded memory: 8 MB slices)
        if(label==='desktop'&&scheme==='light'){
          await netw(-1);await page.setInputFiles(P(BOX)+' .ctl-term-compose .att-in',fBig);
          check(tag+'120 MB file: the chip finishes',await done(BOX,'big backup.tar',120000));
          n0=lines(boxLog).length;await sendBox(BOX,'big one');got=await newLine(n0,10000);const bm=typeof got==='string'&&got.match(ATT);
          check(tag+'120 MB file: the message carries its server path and the file there is intact (sha256)',!!bm&&/big backup( \(\d+\))?\.tar$/.test(bm[1])&&shaF(bm[1])===shaF(fBig),JSON.stringify(got))}
        check(tag+'no page errors',e2.length===0,e2.join(' | '));
        await sh('7-end');
        await c2.close()}}
  }finally{
    try{browser&&await browser.close()}catch(e){}
    try{srv&&srv.kill()}catch(e){}try{ttyd&&ttyd.kill()}catch(e){}try{prox&&prox.close()}catch(e){}
    try{cp.execFileSync('tmux',['-L',sock,'kill-server'],{stdio:'ignore'})}catch(e){}
    fs.rmSync(home,{recursive:true,force:true});
  }
  console.log(fails?`FAIL: ${fails} check(s)`:'OK: all attach UI checks passed');process.exit(fails?1:0);
})().catch(e=>{console.error(e);process.exit(2)});
