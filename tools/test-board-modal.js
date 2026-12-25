#!/usr/bin/env node
// Overlay manager (window.boardModal, board_next.py, 0.69.0). Nell, 20 Nov 2026: "some windows have a back arrow, some a
// 'close' button, some an 'X', some allow clicking outside to close. Inconsistent." and "some elements/links on the screen
// (such as the session names in the Live feed list) are still clickable even when something is layered over them".
// Throwaway board (fake HOME, BOARD_NO_PUSH, ?demo=1), terminals stubbed, real headless Chromium at laptop and phone
// (touch) size. For every overlay (New project, Open a session, Pick from Files, Notes, End, Needs, Usage, Keys, Palette,
// the menu drawer and its sub-page, the Key): the page behind is inert and aria-hidden and the page does not scroll;
// nothing behind is under the pointer (elementFromPoint) or reachable by a real tap or click; Tab and Shift+Tab stay
// inside; Esc closes only the top overlay; a click on the scrim closes it (not a confirm that names a destructive action,
// not a form that has been typed in); the phone's Back closes the top overlay only; focus goes back to the opener;
// the one close control is an X (no "Close" or "Done" text button), and a drawer sub-page has a back arrow and no X.
// Needs remote-browser's playwright (RB=); prints SKIP and exits 0 without it.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP overlay manager: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP overlay manager: no cached Chromium');process.exit(0)}
const BOARD=process.env.BOARD||path.join(__dirname,'../server/bin/board');
const OUT=process.env.OUT||'';
const shot=(page,name)=>OUT?page.screenshot({path:path.join(OUT,name)}):null;
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||6000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(100)}return false}
const OVL=[
  {n:'New project',sel:'.ctl-modal',open:()=>document.getElementById('ctl-new').click(),x:1,form:true},
  {n:'Open a session',sel:'.ctl-modal',open:()=>document.getElementById('ctl-adhoc').click(),x:1},
  {n:'Pick from Files',sel:'.ctl-pickf',open:()=>window.boardPickFromFiles(()=>{}),x:1},
  {n:'Notes',sel:'#notesheet',open:()=>{const s=window.boardApp.state().sessions.find(x=>x.tmux);window.boardNotes.edit(s.tmux.split(':')[0])},x:1},
  {n:'End',sel:'#endsheet',open:()=>{const s=window.boardApp.state().sessions.find(x=>x.tmux);window.boardEnd.one(s.tmux.split(':')[0])},x:1,confirm:true},
  {n:'Needs',sel:'#needsd',open:()=>window.boardNeeds.open(),x:1},
  {n:'Usage',sel:'#usage',open:()=>window.boardUsage.open(),x:1},
  {n:'Keys',sel:'#keys',open:()=>window.boardKeys.open(),x:1},
  {n:'Palette',sel:'#pal',open:()=>window.boardPalette.open(),x:0,own:true},
  {n:'Key to Claude Control',sel:'#legend',open:()=>window.boardApp.legend(),x:1},
  {n:'Menu drawer',sel:'#menud',open:()=>window.boardMenu.open(),x:1,drawer:true},
  {n:'Menu sub-page',sel:'#menud',open:()=>window.boardMenu.open('settings'),x:0,drawer:true,sub:true},
];
(async()=>{
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','board-modal-'));
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const srv=cp.spawn(BOARD,['--serve','127.0.0.1:'+port],{env:Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',CLAUDE_ACTIVITY_DIR:path.join(home,'act'),BOARD_CONTROL_AUDIT:path.join(home,'audit.log')}),stdio:'ignore'});
  process.on('exit',()=>{try{srv.kill('SIGKILL')}catch(e){}});
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<60;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  const browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  try{
    for(const [label,opts] of [['laptop',{viewport:{width:1440,height:900}}],['phone',{viewport:{width:390,height:844},isMobile:true,hasTouch:true,deviceScaleFactor:2}]]){
      const touch=label==='phone';
      const ctx=await browser.newContext(Object.assign({extraHTTPHeaders:{'Tailscale-User-Login':'owner@test'}},opts));
      await ctx.route('**/term/**',r=>r.fulfill({status:200,contentType:'text/html',body:'<html><body></body></html>'}));
      await ctx.route(/\/events(\?|$)/,r=>r.abort());
      const page=await ctx.newPage();const errs=[];page.on('pageerror',e=>errs.push(e.message));
      await page.goto(base+'/?demo=1');
      await until(page,()=>!!(window.boardApp&&window.boardControl&&window.boardNotes&&window.boardEnd&&window.boardModal&&window.boardMenu&&window.boardUsage),null,12000);
      await sleep(800);
      const tap=async(x,y)=>{if(touch)await page.touchscreen.tap(x,y);else await page.mouse.click(x,y)};
      const state=()=>page.evaluate(()=>({n:window.boardModal.count(),url:location.href,terms:document.querySelectorAll('.ctl-term').length,ae:(document.activeElement&&(document.activeElement.id||document.activeElement.className)||'')+''}));
      check(label+': boardModal exists and nothing is open at the start',await page.evaluate(()=>!!window.boardModal&&window.boardModal.count()===0&&!document.documentElement.classList.contains('bm-lock')));
      for(const o of OVL){
        const tag=label+' · '+o.n+': ';
        // the opener: a real button that has focus when the overlay opens
        await page.evaluate(()=>{const b=document.getElementById('home')||document.getElementById('menubtn');if(b)b.focus()});
        await page.evaluate(o=>{(new Function('return '+o))()()},o.open.toString());
        const opened=await until(page,s=>{const e=document.querySelector(s);return !!e&&!e.hidden&&window.boardModal.count()>=1&&window.boardModal.top()===e},o.sel,6000);
        check(tag+'opens and registers as the top overlay',opened);if(!opened){await page.keyboard.press('Escape');continue}
        await sleep(450);
        const r=await page.evaluate(sel=>{const ov=document.querySelector(sel);
          const behind=[...document.body.children].filter(c=>!c.contains(ov)&&!/^(SCRIPT|STYLE|LINK)$/.test(c.tagName)&&c.id!=='toasts');
          const targets=[...document.querySelectorAll('#feed li a,#feed li,#listb .srow,.card')].filter(e=>{const b=e.getBoundingClientRect();return Math.min(b.right,innerWidth)-Math.max(b.left,0)>5&&Math.min(b.bottom,innerHeight)-Math.max(b.top,0)>5});  /* 0.110.2: on a phone the page can scroll, so a row may be partly on screen: probe the part that is */
          const leaks=targets.filter(t=>{const b=t.getBoundingClientRect(),vx=(Math.max(b.left,0)+Math.min(b.right,innerWidth))/2,vy=(Math.max(b.top,0)+Math.min(b.bottom,innerHeight))/2,top=document.elementFromPoint(vx,vy);return top&&!ov.contains(top)}).length;
          const btns=[...ov.querySelectorAll('button')].filter(b=>b.getClientRects().length&&!b.closest('[inert]'));
          return {nBehind:behind.length,inert:behind.every(c=>c.inert&&c.getAttribute('aria-hidden')==='true'),lock:getComputedStyle(document.documentElement).overflow,targets:targets.length,leaks,
            words:btns.map(b=>b.textContent.trim()).filter(t=>/^(close|done)$/i.test(t)),xs:ov.querySelectorAll('[data-bm-x]').length,xsVisible:[...ov.querySelectorAll('[data-bm-x]')].filter(b=>b.getClientRects().length&&!b.closest('[inert]')).length,
            bk:!!ov.querySelector('.mnsp:not([inert]) .mnbk'),mxSub:ov.querySelectorAll('.mnsp [data-mx]').length,mxRoot:ov.querySelectorAll('.mnl [data-mx]').length,
            hasFocus:ov.contains(document.activeElement)}},o.sel);
        check(tag+'the page behind is inert and hidden from screen readers ('+r.nBehind+' parts)',r.nBehind>0&&r.inert);
        check(tag+'the page does not scroll (html overflow hidden, bm-lock)',r.lock==='hidden');
        check(tag+'no session row or feed link is under the pointer ('+r.targets+' tried)',r.targets>0&&r.leaks===0,r.leaks+' leaked');
        check(tag+'no "Close" or "Done" text button',r.words.length===0,r.words.join(','));
        if(o.drawer){
          if(o.sub){check(tag+'a sub-page has a back arrow and no X',r.bk&&r.mxSub===0);}
          else check(tag+'the root drawer has its X',r.mxRoot===1);
        }else if(o.x)check(tag+'one X',r.xsVisible===1,r.xsVisible+' X buttons');
        if(o.confirm)check(tag+'a confirm: the pane bar\'s X, Cancel and a named action (0.111.0: the X is always there)',r.xsVisible===1&&await page.evaluate(()=>{const b=[...document.querySelectorAll('#endsheet .es-ft button')].filter(x=>x.getClientRects().length).map(x=>x.textContent.trim());return b.length===2&&b[0]==='Cancel'&&/^End /.test(b[1])}));
        check(tag+'focus is inside it',await until(page,sel=>document.querySelector(sel).contains(document.activeElement),o.sel,2000));
        await shot(page,'modal-'+label+'-'+o.n.replace(/[^a-z]+/gi,'-').toLowerCase()+'.png');
        // keyboard: Tab and Shift+Tab never leave it
        let out=0,seen=new Set();
        for(let i=0;i<24;i++){await page.keyboard.press(i<14?'Tab':'Shift+Tab');const j=await page.evaluate(sel=>{const ov=document.querySelector(sel),a=document.activeElement;return {in:ov.contains(a),d:a&&(a.id||a.className||a.tagName)+''}},o.sel);if(!j.in)out++;seen.add(j.d)}
        check(tag+'Tab and Shift+Tab stay inside (24 presses'+(o.own?', the palette moves its own selection with Tab':'')+')',out===0,out+' escaped');
        // a real tap or click over a feed row behind
        const pt=await page.evaluate(sel=>{const ov=document.querySelector(sel);const t=[...document.querySelectorAll('#feed li,#listb .srow')].find(e=>{const b=e.getBoundingClientRect();return b.width>5&&b.top>=0&&b.bottom<=innerHeight&&document.elementFromPoint(b.left+b.width/2,b.top+b.height/2)===ov});if(!t)return null;const b=t.getBoundingClientRect();return {x:b.left+b.width/2,y:b.top+b.height/2}},o.sel);
        if(pt&&!o.confirm&&!o.form){const s0=await state();await tap(pt.x,pt.y);await sleep(450);const s1=await state();
          check(tag+'a real '+(touch?'tap':'click')+' over a feed row behind does nothing there (no navigation, no terminal)',s1.url===s0.url&&s1.terms===s0.terms);
          // a click on the scrim closed it (unless it is a drawer's panel); reopen for the next steps
          if(s1.n===0){await page.evaluate(o=>{(new Function('return '+o))()()},o.open.toString());await until(page,s=>{const e=document.querySelector(s);return !!e&&!e.hidden&&window.boardModal.count()>=1},o.sel,4000);await sleep(400)}}
        // Esc closes it (only the top one), focus goes back
        await page.evaluate(()=>{const b=document.getElementById('home')||document.getElementById('menubtn');if(b)b.focus()});
        await page.evaluate(o=>{if(window.boardModal.count()===0)(new Function('return '+o))()()},o.open.toString());
        await until(page,s=>{const e=document.querySelector(s);return !!e&&!e.hidden&&window.boardModal.count()>=1},o.sel,4000);await sleep(300);
        await page.keyboard.press('Escape');await sleep(o.drawer?350:150);
        if(o.sub){ // Esc on a sub-page goes back to the list first
          check(tag+'Esc goes back one page, the drawer stays',await page.evaluate(()=>window.boardModal.count()===1&&!!document.querySelector('#menud .mnl:not([inert])')));
          await page.keyboard.press('Escape');await sleep(350)}
        const closed=await until(page,sel=>{const e=document.querySelector(sel);return (!e||e.hidden||getComputedStyle(e).display==='none')&&window.boardModal.count()===0},o.sel,3000);
        check(tag+'Esc closes it',closed);
        const after=await page.evaluate(()=>({lock:document.documentElement.classList.contains('bm-lock'),inert:[...document.body.children].filter(c=>c.inert).map(c=>c.id||c.className||c.tagName)}));
        check(tag+'then the page is live again (not inert, scroll lock off)',!after.lock&&after.inert.length===0,JSON.stringify(after));
        if(!o.drawer&&!o.confirm)check(tag+'focus returns to the opener',await until(page,()=>{const a=document.activeElement;return !!a&&(a.id==='home'||a.id==='menubtn')},null,1500),(await state()).ae);
        // the scrim
        if(!o.drawer||!touch){
          await page.evaluate(o=>{(new Function('return '+o))()()},o.open.toString());
          await until(page,s=>{const e=document.querySelector(s);return !!e&&!e.hidden&&window.boardModal.count()>=1},o.sel,4000);await sleep(450);
          const sp=await page.evaluate(sel=>{const ov=document.querySelector(sel),W=innerWidth,H=innerHeight;return [[4,4],[W-4,4],[4,H-4],[W-4,H-4]].map(p=>({x:p[0],y:p[1]})).find(p=>document.elementFromPoint(p.x,p.y)===ov)||null},o.sel);
          if(!sp&&touch&&/#usage/.test(o.sel))check(tag+'Usage is a full-screen page on a phone (no scrim to tap)',true);
          else if(!sp)check(tag+'a scrim point exists',false);
          else{
            if(o.form){await page.fill('.ctl-modal #ctl-id','typed-something');await tap(sp.x,sp.y);await sleep(300);
              check(tag+'a click outside does NOT close a form that has been typed in',await page.evaluate(()=>window.boardModal.count()===1));
              await page.fill('.ctl-modal #ctl-id','');}
            await tap(sp.x,sp.y);await sleep(o.drawer?400:250);
            const c=await page.evaluate(()=>window.boardModal.count()===0);
            if(o.confirm){check(tag+'a click outside does NOT close a confirm that names a destructive action',!c);await page.keyboard.press('Escape');await sleep(200)}
            else check(tag+'a click outside (the scrim) closes it',c);
            await page.evaluate(()=>{const a=document.querySelector('.ctl-modal');if(a)a.remove()});
          }
        }
        // the Back button: closes the top overlay only
        await page.evaluate(()=>{window.boardModal.count()&&window.boardModal.close(window.boardModal.top())});await sleep(300);
      }
      // two at once: the drawer, then the palette over it; Back and Esc each take only the top one
      await page.evaluate(()=>{window.boardMenu.open()});await sleep(500);
      await page.evaluate(()=>{window.boardPalette.open()});await sleep(400);
      check(label+': two overlays stack (drawer, then palette on top)',await page.evaluate(()=>window.boardModal.count()===2&&window.boardModal.top()===document.getElementById('pal')));
      check(label+': the drawer under the palette is inert too',await page.evaluate(()=>document.getElementById('menud').inert===true));
      await page.evaluate(()=>history.back());await sleep(500);
      check(label+': Back closes only the top one (the palette)',await page.evaluate(()=>window.boardModal.count()===1&&document.getElementById('pal').hidden&&!document.getElementById('menud').hidden));
      check(label+': ...and the drawer is live again',await page.evaluate(()=>document.getElementById('menud').inert!==true));
      await page.evaluate(()=>{window.boardPalette.open()});await sleep(400);
      await page.keyboard.press('Escape');await sleep(300);
      check(label+': Esc closes only the top one',await page.evaluate(()=>window.boardModal.count()===1&&!document.getElementById('menud').hidden));
      await page.keyboard.press('Escape');await sleep(500);
      check(label+': and the next Esc closes the drawer',await page.evaluate(()=>window.boardModal.count()===0));
      // Back out of a single overlay
      await page.evaluate(()=>window.boardKeys.open());await sleep(300);await page.evaluate(()=>history.back());await sleep(500);
      check(label+': the phone\'s Back closes an overlay',await page.evaluate(()=>window.boardModal.count()===0&&document.getElementById('keys').hidden));
      // the same through the X
      await page.evaluate(()=>window.boardKeys.open());await sleep(300);await page.click('#keys [data-bm-x]');await sleep(300);
      check(label+': its X closes it',await page.evaluate(()=>window.boardModal.count()===0&&document.getElementById('keys').hidden));
      check(label+': no page errors',errs.length===0,errs.join(' | '));
      await ctx.close();
    }
  }finally{await browser.close();try{srv.kill('SIGKILL')}catch(e){}}
  console.log(fails?'\nFAILED: '+fails:'\nall passed');process.exit(fails?1:0);
})();
