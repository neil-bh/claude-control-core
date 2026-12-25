#!/usr/bin/env node
// Browser test for the home page's close buttons (Nell, 17 Nov): an X on each IDLE robot and on each idle row
// of the session list, for the owner only, that opens End session (its idle check, then /exit). Throwaway board,
// demo data; the end routes are stubbed, so nothing is ever typed into a real session.
// Needs remote-browser's playwright (RB=); prints SKIP and exits 0 without it. Screenshots go to OUT= when set.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP close buttons: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP close buttons: no cached Chromium');process.exit(0)}
const BOARD=process.env.BOARD||path.join(__dirname,'../server/bin/board');
const OUT=process.env.OUT||'';
const shot=(page,name)=>OUT?page.screenshot({path:path.join(OUT,name)}):null;
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
// under the board's CSP page.waitForFunction cannot run (no unsafe-eval): poll with evaluate
async function until(page,fn,arg,ms){const end=Date.now()+(ms||6000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(120)}return false}
(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','board-endx-'));
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const srv=cp.spawn(BOARD,['--serve','127.0.0.1:'+port],{env:Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',CLAUDE_ACTIVITY_DIR:path.join(home,'act'),BOARD_CONTROL_AUDIT:path.join(home,'audit.log')}),stdio:'ignore'});
  process.on('exit',()=>{for(const c of [srv])try{if(c)c.kill('SIGKILL')}catch(e){}});  // every exit path stops what this test started (a board left per selftest run, 18 Nov)
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<60;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  const browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  const OWNER={'Tailscale-User-Login':'owner@test'};
  try{
    for(const [label,opts] of [['desktop',{viewport:{width:1600,height:950}}],['phone',{viewport:{width:390,height:844},isMobile:true,hasTouch:true,deviceScaleFactor:2}]]){
      for(const owner of [true,false]){
        const ctx=await browser.newContext(Object.assign({extraHTTPHeaders:owner?OWNER:{}},opts));
        await ctx.route('**/term/**',r=>r.fulfill({status:200,contentType:'text/html',body:'<html><body></body></html>'}));
        const ended=[];
        await ctx.route('**/api/control/end-check',r=>{const b=JSON.parse(r.request().postData()),S={};b.sessions.forEach(t=>{S[t]={idle:true,state:'idle',reason:'idle at its input box',dirty:0,worktrees:[],path:'',git:true}});r.fulfill({status:200,contentType:'application/json',body:JSON.stringify({ok:true,sessions:S})})});
        await ctx.route('**/api/control/end',r=>{const b=JSON.parse(r.request().postData());ended.push(b.session);r.fulfill({status:200,contentType:'application/json',body:JSON.stringify({ok:true,ended:true,session:b.session})})});
        let frozen=false;await ctx.route(/\/events(\?|$)/,r=>r.abort());await ctx.route(/\/api\/state(\?|$)/,r=>frozen?r.abort():r.continue());  /* the demo's clock moves states: hold them still once loaded */
        const page=await ctx.newPage();const errs=[];page.on('pageerror',e=>errs.push(e.message));
        await page.goto(base+'/?demo=1');await until(page,()=>!!window.boardApp);if(owner)await until(page,()=>!!(window.boardControl&&window.boardControl.end));
        await sleep(1200);frozen=true;
        await page.evaluate(()=>{const S=JSON.parse(JSON.stringify(window.boardApp.state()));S.sessions.forEach((x,i)=>{x.state=i%2?'working':'idle';x.wait_what=''});window.boardApp.take(S)});await sleep(800);
        const tag=label+(owner?' owner: ':' visitor: ');
        const info=await page.evaluate(()=>{const S=window.boardApp.state().sessions,idle=S.filter(s=>s.state==='idle'&&s.tmux).map(s=>s.id),busy=S.filter(s=>s.state!=='idle').map(s=>s.id);
          const rows=[].slice.call(document.querySelectorAll('#listb .srow'));const withX=rows.filter(r=>r.querySelector('.endx')).map(r=>r.dataset.id);
          return {idle,busy,withX,spots:window.boardApp.closeSpots()}});
        if(!owner){check(tag+'no close buttons for someone who is not the owner',info.withX.length===0&&Object.keys(info.spots).length===0,JSON.stringify(info));await ctx.close();continue}
        check(tag+'the demo has idle and busy sessions',info.idle.length>0&&info.busy.length>0,JSON.stringify(info));
        const listShown=await page.evaluate(()=>{const l=document.getElementById('listb');return !!l&&l.offsetParent!==null});
        if(listShown){
          check(tag+'every idle row in the list has a close button',info.idle.every(id=>info.withX.includes(id)),JSON.stringify(info));
          check(tag+'busy rows have none',info.busy.every(id=>!info.withX.includes(id)),JSON.stringify(info));
          const x=await page.$('#listb .srow[data-id="'+info.idle[0]+'"] .endx');const bb=x&&await x.boundingBox();
          const url0=page.url();
          if(label==='phone'){  // 21 Nov: no end button on a phone row; the long-press row menu carries End
            check(tag+'the phone row has no end button (the whole width is the row)',!bb||bb.width===0,JSON.stringify(bb));
            await page.evaluate(id=>{const r=document.querySelector('#listb .srow[data-id="'+id+'"]').getBoundingClientRect();window.boardEnd.menu(window.boardApp.state().sessions.filter(s=>s.id===id)[0],r.left+20,r.top+10)},info.idle[0]);
            await page.click('.es-menu [data-m=end]')}
          else{check(tag+'the row button is inside the screen',bb&&bb.x+bb.width<=opts.viewport.width,JSON.stringify(bb));await x.click()}
          check(tag+'the row button opens End session for that session',await until(page,()=>{const e=document.getElementById('endsheet');return e&&!e.hidden&&/^End /.test(e.querySelector('h3').textContent)}));
          check(tag+'it does not open the session page',page.url()===url0,page.url());
          await shot(page,'endx-'+label+'-sheet.png');
          await until(page,()=>!document.querySelector('#endsheet [data-es=go]').disabled);await page.keyboard.press('Enter');
          check(tag+'confirming sends /exit for that session only',await (async()=>{for(let i=0;i<30&&!ended.length;i++)await sleep(100);return ended.length===1})(),JSON.stringify(ended));
        }
        await page.evaluate(()=>{try{window.boardEnd.close()}catch(e){}});await sleep(400);
        await page.evaluate(()=>{const n=document.querySelector('[data-navtab=sky]');if(n&&n.offsetParent!==null)n.click()});await sleep(600);
        await page.evaluate(()=>{const c=document.getElementById('sky');c&&c.scrollIntoView({block:'center'})});await sleep(800);
        /* under load the robots' close buttons are placed a moment late: re-read the spots (bounded, 15 s) until every idle one has its button; the check below still demands busy ones have none */
        for(let i=0;i<50;i++){info.spots=await page.evaluate(()=>window.boardApp.closeSpots());if(info.idle.every(id=>info.spots[id]))break;await sleep(300)}
        check(tag+'every idle robot has a close button, busy ones none',info.idle.every(id=>info.spots[id])&&info.busy.every(id=>!info.spots[id]),JSON.stringify(info));
        const sp=Object.keys(await page.evaluate(()=>window.boardApp.closeSpots())).length;
        if(sp){await page.evaluate(()=>{const c=document.getElementById('sky');c&&c.scrollIntoView({block:'center'})});await sleep(600);
          const all2=await page.evaluate(()=>window.boardApp.closeSpots()),sp2=all2[info.idle[info.idle.length-1]]||all2[Object.keys(all2)[0]];  /* the demo's clock moves: take one still idle */
          await shot(page,'endx-'+label+'-robots.png');
          await page.mouse.click(sp2.x,sp2.y);
          check(tag+'the robot button opens End session',await until(page,()=>{const e=document.getElementById('endsheet');return e&&!e.hidden}));
          check(tag+'and stays on the home page',!/[?&]p=/.test(page.url()),page.url());
          await page.evaluate(()=>{try{window.boardEnd.close()}catch(e){}})}
        check(tag+'no page errors',errs.length===0,errs.join(' | '));
        await ctx.close()}}
    {  /* the End sheet at 278 px (Android narrow case): no clipped buttons, no sideways scroll */
      const ctx=await browser.newContext({extraHTTPHeaders:OWNER,viewport:{width:278,height:700},isMobile:true,hasTouch:true,deviceScaleFactor:2});
      await ctx.route(/\/events(\?|$)/,r=>r.abort());
      await ctx.route('**/api/control/end-check',r=>{const b=JSON.parse(r.request().postData()),S={};b.sessions.forEach(t=>{S[t]={idle:true,state:'idle',reason:'idle at its input box',dirty:2,worktrees:[],path:'',git:true}});r.fulfill({status:200,contentType:'application/json',body:JSON.stringify({ok:true,sessions:S})})});
      const page=await ctx.newPage();await page.goto(base+'/?demo=1');await until(page,()=>!!(window.boardApp&&window.boardEnd));await sleep(1500);
      await page.evaluate(()=>{const s=window.boardApp.state().sessions.filter(x=>x.tmux)[0];window.boardEnd.one(s.tmux)});
      await until(page,()=>{const e=document.getElementById('endsheet');return e&&!e.hidden&&!document.querySelector('#endsheet [data-es=go]').disabled});await sleep(500);
      const m=await page.evaluate(()=>{const W=innerWidth,d=document.querySelector('#endsheet .es-dlg').getBoundingClientRect();
        return {W,sw:document.documentElement.scrollWidth,dlgR:d.right,dlgL:d.left,btns:[...document.querySelectorAll('#endsheet .es-ft .es-b')].map(b=>{const r=b.getBoundingClientRect();return {l:r.left,r:r.right,h:r.height}})}});
      check('278 px: the sheet fits the screen, no sideways scroll',m.sw<=m.W&&m.dlgL>=0&&m.dlgR<=m.W+0.5,JSON.stringify(m));
      check('278 px: both footer buttons are fully inside the sheet and tappable',m.btns.length===2&&m.btns.every(b=>b.l>=m.dlgL&&b.r<=m.dlgR&&b.h>=44),JSON.stringify(m));
      await shot(page,'endx-278-sheet.png');await ctx.close()}
  }finally{await browser.close();srv.kill();fs.rmSync(home,{recursive:true,force:true})}
  console.log(fails?`FAIL: ${fails} check(s)`:'OK: all close-button checks passed');process.exit(fails?1:0);
})().catch(e=>{console.error(e);process.exit(2)});
