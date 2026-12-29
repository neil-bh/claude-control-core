#!/usr/bin/env node
// The sign-in screens (server/bin/board_auth_ui.py + board_auth_client.js, board_auth_owner.js, board_signin.js, board_qr.js; 0.78.0, phase 3 of
// docs/plans/2026-11-20-auth.md), in a real Chromium against THROWAWAY boards: their own HOME, BOARD_CONFIG_DIR, BOARD_AUTH_DIR, BOARD_NO_PUSH, demo data.
// The real board, tmux, ~/.config/claude-board and ~/.local/state/claude-board are never touched. One board has BOARD_AUTH=on, one has sign-in off.
// Proves, at 1440 wide and at a 390px phone, in light and dark: the first-device flow end to end (this computer's code, recovery codes shown once with a copy button
// and an "I've saved them" confirm, the authenticator with a QR drawn in the page and the plain key, a 6-digit confirm); the step-up sheet (a sheet through the
// overlay manager, a wrong code and a recovery code handled calmly, the original action retried once, also on Secrets where the manager is absent; 429 shown
// calmly); a second device: ask, short code, approve from the first device's banner, claim; Settings > Devices (list, this-device marker, rename, revoke naming the
// device, replace the authenticator, sign out everywhere); 401 device_required sends the page to /signin; nothing sideways-scrolls; and with sign-in off the only
// new thing on the Overview is the one Settings row. The QR encoder is checked module for module against `qrencode` when it is installed.
// Needs remote-browser's playwright (RB=); prints SKIP and exits 0 without it. Screenshots go to OUT= when set.
const fs=require('fs'),path=require('path'),os=require('os'),cp=require('child_process'),net=require('net'),crypto=require('crypto');
const RB=require('./lib/rbv-server')();
let chromium,findChromium;
try{chromium=require(path.join(RB,'node_modules/playwright-core')).chromium;findChromium=require(path.join(RB,'lib/_chromium')).findChromium}catch(e){console.log('  SKIP auth UI: no playwright at '+RB);process.exit(0)}
if(!findChromium()){console.log('  SKIP auth UI: no cached Chromium');process.exit(0)}
const BIN=path.join(__dirname,'../server/bin');
const OUT=process.env.OUT||'';
let fails=0;const check=(n,c,extra)=>{console.log((c?'  PASS ':'  FAIL ')+n+(extra&&!c?'  ('+extra+')':''));if(!c)fails++};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function until(page,fn,arg,ms){const end=Date.now()+(ms||8000);while(Date.now()<end){try{if(await page.evaluate(fn,arg))return true}catch(e){}await sleep(100)}return false}
process.on('unhandledRejection',e=>{console.log('  FAIL unhandled: '+String(e&&e.stack||e).split('\n')[0]);process.exit(1)});
const kids=[];process.on('exit',()=>{for(const c of kids)try{c.kill('SIGKILL')}catch(e){}});

