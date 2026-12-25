"""board_viewer: the file viewer, one copy for Claude Control and for Files (0.52.0).

Until 0.51 the viewer lived inside the board's page and walked the "Shared with you" drawer's list. The drawer is gone
(Files is a page of its own, board_files.py), and the board still opens pictures from the Conversation view, so the
viewer is a self-contained module both pages include: VIEWER_CSS + VIEWER_JS, no globals from either page.

    fileViewer.open(list, i, host)   list: [{id, name, title, url, store, it, kind?}]; host (all optional):
        back      {push(fn), drop(fn)}   the page's Back stack (a closing step per open viewer)
        api(p,b)  POST helper (X-Board)  for Edit caption / Pin / Delete on kept items
        changed(it), dropped(id)         the page redraws after an edit or a delete
        receipt(it) -> {text, bad}       the delivery line of a kept item
        menu(e) -> [[key, label, danger]], act(key, e, viewer)   extra ⋮ entries (Files: Send to session…)
        project(p) -> display name
    openViewer(id, name, url)        a single file (the board's Conversation view)
    boardViewer.state() / go(d) / zoom(f)   for the browser tests

Pictures zoom (wheel, pinch, double-tap fits) and pan; video and audio play in the browser's own players (@@HOST@@
serves byte ranges); Markdown formatted (raw/formatted chip); HTML in a sandboxed frame; text and code in monospace
with a wrap toggle; PDF in the browser's viewer; anything else a card with its size and Download. Prev/next follow the
list (arrow keys, swipe, side buttons) without adding history steps; Esc or Back closes.

0.52.0 header: one line (close, name, position, Download, ⋮); the caption and the delivery receipt sit in a small
sheet at the bottom that opens to its full text, so the picture starts right under the bar on a phone.

0.66.0: text and code are highlighted by a small inline tokenizer (no library, no network): PowerShell, shell, batch, Python,
JavaScript, JSON, YAML, TOML, INI, CSS, HTML/XML, SQL, Lua, C-like languages and diffs, in the page's light and dark themes.
HTML still runs in its sandboxed frame, with a View source chip that shows it as highlighted text (never executed).
"""

import board_appbar

