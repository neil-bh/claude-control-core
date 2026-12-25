/* board_signin.js: the /signin page's flows (0.78.0). Reads /api/auth/status and shows exactly one of:
   - first device (nothing enrolled yet): @@HOST@@'s one-time code -> the recovery codes, once -> the authenticator (QR drawn here) -> done
   - an enrolled device that has no authenticator yet: the same authenticator step
   - another device: ask to sign in, show the short code, wait for an approval (poll), claim, done
   - already signed in: who this device is, and where to go
   - not the owner: a calm explanation
   Recovery codes live only in this page's memory while they are shown (never in storage, a URL or a log). A pending request's id and
   short code are kept in sessionStorage for the length of the request so a refresh does not lose the code. Needs board_auth_client.js. */
(function(){
'use strict';
var A=window.boardAuth,D=document,root=D.getElementById('flow'),esc=A.esc,ic=A.ic,I=A.I,S=null,poll=null,tick=null,guard=null;
function $(s,r){return (r||root).querySelector(s)}
function safeNext(search,origin){var n='/';try{n=new URLSearchParams(search===undefined?location.search:search).get('next')||'/'}catch(e){}
  /* one leading '/' (not '//' or '/\\'), no control, whitespace or backslash anywhere (a browser strips tabs/newlines, so '/<TAB>/evil' would become '//evil'), and it must resolve to this origin */
  if(!/^\/(?![\/\\])/.test(n)||/[\u0000-\u0020\u007f-\u009f\u2028\u2029\\]/.test(n))return '/';
  try{var o=origin||location.origin,u=new URL(n,o);if(u.origin!==o||u.pathname.charAt(0)!=='/'||u.pathname.charAt(1)==='/')return '/';return u.pathname+u.search+u.hash}catch(e){return '/'}}
var NEXT=safeNext();
function stop(){if(poll){clearInterval(poll);poll=null}if(tick){clearInterval(tick);tick=null}}
function unguard(){if(guard){window.removeEventListener('beforeunload',guard);guard=null}}
function mount(h){stop();root.innerHTML=h;root.classList.remove('in');void root.offsetWidth;root.classList.add('in');
  var t=$('h2');if(t){t.setAttribute('tabindex','-1');try{t.focus({preventScroll:true})}catch(e){}}}
function steps(n){var L=['@@SHORT@@ code','Recovery codes','Authenticator'];
  return '<ol class="si-steps" aria-label="Setup steps">'+L.map(function(t,i){return '<li class="'+(i+1<n?'done':i+1===n?'on':'')+'"'+(i+1===n?' aria-current="step"':'')+'><i>'+(i+1<n?ic(I.check,12):(i+1))+'</i><span>'+t+'</span></li>'}).join('')+'</ol>'}
function pill(s){var p=D.getElementById('si-mode');if(!p)return;var m=s&&s.mode;p.textContent=m==='on'?'Sign-in is on':m==='observe'?'Sign-in is being watched':'Sign-in is off';p.className='si-pill '+(m==='on'?'on':m==='observe'?'warn':'')}
function guessName(){var u=navigator.userAgent||'',os=/Android/.test(u)?'Android':/iPhone|iPad/.test(u)?'iPhone':/Windows/.test(u)?'Windows':/Mac OS/.test(u)?'Mac':/Linux/.test(u)?'Linux':'device',
  br=/Edg\//.test(u)?'Edge':/Firefox\//.test(u)?'Firefox':/Chrome\//.test(u)?'Chrome':/Safari\//.test(u)?'Safari':'Browser';
  return (br+' on '+os).slice(0,60)}
function say(box,t,k){box.textContent=t;box.className='au-msg'+(k?' '+k:'')}
function bootFmt(v){v=v.toUpperCase().replace(/[^A-Z0-9]/g,'').slice(0,12);return v.replace(/(.{4})(?=.)/g,'$1-')}

/* ---------- start ---------- */
function start(){mount('<div class="au-skel"></div><div class="au-skel"></div>');
  A.status(true).then(function(s){S=s;
    if(!s||!s.ok){
      if(s&&(s.code===403||(s.error==='owner_only'||s.error==='not_owner')))return mount('<div class="si-ico warn">'+ic(I.shield,26)+'</div><h2>This page is for @@HOST@@’s owner</h2><p class="au-p">Visitors can’t sign in.</p><a class="au-btn" href="/">Back</a>');
      return mount('<div class="si-ico warn">'+ic(I.shield,26)+'</div><h2>Can’t connect</h2><p class="au-p">Check your connection.</p><button class="au-btn pri" type="button" data-r>Try again</button>'),$('[data-r]').onclick=start}
    pill(s);
    if(s.device)return s.totp?done():totpStep(null);
    if(s.bootstrap_code_needed)return first();
    var saved=null;try{saved=JSON.parse(sessionStorage.getItem('au-req')||'null')}catch(e){}
    if(saved&&saved.id&&saved.exp*1000>Date.now())return waiting(saved);
    additional()})}

/* ---------- first device ---------- */
function first(err){
  mount(steps(1)+'<h2>Set up your first device</h2><p class="au-p">Run this on @@HOST@@:</p>'+
    '<code class="au-cmd">claude-control auth bootstrap --telegram</code><p class="au-fine" style="text-align:left">The code goes to Telegram. One use, 10 minutes.</p>'+
    '<form autocomplete="off" novalidate><label class="au-lb" for="si-name">Name this device</label><input class="au-in" id="si-name" maxlength="60" autocomplete="off">'+
    '<label class="au-lb" for="si-boot">@@SHORT@@ code</label><input class="au-in au-code txt" id="si-boot" maxlength="14" autocapitalize="characters" autocomplete="off" spellcheck="false" placeholder="XXXX-XXXX-XXXX" aria-describedby="si-msg">'+
    '<p class="au-msg" id="si-msg" role="status" aria-live="polite"></p><button class="au-btn pri" id="si-go" type="submit">Continue</button></form>');
  var f=$('form'),nm=$('#si-name'),bt=$('#si-boot'),msg=$('#si-msg'),go=$('#si-go'),busy=false;nm.value=guessName();if(err)say(msg,err,'err');
  bt.addEventListener('input',function(){bt.classList.remove('bad');bt.value=bootFmt(bt.value)});
  f.addEventListener('submit',function(ev){ev.preventDefault();if(busy)return;var code=bt.value.replace(/[^A-Z0-9]/g,''),name=nm.value.replace(/\s+/g,' ').trim()||guessName();
    if(code.length!==12){say(msg,'12 characters, like ABCD-EFGH-JKMN.','err');bt.classList.add('bad');return}
    busy=true;go.disabled=true;say(msg,'Checking…');
    A.api('/api/auth/enrol',{name:name,bootstrap_code:code}).then(function(x){busy=false;go.disabled=false;
      if(x.s===200&&x.j.bootstrap){S=null;recovery(x.j.recovery_codes||[]);return}
      bt.classList.add('bad');
      if(x.s===429)say(msg,'Too many tries. Wait a few minutes.','err');
      else if(x.j.error==='bad_bootstrap_code')say(msg,'That code didn’t work. Get a new one from @@HOST@@.','err');
      else if(x.j.error==='bootstrap_code_required')say(msg,'Enter @@HOST@@ code.','err');
      else if(x.s===403)say(msg,'Only the owner can set this up.','err');
      else say(msg,'Can’t connect. Try again.','err')})});
  bt.focus()}

/* ---------- recovery codes: shown once ---------- */
function recovery(codes){
  guard=function(e){e.preventDefault();e.returnValue=''};window.addEventListener('beforeunload',guard);
  mount(steps(2)+'<h2>Save your recovery codes</h2><p class="au-p">Each works once if you lose your app. They’re <b>shown only now</b>.</p>'+
    '<ul class="si-codes" id="si-codes" aria-label="Recovery codes"></ul><div class="au-row" style="justify-content:center"><button class="au-btn sm" type="button" id="si-copy">'+ic(I.copy,16)+'<span>Copy all</span></button></div>'+
    '<label class="si-check"><input type="checkbox" id="si-saved"><span>I’ve saved them</span></label><button class="au-btn pri" id="si-next" type="button" disabled>Continue</button>');
  var ul=$('#si-codes');codes.forEach(function(c){var li=D.createElement('li');li.textContent=c;ul.appendChild(li)});
  $('#si-copy').onclick=function(){var b=$('#si-copy span');A.copy(codes.join('\n')).then(function(ok){b.textContent=ok?'Copied':'Select and copy'})};
  $('#si-saved').onchange=function(){$('#si-next').disabled=!this.checked};
  $('#si-next').onclick=function(){codes.length=0;unguard();totpStep(null)}}

/* ---------- authenticator ---------- */
function totpStep(err){
  mount(steps(3)+'<h2>Set up your authenticator app</h2><p class="au-p">Get a fresh code from @@HOST@@:</p>'+
    '<code class="au-cmd">claude-control auth bootstrap --telegram</code>'+
    '<form autocomplete="off" novalidate><label class="au-lb" for="si-boot2">@@SHORT@@ code</label><input class="au-in au-code txt" id="si-boot2" maxlength="14" autocapitalize="characters" autocomplete="off" spellcheck="false" placeholder="XXXX-XXXX-XXXX" aria-describedby="si-msg2">'+
    '<p class="au-msg" id="si-msg2" role="status" aria-live="polite"></p><button class="au-btn pri" type="submit">Show QR code</button></form><div id="si-host"></div>');
  var f=$('form'),bt=$('#si-boot2'),msg=$('#si-msg2');if(err)say(msg,err,'err');
  bt.addEventListener('input',function(){bt.classList.remove('bad');bt.value=bootFmt(bt.value)});
  f.addEventListener('submit',function(ev){ev.preventDefault();var code=bt.value.replace(/[^A-Z0-9]/g,'');
    if(code.length!==12){say(msg,'12 characters, like ABCD-EFGH-JKMN.','err');bt.classList.add('bad');return}
    f.hidden=true;$('.au-cmd').hidden=true;$('p.au-p').textContent='Scan the QR code, then enter the code.';
    A.setupTotp($('#si-host'),{boot:code,onDone:function(){S=null;A.status(true).then(function(s){S=s;done(true)})},
      onBoot:function(e){totpStep(e==='bootstrap_code_required'?'Enter @@HOST@@ code.':'That code didn’t work. Get a new one from @@HOST@@.')}})});
  bt.focus()}

/* ---------- done ---------- */
function done(fresh){var s=S||{};pill(s);
  mount('<div class="si-ico ok">'+ic(I.check,28)+'</div><h2>'+(fresh?'You’re all set':'You’re signed in')+(s.profile&&s.profile.display&&s.profile.display!=='You'?', '+esc(s.profile.display):'')+'</h2><p class="au-p"><b data-nm></b>'+(s.totp?'':'. Set up an authenticator to confirm actions.')+'</p>'+
    '<details class="au-more"><summary>What needs a code?</summary><p>Typing to sessions, ending them, Secrets, app installs and device changes.</p></details>'+
    '<a class="au-btn pri" id="si-open" href="'+esc(NEXT)+'">Open Claude Control</a>'+(s.pending&&s.pending.length?'<button class="au-btn" type="button" data-ap>Approve a device ('+s.pending.length+')…</button>':'')+
    (s.totp===false?'<button class="au-btn" type="button" data-tp>Set up authenticator</button>':''));
  $('[data-nm]').textContent=s.name||'this device';
  var ap=$('[data-ap]');if(ap)ap.onclick=function(){A.approve({done:function(){setTimeout(start,400)}})};
  var tp=$('[data-tp]');if(tp)tp.onclick=function(){totpStep(null)}}

/* ---------- another device: ask, show the code, wait for approval ---------- */
function additional(err){
  mount('<h2>Sign in this device</h2><p class="au-p">Ask to sign in, then approve it from a trusted device.</p>'+
    '<form autocomplete="off" novalidate><label class="au-lb" for="si-name">Name this device</label><input class="au-in" id="si-name" maxlength="60" autocomplete="off"><p class="au-msg" id="si-msg" role="status" aria-live="polite"></p>'+
    '<button class="au-btn pri" id="si-ask" type="submit">Ask to sign in</button></form>');
  var nm=$('#si-name'),msg=$('#si-msg'),b=$('#si-ask'),busy=false;nm.value=guessName();if(err)say(msg,err,'err');
  $('form').addEventListener('submit',function(ev){ev.preventDefault();if(busy)return;busy=true;b.disabled=true;say(msg,'Asking…');
    A.api('/api/auth/enrol',{name:nm.value.replace(/\s+/g,' ').trim()||guessName()}).then(function(x){busy=false;b.disabled=false;
      if(x.s===200&&x.j.id){var r={id:x.j.id,code:x.j.code,exp:x.j.expires,name:nm.value};try{sessionStorage.setItem('au-req',JSON.stringify(r))}catch(e){}waiting(r);return}
      if(x.s===429)say(msg,'Too many requests. Wait a few minutes.','err');
      else if(x.s===403)say(msg,'Only the owner can sign in here.','err');
      else say(msg,'Can’t connect. Try again.','err')})});
  nm.focus()}
function waiting(r){
  var shown=r.code.replace(/(.{4})/,'$1 ');
  mount('<h2>Waiting for approval</h2><div class="si-big" id="si-code" aria-label="Your code"></div><div class="au-row" style="justify-content:center"><button class="au-btn sm" type="button" id="si-copy">'+ic(I.copy,16)+'<span>Copy code</span></button></div>'+
    '<p class="au-p">Approve it on a device that’s <b>already signed in</b> (Settings › Devices and sign-in), or on @@HOST@@:</p><code class="au-cmd" id="si-cmd"></code>'+
    '<p class="si-wait" role="status" aria-live="polite"><span class="si-dot" aria-hidden="true"></span><span id="si-state">Waiting for approval…</span> <span id="si-left"></span></p>'+
    '<button class="au-link" type="button" id="si-cancel">Cancel this request</button>');
  $('#si-code').textContent=shown;$('#si-cmd').textContent='claude-control auth approve '+r.code;
  $('#si-copy').onclick=function(){var b=$('#si-copy span');A.copy(r.code).then(function(ok){b.textContent=ok?'Copied':'Select and copy'})};
  $('#si-cancel').onclick=function(){try{sessionStorage.removeItem('au-req')}catch(e){}additional()};
  var left=$('#si-left');function paint(){var s=Math.max(0,Math.round(r.exp-Date.now()/1000));left.textContent=s?'Expires in '+Math.floor(s/60)+':'+('0'+s%60).slice(-2):'';if(!s)expired()}
  function expired(){stop();try{sessionStorage.removeItem('au-req')}catch(e){}
    mount('<div class="si-ico warn">'+ic(I.shield,26)+'</div><h2>Request expired</h2><p class="au-p">Ask again for a new code.</p><button class="au-btn pri" type="button" id="si-again">Ask again</button>');$('#si-again').onclick=additional}
  paint();tick=setInterval(paint,1000);
  var busy=false;
  poll=setInterval(function(){if(busy)return;busy=true;
    A.status(true,r.id).then(function(j){busy=false;if(!j||!j.ok)return;
      if(j.request==='approved'){stop();$('#si-state').textContent='Approved. Signing in…';
        A.api('/api/auth/claim',{id:r.id}).then(function(x){if(x.s===200&&x.j.ok){try{sessionStorage.removeItem('au-req')}catch(e){}S=null;A.status(true).then(function(s){S=s;done(true)})}else expired()})}
      else if(j.request==='expired')expired()})},2000)}

start();
})();
