"""board_updatebar (0.109.0): the update bar. Inside Claude Control for Android or for Windows, the owner sees a slim, colourful bar
at the top of the page the moment a newer build of THAT app is published ("Claude Control for Android 1.12.0 is ready"), instead of
finding it in the menu.

Where it sits, and why: at the TOP, in the page's flow just before #app (sticky, so it stays on screen), never at the bottom. The
bottom holds the phone's Overview / Search / Focus bar and the on-screen keyboard, and the terminal's input
lives there too; the top holds only the header, which the bar sits above (it pushes the page down, it never covers it) and the
needs-you bar, which stays under the header as before. #app's one-screen height gives the bar's height back (--ubh) so nothing
scrolls. The terminal, sheets and the menu are fixed overlays above it (the bar is z-index 30, sheets 99000).

What it shows: only for the owner (this script is sent to the owner only, with the menu's), only in the Android or Windows app
(window.boardHost.kind), only when board_menu.py's own check (window.boardUpdates.offer(): the app page's stOf / hrefOf) says the
offered build is newer than the installed one. Update is the same download link the app page's Update button is. Later hides it for
that version for 24 hours (localStorage, per device); a newer version shows it again. A tap on the text opens the app's page in
the menu (What's new). It looks again on load, every 15 minutes and when the app comes back to the foreground.

Overview and the project pages only (they are one page); Files and Secrets are pages of their own and do not carry it.
"""

CSS = r"""
#ubar{position:sticky;top:0;z-index:30;display:flex;align-items:center;gap:8px;min-height:44px;box-sizing:border-box;padding:6px 10px 6px calc(12px + env(safe-area-inset-left));padding-top:calc(6px + env(safe-area-inset-top));
 --ub-a:#8c3213;--ub-b:#ad4616;--ub-c:#a23a2a;color:#fff;background:linear-gradient(100deg,var(--ub-a),var(--ub-b) 58%,var(--ub-c));box-shadow:0 6px 20px -10px #000a,inset 0 -1px 0 #ffffff26;animation:ubin .28s cubic-bezier(.2,.8,.2,1)}
#ubar[hidden]{display:none}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]) #ubar{--ub-a:#5c2209;--ub-b:#7f3410;--ub-c:#6e2a22}}
:root[data-theme=dark] #ubar{--ub-a:#5c2209;--ub-b:#7f3410;--ub-c:#6e2a22}
#ubar .ub-b{flex:1 1 auto;min-width:0;display:flex;align-items:center;gap:9px;border:0;background:none;color:inherit;font:500 13.5px/1.25 var(--ui,system-ui,sans-serif);text-align:left;padding:4px 0;cursor:pointer;min-height:32px}
#ubar .ub-ic{flex:none;display:flex;width:22px;height:22px;color:#ffd9a8}
#ubar .ub-t{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#ubar .ub-t b{font-weight:700}
#ubar .ub-go,#ubar .ub-x{flex:none;display:inline-flex;align-items:center;justify-content:center;min-height:36px;box-sizing:border-box;border-radius:999px;font:650 13px var(--ui,system-ui,sans-serif);cursor:pointer;text-decoration:none;white-space:nowrap}
#ubar .ub-go{padding:0 16px;border:0;background:#fff;color:#7a2a0e;box-shadow:0 2px 8px -2px #0006}
#ubar .ub-x{padding:0 10px;border:0;background:none;color:#fff;opacity:.92}
@media (hover:hover){#ubar .ub-go:hover{filter:brightness(.95)}#ubar .ub-x:hover{background:#ffffff26}}
#ubar .ub-go:active,#ubar .ub-x:active{transform:scale(.96)}
#ubar .ub-b:focus-visible,#ubar .ub-go:focus-visible,#ubar .ub-x:focus-visible{outline:2px solid #fff;outline-offset:2px}
@keyframes ubin{from{transform:translateY(-100%);opacity:0}to{transform:none;opacity:1}}
@media (prefers-reduced-motion:reduce){#ubar{animation:none}#ubar .ub-go:active,#ubar .ub-x:active{transform:none}}
@media (max-width:640px){#ubar .ub-t{white-space:normal;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;line-height:1.25}#ubar .ub-b{font-size:13px}}
@media (max-width:420px){#ubar .ub-pre{display:none}}
@media (max-width:360px){#ubar{gap:4px;padding-right:6px}#ubar .ub-go{padding:0 12px}#ubar .ub-x{padding:0 6px}#ubar .ub-ic{display:none}}
html.hasub.ov:not(.scroll) #app,html.hasub.solo:not(.dvmore) #app{height:calc(100vh - var(--ubh,0px));height:calc(100dvh - var(--ubh,0px))}
"""

