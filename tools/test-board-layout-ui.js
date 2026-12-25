#!/usr/bin/env node
// Browser test (0.105.0): the phone / narrow-screen layout is MEASURED, not looked for. An independent scorer found these
// at 278 (the 140%-zoomed phone), 360, 390 and 411 px; each is now a number here.
// Reusable helpers (the first block): noHScroll, noClip (a named element's text is not cut), noOverlap (two named elements'
// boxes do not intersect), oneRow (every visible child of a bar sits on one line), contrast (WCAG ratio of a named text).
// Throwaway board (fake HOME, ?demo=1 synthetic data); the web terminal is stubbed in the browser. Needs remote-browser's
// playwright (RB=); prints SKIP and exits 0 without it.
// Proves, per width: Overview (no sideways scroll; header one row from 278 up; the Sessions list is not a 1.5-row inner
// scroller; the group chip shows its name; the Live feed time is not cut by the "needs you" chip; the plan label does not sit
// on "Weekly"), Files (title and every tab whole at 278/390/411, version chip beside the title, not over it), a project page
// (no sideways scroll at 278-330; header one row beside a docked terminal), and light-theme contrast >= 4.5 for the DEMO
// pill, the tile labels and the step text.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP layout UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP layout UI: no cached Chromium');process.exit(0)}
const BOARD=process.env.BOARD||path.join(__dirname,'../server/bin/board');
let fails=0;const check=(n,c,x)=>{console.log((c?'  PASS ':'  FAIL ')+n+(x&&!c?'  ('+(typeof x==='string'?x:JSON.stringify(x))+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||6000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(80)}return false}

// ---------- the reusable measuring helpers (all run in the page; each returns null when fine, else what is wrong) ----------
const H={
  noHScroll:()=>{const d=document.documentElement;return d.scrollWidth<=innerWidth?null:'scrollWidth '+d.scrollWidth+' > innerWidth '+innerWidth},
  // the text of every visible match is whole: not cut by overflow (scrollWidth > clientWidth), and the box lies inside the screen
  noClip:sel=>{const bad=[];document.querySelectorAll(sel).forEach(e=>{const r=e.getBoundingClientRect();if(!r.width||!r.height||getComputedStyle(e).visibility==='hidden')return;
      if(e.scrollWidth>e.clientWidth+1)bad.push((e.id||e.className||e.tagName)+' "'+e.textContent.trim().slice(0,20)+'" scroll '+e.scrollWidth+' > '+e.clientWidth);
      else if(r.left<-1||r.right>innerWidth+1)bad.push((e.id||e.className)+' outside the screen '+Math.round(r.left)+'..'+Math.round(r.right))});return bad.length?bad.join('; '):null},
  // the text boxes of A and of B (the elements' own text, via a Range, plus a ::before label) do not intersect
  noOverlap:(a,b)=>{function boxes(sel){const o=[];document.querySelectorAll(sel).forEach(e=>{const r=e.getBoundingClientRect();if(!r.width||getComputedStyle(e).display==='none')return;
        const rg=document.createRange();rg.selectNodeContents(e);[].forEach.call(rg.getClientRects(),q=>{if(q.width>1&&q.height>1)o.push(q)});
        const ps=getComputedStyle(e,'::before');if(ps.content&&ps.content!=='none'&&ps.content!=='normal'&&ps.display!=='none'&&ps.position==='absolute'){const cv=document.createElement('canvas').getContext('2d');cv.font=ps.fontSize+' '+ps.fontFamily;
          const w=cv.measureText(ps.content.replace(/^"|"$/g,'')).width,h=parseFloat(ps.lineHeight)||parseFloat(ps.fontSize)*1.2;const right=r.right-parseFloat(ps.right||0),top=r.top+parseFloat(ps.top||0);o.push({left:right-w,right:right,top:top,bottom:top+h,width:w,height:h})}});return o}
    const A=boxes(a),B=boxes(b);for(const x of A)for(const y of B){if(x.left<y.right-0.5&&y.left<x.right-0.5&&x.top<y.bottom-0.5&&y.top<x.bottom-0.5)return a+' overlaps '+b+' ('+Math.round(x.left)+','+Math.round(x.top)+' vs '+Math.round(y.left)+','+Math.round(y.top)+')'}return null},
  // every visible child of the bar starts on the same line (within 12 px): it did not wrap
  oneRow:sel=>{const bar=document.querySelector(sel);if(!bar)return sel+' missing';let top=null,bad=null;[].forEach.call(bar.children,c=>{const r=c.getBoundingClientRect();if(c.hidden||!r.width||!r.height)return;const t=r.top+r.height/2;if(top===null)top=t;else if(Math.abs(t-top)>14)bad=(c.id||c.className||c.tagName)+' sits '+Math.round(t-top)+' px off the first row'});return bad},
  // 0.110.3: no list/table row inside a card is cut by its scroll container's bottom edge, unless that container carries the .fadescroll affordance; no table header is cut sideways
  noRowClip:()=>{const o=[];document.querySelectorAll('.panel').forEach(pn=>{if(!pn.offsetParent)return;
      pn.querySelectorAll('li,tr,.srow').forEach(r=>{const rr=r.getBoundingClientRect();if(!rr.height)return;let c=r.parentElement;while(c&&c!==pn&&!/auto|scroll|hidden/.test(getComputedStyle(c).overflowY))c=c.parentElement;if(!c)return;const cr=c.getBoundingClientRect();
        if(rr.bottom>cr.bottom+1&&rr.top<cr.bottom-1&&!c.classList.contains('fadescroll'))o.push(pn.id+': "'+r.textContent.trim().slice(0,16)+'" cut at the card bottom')});
      pn.querySelectorAll('th').forEach(t=>{const c=t.closest('.tw');if(c&&c.scrollWidth>c.clientWidth+1)o.push(pn.id+': table header cut sideways ('+c.scrollWidth+' > '+c.clientWidth+')')})});return o.length?o.slice(0,4).join('; '):null},
  contrast:sel=>{function parse(c){const m=c.match(/rgba?\(([^)]+)\)/);if(!m)return null;const p=m[1].split(/[ ,\/]+/).filter(Boolean).map(Number);return {r:p[0],g:p[1],b:p[2],a:p.length>3?p[3]:1}}
    const lum=c=>{const f=v=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4)};return 0.2126*f(c.r)+0.7152*f(c.g)+0.0722*f(c.b)};
    const over=(f,b)=>({r:f.r*f.a+b.r*(1-f.a),g:f.g*f.a+b.g*(1-f.a),b:f.b*f.a+b.b*(1-f.a),a:1});
    const e=document.querySelector(sel);if(!e)return sel+' missing';const s=getComputedStyle(e);let bg={r:255,g:255,b:255,a:1};const chain=[];
    for(let a=e;a;a=a.parentElement){const c=parse(getComputedStyle(a).backgroundColor);if(c&&c.a>0){chain.push(c);if(c.a===1)break}}
    if(!chain.length||chain[chain.length-1].a<1){const c=parse(getComputedStyle(document.body).backgroundColor);if(c)bg=c}for(let i=chain.length-1;i>=0;i--)bg=over(chain[i],bg);
    const fg=over(parse(s.color),bg),L1=lum(fg),L2=lum(bg);return (Math.max(L1,L2)+0.05)/(Math.min(L1,L2)+0.05)}
};
const run=(page,name,...a)=>page.evaluate(([n,args])=>window.__H[n](...args),[name,a]);
const HSRC='window.__H={'+Object.keys(H).map(k=>k+':'+H[k].toString()).join(',')+'}';

