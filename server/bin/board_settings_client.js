/* board_settings_client.js (0.99.0): settings saved with the profile, page side. Inlined by board_settings.head_script() straight
   after <meta charset>, so it runs BEFORE any other script and can seed localStorage from the server's document.
   - window.__BSET = {names:[key patterns], doc:{v,keys:{k:{v,t}}}|null, now}
   - localStorage stays the cache: this only mirrors allow-listed keys. Per-key times live in localStorage 'board-sync-meta'
     ({ts:{key:ms}, dirty:{key:1}}); a device with a newer time than the server pushes, a server with a newer time wins.
   - Writes (setItem / removeItem on an allow-listed key) are queued and pushed 1.5 s later, in one POST; a failure keeps them
     dirty and they go with the next change, the next focus or the 60 s timer.
   - A later pull that changes something fires 'board:settings' on document ({detail:{changed:[keys]}}) and applies the theme.
   Every localStorage access is in try/catch (private windows, blocked storage): without it the page just behaves as before. */
/* The owner's profile (0.99.0): window.boardMe() is who the page calls the owner: {name, colour, initials, picture, v, login, set}.
   name = the profile name, else the sign-in login's first name part, else 'You' (decided by the server: board_auth.display_name).
   window.__ME is inlined with the page; 'board:auth-status' (the sign-in layer) refreshes it. 'board:me' fires when it changes.
   boardMe.you(text) swaps a leading/standalone 'You' for the name; --me is the profile colour (or unset). */