VIEWER_CSS = board_appbar.PBAR_CSS + r"""
#shview{position:fixed;inset:0;z-index:2147483000;display:flex;flex-direction:column;background:var(--bg,#07090f);color:var(--fg,#eef0f6)}
#shview .vh{padding-top:max(8px,env(safe-area-inset-top));background:var(--panel,#10141f)}
#shview .vib{flex:none;display:inline-flex;align-items:center;justify-content:center;width:44px;height:44px;border:0;border-radius:50%;background:none;color:var(--fg2,#bcc2d3);cursor:pointer;text-decoration:none}
#shview .vib:hover{background:var(--hover,rgba(255,255,255,.06));color:var(--fg,#eef0f6)}#shview .vib:active{background:var(--press,rgba(255,255,255,.09))}#shview .vib:focus-visible{outline:2px solid var(--accent,#6ba4ff);outline-offset:2px}#shview .vib svg{width:22px;height:22px}
#shview .vme{display:flex;align-items:center;gap:6px;font-size:12px;color:var(--mut,#8a92a8);white-space:nowrap;overflow:hidden}
#shview .vme:empty{display:none}
#shview .vver{font:inherit;font-size:12px;color:var(--fg,#eef0f6);background:var(--bg2,#0b0e17);border:1px solid var(--line,#232a3e);border-radius:6px;padding:1px 4px;max-width:120px}
#shview .vmore{position:relative;flex:none}
#shview .vmenu{position:absolute;right:4px;top:calc(100% + 2px);z-index:5;min-width:200px;max-width:calc(100vw - 16px);display:flex;flex-direction:column;padding:6px;border:1px solid var(--line,#232a3e);border-radius:12px;background:var(--panel,#10141f);box-shadow:var(--e3,0 20px 60px rgba(0,0,0,.5))}
#shview .vmenu[hidden]{display:none}
#shview .vmenu button,#shview .vmenu a{display:flex;align-items:center;min-height:44px;padding:0 14px;border:0;border-radius:8px;background:none;color:var(--fg,#eef0f6);font:500 14px var(--ui,system-ui,sans-serif);text-align:left;cursor:pointer;text-decoration:none;white-space:nowrap}
#shview .vmenu button:hover,#shview .vmenu a:hover{background:var(--hover,rgba(255,255,255,.06))}
#shview .vmenu .dz,#shview .vact .dz{color:var(--need,#ff6471)}
#shview .vact:empty{display:none}
#shview .vact{padding:10px 12px;background:var(--panel2,#171c2b);border-bottom:1px solid var(--line,#232a3e);display:flex;flex-direction:column;gap:8px;font-size:13.5px}
#shview .vact textarea{box-sizing:border-box;width:100%;min-height:64px;resize:vertical;padding:8px 10px;border-radius:10px;border:1px solid var(--line2,#34405e);background:var(--bg,#07090f);color:var(--fg,#eef0f6);font:14px/1.4 var(--ui,system-ui,sans-serif)}
#shview .vact div{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
#shview .vbtn{display:inline-flex;align-items:center;justify-content:center;min-height:40px;padding:0 16px;border-radius:999px;border:1px solid var(--line2,#34405e);background:var(--panel,#10141f);color:var(--fg,#eef0f6);font:600 13.5px var(--ui,system-ui,sans-serif);cursor:pointer;text-decoration:none}
#shview .vbtn.pri{background:var(--accent,#6ba4ff);border-color:transparent;color:#fff}
#shview .vbtn.dz{border-color:var(--need,#ff6471)}
#shview .vst{flex:1;min-height:0;position:relative;display:flex;overflow:hidden}
#shview iframe{flex:1;width:100%;border:0;background:#fff}
#shview .pic{flex:1;position:relative;overflow:hidden;background:#000;touch-action:none;cursor:grab;user-select:none}
#shview .pic img{position:absolute;left:0;top:0;transform-origin:0 0;max-width:none;max-height:none;-webkit-user-drag:none;user-select:none;image-rendering:auto}
#shview .vmed{flex:1;display:flex;align-items:center;justify-content:center;background:#000;min-width:0}
#shview .vmed video{max-width:100%;max-height:100%}
#shview .vaud{flex-direction:column;gap:18px;background:var(--bg,#07090f);padding:16px}#shview .vaud audio{width:min(520px,100%)}
#shview .vtxt{flex:1;display:flex;flex-direction:column;min-width:0;min-height:0}
#shview .vtb{display:flex;gap:8px;align-items:center;min-height:40px;padding:4px 12px;border-bottom:1px solid var(--line,#232a3e);font-size:12px;color:var(--mut,#8a92a8);background:var(--panel,#10141f)}
#shview .vtb .vbtn{min-height:32px;padding:0 12px;font-size:12.5px}
#shview pre.vpre{flex:1;margin:0;overflow:auto;padding:10px 12px;font:12.5px/1.5 ui-monospace,SFMono-Regular,Menlo,Consolas,"DejaVu Sans Mono",monospace;white-space:pre;tab-size:4;color:var(--fg,#eef0f6);background:var(--bg,#07090f)}
#shview pre.vpre.wrap{white-space:pre-wrap;overflow-wrap:anywhere}
#shview .vbody{flex:1;display:flex;min-width:0;min-height:0}
#shview .vtb .vopen{margin-left:auto;text-decoration:none;display:inline-flex;align-items:center}
/* code colours (0.66.0): AA contrast on the page's own light and dark backgrounds */
#shview{--hk:#8f2bb0;--hs:#12703a;--hc:#667085;--hn:#a35200;--hf:#1c52c4;--ha:#0b6d86;--hv:#b4155f;--ht:#6d3fd1;--hi:#12703a;--hd:#b42318}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]) #shview{--hk:#d79bff;--hs:#7fe3a2;--hc:#98a2b3;--hn:#ffb86b;--hf:#8ab4ff;--ha:#6fd8ee;--hv:#ff8ec0;--ht:#b9a4ff;--hi:#7fe3a2;--hd:#ff8d86}}
:root[data-theme=dark] #shview{--hk:#d79bff;--hs:#7fe3a2;--hc:#98a2b3;--hn:#ffb86b;--hf:#8ab4ff;--ha:#6fd8ee;--hv:#ff8ec0;--ht:#b9a4ff;--hi:#7fe3a2;--hd:#ff8d86}
#shview .hk{color:var(--hk);font-weight:600}#shview .hs{color:var(--hs)}#shview .hc{color:var(--hc);font-style:italic}#shview .hn{color:var(--hn)}#shview .hf{color:var(--hf)}
#shview .ha{color:var(--ha)}#shview .hv{color:var(--hv)}#shview .ht{color:var(--ht)}#shview .hi{color:var(--hi)}#shview .hd{color:var(--hd)}
#shview .vfile{flex:1;display:flex;align-items:center;justify-content:center;padding:16px;touch-action:pan-y}
#shview .vcard{display:flex;flex-direction:column;align-items:center;gap:10px;text-align:center;padding:26px 28px;border:1px solid var(--line,#232a3e);border-radius:18px;background:var(--panel,#10141f);max-width:100%;box-sizing:border-box}
#shview .vcard b{overflow-wrap:anywhere;font-size:15px}#shview .vcard .vsm{font-size:12.5px;color:var(--mut,#8a92a8)}
#shview .vcard .vtyp{display:flex;align-items:center;justify-content:center;width:64px;height:64px;border-radius:16px}
#shview .vcard .vtyp svg{width:34px;height:34px}
#shview .vnav{position:absolute;top:50%;transform:translateY(-50%);z-index:3;display:flex;align-items:center;justify-content:center;width:48px;height:48px;border:0;border-radius:50%;background:rgba(0,0,0,.45);color:#fff;cursor:pointer;opacity:.8}
#shview .vnav svg{width:26px;height:26px}
#shview .vnav:hover{opacity:1}#shview .vprev{left:10px}#shview .vnext{right:10px}#shview .vnav[hidden]{display:none}
@media (hover:none) and (max-width:899px){#shview .vnav{opacity:.55;width:40px;height:40px}}
#shview .vcs{position:absolute;left:0;right:0;bottom:0;z-index:4;padding:8px 14px calc(10px + env(safe-area-inset-bottom));background:linear-gradient(to top,rgba(0,0,0,.78),rgba(0,0,0,.55) 70%,rgba(0,0,0,0));color:#fff;font-size:13.5px;line-height:1.4;cursor:pointer}
#shview .vcs[hidden]{display:none}
#shview .vcs .vcap{display:-webkit-box;-webkit-line-clamp:1;-webkit-box-orient:vertical;overflow:hidden;overflow-wrap:anywhere}
#shview .vcs.open .vcap{-webkit-line-clamp:12;display:block;max-height:40vh;overflow:auto}
#shview .vcs .vrc{font-size:11.5px;color:rgba(255,255,255,.72);margin-top:2px}#shview .vcs .vrc.bad{color:#ff9aa2}
#shview .vcs .vcg{font-size:11.5px;color:rgba(255,255,255,.6)}
"""

