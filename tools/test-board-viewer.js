#!/usr/bin/env node
// The viewer (0.38.0; board_viewer.py, opened from Files at /files/ since 0.52.0): a shared file full screen, and Files'
// grid. Throwaway board (fake HOME, BOARD_NO_PUSH, demo data, /events aborted); items are put with the real claude-control
// CLI into the fake HOME's store. Proves, at desktop and phone width: pinned items come first; a picture opens in the
// viewer (not a new tab) fitted, and zooms (wheel on a desktop, double-tap on a phone) and fits again; prev/next (arrow
// keys / the side buttons) move through Files' items without adding history steps; a video gets the browser's player,
// Markdown its formatted frame, text a monospace view with a wrap toggle, an .apk a card with Download; a slugged item
// says "v3 of 3" and its picker shows an earlier version; Download and Copy link point at /s/<id>; Edit caption and
// Delete (after a confirm) work from the viewer; Esc closes the viewer and leaves the list, Back after that leaves Files
// for the board in one step (never about:blank), even when a viewer is closed and another opened at once; the grid shows
// thumbnails and is remembered after a reload; nothing is wider than the phone; no page errors.
// Needs remote-browser's playwright (RB=); SKIP without it. OUT=<dir> saves screenshots.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP viewer UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP viewer UI: no cached Chromium');process.exit(0)}
const BIN=path.join(__dirname,'../server/bin');
const OUT=process.env.OUT||'';
if(OUT)fs.mkdirSync(OUT,{recursive:true});
const shot=(page,name)=>OUT?page.screenshot({path:path.join(OUT,name)}):null;
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||8000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(120)}return false}
(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','board-viewer-ui-'));
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const STORE=path.join(home,'.local/state/claude-board/shares');
  const env=Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',CLAUDE_ACTIVITY_DIR:path.join(home,'act'),BOARD_CONTROL_AUDIT:path.join(home,'audit.log'),BOARD_SHARES_DIR:STORE});
  const SRC=path.join(home,'src');fs.mkdirSync(SRC,{recursive:true});
  const put=(f,caption,extra)=>cp.execFileSync(path.join(BIN,'claude-control'),['put',f,caption,'--project','demo-view','--notify','none'].concat(extra||[]),{env,encoding:'utf8'}).trim().split('/').pop();
  const write=(name,data)=>{const f=path.join(SRC,name);fs.writeFileSync(f,data);return f};
  // a real picture (1600x1000 with a grid, so zoom shows) and a real video, made here
  const py=`from PIL import Image, ImageDraw\nim=Image.new('RGB',(1600,1000),(30,60,110))\nd=ImageDraw.Draw(im)\nfor x in range(0,1600,100): d.line([(x,0),(x,1000)],fill=(240,200,60),width=3)\nfor y in range(0,1000,100): d.line([(0,y),(1600,y)],fill=(240,200,60),width=3)\nd.ellipse([600,300,1000,700],fill=(220,60,90))\nim.save('${path.join(SRC,'grid-shot.png')}')`;
  try{cp.execFileSync('python3',['-c',py])}catch(e){cp.execFileSync('ffmpeg',['-loglevel','error','-y','-f','lavfi','-i','testsrc=size=1600x1000','-frames:v','1',path.join(SRC,'grid-shot.png')])}
  let haveVideo=true;try{cp.execFileSync('ffmpeg',['-loglevel','error','-y','-f','lavfi','-i','testsrc=size=320x240:rate=10','-t','2','-pix_fmt','yuv420p',path.join(SRC,'clip.mp4')])}catch(e){haveVideo=false;write('clip.mp4',Buffer.alloc(2048,0))}
  const ids={};
  ids.apk=put(write('build.apk',Buffer.alloc(150000,7)),'A build to install');
  ids.txt=put(write('server.log','line one\n'+'a very long log line that goes on and on '.repeat(12)+'\nline three\n'),'The server log');
  ids.md=put(write('notes.md','# Notes\n\nSome *formatted* words.\n'),'Notes');
  ids.vid=put(path.join(SRC,'clip.mp4'),'A clip');
  const ed=path.join(SRC,'editor.html');
  for(const n of [1,2,3]){fs.writeFileSync(ed,'<title>Editor</title><body style="background:#fff"><h1>Editor v'+n+'</h1></body>');ids.ed=put(ed,'The editor',['--slug','editor'])}
  ids.pic=put(path.join(SRC,'grid-shot.png'),'A screenshot with a grid');
  for(const l of ['desktop','phone'])ids['del'+l]=put(write('delete-me-'+l+'.txt','to be deleted '+l),'Delete me');
  ids.pin=put(write('pinned.txt','pinned text'),'The pinned one');
  cp.execFileSync(path.join(BIN,'claude-control'),['pin',ids.pin],{env});
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const srv=cp.spawn(path.join(BIN,'board'),['--serve','127.0.0.1:'+port],{env,stdio:'ignore'});
  process.on('exit',()=>{for(const c of [srv])try{if(c)c.kill('SIGKILL')}catch(e){}});  // every exit path stops what this test started (a board left per selftest run, 18 Nov)
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<60;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  const browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  try{
    for(const [label,opts] of [['desktop',{viewport:{width:1500,height:950}}],['phone',{viewport:{width:390,height:844},isMobile:true,hasTouch:true,deviceScaleFactor:2}]]){
      const tag=label+': ',phone=label==='phone';
      const ctx=await browser.newContext(Object.assign({extraHTTPHeaders:{'Tailscale-User-Login':'owner@test'},acceptDownloads:true},opts));
      await ctx.grantPermissions(['clipboard-read','clipboard-write'],{origin:base});
      await ctx.route(/\/events(\?|$)/,r=>r.abort());await ctx.route('**/term/**',r=>r.fulfill({status:200,contentType:'text/html',body:'<html></html>'}));
      const page=await ctx.newPage();const errs=[];page.on('pageerror',e=>errs.push(e.message));
      await page.goto(base+'/?demo=1');await until(page,()=>!!window.boardApp);const u0=page.url();
      await page.goto(base+'/files/?demo=1');await until(page,()=>!!window.boardFilesPage);const uf=page.url();
      const row=id=>'#flist [data-id="'+id+'"]';
      const openIt=async id=>{if(phone)await page.click(row(id)+' .nm');else await page.dblclick(row(id)+' .nm')};
      const gone=()=>!document.getElementById('shview');
      await until(page,s=>!!document.querySelector(s),row(ids.pic));
      const first=await page.evaluate(()=>{const r=document.querySelector('#flist [data-id]');return r&&{id:r.dataset.id,pin:r.classList.contains('pin')}});
      check(tag+'a pinned item comes first, in the Pinned row',first&&first.id===ids.pin&&first.pin,JSON.stringify(first));
      /* a picture: opens in the viewer, fitted */
      await openIt(ids.pic);
      check(tag+'a picture opens in the full-screen viewer, not a new tab',await until(page,()=>{const s=window.boardViewer.state();return s&&s.kind==='image'&&s.fit>0}));
      check(tag+'…fitted to the screen',await until(page,()=>{const s=window.boardViewer.state(),i=document.querySelector('#shview .pic img'),b=document.querySelector('#shview .pic').getBoundingClientRect(),r=i.getBoundingClientRect();
        return Math.abs(s.s-s.fit)<1e-3&&s.fit<1&&r.width<=b.width+1&&r.height<=b.height+1&&(Math.abs(r.width-b.width)<2||Math.abs(r.height-b.height)<2)}));
      const meta=await page.evaluate(()=>({t:document.querySelector('#shview .vt b').textContent,m:document.querySelector('#shview .vme').textContent,c:(document.querySelector('#shview .vcs')||{}).textContent||''}));
      check(tag+'title, position, project and time in the header; the caption in its own line',meta.t==='grid-shot.png'&&/\d+ of \d+/.test(meta.m)&&/demo.view/i.test(meta.m)&&/ago|now|\d\d:\d\d/.test(meta.m)&&/A screenshot with a grid/.test(meta.c),JSON.stringify(meta));
      await sleep(250);await shot(page,'viewer-'+label+'-image.png');
      const s0=(await page.evaluate(()=>window.boardViewer.state())).s;
      if(!phone){const b=await page.locator('#shview .pic').boundingBox();await page.mouse.move(b.x+b.width/2,b.y+b.height/2);for(let i=0;i<4;i++){await page.mouse.wheel(0,-240);await sleep(60)}}
      else{const b=await page.locator('#shview .pic').boundingBox();await page.touchscreen.tap(b.x+b.width/2,b.y+b.height/2);await sleep(90);await page.touchscreen.tap(b.x+b.width/2,b.y+b.height/2)}
      check(tag+(phone?'double-tap zooms in':'the wheel zooms in'),await until(page,s0=>window.boardViewer.state().s>s0*1.5,s0),JSON.stringify(await page.evaluate(()=>window.boardViewer.state())));
      await sleep(200);await shot(page,'viewer-'+label+'-zoomed.png');
      if(phone){const b=await page.locator('#shview .pic').boundingBox();await sleep(450);await page.touchscreen.tap(b.x+b.width/2,b.y+b.height/2);await sleep(90);await page.touchscreen.tap(b.x+b.width/2,b.y+b.height/2)}
      else await page.dblclick('#shview .pic');
      check(tag+'double-tap fits it again',await until(page,()=>{const s=window.boardViewer.state();return Math.abs(s.s-s.fit)<1e-3}));
      /* prev / next: no new history steps */
      const hv=await page.evaluate(()=>history.length),st0=await page.evaluate(()=>window.boardViewer.state());
      if(phone)await page.click('#shview .vnext');else await page.keyboard.press('ArrowRight');
      const st1=await page.evaluate(()=>window.boardViewer.state());
      check(tag+'next moves to the following item',st1.i===st0.i+1&&st1.id!==st0.id,JSON.stringify([st0,st1]));
      if(phone)await page.click('#shview .vprev');else await page.keyboard.press('ArrowLeft');
      check(tag+'prev comes back to the picture',(await page.evaluate(()=>window.boardViewer.state())).id===ids.pic);
      check(tag+'moving adds no history step',await page.evaluate(()=>history.length)===hv);
      // Files' order is the viewer's order: go to each kind through the viewer's own list
      const step=async id=>{const s=await page.evaluate(()=>window.boardViewer.state());const j=s.ids.indexOf(id);if(j<0)return false;
        await page.evaluate(d=>window.boardViewer.go(d),j-s.i);return (await page.evaluate(()=>window.boardViewer.state())).id===id};
      check(tag+'stepping reaches the video',await step(ids.vid));
      check(tag+'a video gets the browser\'s player from /s/<id>',await until(page,id=>{const v=document.querySelector('#shview video');return v&&v.controls&&v.getAttribute('src')==='/s/'+id},ids.vid));
      if(haveVideo)check(tag+'…and it can play (metadata loaded through Range)',await until(page,()=>{const v=document.querySelector('#shview video');return v&&v.readyState>=1&&v.duration>1},null,10000));
      await shot(page,'viewer-'+label+'-video.png');
      await step(ids.md);
      check(tag+'Markdown opens formatted in a frame, with the "Show as written" toggle',await until(page,id=>{const f=document.querySelector('#shview iframe');return f&&f.getAttribute('src').indexOf('/s/'+id+'?view=frame')===0&&!!document.querySelector('#shview .vmode')},ids.md));
      await step(ids.txt);
      check(tag+'text opens in monospace',await until(page,()=>{const p=document.querySelector('#shview pre.vpre');return p&&/line three/.test(p.textContent)&&/mono/i.test(getComputedStyle(p).fontFamily)}));
      const w0=await page.evaluate(()=>document.querySelector('#shview pre.vpre').classList.contains('wrap'));
      await page.click('#shview .vwrap');
      const w1=await page.evaluate(()=>{const p=document.querySelector('#shview pre.vpre');return {wrap:p.classList.contains('wrap'),ws:getComputedStyle(p).whiteSpace}});
      check(tag+'the wrap toggle switches wrapping',w1.wrap===!w0&&(w1.wrap?/pre-wrap/.test(w1.ws):w1.ws==='pre'),JSON.stringify([w0,w1]));
      await page.click('#shview .vwrap');
      await shot(page,'viewer-'+label+'-text.png');
      await step(ids.apk);
      const card=await page.evaluate(()=>{const c=document.querySelector('#shview .vcard'),a=c&&c.querySelector('a[download]');return c&&{t:c.textContent,dl:a&&a.getAttribute('href')}});
      check(tag+'anything else is a card with type, size and Download',card&&/APK file/.test(card.t)&&/146 KB/.test(card.t)&&card.dl==='/s/'+ids.apk+'/dl',JSON.stringify(card));
      await shot(page,'viewer-'+label+'-file.png');
      /* versions */
      await step(ids.ed);
      const ver=await until(page,()=>{const s=document.querySelector('#shview .vver');return s&&s.options[s.selectedIndex].textContent==='v3 of 3'&&s.options.length===3});
      check(tag+'a slugged item says "v3 of 3", with a picker',ver);
      check(tag+'HTML opens in a sandboxed frame (no same-origin)',await page.evaluate(id=>{const f=document.querySelector('#shview iframe');return !!f&&f.getAttribute('src')==='/s/'+id&&/allow-scripts/.test(f.getAttribute('sandbox'))&&!/same-origin/.test(f.getAttribute('sandbox'))},ids.ed));
      await page.selectOption('#shview .vver','1');
      check(tag+'the picker shows an earlier version (?v=1)',await until(page,id=>{const f=document.querySelector('#shview iframe');return f&&f.getAttribute('src')==='/s/'+id+'?v=1'},ids.ed));
      let fr=null;for(let i=0;i<40&&!fr;i++){fr=page.frames().find(f=>/\?v=1$/.test(f.url()));if(!fr)await sleep(100)}
      let h1='';try{h1=await fr.locator('h1').textContent({timeout:3000})}catch(e){}
      check(tag+'…which is the first version\'s content',h1==='Editor v1',h1);
      check(tag+'Download follows the version shown',await page.evaluate(id=>document.querySelector('#shview .vdl').getAttribute('href')==='/s/'+id+'/dl?v=1',ids.ed));
      await shot(page,'viewer-'+label+'-versions.png');
      await page.selectOption('#shview .vver','3');
      check(tag+'and back to the newest',await until(page,id=>document.querySelector('#shview iframe').getAttribute('src')==='/s/'+id,ids.ed));
      /* Download, Copy link */
      check(tag+'the header Download points at /s/<id>/dl',await page.evaluate(id=>document.querySelector('#shview .vdl').getAttribute('href')==='/s/'+id+'/dl',ids.ed));
      await page.click('#shview [data-vw=more]');await page.click('#shview [data-vw=copy]');
      check(tag+'Copy link copies the item\'s board address',await until(page,u=>window.boardViewer.state().copied===u,base+'/s/'+ids.ed));
      const fit=await page.evaluate(()=>{const v=document.getElementById('shview');return {doc:document.documentElement.scrollWidth<=innerWidth+1,vw:v.scrollWidth<=v.clientWidth+1,h:[...v.querySelectorAll('.vh>*,.vh .vt,.vh .vme')].filter(e=>!e.closest('[hidden]')).every(e=>{const r=e.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1})}});
      check(tag+'the viewer fits the screen (nothing sideways)',fit.doc&&fit.vw&&fit.h,JSON.stringify(fit));
      /* Edit caption and Delete from the viewer */
      ids.del=ids['del'+label];await step(ids.del);
      await page.click('#shview [data-vw=more]');await page.click('#shview [data-vw=edit]');
      await page.fill('#shview .vact textarea','Changed in the viewer');await page.click('#shview [data-vw=save]');
      check(tag+'Edit caption saves from the viewer',await until(page,()=>/Changed in the viewer/.test(document.querySelector('#shview .vcs').textContent)&&!document.querySelector('#shview .vact textarea'))
        &&JSON.parse(fs.readFileSync(path.join(STORE,ids.del,'meta.json'),'utf8')).caption==='Changed in the viewer');
      const n0=(await page.evaluate(()=>window.boardViewer.state())).n;
      await page.click('#shview [data-vw=more]');await page.click('#shview [data-vw=del]');
      check(tag+'Delete asks first',await until(page,()=>!!document.querySelector('#shview [data-vw=delyes]'))&&fs.existsSync(path.join(STORE,ids.del)));
      await shot(page,'viewer-'+label+'-delete.png');
      await page.click('#shview [data-vw=delyes]');
      check(tag+'Delete removes it (server and Files) and shows the next one',await until(page,([id,n])=>{const s=window.boardViewer.state();return s&&s.id!==id&&s.n===n-1&&!document.querySelector('#flist [data-id="'+id+'"]')},[ids.del,n0])&&!fs.existsSync(path.join(STORE,ids.del)));
      /* Esc closes the viewer; Back then leaves Files for the board, in one step */
      await page.keyboard.press('Escape');
      check(tag+'Esc closes the viewer, the list stays',await until(page,()=>!document.getElementById('shview')&&!!document.querySelector('#flist [data-id]')));
      await sleep(300);
      // closed and another opened at once: the pending Back must not take the new viewer's step
      await openIt(ids.pic);await until(page,()=>!!document.getElementById('shview'));
      await page.evaluate(([id,two])=>{document.querySelector('#shview .vx').click();const r=document.querySelector('#flist [data-id="'+id+'"] .nm');r.click();if(two)r.click()},[ids.txt,!phone]);
      await sleep(900);
      check(tag+'closing and opening at once leaves the new viewer open',await page.evaluate(id=>{const s=window.boardViewer.state();return !!s&&s.id===id},ids.txt));
      await page.goBack().catch(()=>{});
      check(tag+'Back closes that viewer, Files stays',await until(page,gone)&&page.url()===uf,page.url());
      await page.goBack().catch(()=>{});
      check(tag+'Back again leaves Files for the board (no stale steps, never about:blank)',await until(page,()=>!!window.boardApp)&&page.url()===u0,page.url());
      await page.goForward().catch(()=>{});await until(page,()=>!!window.boardFilesPage);
      /* grid */
      const toggle=async()=>{if(phone){await page.click('#fmore');await page.click('#fov [data-k=view]')}else await page.click('#fview')};
      await toggle();
      check(tag+'the grid toggle shows tiles',await until(page,()=>document.querySelectorAll('#flist .tile').length>=5));
      check(tag+'a picture\'s tile has its thumbnail from /s/<id>/thumb',await until(page,id=>{const i=document.querySelector('#flist .tile[data-id="'+id+'"] img');return i&&i.complete&&i.naturalWidth>0&&i.naturalWidth<=480&&/\/thumb\?v=1$/.test(i.getAttribute('src'))},ids.pic,10000));
      check(tag+'the pinned one is still first',await page.evaluate(id=>document.querySelector('#flist [data-id]').dataset.id===id,ids.pin));
      const gfit=await page.evaluate(()=>({doc:document.documentElement.scrollWidth<=innerWidth+1,tiles:[].every.call(document.querySelectorAll('#flist .tile'),t=>t.getBoundingClientRect().right<=innerWidth+1)}));
      check(tag+'the grid fits (no sideways scroll)',gfit.tiles&&gfit.doc,JSON.stringify(gfit));
      await sleep(300);await shot(page,'viewer-'+label+'-grid.png');
      if(phone)await page.click('#flist .tile[data-id="'+ids.vid+'"] .tt');else await page.dblclick('#flist .tile[data-id="'+ids.vid+'"] .tt');
      check(tag+'a tile opens the viewer',await until(page,id=>{const s=window.boardViewer.state();return s&&s.id===id},ids.vid));
      await page.keyboard.press('Escape');await until(page,gone);
      await page.reload();await until(page,()=>!!window.boardFilesPage);
      check(tag+'grid is remembered after a reload',await until(page,()=>document.querySelectorAll('#flist .tile').length>=5&&window.boardFilesPage.state().view==='grid'));
      await toggle();
      check(tag+'and list again',await until(page,()=>!document.querySelector('#flist .tile')&&!!document.querySelector('#flist .row')));
      check(tag+'no page errors',errs.length===0,errs.join(' | '));
      await ctx.close();
    }
  }finally{await browser.close();srv.kill();fs.rmSync(home,{recursive:true,force:true})}
  console.log(fails?'FAIL: '+fails+' viewer UI check(s)':'OK: all viewer UI checks passed');process.exit(fails?1:0)
})().catch(e=>{console.log('  FAIL viewer UI crashed: '+e.message);process.exit(1)});