(function(){
  var M=window.__ME||{},root=document.documentElement;
  function paint(){try{if(M.colour)root.style.setProperty('--me',M.colour);else root.style.removeProperty('--me')}catch(e){}}
  function me(){return {name:M.display||'You',lc:(M.display&&M.display!=='You')?M.display:'you',colour:M.colour||'',initials:M.initials||'',picture:!!M.picture,v:M.v||'',login:M.login||'',set:!!M.set,img:'/api/avatar?v='+encodeURIComponent((M.v||M.initials||'')+'.'+(M.colour||'').slice(1))}}
  window.boardMe=me;paint();
  document.addEventListener('board:auth-status',function(e){var p=e&&e.detail&&e.detail.profile;if(!p)return;
    var was=JSON.stringify(M);M=p;if(JSON.stringify(M)!==was){window.__ME=M;paint();try{document.dispatchEvent(new CustomEvent('board:me',{detail:me()}))}catch(x){}}});
})();
(function(){
  var B=window.__BSET;if(!B||window.__bsetOn)return;window.__bsetOn=1;
  var LS,META='board-sync-meta',RX=[],ms={ts:{},dirty:{}},timer=0,flying=false,errs=0;
  try{LS=window.localStorage;LS.getItem(META)}catch(e){return}
  (B.names||[]).forEach(function(p){try{RX.push(new RegExp('^(?:'+p+')$'))}catch(e){}});
  function ok(k){if(typeof k!=='string'||k.length>64)return false;for(var i=0;i<RX.length;i++)if(RX[i].test(k))return true;return false}
  var gi=Storage.prototype.getItem,si=Storage.prototype.setItem,ri=Storage.prototype.removeItem;
  function raw(k){try{return gi.call(LS,k)}catch(e){return null}}
  function put(k,v){try{if(v===null)ri.call(LS,k);else si.call(LS,k,v)}catch(e){}}
  try{var m=JSON.parse(raw(META)||'{}');if(m&&typeof m==='object'){ms.ts=m.ts||{};ms.dirty=m.dirty||{}}}catch(e){}
  function saveMeta(){try{si.call(LS,META,JSON.stringify(ms))}catch(e){}}
  var changed=[],rej={};
  function applyDoc(doc,quiet){
    if(!doc||!doc.keys)return;var push=false,ch=[];
    Object.keys(doc.keys).forEach(function(k){
      if(!ok(k))return;var e=doc.keys[k],t=ms.ts[k]||0;
      if(e.t>t){var cur=raw(k);if(cur!==e.v){put(k,e.v);ch.push(k)}ms.ts[k]=e.t;delete ms.dirty[k]}
      else if(e.t<t){ms.dirty[k]=1;push=true}
      else if(ms.dirty[k]&&raw(k)===e.v)delete ms.dirty[k]});
    /* keys this device has that the server has never heard of: first run on this device, or the server was reset */
    try{for(var i=0;i<LS.length;i++){var k=LS.key(i);if(ok(k)&&!doc.keys[k]&&rej[k]!==raw(k)){if(!ms.ts[k])ms.ts[k]=1;ms.dirty[k]=1;push=true}}}catch(e){}
    saveMeta();
    if(ch.length){changed=changed.concat(ch);if(!quiet)announce()}
    if(push)queue()}
  function announce(){var c=changed;changed=[];try{
    if(c.indexOf('board-theme')>=0){var t=raw('board-theme'),d=document.documentElement;if(t==='dark'||t==='light')d.dataset.theme=t;else if(t==='auto')delete d.dataset.theme}
    if(c.indexOf('board-style')>=0&&window.boardStyle)window.boardStyle.set(raw('board-style')||'default');
    document.dispatchEvent(new CustomEvent('board:settings',{detail:{changed:c}}))}catch(e){}}
  function queue(){if(timer)return;timer=setTimeout(flush,1500)}
  function flush(){timer=0;if(flying)return queue();var keys={},n=0;
    Object.keys(ms.dirty).forEach(function(k){if(!ok(k)){delete ms.dirty[k];return}var v=raw(k);keys[k]={v:v,t:ms.ts[k]||Date.now()};n++});
    if(!n){saveMeta();return}
    flying=true;
    window.fetch('/api/auth/settings/save',{method:'POST',credentials:'same-origin',keepalive:true,headers:{'X-Board':'1','Content-Type':'application/json'},body:JSON.stringify({keys:keys})})
      .then(function(r){return r.json().then(function(j){return {s:r.status,j:j||{}}},function(){return {s:r.status,j:{}}})})
      .then(function(x){flying=false;
        if(x.s===200&&x.j.ok){errs=0;Object.keys(keys).forEach(function(k){if(raw(k)===keys[k].v&&ms.ts[k]===keys[k].t)delete ms.dirty[k]});
          (x.j.rejected||[]).forEach(function(r){rej[r.key]=raw(r.key);delete ms.dirty[r.key]});applyDoc(x.j,false);saveMeta()}
        else if(x.s===401||x.s===403||x.s===404){/* not signed in as the owner here (or an older board): stay local, try again later */errs=9}
        else errs++;
        if(Object.keys(ms.dirty).length&&errs<9){clearTimeout(timer);timer=setTimeout(flush,errs?Math.min(60000,3000*Math.pow(2,errs)):1500)}},
        function(){flying=false;errs++;if(errs<9)timer=setTimeout(flush,Math.min(60000,3000*Math.pow(2,errs)))})}
  function pull(){if(flying||Object.keys(ms.dirty).length)return;
    window.fetch('/api/auth/settings',{credentials:'same-origin',headers:{'X-Board':'1'}}).then(function(r){return r.ok?r.json():null},function(){return null})
      .then(function(j){if(j&&j.ok){errs=0;applyDoc(j,false)}},function(){})}
  function touch(k){if(!ok(k))return;delete rej[k];ms.ts[k]=Date.now();ms.dirty[k]=1;saveMeta();queue()}
  Storage.prototype.setItem=function(k,v){var was=this===LS&&ok(k)?raw(k):null;si.call(this,k,v);if(this===LS&&ok(k)&&was!==String(v))touch(k)};
  Storage.prototype.removeItem=function(k){var had=this===LS&&ok(k)&&raw(k)!==null;ri.call(this,k);if(had)touch(k)};
  window.boardSettings={sync:pull,flush:flush,dirty:function(){return Object.keys(ms.dirty)},keys:function(){return Object.keys(ms.ts).filter(ok)}};
  /* seed now (synchronously) so the page's scripts see the server's values; with no inlined document, fetch it */
  if(B.doc)applyDoc(B.doc,true);else pull();
  /* first paint may need the theme right away: the page's own head script reads localStorage after this one */
  document.addEventListener('visibilitychange',function(){if(!document.hidden)pull()});
  window.addEventListener('online',function(){if(Object.keys(ms.dirty).length)queue();else pull()});
  window.addEventListener('pagehide',function(){if(Object.keys(ms.dirty).length)flush()});
  setInterval(pull,60000);
})();