JS = r"""
(function(){
var U=window.boardUpdates,H=window.boardHost||{},M=window.boardMenu;
if(!U||!M||(H.kind!=='android'&&H.kind!=='windows'))return;
var root=document.documentElement,bar=null,DAY=86400000,KEY='board-update-later';
function esc(s){return M.esc(s)}
function later(){try{var j=JSON.parse(localStorage.getItem(KEY)||'{}');return j&&typeof j==='object'?j:{}}catch(e){return {}}}
function snoozed(o){var r=later()[o.key],d=r?Date.now()-(+r.t||0):0;return !!r&&r.v===o.version&&d>=0&&d<DAY}
function snooze(o){try{var j=later();j[o.key]={v:o.version,t:Date.now()};localStorage.setItem(KEY,JSON.stringify(j))}catch(e){}}
function sync(){var h=bar&&!bar.hidden?bar.offsetHeight:0;root.classList.toggle('hasub',h>0);root.style.setProperty('--ubh',h+'px');try{window.boardApp.relayout()}catch(e){}}
function hide(){if(!bar||bar.hidden)return;bar.hidden=true;sync()}
function make(){bar=document.createElement('div');bar.id='ubar';bar.hidden=true;bar.setAttribute('role','status');
  var app=document.getElementById('app');if(app&&app.parentNode)app.parentNode.insertBefore(bar,app);else document.body.insertBefore(bar,document.body.firstChild);
  bar.addEventListener('click',function(ev){var o=bar._o;if(!o)return;
    if(ev.target.closest('.ub-x')){snooze(o);hide();return}
    if(ev.target.closest('.ub-b')){M.open(o.page)}});
  window.addEventListener('resize',function(){if(!bar.hidden)sync()})}
function show(o){if(!bar)make();var same=bar._o&&bar._o.key===o.key&&bar._o.version===o.version&&bar._o.href===o.href&&!bar.hidden;bar._o=o;if(same)return;
  bar.innerHTML='<button class="ub-b" type="button" title="What’s new"><span class="ub-ic"><svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true" fill="none" stroke="currentColor" stroke-linecap="round"><path stroke-width="2.4" d="M12 1.8v4.4M12 17.8v4.4M1.8 12h4.4M17.8 12h4.4"/><path stroke-width="2" d="M5.5 5.5l2.4 2.4M16.1 16.1l2.4 2.4M18.5 5.5l-2.4 2.4M7.9 16.1l-2.4 2.4"/><circle cx="12" cy="12" r="2.8" fill="currentColor" stroke="none"/></svg></span>'+
    '<span class="ub-t"><b><span class="ub-pre">Claude Control for </span>'+esc(o.name.replace(/^Claude Control for /,'')+' '+o.version)+'</b> is ready</span></button>'+
    '<a class="ub-go" href="'+esc(o.href)+'" download>Update</a><button class="ub-x" type="button" aria-label="Later: hide this for a day">Later</button>';
  bar.hidden=false;sync()}
function render(){var o=null;try{o=U.offer()}catch(e){}if(!o||snoozed(o)){hide();return}show(o)}
function check(force){try{var p=U.ask(force);if(p&&p.then)p.then(render)}catch(e){}render()}
document.addEventListener('board:apps',render);
document.addEventListener('visibilitychange',function(){if(document.visibilityState==='visible')check(false)});
window.addEventListener('focus',function(){check(false)});
setInterval(function(){check(true)},15*60*1000);
check(true);
})();
"""

UPDATEBAR_JS = "<style>" + CSS + "</style><script>" + JS + "</script>"