VIEWER_JS = r"""<script>
/* board_viewer (0.52.0): one viewer for Claude Control and Files. See board_viewer.py. */
(function(){
var VW=null,HOST={},BACK=null;
function $(i){return document.getElementById(i)}
function esc(s){return String(s==null?'':s).replace(/[&<>"']/g,function(c){return{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]})}
function st(k,v){try{if(v===undefined)return localStorage.getItem(k);localStorage.setItem(k,v)}catch(e){return null}}
var P={x:'M6 6l12 12M18 6L6 18',dl:'M12 4v11M7.5 10.5L12 15l4.5-4.5M5 19.5h14',more:'M12 5.5h.01M12 12h.01M12 18.5h.01',
  prev:'M14.5 6l-6 6 6 6',next:'M9.5 6l6 6-6 6',file:'M7 3.5h7l4.5 4.5v12.5H7zM14 3.5V8h4.5'};
function svg(d,w){return '<svg viewBox="0 0 24 24" width="'+(w||22)+'" height="'+(w||22)+'" fill="none" stroke="currentColor" stroke-width="'+(d===P.more?3:1.9)+'" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+d+'"/></svg>'}
var TZ='Europe/London';
function fmt(o){try{return new Intl.DateTimeFormat('en-GB',Object.assign({timeZone:TZ,hour12:false},o))}catch(e){return new Intl.DateTimeFormat('en-GB',o)}}
var fHM=fmt({hour:'2-digit',minute:'2-digit'}),fDM=fmt({day:'numeric',month:'short'});
function when(ts){var d=new Date(ts*1000),t=Date.now()/1000-ts;return t<60?'just now':t<3600?Math.floor(t/60)+' min ago':t<86400&&fDM.format(d)===fDM.format(new Date())?fHM.format(d):fDM.format(d)+' '+fHM.format(d)}
function size(n){return n<1024?n+' B':n<1048576?(n/1024).toFixed(n<10240?1:0)+' KB':n<1073741824?(n/1048576).toFixed(n<10485760?1:0)+' MB':(n/1073741824).toFixed(1)+' GB'}
function pname(p){return HOST.project?HOST.project(p):String(p||'').replace(/--/g,' · ')}
var VPIC=/\.(png|jpe?g|gif|webp|avif|bmp|svg)$/i,VVID=/\.(mp4|webm|mov|m4v)$/i,VAUD=/\.(mp3|m4a|ogg|oga|opus|wav|flac|aac)$/i,VMD=/\.(md|markdown)$/i,VHTM=/\.html?$/i,VPDF=/\.pdf$/i,
  VTXT=/\.(txt|log|url|json|jsonl|csv|tsv|py|js|mjs|ts|tsx|jsx|sh|bash|zsh|ps1|psm1|psd1|bat|cmd|css|ya?ml|toml|ini|cfg|conf|xml|diff|patch|lua|luau|go|rs|c|h|cpp|hpp|java|kt|rb|sql|dart|srt|vtt)$/i;
function kindOf(name,inline){var n=name||'';if(inline===false)return 'file';
  return VPIC.test(n)?'image':VVID.test(n)?'video':VAUD.test(n)?'audio':VMD.test(n)?'md':VHTM.test(n)?'html':VPDF.test(n)?'pdf':VTXT.test(n)?'text':'file'}
function cur(){return VW&&VW.L[VW.i]}
function old(e){return !!(e.store&&VW.v&&VW.v!==(e.it.versions||1))}
function U(e,extra){var a=[];if(old(e))a.push('v='+VW.v);if(extra)a.push(extra);return e.url+(a.length?(e.url.indexOf('?')>=0?'&':'?')+a.join('&'):'')}
function theme(){var t=document.documentElement.dataset.theme,y=document.documentElement.dataset.style;return (t?'&theme='+t:'')+(y==='bridge'?'&style=bridge':'')}
function dlHref(e){return e.store?e.url+'/dl'+(old(e)?'?v='+VW.v:''):e.url}
function back(){return HOST.back||BACK}
/* a Back stack of its own when the page has none: one history step per open viewer */
BACK={fns:[],push:function(f){this.fns.push(f);try{history.pushState({fv:this.fns.length},'')}catch(e){}},
  drop:function(f){var i=this.fns.indexOf(f);if(i<0)return;this.fns.splice(i,1);this.skip=(this.skip||0)+1;try{history.back()}catch(e){this.skip--}}};
window.addEventListener('popstate',function(){if(HOST.back)return;if(BACK.skip){BACK.skip--;return}var f=BACK.fns.pop();if(f)f()});
function open(list,i,host){HOST=host||{};var L=(list||[]).map(function(e){e.it=e.it||{};e.kind=e.kind||kindOf(e.name,e.it.inline);return e});if(!L.length)return;
  var v=$('shview');
  if(!v){v=document.createElement('div');v.id='shview';v.setAttribute('role','dialog');v.setAttribute('aria-modal','true');v.setAttribute('aria-label','Viewer');
    v.innerHTML='<div class="vh pbar"><button class="pb-i vx" type="button" aria-label="Close" title="Close (Esc)">'+svg(P.x)+'</button><div class="vt pb-t"><b></b><div class="vme"></div></div><div class="pb-a">'+
      '<a class="vib vdl" aria-label="Download" title="Download">'+svg(P.dl)+'</a><span class="vmore"><button class="vib" type="button" data-vw="more" aria-label="More" title="More" aria-haspopup="menu">'+svg(P.more)+'</button><span class="vmenu" role="menu" hidden></span></span></div></div>'+
      '<div class="vact"></div><div class="vst"></div><div class="vcs" hidden></div>';
    v.addEventListener('click',click);v.querySelector('.vme').addEventListener('change',function(ev){if(!ev.target.classList.contains('vver'))return;var n=+ev.target.value,e=cur();VW.v=e&&n===(e.it.versions||1)?null:n;show()});
    document.body.appendChild(v)}
  VW={L:L,i:Math.max(0,Math.min(i||0,L.length-1)),v:null,cap:false};show();
  if(!VW.bk){var me=VW;VW.bk=function(){if(VW===me){VW.bk=null;close(true)}};back().push(VW.bk)}}
function single(id,name,url){open([{id:id||'',name:name||'',title:name||'',url:url||'api/share/'+encodeURIComponent(id),it:{}}],0,window.boardViewerHost||{})}
function menuItems(e){var it=e.it||{},o=[['tab','Open in new tab'],['copy','Copy link']];
  if(e.store&&HOST.api)o.push(['edit',it.desc?'Edit caption':'Add a caption'],['pin',it.pinned?'Unpin':'Pin to top']);
  (HOST.menu?HOST.menu(e)||[]:[]).forEach(function(x){o.push(x)});
  if(e.store&&HOST.api)o.push(['del','Delete…',1]);return o}
function head(){var v=$('shview'),e=cur();if(!v||!e)return;var it=e.it||{},p=[];
  v.querySelector('.vt b').textContent=e.title||e.name||'File';v.querySelector('.vt b').title=e.name||'';
  if(VW.L.length>1)p.push('<span class="vpos">'+(VW.i+1)+' of '+VW.L.length+'</span>');
  if(it.project)p.push(esc(pname(it.project)));
  if(it.ts)p.push(esc(when(old(e)&&it.vat&&it.vat[VW.v]||it.ts)));
  if(it.size&&!old(e))p.push(esc(size(it.size)));
  if(e.store&&(it.versions||1)>1){var kept=it.kept&&it.kept.length?it.kept:[it.versions],sel=VW.v||it.versions;
    p.push('<select class="vver" aria-label="Version">'+kept.map(function(n){return '<option value="'+n+'"'+(n===sel?' selected':'')+'>v'+n+' of '+it.versions+'</option>'}).join('')+'</select>')}
  v.querySelector('.vme').innerHTML=p.join('<span aria-hidden="true">·</span>');
  var dl=v.querySelector('.vdl');dl.href=dlHref(e);dl.setAttribute('download',e.name||'');dl.hidden=!e.id&&!e.url;
  v.querySelector('.vmenu').innerHTML=menuItems(e).map(function(m){return '<button type="button" role="menuitem" data-vw="'+m[0]+'"'+(m[2]?' class="dz"':'')+'>'+esc(m[1])+'</button>'}).join('');
  /* the caption and the delivery line: a sheet at the bottom, one line until tapped */
  var r=e.store&&HOST.receipt?HOST.receipt(it):null,cs=v.querySelector('.vcs'),has=!!(it.desc||it.follows||(r&&r.text));
  cs.hidden=!has;cs.classList.toggle('open',!!VW.cap);
  if(has){cs.innerHTML=(it.desc?'<div class="vcap"></div>':'')+(it.follows?'<div class="vcg"></div>':'')+(r&&r.text?'<div class="vrc'+(r.bad?' bad':'')+'"></div>':'');
    if(it.desc)cs.querySelector('.vcap').textContent=it.desc;if(it.follows)cs.querySelector('.vcg').textContent='follows '+it.follows;if(r&&r.text)cs.querySelector('.vrc').textContent=r.text}}
function show(){var v=$('shview'),e=cur();if(!v||!e)return;var s=v.querySelector('.vst'),act=v.querySelector('.vact');act.innerHTML='';
  v.querySelector('.vmenu').hidden=true;VW.z=null;VW.text=null;VW.raw=false;VW.src=false;
  if(e.store&&HOST.opened)HOST.opened(e);
  var u=U(e),k=e.kind,md=k==='md'&&/^\/?(s|api\/share|files\/)/.test(e.url);
  if(k==='image'){s.innerHTML='<div class="pic"></div>';var im=document.createElement('img');im.alt='';im.draggable=false;s.firstChild.appendChild(im);zoom(s.firstChild,u)}
  else if(k==='video'){s.innerHTML='<div class="vmed"><video controls playsinline preload="metadata"></video></div>';s.querySelector('video').src=u}
  else if(k==='audio'){s.innerHTML='<div class="vmed vaud"><div class="vcard"><span class="vtyp">'+svg(P.file,34)+'</span><b></b></div><audio controls preload="metadata"></audio></div>';s.querySelector('.vcard b').textContent=e.name;s.querySelector('audio').src=u;swipe(s.firstChild)}
  else if(md)mdView(s,e);
  else if(k==='html')htmlView(s,e,u);
  else if(k==='pdf'||k==='md')frame(s,u);
  else if(k==='text')text(s,e,u);
  else card(s,e,'');
  nav(s);head()}
function frame(s,src,sandbox,keep){var f=document.createElement('iframe');f.title=(cur()||{}).name||'File';if(sandbox)f.setAttribute('sandbox',sandbox);f.src=src;
  if(keep){var old=keep.querySelector('iframe');if(old)old.remove();keep.appendChild(f);return}
  s.innerHTML='';s.appendChild(f);nav(s)}
/* Markdown opens formatted (@@HOST@@ renders it, no scripts); the chip flips to the file as written and back, in a
   fresh frame each time: re-pointing a loaded frame would add a history step that eats the next Back */
function mdView(s,e){s.innerHTML='<div class="vtxt"><div class="vtb"><button class="vbtn vmode" type="button" aria-pressed="false" title="Show the file as written">Show as written</button></div></div>';
  var box=s.firstChild,b=box.querySelector('.vmode');frame(s,U(e,'view=frame'+theme()),null,box);
  b.onclick=function(){VW.raw=!VW.raw;b.setAttribute('aria-pressed',String(VW.raw));b.textContent=VW.raw?'Show formatted':'Show as written';b.title=VW.raw?'Show it formatted':'Show the file as written';
    frame(s,U(e,(VW.raw?'view=src':'view=frame')+theme()),null,box)}}
function card(s,e,why){var it=e.it||{},ext=(e.name.match(/\.([A-Za-z0-9]{1,8})$/)||['',''])[1].toUpperCase(),ic=HOST.icon?HOST.icon(e.name,64):'<span class="vtyp">'+svg(P.file,34)+'</span>';
  s.innerHTML='<div class="vfile"><div class="vcard">'+ic+'<b></b><div class="vsm">'+esc([ext?ext+' file':'File',it.size?size(it.size):'',it.mime||''].filter(Boolean).join(' · '))+'</div>'+(why?'<div class="vsm">'+esc(why)+'</div>':'')+
    '<a class="vbtn pri" download>Download</a></div></div>';s.querySelector('.vcard b').textContent=e.name;
  var a=s.querySelector('.vcard a');a.href=dlHref(e);a.setAttribute('download',e.name);swipe(s.firstChild)}
var WRAP=st('board-viewer-wrap')!=='0';
/* ---------- code highlighting (0.66.0): small, inline, no library; one tokenizer, a rule list per language ---------- */
var HLMAX=250000;
function R(c,src,flags,x){var o={c:c,re:new RegExp(src,'y'+(flags||''))};if(x)for(var k in x)o[k]=x[k];return o}
function W(list,ci){var o={};list.split(' ').forEach(function(w){o[ci?w.toLowerCase():w]=1});return o}
var BOL=function(s,i){return i===0||s.charCodeAt(i-1)===10},
  BOLWS=function(s,i){var j=i-1;while(j>=0&&(s.charAt(j)===' '||s.charAt(j)==='\t'))j--;return j<0||s.charAt(j)==='\n'},
  SP=function(s,i){return i===0||/[\s;&|(){}]/.test(s.charAt(i-1))},
  KEYPRE=function(s,i){var j=i-1;while(j>=0&&(s.charAt(j)===' '||s.charAt(j)==='-'))j--;return j<0||s.charAt(j)==='\n'};
function WR(re,set,ci,call){return R('',re,'',{fn:function(w,s,e){if(set[ci?w.toLowerCase():w])return 'hk';return call&&s.charAt(e)==='('?'hf':''}})}
var NUM=R('hn','\\b(?:0[xX][0-9a-fA-F_]+|\\d[\\d_]*(?:\\.\\d+)?(?:[eE][+-]?\\d+)?)\\b'),WS=R('','\\s+');
var DQ=R('hs','"(?:[^"\\\\\\n]|\\\\.)*"?'),SQ=R('hs',"'(?:[^'\\\\\\n]|\\\\.)*'?"),BT=R('hs','`(?:[^`\\\\]|\\\\[\\s\\S])*`?');
var CMT=[R('hc','\\/\\/[^\\n]*'),R('hc','\\/\\*[\\s\\S]*?(?:\\*\\/|$)')];
var KJS=W('break case catch class const continue debugger default delete do else export extends finally for from function if import in instanceof let new of return super switch this throw try typeof var void while with yield async await static get set null true false undefined enum interface type implements public private protected readonly as namespace declare abstract');
var KPY=W('and as assert async await break class continue def del elif else except finally for from global if import in is lambda nonlocal not or pass raise return try while with yield None True False self cls');
var KSH=W('if then else elif fi for while until do done case esac in function select time return exit break continue local export readonly declare unset shift source alias set eval exec trap true false');
var KPS=W('if elseif else switch foreach for while do until function filter param begin process end return break continue throw try catch finally trap in class using namespace workflow parallel data exit',true);
var OPS=W('eq ne gt ge lt le like notlike match notmatch contains notcontains in notin replace and or not xor band bor bnot bxor shl shr split join is isnot as f ieq ine igt ige ilt ile ilike imatch ceq cne clike cmatch',true);
var KBAT=W('if else not exist defined errorlevel goto call set setlocal endlocal enabledelayedexpansion enableextensions echo for in do exit shift pause start cd chdir md mkdir rd rmdir del erase copy xcopy robocopy move ren rename type cls title color path pushd popd off on equ neq lss leq gtr geq nul con prompt ver verify vol assoc find findstr more sort tasklist taskkill',true);
var KC=W('if else for while do switch case break continue return function fn func def let var const static void int char float double long short unsigned signed struct class enum union typedef namespace using import package public private protected final new delete this null nil true false try catch throw throws finally interface extends implements abstract override sealed mut pub impl trait match loop use mod crate where self Self in is as async await go defer chan range select local then end elseif repeat until and or not require module val object companion data when fun begin do puts unless rescue ensure yield lambda proc bool string');
var KSQL=W('select from where insert into values update set delete create table alter drop index join left right inner outer on group by order having limit offset and or not null as distinct union all primary key foreign references default unique case when then else end is in like between exists asc desc view if begin commit rollback',true);
var KMISC=W('true false null yes no on off',true);
var IDJS='[A-Za-z_$][\\w$]*',IDS='[A-Za-z_][\\w]*';
var CLIKE=[WS].concat(CMT,[DQ,SQ,BT,R('ht','#[A-Za-z]+','',{pre:BOLWS}),WR(IDJS,KC,false,true),NUM]);
var LANGS={
  js:[WS].concat(CMT,[DQ,SQ,BT,WR(IDJS,KJS,false,true),NUM]),
  clike:CLIKE,
  py:[WS,R('hc','#[^\\n]*'),R('hs','[rRbBfFuU]{0,2}(?:"{3}[\\s\\S]*?(?:"{3}|$)|\'{3}[\\s\\S]*?(?:\'{3}|$))'),R('hs','[rRbBfFuU]{0,2}(?:"(?:[^"\\\\\\n]|\\\\.)*"?|\'(?:[^\'\\\\\\n]|\\\\.)*\'?)'),
    R('hf','@[A-Za-z_][\\w.]*','',{pre:BOLWS}),WR(IDS,KPY,false,true),NUM],
  rb:[WS,R('hc','#[^\\n]*'),DQ,SQ,R('hv','[@$]{1,2}[A-Za-z_]\\w*'),R('hv',':[A-Za-z_]\\w*[?!]?'),WR('[A-Za-z_]\\w*[?!]?',KC,false,true),NUM],
  sh:[WS,R('hc','#[^\\n]*','',{pre:SP}),R('hs','"(?:[^"\\\\]|\\\\[\\s\\S])*"?'),R('hs',"'[^']*'?"),R('hv','\\$(?:\\{[^}\\n]*\\}?|[A-Za-z_]\\w*|[#?@*$!0-9-]|\\()'),
    R('ha','-{1,2}[A-Za-z][\\w-]*','',{pre:SP}),R('',"[A-Za-z_][\\w-]*",'',{fn:function(w,s,e){if(KSH[w])return 'hk';return /^\s*\(\)/.test(s.substr(e,8))?'hf':''}}),NUM],
  ps1:[WS,R('hc','<#[\\s\\S]*?(?:#>|$)'),R('hc','#[^\\n]*'),R('hs','@"[\\s\\S]*?(?:"@|$)'),R('hs',"@'[\\s\\S]*?(?:'@|$)"),
    R('hs','"(?:[^"`]|`[\\s\\S]|"")*"?'),R('hs',"'(?:[^']|'')*'?"),R('hv','\\$(?:\\{[^}\\n]*\\}|[A-Za-z_][\\w:]*|[$?^_])'),R('hv','@[A-Za-z_]\\w*'),
    R('ht','\\[[A-Za-z][\\w.,\\[\\] ]*\\]'),R('hf','[A-Za-z]+-[A-Za-z]\\w*'),R('','-[A-Za-z]\\w*','',{fn:function(w){return OPS[w.slice(1).toLowerCase()]?'hk':'ha'}}),
    WR(IDS,KPS,true,false),NUM],
  bat:[WS,R('hc','(?:::|rem(?=\\s|$))[^\\n]*','i',{pre:function(s,i){return i===0||/[\s&(@]/.test(s.charAt(i-1))}}),R('hf',':[A-Za-z_][\\w.-]*','',{pre:BOLWS}),
    R('hs','"[^"\\n]*"?'),R('hv','%%[A-Za-z]|%(?:[^%\\s]+%|~?[0-9*])|![A-Za-z_][^!\\s]*!'),WR('[A-Za-z_][\\w]*',KBAT,true,false),NUM],
  sql:[WS,R('hc','--[^\\n]*'),CMT[1],SQ,DQ,WR(IDS,KSQL,true,true),NUM],
  lua:[WS,R('hc','--\\[\\[[\\s\\S]*?(?:\\]\\]|$)'),R('hc','--[^\\n]*'),DQ,SQ,WR(IDS,KC,false,true),NUM],
  json:[WS,R('ha','"(?:[^"\\\\\\n]|\\\\.)*"(?=\\s*:)'),DQ,R('hk','\\b(?:true|false|null)\\b'),R('hn','-?\\b\\d+(?:\\.\\d+)?(?:[eE][+-]?\\d+)?\\b')],
  yaml:[WS,R('hc','#[^\\n]*','',{pre:SP}),R('ht','(?:---|\\.\\.\\.)(?=\\s|$)','',{pre:BOL}),R('ha','(?:"[^"\\n]*"|\'[^\'\\n]*\'|[A-Za-z_][\\w. -]*?)(?=[ \\t]*:(?:\\s|$))','',{pre:KEYPRE}),
    R('hs','"(?:[^"\\\\\\n]|\\\\.)*"?'),R('hs',"'[^'\\n]*'?"),R('hv','[&*][A-Za-z_][\\w-]*'),R('ht','![!\\w]+'),WR(IDS,KMISC,true,false),NUM],
  toml:[WS,R('hc','#[^\\n]*'),R('ht','\\[\\[?[^\\]\\n]+\\]\\]?','',{pre:BOLWS}),R('hs','"{3}[\\s\\S]*?(?:"{3}|$)'),R('hs',"'{3}[\\s\\S]*?(?:'{3}|$)"),
    R('ha','(?:[A-Za-z_][\\w.-]*|"[^"\\n]*")(?=[ \\t]*=)'),DQ,SQ,R('hn','\\d{4}-\\d{2}-\\d{2}(?:[T ][\\d:.]+Z?)?'),WR(IDS,KMISC,true,false),NUM],
  ini:[WS,R('hc','[;#][^\\n]*','',{pre:BOLWS}),R('ht','\\[[^\\]\\n]*\\]','',{pre:BOLWS}),R('ha','[^\\s=;#\\[\\]][^=\\n]*?(?=[ \\t]*=)','',{pre:BOLWS}),DQ,SQ,WR(IDS,KMISC,true,false),NUM],
  css:[WS,CMT[1],DQ,SQ,R('hk','@[\\w-]+'),R('hk','!important'),R('hn','#[0-9a-fA-F]{3,8}\\b'),R('hf','[.#][A-Za-z_-][\\w-]*'),
    R('','-?[A-Za-z_][\\w-]*','',{fn:function(w,s,e){if(/^\s*:\s/.test(s.substr(e,6))||/^\s*:[\d#"'-]/.test(s.substr(e,3)))return 'ha';return s.charAt(e)==='('?'hf':''}}),
    R('hn','-?(?:\\d*\\.)?\\d+(?:%|[a-zA-Z]{1,4})?')],
  diff:[R('hk','(?:\\+\\+\\+|---|diff |index )[^\\n]*','',{pre:BOL}),R('ht','@@[^\\n]*','',{pre:BOL}),R('hi','\\+[^\\n]*','',{pre:BOL}),R('hd','-[^\\n]*','',{pre:BOL})]
};
(function(){var tr=[R('hk','<\\/?[A-Za-z][\\w:.-]*'),R('hs','"[^"]*"?'),R('hs',"'[^']*'?"),R('hk','\\/?>'),R('ha','[A-Za-z_:@][\\w:.@-]*')];
  LANGS.html=[R('hc','<'+'!'+'--[\\s\\S]*?(?:--'+'>|$)'),R('ht','<![A-Za-z][^>]*>?'),
    R('',"<\\/?[A-Za-z](?:\"[^\"]*\"|'[^']*'|[^>\"'])*>?",'',{html:function(h){return tokenize(h,tr)}}),R('hn','&#?\\w+;')]})();
LANGS.xml=LANGS.html;
var EXT={ps1:'ps1',psm1:'ps1',psd1:'ps1',sh:'sh',bash:'sh',zsh:'sh',bat:'bat',cmd:'bat',py:'py',js:'js',mjs:'js',ts:'js',tsx:'js',jsx:'js',json:'json',jsonl:'json',yaml:'yaml',yml:'yaml',toml:'toml',ini:'ini',cfg:'ini',conf:'ini',css:'css',html:'html',htm:'html',xml:'xml',svg:'xml',
  sql:'sql',lua:'lua',luau:'lua',rb:'rb',diff:'diff',patch:'diff',go:'clike',rs:'clike',c:'clike',h:'clike',cpp:'clike',hpp:'clike',java:'clike',kt:'clike',dart:'clike'};
function langOf(name){var m=/\.([A-Za-z0-9]{1,8})$/.exec(name||'');return m?EXT[m[1].toLowerCase()]||'':''}
function tokenize(src,rules){var out=[],i=0,n=src.length,pl=0;
  function flush(to){if(to>pl)out.push(esc(src.slice(pl,to)))}
  while(i<n){var hit=null,c='',r,m,j;
    for(j=0;j<rules.length;j++){r=rules[j];if(r.pre&&!r.pre(src,i))continue;r.re.lastIndex=i;m=r.re.exec(src);
      if(m&&m[0].length){hit=m[0];c=r.fn?r.fn(hit,src,i+hit.length):r.c;if(r.html){flush(i);out.push(r.html(hit));pl=i+hit.length;c=null}break}}
    if(hit){if(c){flush(i);out.push('<span class="'+c+'">'+esc(hit)+'</span>');pl=i+hit.length}i+=hit.length}else i++}
  flush(n);return out.join('')}
function highlight(lang,src){var rules=LANGS[lang];return rules&&src.length<=HLMAX?tokenize(src,rules):esc(src)}
/* the text of a file into a <pre>: beautified when JSON, highlighted when its type is known; the link of a .url offered */
function fillText(pre,note,e,u,me,bar){fetch(u,{credentials:'same-origin'}).then(function(r){if(!r.ok)throw new Error('HTTP '+r.status);return r.text()}).then(function(t){if(VW!==me||cur()!==e)return;
    var cut=t.length>1048576;if(cut)t=t.slice(0,1048576);
    if(/\.json$/i.test(e.name)&&!cut&&!/\d{15,}|\d\.\d{14,}|[eE][+-]?\d{3,}/.test(t)){try{t=JSON.stringify(JSON.parse(t),null,2)}catch(x){}}
    var lg=langOf(e.name);if(lg&&t.length<=HLMAX){pre.innerHTML=highlight(lg,t);pre.dataset.lang=lg}else pre.textContent=t;
    VW.text=t;note.textContent=(t.replace(/\n$/,'').split('\n').length)+' lines'+(lg?' · '+lg:'')+(cut?' · the first 1 MB shown, Download for all of it':'');
    var ul=/\.url$/i.test(e.name)&&/^URL=(https?:\/\/\S+)/m.exec(t);if(ul&&bar){var a=document.createElement('a');a.className='vbtn pri vopen';a.textContent='Open link';a.href=ul[1];a.target='_blank';a.rel='noopener noreferrer';bar.appendChild(a)}
  }).catch(function(x){if(VW===me)note.textContent='could not load it ('+x.message+')'})}
function text(s,e,u){s.innerHTML='<div class="vtxt"><div class="vtb"><button class="vbtn vwrap" type="button"></button><span class="vnote">loading…</span></div><pre class="vpre" tabindex="0"></pre></div>';
  var pre=s.querySelector('pre'),b=s.querySelector('.vwrap'),note=s.querySelector('.vnote');
  function wrap(){pre.classList.toggle('wrap',WRAP);b.setAttribute('aria-pressed',String(WRAP));b.textContent=WRAP?'Wrap: on':'Wrap: off'}wrap();
  b.onclick=function(){WRAP=!WRAP;st('board-viewer-wrap',WRAP?'1':'0');wrap()};
  fillText(pre,note,e,u,VW,s.querySelector('.vtb'))}
/* a page runs in its sandboxed frame; the chip flips to its source as highlighted text (never executed) and back */
function htmlView(s,e,u){s.innerHTML='<div class="vtxt"><div class="vtb"><button class="vbtn vmode" type="button" aria-pressed="false" title="Show the page\'s source">View source</button><span class="vnote"></span></div><div class="vbody"></div></div>';
  var box=s.firstChild,body=box.querySelector('.vbody'),b=box.querySelector('.vmode'),note=box.querySelector('.vnote'),me=VW;
  function page(){note.textContent='';body.innerHTML='';frame(s,u,'allow-scripts allow-popups allow-forms allow-downloads allow-popups-to-escape-sandbox',body)}
  function src(){body.innerHTML='<pre class="vpre" tabindex="0"></pre>';var pre=body.firstChild;pre.classList.toggle('wrap',WRAP);note.textContent='loading…';fillText(pre,note,e,u,me)}
  b.onclick=function(){VW.src=!VW.src;b.setAttribute('aria-pressed',String(VW.src));b.textContent=VW.src?'View page':'View source';b.title=VW.src?'Show the page':'Show the page\'s source';if(VW.src)src();else page()};
  page()}
function nav(s){[].forEach.call(s.querySelectorAll('.vnav'),function(b){b.remove()});var n=VW.L.length;if(n<2)return;['prev','next'].forEach(function(w){var b=document.createElement('button');b.type='button';b.className='vnav v'+w;b.setAttribute('aria-label',w==='prev'?'Previous':'Next');b.innerHTML=svg(P[w],26);
  b.hidden=w==='prev'?VW.i===0:VW.i===n-1;b.onclick=function(ev){ev.stopPropagation();go(w==='prev'?-1:1)};s.appendChild(b)})}
function go(d){if(!VW)return;var j=VW.i+d;if(j<0||j>=VW.L.length)return;VW.i=j;VW.v=null;show()}
/* a horizontal swipe on the card or the player goes to the neighbour (a picture does this itself, only when fitted) */
function swipe(el){var s=null;el.addEventListener('pointerdown',function(ev){if(ev.target.closest('a,button,audio,select'))return;s={x:ev.clientX,y:ev.clientY,t:Date.now()}});
  el.addEventListener('pointerup',function(ev){if(!s)return;var dx=ev.clientX-s.x,dy=ev.clientY-s.y;if(Math.abs(dx)>60&&Math.abs(dx)>1.5*Math.abs(dy)&&Date.now()-s.t<800)go(dx<0?1:-1);s=null})}
/* zoom and pan: the picture is drawn at scale s from (x,y); fitted = s is the fit scale (never above 1:1) */
function zoom(box,src){var img=box.firstChild,Z={s:1,x:0,y:0,fit:1,nw:0,nh:0},Pt={},pinch=null,drag=null,tap=null;VW.z=Z;
  function W(){return box.clientWidth||1}function H(){return box.clientHeight||1}
  function apply(){img.style.transform='translate('+Z.x+'px,'+Z.y+'px) scale('+Z.s+')'}
  function clampXY(){var w=Z.nw*Z.s,h=Z.nh*Z.s;Z.x=w<=W()?(W()-w)/2:Math.min(0,Math.max(W()-w,Z.x));Z.y=h<=H()?(H()-h)/2:Math.min(0,Math.max(H()-h,Z.y))}
  function toFit(){if(!Z.nw)return;Z.fit=Math.min(W()/Z.nw,H()/Z.nh,1);Z.s=Z.fit;clampXY();apply()}
  function at(cx,cy,ns){ns=Math.max(Z.fit,Math.min(ns,Math.max(8,Z.fit*8)));Z.x=cx-(cx-Z.x)*ns/Z.s;Z.y=cy-(cy-Z.y)*ns/Z.s;Z.s=ns;clampXY();apply()}
  function pt(ev){var r=box.getBoundingClientRect();return {x:ev.clientX-r.left,y:ev.clientY-r.top}}
  Z.fitted=function(){return Math.abs(Z.s-Z.fit)<1e-3};Z.toFit=toFit;Z.zoomAt=at;
  img.onload=function(){Z.nw=img.naturalWidth||W();Z.nh=img.naturalHeight||H();img.style.width=Z.nw+'px';img.style.height=Z.nh+'px';toFit()};
  img.onerror=function(){var s=box.parentNode;if(VW&&VW.z===Z&&s){card(s,cur(),'This picture could not be shown here.');nav(s)}};
  img.src=src;Z.resize=function(){var f=Z.fitted();if(f)toFit();else{Z.fit=Math.min(W()/Z.nw,H()/Z.nh,1);clampXY();apply()}};
  box.addEventListener('wheel',function(ev){ev.preventDefault();var p=pt(ev);at(p.x,p.y,Z.s*Math.exp(-ev.deltaY*(ev.deltaMode===1?0.05:0.002)))},{passive:false});
  box.addEventListener('pointerdown',function(ev){if(ev.target.closest('button'))return;try{box.setPointerCapture(ev.pointerId)}catch(x){}Pt[ev.pointerId]=pt(ev);var ks=Object.keys(Pt);
    if(ks.length===2){var a=Pt[ks[0]],b=Pt[ks[1]];pinch={d:Math.hypot(a.x-b.x,a.y-b.y)||1,s:Z.s,mx:(a.x+b.x)/2,my:(a.y+b.y)/2,x:Z.x,y:Z.y};drag=null}
    else if(ks.length===1){var p=Pt[ks[0]];drag={x:p.x,y:p.y,zx:Z.x,zy:Z.y,t:Date.now(),fit:Z.fitted()}}});
  box.addEventListener('pointermove',function(ev){if(!Pt[ev.pointerId])return;Pt[ev.pointerId]=pt(ev);var ks=Object.keys(Pt);
    if(pinch&&ks.length>=2){var a=Pt[ks[0]],b=Pt[ks[1]],d=Math.hypot(a.x-b.x,a.y-b.y),ns=Math.max(Z.fit,Math.min(pinch.s*d/pinch.d,Math.max(8,Z.fit*8))),mx=(a.x+b.x)/2,my=(a.y+b.y)/2;
      Z.x=mx-(pinch.mx-pinch.x)*ns/pinch.s;Z.y=my-(pinch.my-pinch.y)*ns/pinch.s;Z.s=ns;clampXY();apply()}
    else if(drag&&!drag.fit){var p=Pt[ev.pointerId];Z.x=drag.zx+p.x-drag.x;Z.y=drag.zy+p.y-drag.y;clampXY();apply()}});
  function up(ev){if(!Pt[ev.pointerId])return;var p=pt(ev);delete Pt[ev.pointerId];var n=Object.keys(Pt).length;
    if(pinch){if(n<2)pinch=null;drag=null;tap=null;return}
    if(!drag)return;var dx=p.x-drag.x,dy=p.y-drag.y,quick=Date.now()-drag.t<800;
    if(drag.fit&&Math.abs(dx)>60&&Math.abs(dx)>1.5*Math.abs(dy)&&quick){drag=null;tap=null;go(dx<0?1:-1);return}
    if(Math.abs(dx)<10&&Math.abs(dy)<10&&ev.type==='pointerup'){var t=Date.now();
      if(tap&&t-tap.t<350&&Math.hypot(p.x-tap.x,p.y-tap.y)<30){tap=null;if(Z.fitted())at(p.x,p.y,Math.max(Z.fit*2.5,Math.min(1,Z.fit*4)));else toFit()}else tap={t:t,x:p.x,y:p.y}}
    drag=null}
  box.addEventListener('pointerup',up);box.addEventListener('pointercancel',up)}
window.addEventListener('resize',function(){if(VW&&VW.z&&VW.z.resize)VW.z.resize()});
function link(e){return new URL(e.url+(old(e)?'?v='+VW.v:''),location.href).href}
function copy(text){function done(ok){VW&&(VW.copied=ok?text:'');flash(ok?'Link copied':'Could not copy the link')}
  try{if(navigator.clipboard&&window.isSecureContext){navigator.clipboard.writeText(text).then(function(){done(true)},function(){done(fallback())});return}}catch(x){}done(fallback());
  function fallback(){try{var t=document.createElement('textarea');t.value=text;t.style.position='fixed';t.style.opacity='0';document.body.appendChild(t);t.select();var ok=document.execCommand('copy');t.remove();return ok}catch(x){return false}}}
function flash(t){var v=$('shview');if(!v)return;var act=v.querySelector('.vact');act.innerHTML='<div role="status"></div>';act.firstChild.textContent=t;var me=act.firstChild;setTimeout(function(){if(me.parentNode&&!me.parentNode.querySelector('textarea'))act.innerHTML=''},1800)}
function click(ev){var v=$('shview'),e=cur();if(!v||!e)return;
  if(ev.target.closest('.vx')){close();return}
  if(ev.target.closest('.vcs')){VW.cap=!VW.cap;v.querySelector('.vcs').classList.toggle('open',VW.cap);return}
  var b=ev.target.closest('[data-vw]'),menu=v.querySelector('.vmenu');if(!b){if(menu&&!ev.target.closest('.vmenu'))menu.hidden=true;return}
  var a=b.dataset.vw,it=e.it,act=v.querySelector('.vact'),api=HOST.api;ev.preventDefault();
  if(a==='more'){menu.hidden=!menu.hidden;b.setAttribute('aria-expanded',String(!menu.hidden));if(!menu.hidden){var f=menu.querySelector('button');if(f)f.focus()}return}menu.hidden=true;
  if(a==='tab'){window.open(e.kind==='md'&&!VW.raw?U(e,'view=1'+theme()):U(e),'_blank','noopener');return}  /* Markdown: the formatted page, or the file itself while showing it as written */
  if(a==='copy'){copy(link(e));return}
  if(HOST.act&&HOST.act(a,e,API))return;
  if(!e.store||!api)return;
  var fail=function(what,j){act.insertAdjacentHTML('beforeend','<div class="dz">'+what+': '+esc((j&&j.error)||'error')+'</div>')};
  if(a==='edit'){act.innerHTML='<textarea maxlength="500" aria-label="Caption" placeholder="Caption"></textarea><div><button class="vbtn pri" type="button" data-vw="save">Save</button><button class="vbtn" type="button" data-vw="cancel">Cancel</button></div>';
    var ta=act.querySelector('textarea');ta.value=it.desc||'';ta.focus();return}
  if(a==='cancel'){act.innerHTML='';return}
  if(a==='save'){b.disabled=true;api('api/control/shares/caption',{id:e.id,caption:act.querySelector('textarea').value}).then(function(j){
    if(j.ok){it.desc=j.item.desc;act.innerHTML='';head();if(HOST.changed)HOST.changed(it)}else{b.disabled=false;fail('Not saved',j)}});return}
  if(a==='pin'){api('api/control/shares/pin',{id:e.id,on:!it.pinned}).then(function(j){if(j.ok){it.pinned=j.item.pinned;it.follows=j.item.follows;head();if(HOST.changed)HOST.changed(it)}else fail('Not changed',j)});return}
  if(a==='del'){act.innerHTML='<div><span>Delete this file from @@HOST@@?</span><button class="vbtn dz" type="button" data-vw="delyes">Delete</button><button class="vbtn" type="button" data-vw="cancel">Keep</button></div>';return}
  if(a==='delyes'){b.disabled=true;api('api/control/shares/delete',{id:e.id}).then(function(j){
    if(!j.ok){b.disabled=false;fail('Not deleted',j);return}
    if(HOST.dropped)HOST.dropped(e.id);VW.L.splice(VW.i,1);if(!VW.L.length){close();return}VW.i=Math.min(VW.i,VW.L.length-1);VW.v=null;show()});return}}
function close(quiet){var v=$('shview');if(v)v.remove();var bk=VW&&VW.bk;VW=null;if(!quiet&&bk)back().drop(bk);if(HOST.closed)HOST.closed()}
document.addEventListener('keydown',function(ev){var v=$('shview');if(!v)return;
  if((ev.key==='ArrowLeft'||ev.key==='ArrowRight')&&!ev.altKey&&!ev.ctrlKey&&!ev.metaKey&&!(ev.target.closest&&ev.target.closest('textarea,input,select,video,audio'))){ev.preventDefault();ev.stopPropagation();go(ev.key==='ArrowLeft'?-1:1);return}
  if(ev.key!=='Escape')return;ev.stopPropagation();var act=v.querySelector('.vact'),m=v.querySelector('.vmenu');if(m&&!m.hidden){m.hidden=true;return}if(act&&act.firstChild){act.innerHTML='';return}close()},true);
var API={close:close,show:show,head:head,flash:flash,act:function(){var v=$('shview');return v&&v.querySelector('.vact')}};
window.fileViewer={highlight:highlight,langOf:langOf,open:open,close:close,isOpen:function(){return !!VW},kind:kindOf,current:function(){return cur()},show:show,head:head};
window.openViewer=single;
window.boardViewer={state:function(){var e=cur();return e?{id:e.id,kind:e.kind,i:VW.i,n:VW.L.length,ids:VW.L.map(function(x){return x.id}),v:VW.v,s:VW.z?VW.z.s:null,fit:VW.z?VW.z.fit:null,copied:VW.copied||'',text:VW.text}:null},go:go,
  zoom:function(f){if(VW&&VW.z){var b=$('shview').querySelector('.pic');VW.z.zoomAt(b.clientWidth/2,b.clientHeight/2,VW.z.s*f)}}};
})();
</script>"""
