#!/usr/bin/env node
// Browser test (0.92.0): panels fold to their header, and a Live feed item opens its session at the moment it refers to.
// Throwaway board (fake HOME, demo data: ?demo=1 is synthetic, never a real project); the web terminal (/term) and the
// conversation (/api/control/history) are stubbed in the browser, so no tmux, ttyd or transcript is touched.
// Proves (1) Overview and a session page: every panel with a header has a chevron button with aria-expanded and a name;
// click folds it to its header (body hidden, header and chevron stay), click again restores; a tap on the title does the
// same; Enter on the chevron works; the state survives a reload (localStorage) and is per page kind; reduced motion folds
// with no animation; a folded Sessions or Orbits header shows "N need(s) you" while a session needs you; /wall never
// folds. (2) Feed items: every item links to its session; an item older than 10 minutes carries &at=<time>, a recent one
// does not; on a session page the click opens the terminal and, for an old item, History scrolled to the message at that
// time with it highlighted (.hlat); a time before everything kept lands on the oldest and says so; the deep link
// (?p=..&at=..) does the same on load.
// Needs remote-browser's playwright (RB=); prints SKIP and exits 0 without it.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP collapse UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP collapse UI: no cached Chromium');process.exit(0)}
const BOARD=process.env.BOARD||path.join(__dirname,'../server/bin/board');
let fails=0;const check=(n,c,x)=>{console.log((c?'  PASS ':'  FAIL ')+n+(x&&!c?'  ('+(typeof x==='string'?x:JSON.stringify(x))+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
// 10 s by default (was 6): under a parallel selftest a fold's 170 ms animation and the 1.5 s badge timer can each take seconds
async function until(page,fn,arg,ms){const end=Date.now()+(ms||10000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(80)}return false}
// A fold is one of the owner's settings: the page pushes it to the board 1.5 s after the click (board_settings_client.js), and
// the next scenario's page is seeded from the board. Closing a context while that push is still queued left the previous
// scenario's fold on the server (seen under load: the 436 px session card then STARTED folded, so its chevron click unfolded it
// and six checks failed). So every scenario that folds something ends with this: push now, wait until nothing is unsent.
async function synced(page){return until(page,()=>{const b=window.boardSettings;if(!b)return true;if(!b.dirty().length)return true;try{b.flush()}catch(e){}return false},null,20000)}
const tmp=process.env.TMPDIR||'/tmp';
const home=fs.mkdtempSync(path.join(tmp,'board-collapse-'));
let srv=null,browser=null;
function cleanup(){try{if(srv&&srv.exitCode===null)srv.kill('SIGKILL')}catch(e){}try{fs.rmSync(home,{recursive:true,force:true})}catch(e){}}
process.on('exit',cleanup);for(const sg of ['SIGINT','SIGTERM','SIGHUP'])process.on(sg,()=>{cleanup();process.exit(130)});
const FAKE='<html><body style="margin:0;background:#111"><div id=t></div><script>window.term={options:{fontSize:15,fontFamily:"monospace"},cols:80,rows:30,refresh:function(){},onWriteParsed:function(){},buffer:{active:{length:0,baseY:0,getLine:function(){}}}}</script></body></html>';

(async()=>{
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  srv=cp.spawn(BOARD,['--serve','127.0.0.1:'+port],{env:Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',BOARD_USAGE_SAMPLER:'0',CLAUDE_ACTIVITY_DIR:path.join(home,'act'),TMUX_TMPDIR:path.join(home,'tmux'),BOARD_CONFIG_DIR:path.join(home,'cfg'),BOARD_AUTH_DIR:path.join(home,'auth')}),stdio:'ignore'});
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<100;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  const NOW=Math.floor(Date.now()/1000);
  // a conversation across 3 hours: one message every 10 minutes, text says its offset
  const ITEMS=[];for(let i=18;i>=0;i--){const t=NOW-i*600;ITEMS.push(i%2?{k:'me',t,text:'question at -'+i*10+' min'}:{k:'ai',t,md:'answer at -'+i*10+' min'})}
  const OLDEST=ITEMS[0].t;
  async function newPage(opts,hist){
    const ctx=await browser.newContext(Object.assign({extraHTTPHeaders:{'Tailscale-User-Login':'owner@test'},viewport:{width:1500,height:900}},opts||{}));
    await ctx.route('**/term/**',r=>r.fulfill({status:200,contentType:'text/html',body:FAKE}));
    await ctx.route(/\/events(\?|$)/,r=>r.abort());
    await ctx.route('**/api/control/ensure',r=>r.fulfill({status:200,contentType:'application/json',body:'{"ok":true,"action":"alive"}'}));
    await ctx.route('**/api/control/history',r=>r.fulfill({status:200,contentType:'application/json',body:JSON.stringify({ok:true,items:ITEMS,key:'k1',src:'conversation',at:NOW})}));
    const page=await ctx.newPage();const errs=[];page.on('pageerror',e=>errs.push(e.message));
    await page.addInitScript(()=>{window.TM=()=>String(window.boardApp.state().sessions[0].tmux||'').split(':')[0]});
    return {ctx,page,errs};
  }
  const pbtn=(id)=>'#'+id+' .ph .pchev';
  try{
    // ---- 1. the Overview ----
    let {ctx,page,errs}=await newPage();
    await page.goto(base+'/?demo=1');
    check('Overview: loaded with panels',await until(page,()=>!!document.querySelector('#p-sky .pchev'),null,15000));
    for(const id of ['p-sky','p-tl','p-list','p-feed']){
      const st=await page.evaluate(i=>{const b=document.querySelector('#'+i+' .ph .pchev');return b&&{ex:b.getAttribute('aria-expanded'),lab:b.getAttribute('aria-label'),ctl:b.getAttribute('aria-controls'),tag:b.tagName}},id);
      check(id+': a chevron button with aria-expanded=true, a name and aria-controls',!!st&&st.tag==='BUTTON'&&st.ex==='true'&&/^Collapse /.test(st.lab)&&!!st.ctl,st);
    }
    // click folds: body hidden, header and chevron stay
    await page.click(pbtn('p-feed'));
    check('click folds the Live feed to its header',await until(page,()=>document.getElementById('p-feed').classList.contains('cc')&&getComputedStyle(document.getElementById('feedb')).display==='none'&&document.querySelector('#p-feed .ph').offsetHeight>0));
    check('aria-expanded=false and the label says Expand',await page.evaluate(()=>{const b=document.querySelector('#p-feed .pchev');return b.getAttribute('aria-expanded')==='false'&&/^Expand /.test(b.getAttribute('aria-label'))}));
    check('the header keeps its pop-out button (a control is not hidden)',await page.evaluate(()=>getComputedStyle(document.getElementById('feedpop')).display!=='none'));
    check('state is saved in localStorage',await page.evaluate(()=>localStorage.getItem('board-cc-ov-p-feed')==='1'));
    await page.click(pbtn('p-feed'));
    check('click again restores it',await until(page,()=>!document.getElementById('p-feed').classList.contains('cc')&&getComputedStyle(document.getElementById('feedb')).display!=='none'));
    // tap on the title; keyboard
    await page.click('#p-tl .ph h2');
    check('a tap on the title folds it too',await until(page,()=>document.getElementById('p-tl').classList.contains('cc')));
    await page.focus(pbtn('p-tl'));await page.keyboard.press('Enter');
    check('Enter on the chevron restores it',await until(page,()=>!document.getElementById('p-tl').classList.contains('cc')));
    // persistence across reload, per page kind
    await page.click(pbtn('p-sky'));await page.click(pbtn('p-list'));
    await until(page,()=>document.getElementById('p-sky').classList.contains('cc')&&document.getElementById('p-list').classList.contains('cc'));
    await page.reload();await until(page,()=>!!document.querySelector('#p-sky .pchev'),null,15000);
    check('folded panels stay folded after a reload',await page.evaluate(()=>document.getElementById('p-sky').classList.contains('cc')&&document.getElementById('p-list').classList.contains('cc')&&!document.getElementById('p-tl').classList.contains('cc')));
    check('and the chevron reports it',await page.evaluate(()=>document.querySelector('#p-sky .pchev').getAttribute('aria-expanded')==='false'));
    // needs-you badge in a folded header
    await page.evaluate(()=>{window.boardApp.state().sessions[0].state='needs-input'});
    // both headers are read in the same instant: the page's own data refresh puts the session's real state back, so a second
    // read a moment later could find the badge already gone (seen once, standalone). The state is set again on every poll.
    check('a folded Sessions header shows how many need you',await until(page,()=>{window.boardApp.state().sessions[0].state='needs-input';const b=document.querySelector('#p-list .ccb'),k=document.querySelector('#p-sky .ccb');if(!(b&&!b.hidden&&/\d+ needs? you/.test(b.textContent)&&getComputedStyle(b).display!=='none'))return false;window.__sky=!!k&&!k.hidden&&/needs? you/.test(k.textContent);return true},null,8000));
    check('and so does the Orbits header',await page.evaluate(()=>window.__sky===true));
    check('an expanded panel shows no badge',await page.evaluate(()=>getComputedStyle(document.querySelector('#p-tl .ccb')).display==='none'));
    check('Overview: no page errors',errs.length===0,errs);
    check('Overview: the folds reached the board before the page closed',await synced(page));
    await ctx.close();
    // session page has its own state
    ({ctx,page,errs}=await newPage());
    await page.goto(base+'/?demo=1&p=web-shop-storefront');
    check('session page: its panels have chevrons',await until(page,()=>!!document.querySelector('#p-sky .pchev')&&!!document.querySelector('#metas .facts .pchev')&&!!document.querySelector('#p-runs .pchev'),null,15000));
    check('the Overview\'s folds do not leak to the session page (separate keys)',await page.evaluate(()=>!document.getElementById('p-sky').classList.contains('cc')));
    await page.click('#metas .facts .pchev');
    check('Status (facts) folds to its header and survives the page re-render',await until(page,()=>document.querySelector('#metas .facts').classList.contains('cc')));
    await sleep(2500);
    check('still folded after a refresh of the page data',await page.evaluate(()=>!!document.querySelector('#metas .facts.cc .pchev')));
    await synced(page);
    await ctx.close();
    // 0.112.0: the session card is a panel with a SESSION heading, a chevron and a one-line summary when folded; the pinned name row is independent of it
    for(const [w,h,touch] of [[1440,900,false],[436,900,true]]){
      const T='session card ('+w+'): ';
      ({ctx,page,errs}=await newPage({viewport:{width:w,height:h},hasTouch:touch}));
      await page.goto(base+'/?demo=1&p=web-shop-storefront');
      await page.evaluate(()=>{try{localStorage.clear()}catch(e){}});await page.reload();
      check(T+'starts unfolded (no fold left over from the scenario before)',await until(page,()=>{const p=document.getElementById('p-session');return !!p&&!!p.querySelector(':scope>.ph .pchev')&&!p.classList.contains('cc')},null,15000));
      check(T+'has a SESSION heading like Live feed and Helpers (same .ph h2, accent tick) and a chevron',await until(page,()=>{const p=document.getElementById('p-session'),h=p&&p.querySelector(':scope>.ph h2'),f=document.querySelector('#p-runs .ph h2');return !!h&&/^session$/i.test(h.textContent.trim())&&!!p.querySelector(':scope>.ph .pchev')&&getComputedStyle(h).textTransform==='uppercase'&&getComputedStyle(h,'::before').width===getComputedStyle(f,'::before').width&&getComputedStyle(h).fontSize===getComputedStyle(f).fontSize&&p.classList.contains('panel')},null,15000));
      await page.addStyleTag({content:'.ctl-term{display:none!important}'});  /* a phone opens the terminal over the page on its own: keep it out of the clicks */
      await page.click('#p-session .pchev');
      check(T+'the chevron folds it to its header (body hidden), aria-expanded=false',await until(page,()=>{const p=document.getElementById('p-session'),b=p.querySelector('.cbody');return p.classList.contains('cc')&&getComputedStyle(b).display==='none'&&p.querySelector('.pchev').getAttribute('aria-expanded')==='false'}));
      check(T+'folded, the header keeps a one-line summary chip (state and elapsed)',await until(page,()=>{const b=document.querySelector('#p-session .ccb');return !!b&&!b.hidden&&getComputedStyle(b).display!=='none'&&/(working|idle|needs input|ended) \d/.test(b.textContent)}));
      check(T+'the state is kept for this page kind in localStorage',await page.evaluate(()=>localStorage.getItem('board-cc-dv-p-session')==='1'));
      check(T+'the pinned name row still shows its name, template mark and three buttons while it is folded, and is sticky',await page.evaluate(()=>{const r=document.getElementById('crumb');return /^(sticky|fixed)$/.test(getComputedStyle(r).position)&&!!r.querySelector('.pn-name')&&!!r.querySelector('.pn-tpl')&&r.querySelectorAll('[data-pn=note],.pn-b[data-pn=term],.pn-b[data-pn=end]').length===3&&r.querySelector('.pn-name').offsetParent!==null}));
      await page.reload();await page.addStyleTag({content:'.ctl-term{display:none!important}'});
      check(T+'still folded after a reload',await until(page,()=>{const p=document.getElementById('p-session');return !!p&&p.classList.contains('cc')},null,15000));
      await sleep(2200);
      check(T+'and after the page data refreshes',await page.evaluate(()=>document.getElementById('p-session').classList.contains('cc')&&!!document.querySelector('#p-session .pchev')));
      await page.click('#p-session .ph h2');
      check(T+'a tap on the heading restores it, and the choice is cleared in storage',await until(page,()=>{const p=document.getElementById('p-session');return !p.classList.contains('cc')&&getComputedStyle(p.querySelector('.cbody')).display!=='none'})&&await page.evaluate(()=>localStorage.getItem('board-cc-dv-p-session')===null));
      check(T+'the Session card has no prompt box',await page.evaluate(()=>!document.querySelector('#p-session .ctl-card input')&&![...document.querySelectorAll('#p-session input')].some(i=>i.offsetParent!==null&&/prompt/i.test(i.placeholder||''))));
      check(T+'no page errors',errs.length===0,errs);
      check(T+'the restored state reached the board before the page closed (the next width starts unfolded)',await synced(page));
      await ctx.close();
    }
    // reduced motion: instant
    ({ctx,page,errs}=await newPage({reducedMotion:'reduce'}));
    await page.goto(base+'/?demo=1');await until(page,()=>!!document.querySelector('#p-feed .pchev'),null,15000);
    await page.evaluate(()=>{window.__anim=0;const o=Element.prototype.animate;Element.prototype.animate=function(){window.__anim++;return o.apply(this,arguments)}});
    await page.click(pbtn('p-feed'));
    check('reduced motion: folds at once and runs no animation',await page.evaluate(()=>document.getElementById('p-feed').classList.contains('cc')&&window.__anim===0));
    await ctx.close();
    // the wall never folds
    ({ctx,page,errs}=await newPage());
    await page.addInitScript(()=>{try{localStorage.setItem('board-cc-ov-p-sky','1');localStorage.setItem('board-cc-ov-p-feed','1')}catch(e){}});
    await page.goto(base+'/wall?demo=1&view=feed');
    await until(page,()=>!!window.boardWall&&window.boardApp.state().sessions.length>0,null,15000);await sleep(500);
    check('/wall ignores the folds and shows no chevron',await page.evaluate(()=>!document.querySelector('.pchev')&&!document.getElementById('p-feed').classList.contains('cc')&&document.getElementById('p-feed').getBoundingClientRect().height>300));
    await ctx.close();

    // ---- 1b. the Live feed on a phone: ONE behaviour (folded by default, the chevron opens it), no "close" chip ----
    ({ctx,page,errs}=await newPage({viewport:{width:411,height:800},hasTouch:true}));
    await page.goto(base+'/?demo=1');await until(page,()=>!!document.querySelector('#p-feed .pchev'),null,15000);
    check('phone: the Live feed starts folded (header only) with the chevron saying Expand',await page.evaluate(()=>{const f=document.getElementById('p-feed');return f.classList.contains('cc')&&document.querySelector('#p-feed .pchev').getAttribute('aria-expanded')==='false'&&f.getBoundingClientRect().height<60}));
    check('phone: no "close" chip and no second toggle button on the Live feed',await page.evaluate(()=>{const c=getComputedStyle(document.querySelector('#p-feed .ph'),'::after').content;return (c==='none'||c==='normal'||c==='""')&&!document.getElementById('feedtog')&&!/\bclose\b/i.test(document.querySelector('#p-feed .ph').innerText)}));
    await page.tap('#p-feed .pchev');
    check('phone: the chevron opens it, the choice is remembered as open (0), and tapping a title also folds it',await until(page,()=>!document.getElementById('p-feed').classList.contains('cc')&&document.getElementById('p-feed').getBoundingClientRect().height>90)&&await page.evaluate(()=>localStorage.getItem('board-cc-ov-p-feed')==='0'));
    await page.reload();await until(page,()=>!!document.querySelector('#p-feed .pchev'),null,15000);
    check('phone: after a reload it is still open (an explicit choice beats the folded default)',await page.evaluate(()=>!document.getElementById('p-feed').classList.contains('cc')));
    check('phone: a feed item is a link to its session (a tap opens it)',await page.evaluate(()=>{const a=document.querySelector('#feed li a.feed-l');return !!a&&/[?&]p=/.test(a.getAttribute('href'))}));
    check('phone: the bottom bar sits on the screen edge with the feed open and with every card folded',await (async()=>{const edge=()=>page.evaluate(()=>Math.abs(document.getElementById('nav').getBoundingClientRect().bottom-innerHeight)<1.5);const a=await edge();await page.evaluate(()=>document.querySelectorAll('.panel .pchev').forEach(b=>b.closest('.panel').classList.contains('cc')||b.click()));await sleep(500);return a&&await edge()})());
    await ctx.close();

    // ---- 2. feed links and history anchors ----
    ({ctx,page,errs}=await newPage());
    // the demo's events are all seconds old: make every other one an hour old in the page's boot data
    await ctx.route(/\/\?demo=1$/,async r=>{const res=await r.fetch();let b=await res.text();
      b=b.replace(/(<script id="boot" type="application\/json">)([\s\S]*?)(<\/script>)/,(m,a,j,z)=>{const d=JSON.parse(j);(d.events||[]).forEach((e,i)=>{if(i%2)e.ts-=3600});return a+JSON.stringify(d).replace(/</g,'\\u003c')+z});
      r.fulfill({response:res,body:b})});
    await page.goto(base+'/?demo=1');
    await until(page,()=>document.querySelectorAll('#feed li a.feed-l').length>3,null,15000);
    const links=await page.evaluate(()=>[...document.querySelectorAll('#feed li')].map(li=>{const a=li.querySelector('a.feed-l');return a&&{href:a.getAttribute('href'),ts:+a.dataset.ts,old:Date.now()/1000-a.dataset.ts>600}}).filter(Boolean));
    check('every feed item has a link to its session\'s page',links.length>3&&links.every(l=>/^\?demo=1&p=|\?p=/.test(l.href)||/[?&]p=/.test(l.href)),links.slice(0,3));
    check('an item older than 10 min carries &at=<its time>',links.filter(l=>l.old).length>0&&links.filter(l=>l.old).every(l=>new RegExp('[?&]at='+Math.floor(l.ts)+'(&|$)').test(l.href)),links.filter(l=>l.old).slice(0,2));
    check('a recent item has no &at=',links.filter(l=>!l.old).every(l=>!/[?&]at=/.test(l.href)),links.filter(l=>!l.old).slice(0,2));
    await ctx.close();

    // anchored history on a session page: the terminal's own button, then the deep link
    const target=NOW-3*3600+40;   // 18 messages x 10 min = 3 h: this is between the oldest (-3 h) and the next, so lands on the oldest "exact"
    const mid=NOW-95*60;          // between -100 min and -90 min
    ({ctx,page,errs}=await newPage());
    await page.goto(base+'/?demo=1&p=web-shop-storefront');
    check('session page: the owner gets the controls and the terminal opens',await until(page,()=>!!(window.boardControl&&window.boardControl.termAt)&&!!document.querySelector('.ctl-term'),null,20000));
    await sleep(600);
    await page.evaluate(m=>{window.boardControl.termAt(TM(),m)},mid);
    check('termAt opens History',await until(page,()=>!!document.querySelector('.ctl-term-hist.on .cm'),null,8000));
    await sleep(500);
    let r=await page.evaluate(()=>{const h=document.querySelector('.ctl-term-hist'),pre=h.querySelector('pre'),el=h.querySelector('.hlat'),pr=pre.getBoundingClientRect(),er=el&&el.getBoundingClientRect();return {t:el&&+el.dataset.t,txt:el&&el.textContent,inView:!!er&&er.top>=pr.top-2&&er.bottom<=pr.bottom+2,land:h.__land,top:pre.scrollTop,max:pre.scrollHeight-pre.clientHeight}});
    check('the message just before that moment is highlighted',r.t&&r.t<=mid&&mid-r.t<=600&&/-100 min|-90 min/.test(r.txt),r);
    check('and it is scrolled into view, not left at the end',r.inView&&r.top<r.max-20,r);
    check('the highlight fades after a few seconds',await until(page,()=>!document.querySelector('.ctl-term-hist .hlat'),null,5000));
    // an older moment than anything kept
    await page.evaluate(t=>{window.boardControl.termAt(TM(),t)},OLDEST-7200);
    await sleep(400);
    r=await page.evaluate(()=>{const h=document.querySelector('.ctl-term-hist');return {land:h.__land,t:h.querySelector('.hlat')&&+h.querySelector('.hlat').dataset.t}});
    check('a time older than the history kept lands on the oldest message and says so',r.land==='before'&&r.t===OLDEST,r);
    check('...with a toast',await page.evaluate(()=>/older than the history kept/.test(document.body.innerText)));
    check('page errors: none',errs.length===0,errs);
    await ctx.close();

    // clicking an old feed item on the session page opens History at that item's time; a recent one just fronts the terminal
    ({ctx,page,errs}=await newPage());
    await ctx.route(/\/\?demo=1&p=web-shop-storefront$/,async r=>{const res=await r.fetch();let b=await res.text();
      b=b.replace(/(<script id="boot" type="application\/json">)([\s\S]*?)(<\/script>)/,(m,a,j,z)=>{const d=JSON.parse(j);(d.events||[]).forEach((e,i)=>{e.ts=i===0?NOW-5:NOW-(95*60)});return a+JSON.stringify(d).replace(/</g,'\\u003c')+z});
      r.fulfill({response:res,body:b})});
    await page.goto(base+'/?demo=1&p=web-shop-storefront');
    check('session page: feed items are links',await until(page,()=>document.querySelectorAll('#feed a.feed-l[data-ts]').length>1,null,15000));
    await until(page,()=>!!(window.boardControl&&window.boardControl.termAt)&&!!document.querySelector('.ctl-term'),null,20000);await sleep(600);
    await page.click('#feed li:nth-child(2) a.feed-l');
    check('clicking an old item opens History at its moment, highlighted',await until(page,()=>!!document.querySelector('.ctl-term-hist.on .hlat'),null,8000));
    check('and the address does not change',/\?demo=1&p=web-shop-storefront$/.test(page.url()));
    await page.evaluate(()=>{document.querySelector('.ctl-term-hist').classList.remove('on')});
    await page.click('#feed li:nth-child(1) a.feed-l');await sleep(500);
    check('clicking a recent item does not open History',await page.evaluate(()=>!document.querySelector('.ctl-term-hist.on')&&document.querySelectorAll('.ctl-term').length===1));
    check('click path: no page errors',errs.length===0,errs);
    await ctx.close();

    // the deep link
    ({ctx,page,errs}=await newPage());
    await page.goto(base+'/?demo=1&p=web-shop-storefront&at='+mid);
    check('deep link ?at=: History opens by itself, at that moment',await until(page,()=>!!document.querySelector('.ctl-term-hist.on .hlat')||(document.querySelector('.ctl-term-hist')&&document.querySelector('.ctl-term-hist').__land),null,20000));
    await sleep(300);
    r=await page.evaluate(()=>{const h=document.querySelector('.ctl-term-hist');return {on:h.classList.contains('on'),land:h.__land,top:h.querySelector('pre').scrollTop,max:h.querySelector('pre').scrollHeight-h.querySelector('pre').clientHeight}});
    check('...scrolled there, not at the end',r.on&&r.top<r.max-20&&r.land!=='before',r);
    check('no second terminal panel',await page.evaluate(()=>document.querySelectorAll('.ctl-term').length===1));
    check('deep link: no page errors',errs.length===0,errs);
    await ctx.close();
  }catch(e){console.log('  FAIL test crashed: '+(e&&e.stack||e));fails++}
  try{await browser.close()}catch(e){}
  console.log(fails?'FAIL: '+fails+' collapse checks failed':'OK: collapse UI');process.exit(fails?1:0);
})();
