/* board_auth_client.js: the sign-in layer's shared client (0.78.0, phase 3 of docs/plans/2026-11-20-auth.md).
   Served inline on every owner page (Overview, Files, Secrets) and on /signin. With sign-in off it does nothing you can see:
   it wraps window.fetch (so it can answer a 403 stepup_required once and a 401 device_required), reads /api/auth/status
   once, and waits.

   - step-up: when any action answers 403 {"error":"stepup_required"} a sheet asks for the 6-digit code from the authenticator app
     (or a recovery code), then the original request is sent once more. Several actions waiting share one sheet. Cancel returns
     the original answer, so the page's own error handling still runs.
   - idle: when the confirmed time runs out on an open page the same sheet comes up by itself (see "idle-based step-up" below).
   - 401 {"error":"device_required"} or {"error":"device_invalid"} sends the page to /signin?next=<this page> (once; never from /signin itself).
   - app downloads are links, not fetches: with sign-in on and no step-up, the click waits for the sheet first.
   - window.boardAuth: status(), stepup(), approve(), confirm(), sheet(), api(), setupTotp(host,opts), toSignin(), esc(), copy(), ic().
   No external library. The wrapper never reads a code or token out of a response; a code goes only to /api/auth/ and is never stored. */
(function(){
'use strict';
if(window.boardAuth)return;
var D=document,of=window.fetch.bind(window),BM=function(){return window.boardModal||null};
function el(t,c,h){var e=D.createElement(t);if(c)e.className=c;if(h!=null)e.innerHTML=h;return e}
function esc(s){return String(s==null?'':s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]})}
function calm(){return !!(window.matchMedia&&matchMedia('(prefers-reduced-motion: reduce)').matches)}
function ic(d,z){return '<svg class="au-ic" width="'+(z||20)+'" height="'+(z||20)+'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+d+'"/></svg>'}
var I={shield:'M12 3l7.500 3v5.200c0 4.300-3 7.700-7.500 9.300-4.500-1.600-7.500-5-7.500-9.300V6zM8.800 12l2.400 2.400 4.200-4.600',
  x:'M6.500 6.500l11 11M17.500 6.500l-11 11',check:'M5 12.500l4.500 4.500L19 7.500',copy:'M9 9h10v11H9zM5 15V4h10',
  dev:'M4 6.500h16v9.500H4zM2.500 19h19',phone:'M8 3h8a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H8a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1zM11 18h2',
  key:'M14.500 9.500a4 4 0 1 1-1.500-3.100L21 14.500V17h-2.500v-2h-2v-2h-2z',plus:'M12 5v14M5 12h14',pen:'M4 20l1-4L16.500 4.500a2 2 0 0 1 3 3L8 19z',
  out:'M14 4h5v16h-5M10 8l-4 4 4 4M6 12h10'};
var CSS='.au-ovl{position:fixed;inset:0;z-index:99600;display:flex;align-items:flex-end;justify-content:center;background:var(--scrim,rgba(14,18,30,.42));-webkit-backdrop-filter:blur(3px);backdrop-filter:blur(3px);animation:au-fade .18s ease-out;overscroll-behavior:contain}'+
'.au-ovl.out{opacity:0;transition:opacity .16s}'+
'.au-sh{box-sizing:border-box;width:min(460px,100%);max-height:88vh;max-height:88dvh;overflow-y:auto;overflow-x:hidden;overscroll-behavior:contain;background:var(--panel,#fff);color:var(--fg,#10131c);border:1px solid var(--line2,#c9cfdc);border-bottom:0;border-radius:22px 22px 0 0;padding:6px 18px calc(18px + env(safe-area-inset-bottom));box-shadow:0 -10px 40px rgba(0,0,0,.28);font:14px/1.45 var(--ui,ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif);animation:au-up .28s var(--spring,cubic-bezier(.2,.9,.3,1.1))}'+
'.au-sh.wide{width:min(580px,100%)}.au-sh *{box-sizing:border-box;min-width:0}'+
'.au-grab{width:38px;height:4px;border-radius:2px;background:var(--line2,#c9cfdc);margin:6px auto 4px}'+
'@media (min-width:640px){.au-ovl{align-items:center;padding:20px}.au-sh{border-radius:22px;border-bottom:1px solid var(--line2,#c9cfdc);padding-bottom:20px;box-shadow:var(--e3,0 24px 60px rgba(0,0,0,.35));animation:au-pop .24s var(--spring,cubic-bezier(.2,.9,.3,1.1))}.au-grab{display:none}}'+
'@keyframes au-fade{from{opacity:0}}@keyframes au-up{from{transform:translateY(44px);opacity:.3}}@keyframes au-pop{from{transform:translateY(10px) scale(.97);opacity:0}}'+
'.au-hi.me{background:center/cover var(--panel2,#e6e9f0);border-radius:50%;box-shadow:0 0 0 2px var(--accent,#ec8a63)}'+
'.au-hd{display:flex;align-items:center;gap:12px;padding:8px 0 4px}.au-hd>div{flex:1 1 auto;min-width:0}'+
'.au-hd h2{margin:0;font-size:18px;font-weight:650;letter-spacing:-.01em;line-height:1.25}.au-sub{margin:1px 0 0;font-size:13px;color:var(--mut,#687087)}'+
'.au-hi{flex:none;display:flex;align-items:center;justify-content:center;width:40px;height:40px;border-radius:13px;background:color-mix(in srgb,var(--accent,#2a6fd6) 16%,var(--panel,#fff));color:var(--accent,#2a6fd6)}'+
'.au-hi.warn{background:color-mix(in srgb,var(--need,#d03b3b) 14%,var(--panel,#fff));color:var(--need,#d03b3b)}.au-hi.ok{background:color-mix(in srgb,var(--work,#0a8f4a) 16%,var(--panel,#fff));color:var(--work,#0a8f4a)}'+
'.au-x{flex:none;display:inline-flex;align-items:center;justify-content:center;width:36px;height:36px;padding:0;border:1px solid var(--line2,#c9cfdc);border-radius:999px;background:var(--panel2,transparent);color:var(--fg2,#414859);cursor:pointer}'+
'.au-x:hover{color:var(--fg,#10131c);border-color:var(--accent,#2a6fd6)}@media (pointer:coarse){.au-x{width:44px;height:44px}}'+
'.au-p{margin:8px 0;font-size:13.5px;color:var(--fg2,#414859)}.au-p b{color:var(--fg,#10131c)}.au-fine{margin:10px 0 0;font-size:12px;color:var(--mut,#687087);text-align:center}'+
'.au-lb{display:block;margin:14px 0 6px;font-size:13px;font-weight:600;color:var(--fg2,#414859)}.au-lb small{font-weight:400;color:var(--mut,#687087)}'+
'.au-in{display:block;width:100%;min-height:46px;padding:8px 12px;border-radius:12px;border:1px solid var(--line2,#c9cfdc);background:var(--panel2,#f3f5fa);color:var(--fg,#10131c);font:inherit;font-size:16px;outline:0}'+
'.au-in:focus{border-color:var(--accent,#2a6fd6);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent,#2a6fd6) 25%,transparent)}.au-in.bad{border-color:var(--need,#d03b3b)}'+
'.au-code{text-align:center;font-family:var(--mono,ui-monospace,SFMono-Regular,Menlo,Consolas,monospace);font-size:26px;font-weight:600;letter-spacing:.32em;text-indent:.32em;min-height:56px}'+
'.au-code.txt{font-size:18px;letter-spacing:.14em;text-indent:.14em;text-transform:uppercase}'+
'.au-msg{min-height:20px;margin:8px 0 0;font-size:13px;line-height:1.4;color:var(--fg2,#414859)}.au-msg.err{color:var(--need,#d03b3b)}.au-msg.ok{color:var(--work,#0a8f4a)}.au-msg:empty{min-height:0;margin:0}'+
'.au-btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;width:100%;min-height:48px;margin-top:12px;padding:0 18px;border-radius:999px;border:1px solid var(--line2,#c9cfdc);background:var(--panel,#fff);color:var(--fg,#10131c);font:inherit;font-weight:650;font-size:15px;cursor:pointer;text-decoration:none;touch-action:manipulation;transition:transform .12s var(--ease,ease),background .12s}'+
'.au-btn:active{transform:scale(.98)}.au-btn.pri{background:var(--brand,var(--accent,#2a6fd6));border-color:transparent;color:var(--panel,#fff)}.au-btn.pri:hover{filter:brightness(1.06)}'+
'.au-btn.dz{color:var(--need,#d03b3b);border-color:color-mix(in srgb,var(--need,#d03b3b) 45%,transparent)}.au-btn.dzp{background:var(--need,#d03b3b);border-color:transparent;color:#fff}'+
'.au-btn[disabled]{opacity:.5;cursor:default}.au-btn.sm{width:auto;min-height:38px;margin-top:0;padding:0 14px;font-size:13px}'+
'.au-link{display:block;margin:12px auto 0;padding:6px 8px;border:0;background:none;color:var(--accent,#2a6fd6);font:inherit;font-size:13px;font-weight:600;cursor:pointer;text-align:center}'+
'.au-link:hover{text-decoration:underline}.au-row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.au-row.two>*{flex:1 1 140px}.au-row.two .au-btn{margin-top:12px}'+
'.au-qr{display:flex;justify-content:center;margin:12px 0 4px}.au-qr svg{display:block;width:min(220px,64vw);height:auto;border-radius:12px;border:1px solid var(--line2,#c9cfdc)}'+
'.au-key{display:block;margin:6px 0 0;padding:10px 12px;border-radius:12px;background:var(--panel2,#f3f5fa);border:1px solid var(--line,#e1e5ee);font:600 14px/1.5 var(--mono,ui-monospace,Menlo,Consolas,monospace);letter-spacing:.06em;overflow-wrap:anywhere;user-select:all;text-align:center}'+
'.au-meta{display:block;margin-top:2px;font-size:12.5px;color:var(--mut,#687087)}'+
'.au-tag{display:inline-block;margin-left:6px;padding:1px 8px;border-radius:999px;font-size:11px;font-weight:700;letter-spacing:.02em;background:color-mix(in srgb,var(--work,#0a8f4a) 18%,var(--panel,#fff));color:var(--work,#0a8f4a);vertical-align:1px}'+
'.au-tag.warn{background:color-mix(in srgb,var(--warn,#b97700) 20%,var(--panel,#fff));color:var(--warn,#b97700)}.au-tag.mut{background:var(--panel,#fff);color:var(--mut,#687087);border:1px solid var(--line,#e1e5ee)}'+
'.au-h3{margin:20px 0 2px;font-size:12px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--mut,#687087)}'+
'.au-cmd{display:block;margin:6px 0;padding:8px 11px;border-radius:10px;background:var(--panel2,#f3f5fa);border:1px solid var(--line,#e1e5ee);font:12.5px/1.45 var(--mono,ui-monospace,Menlo,Consolas,monospace);overflow-wrap:anywhere;user-select:all}'+
'.au-h3{margin:16px 0 6px 4px;font-size:11.5px}.au-grp{margin:0;padding:0;list-style:none;border:1px solid var(--line,#e1e5ee);border-radius:14px;background:var(--panel2,#f3f5fa);overflow:hidden}'+
'.au-rw{display:flex;flex-wrap:wrap;align-items:center;gap:6px 10px;min-height:52px;padding:8px 12px}.au-rw+.au-rw{border-top:1px solid var(--line,#e1e5ee)}'+
'.au-rt{flex:1 1 130px;min-width:0}.au-rt b{display:block;font-size:14.5px;font-weight:650;line-height:1.25;overflow-wrap:anywhere}.au-rt .au-meta{margin-top:1px}.au-rt .au-tag{margin-left:6px}'+
'.au-ra{flex:0 1 auto;display:flex;flex-wrap:wrap;align-items:center;justify-content:flex-end;gap:6px;margin:0}.au-rw .au-msg{flex:1 1 100%;margin:0}'+
'.au-rw .au-in{width:auto;min-height:44px}.au-rw .au-in.fl{flex:1 1 120px;width:auto}.au-rw .au-btn.sm{min-height:44px;padding:0 10px}.au-hd+.au-bd>.au-grp:first-child{margin-top:6px}'+
'.au-av{flex:none;width:44px;height:44px;border-radius:50%;display:flex;align-items:center;justify-content:center;background:center/cover var(--panel,#fff);color:var(--fg2,#414859)}'+
'.au-more{margin:12px 4px 0;font-size:12.5px;color:var(--mut,#687087)}.au-more summary{cursor:pointer;min-height:32px;display:flex;align-items:center;font-weight:600;color:var(--fg2,#414859)}.au-more p{margin:2px 0 6px}'+
'.au-skel{display:block;height:64px;border-radius:16px;background:linear-gradient(90deg,var(--line,#e1e5ee) 25%,var(--line2,#c9cfdc) 37%,var(--line,#e1e5ee) 63%);background-size:400% 100%;animation:au-sk 1.4s ease infinite;opacity:.5;margin-top:8px}@keyframes au-sk{from{background-position:100% 50%}to{background-position:0 50%}}'+
'.au-ban{flex:none;display:flex;align-items:center;gap:10px;min-width:0;margin:0;padding:7px 8px 7px 12px;border-radius:var(--r3,14px);border:1px solid var(--accent,#2a6fd6);background:color-mix(in srgb,var(--accent,#2a6fd6) 12%,var(--panel,#fff));box-shadow:0 0 0 1px color-mix(in srgb,var(--accent,#2a6fd6) 28%,transparent),0 8px 26px -12px var(--accent,#2a6fd6);animation:au-ban .4s var(--spring,ease)}'+
'.au-ban[hidden]{display:none}.au-ban .au-bi{flex:none;display:flex;color:var(--accent,#2a6fd6)}.au-ban .au-bt{min-width:0;flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-size:13.5px;color:var(--fg2,#414859)}.au-ban .au-bt b{color:var(--fg,#10131c);font-weight:650}'+
'.au-ban button{flex:none;border:1px solid transparent;background:var(--accent,#2a6fd6);color:#fff;border-radius:999px;padding:5px 14px;font:600 13px var(--ui,system-ui,sans-serif);cursor:pointer}.au-ban .au-bx{background:none;color:var(--mut,#687087);padding:4px 8px;font-size:16px;line-height:1}'+
'@keyframes au-ban{from{opacity:0;transform:translateY(-8px)}}@media (max-width:699px){.au-ban{padding:8px 8px 8px 10px;gap:8px;flex-wrap:wrap}.au-ban .au-bt{flex:1 1 calc(100% - 40px)}.au-ban [data-ap]{margin-left:30px}.au-ban .au-bt{font-size:12.5px;white-space:normal;line-height:1.25}.au-ban button:not(.au-bx){padding:8px 13px}}'+
'@media (prefers-reduced-motion:reduce){.au-ovl,.au-sh,.au-ban,.au-skel{animation:none!important}.au-btn,.au-ovl.out{transition:none!important}}';
(function(){var s=D.createElement('style');s.id='au-css';s.textContent=CSS;(D.head||D.documentElement).appendChild(s)})();

/* ---------- talking to /api/auth/ ---------- */
function call(path,body,raw){var o={method:body===undefined?'GET':'POST',credentials:'same-origin',headers:{'X-Board':'1'}};
  if(body!==undefined){o.headers['Content-Type']='application/json';o.body=JSON.stringify(body)}
  return (raw?of:window.fetch)(path,o).then(function(r){return r.json().then(function(j){return {s:r.status,j:j||{}}},function(){return {s:r.status,j:{}}})},function(){return {s:0,j:{error:'network'}}})}
var ST=null,stAt=0;
function status(force,id){
  if(!force&&!id&&ST&&Date.now()-stAt<8000)return Promise.resolve(ST);
  return call('/api/auth/status',id?{id:id}:undefined,true).then(function(x){
    if(x.s===200&&x.j.ok){if(!id){ST=x.j;stAt=Date.now();ST.dl=stAt+(x.j.stepup_secs||0)*1000;try{D.dispatchEvent(new CustomEvent('board:auth-status',{detail:ST}))}catch(e){}}return x.j}
    return {ok:false,error:x.j.error||(x.s===0?'network':'status'),code:x.s}})}
var gone=false;
function toSignin(){if(gone||location.pathname.indexOf('/signin')===0)return;gone=true;
  location.href='/signin?next='+encodeURIComponent(location.pathname+location.search)}
function copy(text){try{if(navigator.clipboard&&navigator.clipboard.writeText)return navigator.clipboard.writeText(text).then(function(){return true},function(){return fb()})}catch(e){}return Promise.resolve(fb());
  function fb(){try{var t=D.createElement('textarea');t.value=text;t.setAttribute('readonly','');t.style.cssText='position:fixed;left:-9999px;top:0';D.body.appendChild(t);t.select();var ok=D.execCommand('copy');t.remove();return ok}catch(e){return false}}}
function toast(t,k){try{if(window.boardToast)window.boardToast(t,{kind:k||'info'})}catch(e){}}

/* ---------- one sheet shape for everything here: a bottom sheet on a phone, a centred card on a desktop ---------- */
function sheet(o){o=o||{};var ov=el('div','au-ovl'),sh=el('div','au-sh'+(o.wide?' wide':'')),closed=false,keyH=null;ov.appendChild(sh);
  sh.setAttribute('role',o.alert?'alertdialog':'dialog');sh.setAttribute('aria-modal','true');if(o.label)sh.setAttribute('aria-label',o.label);
  sh.innerHTML='<div class="au-grab" aria-hidden="true"></div>';
  var head=el('div','au-hd','<span class="au-hi'+(o.tone?' '+o.tone:'')+'">'+ic(o.icon||I.shield,22)+'</span><div><h2></h2><p class="au-sub"></p></div><button class="au-x" type="button" data-bm-x aria-label="Close">'+ic(I.x,16)+'</button>');
  if(o.me){var hi=head.querySelector('.au-hi'),pf=ST&&ST.profile;if(hi&&pf&&(pf.picture||pf.name||pf.login)){hi.innerHTML='';hi.classList.add('me');hi.style.backgroundImage='url(/api/avatar?v='+encodeURIComponent((pf.v||pf.initials||'')+'.'+(pf.colour||''))+')';if(pf.colour)hi.style.boxShadow='0 0 0 2px '+pf.colour}}  /* 0.93.0: the owner's profile picture on the sheets that are about you */
  head.querySelector('h2').textContent=o.title||'';var sub=head.querySelector('.au-sub');if(o.sub)sub.textContent=o.sub;else sub.hidden=true;
  var body=el('div','au-bd');sh.appendChild(head);sh.appendChild(body);
  function close(){if(closed)return;closed=true;var m=BM();
    if(m){try{m.shut(ov)}catch(e){}}else if(keyH)D.removeEventListener('keydown',keyH,true);
    var gonef=function(){if(ov.parentNode)ov.parentNode.removeChild(ov)};
    if(calm())gonef();else{ov.classList.add('out');setTimeout(gonef,170)}
    if(o.onClose)try{o.onClose()}catch(e){}}
  var api={el:ov,sh:sh,body:body,head:head,close:close,title:function(t,s){head.querySelector('h2').textContent=t;if(s!=null){sub.textContent=s;sub.hidden=!s}},
    focus:function(e){setTimeout(function(){if(closed)return;try{(e||sh).focus({preventScroll:true})}catch(x){}},40)},isOpen:function(){return !closed}};
  D.body.appendChild(ov);
  var m=BM();
  if(m)m.open(ov,{close:close,scrim:o.scrim===undefined?true:o.scrim});
  else{keyH=function(ev){if(ev.key==='Escape'){ev.preventDefault();ev.stopPropagation();close()}};D.addEventListener('keydown',keyH,true);
    ov.addEventListener('click',function(ev){if(ev.target===ov&&o.scrim!==false)close();var x=ev.target.closest&&ev.target.closest('[data-bm-x]');if(x&&ov.contains(x))close()});
    var prev=D.activeElement;var c0=close;close=function(){c0();try{if(prev&&D.contains(prev))prev.focus()}catch(e){}};api.close=close}
  sh.setAttribute('tabindex','-1');return api}

/* ---------- fingerprint (only inside the Android app, which offers window.CCBio; nowhere else does any of this show) ----------
   The phone does the whole exchange itself (nonce, fingerprint, signature) and tells the page one word. The page never sees a
   key or a signature, and never trusts that word: after "ok" it reads the status again and only believes a real step-up. */
var BIO={cb:{},n:0,
  has:function(){try{return !!window.CCBio&&typeof window.CCBio.available==='function'}catch(e){return false}},
  state:function(){try{return String(window.CCBio.available())}catch(e){return ''}},
  run:function(m){return new Promise(function(res){var id='b'+(++BIO.n);BIO.cb[id]=res;try{try{window.CCBio[m](id,window.__ccSettingsKey||'')}catch(e1){window.CCBio[m](id)}}catch(e){delete BIO.cb[id];res('failed')}})},
  _done:function(id,r){var f=BIO.cb[id];if(f){delete BIO.cb[id];f(String(r))}}};
var BIO_SAY={invalid:'Fingerprints changed, so it was turned off. Use your code, then turn it on again.',
  limited:'Too many tries. Wait a few minutes.',
  failed:'Fingerprint didn’t work. Try again or use your code.',stepup:'Use your code first.',signin:'Sign in this phone first.'};

/* ---------- step-up ---------- */
var up=null,shutAt=0;  /* shutAt: when a sheet was last closed without a code */
function stepup(why,opts){if(up)return up.p;LP.had=false;
  var res,p=new Promise(function(r){res=r}),done=false,recov=false;
  var pfx=ST&&ST.profile&&ST.profile.display&&ST.profile.display!=='You'?', '+ST.profile.display:'';var S=sheet({title:'Confirm it’s you'+pfx,sub:why||'Enter your authenticator code.',label:'Confirm it’s you',icon:I.shield,me:true,onClose:function(){up=null;if(!done){done=true;shutAt=Date.now();res(false)}}});
  up={p:p,s:S,idle:!!(opts&&opts.idle),elsewhere:function(){finish(true,true)}};
  function finish(ok,known){if(done)return;done=true;if(ok&&!known){if(ST){ST.stepup=true;ST.stepup_secs=ST.stepup_len||900;ST.dl=Date.now()+ST.stepup_secs*1000}}res(ok);S.close()}
  function form(){S.body.innerHTML='<form class="au-f" autocomplete="off" novalidate><label class="au-lb" for="au-su"></label>'+
    '<input class="au-in au-code" id="au-su" inputmode="numeric" autocomplete="one-time-code" maxlength="6" pattern="[0-9]*" aria-describedby="au-sm">'+
    '<p class="au-msg" id="au-sm" role="status" aria-live="polite"></p><button class="au-btn pri" type="submit">Confirm</button>'+
    '<button class="au-link" type="button" data-sw>Use recovery code</button><p class="au-fine">Good for '+mins(ST&&ST.stepup_len)+'.</p></form>';
    var f=S.body.querySelector('form'),inp=f.querySelector('input'),msg=f.querySelector('.au-msg'),btn=f.querySelector('.au-btn.pri'),lb=f.querySelector('label'),sw=f.querySelector('[data-sw]'),busy=false;
    function mode(){inp.value='';inp.classList.toggle('txt',recov);inp.classList.remove('bad');msg.textContent='';msg.className='au-msg';
      lb.textContent=recov?'Recovery code':'Authenticator code';
      if(recov){inp.removeAttribute('inputmode');inp.removeAttribute('pattern');inp.maxLength=11;inp.autocomplete='off';inp.placeholder='ABCDE-FGHIJ'}
      else{inp.setAttribute('inputmode','numeric');inp.setAttribute('pattern','[0-9]*');inp.maxLength=6;inp.autocomplete='one-time-code';inp.placeholder=''}
      sw.textContent=recov?'Use authenticator code':'Use recovery code';S.focus(inp)}
    function say(t,k){msg.textContent=t;msg.className='au-msg'+(k?' '+k:'')}
    function go(){if(busy)return;var v=inp.value.trim();if(recov?v.length<10:v.length!==6){say(recov?'Enter the full code, like ABCDE-FGHIJ.':'Enter the 6 digits.','err');inp.classList.add('bad');return}
      busy=true;btn.disabled=true;say('Checking…');
      call('/api/auth/stepup',recov?{recovery:v}:{code:v},true).then(function(x){busy=false;btn.disabled=false;
        if(x.s===200){say('Confirmed','ok');finish(true);return}
        inp.classList.add('bad');
        if(x.s===429)say('Too many tries. Wait a few minutes.','err');
        else if(x.s===401){S.close();toSignin()}
        else if(x.s===400)say(recov?'That code didn’t work. Each works once.':'That code didn’t match. Wait for the next one.','err');
        else if(x.s===403)say('Only the owner can confirm.','err');
        else say('Can’t connect. Try again.','err');
        inp.select()})}
    f.addEventListener('submit',function(ev){ev.preventDefault();go()});
    inp.addEventListener('input',function(){inp.classList.remove('bad');if(recov)inp.value=inp.value.toUpperCase().replace(/[^A-Z0-9-]/g,'');else inp.value=inp.value.replace(/\D/g,'').slice(0,6);if(!recov&&inp.value.length===6)go()});
    sw.addEventListener('click',function(){recov=!recov;mode()});mode()}
  function none(){S.body.innerHTML='<p class="au-p">No authenticator set up yet.</p><a class="au-btn pri" href="/signin">Set up</a>'}
  form();
  function addBio(){var f=S.body.querySelector('form');if(!f||S.body.querySelector('[data-bio]'))return;
    var b=el('button','au-btn pri','Use fingerprint');b.type='button';b.setAttribute('data-bio','');f.insertAdjacentElement('beforebegin',b);
    var msg=f.querySelector('.au-msg'),busy=false;
    function go(){if(busy||done)return;busy=true;b.disabled=true;
      BIO.run('confirm').then(function(r){busy=false;b.disabled=false;if(done||!S.isOpen())return;
        if(r==='ok'){status(true).then(function(s){if(s&&s.ok&&s.stepup){msg.textContent='Confirmed';msg.className='au-msg ok';finish(true)}else{msg.textContent=BIO_SAY.failed;msg.className='au-msg err'}})}
        else if(r!=='cancelled'){msg.textContent=BIO_SAY[r]||BIO_SAY.failed;msg.className='au-msg err'}})}
    b.addEventListener('click',go);if(!(opts&&opts.wait))go()}
  status(false).then(function(s){if(s&&s.ok&&!s.totp&&S.isOpen())none();else if(s&&s.ok&&!s.device&&S.isOpen()){S.close();toSignin()}
    else if(!(opts&&opts.code)&&s&&s.ok&&s.bio&&s.totp&&S.isOpen()&&BIO.has()&&BIO.state()==='ready')addBio()});
  return p}

/* ---------- a small yes/no sheet that names what it will do ---------- */
function confirmSheet(o){return new Promise(function(res){var ans=false;
  var S=sheet({title:o.title,sub:o.sub,label:o.title,icon:o.icon||I.shield,tone:o.danger?'warn':'',alert:true,scrim:false,onClose:function(){res(ans)}});
  S.body.innerHTML='<p class="au-p"></p><button class="au-btn '+(o.danger?'dzp':'pri')+'" type="button" data-y></button><button class="au-btn" type="button" data-n>Cancel</button>';
  S.body.querySelector('.au-p').textContent=o.text||'';S.body.querySelector('[data-y]').textContent=o.ok||'Confirm';
  S.body.querySelector('[data-y]').addEventListener('click',function(){ans=true;S.close()});S.body.querySelector('[data-n]').addEventListener('click',function(){S.close()});
  S.focus(S.body.querySelector('[data-n]'))})}

/* ---------- approve a waiting device: type the code the new device shows ---------- */
function approve(opts){opts=opts||{};
  var S=sheet({title:'Approve a device',sub:'Enter the code it shows.',label:'Approve a device',icon:I.plus});
  S.body.innerHTML='<div class="au-waiting"></div><form class="au-f" autocomplete="off" novalidate><label class="au-lb" for="au-ap">Code</label>'+
    '<input class="au-in au-code txt" id="au-ap" maxlength="9" autocapitalize="characters" autocomplete="off" spellcheck="false" placeholder="ABCD EFGH" aria-describedby="au-am">'+
    '<p class="au-msg" id="au-am" role="status" aria-live="polite"></p><button class="au-btn pri" type="submit">Approve</button></form>'+
    '<p class="au-fine">Only approve a device you know. Codes last 10 min.</p>';
  var f=S.body.querySelector('form'),inp=f.querySelector('input'),msg=f.querySelector('.au-msg'),btn=f.querySelector('.au-btn'),wt=S.body.querySelector('.au-waiting'),busy=false,okd=false;
  function say(t,k){msg.textContent=t;msg.className='au-msg'+(k?' '+k:'')}
  status(true).then(function(s){if(!s||!s.ok||!S.isOpen())return;var L=s.pending||[];
    wt.innerHTML=L.length?'<p class="au-p"><b>Waiting now:</b> '+L.map(function(r){return esc(r.name)+' ('+Math.max(1,Math.round(r.secs/60))+' min)'}).join(', ')+'</p>':''});
  inp.addEventListener('input',function(){inp.classList.remove('bad');var v=inp.value.toUpperCase().replace(/[^A-Z0-9]/g,'').slice(0,8);inp.value=v.length>4?v.slice(0,4)+' '+v.slice(4):v});
  f.addEventListener('submit',function(ev){ev.preventDefault();if(busy||okd)return;var v=inp.value.replace(/[^A-Za-z0-9]/g,'');
    if(v.length!==8){say('The code has 8 characters.','err');inp.classList.add('bad');return}
    busy=true;btn.disabled=true;say('Checking…');
    call('/api/auth/approve',{code:v}).then(function(x){busy=false;btn.disabled=false;
      if(x.s===200){okd=true;say('Approved.','ok');btn.textContent='Done';btn.type='button';btn.onclick=function(){S.close()};inp.disabled=true;toast('Device approved','ok');status(true);if(opts.done)opts.done();return}
      inp.classList.add('bad');
      if(x.s===429)say('Too many wrong codes. Wait a few minutes.','err');
      else if(x.s===400)say('No device is waiting with that code.','err');
      else if(x.s===403&&x.j.error==='stepup_required')say('Cancelled. Nothing approved.','err');
      else if(x.s===401)say('This device isn’t signed in.','err');
      else say('Can’t connect. Try again.','err')})});
  S.focus(inp);return S}

/* ---------- authenticator setup: QR drawn here from the otpauth link, plus the plain key ---------- */
function mins(n){n=Math.round((n||900)/60);return n>=60?(n/60)+' h':n+' min'}
function groups(k){return String(k).replace(/(.{4})/g,'$1 ').trim()}
function setupTotp(host,o){o=o||{};var secret='';
  host.innerHTML='<div class="au-skel"></div>';
  var body={};if(o.boot)body.bootstrap_code=o.boot;
  function fail(x,where){var e=x.j.error;
    if(e==='bootstrap_code_required'||e==='bad_bootstrap_code'){if(o.onBoot)return o.onBoot(e);host.innerHTML='<p class="au-msg err">That @@SHORT@@ code didn’t work. Get a new one.</p>';return}
    if(x.s===429){host.innerHTML='<p class="au-msg err">Too many tries. Wait a few minutes.</p>';return}
    if(e==='stepup_required'){host.innerHTML='<p class="au-p">Confirm first to replace it.</p><button class="au-btn pri" type="button" data-retry>Confirm</button>';host.querySelector('[data-retry]').onclick=function(){setupTotp(host,o)};return}
    if(x.s===401){toSignin();return}
    host.innerHTML='<p class="au-msg err">Couldn’t start. Try again.</p><button class="au-btn" type="button" data-retry>Try again</button>';host.querySelector('[data-retry]').onclick=function(){setupTotp(host,o)}}
  call('/api/auth/totp/begin',body).then(function(x){
    if(x.s!==200||!x.j.ok)return fail(x);
    secret=x.j.secret;var uri=x.j.uri,qr=window.boardQR?window.boardQR.svg(uri,220):'';
    host.innerHTML=(qr?'<p class="au-p">Scan with your authenticator app.</p><div class="au-qr">'+qr+'</div><p class="au-p" style="text-align:center">Or type this key:</p>':'<p class="au-p">Type this key into your app:</p>')+
      '<code class="au-key" data-key></code><div class="au-row" style="justify-content:center;margin-top:8px"><button class="au-btn sm" type="button" data-copy>'+ic(I.copy,16)+'Copy key</button></div>'+
      '<form class="au-f" autocomplete="off" novalidate><label class="au-lb" for="au-tc">6-digit code from the app</label>'+
      '<input class="au-in au-code" id="au-tc" inputmode="numeric" autocomplete="one-time-code" maxlength="6" pattern="[0-9]*" aria-describedby="au-tm"><p class="au-msg" id="au-tm" role="status" aria-live="polite"></p>'+
      '<button class="au-btn pri" type="submit">Confirm</button></form>';
    host.querySelector('[data-key]').textContent=groups(secret);
    host.querySelector('[data-copy]').onclick=function(ev){var b=ev.currentTarget;copy(secret).then(function(ok){b.lastChild.textContent=ok?'Copied':'Select and copy'})};
    var f=host.querySelector('form'),inp=f.querySelector('input'),msg=f.querySelector('.au-msg'),btn=f.querySelector('.au-btn'),busy=false;
    function say(t,k){msg.textContent=t;msg.className='au-msg'+(k?' '+k:'')}
    function go(){if(busy)return;var v=inp.value.trim();if(v.length!==6){say('Enter the 6 digits.','err');inp.classList.add('bad');return}
      busy=true;btn.disabled=true;say('Checking…');var b2={code:v};if(o.boot)b2.bootstrap_code=o.boot;
      call('/api/auth/totp/confirm',b2).then(function(y){busy=false;btn.disabled=false;
        if(y.s===200&&y.j.ok){say('Set up','ok');if(o.onDone)o.onDone();return}
        inp.classList.add('bad');
        if(y.s===429)say('Too many wrong codes. Wait a few minutes.','err');
        else if(y.s===400)say('That code didn’t match. Wait for the next one.','err');
        else if(y.j.error==='bad_bootstrap_code'||y.j.error==='bootstrap_code_required'){if(o.onBoot)o.onBoot(y.j.error);else say('@@SHORT@@ code expired. Start again.','err')}
        else if(y.j.error==='stepup_required')say('Cancelled. Nothing changed.','err');
        else say('Can’t connect. Try again.','err');inp.select()})}
    f.addEventListener('submit',function(ev){ev.preventDefault();go()});
    inp.addEventListener('input',function(){inp.classList.remove('bad');inp.value=inp.value.replace(/\D/g,'').slice(0,6);if(inp.value.length===6)go()})})}

/* ---------- idle-based step-up: activity keeps the "confirmed" window open (0.80.6) ----------
   The server slides the window on every allowed sensitive request and every terminal keystroke. This covers the rest: while a
   step-up is valid, pointer / key / wheel / touch activity on the page sends POST /api/auth/keepalive at most once a minute.
   Typing inside the terminal iframe never reaches the page, so focus moving into it counts (the server covers the keystrokes). */
var KA={act:false,last:0};
function kaMark(){if(ST&&ST.stepup)KA.act=true}
['pointerdown','keydown','wheel','touchstart'].forEach(function(n){D.addEventListener(n,kaMark,{passive:true,capture:true})});
var mvAt=0;D.addEventListener('pointermove',function(){var t=Date.now();if(t-mvAt>2000){mvAt=t;kaMark()}},{passive:true,capture:true});
window.addEventListener('blur',function(){setTimeout(function(){var a=D.activeElement;
  if(a&&a.tagName==='IFRAME'&&String(a.title||'').indexOf('Terminal:')===0)kaMark()},0)});
/* When the time runs out, ask at once instead of at the next click. The server is asked first (typing in a terminal, or another tab,
   may have kept the window open), and only a page in view asks: a hidden one does so when it is next looked at. Closing the sheet
   leaves the page view only and it does not ask again by itself. A code given in another tab closes this one's sheet. */
var LP={had:false,busy:false,next:0,seen:0};  /* had: this page was confirmed and has not asked since; seen: when it last came into view */
function inView(){return D.visibilityState!=='hidden'}
function lapsed(){var t=Date.now();if(LP.busy||t<LP.next||!inView())return;LP.busy=true;LP.next=t+15000;
  status(true).then(function(s){LP.busy=false;if(!s||!s.ok)return;  /* not reachable: a later tick tries again */
    if(up){if(up.idle&&s.stepup)up.elsewhere();return}
    if(s.stepup||!LP.had||!inView())return;LP.had=false;
    if(s.mode==='on'&&s.totp)stepup('Your confirmed time ran out. Enter your code to carry on.',{idle:true,wait:Date.now()-LP.seen>30000})})}
D.addEventListener('visibilitychange',function(){if(inView()){LP.seen=Date.now();LP.next=0;kaTick()}});
function kaTick(){if(!ST||location.pathname.indexOf('/signin')===0)return;var t=Date.now();
  if(ST.stepup&&!up)LP.had=true;
  if(ST.stepup&&ST.dl&&t>ST.dl+1000){ST.stepup=false;ST.stepup_secs=0;KA.act=false;LP.next=0}  /* lapsed: no keep-alives until a new code */
  if(up?up.idle:LP.had&&!ST.stepup){lapsed();return}
  if(!ST.stepup)return;
  if(!KA.act||t-KA.last<60000)return;KA.act=false;KA.last=t;
  call('/api/auth/keepalive',{},true).then(function(x){
    if(x.s===200){if(x.j.ok){ST.stepup_secs=x.j.stepup_secs;ST.dl=Date.now()+x.j.stepup_secs*1000}else{ST.stepup=false;ST.stepup_secs=0}}})}
setInterval(kaTick,5000);

/* ---------- the fetch layer ---------- */
function same(u){try{return new URL(u,location.href).origin===location.origin}catch(e){return false}}
window.fetch=function(input,init){
  var url=typeof input==='string'?input:(input&&input.url)||String(input);
  if(!same(url))return of(input,init);
  var spare=null;try{if(typeof Request!=='undefined'&&input instanceof Request)spare=input.clone()}catch(e){}
  return of(input,init).then(function(r){
    if(r.status!==403&&r.status!==401)return r;
    if((r.headers.get('content-type')||'').indexOf('json')<0)return r;
    return r.clone().json().then(function(j){
      if(r.status===403&&j&&j.error==='stepup_required')return stepup().then(function(ok){return ok?of(spare||input,init):r});
      if(r.status===401&&j&&(j.error==='device_required'||j.error==='device_invalid')){toSignin();return r}
      return r},function(){return r})})};

/* app downloads are links: with sign-in on and no step-up yet, the click waits for the sheet. Off (or not yet known to be on): untouched. */
var GUARD=/^\/(api\/control\/apps\/(?!changelog|report)[^?]+|api\/control\/companion\/apk|api\/windows\/ClaudeControl\.exe|api\/usage\/(tray|install)\.ps1)(\?|$)/;
D.addEventListener('click',function(e){var a=e.target&&e.target.closest&&e.target.closest('a[href]');if(!a||a.getAttribute('data-au-ok'))return;
  var h=a.getAttribute('href')||'';if(!GUARD.test(h))return;if(ST&&(ST.mode!=='on'||ST.stepup))return;
  e.preventDefault();e.stopPropagation();
  status(true).then(function(s){var go=function(){a.setAttribute('data-au-ok','1');a.click();a.removeAttribute('data-au-ok')};
    if(s&&s.ok&&s.mode==='on'&&!s.stepup)stepup('Installing an app needs a fresh code.').then(function(ok){if(ok)go()});else go()})},true);

window.boardAuth={status:status,stepup:stepup,approve:approve,confirm:confirmSheet,sheet:sheet,api:call,setupTotp:setupTotp,toSignin:toSignin,esc:esc,copy:copy,ic:ic,I:I,el:el,toast:toast,groups:groups,
  cached:function(){return ST},closedAt:function(){return shutAt},keepalive:kaTick,
  avatarUrl:function(){var p=ST&&ST.profile;return p&&(p.picture||p.name||p.login)?'/api/avatar?v='+encodeURIComponent((p.v||p.initials||'')+'.'+(p.colour||'')):''}};
window.boardBio={has:BIO.has,state:BIO.state,run:BIO.run,_done:BIO._done};
/* one quiet status read, so the download guard knows the mode; the Overview's own script reads it again when it needs more */
if(location.pathname.indexOf('/signin')!==0)status(true);
})();
