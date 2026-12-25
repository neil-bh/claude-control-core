#!/usr/bin/env node
// Resumable uploads in Files (0.53.0, board_upload.py + the upload tray in board_files.py), in a real browser against a
// throwaway board (fake HOME, BOARD_NO_PUSH, BOARD_FILES_INBOX and the store inside it, /events aborted). The link is
// slowed (and cut) with Chromium's own network emulation, so progress is real. Proves, at desktop and phone width in
// light and dark: the tray shows a bar per file with %, size, speed and time left while it sends; Pause stops it (the
// server's offset stays put) and Resume carries on; Cancel removes the partial on this computer; the tray fits the phone
// (no sideways scroll, 40 px buttons). On the desktop also: a finished upload is the same bytes (sha256) and lands in
// the inbox and From you; the link dropping mid-file shows "Connection lost" and it carries on from this computer's offset
// once back; a reload carries on by itself for a small file and after "Choose file" for a big one, never from 0; a
// file dropped on the page or pasted opens the send sheet; the page's own sha256 matches node's. OUT=<dir> saves
// screenshots. Needs remote-browser's playwright (RB=); SKIP without it.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net'),crypto=require('crypto');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP upload UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP upload UI: no cached Chromium');process.exit(0)}
const BIN=path.join(__dirname,'../server/bin');
const OUT=process.env.OUT||'';
const shot=(page,name)=>OUT?page.screenshot({path:path.join(OUT,name)}):null;
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||8000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(120)}return false}
const MB=1048576;
(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','board-upload-ui-'));
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const STORE=path.join(home,'store'),INBOX=path.join(home,'files/inbox');
  const env=Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',BOARD_USAGE_SAMPLER:'0',CLAUDE_ACTIVITY_DIR:path.join(home,'act'),
    BOARD_CONTROL_AUDIT:path.join(home,'audit.log'),BOARD_SHARES_DIR:STORE,BOARD_FILES_INBOX:INBOX,BOARD_BRIDGE_INBOX:path.join(home,'no-bridge')});
  const src=path.join(home,'src');fs.mkdirSync(src);
  const mk=(name,n)=>{const f=path.join(src,name),fd=fs.openSync(f,'w'),b=crypto.randomBytes(MB);for(let i=0;i<n;i+=MB){b[0]=i/MB&255;fs.writeSync(fd,b,0,Math.min(MB,n-i))}fs.closeSync(fd);return f};
  const sha=f=>crypto.createHash('sha256').update(fs.readFileSync(f)).digest('hex');
  const items=()=>{try{return fs.readdirSync(STORE).filter(n=>/^[A-Za-z0-9_-]{12}$/.test(n)).map(n=>{try{return JSON.parse(fs.readFileSync(path.join(STORE,n,'meta.json'),'utf8'))}catch(e){return null}}).filter(Boolean)}catch(e){return []}};
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const srv=cp.spawn(path.join(BIN,'board'),['--serve','127.0.0.1:'+port],{env,stdio:'ignore',cwd:home});
  process.on('exit',()=>{try{srv.kill('SIGKILL')}catch(e){}});
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<60;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  const OWNER={'Tailscale-User-Login':'owner@test'};
  const partials=async()=>{const r=await fetch(base+'/api/files/uploads',{headers:Object.assign({'X-Board':'1'},OWNER)});return (await r.json()).uploads||[]};
  const browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  const PHONE={viewport:{width:390,height:844},isMobile:true,hasTouch:true,deviceScaleFactor:2,userAgent:'Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0 Mobile Safari/537.36'};
  const f20=mk('holiday-video.mp4',20*MB),f6=mk('scan small.pdf',6*MB),f80=mk('big backup.tar',80*MB),f3=mk('quick.bin',3*MB);
  const job=(page)=>page.evaluate(()=>window.filesUploads.jobs());
  async function throttle(ctx,page,bps,offline){const c=page._cdp||(page._cdp=await ctx.newCDPSession(page));await c.send('Network.enable');
    await c.send('Network.emulateNetworkConditions',{offline:!!offline,latency:offline?0:20,downloadThroughput:-1,uploadThroughput:bps||-1})}
  async function send(page,file){await page.setInputFiles('#fpick',file);await until(page,()=>!!document.querySelector('#fov [data-sh=upgo]'));await page.click('#fov [data-sh=upgo]')}
  try{
    for(const [label,opts] of [['desktop',{viewport:{width:1600,height:950}}],['phone',PHONE]]){
      for(const scheme of ['light','dark']){
        const tag=label+' '+scheme+': ';
        const ctx=await browser.newContext(Object.assign({extraHTTPHeaders:OWNER,colorScheme:scheme},opts));
        await ctx.route(/\/events(\?|$)/,r=>r.abort());
        const page=await ctx.newPage();const errs=[];page.on('pageerror',e=>errs.push(e.message));
        await page.goto(base+'/files/from-you');await until(page,()=>!!window.filesUploads);
        await throttle(ctx,page,2*MB);
        await send(page,f20);
        check(tag+'Send starts at once: a tray with the file, its bar and its size',await until(page,()=>{const t=document.getElementById('ftray');return !!t&&/holiday-video\.mp4/.test(t.textContent)&&!!t.querySelector('.uf .pb s')}));
        const moving=await until(page,()=>{const t=document.getElementById('ftray'),i=t&&t.querySelector('.uf i');return !!i&&/\d+% · [\d.]+\sMB of 20\sMB · [\d.]+\s(KB|MB)\/s · \d+\s(s|min) left/.test(i.textContent)&&parseFloat(t.querySelector('.uf .pb s').style.width)>=15},null,15000);
        check(tag+'while it sends: %, bytes, speed and time left, and the bar moves',moving,await page.evaluate(()=>(document.getElementById('ftray')||{}).textContent));
        check(tag+'…and the header sums it up',await page.evaluate(()=>/Sending 1 file/.test(document.querySelector('#ftray .th1').textContent)&&/About \d+\s(s|min) left/.test(document.querySelector('#ftray .th1 small').textContent)));
        const lay=await page.evaluate(()=>{const t=document.getElementById('ftray').getBoundingClientRect(),bs=[].map.call(document.querySelectorAll('#ftray .ua .ib'),b=>b.getBoundingClientRect());
          return {inside:t.left>=0&&t.right<=innerWidth&&t.bottom<=innerHeight,side:document.documentElement.scrollWidth<=innerWidth,btn:bs.length===2&&bs.every(b=>b.width>=40&&b.height>=40&&b.right<=innerWidth)}});
        check(tag+'the tray fits the screen, nothing scrolls sideways, Pause and Cancel are 40 px',lay.inside&&lay.side&&lay.btn,JSON.stringify(lay));
        await sleep(200);await shot(page,'upload-'+label+'-'+scheme+'-progress.png');
        /* pause: this computer's offset stops moving; resume: it carries on */
        await page.click('#ftray [data-up=pause]');
        check(tag+'Pause: the row says Paused and offers Resume',await until(page,()=>/Paused/.test(document.querySelector('#ftray .uf i').textContent)&&!!document.querySelector('#ftray [data-up=resume]')));
        await sleep(600);const p1=(await partials())[0]||{};await sleep(1500);const p2=(await partials())[0]||{};
        check(tag+'…and this computer\'s offset stays put while paused',p1.id&&p1.offset===p2.offset&&p1.offset>0,JSON.stringify([p1.offset,p2.offset]));
        check(tag+'…the row says how much this computer already has (what arrived before the pause is kept)',await until(page,o=>{const j=window.filesUploads.jobs()[0];return j&&j.off===o&&!/· 0\sB of/.test(document.querySelector('#ftray .uf i').textContent)},p2.offset,4000));
        if(label==='phone')await shot(page,'upload-'+label+'-'+scheme+'-paused.png');
        await page.click('#ftray [data-up=resume]');
        check(tag+'Resume carries on from there',await until(page,o=>{const j=window.filesUploads.jobs()[0];return j&&j.st==='up'&&j.off+j.fly>o},p2.offset,10000));
        /* cancel: the partial goes from this computer */
        await page.click('#ftray [data-up=cancel]');
        check(tag+'Cancel takes the file out of the tray',await until(page,()=>!document.getElementById('ftray')||!/holiday-video/.test(document.getElementById('ftray').textContent)));
        let gone=false;for(let i=0;i<30&&!gone;i++){gone=(await partials()).length===0;if(!gone)await sleep(150)}
        check(tag+'…and removes the partial on this computer',gone);
        check(tag+'no page errors',errs.length===0,errs.join(' | '));
        await ctx.close();
      }
    }

    /* ---------- the desktop, in depth ---------- */
    const ctx=await browser.newContext({extraHTTPHeaders:OWNER,viewport:{width:1600,height:950}});
    await ctx.route(/\/events(\?|$)/,r=>r.abort());
    let page=await ctx.newPage();const errs=[];page.on('pageerror',e=>errs.push(e.message));
    const offs=[];page.on('request',r=>{if(r.method()==='PATCH')offs.push(+(r.headers()['upload-offset']||-1))});
    await page.goto(base+'/files/from-you');await until(page,()=>!!window.filesUploads);
    const chk=await page.evaluate(()=>{const u=new Uint8Array(1000003);for(let i=0;i<u.length;i++)u[i]=i*7&255;return window.filesSha(u)});
    const nb=Buffer.alloc(1000003);for(let i=0;i<nb.length;i++)nb[i]=i*7&255;
    check('the page\'s sha256 is node\'s',chk===crypto.createHash('sha256').update(nb).digest('hex'));
    /* a whole upload, with a pause in the middle */
    await throttle(ctx,page,6*MB);
    await send(page,f20);
    await until(page,()=>{const j=window.filesUploads.jobs()[0];return j&&j.off>=8388608},null,15000);
    await page.click('#ftray [data-up=pause]');await sleep(500);await page.click('#ftray [data-up=resume]');
    check('a full upload finishes: "Sent 1 file to this computer", Keep and Send to session offered',await until(page,()=>{const t=document.getElementById('ftray');return !!t&&/Sent 1 file to this computer/.test(t.textContent)&&!!t.querySelector('[data-f=traysend]')},null,30000));
    let m=items().find(x=>x.title==='holiday-video.mp4');
    check('…this computer has the same bytes (sha256) and a plain file in the inbox',!!m&&m.sha256===sha(f20)&&m.size===20*MB&&!!m.inbox&&m.inbox.indexOf(fs.realpathSync(INBOX))===0&&fs.statSync(m.inbox).size===20*MB,JSON.stringify(m&&{s:m.size,i:m.inbox}));
    check('…and it shows in From you',await until(page,id=>!!document.querySelector('#flist [data-id="'+id+'"]'),m&&m.id,10000));
    await shot(page,'upload-desktop-light-done.png');
    await page.click('#ftray [data-f=traydone]');
    /* the link drops mid-file, then comes back */
    offs.length=0;await throttle(ctx,page,1.5*MB);
    await send(page,f20);
    await until(page,()=>{const j=window.filesUploads.jobs()[0];return j&&j.off>=8388608},null,15000);
    await throttle(ctx,page,1.5*MB,true);
    check('the link drops: the row says Connection lost and it will try again',await until(page,()=>/Connection lost/.test((document.getElementById('ftray')||{}).textContent||''),null,60000));
    await shot(page,'upload-desktop-light-offline.png');
    const kept=(await partials())[0]||{};
    await throttle(ctx,page,8*MB,false);
    await page.evaluate(()=>window.dispatchEvent(new Event('online')));
    check('…back online it carries on and finishes',await until(page,()=>/Sent 1 file/.test((document.getElementById('ftray')||{}).textContent||''),null,40000));
    const after=offs.filter(o=>o>=0);
    check('…from this computer\'s offset, not from 0 (no chunk resent from the start)',kept.offset>0&&after.filter(o=>o===0).length===1&&after.some(o=>o>=kept.offset),JSON.stringify({kept:kept.offset,offs:after}));
    m=items().filter(x=>x.title==='holiday-video (2).mp4'||x.title==='holiday-video.mp4').sort((a,b)=>b.created-a.created)[0];
    check('…and the bytes are right (sha256)',!!m&&m.sha256===sha(f20));
    await page.click('#ftray [data-f=traydone]');
    /* a reload: a small file carries on by itself */
    await throttle(ctx,page,1*MB);
    await send(page,f6);
    await until(page,()=>{const j=window.filesUploads.jobs()[0];return j&&j.id&&j.off+j.fly>=2*1048576},null,15000);
    await sleep(300);
    offs.length=0;
    await page.reload();await until(page,()=>!!window.filesUploads);
    await throttle(ctx,page,8*MB);
    const mid=(await partials())[0]||{};
    check('a reload mid-upload: a small file (kept in the browser) carries on by itself',await until(page,()=>/Sent 1 file/.test((document.getElementById('ftray')||{}).textContent||''),null,30000));
    m=items().find(x=>x.title==='scan small.pdf');
    check('…from where this computer was, and the bytes are right',!!m&&m.sha256===sha(f6)&&!offs.includes(0),JSON.stringify({mid:mid.offset,offs}));
    await page.click('#ftray [data-f=traydone]').catch(()=>{});
    /* a reload: a big file waits for the file to be chosen again */
    await throttle(ctx,page,12*MB);
    await send(page,f80);
    await until(page,()=>{const j=window.filesUploads.jobs()[0];return j&&j.off>=16*1048576},null,30000);
    await page.evaluate(()=>window.onbeforeunload=null);
    offs.length=0;
    await page.reload();await until(page,()=>!!window.filesUploads);
    check('a reload mid-upload of a big file: the tray asks for the file again, with how far it got',await until(page,()=>{const t=document.getElementById('ftray');return !!t&&/Choose the file again/.test(t.textContent)&&!!t.querySelector('[data-up=pick]')},null,10000));
    await shot(page,'upload-desktop-light-repick.png');
    const big0=(await partials())[0]||{};
    await throttle(ctx,page,40*MB);
    const [fc]=await Promise.all([page.waitForEvent('filechooser'),page.click('#ftray [data-up=pick]')]);
    await fc.setFiles(f80);
    check('…chosen again, it checks what this computer has and finishes',await until(page,()=>/Sent 1 file/.test((document.getElementById('ftray')||{}).textContent||''),null,60000));
    m=items().find(x=>x.title==='big backup.tar');
    check('…from this computer\'s offset (never from 0), and the bytes are right',big0.offset>=16*MB&&!offs.includes(0)&&!!m&&m.sha256===sha(f80),JSON.stringify({at:big0.offset,offs:offs.slice(0,3)}));
    await page.click('#ftray [data-f=traydone]').catch(()=>{});
    /* drop and paste open the send sheet */
    await throttle(ctx,page,-1);
    const opened=async()=>until(page,()=>!!document.querySelector('#fov [data-sh=upgo]')&&/dropped\.txt|pasted/.test(document.getElementById('fov').textContent));
    await page.evaluate(()=>{const dt=new DataTransfer();dt.items.add(new File(['hello'],'dropped.txt',{type:'text/plain'}));
      document.dispatchEvent(new DragEvent('dragenter',{dataTransfer:dt,bubbles:true}));document.body.dispatchEvent(new DragEvent('drop',{dataTransfer:dt,bubbles:true,cancelable:true}))});
    check('a file dropped on the page opens the send sheet',await opened());
    await page.click('#fov [data-sh=upgo]');
    check('…and sends it',await until(page,()=>/Sent 1 file/.test((document.getElementById('ftray')||{}).textContent||''),null,10000)&&!!items().find(x=>x.title==='dropped.txt'));
    await page.click('#ftray [data-f=traydone]').catch(()=>{});
    await page.evaluate(()=>{const dt=new DataTransfer();dt.items.add(new File([new Uint8Array([137,80,78,71])],'image.png',{type:'image/png'}));document.dispatchEvent(new ClipboardEvent('paste',{clipboardData:dt,bubbles:true,cancelable:true}))});
    check('a pasted picture opens the send sheet',await opened());
    await page.click('#fov [data-sh=upcancel]');
    /* two at a time: three files, at most two moving */
    await throttle(ctx,page,4*MB);
    await page.setInputFiles('#fpick',[f3,f6,f20]);await until(page,()=>!!document.querySelector('#fov [data-sh=upgo]'));await page.click('#fov [data-sh=upgo]');
    let most=0;const t0=Date.now();while(Date.now()-t0<4000){const js=await job(page);most=Math.max(most,js.filter(j=>j.st==='up'||j.st==='check').length);await sleep(100)}
    check('three files: at most two send at once',most===2,String(most));
    await shot(page,'upload-desktop-light-three.png');
    for(const j of await job(page))await page.evaluate(k=>window.filesUploads.act('cancel',k),j.k);
    let none=false;for(let i=0;i<30&&!none;i++){none=(await partials()).length===0;if(!none)await sleep(150)}
    check('…cancelled, nothing is left on this computer',none);
    check('desktop: no page errors',errs.length===0,errs.join(' | '));
    await ctx.close();
  }finally{await browser.close();srv.kill();try{fs.rmSync(home,{recursive:true,force:true})}catch(e){}}
  console.log(fails?'FAIL: '+fails+' upload UI check(s)':'OK: all upload UI checks passed');process.exit(fails?1:0)
})().catch(e=>{console.log('  FAIL upload UI crashed: '+(e&&e.stack||e));process.exit(1)});
