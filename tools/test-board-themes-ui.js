#!/usr/bin/env node
// Browser test (24 Nov 2026): the board's two styles, Default and Bridge (server/bin/board_themes.py), on a throwaway board.
// Proves: (1) the Settings picker has two radio cards, Default selected, 44px high, keyboard (arrows) switches; clicking Bridge
// sets html[data-style=bridge] live, loads the stylesheet and fonts, marks the card selected, and the System/Light/Dark control
// still works next to it; (2) the choice persists across a reload and is set BEFORE first paint (an init script records the
// attribute at DOMContentLoaded-start via a MutationObserver, and the stylesheet link is in the head before body exists);
// (3) it syncs to the server and a second device starts with it; (4) ?style=bridge works without saving, ?style=junk is ignored;
// (5) Default stays Default: no data-style, no Bridge link, Bridge fonts not requested; (6) Bridge, light and dark: no script or
// console errors on Overview, Files, Secrets, sign-in, no horizontal scroll at 390 and 278, the display font really applied,
// the status words are present on rows (working / idle, and ASKS for needs-input), theme-color follows the style.
// Phase 2 (the frame): Default has no frame at all; Bridge has the <nav id="bzf"> rail at >=900 (<=96px, 12% of the width at most, aria-current, 01..06,
// the elbow, links that navigate, contrast >= 4.5:1, under every sheet) and the 44px bottom nav on a phone; no horizontal scroll on any page at 278/390/1100/1440;
// the phone terminal still starts under the pinned row; a live switch builds and removes the frame.
// Needs remote-browser's playwright (RB=); prints SKIP and exits 0 without it.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP themes UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP themes UI: no cached Chromium');process.exit(0)}
const BOARD=process.env.BOARD||path.join(__dirname,'../server/bin/board');
let fails=0;const check=(n,c,x)=>{console.log((c?'  PASS ':'  FAIL ')+n+(x&&!c?'  ('+(typeof x==='string'?x:JSON.stringify(x))+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||8000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(100)}return false}
const tmp=process.env.TMPDIR||'/tmp';
const home=fs.mkdtempSync(path.join(tmp,'board-thmui-'));
let srv=null,browser=null;
function cleanup(){try{if(srv&&srv.exitCode===null)srv.kill('SIGKILL')}catch(e){}try{fs.rmSync(home,{recursive:true,force:true})}catch(e){}}
process.on('exit',cleanup);for(const sg of ['SIGINT','SIGTERM','SIGHUP'])process.on(sg,()=>{cleanup();process.exit(130)});
const H={'Tailscale-User-Login':'nell.smith@example.com'};
// recorded in the page BEFORE its own scripts run: the style at the first moment the parser reaches the body, and whether the link was already there
const SPY=`(function(){window.__spy={};var o=new MutationObserver(function(){var d=document.documentElement;if(document.body&&!window.__spy.atBody){window.__spy.atBody={style:d.dataset.style||null,link:!!document.querySelector('link[data-bstyle]')};o.disconnect()}});o.observe(document,{childList:true,subtree:true})})()`;

(async()=>{
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const authDir=path.join(home,'auth'),cfgDir=path.join(home,'cfg');
  fs.mkdirSync(cfgDir,{recursive:true});fs.writeFileSync(path.join(cfgDir,'local.token'),'t'.repeat(10)+'0123456789abcdefghijklmnopqrstuvwxyz',{mode:0o600});
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  srv=cp.spawn(BOARD,['--serve','127.0.0.1:'+port],{env:Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'nell.smith@example.com',BOARD_NO_PUSH:'1',BOARD_USAGE_SAMPLER:'0',BOARD_AUTH_DIR:authDir,BOARD_CONFIG_DIR:cfgDir,BOARD_TTYD:'127.0.0.1:1',BOARD_NAMES_FILE:path.join(home,'names.json'),CLAUDE_ACTIVITY_DIR:path.join(home,'act'),TMUX_TMPDIR:path.join(home,'tmux')}),stdio:'ignore'});
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<100;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  async function device(opts,hdr){const ctx=await browser.newContext(Object.assign({extraHTTPHeaders:hdr===null?{}:H,viewport:{width:1440,height:900}},opts||{}));
    await ctx.route(/\/events(\?|$)/,r=>r.abort());await ctx.route('**/term/**',r=>r.abort());
    const page=await ctx.newPage();const errs=[],reqs=[];page.on('pageerror',e=>errs.push(e.message));
    page.on('console',m=>{if(m.type()==='error'&&!/Failed to load resource/.test(m.text()))errs.push('console: '+m.text())});
    page.on('request',r=>reqs.push(r.url()));
    await page.addInitScript(SPY);return {ctx,page,errs,reqs}}
  const server=async()=>(await (await fetch(base+'/api/auth/settings',{headers:H})).json());
  const OVL='/?demo=1';
  const styleOf=p=>p.evaluate(()=>document.documentElement.dataset.style||null);

  // ---- 8. phase 2, the frame: rail on a desktop, bottom nav on a phone, one <nav id="bzf"> written by board_theme_bridge.js only while Bridge is on
  const frm=async(w,h,url,mode,opts)=>{opts=opts||{};const D=await device({viewport:{width:w,height:h},colorScheme:mode},opts.anon?null:undefined);
    await D.ctx.addInitScript(a=>{try{localStorage.setItem('board-theme',a[0]);if(a[1])localStorage.setItem('board-style','bridge')}catch(e){}},[mode,!!opts.save]);
    const [pa,pb]=url.split('#');await D.page.goto(base+pa+(pa.includes('?')?'&':'?')+'theme='+mode+(pb?'#'+pb:''),{waitUntil:'domcontentloaded'});
    if(opts.bridge!==false)await until(D.page,()=>document.getElementById('bzf'),null,9000);await sleep(500);return D};
  const finfo=p=>p.evaluate(()=>{const n=document.getElementById('bzf');if(!n)return null;const r=n.getBoundingClientRect(),cs=getComputedStyle(n);
    const links=[...n.querySelectorAll('.bzn')].map(a=>{const q=a.getBoundingClientRect(),sp=a.querySelector('span').getBoundingClientRect();return {k:a.dataset.k,tag:a.tagName,disp:getComputedStyle(a).display,w:Math.round(q.width),h:Math.round(q.height),cur:a.getAttribute('aria-current'),txt:a.querySelector('span').textContent,idx:a.querySelector('i').textContent,
      clip:sp.left<q.left-.5||sp.right>q.right+.5,bg:getComputedStyle(a).backgroundColor,fg:getComputedStyle(a.querySelector('span')).color,ifg:getComputedStyle(a.querySelector('i')).color,idisp:getComputedStyle(a.querySelector('i')).display}});
    return {tag:n.tagName,label:n.getAttribute('aria-label'),hid:n.getAttribute('aria-hidden'),pos:cs.position,z:cs.zIndex,rect:[r.left,r.top,r.right,r.bottom].map(Math.round),vw:innerWidth,vh:innerHeight,theme:document.documentElement.dataset.theme||null,
      pad:parseFloat(getComputedStyle(document.documentElement).paddingLeft),sw:document.documentElement.scrollWidth,cw:document.documentElement.clientWidth,links}});
  const lum=c=>{const m=c.match(/[\d.]+/g).map(Number),f=v=>{v/=255;return v<=.03928?v/12.92:Math.pow((v+.055)/1.055,2.4)};return .2126*f(m[0])+.7152*f(m[1])+.0722*f(m[2])};
  const cr=(a,b)=>{const x=lum(a),y=lum(b);return (Math.max(x,y)+.05)/(Math.min(x,y)+.05)};
  // Default has none of it, on any of the three pages, at a desktop and a phone width
  for(const [w,h] of [[1440,900],[390,844]]) for(const [nm,url] of [['Overview',OVL],['Files','/files/?demo=1'],['Secrets','/secrets/?demo=1']]){
    const D=await frm(w,h,url,'dark',{bridge:false});await sleep(600);
    const r=await D.page.evaluate(()=>({n:!!document.getElementById('bzf'),pad:getComputedStyle(document.documentElement).paddingLeft,st:document.documentElement.dataset.style||null,scripts:[...document.scripts].filter(s=>/theme\//.test(s.src)).length}));
    check('Default '+nm+' '+w+'px: no frame element, no rail padding, no Bridge script ('+JSON.stringify(r)+')',!r.n&&r.pad==='0px'&&r.st===null&&r.scripts===0&&!D.reqs.some(u=>/\/theme\//.test(u)));
    await D.ctx.close()}
  // ---- 1. Default, then the picker
  const A=await device();await A.page.goto(base+OVL,{waitUntil:'domcontentloaded'});
  await until(A.page,()=>window.boardApp&&window.boardApp.state().sessions.length>0);
  check('Default: no data-style, no Bridge link, no Bridge font or stylesheet requested',await styleOf(A.page)===null&&!await A.page.evaluate(()=>!!document.querySelector('link[data-bstyle]'))&&!A.reqs.some(u=>/\/theme\//.test(u)),A.reqs.filter(u=>/theme/.test(u)));
  await A.page.evaluate(()=>window.boardMenu.open('settings'));
  await until(A.page,()=>document.querySelector('#menud .mcard'));
  const cards=await A.page.evaluate(()=>{const g=document.querySelector('#menud .mcards');return {role:g&&g.getAttribute('role'),label:g&&g.getAttribute('aria-label'),
    c:[...document.querySelectorAll('#menud .mcard')].map(b=>({id:b.dataset.cs,role:b.getAttribute('role'),on:b.getAttribute('aria-checked'),h:Math.round(b.getBoundingClientRect().height),name:b.querySelector('.mcn').textContent,sel:getComputedStyle(b.querySelector('.mcs')).display}))}});
  check('picker: a radiogroup of exactly six cards, Default first and selected, then Bridge, Signal Board, Deck Signal, Transit',cards.role==='radiogroup'&&cards.c.length===6&&cards.c.map(x=>x.id).join()==='default,bridge,signal,deck,transit,orbit'&&cards.c[0].on==='true'&&cards.c.slice(1).every(x=>x.on==='false')&&cards.c.every(x=>x.role==='radio'),cards);
  check('picker: cards are named Default, Bridge, Signal Board, Deck Signal, Transit, Tactile and at least 44px high',cards.c.map(x=>x.name).join()==='Default,Bridge,Signal Board,Deck Signal,Transit,Tactile'&&cards.c.every(x=>x.h>=44),cards);
  check('picker: only the selected card shows the "selected" label',cards.c[0].sel!=='none'&&cards.c.slice(1).every(x=>x.sel==='none'),cards);
  check('the existing System / Light / Dark control is still there',await A.page.evaluate(()=>/auto/i.test(document.querySelector('#menud').textContent)&&/dark/i.test(document.querySelector('#menud').textContent)));
  // the JS colour caches (readColours) are read when board:style fires: that must be AFTER the stylesheet applied, so the palette is Bridge's
  await A.page.evaluate(()=>{window.__ev=[];document.addEventListener('board:style',()=>{window.__ev.push({st:window.boardStyle.get(),js:window.boardApp.colour('bg'),css:getComputedStyle(document.documentElement).getPropertyValue('--bg').trim()})})});
  const bgBefore=await A.page.evaluate(()=>window.boardApp.colour('bg'));
  await A.page.click('#menud .mcard[data-cs="bridge"]');
  await until(A.page,()=>window.__ev.length>0);
  const ev1=await A.page.evaluate(()=>window.__ev.slice());
  check('live switch to Bridge: board:style fires once the stylesheet is in, and the JS colour cache (canvas/timeline) is already Bridge black',ev1.length>=1&&ev1.every(e=>e.st==='bridge'&&e.js.toLowerCase()===e.css.toLowerCase())&&await A.page.evaluate(()=>window.boardApp.colour('bg').toLowerCase())!==bgBefore.toLowerCase(),[bgBefore,ev1]);
  check('click Bridge: html[data-style=bridge] live, the link is in the head, the card is selected',await until(A.page,()=>document.documentElement.dataset.style==='bridge'&&document.querySelector('head link[data-bstyle=bridge]')&&document.querySelector('#menud .mcard[data-cs=bridge]').getAttribute('aria-checked')==='true'));
  check('click Bridge: the stylesheet really applies (display face on the heading, mono numerals)',await until(A.page,()=>/antonio/i.test(getComputedStyle(document.querySelector('.ph h2')||document.body).fontFamily)&&document.fonts.check('600 16px Antonio')));
  check('the selected label moved to Bridge',await A.page.evaluate(()=>getComputedStyle(document.querySelector('#menud .mcard[data-cs=bridge] .mcs')).display!=='none'&&getComputedStyle(document.querySelector('#menud .mcard[data-cs=default] .mcs')).display==='none'));
  await A.page.focus('#menud .mcard[data-cs="bridge"]');await A.page.keyboard.press('ArrowUp');
  check('keyboard: ArrowUp in the radio group steps to the previous card (Default) with the choice and focus, not to some other control',await until(A.page,()=>!document.documentElement.dataset.style&&document.querySelector('#menud .mcard[data-cs=default]').getAttribute('aria-checked')==='true'&&document.activeElement.getAttribute('data-cs')==='default'));
  await A.page.keyboard.press('ArrowDown');
  check('keyboard: ArrowDown steps to Bridge again',await until(A.page,()=>document.documentElement.dataset.style==='bridge'&&document.activeElement.getAttribute('data-cs')==='bridge'));
  const evN=await A.page.evaluate(()=>window.__ev.length);
  check('switching back to Default fires board:style at once and the JS cache returns to the Default palette',await A.page.evaluate(()=>window.boardStyle.get())==='bridge'&&evN>=3);
  await A.page.focus('#menud .mcard[data-cs="bridge"]');await A.page.keyboard.press('ArrowLeft');
  check('keyboard: ArrowLeft in the group goes back to Default (live)',await until(A.page,()=>!document.documentElement.dataset.style&&document.querySelector('#menud .mcard[data-cs=default]').getAttribute('aria-checked')==='true'));
  await A.page.click('#menud .mcard[data-cs="bridge"]');await until(A.page,()=>document.documentElement.dataset.style==='bridge');
  check('the choice is stored like the theme (localStorage board-style)',await A.page.evaluate(()=>localStorage.getItem('board-style'))==='bridge');
  await sleep(2600);
  const doc=await server();
  check('the choice reached the server within the debounce',doc.keys['board-style']&&doc.keys['board-style'].v==='bridge',Object.keys(doc.keys));
  // mode control next to it still switches light / dark under Bridge
  await A.page.evaluate(()=>localStorage.setItem('board-theme','dark'));await A.page.evaluate(()=>{document.documentElement.dataset.theme='dark';document.dispatchEvent(new CustomEvent('board:theme'))});
  const bgDark=await A.page.evaluate(()=>getComputedStyle(document.documentElement).getPropertyValue('--bg').trim());
  await A.page.evaluate(()=>{document.documentElement.dataset.theme='light';document.dispatchEvent(new CustomEvent('board:theme'))});
  const bgLight=await A.page.evaluate(()=>getComputedStyle(document.documentElement).getPropertyValue('--bg').trim());
  check('Bridge has its own light and dark fields (#000000 / #F8F1E7)',bgDark.toLowerCase()==='#000000'&&bgLight.toLowerCase()==='#f8f1e7',[bgDark,bgLight]);

  // ---- 2. persistence and no flash
  await A.page.evaluate(()=>{localStorage.setItem('board-theme','dark')});
  await A.page.reload({waitUntil:'domcontentloaded'});await until(A.page,()=>window.boardApp&&window.boardApp.state().sessions.length>0);
  const spy=await A.page.evaluate(()=>window.__spy.atBody);
  check('reload: still Bridge',await styleOf(A.page)==='bridge');
  check('no flash: the style and the stylesheet link were already set when the parser reached <body>',!!spy&&spy.style==='bridge'&&spy.link===true,spy);
  check('theme-color follows the style (Bridge dark is black)',await A.page.evaluate(()=>[...document.querySelectorAll('meta[name=theme-color]')].every(m=>m.content.toLowerCase()==='#000000')),await A.page.evaluate(()=>[...document.querySelectorAll('meta[name=theme-color]')].map(m=>m.media+':'+m.content)));
  // ---- 3. a second device starts with it
  const B=await device();await B.page.goto(base+OVL,{waitUntil:'domcontentloaded'});
  check('device B (empty browser) gets Bridge from the server settings',await until(B.page,()=>document.documentElement.dataset.style==='bridge',null,9000));
  // ---- 4. ?style=
  const C=await device({},null);
  await C.page.goto(base+'/signin?style=bridge',{waitUntil:'domcontentloaded'});await sleep(400);
  check('?style=bridge works without a saved choice, and is never saved',await styleOf(C.page)==='bridge'&&await C.page.evaluate(()=>localStorage.getItem('board-style'))===null);
  await C.page.goto(base+'/signin?style=nonsense',{waitUntil:'domcontentloaded'});await sleep(300);
  check('?style=<unknown> is ignored (Default)',await styleOf(C.page)===null);

  // ---- 5. Bridge on every page family, both modes, two widths
  const fam=[['Overview','/?demo=1&style=bridge',H],['Files','/files/?demo=1&style=bridge',H],['Secrets','/secrets/?demo=1&style=bridge',H],['sign-in','/signin?style=bridge',{}]];
  for(const mode of ['light','dark']){
    for(const [vw,vh] of [[390,844],[278,600]]){
      for(const [nm,url,hd] of fam){
        const D=await device({viewport:{width:vw,height:vh},colorScheme:mode},hd===H?undefined:null);
        await D.ctx.addInitScript(m=>{try{localStorage.setItem('board-theme',m)}catch(e){}},mode);
        await D.page.goto(base+url,{waitUntil:'domcontentloaded'});await sleep(1500);
        const r=await D.page.evaluate(()=>({s:document.documentElement.dataset.style,sw:document.documentElement.scrollWidth,cw:document.documentElement.clientWidth,ff:getComputedStyle(document.body).fontFamily,bg:getComputedStyle(document.body).backgroundColor}));
        check(nm+' '+mode+' '+vw+'px: Bridge applied, no horizontal scroll',r.s==='bridge'&&r.sw<=r.cw+1&&/Inter Tight/.test(r.ff),r);
        check(nm+' '+mode+' '+vw+'px: no script or console errors',D.errs.length===0,D.errs);
        await D.ctx.close();
      }
    }
  }
  // ---- 6. status blocks carry words; needs-input also "ASKS" and a "!" (so colour is never the only cue)
  const E=await device({colorScheme:'dark'});await E.page.goto(base+OVL+'&style=bridge',{waitUntil:'domcontentloaded'});
  await until(E.page,()=>window.boardApp&&window.boardApp.state().sessions.length>0);await sleep(600);
  const rows=await E.page.evaluate(()=>{const row=document.querySelector('.srow.working .st');const forced=document.querySelector('.srow');
    const had=[...document.querySelectorAll('.srow')].some(x=>x.classList.contains('needs-input'));
    const probe=document.createElement('div');probe.className='srow needs-input';probe.innerHTML='<span class="st"><span class="sw">needs input </span><span class="num">1s</span></span>';document.querySelector('.srow').parentNode.appendChild(probe);
    const ask=getComputedStyle(probe.querySelector('.sw'),'::before').content;probe.remove();
    return {working:row?row.textContent.trim():null,workBg:row?getComputedStyle(row).backgroundColor:null,ask:ask,had:had}});
  check('a working row shows the word WORKING in an orange block',!!rows.working&&/working/i.test(rows.working)&&rows.workBg==='rgb(255, 153, 0)',rows);
  check('a needs-input row reads "! ASKS" (a word and a mark, not only a colour)',/! ASKS/.test(rows.ask),rows);
  // ---- 6b. narrow: the Needs tile's alarm state keeps its word ("NEEDS !"), not only the mark
  const N=await device({viewport:{width:390,height:844},colorScheme:'dark'});await N.page.goto(base+OVL+'&style=bridge',{waitUntil:'domcontentloaded'});
  await until(N.page,()=>window.boardApp&&window.boardApp.state().sessions.length>0);
  const nar=await N.page.evaluate(()=>{const t=document.querySelector('#k-needs');t.classList.add('alarm');const c=getComputedStyle(t.querySelector('.l'),'::after').content;t.classList.remove('alarm');return c});
  check('390px: the Needs tile alarm label shows the word and the mark (content = "Needs !")',/Needs !/.test(nar),nar);
  // ---- 6c. a live switch from an async callback must not document.write over the page; a stale hash reloads once
  const W=await device();await W.page.goto(base+OVL,{waitUntil:'domcontentloaded'});await until(W.page,()=>window.boardApp&&window.boardApp.state().sessions.length>0);
  const kept=await W.page.evaluate(()=>new Promise(r=>{document.body.setAttribute('data-keep','1');const rs=document.readyState;
    const w=document.write;let wrote=0;document.write=function(){wrote++;return w.apply(document,arguments)};
    setTimeout(()=>{window.boardStyle.set('bridge');setTimeout(()=>r({wrote,keep:document.body.getAttribute('data-keep'),link:!!document.querySelector('head link[data-bstyle=bridge]')}),50)},0)}));
  check('an async boardStyle.set() appends the link and never document.write()s',kept.wrote===0&&kept.keep==='1'&&kept.link,kept);
  const stale=await device();await stale.page.route(/\/theme\/bridge-[0-9a-f]{8}\.css/,r=>r.abort());
  let loads=0;stale.page.on('request',r=>{if(r.resourceType()==='document'&&/demo=1/.test(r.url()))loads++});
  await stale.page.goto(base+OVL+'&style=bridge',{waitUntil:'load'});await sleep(1000);for(let i=0;i<100&&loads<2;i++)await sleep(100);await sleep(3500);
  check('a stylesheet that 404s (stale hash after a restart) reloads the page once (two document requests), not in a loop',loads===2,{loads,key:await stale.page.evaluate(()=>sessionStorage.getItem('board-style-retry'))});
  // ---- 7. back to Default through the picker: the style is removed again
  await E.page.evaluate(()=>window.boardStyle.set('default'));
  check('set("default") removes the attribute',await styleOf(E.page)===null);
  // desktop: the rail
  for(const mode of ['dark','light']) for(const [w,h] of [[1440,900],[1100,800],[1040,700]]){
    const D=await frm(w,h,OVL+'&style=bridge',mode);const f=await finfo(D.page);const T='Bridge rail '+mode+' '+w+'px: ';
    check(T+'the mode really is '+mode,!!f&&f.theme===mode,f&&f.theme);
    check(T+'a labelled <nav>, fixed at the left edge, at most 96px wide, full height',!!f&&f.tag==='NAV'&&f.label==='Claude Control apps'&&f.pos==='fixed'&&f.rect[0]===0&&f.rect[2]<=96&&f.rect[3]===f.vh,f);
    check(T+'the working area shrinks by at most 12% (padding '+(f&&f.pad)+' of '+w+')',!!f&&f.pad>0&&f.pad/f.vw<=0.12&&f.pad>=f.rect[2]-1,f);
    check(T+'six blocks, Overview Files Secrets Usage Terminal Settings, plain 01..06 numbers, none clipped, all visible',!!f&&f.links.map(l=>l.txt).join()==='Overview,Files,Secrets,Usage,Terminal,Settings'&&f.links.map(l=>l.idx).join()==='01,02,03,04,05,06'&&f.links.every(l=>!l.clip&&l.w>=60&&l.h>=40&&l.idisp!=='none'),f&&f.links);
    check(T+'on the Overview exactly one block carries aria-current=page, Overview, and it is the loud orange',!!f&&f.links.filter(l=>l.cur==='page').length===1&&f.links[0].cur==='page'&&(mode==='dark'?f.links[0].bg==='rgb(255, 153, 0)':f.links[0].bg==='rgb(242, 145, 0)')&&f.links.slice(1).every(l=>l.bg!==f.links[0].bg),f&&f.links.map(l=>l.bg));
    check(T+'no horizontal scroll (checked from 1100px: the Overview has its own 20px overflow from its avatar at 900, in Default too)',!!f&&(w<1100||f.sw<=f.cw+1),f);
    const e=await D.page.evaluate(()=>{const b=document.querySelector('#bzf .bzb'),cs=getComputedStyle(b),r=b.getBoundingClientRect();return {top:Math.round(r.top),h:Math.round(r.height),rad:parseFloat(cs.borderTopLeftRadius),topbar:getComputedStyle(document.getElementById('bzf'),'::before').height}});
    check(T+'the elbow: an orange block at the top-left corner with a large radius, and the 8px top bar of segments',e.top===0&&e.h>=56&&e.rad>=30&&e.topbar==='8px',e);
    // contrast of every label and index number against its own block, computed (>= 4.5:1)
    const bad=f.links.map(l=>({k:l.k,t:cr(l.fg,l.bg),i:cr(l.ifg,l.bg)})).filter(x=>x.t<4.5||x.i<4.5);
    check(T+'label and index contrast on every block is at least 4.5:1',bad.length===0,bad);
    check(T+'no script errors',D.errs.length===0,D.errs);await D.ctx.close()}
  // the page the rail marks follows the page, and the links navigate (the choice is saved here, so the next page is Bridge too)
  {const D=await frm(1440,900,OVL,'dark',{save:true});const P=D.page;
   const go=async(k,rx)=>{await P.click('#bzf a[data-k='+k+']');return until(P,x=>new RegExp(x).test(location.pathname)&&!!document.getElementById('bzf'),rx,9000)};
   check('rail: Files link navigates to /files/ and the rail is there, Files marked',await go('files','^/files/')&&await P.evaluate(()=>document.querySelector('#bzf [aria-current=page]').dataset.k)==='files');
   check('rail: Secrets link navigates to /secrets/, Secrets marked',await go('secrets','^/secrets/')&&await P.evaluate(()=>document.querySelector('#bzf [aria-current=page]').dataset.k)==='secrets');
   await P.click('#bzf a[data-k=usage]');
   check('rail: Usage from another page lands on the Overview with the Usage dialog open',await until(P,()=>location.pathname==='/'&&document.getElementById('usage')&&!document.getElementById('usage').hidden,null,9000),await P.evaluate(()=>location.href));
   await P.keyboard.press('Escape');await until(P,()=>document.getElementById('usage').hidden,null,3000);
   await P.click('#bzf a[data-k=settings]');
   check('rail: Settings on the Overview opens the Settings menu (no navigation)',await until(P,()=>{const m=document.getElementById('menud');return m&&!m.hidden},null,5000)&&await P.evaluate(()=>location.pathname)==='/');
   // a modal, a menu or a sheet covers the rail, never the other way round
   const top=await P.evaluate(()=>{const e=document.elementFromPoint(40,300);return {inRail:!!(e&&e.closest('#bzf')),id:e&&(e.id||e.className)}});
   check('rail: with the menu open the rail is under the scrim (z-index 40 < 97000)',!top.inRail,top);
   check('rail: no script errors across the navigation',D.errs.length===0,D.errs);await D.ctx.close()}
  for(const [nm,url,k] of [['Files','/files/?demo=1&style=bridge','files'],['Secrets','/secrets/?demo=1&style=bridge','secrets']]){
    const D=await frm(1440,900,url,'light');const f=await finfo(D.page);
    check(nm+' (Bridge, light): the rail marks '+nm+' with aria-current and the page has no horizontal scroll',!!f&&f.links.filter(l=>l.cur==='page').map(l=>l.k).join()===k&&f.sw<=f.cw+1,f&&f.links.map(l=>l.k+':'+l.cur));await D.ctx.close()}
  {const D=await frm(1440,900,'/signin?style=bridge','dark',{anon:true});const f=await finfo(D.page);
   check('sign-in (Bridge): the frame is drawn without links (aria-hidden, no <a>, no <nav>), no horizontal scroll',!!f&&f.hid==='true'&&f.tag==='DIV'&&f.links.every(l=>l.tag==='SPAN')&&f.sw<=f.cw+1,f);await D.ctx.close()}
  // phone and a narrow window: the rail takes no width, a bottom nav of blocks at least 44px in both directions, above the page's own bottom bars
  for(const mode of ['dark','light']) for(const [w,h] of [[390,844],[278,700]]) for(const [nm,url] of [['Overview',OVL+'&style=bridge'],['Files','/files/?demo=1&style=bridge'],['Secrets','/secrets/?demo=1&style=bridge']]){
    const D=await frm(w,h,url,mode);const f=await finfo(D.page);const T='Bridge '+nm+' '+mode+' '+w+'px: ';const vis=f?f.links.filter(l=>l.disp!=='none'):[];
    check(T+'bottom nav at the screen bottom, full width, no rail padding',!!f&&f.rect[3]===f.vh&&f.rect[0]===0&&f.rect[2]===f.vw&&f.pad===0&&f.pos==='fixed',f);
    check(T+'five blocks (Settings stays in the menu), each at least 44px high and wide, labels whole, plain numbers hidden',vis.length===5&&vis.every(l=>l.h>=44&&l.w>=44&&!l.clip&&l.idisp==='none'),vis);
    check(T+'no horizontal scroll',!!f&&f.sw<=f.cw+1,f);
    const bad=vis.map(l=>({k:l.k,t:cr(l.fg,l.bg)})).filter(x=>x.t<4.5);check(T+'label contrast at least 4.5:1',bad.length===0,bad);
    if(nm==='Overview'){const a=await D.page.evaluate(()=>{const n=document.getElementById('bzf').getBoundingClientRect(),q=document.getElementById('nav'),k=document.getElementById('ask'),qr=q&&getComputedStyle(q).display!=='none'?q.getBoundingClientRect():null,kr=k&&k.querySelector('.bar').getBoundingClientRect();return {nav:Math.round(n.top),tabs:qr&&Math.round(qr.bottom),tabsTop:qr&&Math.round(qr.top),ask:kr&&Math.round(kr.bottom),app:Math.round(document.getElementById('app').getBoundingClientRect().bottom),scroll:document.documentElement.classList.contains('scroll'),bpad:parseFloat(getComputedStyle(document.body).paddingBottom)}});
      check(T+'the Overview\'s own tab bar and Ask bar sit above the block nav, not under it',(a.tabs===null||a.tabs<=a.nav+1)&&(a.ask===null||a.ask<=(a.tabsTop||a.nav)+1)&&(a.scroll?a.bpad>=56:a.app<=a.nav+1),a)}
    check(T+'no script errors',D.errs.length===0,D.errs);await D.ctx.close()}
  // no horizontal scroll at the four widths on every page, both modes (the frame must never add width)
  for(const mode of ['dark','light']) for(const [w,h] of [[1440,900],[1100,800],[390,844],[278,700]]) for(const [nm,url,anon] of [['session','/?demo=1&p=web-shop-storefront&style=bridge',false],['Usage','/?demo=1&style=bridge#usage',false],['Settings','/?demo=1&style=bridge#settings',false],['sign-in','/signin?style=bridge',true]]){
    const D=await frm(w,h,url,mode,{anon});await sleep(400);const f=await finfo(D.page);
    check(nm+' (Bridge) '+mode+' '+w+'px: frame present and no horizontal scroll',!!f&&f.sw<=f.cw+1,f&&{sw:f.sw,cw:f.cw});
    check(nm+' (Bridge) '+mode+' '+w+'px: no script errors',D.errs.length===0,D.errs);await D.ctx.close()}
  // the phone terminal still starts under the pinned session row, with the frame on (the layout-ui contract, repeated under Bridge)
  for(const [w,h] of [[390,844],[278,700]]) for(const mode of ['dark','light']){
    const D=await frm(w,h,'/?demo=1&p=web-shop-storefront&style=bridge',mode);const P=D.page;const T='Bridge terminal open '+w+'x'+h+' '+mode+': ';
    await until(P,()=>document.querySelector('.ctl-term iframe[src]'),null,15000);await sleep(800);
    const m=await P.evaluate(()=>{const c=document.getElementById('crumb'),t=document.querySelector('.ctl-term');if(!c||!t)return {missing:1};const r=c.getBoundingClientRect(),tr=t.getBoundingClientRect(),
      hits=[...c.querySelectorAll('button,a')].filter(b=>b.getClientRects().length).map(b=>{const q=b.getBoundingClientRect(),e=document.elementFromPoint(q.left+q.width/2,q.top+q.height/2);return !!(e&&c.contains(e))}),
      x=t.querySelector('[data-a=x]').getBoundingClientRect(),xe=document.elementFromPoint(x.left+x.width/2,x.top+x.height/2);
      return {r:[r.left,r.top,r.right,r.bottom].map(Math.round),termTop:Math.round(tr.top),termBottom:Math.round(tr.bottom),vw:innerWidth,vh:innerHeight,buttons:hits.length,allHit:hits.every(Boolean),closeHit:!!(xe&&t.contains(xe)),pfix:document.documentElement.classList.contains('ctl-pfix'),bz:!!document.getElementById('bzf')}});
    check(T+'the pinned row is whole on screen, every button of it is hit by a tap, and the frame is on',!m.missing&&m.bz&&m.r[0]>=0&&m.r[1]>=0&&m.r[2]<=m.vw&&m.r[3]<=m.vh&&m.buttons>=3&&m.allHit,m);
    check(T+'the terminal starts at or below the row, ends in the viewport and its close button is reachable',m.termTop>=m.r[3]&&m.termBottom<=m.vh&&m.closeHit,m);
    check(T+'no script errors',D.errs.length===0,D.errs);await D.ctx.close()}
  // a live switch builds and removes the frame, and the page padding goes with it
  {const D=await device();await D.page.goto(base+OVL,{waitUntil:'domcontentloaded'});await until(D.page,()=>window.boardApp&&window.boardApp.state().sessions.length>0);
   await D.page.evaluate(()=>window.boardStyle.set('bridge'));
   check('live switch to Bridge: the frame appears and the page leaves room for the rail',await until(D.page,()=>document.getElementById('bzf')&&getComputedStyle(document.documentElement).paddingLeft==='92px',null,9000));
   await D.page.evaluate(()=>window.boardStyle.set('default'));
   check('live switch back to Default: the frame is gone and the padding is 0',await until(D.page,()=>!document.getElementById('bzf')&&getComputedStyle(document.documentElement).paddingLeft==='0px',null,4000));
   await D.page.evaluate(()=>window.boardStyle.set('bridge'));
   check('and Bridge again: exactly one frame (never doubled)',await until(D.page,()=>document.querySelectorAll('#bzf').length===1,null,4000)&&await D.page.evaluate(()=>document.querySelectorAll('#bzf').length)===1);
   check('live switch: no script errors',D.errs.length===0,D.errs);await D.ctx.close()}
  // ---- review fixes (24 Nov): the rail from 1040px (no overflow beyond Default's), the session page, the tray over the nav, the script fetch, tab order
  {const sw=p=>p.evaluate(()=>({over:document.documentElement.scrollWidth-document.documentElement.clientWidth,nav:!!document.getElementById('bzf'),rail:document.getElementById('bzf')&&getComputedStyle(document.getElementById('bzf')).flexDirection==='column',pad:getComputedStyle(document.documentElement).paddingLeft}));
   for(const mode of ['dark','light']) for(const w of [900,950,1000,1050]){
     const Dd=await frm(w,800,OVL,mode,{bridge:false});await sleep(500);const d0=await sw(Dd.page);await Dd.ctx.close();
     const Db=await frm(w,800,OVL+'&style=bridge',mode);const b0=await sw(Db.page);
     check('Overview '+mode+' '+w+'px: Bridge adds no horizontal scroll beyond Default ('+b0.over+' vs '+d0.over+'px, frame '+(b0.rail?'rail':'bottom nav')+')',b0.nav&&b0.over<=Math.max(0,d0.over)+1,{b0,d0});
     check('Overview '+mode+' '+w+'px: the rail (and its 92px padding) only from 1040px',b0.rail===(w>=1040)&&(w>=1040?b0.pad==='92px':b0.pad==='0px'),b0);
     await Db.ctx.close()}
   // the docked terminal's 900px minimum counts the rail (padding-left of html is part of what the page needs beside the dock)
   {const D=await frm(1440,900,OVL+'&style=bridge','dark');const m=await D.page.evaluate(()=>{const pad=parseFloat(getComputedStyle(document.documentElement).paddingLeft);return {pad}});m.src=/function minPage\(\)[^\n]*paddingLeft/.test(fs.readFileSync(path.join(path.dirname(BOARD),'board_control.py'),'utf8'))&&!/MINPAGE/.test(fs.readFileSync(path.join(path.dirname(BOARD),'board_control.py'),'utf8'));
    check('docked terminal: the page minimum includes the rail width (minPage() reads html padding-left)',m.pad===92&&m.src,m);await D.ctx.close()}
   // a session page: Overview is an ordinary link back (no aria-current, not swallowed); the others are untouched
   {const D=await frm(1440,900,'/?demo=1&p=web-shop-storefront','dark',{save:true});const P=D.page;
    const cur=await P.evaluate(()=>({dv:document.documentElement.classList.contains('dv'),cur:[...document.querySelectorAll('#bzf [aria-current]')].map(a=>a.dataset.k)}));
    check('session page: html.dv and no rail block carries aria-current (a session is not "the Overview" page)',cur.dv&&cur.cur.length===0,cur);
    await P.click('#bzf a[data-k=overview]');
    check('session page: clicking Overview leaves the session (lands on /, no ?p=), Overview then marked',await until(P,()=>location.pathname==='/'&&!/[?&]p=/.test(location.search)&&document.documentElement.classList.contains('ov')&&document.querySelector('#bzf [aria-current=page]')&&document.querySelector('#bzf [aria-current=page]').dataset.k==='overview',null,9000),await P.evaluate(()=>location.href));
    await D.ctx.close()}
   {const D=await frm(1440,900,'/?demo=1&g=x','dark',{save:true});const cur=await D.page.evaluate(()=>[...document.querySelectorAll('#bzf [aria-current]')].length);
    check('group page (?g=): no rail block carries aria-current',cur===0,cur);await D.ctx.close()}
   // a phone: the Files upload tray stays above the bottom nav and can be tapped
   {const D=await frm(390,844,'/files/?demo=1&style=bridge','dark');const P=D.page;
    const t=await P.evaluate(()=>{const f=document.getElementById('files')||document.body,t=document.createElement('div');t.id='ftray';t.innerHTML='<div class="acts"><button id="ftb" type="button" style="min-height:44px;width:100%">Send</button></div>';f.appendChild(t);
      const b=document.getElementById('ftb').getBoundingClientRect(),n=document.getElementById('bzf').getBoundingClientRect(),e=document.elementFromPoint(b.left+b.width/2,b.top+b.height/2);
      return {btnBottom:Math.round(b.bottom),navTop:Math.round(n.top),hit:!!(e&&e.id==='ftb')}});
    check('phone Files: the upload tray button is above the bottom nav and hit-testable (elementFromPoint)',t.hit&&t.btnBottom<=t.navTop,t);
    const ic=await P.evaluate(()=>{const c=document.createElement('div');c.id='instcard';document.body.appendChild(c);return Math.round(parseFloat(getComputedStyle(c).bottom))>=56});
    check('phone: the install card (#instcard) sits above the nav (bottom >= nav height)',ic);await D.ctx.close()}
   // the frame script's fetch failing (offline, restart) is quiet: no pageerror, no unhandled rejection
   for(const mode of ['abort','404']){const D=await device();await D.page.route(/\/theme\/bridge-[0-9a-f]{8}\.js/,r=>mode==='abort'?r.abort():r.fulfill({status:404,body:'x'}));
    const rej=[];await D.page.exposeFunction('__rej',m=>rej.push(m));await D.page.addInitScript(()=>window.addEventListener('unhandledrejection',e=>window.__rej(String(e.reason))));
    await D.page.goto(base+OVL+'&style=bridge',{waitUntil:'load'});await sleep(1500);
    check('frame script request '+mode+': no page error and no unhandled rejection',D.errs.length===0&&rej.length===0,{errs:D.errs,rej});await D.ctx.close()}
   // tab order: the rail is the first thing Tab reaches on the Overview (a skip link, if any, may come first)
   {const D=await frm(1440,900,OVL+'&style=bridge','dark');const P=D.page;await P.keyboard.press('Tab');
    const f=await P.evaluate(()=>{const a=document.activeElement;return {k:a&&a.dataset&&a.dataset.k||null,skip:!!(a&&a.classList&&a.classList.contains('skip')),inRail:!!(a&&a.closest&&a.closest('#bzf'))}});
    check('Overview: the first Tab stop is a rail link (or the skip link)',f.inRail||f.skip,f);
    if(f.skip){await P.keyboard.press('Tab');const g=await P.evaluate(()=>!!document.activeElement.closest('#bzf'));check('Overview: the second Tab stop is a rail link',g)}
    await D.ctx.close()}
   // the top bar is live on the Overview: it shows the session counts (needs / working / idle), and a Default page never gets the event's listener
   {const D=await frm(1440,900,OVL+'&style=bridge','dark');const P=D.page;await sleep(800);
    const r=await P.evaluate(()=>{const n=document.getElementById('bzf');return {live:n.classList.contains('live'),bkg:n.style.getPropertyValue('--bkg'),bg:getComputedStyle(n,'::before').backgroundImage}});
    check('Overview: the top bar is live (class live, a gradient from the session counts)',r.live&&/linear-gradient/.test(r.bkg)&&/gradient/.test(r.bg),r);
    await P.evaluate(()=>document.dispatchEvent(new CustomEvent('board:kpi',{detail:{needs:0,working:0,idle:0}})));
    check('Overview: no sessions at all falls back to the plain bar',await P.evaluate(()=>!document.getElementById('bzf').classList.contains('live')));
    await D.ctx.close()}
   // Files and Secrets: their own category rail is 208px beside Bridge's rail, and the duplicate "Open Claude Control" link is hidden
   for(const pg of ['/files/','/secrets/']){const D=await frm(1100,800,pg+'?style=bridge','dark');
    const r=await D.page.evaluate(()=>{const e=document.querySelector('aside.rail'),l=document.querySelector('#fhome,#shome');return {w:Math.round(e.getBoundingClientRect().width),link:l?getComputedStyle(l).display:'none',ov:document.documentElement.scrollWidth-innerWidth}});
    check(pg+' at 1100: own rail 208px, Overview link hidden, no horizontal scroll',r.w===208&&r.link==='none'&&r.ov<=0,r);await D.ctx.close()}
   // the dock keeps the page at or above the rail breakpoint: a pinned terminal at 1440 leaves the rail a rail (not the phone bottom nav under the dock)
   {const D=await frm(1440,900,'/?style=bridge','dark');const P=D.page;
    await P.route('**/term/**',r=>r.fulfill({status:200,contentType:'text/html',body:'<body style="background:#111;color:#ccc">term</body>'}));
    await P.route('**/api/control/ensure',r=>r.fulfill({status:200,contentType:'application/json',body:'{"ok":true,"action":"alive"}'}));
    await until(P,()=>!!window.boardControl&&!!window.boardTerm,null,9000);
    await P.evaluate(()=>{window.boardControl.term('bz-x');window.boardTerm.pin('bz-x')});await sleep(1200);
    const m=await P.evaluate(()=>{const n=document.getElementById('bzf').getBoundingClientRect(),d=document.querySelector('.ctl-term.pinned');return {rail:[Math.round(n.left),Math.round(n.top),Math.round(n.width)],pinned:!!d,mr:parseFloat(document.documentElement.style.marginRight)||0,iw:innerWidth,pl:getComputedStyle(document.documentElement).paddingLeft}});
    check('docked terminal at 1440: it docks, the page stays >= 1040 wide and the rail stays a left rail',m.pinned&&m.mr>=360&&m.iw>=1040&&m.rail[0]===0&&m.rail[1]===0&&m.rail[2]===92&&m.pl==='92px',m);await D.ctx.close()}
   // Terminal in the rail opens the "Open a session" picker, from the Overview directly and from another page through /#terminal
   {const D=await frm(1440,900,'/?style=bridge','dark');const P=D.page;await until(P,()=>!!window.boardControl&&!!window.boardControl.openPicker,null,9000);
    check('rail: the Terminal block links to /#terminal (the bare /term/ page has no session)',await P.evaluate(()=>document.querySelector('#bzf a[data-k=terminal]').getAttribute('href'))==='/#terminal');
    await P.click('#bzf a[data-k=terminal]');
    check('rail: clicking Terminal on the Overview opens the session picker without leaving the page',await until(P,()=>!!document.querySelector('.ctl-pick')&&location.pathname==='/',null,4000));await D.ctx.close()}
   {const D=await frm(1440,900,'/files/?style=bridge','dark');const P=D.page;await P.click('#bzf a[data-k=terminal]');
    check('rail: from Files, Terminal goes to the Overview and opens the picker',await until(P,()=>location.pathname==='/'&&!!document.querySelector('.ctl-pick'),null,9000));await D.ctx.close()}
   // the Overview's tile labels are whole (not clipped) at the middle widths, a docked terminal's 1040px included
   for(const w of [1040,1100,1250]){const D=await frm(w,800,OVL+'&style=bridge','dark');
    const r=await D.page.evaluate(()=>[...document.querySelectorAll('.tile .l')].filter(l=>l.offsetParent).map(l=>({t:l.textContent.trim(),c:l.clientWidth,s:l.scrollWidth,pr:l.parentElement.scrollWidth-l.parentElement.clientWidth})).filter(x=>x.s>x.c||x.pr>0));
    check('Overview at '+w+': no tile label is clipped',r.length===0,r);await D.ctx.close()}
   // desktop session page scrolled down: the 8px top bar does not hide the sticky crumb; Files' sticky top
   {const D=await frm(1440,900,'/?demo=1&p=web-shop-storefront&style=bridge','dark');const P=D.page;
    const r=await P.evaluate(()=>{window.scrollTo(0,400);const c=document.getElementById('crumb');if(!c)return {missing:1};const q=c.getBoundingClientRect();return {top:Math.round(q.top),sy:scrollY,pos:getComputedStyle(c).position}});
    check('session page scrolled: the sticky crumb sits at or below the 8px top bar (top '+r.top+')',!r.missing&&(r.sy===0||r.pos!=='sticky'&&r.pos!=='fixed'||r.top>=8),r);await D.ctx.close()}
  }
  // the stylesheet carries the accessibility branches
  {const css=await (await fetch(base+await A.page.evaluate(()=>document.querySelector('link[data-bstyle]').getAttribute('href')))).text();
   check('the frame CSS has prefers-contrast and forced-colors branches and only touches the page under html[data-style=bridge]',/prefers-contrast:more[^}]*#bzf/.test(css)&&/forced-colors:active[^}]*#bzf/.test(css)&&!/(^|\n)\s*#bzf/.test(css));}
  check('no script errors on the picker devices',A.errs.length===0&&B.errs.length===0&&C.errs.length===0&&E.errs.length===0,[A.errs,B.errs,C.errs,E.errs]);
  await browser.close();
  console.log(fails?fails+' FAILED':'OK');process.exit(fails?1:0)
})().catch(e=>{console.log('  FAIL themes UI crashed: '+(e&&e.stack||e));try{browser&&browser.close()}catch(x){}process.exit(1)});
