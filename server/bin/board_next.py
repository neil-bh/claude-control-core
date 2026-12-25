"""board_next: the layer over Claude Control's page (0.28.0), for every viewer.

Two strings the board splices into its page (CSS after its own, script after its own):

  NEXT_CSS  layout for the phone (one-line count strip, bottom bar, safe areas), the wide-and-short "car" screen
            and the 1700px+ desktop; container queries for the list, feed and tiles; and the new pieces below.
  NEXT_JS   stacked toasts (window.boardToast), haptics (window.boardBuzz), the command palette (Ctrl/Cmd+K, /),
            keyboard shortcuts with a ? overlay, the "needs you" bar, the phone's bottom bar, focus mode
            (hands-free: one session, big type, big mic and speaker), view transitions, remembered choices.

It only reads what the page already holds (window.boardApp, set at the end of the board's own script). Anything
that acts on a session (send, terminal, read aloud, dictate) goes through window.boardControl, which exists
only when board_control.py's script was served, that is: only for the owner. Nothing here talks to the network.
"""

NEXT_CSS = r"""
/* ================= board_next (0.28.0) ================= */
#app{padding-left:max(14px,env(safe-area-inset-left));padding-right:max(14px,env(safe-area-inset-right));padding-top:max(10px,env(safe-area-inset-top))}
.kbd{display:inline-block;min-width:20px;padding:1px 5px;border:1px solid var(--line2);border-bottom-width:2px;border-radius:5px;background:var(--panel2);color:var(--fg2);font:600 11px/1.5 var(--ui);text-align:center;white-space:nowrap}
.ni{flex:none;display:block;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
.skel{display:block;height:1em;border-radius:6px;background:linear-gradient(90deg,var(--line) 25%,var(--line2) 37%,var(--line) 63%);background-size:400% 100%;animation:skel 1.4s ease infinite;opacity:.55}
@keyframes skel{from{background-position:100% 50%}to{background-position:0 50%}}
html.offline #link{background:var(--need);border-color:transparent;color:#fff}html.offline #link b{color:#fff}
.empty{text-wrap:balance}
/* feed: routine lines step back, the ones that want you step forward */
#feed li.k-stop,#feed li.k-start,#feed li.k-end,#feed li.k-inject{opacity:.78}
#feed li.k-need .x{color:var(--need);font-weight:600}
#feed li:first-child time{color:var(--fg2)}
/* panels adapt to their own width, wherever the layout puts them */
#p-list{container:plist/inline-size}#p-feed{container:pfeed/inline-size}.kpis{container:kpis/inline-size}
@container plist (max-width:300px){.srow .mg,.srow .hd,.srow .sw{display:none}}
@container plist (min-width:520px){.srow{grid-template-columns:30px minmax(0,1fr) auto;padding-top:7px;padding-bottom:7px}.srow .n{font-size:14.5px}.srow .mg{width:72px}}
/* phone-width session rows: the whole width is the row (the owner, 21 Nov). No tick box and no end button: a long press opens the row menu
   (Select, End, Open ...) and, once Select is on, a tap toggles a row. Name + tokens on line 1, request + state on line 2. */
@container plist (max-width:480px){
html .srow,html.can-end .srow{grid-template-columns:26px minmax(0,1fr) auto auto;gap:1px 6px;padding:6px 8px 6px 7px;-webkit-touch-callout:none;-webkit-user-select:none;user-select:none}
html .srow .n{grid-column:2/4;grid-row:1}
html .srow .m{grid-column:4;grid-row:1;gap:5px;justify-self:end}
html .srow .mg{width:28px}
html .srow .hd:nth-child(n+2){display:none}
html .srow .st{grid-column:3/5;grid-row:2;justify-self:end}
html .srow .t{grid-column:2;grid-row:2}
html .srow .un{grid-column:2/5}
}
/* touch: no end button on a row (the long-press menu has End); a mouse keeps its small one, in its own column */
@container plist (max-width:480px){
@media (pointer:coarse){html .srow .endx{display:none}}
@media (hover:hover) and (pointer:fine){html.can-end .srow{grid-template-columns:26px minmax(0,1fr) auto auto 26px}html .srow .endx{grid-column:5;grid-row:1/3;width:24px;height:24px}html .srow .un{grid-column:2/5}}
}
@container plist (max-width:300px){html .srow .endx{display:none}}
/* desktop, narrow list: step, ETA and start share line 2 with the state; the tool (or what it waits for) has line 3 at the full row width, so it is not cut to "…" beside the state.
   Not on a wide, short screen (a car's 1920x720): there every row must show, so the rows keep their two lines */
@media (min-width:700px) and (min-height:801px),(min-width:700px) and (max-aspect-ratio:199/100){
@container plist (max-width:480px){
html .srow .t{display:contents}
html .srow .sl1{grid-column:2;grid-row:2;align-self:baseline;min-width:0}
html .srow .st{align-self:baseline}
html .srow .sl2{grid-column:2/5;grid-row:3;min-width:0;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;line-clamp:2;overflow:hidden}
html .srow .sep{display:none}
html .srow .un{grid-row:4}
html .srow .dot,html.can-end .srow .endx{grid-row:1/4}
}
}
/* 0.141.4: on a phone a session's status gets three lines before any "…" (two cut "Waiting on you: Claude has a…") */
@media (max-width:520px){html .srow .t,html .srow .sl2{-webkit-line-clamp:3;line-clamp:3}}
/* 0.141.4: a wide, short screen (a car's 1920x720) keeps each status to one line, so the waiting strip no longer pushes the 7th row out of sight */
@media (min-width:700px) and (max-height:800px) and (min-aspect-ratio:2/1){html .srow .t{-webkit-line-clamp:1;line-clamp:1}}
.srow .sep{font-style:normal}
@container pfeed (min-width:620px){html.ov #feed li>span:last-child{-webkit-line-clamp:1}}
/* 0.141.5: a narrow Live feed panel (700 px wide window) cut its own title to "LIVE FEE": the last-event time yields first */
@container pfeed (max-width:340px){html .ph .flive{display:none}}
@container kpis (max-width:1040px){.tile .s{display:none}}
@container kpis (max-width:860px){.tile .l{font-size:0}.tile .l::after{content:attr(data-s);font-size:11px}.ring .rw{display:none}}
/* scrolling pages keep their header in reach, on glass */
html.dv:not(.solo) #app>header,html.dvmore #app>header{position:sticky;top:0;z-index:7;margin:-10px -14px 0;padding:10px 14px 8px;background:var(--glass);-webkit-backdrop-filter:blur(14px) saturate(1.5);backdrop-filter:blur(14px) saturate(1.5)}
@media (max-width:899px){html.solo #app>header{position:sticky;top:0;z-index:7;margin:-8px -12px 0;padding:8px 12px 6px;background:var(--glass);-webkit-backdrop-filter:blur(14px) saturate(1.5);backdrop-filter:blur(14px) saturate(1.5)}}
/* ---------- header buttons ---------- */
.hbtn{cursor:pointer;gap:6px;padding:2px 9px}.hbtn .kbd{margin-left:2px}
.hbtn .hl{display:none}@media (min-width:1800px){.hbtn .hl{display:inline}}
@media (max-width:1600px){.hbtn .kbd{display:none}}
@media (max-width:699px){#palbtn{display:none}}
@media (max-width:899px){#clock{display:none}}
/* ---------- toasts: a stack, newest at the bottom ---------- */
#toasts{position:fixed;left:50%;bottom:calc(16px + env(safe-area-inset-bottom));transform:translateX(-50%);z-index:calc(var(--z-toast,100000) + 1);display:flex;flex-direction:column;gap:8px;align-items:center;pointer-events:none;width:max-content;max-width:calc(100vw - 24px)}
html.hasnav #toasts{bottom:calc(74px + env(safe-area-inset-bottom))}
html.ctl-has-term #toasts{bottom:auto;top:calc(58px + env(safe-area-inset-top))}
.toast{pointer-events:auto;display:flex;align-items:center;gap:10px;max-width:min(560px,100%);background:var(--fg);color:var(--bg);border-radius:var(--r3);padding:9px 14px;font-size:13px;line-height:1.35;box-shadow:var(--e3);animation:toastin var(--d2) var(--spring)}
.toast.out{animation:toastout var(--d2) var(--ease) forwards}
.toast .td{flex:none;width:8px;height:8px;border-radius:50%;background:var(--accent)}
.toast.ok .td{background:var(--work)}.toast.err .td{background:var(--need)}
.toast.busy .td{background:none;width:13px;height:13px;border:2px solid color-mix(in srgb,var(--bg) 35%,transparent);border-top-color:var(--bg);animation:spin .7s linear infinite}
.toast button{flex:none;border:0;border-radius:var(--rf);padding:5px 12px;background:var(--brand);color:#141000;font:700 12.5px var(--ui);cursor:pointer}
@keyframes toastin{from{opacity:0;transform:translateY(10px) scale(.96)}}@keyframes toastout{to{opacity:0;transform:translateY(6px) scale(.97)}}@keyframes spin{to{transform:rotate(360deg)}}
/* ---------- "needs you": one bar, one tap ---------- */
#needbar{flex:none;display:flex;align-items:center;gap:10px;min-width:0;padding:7px 8px 7px 12px;border-radius:var(--r3);border:1px solid var(--need);background:color-mix(in srgb,var(--need) 13%,var(--panel));box-shadow:0 0 0 1px color-mix(in srgb,var(--need) 30%,transparent),0 8px 26px -10px var(--need);animation:needin var(--d3) var(--spring)}
#needbar[hidden]{display:none}
#needbar .nb-i{flex:none;display:flex;color:var(--need);animation:nbwave 1.6s ease-in-out infinite}
#needbar .nb-t{min-width:0;flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-size:13.5px;color:var(--fg2)}
#needbar .nb-r::before,#needbar .nb-d::before{content:"\20\00b7\20 "}
#needbar .nb-t b{color:var(--fg);font-weight:650}#needbar .nb-t .num{color:var(--need);font-weight:600}
#needbar .nb-b{flex:none;display:inline-flex;align-items:center;gap:6px;border:1px solid var(--line2);background:var(--panel);color:var(--fg);border-radius:var(--rf);padding:5px 13px;font:600 13px var(--ui);cursor:pointer;text-decoration:none;transition:transform var(--d1) var(--ease)}
#needbar .nb-b:active{transform:scale(.95)}
#needbar .nb-b.pri{background:var(--need);border-color:transparent;color:#fff}
#needbar .nb-m{flex:none;font-size:12px;color:var(--need);font-weight:650;cursor:pointer;border:0;background:none;padding:4px 6px}
@keyframes needin{from{opacity:0;transform:translateY(-8px)}}@keyframes nbwave{0%,100%{transform:rotate(-8deg)}50%{transform:rotate(10deg)}}
/* one project's own page already leads with what it waits on (its card), beside its terminal */
@media (min-width:900px){html.solo:not(.dvmore) #needbar{display:none!important}}
/* 0.110.0: on a phone the bar is two lines, never a stub: the name on the first (the time waited is in the Sessions list), the reason (two lines at most) under it */
@media (max-width:699px){#needbar .nb-t{display:grid;grid-template-columns:minmax(0,1fr) auto;column-gap:8px;white-space:normal;line-height:1.25}#needbar .nb-t b{grid-column:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}#needbar .nb-w{display:none}#needbar .nb-d{display:none}#needbar .nb-r{grid-column:1/-1;grid-row:2;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;line-clamp:2;overflow:hidden;overflow-wrap:anywhere}#needbar .nb-r::before,#needbar .nb-d::before{content:none}}
@media (max-width:340px){#needbar .nb-b.pri>span{display:none}#needbar .nb-b{padding:8px 11px}}
@media (max-width:699px){#needbar{padding:6px 6px 6px 10px;gap:8px}#needbar .nb-t{font-size:12.5px}#needbar .nb-b{padding:8px 13px}#needbar .nb-b+.nb-b,#needbar .nb-m,#needbar .nb-x{display:none}}
/* ---------- command palette and the shortcuts sheet ---------- */
/* :not(.ctl-term): the terminal panel uses its own 'ovl' class on phones (board_control.py); this sheet style must not reach it (17 Nov) */
/* 0.54.0: one stacking scale for everything the board lays over itself. Terminal panels (floating or docked) live in
   --z-term (board_control.py front() keeps them below 10000); every sheet, drawer and dialog sits above them all. */
:root{--z-term:200;--z-view:10000;--z-sheet:99000;--z-dialog:99500;--z-toast:100000}
.ovl:not(.ctl-term){position:fixed;inset:0;z-index:var(--z-sheet,99000);display:flex;justify-content:center;align-items:flex-start;padding:max(9vh,calc(12px + env(safe-area-inset-top))) 12px 12px;background:var(--scrim);-webkit-backdrop-filter:blur(3px);backdrop-filter:blur(3px);animation:ovlin var(--d2) ease-out}
.ovl[hidden]{display:none}@keyframes ovlin{from{opacity:0}}
/* 0.69.0 boardModal: the page behind an overlay is inert and does not scroll; one X button for every sheet */
html.bm-lock,html.bm-lock body{overflow:hidden;overscroll-behavior:none}
.ovl:not(.ctl-term),.ctl-modal,.ctl-pickf,#legend,#needsd,.nt-ovl,.es-ovl,#cccc{overscroll-behavior:contain}
/*__PBAR_CSS__*/
.dlg{width:min(640px,100%);max-height:min(560px,100%);display:flex;flex-direction:column;background:var(--panel);border:1px solid var(--line2);border-radius:var(--r4);box-shadow:var(--e3);overflow:hidden;animation:dlgin var(--d2) var(--spring)}
@keyframes dlgin{from{opacity:0;transform:translateY(-10px) scale(.97)}}
#pal .pin{display:flex;align-items:center;gap:10px;padding:13px 16px;border-bottom:1px solid var(--line);color:var(--mut)}
#pal input{flex:1;min-width:0;border:0;outline:0;background:none;color:var(--fg);font:500 16px var(--ui)}
#pal input::placeholder{color:var(--mut)}
#pal .to{flex:none;display:inline-flex;align-items:center;gap:6px;background:color-mix(in srgb,var(--accent) 18%,transparent);color:var(--fg);border-radius:var(--rf);padding:3px 6px 3px 11px;font-size:12.5px;font-weight:600}
#pal .to button{border:0;background:none;color:var(--mut);cursor:pointer;font-size:15px;line-height:1;padding:0 4px}
#pal .pl{overflow-y:auto;overscroll-behavior:contain;padding:6px;scrollbar-width:thin}
#pal .ph2{padding:8px 10px 4px;font-size:11px;font-weight:650;letter-spacing:.05em;text-transform:uppercase;color:var(--mut)}
.pi{display:flex;align-items:center;gap:11px;padding:8px 10px;border-radius:var(--r2);cursor:pointer;min-height:42px}
.pi .pic{flex:none;width:28px;display:flex;justify-content:center;color:var(--fg2)}
.pi .pt{min-width:0;flex:1;display:flex;flex-direction:column}
.pi .pt b{font-weight:600;font-size:13.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pi .pt span{font-size:11.5px;color:var(--mut);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pi .pt span.need{color:var(--need);font-weight:600}.pi .pt span.work{color:var(--work)}
.pi .pa{flex:none;display:flex;gap:4px}
.pi .pa button{display:inline-flex;align-items:center;justify-content:center;width:32px;height:30px;border:1px solid var(--line);border-radius:var(--r2);background:var(--panel2);color:var(--fg2);cursor:pointer}
.pi .pa button:hover{border-color:var(--accent);color:var(--fg)}
.pi.on{background:color-mix(in srgb,var(--accent) 16%,transparent)}.pi.on .pic{color:var(--accent)}
#pal .pf{display:flex;gap:14px;align-items:center;padding:8px 14px;border-top:1px solid var(--line);font-size:11.5px;color:var(--mut);white-space:nowrap;overflow:hidden}
#pal .pe{padding:26px 16px;text-align:center;color:var(--mut);font-size:13px}
@media (max-width:699px){.ovl:not(.ctl-term){padding:calc(8px + env(safe-area-inset-top)) 8px 8px}.dlg{max-height:100%}#pal .pf{display:none}.pi{min-height:48px}.pi .pa button{width:40px;height:38px}}
#keys .dlg{width:min(720px,100%)}
#keys .kb{flex:1 1 auto;min-height:0;overflow-y:auto;overscroll-behavior:contain;padding:0 18px 18px}
#keys h4{margin:14px 0 6px;font-size:11px;letter-spacing:.05em;text-transform:uppercase;color:var(--mut)}
#keys .kg{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:6px 18px}
#keys .kr{display:flex;align-items:center;justify-content:space-between;gap:10px;font-size:13px;color:var(--fg2);padding:3px 0}
#keys .kr span:last-child{display:flex;gap:4px;flex:none}
/* ---------- the phone: a first-class layout ---------- */
#nav{display:none}
@media (max-width:699px){
 html.ov .tabs{display:none!important}
 /* the counts are one line of five; the two usage rings share the next */
 .kpis{grid-template-columns:repeat(22,minmax(0,1fr));gap:6px 0}
 .tile,.tile.k2{grid-column:span 4;padding:6px 1px 5px;text-align:center;margin-right:5px}
 #k-out{grid-column:span 6;margin-right:0}
 #k-fh,#k-sd,#k-gm,#k-cu{grid-column:span 11;padding:5px 9px;text-align:left}#k-sd,#k-cu{margin-right:0}
 .kpis.ga{grid-template-columns:repeat(20,minmax(0,1fr))}.kpis.ga .tile{grid-column:span 4}.kpis.ga #k-out{grid-column:span 4}
 .kpis.ga #k-fh,.kpis.ga #k-sd,.kpis.ga #k-gm,.kpis.ga #k-cu{grid-column:span 10;text-align:left}
 @media (min-width:390px){.kpis.ga #k-fh,.kpis.ga #k-sd,.kpis.ga #k-gm,.kpis.ga #k-cu{grid-column:span 5;padding:5px 1px 5px 4px;margin-right:5px}.kpis.ga #k-cu{margin-right:0}.kpis.ga .ring{gap:3px}.kpis.ga .ring svg{width:27px;height:27px}html .kpis.ga .ring .rw{display:none!important}}
 .tile .l{justify-content:center;font-size:0;gap:0}.tile .l i{display:none}.tile .l::after{content:attr(data-s);font-size:10px;letter-spacing:0}
 .tile .v{font-size:20px}.tile::after{left:22%;width:56%}
 #nav{display:flex;flex:none;order:99;align-items:stretch;gap:2px;margin:0 -12px -10px;padding:3px max(8px,env(safe-area-inset-left)) calc(3px + env(safe-area-inset-bottom)) max(8px,env(safe-area-inset-right));
   background:var(--glass);-webkit-backdrop-filter:blur(16px) saturate(1.6);backdrop-filter:blur(16px) saturate(1.6);border-top:1px solid var(--line)}
 /* 0.95.0: the bar is pinned to the screen's bottom edge whatever the page's height (folded cards, a short page, Focus); the page reserves its room */
 html.hasnav #nav{position:fixed;left:0;right:0;bottom:0;margin:0;z-index:7}
 html.hasnav #app{padding-bottom:calc(58px + var(--askres,0px) + env(safe-area-inset-bottom,0px))}
 /* "Now" is the sessions; the Live feed is an ordinary foldable panel (chevron, folded by default on a phone): no tick line, no close chip */
 html.ov #p-list:has(+ #p-feed.cc){max-height:none;flex:1 1 0}
 html.ov #p-list:has(+ #p-feed:not(.cc)){max-height:42%}
 .ring .rw{display:none} .ring svg{width:32px;height:32px} #k-fh,#k-sd,#k-gm{padding:5px 8px}
 #nav button,#nav a{flex:1 1 0;min-width:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:1px;border:0;background:none;color:var(--mut);font:600 10.5px var(--ui);padding:2px 2px 2px;min-height:42px;border-radius:var(--r3);cursor:pointer;position:relative;text-decoration:none;transition:color var(--d1),transform var(--d1) var(--ease)}
 #nav button:active,#nav a:active{transform:scale(.92)}
 #nav .nvi{display:flex;align-items:center;justify-content:center;width:46px;height:26px;border-radius:var(--rf);transition:background var(--d2)}
 #nav [aria-pressed=true]{color:var(--fg)}#nav [aria-pressed=true] .nvi{background:color-mix(in srgb,var(--accent) 24%,transparent);color:var(--accent)}
 #nav .nvb{position:absolute;top:2px;left:calc(50% + 6px);min-width:16px;height:16px;border-radius:8px;background:var(--need);color:#fff;font-size:10px;line-height:16px;padding:0 4px}
 #nav .nvb[hidden]{display:none}
}
@media (max-width:699px) and (max-height:480px){#nav button,#nav a{flex-direction:row;gap:6px;min-height:34px}#nav .nvi{width:30px;height:24px}}
/* ---------- the desktop with room to spare: sessions get a full-height column of their own ---------- */
@media (min-width:1700px) and (max-width:2199px) and (min-height:801px){
 html.ov #main{grid-template-columns:minmax(0,1fr) minmax(340px,.42fr) minmax(380px,.46fr);grid-template-rows:minmax(0,1fr) auto;grid-template-areas:"sky feed list" "tl feed list"}
 html.ov .colL,html.ov .colR{display:contents}
 html.ov #p-sky{grid-area:sky} html.ov #p-tl{grid-area:tl;max-height:60vh} html.ov #p-feed{grid-area:feed} html.ov #p-list{grid-area:list;max-height:none}
}
/* ---------- wide and short (a car's dashboard screen, 1920x720): three columns, slim count strip ---------- */
@media (min-width:1500px) and (max-height:800px){
 html.ov #main{grid-template-columns:minmax(0,1.2fr) minmax(0,1fr) minmax(360px,.58fr);grid-template-rows:auto minmax(0,1fr);grid-template-areas:"sky tl list" "sky feed list"}
 html.ov .colL,html.ov .colR{display:contents}
 html.ov #p-sky{grid-area:sky} html.ov #p-tl{grid-area:tl;max-height:60vh} html.ov #p-feed{grid-area:feed} html.ov #p-list{grid-area:list;max-height:none}
 html.ov .tile{display:flex;align-items:baseline;gap:9px;padding:6px 13px 5px}html.ov .tile .v{order:-1;font-size:24px}html.ov .tile .s{display:none}
 html.ov #k-fh,html.ov #k-sd{display:block;padding:4px 12px}html.ov .ring svg{width:36px;height:36px}
}
/* ---------- focus mode: one session, big type, big buttons ---------- */
#focus{position:fixed;inset:0;z-index:var(--z-view,10000);display:flex;flex-direction:column;background:var(--bg);color:var(--fg);--fz:1;
  padding:0;animation:ovlin var(--d2) ease-out}
#focus[hidden]{display:none}
#focus .fx-body{flex:1 1 auto;min-height:0;display:flex;flex-direction:column;padding:12px max(16px,env(safe-area-inset-right)) max(12px,env(safe-area-inset-bottom)) max(16px,env(safe-area-inset-left))}
#focus::before{content:"";position:absolute;inset:0;z-index:-1;pointer-events:none;background:radial-gradient(70vw 60vh at 12% -10%,var(--glow1),transparent 62%),radial-gradient(70vw 70vh at 100% 110%,var(--glow2),transparent 60%)}
#focus .fx-top{flex:none;display:flex;align-items:center;gap:10px;min-width:0;padding-top:max(8px,env(safe-area-inset-top));padding-left:max(6px,env(safe-area-inset-left));padding-right:max(8px,env(safe-area-inset-right))}
#focus{--fxh:48px;--fxr:14px}
/* one button design (the owner, 21 Nov): every control in focus mode is --fxh tall, with the same border, corner, fill and type; only the state colours differ */
#focus .fx-nav,#focus .fx-big,#focus .fx-send,#focus .fx-quick button{box-sizing:border-box;display:inline-flex;align-items:center;justify-content:center;gap:8px;min-height:var(--fxh);height:var(--fxh);padding:0 16px;border:1px solid var(--line2);border-radius:var(--fxr);background:var(--panel);color:var(--fg);font:650 15px var(--ui);cursor:pointer;box-shadow:var(--e1);position:relative;transition:transform var(--d1) var(--ease),background var(--d2),border-color var(--d1),color var(--d1)}
#focus .fx-nav{flex:none;width:var(--fxh);padding:0;color:var(--fg2)}
#focus .fx-nav:hover,#focus .fx-big:hover,#focus .fx-quick button:hover{border-color:var(--accent);color:var(--fg)}#focus .fx-nav:active,#focus .fx-big:active,#focus .fx-send:active,#focus .fx-quick button:active{transform:scale(.96)}
#focus .fx-who{min-width:0;flex:1;display:flex;align-items:center;gap:12px}
#focus .fx-who .fx-n{min-width:0;display:flex;flex-direction:column}
#focus .fx-who b{font-size:clamp(17px,2.2vw,26px);font-weight:680;letter-spacing:-.01em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#focus .fx-who span.fx-st{font-size:clamp(12.5px,1.3vw,16px);font-weight:600;color:var(--mut)}
#focus .fx-who span.fx-st.working{color:var(--work)}#focus .fx-who span.fx-st.needs-input{color:var(--need)}
#focus .fx-dots{flex:none;display:flex;gap:5px;align-items:center}#focus .fx-dots i{width:7px;height:7px;border-radius:50%;background:var(--line2)}
#focus .fx-dots i.working{background:var(--work)}#focus .fx-dots i.needs-input{background:var(--need)}#focus .fx-dots i.cur{outline:2px solid var(--fg);outline-offset:1px}
#focus .fx-main{flex:1 1 0;min-height:0;display:flex;gap:clamp(12px,2vw,28px);margin-top:12px}
#focus .fx-read{flex:1 1 0;min-width:0;min-height:0;display:flex;flex-direction:column;gap:10px}
#focus .fx-wait{flex:none;display:flex;gap:10px;align-items:flex-start;padding:10px 14px;border-radius:var(--r3);border:1px solid var(--need);background:color-mix(in srgb,var(--need) 13%,var(--panel));font-size:calc(clamp(15px,1.5vw,20px)*var(--fz));font-weight:600}
#focus .fx-wait[hidden]{display:none}#focus .fx-wait svg{flex:none;margin-top:.15em;color:var(--need)}
#focus .fx-reply{flex:1 1 0;min-height:0;overflow-y:auto;overscroll-behavior:contain;scrollbar-width:thin;padding:clamp(14px,2vw,26px);border-radius:var(--r4);border:1px solid var(--line);background:linear-gradient(180deg,var(--sheen),transparent 40%) var(--panel);box-shadow:var(--shadow);
  font-size:calc(clamp(18px,1.25vw + 1.5vh,34px)*var(--fz));line-height:1.42;white-space:pre-wrap;overflow-wrap:anywhere;text-wrap:pretty}
#focus .fx-reply .fx-lab{display:block;font-size:.5em;font-weight:650;letter-spacing:.06em;text-transform:uppercase;color:var(--mut);margin-bottom:.5em;white-space:normal}
#focus .fx-reply .fx-dim{color:var(--mut)}
#focus .fx-reply code,#focus .fx-reply pre{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:.8em;background:var(--bg2);border-radius:6px;padding:.05em .3em}
#focus .fx-reply pre{display:block;padding:.6em .8em;margin:.4em 0;white-space:pre-wrap}
#focus .fx-reply .skel{margin:.35em 0;height:.9em}
#focus .fx-hint{flex:none;display:flex;align-items:center;gap:10px;padding:9px 8px 9px 14px;border-radius:var(--fxr);background:color-mix(in srgb,var(--accent) 12%,var(--panel));border:1px solid color-mix(in srgb,var(--accent) 35%,var(--line));color:var(--fg2);font-size:13.5px;line-height:1.35;animation:fxhint .35s var(--ease)}
#focus .fx-hint[hidden]{display:none}#focus .fx-hint span{flex:1;min-width:0}#focus .fx-hint button{flex:none;border:0;background:none;color:var(--accent);font:650 13.5px var(--ui);padding:8px 10px;cursor:pointer;border-radius:8px}
@keyframes fxhint{from{opacity:0;transform:translateY(6px)}}@keyframes fxnudge{30%{transform:translateX(-18px)}60%{transform:translateX(4px)}}
#focus .fx-reply.nudge{animation:fxnudge .9s var(--ease) .3s 1}@media (prefers-reduced-motion:reduce){#focus .fx-reply.nudge,#focus .fx-hint{animation:none}}
#focus .fx-meta{flex:none;font-size:clamp(12px,1.1vw,15px);color:var(--mut);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#focus .fx-side{flex:none;display:flex;flex-direction:column;justify-content:center;align-items:stretch;gap:12px;width:clamp(150px,16vw,200px)}
#focus .fx-big{width:100%;flex:none}#focus .fx-big svg{flex:none;width:22px;height:22px}#focus .fx-big span{white-space:nowrap}
#focus .fx-big[disabled]{opacity:.45;cursor:default}
#focus .fx-big.mic.rec{background:var(--need);border-color:transparent;color:#fff}
#focus .fx-big.mic.rec::before{content:"";position:absolute;inset:-5px;border-radius:calc(var(--fxr) + 4px);border:3px solid var(--need);opacity:calc(.25 + var(--lvl,0)*.75);transform:scale(calc(1 + var(--lvl,0)*.03));transition:transform .1s,opacity .1s;pointer-events:none}
#focus .fx-big.busy,#focus .fx-big.load{opacity:.75}
#focus .fx-big.spk.play{background:var(--work);border-color:transparent;color:#04130b}
#focus .fx-say{flex:none;display:flex;gap:8px;align-items:flex-end;margin-top:10px}
#focus .fx-say[hidden],#focus .fx-quick[hidden],#focus .fx-side[hidden],#focus .fx-nav[hidden]{display:none}
#focus .fx-end:hover{color:var(--need);border-color:var(--need)}
#focus .fx-say textarea{flex:1;min-width:0;resize:none;border:1px solid var(--line2);border-radius:var(--r3);background:var(--panel);color:var(--fg);font:500 calc(clamp(15px,1.3vw,20px)*var(--fz))/1.35 var(--ui);padding:11px 14px;max-height:30vh;outline:0}
#focus .fx-say textarea:focus{border-color:var(--accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent) 22%,transparent)}
#focus .fx-send{flex:none;padding:0 18px;align-self:flex-end;color:var(--accent);border-color:color-mix(in srgb,var(--accent) 55%,var(--line2))}
#focus .fx-send[disabled]{opacity:.4;cursor:default}
#focus .fx-quick{flex:none;display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}
#focus .fx-quick button{font-size:calc(15px*var(--fz))}
#focus .fx-ro{flex:none;margin-top:10px;font-size:12.5px;color:var(--mut)}
#focus .fx-opt{display:flex;align-items:center;gap:6px;font-size:12px;color:var(--mut);cursor:pointer;user-select:none}
#focus .fx-opt input{accent-color:var(--accent);width:16px;height:16px;margin:0}
#focus .fx-who .fx-st{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#focus .fx-say textarea::placeholder{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
@media (orientation:portrait),(max-width:699px){#focus .fx-main{flex-direction:column}#focus .fx-side{flex-direction:row;order:3;width:auto;gap:10px}#focus .fx-big{flex:1 1 0;min-width:0;padding:0 8px}
 /* 0.110.0: the icon sits above the label so "Speak", "Read aloud" and "Terminal" never run into the next button (any width, any text size) */
 #focus .fx-big{flex-direction:column;gap:2px;padding:2px 4px;font-size:11.5px;line-height:1;text-align:center}#focus .fx-big svg{width:20px;height:20px}#focus .fx-big span{max-width:100%;white-space:normal;overflow-wrap:anywhere}}
@media (max-width:259px){#focus .fx-big span{display:none}}
/* a narrow screen: name and the two top buttons on the first line; Previous, the position dots and Next on the second, so changing session is always one visible tap (a sideways swipe on the reply does the same) */
@media (max-width:699px){#focus .fx-top{display:grid;grid-template-columns:var(--fxh) minmax(0,1fr) var(--fxh);gap:8px 8px;align-items:center;padding-bottom:8px}
 #focus .fx-top .pb-i{grid-column:1;grid-row:1}#focus .fx-who{grid-column:2;grid-row:1}#focus .fx-nav[data-f=end]{grid-column:3;grid-row:1}
 #focus .fx-top:has(.fx-end[hidden]) .fx-who{grid-column:2/4}
 #focus .fx-nav[data-f=prev]{grid-column:1;grid-row:2}#focus .fx-dots{grid-column:2;grid-row:2;justify-content:center;flex-wrap:wrap}#focus .fx-nav[data-f=next]{grid-column:3;grid-row:2}
 #focus .fx-top .fx-opt{grid-column:1/-1;grid-row:3;padding-left:10px}
 #focus .fx-dots i{width:9px;height:9px}
 #focus .fx-send span{display:none}#focus .fx-send{padding:0;width:var(--fxh)}}
@media (max-height:480px){#focus .fx-meta{display:none}#focus .fx-nav{width:var(--fxh)}}
/* a phone on its side: the reply keeps the width, the buttons stand beside it as icons, everything on one top line */
@media (max-height:480px) and (orientation:landscape){#focus .fx-main{flex-direction:row;margin-top:8px}#focus .fx-side{flex-direction:column;order:0;gap:8px;width:var(--fxh)}#focus .fx-big{padding:0}#focus .fx-big span{display:none}
 #focus .fx-top{display:flex;flex-wrap:nowrap}#focus .fx-who{flex:1 1 0}#focus .fx-dots{flex:none;order:2}#focus .fx-opt{order:3}#focus .fx-nav[data-f=end]{order:4}#focus .fx-say{margin-top:8px}#focus .fx-say textarea{padding:8px 12px}#focus .fx-send{height:40px;min-height:40px}#focus .fx-reply{padding:12px 14px}}
/* ---------- view transitions: a short cross-fade when the whole view changes ---------- */
::view-transition-old(root),::view-transition-new(root){animation-duration:.2s;animation-timing-function:cubic-bezier(.2,.8,.2,1)}
@media (prefers-reduced-motion:reduce){::view-transition-group(*),::view-transition-old(*),::view-transition-new(*){animation:none!important}}
@media (prefers-contrast:more){.chip,.tile,.panel,.card,.dlg,#focus .fx-reply{box-shadow:none}.srow::before{opacity:1}#feed li.k-stop,#feed li.k-start,#feed li.k-end,#feed li.k-inject{opacity:1}}
/* ---------- 0.95.0 icon style (docs/board.md "Icon style"): bare glyphs inline, ONE round container for every tappable icon button ---------- */
:root{--ib:32px}
@media (pointer:coarse),(max-width:699px){:root{--ib:40px}}
html #menubtn,html .chip.wpop,html #ctl-adhoc,html #ctl-new{box-sizing:border-box;align-items:center;justify-content:center;width:var(--ib);height:var(--ib);min-width:0;min-height:0;padding:0;border-radius:50%}
html #ctl-adhoc .ctl-lbl,html #ctl-new .ctl-lbl{display:none}
/* 0.141.4 (the owner, 9 Dec: one size for Open a session, New project, Files and Secrets): the header's app buttons draw
   their icons at one size (New project's 22 px); 521-780 px buttons are all 40 px, like the phone's */
:root{--hic:22px}html header #ctl-adhoc svg,html header #ctl-new svg{width:var(--hic);height:var(--hic)}
@media (max-width:780px){:root{--ib:40px}html header .shbtn svg{width:var(--hic);height:var(--hic)}html header #palbtn{min-width:40px}}
html .chip.wpop{width:28px;height:28px}
@media (max-width:700px){html .ctl-card .ctl-btn{box-sizing:border-box;border-radius:50%;width:var(--ib);height:var(--ib);min-width:0;min-height:0;padding:0;display:inline-flex;align-items:center;justify-content:center}}
html .pchev{border-radius:50%}
html #focus .fx-nav{border-radius:50%}
@media (max-width:260px){#nav{gap:0;padding-left:2px;padding-right:2px}#nav button,#nav a{font-size:0;padding:2px 0}#nav [aria-pressed=true]{font-size:9.5px}#nav .nvi{width:32px}#nav .nvb{left:calc(50% + 2px)}}  /* 0.127.6: a ~200 px window (split screen, Android freeform) */
/* 0.126.0: phone Focus view, tidier: slimmer band (smaller arrows, tighter rows), a readable "read new replies" chip, a two-line metadata line, Speak as the one filled button */
@media (max-width:699px){
 html #focus .fx-top{row-gap:6px;padding-bottom:8px}
 html #focus .fx-nav[data-f=prev],html #focus .fx-nav[data-f=next]{width:56px;border-radius:24px}
 html #focus .fx-top .fx-opt{justify-self:start;width:fit-content;padding:5px 12px 5px 8px;border-radius:999px;background:rgba(0,0,0,.16);color:inherit;font-size:13px;font-weight:650;gap:8px}
 html #focus .fx-opt input{width:20px;height:20px}
 html #focus .fx-meta{white-space:normal;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;font-size:12.5px;line-height:1.35}
 html #focus .fx-reply{padding:16px 18px;flex:0 1 auto}
 html #focus .fx-meta{margin-top:auto}
 html #focus .fx-who b.fit{text-overflow:clip}
 html #focus .fx-who{gap:8px}html #focus .fx-who{width:100%;justify-self:stretch}html #focus .fx-who>span:first-child{width:36px;height:36px;flex:none;display:block;position:relative}html #focus .fx-who>span:first-child svg{width:36px;height:36px}html #focus .fx-who b{font-size:16px;line-height:1.2}html #focus .fx-who span.fx-st,html #focus .fx-who span.fx-st.working,html #focus .fx-who span.fx-st.needs-input{font-size:12.5px;color:inherit;font-weight:650;opacity:.85}
 html #focus .fx-big.mic:not(.rec){background:var(--accent);border-color:transparent;color:#1a1100}
 html #focus .fx-big.mic:not(.rec) svg{color:inherit}
}
html .pi .pa button{border-radius:50%;width:32px;height:32px}
/* ---------- 0.105.0 phone layout fixes (a scorer measured these at 360-411 px) ---------- */
/* a 390-411 px header keeps the questions chip on the first row (a 4 px gap; the 40 px touch targets stay). Narrower than ~380 px the owner's Open / New project / questions buttons still wrap to a second row: there is no room for seven 40 px targets in 249 px */
@media (max-width:420px){header{column-gap:4px!important}header .qbtn{padding-left:7px;padding-right:7px}}
/* 0.107.0: <= 400 px the owner's Open and New project buttons live in the menu (first rows of Overview), so the header is one row */
@media (max-width:520px){header #slot-header{display:none!important}}
/* ...and at <= 300 px (the real phone at 140% zoom lays out 278 wide) the questions chip folds into the menu (a row with the same sheet) and the needs-you bar */
@media (max-width:300px){header .qbtn{display:none!important}}
/* Sessions on a phone: the list group chip keeps room (the page scrolls when the list would be a row or two: see measureFit in board) */
@media (max-width:699px){
  #listhint{flex:1 1 auto}#listhint .chip{max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;display:inline-block;vertical-align:middle}
  #flive{flex:none}}
@media (max-width:520px){#selgo{font-size:0}#selgo .selic{margin-right:0;width:16px;height:16px}}
/* narrow: the folded header's "N needs you" chip keeps just its count (the words stay for screen readers), so the title, the time and the chip share one line */
@media (max-width:340px){.panel .ccb:not(.q){font-size:0;padding:0 7px}.panel .ccb:not(.q)::after{content:attr(data-n);font-size:11px}}
/* a project page on a narrow phone: a long panel title wraps instead of pushing the page sideways, and the helper table scrolls inside its panel */
@media (max-width:520px){#p-charts .ph h2{white-space:normal;min-width:0}#runs{overflow-x:auto}}
@media (max-width:520px){.crumb .chip.use{overflow:hidden}}
@media (max-width:520px){.crumb .chip.use{flex:1 1 100%}}
@media (max-width:340px){#tlh{white-space:normal;min-width:0}}
/* the header never wraps its avatar or Secrets onto a second row between 521 px and a docked terminal's narrow board: the clock goes first, then the button labels (container queries: the board beside a docked terminal is narrower than the screen) */
header{container:hdr/inline-size}
@media (min-width:521px){html header{flex-wrap:nowrap}html header .spacer{min-width:0}html header .brand{min-width:0}html header #slot-header{flex:none}}
@container hdr (min-width:521px) and (max-width:1020px){#clock{display:none}}
@media (min-width:521px){@container hdr (max-width:780px){.shbtn .shl{display:none}.shbtn{position:relative;min-width:36px;justify-content:center}.shbtn b{position:absolute;top:-5px;right:-5px;padding:0 5px;line-height:16px;font-size:10.5px}.shbtn svg,.shbtn i{flex:none}}}  /* icon-only: the count sits on the corner like on a phone, so it never pushes the icon off centre */
/* 0.141.2 (the owner, 8 Dec: "a cluster of different sizes buttons and labels all fighting for space"): between 521 and 780 px every header control is one 40 px height and shape family,
   round icon buttons and 40 px pills, and the wordmark (squeezed there to a stray sliver of its sun) steps aside: the page's own icon leads the row */
@media (min-width:521px){@container hdr (max-width:780px){header .brand{display:none}header>.pgt{border-left:0;padding-left:2px;margin-left:0}
 header>.chip,header .qbtn,header .ctl-row>button,header .ctl-row>a{box-sizing:border-box;min-height:40px}
 header .shbtn{width:40px;height:40px;min-width:40px;padding:0;border-radius:50%}header #link{min-width:40px;justify-content:center}
 #me{width:40px;height:40px}header .pgt .pgi{width:40px;height:40px;border-radius:50%}header{column-gap:6px}}
}
header.nome #me{display:none}  /* fitHeader(): last of all, the picture gives way (the menu has the account) */
/* 0.141.3 (the owner, 8 Dec: the Overview's title and logo sat "randomly at the top" while a session page has a breadcrumb): on a phone or a
   narrow window the Overview names itself in the same row a session page uses, under the header: full width, a line under it, the page
   name in the breadcrumb's type, the count after it, no coloured tile */
@media (max-width:780px){html:not(.crumbed) header>.pgt{display:none}#app>header{order:-4}.pgrow{order:-3}
 html:not(.crumbed) .pgrow{display:flex;align-items:center;flex:none;min-height:48px;box-sizing:border-box;margin:0 -12px;padding:0 14px 0 16px;border-bottom:1px solid var(--line)}
 .pgrow .pgt{flex:1 1 0;border:0;padding:0;margin:0;align-self:center;min-width:0;overflow:hidden}.pgrow .pgi{display:none}
 .pgrow .pgx{flex-direction:row;align-items:baseline;gap:8px;min-width:0;line-height:1.3}.pgrow .pgn1{flex:none}
 .pgrow .pgn1{font-size:17px;font-weight:650;letter-spacing:-.01em}
 .pgrow .pgn2{font-size:13px;color:var(--mut);max-width:none;min-width:0}.pgrow .pgn2::before{content:"\00b7";margin-right:8px}}
"""

