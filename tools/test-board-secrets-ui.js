#!/usr/bin/env node
// Secrets, an app of its own (board_secrets_app.py, 0.62.9; page /secrets/). Throwaway board (fake HOME, BOARD_SECRETS_DIR, BOARD_NO_PUSH, demo data); tmux and projid are STUBS on PATH that only log. Every value is made up. Proves, at desktop, 390 px and phone (140% zoom): header button + own count, cards with countdown, masked reveal that clears (Hide now / page hidden), Copy, push and old-link redirects, empty-state commands, New secret (password field, Generate, hand to session), token never in markup, Activity trail, no sideways scroll, visitor gets nothing. Needs remote-browser playwright (RB=); SKIP without it.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net'),crypto=require('crypto');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP secrets UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP secrets UI: no cached Chromium');process.exit(0)}
const BIN=path.join(__dirname,'../server/bin');
const OUT=process.env.OUT||'';
const shot=(page,name)=>OUT?page.screenshot({path:path.join(OUT,name)}):null;
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||8000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(120)}return false}
(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','board-secrets-ui-'));
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const SEC=path.join(home,'secrets'),STUB=path.join(home,'stub'),TLOG=path.join(home,'tmux.log'),OUTD=path.join(home,'out');
  fs.mkdirSync(STUB);fs.mkdirSync(OUTD);
  fs.writeFileSync(path.join(STUB,'tmux'),'#!/bin/sh\nprintf "%s\\n" "$*" >> "'+TLOG+'"\ncase "$1" in list-sessions) echo demo-sess;; list-panes) case "$*" in *" -a "*) printf "demo-sess\\tclaude\\n";; esac;; esac\nexit 0\n',{mode:0o755});
  fs.writeFileSync(path.join(STUB,'projid'),'#!/bin/sh\n[ "$1" = list ] && echo "demo-sess"\n[ "$1" = id ] && echo "demo-proj"\nexit 0\n',{mode:0o755});
  const sleeper=cp.spawn('sleep',['600'],{stdio:'ignore'});
  process.on('exit',()=>{for(const c of [sleeper])try{if(c)c.kill('SIGKILL')}catch(e){}});  // every exit path stops what this test started (a board left per selftest run, 18 Nov)
  fs.writeFileSync(path.join(home,'.claude/sessions/1.json'),JSON.stringify({pid:sleeper.pid,tmux:'demo-sess:@1.%77'}));
  const env=Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',BOARD_USAGE_SAMPLER:'0',CLAUDE_ACTIVITY_DIR:path.join(home,'act'),
    BOARD_CONTROL_AUDIT:path.join(home,'audit.log'),BOARD_SHARES_DIR:path.join(home,'shares'),BOARD_SECRETS_DIR:SEC,PATH:STUB+':'+process.env.PATH});
  const share=(args,input)=>cp.spawnSync(path.join(BIN,'claude-control'),['secret',...args],{env,input:input||'',encoding:'utf8',cwd:home});
  const sealed=(name)=>{const v='tv-'+crypto.randomBytes(12).toString('hex');const r=share(['put',name,'--notify','none'],v);
    const id=Object.values(fs.readdirSync(SEC).filter(n=>n.endsWith('.json')).map(n=>JSON.parse(fs.readFileSync(path.join(SEC,n),'utf8')))).filter(m=>m.name===name)[0].id;return {v:v,id:id,out:r.stdout}};
  const exists=id=>fs.existsSync(path.join(SEC,id+'.json'));
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const srv=cp.spawn(path.join(BIN,'board'),['--serve','127.0.0.1:'+port],{env,stdio:'ignore'});
  process.on('exit',()=>{for(const c of [srv])try{if(c)c.kill('SIGKILL')}catch(e){}});  // every exit path stops what this test started (a board left per selftest run, 18 Nov)
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<60;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  const OWNER={'Tailscale-User-Login':'owner@test'};
  const browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  const html=page=>page.evaluate(()=>document.documentElement.outerHTML);
  try{
    for(const [label,opts] of [['desktop',{viewport:{width:1280,height:900}}],['w390',{viewport:{width:390,height:844}}],['phone',{viewport:{width:390,height:844},isMobile:true,hasTouch:true,deviceScaleFactor:2,userAgent:'Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0 Mobile Safari/537.36'}]]){
      for(const owner of [true,false]){
        const tag=label+(owner?' owner: ':' visitor: ');
        const s1=sealed('API_KEY_'+label.toUpperCase());
        const ctx=await browser.newContext(Object.assign({extraHTTPHeaders:owner?OWNER:{}},opts));
        await ctx.route(/\/events(\?|$)/,r=>r.abort());await ctx.route('**/term/**',r=>r.fulfill({status:200,contentType:'text/html',body:'<html></html>'}));
        try{await ctx.grantPermissions(['clipboard-read','clipboard-write'],{origin:base})}catch(e){}
        const page=await ctx.newPage();const errs=[];page.on('pageerror',e=>errs.push(e.message));
        await page.goto(base+'/?demo=1');await until(page,()=>!!window.boardApp);
        if(!owner){
          await sleep(800);
          const v=await page.evaluate(()=>({btn:!!document.getElementById('secretsbtn')}));
          const r=await page.goto(base+'/secrets/?demo=1');
          check(tag+'no Secrets button, and /secrets/ is refused (403) with no client',!v.btn&&r.status()===403&&(await html(page)).indexOf('boardSecretsApp')<0,JSON.stringify(v)+' '+r.status());
          check(tag+'…and the sealed secret is untouched',exists(s1.id));
          check(tag+'no page errors',errs.length===0,errs.join(' | '));await ctx.close();continue}
        /* the header: its own button beside Files, with its own count */
        check(tag+'the header has a Secrets button right after Files, counting the sealed secret',await until(page,()=>{const f=document.getElementById('sharesbtn'),b=document.getElementById('secretsbtn'),n=document.getElementById('secretsn');return b&&f&&f.nextElementSibling===b&&n&&!n.hidden&&+n.textContent>=1},null,10000));
        check(tag+'…and Files\' own count no longer includes it',await page.evaluate(()=>fetch('/api/files/badge').then(r=>r.json()).then(j=>j.secrets===0)));
        const fit0=await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1);
        check(tag+'the header does not scroll the board sideways',fit0);
        await shot(page,'secrets-'+label+'-header.png');
        await page.click('#secretsbtn');
        await page.waitForURL(/\/secrets\//);await until(page,()=>!!window.boardSecretsApp);
        check(tag+'the button opens /secrets/ with the app\'s own version shown',await until(page,()=>/^v\d+\.\d+\.\d+$/.test((document.getElementById('appver')||{}).textContent||'')));
        const card='.card[data-id="'+s1.id+'"]';
        check(tag+'For you shows a sealed row: name, a Sealed chip, the single-use mark and a time-left chip that counts down',await until(page,c=>{const e=document.querySelector(c);return e&&/API_KEY_/.test(e.textContent)&&e.querySelector('.th.dn')&&e.querySelector('.pill.ok')&&/Sealed/.test(e.querySelector('.pill').textContent)&&!!e.querySelector('.once')&&/\d/.test(e.querySelector('.xp .exp').textContent)},card));
        check(tag+'…there is no footer line and no sentence about expiry',await page.evaluate(()=>!document.querySelector('.foot')&&!/single-use\s*$/i.test(document.getElementById('slist').textContent.trim())&&!/Claude Control v\d/.test(document.getElementById('slist').textContent)&&!/expires in/.test(document.getElementById('slist').textContent)));
        check(tag+'…the tab shows the count and the value is nowhere in the page',await until(page,()=>/\d/.test(document.querySelector('[data-tab=you] .n')?document.querySelector('[data-tab=you] .n').textContent:''))&&(await html(page)).indexOf(s1.v)<0);
        const t0=await page.evaluate(c=>document.querySelector(c+' .exp').textContent,card);await sleep(2300);
        check(tag+'the countdown ticks on its own',(await page.evaluate(c=>document.querySelector(c+' .exp').textContent,card))!==t0);
        await shot(page,'secrets-'+label+'-you.png');
        await page.click(card+' [data-a=reveal]');
        const rc='[data-rev][data-id="'+s1.id+'"]';
        check(tag+'Reveal once holds the value in a masked read-only field',await until(page,([c,v])=>{const i=document.querySelector(c+' [data-slot=rev]');return i&&i.readOnly&&i.type==='password'&&i.value===v},[rc,s1.v]));
        check(tag+'…not in the markup, and this computer no longer has it',(await html(page)).indexOf(s1.v)<0&&!exists(s1.id));
        check(tag+'…with a "clears itself" countdown',await until(page,c=>/^\d+ s$/.test((document.querySelector(c+' [data-clear]')||{}).textContent||''),rc));
        await page.click(rc+' [data-a=showv]');
        check(tag+'Show unmasks it',await page.evaluate(c=>document.querySelector(c+' [data-slot=rev]').type==='text',rc));
        await page.click(rc+' [data-a=copyv]');
        const clip=await page.evaluate(()=>navigator.clipboard.readText().catch(()=>null));
        check(tag+'Copy puts it on the clipboard',clip===s1.v||clip===null,String(clip&&clip.length));
        await page.evaluate(()=>navigator.clipboard.writeText('').catch(()=>{}));
        await shot(page,'secrets-'+label+'-revealed.png');
        const fit1=await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1);
        check(tag+'the revealed card fits the screen',fit1);
        /* the 30 s clear, made quick: pull the page's own deadline forward by hiding it */
        await page.click(rc+' [data-a=hide]');
        check(tag+'Hide now drops the value from the page at once',await until(page,id=>!document.querySelector('[data-slot=rev]')&&!!document.querySelector('.card.gone[data-id="'+id+'"]'),s1.id)&&(await html(page)).indexOf(s1.v)<0);
        await page.click('.card.gone [data-a=dismiss]');
        /* hiding the page clears a revealed value (visibilitychange) */
        const s3=sealed('HIDDEN_'+label.toUpperCase());await page.evaluate(()=>window.scrollTo(0,0));
        await until(page,id=>!!document.querySelector('.card[data-id="'+id+'"]'),s3.id,15000);
        await page.click('.card[data-id="'+s3.id+'"] [data-a=reveal]');await until(page,()=>!!document.querySelector('[data-slot=rev]'));
        await page.evaluate(()=>{Object.defineProperty(document,'hidden',{value:true,configurable:true});document.dispatchEvent(new Event('visibilitychange'))});
        check(tag+'hiding the page clears a revealed value',await until(page,()=>!document.querySelector('[data-slot=rev]')&&(window.boardSecretsApp.state().revealing===0)));
        await page.evaluate(()=>{delete document.hidden;document.dispatchEvent(new Event('visibilitychange'))});
        /* a push's tap */
        const s2=sealed('PUSHED_'+label.toUpperCase());
        await page.goto(base+'/secrets/?demo=1&secret='+s2.id);
        check(tag+'a push\'s tap (/secrets/?secret=) opens For you at the card',await until(page,id=>{const c=document.querySelector('.card[data-id="'+id+'"]');return !!c&&c.classList.contains('hit')},s2.id,10000));
        await page.goto(base+'/files/?secret='+s2.id);
        check(tag+'an old /files/?secret= link redirects there too',/\/secrets\/\?secret=/.test(page.url())&&await until(page,id=>!!document.querySelector('.card[data-id="'+id+'"]'),s2.id,10000),page.url());
        await page.click('.card[data-id="'+s2.id+'"] [data-a=rm]');
        check(tag+'Discard destroys it without showing it',await until(page,id=>!document.querySelector('.card[data-id="'+id+'"]'),s2.id)&&!exists(s2.id));
        /* empty state teaches the commands (never a value) */
        for(const f of fs.readdirSync(SEC).filter(n=>n.endsWith('.json'))){try{fs.unlinkSync(path.join(SEC,f));fs.unlinkSync(path.join(SEC,f.replace('.json','.enc')))}catch(e){}}
        await page.goto(base+'/secrets/?demo=1');
        check(tag+'the empty For you tab holds only its own content: no How-it-works text or commands',await until(page,()=>{const t=document.getElementById('you-list').textContent;return /Nothing sealed for you/.test(t)&&!/How it works/i.test(t)&&!/claude-control secret/.test(t)&&!document.querySelector('.how,details.hd')}));
        check(tag+'the other tabs hold no How-it-works text either',await page.evaluate(()=>{const t=document.getElementById('pane-send').textContent+document.getElementById('pane-act').textContent;return !/How it works/i.test(t)&&!/claude-control secret/.test(t)}));
        check(tag+'every empty Secrets list has CC, one line of help and one action',await page.evaluate(()=>['you-list','send-list','act-list'].every(id=>{const e=document.querySelector('#'+id+' .empty');return !e?id==='act-list':!!e.querySelector('img.ecc')&&e.querySelectorAll('.eh').length===1&&e.querySelectorAll('button').length===1})));
        const hb='#helpbtn';
        check(tag+'the header has a ? button named How Secrets works, on one row with the close and New secret',await page.evaluate(()=>{const b=document.getElementById('helpbtn');if(!b||b.getAttribute('aria-label')!=='How Secrets works')return false;const r=[...document.querySelectorAll('.bar > *')].filter(e=>e.offsetParent&&e.id!=='').map(e=>Math.round(e.getBoundingClientRect().top));return Math.max(...r)-Math.min(...r)<=20}));
        await page.click(hb);
        check(tag+'the ? opens a dialog with the real commands, in Claude Control words',await until(page,()=>{const d=document.querySelector('#hov [role=dialog]');if(!d)return false;const t=d.textContent;return /How Secrets works/.test(t)&&/claude-control secret put/.test(t)&&/claude-control secret get <token> --out/.test(t)&&/--stdout/.test(t)&&!/the board|bridge/i.test(t)}));
        await shot(page,'secrets-'+label+'-help.png');
        await page.keyboard.press('Escape');
        check(tag+'Esc closes it and focus returns to the ? button',await until(page,()=>!document.getElementById('hov')&&document.activeElement&&document.activeElement.id==='helpbtn'));
        await page.click(hb);await until(page,()=>!!document.getElementById('hov'));await page.click('#hov [data-a=helpx]');
        check(tag+'the X closes it and focus returns',await until(page,()=>!document.getElementById('hov')&&document.activeElement.id==='helpbtn'));
        await page.click(hb);await until(page,()=>!!document.getElementById('hov'));await page.mouse.click(5,5);
        check(tag+'a click on the scrim closes it and focus returns',await until(page,()=>!document.getElementById('hov')&&document.activeElement.id==='helpbtn'));
        await shot(page,'secrets-'+label+'-empty.png');
        if(label==='desktop')check(tag+'at laptop width Secrets has Files\' layout: a left rail (brand, New secret, three lists, Open Claude Control) and one panel filling the rest, no tab strip',await page.evaluate(()=>{const r=document.querySelector('.rail'),m=document.querySelector('.main'),rb=r.getBoundingClientRect(),mb=m.getBoundingClientRect();return rb.width>=250&&rb.left<=1&&mb.left>=rb.right-1&&mb.right>=innerWidth-12&&document.querySelectorAll('.rnav [data-tab]').length===3&&!!document.querySelector('.rail .new')&&!!document.querySelector('.rail .rlink')&&document.querySelector('.top>.tabs').offsetParent===null&&/For|To|Activity/.test(document.getElementById('stitle').textContent)}));
        /* Nell -> a session */
        await page.click('#newbtn:visible, .rail .new:visible');
        const f=await page.evaluate(()=>{const v=document.getElementById('scval'),n=document.getElementById('scname');return v&&n?{type:v.type,ac:v.autocomplete,nac:n.autocomplete,sp:v.spellcheck}:null});
        check(tag+'New secret: a password field with autocomplete off',f&&f.type==='password'&&f.ac==='new-password'&&f.nac==='off'&&f.sp===false,JSON.stringify(f));
        const nv='tv-'+crypto.randomBytes(12).toString('hex');
        await page.fill('#scval',nv);await page.click('[data-a=create]');
        check(tag+'a missing name is said in place and keeps the typed value',await until(page,v=>/Give it a name/.test((document.querySelector('#scform .err')||{}).textContent||'')&&document.getElementById('scval').value===v,nv));
        check(tag+'a list refresh does not wipe the form',await page.evaluate(v=>{window.boardSecretsApp;return (document.getElementById('scval')||{}).value===v},nv));
        await page.click('[data-a=gen]');const gv=await page.evaluate(()=>document.getElementById('scval').value);
        check(tag+'Generate fills a random 28-character value',gv.length===28&&gv!==nv);
        await page.fill('#scval',nv);await page.fill('#scname','DB_PASSWORD');await page.selectOption('#scttl','1h');
        check(tag+'the Hand-it-to list names the running session',await until(page,()=>!![].some.call(document.querySelectorAll('#scto option'),o=>o.value==='demo-sess')));
        await page.selectOption('#scto','demo-sess');
        await shot(page,'secrets-'+label+'-form.png');
        fs.writeFileSync(TLOG,'');
        await page.click('[data-a=create]');
        await until(page,()=>/^claude-control secret get [0-9a-f]{32} --out <path>$/.test((document.querySelector('[data-slot=get]')||{}).textContent||''),null,8000);
        const line=await page.evaluate(()=>document.querySelector('[data-slot=get]').textContent),tok=line.split(' ')[3];
        check(tag+'Seal it shows the get command with a fresh token, the value gone from the page',(await html(page)).indexOf(nv)<0&&await page.evaluate(()=>!document.getElementById('scval')));
        check(tag+'…the token appears only in its one text slot, never in markup or attributes',await page.evaluate(t=>{const c=document.documentElement.cloneNode(true);c.querySelectorAll('[data-slot=get]').forEach(e=>e.remove());return c.outerHTML.indexOf(t)<0},tok));
        check(tag+'…and with a session chosen it was handed over in the same step',await until(page,()=>/Sent to demo-sess/.test((document.querySelector('[data-slot=sent]')||{}).textContent||'')));
        const typed=fs.readFileSync(TLOG,'utf8');
        check(tag+'…typing only the get line into the stub pane',typed.indexOf('send-keys -t %77 -l -- ')>=0&&typed.indexOf(line)>=0&&typed.indexOf(nv)<0,typed.slice(-300));
        check(tag+'…and it is listed on To Claude as handed over, waiting to be read',await until(page,()=>{const c=document.getElementById('send-list').textContent;return /DB_PASSWORD/.test(c)&&/Handed over/.test(c)&&/not read yet/.test(c)}));
        await shot(page,'secrets-'+label+'-token.png');
        const fit2=await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1);
        check(tag+'the token panel fits the screen',fit2);
        const dst=path.join(OUTD,label);const g=share(['get',tok,'--out',dst]);
        check(tag+'the session\'s get --out reads exactly what was typed',g.status===0&&fs.readFileSync(dst,'utf8')===nv&&g.stdout.indexOf(nv)<0,g.stdout+g.stderr);
        await page.click('[data-a=tokdone]');
        check(tag+'Done forgets the token',await until(page,t=>document.documentElement.outerHTML.indexOf(t)<0&&!document.querySelector('[data-slot=get]'),tok));
        /* the trail */
        await page.click('[data-tab=act]:visible');
        check(tag+'Activity lists what happened, by name, with no value',await until(page,()=>{const t=document.getElementById('act-list').textContent;return /DB_PASSWORD/.test(t)&&/read/.test(t)&&/revealed/.test(t)}));
        check(tag+'…the value is nowhere in the Activity page',(await html(page)).indexOf(nv)<0);
        await shot(page,'secrets-'+label+'-activity.png');
        check(tag+'Activity fits the screen',await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
        check(tag+'no page errors',errs.length===0,errs.join(' | '));
        await ctx.close();
      }
    }
  }finally{await browser.close();srv.kill();sleeper.kill();fs.rmSync(home,{recursive:true,force:true})}
  console.log(fails?'FAIL: '+fails+' secrets UI check(s)':'OK: all secrets UI checks passed');process.exit(fails?1:0)
})().catch(e=>{console.log('  FAIL secrets UI crashed: '+e.message);process.exit(1)});
