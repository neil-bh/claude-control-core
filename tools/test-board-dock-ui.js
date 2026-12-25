#!/usr/bin/env node
/* The bottom dock (board_ask_client.js dockFit): the clock and the N-at-work pill settle in one place and stay there. Regression: in Deck Signal
   at 1366 px they hopped between the header and the dock for as long as the window was open (0.137.3). Throwaway owner board, no real state. */
const path=require('path'),os=require('os'),cp=require('child_process'),fs=require('fs');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP dock UI: no playwright at '+RB);process.exit(0)}
let fails=0;const check=(n,ok,x)=>{console.log((ok?'  PASS ':'  FAIL ')+n+(ok?'':'  '+(x||'')));if(!ok)fails++};
(async()=>{const home=fs.mkdtempSync(path.join(process.env.TMPDIR||os.tmpdir(),'dock-ui-'));fs.mkdirSync(home+'/act');
 const port=await new Promise(r=>{const s=require('net').createServer().listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
 const srv=cp.spawn(path.join(__dirname,'..','server','bin','board'),['--serve','127.0.0.1:'+port],{env:Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',CLAUDE_ACTIVITY_DIR:home+'/act',BOARD_CONTROL_AUDIT:home+'/audit.log'}),stdio:'ignore'});
 process.on('exit',()=>{try{srv.kill('SIGKILL')}catch(e){}});
 for(let i=0;i<60;i++){try{await fetch('http://127.0.0.1:'+port+'/api/control/whoami');break}catch(e){await new Promise(r=>setTimeout(r,200))}}
 const b=await require('./lib/pw-shared').launch(chromium,findChromium);
 try{for(const [st,w] of [['deck',1366],['default',1366],['deck',1440],['orbit',1280]]){
  const ctx=await b.newContext({viewport:{width:w,height:900},extraHTTPHeaders:{'Tailscale-User-Login':'owner@test'}});const p=await ctx.newPage();
  await p.goto('http://127.0.0.1:'+port+'/?demo=1&style='+st);await p.waitForTimeout(2500);
  await p.evaluate(()=>{window.__s=[];setInterval(()=>{var c=document.getElementById('clock'),m=document.getElementById('mxwork');window.__s.push((c&&c.parentNode.id||'?')+'/'+(m?(m.parentNode.id||m.parentNode.tagName):'-'))},100)});
  await p.waitForTimeout(5000);const s=await p.evaluate(()=>window.__s);let flips=0;for(let i=1;i<s.length;i++)if(s[i]!==s[i-1])flips++;
  check(st+' '+w+'px: the clock and at-work pill do not hop between the header and the dock',flips===0,'flips='+flips+' '+[...new Set(s)].join(' '));
  check(st+' '+w+'px: the left dock ends before the Ask bar starts, the right dock after it ends (never over the bar)',await p.evaluate(()=>{var b=document.querySelector('#ask .bar').getBoundingClientRect(),l=document.getElementById('dockl'),r=document.getElementById('dockr'),ok=true;if(l.classList.contains('on'))ok=ok&&l.getBoundingClientRect().right<=b.left-8;if(r.classList.contains('on'))ok=ok&&r.getBoundingClientRect().left>=b.right+8;return ok}));
  check(st+' '+w+'px: no sideways scroll',await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  await ctx.close()}}catch(e){check('the test ran to the end',false,String(e&&e.stack||e))}
 await b.close();srv.kill();try{fs.rmSync(home,{recursive:true,force:true})}catch(e){}
 console.log('ok: dock UI ('+fails+' failing)');process.exit(fails?1:0)})();
