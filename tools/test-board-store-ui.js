#!/usr/bin/env node
// Share store in Files (board_store.py, 0.34.0; the Files page at /files/ since 0.52.0). Throwaway board (fake HOME,
// BOARD_NO_PUSH, demo data, /events aborted); items are put with the real claude-control CLI into the fake HOME's store.
// Proves, at desktop and phone width: the board's Files button counts unseen items; a store item shows in Files with
// its size, bold until seen, and this computer records "seen"; the delivery receipt; the item menu downloads, edits the
// caption and deletes (after a confirm); a picture opens in the viewer through /s/<id>; nothing scrolls sideways; a
// visitor gets no Files (403) and no store script. Needs remote-browser's playwright (RB=); SKIP without it.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP share store UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP share store UI: no cached Chromium');process.exit(0)}
const BIN=path.join(__dirname,'../server/bin');
const OUT=process.env.OUT||'';
const shot=(page,name)=>OUT?page.screenshot({path:path.join(OUT,name)}):null;
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||8000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(120)}return false}
(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','board-store-ui-'));
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const STORE=path.join(home,'.local/state/claude-board/shares'),AUDIT=path.join(home,'audit.log');
  const env=Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',CLAUDE_ACTIVITY_DIR:path.join(home,'act'),BOARD_CONTROL_AUDIT:AUDIT,BOARD_SHARES_DIR:STORE});
  const put=(name,data,caption,extra)=>{const f=path.join(home,'src',name);fs.mkdirSync(path.dirname(f),{recursive:true});fs.writeFileSync(f,data);
    const out=cp.execFileSync(path.join(BIN,'claude-control'),['put',f,caption,'--project','demo-store','--title',name].concat(extra||[]),{env,encoding:'utf8'});return out.trim().split('/').pop()};
  const meta=id=>JSON.parse(fs.readFileSync(path.join(STORE,id,'meta.json'),'utf8'));
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const srv=cp.spawn(path.join(BIN,'board'),['--serve','127.0.0.1:'+port],{env,stdio:'ignore'});
  process.on('exit',()=>{for(const c of [srv])try{if(c)c.kill('SIGKILL')}catch(e){}});  // every exit path stops what this test started (a board left per selftest run, 18 Nov)
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<60;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  const OWNER={'Tailscale-User-Login':'owner@test'};
  const png=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==','base64');
  const browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  try{
    for(const [label,opts] of [['desktop',{viewport:{width:1600,height:950}}],['phone',{viewport:{width:390,height:844},isMobile:true,hasTouch:true,deviceScaleFactor:2}]]){
      const longName='a-rather-long-build-name-that-could-push-the-drawer-sideways-'+label+'.apk';
      const apk=put(longName,Buffer.alloc(3*1024*1024,1),'Release build for the phone, '+label);
      const pic=put('capture-'+label+'.png',png,'A capture to look at');
      /* 0.35.0 receipts: one item says it reached the phone (written as the board's notifier would), one failed */
      const sent=put('sent-'+label+'.txt','sent '+label,'Delivered one',['--notify','none']),lost=put('lost-'+label+'.txt','lost '+label,'Failed one',['--notify','none']);
      const at=Date.now()/1000-60;
      for(const [id,ok] of [[sent,true],[lost,false]]){const m=meta(id);m.notified={v:1,sha256:m.sha256,at:at,push:ok?{at:at,ok:true,n:1}:{at:at,ok:false,n:0,err:'no phone or browser has alerts switched on'}};
        fs.writeFileSync(path.join(STORE,id,'meta.json'),JSON.stringify(m))}
      for(const owner of [true,false]){
        const tag=label+(owner?' owner: ':' visitor: ');
        const ctx=await browser.newContext(Object.assign({extraHTTPHeaders:owner?OWNER:{},acceptDownloads:true},opts));
        await ctx.route(/\/events(\?|$)/,r=>r.abort());await ctx.route('**/term/**',r=>r.fulfill({status:200,contentType:'text/html',body:'<html></html>'}));
        const page=await ctx.newPage();const errs=[];page.on('pageerror',e=>errs.push(e.message));
        await page.goto(base+'/?demo=1');await until(page,()=>!!window.boardApp);
        if(!owner){
          await sleep(1200);
          const v=await page.evaluate(()=>({api:!!window.boardStore,btn:!document.getElementById('sharesbtn')||document.getElementById('sharesbtn').hidden}));
          const r=await page.goto(base+'/files/?demo=1');const body=await page.content();
          check(tag+'no Files for a visitor: no button, no store script, /files/ refused',!v.api&&!v.files&&v.btn&&r.status()===403&&!/Release build/.test(body),JSON.stringify(v)+' '+r.status());
          check(tag+'no page errors',errs.length===0,errs.join(' | '));await ctx.close();continue}
        check(tag+'unseen store items count on the board\'s Files button',await until(page,()=>{const n=document.getElementById('sharesn');return !!n&&!n.hidden&&+n.textContent>=3},null,10000),
          await page.evaluate(()=>(document.getElementById('sharesn')||{}).outerHTML));
        await page.goto(base+'/files/?demo=1');await until(page,()=>!!window.boardFilesPage);
        const row=id=>'#flist [data-id="'+id+'"]';
        check(tag+'the store item shows in Files',await until(page,s=>!!document.querySelector(s),row(apk)),apk);
        check(tag+'a new item is bold (unread) while Files is open',await until(page,s=>{const r=document.querySelector(s);return !!r&&r.classList.contains('unread')},row(apk)));
        check(tag+'Files showing it records "seen" on this computer',await until(page,()=>true)&&await (async()=>{for(let i=0;i<40;i++){if(meta(apk).seen&&meta(pic).seen)return true;await sleep(150)}return false})(),JSON.stringify(meta(apk).seen));
        check(tag+'…and the board\'s count is gone (the Files badge says 0 unseen)',await (await page.request.get(base+'/api/files/badge')).json().then(j=>j.unseen===0));
        check(tag+'a failed delivery says "not delivered" on its row, a good one does not',await until(page,([a,b])=>{const t=id=>(document.querySelector('#flist [data-id="'+id+'"] .m')||{}).textContent||'';return /not delivered/.test(t(b))&&!/not delivered/.test(t(a))},[sent,lost]));
        if(label==='desktop'){
          await page.click(row(sent)+' .nm');
          check(tag+'the details pane has the receipt: "sent to phone HH:MM · seen HH:MM"',await until(page,()=>{const d=[].find.call(document.querySelectorAll('#fpane dt'),x=>x.textContent==='Delivery');return !!d&&/^sent to phone \d\d:\d\d( · seen \d\d:\d\d)?$/.test(d.nextElementSibling.textContent)}),
            await page.evaluate(()=>document.getElementById('fpane').textContent.slice(0,300)));
          await page.click(row(apk)+' .nm');
          check(tag+'…and the caption, with a Download link to /s/<id>/dl',await until(page,id=>{const p=document.getElementById('fpane'),c=p.querySelector('.cap'),a=p.querySelector('a[download]');return !!c&&/Release build/.test(c.textContent)&&!!a&&a.getAttribute('href')==='/s/'+id+'/dl'},apk));
        }
        const info=await page.evaluate(s=>(document.querySelector(s+' .m')||{}).textContent||'',row(apk));
        check(tag+'the row shows its size',/3\.0 MB/.test(info),info);
        const fit=await page.evaluate(()=>({doc:document.documentElement.scrollWidth<=innerWidth+1,rows:[].every.call(document.querySelectorAll('#flist [data-id]'),r=>r.getBoundingClientRect().right<=innerWidth+1)}));
        check(tag+'Files fits the screen (no sideways scroll, a long name shortens)',fit.doc&&fit.rows,JSON.stringify(fit));
        await shot(page,'store-'+label+'-files.png');
        /* the item menu */
        const menu=async id=>{await page.hover(row(id));await page.click(row(id)+' [data-f=item]');await until(page,()=>!!document.querySelector('#fov .sheet'))};
        await menu(apk);
        check(tag+'⋮ opens a menu with Download, Edit caption and Delete',await page.evaluate(()=>{const m=document.querySelector('#fov');return !!m&&!!m.querySelector('[data-act=dl]')&&/Edit caption/.test(m.textContent)&&!!m.querySelector('[data-act=del]')}));
        await sleep(400);const mr=await page.evaluate(()=>{const r=document.querySelector('#fov .sheet').getBoundingClientRect();return {l:r.left,r:r.right,t:r.top,b:r.bottom,w:innerWidth,h:innerHeight}});
        check(tag+'the menu is on screen',mr.l>=-1&&mr.r<=mr.w+1&&mr.t>=-1&&mr.b<=mr.h+1,JSON.stringify(mr));
        await shot(page,'store-'+label+'-menu.png');
        const [dl]=await Promise.all([page.waitForEvent('download',{timeout:10000}).catch(()=>null),page.click('#fov [data-act=dl]')]);
        check(tag+'Download downloads the file',!!dl&&dl.suggestedFilename()===longName,dl&&dl.suggestedFilename());
        await menu(apk);await page.click('#fov [data-act=caption]');
        await page.fill('#fcap','Signed build, install me');await page.click('#fov [data-sh=capsave]');
        check(tag+'Edit caption saves it on this computer',await until(page,()=>!document.getElementById('fov'))&&await (async()=>{for(let i=0;i<30;i++){if(meta(apk).caption==='Signed build, install me')return true;await sleep(150)}return false})()
          &&await page.evaluate(id=>window.boardFilesPage.find(id).desc==='Signed build, install me',apk));
        /* a picture opens in the viewer, served from the store */
        if(label==='desktop')await page.dblclick(row(pic)+' .nm');else await page.click(row(pic)+' .nm');
        check(tag+'a picture opens in the viewer from /s/<id>',await until(page,id=>{const p=document.querySelector('#shview .pic img');return p&&p.getAttribute('src').indexOf('s/'+id)>=0},pic));
        await page.click('#shview .vx');await sleep(250);
        check(tag+'opening an item takes its bold away',await page.evaluate(id=>{const r=document.querySelector('#flist [data-id="'+id+'"]');return !!r&&!r.classList.contains('unread')},pic));
        /* Delete, with a confirm */
        await menu(apk);await page.click('#fov [data-act=del]');
        check(tag+'Delete asks first',await until(page,()=>!!document.querySelector('#fov [data-sh=delyes]'))&&fs.existsSync(path.join(STORE,apk)));
        await page.click('#fov [data-sh=cancel]');
        check(tag+'Keep leaves it',await until(page,()=>!document.getElementById('fov'))&&fs.existsSync(path.join(STORE,apk))&&await page.evaluate(s=>!!document.querySelector(s),row(apk)));
        await menu(apk);await page.click('#fov [data-act=del]');await page.click('#fov [data-sh=delyes]');
        check(tag+'Delete removes it from Files and this computer',await until(page,s=>!document.querySelector(s),row(apk))&&!fs.existsSync(path.join(STORE,apk)));
        await page.reload();await until(page,()=>!!window.boardFilesPage);await sleep(400);
        const bold=await page.evaluate(()=>document.querySelectorAll('#flist [data-sid].unread').length);
        check(tag+'opened again: nothing is bold (all seen)',bold===0,String(bold));
        check(tag+'no page errors',errs.length===0,errs.join(' | '));
        await ctx.close();
      }
    }
  }finally{await browser.close();srv.kill();fs.rmSync(home,{recursive:true,force:true})}
  console.log(fails?'FAIL: '+fails+' share store UI check(s)':'OK: all share store UI checks passed');process.exit(fails?1:0)
})().catch(e=>{console.log('  FAIL share store UI crashed: '+e.message);process.exit(1)});
