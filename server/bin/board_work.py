"""board_work: round 2 of the web motion layer (19 Nov 2026): the parts that need the page's own redraws.

  gate        window.mxOn(): motion runs only when the person has not asked for less and a real person is looking:
              not prefers-reduced-motion, not ?still=1, not a driven (headless) browser. ?motion=1 forces it on (for captures).
              Everything below asks it first, so the tests, which expect immediate removal and exact numbers, see none of it.
  at work     a small strip in the header, only while a session is working: three bars rising and falling out of step and
              "N at work". Not in the DOM tree's way when idle (hidden), paused in a hidden tab (html.mx-hid).
  rings       the usage rings ease from the last reading (or zero on the first paint) to the new one and count up.
  leaving     a card or row that goes away fades and drifts out as a ghost while the others slide into the gap (the
              keyed renderer's FLIP); the real node is removed at once.
  panels      a terminal panel fades and sinks on close; the real node is gone when the animation ends.
All transform/opacity only; cost nothing while idle.
"""

WORK_CSS = r"""
#mxwork{display:inline-flex;align-items:center;gap:7px;color:var(--work);border-color:color-mix(in srgb,var(--work) 40%,var(--line));
  background:color-mix(in srgb,var(--work) 9%,transparent);font-weight:600;font-size:12.5px;white-space:nowrap}
#mxwork[hidden]{display:none}
#mxwork .bars{display:inline-flex;align-items:flex-end;gap:2px;height:13px;flex:none}
#mxwork .bars i{display:block;width:3px;height:13px;border-radius:2px;background:currentColor;transform-origin:50% 100%;transform:scaleY(.4)}
#mxwork.on .bars i{animation:mxbar 1.1s ease-in-out infinite}
#mxwork.on .bars i:nth-child(2){animation-delay:.18s}#mxwork.on .bars i:nth-child(3){animation-delay:.36s}
@keyframes mxbar{0%,100%{transform:scaleY(.35)}50%{transform:scaleY(1)}}
#mxwork{position:relative}
#mxwork::after{content:"";position:absolute;inset:-4px;border-radius:999px;border:4px solid color-mix(in srgb,var(--work) 14%,transparent);opacity:0;pointer-events:none}
#mxwork.on::after{animation:mxglow 2.6s ease-in-out infinite}
@keyframes mxglow{50%{opacity:1}}
#mxwork .mxh{color:var(--mut);font-weight:500}
#mxwork.pop{animation:mxpop .4s var(--spring,cubic-bezier(.3,1.5,.5,1)) both}
@keyframes mxpop{from{opacity:0;transform:scale(.8)}to{opacity:1;transform:none}}
@media (max-width:560px){#mxwork .mxt,#mxwork .mxh{display:none}#mxwork{padding-left:9px;padding-right:9px}}
#mxwork .mxn{display:none}
@media (max-width:560px){#mxwork .mxn{display:inline}}
/* the header must never clip: owner buttons collapse to icons, the strip and the demo chip shorten, a phone wraps */
@media (max-width:1700px){#mxwork .mxh{display:none}#slot-header .ctl-lbl{display:none}#slot-header .ctl-btn{padding:6px 9px}#demo .hide-s,#demo .hide-m{display:none!important}}
@media (max-width:1000px){header{flex-wrap:wrap}}
@media (max-width:1320px){#power{display:none!important}}
.mx-ghost{position:fixed;margin:0!important;pointer-events:none;z-index:6;transform-origin:50% 50%}
@media (prefers-reduced-motion:reduce){#mxwork.on,#mxwork.on .bars i{animation:none}#mxwork .bars i{transform:scaleY(.8)}}
"""

