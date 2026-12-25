"""board_motion: the board-wide motion layer (19 Nov 2026), loaded after the page's own styles.

One language, three signatures, all `transform`/`opacity` only and all off under prefers-reduced-motion (the page's
own rule at the end of PAGE already zeroes every animation and transition) and while the tab is hidden:

  working     a calm sheen drifts across the card, over the bot's bob and the running light under it
  needs you   (the page's red breathing, unchanged)
  idle        nothing moves: quiet is the signal

Plus: a terminal panel eases in, buttons answer a press, a card's state change cross-fades its colours.
No JS beyond a three-line visibility switch (`html.mx-hid` pauses every animation while the tab is in the
background, so a board left open on a second screen costs nothing when nobody can see it).
"""

MOTION_CSS = r"""
/* working: one slow sheen, 7 s a pass, low opacity, never over the text's contrast */
.card.working::before{content:"";position:absolute;inset:0;width:46%;pointer-events:none;border-radius:inherit;z-index:0;
  background:linear-gradient(100deg,transparent,color-mix(in srgb,var(--work) 11%,transparent) 50%,transparent);
  transform:translateX(-120%);animation:mxsheen 7s ease-in-out infinite;animation-delay:var(--ph,0s);will-change:transform}
@keyframes mxsheen{0%{transform:translateX(-120%)}55%,100%{transform:translateX(260%)}}
/* a card whose state just changed settles in: the border colour and glow already ease (.4 s) */
.card,.srow{transition:border-color .4s,box-shadow .4s,background-color .25s,opacity .25s}
/* the terminal panel eases in */
.ctl-term{animation:mxpanel .22s cubic-bezier(.2,.8,.2,1) both}
@keyframes mxpanel{from{opacity:0;transform:translateY(10px) scale(.975)}to{opacity:1;transform:none}}
/* press feedback: the control answers the finger before the action lands */
header button,.ctl-btn,.seg button,.tabs button,.ctl-term-bar button,.ctl-term-keys button,.ctl-term-compose button{transition:transform .12s cubic-bezier(.2,.8,.2,1),background-color .15s,color .15s}
header button:active,.ctl-btn:active,.seg button:active,.tabs button:active,.ctl-term-bar button:active,.ctl-term-keys button:active,.ctl-term-compose button:active{transform:scale(.93)}
.srow:active{transform:scale(.996)}
/* the menus and the voice sheet unfold from the bar */
.ctl-term-menu:not([hidden]){animation:mxmenu .16s cubic-bezier(.2,.8,.2,1) both;transform-origin:top right}
@keyframes mxmenu{from{opacity:0;transform:translateY(-6px) scale(.97)}to{opacity:1;transform:none}}
/* nothing runs in a hidden tab */
html.mx-hid *,html.mx-hid *::before,html.mx-hid *::after{animation-play-state:paused!important}
@media (prefers-reduced-motion:reduce){.card.working::before{display:none}.ctl-term,.ctl-term-menu:not([hidden]){animation:none}
  header button:active,.ctl-btn:active,.seg button:active,.tabs button:active,.ctl-term-bar button:active,.ctl-term-keys button:active,.ctl-term-compose button:active,.srow:active{transform:none}}
"""

MOTION_JS = r"""<script>
(function(){var d=document,h=d.documentElement;function v(){h.classList.toggle('mx-hid',!!d.hidden)}d.addEventListener('visibilitychange',v);v()})();
</script>"""

import board_work  # noqa: E402  round 2: at-work strip, ring ease, leave/close animations (gated by window.mxOn)
MOTION_CSS += board_work.WORK_CSS
MOTION_JS += board_work.WORK_JS

import board_mic  # noqa: E402  the single owner of the microphone
MOTION_JS = board_mic.MIC_JS + MOTION_JS
