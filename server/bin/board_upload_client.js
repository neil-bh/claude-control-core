/* board_upload_client.js: the ONE browser client for the resumable upload protocol of board_upload.py
   (/api/files/uploads). 0.56.0: factored out of Files (board_files.py) so the board's message box and terminal panel
   attach through the same code: Files and the board each make an engine; neither keeps a second copy.

   window.BoardUpload.engine(opts) -> E
     opts: tag   'files' | 'attach'  (which page's uploads these are; the IndexedDB records carry it, so each page
                                      resumes only its own after a reload)
           par   files at once (2);  max  the most @@HOST@@ takes (bytes);  attach  true: every upload asks @@HOST@@
                                      for the file's path when it is done (j.path), for a message that names it
           onPaint()   called (at most every 250 ms) when anything a tray shows has changed
           onDone(j)   called once per finished upload (j.item, j.path)
     E.add(files, {cap, proj, ctx}) -> the new jobs (queued and started)
     E.act(a, k)   pause | resume | retry | cancel  on job k
     E.match(f)    the file of an interrupted upload ("need": a reload of a big one) chosen again: it carries on
     E.restore(filter) -> Promise: the unfinished uploads of this tag (IndexedDB + @@HOST@@'s list) back as jobs
     E.live(j), E.speed(j), E.jobs, E.max, E.want, E.CH, E.PAR, E.set({...})
   A job: {k, f, name, size, cap, proj, ctx, id, off, fly, st, err, item, path}; st = queued | up | check (re-hashing
   what @@HOST@@ has) | wait (link down) | paused | need (after a reload: choose the file again) | err | done | gone.

   8 MB chunks, read with File.slice: memory stays at a chunk or two whatever the file's size. Each chunk goes to the
   offset @@HOST@@ says it has, so a dropped link or a reloaded page carries on where it stopped. The page hashes the
   file (sha256, below) while it sends it and the last chunk carries the hash; @@HOST@@ checks it. */
