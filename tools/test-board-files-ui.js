#!/usr/bin/env node
// Files (board_files.py, 0.52.0): the page at /files/ that replaced the "Shared with you" drawer, and its own installable
// app. Throwaway board (fake HOME, BOARD_NO_PUSH, demo data, /events aborted); items are put with the real claude-control
// CLI into the fake HOME's store. Proves, at desktop and phone width, in light and dark: the list paints straight away
// (the first row is on the first screen, no form above it); three tabs (From Claude, From you, server "soon") with their
// own addresses; search narrows the list; the filter chips scroll sideways on their own with a fade that says so;
// picture rows carry a thumbnail; a row opens the viewer with a compact header; nothing scrolls sideways; the board's
// header button is labelled "Files". Also: the Files manifest is valid (own id, scope, start_url, icons that load,
// share_target to /files/share-target), a visitor gets 403 and no app, and old /?shared=1… and /?received= links
// redirect. Needs remote-browser's playwright (RB=); SKIP without it. OUT=<dir> saves screenshots.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP Files UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP Files UI: no cached Chromium');process.exit(0)}
const BIN=path.join(__dirname,'../server/bin');
const OUT=process.env.OUT||'';
const shot=(page,name)=>OUT?page.screenshot({path:path.join(OUT,name)}):null;
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||8000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(120)}return false}
(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','board-files-ui-'));
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const STORE=path.join(home,'.local/state/claude-board/shares');
  const env=Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',BOARD_USAGE_SAMPLER:'0',CLAUDE_ACTIVITY_DIR:path.join(home,'act'),BOARD_CONTROL_AUDIT:path.join(home,'audit.log'),BOARD_SHARES_DIR:STORE});
  const put=(name,data,caption)=>{const f=path.join(home,'src',name);fs.mkdirSync(path.dirname(f),{recursive:true});fs.writeFileSync(f,data);
    const out=cp.execFileSync(path.join(BIN,'claude-control'),['put',f,caption,'--project','demo-files','--title',name,'--notify','none'],{env,encoding:'utf8'});return out.trim().split('/').pop()};
  // a real 64x48 PNG, so its thumbnail has pixels
  const png=cp.execFileSync('python3',['-c',`
import struct,zlib,sys
w,h=64,48
raw=b''.join(b'\\x00'+b''.join(bytes((x*4%256,y*5%256,160)) for x in range(w)) for y in range(h))
c=lambda t,d:struct.pack('>I',len(d))+t+d+struct.pack('>I',zlib.crc32(t+d))
sys.stdout.buffer.write(b'\\x89PNG\\r\\n\\x1a\\n'+c(b'IHDR',struct.pack('>IIBBBBB',w,h,8,2,0,0,0))+c(b'IDAT',zlib.compress(raw))+c(b'IEND',b''))`]);
  const pic=put('garden-photo.png',png,'A photo of the garden');
  for(let i=0;i<6;i++)put('notes-'+i+'.md','# Notes '+i+'\n\nSome text.','Notes number '+i);
  const doc=put('quarterly-plan.pdf',Buffer.from('%PDF-1.4\n%fake\n'),'The plan as a PDF');
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const srv=cp.spawn(path.join(BIN,'board'),['--serve','127.0.0.1:'+port],{env,stdio:'ignore'});
  process.on('exit',()=>{try{srv.kill('SIGKILL')}catch(e){}});  // every exit path stops the board this test started
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<60;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  const OWNER={'Tailscale-User-Login':'owner@test'};
  /* the app's own manifest */
  const mr=await fetch(base+'/files/manifest.webmanifest');let m=null;try{m=await mr.json()}catch(e){}
  check('the Files manifest is public JSON with its own id, scope and start_url',mr.status===200&&/manifest\+json/.test(mr.headers.get('content-type')||'')&&!!m&&m.id==='/files/'&&m.scope==='/files/'&&m.start_url==='/files/'&&m.display==='standalone'&&/Files/.test(m.short_name),JSON.stringify(m&&{id:m.id,scope:m.scope,start:m.start_url}));
  const st=m&&m.share_target;
  check('…with a share_target that posts files to /files/share-target',!!st&&st.action==='/files/share-target'&&st.method==='POST'&&st.enctype==='multipart/form-data'&&Array.isArray(st.params.files)&&st.params.files.length>0,JSON.stringify(st));
  let iconsOk=!!m&&m.icons.length>=3&&m.icons.some(i=>i.purpose==='maskable');
  for(const ic of (m&&m.icons)||[]){const r=await fetch(base+ic.src);if(r.status!==200||!/image\//.test(r.headers.get('content-type')||''))iconsOk=false}
  check('…and its icons (any and maskable) load',iconsOk);
  const sw=await fetch(base+'/files/sw.js');
  check('the Files service worker is served for its scope',sw.status===200&&/javascript/.test(sw.headers.get('content-type')||''));
  const main=await (await fetch(base+'/manifest.webmanifest')).json().catch(()=>null);
  check('the board keeps its own manifest (a different app id)',!!main&&(main.id||main.start_url)!=='/files/');
  /* visitors and old links */
  const vr=await fetch(base+'/files/?demo=1'),vb=await vr.text();
  check('a visitor gets 403 for /files/ (no list, no app script)',vr.status===403&&!/boardFilesPage|garden-photo/.test(vb),String(vr.status));
  const vt=await fetch(base+'/files/from-you');check('…and for /files/from-you',vt.status===403);
  const loc=async (u,h)=>{const r=await fetch(base+u,{redirect:'manual',headers:h||OWNER});return [r.status,r.headers.get('location')||'']};
  const red=[['/?shared=1','/files/'],['/?shared=1&demo=1','/files/'],['/?shared=1&q=0123456789ab','/?needs=1&q=0123456789ab'],['/?shared=1&secret=0123456789ab','/secrets/?secret=0123456789ab'],['/?received=abcdefghijkl','/files/from-you?received=abcdefghijkl']];
  for(const [from,to] of red){const [s,l]=await loc(from);check('an old link '+from+' redirects to '+to,(s===302||s===301||s===303||s===307)&&l.replace(base,'').indexOf(to)===0,s+' '+l)}
  const browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  const PHONE={viewport:{width:390,height:844},isMobile:true,hasTouch:true,deviceScaleFactor:2,userAgent:'Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0 Mobile Safari/537.36'};
  try{
    for(const [label,opts] of [['desktop',{viewport:{width:1600,height:950}}],['laptop',{viewport:{width:1100,height:800}}],['phone',PHONE]]){
      for(const scheme of ['light','dark']){
        if(label==='laptop'&&scheme==='dark')continue;
        const tag=label+' '+scheme+': ';
        const ctx=await browser.newContext(Object.assign({extraHTTPHeaders:OWNER,colorScheme:scheme},opts));
        await ctx.route(/\/events(\?|$)/,r=>r.abort());await ctx.route('**/term/**',r=>r.fulfill({status:200,contentType:'text/html',body:'<html></html>'}));
        const page=await ctx.newPage();const errs=[];page.on('pageerror',e=>errs.push(e.message));
        /* the board's header button */
        await page.goto(base+'/?demo=1');await until(page,()=>!!window.boardApp);
        const hb=await page.evaluate(()=>{const b=document.getElementById('sharesbtn');if(!b)return null;const l=b.querySelector('.shl');return {hidden:b.hidden,href:b.getAttribute('href'),aria:b.getAttribute('aria-label'),label:l&&getComputedStyle(l).display!=='none'?l.textContent:''}});
        check(tag+'the header has a Files button that goes to /files/ (word on wide screens, icon only with an aria-label on phones)',!!hb&&!hb.hidden&&hb.href==='/files/'&&/^Files/.test(hb.aria)&&(label==='phone'?hb.label==='':hb.label==='Files'),JSON.stringify(hb));
        /* first paint */
        const t0=Date.now();
        await page.goto(base+'/files/?demo=1',{waitUntil:'domcontentloaded'});
        const painted=await until(page,()=>{const r=document.querySelector('#flist [data-id]');if(!r)return false;const b=r.getBoundingClientRect();return b.height>0&&b.top<innerHeight*0.6},null,4000);
        const dt=Date.now()-t0;
        check(tag+'the list paints straight away, its first row on the first screen',painted&&dt<4000,dt+'ms');
        check(tag+'no form or upload box above the list',await page.evaluate(()=>{const r=document.querySelector('#flist [data-id]').getBoundingClientRect();return ![].some.call(document.querySelectorAll('textarea,input[type=file]:not([hidden]),form'),e=>{const b=e.getBoundingClientRect();return b.height>0&&b.bottom<=r.top})}));
        const bg=await page.evaluate(()=>getComputedStyle(document.body).backgroundColor);
        const dark=c=>{const m=c.match(/\d+/g).map(Number);return (m[0]+m[1]+m[2])/3<100};
        check(tag+'follows the '+scheme+' theme',dark(bg)===(scheme==='dark'),bg);
        await sleep(300);await shot(page,'files-'+label+'-'+scheme+'-list.png');
        /* Files has its own version (Nell, 18 Nov), shown at the foot of its ⋮ menu */
        await page.click('#fmore');await sleep(250);
        const fv=await page.evaluate(()=>{const e=document.querySelector('[data-files-ver]');return e&&e.offsetParent?e.textContent:''});
        check(tag+'the ⋮ menu names the Files version',/^Files \d+\.\d+\.\d+/.test(fv),fv);
        await shot(page,'files-'+label+'-'+scheme+'-appmenu.png');
        await page.keyboard.press('Escape');await sleep(250);
        /* tabs */
        const tabs=await page.evaluate(()=>[].filter.call(document.querySelectorAll('[data-tab]'),e=>e.offsetParent).map(e=>({t:e.dataset.tab,s:e.getAttribute('aria-selected'),txt:e.textContent})));
        check(tag+'three tabs, From Claude selected',tabs.length===3&&tabs[0].t==='claude'&&tabs[0].s==='true'&&/From (you|Owner)/i.test(tabs[1].txt)&&/Server/.test(tabs[2].txt),JSON.stringify(tabs));
        const hl=await page.evaluate(()=>history.length);
        await page.locator('[data-tab=you]:visible').first().click();
        check(tag+'From you has its own address',await until(page,()=>location.pathname==='/files/from-you'&&window.boardFilesPage.state().tab==='you'));
        await page.locator('[data-tab=server]:visible').first().click();
        check(tag+'server says it is coming next',await until(page,()=>location.pathname==='/files/server'&&/coming next/.test(document.getElementById('flist').textContent)));
        if(label==='desktop')await shot(page,'files-'+label+'-'+scheme+'-server.png');
        await page.locator('[data-tab=claude]:visible').first().click();
        check(tag+'switching tabs adds no Back steps (Back leaves Files, as an app\'s tabs do)',await until(page,()=>location.pathname==='/files/'&&window.boardFilesPage.state().tab==='claude')&&await page.evaluate(()=>history.length)===hl,String(await page.evaluate(()=>history.length))+' vs '+hl);
        await page.reload();await until(page,s=>!!document.querySelector(s),'#flist [data-id="'+pic+'"]');
        /* thumbnails */
        check(tag+'a picture row carries its thumbnail',await until(page,id=>{const i=document.querySelector('#flist .row[data-id="'+id+'"] .th img');return !!i&&i.complete&&i.naturalWidth>0},pic,10000));
        check(tag+'other rows carry a kind icon',await page.evaluate(id=>{const t=document.querySelector('#flist [data-id="'+id+'"] .th');return !!t&&!!t.querySelector('svg')},doc));
        const rh=await page.evaluate(id=>document.querySelector('#flist .row[data-id="'+id+'"]').getBoundingClientRect().height,pic);
        check(tag+'rows are compact (one line of name, one of detail)',rh>=44&&rh<=(label==='phone'?96:80),String(rh));
        /* chips */
        const ch=await page.evaluate(()=>{const c=document.getElementById('fchips'),w=document.getElementById('fchipsw'),cs=getComputedStyle(c);return {ox:cs.overflowX,wrap:cs.flexWrap,over:c.scrollWidth>c.clientWidth+2,r:w.classList.contains('r'),right:c.getBoundingClientRect().right<=innerWidth+1,h:c.getBoundingClientRect().height}});
        check(tag+'the chips stay on one line inside the screen',ch.wrap!=='wrap'&&ch.right&&ch.h<60,JSON.stringify(ch));
        check(tag+'…and when they run past the edge they scroll, with a fade that says so',!ch.over||(/auto|scroll/.test(ch.ox)&&ch.r),JSON.stringify(ch));
        if(ch.over){await page.evaluate(()=>{const c=document.getElementById('fchips');c.scrollLeft=c.scrollWidth;c.dispatchEvent(new Event('scroll'))});
          check(tag+'…scrolled to the end, the fade moves to the start',await until(page,()=>{const w=document.getElementById('fchipsw');return w.classList.contains('l')&&!w.classList.contains('r')}));
          await page.evaluate(()=>{const c=document.getElementById('fchips');c.scrollLeft=0;c.dispatchEvent(new Event('scroll'))})}
        /* search */
        if(label==='phone'){await page.click('#fsearch');check(tag+'the search button opens a search box with the keyboard focus',await until(page,()=>document.activeElement&&document.activeElement.id==='fq'))}
        const q=await page.evaluate(()=>{const e=document.getElementById('fq'),r=e.getBoundingClientRect();return r.width>=120&&r.right<=innerWidth+1&&r.left>=-1});
        check(tag+'the search box is wide enough and not cut off',q);
        await page.fill('#fq','garden');
        check(tag+'search narrows the list',await until(page,id=>{const r=document.querySelectorAll('#flist [data-id]');return r.length===1&&r[0].dataset.id===id},pic,10000));
        await shot(page,'files-'+label+'-'+scheme+'-search.png');
        await page.fill('#fq','');await until(page,()=>document.querySelectorAll('#flist [data-id]').length>=8,null,10000);
        if(label==='phone')await page.keyboard.press('Escape').catch(()=>{});
        /* viewer */
        if(label==='phone')await page.click('#flist [data-id="'+pic+'"] .nm');else await page.dblclick('#flist [data-id="'+pic+'"] .nm');
        check(tag+'a row opens the viewer',await until(page,id=>{const s=window.boardViewer&&window.boardViewer.state();return !!s&&s.id===id},pic));
        const vh=await page.evaluate(()=>{const h=document.querySelector('#shview .vh');return h?h.getBoundingClientRect().height:999});
        check(tag+'the viewer header is compact',vh<=64,String(vh));
        await sleep(250);await shot(page,'files-'+label+'-'+scheme+'-viewer.png');
        await page.keyboard.press('Escape');
        check(tag+'Esc closes it, Files stays',await until(page,()=>!document.getElementById('shview')&&location.pathname==='/files/'));
        if(label==='desktop'){await page.click('#flist [data-id="'+doc+'"] .nm');
          check(tag+'a click on a wide screen shows the details pane',await until(page,()=>{const p=document.getElementById('fpane');return !!p&&p.getBoundingClientRect().width>200&&/quarterly-plan/.test(p.textContent)}));
          await shot(page,'files-'+label+'-'+scheme+'-pane.png')}
        const w=await page.evaluate(()=>({doc:document.documentElement.scrollWidth,vw:innerWidth,body:document.body.scrollWidth}));
        check(tag+'nothing scrolls sideways',w.doc<=w.vw&&w.body<=w.vw,JSON.stringify(w));
        /* 0.54.0: the close button, top left on every screen. From the board: back where it came from */
        await page.goto(base+'/?demo=1');await until(page,()=>!!window.boardApp&&!document.getElementById('sharesbtn').hidden);
        await Promise.all([page.waitForURL(/\/files\/$/,{timeout:15000}).catch(()=>{}),page.click('#sharesbtn')]);
        await until(page,()=>!!window.boardFilesPage);await sleep(300);
        const cb=await page.evaluate(()=>{const b=document.querySelector('#fbar .bk'),r=b.getBoundingClientRect(),m=document.getElementById('fmain').getBoundingClientRect();return {w:r.width,h:r.height,left:r.left-m.left,top:r.top,aria:b.getAttribute('aria-label'),vis:getComputedStyle(b).display!=='none'&&getComputedStyle(b).visibility!=='hidden'}});
        check(tag+'Files opened from the board: a Back button at the top left of its header, visible',cb.vis&&cb.w>=36&&cb.h>=36&&cb.left<40&&cb.top<90&&cb.aria==='Back to Claude Control',JSON.stringify(cb));
        await shot(page,'files-'+label+'-'+scheme+'-header-from-board.png');
        await Promise.all([page.waitForURL(u=>new URL(u).pathname==='/',{timeout:15000}).catch(()=>{}),page.click('#fbar .bk')]);
        check(tag+'…and it returns to the board it came from',await until(page,()=>location.pathname==='/'&&location.search==='?demo=1'&&!!window.boardApp),page.url());
        /* standalone (its own app window): it closes the window, falling back to the board */
        const sp=await ctx.newPage();sp.on('pageerror',e=>errs.push(e.message));
        await sp.addInitScript(()=>{var mm=window.matchMedia.bind(window);window.matchMedia=function(q){if(/display-mode:\s*standalone/.test(q))return {matches:true,media:q,addListener:function(){},removeListener:function(){},addEventListener:function(){},removeEventListener:function(){}};return mm(q)};
          window.close=function(){try{sessionStorage.setItem('zz-closed','1')}catch(e){}}});
        await sp.goto(base+'/files/?demo=1',{waitUntil:'domcontentloaded'});await until(sp,()=>!!window.boardFilesPage);await sleep(300);
        const sb=await sp.evaluate(()=>{const b=document.querySelector('#fbar .bk'),r=b.getBoundingClientRect();return {w:r.width,aria:b.getAttribute('aria-label'),x:!!b.querySelector('svg path[d^="M6 6l12 12"]')}});
        check(tag+'Files on its own: a Close (X) button instead',sb.w>=36&&sb.aria==='Close Files'&&sb.x,JSON.stringify(sb));
        await shot(sp,'files-'+label+'-'+scheme+'-header-standalone.png');
        await sp.click('#fbar .bk');
        check(tag+'…which closes the window (window.close), falling back to the board when it cannot',await until(sp,()=>location.pathname==='/'&&sessionStorage.getItem('zz-closed')==='1',null,8000),sp.url());
        await sp.close();
        check(tag+'no page errors',errs.length===0,errs.join(' | '));
        await ctx.close();
      }
    }
    /* a visitor in a browser: no Files button on the board */
    const vctx=await browser.newContext(PHONE);await vctx.route(/\/events(\?|$)/,r=>r.abort());
    const vp=await vctx.newPage();await vp.goto(base+'/?demo=1');await until(vp,()=>!!window.boardApp);await sleep(800);
    check('visitor: no Files button on the board',await vp.evaluate(()=>{const b=document.getElementById('sharesbtn');return !b||b.hidden}));
    await vctx.close();
  }finally{await browser.close();srv.kill();try{fs.rmSync(home,{recursive:true,force:true})}catch(e){}}
  console.log(fails?'FAIL: '+fails+' Files UI check(s)':'OK: all Files UI checks passed');process.exit(fails?1:0)
})().catch(e=>{console.log('  FAIL Files UI crashed: '+(e&&e.stack||e));process.exit(1)});
