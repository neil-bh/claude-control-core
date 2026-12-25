#!/usr/bin/env node
// Browser test: how a session's terminal panel opens and re-opens (20 Nov 2026). Throwaway board (fake HOME, demo data,
// ?demo=1&p=web-shop-storefront is synthetic, never a real project); the web terminal (ttyd /term) is stubbed in the browser by
// a page with a FAKE xterm that behaves like the real one where it matters here: it re-fits on a window resize (a second
// "tmux resize" whenever the column count changes), loads fonts, and replays scrollback in bursts after load.
// Proves (1) no jitter: the frame is laid out at its final size from the start but invisible (opacity 0, skeleton showing)
// and is revealed only after the fit, the font and the end of the first output burst; after the reveal the frame's size
// does not change and the terminal gets no further resize; the scrollback is all there; reduced motion has no transition.
// (2) the robot reopens it: open by the session's robot, close, click the robot again, three times; by keyboard (Enter on the
// robot); by the Terminal button, the palette's call and the deep link, none of which opens a second panel.
// Needs remote-browser's playwright (RB=); prints SKIP and exits 0 without it.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP term-open UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP term-open UI: no cached Chromium');process.exit(0)}
const BOARD=process.env.BOARD||path.join(__dirname,'../server/bin/board');
let fails=0;const check=(n,c,x)=>{console.log((c?'  PASS ':'  FAIL ')+n+(x&&!c?'  ('+x+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||6000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(80)}return false}
const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','board-term-open-'));
let srv=null,browser=null;
function cleanup(){try{if(srv&&srv.exitCode===null)srv.kill('SIGKILL')}catch(e){}try{fs.rmSync(home,{recursive:true,force:true})}catch(e){}}
process.on('exit',cleanup);for(const sg of ['SIGINT','SIGTERM','SIGHUP'])process.on(sg,()=>{cleanup();process.exit(130)});

// the stub terminal page: ~30 ms after load the scrollback starts replaying (8 bursts, 40 ms apart); the window's resize
// event refits (cols from the width and the font size) and counts a resize when the columns change.
const FAKE=`<html><body style="margin:0;background:#111"><div id=t style="width:100%;height:100%"></div><script>
var T0=Date.now(),W=window,cbs=[],lines=[],cols=0;
function fit(){var c=Math.max(10,Math.floor(W.innerWidth/(term.options.fontSize*0.6)));if(c!==cols){cols=c;term.cols=c;W.__resizes.push({t:Date.now(),cols:c})}}
W.__resizes=[];W.__writes=[];
var term=W.term={options:{fontSize:15,fontFamily:'monospace'},cols:0,rows:30,refresh:function(){},
  onWriteParsed:function(f){cbs.push(f)},
  buffer:{active:{get length(){return lines.length},baseY:0,getLine:function(i){var s=lines[i];return s==null?undefined:{translateToString:function(){return s}}}}}};
W.addEventListener('resize',fit);fit();
var n=0;(function burst(){if(n>=8)return;for(var i=0;i<20;i++)lines.push('scrollback line '+(n*20+i));n++;W.__writes.push(Date.now());cbs.forEach(function(f){f()});setTimeout(burst,40)})();
</script></body></html>`;

// 0.106.0 stubs. CLOSED: the socket closed before anything was drawn, so ttyd's own grey "Press Enter to Reconnect" overlay sits
// in the terminal (the real one is an addon's overlayNode; xterm() finds it through _addonManager). SLOW: healthy, but the first
// output only arrives after 6 s (no overlay, an empty buffer): it must NOT be called a failure.
const CLOSED=`<html><body style="margin:0;background:#111"><div id=t></div><script>
var W=window,ov=document.createElement('div');ov.id='ov';ov.textContent='Press \u23ce to Reconnect';ov.style.cssText='position:absolute;inset:0;background:#8883;color:#ddd';document.body.appendChild(ov);
W.term={options:{fontSize:15,fontFamily:'monospace'},cols:80,rows:30,refresh:function(){},onWriteParsed:function(){},_addonManager:{_addons:[{instance:{overlayNode:ov}}]},
  buffer:{active:{length:0,baseY:0,getLine:function(){return undefined}}}};
</script></body></html>`;
const SLOW=`<html><body style="margin:0;background:#111"><div id=t></div><script>
var W=window,lines=[],cbs=[];W.term={options:{fontSize:15,fontFamily:'monospace'},cols:80,rows:30,refresh:function(){},onWriteParsed:function(f){cbs.push(f)},
  buffer:{active:{get length(){return lines.length},baseY:0,getLine:function(i){var s=lines[i];return s==null?undefined:{translateToString:function(){return s}}}}}};
setTimeout(function(){for(var i=0;i<30;i++)lines.push('late line '+i);cbs.forEach(function(f){f()})},6000);
</script></body></html>`;

(async()=>{
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  srv=cp.spawn(BOARD,['--serve','127.0.0.1:'+port],{env:Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',CLAUDE_ACTIVITY_DIR:path.join(home,'act'),BOARD_CONTROL_AUDIT:path.join(home,'audit.log')}),stdio:'ignore'});
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<100;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  async function newPage(opts,o2){opts=Object.assign({},opts||{});opts.__b=0;delete opts.__b;
    const ctx=await browser.newContext(Object.assign({extraHTTPHeaders:{'Tailscale-User-Login':'owner@test'},viewport:{width:1500,height:900}},opts||{}));
    const attached=[];
    await ctx.route('**/term/**',r=>{attached.push(new URL(r.request().url()).searchParams.get('arg'));r.fulfill({status:200,contentType:'text/html',body:(o2&&o2.body)||FAKE})});
    await ctx.route(/\/events(\?|$)/,r=>r.abort());
    // ensure answers at once (a project that is already running)
    await ctx.route('**/api/control/ensure',r=>r.fulfill({status:200,contentType:'application/json',body:'{"ok":true,"action":"alive"}'}));
    const page=await ctx.newPage();const errs=[];page.on('pageerror',e=>errs.push(e.message));
    return {ctx,page,errs,attached};
  }
  try{
    const {ctx,page,errs,attached}=await newPage();
    // record every class change of the panel and every size change of its frame, with timestamps
    await page.addInitScript(()=>{window.__rec={reveal:0,rects:[],vis:[]};
      new MutationObserver(()=>{var p=document.querySelector('.ctl-term');if(!p)return;var f=p.querySelector('iframe'),b=p.classList.contains('booting');
        window.__rec.vis.push({t:Date.now(),booting:b,op:f?+getComputedStyle(f).opacity:null,sk:getComputedStyle(p.querySelector('.ctl-tboot')).display});
        if(!b&&!window.__rec.reveal)window.__rec.reveal=Date.now()}).observe(document,{subtree:true,attributes:true,attributeFilter:['class']});
      var ro=new ResizeObserver(es=>{es.forEach(e=>window.__rec.rects.push({t:Date.now(),w:Math.round(e.contentRect.width),h:Math.round(e.contentRect.height)}))});
      new MutationObserver(()=>{var f=document.querySelector('.ctl-term iframe');if(f&&!f.__ro){f.__ro=1;ro.observe(f)}}).observe(document,{subtree:true,childList:true})});
    await page.goto(base+'/?demo=1&p=web-shop-storefront');
    check('the owner gets the controls',await until(page,()=>!!(window.boardControl&&window.boardTerm),null,20000));
    // the session's page opens its terminal by itself (the deep link)
    check('the session page auto-opens its terminal, once',await until(page,()=>document.querySelectorAll('.ctl-term').length===1,null,8000));
    check('the stub terminal attached', await until(page,()=>!!document.querySelector('.ctl-term iframe[src]')));
    // 1. no jitter
    check('revealed after fit + font + first output',await until(page,()=>window.__rec.reveal>0,null,4000));
    await sleep(900);
    const r=await page.evaluate(()=>{const f=document.querySelector('.ctl-term iframe').contentWindow;return {rec:window.__rec,resizes:f.__resizes,writes:f.__writes,lines:f.term.buffer.active.length,fs:f.term.options.fontFamily}});
    const rv=r.rec.reveal,first=r.rec.vis[0]||{};
    check('hidden (opacity 0) with the skeleton showing while it settled',first.booting===true&&first.op===0&&first.sk!=='none',JSON.stringify(first));
    const lastWrite=Math.max.apply(null,r.writes);
    check('revealed only after the first output burst ended (>=120 ms quiet)',r.writes.length===8&&rv>=lastWrite+110,JSON.stringify({rv,lastWrite,w:r.writes.length}));
    check('the board font was switched in before the reveal',/Board Mono/.test(r.fs));
    const afterRects=r.rec.rects.filter(x=>x.t>rv+30),afterResizes=r.resizes.filter(x=>x.t>rv+30);
    check('ZERO size changes of the terminal frame after the reveal',afterRects.length===0,JSON.stringify(afterRects));
    check('ZERO terminal resizes (tmux window changes) after the reveal',afterResizes.length===0,JSON.stringify(afterResizes));
    check('the frame was at its final size before the reveal (no size change from the first measure on, bar the pin)',new Set(r.rec.rects.filter(x=>x.t>=rv-80).map(x=>x.w+'x'+x.h)).size<=1,JSON.stringify(r.rec.rects));
    {const bar=async()=>page.evaluate(()=>{const b=document.querySelector('.ctl-term-bar'),q=x=>b.querySelector(x);return {acts:[...b.querySelectorAll('button')].filter(e=>e.offsetParent).map(e=>e.dataset.a),pin:q('.ctl-pin').title,max:q('[data-a=max]').title,pinned:document.querySelector('.ctl-term').classList.contains('pinned')}});
     let st=await bar();const names=['hist','pin','max','det','x'];
     check('the title bar shows History, Pin, Maximise, Own window and Close',names.every(n=>st.acts.includes(n)),JSON.stringify(st));
     check('the menu (More) is the far-left of the right-hand buttons, directly before Voice; there is no separate Dictate button (Voice covers it)',st.acts.indexOf('more')>=0&&st.acts.indexOf('more')+1===st.acts.indexOf('voice')&&!st.acts.includes('mic'),JSON.stringify(st.acts));
     if(st.pinned){await page.click('.ctl-term-bar .ctl-pin');await sleep(300);st=await bar();check('unpinned: the pin button now says to pin again, and the window is floating',!st.pinned&&/^Pin/.test(st.pin),JSON.stringify(st))}
     await page.click('.ctl-term-bar [data-a=max]');await sleep(300);st=await bar();check('maximised: the button says Restore',st.max==='Restore',JSON.stringify(st));
     await page.click('.ctl-term-bar [data-a=max]');await sleep(300);st=await bar();check('restored: the button says Maximise again',st.max==='Maximise',JSON.stringify(st))
     /* 0.140.7: Maximise on a pinned terminal unpins it; Pin docks it back; Unpin gives a reasonable floating window, never a maximised one */
     const ps=()=>page.evaluate(()=>{const p=document.querySelector('.ctl-term'),r=p.getBoundingClientRect();return {pinned:p.classList.contains('pinned'),max:p.classList.contains('max'),w:Math.round(r.width),h:Math.round(r.height),vw:innerWidth,vh:innerHeight}});
     if(!(await ps()).pinned){await page.click('.ctl-term-bar .ctl-pin');await sleep(300)}
     let q=await ps();check('(set-up) the terminal is pinned',q.pinned&&!q.max,JSON.stringify(q));
     await page.click('.ctl-term-bar [data-a=max]');await sleep(300);q=await ps();
     check('Maximise on a pinned terminal unpins it and maximises it',!q.pinned&&q.max&&q.w>=q.vw*0.9,JSON.stringify(q));
     await page.click('.ctl-term-bar .ctl-pin');await sleep(300);q=await ps();
     check('Pin on that maximised window docks it back to the edge (pinned, not maximised)',q.pinned&&!q.max&&q.w<q.vw*0.8,JSON.stringify(q));
     await page.click('.ctl-term-bar .ctl-pin');await sleep(300);q=await ps();
     check('Unpin after that gives a floating window of a reasonable size, not maximised',!q.pinned&&!q.max&&q.w<q.vw*0.85&&q.h<q.vh*0.8&&q.w>=300,JSON.stringify(q))}
    check('all the scrollback is there',r.lines===160,String(r.lines));
    check('the frame is visible now and the skeleton is gone',await page.evaluate(()=>{const p=document.querySelector('.ctl-term');return getComputedStyle(p.querySelector('iframe')).opacity==='1'&&getComputedStyle(p.querySelector('.ctl-tboot')).display==='none'}));
    // 2. the robot reopens it, three times
    // find the robot by hovering the canvas until the pointer turns into a hand, then click there
    const robot=async()=>{const b=await page.evaluate(()=>{const r=document.getElementById('sky').getBoundingClientRect();return {x:r.left,y:r.top,w:r.width,h:r.height}});
      for(let fy=0.2;fy<=0.8;fy+=0.1)for(let fx=0.3;fx<=0.7;fx+=0.05){const x=b.x+b.w*fx,y=b.y+b.h*fy;await page.mouse.move(x,y);
        if(await page.evaluate(()=>document.getElementById('sky').style.cursor==='pointer'&&!/^<b>End /.test(document.getElementById('tip').innerHTML))){  /* the robot itself, not its End button */await page.mouse.click(x,y);return true}}return false};
    const panels=()=>page.evaluate(()=>document.querySelectorAll('.ctl-term').length);
    for(let i=1;i<=3;i++){
      await page.click('.ctl-term .ctl-term-bar [data-a=x]');
      check('round '+i+': closing the terminal removes the panel',await until(page,()=>!document.querySelector('.ctl-term'),null,3000));
      await sleep(700);  /* the page re-lays out when the dock closes: let the robot settle before pointing at it */
      check('round '+i+': the robot is found',await robot());
      check('round '+i+': the robot click reopens it',await until(page,()=>document.querySelectorAll('.ctl-term').length===1,null,4000),await page.evaluate(()=>JSON.stringify({tip:document.getElementById('tip').innerHTML.slice(0,80),panels:document.querySelectorAll('.ctl-term').length,modal:!!document.querySelector('.ctl-modal,.endm,dialog[open]'),url:location.search,solo:document.documentElement.className})));
      await robot();await sleep(250);
      check('round '+i+': a second robot click does not open a second panel',await panels()===1);
    }
    // keyboard
    await page.click('.ctl-term .ctl-term-bar [data-a=x]');await until(page,()=>!document.querySelector('.ctl-term'),null,3000);
    await page.focus('#sky');await page.keyboard.press('Enter');
    check('keyboard: Enter on the robot reopens it',await until(page,()=>document.querySelectorAll('.ctl-term').length===1,null,4000));
    await page.click('.ctl-term .ctl-term-bar [data-a=x]');await until(page,()=>!document.querySelector('.ctl-term'),null,3000);
    await page.focus('#sky');await page.keyboard.press('Space');
    check('keyboard: Space on the robot reopens it',await until(page,()=>document.querySelectorAll('.ctl-term').length===1,null,4000));
    // the card's own robot, the Terminal button, the palette's call
    await page.click('.ctl-term .ctl-term-bar [data-a=x]');await until(page,()=>!document.querySelector('.ctl-term'),null,3000);
    await page.$eval('.card .r1 .bot',b=>b.click());
    check('the card’s robot reopens it',await until(page,()=>document.querySelectorAll('.ctl-term').length===1,null,4000));
    await page.click('.ctl-term .ctl-term-bar [data-a=x]');await until(page,()=>!document.querySelector('.ctl-term'),null,3000);
    await page.evaluate(()=>{window.boardControl.term('web-shop-storefront');window.boardControl.term('web-shop-storefront')});await sleep(300);
    check('the palette’s boardControl.term fronts the open one: still one panel',await panels()===1);
    const n0=attached.length;await page.click('#sky',{position:{x:5,y:5}});
    check('no panel was opened twice (one frame load per open)',attached.length>=1&&n0===attached.length);
    check('no page errors',errs.length===0,errs.join(' | '));
    await ctx.close();
    // 3. reduced motion: nothing animates, still revealed
    const rm=await newPage({reducedMotion:'reduce'});
    await rm.page.goto(base+'/?demo=1&p=web-shop-storefront');
    check('reduced motion: the terminal opens',await until(rm.page,()=>document.querySelectorAll('.ctl-term').length===1,null,10000));
    check('reduced motion: no transition on the frame, no animation on the panel or the skeleton',await rm.page.evaluate(()=>{const p=document.querySelector('.ctl-term');return getComputedStyle(p.querySelector('iframe')).transitionDuration==='0s'&&getComputedStyle(p).animationName==='none'&&getComputedStyle(p.querySelector('.ctl-tboot s')).animationName==='none'}));
    check('reduced motion: it is revealed all the same',await until(rm.page,()=>!document.querySelector('.ctl-term').classList.contains('booting'),null,4000));
    check('reduced motion: no page errors',rm.errs.length===0,rm.errs.join(' | '));
    await rm.ctx.close();
    // 4. a phone-ish width (auto-fit steps the size) with a SLOW font load: the font is awaited before the first fit, and
    // nothing resizes after the reveal
    const sl=await newPage({viewport:{width:700,height:900}});
    await sl.ctx.route('**/pwa/fonts/**',async r=>{await sleep(900);r.continue()});
    await sl.page.addInitScript(()=>{window.__rev=0;new MutationObserver(()=>{var p=document.querySelector('.ctl-term');if(p&&!p.classList.contains('booting')&&!window.__rev)window.__rev=Date.now()}).observe(document,{subtree:true,attributes:true,attributeFilter:['class']})});
    await sl.page.goto(base+'/?demo=1&p=web-shop-storefront');
    check('slow font: the terminal opens and is revealed',await until(sl.page,()=>window.__rev>0,null,12000));
    await sleep(900);
    const sr=await sl.page.evaluate(()=>{const f=document.querySelector('.ctl-term iframe').contentWindow;return {rev:window.__rev,rs:f.__resizes,fs:f.term.options.fontFamily}});
    check('slow font: the board font was in before the reveal',/Board Mono/.test(sr.fs));
    check('slow font: ZERO terminal resizes after the reveal',sr.rs.filter(x=>x.t>sr.rev+30).length===0,JSON.stringify({rev:sr.rev,rs:sr.rs}));
    check('slow font: no page errors',sl.errs.length===0,sl.errs.join(' | '));
    await sl.ctx.close();
    // 5. 0.106.0: a closed socket shows the friendly failure after about 4 s (not 12-15 s), replacing ttyd's raw overlay; a slow but healthy one does not
    {const cl=await newPage({},{body:CLOSED});await cl.page.addInitScript(()=>{window.__t0=Date.now();window.__f=0;new MutationObserver(()=>{var p=document.querySelector('.ctl-term');if(p&&p.classList.contains('failed')&&!window.__f)window.__f=Date.now()}).observe(document,{subtree:true,attributes:true,attributeFilter:['class']})});
      await cl.page.goto(base+'/?demo=1&p=web-shop-storefront');
      check('closed socket: the friendly "Can\u2019t connect" panel appears',await until(cl.page,()=>{const e=document.querySelector('.ctl-term.failed .ctl-tfail');return !!e&&getComputedStyle(e).display!=='none'&&/connect to the terminal/.test(e.textContent)},null,12000));
      const dt=await cl.page.evaluate(()=>window.__f-window.__t0);
      check('closed socket: it came after about 4 s of the closed overlay (3 to 9 s from the page opening, not 12 to 15)',dt>=3000&&dt<=9000,String(dt));
      check('closed socket: ttyd\u2019s raw overlay is hidden and the panel covers the frame',await cl.page.evaluate(()=>{const f=document.querySelector('.ctl-term iframe'),o=f.contentDocument.getElementById('ov'),e=document.querySelector('.ctl-tfail'),r=e.getBoundingClientRect(),q=f.getBoundingClientRect();return getComputedStyle(o).display==='none'&&r.width>=q.width-2&&r.height>=q.height-60}));
      const n=await cl.page.evaluate(()=>1);await sleep(1800);
      check('closed socket: it stays up (no more automatic reconnects once it shows)',await cl.page.evaluate(()=>!!document.querySelector('.ctl-term.failed')));
      check('closed socket: no page errors',cl.errs.length===0,cl.errs.join(' | '));await cl.ctx.close()}
    {const sw=await newPage({},{body:SLOW});await sw.page.goto(base+'/?demo=1&p=web-shop-storefront');
      await until(sw.page,()=>!!document.querySelector('.ctl-term iframe[src]'),null,8000);await sleep(6800);
      check('slow healthy connection (first output after 6 s): not called a failure',await sw.page.evaluate(()=>!document.querySelector('.ctl-term.failed')));
      check('slow healthy connection: it is revealed once the output arrives',await until(sw.page,()=>!document.querySelector('.ctl-term').classList.contains('booting'),null,5000));
      check('slow healthy connection: no page errors',sw.errs.length===0,sw.errs.join(' | '));await sw.ctx.close()}
    {// 0.109.1: a terminal the person closed stays closed when they come back to the page
      const cs=await newPage({},{});await cs.page.goto(base+'/?demo=1&p=web-shop-storefront');
      check('closed stays closed: it opens by itself the first time',await until(cs.page,()=>document.querySelectorAll('.ctl-term').length===1,null,8000));
      await cs.page.evaluate(()=>window.boardTerm.close('web-shop-storefront'));
      check('closed stays closed: it is closed',await until(cs.page,()=>document.querySelectorAll('.ctl-term').length===0,null,3000));
      await cs.page.goto(base+'/files?demo=1');await sleep(600);await cs.page.goBack();await sleep(1800);
      check('closed stays closed: coming back to the page does not reopen it',await cs.page.evaluate(()=>document.querySelectorAll('.ctl-term').length===0));
      await cs.page.goto(base+'/?demo=1&p=web-shop-storefront');await sleep(1800);
      check('closed stays closed: nor does reloading the page',await cs.page.evaluate(()=>document.querySelectorAll('.ctl-term').length===0));
      await cs.page.evaluate(()=>window.boardTerm.open('web-shop-storefront'));
      check('closed stays closed: opening it by hand works',await until(cs.page,()=>document.querySelectorAll('.ctl-term').length===1,null,3000));
      await cs.page.evaluate(()=>window.boardTerm.close('web-shop-storefront'));
      await cs.page.evaluate(()=>window.boardTerm.open('web-shop-storefront'));await cs.page.evaluate(()=>window.boardTerm.close('web-shop-storefront'));
      check('closed stays closed: no page errors',cs.errs.length===0,cs.errs.join(' | '));await cs.ctx.close()}
  }finally{try{await browser.close()}catch(e){}}
  console.log(fails?`FAIL: ${fails} check(s)`:'OK: all terminal-open checks passed');process.exit(fails?1:0);
})().catch(e=>{console.error(e);try{browser&&browser.close()}catch(x){}process.exit(2)});
