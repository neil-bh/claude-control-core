#!/usr/bin/env node
// Render a THROWAWAY board and screenshot it. Never touches the live board: the OS picks a free port, and the only
// process ever killed is the child this script started (1 Dec: a by-port cleanup took the live board down).
//   node tools/shot-board.js OUT.png [--query '?demo=1'] [--w 1440] [--h 900] [--phone] [--dark] [--eval 'js'] [--full]
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
const {chromium}=require(path.join(RB,'node_modules/playwright-core'));const {findChromium}=require(path.join(RB,'lib/_chromium'));
const a=process.argv.slice(2),out=a[0];
const opt=(n,d)=>{const i=a.indexOf('--'+n);return i<0?d:a[i+1]},has=n=>a.includes('--'+n);
if(!out||out.startsWith('--')){console.error('usage: shot-board.js OUT.png [--query Q] [--w N] [--h N] [--phone] [--dark] [--eval JS] [--full]');process.exit(2)}
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','shot-board-'));fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const srv=cp.spawn(path.join(__dirname,'../server/bin/board'),['--serve','127.0.0.1:'+port],{env:Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',CLAUDE_ACTIVITY_DIR:path.join(home,'act'),BOARD_CONTROL_AUDIT:path.join(home,'audit.log')}),stdio:'ignore'});
  const stop=()=>{try{srv.kill('SIGKILL')}catch(e){}};process.on('exit',stop);for(const s of ['SIGINT','SIGTERM'])process.on(s,()=>process.exit(1));
  const base='http://127.0.0.1:'+port;for(let i=0;i<60;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  const phone=has('phone'),w=+opt('w',phone?390:1440),h=+opt('h',phone?844:900);
  const browser=await chromium.launch({executablePath:findChromium(),args:['--no-sandbox']});
  try{
    const ctx=await browser.newContext({viewport:{width:w,height:h},isMobile:phone,hasTouch:phone,deviceScaleFactor:phone?2:1,colorScheme:has('dark')?'dark':'light',extraHTTPHeaders:{'Tailscale-User-Login':'owner@test'}});
    const page=await ctx.newPage();page.on('pageerror',e=>console.log('page error: '+e.message));
    await page.goto(base+'/'+opt('query','?demo=1'));await sleep(2500);
    const js=opt('eval','');if(js){console.log(JSON.stringify(await page.evaluate(js)));await sleep(900)}
    await page.screenshot({path:out,fullPage:has('full')});console.log('shot -> '+out);
  }finally{await browser.close();stop()}
})().catch(e=>{console.error(e.message);process.exit(1)});