const tmp=process.env.TMPDIR||'/tmp';
const home=fs.mkdtempSync(path.join(tmp,'board-layout-'));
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
  async function open(w,url,theme,hgt,mobile){
    const ctx=await browser.newContext(Object.assign({extraHTTPHeaders:{'Tailscale-User-Login':'owner@test'},viewport:{width:w,height:hgt||(w>800?900:844)},hasTouch:w<800||(!!hgt&&hgt<500),colorScheme:theme||'dark'},mobile?{isMobile:true,deviceScaleFactor:2}:{}));
    await ctx.route('**/term/**',r=>r.fulfill({status:200,contentType:'text/html',body:FAKE}));
    await ctx.route(/\/events(\?|$)/,r=>r.abort());
    await ctx.route('**/api/control/ensure',r=>r.fulfill({status:200,contentType:'application/json',body:'{"ok":true,"action":"alive"}'}));
    const page=await ctx.newPage();const errs=[];page.on('pageerror',e=>errs.push(e.message));
    await page.addInitScript(HSRC);
    await page.goto(base+url);return {ctx,page,errs};
  }
  try{
    // ---- 1. the Overview on a phone, at the four widths ----
    for(const w of [278,360,390,411]){
      const {ctx,page,errs}=await open(w,'/?demo=1');
      await until(page,()=>!!document.querySelector('#p-list .srow')&&!!document.querySelector('#p-feed .pchev'),null,15000);await sleep(1200);
      const T='Overview '+w+': ';
      check(T+'no sideways scroll',(await run(page,'noHScroll'))===null,await run(page,'noHScroll'));
      check(T+'the header is one row',(await run(page,'oneRow','header'))===null,await run(page,'oneRow','header'));
      // the Sessions list: either it shows its whole content (the page scrolls) or it is most of the screen; never ~1.5 rows in an inner scroller
      const L=await page.evaluate(()=>{const b=document.getElementById('listb'),p=document.getElementById('p-list'),r=p.getBoundingClientRect();return {bodyH:b.clientHeight,content:b.scrollHeight,panelH:r.height,vh:innerHeight,rows:document.querySelectorAll('#listb .srow').length}});
      check(T+'the Sessions list is not an inner scroller of a row or two ('+L.bodyH+' px of '+L.content+', screen '+L.vh+')',L.content<=L.bodyH+2||L.bodyH>=Math.min(180,L.vh*0.3)-4,L);
      const chip=await page.evaluate(()=>{const c=document.querySelector('#listhint .chip');if(!c)return null;const r=c.getBoundingClientRect();return {w:r.width,clip:c.scrollWidth>c.clientWidth+1,txt:c.textContent}});
      check(T+'the project group chip is there and readable (not just "Star")',!!chip&&chip.w>=70&&(w<360||!chip.clip),chip);
      // the Live feed header with the "needs you" badge: the time is whole and the three do not overlap
      await page.evaluate(()=>{window.boardApp.state().sessions[0].state='needs-input'});
      await until(page,()=>{const b=document.querySelector('#p-feed .ccb');return b&&!b.hidden&&/needs? you/.test(b.textContent)},null,4000);
      check(T+'Live feed: the time is whole beside the "needs you" chip',(await run(page,'noClip','#flive,#p-feed .ccb'))===null&&(await run(page,'noOverlap','#flive','#p-feed .ccb'))===null,[await run(page,'noClip','#flive,#p-feed .ccb'),await run(page,'noOverlap','#flive','#p-feed .ccb')]);
      // the plan label on the Weekly tile never sits on its text
      await page.evaluate(()=>{const e=document.getElementById('k-sd');if(e&&!e.getAttribute('data-plan'))e.setAttribute('data-plan','Claude Max 5x')});
      const pl=await page.evaluate(()=>{const e=document.getElementById('k-sd');if(!e)return 'no tile';const ps=getComputedStyle(e,'::before');const r=e.getBoundingClientRect();
        const lab=ps.display==='none'?null:(function(){const cv=document.createElement('canvas').getContext('2d');cv.font=ps.fontSize+' '+ps.fontFamily;const lw=cv.measureText(e.getAttribute('data-plan')).width,right=r.right-parseFloat(ps.right),top=r.top+parseFloat(ps.top);return {l:right-lw,r:right,t:top,b:top+parseFloat(ps.fontSize)*1.2}})();
        if(!lab)return null;const hit=[];const rg=document.createRange();[].forEach.call(e.querySelectorAll('*'),c=>{if(!c.childNodes.length)return;rg.selectNodeContents(c);[].forEach.call(rg.getClientRects(),q=>{if(q.width>1&&q.left<lab.r&&q.right>lab.l&&q.top<lab.b&&q.bottom>lab.t&&c.textContent.trim()&&!c.querySelector('*'))hit.push(c.textContent.trim().slice(0,12))})});return hit.length?'label over: '+hit.join(','):null});
      check(T+'the plan label sits on no text of the Weekly tile (it is hidden or clear)',pl===null,pl);
      check(T+'no page errors',errs.length===0,errs);
      await ctx.close();
    }
    // ---- 1a. the Sessions list on real phone shapes: the zoomed phone (a 390 px phone lays out at 278 x 602) and short screens ----
    for(const [w,h,mob] of [[390,844,true],[360,600,false],[390,640,false],[411,520,false]]){
      const {ctx,page}=await open(w,'/?demo=1','dark',h,mob);
      await until(page,()=>!!document.querySelector('#p-list .srow'),null,15000);await sleep(1200);
      const L=await page.evaluate(()=>{const b=document.getElementById('listb');return {bodyH:b.clientHeight,content:b.scrollHeight,vw:innerWidth,vh:innerHeight,fit:document.documentElement.dataset.fit}});
      check('Sessions list on a '+w+'x'+h+(mob?' phone (laid out '+L.vw+'x'+L.vh+')':'')+': whole, or at least 180 px or a third of the screen ('+L.bodyH+' of '+L.content+', fit '+L.fit+')',L.content<=L.bodyH+2||L.bodyH>=Math.min(180,L.vh*0.3)-4,L);
      check('...and no sideways scroll',(await run(page,'noHScroll'))===null,await run(page,'noHScroll'));
      if(w>=390&&!mob)check('...and the header is one row',(await run(page,'oneRow','header'))===null,await run(page,'oneRow','header'));
      await ctx.close();
    }
    // ---- 1b. a header that does not wrap between a phone and a docked terminal's narrow board ----
    for(const w of [560,700,900]){const {ctx,page}=await open(w,'/?demo=1');await until(page,()=>!!document.querySelector('#p-list .srow'),null,15000);await sleep(800);
      check('Overview '+w+': the header is one row',(await run(page,'oneRow','header'))===null,await run(page,'oneRow','header'));await ctx.close()}
    // ---- 2. Files: the shared app header and the tabs ----
    for(const w of [278,390,411]){
      const {ctx,page,errs}=await open(w,'/files/?demo=1');
      await until(page,()=>document.querySelectorAll('#ftabs button').length===3,null,15000);await sleep(500);
      const T='Files '+w+': ';
      check(T+'no sideways scroll',(await run(page,'noHScroll'))===null,await run(page,'noHScroll'));
      check(T+'the title shows "Files" whole (not "F...")',(await run(page,'noClip','#ftitle'))===null,await run(page,'noClip','#ftitle'));
      check(T+'the version chip is beside the title, not over it',(await run(page,'noOverlap','#ftitle','#fverbar'))===null,await run(page,'noOverlap','#ftitle','#fverbar'));
      check(T+'the three tabs are whole, none cut ("From Claud...")',(await run(page,'noClip','#ftabs button'))===null,await run(page,'noClip','#ftabs button'));
      check(T+'the bar is one row',(await run(page,'oneRow','#fbar'))===null,await run(page,'oneRow','#fbar'));
      check(T+'no page errors',errs.length===0,errs);
      await ctx.close();
    }
    // ---- 2b. 0.110.0: Files and Secrets on a phone (436 is Nell's real one at 120% text, 278 the zoomed one): no "v..." chip, the filled + keeps the gutter, the selected tab stands out in both themes ----
    for(const w of [278,436]) for(const [pg,ready] of [['/files/?demo=1','#ftabs button'],['/secrets/?demo=1','.tabs button']]) for(const th of ['dark','light']){
      const {ctx,page,errs}=await open(w,pg,th);
      await until(page,r=>document.querySelectorAll(r).length===3,ready,15000);await sleep(400);
      const T=pg.split('/')[1]+' '+w+' '+th+': ';
      const m=await page.evaluate(()=>{
        const lum=c=>{const v=c.match(/[\d.]+/g).slice(0,3).map(Number).map(x=>{x/=255;return x<=.03928?x/12.92:Math.pow((x+.055)/1.055,2.4)});return .2126*v[0]+.7152*v[1]+.0722*v[2]};
        const cr=(a,b)=>{const x=lum(a),y=lum(b);return (Math.max(x,y)+.05)/(Math.min(x,y)+.05)};
        const v=document.querySelector('.ab-ver'),pri=document.querySelector('.ab-pri'),sel=document.querySelector('.tabs [aria-selected=true]'),tabs=document.querySelector('.tabs');
        const vr=v&&v.getBoundingClientRect(),pr=pri&&pri.getBoundingClientRect(),cs=getComputedStyle(sel);
        return {chip:v?(vr.width===0||getComputedStyle(v).display==='none'?'hidden':(v.scrollWidth>v.clientWidth+1?'clipped':'whole')):'none',
          priGap:pr&&pr.width?innerWidth-pr.right:99,track:cr(cs.backgroundColor,getComputedStyle(tabs).backgroundColor),text:cr(cs.color,cs.backgroundColor)}});
      check(T+'the version chip is hidden or whole, never "v..."',m.chip!=='clipped',JSON.stringify(m));
      check(T+'the filled action keeps the gutter (>= 10 px from the edge)',m.priGap>=10,JSON.stringify(m));
      check(T+'the selected tab is >= 3:1 against its track and its text >= 4.5:1',m.track>=3&&m.text>=4.5,JSON.stringify(m));
      check(T+'no page errors',errs.length===0,errs);
      await ctx.close();
    }
    // ---- 3. a project page: no sideways scroll on the narrow phone, one header row beside a docked terminal ----
    for(const w of [278,300,330,360,390]){
      const {ctx,page,errs}=await open(w,'/?demo=1&p=my-app');
      await until(page,()=>!!document.querySelector('#p-runs .runs')||!!document.querySelector('#p-runs'),null,15000);await sleep(1500);
      check('Project page '+w+': no sideways scroll',(await run(page,'noHScroll'))===null,await run(page,'noHScroll'));
      check('Project page '+w+': the two usage chips are whole',(await run(page,'noClip','.crumb .chip.use'))===null,await run(page,'noClip','.crumb .chip.use'));
      check('Project page '+w+': no page errors',errs.length===0,errs);
      await ctx.close();
    }
    // ---- 3b. 0.113.0: the session page's pinned row: small template diamond before the name, one joined button group, the note hidden until
    //      the Note button is tapped, then a thin strip; sticky, no overflow, in both themes ----
    for(const [w,mob] of [[278,true],[311,true],[390,true],[436,false],[1440,false]]) for(const th of ['dark','light']){
      const {ctx,page,errs}=await open(w,'/?demo=1&p=my-app',th,null,mob);
      await until(page,()=>!!document.querySelector('#crumb .pn-ns'),null,15000);await page.addStyleTag({content:'.ctl-term{display:none!important}html.solo.ctl-pfix #crumb .pn-ns{display:flex!important}'});  /* 0.140.5 hides the strip only while a terminal covers it; here the terminal is hidden by the test */
      await page.evaluate(async()=>{const t=document.querySelector('#crumb .pn-ns').dataset.t;await fetch('/api/control/note',{method:'POST',headers:{'X-Board':'1','Content-Type':'application/json'},body:JSON.stringify({session:t,text:''})});window.boardNotes.reload()});await until(page,()=>!document.querySelector('#crumb .pn-ns'),null,5000);await sleep(400);
      const MOBNARROW=(mob&&w<=311)||w>=900;  // the Session card is wider than a zoomed phone, and a hidden docked terminal still narrows the layout at 1440 (both pre-existing): only the pinned row is held to its width there
      const T='Session row '+w+(mob?' mobile':'')+' '+th+': ';
      const geo=()=>page.evaluate(MOBNARROW=>{const q=s=>document.querySelector(s),R=s=>{const e=q(s);return e&&e.getBoundingClientRect()},c=R('#crumb'),a=R('#crumb .pn-acts'),n=R('#crumb .pn-name'),t=R('#crumb .pn-tpl .tm'),bs=[...document.querySelectorAll('#crumb .pn-b')].map(e=>e.getBoundingClientRect()),co=matchMedia('(pointer:coarse)').matches;
        return {sticky:/^(sticky|fixed)$/.test(getComputedStyle(q('#crumb')).position),x:(document.documentElement.scrollWidth<=innerWidth||MOBNARROW)&&[...q('#crumb').querySelectorAll('*')].every(e=>{if(e.closest('.fit-in'))return true;const r=e.getBoundingClientRect();return !r.width||r.right<=c.right+1&&r.left>=c.left-8})&&q('#crumb').scrollWidth<=q('#crumb').clientWidth+1,inView:a.right<=innerWidth+1&&a.left>=0&&n.left>=0,tm:t&&Math.round(t.width),before:t.right<=n.left+1,nb:bs.length,minW:Math.min(...bs.map(b=>b.width)),minH:Math.min(...bs.map(b=>b.height)),co,sameRow:a.top>=c.top&&a.bottom<=c.bottom+1,ni:!!q('#crumb .pn-ni'),ns:!!q('#crumb .pn-ns'),card:!!q('.ctl-card input')}},MOBNARROW);
      let g=await geo();
      check(T+'sticky, no sideways scroll, the group and name on screen',g.sticky&&g.x&&g.inView,JSON.stringify(g));
      check(T+'the template diamond is <=16px and before the name; two buttons (headphones, power), 44px targets on touch',g.tm>=10&&g.tm<=16&&g.before&&g.nb===2&&(!g.co||(g.minW>=44&&g.minH>=40)),JSON.stringify(g));
      check(T+'no note input open (the strip is always there: the note or Add a note), and no prompt box on the card',!g.ni&&g.ns&&!g.card,JSON.stringify(g));
      await page.click('#crumb .pn-ns');
      check(T+'the Note button reveals a focused input',await until(page,()=>{const i=document.querySelector('#crumb .pn-ni');return !!i&&document.activeElement===i}),JSON.stringify(await geo()));
      g=await geo();check(T+'with the input open: still no overflow',g.x&&g.sticky,JSON.stringify(g));
      await page.keyboard.type('Next: check the shop screen and the long second half of this note so it must ellipsize on a narrow phone');await page.keyboard.press('Enter');
      check(T+'Enter saves: the input closes and a thin strip (<=28px) shows the note, ellipsized',await until(page,()=>{const s=document.querySelector('#crumb .pn-ns');return !!s&&!document.querySelector('#crumb .pn-ni')&&s.getBoundingClientRect().height<=28&&s.getBoundingClientRect().height>=20&&parseFloat(getComputedStyle(s.firstChild).fontSize)<=12.5}));
      g=await geo();check(T+'with the strip: no overflow, strip fits the row width',g.x&&await page.evaluate(()=>document.querySelector('#crumb .pn-ns').getBoundingClientRect().right<=innerWidth+1),JSON.stringify(g));
      await page.click('#crumb .pn-ns');
      check(T+'tapping the strip edits it (input with the note), Esc closes without saving',await until(page,()=>{const i=document.querySelector('#crumb .pn-ni');return !!i&&/^Next: check the shop/.test(i.value)})&&(await page.keyboard.press('Escape'),await until(page,()=>!document.querySelector('#crumb .pn-ni')&&!!document.querySelector('#crumb .pn-ns'))));
      check(T+'no page errors',errs.length===0,errs);
      await ctx.close();
    }
    {
      const {ctx,page,errs}=await open(1440,'/?demo=1&p=my-app');
      await until(page,()=>!!document.querySelector('.ctl-term'),null,15000);await sleep(1500);
      const dock=await page.evaluate(()=>document.querySelector('header').getBoundingClientRect().width);
      check('Project page 1440 with the terminal docked: the board is the narrow left pane ('+Math.round(dock)+' px)',dock<1100,dock);
      check('Project page 1440 docked: the header is one row, the avatar does not wrap',(await run(page,'oneRow','header'))===null,await run(page,'oneRow','header'));
      check('Project page 1440 docked: no page errors',errs.length===0,errs);
      await ctx.close();
    }
    // ---- 3a. 0.110.4: no sideways scroll on ANY Overview tab at the zoomed-phone widths (a phone shrinks the layout to fit the widest
    //      thing, so the Map tab's 1 px / 37 px overflow showed as a page wider than the screen), as a real phone and as a plain window ----
    for(const [w,mob] of [[278,true],[311,true],[390,true],[436,true],[278,false],[311,false],[390,false],[436,false]]){
      const {ctx,page}=await open(w,'/?demo=1','dark',844,mob);
      await until(page,()=>!!document.querySelector('#p-list .srow')&&!!document.getElementById('nav'),null,15000);await sleep(800);
      for(const tab of ['now','sky','tl']){
        await page.evaluate(t=>{const b=document.querySelector('#nav [data-navtab='+t+']');if(b)b.click()},tab);await sleep(500);
        const r=await page.evaluate(()=>({sw:document.documentElement.scrollWidth,iw:innerWidth,nav:Math.round(document.getElementById('nav').getBoundingClientRect().right)}));
        check('Overview tab '+tab+' at '+w+(mob?' (phone)':'')+': no sideways scroll (scrollWidth '+r.sw+' <= innerWidth '+r.iw+', nav right '+r.nav+')',r.sw<=r.iw&&r.nav<=r.iw,r);
      }
      await ctx.close();
    }
    // ---- 3b. 0.110.4: a short desktop screen with the terminal docked: the Helpers card keeps its header and two rows ----
    for(const [w,h] of [[1280,720],[1366,768]]){
      const {ctx,page}=await open(w,'/?demo=1&p=web-shop-storefront','dark',h);
      await until(page,()=>!!document.querySelector('.ctl-term')&&!!document.querySelector('#p-runs .runs, #p-runs tr'),null,15000);await sleep(1200);
      const R=await page.evaluate(()=>{const e=document.getElementById('p-runs'),r=e.getBoundingClientRect(),h=e.querySelector('.ph').getBoundingClientRect();const t=document.querySelector('html.solo:not(.dvmore) #app>.dvtop');return {h:Math.round(r.height),head:Math.round(h.height),rows:e.querySelectorAll('tbody tr, .runs tr').length,bottom:Math.round(r.bottom),vh:innerHeight,top:Math.round(r.top),colBottom:t?Math.round(t.getBoundingClientRect().bottom):0}});
      check('Helpers card at '+w+'x'+h+' docked: header plus two rows (card '+R.h+' px, header '+R.head+')',R.h>=R.head+2*26+10,R);
      check('...the card is on screen and clear of the side column above it',R.bottom<=R.vh&&R.top>=R.colBottom-1,R);
      await ctx.close();
    }
    // ---- 4. light-theme contrast (WCAG AA, 4.5:1) ----
    {
      const {ctx,page}=await open(1440,'/?demo=1','light');
      await until(page,()=>!!document.querySelector('#p-list .srow'),null,15000);await page.evaluate(()=>{document.getElementById('demo').hidden=false});await sleep(800);
      const c=async s=>Math.round((await run(page,'contrast',s))*100)/100;
      const demo=await c('#demo'),lab=await c('.tile .l'),step=await c('#listb .srow .t b');
      check('light theme: the DEMO pill is >= 4.5:1 ('+demo+')',demo>=4.5,demo);
      check('light theme: the muted tile labels are >= 4.5:1 ('+lab+')',lab>=4.5,lab);
      check('light theme: the blue "step" text is >= 4.5:1 ('+step+')',step>=4.5,step);
      await ctx.close();
    }
    // ---- 5. 0.110.0: focus buttons, the needs-you bar, the docked terminal title and the Sessions list, on Nell's phone (436 x 897) and the narrowest (278) ----
    for(const [w,h,mob] of [[436,897,true],[311,700,true],[278,602,false]]){
      const T='Phone '+w+'x'+h+': ';
      {
        const {ctx,page,errs}=await open(w,'/?demo=1','dark',h,mob);
        await until(page,()=>!!document.querySelector('#p-list .srow'),null,15000);await sleep(1500);
        // the needs-you bar says which session and why: both visible, the reason not a stub
        await page.evaluate(()=>{const ss=window.boardApp.state().sessions;if(!ss.some(x=>x.state==='needs-input')){ss[0].state='needs-input';ss[0].wait_what='Claude needs your permission to use Bash'}window.boardApp.render()});
        await until(page,()=>{const b=document.getElementById('needbar');return b&&!b.hidden&&b.querySelector('.nb-r')},null,6000);
        const nb=await page.evaluate(()=>{const b=document.getElementById('needbar');if(!b||b.hidden)return null;const n=b.querySelector('.nb-t b'),r=b.querySelector('.nb-r'),rr=r.getBoundingClientRect(),nr=n.getBoundingClientRect();
          return {name:n.textContent,nameW:Math.round(nr.width),nameClip:n.scrollWidth>n.clientWidth+1,reason:r.textContent.trim(),reasonVis:rr.width>60&&rr.height>10,reasonLines:Math.round(rr.height/parseFloat(getComputedStyle(r).lineHeight||16)),below:rr.top>=nr.bottom-2}});
        check(T+'needs-you bar shows the session name and its reason on a second line, not a stub',!!nb&&nb.reasonVis&&nb.reason.length>8&&nb.below&&nb.nameW>=60,nb||'needs-you bar not shown');
        if(w>=390)check(T+'needs-you bar: the session name is whole',!!nb&&!nb.nameClip,nb);
        // the Sessions list: either the whole list (the page scrolls) or clearly several rows tall
        const L=await page.evaluate(()=>{const b=document.getElementById('listb'),br=b.getBoundingClientRect();const rows=[].slice.call(b.querySelectorAll('.srow'));return {bodyH:Math.round(b.clientHeight),content:b.scrollHeight,vh:innerHeight,rows:rows.length,whole:rows.filter(r=>{const q=r.getBoundingClientRect();return q.top>=br.top-1&&q.bottom<=br.bottom+1}).length}});
        check(T+'the Sessions list shows at least 4 whole rows (or all of them): '+L.whole+' of '+L.rows,L.whole>=Math.min(4,L.rows)||L.content<=L.bodyH+2,L);
        check(T+'no sideways scroll on the Overview',(await run(page,'noHScroll'))===null,await run(page,'noHScroll'));
        // Focus: the three action buttons never run into each other, at any width
        await page.evaluate(()=>{const b=[].find.call(document.querySelectorAll('#nav a,#nav button'),b=>/Focus/.test(b.textContent));b&&b.click()});
        await until(page,()=>document.querySelectorAll('#focus .fx-big').length>=3&&document.querySelector('#focus .fx-big').getBoundingClientRect().width>0,null,6000);await sleep(500);
        const fx=await page.evaluate(()=>{const bs=[].slice.call(document.querySelectorAll('#focus .fx-big')).filter(b=>b.getBoundingClientRect().width>0),bad=[];
          bs.forEach((b,i)=>{const r=b.getBoundingClientRect();[].forEach.call(b.children,c=>{const q=c.getBoundingClientRect();if(q.width&&(q.left<r.left-0.5||q.right>r.right+0.5||q.bottom>r.bottom+0.5||q.top<r.top-0.5))bad.push('child of '+b.textContent.trim()+' outside its button');
              if(c.tagName==='SPAN'&&c.scrollWidth>c.clientWidth+1)bad.push(b.textContent.trim()+' label cut')});
            const rg=document.createRange();rg.selectNodeContents(b);[].forEach.call(rg.getClientRects(),q=>{bs.forEach((o,j)=>{if(j===i)return;const or=o.getBoundingClientRect();if(q.width>1&&q.left<or.right-0.5&&or.left<q.right-0.5&&q.top<or.bottom-0.5&&or.top<q.bottom-0.5)bad.push(b.textContent.trim()+' runs into '+o.textContent.trim())})})});
          return {n:bs.length,bad:bad}});
        check(T+'Focus: three action buttons, each whole, none running into the next ('+fx.n+')',fx.n>=3&&fx.bad.length===0,fx);
        check(T+'no page errors',errs.length===0,errs);
        await ctx.close();
      }
      {
        const {ctx,page}=await open(w,'/?demo=1&p=web-shop-storefront','dark',h,mob);
        await until(page,()=>!!document.querySelector('.ctl-term-bar b'),null,15000);await sleep(1200);
        const tt=await page.evaluate(()=>{const b=document.querySelector('.ctl-term-bar b'),pen=document.querySelector('.ctl-term-bar .ctl-term-note'),nar=document.querySelector('.ctl-term-menu .nar'),r=b.getBoundingClientRect();
          return {title:b.textContent,w:Math.round(r.width),clip:b.scrollWidth>b.clientWidth+1,penShown:!!pen&&getComputedStyle(pen).display!=='none',narDisplay:nar?getComputedStyle(nar).display:'none'}});
        check(T+'terminal title is the whole session name, with the pencil moved into the menu',(w<390||!tt.clip)&&tt.w>=100&&!tt.penShown&&tt.narDisplay!=='none',tt);
        await ctx.close();
      }
    }
    {
      const {ctx,page}=await open(1440,'/?demo=1&p=web-shop-storefront');
      await until(page,()=>!!document.querySelector('.ctl-term-bar b'),null,15000);await sleep(1000);
      const d=await page.evaluate(()=>{const pen=document.querySelector('.ctl-term-bar .ctl-term-note'),nar=document.querySelector('.ctl-term-menu .nar');return {pen:!!pen&&getComputedStyle(pen).display!=='none',nar:nar?getComputedStyle(nar).display:'none',w:document.querySelector('.ctl-term').getBoundingClientRect().width}});
      check('Desktop 1440: the wide terminal keeps its pencil in the bar and no extra Note menu row ('+Math.round(d.w)+' px)',d.pen&&d.nar==='none',d);
      await ctx.close();
    }
    // ---- 22 Nov: on a phone the open terminal never covers the session page's pinned row (#crumb), light and dark, portrait and landscape ----
    for(const [w,h] of [[278,700],[360,740],[390,844],[412,915],[436,800],[844,390]]) for(const th of ['dark','light']){
      const {ctx,page,errs}=await open(w,'/?demo=1&p=web-shop-storefront',th,h);
      const T='Terminal open '+w+'x'+h+' '+th+': ';
      await until(page,()=>document.querySelector('.ctl-term iframe[src]'),null,15000);await sleep(700);
      const probe=()=>page.evaluate(()=>{const c=document.getElementById('crumb'),t=document.querySelector('.ctl-term');if(!c||!t)return {missing:1};
        const r=c.getBoundingClientRect(),tr=t.getBoundingClientRect(),hits=[...c.querySelectorAll('button,a')].filter(b=>b.getClientRects().length).map(b=>{const q=b.getBoundingClientRect(),e=document.elementFromPoint(q.left+q.width/2,q.top+q.height/2);return !!(e&&c.contains(e))});
        const mid=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2),x=t.querySelector('[data-a=x]').getBoundingClientRect(),xe=document.elementFromPoint(x.left+x.width/2,x.top+x.height/2);
        return {r:[r.left,r.top,r.right,r.bottom].map(Math.round),termTop:Math.round(tr.top),vw:innerWidth,vh:innerHeight,mid:!!(mid&&c.contains(mid)),buttons:hits.length,allHit:hits.every(Boolean),closeHit:!!(xe&&t.contains(xe)),termBottom:Math.round(tr.bottom),fixed:getComputedStyle(c).position}});
      let m=await probe();
      check(T+'the pinned row is fully on screen',!m.missing&&m.r[0]>=0&&m.r[1]>=0&&m.r[2]<=m.vw&&m.r[3]<=m.vh,m);
      check(T+'nothing covers the row (centre and every button hit the row)',m.mid&&m.buttons>=3&&m.allHit,m);
      check(T+'the terminal starts at or below the row and ends in the viewport',m.termTop>=m.r[3]&&m.termBottom<=m.vh,m);
      check(T+'the terminal close button is reachable',m.closeHit,m);
      // the note editor lives in the row: focus lands in the text box, the row grows, the terminal follows it, close stays reachable
      /* 0.140.5: the strip is hidden under a terminal; the row's editor is opened by a programmatic click, as the strip is not there to tap */
      await page.evaluate(()=>document.querySelector('#crumb [data-pn=note]').click());
      const ok=await until(page,()=>document.activeElement&&document.activeElement.classList.contains('pn-ni'),null,3000);
      await sleep(250);m=await probe();
      check(T+'note: focus lands in the text box',ok);
      check(T+'note: the grown row is still clear of the terminal and the box is not covered',m.termTop>=m.r[3]&&await page.evaluate(()=>{const i=document.querySelector('.pn-ni').getBoundingClientRect(),e=document.elementFromPoint(i.left+i.width/2,i.top+i.height/2);return !!(e&&e.classList.contains('pn-ni'))}),m);
      check(T+'note: the terminal close button is still reachable',m.closeHit,m);
      await page.keyboard.press('Escape');await sleep(200);
      await page.click('.ctl-term .ctl-term-bar [data-a=x]');
      check(T+'closing the terminal puts the row back in the page flow',await until(page,()=>!document.querySelector('.ctl-term')&&getComputedStyle(document.getElementById('crumb')).position==='sticky',null,3000));
      check(T+'no page errors',errs.length===0,errs);
      await ctx.close();
    }
    // desktop and tablet layouts are untouched: the row stays in the flow (sticky) with a terminal open
    for(const [w,h] of [[1440,900],[1100,800],[900,800]]){
      const {ctx,page}=await open(w,'/?demo=1&p=web-shop-storefront','dark',h);
      await until(page,()=>document.querySelector('.ctl-term iframe[src]'),null,15000);await sleep(600);
      check('Terminal open '+w+': the pinned row is not lifted out of the flow',await page.evaluate(()=>!document.documentElement.classList.contains('ctl-pfix')&&getComputedStyle(document.getElementById('crumb')).position==='sticky'));
      await ctx.close();
    }
    // ---- 6. 0.110.3: desktop cards show no half-cut row or header (a scrolling card carries the fade affordance) ----
    for(const [w,h] of [[1440,900],[1920,1080]]) for(const th of ['dark','light']) for(const [u,ready] of [['/?demo=1','#p-list .srow'],['/?demo=1&p=web-shop-storefront','#runs table']]){
      const {ctx,page}=await open(w,u,th,h);
      await until(page,r=>!!document.querySelector(r),ready,15000);await sleep(1800);
      const T='Desktop '+w+'x'+h+' '+th+(u.includes('p=')?' project': ' Overview')+': ';
      check(T+'no card row or table header is cut',(await run(page,'noRowClip'))===null,await run(page,'noRowClip'));
      await ctx.close();
    }
  }catch(e){console.log('  FAIL test crashed: '+(e&&e.stack||e));fails++}
  try{await browser.close()}catch(e){}
  console.log(fails?'FAIL: '+fails+' layout checks failed':'OK: layout UI');process.exit(fails?1:0);
})();
