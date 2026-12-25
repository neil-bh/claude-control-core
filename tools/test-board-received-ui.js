#!/usr/bin/env node
// From you in Files (board_received.py, 0.39.0; the Files page's From you tab since 0.52.0). Throwaway board (fake HOME,
// BOARD_NO_PUSH, demo data, /events aborted); `tmux` and `projid` are STUBS on PATH that only log, so "Send to session"
// types into a stub pane, never real tmux. Proves, at desktop and phone width: Files has three tabs (From Claude, From
// you, server); Upload takes files chosen with the file picker (two at once, with a caption and a project) and a picture
// pasted from the clipboard, and they arrive in From you (and not in From Claude); a received picture opens in the
// viewer; "Send to session…" lists the running session and types the line into its stub pane; the Share sheet's landing
// (/files/from-you?received=<id>, and an old /?received= link) says what arrived and offers Send to session; nothing
// scrolls sideways; a visitor has none of it. Needs remote-browser's playwright (RB=); SKIP without it.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP received UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP received UI: no cached Chromium');process.exit(0)}
const BIN=path.join(__dirname,'../server/bin');
const OUT=process.env.OUT||'';
const shot=(page,name)=>OUT?page.screenshot({path:path.join(OUT,name)}):null;
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||8000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(120)}return false}
(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','board-received-ui-'));
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const STORE=path.join(home,'.local/state/claude-board/shares'),INBOX=path.join(home,'bridge-inbox'),STUB=path.join(home,'stub'),TLOG=path.join(home,'tmux.log');
  fs.mkdirSync(INBOX);fs.mkdirSync(STUB);
  fs.writeFileSync(path.join(STUB,'tmux'),'#!/bin/sh\nprintf "%s\\n" "$*" >> "'+TLOG+'"\ncase "$1" in list-sessions) echo demo-sess;; list-panes) case "$*" in *" -a "*) printf "demo-sess\\tclaude\\n";; esac;; esac\nexit 0\n',{mode:0o755});
  fs.writeFileSync(path.join(STUB,'projid'),'#!/bin/sh\n[ "$1" = list ] && echo "demo-sess other-proj"\nexit 0\n',{mode:0o755});
  const sleeper=cp.spawn('sleep',['600'],{stdio:'ignore'});  /* a live pid for the stub session's registry entry */
  process.on('exit',()=>{for(const c of [sleeper])try{if(c)c.kill('SIGKILL')}catch(e){}});  // every exit path stops what this test started (a board left per selftest run, 18 Nov)
  fs.writeFileSync(path.join(home,'.claude/sessions/1.json'),JSON.stringify({pid:sleeper.pid,tmux:'demo-sess:@1.%77'}));
  const env=Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',BOARD_USAGE_SAMPLER:'0',CLAUDE_ACTIVITY_DIR:path.join(home,'act'),
    BOARD_CONTROL_AUDIT:path.join(home,'audit.log'),BOARD_SHARES_DIR:STORE,BOARD_BRIDGE_INBOX:INBOX,PATH:STUB+':'+process.env.PATH});
  const sent=(()=>{const f=path.join(home,'sent.txt');fs.writeFileSync(f,'a session handed this over');
    return cp.execFileSync(path.join(BIN,'claude-control'),['put',f,'From a session','--project','demo-sess','--notify','none'],{env,encoding:'utf8'}).trim().split('/').pop()})();
  const meta=id=>JSON.parse(fs.readFileSync(path.join(STORE,id,'meta.json'),'utf8'));
  const received=()=>fs.readdirSync(STORE).filter(n=>/^[A-Za-z0-9_-]{12}$/.test(n)).map(meta).filter(m=>m.dir==='in');
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const srv=cp.spawn(path.join(BIN,'board'),['--serve','127.0.0.1:'+port],{env,stdio:'ignore'});
  process.on('exit',()=>{for(const c of [srv])try{if(c)c.kill('SIGKILL')}catch(e){}});  // every exit path stops what this test started (a board left per selftest run, 18 Nov)
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<60;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  const OWNER={'Tailscale-User-Login':'owner@test'};
  const png=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==','base64');
  const browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  try{
    for(const [label,opts] of [['desktop',{viewport:{width:1600,height:950}}],['phone',{viewport:{width:390,height:844},isMobile:true,hasTouch:true,deviceScaleFactor:2,userAgent:'Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0 Mobile Safari/537.36'}]]){
      for(const owner of [true,false]){
        const tag=label+(owner?' owner: ':' visitor: ');
        const ctx=await browser.newContext(Object.assign({extraHTTPHeaders:owner?OWNER:{}},opts));
        await ctx.route(/\/events(\?|$)/,r=>r.abort());await ctx.route('**/term/**',r=>r.fulfill({status:200,contentType:'text/html',body:'<html></html>'}));
        const page=await ctx.newPage();const errs=[];page.on('pageerror',e=>errs.push(e.message));
        if(!owner){
          const r=await page.goto(base+'/files/from-you?demo=1');
          check(tag+'no From you or upload for a visitor (/files/ refused)',r.status()===403&&!/fpick|boardReceived/.test(await page.content()),String(r.status()));
          await ctx.close();continue}
        await page.goto(base+'/files/?demo=1');await until(page,()=>!!window.boardFilesPage);
        const row=id=>'#flist [data-id="'+id+'"]';
        const tab=async t=>{await page.locator('[data-tab='+t+']:visible').first().click();await until(page,t=>window.boardFilesPage.state().tab===t,t)};
        check(tag+'Files has three tabs, From Claude selected',await until(page,()=>{const t=[].filter.call(document.querySelectorAll('[data-tab]'),e=>e.offsetParent);const n=t.map(e=>e.textContent.replace(/\d+/g,'').trim());
          return n.length===3&&/From Claude/.test(n[0])&&/From (you|Owner|Nell)/.test(n[1])&&/Server/.test(n[2])&&t[0].getAttribute('aria-selected')==='true'}),
          await page.evaluate(()=>JSON.stringify([].filter.call(document.querySelectorAll('[data-tab]'),e=>e.offsetParent).map(e=>[e.textContent,e.getAttribute('aria-selected')]))));
        check(tag+'From Claude shows the session\'s item',await until(page,s=>!!document.querySelector(s),row(sent)));
        await tab('you');
        check(tag+'From you does not list the sent item; the address says /files/from-you',await until(page,s=>!document.querySelector(s)&&location.pathname==='/files/from-you',row(sent)));
        const n0=received().length;
        await page.setInputFiles('#fpick',[{name:'one-'+label+'.png',mimeType:'image/png',buffer:png},{name:'notes '+label+'.txt',mimeType:'text/plain',buffer:Buffer.from('hello '+label)}]);
        check(tag+'two chosen files are queued in the upload sheet',await until(page,()=>document.querySelectorAll('#fov .ql li').length===2&&/2 files/.test(document.querySelector('#fov h2').textContent)));
        check(tag+'the project picker lists the board\'s projects',await until(page,()=>[].some.call(document.querySelectorAll('#fupproj option'),o=>o.value==='other-proj')));
        await page.fill('#fupcap','Two for you '+label);await page.selectOption('#fupproj','other-proj');
        await shot(page,'received-'+label+'-queued.png');
        await page.click('#fov [data-sh=upgo]');
        check(tag+'Send uploads them: "Sent 2 files to this computer"',await until(page,()=>/Sent 2 files to this computer/.test((document.getElementById('ftray')||{}).textContent||''),null,10000));
        const got=received().filter(m=>m.caption==='Two for you '+label);
        check(tag+'…kept on this computer with the caption, project and device',got.length===2&&got.every(m=>m.project==='other-proj'&&m.from===(label==='phone'?'phone':'laptop'))&&received().length===n0+2,JSON.stringify(got.map(m=>[m.name,m.from,m.project])));
        check(tag+'…with copies and caption sidecars in the bridge inbox',got.every(m=>m.bridge&&fs.existsSync(m.bridge)&&JSON.parse(fs.readFileSync(m.bridge+'.json','utf8')).caption==='Two for you '+label));
        const pic=(got.find(m=>/\.png$/.test(m.name))||{}).id;
        check(tag+'they appear in From you',await until(page,s=>!!document.querySelector(s),row(pic)));
        const rowInfo=await page.evaluate(id=>({m:(document.querySelector('#flist [data-id="'+id+'"] .m')||{}).textContent||'',d:window.boardFilesPage.find(id).desc}),pic);
        check(tag+'the row says where it came from and who it is for',new RegExp('^'+(label==='phone'?'Phone':'Laptop')+' · for Other Proj').test(rowInfo.m)&&rowInfo.d==='Two for you '+label,JSON.stringify(rowInfo));
        await page.click('#ftray [data-f=traydone]').catch(()=>{});
        /* paste a picture from the clipboard */
        await page.evaluate(b64=>{const bin=atob(b64),u=new Uint8Array(bin.length);for(let i=0;i<bin.length;i++)u[i]=bin.charCodeAt(i);
          const dt=new DataTransfer();dt.items.add(new File([u],'image.png',{type:'image/png'}));document.dispatchEvent(new ClipboardEvent('paste',{clipboardData:dt,bubbles:true}))},png.toString('base64'));
        check(tag+'a pasted picture is queued',await until(page,()=>/pasted-/.test((document.querySelector('#fov .ql')||{}).textContent||'')));
        const n1=received().length;
        await page.click('#fov [data-sh=upgo]');
        check(tag+'…and arrives in From you',await until(page,()=>/Sent 1 file to this computer/.test((document.getElementById('ftray')||{}).textContent||''),null,10000)&&received().length===n1+1);
        const pasted=received().find(m=>/^pasted-/.test(m.name));
        check(tag+'…as a picture named pasted-<time>.png, no caption carried over',!!pasted&&/\.png$/.test(pasted.name)&&pasted.caption==='',pasted&&pasted.name);
        await page.click('#ftray [data-f=traydone]').catch(()=>{});
        await until(page,s=>!!document.querySelector(s),row(pic));
        if(label==='desktop')await page.dblclick(row(pic)+' .nm');else await page.click(row(pic)+' .nm');
        check(tag+'a received picture opens in the viewer from /s/<id>',await until(page,id=>{const p=document.querySelector('#shview .pic img');return p&&p.getAttribute('src').indexOf('s/'+id)>=0},pic));
        await page.click('#shview .vx');await sleep(250);
        /* Send to session… types into the STUB pane */
        fs.writeFileSync(TLOG,'');
        await page.hover(row(pic));await page.click(row(pic)+' [data-f=item]');await page.click('#fov [data-act=send]');
        check(tag+'Send to session… lists the running session',await until(page,()=>!!document.querySelector('#fsess [data-sh=to][data-s=demo-sess]')));
        await page.click('#fsess [data-sh=to][data-s=demo-sess]');
        check(tag+'…says it was sent',await until(page,()=>/Sent to Demo Sess/.test((document.getElementById('fsnack')||{}).textContent||'')));
        const calls=fs.readFileSync(TLOG,'utf8'),pm=meta(pic);
        check(tag+'…and typed the line into the stub pane, then Enter',calls.indexOf('send-keys -t %77 -l -- the owner sent you a file: '+pm.bridge+' — Two for you '+label+' (for other-proj)')>=0&&/send-keys -t %77 Enter/.test(calls),calls.slice(-300));
        check(tag+'the item then knows it was sent to demo-sess',await until(page,id=>(window.boardFilesPage.find(id).sentTo||[]).some(x=>x.s==='demo-sess'),pic,10000));
        if(label==='desktop'){await page.click(row(pic)+' .nm');
          check(tag+'…and its details say so',await until(page,()=>/Sent todemo-sess/.test(document.getElementById('fpane').textContent)))}
        const fit=await page.evaluate(()=>({doc:document.documentElement.scrollWidth<=innerWidth+1,rows:[].every.call(document.querySelectorAll('#flist [data-id]'),r=>r.getBoundingClientRect().right<=innerWidth+1)}));
        check(tag+'From you fits the screen (no sideways scroll)',fit.doc&&fit.rows,JSON.stringify(fit));
        await shot(page,'received-'+label+'-list.png');
        await tab('claude');
        check(tag+'From Claude does not list received items',await until(page,([s,p])=>!!document.querySelector('#flist [data-id="'+s+'"]')&&!document.querySelector('#flist [data-id="'+p+'"]'),[sent,pic]));
        /* the Share sheet's landing, and an old link to it */
        await page.goto(base+'/?demo=1&received='+pic);
        check(tag+'the Share sheet landing (an old /?received= link redirects) opens From you with its message',/\/files\/from-you/.test(page.url())&&await until(page,()=>/Received 1 item from your Share sheet/.test((document.getElementById('fsnack')||{}).textContent||'')&&/Send to session/.test(document.getElementById('fsnack').textContent),null,10000),page.url());
        check(tag+'…and takes ?received= out of the address',await page.evaluate(()=>!/received=/.test(location.search)));
        await shot(page,'received-'+label+'-landing.png');
        check(tag+'no page errors',errs.length===0,errs.join(' | '));
        await ctx.close();
      }
    }
  }finally{await browser.close();srv.kill();sleeper.kill();fs.rmSync(home,{recursive:true,force:true})}
  console.log(fails?'FAIL: '+fails+' received UI check(s)':'OK: all received UI checks passed');process.exit(fails?1:0)
})().catch(e=>{console.log('  FAIL received UI crashed: '+e.message);process.exit(1)});
