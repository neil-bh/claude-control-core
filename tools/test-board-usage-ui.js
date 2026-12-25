#!/usr/bin/env node
// Browser test for usage in depth (server/bin/board_usage.py + board_usage_page.js, 0.37.0), on a throwaway board
// (fake HOME, demo data, BOARD_NO_PUSH, no sampler). Proves: the owner's page carries the 5-hour reading in its
// title, its icon and the app badge (and the badge follows the chosen mode); the rings, the palette and /#usage open
// the detail sheet, which shows the window, burn rate, projection, chart, token shares, context and this computer's
// options, fits a laptop and a phone with no sideways scroll, in light and dark; the tray installer line appears on
// Windows only; a visitor gets none of it and the endpoint refuses them; no page errors.
// Needs remote-browser's playwright (RB=); prints SKIP and exits 0 without it. Screenshots go to OUT= when set.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP usage UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP usage UI: no cached Chromium');process.exit(0)}
const BOARD=path.join(__dirname,'../server/bin/board');
const OUT=process.env.OUT||'';
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
// wait until an element's box is identical for 4 consecutive frames (an open animation has finished), instead of a fixed sleep that load makes too short
async function settled(page,sel,ms){return page.evaluate(([sel,ms])=>new Promise(res=>{var last='',n=0,end=performance.now()+ms;function f(){var e=document.querySelector(sel),s=e?JSON.stringify(e.getBoundingClientRect()):'';if(s&&s===last){if(++n>=4)return res(true)}else{n=0;last=s}if(performance.now()>end)return res(false);requestAnimationFrame(f)}f()}),[sel,ms||8000])}
async function until(page,fn,arg,ms){const end=Date.now()+(ms||6000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(120)}return false}
const PHONE='Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Mobile Safari/537.36';
const WIN='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36 Edg/130.0.0.0';
// the app badge does not exist in headless Chromium: a stand-in records what the page asks for
const BADGE='window.__badge=[];navigator.setAppBadge=function(n){window.__badge.push(n);return Promise.resolve()};navigator.clearAppBadge=function(){window.__badge.push("clear");return Promise.resolve()};';
(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','usage-ui-'));
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const srv=cp.spawn(BOARD,['--serve','127.0.0.1:'+port],{env:Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',BOARD_USAGE_SAMPLER:'0',
    CLAUDE_ACTIVITY_DIR:path.join(home,'act'),BOARD_CONTROL_AUDIT:path.join(home,'audit.log'),TMUX_TMPDIR:path.join(home,'tmux')}),stdio:'ignore'});
  process.on('exit',()=>{for(const c of [srv])try{if(c)c.kill('SIGKILL')}catch(e){}});  // every exit path stops what this test started (a board left per selftest run, 18 Nov)
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<60;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  const browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  const errs=[];
  async function open(ua,w,h,owner,hash,scheme){
    const ctx=await browser.newContext({userAgent:ua,viewport:{width:w,height:h},hasTouch:ua===PHONE,colorScheme:scheme||'dark',extraHTTPHeaders:owner?{'Tailscale-User-Login':'owner@test'}:{}});
    await ctx.addInitScript(BADGE);
    const page=await ctx.newPage();page.on('pageerror',e=>errs.push(String(e)));
    await page.goto(base+'/?demo=1'+(hash||''),{waitUntil:'domcontentloaded'});
    await until(page,()=>!!window.boardApp&&!!window.boardPalette);
    return page}
  const loaded=()=>{var d=document.getElementById('usage');return !d.hidden&&!!window.boardUsage.data()&&/Where the tokens went/.test(d.textContent)&&!!d.querySelector('#usage-chart svg')&&d.querySelectorAll('.br').length>2};
  const fits=()=>{var d=document.querySelector('#usage .dlg').getBoundingClientRect(),ub=document.querySelector('#usage .ub'),sv=document.querySelector('#usage-chart svg').getBoundingClientRect(),c=document.getElementById('usage-chart').getBoundingClientRect();
    return d.left>=0&&d.right<=innerWidth+1&&d.bottom<=innerHeight+1&&ub.scrollWidth<=ub.clientWidth+1&&sv.right<=c.right+1};
  const box=()=>"svg "+document.querySelector("#usage-chart svg").getBoundingClientRect().right+" c "+document.getElementById("usage-chart").getBoundingClientRect().right+" doc "+document.documentElement.scrollWidth+" "+JSON.stringify(document.querySelector("#usage .dlg").getBoundingClientRect())+' ub '+document.querySelector('#usage .ub').scrollWidth+'/'+document.querySelector('#usage .ub').clientWidth+' '+innerWidth+'x'+innerHeight;
  try{
    // the endpoint: owner only
    let r=await fetch(base+'/api/usage');check('/api/usage refuses a visitor (403)',r.status===403);
    r=await fetch(base+'/api/usage/install.ps1');check('the retired installer refuses a visitor (403)',r.status===403);
    r=await fetch(base+'/api/usage?demo=1',{headers:{'Tailscale-User-Login':'owner@test'}});const j=await r.json();
    check('the owner gets the light shape: both windows, sessions, tray version, no history',r.status===200&&j.fh&&j.fh.pct===59&&j.sd&&j.sd.pct===43&&j.sessions&&j.tray&&j.tray.version&&!('hist' in j.fh)&&!j.tokens,JSON.stringify(j).slice(0,300));

    // laptop (Windows, the installed app's shape)
    let p=await open(WIN,1366,820,true);
    check('title carries the 5-hour and weekly readings (and who is waiting)',await until(p,()=>/^(\(\d+\) )?5h 59% · wk 43% — /.test(document.title)),await p.evaluate(()=>document.title));
    check('the page icon is drawn from the reading',await p.evaluate(()=>{var l=document.getElementById('usage-fav');return !!l&&/^data:image\/png/.test(l.href)&&document.querySelectorAll('link[rel~="icon"]').length===1}));
    check('the app badge shows the 5-hour %',await until(p,()=>window.__badge[window.__badge.length-1]===59),await p.evaluate(()=>JSON.stringify(window.__badge)));
    await p.evaluate(()=>window.boardUsage.setMode('sd'));
    check('badge mode weekly shows 43',await p.evaluate(()=>window.__badge[window.__badge.length-1]===43&&localStorage.getItem('board-usage-badge')==='sd'));
    await p.evaluate(()=>window.boardUsage.setMode('needs'));
    check('badge mode "waiting on you" shows that count',await p.waitForFunction(()=>(function(){var b=window.__badge[window.__badge.length-1],n=window.boardApp.state().kpi.needs||0;return n?b===n:b==='clear'})(),null,{timeout:5000}).then(()=>true,()=>false));  // no one waiting clears the badge; demo state moves on, so wait for it to catch up
    await p.evaluate(()=>window.boardUsage.setMode('off'));
    check('badge mode off clears it',await p.evaluate(()=>window.__badge[window.__badge.length-1]==='clear'));
    await p.evaluate(()=>window.boardUsage.setMode('fh'));
    check('the 5-hour ring is a button',await p.evaluate(()=>{var t=document.getElementById('k-fh');return t.getAttribute('role')==='button'&&t.tabIndex===0}));
    await p.click('#k-fh');
    check('clicking the 5-hour ring opens the sheet with the details',await until(p,loaded,null,10000));
    check('the 5-hour window: used, reset, window, burn rate, projection, pace',await p.evaluate(()=>{var t=document.getElementById('usage').textContent;
      return /59% of the 5-hour limit used/.test(t)&&/Resets \d\d:\d\d · in/.test(t)&&/Window \d\d:\d\d to \d\d:\d\d/.test(t)&&/Burn rate[\d.]+%\/h/.test(t)&&/At this rate(Limit at|≈ \d+% at reset)/.test(t)&&/Pace(Ahead of pace|On pace|Under pace)/.test(t)}),await p.evaluate(()=>document.getElementById('usage').textContent.slice(0,600)));
    check('the chart draws the readings, the projection and token bars',await p.evaluate(()=>{var s=document.querySelector('#usage-chart svg');return s.querySelectorAll('path').length>=2&&s.querySelectorAll('line[stroke-dasharray="5 4"]').length===1&&s.querySelectorAll('rect').length>10&&s.querySelectorAll('text').length>8}));
    check('tokens by project and by model, with shares',await p.evaluate(()=>{var t=document.getElementById('usage').textContent;return /By project/.test(t)&&/By model/.test(t)&&/Opus 5\.5/.test(t)&&document.querySelectorAll('#usage a.br').length>=3}));
    // 0.106.0: Usage names a session the way the Sessions list does (one helper), before and after a rename
    check('Usage "By project" and "Context now" use the same names as the Sessions list, never a raw group id',await p.evaluate(()=>{var A=window.boardApp,bad=[],pr=[].slice.call(document.querySelectorAll('#usage a.br')).map(function(a){return a.querySelector('.n').textContent});
      var T=document.getElementById('usage').textContent;if(/my-game--/.test(T.replace(/title=/g,'')))bad.push('raw id shown');
      A.state().sessions.forEach(function(s){var n=A.nm(s);document.querySelectorAll('#usage a.br').forEach(function(a){if(a.getAttribute('href')===A.link({p:[s.project]})&&a.querySelector('.n').textContent!==n)bad.push(s.project+':'+a.querySelector('.n').textContent+'!='+n)});
        document.querySelectorAll('#usage a.cx').forEach(function(a){if(a.getAttribute('href')===A.link({p:[s.project]})&&a.querySelector('.n').textContent.indexOf(n)!==0)bad.push('ctx '+s.project)})});
      return !bad.length&&pr.length>=3&&pr.some(function(x){return x.indexOf(' \u203a ')>0})}),await p.evaluate(()=>[].slice.call(document.querySelectorAll('#usage a.br .n')).map(function(e){return e.textContent}).join('|')));
    check('a rename shows in Usage at once (the open sheet redraws on board:names)',await p.evaluate(async()=>{var A=window.boardApp,s=A.state().sessions.filter(function(x){return /^my-game--/.test(x.project)})[0];if(!s)return false;
      s.display='Zed Team';s.renamed=true;s.label=s.label.slice(0,2)+'Zed Team';document.dispatchEvent(new CustomEvent('board:names',{detail:{session:s.tmux}}));await new Promise(function(r){setTimeout(r,200)});
      var hit=[].slice.call(document.querySelectorAll('#usage a.br .n')).concat([].slice.call(document.querySelectorAll('#usage a.cx .n'))).some(function(e){return e.textContent.indexOf('Zed Team')===0});
      s.renamed=false;s.display=s.tmux;s.label=s.label.slice(0,2)+s.tmux;return hit}));
    check('context per session, largest first',await p.evaluate(()=>{var c=document.querySelectorAll('#usage .cx');if(c.length<3)return false;var n=window.boardUsage.data().ctx.map(function(x){return x.ctx});return n.every(function(v,i){return !i||n[i-1]>=v})}));
    check('Windows (browser): no PowerShell installer; Claude Control for Windows offered instead',await p.evaluate(()=>{var u=document.getElementById('usage');return !document.getElementById('usage-cmd')&&!/irm |\| ?iex/.test(u.innerHTML)&&/Claude Control for Windows/.test(u.textContent)&&!!document.getElementById('usage-win')}));
    check('0.54.0: the sheet is centred on the screen (top and bottom gaps within 2 px)',await until(p,()=>{var r=document.querySelector('#usage .dlg').getBoundingClientRect();return Math.abs(r.top-(innerHeight-r.bottom))<=2}),await p.evaluate(()=>{var r=document.querySelector('#usage .dlg').getBoundingClientRect();return r.top+' '+(innerHeight-r.bottom)}));
    await settled(p,'#usage .dlg'); /* as the phone block does: the dialog's opening motion skews the measured sizes */
    check('0.111.0: the header is the menu’s own title bar: 56px bar, 16px/650 title, a bare round close button at the left, a divider',await p.evaluate(()=>{var d=document.querySelector('#usage .dlg').getBoundingClientRect(),h=document.querySelector('#usage .uh').getBoundingClientRect(),h0=document.querySelector('#usage .uh'),x=document.querySelector('#usage [data-bm-x]'),xr=x.getBoundingClientRect(),xc=getComputedStyle(x),t=getComputedStyle(document.querySelector('#usage .uh h3'));
      var hc=getComputedStyle(h0),x0=x.getBoundingClientRect();return parseFloat(hc.borderBottomWidth)===1&&h0.offsetHeight>=56&&t.fontSize==='16px'&&t.fontWeight==='650'&&x.offsetWidth>=40&&x.offsetWidth===x.offsetHeight&&xc.borderRadius==='50%'&&parseFloat(xc.borderTopWidth)===0&&x.getBoundingClientRect().left-h0.getBoundingClientRect().left<=9}));
    // 0.102.0: design alignment and the plan label
    check('0.102.0 /api/usage carries plan (demo: Max 5x) and nothing about the account',j.plan==='Max 5x'&&!/email|orgId|orgName/i.test(JSON.stringify(j)),JSON.stringify(j.plan));
    check('0.102.0 the sheet title has a quiet plan pill "Max 5x" beside it',await p.evaluate(()=>{var e=document.querySelector('#usage .uh h3 .plan');return !!e&&e.textContent==='Max 5x'&&getComputedStyle(e).borderRadius.indexOf('px')>0&&e.getBoundingClientRect().height<26}));
    check('0.102.0 the Overview Weekly tile carries "Claude Max 5x"',await p.evaluate(()=>{var t=document.getElementById('k-sd');return t.getAttribute('data-plan')==='Claude Max 5x'&&getComputedStyle(t,'::before').content.indexOf('Claude Max 5x')>=0}));
    check('0.102.0 the tabs are the shared .seg (same radius, border and active underline as the sky switch)',await p.evaluate(()=>{var a=document.querySelector('#usage .seg'),b=document.querySelector('.seg[aria-label]:not(#usage .seg)')||document.querySelector('#p-sky .seg')||document.querySelector('.seg button[data-sky]').parentNode,ca=getComputedStyle(a),cb=getComputedStyle(b),pa=getComputedStyle(a.querySelector('[aria-pressed=true]')),pb=getComputedStyle(b.querySelector('[aria-pressed=true]'));
      return ca.borderRadius===cb.borderRadius&&ca.borderTopWidth===cb.borderTopWidth&&pa.boxShadow===pb.boxShadow&&pa.fontSize===pb.fontSize}));
    check('0.102.0 the stat tiles and section headings use the Overview tile and panel styles (radius 14, shadow, 12px labels, 12px/650 uppercase headings with the brand bar)',await p.evaluate(()=>{var t=document.querySelector('#usage .t'),k=t.querySelector('.k'),h=document.querySelector('#usage h4'),ov=getComputedStyle(document.querySelector('.tile'));
      return getComputedStyle(t).borderRadius===ov.borderRadius&&getComputedStyle(t).boxShadow===ov.boxShadow&&getComputedStyle(k).fontSize==='12px'&&getComputedStyle(k).textTransform==='none'&&getComputedStyle(h).fontSize==='12px'&&getComputedStyle(h).fontWeight==='650'&&getComputedStyle(h).textTransform==='uppercase'&&getComputedStyle(h,'::before').backgroundColor!=='rgba(0, 0, 0, 0)'}));
    await p.evaluate(()=>window.boardUsage.setPlan({plan:null}));
    check('0.102.0 no plan detected: the sheet says so, the Overview label is gone',await p.evaluate(()=>{var e=document.getElementById('usage-plan');return !!e&&e.textContent==='No subscription detected'&&!document.getElementById('k-sd').hasAttribute('data-plan')}));
    await p.evaluate(()=>window.boardUsage.setPlan({plan:'Max 5x'}));
    check('the sheet fits a laptop with no sideways scroll',await p.evaluate(fits),await p.evaluate(box));
    if(OUT)await p.screenshot({path:path.join(OUT,'usage-desktop-dark.png')});
    await p.click('#usage [data-share="day"]');
    check('"Last 24 h" switches the shares',await until(p,()=>document.querySelector('#usage [data-share="day"]').getAttribute('aria-pressed')==='true'&&document.querySelectorAll('#usage .br').length>2));
    await p.click('#usage [data-tab="sd"]');
    check('the Weekly tab shows the weekly window, in days',await until(p,()=>{var t=document.getElementById('usage').textContent;return /43% of the weekly limit used/.test(t)&&/%\/day/.test(t)}));
    if(OUT)await p.screenshot({path:path.join(OUT,'usage-desktop-weekly-dark.png')});
    await p.keyboard.press('Escape');
    check('Escape closes it',await until(p,()=>document.getElementById('usage').hidden));
    await p.evaluate(()=>window.boardPalette.open('usage'));
    check('the palette lists Usage details',await until(p,()=>/Usage details/.test(document.getElementById('pal').textContent)));
    await p.keyboard.press('Enter');
    check('choosing it opens the sheet',await until(p,()=>!document.getElementById('usage').hidden&&document.getElementById('pal').hidden));
    await p.context().close();

    p=await open(WIN,1366,820,true,'#usage','light');
    check('/#usage (the tray’s "Usage details") opens the sheet, light theme',await until(p,loaded,null,10000)&&await p.evaluate(()=>location.hash===''));
    check('the sheet fits in the light theme too',await p.evaluate(fits),await p.evaluate(box));
    if(OUT)await p.screenshot({path:path.join(OUT,'usage-desktop-light.png')});
    await p.context().close();

    // phone
    p=await open(PHONE,412,915,true,'','dark');
    await p.evaluate(()=>window.boardUsage.open('fh'));
    check('phone: the sheet opens and loads',await until(p,loaded,null,10000));
    await settled(p,'#usage .dlg');
    check('phone, 0.111.0: the header is the menu’s own title bar: 56px bar, 16px/650 title, a bare round close button at the left, a divider',await p.evaluate(()=>{var d=document.querySelector('#usage .dlg').getBoundingClientRect(),h=document.querySelector('#usage .uh').getBoundingClientRect(),h0=document.querySelector('#usage .uh'),x=document.querySelector('#usage [data-bm-x]'),xr=x.getBoundingClientRect(),xc=getComputedStyle(x),t=getComputedStyle(document.querySelector('#usage .uh h3'));
      var hc=getComputedStyle(h0),x0=x.getBoundingClientRect();return parseFloat(hc.borderBottomWidth)===1&&h0.offsetHeight>=56&&t.fontSize==='16px'&&t.fontWeight==='650'&&x.offsetWidth>=40&&x.offsetWidth===x.offsetHeight&&xc.borderRadius==='50%'&&parseFloat(xc.borderTopWidth)===0&&x.getBoundingClientRect().left-h0.getBoundingClientRect().left<=9}));
    check('phone: it fits the screen with no sideways scroll',await p.evaluate(fits),await p.evaluate(box));
    check('phone: no tray installer, one line about Claude Control for Windows instead',await p.evaluate(()=>!document.getElementById('usage-cmd')&&/On a Windows PC, Claude Control for Windows/.test(document.getElementById('usage').textContent)));
    check('phone: the sheet is centred (top and bottom gaps within 2 px)',await settled(p,'#usage .dlg')&&await until(p,()=>{var r=document.querySelector('#usage .dlg').getBoundingClientRect();return Math.abs(r.top-(innerHeight-r.bottom))<=2}));
    if(OUT)await p.screenshot({path:path.join(OUT,'usage-phone-dark.png')});
    await p.evaluate(()=>{document.querySelector('#usage .ub').scrollTop=99999});await sleep(150);
    if(OUT)await p.screenshot({path:path.join(OUT,'usage-phone-dark-lower.png')});
    await p.context().close();
    p=await open(PHONE,412,915,true,'','light');
    await p.evaluate(()=>window.boardUsage.open('sd'));
    await until(p,loaded,null,10000);await settled(p,'#usage .dlg');  // let the sheet's open animation settle: its scale reads a fraction of a pixel wide mid-flight
    check('phone, light: the weekly sheet fits',await p.evaluate(fits),await p.evaluate(box));
    if(OUT)await p.screenshot({path:path.join(OUT,'usage-phone-light-weekly.png')});
    await p.context().close();

    // Gemini runs: the list, one result, back; what Gemini wrote stays text
    p=await open(PHONE,390,844,true,'','dark');
    await p.evaluate(()=>window.boardUsage.open());
    check('Gemini: the runs are listed, the branch waiting for review first and counted',await until(p,()=>{var r=document.querySelectorAll('#usage .gmr');return r.length===3&&/waiting for review/.test(r[0].textContent)&&/1 builder branch waiting for review/.test(document.querySelector('#usage .gmh').textContent)&&r[0].getBoundingClientRect().height>=44},null,10000));
    await p.click('#usage .gmr');
    check('Gemini: a build shows its branch, state, diffstat, flags and the command to copy; no merge or delete',await until(p,()=>{var u=document.querySelector('#usage .ub');return !!u.querySelector('.gmcmd')&&/waiting for review/.test(u.textContent)&&/4 files changed/.test(u.textContent)&&/Check before merging/.test(u.textContent)&&[].every.call(u.querySelectorAll('button'),function(b){return !/merge branch|delete/i.test(b.textContent)&&b.getBoundingClientRect().height>=44})&&u.scrollWidth<=u.clientWidth+1}));
    await p.click('#usage [data-gback]');
    check('Gemini: back returns to the sheet, focus on the row left',await until(p,()=>!document.querySelector('#usage [data-gback]')&&document.activeElement.getAttribute('data-g')==='gm-demo6'));
    await p.route('**/api/control/gemini-runs',route=>{const id=route.request().postDataJSON().id,x='<img src=x onerror="window.__pwn=1"><a href="http://e.example">go</a>';
      route.fulfill({contentType:'application/json',body:JSON.stringify(id?{ok:true,run:{id:id,kind:x,project:x,family:'Neon',end:0,secs:1,ok:false,status:x,summary:x,error:x,response:x,report:x,patch:x,findings:[{title:x,detail:x,severity:x,evidence:x}],recommendations:[x],risks:[x],open_questions:[x],branch:x,state:x,diffstat:x,review_flags:[x],review_command:x}}:{ok:true,waiting:0,runs:[]})})});
    await p.click('#usage .gmr');
    check('Gemini: hostile text is shown as text, never markup or a link',await until(p,()=>{var u=document.querySelector('#usage .ub');return /onerror/.test(u.textContent)&&!u.querySelector('img,a[href]')&&!window.__pwn}));
    await p.context().close();

    // a visitor
    p=await open(WIN,1366,820,false);
    check('a visitor: no sheet, no badge, no title prefix, rings unchanged',await p.evaluate(()=>!window.boardUsage&&!document.getElementById('usage')&&window.__badge.length===0&&!/5h \d+%/.test(document.title)&&/%/.test(document.getElementById('k-fh').textContent)));
    check('0.102.0 a visitor: no plan label anywhere',await p.evaluate(()=>!document.getElementById('k-sd').hasAttribute('data-plan')&&!document.getElementById('usage')));
    await p.context().close();
    check('no page errors',errs.length===0,errs.join(' | '));
  }catch(e){check('the test ran to the end',false,String(e&&e.stack||e))}
  finally{await browser.close();srv.kill();try{fs.rmSync(home,{recursive:true,force:true})}catch(e){}}
  process.exit(fails?1:0);
})();
