/* board_auth_owner.js: the owner's part of the sign-in UI on the Overview (0.78.0): Settings > Connection > "Devices and sign-in"
   (the Devices sheet: this device, every device with rename and revoke, approve a waiting device, the authenticator, sign out
   everywhere, and one line on what step-up protects) and the small "Pending approval" banner. Needs board_auth_client.js
   (window.boardAuth) and the menu (window.boardMenu). With sign-in off the only thing new on the page is the one Settings row. */
(function(){
'use strict';
var A=window.boardAuth,M=window.boardMenu;if(!A||!M)return;
var esc=A.esc,ic=A.ic,I=A.I,D=document,cur=null;
var SHIELD='M12 3l7.500 3v5.200c0 4.300-3 7.700-7.500 9.300-4.500-1.600-7.500-5-7.500-9.300V6zM8.800 12l2.400 2.400 4.200-4.600';

function ago(t){if(!t)return 'never';var s=Math.max(0,Date.now()/1000-t);
  if(s<90)return 'just now';if(s<3600)return Math.round(s/60)+' min ago';if(s<86400)return Math.round(s/3600)+' h ago';
  if(s<172800)return 'yesterday';return new Date(t*1000).toLocaleDateString(undefined,{day:'numeric',month:'short'})}
function day(t){return t?new Date(t*1000).toLocaleDateString(undefined,{day:'numeric',month:'short',year:'numeric'}):'-'}

/* ---------- the Settings row ---------- */
function who(){try{return (window.boardMe&&window.boardMe().name)||''}catch(e){return ''}}
function status(){var s=A.cached();if(!s)return 'Devices and sign-in';
  var p=(s.pending||[]).length;
  if(p)return p+' waiting for approval';
  return s.mode==='on'?'Sign-in is on':s.mode==='observe'?'Sign-in is being watched':'Sign-in is off'+(s.device?'':' · this device isn’t set up')}
function rowSub(){var s=A.cached(),w=who(),p=s?(s.pending||[]).length:0;return {t:(w?w+' · ':'')+status(),c:p?'warn':''}}
/* one entry for you and this device: the Account row (your picture) in the menu, and the picture in the header; both open the same sheet */
M.add({sec:'account',id:'auth-devices',order:5,av:1,ic:SHIELD,t:'Account',pt:'Menu: Account',pal:true,
  w:'account profile picture name devices sign in signin security authenticator two factor step-up approve revoke sign out everywhere',
  h:'Your profile, devices and sign-in.',sub:rowSub,acts:[{label:'Account',run:function(){open()}}]});
function wireMe(){var me=D.getElementById('me');if(!me||me.dataset.acct)return;me.dataset.acct='1';
  me.setAttribute('role','button');me.tabIndex=0;me.setAttribute('aria-label','Account');
  me.addEventListener('click',function(){open()});
  me.addEventListener('keydown',function(ev){if(ev.key==='Enter'||ev.key===' '){ev.preventDefault();open()}})}
function dot(){var me=D.getElementById('me'),s=A.cached();if(me)me.classList.toggle('pend',!!(s&&(s.pending||[]).length))}
if(D.readyState==='loading')D.addEventListener('DOMContentLoaded',wireMe);else wireMe();
D.addEventListener('board:auth-status',function(){try{M.redraw()}catch(e){}dot()});D.addEventListener('board:me',function(){try{M.redraw()}catch(e){}});

/* ---------- the Devices sheet: the same row pattern as Settings (title left, one short value or action right, at most one hint) ---------- */
var TITLE='Account';
function open(){if(cur&&cur.isOpen())return;
  cur=A.sheet({title:TITLE,label:TITLE,icon:SHIELD,wide:true,onClose:function(){cur=null}});
  cur.body.setAttribute('data-au','devices');load()}
function skel(){cur.body.innerHTML='<span class="au-skel"></span><span class="au-skel"></span>'}
function retry(h){cur.body.innerHTML=h;var r=cur.body.querySelector('[data-r]');if(r)r.onclick=load}
function load(){if(!cur)return;skel();
  A.status(true).then(function(s){if(!cur)return;
    if(!s||!s.ok){retry('<p class="au-msg err">Can’t read sign-in'+(s&&(s.error==='owner_only'||s.error==='not_owner')?': owner only.':'. Check your connection.')+'</p><button class="au-btn" type="button" data-r>Try again</button>');return}
    if(!s.device){render(s,null);return}
    A.api('/api/auth/devices').then(function(x){if(!cur)return;
      if(x.s===200&&x.j.ok)render(s,x.j.devices||[]);
      else if(x.s===403&&x.j.error==='stepup_required'&&!s.totp)retry(head(s)+'<p class="au-p">Set up an authenticator first.</p><a class="au-btn pri" href="/signin?next=/">Set up</a>');
      else if(x.s===403&&x.j.error==='stepup_required')retry(head(s)+'<p class="au-p">Confirm with your code to continue.</p><button class="au-btn pri" type="button" data-r>Confirm</button>');
      else if(x.s===401){}
      else retry(head(s)+'<p class="au-msg err">Couldn’t load devices.</p><button class="au-btn" type="button" data-r>Try again</button>')})})}
/* a row: title (+ optional tag) and one hint on the left, a value or the actions on the right */
function row(t,hint,acts,extra){return '<div class="au-rw"><div class="au-rt"><b>'+t+'</b>'+(hint?'<span class="au-meta">'+hint+'</span>':'')+'</div>'+(acts?'<div class="au-ra">'+acts+'</div>':'')+(extra||'')+'</div>'}
function grp(rows){return '<div class="au-grp">'+rows+'</div>'}
function sec(t,rows){return '<h3 class="au-h3">'+t+'</h3>'+grp(rows)}
function head(s){var on=s.mode==='on',ob=s.mode==='observe';
  return grp(row('Sign-in is '+(on?'on':ob?'being watched':'off'),on?'':ob?'Logged, not enforced':'Turn on from @@HOST@@',
    '<span class="au-tag'+(on?'':ob?' warn':' mut')+'">'+(on?'On':ob?'Watching':'Off')+'</span>'))}
function explain(){return '<details class="au-more"><summary>What needs a code?</summary><p>Typing to sessions, ending them, Secrets, app installs and device changes.</p></details>'}
function render(s,list){if(!cur)return;var h=head(s);
  if(!s.device){
    cur.body.innerHTML=h+sec('This device',row('This device isn’t set up','','<a class="au-btn pri sm" href="/signin?next=/">Set up</a>'))+explain();return}
  var act=(list||[]).filter(function(d){return !d.revoked}),pend=s.pending||[];
  h+=profileCard(s.profile||{});
  var BB=window.boardBio,bst=BB&&BB.has()?BB.state():'',bon=!!(s.bio&&bst==='ready'),tdev='';
  if(BB&&BB.has()){  /* only inside the Android app */
    var bwhy=bst==='unsupported'?'No fingerprint or face unlock here':bst==='none_enrolled'?'Add a fingerprint in phone settings':!s.totp?'Set up the authenticator first':'';
    tdev+=row('Fingerprint',bon?'Instead of typing a code':'Instead of a code; confirm once to turn on',
      bon?'<button class="au-btn sm dz" type="button" data-bo>Turn off</button>':'<button class="au-btn sm pri" type="button" data-bn'+(bwhy?' disabled':'')+'>Turn on…</button>','<span class="au-msg" role="status" data-bm>'+esc(bwhy)+'</span>')}
  var SL=[[300,'5 min'],[900,'15 min'],[3600,'1 hour'],[14400,'4 hours'],[43200,'12 hours']],cl=s.stepup_len||900;
  tdev+=row('Stay confirmed','Longer = less safe if the device is lost',
    '<select class="au-in" data-sl aria-label="Keep me confirmed for">'+SL.map(function(o){return '<option value="'+o[0]+'"'+(o[0]===cl?' selected':'')+'>'+o[1]+'</option>'}).join('')+'</select>','<span class="au-msg" role="status" data-slm></span>');
  h+=sec('This device',tdev);
  h+='<h3 class="au-h3">Devices</h3><ul class="au-grp" data-list></ul>';
  h+=sec('Approve a device',row(pend.length?esc(pend.map(function(r){return r.name}).join(', '))+' waiting':'New device',pend.length?'':'Enter the code it shows','<button class="au-btn sm'+(pend.length?' pri':'')+'" type="button" data-ap>Approve…</button>'));
  h+=sec('Authenticator',row(s.totp?'App set up':'Not set up',s.totp?'':'Needed to confirm actions',s.totp?'<button class="au-btn sm" type="button" data-tp>Replace…</button>':'<a class="au-btn pri sm" href="/signin?next=/">Set up</a>'));
  h+=sec('Sign out',row('All devices','Each signs in again','<button class="au-btn sm dz" type="button" data-so>Sign out…</button>'));
  cur.body.innerHTML=h+explain();
  var ul=cur.body.querySelector('[data-list]');
  if(!act.length)ul.innerHTML='<li class="au-rw"><div class="au-rt"><span class="au-meta">No signed-in devices</span></div></li>';
  act.forEach(function(d){var li=A.el('li','au-rw');li.dataset.id=d.id;
    li.innerHTML='<div class="au-rt"><b data-nm></b><span class="au-meta">Seen '+esc(ago(d.last_seen))+'</span></div>'+
      '<div class="au-ra"><button class="au-btn sm" type="button" data-rn aria-label="Rename '+esc(d.name)+'">Rename</button><button class="au-btn sm dz" type="button" data-rv aria-label="Revoke '+esc(d.name)+'">Revoke</button></div>';
    var b=li.querySelector('[data-nm]');b.textContent=d.name;if(d.current)b.insertAdjacentHTML('beforeend','<span class="au-tag">This device</span>');
    li.querySelector('[data-rn]').onclick=function(){rename(li,d)};li.querySelector('[data-rv]').onclick=function(){revoke(d,s)};ul.appendChild(li)});
  cur.body.querySelector('[data-ap]').onclick=function(){A.approve({done:function(){setTimeout(load,300)}})};
  var sl=cur.body.querySelector('[data-sl]'),slm=cur.body.querySelector('[data-slm]');
  sl.onchange=function(){var v=parseInt(sl.value,10);slm.className='au-msg';slm.textContent='';
    A.api('/api/auth/devices/stepup-length',{secs:v}).then(function(x){if(x.s===200&&x.j.ok){s.stepup_len=v;slm.textContent='Saved.';A.toast('Stay confirmed: '+sl.options[sl.selectedIndex].text,'ok')}
      else{sl.value=String(s.stepup_len||900);slm.className='au-msg err';slm.textContent=x.j&&x.j.error==='stepup_required'?'Cancelled. Unchanged.':'Couldn’t save. Try again.'}})};
  var bn=cur.body.querySelector('[data-bn]'),bo=cur.body.querySelector('[data-bo]'),bm=cur.body.querySelector('[data-bm]');
  function bioRun(m,done){bm.className='au-msg';bm.textContent='Working…';
    BB.run(m).then(function(r){
      if(r==='stepup'){A.stepup(m==='enrol'?'Enter your code once to turn this on.':'Enter your code to turn this off.',{code:true}).then(function(ok){if(ok)bioRun(m,done);else{bm.className='au-msg err';bm.textContent='Cancelled. Unchanged.'}});return}
      if(r==='ok'){A.toast(m==='enrol'?'Fingerprint on':'Fingerprint off','ok');done();return}
      bm.className='au-msg err';
      bm.textContent=r==='cancelled'?'Cancelled. Unchanged.':r==='limited'?'Too many tries. Wait a few minutes.':r==='unavailable'?'Not available. Check phone settings.':'Couldn’t change it. Try again.'})}
  if(bn)bn.onclick=function(){bioRun('enrol',function(){A.status(true).then(function(){load()})})};
  if(bo)bo.onclick=function(){bioRun('remove',function(){A.status(true).then(function(){load()})})};
  var tp=cur.body.querySelector('[data-tp]');if(tp)tp.onclick=function(){replaceTotp()};
  cur.body.querySelector('[data-so]').onclick=function(){signOutAll()};wireProfile()}
/* ---------- your profile (0.93.0): one name, picture and colour, used as "You" on every device signed in as you ---------- */
function profileCard(p){var ini=p.initials||'';
  var pic=(p.picture||p.name||p.login)?'background-image:url(/api/avatar?v='+encodeURIComponent((p.v||ini)+'.'+(p.colour||''))+');':'';
  return '<h3 class="au-h3">Profile</h3><div class="au-grp" data-pf>'+
    '<div class="au-rw"><span class="au-av" data-pfav style="'+pic+'">'+(pic?'':ic(I.dev,20))+'</span><div class="au-rt"><b data-pfd>'+esc(p.display||'You')+'</b>'+(p.login?'<span class="au-meta" data-pfl>'+esc(p.login)+'</span>':'')+'</div></div>'+
    '<div class="au-rw"><input class="au-in fl" data-pfn maxlength="40" placeholder="'+esc(p.set?'Your name':(p.display||'Your name'))+'" aria-label="Your name" value="'+esc(p.name||'')+'"><input type="color" class="au-in" data-pfc aria-label="Your colour" value="'+esc(p.colour||'#ec8a63')+'" style="width:52px;padding:2px">'+
    '<div class="au-ra"><button class="au-btn pri sm" type="button" data-pfs>Save</button></div></div>'+
    '<div class="au-rw"><div class="au-rt"><b>Picture</b><span class="au-meta">PNG, JPEG or WebP, 1 MB max</span></div><div class="au-ra"><button class="au-btn sm" type="button" data-pfu>'+(p.picture?'Replace…':'Upload…')+'</button>'+(p.picture?'<button class="au-btn sm dz" type="button" data-pfr>Remove</button>':'')+
    '<input type="file" data-pff accept="image/png,image/jpeg,image/webp" hidden></div><span class="au-msg" role="status" data-pfm></span></div></div>'}
function wireProfile(){var root=cur.body.querySelector('[data-pf]');if(!root)return;
  var m=root.querySelector('[data-pfm]'),nm=root.querySelector('[data-pfn]'),co=root.querySelector('[data-pfc]'),fi=root.querySelector('[data-pff]');
  function say(t,k){m.className='au-msg'+(k?' '+k:'');m.textContent=t||''}
  function done(x,ok){if(x.s===200&&x.j.ok){A.status(true).then(function(){say('');A.toast(ok,'ok');load()})}
    else say(x.j&&x.j.error==='stepup_required'?'Cancelled. Unchanged.':x.j&&x.j.error==='too_big'?'Over 1 MB.':x.j&&x.j.error==='bad_type'?'Use PNG, JPEG or WebP.':x.j&&x.j.error==='too_large_px'?'Too large (4096 px max).':x.j&&x.j.error==='bad_image'?'Not a usable picture.':'Couldn’t save. Try again.','err')}
  root.querySelector('[data-pfs]').onclick=function(){say('Saving…');A.api('/api/auth/profile',{name:nm.value,colour:co.value}).then(function(x){done(x,'Profile saved')})};
  root.querySelector('[data-pfu]').onclick=function(){fi.click()};
  fi.onchange=function(){var f=fi.files&&fi.files[0];if(!f)return;
    if(f.size>1048576){say('Over 1 MB.','err');return}
    say('Uploading…');window.fetch('/api/auth/profile/picture',{method:'POST',credentials:'same-origin',headers:{'X-Board':'1','Content-Type':'application/octet-stream'},body:f}).then(function(r){return r.json().then(function(j){return {s:r.status,j:j||{}}},function(){return {s:r.status,j:{}}})},function(){return {s:0,j:{error:'network'}}}).then(function(x){done(x,'Picture saved')})};
  var rm=root.querySelector('[data-pfr]');if(rm)rm.onclick=function(){say('Removing…');A.api('/api/auth/profile/picture/remove',{}).then(function(x){done(x,'Picture removed')})}}

function rename(li,d){var b=li.querySelector('[data-nm]'),acts=li.querySelector('.au-ra');
  var inp=A.el('input','au-in fl');inp.value=d.name;inp.maxLength=60;inp.setAttribute('aria-label','Device name');b.replaceWith(inp);
  acts.innerHTML='<button class="au-btn pri sm" type="button" data-sv>Save</button><button class="au-btn sm" type="button" data-cx>Cancel</button>';
  var msg=A.el('span','au-msg');msg.setAttribute('role','status');li.appendChild(msg);inp.focus();inp.select();
  function save(){var v=inp.value.replace(/\s+/g,' ').trim();if(!v){msg.className='au-msg err';msg.textContent='Enter a name.';return}
    msg.className='au-msg';msg.textContent='Saving…';
    A.api('/api/auth/devices/rename',{id:d.id,name:v}).then(function(x){if(x.s===200){A.toast('Renamed','ok');load()}else{msg.className='au-msg err';msg.textContent=x.j.error==='stepup_required'?'Cancelled. Name unchanged.':'Couldn’t rename. Try again.'}})}
  acts.querySelector('[data-sv]').onclick=save;acts.querySelector('[data-cx]').onclick=load;
  inp.addEventListener('keydown',function(ev){if(ev.key==='Enter'){ev.preventDefault();save()}else if(ev.key==='Escape'){ev.stopPropagation();ev.preventDefault();load()}})}

function revoke(d,s){
  A.confirm({title:'Revoke “'+d.name+'”?',icon:SHIELD,danger:true,ok:'Revoke '+(d.current?'this device':'“'+d.name+'”'),
    text:d.current?'You’re using this device. It is signed out at once and needs approval to return.'
      :'It is signed out at once and needs approval to return.'}).then(function(yes){if(!yes||!cur)return;
    A.api('/api/auth/devices/revoke',{id:d.id}).then(function(x){if(x.s===200){A.toast('Revoked “'+d.name+'”','ok');if(d.current){setTimeout(function(){location.href='/signin'},900)}else load()}
      else if(x.j&&x.j.error==='stepup_required')A.toast('Cancelled: nothing revoked','err');else A.toast('Couldn’t revoke. Try again.','err')})})}

function signOutAll(){
  A.confirm({title:'Sign out everywhere?',icon:I.out,danger:true,ok:'Sign out everywhere',text:'Every device, including this one, is signed out and needs approval again.'}).then(function(yes){if(!yes)return;
    A.api('/api/auth/devices/signout-all',{}).then(function(x){if(x.s===200){A.toast('Signed out everywhere','ok');setTimeout(function(){location.href='/signin'},900)}
      else if(x.j&&x.j.error==='stepup_required')A.toast('Cancelled: nobody signed out','err');else A.toast('Couldn’t sign out. Try again.','err')})})}

function replaceTotp(){if(!cur)return;
  cur.title('Replace authenticator','The old one stops working when you confirm.');
  cur.body.innerHTML='<div data-host></div><button class="au-link" type="button" data-back>Back</button>';
  cur.body.querySelector('[data-back]').onclick=function(){cur.title(TITLE,'');load()};
  A.setupTotp(cur.body.querySelector('[data-host]'),{onDone:function(){A.toast('Authenticator replaced','ok');cur.title(TITLE,'');load()}})}

/* ---------- the "Pending approval" banner ---------- */
var ban=A.el('div','au-ban');ban.hidden=true;ban.setAttribute('role','status');ban.id='authbanner';var skip='';
(function(){var app=D.getElementById('app'),h=app&&app.querySelector('header');if(h)h.insertAdjacentElement('afterend',ban);else if(app)app.insertAdjacentElement('afterbegin',ban)})();
function relayout(){try{if(window.boardApp&&window.boardApp.relayout)window.boardApp.relayout()}catch(e){}}
function paint(s){var L=(s&&s.ok&&s.pending)||[],sig=L.map(function(r){return r.name}).join('|');
  if(!L.length||sig===skip){if(!ban.hidden){ban.hidden=true;relayout()}return}
  var names=L.length===1?esc(L[0].name):L.length+' devices',was=ban.hidden;
  ban.innerHTML='<span class="au-bi">'+ic(SHIELD,20)+'</span><span class="au-bt"><b>'+names+'</b> wants to sign in</span><button type="button" data-ap>Approve…</button><button class="au-bx" type="button" data-x aria-label="Hide this notice">×</button>';
  ban.dataset.sig=sig;ban.hidden=false;if(was)relayout()}
ban.addEventListener('click',function(ev){var t=ev.target.closest('button');if(!t)return;
  if(t.hasAttribute('data-x')){skip=ban.dataset.sig||'';ban.hidden=true;relayout();return}
  if(t.hasAttribute('data-ap'))A.approve({done:function(){setTimeout(function(){A.status(true)},400)}})});
D.addEventListener('board:auth-status',function(e){paint(e.detail)});
if(A.cached())paint(A.cached());
setInterval(function(){if(!D.hidden)A.status(true)},30000);
window.boardAuthUI={openDevices:open};
})();
