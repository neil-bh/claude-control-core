/* board_theme_bridge.js (24 Nov 2026): the one element Bridge's frame needs, <nav id="bzf">: the left rail of colour blocks on a
   desktop, the bottom block nav on a phone (the elbow and the top bar are CSS on it). Loaded only while Bridge is chosen
   (board_themes.py writes it next to the stylesheet, same hash), so a Default page never carries or fetches any of this.
   It is built when Bridge is on and removed when the style goes back to Default (the board:style event). Plain 01..05 numbers. */
(function(){
  var ID='bzf',d=document.documentElement;
  var ITEMS=[['overview','Overview','/'],['files','Files','/files/'],['secrets','Secrets','/secrets/'],['usage','Usage','/#usage'],['terminal','Terminal','/#terminal'],['settings','Settings','/#settings']];
  function here(){var p=location.pathname;return p.indexOf('/files')===0?'files':p.indexOf('/secrets')===0?'secrets':p.indexOf('/term')===0?'terminal':(p==='/'||p==='/index.html')&&d.classList.contains('ov')?'overview':''}/* ?p=<id> and ?g=<id> are the same path: they carry html.dv, and no rail block is the page there (Overview stays a plain link back) */
  function bare(){return location.pathname.indexOf('/signin')===0}/* sign-in: the frame without links (nobody is signed in yet) */
  function build(){
    if(d.dataset.style!=='bridge'||!document.body||document.getElementById(ID))return;
    var n=document.createElement(bare()?'div':'nav'),cur=here(),h='<span class="bzb"><b>Claude</b><b>Control</b></span>';
    if(bare())n.setAttribute('aria-hidden','true');else n.setAttribute('aria-label','Claude Control apps');
    n.id=ID;
    ITEMS.forEach(function(it,i){
      var num='<i>'+('0'+(i+1)).slice(-2)+'</i><span>'+it[1]+'</span>';
      h+=bare()?'<span class="bzn" data-k="'+it[0]+'">'+num+'</span>'
        :'<a class="bzn" data-k="'+it[0]+'" href="'+it[2]+'"'+(it[0]===cur?' aria-current="page"':'')+'>'+num+'</a>'});
    n.innerHTML=h+'<span class="bzf"></span><span class="bzc"></span>';
    var fc=document.body.firstElementChild;if(fc&&fc.classList.contains('skip'))fc=fc.nextElementSibling;document.body.insertBefore(n,fc);paint();/* first in tab order, right after the skip link */
    n.addEventListener('click',function(ev){
      var a=ev.target.closest&&ev.target.closest('a[data-k]');if(!a||ev.defaultPrevented||ev.button||ev.metaKey||ev.ctrlKey||ev.shiftKey)return;
      if(here()!=='overview')return;/* on another page the link simply navigates to /#usage or /#settings, which the Overview opens */
      var k=a.getAttribute('data-k');
      if(k==='usage'&&window.boardUsage){ev.preventDefault();window.boardUsage.open()}
      else if(k==='settings'&&window.boardMenu){ev.preventDefault();window.boardMenu.open('settings')}
      else if(k==='terminal'&&window.boardControl&&window.boardControl.openPicker){ev.preventDefault();window.boardControl.openPicker()}
      else if(k==='overview'){ev.preventDefault();try{window.scrollTo(0,0)}catch(e){}}})}
  /* the top bar shows the sessions live on the Overview: needs you (red), working (yellow), idle (blue), each at least 8% wide so one session still shows */
  var kpi=null;
  function paint(){var n=document.getElementById(ID);if(!n||!kpi)return;
    var a=[[kpi.needs|0,'var(--ask)'],[kpi.working|0,'var(--go)'],[kpi.idle|0,'var(--pw)']].filter(function(x){return x[0]>0}),t=0,i,g=[],pos=0;
    a.forEach(function(x){t+=x[0]});if(!t){n.classList.remove('live');return}
    var w=a.map(function(x){return Math.max(8,x[0]*100/t)}),sum=0;w.forEach(function(x){sum+=x});
    a.forEach(function(x,j){var e=j===a.length-1?100:pos+w[j]*100/sum;g.push(x[1]+' '+(j?'calc('+pos+'% + 4px)':'0')+' '+e+'%');if(j<a.length-1)g.push('transparent '+e+'% calc('+e+'% + 4px)');pos=e});
    n.style.setProperty('--bkg','linear-gradient(90deg,'+g.join(',')+')');n.classList.add('live')}
  document.addEventListener('board:kpi',function(ev){kpi=ev.detail;paint()});
  function drop(){var n=document.getElementById(ID);if(n&&n.parentNode)n.parentNode.removeChild(n)}
  function sync(){if(d.dataset.style==='bridge')build();else drop()}
  /* the Overview opens Settings from /#settings (Usage already opens from /#usage by itself) */
  /* Terminal opens the "Open a session" picker (the bare /term/ page has no session to show); from another page the link carries #terminal */
  function deepTerm(){if(location.hash!=='#terminal'||here()!=='overview')return;
    if(window.boardControl&&window.boardControl.openPicker){try{history.replaceState(history.state,'',location.pathname+location.search)}catch(e){}window.boardControl.openPicker()}}
  document.addEventListener('board:control-ready',function(){setTimeout(deepTerm,300)});
  function deep(){deepTerm();if(location.hash==='#settings'&&window.boardMenu&&here()==='overview'){try{history.replaceState(history.state,'',location.pathname+location.search)}catch(e){}window.boardMenu.open('settings')}}
  document.addEventListener('board:style',function(){setTimeout(sync,0)});/* the event can fire a moment before the style attribute is set (cached stylesheet): read it after */
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',function(){sync();deep()});else{sync();deep()}
})();