(function(){
if(window.BoardUpload)return;
/* sha256, a running one (WebCrypto has none): update() as chunks go, clone() to finish early for the last chunk */
var SHAK=new Int32Array([0x428a2f98,0x71374491,-0x4a3f0431,-0x164a245b,0x3956c25b,0x59f111f1,-0x6dc07d5c,-0x54e3a12b,-0x27f85568,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,-0x7f214e02,-0x6423f959,-0x3e640e8c,-0x1b64963f,-0x1041b87a,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,-0x67c1aeae,-0x57ce3993,-0x4ffcd838,-0x40a68039,-0x391ff40d,-0x2a586eb9,0x06ca6351,0x14292967,0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,-0x7e3d36d2,-0x6d8dd37b,-0x5d40175f,-0x57e599b5,-0x3db47490,-0x3893ae5d,-0x2e6d17e7,-0x2966f9dc,-0xbf1ca7b,0x106aa070,0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,0x748f82ee,0x78a5636f,-0x7b3787ec,-0x7338fdf8,-0x6f410006,-0x5baf9315,-0x41065c09,-0x398e870e]);
function Sha(){this.h=new Int32Array([0x6a09e667,-0x4498517b,0x3c6ef372,-0x5ab00ac6,0x510e527f,-0x64fa9774,0x1f83d9ab,0x5be0cd19]);this.b=new Uint8Array(64);this.n=0;this.len=0;this.w=new Int32Array(64)}
Sha.prototype.blk=function(d,o){var w=this.w,h=this.h,K=SHAK,i,x,y,a=h[0],b=h[1],c=h[2],dd=h[3],e=h[4],f=h[5],g=h[6],hh=h[7],t1,t2;
  for(i=0;i<16;i++)w[i]=d[o+4*i]<<24|d[o+4*i+1]<<16|d[o+4*i+2]<<8|d[o+4*i+3];
  for(i=16;i<64;i++){x=w[i-15];y=w[i-2];w[i]=(((x>>>7|x<<25)^(x>>>18|x<<14)^(x>>>3))+w[i-7]+((y>>>17|y<<15)^(y>>>19|y<<13)^(y>>>10))+w[i-16])|0}
  for(i=0;i<64;i++){t1=(hh+((e>>>6|e<<26)^(e>>>11|e<<21)^(e>>>25|e<<7))+((e&f)^(~e&g))+K[i]+w[i])|0;t2=(((a>>>2|a<<30)^(a>>>13|a<<19)^(a>>>22|a<<10))+((a&b)^(a&c)^(b&c)))|0;hh=g;g=f;f=e;e=(dd+t1)|0;dd=c;c=b;b=a;a=(t1+t2)|0}
  h[0]=h[0]+a|0;h[1]=h[1]+b|0;h[2]=h[2]+c|0;h[3]=h[3]+dd|0;h[4]=h[4]+e|0;h[5]=h[5]+f|0;h[6]=h[6]+g|0;h[7]=h[7]+hh|0};
Sha.prototype.update=function(d){var i=0,n=d.length,t;this.len+=n;
  if(this.n){t=Math.min(64-this.n,n);this.b.set(d.subarray(0,t),this.n);this.n+=t;i=t;if(this.n===64){this.blk(this.b,0);this.n=0}}
  for(;i+64<=n;i+=64)this.blk(d,i);if(i<n){this.b.set(d.subarray(i),0);this.n=n-i}return this};
Sha.prototype.clone=function(){var s=new Sha();s.h.set(this.h);s.b.set(this.b);s.n=this.n;s.len=this.len;return s};
Sha.prototype.hex=function(){var s=this.clone(),L=this.len,bits=L*8,hi=Math.floor(bits/4294967296),lo=bits>>>0,p=new Uint8Array(Math.ceil((L+9)/64)*64-L),k=p.length;p[0]=0x80;p[k-8]=hi>>>24;p[k-7]=hi>>>16&255;p[k-6]=hi>>>8&255;p[k-5]=hi&255;p[k-4]=lo>>>24;p[k-3]=lo>>>16&255;p[k-2]=lo>>>8&255;p[k-1]=lo&255;
  s.update(p);var o='';for(var i=0;i<8;i++)o+=('00000000'+(s.h[i]>>>0).toString(16)).slice(-8);return o};

function upFetch(m,p,b){return fetch(p,{method:m,cache:'no-store',headers:{'X-Board':'1','Content-Type':'application/json'},body:b?JSON.stringify(b):undefined})
  .then(function(r){return r.json().catch(function(){return {}}).then(function(j){j.status=r.status;return j})})}
function sleepMs(ms){return new Promise(function(r){setTimeout(r,ms)})}
function fpOf(f){return [f.name,f.size,f.lastModified||0].join('|')}
/* hashing runs in 1 MB slices with a pause between, so a phone stays responsive while 8 MB chunks are hashed */
function hashIn(hs,u8){var o=0;return (function step(){if(o>=u8.length)return Promise.resolve(hs);var e=Math.min(u8.length,o+1048576);hs.update(u8.subarray(o,e));o=e;return sleepMs(0).then(step)})()}
/* a picture pasted from the clipboard comes as "image.png" (or nameless): give it a dated name */
function named(f){if(f&&(!f.name||f.name==='image.png')){try{f=new File([f],'pasted-'+new Date().toISOString().replace(/[:.]/g,'-').slice(0,19)+'.'+((f.type||'image/png').split('/')[1]||'png').replace(/[^a-z0-9]/g,''),{type:f.type})}catch(e){}}return f}

/* resuming after a reload: each upload's id is kept in IndexedDB by the file's name, size and date; a small file
   (64 MB or less) is kept there whole, so it carries on by itself; a bigger one waits for the file to be chosen again */
var DB=null;
function idb(){if(DB)return DB;DB=new Promise(function(res,rej){try{var r=indexedDB.open('claude-files-uploads',1);r.onupgradeneeded=function(){r.result.createObjectStore('up',{keyPath:'id'})};r.onsuccess=function(){res(r.result)};r.onerror=function(){rej(r.error)}}catch(e){rej(e)}});return DB}
function idbTx(mode,fn){return idb().then(function(db){return new Promise(function(res,rej){var t=db.transaction('up',mode),s=t.objectStore('up'),out=fn(s);t.oncomplete=function(){res(out&&out.result)};t.onerror=function(){rej(t.error)}})})}

function engine(o){o=o||{};
  var E={jobs:[],k:0,PAR:o.par||2,CH:8388608,max:o.max||4294967296,want:0,tag:o.tag||'files',painted:0,tick:null};
  function live(j){return j.st==='up'||j.st==='check'||j.st==='wait'}
  function paintSoon(){if(E.tick)return;var d=Math.max(0,250-(Date.now()-E.painted));E.tick=setTimeout(function(){E.tick=null;E.painted=Date.now();if(o.onPaint)o.onPaint()},d)}
  function idbPut(j){if(!j.id)return;var rec={id:j.id,tag:E.tag,ctx:j.ctx||'',fp:j.fp,name:j.name,size:j.size,cap:j.cap,proj:j.proj,at:Date.now()};if(j.size<=67108864&&j.f)rec.blob=j.f;
    idbTx('readwrite',function(s){return s.put(rec)}).catch(function(){if(rec.blob){delete rec.blob;idbTx('readwrite',function(s){return s.put(rec)}).catch(function(){})}})}
  function idbDel(j){if(j.id)idbTx('readwrite',function(s){return s['delete'](j.id)}).catch(function(){})}
  function job(f,m){m=m||{};return {k:++E.k,f:f,fp:f?fpOf(f):m.fp,name:(f&&f.name)||m.name||'file',size:(f?f.size:m.size)||0,cap:m.cap||'',proj:m.proj||'',ctx:m.ctx||'',
    id:m.id||null,off:m.off||0,fly:0,st:m.st||'queued',hs:new Sha(),hOff:0,smp:[]}}
  function pump(){var n=E.jobs.filter(live).length;E.jobs.forEach(function(j){if(n<E.PAR&&j.st==='queued'){n++;j.st='up';run(j)}});paintSoon()}
  function adopt(j,off,h2,end){if(h2&&off===end){j.hs=h2;j.hOff=off}j.off=off;j.fly=0}
  function hashTo(j,to){if(j.hOff>to){j.hs=new Sha();j.hOff=0}if(j.hOff===to)return Promise.resolve();j.st='check';paintSoon();
    return (function step(){if(j.st!=='check')return Promise.reject('stop');if(j.hOff>=to){j.st='up';return Promise.resolve()}
      var e=Math.min(to,j.hOff+E.CH);return j.f.slice(j.hOff,e).arrayBuffer().then(function(b){if(j.st!=='check')throw 'stop';return hashIn(j.hs,new Uint8Array(b))}).then(function(){if(j.st!=='check')throw 'stop';j.hOff=e;paintSoon();return step()})})()}
  function send(j,buf,hdr){return new Promise(function(res){var x=new XMLHttpRequest(),last=Date.now(),t;j.xhr=x;
    x.open('PATCH','/api/files/uploads/'+j.id);x.setRequestHeader('X-Board','1');x.setRequestHeader('Content-Type','application/offset+octet-stream');
    for(var k in hdr)x.setRequestHeader(k,String(hdr[k]));
    x.upload.onprogress=function(e){last=Date.now();j.fly=e.loaded;sample(j);paintSoon()};
    t=setInterval(function(){if(Date.now()-last>45000)x.abort()},5000);  /* a stalled link: try again from @@HOST@@'s offset */
    var end=function(r){clearInterval(t);j.xhr=null;res(r)};
    x.onload=function(){var r={};try{r=JSON.parse(x.responseText)}catch(e){}end({status:x.status,j:r})};
    x.onerror=x.onabort=x.ontimeout=function(){end({status:0,j:{}})};x.send(buf)})}
  function sample(j){var now=Date.now(),s=j.smp;s.push([now,j.off+j.fly]);while(s.length>2&&now-s[0][0]>6000)s.shift()}
  function speed(j){var s=j.smp;if(s.length<2)return 0;var a=s[0],b=s[s.length-1];return b[0]-a[0]>400?(b[1]-a[1])*1000/(b[0]-a[0]):0}
  function reset(j){j.id=null;j.off=0;j.hs=new Sha();j.hOff=0;j.fly=0}
  function run(j){
    var start=j.id?upFetch('GET','/api/files/uploads/'+j.id).then(function(r){if(r.status===404){idbDel(j);reset(j);return create(j)}if(!r.ok)throw 'net';adopt(j,r.offset)}):create(j);
    return start.then(function(){return loop(j)}).catch(function(e){if(e==='stop'||!live(j))return;if(e==='fail')return;return wait(j).then(function(){if(live(j))return run(j)})})}
  function create(j){var b={name:j.name,size:j.size,caption:j.cap,project:j.proj,fp:j.fp};if(o.attach)b.attach=true;
    return upFetch('POST','/api/files/uploads',b).then(function(r){
      if(j.st==='gone'){if(r.id)upFetch('DELETE','/api/files/uploads/'+r.id).catch(function(){});throw 'stop'}  /* cancelled while it was being made */
      if(r.status===201&&r.id){j.id=r.id;j.off=0;j.tries=0;idbPut(j);return}
      if(!r.status||r.status>=500&&r.status!==507)throw 'net';fail(j,r.error||('@@HOST@@ answered '+r.status));throw 'fail'})}
  function loop(j){if(j.st!=='up'&&j.st!=='check')throw 'stop';if(j.off>=j.size&&j.item)return;
    var p=j.hOff!==j.off?hashTo(j,j.off):Promise.resolve();
    var e,buf,h2;
    return p.then(function(){e=Math.min(j.size,j.off+E.CH);return j.f.slice(j.off,e).arrayBuffer()}).then(function(ab){buf=new Uint8Array(ab);return hashIn(j.hs.clone(),buf)}).then(function(h){h2=h;
      var hdr={'Upload-Offset':j.off};if(e===j.size)hdr['Upload-Sha256']=h2.hex();
      if(j.st!=='up')throw 'stop';
      return send(j,buf,hdr).then(function(r){var b=r.j||{};buf=null;
        if(r.status===200&&b.ok){adopt(j,b.offset,h2,e);j.tries=0;if(b.done){j.item=b.item;j.path=b.path||'';return done(j)}return loop(j)}
        if(!live(j))throw 'stop';
        if(r.status===409&&typeof b.offset==='number'){if(b.busy)return sleepMs(1500).then(function(){return loop(j)});adopt(j,b.offset,h2,e);return loop(j)}
        if(r.status===400&&typeof b.offset==='number'){adopt(j,b.offset,h2,e);throw 'net'}
        if(r.status===404||r.status===422){idbDel(j);reset(j);fail(j,b.error||'@@HOST@@ lost the upload: send it again');throw 'fail'}
        if(r.status===403||r.status===413||r.status===507){fail(j,b.error||('@@HOST@@ answered '+r.status));throw 'fail'}
        throw 'net'})})}
  function wait(j){j.tries=(j.tries||0)+1;j.fly=0;j.smp=[];var s=Math.min(30,Math.pow(2,j.tries));j.st='wait';j.until=Date.now()+s*1000;paintSoon();
    return new Promise(function(res){var t=setInterval(function(){if(j.st!=='wait'){clearInterval(t);res();return}if(Date.now()>=j.until||j.now){j.now=false;clearInterval(t);j.st='up';res()}paintSoon()},250)})}
  function fail(j,msg){j.st='err';j.err=msg;j.fly=0;paintSoon();pump()}
  function done(j){j.st='done';j.off=j.size;j.fly=0;idbDel(j);paintSoon();pump();if(o.onDone)try{o.onDone(j)}catch(e){}}
  E.live=live;E.speed=speed;E.paintSoon=paintSoon;
  E.set=function(x){for(var k in x)E[k]=x[k]};
  E.add=function(files,m){var fs=[].slice.call(files||[]).filter(Boolean).map(named),out=[];
    fs.forEach(function(f){var j=job(f,m);E.jobs.push(j);out.push(j)});pump();return out};
  E.match=function(f){var fp=fpOf(f),j=E.jobs.filter(function(x){return x.st==='need'&&(x.fp===fp||(E.want===x.k&&x.name===f.name&&x.size===f.size))})[0];
    if(!j)return null;E.want=0;j.f=f;j.fp=fp;j.st='queued';pump();return j};
  E.act=function(a,k){var j=E.jobs.filter(function(x){return x.k===k})[0];if(!j)return;
    if(a==='pause'&&(live(j)||j.st==='queued')){j.st='paused';j.fly=0;j.smp=[];if(j.xhr)j.xhr.abort();
      if(j.id)setTimeout(function(){upFetch('GET','/api/files/uploads/'+j.id).then(function(r){if(j.st==='paused'&&r.ok&&typeof r.offset==='number'){j.off=r.offset;paintSoon()}}).catch(function(){})},700)}
    else if(a==='resume'&&j.st==='paused'){j.st='queued';j.tries=0}
    else if(a==='retry'&&(j.st==='err'||j.st==='wait')){if(j.st==='wait'){j.now=true;return}j.st='queued';j.err='';j.tries=0}
    else if(a==='cancel'){var was=j.st!=='done'&&j.id;j.st='gone';if(j.xhr)j.xhr.abort();idbDel(j);if(was)upFetch('DELETE','/api/files/uploads/'+was).catch(function(){});E.jobs=E.jobs.filter(function(x){return x!==j})}
    pump();paintSoon()};
  E.forget=function(j){E.jobs=E.jobs.filter(function(x){return x!==j});paintSoon()};
  E.restore=function(filter){return idbTx('readonly',function(s){return s.getAll()}).then(function(recs){
      recs=(recs||[]).filter(function(x){return (x.tag||'files')===E.tag&&(!filter||filter(x))});if(!recs.length)return [];
      return upFetch('GET','/api/files/uploads').then(function(r){if(!r.ok)return [];if(r.max)E.max=r.max;var on={},got=[];(r.uploads||[]).forEach(function(u){on[u.id]=u});
        recs.forEach(function(x){var u=on[x.id];if(!u){idbTx('readwrite',function(s){return s['delete'](x.id)}).catch(function(){});return}
          if(E.jobs.some(function(j){return j.id===x.id}))return;
          var j=job(x.blob||null,{fp:x.fp,name:x.name,size:x.size,cap:x.cap,proj:x.proj,ctx:x.ctx,id:x.id,off:u.offset,st:x.blob?'queued':'need'});E.jobs.push(j);got.push(j)});
        if(got.length)pump();return got})}).catch(function(){return []})};
  window.addEventListener('online',function(){E.jobs.forEach(function(j){if(j.st==='wait')j.now=true})});
  window.addEventListener('beforeunload',function(ev){if(E.jobs.some(function(j){return (live(j)||j.st==='queued')&&j.size>67108864})){ev.preventDefault();ev.returnValue=''}});
  return E}

window.BoardUpload={engine:engine,Sha:Sha,sha:function(u8){return new Sha().update(u8).hex()}};
})();
