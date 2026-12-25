"""board_intro: the One Development signature (20 Nov 2026): the gold badge in About and the menu, and a short intro on a cold load.

The badge is a true circular PNG/WebP (server/bin/pwa/one-development-<size>.*, masters in branding/one-development/).
The intro (`INTRO_HTML`, put right after <body> on the board's page only) is a 2-second muted clip (one-development-intro.mp4,
no audio track) over a near-black screen. Rules, all enforced in the script below:
  - never inside the Android or Windows app (their own loading screen is there; real autoplay policy of their web views is unverified)
  - cold load only: not on a reload or back/forward, and once per browser session (sessionStorage); ?intro=1 forces it (captures), ?intro=cold plays the real rules in a driven browser (tests); a driven browser otherwise skips it
  - the clip plays only for the owner, with motion allowed, not Save-Data, not a slow connection; everyone else sees the still badge
    for a moment, nothing else (a visitor never downloads the clip)
  - plays once, never loops, ends on its last frame, then fades into the app; a tap, key or Esc skips; at most 2.5 s in the way
  - the video is aria-hidden; the page's own <img alt="One Development"> still is the accessible content
"""

FILES = ([f"one-development-{n}.{e}" for n in (32, 64, 128, 256) for e in ("png", "webp")]
         + ["one-development-512.webp", "one-development-poster.webp", "one-development-intro.mp4"])

INTRO_CSS = r"""
#ccintro{position:fixed;inset:0;z-index:2147483000;background:#070707;display:grid;place-items:center;opacity:1;transition:opacity .45s ease;touch-action:manipulation}
#ccintro.out{opacity:0;pointer-events:none}
#ccintro .ib{position:relative;width:min(64vmin,300px);aspect-ratio:1}
#ccintro .ib img,#ccintro .ib video{position:absolute;inset:0;width:100%;height:100%;display:block;object-fit:contain}
#ccintro .ib video{opacity:0;transition:opacity .25s ease;-webkit-mask-image:radial-gradient(circle,#000 60%,transparent 71%);mask-image:radial-gradient(circle,#000 60%,transparent 71%)}
#ccintro.vid .ib video{opacity:1}#ccintro.vid .ib img{opacity:0;transition:opacity .25s ease .1s}
@media (prefers-reduced-motion:reduce){#ccintro{transition:none}#ccintro .ib video,#ccintro .ib img{transition:none}}
/* the signature: a small badge on its own dark disc (so it reads on a light surface too) beside the wordmark as text */
.odsig{display:flex;align-items:center;justify-content:center;gap:10px;color:var(--fg2)}
.odsig .odb{flex:none;width:32px;height:32px;border-radius:50%;background:#070707;box-shadow:0 0 0 1px rgba(0,0,0,.55),0 2px 6px rgba(0,0,0,.28);overflow:hidden;display:block}
.odsig .odb img{display:block;width:100%;height:100%}
.odsig .odt{display:flex;flex-direction:column;line-height:1.25;min-width:0}.odsig .odt b{font-size:13.5px;font-weight:600;color:var(--fg)}.odsig .odt span{font-size:11.5px;color:var(--mut)}
"""

INTRO_HTML = r"""<style>__CSS__</style><div id="ccintro" role="presentation" data-owner="__OWNER__"><div class="ib"><picture><source srcset="/pwa/one-development-256.webp" type="image/webp"><img id="ccintro-still" src="/pwa/one-development-256.png" alt="One Development" width="256" height="256" decoding="async"></picture></div></div>
<script>(function(){
var el=document.getElementById('ccintro');if(!el)return;
function gone(){try{el.remove()}catch(e){if(el.parentNode)el.parentNode.removeChild(el)}document.documentElement.classList.remove('ccintro-on')}
try{
var d=document.documentElement,U=new URLSearchParams(location.search),force=U.get('intro')==='1',ss=null;
try{ss=window.sessionStorage}catch(e){}
var nav=(performance.getEntriesByType&&performance.getEntriesByType('navigation')[0])||{},cold=!nav.type||nav.type==='navigate';
var seen=false;try{seen=!!(ss&&ss.getItem('cc-intro'))}catch(e){}
if(/ClaudeControl(Android|Windows)\//.test(navigator.userAgent||'')){gone();return}  /* the apps have their own loading screen: no web intro inside them */
if(!force&&((navigator.webdriver&&U.get('intro')!=='cold')||!cold||seen)){gone();return}  /* a driven browser (the test suites) skips it unless ?intro=cold or 1 */
try{if(ss)ss.setItem('cc-intro','1')}catch(e){}
var RMQ=window.matchMedia&&matchMedia('(prefers-reduced-motion: reduce)'),calm=!!(RMQ&&RMQ.matches)||U.get('still')==='1',
    cn=navigator.connection||{},slow=!!(cn.saveData||/(^|-)2g$|^3g$/.test(cn.effectiveType||'')),
    owner=el.getAttribute('data-owner')==='1',play=owner&&!calm&&!slow,done=false,v=null,t0=Date.now();
d.classList.add('ccintro-on');
function fin(){if(done)return;done=true;clearTimeout(tCap);clearTimeout(tStart);
  if(v){try{v.pause()}catch(e){}}
  if(calm){gone();return}
  el.classList.add('out');setTimeout(gone,520)}
var tCap=setTimeout(fin,play?2500:(calm?900:1100)),tStart=0;
if(calm){setTimeout(fin,900)}
el.addEventListener('click',fin);el.addEventListener('touchend',fin,{passive:true});
document.addEventListener('keydown',function(e){if(el.parentNode)fin()},{once:true});
if(!play)return;
v=document.createElement('video');v.muted=true;v.defaultMuted=true;v.setAttribute('muted','');v.setAttribute('playsinline','');v.playsInline=true;v.loop=false;v.preload='auto';
v.setAttribute('aria-hidden','true');v.tabIndex=-1;v.disablePictureInPicture=true;v.setAttribute('disablepictureinpicture','');v.controls=false;v.poster='/pwa/one-development-poster.webp';
v.src='/pwa/one-development-intro.mp4';
v.addEventListener('playing',function(){clearTimeout(tStart);el.classList.add('vid')});
v.addEventListener('ended',function(){setTimeout(fin,260)});
v.addEventListener('error',function(){fin()});
el.querySelector('.ib').appendChild(v);
/* no autoplay (a policy, a slow start): do not make anyone wait; the still is already showing */
tStart=setTimeout(function(){if(!el.classList.contains('vid'))fin()},900);
var p=v.play();if(p&&p.catch)p.catch(function(){fin()});
}catch(e){gone()}
})();</script>"""


def intro_html(owner):
    return INTRO_HTML.replace("__CSS__", INTRO_CSS).replace("__OWNER__", "1" if owner else "0")