WORK_JS = r"""<script>
(function(){
var d=document,w=window,U=new URLSearchParams(location.search),RMQ=w.matchMedia&&matchMedia('(prefers-reduced-motion: reduce)');
w.mxOn=function(){if(U.get('still')==='1')return false;if(U.get('motion')==='1')return !(RMQ&&RMQ.matches);return !(RMQ&&RMQ.matches)&&U.get('still')!=='1'&&!navigator.webdriver&&!d.hidden};
function $(i){return d.getElementById(i)}

/* at work */
var wk=null,wkN=-1,wkH=-1;
w.mxWork=function(n,h){
  if(!wk){var lk=$('link');if(!lk||!lk.parentNode)return;wk=d.createElement('span');wk.id='mxwork';wk.className='chip';wk.hidden=true;wk.setAttribute('role','status');
    wk.innerHTML='<span class="bars" aria-hidden="true"><i></i><i></i><i></i></span><span class="mxn num">0</span><span class="mxt"></span><span class="mxh"></span>';
    var anchor=$('demo')||lk;anchor.parentNode.insertBefore(wk,anchor.nextSibling)}
  n=n|0;h=h|0;if(n===wkN&&h===wkH)return;var was=wkN>0;wkN=n;wkH=h;
  wk.hidden=n<1;wk.classList.toggle('on',n>0);
  wk.querySelector('.mxn').textContent=n;
  wk.querySelector('.mxt').textContent=n+' at work';
  wk.querySelector('.mxh').textContent=h>0?'+ '+h+' helper'+(h===1?'':'s'):'';
  wk.setAttribute('aria-label',n+' session'+(n===1?'':'s')+' working'+(h?', '+h+' helper'+(h===1?'':'s'):''));
  if(n>0&&!was&&w.mxOn()){wk.classList.remove('pop');void wk.offsetWidth;wk.classList.add('pop')}
};

/* rings: ease from the last reading; count the figure up */
var ringLast={};
function ease(t){return 1-Math.pow(1-t,3)}
w.mxRings=function(L){
  [['k-fh',L.fh_pct],['k-sd',L.sd_pct]].forEach(function(x){
    var box=$(x[0]);if(!box)return;var arc=box.querySelector('.arc'),tx=box.querySelector('text');if(!arc||!tx||x[1]==null){ringLast[x[0]]=null;return}
    var to=Math.min(100,Math.max(0,x[1])),from=ringLast[x[0]];ringLast[x[0]]=to;
    if(from==null)from=0;if(!w.mxOn()||Math.abs(from-to)<0.5)return;
    var c=parseFloat(arc.getAttribute('stroke-dasharray'))||0,final=arc.getAttribute('stroke-dashoffset');
    arc.style.transition='none';arc.setAttribute('stroke-dashoffset',(c*(1-from/100)).toFixed(1));void arc.getBoundingClientRect();
    arc.style.transition='';arc.setAttribute('stroke-dashoffset',final);
    var t0=performance.now(),dur=Math.min(1100,500+Math.abs(to-from)*10);
    (function f(t){var k=Math.min(1,(t-t0)/dur);tx.textContent=Math.round(from+(to-from)*ease(k))+'%';if(k<1&&d.contains(tx))requestAnimationFrame(f);else tx.textContent=Math.round(to)+'%'})(t0)})
};

/* leaving: the node is gone at once; a ghost of it fades out where it stood */
w.mxLeave=function(el){
  if(!w.mxOn()||!el.getBoundingClientRect||!el.cloneNode||!el.animate)return;
  var r=el.getBoundingClientRect();if(!r.width||!r.height||r.bottom<0||r.top>innerHeight)return;
  var g=el.cloneNode(true);g.removeAttribute('id');g.className+=' mx-ghost';g.setAttribute('aria-hidden','true');g.removeAttribute('data-id');
  Array.prototype.forEach.call(g.querySelectorAll('[id]'),function(n){n.removeAttribute('id')});
  g.style.left=r.left+'px';g.style.top=r.top+'px';g.style.width=r.width+'px';g.style.height=r.height+'px';d.body.appendChild(g);
  var a=g.animate([{opacity:1,transform:'none'},{opacity:0,transform:'translateX(14px) scale(.97)'}],{duration:320,easing:'cubic-bezier(.2,.8,.2,1)',fill:'forwards'});
  a.onfinish=a.oncancel=function(){g.remove()};setTimeout(function(){g.remove()},700)
};

/* panels: close with the same eyes as opening, then remove */
w.mxClose=function(p){
  if(!w.mxOn()||!p.animate){p.remove();return}
  p.style.pointerEvents='none';
  var a=p.animate([{opacity:1,transform:'none'},{opacity:0,transform:'translateY(10px) scale(.975)'}],{duration:170,easing:'cubic-bezier(.4,0,1,1)',fill:'forwards'});
  var done=function(){p.remove()};a.onfinish=done;a.oncancel=done;setTimeout(done,500)
};
})();
</script>"""