import board_appbar
import board_icons
NEXT_CSS = NEXT_CSS.replace("/*__PBAR_CSS__*/", board_appbar.PBAR_CSS)

NEXT_JS = r"""<script>
(function(){
'use strict';
var A=window.boardApp;if(!A)return;   /* the page fell back to its plain view: nothing to add */
var root=document.documentElement,RM=A.RM,esc=A.esc,store=A.store;
/* 0.68.0: three map styles; V and the palette step through them in this order */
var SKYSAY={orbits:'the orbits',office:'an office',tower:'a tower'};function skyNext(){var m=A.sky();return m==='orbits'?'office':m==='office'?'tower':'orbits'}
function $(id){return document.getElementById(id)}
function el(tag,cls,html){var e=document.createElement(tag);if(cls)e.className=cls;if(html!=null)e.innerHTML=html;return e}
function S(){return A.state()}
function ctl(){return window.boardControl||null}
function typing(t){t=t||document.activeElement;return !!t&&(t.tagName==='INPUT'||t.tagName==='TEXTAREA'||t.tagName==='SELECT'||t.isContentEditable)}
function coarse(){return !!(window.matchMedia&&matchMedia('(pointer:coarse)').matches)}
function tmuxOf(s){return String(s&&s.tmux||'').split(':')[0]}
var MAC=/Mac|iPhone|iPad/.test(navigator.platform||'');
/* one small icon set for everything this layer adds: 24px grid, 1.8 round strokes, the page's own weight */
var NI=@IC_PALETTE@; /* the drawings are in board_icons.py */
var NEWTERM='@IC_NEWTERM@';
function ni(n,z){if(n==='newterm')return '<svg class="ni" width="'+(z||18)+'" height="'+(z||18)+'" viewBox="0 0 24 24" aria-hidden="true">'+NEWTERM+'</svg>';return '<svg class="ni" width="'+(z||18)+'" height="'+(z||18)+'" viewBox="0 0 24 24" aria-hidden="true"><path d="'+(NI[n]||'')+'"/></svg>'}

/* ---------- haptics: a short buzz under the thumb, on touch screens only ---------- */
function buzz(p){try{if(coarse()&&navigator.vibrate&&store('board-haptics')!=='off')navigator.vibrate(p||10)}catch(e){}}
window.boardBuzz=buzz;

/* ---------- window.boardModal (0.69.0): one manager for everything that opens over the page ----------
   the owner, 20 Nov: "some windows have a back arrow, some a close button, some an X, some allow clicking outside to close"
   and "elements behind (session names in the feed) are still clickable when something is layered over them".
   An overlay registers with open(el,{close,scrim,esc,tab,onBack,opener}); the manager then gives it, the same everywhere:
   one entry on the page's Back stack (the phone's Back closes the top overlay only), the page behind made inert (the
   inert attribute and aria-hidden, so Tab, Enter and screen readers cannot reach it) with the html scroll locked, Esc
   closes only the top overlay, a click on the scrim closes it (scrim:false for a confirm that names a destructive
   action; a function decides), Tab stays inside it (tab:'own' when it handles Tab itself, like the palette), and focus
   goes back to the opener. [data-bm-x] inside an overlay is its X. The overlay's own close function hides it and calls shut(el). */
var BM=(function(){
  var ST=[],held=[],SKIP={SCRIPT:1,STYLE:1,LINK:1,META:1,TEMPLATE:1,NOSCRIPT:1},down=null,obs=null;
  function idx(el){for(var i=0;i<ST.length;i++)if(ST[i].el===el)return i;return -1}
  function seen(e){return !e.hidden&&e.getClientRects().length>0&&getComputedStyle(e).visibility!=='hidden'}
  function foc(r){return Array.prototype.filter.call(r.querySelectorAll('a[href],button,input,select,textarea,summary,[tabindex],[contenteditable="true"]'),function(e){
    return !e.disabled&&e.tabIndex>=0&&!(e.type==='hidden')&&!e.closest('[inert]')&&seen(e)})}
  function keepIt(s){return SKIP[s.tagName]||s.id==='toasts'||s.hasAttribute('data-bm-keep')}
  function apply(){var top=ST.length?ST[ST.length-1].el:null,want=[],n=top;
    while(n&&n.parentNode&&n!==document.body){var p=n.parentNode,me=n;Array.prototype.forEach.call(p.children,function(s){if(s!==me&&!keepIt(s))want.push(s)});n=p}
    if(top&&n!==document.body)want=[];
    held=held.filter(function(h){if(want.indexOf(h.e)>=0)return true;h.e.removeAttribute('inert');if(h.ah===null)h.e.removeAttribute('aria-hidden');else h.e.setAttribute('aria-hidden',h.ah);return false});
    want.forEach(function(s){if(held.some(function(h){return h.e===s})||s.hasAttribute('inert'))return;
      held.push({e:s,ah:s.getAttribute('aria-hidden')});s.setAttribute('inert','');s.setAttribute('aria-hidden','true')});
    root.classList.toggle('bm-lock',ST.length>0);
    if(ST.length&&!obs&&window.MutationObserver){obs=new MutationObserver(function(){if(ST.length)apply()});obs.observe(document.body,{childList:true})}}
  function mkBack(e){e.back=function(){e.back=null;if(ST.indexOf(e)<0)return;
    if(e.onBack&&e.onBack()){mkBack(e);return}  /* mkBack pushes the new step itself: a second push left a stray history entry (0.108.1) */
    run(e)};try{window.boardBack.push(e.back)}catch(x){}}
  function run(e){try{e.close()}catch(x){}if(ST.indexOf(e)>=0)shut(e.el)}
  function open(el,o){o=o||{};var i=idx(el);if(i>=0)return;
    var ae=document.activeElement,e={el:el,close:o.close||function(){},scrim:o.scrim===undefined?true:o.scrim,esc:o.esc,tab:o.tab,onBack:o.onBack,
      opener:o.opener===undefined?(ae&&ae!==document.body?ae:null):o.opener,back:null};
    ST.push(e);mkBack(e);apply();
    if(!el.hasAttribute('tabindex'))el.setAttribute('tabindex','-1');
    setTimeout(function(){if(idx(el)<0||el.contains(document.activeElement))return;var F=foc(el);try{(F[0]||el).focus({preventScroll:true})}catch(x){}},0)}
  function shut(el){var i=idx(el);if(i<0)return;var e=ST.splice(i,1)[0];
    if(e.back){var f=e.back;e.back=null;try{window.boardBack.drop(f)}catch(x){}}
    apply();var ae=document.activeElement,r=e.opener;
    if(r&&e.opener!==false&&document.contains(r)&&(!ae||ae===document.body||e.el.contains(ae))&&!r.closest('[inert]')&&seen(r))try{r.focus({preventScroll:true})}catch(x){}}
  function trap(ev,e){var F=foc(e.el),a=document.activeElement;
    if(!F.length){ev.preventDefault();try{e.el.focus({preventScroll:true})}catch(x){}return}
    var i=F.indexOf(a);
    if(!e.el.contains(a)){ev.preventDefault();F[ev.shiftKey?F.length-1:0].focus();return}
    if(!ev.shiftKey&&(i<0||i===F.length-1)){ev.preventDefault();F[0].focus()}
    else if(ev.shiftKey&&i<=0){ev.preventDefault();F[F.length-1].focus()}}
  document.addEventListener('keydown',function(ev){if(!ST.length)return;var e=ST[ST.length-1];
    if(ev.key==='Escape'){if(ev.isComposing)return;ev.preventDefault();ev.stopImmediatePropagation();var h=false;try{h=e.esc&&e.esc(ev)===true}catch(x){}if(!h)run(e);return}
    if(ev.key==='Tab'&&e.tab!=='own')trap(ev,e)},true);
  document.addEventListener('focusin',function(ev){if(!ST.length)return;var e=ST[ST.length-1],t=ev.target;
    if(e.el.contains(t)||(t.closest&&t.closest('#toasts,[data-bm-keep]')))return;
    var F=foc(e.el);try{(F[0]||e.el).focus({preventScroll:true})}catch(x){}},true);
  /* a redraw that replaces the focused element drops focus on the page: bring it back inside the overlay */
  document.addEventListener('focusout',function(ev){if(!ST.length)return;var e=ST[ST.length-1];if(!e.el.contains(ev.target))return;
    setTimeout(function(){if(ST.indexOf(e)<0||ST[ST.length-1]!==e||e.el.contains(document.activeElement)||document.hasFocus&&!document.hasFocus())return;var F=foc(e.el);try{(F[0]||e.el).focus({preventScroll:true})}catch(x){}},0)},true);
  document.addEventListener('pointerdown',function(ev){down=ev.target},true);
  document.addEventListener('click',function(ev){if(!ST.length)return;var e=ST[ST.length-1],t=ev.target;
    var x=t.closest&&t.closest('[data-bm-x]');if(x&&e.el.contains(x)){ev.preventDefault();run(e);return}
    if(t===e.el&&down===e.el&&e.scrim!==false){if(typeof e.scrim==='function'&&!e.scrim())return;run(e)}},true);
  return {open:open,shut:shut,close:function(el){var i=idx(el);if(i>=0)run(ST[i])},has:function(el){return idx(el)>=0},count:function(){return ST.length},
    top:function(){return ST.length?ST[ST.length-1].el:null},refresh:apply,
    x:'<button class="pb-i" type="button" data-bm-x aria-label="Close"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button>'};
})();
window.boardModal=BM;

/* ---------- toasts: a stack (newest lowest), each with a kind, an optional action, and an id to update in place ---------- */
var toastBox=null,toasts=[];
function toast(text,o){o=o||{};
  if(!toastBox){toastBox=el('div');toastBox.id='toasts';toastBox.setAttribute('role','status');toastBox.setAttribute('aria-live','polite');document.body.appendChild(toastBox)}
  var t=null;if(o.id)toasts.forEach(function(x){if(x.id===o.id)t=x});
  if(!t){t={id:o.id||'',el:el('div','toast')};toasts.push(t);toastBox.appendChild(t.el);
    while(toasts.length>4)drop(toasts[0],true)}
  t.el.className='toast '+(o.kind||'info');t.el.innerHTML='<i class="td"></i><span></span>';t.el.lastChild.textContent=text;
  if(o.action){var b=el('button');b.type='button';b.textContent=o.action.label;b.onclick=function(){try{o.action.fn()}catch(e){}drop(t)};t.el.appendChild(b)}
  clearTimeout(t.timer);if(o.kind!=='busy'||o.ms)t.timer=setTimeout(function(){drop(t)},o.ms||(o.action?9000:o.kind==='err'?6000:3800));
  return {update:function(tx,oo){oo=oo||{};oo.id=t.id||(t.id='t'+Date.now()+Math.random());return toast(tx,oo)},close:function(){drop(t)}}}
function drop(t,now){var i=toasts.indexOf(t);if(i<0)return;toasts.splice(i,1);clearTimeout(t.timer);
  if(now||RM){t.el.remove();return}t.el.classList.add('out');setTimeout(function(){t.el.remove()},240)}
window.boardToast=toast;

/* ---------- view transitions: the browser cross-fades the page when a whole view changes ---------- */
var vtPass=false;
function vt(fn){if(!document.startViewTransition||RM||document.hidden){fn();return}
  var ran=false,run=function(){if(ran)return;ran=true;vtPass=true;try{fn()}finally{vtPass=false}};
  /* a transition that is skipped (another one started, the tab went away) still makes the change; its promises
     reject, which is not an error */
  try{var t=document.startViewTransition(run);[t.ready,t.finished,t.updateCallbackDone].forEach(function(p){if(p&&p.catch)p.catch(function(){})})}catch(e){run()}}
window.boardVT=vt;  /* the menu's theme buttons (board_menu.py) change the theme inside one too */
/* the page's own tab and theme buttons: catch the click first, replay it inside a transition */
document.addEventListener('click',function(ev){if(vtPass||!ev.isTrusted)return;var b=ev.target.closest&&ev.target.closest('.tabs button,.seg button[data-sky]');if(!b)return;
  if(!document.startViewTransition||RM)return;ev.stopImmediatePropagation();ev.preventDefault();vt(function(){b.click()})},true);

/* Closing one thing that opened over the page and opening another: the first close steps the browser's history
   back, and that step has not happened yet when this code carries on. A new history entry made in between sends
   the pending step one entry too far: off the board altogether. So the second thing waits for the step to land. */
function afterBack(fn){var done=false;function go(){if(done)return;done=true;window.removeEventListener('popstate',go);setTimeout(fn,0)}
  window.addEventListener('popstate',go);setTimeout(go,450)}
/* ---------- remembered on this device ---------- */
(function(){try{
  var U=new URLSearchParams(location.search);
  document.addEventListener('click',function(ev){var b=ev.target.closest&&ev.target.closest('.seg button[data-sky]');if(b)store('board-sky',b.dataset.sky)});
  var sv=store('board-sky');if(!U.get('sky')&&(sv==='office'||sv==='tower')&&A.sky()!==sv)A.setSky(sv);  /* 0.68.0: Tower is remembered like Office */
  var t=store('board-tab');if(!A.DV&&(t==='sky'||t==='tl'||t==='now')&&t!==A.tab())A.setTab(t);
}catch(e){}})();
function setTab(t){store('board-tab',t);buzz(8);vt(function(){A.setTab(t)})}

/* ---------- who needs you ---------- */
function needy(){return S().sessions.filter(function(s){return s.state==='needs-input'})}
function asked(s){return /^asked: /.test(s.wait_what||'')}
function waitText(s){return String(s.wait_what||'input needed').replace(/^asked: /,'')}
function openTerm(s){var c=ctl(),t=tmuxOf(s);if(c&&t){c.term(t);return true}A.go({p:[s.project]});return false}
var needBar=el('div');needBar.id='needbar';needBar.hidden=true;needBar.setAttribute('role','alert');
(function(){var app=$('app'),h=app&&app.querySelector('header');if(h)h.insertAdjacentElement('afterend',needBar)})();
var needAt=0,needSig='',needKeys=null;
function renderNeed(){var L=needy(),n=L.length;
  /* the tab's title carries the count, so it shows in the tab strip and the task switcher */
  var base=document.title.replace(/^\(\d+\) /,'');var want=(n?'('+n+') ':'')+base;if(document.title!==want)document.title=want;
  var keys={},fresh=false;L.forEach(function(s){keys[s.id+'@'+s.since]=1;if(needKeys&&!needKeys[s.id+'@'+s.since])fresh=true});needKeys=keys;
  if(fresh&&!S().demo){buzz([24,70,24]);needAt=0}
  each('#nav .nvb',function(b){b.hidden=!n;b.textContent=n});
  if(!n){if(!needBar.hidden){needBar.hidden=true;needSig='';A.relayout()}return}
  if(needAt>=n)needAt=0;var s=L[needAt],c=ctl(),q=asked(s),t=tmuxOf(s);
  var sig=[s.id,s.since,s.wait_what,n,needAt,!!c].join('|');if(sig===needSig)return;needSig=sig;
  var h='<span class="nb-i">'+ni('hand',20)+'</span><span class="nb-t"><b>'+esc(A.nm(s))+'</b><span class="nb-w"> '+(q?'asks':'needs you')+'</span><span class="nb-r">'+esc(waitText(s))+'</span><span class="nb-d"><span class="num" data-since="'+s.since+'">'+A.dur(A.now()-s.since)+'</span></span></span>';
  if(n>1)h+='<button class="nb-m" type="button" data-nb="more" title="Show the next session that needs you">'+(needAt+1)+' of '+n+' ›</button>';
  if(c&&t&&q)h+='<button class="nb-b pri" type="button" data-nb="answer">'+ni('msg',15)+'Answer</button><button class="nb-b" type="button" data-nb="term">'+ni('term',15)+'Terminal</button>';
  else if(c&&t)h+='<button class="nb-b pri" type="button" data-nb="term" aria-label="Open terminal">'+ni('term',15)+'<span>Open<span class="nb-x"> terminal</span></span></button>';
  else h+='<a class="nb-b pri" href="'+esc(A.link({p:[s.project]}))+'">Open</a>';
  var was=needBar.hidden;needBar.innerHTML=h;needBar.hidden=false;needBar.dataset.id=s.id;if(was)A.relayout()}
needBar.addEventListener('click',function(ev){var b=ev.target.closest('[data-nb]');if(!b)return;var s=needy()[needAt];if(!s)return;buzz(10);
  if(b.dataset.nb==='more'){needAt++;needSig='';renderNeed()}
  else if(b.dataset.nb==='term')openTerm(s);
  else if(b.dataset.nb==='answer')Focus.open(s.id,true)});
/* the red tile does the same: it takes you to whoever is waiting */
(function(){var k=$('k-needs');if(!k)return;k.addEventListener('click',function(){var s=needy()[0];if(!s)return;if(ctl()&&tmuxOf(s)){if(asked(s))Focus.open(s.id,true);else openTerm(s)}else A.go({p:[s.project]})})})();
function each(sel,fn){Array.prototype.forEach.call(document.querySelectorAll(sel),fn)}

/* ---------- the phone's bottom bar: the three panels, search and focus, under the thumb ---------- */
var nav=el('nav');nav.id='nav';nav.setAttribute('aria-label','Main');
nav.innerHTML=(A.DV?'<a href="'+esc(A.link(null))+'" data-navhome="1"><span class="nvi">'+ni('home',20)+'</span>Overview</a>':
  '<button type="button" data-navtab="now"><span class="nvi">'+ni('list',20)+'</span>Sessions<b class="nvb" hidden></b></button><button type="button" data-navtab="sky"><span class="nvi">'+ni('orbit',20)+'</span>Map</button><button type="button" data-navtab="tl"><span class="nvi">'+ni('time',20)+'</span>Timeline</button>')+
  '<button type="button" data-nav="pal"><span class="nvi">'+ni('search',20)+'</span>Search</button><button type="button" data-nav="focus"><span class="nvi">'+ni('focus',20)+'</span>Focus</button>';
$('app').appendChild(nav);
each('#nav [data-navtab]',function(b){b.setAttribute('aria-pressed',String(b.dataset.navtab===A.tab()))});
nav.addEventListener('click',function(ev){var b=ev.target.closest('button');if(!b)return;
  if(b.dataset.navtab)setTab(b.dataset.navtab);else if(b.dataset.nav==='pal'){buzz(8);Pal.open()}else if(b.dataset.nav==='focus'){buzz(8);Focus.open()}});
function navState(){root.classList.toggle('hasnav',getComputedStyle(nav).display!=='none')}
navState();window.addEventListener('resize',function(){setTimeout(navState,150)});
/* a swipe across the list, the map or the timeline moves to the neighbouring panel (phone overview only) */
(function(){if(A.DV)return;var x0=0,y0=0,t0=0,ok=false,ORDER=['now','sky','tl'];
  $('main').addEventListener('touchstart',function(e){ok=e.touches.length===1&&root.classList.contains('hasnav')&&!e.target.closest('#tlb,.ctl-term,canvas');if(ok){x0=e.touches[0].clientX;y0=e.touches[0].clientY;t0=Date.now()}},{passive:true});
  $('main').addEventListener('touchend',function(e){if(!ok)return;ok=false;var t=e.changedTouches[0],dx=t.clientX-x0,dy=t.clientY-y0;
    if(Math.abs(dx)<70||Math.abs(dx)<Math.abs(dy)*2.2||Date.now()-t0>600)return;var i=ORDER.indexOf(A.tab())+(dx<0?1:-1);if(i>=0&&i<ORDER.length)setTab(ORDER[i])},{passive:true})})();

/* ---------- header button (desktop; the phone has it in its bottom bar). 0.47.0: Focus moved to the menu's Tools ---------- */
(function(){var sh=$('sharesbtn');if(!sh)return;
  var p=el('button','chip hbtn',ni('search',14)+'<span class="hl">Search</span><span class="kbd">'+(MAC?'⌘':'Ctrl ')+'K</span>');p.id='palbtn';p.type='button';p.title='Search sessions and commands';
  sh.parentNode.insertBefore(p,sh);
  p.addEventListener('click',function(){Pal.open()})})();

/* ---------- sending a prompt: shown as sent at once, put back if it was not ---------- */
function send(s,text,o){o=o||{};var c=ctl(),t=tmuxOf(s);text=String(text||'').trim();
  if(!c||!t){toast('Sending needs the owner’s controls',{kind:'err'});return Promise.resolve(false)}
  if(!text)return Promise.resolve(false);
  return c.prompt(t,text,o)}

/* ---------- command palette ---------- */
var Pal=(function(){
  var box=el('div','ovl');box.id='pal';box.hidden=true;
  box.innerHTML='<div class="dlg" role="dialog" aria-label="Search sessions and commands"><div class="pin">'+ni('search',18)+'<span class="to" hidden></span><input type="text" autocomplete="off" autocapitalize="off" spellcheck="false" aria-label="Search" enterkeyhint="go"></div><div class="pl" role="listbox"></div>'+
    '<div class="pf"><span><span class="kbd">↑</span> <span class="kbd">↓</span> move</span><span><span class="kbd">↵</span> open</span><span class="own"><span class="kbd">Alt</span>+<span class="kbd">T</span> terminal · <span class="kbd">Alt</span>+<span class="kbd">M</span> message · <span class="kbd">Alt</span>+<span class="kbd">F</span> focus · <span class="kbd">Alt</span>+<span class="kbd">X</span> end</span><span><span class="kbd">Esc</span> close</span></div></div>';
  document.body.appendChild(box);
  var inp=box.querySelector('input'),list=box.querySelector('.pl'),to=box.querySelector('.to'),items=[],shown=[],cur=0,target=null;
  function stateLine(s){var st=(A.STATE[s.state]||A.STATE.idle).t,d=A.dur(A.now()-s.since);
    return s.state==='needs-input'?'waiting on you '+d+' · '+waitText(s):st+' '+d+(s.state==='working'&&A.doingText(s)?' · '+A.doingText(s):s.task?' · '+s.task:'')}
  function build(){var c=ctl(),st=S(),o=[];
    st.sessions.forEach(function(s){o.push({k:'s',s:s,t:A.nm(s),h:stateLine(s),cls:s.state==='needs-input'?'need':s.state==='working'?'work':'',w:s.project+' '+A.nm(s)+' '+(s.name||'')+' '+s.state,
      run:function(){A.go({p:[s.project]})}})});
    Object.keys(st.groups||{}).forEach(function(g){o.push({k:'c',ic:'list',t:'Open the '+A.title(g)+' group',h:st.groups[g]+' sessions on one page',run:function(){A.go({g:g})}})});
    function cmd(ic,t,h,run,keys,w){o.push({k:'c',ic:ic,t:t,h:h,run:run,keys:keys,w:w||''})}
    if(A.DV)cmd('home','Overview','every session on one screen',function(){A.go(null)},'O');
    cmd('focus','Focus mode','one session, big type, big buttons: hands-free',function(){Focus.open()},'F','hands free car voice big');
    if(c)cmd('mic','Dictate to a session','focus mode with the microphone already listening',function(){Focus.open(null,false,true)},'','voice speak talk mic');
    if(c&&$('ctl-new'))cmd('newterm','New project','from the template: its session starts and its terminal opens',function(){$('ctl-new').click()});
    if(c&&$('ctl-adhoc'))cmd('openf','Open a project’s session…','starts it if it is not running',function(){$('ctl-adhoc').click()});
    if(c&&c.endIdle)cmd('power','End idle sessions…','pick which to close; busy ones and ones waiting on you are left alone',function(){c.endIdle()},'','end close quit exit stop');
    cmd('share','Files','what sessions handed you, and what you sent @@HOST@@',function(){A.shares()},'S','shared with you inbox upload');
    if(window.boardNeeds&&window.boardNeeds.count())cmd('hand','Questions waiting','answer what sessions asked you',function(){window.boardNeeds.open()},'','question answer needs');
    cmd('key','Key','what every figure, colour and symbol means',function(){A.legend()});
    cmd('theme','Theme: '+({auto:'dark',dark:'light',light:'automatic'})[A.themeName()],'now '+A.themeName(),function(){vt(function(){A.theme()})},'D','dark light appearance');
    if(!A.SOLO)cmd('orbit','Draw sessions as '+SKYSAY[skyNext()],'the map panel',function(){vt(function(){A.setSky(skyNext())})},'V');
    [1,6,24].forEach(function(z){if(z!==A.zoom())cmd('time','Timeline: last '+(z===1?'hour':z+' hours'),'',function(){A.setZoom(z)},'','zoom range')});
    if(!A.DV&&root.classList.contains('hasnav'))[['now','Now: sessions and feed'],['sky','Sessions map'],['tl','Timeline']].forEach(function(x){if(x[0]!==A.tab())cmd('list',x[1],'',function(){setTab(x[0])})});
    if(coarse())cmd('size','Haptics: turn '+(store('board-haptics')==='off'?'on':'off'),'a short buzz on taps and when a session needs you',function(){var on=store('board-haptics')==='off';store('board-haptics',on?'on':'off');if(on)buzz(20);toast('Haptics '+(on?'on':'off'))});
    cmd('keys','Keyboard shortcuts','',function(){Keys.open()},'?');
    (window.boardCommands||[]).forEach(function(f){try{var x=f();if(x){if(x.d)NI[x.ic]=x.d;cmd(x.ic,x.t,x.h,x.run,x.keys||'',x.w)}}catch(e){}});  /* CCCC hook: commands added by later layers (board_companion.py) */
    if(window.boardMenu&&window.boardMenu.devOn&&window.boardMenu.devOn())cmd('reload','Reload Claude Control','',function(){location.reload()});  /* 0.108.0: Developer only */
    return o}
  /* a typed word matches as a run of letters in order; starts of words count for more */
  function score(q,text){if(!q)return 1;text=text.toLowerCase();var i=0,sc=0,last=-2;for(var j=0;j<text.length&&i<q.length;j++){if(text.charAt(j)===q.charAt(i)){sc+=(j===last+1?3:1)+(j===0||/[\s\-_.·]/.test(text.charAt(j-1))?4:0);last=j;i++}}return i===q.length?sc-text.length*0.01:0}
  function draw(){var q=inp.value.trim().toLowerCase();
    if(target){list.innerHTML='<div class="pe">'+(inp.value.trim()?'<b>Enter</b> sends this to '+esc(target.project)+', typed into its session as if at the keyboard.':'Type a message for <b>'+esc(target.project)+'</b>. Its permission prompts still come to you.')+'</div>';shown=[];return}
    shown=items.map(function(it){return {it:it,sc:score(q,it.t+' '+(it.w||''))}}).filter(function(x){return x.sc>0});
    if(q)shown.sort(function(a,b){return b.sc-a.sc});shown=shown.map(function(x){return x.it});
    if(cur>=shown.length)cur=Math.max(0,shown.length-1);
    var h='',sec='',c=ctl();shown.forEach(function(it,i){if(!q&&it.k!==sec){sec=it.k;h+='<div class="ph2">'+(sec==='s'?'Sessions':'Commands')+'</div>'}
      h+='<div class="pi'+(i===cur?' on':'')+'" role="option" data-i="'+i+'" aria-selected="'+(i===cur)+'"><span class="pic">'+(it.k==='s'?A.botSvg({state:A.botState(it.s),model:it.s.model,size:26,cv:A.pcv(it.s)}):ni(it.ic,18))+'</span><span class="pt"><b>'+esc(it.t)+'</b>'+(it.h?'<span class="'+(it.cls||'')+'">'+esc(it.h)+'</span>':'')+'</span>'+
        (it.k==='s'?'<span class="pa">'+(c&&tmuxOf(it.s)?'<button type="button" data-a="term" title="Open its terminal (Alt+T)" aria-label="Terminal">'+ni('term',16)+'</button><button type="button" data-a="msg" title="Send it a message (Alt+M)" aria-label="Message">'+ni('msg',16)+'</button>'+(c.end?'<button type="button" data-a="end" title="End this session (Alt+X)" aria-label="End session">'+ni('power',16)+'</button>':''):'')+'<button type="button" data-a="focus" title="Focus mode on this session (Alt+F)" aria-label="Focus">'+ni('focus',16)+'</button></span>':it.keys?'<span class="kbd">'+it.keys+'</span>':'')+'</div>'});
    list.innerHTML=h||'<div class="pe">Nothing matches “'+esc(inp.value)+'”.</div>';
    var on=list.querySelector('.pi.on');if(on&&on.scrollIntoView)on.scrollIntoView({block:'nearest'})}
  function setTarget(s){target=s;to.hidden=!s;if(s){to.innerHTML='To '+esc(A.nm(s))+' <button type="button" aria-label="Back to search">×</button>';inp.value='';inp.placeholder='Message…'}else inp.placeholder=ph();draw();inp.focus()}
  function ph(){return ctl()?'Search sessions and commands…':'Search sessions and commands…'}
  function act(it,a){if(!it)return;
    if(it.k==='s'&&a==='msg'){setTarget(it.s);return}
    close();afterBack(function(){try{if(it.k==='s'&&a==='end'){if(ctl()&&ctl().end)ctl().end(tmuxOf(it.s))}else if(it.k==='s'&&a==='term')openTerm(it.s);else if(it.k==='s'&&a==='focus')Focus.open(it.s.id);else it.run()}catch(e){}})}
  function open(q){if(!box.hidden){inp.focus();return}if(Keys.isOpen()){Keys.close();afterBack(function(){open(q)});return}var opener=document.activeElement;items=build();cur=0;target=null;to.hidden=true;inp.value=q||'';inp.placeholder=ph();box.querySelector('.own').hidden=!ctl();
    box.hidden=false;draw();inp.focus();BM.open(box,{close:close,opener:opener,tab:'own',esc:function(){if(target){setTarget(null);return true}}})}
  function hide(){box.hidden=true;target=null}
  function close(){if(box.hidden)return;hide();BM.shut(box)}
  inp.addEventListener('input',function(){cur=0;draw()});
  inp.addEventListener('keydown',function(ev){var k=ev.key;
    if(target){if(k==='Enter'&&!ev.isComposing){ev.preventDefault();var s=target,tx=inp.value;if(!tx.trim())return;close();send(s,tx,{restore:function(){Pal.message(s,tx)}})}
      else if(k==='Backspace'&&!inp.value){setTarget(null)}return}
    if(k==='ArrowDown'||(k==='Tab'&&!ev.shiftKey)){ev.preventDefault();cur=Math.min(shown.length-1,cur+1);draw()}
    else if(k==='ArrowUp'||(k==='Tab'&&ev.shiftKey)){ev.preventDefault();cur=Math.max(0,cur-1);draw()}
    else if(k==='Enter'&&!ev.isComposing){ev.preventDefault();act(shown[cur])}
    else if(ev.altKey&&shown[cur]&&shown[cur].k==='s'){var a={t:'term',m:'msg',f:'focus',x:'end'}[k.toLowerCase()];if(a){ev.preventDefault();if(a==='focus'||(ctl()&&tmuxOf(shown[cur].s)))act(shown[cur],a)}}});
  list.addEventListener('click',function(ev){var r=ev.target.closest('.pi');if(!r)return;var b=ev.target.closest('button[data-a]');act(shown[+r.dataset.i],b?b.dataset.a:null)});
  list.addEventListener('mousemove',function(ev){var r=ev.target.closest('.pi');if(!r||+r.dataset.i===cur)return;var o=list.querySelector('.pi.on');if(o)o.classList.remove('on');cur=+r.dataset.i;r.classList.add('on')});
  to.addEventListener('click',function(ev){if(ev.target.closest('button'))setTarget(null)});
  return {open:open,close:close,isOpen:function(){return !box.hidden},message:function(s,tx){open();if(box.hidden)return;setTarget(s);if(tx){inp.value=tx;draw()}}}})();

/* ---------- keyboard shortcuts, and the sheet that lists them ---------- */
var Keys=(function(){var box=el('div','ovl');box.id='keys';box.hidden=true;document.body.appendChild(box);
  function k(a){return a.map(function(x){return '<span class="kbd">'+x+'</span>'}).join('')}
  function row(t,a){return '<div class="kr"><span>'+t+'</span><span>'+k(a)+'</span></div>'}
  function open(){if(Pal.isOpen()){Pal.close();afterBack(open);return}var own=!!ctl();
    box.innerHTML='<div class="dlg" role="dialog" aria-label="Keyboard shortcuts"><div class="pbar">'+BM.x+'<div class="pb-t"><h3>Keyboard shortcuts</h3></div></div><div class="kb">'+
      '<h4>Find and go</h4><div class="kg">'+row('Search sessions and commands',[MAC?'⌘':'Ctrl','K'])+row('The same, one key',['/'])+row('Overview',['O'])+row('Next session that needs you',['N'])+row('Files',['S'])+(window.boardAsk?row('Ask Claude Control',['A']):'')+row('This sheet',['?'])+'</div>'+
      '<h4>Sessions</h4><div class="kg">'+row('Move through the sessions',['J','K'])+row('Open the selected session',['↵'])+row('Select it, to open several as one view',['Space'])+(own?row('Its terminal',['T'])+row('Send it a message',['M'])+row('End it (asks first)',['X']):'')+row('Focus mode (hands-free)',['F'])+'</div>'+
      '<h4>View</h4><div class="kg">'+row('Dark, light, automatic',['D'])+row('Orbits, Office, Tower',['V'])+row('Timeline: shorter, longer',['[',']'])+row('Close whatever is open',['Esc'])+'</div>'+(own?'<p style="margin:8px 0 0;font-size:12px;color:var(--mut)">Single-letter keys are off while a terminal is open. '+(MAC?'\u2318':'Ctrl')+'+K and the buttons still work.</p>':'')+
      '<h4>In focus mode</h4><div class="kg">'+row('Previous, next session',['←','→'])+(own?row('Microphone: start, stop',['Space'])+row('Read the reply aloud, stop',['R']):'')+row('Bigger, smaller type',['+','−'])+'</div></div></div>';
    box.hidden=false;BM.open(box,{close:close})}
  function close(){if(box.hidden)return;box.hidden=true;BM.shut(box)}
  return {open:open,close:close,isOpen:function(){return !box.hidden}}})();
var kbId=null;
function rows(){return Array.prototype.slice.call(document.querySelectorAll('#listb .srow,#listb .card,#cards .card'))}
function kbMove(d){var r=rows();if(!r.length)return;var i=-1;r.forEach(function(e,j){if(e.dataset.id===kbId)i=j});i=Math.max(0,Math.min(r.length-1,i<0?(d>0?0:r.length-1):i+d));
  r.forEach(function(e){e.classList.remove('kb')});r[i].classList.add('kb');kbId=r[i].dataset.id;if(r[i].scrollIntoView)r[i].scrollIntoView({block:'nearest'})}
function kbSession(){var st=S(),hit=null;st.sessions.forEach(function(s){if(s.id===kbId)hit=s});return hit||(A.SOLO?st.sessions[0]:null)}
document.addEventListener('keydown',function(ev){var k=ev.key;
  if((ev.ctrlKey||ev.metaKey)&&!ev.altKey&&!ev.shiftKey&&k.toLowerCase()==='k'){ev.preventDefault();if(Pal.isOpen())Pal.close();else Pal.open();return}
  if(k==='Escape'){if(Focus.isOpen()&&!document.querySelector('#shview,#legend:not([hidden]),.ctl-modal')){Focus.close();return}
    if(kbId){kbId=null;each('.kb',function(e){e.classList.remove('kb')})}return}
  if(ev.ctrlKey||ev.metaKey||ev.altKey||typing(ev.target)||Pal.isOpen())return;
  /* single letters are off while a terminal is open on the page: a key meant for it must never flip the theme */
  if(document.querySelector('.ctl-modal,.ctl-term'))return;
  if(Focus.isOpen()){if(Focus.key(ev))ev.preventDefault();return}
  if(k==='?'){ev.preventDefault();if(Keys.isOpen())Keys.close();else Keys.open();return}
  if(Keys.isOpen())return;
  var s;
  switch(k.length===1?k.toLowerCase():k){
    case '/':ev.preventDefault();Pal.open();break;
    case 'a':if(window.boardAsk&&!A.DV&&!A.SOLO){ev.preventDefault();window.boardAsk.focus()}break;
    case 'o':if(A.DV)A.go(null);break;
    case 'f':ev.preventDefault();s=kbSession();Focus.open(s&&s.id);break;
    case 's':A.shares();break;
    case 'd':vt(function(){A.theme()});break;
    case 'v':if(!A.SOLO)vt(function(){A.setSky(skyNext())});break;
    case '[':case ']':var Z=[1,6,24],i=Z.indexOf(A.zoom())+(k==='['?-1:1);if(i>=0&&i<3)A.setZoom(Z[i]);break;
    case 'j':case 'ArrowDown':ev.preventDefault();kbMove(1);break;
    case 'k':case 'ArrowUp':ev.preventDefault();kbMove(-1);break;
    case 'Enter':s=kbSession();if(s&&kbId&&!A.SOLO){ev.preventDefault();A.go({p:[s.project]})}break;
    case 't':s=kbSession();if(s&&ctl()&&tmuxOf(s))openTerm(s);break;
    case 'm':s=kbSession();if(s&&ctl()&&tmuxOf(s)){ev.preventDefault();Pal.message(s)}break;
    case ' ':s=kbSession();if(s&&kbId&&!A.DV&&!A.SOLO&&A.selStart){ev.preventDefault();if(A.selMode())A.selToggle(s.project);else A.selStart(s.project)}break;
    case 'x':s=kbSession();if(s&&ctl()&&ctl().end&&tmuxOf(s)){ev.preventDefault();ctl().end(tmuxOf(s))}break;
    case 'n':s=needy()[0];if(s){if(A.DV&&!S().sessions.some(function(x){return x.id===s.id}))A.go({p:[s.project]});else{kbId=null;var r=rows();r.forEach(function(e){e.classList.toggle('kb',e.dataset.id===s.id)});kbId=s.id;var e=document.querySelector('.kb');if(e&&e.scrollIntoView)e.scrollIntoView({block:'nearest'})}}else toast('Nobody is waiting on you');break;
  }});

/* ---------- focus mode: one session at a time, to read, hear and answer ---------- */
var Focus=(function(){
  var box=el('div');box.id='focus';box.hidden=true;box.setAttribute('role','dialog');box.setAttribute('aria-label','Focus mode');
  box.innerHTML='<div class="fx-top pbar"><button class="pb-i" type="button" data-f="close" aria-label="Close focus mode" title="Close (Esc)">'+ni('x',22)+'</button><div class="fx-who"></div><span class="fx-dots" aria-hidden="true"></span>'+
    '<label class="fx-opt own" title="Read each new reply aloud as soon as this session finishes it"><input type="checkbox" data-f="auto">read new replies</label>'+
    '<button class="fx-nav" type="button" data-f="prev" aria-label="Previous session" title="Previous session (←)">'+ni('prev',22)+'</button><button class="fx-nav" type="button" data-f="next" aria-label="Next session" title="Next session (→)">'+ni('next',22)+'</button><button class="fx-nav fx-end" type="button" data-f="end" hidden aria-label="End this session" title="End this session (asks first)">'+ni('power',20)+'</button></div><div class="fx-body">'+
    '<button type="button" class="fx-note" data-f="note" hidden></button><div class="fx-main"><div class="fx-read"><div class="fx-wait" hidden></div><div class="fx-reply" tabindex="0"></div><div class="fx-meta"></div><div class="fx-hint" role="status" hidden><span></span><button type="button" data-f="hint">Got it</button></div></div>'+
    '<div class="fx-side own"><button class="fx-big mic" type="button" data-f="mic" aria-label="Speak">'+ni('mic',34)+'<span>Speak</span></button><button class="fx-big spk" type="button" data-f="spk" aria-label="Read aloud">'+ni('spk',30)+'<span>Read aloud</span></button><button class="fx-big sm" type="button" data-f="term" aria-label="Terminal">'+ni('term',22)+'<span>Terminal</span></button></div></div>'+
    '<div class="fx-quick own" hidden></div><form class="fx-say own"><textarea rows="1" maxlength="4000" placeholder="Say it or type it…" aria-label="Your message" enterkeyhint="send"></textarea><button class="fx-send" type="submit" disabled aria-label="Send">'+ni('send',18)+'<span>Send</span></button></form><div class="fx-ro" hidden></div></div>';
  document.body.appendChild(box);
  var who=box.querySelector('.fx-who'),reply=box.querySelector('.fx-reply'),meta=box.querySelector('.fx-meta'),wait=box.querySelector('.fx-wait'),quick=box.querySelector('.fx-quick'),form=box.querySelector('.fx-say'),ta=form.querySelector('textarea'),
    hintB=box.querySelector('.fx-hint'),sendB=form.querySelector('.fx-send'),micB=box.querySelector('.mic'),spkB=box.querySelector('.spk'),dots=box.querySelector('.fx-dots'),noteL=box.querySelector('.fx-note'),autoC=box.querySelector('[data-f=auto]'),ro=box.querySelector('.fx-ro');
  var id=null,back=null,full={},fullSig='',lock=null,spoken={},pollT=null,mic='',on=false;
  function cur(){var st=S(),hit=null;st.sessions.forEach(function(s){if(s.id===id)hit=s});return hit}
  function pick(){var st=S(),want=store('board-focus-s'),hit=null;st.sessions.forEach(function(s){if(!hit&&s.project===want)hit=s});return needy()[0]||hit||st.sessions[0]||null}
  function fz(d){var z=Math.max(.7,Math.min(1.8,(+store('board-focus-size')||1)+(d||0)));store('board-focus-size',String(Math.round(z*10)/10));box.style.setProperty('--fz',z)}
  /* the reply, lightly dressed: code fences as blocks, the rest as written (never as HTML) */
  function dress(text){var o='',parts=String(text).split(/```[a-zA-Z0-9_-]*\n?/);parts.forEach(function(p,i){if(i%2)o+='<pre>'+esc(p.replace(/\n$/,''))+'</pre>';else o+=esc(p).replace(/`([^`\n]+)`/g,'<code>$1</code>').replace(/\*\*([^*\n]+)\*\*/g,'<b>$1</b>').replace(/^#{1,4} +(.+)$/gm,'<b>$1</b>')});return o}
  function fetchFull(s){var c=ctl(),t=tmuxOf(s);if(!c||!t||S().demo)return;var sig=s.id+'|'+(s.say&&s.say.ts)+'|'+s.state;if(sig===fullSig)return;fullSig=sig;
    c.reply(t).then(function(j){if(j&&j.ok&&j.text&&id===s.id){full[s.id]={text:j.text,at:j.at,done:j.done};draw()}}).catch(function(){})}
  function draw(){if(!on)return;var st=S(),s=cur();
    if(!s){s=pick();id=s?s.id:null}
    if(!s){who.innerHTML='<div class="fx-n"><b>No live session</b></div>';reply.innerHTML='<span class="fx-dim">Nothing is running right now. Sessions appear here as they start.</span>';meta.textContent='';wait.hidden=true;quick.hidden=true;return}
    var c=ctl(),t=tmuxOf(s),own=!!(c&&t),state=(A.STATE[s.state]||A.STATE.idle).t;
    var wh='<span>'+A.botSvg({state:A.botState(s),model:s.model,size:46,cv:A.pcv(s)})+'</span><div class="fx-n"><b>'+esc(A.nm(s))+'</b><span class="fx-st '+esc(s.state)+'">'+state+' <span class="num" data-since="'+s.since+'">'+A.dur(A.now()-s.since)+'</span>'+(A.fam(s.model)?' · '+A.fam(s.model):'')+'</span></div>';
    if(who.__h!==wh){who.__h=wh;who.innerHTML=wh;if(window.boardFit)window.boardFit.run()}
    /* the owner's note on this session (board_notes.py): its own line, the full width, so a phone shows all of it */
    var nt=own&&window.boardNotes?window.boardNotes.text(t):'',nh=own&&window.boardNotes?'✎ '+esc(nt||'Add a note'):'';
    if(noteL.__h!==nh){noteL.__h=nh;noteL.innerHTML=nh;noteL.hidden=!nh;noteL.classList.toggle('none',!nt);noteL.title=nt?'Your note: '+nt+' (tap to change)':'Add a note: what this session is for, or what to do next'}
    var dh='';st.sessions.forEach(function(x){dh+='<i class="'+esc(x.state)+(x.id===s.id?' cur':'')+'"></i>'});if(dots.__h!==dh){dots.__h=dh;dots.innerHTML=dh}
    wait.hidden=s.state!=='needs-input';if(!wait.hidden){var wt=ni('hand',22)+'<span>'+(asked(s)?'It asks: ':'Waiting on you: ')+esc(waitText(s))+'</span>';if(wait.__h!==wt){wait.__h=wt;wait.innerHTML=wt}}
    fetchFull(s);var f=full[s.id],rh;
    if(f&&f.text)rh='<span class="fx-lab">'+(f.done?'Latest reply':'Saying now')+'</span>'+dress(f.text.length>6000?f.text.slice(-6000):f.text);
    else if(s.say&&s.say.text)rh='<span class="fx-lab">Latest reply'+(own&&!st.demo?'':' (shortened)')+'</span>'+esc(s.say.text)+(own&&!st.demo?'<span class="skel" style="width:82%"></span><span class="skel" style="width:64%"></span>':'');
    else rh='<span class="fx-lab">Its request</span><span class="fx-dim">'+esc(s.task||'No reply yet in this session.')+'</span>';
    if(reply.__h!==rh){var atEnd=reply.scrollTop+reply.clientHeight>=reply.scrollHeight-40,was=reply.__h;reply.__h=rh;reply.innerHTML=rh;if(was===undefined||reply.__id!==s.id){reply.scrollTop=0;reply.__id=s.id}else if(atEnd&&f&&!f.done)reply.scrollTop=reply.scrollHeight}
    var lo=A.longOp(s),dt=A.doingText(s),mt=(s.state==='working'?(lo?'long step '+A.dur(A.now()-lo.since)+' · '+lo.what:dt?'▸ '+dt:'working'):s.task?'asked: '+s.task:'')+' · '+A.ctxSay(s);
    if(meta.textContent!==mt)meta.textContent=mt;
    each('#focus .own',function(e){if(e!==quick)e.hidden=!own});ro.hidden=own;var fe=box.querySelector('.fx-end');if(fe)fe.hidden=!(own&&c.end);
    if(!own)ro.textContent=c?'No terminal to send to.':'Read-only here.';
    var q=own&&s.state==='needs-input'&&asked(s);quick.hidden=!q;
    if(q&&!quick.__on){quick.__on=1;quick.innerHTML=['Yes, go ahead','No, stop there','Tell me more first'].map(function(x){return '<button type="button" data-q="'+esc(x)+'">'+esc(x)+'</button>'}).join('')}
    if(own){var pl=c.playing(t);spkB.classList.toggle('play',pl);var sl=ni(pl?'stop':'spk',30)+'<span>'+(pl?'Stop':'Read aloud')+'</span>';if(spkB.__h!==sl){spkB.__h=sl;spkB.innerHTML=sl}
      autoC.checked=store('board-focus-auto')==='1';
      /* a reply that has just finished is read out, when asked to */
      var key=s.id,sg=(s.say&&s.say.ts)||0;if(!(key in spoken))spoken[key]=sg;
      else if(sg&&sg!==spoken[key]&&s.state!=='working'){spoken[key]=sg;if(autoC.checked&&!mic&&!st.demo)c.speak(t,true)}}}
  function setMic(m,lvl){mic=m==='idle'?'':m;micB.classList.toggle('rec',m==='rec');micB.classList.toggle('busy',m==='busy');
    var h=ni(m==='rec'?'stop':'mic',34)+'<span>'+(m==='rec'?'Tap to finish':m==='busy'?'Writing…':'Speak')+'</span>';if(micB.__h!==h){micB.__h=h;micB.innerHTML=h}
    if(m==='rec')micB.style.setProperty('--lvl',lvl||0);else micB.style.removeProperty('--lvl')}
  function dictate(){var c=ctl(),s=cur();if(!c||!s)return;buzz(mic==='rec'?[12,40,12]:16);
    c.listen(function(ev,v){if(ev==='rec')setMic('rec',v);else if(ev==='busy')setMic('busy');else if(ev==='idle')setMic('idle');
      else if(ev==='error'){setMic('idle');toast(v,{kind:'err'})}
      else if(ev==='text'){setMic('idle');ta.value=(ta.value&&!/\s$/.test(ta.value)?ta.value+' ':ta.value)+v;grow();
        if(c.pref('send','0')==='1')submit();else{buzz(10);toast('Check it, then Send',{ms:2200})}}})}
  function grow(){ta.style.height='auto';ta.style.height=Math.min(ta.scrollHeight+2,innerHeight*0.3)+'px';sendB.disabled=!ta.value.trim()}
  function submit(tx){var s=cur();tx=tx||ta.value;if(!s||!String(tx).trim())return;var keep=ta.value;ta.value='';grow();
    send(s,tx,{restore:function(){if(!ta.value){ta.value=keep||tx;grow()}}})}
  form.addEventListener('submit',function(ev){ev.preventDefault();submit()});
  ta.addEventListener('input',grow);
  ta.addEventListener('keydown',function(ev){if(ev.key==='Enter'&&!ev.shiftKey&&!ev.isComposing&&!coarse()){ev.preventDefault();submit()}});
  quick.addEventListener('click',function(ev){var b=ev.target.closest('[data-q]');if(b){buzz(12);submit(b.dataset.q)}});
  autoC.addEventListener('change',function(){store('board-focus-auto',autoC.checked?'1':'0');var c=ctl();if(autoC.checked&&c)c.wake();toast(autoC.checked?'New replies will be read aloud while focus mode is open':'New replies will not be read aloud')});
  /* the one-time hint that sessions can be changed (the owner, 21 Nov: swiping to the next card was not obvious): shown the first times focus mode opens with more than one session, gone once used or dismissed */
  function hintHide(){if(hintB.hidden)return;hintB.hidden=true;reply.classList.remove('nudge')}
  function hintShow(){if(store('board-focus-hint')==='1'||S().sessions.length<2||!hintB.hidden)return;
    hintB.firstChild.textContent=coarse()?'Swipe the reply sideways, or tap \u2039 \u203a, to change session':'Use the \u2190 \u2192 keys, or the arrow buttons, to change session';hintB.hidden=false;store('board-focus-hint','1');reply.classList.add('nudge');setTimeout(function(){reply.classList.remove('nudge')},1600)}
  function step(d){var st=S().sessions;if(!st.length)return;hintHide();var i=0;st.forEach(function(s,j){if(s.id===id)i=j});var s=st[(i+d+st.length)%st.length];var c=ctl();if(c&&c.stop)c.stop(true);
    id=s.id;store('board-focus-s',s.project);quick.__on=0;buzz(8);vt(draw)}
  box.addEventListener('click',function(ev){var b=ev.target.closest('[data-f]');if(!b||b.tagName==='INPUT')return;var f=b.dataset.f,c=ctl(),s=cur();
    if(f==='hint'){hintHide();return}if(f==='close')close();else if(f==='prev')step(-1);else if(f==='next')step(1);
    else if(f==='mic')dictate();
    else if(f==='spk'){if(c&&s){buzz(10);c.speak(tmuxOf(s));setTimeout(draw,60)}}
    else if(f==='term'){if(s){close();afterBack(function(){openTerm(s)})}}
    else if(f==='end'){if(s&&c&&c.end)c.end(tmuxOf(s))}
    else if(f==='note'){if(s&&window.boardNotes)window.boardNotes.edit(tmuxOf(s))}});
  /* a sideways swipe on the reply moves to the next or the previous session */
  (function(){var x0=0,y0=0,t0=0,ok=false,r=box.querySelector('.fx-read');
    r.addEventListener('touchstart',function(e){ok=e.touches.length===1;if(ok){x0=e.touches[0].clientX;y0=e.touches[0].clientY;t0=Date.now()}},{passive:true});
    r.addEventListener('touchend',function(e){if(!ok)return;ok=false;var t=e.changedTouches[0],dx=t.clientX-x0,dy=t.clientY-y0;if(Math.abs(dx)<70||Math.abs(dx)<Math.abs(dy)*2.2||Date.now()-t0>600)return;step(dx<0?1:-1)},{passive:true})})();
  function wake(on){try{if(on&&navigator.wakeLock&&!lock)navigator.wakeLock.request('screen').then(function(l){lock=l;l.addEventListener('release',function(){lock=null})}).catch(function(){});else if(!on&&lock){lock.release();lock=null}}catch(e){}}
  document.addEventListener('visibilitychange',function(){if(!document.hidden&&on)wake(true)});
  function open(sid,answer,listen){if(Pal.isOpen()||Keys.isOpen()){Pal.close();Keys.close();afterBack(function(){open(sid,answer,listen)});return}var st=S();if(sid&&st.sessions.some(function(s){return s.id===sid}))id=sid;else if(!cur()){var p=pick();id=p?p.id:null}
    var s=cur();if(s)store('board-focus-s',s.project);quick.__on=0;fz(0);
    if(!on){on=true;vt(function(){box.hidden=!on;root.classList.toggle('focusing',on);draw()});back=function(){back=null;hide();box.hidden=true;root.classList.remove('focusing')};try{window.boardBack.push(back)}catch(e){}
      wake(true);clearInterval(pollT);pollT=setInterval(function(){if(!document.hidden)draw()},500)}else draw();
    setTimeout(hintShow,500);
    if(answer&&ctl()&&!coarse())setTimeout(function(){ta.focus()},120);
    if(listen&&ctl())setTimeout(function(){if(!mic)dictate()},350)}
  function hide(){on=false;hintHide();clearInterval(pollT);wake(false);var c=ctl();if(c){try{if(mic==='rec')c.listen(null,true);c.stop(true)}catch(e){}}}
  function close(){if(!on)return;hide();vt(function(){box.hidden=!on;root.classList.toggle('focusing',on)});if(back){var f=back;back=null;try{window.boardBack.drop(f)}catch(e){}}}
  function key(ev){var k=ev.key;if(k==='ArrowLeft'){step(-1);return true}if(k==='ArrowRight'){step(1);return true}
    if(k==='+'||k==='='){fz(.1);return true}if(k==='-'||k==='_'){fz(-.1);return true}
    if(!ctl())return false;if(k===' '){dictate();return true}if(k.toLowerCase()==='r'){spkB.click();return true}if(k.toLowerCase()==='t'){box.querySelector('[data-f=term]').click();return true}return false}
  A.on(function(){draw()});
  document.addEventListener('board:control-ready',function(){draw()});
  return {open:open,close:close,isOpen:function(){return on},key:key}})();
window.boardFocus=Focus;window.boardPalette=Pal;window.boardKeys=Keys;
/* 0.108.1: inside the Android app the menu has a "Close app" row (after About), so leaving the app is always one tap away. The app's own Back
   gesture asks twice at the top level; this row exits at once. Registered on load: the menu script comes later in the page. */
(function(){function go(){var H=window.boardHost||{},B=window.ClaudeControlAndroid;
  if(H.kind!=='android'||!B||typeof B.closeApp!=='function'||!window.boardMenu||!window.boardMenu.add)return;
  window.boardMenu.add({sec:'more',id:'closeapp',order:30,ic:'M12 3.5v8M7.2 6.6a7 7 0 1 0 9.6 0',t:'Close app',w:'close app exit quit leave',acts:[{run:function(){try{B.closeApp()}catch(e){}}}]})}
  if(document.readyState==='complete')go();else window.addEventListener('load',go)})();

A.on(renderNeed);
document.addEventListener('board:control-ready',function(){needSig='';renderNeed()});
/* ?focus=1 (or ?focus=<project>) opens straight into focus mode: a bookmark for a screen that only ever shows that */
(function(){try{var f=new URLSearchParams(location.search).get('focus');if(!f)return;var hit=null;S().sessions.forEach(function(s){if(s.project===f)hit=s});Focus.open(hit&&hit.id)}catch(e){}})();
})();
</script>"""
NEXT_JS = board_icons.apply(NEXT_JS)