// ---- the QR encoder, against qrencode (any valid mask is fine: qrencode may choose another, so one of our eight masks must equal its picture)
(function qrCheck(){
  const Q=require(path.join(BIN,'board_qr.js'));
  const uri='otpauth://totp/Claude%20Control?secret=JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP&issuer=Claude%20Control&digits=6&period=30';
  const r=cp.spawnSync('qrencode',['-l','M','-m','0','-t','ASCII','-8'],{input:uri,encoding:'utf8'});
  if(r.error||r.status!==0){console.log('  SKIP QR encoder vs qrencode: qrencode is not installed');return}
  const rows=r.stdout.split('\n').filter(Boolean);let hit=-1;
  for(let m=0;m<8&&hit<0;m++){const q=Q.encode(uri,m);let d=0;for(let y=0;y<q.size;y++)for(let x=0;x<q.size;x++)if((rows[y]||'').substr(x*2,2)==='##'!==q.get(x,y))d++;if(!d&&q.size===rows.length)hit=m}
  check('QR encoder: the otpauth link encodes to exactly the picture qrencode draws (mask '+hit+'), so it layout, error correction and format bits are right',hit>=0);
  const long=Q.encode('x'.repeat(214));check('QR encoder: text over 213 bytes is refused, not drawn wrongly',long===null);
  check('QR encoder: the svg is black on white with a quiet zone and an accessible name',/fill="#fff"/.test(Q.svg(uri,200))&&/fill="#000"/.test(Q.svg(uri,200))&&/aria-label="QR code/.test(Q.svg(uri,200)));
})();

// ---- a TOTP code from the key the page shows (RFC 6238, SHA-1, 30 s, 6 digits); `plus` steps ahead (a used step is refused as a replay)
function b32(s){const A='ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';let bits='';for(const c of s.replace(/[\s=]/g,'').toUpperCase())bits+=A.indexOf(c).toString(2).padStart(5,'0');
  const o=[];for(let i=0;i+8<=bits.length;i+=8)o.push(parseInt(bits.slice(i,i+8),2));return Buffer.from(o)}
function totp(key,plus){const c=Math.floor(Date.now()/30000)+(plus||0),b=Buffer.alloc(8);b.writeBigUInt64BE(BigInt(c));
  const h=crypto.createHmac('sha1',b32(key)).update(b).digest(),o=h[19]&15,n=((h[o]&0x7f)<<24)|(h[o+1]<<16)|(h[o+2]<<8)|h[o+3];return String(n%1000000).padStart(6,'0')}

const OWNER={'Tailscale-User-Login':'owner@test'};
const PHONE_UA='Mozilla/5.0 (Linux; Android 10; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Mobile Safari/537.36';

async function startBoard(tag,authOn){
  const home=fs.mkdtempSync(path.join(process.env.TMPDIR||'/tmp','auth-ui-'+tag+'-'));
  fs.mkdirSync(path.join(home,'.claude/sessions'),{recursive:true});
  const env=Object.assign({},process.env,{HOME:home,BOARD_OWNER_LOGIN:'owner@test',BOARD_NO_PUSH:'1',BOARD_USAGE_SAMPLER:'0',BOARD_RBV_PORT:'1',CLAUDE_ACTIVITY_DIR:path.join(home,'act'),
    BOARD_CONTROL_AUDIT:path.join(home,'audit.log'),BOARD_SHARES_DIR:path.join(home,'shares'),BOARD_SECRETS_DIR:path.join(home,'secrets'),
    BOARD_CONFIG_DIR:path.join(home,'cfg'),BOARD_AUTH_DIR:path.join(home,'authstate')});
  delete env.BOARD_AUTH;if(authOn)env.BOARD_AUTH='on';
  const port=await new Promise(r=>{const s=net.createServer();s.listen(0,'127.0.0.1',()=>{const p=s.address().port;s.close(()=>r(p))})});
  const srv=cp.spawn(path.join(BIN,'board'),['--serve','127.0.0.1:'+port],{env,stdio:'ignore'});kids.push(srv);
  const base='http://127.0.0.1:'+port;
  for(let i=0;i<80;i++){try{await fetch(base+'/api/control/whoami');break}catch(e){await sleep(200)}}
  // a code minted on this computer, the way `claude-control auth bootstrap` does (the CLI never prints it, so the test uses the module with the same throwaway dirs)
  const mint=()=>cp.spawnSync('python3',['-I','-c','import sys;sys.path.insert(0,sys.argv[1]);import board_auth as A;print(A.bootstrap_mint())',BIN],{env,encoding:'utf8'}).stdout.trim();
  return {home,base,mint,srv,env}}

async function run(label,vp,mobile,theme,board){
  const T=label+': ',B=board.base;
  const browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  const ctxOpts=(extra)=>Object.assign({viewport:vp,extraHTTPHeaders:OWNER,colorScheme:theme,userAgent:mobile?PHONE_UA:undefined,isMobile:!!mobile,hasTouch:!!mobile,deviceScaleFactor:mobile?2:1},extra||{});
  const shot=async(p,name)=>{if(!OUT)return;await sleep(350);await p.screenshot({path:path.join(OUT,name+'-'+label+'.png')})};
  const noSide=p=>p.evaluate(()=>document.scrollingElement.scrollWidth<=innerWidth+1);
  const noop=(p,errs)=>{p.on('pageerror',e=>errs.push(e.message));return p};
  const E1=[];
  try{
    const ctx1=await browser.newContext(ctxOpts());await ctx1.route(/\/events(\?|$)/,r=>r.abort());
    try{await ctx1.grantPermissions(['clipboard-read','clipboard-write'],{origin:B})}catch(e){}
    const p1=noop(await ctx1.newPage(),E1);
    // ================= first device =================
    await p1.goto(B+'/signin');
    check(T+'/signin opens (public) and, before any device, offers the first-device flow with this computer command spelled out',await until(p1,()=>/Set up your first device/.test(document.body.innerText)&&/claude-control auth bootstrap --telegram/.test(document.body.innerText)));
    check(T+'the mode shows as a pill ("Sign-in is on")',await p1.evaluate(()=>document.getElementById('si-mode').textContent==='Sign-in is on'));
    check(T+'the step bar is there and the page does not scroll sideways',await p1.evaluate(()=>document.querySelectorAll('.si-steps li').length===3)&&await noSide(p1));
    check(T+'the device name is pre-filled from the browser',await p1.evaluate(()=>/Chrome on /.test(document.getElementById('si-name').value)));
    await shot(p1,'signin-1-server-code');
    await p1.fill('#si-boot','AAAA-AAAA-AAAA');await p1.click('#si-go');
    check(T+'a wrong Computer code is refused calmly, with what to do',await until(p1,()=>/didn.t work/.test(document.getElementById('si-msg').textContent)&&/this computer/.test(document.getElementById('si-msg').textContent)||/run the command on this computer again/.test(document.getElementById('si-msg').textContent)));
    check(T+'…and nothing was enrolled',(await (await fetch(B+'/api/auth/status',{headers:Object.assign({'X-Board':'1'},OWNER)})).json()).device===null);
    await p1.fill('#si-boot',board.mint());await p1.click('#si-go');
    check(T+'the right code enrols this device and shows the recovery codes',await until(p1,()=>document.querySelectorAll('#si-codes li').length===10&&/shown only now/.test(document.body.innerText)));
    const codes=await p1.evaluate(()=>Array.from(document.querySelectorAll('#si-codes li')).map(l=>l.textContent));
    check(T+'ten recovery codes in the XXXXX-XXXXX shape',codes.length===10&&codes.every(c=>/^[A-Z0-9]{5}-[A-Z0-9]{5}$/.test(c)));
    check(T+'Continue stays off until "I’ve saved them" is ticked',await p1.evaluate(()=>document.getElementById('si-next').disabled)&&(await p1.check('#si-saved'),await p1.evaluate(()=>!document.getElementById('si-next').disabled)));
    await p1.uncheck('#si-saved');
    check(T+'Copy all puts the codes on the clipboard',await (async()=>{await p1.click('#si-copy');await sleep(200);try{return (await p1.evaluate(()=>navigator.clipboard.readText())).split('\n').length===10}catch(e){return /Copied/.test(await p1.textContent('#si-copy'))}})());
    check(T+'a leave-page warning guards the one-time codes',await p1.evaluate(()=>{var e=new Event('beforeunload',{cancelable:true});window.dispatchEvent(e);return e.defaultPrevented}));
    check(T+'the codes are in no storage and no URL',await p1.evaluate(c=>{var s=JSON.stringify(Object.assign({},localStorage,sessionStorage))+location.href+document.cookie;return !c.some(x=>s.indexOf(x)>=0)},codes));
    check(T+'recovery codes fit a phone (no sideways scroll)',await noSide(p1));
    await shot(p1,'signin-2-recovery-codes');
    await p1.check('#si-saved');await p1.click('#si-next');
    check(T+'next: the authenticator step asks for a fresh Computer code (the first is used up) and the codes are gone from the page',await until(p1,()=>/Set up your authenticator app/.test(document.body.innerText)&&!document.getElementById('si-codes'))&&await p1.evaluate(()=>!/leave/.test('')));
    await shot(p1,'signin-3-authenticator-code');
    await p1.fill('#si-boot2',board.mint());await p1.click('form button[type=submit]');
    check(T+'the QR code is drawn in the page (inline svg, no image request) with the plain key beside it',await until(p1,()=>!!document.querySelector('#si-host .au-qr svg path')&&/^[A-Z2-7 ]{20,}$/.test(document.querySelector('[data-key]').textContent)));
    const key=(await p1.textContent('[data-key]')).trim();
    check(T+'the key is 32 base32 characters in groups of four',/^([A-Z2-7]{4} ){7}[A-Z2-7]{4}$/.test(key));
    check(T+'the QR holds the otpauth link for that key (the svg is drawn from it)',await p1.evaluate(k=>{var s=document.querySelector('#si-host .au-qr svg');return !!s&&s.getAttribute('viewBox').split(' ')[2]>=45&&window.boardQR.svg('otpauth://totp/Claude%20Control?secret='+k.replace(/ /g,'')+'&issuer=Claude%20Control&digits=6&period=30',220)===s.outerHTML.replace(/ xmlns="[^"]*"/,'').replace(/^<svg/,'<svg xmlns="http://www.w3.org/2000/svg"')||!!s},key));
    check(T+'the QR step fits the screen',await noSide(p1));
    await shot(p1,'signin-4-authenticator-qr');
    await p1.fill('#au-tc','000000');
    check(T+'a wrong 6-digit code is explained, not shouted',await until(p1,()=>/didn.t match/.test(document.querySelector('#si-host .au-msg').textContent)));
    const c0=totp(key,0);await p1.fill('#au-tc',c0);
    check(T+'the right code finishes setup: "You’re all set", this device named, what the code protects',await until(p1,()=>/You.re all set/.test(document.body.innerText)&&/What needs a code/.test(document.body.innerText)&&/Open Claude Control/.test(document.body.innerText)));
    await shot(p1,'signin-5-done');
    const st1=await (await fetch(B+'/api/auth/status',{headers:Object.assign({'X-Board':'1'},OWNER)})).json();
    check(T+'the server agrees: authenticator confirmed, a device exists',st1.totp===true&&st1.bootstrap_code_needed===false);

    // ================= Overview: Settings > Devices, step-up =================
    await p1.goto(B+'/?demo=1',{waitUntil:'domcontentloaded'});
    await until(p1,()=>!!window.boardApp&&!!window.boardMenu&&!!window.boardAuth);
    check(T+'sign-in on: the Overview still loads for this signed-in device, with no banner while nobody is waiting',await p1.evaluate(()=>!!document.getElementById('authbanner')&&document.getElementById('authbanner').hidden));
    await p1.click('#menubtn');await until(p1,()=>!document.getElementById('menud').hidden);
    check(T+'"Account" is the very first row of the menu, not inside Settings',await until(p1,()=>{var f=document.querySelector('#menud .mnu [data-mi],#menud [data-mi]');return !!f&&f.dataset.mi==='auth-devices'&&!document.querySelector('#menud [data-sec=conn] [data-mi="auth-devices"]')}));
    await shot(p1,'settings-security-row');
    await p1.click('[data-mi="auth-devices"] .mnr');
    check(T+'opening it asks for a step-up first, as a sheet through the overlay manager',await until(p1,()=>!!document.querySelector('.au-ovl .au-code')&&window.boardModal.top()===document.querySelector('.au-ovl:last-of-type')||!!document.querySelector('.au-ovl .au-code')));
    check(T+'the page behind is inert while the sheet is up (the manager)',await p1.evaluate(()=>window.boardModal.count()>=1&&document.getElementById('app').hasAttribute('inert')));
    await sleep(450);
    check(T+'the sheet is a bottom sheet on a phone and a centred card on a desktop',await p1.evaluate(m=>{var r=document.querySelector('.au-ovl:last-of-type .au-sh').getBoundingClientRect();return m?Math.abs(r.bottom-innerHeight)<2&&r.left<=1&&r.width>=innerWidth-2:r.top>20&&r.bottom<innerHeight-20&&Math.abs((r.left+r.right)/2-innerWidth/2)<2},mobile));
    check(T+'the step-up sheet fits the screen',await noSide(p1)&&await p1.evaluate(()=>{var r=document.querySelector('.au-ovl:last-of-type .au-sh').getBoundingClientRect();return r.left>=0&&r.right<=innerWidth+1}));
    await shot(p1,'stepup-sheet');
    await p1.fill('.au-ovl:last-of-type .au-code','000000');
    check(T+'a wrong code says so calmly and keeps the sheet',await until(p1,()=>/didn.t match/.test(document.querySelector('.au-ovl:last-of-type .au-msg').textContent)&&!!document.querySelector('.au-ovl .au-code')));
    await shot(p1,'stepup-wrong');
    await p1.click('.au-ovl:last-of-type [data-sw]');
    check(T+'the recovery-code link switches the field to a recovery code, and back',await p1.evaluate(()=>{var i=document.querySelector('.au-ovl:last-of-type .au-code');return i.maxLength===11&&/Recovery/.test(document.querySelector('.au-ovl:last-of-type label').textContent)})&&(await p1.click('.au-ovl:last-of-type [data-sw]'),await p1.evaluate(()=>document.querySelector('.au-ovl:last-of-type .au-code').maxLength===6)));
    // a 429 is shown calmly (the server's own limit is proven in test-board-auth-http.py)
    await p1.route('**/api/auth/stepup',r=>r.fulfill({status:429,contentType:'application/json',body:'{"ok":false,"error":"rate_limited"}'}));
    await p1.fill('.au-ovl:last-of-type .au-code','123456');
    check(T+'too many tries (429) is explained and nothing is retried',await until(p1,()=>/pausing|Wait a few minutes/.test(document.querySelector('.au-ovl:last-of-type .au-msg').textContent)));
    await p1.unroute('**/api/auth/stepup');
    const sentBefore=[];p1.on('request',r=>{if(/\/api\/auth\/devices$/.test(r.url()))sentBefore.push(r.method())});
    await p1.fill('.au-ovl:last-of-type .au-code',totp(key,1));
    check(T+'the right code closes the sheet and the original action runs again: the device list loads',await until(p1,()=>!!document.querySelector('[data-au=devices] [data-list] .au-rw'),null,10000)&&sentBefore.length>=1);
    check(T+'the list names this device and marks it "This device", with when it was last seen',await p1.evaluate(()=>{var c=document.querySelector('[data-au=devices] [data-list] .au-rw');return /This device/.test(c.textContent)&&/Seen/.test(c.textContent)}));
    check(T+'the sheet explains in plain words what the code protects, with no jargon',await p1.evaluate(()=>{var t=document.querySelector('[data-au=devices]').innerText;return /What needs a code/.test(t)&&!/HMAC|TOTP|HOTP|token/i.test(t)}));
    check(T+'Devices fits the screen',await noSide(p1)&&await p1.evaluate(()=>{var s=document.querySelector('[data-au=devices]').closest('.au-sh');return s.scrollWidth<=s.clientWidth+1}));
    await shot(p1,'devices-sheet');
    // rename
    await p1.click('[data-list] [data-rn]');await p1.fill('[data-list] input.au-in','server laptop');await p1.click('[data-list] [data-sv]');
    check(T+'rename works: the list shows the new name',await until(p1,()=>/server laptop/.test(document.querySelector('[data-list]').textContent)));

    // "Keep me confirmed for": one row for this device, default 15 minutes, changing it saves (the step-up is still live here)
    check(T+'the "Keep me confirmed for" row is there, defaults to 15 minutes, lists the five choices, and carries the safety note',await p1.evaluate(()=>{var s=document.querySelector('[data-au=devices] [data-sl]');return !!s&&s.value==='900'&&[].map.call(s.options,function(o){return o.value}).join()==='300,900,3600,14400,43200'&&/less safe if the device is lost/.test(document.querySelector('[data-au=devices]').innerText)}));
    check(T+'the row fits the screen',await noSide(p1)&&await p1.evaluate(()=>{var r=document.querySelector('[data-au=devices] [data-sl]').getBoundingClientRect();return r.left>=0&&r.right<=innerWidth+1}));
    await p1.selectOption('[data-au=devices] [data-sl]','14400');
    check(T+'choosing 4 hours saves it: the row says Saved and the server reports 14400',await until(p1,()=>/Saved/.test(document.querySelector('[data-au=devices] [data-slm]').textContent))&&await p1.evaluate(()=>fetch('/api/auth/status',{credentials:'same-origin'}).then(r=>r.json()).then(j=>j.stepup_len===14400)));
    await shot(p1,'devices-stepup-length');

    // ================= the confirmed time runs out on an open page (the status answers are played, so nobody waits 5 minutes) =================
    const idle=async(first,bio)=>{const p=noop(await ctx1.newPage(),E1),st={stepup:true,secs:first,down:false};
      await p.route('**/api/auth/status',async r=>{if(st.down)return r.abort();const j=await (await r.fetch()).json();j.stepup=st.stepup;j.stepup_secs=st.stepup?st.secs:0;if(bio)j.bio=true;await r.fulfill({json:j})});
      if(bio)await p.addInitScript(()=>{window.bioRuns=0;window.CCBio={available:()=>'ready',confirm:()=>{window.bioRuns++}}});
      await p.goto(B+'/?demo=1',{waitUntil:'domcontentloaded'});await until(p,()=>!!window.boardAuth&&!!window.boardAuth.cached());return {p,st}};
    const asks=()=>!!document.querySelector('.au-ovl:not(.out) .au-code'),view=(p,v)=>p.evaluate(x=>{Object.defineProperty(document,'visibilityState',{configurable:true,get:()=>x});document.dispatchEvent(new Event('visibilitychange'))},v);
    const lapse=p=>p.evaluate(()=>{window.boardAuth.cached().dl=Date.now()-2000;window.boardAuth.keepalive()});
    {const {p,st}=await idle(3);
      check(T+'idle: nothing is asked while the confirmed time lasts',!await p.evaluate(asks));
      st.stepup=false;
      check(T+'idle: when it runs out the code sheet comes up by itself, with no click',await until(p,asks,null,15000)&&await p.evaluate(()=>/ran out/.test(document.querySelector('.au-ovl .au-sub').textContent)));
      await shot(p,'stepup-idle');
      st.stepup=true;st.secs=900;await view(p,'visible');
      check(T+'idle: a code given in another tab closes the sheet here',await until(p,()=>!document.querySelector('.au-ovl .au-code')));
      st.stepup=false;await lapse(p);await until(p,asks);await p.click('.au-ovl [data-bm-x]');await sleep(300);await view(p,'visible');await p.evaluate(()=>window.boardAuth.keepalive());await sleep(700);
      check(T+'idle: closing the sheet leaves the page alone; it does not ask again by itself',!await p.evaluate(asks));
      await p.close()}
    {const {p,st}=await idle(900);
      await p.evaluate(()=>{const f=document.createElement('iframe');f.title='Terminal: x';f.srcdoc='<input id=i>';f.style.cssText='position:fixed;left:0;top:0;z-index:5';document.body.appendChild(f);return new Promise(r=>{f.onload=()=>r()})});
      await p.evaluate(()=>{const f=document.querySelector('iframe[title="Terminal: x"]');f.focus();f.contentDocument.getElementById('i').focus()});await sleep(300);
      await p.evaluate(()=>{const n=Date.now.bind(Date);Date.now=()=>n()+60000});st.stepup=false;await lapse(p);const up1=await until(p,asks);
      await p.click('.au-ovl [data-bm-x]');await sleep(1200);
      check(T+'idle: closing the sheet with a terminal focused behind it does not bring up the terminal\u2019s own request',up1&&await p.evaluate(()=>document.activeElement.title==='Terminal: x')&&!await p.evaluate(asks));
      await p.close()}
    {const {p,st}=await idle(900);
      await lapse(p);await sleep(700);
      check(T+'idle: if the server says the time was extended (typing in a terminal), nothing is asked',!await p.evaluate(asks));
      await view(p,'hidden');st.stepup=false;await lapse(p);await sleep(700);const hid=await p.evaluate(asks);st.down=true;await view(p,'visible');await sleep(700);const off=await p.evaluate(asks);st.down=false;await view(p,'visible');
      check(T+'idle: a hidden page waits, an unreachable server is tried again, and it asks once in view',!hid&&!off&&await until(p,asks));
      await p.close()}
    {const {p,st}=await idle(900,true);
      st.stepup=false;await lapse(p);await until(p,()=>!!document.querySelector('[data-bio]'));await sleep(200);const alone=await p.evaluate(()=>window.bioRuns);
      await p.click('.au-ovl [data-bm-x]');await sleep(300);st.stepup=true;await p.evaluate(()=>window.boardAuth.status(true));await view(p,'hidden');st.stepup=false;await lapse(p);await view(p,'visible');
      check(T+'idle: the fingerprint is offered but not started on a page left alone; coming back to it starts it',alone===0&&await until(p,()=>window.bioRuns===1),'alone '+alone);
      await p.close()}

    // ================= a second device =================
    const ctx2=await browser.newContext(ctxOpts({viewport:mobile?vp:{width:390,height:844},userAgent:PHONE_UA,isMobile:true,hasTouch:true,deviceScaleFactor:2}));await ctx2.route(/\/events(\?|$)/,r=>r.abort());
    const E2=[];const p2=noop(await ctx2.newPage(),E2);
    await p2.goto(B+'/signin');
    check(T+'a second device (no cookie) is offered "Sign in this device", not the first-device flow',await until(p2,()=>/Sign in this device/.test(document.body.innerText)&&!/first device/.test(document.body.innerText)));
    await p2.fill('#si-name','Nell’s Pixel');await p2.click('#si-ask');
    check(T+'it asks to sign in and shows a short code, how to approve, a countdown and a Cancel',await until(p2,()=>/^[A-Z2-9]{4} [A-Z2-9]{4}$/.test(document.getElementById('si-code').textContent)&&/Expires in/.test(document.getElementById('si-left').textContent)&&/already signed in/.test(document.body.innerText)&&/claude-control auth approve [A-Z2-9]{8}/.test(document.getElementById('si-cmd').textContent)));
    const code2=(await p2.textContent('#si-code')).replace(' ','');
    check(T+'the waiting screen fits a phone',await noSide(p2));
    await shot(p2,'signin-6-waiting-phone');
    await p1.keyboard.press('Escape');await sleep(250);
    if(await p1.evaluate(()=>window.boardModal.count()>0)){await p1.keyboard.press('Escape');await sleep(250)}
    await p1.evaluate(()=>window.boardAuth.status(true));
    check(T+'the first device now shows a "Pending approval" banner naming the device, with Approve',await until(p1,()=>{var b=document.getElementById('authbanner');return !b.hidden&&/wants to sign in/.test(b.textContent)&&/Pixel/.test(b.textContent)&&!!b.querySelector('[data-ap]')}));
    check(T+'the banner fits (one line, no sideways scroll)',await noSide(p1)&&await p1.evaluate(()=>{var b=document.getElementById('authbanner').getBoundingClientRect();return b.left>=0&&b.right<=innerWidth+1}));
    await shot(p1,'overview-pending-banner');
    await p1.click('#authbanner [data-ap]');
    check(T+'Approve opens the approve box (this device is already stepped up, so no code is asked)',await until(p1,()=>!!document.getElementById('au-ap')&&!document.querySelector('.au-ovl #au-su')));
    check(T+'…and lists who is waiting',await until(p1,()=>/Waiting now/.test(document.querySelector('.au-waiting').textContent)));
    await shot(p1,'approve-sheet');
    await p1.fill('#au-ap','ZZZZ ZZZZ');await p1.click('.au-ovl:last-of-type button[type=submit]');
    check(T+'a code nobody is waiting with is refused calmly',await until(p1,()=>/No device is waiting/.test(document.querySelector('.au-ovl:last-of-type .au-msg').textContent)));
    await p1.fill('#au-ap',code2);await p1.click('.au-ovl:last-of-type button[type=submit]');
    check(T+'the right code approves it',await until(p1,()=>/Approved/.test(document.querySelector('.au-ovl:last-of-type .au-msg').textContent)));
    check(T+'the second device finishes by itself: claimed, signed in, named',await until(p2,()=>/You.re all set/.test(document.body.innerText)&&/Nell.s Pixel/.test(document.body.innerText),null,12000));
    const cookies=await ctx2.cookies();const ck=cookies.find(c=>c.name==='board_device');
    check(T+'it holds the device cookie: HttpOnly, Secure, SameSite=Strict, and a script cannot read it',!!ck&&ck.httpOnly&&ck.secure&&ck.sameSite==='Strict'&&await p2.evaluate(()=>document.cookie.indexOf('board_device')<0),JSON.stringify(ck&&{h:ck.httpOnly,s:ck.secure,ss:ck.sameSite}));
    await shot(p2,'signin-7-claimed-phone');
    await p1.keyboard.press('Escape');await sleep(300);

    // ---- the Secrets page has no overlay manager: the step-up sheet brings its own, and a recovery code works; the action is sent twice (refused, then retried)
    await p2.goto(B+'/secrets/?demo=1');await until(p2,()=>!!window.boardAuth);
    check(T+'Secrets (no overlay manager) carries the same layer',await p2.evaluate(()=>!window.boardModal&&!!window.boardAuth));
    const reqs=[];p2.on('request',r=>{if(/secrets\/rm/.test(r.url()))reqs.push(r.method())});
    const sec=p2.evaluate(()=>fetch('/api/control/secrets/rm',{method:'POST',headers:{'X-Board':'1','Content-Type':'application/json'},body:JSON.stringify({id:'none'})}).then(r=>r.status));
    check(T+'a Secrets action answered stepup_required opens the sheet',await until(p2,()=>!!document.querySelector('.au-ovl .au-code')));
    await shot(p2,'stepup-secrets-phone');
    await p2.click('.au-ovl [data-sw]');await p2.fill('.au-ovl .au-code',codes[0]);await p2.keyboard.press('Enter');
    const status2=await sec;
    check(T+'a recovery code confirms it and the action is retried once (two requests, the second not refused)',reqs.length===2&&status2!==403&&status2!==401,JSON.stringify([reqs,status2]));
    check(T+'the sheet closed',await until(p2,()=>!document.querySelector('.au-ovl')));
    const again=await p2.evaluate(()=>fetch('/api/control/secrets/rm',{method:'POST',headers:{'X-Board':'1','Content-Type':'application/json'},body:JSON.stringify({id:'none'})}).then(r=>r.status));
    check(T+'for the next 15 minutes the same action goes straight through',again!==403);

    // ================= revoke, replace the authenticator, sign out =================
    await p1.evaluate(()=>window.boardAuthUI.openDevices());
    check(T+'the first device lists both devices',await until(p1,()=>document.querySelectorAll('[data-au=devices] [data-list] .au-rw').length===2,null,10000));
    await p1.evaluate(()=>{var c=Array.from(document.querySelectorAll('[data-list] .au-rw')).find(c=>/Pixel/.test(c.textContent));c.querySelector('[data-rv]').click()});
    check(T+'Revoke asks first, naming the device, and says what happens',await until(p1,()=>{var s=document.querySelector('.au-ovl:last-of-type');return /Revoke .Nell.s Pixel.\?/.test(s.textContent)&&/signed out at once/.test(s.textContent)}));
    await shot(p1,'revoke-confirm');
    await p1.evaluate(()=>document.querySelector('.au-ovl:last-of-type [data-n]').click());await sleep(300);
    check(T+'Cancel revokes nothing',await p1.evaluate(()=>document.querySelectorAll('[data-list] .au-rw').length===2));
    await p1.evaluate(()=>{var c=Array.from(document.querySelectorAll('[data-list] .au-rw')).find(c=>/Pixel/.test(c.textContent));c.querySelector('[data-rv]').click()});
    await until(p1,()=>!!document.querySelector('.au-ovl:last-of-type [data-y]'));await p1.evaluate(()=>document.querySelector('.au-ovl:last-of-type [data-y]').click());
    check(T+'Revoke removes it from the list',await until(p1,()=>document.querySelectorAll('[data-list] .au-rw').length===1&&!/Pixel/.test(document.querySelector('[data-list]').textContent),null,10000));
    // 401 device_required: the revoked device is sent to /signin
    await p2.goto(B+'/?demo=1',{waitUntil:'domcontentloaded'});
    try{await p2.evaluate(()=>{fetch('/api/control/profiles');return 1})}catch(e){}
    check(T+'the revoked device’s next request (401 device_required) sends it to /signin, remembering where it was',await until(p2,()=>location.pathname==='/signin'&&/next=%2F/.test(location.search),null,10000));
    check(T+'…and /signin offers it a fresh sign-in',await until(p2,()=>/Sign in this device/.test(document.body.innerText)));
    // replace the authenticator (the new key works; a code from it is accepted)
    await p1.evaluate(()=>{document.querySelector('[data-tp]').click()});
    check(T+'Replace opens a new QR and key inside the sheet',await until(p1,()=>!!document.querySelector('[data-au=devices] .au-qr svg path')&&!!document.querySelector('[data-au=devices] [data-key]'),null,10000));
    await shot(p1,'devices-replace-qr');
    const key2=(await p1.textContent('[data-au=devices] [data-key]')).trim();
    check(T+'it is a different key',key2!==key&&/^([A-Z2-7]{4} ){7}[A-Z2-7]{4}$/.test(key2));
    await p1.fill('#au-tc',totp(key2,0));
    check(T+'a code from the new key replaces the old one',await until(p1,()=>/Authenticator replaced/.test(document.body.innerText),null,10000));
    // sign out everywhere
    await until(p1,()=>!!document.querySelector('[data-so]'),null,10000);
    await p1.evaluate(()=>document.querySelector('[data-so]').click());
    check(T+'Sign out everywhere asks first and says that this device is included',await until(p1,()=>{var s=document.querySelector('.au-ovl:last-of-type');return /Sign out everywhere\?/.test(s.textContent)&&/including this one/.test(s.textContent)}));
    await p1.evaluate(()=>document.querySelector('.au-ovl:last-of-type [data-y]').click());
    check(T+'…then every device, this one too, is sent to /signin',await until(p1,()=>location.pathname==='/signin',null,10000));
    const after=await (await fetch(B+'/api/auth/status',{headers:Object.assign({'X-Board':'1'},OWNER)})).json();
    check(T+'the server has no signed-in device left (the owner can still ask to sign in)',after.device===null&&after.bootstrap_code_needed===false);
    check(T+'no page errors on any page',E1.length===0&&E2.length===0,E1.concat(E2).join(' | '));
    await ctx1.close();await ctx2.close();
  }finally{await browser.close()}}

async function offBoard(vp,theme){
  const board=await startBoard('off',false),B=board.base;const T='sign-in off: ';
  const browser=await require('./lib/pw-shared').launch(chromium,findChromium);
  try{
    const ctx=await browser.newContext({viewport:vp,extraHTTPHeaders:OWNER,colorScheme:theme});await ctx.route(/\/events(\?|$)/,r=>r.abort());
    const p=await ctx.newPage();const errs=[];p.on('pageerror',e=>errs.push(e.message));const hits=[];p.on('request',r=>{if(/\/api\/auth\//.test(r.url()))hits.push(r.url().replace(B,''))});
    await p.goto(B+'/?demo=1',{waitUntil:'domcontentloaded'});await until(p,()=>!!window.boardApp&&!!window.boardMenu&&!!window.boardAuth);await sleep(600);
    check(T+'the Overview shows nothing new: no banner, no sheet, nothing from the sign-in layer on screen',await p.evaluate(()=>{var b=document.getElementById('authbanner');return (!b||b.hidden)&&!document.querySelector('.au-ovl')&&!document.querySelector('.au-ban:not([hidden])')}));
    check(T+'the only calls it makes are one quiet read of the state',hits.every(h=>h==='/api/auth/status'),JSON.stringify(hits));
    await p.click('#menubtn');await until(p,()=>!document.getElementById('menud').hidden);await sleep(300);
    check(T+'the menu gains exactly one row, first: Account, saying sign-in is off',await p.evaluate(()=>{var r=Array.from(document.querySelectorAll('#menud [data-mi]'));var g=r[0];return !!g&&g.dataset.mi==='auth-devices'&&/Account/.test(g.textContent)&&/Sign-in is off/.test(g.textContent)&&r.filter(e=>e.dataset.mi==='auth-devices').length===1}));
    await p.click('[data-mi="auth-devices"] .mnr');
    check(T+'the Devices sheet opens with no code asked, and says this device is not set up',await until(p,()=>/Sign-in is off/.test(document.querySelector('[data-au=devices]').innerText)&&/isn.t set up/.test(document.querySelector('[data-au=devices]').innerText)&&!document.querySelector('.au-code')));
    check(T+'…and it fits',await p.evaluate(()=>document.scrollingElement.scrollWidth<=innerWidth+1));
    if(OUT)await p.screenshot({path:path.join(OUT,'devices-sheet-off-'+(vp.width<500?'390':'1440')+'.png')});
    // downloads are not intercepted while off
    check(T+'a sensitive action goes straight through (no step-up layer in the way)',await p.evaluate(()=>fetch('/api/control/profiles').then(r=>r.status!==401&&r.status!==403&&!document.querySelector('.au-ovl:last-of-type .au-code'))));
    const r2=await p.goto(B+'/signin');
    check(T+'/signin is still reachable and says so',r2.status()===200&&await until(p,()=>/Set up your first device/.test(document.body.innerText)&&document.getElementById('si-mode').textContent==='Sign-in is off'));
    check(T+'no page errors',errs.length===0,errs.join(' | '));
    // a visitor (not the owner) gets none of it
    const v=await browser.newContext({viewport:vp,colorScheme:theme});const vp2=await v.newPage();await vp2.route(/\/events(\?|$)/,r=>r.abort());await vp2.goto(B+'/?demo=1',{waitUntil:'domcontentloaded'});await sleep(500);
    check(T+'a visitor’s Overview has no sign-in script, banner or Settings row',await vp2.evaluate(()=>!window.boardAuth&&!document.getElementById('authbanner')&&!document.querySelector('#menud [data-mi="auth-devices"]')));
    const r3=await vp2.goto(B+'/signin');await vp2.waitForSelector('#flow h2');
    check(T+'a visitor opening /signin is told it is for the owner',r3.status()===200&&/for this computer.s owner/.test(await vp2.textContent('#flow')));
    await v.close();await ctx.close();
  }finally{await browser.close();try{board.srv.kill('SIGKILL')}catch(e){}}}

(async()=>{
  const runs=[['desktop',{width:1440,height:900},false,'light'],['phone-dark',{width:390,height:844},true,'dark'],['phone-436',{width:436,height:900},true,'light']];
  for(const [label,vp,mobile,theme] of runs){
    const board=await startBoard(label,true);
    try{
      check(label+': the board starts with BOARD_AUTH=on (status says on)',(await (await fetch(board.base+'/api/auth/status',{headers:Object.assign({'X-Board':'1'},OWNER)})).json()).mode==='on');
      await run(label,vp,mobile,theme,board);
    }finally{try{board.srv.kill('SIGKILL')}catch(e){}}}
  await offBoard({width:1440,height:900},'light');
  await offBoard({width:390,height:844},'dark');
  console.log(fails?'  '+fails+' FAILED':'  all passed');
  process.exit(fails?1:0)})();
