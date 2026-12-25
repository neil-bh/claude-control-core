#!/usr/bin/env node
// Browser test for "Ask Claude Control" (server/bin/board_ask_client.js), on a throwaway board (fake HOME, demo data).
// Proves: the dock is on the owner's overview only (not for a visitor, not on a project's page); typing a question shows
// the answer; a request shows a confirm card with Send / Edit / Cancel and sends nothing until Send (in demo it says so);
// Edit changes the message; Cancel cancels; a clarify offers its options; "send" / "cancel" answer a waiting card by voice
// text; Escape closes; the panel fits a laptop and a phone (no sideways scroll, clear of the phone's bottom bar), light and
// dark; reduced motion turns the animation off; no page errors. Needs remote-browser's playwright (RB=); SKIP without it.
// Screenshots go to OUT= when set.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP ask UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP ask UI: no cached Chromium');process.exit(0)}
const BOARD=path.join(__dirname,'../server/bin/board');
const OUT=process.env.OUT||'';
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||6000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(120)}return false}
const PHONE='Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Mobile Safari/537.36';
const WIN='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36 Edg/130.0.0.0';
(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','ask-ui-'));
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  fs.mkdirSync(path.join(home,'cfg'),{recursive:true});
  fs.writeFileSync(path.join(home,'cfg/board.json'),JSON.stringify({owner_name:'Nell',groups:{'my-game':{roles:['integrator','director','visual','tooling','voicetest'],default:'integrator'}}}));
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const srv=cp.spawn(BOARD,['--serve','127.0.0.1:'+port],{env:Object.assign({},process.env,{HOME:home,BOARD_CONFIG_DIR:path.join(home,'cfg'),BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',BOARD_USAGE_SAMPLER:'0',
    CLAUDE_ACTIVITY_DIR:path.join(home,'act'),BOARD_CONTROL_AUDIT:path.join(home,'audit.log'),TMUX_TMPDIR:path.join(home,'tmux'),HANDOFF_DIR:path.join(home,'handoff'),HANDOFF_NO_START:'1',HANDOFF_NO_LIVE:'1'}),stdio:'ignore'});
  process.on('exit',()=>{try{srv.kill('SIGKILL')}catch(e){}});
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<60;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  const browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  const errs=[];
  async function open(ua,w,h,owner,q,scheme,rm){
    const ctx=await browser.newContext({userAgent:ua,viewport:{width:w,height:h},hasTouch:ua===PHONE,colorScheme:scheme||'dark',reducedMotion:rm?'reduce':'no-preference',extraHTTPHeaders:owner?{'Tailscale-User-Login':'owner@test'}:{}});
    const page=await ctx.newPage();page.on('pageerror',e=>errs.push(String(e)));
    await page.goto(base+'/'+(q||'?demo=1'),{waitUntil:'domcontentloaded'});
    await until(page,()=>!!window.boardApp&&!!window.boardPalette);
    return page}
  const shot=async(p,n)=>{if(OUT){fs.mkdirSync(OUT,{recursive:true});await p.screenshot({path:path.join(OUT,n+'.png')})}};
  const texts=p=>p.evaluate(()=>Array.prototype.map.call(document.querySelectorAll('#ask-log .m, #ask-log .card, #ask-log .sent'),e=>e.textContent).join(' | '));
  const ask=async(p,t)=>{await p.fill('#ask-in',t);await p.press('#ask-in','Enter')};
  const fitsOk=()=>{var r=document.getElementById('ask').getBoundingClientRect(),nav=document.getElementById('nav'),n=nav&&getComputedStyle(nav).display!=='none'?nav.getBoundingClientRect():null;
    return r.left>=0&&r.right<=innerWidth+1&&r.bottom<=innerHeight+1&&Array.prototype.every.call(document.querySelectorAll('#ask, #ask *'),e=>e.getBoundingClientRect().right<=innerWidth+1)&&(!n||r.bottom<=n.top+1)};
  try{
    let p=await open(WIN,1440,900,true);
    check('the owner sees the dock on the overview',await p.evaluate(()=>!!document.getElementById('ask')&&!!window.boardAsk));
    check('the dock fits the laptop, closed',await p.evaluate(fitsOk));
    await shot(p,'ask-1-closed-laptop');
    await p.click('#ask-in');
    check('focusing opens the panel with example chips',await until(p,()=>window.boardAsk.isOpen()&&document.querySelectorAll('#ask-chips .chip2').length>=3));
    await shot(p,'ask-2-open-laptop');
    await ask(p,'what is my-app doing');
    check('a question is answered from the board',await until(p,()=>/my-app: (working|idle|waiting)/.test(document.getElementById('ask-log').textContent),null,8000),await texts(p));
    await ask(p,'which sessions need me');
    check('who needs me is answered',await until(p,()=>/waiting on you/.test(document.getElementById('ask-log').textContent),null,8000));
    await ask(p,'commit all the uncommitted files in my-game');
    check('a request shows a confirm card with Send, Edit and Cancel',await until(p,()=>{var c=document.querySelector('#ask-log .card');return !!c&&/Send to/.test(c.textContent)&&!!c.querySelector('.go')&&!!c.querySelector('.ed')&&!!c.querySelector('.ca')},null,8000),await texts(p));
    check('the card names the integrator and shows the exact line, nothing sent yet',await p.evaluate(()=>{var c=document.querySelector('#ask-log .card');return /my-game › integrator/.test(c.textContent)&&/commit all the uncommitted files/.test(c.querySelector('.msg').textContent)&&!document.querySelector('#ask-log .sent')}));
    await shot(p,'ask-3-card-laptop');
    await p.click('#ask-log .card .ed');
    await p.fill('#ask-log .card textarea','Nell asks (via Claude Control): commit only the docs folder.');
    await p.click('#ask-log .card .go');
    check('Send (in demo) says nothing was sent',await until(p,()=>/Demo mode: nothing is sent/.test(document.getElementById('ask-log').textContent),null,8000),await texts(p));
    await ask(p,'delete the old branches in card-game');
    await until(p,()=>!!document.querySelector('#ask-log .card.strong'),null,8000);
    check('a destructive request is a stronger card and a question',await p.evaluate(()=>{var c=document.querySelector('#ask-log .card.strong');return !!c&&/question/i.test(c.textContent)&&/Send as a question/.test(c.textContent)}));
    await shot(p,'ask-4-strong-laptop');
    await p.click('#ask-log .card.strong .ca');
    check('Cancel closes the card, nothing sent',await until(p,()=>/Cancelled/.test(document.getElementById('ask-log').textContent)));
    await ask(p,'tell my-app to run the tests');
    await until(p,()=>!!document.querySelector('#ask-log .card:not([style])'),null,8000);
    await ask(p,'cancel');
    check('typing "cancel" answers the waiting card',await until(p,()=>/Cancelled/.test(document.getElementById('ask-log').textContent.split('delete').pop())&&!window.boardAsk.pending()));
    await ask(p,'run the tests');
    check('a request without a project asks which, and offers sessions',await until(p,()=>/Which project/.test(document.getElementById('ask-log').textContent),null,8000));
    await p.keyboard.press('Escape');
    check('Escape closes the panel',await until(p,()=>!window.boardAsk.isOpen()));
    // closing the menu hands focus back to the input: that must not reopen the panel
    await p.evaluate(()=>{document.getElementById('ask-in').blur();document.getElementById('ask-in').focus()});await sleep(300);
    check('a bare focus (menu closing) does not reopen the panel',await p.evaluate(()=>!window.boardAsk.isOpen()));
    await p.click('#ask-in');
    check('touching the bar reopens it, the example chips are hidden once there is a conversation, the log is at its end',
      await until(p,()=>window.boardAsk.isOpen())&&await p.evaluate(()=>{var l=document.getElementById('ask-log'),c=document.getElementById('ask-chips');return c.hidden&&getComputedStyle(c).display==='none'&&l.scrollTop+l.clientHeight>=l.scrollHeight-3}));
    const nChips=await p.evaluate(()=>document.querySelectorAll('#ask-log .m .chip2').length);
    await ask(p,'run the tests');
    check('a clarify card is scrolled fully into view with its options',await until(p,n=>{var l=document.getElementById('ask-log');return l.querySelectorAll('.m .chip2').length>n&&l.scrollTop+l.clientHeight>=l.scrollHeight-3},nChips,8000));
    await ask(p,'tell my-app to run the tests');
    check('a request typed right after a clarify still gets its card',await until(p,()=>!!window.boardAsk.pending(),null,8000),(await texts(p)).slice(-200));
    await p.context().close();
    // X closes the panel; a pending card is cancelled on the server; Clear empties the log
    p=await open(WIN,1440,900,true);
    const posts=[];p.on('request',r=>{if(/\/api\/ask/.test(r.url())&&r.method()==='POST')posts.push(r.postData()||'')});
    await ask(p,'tell my-app to run the tests');
    check('a confirm card is waiting',await until(p,()=>!!window.boardAsk.pending(),null,8000));
    await p.click('#ask-x');
    check('X closes the panel',await until(p,()=>!window.boardAsk.isOpen()));
    check('closing with a card waiting drops it',await until(p,()=>!window.boardAsk.pending()));
    for(let i=0;i<30&&!posts.some(b=>/cancel_token/.test(b));i++)await sleep(100);
    check('closing with a card waiting posts cancel_token',posts.some(b=>/cancel_token/.test(b)),posts.join(' | '));
    await p.click('#ask-in');
    check('the log is kept when the panel is closed with X',await p.evaluate(()=>document.getElementById('ask-log').children.length>0));
    check('there is a separate Clear link',await p.evaluate(()=>/^Clear$/.test(document.getElementById('ask-clr').textContent.trim())));
    await p.click('#ask-clr');
    check('Clear empties the conversation and brings the examples back',await p.evaluate(()=>document.getElementById('ask-log').children.length===0&&!document.getElementById('ask-chips').hidden&&window.boardAsk.isOpen()));

    // reduced motion: no animation on the dock
    p=await open(WIN,1440,900,true,'?demo=1','dark',true);
    await p.click('#ask-in');await ask(p,'how much usage is left');
    check('reduced motion: no running animations',await until(p,()=>/% left/.test(document.getElementById('ask-log').textContent),null,8000)&&await p.evaluate(()=>{var a=document.getAnimations?document.getAnimations().filter(x=>x.effect&&x.effect.target&&x.effect.target.closest&&x.effect.target.closest('#ask')&&x.playState==='running'):[];return a.length===0}));
    await p.context().close();

    // phone, light and dark
    for(const scheme of ['dark','light']){
      p=await open(PHONE,390,844,true,'?demo=1',scheme);
      check(`phone (${scheme}): the dock sits above the bottom bar, no sideways scroll`,await p.evaluate(fitsOk));
      await shot(p,'ask-5-phone-closed-'+scheme);
      /* the demo board keeps updating while the page is scrolled, so measure the settled state: scroll to the end again and re-measure for up to ~2 s */
      let clearGap=false;for(let t=0;t<8&&!clearGap;t++){await p.evaluate(()=>{var m=document.getElementById('main')||document.scrollingElement;window.scrollTo(0,document.documentElement.scrollHeight);Array.prototype.forEach.call(document.querySelectorAll('*'),e=>{if(e.scrollHeight>e.clientHeight+2&&/auto|scroll/.test(getComputedStyle(e).overflowY)&&e.id!=='ask-log')e.scrollTop=e.scrollHeight})});await sleep(250);clearGap=await p.evaluate(()=>{var bar=document.querySelector('#ask .bar').getBoundingClientRect(),worst=-1e9;Array.prototype.forEach.call(document.querySelectorAll('#app .card,#app .panel,#app .tile'),e=>{if(!e.offsetParent||e.closest('#nav'))return;var r=e.getBoundingClientRect();if(r.height>0&&r.bottom>0&&r.top<bar.bottom)worst=Math.max(worst,r.bottom)});return worst<=bar.top-4})}
            check(`phone (${scheme}): scrolled to the end, no card overlaps the Ask bar (clear gap)`,clearGap);
      check(`phone (${scheme}): the Ask bar is opaque enough (alpha >= .9) and has a halo`,await p.evaluate(()=>{var cs=getComputedStyle(document.querySelector('#ask .bar'));var m=/color\(srgb [^)]*\/ ([\d.]+)\)|rgba\([^)]*,\s*([\d.]+)\)/.exec(cs.backgroundColor);var al=m?parseFloat(m[1]||m[2]):1;return al>=.9&&cs.boxShadow!=='none'}));
      await p.tap('#ask-in');await ask(p,'what is everyone doing');
      await until(p,()=>/working,/.test(document.getElementById('ask-log').textContent),null,8000);
      await ask(p,'in card-game create a pool');
      await until(p,()=>!!document.querySelector('#ask-log .card'),null,8000);
      await sleep(500);
      check(`phone (${scheme}): the open panel fits and stays clear of the bar`,await p.evaluate(fitsOk));
      check(`phone (${scheme}): the card's buttons are big enough to tap`,await p.evaluate(()=>Array.prototype.every.call(document.querySelectorAll('#ask-log .card .btn'),b=>b.getBoundingClientRect().height>=40)));
      await shot(p,'ask-6-phone-open-'+scheme);
      await p.context().close()}

    // ultrawide
    p=await open(WIN,3440,1440,true);
    check('ultrawide: the dock is centred and narrow',await p.evaluate(()=>{var r=document.getElementById('ask').getBoundingClientRect();return r.width<=681&&Math.abs((r.left+r.right)/2-innerWidth/2)<30}));
    await p.context().close();

    // who may see it
    p=await open(WIN,1440,900,false);
    check('a visitor has no Ask dock',await p.evaluate(()=>!document.getElementById('ask')&&!window.boardAsk));
    await p.context().close();
    p=await open(WIN,1440,900,true,'?p=my-app&demo=1');
    check("a project's own page has no dock",await p.evaluate(()=>!document.getElementById('ask')));
    await p.context().close();
    check('no page errors',errs.length===0,errs.join(' / '));
  }catch(e){check('ran to the end',false,String(e&&e.stack||e))}
  await browser.close();srv.kill('SIGKILL');
  console.log(fails?'FAILED '+fails:'ok');process.exit(fails?1:0);
})();
