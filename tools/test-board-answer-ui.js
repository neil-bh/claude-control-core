#!/usr/bin/env node
// Answering a question from the board's Needs sheet (board_answer.py, 0.44.0; the sheet since 0.52.0), in a real browser. Throwaway board (fake
// HOME, BOARD_NO_PUSH); the session's transcript is a file in that HOME with one open and one answered
// AskUserQuestion; `tmux` is tools/fake-dialog-tmux, a STUB that draws the dialog and records keys (never real tmux).
// Proves at desktop and phone width: an open question shows its options as buttons with Other… and Send, the answered
// one stays read-only; Send drives the stub dialog and says so in a toast; a refusal (dialog gone) shows its reason;
// Other… takes typed text; /?needs=1&q=<id> (the push's tap, and old /?shared=1&q= links) opens the sheet; nothing scrolls sideways on a
// phone; a visitor gets no buttons. Needs remote-browser's playwright (RB=); SKIP without it.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP answer UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP answer UI: no cached Chromium');process.exit(0)}
const BIN=path.join(__dirname,'../server/bin');
const OUT=process.env.OUT||'';
const shot=(page,name)=>OUT?page.screenshot({path:path.join(OUT,name)}):null;
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||8000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(120)}return false}
(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','board-answer-ui-'));
  const STUB=path.join(home,'stub'),STATE=path.join(home,'dialog.json'),SID='abcdef12-3456-7890-abcd-ef1234567890';
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});fs.mkdirSync(STUB);
  fs.symlinkSync(path.join(__dirname,'fake-dialog-tmux'),path.join(STUB,'tmux'));
  fs.writeFileSync(path.join(STUB,'projid'),'#!/bin/sh\n[ "$1" = list ] && echo "demo-sess"\nexit 0\n',{mode:0o755});
  const sleeper=cp.spawn('sleep',['600'],{stdio:'ignore'});
  process.on('exit',()=>{for(const c of [sleeper])try{if(c)c.kill('SIGKILL')}catch(e){}});  // every exit path stops what this test started (a board left per selftest run, 18 Nov)
  fs.writeFileSync(path.join(home,'.claude/sessions/1.json'),JSON.stringify({pid:sleeper.pid,sessionId:SID,kind:'interactive',status:'waiting',tmux:'demo-sess:@1.%77'}));
  const Q1={q:'Which lobby backdrop should ship first?',options:['Night market','Rooftop stage','Practice room'],multi:false};
  const dialog=(extra)=>fs.writeFileSync(STATE,JSON.stringify(Object.assign({questions:[Q1],qi:0,phase:'q',cur:1,checked:{},other:{},answers:[],keys:[],pane_pid:sleeper.pid,session:'demo-sess'},extra||{})));
  const state=()=>JSON.parse(fs.readFileSync(STATE,'utf8'));
  const proj=path.join(home,'projects','demo-proj'),tdir=path.join(home,'.claude/projects/-demo-proj');fs.mkdirSync(proj,{recursive:true});fs.mkdirSync(tdir,{recursive:true});
  const ts=(s)=>new Date(Date.now()-s*1000).toISOString();
  const use=(id,inp,t)=>({cwd:proj,timestamp:t,message:{content:[{type:'tool_use',id:id,name:'AskUserQuestion',input:inp}]}});
  const ask=(q)=>({questions:[{question:q.q,multiSelect:q.multi,options:q.options.map(l=>({label:l,description:'about '+l}))}]});
  fs.writeFileSync(path.join(tdir,SID+'.jsonl'),[
    use('qa',ask({q:'Which colour for the badge?',options:['Red','Blue'],multi:false}),ts(600)),
    {cwd:proj,timestamp:ts(590),message:{content:[{type:'tool_result',tool_use_id:'qa',content:'User has answered: Blue'}]}},
    use('qb',ask(Q1),ts(60))].map(r=>JSON.stringify(r)).join('\n')+'\n');
  dialog();
  const env=Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',BOARD_USAGE_SAMPLER:'0',CLAUDE_ACTIVITY_DIR:path.join(home,'act'),
    BOARD_CONTROL_AUDIT:path.join(home,'audit.log'),BOARD_SHARES_DIR:path.join(home,'shares'),FAKE_DIALOG_STATE:STATE,BOARD_ANSWER_STEP:'0.02',BOARD_ANSWER_SETTLE:'1.5',PATH:STUB+':'+process.env.PATH});
  delete env.TMUX;delete env.TMUX_PANE;delete env.BOARD_TMUX_SOCKET;
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const srv=cp.spawn(path.join(BIN,'board'),['--serve','127.0.0.1:'+port],{env,stdio:'ignore'});
  process.on('exit',()=>{for(const c of [srv])try{if(c)c.kill('SIGKILL')}catch(e){}});  // every exit path stops what this test started (a board left per selftest run, 18 Nov)
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<60;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  const OWNER={'Tailscale-User-Login':'owner@test'};
  const browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  try{
    for(const [label,opts] of [['desktop',{viewport:{width:1500,height:950}}],['phone',{viewport:{width:390,height:844},isMobile:true,hasTouch:true,deviceScaleFactor:2,userAgent:'Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0 Mobile Safari/537.36'}]]){
      for(const owner of [true,false]){
        const tag=label+(owner?' owner: ':' visitor: ');
        const ctx=await browser.newContext(Object.assign({extraHTTPHeaders:owner?OWNER:{}},opts));
        await ctx.route('**/term/**',r=>r.fulfill({status:200,contentType:'text/html',body:'<html></html>'}));
        const page=await ctx.newPage();page.setDefaultTimeout(90000);const errs=[];page.on('pageerror',e=>errs.push(e.message));
        await page.goto(base+'/');await until(page,()=>!!window.boardApp);
        if(!owner){
          await sleep(1500);
          const v=await page.evaluate(()=>({aq:!!window.boardAnswer,needs:!!window.boardNeeds,sheet:!!document.getElementById('needsd'),chip:!!document.getElementById('qbtn'),btn:document.querySelectorAll('.aq-b').length}));
          check(tag+'no Needs sheet, no questions chip, no answer buttons',!v.aq&&!v.needs&&!v.sheet&&!v.chip&&v.btn===0,JSON.stringify(v));
          check(tag+'no page errors',errs.length===0,errs.join(' | '));await ctx.close();continue}
        check(tag+'the header shows "1 question" (the open one only)',await until(page,()=>{const b=document.getElementById('qbtn');return !!b&&!b.hidden&&/^1 question$/.test(b.textContent.trim())},null,40000));
        // 0.107.0: at 300 px of layout and narrower the chip folds into the menu ("Questions waiting for you"); the sheet opens from there
        const folded=await page.evaluate(()=>getComputedStyle(document.getElementById('qbtn')).display==='none');
        if(folded){
          check(tag+'the chip is folded into the menu at this width, which has a "Questions waiting for you" row',await page.evaluate(async()=>{window.boardMenu.open();await new Promise(r=>setTimeout(r,500));const ok=/Questions waiting for you/.test(document.getElementById('menud').textContent);window.boardMenu.close();await new Promise(r=>setTimeout(r,400));return ok}));
          await page.evaluate(()=>window.boardNeeds.open());
        }else
        {const vw=page.viewportSize().width;
          /* the label's CSS can land late on a loaded machine: wait (bounded) for the width's expected text, then check what is there */
          await until(page,w=>{const t=document.getElementById('qbtn').innerText.trim();return w<=520?/^1$/.test(t):/^1\s*question$/.test(t)},vw,15000);
          const t=await page.evaluate(()=>document.getElementById('qbtn').innerText.trim()),ic=await page.evaluate(()=>!!document.querySelector('#qbtn svg'));
          check(tag+'the questions button is '+(vw<=520?'count only (icon and number, no words)':'icon, number and words'),ic&&(vw<=520?/^1$/.test(t):/^1\s*question$/.test(t)),JSON.stringify(t))}
        if(!folded)await page.click('#qbtn');
        check(tag+'the questions chip opens the Needs sheet with the open question',await until(page,()=>!document.getElementById('needsd').hidden&&document.querySelectorAll('#needsd [data-qid]').length===1,null,40000));
        const open='#needsd .ndq[data-qid]';
        check(tag+'the open question shows its options as buttons, Other… and Send (disabled)',await until(page,o=>{const r=document.querySelector(o);if(!r)return false;
          const b=[].map.call(r.querySelectorAll('.aq-b'),x=>x.textContent);return b.join('|')==='Night market|Rooftop stage|Practice room|Other…'&&r.querySelector('.aq-send').disabled},open));
        check(tag+'the answered question is not in the sheet (nothing to do)',await page.evaluate(()=>document.querySelectorAll('#needsd [data-qid]').length===1));
        const qid=await page.evaluate(o=>document.querySelector(o).dataset.qid,open);
        if(label==='desktop'){
          /* a refusal first: the dialog is not on screen */
          dialog({phase:'done'});
          await page.click(open+' .aq-b >> text=Rooftop stage');
          check(tag+'choosing an option marks it and enables Send',await until(page,o=>{const r=document.querySelector(o);return r.querySelector('.aq-b[aria-pressed=true]').textContent==='Rooftop stage'&&!r.querySelector('.aq-send').disabled},open));
          await page.click(open+' .aq-send');
          check(tag+'dialog gone: the reason is shown and a toast says not answered',await until(page,o=>{const m=document.querySelector(o+' .aq-msg.bad');return !!m&&/no longer on screen/.test(m.textContent)&&[].some.call(document.querySelectorAll('.toast'),t=>/Not answered/.test(t.textContent))},open,10000));
          check(tag+'…and nothing was typed',state().keys.length===0);
          dialog();
          await page.click(open+' .aq-b >> text=Practice room');await page.click(open+' .aq-send');
          check(tag+'Send answers in the session: toast, row says answered',await until(page,id=>{const r=document.querySelector('#needsd [data-qid="'+id+'"]');return (!r||/Answered from here: Practice room/.test(r.textContent))&&[].some.call(document.querySelectorAll('.toast'),t=>/Answered in Demo Proj/.test(t.textContent))},qid,10000));
          check(tag+'…the stub dialog got exactly that answer',JSON.stringify(state().answers)==='["Practice room"]'&&state().phase==='done',JSON.stringify(state()));
          await shot(page,'answer-desktop.png');
          /* the push's tap */
          dialog();
          const p2=await ctx.newPage();await p2.goto(base+'/?needs=1&q='+qid);
          check(tag+'/?needs=1&q=<id> (the push) opens the Needs sheet',await until(p2,()=>!!document.getElementById('needsd')&&!document.getElementById('needsd').hidden,null,40000));
          await p2.goto(base+'/?shared=1&q='+qid);
          check(tag+'an old /?shared=1&q=<id> link lands on the Needs sheet too',/\/\?needs=1&q=/.test(p2.url())&&await until(p2,()=>!!document.getElementById('needsd')&&!document.getElementById('needsd').hidden,null,40000),p2.url());
          await p2.close();
        }else{
          dialog();
          await page.click(open+' .aq-b >> text=Other…');
          check(tag+'Other… opens a text box',await until(page,o=>!!document.querySelector(o+' .aq-t')&&document.activeElement===document.querySelector(o+' .aq-t'),open));
          await page.fill(open+' .aq-t','The beach one');
          check(tag+'typing enables Send',await until(page,o=>!document.querySelector(o+' .aq-send').disabled,open));
          const fit=await page.evaluate(o=>{const r=document.querySelector(o).getBoundingClientRect(),d=document.querySelector('#needsd .nds').getBoundingClientRect();
            return {page:document.documentElement.scrollWidth<=innerWidth+1,row:r.right<=d.right+1&&r.left>=d.left-1,btns:[].every.call(document.querySelectorAll(o+' .aq-b,'+o+' .aq-send,'+o+' .aq-t'),b=>{const x=b.getBoundingClientRect();return x.right<=d.right+1&&x.height>=34})}},open);
          check(tag+'fits the phone: no sideways scroll, buttons inside the sheet, tall enough to tap',fit.page&&fit.row&&fit.btns,JSON.stringify(fit));
          await shot(page,'answer-phone.png');
          await page.click(open+' .aq-send');
          check(tag+'the typed answer goes into the dialog',await until(page,()=>[].some.call(document.querySelectorAll('.toast'),t=>/Answered in/.test(t.textContent)),null,10000)&&JSON.stringify(state().answers)==='["The beach one"]',JSON.stringify(state().answers));
        }
        check(tag+'no page errors',errs.length===0,errs.join(' | '));
        await ctx.close();
      }
    }
    const log=fs.readFileSync(path.join(home,'audit.log'),'utf8');
    check('the audit has the answers, without their text',/\tanswer\t[0-9a-f]{12} -> 200 answered/.test(log)&&!/Practice room|beach/.test(log),log.slice(-400));
  }catch(e){check('no exception: '+e.message,false)}
  finally{await browser.close();srv.kill();sleeper.kill();try{fs.rmSync(home,{recursive:true,force:true})}catch(e){}}
  process.exit(fails?1:0)
})();
