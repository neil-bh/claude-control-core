"""board_menu: Claude Control's menu.

0.63.0 (supersedes the section list below): the hamburger is Board (Search, Files, Usage, Focus), Apps (compact rows; an
Update tag only when a newer version than THIS device's own is published; apps not for this device muted) and one group with
Settings and About & help (0.63.0: inside the Android or Windows app also the device-local rows, the same page shell for what belongs to that device: rows marked dv move there). Settings is ONE page holding every option (Display, Alerts and sound, Voice, Android app, Tools,
Developer); an app page shows one Latest / Current row, one action and a Details link; Changelog: all apps is gone.

 (0.47.0; a conventional navigation drawer since 0.49.0), behind the header's three-line button.

The header keeps what is used all the time (Open and New project, Search, the Files quick launch (0.52.0) with
its unseen count, the link, power and clock pills); everything else lives here, in four sections:

  Apps   the family: Claude Control itself, Files, CC Companion (Android), Tunnel Control and RBV Control (the
         laptop's two tray apps), each with a line on what it is, whether it is installed (0.50.0: a dot and a word on
         the row, a status line on its page, board_apps.py) and the button to get it            (owner only)
         0.54.0: the Claude Control row says HOW this device runs it (Windows, inside Claude Control for Windows, by
         its User-Agent token ClaudeControlWindows/<version>; PWA; Browser) and carries Claude Control for Windows
         (Download on a Windows PC, its version and Update inside it); the separate "Windows app" row is gone. An
         installed app offers Update, never Download (getActs). Inside the Windows app there is no web-app install and
         no Web Push switch (the app sends Windows notifications).
  View   theme, text size, map style, chime, haptics, the key and the keyboard sheet (alerts: owner only)
  Tools  search, focus mode, dictation, usage details, the Conversation Flow test page, reload  (owner only)
  About  Claude Control's version and build, the family with each app's version where known, by One Development
         0.57.0: each app's page has a What's new row that opens its changelog, and About has Changelog: all apps
         (owner only; board_changelog.py, docs/specs/app-changelog.md)

Visitors get View and About only: Apps and Tools come from OWNER_JS, which the board sends only to the owner
(the same place the controls come from), so their entries are never rendered for anyone else.

  MENU_CSS, MENU_JS  every page: the drawer, its keyboard and Back handling, View and About, window.boardMenu
  OWNER_JS           the owner's page: Apps and Tools, and the versions from /api/control/apps
  apps_info()        GET /api/control/apps (owner only): what @@HOST@@ has published of each app and, since 0.50.0,
                     whether each is installed and where to get it (board_apps.py)

0.49.0: it looks and behaves like an ordinary app drawer (Material 3 / iOS Settings): every entry is one row (an
icon, a one-line label, a short trailing value such as a version or a count). A tool acts at once; Chime, Haptics and
Alerts are switches; Theme and Map style are segmented choices; Text size is a stepper; each app and About has a
chevron and opens a page inside the drawer (its description, facts and buttons) with a back arrow. Esc and Back
return from a page to the list first, then close the drawer.

The drawer slides in from the left on every screen size, next to its button. Esc, the scrim, the close button,
Back (it is on the page's one Back stack, window.boardBack) and, on a touch screen, a swipe to the left close it.
Focus stays inside it while it is open and goes back to the button after. Every action in it is also in the
command palette: the ones the palette already had keep their commands, and every entry adds one that opens the
menu at it. Plain ES5 like the rest of the page. Standard library only.
"""
import json

import board_icons


def apps_info(board_version):
    """The body of GET /api/control/apps: since 0.50.0 board_apps.py, which also says whether each app is installed."""
    import board_apps
    return board_apps.info(board_version)


def handle_get(handler, board_version):
    """GET /api/control/apps, and its fixed download routes (board_apps.py). Owner only, like every control."""
    import board_apps
    import board_control
    import board_http
    path = handler.path.partition("?")[0]
    if path == "/api/control/apps/changelog":  # 0.57.0: each app's "What's new" (board_changelog.py)
        import board_changelog
        code, body = board_changelog.handle(handler)
    elif path == "/api/control/apps/wake":  # 0.148.0: what an app needs to wake this computer (board_wake.py)
        import board_wake
        code, body = (200, board_wake.info()) if board_control.allowed(handler) else (403, {"ok": False, "error": "for Claude Control's owner, through Tailscale"})
    elif path != "/api/control/apps":
        return board_apps.handle_download(handler, path)
    elif not board_control.allowed(handler):
        body, code = {"ok": False, "error": "the apps list is for Claude Control's owner, through Tailscale"}, 403
    else:
        body, code = apps_info(board_version), 200
    board_http.send(handler, code, "application/json", json.dumps(body).encode())


MENU_CSS = r"""
/* ---------- the menu (board_menu.py, 0.49.0): a navigation drawer, list rows and drill-in pages ---------- */
.menubtn{cursor:pointer;padding:2px 8px;flex:none;position:relative}.menubtn svg{display:block}
.menubtn[aria-expanded=true]{border-color:var(--accent);color:var(--accent)}
@media (max-width:360px){header .brand{flex-basis:calc(100% - 52px)}}
#menud{position:fixed;inset:0;z-index:var(--z-sheet,99000);background:var(--scrim);display:flex;justify-content:flex-start;animation:mnfade var(--d2) ease}
#menud[hidden]{display:none}
#menud .mnp{position:relative;overflow:hidden;overflow:clip;width:320px;max-width:calc(100vw - 56px);height:100%;box-sizing:border-box;background:var(--panel);border-right:1px solid var(--line);
  border-radius:0 var(--r4) var(--r4) 0;box-shadow:var(--e3);animation:mnin var(--d2) var(--ease);outline:none;touch-action:pan-y;color:var(--fg)}
@media (max-width:600px){#menud .mnp{width:85vw;max-width:360px}}
@keyframes mnin{from{transform:translateX(-100%)}to{transform:none}}@keyframes mnfade{from{opacity:0}to{opacity:1}}
/* 0.62.0: a smooth close (the drawer slides back, the scrim fades), rows that arrive one after another on open, press feedback.
   Only transform and opacity move; every one of them is off under prefers-reduced-motion */
@keyframes mnout{from{transform:none}to{transform:translateX(-100%)}}@keyframes mnfadeout{from{opacity:1}to{opacity:0}}
@keyframes mnrow{from{opacity:0;transform:translateX(-12px)}to{opacity:1;transform:none}}
@keyframes mnbeat{0%,100%{opacity:1}50%{opacity:.35}}
#menud.out{animation:mnfadeout var(--d2) ease both;pointer-events:none}#menud.out .mnp{animation:mnout var(--d2) var(--ease) both}
#menud .mnp.ent .mni{animation:mnrow .36s var(--ease) both;animation-delay:calc(var(--i,0)*22ms + 90ms)}
/* two pages: the list, and the drill-in page that slides over it from the right */
#menud .mnpg{position:absolute;inset:0;display:flex;flex-direction:column;box-sizing:border-box;padding:env(safe-area-inset-top) 0 0 env(safe-area-inset-left);background:var(--panel);
  transition:transform var(--d2) var(--ease),visibility 0s linear var(--d2)}
#menud .mnsp{transform:translateX(100%);visibility:hidden}
#menud .mnp.insub .mnsp{transform:none;visibility:visible;transition:transform var(--d2) var(--ease),visibility 0s}
#menud .mnl{transition:transform var(--d2) var(--ease),visibility 0s}
#menud .mnp.insub .mnl{transform:translateX(-25%);visibility:hidden;transition:transform var(--d2) var(--ease),visibility 0s linear var(--d2)}
#menud .mnp.mnq .mnpg{transition:none}
/* header: the app mark, name and maker, close; on a page: back, the section, close */
#menud .mnh{flex:none;display:flex;align-items:center;gap:12px;min-height:64px;box-sizing:border-box;padding:10px 8px 6px 20px}
#menud .mnl .mnh{background:color-mix(in srgb,var(--accent,#6ba4ff) 9%,var(--panel));border-bottom:1px solid var(--line);margin-bottom:6px;padding-top:calc(10px + 2px);padding-bottom:10px;min-height:68px}
#menud .mnl .mnt b{font-size:17px;letter-spacing:.005em}
#menud .mnsp .mnh{gap:2px;padding:8px 8px 8px 6px;min-height:56px;border-bottom:1px solid var(--line)}
#menud .mnmark{flex:none;width:38px;height:38px;border-radius:11px;display:grid;place-items:center;background:linear-gradient(135deg,var(--brand),var(--brand2));color:#fff;box-shadow:var(--e1)}
#menud .mnmark svg{width:22px;height:22px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
#menud .mnt{flex:1 1 auto;display:flex;flex-direction:column;line-height:1.25;min-width:0}
#menud .mnt b{font-size:16px;font-weight:650;color:var(--fg);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}#menud .mnt span{font-size:12px;color:var(--mut);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#menud .mnst{flex:1 1 auto;min-width:0;font-size:16px;font-weight:650;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;padding-left:2px}
#menud .mnib{flex:none;width:40px;height:40px;border-radius:50%;border:0;background:none;color:var(--fg2);display:grid;place-items:center;cursor:pointer;padding:0;-webkit-tap-highlight-color:transparent}
#menud .mnib:hover{background:var(--hover);color:var(--fg)}#menud .mnib:active{background:color-mix(in srgb,var(--fg) 10%,transparent)}
#menud .mnib svg{width:22px;height:22px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
#menud .mnb,#menud .mnsb{flex:1 1 auto;overflow-y:auto;overscroll-behavior:contain}
#menud .mnb{padding:0 0 calc(16px + env(safe-area-inset-bottom))}
/* sections: a small label, a thin divider between groups */
#menud .mns{padding:2px 0}
#menud .mns+.mns::before{content:"";display:block;height:1px;background:var(--line);margin:6px 24px 4px}
#menud .mns h3{margin:0;padding:10px 24px 6px;font-size:11.5px;font-weight:600;letter-spacing:.07em;text-transform:uppercase;color:var(--mut)}
#menud .mnu{list-style:none;margin:0;padding:0 10px}
/* a row: icon, one line of label, a short trailing value, a chevron where it goes deeper */
#menud .mnr{display:flex;align-items:center;gap:14px;width:100%;min-height:44px;box-sizing:border-box;padding:0 12px 0 16px;margin:0;border:0;border-radius:var(--rf);background:none;color:var(--fg);
  font:inherit;font-size:14.5px;line-height:1.3;text-align:left;text-decoration:none;cursor:pointer;-webkit-tap-highlight-color:transparent;transition:background var(--d1),transform var(--d1) var(--ease)}
#menud button.mnr:active,#menud a.mnr:active{transform:scale(.985)}#menud .mbtn:active,#menud .mnib:active{transform:scale(.96)}
/* a row with a second line (a switch's state, an app's platform and version) is a little taller; text block beside the icon */
#menud .mni.hs>.mnr{min-height:54px;padding-top:6px;padding-bottom:6px}
#menud .mrt{flex:1 1 auto;min-width:0;display:flex;flex-direction:column;gap:1px}#menud .mrt .mrl{flex:none;white-space:normal;line-height:1.25;overflow-wrap:anywhere}
#menud .mrs{font-size:12px;line-height:1.3;font-weight:400;color:var(--mut);display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
#menud .mrs.warn{color:var(--warn)}#menud .mrs.ok{color:var(--fg2)}
/* 0.62.0: an app that is not for this device (a Windows tray app on an Android phone, the Android app on a PC): muted, last in Apps, says why */
#menud .mni.na>.mnr{opacity:.62}
#menud div.mnr{cursor:default}
#menud .mnr:hover{background:var(--hover)}
#menud button.mnr:active,#menud a.mnr:active{background:color-mix(in srgb,var(--fg) 10%,transparent)}
#menud .mni.hit>.mnr{background:color-mix(in srgb,var(--accent) 17%,transparent)}#menud .mni.hit>.mnr .mic{color:var(--accent)}
#menud button:focus-visible,#menud a:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
#menud .mic{flex:none;width:22px;height:22px;display:grid;place-items:center;color:var(--fg2)}
#menud .mic.mav{width:34px;height:34px;margin:-6px 0;border-radius:50%;background:var(--me,var(--accent)) center/cover no-repeat;box-shadow:0 0 0 2px var(--me,var(--accent))}
#menud .mic svg{width:22px;height:22px;fill:none;stroke:currentColor;stroke-width:1.75;stroke-linecap:round;stroke-linejoin:round}
#menud .mrl{flex:1 1 auto;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-weight:500}
#menud .mrm{flex:none;font-size:12.5px;color:var(--mut);font-variant-numeric:tabular-nums;white-space:nowrap;font-weight:500}
#menud .mrm.warn{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}  /* said by the dot on the icon (and the page) */
#menud .mrm.need{color:#fff;background:var(--need);border-radius:var(--rf);padding:0 7px;line-height:20px;min-width:20px;text-align:center;box-sizing:border-box;font-size:12px;font-weight:700}
/* 0.50.0: an app's install state on its row: a coloured dot and one short word (green installed, amber update, grey not) */
#menud .mrm.sts{display:inline-flex;align-items:center;gap:6px;color:var(--fg2)}
#menud .mrm.sts::before{content:"";flex:none;width:8px;height:8px;border-radius:50%;background:var(--idle)}
#menud .mrm.sts.ok::before{background:var(--work)}#menud .mrm.sts.upd{color:var(--warn);font-weight:600}#menud .mrm.sts.upd::before{background:var(--warn)}
#menud .mrm.sts.off{color:var(--mut)}#menud .mrm.sts.off::before{background:none;box-shadow:inset 0 0 0 1.5px var(--idle)}
#menud .mrm.sts.in{color:var(--mut)}#menud .mrm.sts.in::before{display:none}
#menud .mrm.sts.run::before{animation:mnbeat 2s ease-in-out infinite}
#menud .mdt .mln{display:flex;align-items:baseline;gap:7px;line-height:1.35}
#menud .mdt .mln.ok::before,#menud .mdt .mln.upd::before,#menud .mdt .mln.off::before{content:"";flex:none;width:8px;height:8px;border-radius:50%;background:var(--work);transform:translateY(-1px)}
#menud .mdt .mln.upd{color:var(--warn)}#menud .mdt .mln.upd::before{background:var(--warn)}
#menud .mdt .mln.off::before{background:none;box-shadow:inset 0 0 0 1.5px var(--idle)}
#menud .mdl code.msha{font-size:10.5px;letter-spacing:-.01em;color:var(--fg2)}
#menud .mchev{flex:none;width:18px;height:18px;margin-right:-4px;color:var(--mut);fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
#menud kbd{flex:none;font:600 11px/1 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;color:var(--mut);border:1px solid var(--line2);border-bottom-width:2px;border-radius:5px;padding:3px 6px}
/* a switch */
#menud .msw{flex:none;position:relative;width:40px;height:24px;border-radius:12px;background:var(--line2);transition:background var(--d1)}
#menud [role=switch]:active .msw::after{width:22px}#menud [aria-checked=true][role=switch]:active .msw::after{transform:translateX(12px)}
#menud .msw::after{content:"";position:absolute;top:3px;left:3px;width:18px;height:18px;border-radius:50%;background:#fff;box-shadow:0 1px 3px rgba(0,0,0,.3);transition:transform var(--d1) var(--ease)}
#menud [aria-checked=true] .msw{background:var(--accent)}#menud [aria-checked=true] .msw::after{transform:translateX(16px)}
#menud [aria-disabled=true]{opacity:.55;cursor:default}
/* a segmented control and a stepper, in the row */
#menud .mseg{flex:none;display:inline-flex;padding:2px;border-radius:var(--rf);background:var(--panel2);border:1px solid var(--line)}
#menud .mseg button{border:0;background:none;color:var(--fg2);font:inherit;font-size:12.5px;font-weight:500;padding:0 10px;height:28px;border-radius:var(--rf);cursor:pointer}
#menud .mseg button:hover{color:var(--fg)}
#menud .mseg button[aria-pressed=true]{background:color-mix(in srgb,var(--accent) 22%,var(--panel));color:var(--fg);font-weight:600;box-shadow:var(--e1)}
/* 24 Nov 2026: the Style picker, two swatch cards in a radio group (board_themes.py) */
#menud [data-k=cards] .mnr{cursor:default}#menud [data-k=cards] .mnc{padding:0 12px 10px 16px}
#menud .mcards{flex:1 0 100%;display:grid;grid-template-columns:1fr 1fr;gap:8px}
#menud .mcard{position:relative;display:flex;flex-direction:column;align-items:flex-start;gap:2px;min-height:44px;padding:8px;border-radius:12px;border:2px solid var(--line2);background:var(--panel2);color:var(--fg);font:inherit;text-align:left;cursor:pointer}
#menud .mcard[aria-checked=true]{border-color:var(--accent);box-shadow:0 0 0 2px color-mix(in srgb,var(--accent) 35%,transparent)}
#menud .mcp{display:grid;grid-template-columns:1fr 1fr;grid-template-rows:12px 10px;gap:4px;width:100%;padding:6px;border-radius:8px;background:var(--s0);margin-bottom:4px}
#menud .mcp i{border-radius:3px;background:var(--s1)}#menud .mcp i:first-child{grid-column:1/3}#menud .mcp i:nth-child(2){background:var(--s2)}#menud .mcp i:nth-child(3){background:var(--s3)}
#menud .mcn{font-weight:650;font-size:14px}#menud .mcb{font-size:11.5px;line-height:1.3;color:var(--fg2)}
#menud .mcs{position:absolute;top:6px;right:6px;font-size:10.5px;font-weight:700;letter-spacing:.04em;padding:1px 6px;border-radius:999px;background:var(--accent);color:var(--bg)}
#menud .mcs:empty{display:none}
#menud .mcard:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
#menud .mstep{flex:none;display:inline-flex;align-items:center;gap:2px}
#menud .mstep button{width:32px;height:32px;border-radius:50%;border:1px solid var(--line2);background:none;color:var(--fg);font:inherit;font-size:17px;line-height:1;cursor:pointer;display:grid;place-items:center;padding:0}
#menud .mstep button:hover{background:var(--hover)}
#menud .mstep .num{width:auto;min-width:50px;border:0;border-radius:var(--r1);font-size:13px;font-weight:600;font-variant-numeric:tabular-nums;color:var(--fg)}
/* the drill-in page */
#menud .mnsb{padding:20px 20px calc(24px + env(safe-area-inset-bottom))}
#menud .mdh{display:flex;align-items:center;gap:14px;margin-bottom:16px}
#menud .mbig{flex:none;width:52px;height:52px;border-radius:14px;display:grid;place-items:center;background:color-mix(in srgb,var(--accent) 14%,var(--panel2));color:var(--accent)}
#menud .mbig svg{width:28px;height:28px;fill:none;stroke:currentColor;stroke-width:1.75;stroke-linecap:round;stroke-linejoin:round}
#menud .mbig.mnmark{background:linear-gradient(135deg,var(--brand),var(--brand2));color:#fff}
#menud .mdt{display:flex;flex-direction:column;gap:3px;min-width:0}
#menud .mdt b{font-size:18px;font-weight:650;line-height:1.25}#menud .mdt span{font-size:13px;color:var(--mut)}#menud .mdt span.warn{color:var(--warn)}
#menud .mdt b .mver{display:inline-block;vertical-align:middle;margin-left:8px;font:600 11px/1.3 var(--ui);letter-spacing:.02em;padding:2px 7px;border-radius:999px;background:var(--seg);color:var(--fg2);white-space:nowrap}
#menud .mdd{margin:0 0 16px;font-size:14px;line-height:1.5;color:var(--fg2)}
#menud .mdl{margin:0 0 16px;border:1px solid var(--line);border-radius:var(--r3);background:var(--panel2);overflow:hidden}
#menud .mdl>div{display:flex;justify-content:space-between;align-items:baseline;gap:12px;padding:11px 14px;font-size:13.5px}#menud .mdl>div+div{border-top:1px solid var(--line)}
#menud .mdl dt{color:var(--fg2);margin:0;flex:none}#menud .mdl dd{margin:0;color:var(--fg);text-align:right;min-width:0;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
#menud .mdl dd.warn{color:var(--warn)}#menud .mnote{display:block;font-size:11.5px;color:var(--mut)}
#menud .mdl code{font:12px/1.45 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
#menud .mcl{margin:0 0 8px;font-size:13px;color:var(--fg2)}
#menud .mda{display:flex;flex-direction:column;gap:8px}
#menud .mbtn{display:flex;align-items:center;justify-content:center;min-height:44px;box-sizing:border-box;padding:6px 18px;text-align:center;line-height:1.3;border-radius:var(--rf);border:1px solid var(--line2);background:none;color:var(--fg);
  font:inherit;font-size:14px;font-weight:600;text-decoration:none;cursor:pointer;-webkit-tap-highlight-color:transparent}
#menud .mbtn:hover{background:var(--hover)}#menud .mbtn.mallow{min-height:36px;padding:4px 14px;margin-left:auto;flex:none}
#menud .mbtn.pri{background:var(--brand);border-color:var(--brand);color:var(--panel)}#menud .mbtn.pri:hover{background:color-mix(in srgb,var(--brand) 88%,var(--fg))}
#menud .mbtn.mok{gap:8px;cursor:default;border-color:color-mix(in srgb,var(--work) 45%,var(--line2));color:var(--fg2);font-weight:600}#menud .mbtn.mok:hover{background:none}
#menud .mbtn.mok svg{width:18px;height:18px;flex:none;fill:none;stroke:var(--work);stroke-width:2.2;stroke-linecap:round;stroke-linejoin:round}
#menud .mh4{margin:4px 0 8px;font-size:11.5px;font-weight:600;letter-spacing:.07em;text-transform:uppercase;color:var(--mut)}
#menud .mfam{list-style:none;margin:0 0 16px;padding:0;border:1px solid var(--line);border-radius:var(--r3);background:var(--panel2);overflow:hidden}
#menud .mfam li{display:flex;align-items:center;gap:12px;padding:10px 14px}#menud .mfam li+li{border-top:1px solid var(--line)}
#menud .mfam .fn{flex:1 1 auto;min-width:0;display:flex;flex-direction:column;gap:1px}
#menud .mfam .fn b{font-size:13.5px;font-weight:600;color:var(--fg)}#menud .mfam .fn span{font-size:12px;line-height:1.35;color:var(--mut)}
#menud .mfam .fgo{cursor:pointer}#menud .mfam .fgo:hover{background:var(--hover)}
/* an app that is not for this device does nothing: muted text, no pointer, no hover, not in the tab order */
#menud .mfam .fgo.na,#menud .mfam .fgo.na:hover{cursor:default;background:none;pointer-events:none;color:var(--mut)}#menud .mfam .fgo.na .fn b,#menud .mfam .fgo.na .fn span{color:var(--mut)}#menud .mfam .fgo.na .fn{opacity:.6}#menud .mfam .fgo:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}#menud .mfam .fch{flex:none;color:var(--mut)}
#menud .mfam .v{flex:none;font-size:12.5px;font-variant-numeric:tabular-nums;color:var(--mut)}
#menud .mnft{flex:none;padding:10px 16px calc(10px + env(safe-area-inset-bottom));border-top:1px solid var(--line)}#menud .mnft .odsig .odb{width:28px;height:28px}#menud .mnft .odsig .odt{flex-direction:row;align-items:baseline;gap:6px}#menud .odfoot{margin:18px 0 0;padding-top:14px;border-top:1px solid var(--line);display:flex;justify-content:center}#menud .odfoot .odsig .odb{width:40px;height:40px}
/* 0.57.0: a page's links (What's new, Changelog: all apps) and the changelog itself */
#menud .mlk{list-style:none;margin:0 0 16px;padding:4px;border:1px solid var(--line);border-radius:var(--r3);background:var(--panel2)}
#menud .mlk li+li{border-top:1px solid var(--line)}
#menud .mlr{min-height:54px;padding:6px 10px 6px 12px;border-radius:var(--r2)}
#menud .mlr .mic{color:var(--accent)}
#menud .mlt{flex:1 1 auto;min-width:0;display:flex;flex-direction:column;gap:1px}
#menud .mlt .mrl{font-weight:600}
#menud .mlt small{font-size:12.5px;color:var(--mut);line-height:1.35;overflow:hidden;text-overflow:ellipsis;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;white-space:normal}
#menud .mclb{display:flex;align-items:center;gap:8px;margin:0 0 14px;padding:9px 12px;border-radius:var(--r2);font-size:13px;line-height:1.4;color:var(--fg);
  background:color-mix(in srgb,var(--accent) 12%,var(--panel2));border:1px solid color-mix(in srgb,var(--accent) 35%,var(--line))}
#menud .mclb svg{flex:none;width:18px;height:18px;fill:none;stroke:var(--accent);stroke-width:1.8;stroke-linejoin:round}
#menud .mcls{list-style:none;margin:0 0 16px;padding:0}
#menud .mcle{position:relative;padding:12px 0 14px 18px;border-left:2px solid var(--line)}
#menud .mcle::before{content:"";position:absolute;left:-6px;top:17px;width:10px;height:10px;border-radius:50%;background:var(--panel);box-shadow:inset 0 0 0 2px var(--line2)}
#menud .mcle:first-child::before{background:var(--accent);box-shadow:none}
#menud .mcle.new::before{background:var(--accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent) 25%,transparent)}
#menud .mcle:last-child{padding-bottom:4px}
#menud .mclh{display:flex;align-items:center;flex-wrap:wrap;gap:6px 8px;font-size:12.5px;color:var(--mut);line-height:1.3}
#menud .mclv{font-weight:700;color:var(--fg);font-variant-numeric:tabular-nums}
#menud .mcla{font-weight:600;font-size:11.5px;color:var(--fg2);background:var(--panel2);border:1px solid var(--line);border-radius:var(--rf);padding:1px 8px}
#menud .mclp{font-weight:700;font-size:11px;letter-spacing:.02em;border-radius:var(--rf);padding:1px 7px;color:#fff;background:var(--accent)}
#menud .mclp.srv{color:var(--fg2);background:none;border:1px solid var(--line2);font-weight:600}
#menud .mclt{display:block;margin:5px 0 4px;font-size:14.5px;font-weight:650;line-height:1.35;color:var(--fg)}
#menud .mcln{margin:0;padding:0 0 0 17px;font-size:13.5px;line-height:1.5;color:var(--fg2)}
#menud .mcln li+li{margin-top:3px}
#menud .mclq{margin:0 0 16px;font-size:13.5px;color:var(--mut);line-height:1.5}
/* 0.63.0: the Latest / Current row, the page's gear, a Settings page whose groups are the list's own sections, and the quiet Details link */
#menud .mvr{display:flex;margin:0 0 14px;border:1px solid var(--line);border-radius:var(--r3);background:var(--panel2);overflow:hidden}
#menud .mvr>div{flex:1 1 50%;min-width:0;display:flex;flex-direction:column;gap:2px;padding:10px 14px}#menud .mvr>div+div{border-left:1px solid var(--line)}
#menud .mvr small{font-size:11.5px;font-weight:600;letter-spacing:.06em;text-transform:uppercase;color:var(--mut)}
#menud .mvr b{font-size:15px;font-weight:650;font-variant-numeric:tabular-nums;color:var(--fg);overflow-wrap:anywhere}#menud .mvr b.mut{color:var(--mut);font-weight:500;font-size:13.5px}
#menud .mgear{margin-left:auto;margin-right:-6px;color:var(--fg2)}
#menud .mnsb .mns{margin:0 -20px}#menud .mnsb .mns:first-child::before{display:none}
#menud .mnsb .mns h3{padding-left:30px}#menud .mnsb .mnu{padding:0 10px}
#menud .mda+.mlk{margin-top:16px}#menud .mnr>.mrl{white-space:normal;overflow-wrap:anywhere}
#menud .mdet .mlr{min-height:46px}#menud .mdet .mlr .mic{color:var(--fg2)}
@media (pointer:coarse){#menud .mnr{min-height:48px}#menud .mseg button{height:32px}}
/* a phone (its CSS width is about 260-300 px at the board's 140%): a little wider, tighter, and the rows keep their
   labels whole: a version moves to the app's page, "not published" becomes a dot on the icon */
@media (max-width:340px){#menud .mnp{width:calc(100vw - 28px);max-width:none}
  #menud .mnh{padding:8px 4px 4px 16px;gap:10px;min-height:58px}#menud .mnmark{width:34px;height:34px;border-radius:10px}#menud .mnt b{font-size:15px}#menud .mnt span{font-size:11.5px}
  #menud .mnu{padding:0 4px}#menud .mns h3{padding:8px 16px 4px}#menud .mns+.mns::before{margin:6px 16px 4px}
  #menud .mnr{gap:10px;padding:0 6px 0 10px;font-size:14px}#menud .mic,#menud .mic svg{width:20px;height:20px}
  #menud .mrm:not(.need):not(.sts){display:none}
  #menud .mrm.sts{font-size:0;gap:0;padding:6px 2px}#menud .mrm.sts::before{width:9px;height:9px}#menud .mrm.sts.in{display:none}  /* a phone: the dot alone (the word stays for a screen reader, and is on the page) */
  #menud .mseg button{padding:0 6px;font-size:11.5px}#menud .mstep button{width:30px;height:30px}#menud .mstep .num{min-width:44px;font-size:12.5px}
  #menud .mnsb .mns{margin:0 -16px}#menud .mnsb .mns h3{padding-left:26px}
  #menud .mnsb{padding:16px 16px calc(20px + env(safe-area-inset-bottom))}#menud .mbig{width:44px;height:44px;border-radius:12px}#menud .mbig svg{width:24px;height:24px}
  #menud .mdt b{font-size:16px}#menud .mdd{font-size:13.5px}#menud .mdl>div{padding:10px 12px;font-size:13px}}
/* the narrowest phones: a choice or a stepper takes its own line under its label, full width */
@media (max-width:280px){#menud .mnh{padding-left:12px}#menud .mnh .mnib{width:36px;height:36px}#menud .mnmark{width:30px;height:30px}#menud .mnt b{font-size:14px}
  #menud [data-k=seg]>.mnr,#menud [data-k=step]>.mnr{flex-wrap:wrap;row-gap:6px;padding-top:8px;padding-bottom:10px}
  #menud [data-k=seg] .mseg,#menud [data-k=step] .mstep{flex:1 0 calc(100% - 30px);margin-left:30px;justify-content:space-between}#menud [data-k=seg] .mseg button{flex:1}}
#menud .mnf{flex-wrap:wrap;row-gap:6px;padding-top:8px;padding-bottom:8px;height:auto}
#menud .mnin{width:100%;box-sizing:border-box;min-height:36px;border:1px solid var(--line2);border-radius:var(--r1);background:var(--bg);color:var(--fg);font:inherit;font-size:13.5px;padding:0 10px}
#menud .mnin:focus{outline:2px solid var(--accent);outline-offset:1px}#menud .mnfb{display:flex;gap:8px;margin-left:30px}
#menud .mic{position:relative}#menud .mic.dw::after{content:"";display:block;position:absolute;top:-2px;right:-3px;width:8px;height:8px;border-radius:50%;background:var(--warn);box-shadow:0 0 0 2px var(--panel)}
@media (prefers-reduced-motion:reduce){#menud,#menud .mnp,#menud .mnp.ent .mni,#menud.out,#menud.out .mnp,#menud .mrm.sts.run::before{animation:none}#menud .mnpg,#menud .mnr,#menud .msw::after{transition:none}
  #menud button.mnr:active,#menud a.mnr:active,#menud .mbtn:active,#menud .mnib:active{transform:none}#menud [role=switch]:active .msw::after{width:18px}}
"""

MENU_JS = r"""<script>
/* ---------- the menu (board_menu.py): a navigation drawer from the left with Apps, View, Tools and About ----------
   0.49.0: a conventional drawer. Every entry is one row: an icon, a one-line label, a short trailing value. A row
   either acts at once (a tool), carries its own control (a switch, a segmented choice, a stepper), or has a chevron
   and opens a page inside the drawer (an app, About) that slides in over the list with a back arrow. */
(function(){
var A=window.boardApp;if(!A)return;
var btn=document.getElementById('menubtn');if(!btn)return;
function esc(s){return String(s==null?'':s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]})}
function svg(d,cls){return '<svg viewBox="0 0 24 24" aria-hidden="true"'+(cls?' class="'+cls+'"':'')+'>'+(d.charAt(0)==='<'?d:'<path d="'+d+'"/>')+'</svg>'}
function toast(t){try{window.boardToast(t)}catch(e){}}
var IC=@IC_MENU@; /* the drawings are in board_icons.py */
/* the registry: later layers (OWNER_JS) add their entries the same way; the menu draws them each time it opens.
   An entry: {sec, id, order, ic, t (label), kind: 'act' (default: acts[0] runs, or href) | 'page' (opens a page) |
   'switch' (on(), toggle()) | 'seg' (acts, one pressed) | 'step' (acts: smaller, value, larger), st (trailing value
   {t,c}), kbd (a desktop key hint), h (what it is: the page's text and the palette's hint), facts ([label, html]),
   body (html), sub ({t,c}: a second line under the label: a switch's state, an app's platform and version; 0.62.0), na (the app is not for
   this device: its row is muted and last in its section, its page offers nothing to install; 0.62.0), sect (the page header's title), ft (the page's title when the row's label is shorter), line ({t,c}: the page's status line, else st), show(), after(row, page), pal:false (no palette command),
   links ([{id, t, sub, st}]: rows on the page that open another page; back returns to this one, 0.57.0), hidden (a page
   with no row in the list, opened from another page's links)} */
/* 0.63.0: the list is short: Board, Apps and one unlabelled group with Settings and About & help. Everything configurable lives on the Settings page,
   whose groups (SETS) are filled by entries that name it as their parent (parent:'settings'); an entry's sec is then its group there */
var SECS=[['account',''],['board','Overview'],['apps','Apps'],['more','']],SETS=[['conn','Connection'],['display','Appearance'],['alerts','Notifications'],['voice','Voice'],['security','Security'],['app','This device'],['tools','Tools']],ITEMS=[],ACTS={},wanted=null,sub=null,STACK=[],RI=0,closing=null,entT=null;
function add(it){ITEMS.push(it);ITEMS.sort(function(a,b){return (a.order||50)-(b.order||50)});
  if(it.pal!==false)(window.boardCommands=window.boardCommands||[]).push(function(){var v=vis(it);if(!v)return null;
    return {ic:'mnu-'+it.id,d:it.ic,t:it.pt||(it.sec==='apps'?'App: ':it.sec==='about'?'':'Menu: ')+it.t,h:String(val(it.h)||'').replace(/<[^>]*>/g,''),run:function(){open(it.id)},w:'menu '+it.sec+' '+(it.w||'')}});
  if(!box.hidden)draw()}
function vis(it){try{return !it.show||it.show()}catch(e){return false}}
function rank(it){var o=it.order||50;try{if(it.na&&val(it.na))o+=100}catch(e){}return o}  /* an app that is not for this device goes last */
function calm(){return !!(window.matchMedia&&matchMedia('(prefers-reduced-motion: reduce)').matches)}
function val(x){return typeof x==='function'?x():x}
function find(id){for(var i=0;i<ITEMS.length;i++)if(ITEMS[i].id===id)return ITEMS[i];return null}
/* 0.64.1: the One Development signature: the gold badge (a true circle, on its own dark disc) and the name as text; no link */
function odSig(sub){return '<div class="odsig"><span class="odb"><picture><source srcset="/pwa/one-development-64.webp 1x,/pwa/one-development-128.webp 2x" type="image/webp"><img src="/pwa/one-development-64.png" srcset="/pwa/one-development-64.png 1x,/pwa/one-development-128.png 2x" alt="One Development" width="32" height="32" loading="lazy" decoding="async"></picture></span><span class="odt"><b>One Development</b>'+(sub?'<span>'+esc(sub)+'</span>':'')+'</span></div>'}
var CLOSE='<button class="mnib mnx" type="button" data-mx="1" aria-label="Close the menu" title="Close (Esc)">'+svg(IC.x)+'</button>';
var box=document.createElement('div');box.id='menud';box.hidden=true;
box.innerHTML='<div class="mnp" role="dialog" aria-modal="true" aria-labelledby="mnttl" tabindex="-1">'+
  '<div class="mnpg mnl"><div class="mnh"><span class="mnmark">'+svg(IC.cc)+'</span><span class="mnt"><b id="mnttl">Claude Control</b><span>by One Development</span></span>'+CLOSE+'</div>'+
  '<nav class="mnb" aria-label="Claude Control menu"></nav><div class="mnft">'+odSig('')+'</div></div>'+
  '<div class="mnpg mnsp" inert><div class="mnh"><button class="mnib mnbk" type="button" data-mbk="1" aria-label="Back to the menu" title="Back">'+svg(IC.back)+'</button><span class="mnst" id="mnsttl"></span></div>'+
  '<div class="mnsb" role="region" aria-labelledby="mnsttl"></div></div></div>';
document.body.appendChild(box);
var pnl=box.querySelector('.mnp'),body=box.querySelector('.mnb'),pgL=box.querySelector('.mnl'),pgS=box.querySelector('.mnsp'),sttl=box.querySelector('#mnsttl'),sb=box.querySelector('.mnsb'),ret=null;
function coarse(){return !!(window.matchMedia&&matchMedia('(pointer:coarse)').matches)}
function meta(st){return st&&st.t?'<span class="mrm'+(st.c?' '+esc(st.c):'')+'">'+esc(st.t)+'</span>':''}
function kbd(it){return it.kbd&&!coarse()?'<kbd>'+esc(it.kbd)+'</kbd>':''}
function reg(it,i,a){var k=it.id+'|'+i;ACTS[k]=a;return k}
function avStyle(){var m=null;try{m=window.boardMe?window.boardMe():null}catch(e){}return ' style="background-image:url(/api/avatar?v='+encodeURIComponent(((m&&m.v)||'')+'.'+((m&&m.colour)||''))+')"'}  /* a row whose icon is the owner's picture (the Account row) */
function row(it){var k=it.kind||'act',id=esc(it.id),st=val(it.st),sb=val(it.sub),na=!!(it.na&&val(it.na)),
    o='<li class="mni'+(sb&&sb.t?' hs':'')+(na?' na':'')+'" style="--i:'+(RI++)+'" data-mi="'+id+'" data-k="'+k+'">',ic='<span class="mic'+(it.av?' mav':'')+(st&&st.c==='warn'?' dw':'')+'"'+(it.av?avStyle():'')+'>'+(it.av?'':svg(it.ic))+'</span>',
    lab=sb&&sb.t?'<span class="mrt"><span class="mrl">'+esc(it.t)+'</span><small class="mrs'+(sb.c?' '+esc(sb.c):'')+'">'+esc(sb.t)+'</small></span>':'<span class="mrl">'+esc(it.t)+'</span>';
  if(k==='page')return o+'<button class="mnr" type="button" data-mg="'+id+'"'+(st&&st.c==='warn'?' title="'+esc(it.t+': '+st.t)+'"':'')+'>'+ic+lab+meta(st)+svg(IC.chev,'mchev')+'</button></li>';
  if(k==='switch'){var on=!!val(it.on),dis=!!val(it.disabled);
    if(it.btn&&val(it.btn))return o+'<div class="mnr">'+ic+lab+'<button type="button" class="mbtn pri mallow" aria-label="'+esc(it.t+': '+it.btnLabel)+'" data-ma="'+esc(reg(it,'allow',{keep:1,run:function(b){it.toggle(b)}}))+'">'+esc(it.btnLabel)+'</button></div></li>';
    return o+'<button class="mnr" type="button" role="switch" aria-checked="'+on+'"'+(dis?' aria-disabled="true"':'')+' data-ma="'+esc(reg(it,'sw',{keep:1,run:function(b){if(!dis)it.toggle(b)}}))+'">'+ic+lab+meta(st)+'<span class="msw" aria-hidden="true"></span></button></li>'}
  if(k==='seg'||k==='step'){var acts=val(it.acts)||[],g='<span class="'+(k==='seg'?'mseg':'mstep')+'" role="group" aria-label="'+esc(it.t)+'">';
    acts.forEach(function(a,i){g+='<button type="button" data-ma="'+esc(reg(it,i,a))+'"'+(a.pressed!=null?' aria-pressed="'+!!a.pressed+'"':'')+(a.cls?' class="'+esc(a.cls)+'"':'')+(a.data?' '+a.data:'')+
      (a.label?' aria-label="'+esc(a.label)+'" title="'+esc(a.label)+'"':'')+'>'+esc(a.t)+'</button>'});
    return o+'<div class="mnr">'+ic+lab+g+'</span></div></li>'}
  if(k==='cards'){var cs=val(it.cards)||[],dk=darkNow(),g='<div class="mcards" role="radiogroup" aria-label="'+esc(it.t)+'">';
    cs.forEach(function(c,i){var sw=(c.swatch&&c.swatch[dk?'dark':'light'])||[];
      g+='<button type="button" class="mcard" role="radio" aria-checked="'+!!c.on+'" tabindex="'+(c.on?0:-1)+'" data-cs="'+esc(c.id)+'" style="--s0:'+esc(sw[0]||'#000')+';--s1:'+esc(sw[1]||'#888')+';--s2:'+esc(sw[2]||'#888')+';--s3:'+esc(sw[3]||'#888')+'" data-ma="'+esc(reg(it,i,c))+'">'+
        '<span class="mcp" aria-hidden="true"><i></i><i></i><i></i></span><span class="mcn">'+esc(c.t)+'</span><small class="mcb">'+esc(c.sub||'')+'</small><span class="mcs">'+(c.on?'selected':'')+'</span></button>'});
    return o+'<div class="mnr"><span class="mrt"><span class="mrl">'+esc(it.t)+'</span><small class="mrs">'+esc(val(it.hint)||'')+'</small></span></div><div class="mnc">'+g+'</div></li>'}
  if(k==='info')return o+'<div class="mnr">'+ic+lab+meta(st)+'</div></li>';
  if(k==='field'){
    if(!val(it.editing))return o+'<button class="mnr" type="button" data-ma="'+esc(reg(it,'ed',{keep:1,run:function(){it.edit(true);setTimeout(function(){var i=box.querySelector('#mnf-'+id);if(i){i.focus();i.select&&i.select()}},30)}}))+'">'+ic+lab+'<span class="mrm">Change</span></button></li>';
    var vv=function(){var i=box.querySelector('#mnf-'+id);return i?i.value:''};
    return o+'<div class="mnr mnf">'+ic+'<span class="mrt"><label class="mrl" for="mnf-'+id+'">'+esc(it.t)+'</label><input id="mnf-'+id+'" class="mnin" type="text" inputmode="url" autocapitalize="off" autocomplete="off" spellcheck="false" value="'+esc(val(it.value)||'')+'"></span>'+
      '<span class="mnfb"><button type="button" class="mbtn pri" data-fs="1" data-ma="'+esc(reg(it,'sv',{keep:1,run:function(){it.save(vv())}}))+'">Save</button><button type="button" class="mbtn" data-ma="'+esc(reg(it,'cx',{keep:1,run:function(){it.edit(false)}}))+'">Cancel</button></span></div></li>'}
  var a=(val(it.acts)||[])[0]||{};
  if(a.href)return o+'<a class="mnr" href="'+esc(a.href)+'" data-ma="'+esc(reg(it,0,a))+'"'+(a.blank?' target="_blank" rel="noopener"':'')+'>'+ic+lab+meta(st)+kbd(it)+(a.blank?svg(IC.ext,'mchev'):'')+'</a></li>';
  return o+'<button class="mnr" type="button" data-ma="'+esc(reg(it,0,a))+'"'+(a.label?' aria-label="'+esc(a.label)+'"':'')+'>'+ic+lab+meta(st)+kbd(it)+'</button></li>'}
function page(it){var vr=val(it.ver),gr=val(it.gear),st=val(it.line)||val(it.st),h=val(it.h),facts=val(it.facts)||[],acts=val(it.acts)||[],o=it.nohero&&!gr?'':'<div class="mdh">'+(it.nohero?'<span></span>':it.hero?val(it.hero):'<span class="mbig">'+svg(it.ic)+'</span><div class="mdt"><b>'+esc(it.ft||it.t)+(vr?'<span class="mver">v'+esc(vr)+'</span>':'')+'</b>'+(st&&st.t?'<span class="mln '+esc(st.c||'')+'">'+esc(st.t)+'</span>':'')+'</div>')+(gr?'<button class="mnib mgear" type="button" data-ma="'+esc(reg(it,'gear',gr))+'" aria-label="'+esc(gr.label||it.t+' settings')+'" title="Settings">'+svg(IC.set)+'</button>':'')+(it.nohero&&!gr?'':'</div>');
  if(h)o+='<p class="mdd">'+h+'</p>';
  if(facts.length)o+='<dl class="mdl">'+facts.map(function(f){return '<div><dt>'+esc(f[0])+'</dt><dd'+(f[2]?' class="'+esc(f[2])+'"':'')+'>'+f[1]+'</dd></div>'}).join('')+'</dl>';
  if(it.pre)o+=val(it.pre)||'';
  var lk=(val(it.links)||[]).filter(function(l){return l&&find(l.id)}),lkh='';
  if(lk.length)lkh='<ul class="mlk'+(it.linksLast?' mdet':'')+'" role="list">'+lk.map(function(l){return '<li><button class="mnr mlr" type="button" data-mg="'+esc(l.id)+'"><span class="mic">'+svg(l.ic||IC.spark)+'</span>'+
    '<span class="mlt"><span class="mrl">'+esc(l.t)+'</span>'+(l.sub?'<small>'+esc(l.sub)+'</small>':'')+'</span>'+meta(l.st)+svg(IC.chev,'mchev')+'</button></li>'}).join('')+'</ul>';
  if(!it.linksLast)o+=lkh;
  if(it.body)o+=val(it.body)||'';
  if(it.groups)o+=groups(it);
  if(acts.length){o+='<div class="mda">';acts.forEach(function(a,i){var k=esc(reg(it,i,a)),cls='mbtn'+(a.pri?' pri':''),lab=a.label?' aria-label="'+esc(a.label)+'"':'';
    if(a.href)o+='<a class="'+cls+'" href="'+esc(a.href)+'" data-ma="'+k+'"'+(a.blank?' target="_blank" rel="noopener"':'')+(a.dl?' download':'')+lab+'>'+esc(a.t)+'</a>';
    else if(a.ok)o+='<span class="mbtn mok" role="status">'+svg('M5 12.5l4.5 4.5L19 7.5')+esc(a.t)+'</span>';  /* 0.54.0: "Up to date · <ver>", not a button */
    else o+='<button class="'+cls+'" type="button" data-ma="'+k+'"'+(a.id?' id="'+esc(a.id)+'"':'')+lab+'>'+esc(a.t)+'</button>'});o+='</div>'}
  if(it.linksLast)o+=lkh;
  return o}
function active(){return sub?pgS:pgL}
function secHtml(s,L){return '<section class="mns" data-sec="'+s[0]+'"'+(s[1]?' aria-labelledby="mns-'+s[0]+'"':' aria-label="'+(s[0]==='account'?'Account':'Settings and help')+'"')+'>'+(s[1]?'<h3 id="mns-'+s[0]+'">'+s[1]+'</h3>':'')+'<ul class="mnu" role="list">'+L.map(row).join('')+'</ul></section>'}
/* the groups of a page that holds settings: the visible entries whose sec is a group and whose parent is the page */
function groups(it){var o='',G=val(it.sets)||SETS;G.forEach(function(s){var L=ITEMS.filter(function(x){return home(x)===it.id&&x.sec===s[0]&&vis(x)});if(L.length)o+=secHtml(s[0]==='app'&&devK()?[s[0],'Claude Control for '+devK()]:s,L)});return o}
/* 0.63.0: Device settings. A row marked dv lives on Device settings inside the Android or Windows app and on Settings everywhere else, so no setting is on both */
function devK(){var k=(window.boardHost||{}).kind;return k==='android'?'Android':k==='windows'?'Windows':''}
function home(x){return x.parent}  /* 0.80.6: ONE Settings page; the app's own group (sec 'app') shows on it only inside that app */
function draw(){ACTS={};var f=document.activeElement,fk=null,fi=f&&f.classList&&f.classList.contains('mnin')?{id:f.id,v:f.value,s:f.selectionStart}:null;
  if(f&&box.contains(f)&&f.dataset)fk=f.dataset.ma?'[data-ma="'+f.dataset.ma+'"]':f.dataset.mg?'[data-mg="'+f.dataset.mg+'"]':null;
  var o='';RI=0;SECS.forEach(function(s){var L=ITEMS.filter(function(it){return it.sec===s[0]&&!it.hidden&&vis(it)}).map(function(it,i){return {it:it,k:rank(it),i:i}}).sort(function(a,b){return a.k-b.k||a.i-b.i}).map(function(x){return x.it});if(!L.length)return;
    o+=secHtml(s,L)});
  var y=body.scrollTop;body.innerHTML=o;body.scrollTop=y;
  var it=sub&&find(sub);if(sub&&(!it||!vis(it))){it=null;showList()}
  if(it){var sy=sb.scrollTop;sttl.textContent=it.sect||(SECS.filter(function(s){return s[0]===it.sec})[0]||['',''])[1];sb.dataset.page=it.id;sb.setAttribute('aria-label',it.t);sb.innerHTML=page(it);sb.scrollTop=sy}
  if(wanted){var h=(sub?sb:body).querySelector('[data-mi="'+wanted+'"]')||body.querySelector('[data-mi="'+wanted+'"]');if(h)h.classList.add('hit')}
  if(fk){var g=active().querySelector(fk);if(g)g.focus({preventScroll:true})}
  if(fi){var ie=active().querySelector('#'+fi.id);if(ie){ie.value=fi.v;ie.focus({preventScroll:true});try{ie.setSelectionRange(fi.s,fi.s)}catch(e){}}}
  ITEMS.forEach(function(x){if(x.after)try{x.after(body.querySelector('[data-mi="'+x.id+'"]'),sub===x.id?sb:null)}catch(e){}})}
function inert(el,on){if(on)el.setAttribute('inert','');else el.removeAttribute('inert')}
function showList(){sub=null;STACK=[];pnl.classList.remove('insub');inert(pgS,true);inert(pgL,false)}
/* a page: slides in over the list; back (the arrow, Esc, the phone's Back) returns to the list at its row */
function openSub(id,quiet){if(sub&&sub!==id&&!box.hidden&&pnl.classList.contains('insub'))STACK.push(sub);else if(!sub)STACK=[];
  sub=id;wanted=STACK.length?STACK[0]:id;if(quiet){pnl.classList.add('mnq');setTimeout(function(){pnl.classList.remove('mnq')},60)}
  draw();pnl.classList.add('insub');inert(pgL,true);inert(pgS,false);sb.scrollTop=0;var b=pgS.querySelector('.mnbk');if(b)b.focus({preventScroll:true});pnl.scrollLeft=0}
function closeSub(){if(!sub)return;var id=sub;
  /* 0.57.0: a page opened from another page's link goes back to that page, at the link */
  if(STACK.length){var pr=STACK.pop();while(pr&&!(find(pr)&&vis(find(pr))))pr=STACK.pop();
    if(pr){sub=pr;draw();sb.scrollTop=0;var l=sb.querySelector('[data-mg="'+id+'"],[data-fpg="'+id+'"]');if(l){l.scrollIntoView&&l.scrollIntoView({block:'nearest'});l.focus({preventScroll:true})}else{var bk=pgS.querySelector('.mnbk');if(bk)bk.focus()}return}}
  showList();draw();var r=body.querySelector('[data-mg="'+id+'"]');(r||pnl).focus({preventScroll:!!r});pnl.scrollLeft=0}
/* one Back step for the drawer: Back on a page returns to the list and the drawer keeps its step (pushed again) */
function open(at){wanted=at||null;
  if(closing){clearTimeout(closing);closing=null;box.classList.remove('out');box.hidden=true}
  if(box.hidden){ret=document.activeElement;box.hidden=false;if(!calm()){pnl.classList.add('ent');clearTimeout(entT);entT=setTimeout(function(){pnl.classList.remove('ent')},950)}btn.setAttribute('aria-expanded','true');try{window.boardModal.open(box,{close:close,opener:false,onBack:function(){if(sub&&!box.hidden){closeSub();return true}},esc:function(){if(sub&&!box.hidden){closeSub();return true}}})}catch(e){}
    try{document.dispatchEvent(new CustomEvent('board:menu-open'))}catch(e){}}
  var it=at&&find(at);
  if(it&&it.parent&&find(it.parent)&&vis(find(it.parent))){openSub(it.parent,true);wanted=at;draw();var hh=sb.querySelector('[data-mi="'+at+'"]');if(hh){if(hh.scrollIntoView)hh.scrollIntoView({block:'center'});var hb=hh.querySelector('button,a');if(hb)hb.focus({preventScroll:true})}return}
  if(it&&it.kind==='page'&&vis(it)){if(it.hidden&&it.sect==='About'&&!sub&&find('about')&&vis(find('about')))openSub('about',true);openSub(at,true);return}
  if(sub)showList();
  draw();
  var hit=wanted&&body.querySelector('[data-mi="'+wanted+'"]');
  if(hit){if(hit.scrollIntoView)hit.scrollIntoView({block:'center'});var b=hit.querySelector('button,a');(b||pnl).focus()}
  else{var x=pgL.querySelector('.mnx');(x||pnl).focus()}}
function shut(){if(box.hidden||closing)return;btn.setAttribute('aria-expanded','false');showList();wanted=null;
  try{window.boardModal.shut(box)}catch(e){}
  if(ret&&ret.focus&&document.contains(ret))try{ret.focus()}catch(e){}else btn.focus();ret=null;
  /* 0.62.0: the drawer slides back before it is hidden (at once under reduced motion) */
  if(calm()){box.hidden=true;return}
  box.classList.add('out');closing=setTimeout(function(){closing=null;box.classList.remove('out');box.hidden=true},200)}
function close(){shut(false)}
btn.addEventListener('click',function(){if(box.hidden||closing)open();else close()});
box.addEventListener('click',function(ev){if(ev.target===box||ev.target.closest('[data-mx]')){close();return}
  if(ev.target.closest('[data-mbk]')){closeSub();return}
  var g=ev.target.closest('[data-mg]');if(g){openSub(g.dataset.mg);return}
  var b=ev.target.closest('[data-ma]');if(!b)return;var a=ACTS[b.dataset.ma];if(!a)return;
  if(a.href){if(!a.keep)close();return}  /* a link goes where it goes; the menu gets out of the way */
  ev.preventDefault();if(!a.run)return;
  if(a.keep){try{a.run(b)}catch(e){}draw();return}
  ret=null;close();try{a.run(b)}catch(e){}});
box.addEventListener('keydown',function(ev){var rc=ev.target&&ev.target.closest&&ev.target.closest('.mcard');
  if(rc&&(ev.key==='ArrowRight'||ev.key==='ArrowLeft')){ev.preventDefault();radioStep(rc,ev.key==='ArrowRight'?1:-1);return}
});
box.addEventListener('keydown',function(ev){if(ev.key==='Enter'&&ev.target&&ev.target.classList&&ev.target.classList.contains('mnin')){ev.preventDefault();var b=ev.target.closest('.mnr').querySelector('[data-fs]');if(b)b.click()}});
/* keyboard: Esc goes back a page then closes, the arrows move between rows (Tab stays inside through window.boardModal) */
/* the radio pattern: a step moves the choice (and the focus) to the next / previous card, wrapping */
function radioStep(rc,d){var all=Array.prototype.slice.call(rc.parentNode.querySelectorAll('.mcard')),n=all[(all.indexOf(rc)+d+all.length)%all.length];n.click();setTimeout(function(){var m=box.querySelector('.mcard[data-cs="'+n.getAttribute('data-cs')+'"]');if(m)m.focus()},0)}
function focusables(){return Array.prototype.filter.call(active().querySelectorAll('button,a[href],input,select,textarea,[tabindex]:not([tabindex="-1"])'),function(e){return !e.disabled&&e.offsetParent!==null})}
document.addEventListener('keydown',function(ev){if(box.hidden)return;
  if(ev.key==='Escape'){ev.preventDefault();ev.stopImmediatePropagation();if(sub)closeSub();else close();return}
  if(ev.key==='ArrowDown'||ev.key==='ArrowUp'){var rc=document.activeElement&&document.activeElement.closest&&document.activeElement.closest('.mcard');
    if(rc){ev.preventDefault();ev.stopImmediatePropagation();radioStep(rc,ev.key==='ArrowUp'?-1:1);return}
    var F=focusables();if(!F.length){ev.preventDefault();return}var i=F.indexOf(document.activeElement),up=ev.key==='ArrowUp'||(ev.key==='Tab'&&ev.shiftKey);
    if(ev.key!=='Tab'){ev.preventDefault();ev.stopImmediatePropagation();F[i<0?0:(i+(up?-1:1)+F.length)%F.length].focus();return}
    if(up&&(i<=0)){ev.preventDefault();F[F.length-1].focus()}else if(!up&&(i<0||i===F.length-1)){ev.preventDefault();F[0].focus()}}
  else if(!/^(Enter| |Spacebar)$/.test(ev.key)&&!ev.ctrlKey&&!ev.metaKey&&ev.key.length===1)ev.stopImmediatePropagation()},true);  /* the board's single-letter keys wait while the menu is open */
/* a swipe to the left (the way it came in) closes it */
(function(){var x0=0,y0=0,t0=0,on=false;
  pnl.addEventListener('touchstart',function(e){on=e.touches.length===1;if(on){x0=e.touches[0].clientX;y0=e.touches[0].clientY;t0=Date.now()}},{passive:true});
  pnl.addEventListener('touchend',function(e){if(!on)return;on=false;var t=e.changedTouches[0],dx=t.clientX-x0,dy=t.clientY-y0;
    if(dx<-60&&Math.abs(dx)>Math.abs(dy)*1.5&&Date.now()-t0<700)close()},{passive:true})})();

/* ---------- Settings (everyone): ONE page for everything configurable (0.63.0) ---------- */
var V=window.boardView||{};
document.addEventListener('board:theme',function(){if(!box.hidden)draw()});
function darkNow(){var t=document.documentElement.dataset.theme;return t?t==='dark':!!(window.matchMedia&&matchMedia('(prefers-color-scheme:dark)').matches)}
document.addEventListener('board:style',function(){if(!box.hidden)draw()});
function th(n,t){return {t:t,pressed:(V.themeName&&V.themeName())===n,keep:1,run:function(){V.setTheme(n)}}}
function P(o){o.parent='settings';o.pal=o.pal===undefined?false:o.pal;add(o)}
P({sec:'display',id:'style',order:5,kind:'cards',ic:IC.theme,t:'Style',w:'style look bridge default console theme appearance',hint:'Colours, type and shapes',cards:function(){var cur=V.styleName?V.styleName():'default';
  return (V.styles?V.styles():[]).map(function(s){return {id:s.id,t:s.name,sub:s.blurb,swatch:s.swatch,on:s.id===cur,keep:1,run:function(){V.setStyle(s.id)}}})}});
P({sec:'display',id:'theme',order:10,kind:'seg',ic:IC.theme,t:'Theme',acts:function(){return [th('auto','Auto'),th('dark','Dark'),th('light','Light')]}});
/* a laptop keeps its browser's own Ctrl +/- for text size; a touch screen has the board's */
P({dv:1,sec:'display',id:'size',order:20,kind:'step',ic:IC.size,t:'Text size',show:function(){return coarse()},acts:function(){var z=V.zoom?V.zoom():1;
  return [{t:'−',label:'Smaller text',keep:1,run:function(){V.zoomBy(-.1)}},{t:Math.round(z*100)+'%',cls:'num',data:'data-zoom-now="1"',label:'Reset text size',keep:1,run:function(){V.zoomReset()}},{t:'+',label:'Larger text',keep:1,run:function(){V.zoomBy(.1)}}]}});
P({sec:'display',id:'sky',order:30,kind:'seg',ic:IC.orbit,t:'Map',w:'map style orbits constellation office tower',show:function(){return !A.SOLO},acts:function(){var m=A.sky();
  return [{t:'Orbits',pressed:m==='orbits',keep:1,run:function(){A.setSky('orbits')}},{t:'Office',pressed:m==='office',keep:1,run:function(){A.setSky('office')}},{t:'Tower',pressed:m==='tower',keep:1,run:function(){A.setSky('tower')}}]}});
P({sec:'alerts',id:'chime',order:50,kind:'switch',ic:IC.sound,t:'Chime',sub:{t:'When a session needs you'},on:function(){return !!(V.chimeOn&&V.chimeOn())},toggle:function(){V.setChime(!V.chimeOn())}});
P({dv:1,sec:'alerts',id:'haptics',order:60,kind:'switch',ic:IC.buzz,t:'Haptics',sub:{t:'A tap when you press things'},show:coarse,on:function(){return A.store('board-haptics')!=='off'},
  toggle:function(){var on=A.store('board-haptics')!=='off';A.store('board-haptics',on?'off':'on');if(!on)try{window.boardBuzz(20)}catch(e){}}});
/* the voice option the board itself owns (Focus mode's auto-read); the reader, speed, barge-in, car and progress rows are added by OWNER_JS from the terminal's own prefs */
P({sec:'voice',id:'autoread',order:10,kind:'switch',ic:IC.sound,t:'Read replies aloud',sub:{t:'In Focus mode, as new replies arrive'},show:function(){return !!window.boardFocus},on:function(){return A.store('board-focus-auto')==='1'},
  toggle:function(){var on=A.store('board-focus-auto')==='1';A.store('board-focus-auto',on?'0':'1');var c=window.boardControl;if(!on&&c&&c.wake){try{c.wake()}catch(e){}}}});

/* ---------- About (everyone): version, what's new, the family, the keys ---------- */
var VER=(function(){var e=document.querySelector('header .ver');var t=e?(e.getAttribute('data-board')||e.textContent).trim():'';var p=t.split('·');return {v:(p[0]||'').replace(/^v/,''),sha:p[1]||'',raw:t}})();
var FAMILY=[['claude_control','Claude Control','Every session on one page'],['shares','Files','What sessions handed you, and what you sent'],['secrets','Secrets','Passwords and keys, sealed and single-use, between you and your sessions'],
  ['companion','Claude Control for Android','Android: usage, widgets, Android Auto'],['windows','Claude Control for Windows','Windows: Claude Control in its own window, usage in the tray'],
  ['tunnel','Tunnel Control','Windows: the SSH forwards to @@HOST@@'],['rbv','RBV Control','Windows: the laptop’s browser, for Claude']];
var versions={claude_control:{version:VER.v}};
var FAMX={},FAMK={claude_control:'cc',companion:'companion',windows:'windows',tunnel:'tunnel',rbv:'rbv'};
/* 0.111.0: each app in About opens that app's own page (version, what's new, install); Files and Secrets rows in the menu go straight to the apps */
function famList(){var FAMPG=FAMX.pg||{};return '<ul class="mfam">'+FAMILY.map(function(f){var pg=FAMPG[f[0]];var na=!!(FAMX.na&&FAMK[f[0]]&&FAMX.na(FAMK[f[0]]));return '<li'+(pg?' class="fgo'+(na?' na':'')+'" data-fpg="'+pg+'" role="button"'+(na?' aria-disabled="true" tabindex="-1"':' tabindex="0"'):'')+'><span class="fn"><b>'+esc(f[1])+'</b><span>'+esc(na?'Not for this device':f[2])+'</span></span>'+(FAMX.tag&&FAMK[f[0]]?FAMX.tag(FAMK[f[0]]):'')+(pg&&!na?'<svg class="fch" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M9 6l6 6-6 6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>':'')+'</li>'}).join('')+'</ul>'}
box.addEventListener('click',function(ev){var li=ev.target.closest&&ev.target.closest('li[data-fpg]');if(li&&!li.classList.contains('na'))open(li.getAttribute('data-fpg'))});
box.addEventListener('keydown',function(ev){if(ev.key!=='Enter'&&ev.key!==' ')return;var li=ev.target.closest&&ev.target.closest('li[data-fpg]');if(li){ev.preventDefault();if(li.classList.contains('na'))return;open(li.getAttribute('data-fpg'))}});
var ABOUT_LINKS=[];
/* 0.108.0: Developer options (the owner, 22 Nov): hidden until the Build row in About has been tapped ten times, each within 5 s of the last.
   Per device (localStorage). Locked, nothing developer-facing is drawn, searched or offered; the test page itself still answers a typed address. */
function devOn(){try{return localStorage.getItem('board-dev')==='1'}catch(e){return DEVMEM}}
var DEVMEM=false,DEVN=0,DEVT=0;
function devSet(on){DEVMEM=on;try{if(on)localStorage.setItem('board-dev','1');else localStorage.removeItem('board-dev')}catch(e){}}
box.addEventListener('click',function(ev){var t=ev.target.closest&&ev.target.closest('.mdl .bld');if(!t)return;
  if(devOn()){return}
  var now=Date.now();if(now-DEVT>5000)DEVN=0;DEVT=now;DEVN++;
  if(DEVN>=10){DEVN=0;devSet(true);toast('Developer options unlocked');draw()}
  else if(DEVN>=4){var n=10-DEVN;toast(n+' more tap'+(n===1?'':'s')+' to unlock developer options')}});
add({sec:'more',id:'settings',order:10,kind:'page',ic:IC.set,t:'Settings',pt:'Settings',sect:'Settings',w:'settings preferences options theme text size alerts chime haptics voice',groups:1,nohero:1});
add({sec:'more',id:'about',order:20,kind:'page',ic:IC.info,t:'About',pt:'About Claude Control',sect:'About',w:'about help version build one development family apps secrets whats new release notes key shortcuts',
  links:function(){return ABOUT_LINKS.map(function(f){try{return f()}catch(e){return null}})},
  hero:function(){return '<span class="mbig mnmark">'+svg(IC.cc)+'</span><div class="mdt"><b>Claude Control</b><span>'+(VER.v?'v'+esc(VER.v)+' · ':'')+'by One Development</span></div>'},
  facts:function(){var sha=VER.sha.replace(/\+$/,''),H=window.boardHost||{},av=H.kind==='android'&&H.andVersion?['This app','Claude Control for Android v'+esc(H.andVersion)]:H.kind==='windows'&&H.winVersion?['This app','Claude Control for Windows v'+esc(H.winVersion)]:null;
    /* 0.108.0: the Build row is the unlock target for Developer (ten quick taps); the Screen row moved to the Developer page */
    return (av?[av]:[]).concat([['Build','<code>'+esc(sha||('v'+VER.v))+'</code>'+(/\+$/.test(VER.sha)?'<small class="mnote">with uncommitted changes</small>':''),'bld']])},
  body:function(){return '<h4 class="mh4">The apps</h4>'+famList()+'<div class="odfoot">'+odSig('')+'</div>'}});

add({sec:'more',id:'developer',order:30,kind:'page',ic:IC.set,t:'Developer',pt:'Developer options',sect:'Developer',show:devOn,w:'developer debug diagnostics screen build flow test reload',
  h:'For fault-finding and testing. Nothing here is needed day to day.',
  facts:function(){var Vz=window.boardView||window.boardApp||{},zm=Vz.zoom?Math.round(Vz.zoom()*100):100,H=window.boardHost||{};
    return [['Screen',innerWidth+' × '+innerHeight+' layout px (screen '+screen.width+' px, text size '+zm+'%)'],['Build','<code>'+esc(VER.sha||('v'+VER.v))+'</code>'],['This device runs it as',esc(H.kind||'browser')]]},
  acts:function(){return (window.boardDevActs||[]).map(function(f){try{return f()}catch(e){return null}}).filter(Boolean).concat([{t:'Hide developer options',keep:1,run:function(){devSet(false);toast('Developer options hidden')}}])}});

/* the palette: the View entries that had no command of their own */
(window.boardCommands=window.boardCommands||[]).push(function(){return {ic:'mnu-menu',d:IC.menu,t:'Menu',h:'apps, settings and about',run:function(){open()},w:'menu hamburger drawer settings apps about'}});
['Larger','Smaller'].forEach(function(w,i){(window.boardCommands=window.boardCommands||[]).push(function(){return V.zoomBy&&coarse()?{ic:'mnu-size',d:IC.size,t:'Text size: '+w.toLowerCase()+' ('+Math.round(V.zoom()*100)+'% now)',h:'for the whole page on this device',run:function(){V.zoomBy(i?-.1:.1)},w:'zoom font text size '+w}:null})});
(window.boardCommands=window.boardCommands||[]).push(function(){return V.zoomReset&&coarse()&&V.zoom()!==V.zoomDefault?{ic:'mnu-size',d:IC.size,t:'Text size: reset',h:'back to '+Math.round(V.zoomDefault*100)+'%',run:function(){V.zoomReset()},w:'zoom font text size reset'}:null});
(window.boardCommands=window.boardCommands||[]).push(function(){return V.chimeOn?{ic:'mnu-chime',d:IC.bell,t:'Chime: turn '+(V.chimeOn()?'off':'on'),h:'a soft sound when a session needs you',run:function(){V.setChime(!V.chimeOn());toast('Chime '+(V.chimeOn()?'on':'off'))},w:'chime sound alert'}:null});
(window.boardCommands=window.boardCommands||[]).push(function(){return A.SOLO?null:{ic:'mnu-sky',d:IC.orbit,t:'Draw sessions as '+({orbits:'an office',office:'a tower',tower:'the orbits'})[A.sky()],h:'the map panel',run:function(){A.setSky(({orbits:'office',office:'tower',tower:'orbits'})[A.sky()])},w:'map constellation orbits office tower'}});

window.boardMenu={famx:FAMX,devOn:devOn,devK:devK,add:add,open:open,close:close,isOpen:function(){return !box.hidden&&!closing},page:function(){return box.hidden?null:sub},back:closeSub,redraw:function(){if(!box.hidden)draw()},
  aboutLink:function(f){ABOUT_LINKS.push(f);if(!box.hidden)draw()},
  setVersions:function(v){Object.keys(v||{}).forEach(function(k){versions[k]=v[k]});if(!box.hidden)draw()},versions:function(){return versions},IC:IC,esc:esc};
})();
</script>"""
MENU_JS = board_icons.apply(MENU_JS)

OWNER_JS = r"""<script>
/* ---------- the menu's owner entries (board_menu.py OWNER_JS): Apps and Tools, sent to the owner only ---------- */
(function(){
var M=window.boardMenu,A=window.boardApp;if(!M||!A)return;var esc=M.esc,IC=M.IC;
function toast(t){try{window.boardToast(t)}catch(e){}}
var D={share:'M4.5 12.5v6h15v-6M12 15V4M7.5 8.5L12 4l4.5 4.5',phone:'M8.5 2.5h7a2 2 0 0 1 2 2v15a2 2 0 0 1-2 2h-7a2 2 0 0 1-2-2v-15a2 2 0 0 1 2-2zM11 18.5h2',
  tray:'M3.5 5h17v11h-17zM8 20h8M12 16v4M15.5 8.5a3 3 0 1 0 .01 0',tunnel:'M3 18V11a9 9 0 0 1 18 0v7M7 18v-6a5 5 0 0 1 10 0v6M3 18h18',
  rbv:'M3.5 5.5h17v11h-17zM8.5 20h7M12 16.5V20M9.5 11a2.5 2.5 0 1 0 5 0a2.5 2.5 0 0 0-5 0',search:'M10.8 4.2a6.6 6.6 0 1 0 0 13.2a6.6 6.6 0 0 0 0-13.2zM15.6 15.6l4.6 4.6',
  focus:'M4 8V4h4M16 4h4v4M20 16v4h-4M8 20H4v-4M12 9a3 3 0 1 0 0 6a3 3 0 0 0 0-6z',mic:'M12 3.5a2.8 2.8 0 0 0-2.8 2.8v5.4a2.8 2.8 0 0 0 5.6 0V6.3A2.8 2.8 0 0 0 12 3.5zM6.5 11.5a5.5 5.5 0 0 0 11 0M12 17v3.5',
  usage:'M4 19V10M9 19V5M14 19v-7M19 19V8',flow:'M4 7h10a3 3 0 0 1 0 6H8a3 3 0 0 0 0 6h12M17 16l3 3-3 3',reload:'M19.5 12a7.5 7.5 0 1 1-2.2-5.3M19.5 4.5v4h-4',
  inst:'M12 3.5v11M7.5 10l4.5 4.5 4.5-4.5M4.5 19.5h15',bell:IC.bell,power:'M12 3.5v8M7 6.5a7 7 0 1 0 10 0'};
var info=null,asked=0,skew=0;
function ask(force){if(!force&&Date.now()-asked<30000)return Promise.resolve();asked=Date.now();
  return fetch('/api/control/apps',{cache:'no-store'}).then(function(r){return r.ok?r.json():null}).then(function(j){if(!j)return;info=j;skew=Date.now()/1000-(+j.now||Date.now()/1000);
    M.setVersions({companion:j.companion,tunnel:j.tunnel,rbv:j.rbv});
    /* 0.58.0: the Windows app as offered (app-releases on GitHub, or @@HOST@@'s copy when GitHub has nothing newer) */
    if(j.windows&&j.windows.version&&j.windows.download){WREL=j.windows;M.setVersions({windows:{version:WREL.version}});M.redraw()}
    try{document.dispatchEvent(new Event('board:apps'))}catch(e){}}).catch(function(){})}
document.addEventListener('board:menu-open',function(){ask()});
function I(k){return info&&info[k]||null}
var UA=navigator.userAgent,WIN=/Windows/.test(UA)&&!/Mobile|Android/.test(UA),STANDALONE=!!(window.matchMedia&&matchMedia('(display-mode: standalone)').matches||navigator.standalone);
function mb(n){return n<102400?Math.max(1,Math.round(n/1024))+' KB':(n/1048576).toFixed(1)+' MB'}
/* how long ago, by the board's clock (a phone's clock may be off) */
function ago(ts){var s=Math.max(0,Date.now()/1000-skew-ts);return s<90?'just now':s<3600?Math.round(s/60)+' min ago':s<172800?Math.round(s/3600)+' h ago':Math.round(s/86400)+' days ago'}


/* ---------- 0.63.0: the Apps pages. One shape for every app (the owner, 19 Nov): the page shows only THIS device's version (never another
   device's): one Latest / Current row, ONE action (Update to <ver> when a newer one is published; "You are on the latest
   version" when not; Download only when this device has none), a Details page (what's new, size, checksum, install sources,
   running state), and a gear where the app has settings. An app that is not for this device is muted, last, and offers
   nothing. The row's tag says Update only when a newer version than this device's own is really published. ---------- */
function vnum(v){return String(v||'').replace(/^v/,'').split('.').map(function(n){return parseInt(n,10)||0})}
function newer(a,b){var x=vnum(a),y=vnum(b);for(var i=0;i<Math.max(x.length,y.length);i++){var p=x[i]||0,q=y[i]||0;if(p!==q)return p>q}return false}
/* is entry version v newer than the installed one? "0.4" (all the Companion says) covers 0.4.x: never a false New */
function isNew(v,inst){if(!inst)return false;var a=vnum(inst),b=vnum(v);if(a.length<b.length&&a.every(function(n,i){return n===b[i]}))return false;return newer(v,inst)}
var H=window.boardHost||{kind:STANDALONE?'pwa':'browser',winVersion:'',onWindows:WIN};
/* platform awareness (0.62.0): on Windows (the app, a PWA or a browser) the Android app is N/A; on Android (the app, a PWA or a browser) Tunnel Control,
   RBV Control and the Windows app are N/A. Elsewhere (a Mac, Linux, an unknown agent) only the Android app, which needs a phone, is N/A */
var IOS=/iPhone|iPad|iPod/.test(UA),ANDR=H.kind==='android'||H.android===true||/Android/.test(UA);
function naWin(){return ANDR||IOS}
function naAnd(){return !ANDR}
function naOf(k){return k==='cc'?false:k==='companion'?naAnd():naWin()}
var PWA={rel:false,seen:0};
try{PWA.seen=+(A.store('board-pwa-seen')||0)}catch(e){}
if(STANDALONE&&H.kind!=='windows')try{A.store('board-pwa-seen',String(Date.now()))}catch(e){}
try{if(!STANDALONE&&H.kind==='browser'&&navigator.getInstalledRelatedApps)navigator.getInstalledRelatedApps().then(function(L){if(L&&L.some(function(a){return a.platform==='webapp'})){PWA.rel=true;M.redraw()}}).catch(function(){})}catch(e){}
function canInstall(){return H.kind==='browser'&&!H.onWindows&&!!(window.boardInstall&&window.boardInstall.can())}
document.addEventListener('board:installable',function(){if(window.boardInstall&&window.boardInstall.can()&&PWA.seen){PWA.seen=0;try{A.store('board-pwa-seen','')}catch(e){}}M.redraw()});
function howTo(){var u=UA,t;
  if(/iPhone|iPad|iPod/.test(u))t='In Safari: tap Share, then <b>Add to Home Screen</b>.';
  else if(/SamsungBrowser/.test(u))t='In Samsung Internet: the menu, then <b>Add page to › Home screen</b>.';
  else if(/Android/.test(u))t=/Firefox/.test(u)?'In Firefox: the ⋮ menu, then <b>Install</b>.':'In Chrome: ⋮ menu, then <b>Install app</b>.';
  else if(/Edg\//.test(u))t='In Edge: the … menu, then <b>Apps › Install this site as an app</b>.';
  else if(/Firefox/.test(u))t='Firefox cannot install it: use Edge or Chrome.';
  else if(/Chrome\//.test(u))t='In Chrome: the install icon in the address bar.';
  else t='Open Claude Control in Chrome or Edge and use the browser menu’s <b>Install</b>.';
  return '<p class="mcl">'+t+'</p>'}
var WREL=null;try{fetch('/api/windows/latest.json',{headers:{'X-Board':'1'},credentials:'same-origin'}).then(function(r){return r.ok?r.json():null}).then(function(j){if(WREL&&WREL.source)return;WREL=j&&j.available?j:null;
  if(WREL)M.setVersions({windows:{version:WREL.version}});M.redraw()}).catch(function(){})}catch(e){}
var WEXE='/api/windows/ClaudeControl.exe';
function phone(){return !!(window.boardCompanion&&window.boardCompanion.fits())}
/* the offered version, this device's own version (or ''), the state, and the download: one place for every app */
function latestOf(k){if(k==='cc')return M.versions().claude_control.version||'';if(k==='windows')return WREL&&WREL.version||'';var x=I(k);return x&&x.version||''}
function curOf(k){if(naOf(k))return '';
  if(k==='cc')return M.versions().claude_control.version||'';
  if(k==='companion')return H.kind==='android'?(H.andVersion||''):'';  /* only inside the app: no other phone's version is ever shown here */
  if(k==='windows')return H.kind==='windows'?(H.winVersion||''):(((I('windows')||{}).status||{}).version||'');
  var s=(I(k)||{}).status||{};return (s.state==='installed'||s.state==='outdated'||s.state==='running')&&s.version?String(s.version):''}
function stOf(k){if(naOf(k))return 'na';var l=latestOf(k),c=curOf(k);if(!info&&k!=='cc'&&k!=='windows')return 'wait';
  if(!l)return c?'current':'nopub';if(!c)return 'unknown';return isNew(l,c)?'outdated':'current'}
function hrefOf(k){if(k==='windows')return WREL?(WREL.download||WEXE):'';if(k==='cc')return '';var x=I(k);return x&&x.download||''}
function srcOf(k){return k==='windows'?WREL:I(k)}
function vrow(k){var l=latestOf(k),c=curOf(k),st=stOf(k);
  return '<div class="mvr"><div><small>Latest</small><b'+(l?'':' class="mut"')+'>'+(l?'v'+esc(l):st==='wait'?'…':'Not published')+'</b></div>'+
    '<div><small>Current</small><b'+(c?'':' class="mut"')+'>'+(c?'v'+esc(c):'Not detected')+'</b></div></div>'}
function go(t,href,pri){return {t:t,href:href,dl:1,keep:1,pri:pri?1:0}}
var INSTALL={t:'Install on this device',pri:1,run:function(){window.boardInstall.go()}};
function mainActs(k){var st=stOf(k),l=latestOf(k),h=hrefOf(k);
  if(st==='na'||st==='wait')return [];
  if(k==='cc')return canInstall()?[INSTALL]:[{t:'You are on the latest version',ok:1}];
  if(st==='outdated'&&h)return [go('Update to v'+l,h,true)];
  if(st==='current')return [{t:'You are on the latest version',ok:1}];
  return h?[go('Download v'+l,h,true)]:[]}
function lineOf(k){var st=stOf(k);return st==='na'?{t:'Not for this device',c:'in'}:st==='outdated'?{t:'Update available',c:'upd'}:null}
function whereNote(k){return k==='companion'?'Open Claude Control on your Android phone to install it.':'It runs on a Windows PC: open Claude Control there to install it.'}
/* where the offered build comes from: app-releases on GitHub (public; a link to the app's README there) or this server (the fallback) */
function srcFact(x){if(!x||!x.readme||!M.devOn())return [];  /* where a build comes from: Developer only (0.108.0) */var m=/\/apps\/[^/]+\/README\.md$/.exec(x.readme),rd='<a href="'+esc(x.readme)+'" target="_blank" rel="noopener">'+esc(m?m[0].slice(1):'README')+'</a>';
  if(x.source==='app-releases')return [['Source','from app-releases'+(x.released?' · '+esc(x.released):'')+'<small class="mnote">'+rd+' on GitHub</small>']];
  var g=x.github||{};return [['Source','from @@HOST@@'+'<small class="mnote">'+(g.version?'app-releases has v'+esc(g.version)+' · ':g.problem?'app-releases: '+esc(g.problem)+' · ':'')+rd+'</small>']]}
function serverAlt(x){return x&&x.source==='app-releases'&&x.server_download?{t:'From @@HOST@@',href:x.server_download,dl:1,keep:1}:null}
/* the Details facts: the build on offer (size, checksum, where it comes from) and what the board knows of the app's running state */
function offerFacts(k){var x=srcOf(k);if(!x||!x.version)return [['Offered','Not published','warn']];
  var f=[['Offered','v'+esc(x.version)+(x.size?' · '+mb(x.size):'')]];if(x.min_os)f.push(['Needs',esc(x.min_os)]);f=f.concat(srcFact(x));
  if(x.sha256&&M.devOn())f.push(['SHA-256','<code class="msha">'+esc(x.sha256)+'</code>']);else if(x.problem)f.push(['Download',esc(x.problem),'warn']);return f}
function stateFact(line){return line?[['Status',esc(line)]]:[]}
function detActs(k,extra){var h=hrefOf(k),l=latestOf(k),a=[];if(h)a.push(go('Download v'+l,h,false));var d=serverAlt(srcOf(k));if(d)a.push(d);return a.concat(extra||[])}
/* an app's pair of pages: the page (hero, Latest / Current, one action, Details) and the Details page behind it */
M.famx.pg={claude_control:'app-cc',shares:'app-shares',secrets:'app-secrets',companion:'app-companion',windows:'app-windows',tunnel:'app-tunnel',rbv:'app-rbv'};  /* owner only: a visitor's About lists the apps by name, with no page behind them */
M.famx.na=function(k){try{if(k==='companion'&&(H.kind==='android'||window.ClaudeControlAndroid))return false;return k==='cc'?(H.kind==='android'||H.kind==='windows'):!!naOf(k)}catch(e){return false}};
M.famx.tag=function(k){try{return stOf(k)==='outdated'?'<span class="mrm need">Update</span>':''}catch(e){return ''}};
function clVer(app){var x=I(app),l=x&&x.changelog_latest;return l&&l.version?l.version:''}
function mkApp(o){var k=o.key,cl=k==='cc'?'claude_control':k;
  M.add({sec:'apps',hidden:1,sect:'About',id:o.id,order:o.order,kind:'page',ic:o.ic,t:o.t,ver:function(){return clVer(cl)},pt:'App: '+o.t,show:function(){if(naOf(k)&&(H.kind==='android'||H.kind==='windows'||phone()))return false;  /* 0.84.2: an app that is not for this device is not listed at all on a phone or inside an app */
      return o.show?o.show():true},w:o.w,gear:o.gear,
    na:function(){return naOf(k)},sub:function(){return naOf(k)?{t:'Not for this device'}:null},
    st:function(){return stOf(k)==='outdated'?{t:'Update',c:'sts upd'}:null},line:function(){return lineOf(k)},
    h:function(){return o.h+(naOf(k)?' '+whereNote(k):'')},
    pre:function(){return naOf(k)?'':vrow(k)},body:o.main?o.body:null,acts:function(){return mainActs(k)},linksLast:1,
    links:function(){return naOf(k)?[wn(cl,'What’s new')]:[{id:'det-'+k,t:'Details',ic:IC.info,sub:'What’s new and size'}]}});
  M.add({sec:'apps',id:'det-'+k,order:99,kind:'page',hidden:1,pal:false,ic:o.ic,t:o.t+': details',sect:'Details',
    hero:function(){return '<span class="mbig">'+svg(o.ic)+'</span><div class="mdt"><b>'+esc(o.t)+'</b><span>Details</span></div>'},
    links:function(){return [wn(cl)]},
    facts:function(){return o.facts()},body:function(){return o.body&&!o.main?o.body():''},acts:function(){return o.acts()}})}
function sheetAct(){return phone()?[{t:'Open or set up…',run:function(){window.boardCompanion.open()}}]:[]}
function seenLine(k,noun){var x=I(k);if(!info||!x)return '';var s=x.status||{};if(!s.state||s.state==='not_seen'||s.state==='unknown')return 'No '+noun+' has talked to Claude Control yet';return 'Reported '+ago(s.seen)}

/* Claude Control (the board itself; this device runs it as a Windows app, an Android app, a PWA or in a browser tab) */
function RUN(){return H.kind==='windows'?'Claude Control for Windows':H.kind==='android'?'Claude Control for Android':H.kind==='pwa'?'The installed web app (PWA)':'A browser tab'}
mkApp({key:'cc',id:'app-cc',order:10,ic:IC.cc,t:'Claude Control',main:1,show:function(){return H.kind!=='windows'&&H.kind!=='android'},  /* inside an app, that app's own entry stands in for the web app's */
  w:'install app claude control main pwa browser update',
  gear:{label:'Settings',keep:1,run:function(){M.open('settings')}},
  h:'The main app: every session on one page, its terminals, its controls.',
  facts:function(){return [['Running as',esc(RUN())],['Version',esc(M.versions().claude_control.version||'?')]]},
  body:function(){if(H.kind==='browser'&&!canInstall()&&!H.onWindows&&!(PWA.rel||PWA.seen))return '<h4 class="mh4">To install it here</h4>'+howTo();
    if(H.kind==='browser'&&(PWA.rel||PWA.seen))return '<p class="mcl">Open it from your home screen, Start menu or taskbar.</p>';return ''},
  acts:function(){return canInstall()?[INSTALL]:[]}});
M.add({sec:'board',hidden:1,sect:'About',id:'app-shares',ver:function(){return clVer('files')},links:function(){return [wn('files')]},order:20,kind:'page',ic:'@IC_FILES@',t:'Files',w:'files shared with you bridge pages inbox upload',pal:false,
  st:function(){var n=document.getElementById('sharesn');return n&&!n.hidden&&n.textContent?{t:n.textContent,c:'need'}:null},
  line:{t:'Built into Claude Control',c:'in'},
  h:'Files from sessions, and files you send.',
  facts:function(){var n=document.getElementById('sharesn');return [['New',n&&!n.hidden&&n.textContent?esc(n.textContent):'None']]},
  acts:[{t:'Open Files',pri:1,run:function(){A.shares()}}]});
/* Secrets (0.62.9): an app of its own beside Files, with its own version (board_secrets_app.py) */
M.add({sec:'board',hidden:1,sect:'About',id:'app-secrets',ver:function(){return clVer('secrets')},links:function(){return [wn('secrets')]},order:21,kind:'page',ic:'@IC_LOCK@',t:'Secrets',w:'secrets credentials password token key single-use vault bridge',pal:false,
  st:function(){var n=document.getElementById('secretsn');return n&&!n.hidden&&n.textContent?{t:n.textContent,c:'need'}:null},
  line:{t:'Built into Claude Control',c:'in'},
  h:'Single-use secrets, to and from sessions.',
  facts:function(){var n=document.getElementById('secretsn'),s=I('secrets');return [['Version',esc(s&&s.version?'v'+s.version:'…')],['Waiting for you',n&&!n.hidden&&n.textContent?esc(n.textContent):'None']]},
  acts:[{t:'Open Secrets',pri:1,run:function(){if(window.boardSecretsBadge)window.boardSecretsBadge.open();else location.href='/secrets/'}}]});
/* Claude Control for Android */
function andSettingsOk(){return H.kind==='android'&&!!(window.ClaudeControlAndroid&&window.ClaudeControlAndroid.openSettings)}
function andConnOk(){return H.kind==='android'&&!!(window.ClaudeControlAndroid&&window.ClaudeControlAndroid.openConnection)}
function andConn(){try{if(andConnOk()){window.ClaudeControlAndroid.openConnection();return}}catch(e){}}
function andSettings(){try{if(andSettingsOk()){window.ClaudeControlAndroid.openSettings();return}}catch(e){}M.open('settings')}
mkApp({key:'companion',id:'app-companion',order:30,ic:D.phone,t:'Claude Control for Android',show:function(){return H.kind!=='windows'},  /* 0.80.6: inside the Windows app the Android app is not offered at all */
  w:'android cc companion claude control companion cccc car android auto widgets usage notification apk',
  h:'Usage and Android Auto on your phone.',
  facts:function(){var c=I('companion'),sv=c&&c.source_version,o=offerFacts('companion').concat(stateFact(seenLine('companion','Claude Control for Android')));
    if(M.devOn()&&sv&&c.version&&newer(sv,c.version))o.push(['In this repo','v'+esc(sv)+'<small class="mnote">not published to app-releases yet</small>','warn']);return o},
  acts:function(){return detActs('companion',sheetAct())}});
/* Claude Control for Windows */
mkApp({key:'windows',id:'app-windows',order:40,ic:D.tray,t:'Claude Control for Windows',show:function(){return H.kind!=='android'},  /* and inside the Android app the Windows app is not offered */
  w:'windows desktop exe claude control tray usage notifications',
  h:'A Claude Control window with usage alerts.',
  facts:function(){return offerFacts('windows').concat(stateFact(H.kind==='windows'?'Running on this PC':seenLine('windows','Windows app')))},
  body:function(){return H.kind!=='windows'&&WREL&&stOf('windows')==='unknown'?'<p class="mcl">Run it once. If Windows warns, choose <b>More info › Run anyway</b>.</p>':''},
  acts:function(){return detActs('windows')}});
/* 0.109.0: the update bar (board_updatebar.py) asks THIS logic, never its own: inside the Android or the Windows app, the offered build
   when it is newer than the one installed (stOf), with the same download the app's page offers */
window.boardUpdates={ask:ask,page:function(k){return 'app-'+k},
  offer:function(){var k=H.kind==='android'?'companion':H.kind==='windows'?'windows':'';if(!k||stOf(k)!=='outdated')return null;var h=hrefOf(k);if(!h)return null;
    return {key:k,page:'app-'+k,name:'Claude Control for '+(k==='companion'?'Android':'Windows'),version:latestOf(k),href:h}}};
/* Tunnel Control and RBV Control: the board cannot see them installed (an ssh exec leaves no trace) until Claude Control
   for Windows reports them (POST /api/control/apps/report); RBV Control's tunnel, though, is visible while it is up */
function tunState(){var x=I('tunnel');if(!info||!x)return '';var s=x.status||{},v=s.version?' · '+s.version:'';
  if(s.state==='running')return 'Running on '+(s.device||'the laptop')+' now'+v;return seenLine('tunnel','Windows app')}
function rbvState(){var x=I('rbv');if(!info||!x)return '';var s=x.status||{},v=s.version?' · '+s.version:'';
  if(s.state==='running')return 'Running on the laptop now'+v+(s.tunnel===false?': its tunnel to @@HOST@@ is not up':': its tunnel to @@HOST@@ is up');
  if(s.state==='installed'&&!s.reported)return 'Its tunnel was last up '+ago(s.seen);return seenLine('rbv','Windows app')}
mkApp({key:'tunnel',id:'app-tunnel',order:50,ic:D.tunnel,t:'Tunnel Control',w:'tunnel ssh forwards rojo studio mcp windows download exe',
  h:'Keeps your SSH forwards to @@HOST@@ up.',
  facts:function(){return offerFacts('tunnel').concat(stateFact(tunState()),[['Updates','From @@HOST@@: Help › Check for updates']])},
  acts:function(){return detActs('tunnel')}});
mkApp({key:'rbv',id:'app-rbv',order:60,ic:D.rbv,t:'RBV Control',w:'rbv remote browser view laptop browser tray download exe',
  h:'Claude uses your laptop browser, asking first.',
  facts:function(){return offerFacts('rbv').concat(stateFact(rbvState()),[['Updates','From @@HOST@@: Settings › Updates']])},
  acts:function(){return detActs('rbv')}});

/* ---------- What's new (0.57.0, board_changelog.py): each app page has a "What's new" row (its newest version and
   title, from /api/control/apps' changelog_latest) that opens the app's changelog: every version newest first, with its
   date, title and notes, ten at a time. About has "Changelog: all apps", every entry tagged with its app. Where the
   board knows the version a device has (the Windows app, Claude Control for Android, Tunnel and RBV Control as reported), the
   entries newer than it are marked: "New since your <ver>" ---------- */
var CLAPPS=[['claude_control','Claude Control','app-cc',IC.cc],['files','Files','app-shares','@IC_FILES@'],['secrets','Secrets','app-secrets','@IC_LOCK@'],['companion','Claude Control for Android','app-companion',D.phone],
  ['windows','Claude Control for Windows','app-cc',D.tray],['tunnel','Tunnel Control','app-tunnel',D.tunnel],['rbv','RBV Control','app-rbv',D.rbv]];
var CL=null,clErr='',clAsked=0,SHOWN={};
function askCl(force){if(!force&&(CL||Date.now()-clAsked<15000))return;clAsked=Date.now();
  fetch('/api/control/apps/changelog?app=all',{cache:'no-store',headers:{'X-Board':'1'},credentials:'same-origin'}).then(function(r){return r.ok?r.json():null})
    .then(function(j){if(j&&j.apps){CL=j.apps;clErr=''}else clErr='The changelog could not be loaded.';M.redraw()}).catch(function(){clErr='The changelog could not be loaded.';M.redraw()})}
document.addEventListener('board:menu-open',function(){askCl(!!CL&&Date.now()-clAsked>60000)});  /* the What's new rows count what is new to you */
var MON=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
/* a changelog date is a calendar day (YYYY-MM-DD) as written where it was released (Europe/London): shown as it is, never shifted */
function day(d){var m=/^(\d{4})-(\d\d)-(\d\d)$/.exec(d||'');return m?(+m[3])+' '+MON[+m[2]-1]+' '+m[1]:''}
/* the version this board knows a device has, or '' */
function have(app){var x=I(app),s=x&&x.status||{};
  if(app==='windows')return H.kind==='windows'?(H.winVersion||''):(s.version||'');
  if(app==='companion')return H.kind==='android'?(H.andVersion||''):'';
  if(app==='tunnel'||app==='rbv')return naWin()?'': (s.state==='installed'||s.state==='outdated'||s.state==='running')&&s.version?s.version:'';
  return ''}
/* is entry version v newer than the installed one? "0.4" (all the Companion says) covers 0.4.x: never a false New */
function isNew(v,inst){if(!inst)return false;var a=vnum(inst),b=vnum(v);if(a.length<b.length&&a.every(function(n,i){return n===b[i]}))return false;return newer(v,inst)}
function newCount(app){var c=CL&&CL[app],h=have(app);return c&&h?c.entries.filter(function(e){return isNew(e.version,h)}).length:0}
function wn(app,label){var x=I(app),l=x&&x.changelog_latest,n=newCount(app);
  return {id:'cl-'+app,t:label||'What’s new',sub:l?'v'+l.version+' · '+l.title:info?'No changelog published yet':'…',st:n?{t:String(n),c:'need'}:null}}
function entry(e,app,inst,tag){var nw=isNew(e.version,inst);
  return '<li class="mcle'+(nw?' new':'')+'"><div class="mclh">'+(tag?'<span class="mcla">'+esc(tag)+'</span>':'')+'<span class="mclv">v'+esc(e.version)+'</span>'+
    (e.date?'<span class="mcld">'+esc(day(e.date))+'</span>':'')+(nw?'<span class="mclp">New</span>':'')+(e.server_only?'<span class="mclp srv" title="Changed on @@HOST@@ only: there was no app update">Server only</span>':'')+'</div>'+
    '<b class="mclt">'+esc(e.title)+'</b>'+(e.notes&&e.notes.length?'<ul class="mcln">'+e.notes.map(function(n){return '<li>'+esc(n)+'</li>'}).join('')+'</ul>':'')+'</li>'}
function banner(t){return '<p class="mclb" role="note">'+'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="'+IC.spark+'"/></svg>'+t+'</p>'}
function more(id,total){var n=SHOWN[id]||10;return total>n?[{t:'Show older ('+(total-n)+')',keep:1,run:function(){SHOWN[id]=n+10}}]:[]}
function clBody(app){if(!CL)return '<p class="mclq">'+(clErr?esc(clErr):'Loading…')+'</p>';var c=CL[app];if(!c)return '<p class="mclq">No changelog.</p>';
  var o='',inst=have(app),n=newCount(app),L=c.entries||[];
  if(n)o+=banner('<span><b>New since your v'+esc(inst)+'</b>: '+n+' '+(n===1?'version':'versions')+', marked New below.</span>');
  if(!L.length){o+='<p class="mclq">'+esc(c.problem||'No changelog published yet.')+'</p>';
    if(c.release_notes)o+='<h4 class="mh4">Release notes · v'+esc(c.release_notes.version)+'</h4><p class="mdd">'+esc(c.release_notes.notes)+'</p>';return o}
  return o+'<ol class="mcls">'+L.slice(0,SHOWN['cl-'+app]||10).map(function(e){return entry(e,app,inst)}).join('')+'</ol>'}
CLAPPS.forEach(function(a){var id='cl-'+a[0];
  M.add({sec:'apps',id:id,order:99,kind:'page',hidden:1,pal:false,ic:IC.spark,t:a[1]+': what’s new',sect:'What’s new',
    hero:function(){var l=(I(a[0])||{}).changelog_latest;return '<span class="mbig">'+svg(a[3])+'</span><div class="mdt"><b>'+esc(a[1])+'</b><span>'+(l?'Latest: v'+esc(l.version):'What’s new')+'</span></div>'},
    body:function(){return clBody(a[0])},acts:function(){var c=CL&&CL[a[0]];return c?more(id,(c.entries||[]).length):[]},
    after:function(row,pg){if(pg)askCl()}})});
function svg(d){return '<svg viewBox="0 0 24 24" aria-hidden="true">'+(d.charAt(0)==='<'?d:'<path d="'+d+'"/>')+'</svg>'}
M.aboutLink(function(){return wn('claude_control')});

/* ---------- Settings, the owner's part (0.63.0): Alerts (a switch whose state comes from the push subscription, so it is asked for), the
   Android app's own settings, and the tools and developer rows. All of them are groups of the one Settings page ---------- */
function P(o){o.parent='settings';if(o.pal===undefined)o.pal=false;M.add(o)}
/* ---------- 1.6.0: the app's own settings, rendered here (Android: window.ClaudeControlAndroid.getSettings/setSetting; Windows:
   window.claudeControlWindows.getSettings/setSetting, which answer asynchronously). One adapter for both. The page asks only in the MAIN frame, and
   Android's setters also need window.__ccSettingsKey, which the app hands to the main frame alone, so a sandboxed or foreign frame cannot change anything.
   Voice, reading speed and "send straight after dictating" stay the page's own settings (board-voice-*): they are copied to the app so the car reads the same. ---------- */
var AS={s:null,ed:false,synced:false,
  br:function(){if(window!==window.top)return null;
    if(H.kind==='android'){var b=window.ClaudeControlAndroid;return b&&typeof b.getSettings==='function'&&typeof b.setSetting==='function'?b:null}
    if(H.kind==='windows'){var w=window.claudeControlWindows;return w&&typeof w.getSettings==='function'&&typeof w.setSetting==='function'?w:null}
    return null},
  has:function(){return !!AS.br()},
  ok:function(){return !!(AS.br()&&AS.s)},
  call:function(k,v){var b=AS.br();if(!b)return Promise.resolve('no bridge');
    try{return Promise.resolve(H.kind==='android'?b.setSetting(k,String(v),window.__ccSettingsKey||''):b.setSetting(k,String(v)))}catch(e){return Promise.resolve('error')}},
  load:function(){var b=AS.br();if(!b)return;
    try{var gs=function(){return H.kind==='android'?Promise.resolve().then(function(){return b.getSettings(window.__ccSettingsKey||'')}).catch(function(){return b.getSettings()}):Promise.resolve(b.getSettings())};gs().then(function(x){var o=typeof x==='string'?JSON.parse(x):x;if(o&&o.platform===(H.kind==='android'?'android':'windows')){AS.s=o;AS.sync();M.redraw()}}).catch(function(){})}catch(e){}},
  set:function(k,v){if(!AS.ok())return;var old=AS.s[k];AS.s[k]=v;M.redraw();
    AS.call(k,v).then(function(r){if(r!=='ok'){AS.s[k]=old;toast(r==='refused'?'The app refused that change':'Not changed: '+r);M.redraw()}else if(H.kind==='windows')AS.load()})},
  mirror:function(k,v){var m={name:'voice',speed:'speed',send:'auto_send'}[k];if(!m||!AS.ok())return;AS.call(m,m==='auto_send'?String(v)==='1':v)},
  /* the first time: a voice setting the page never set takes what the phone already had; one it did set goes to the phone */
  sync:function(){if(AS.synced||H.kind!=='android'||!vhas()||!AS.s)return;AS.synced=true;var c=ctl(),NONE='\u0000',s=AS.s;
    [['name','voice',function(v){return v},function(v){return v}],['speed','speed',function(v){return String(v)},function(v){return +v}],['send','auto_send',function(v){return v?'1':'0'},function(v){return v==='1'}]].forEach(function(m){
      var w=c.pref(m[0],NONE);if(w===NONE){c.setPref(m[0],m[2](s[m[1]]))}else if(String(m[3](w))!==String(s[m[1]]))AS.call(m[1],m[3](w))})}};
M.as=AS;
document.addEventListener('board:menu-open',function(){AS.load()});
window.addEventListener('cc-android-settings',function(){AS.load()});
var AL={on:false,busy:false,note:'',dis:false},alTxt='';
/* Alerts is a proper switch row: its state is the second line (on / off / why it cannot be on) */
function alState(){if(AL.busy)return {t:'Checking…'};
  if(AL.note==='blocked')return {t:'Blocked: allow notifications for this site in the browser’s settings',c:'warn'};
  if(AL.note==='not here')return {t:'Not supported in this browser',c:'warn'};
  if(AL.note==='failed')return {t:'Could not switch on: try again',c:'warn'};
  return AL.on?{t:'On for this device',c:'ok'}:{t:'Off: when a session needs you'}}
var alBtn={get textContent(){return alTxt},set textContent(t){alTxt=t;AL.busy=t==='Alerts…';var m=/Alerts: (on|off|blocked|failed|not here)/.exec(t);
    if(m){AL.on=m[1]==='on';AL.note={blocked:'blocked',failed:'failed','not here':'not here'}[m[1]]||''}M.redraw()},
  get disabled(){return AL.dis},set disabled(v){AL.dis=!!v;M.redraw()}};
var alAsked=false;document.addEventListener('board:menu-open',function(){alAsked=false});
/* inside Claude Control for Windows or Android the app sends its own notifications: no Web Push switch, one line instead */
var WINAPP=H.kind==='windows'||H.kind==='android';
function PD(o){o.parent='settings';if(o.pal===undefined)o.pal=false;M.add(o)}
function PC(o){o.parent='connection';o.pal=false;M.add(o)}  /* 0.127.0: Connection is a page under Account (app only), not a group in Settings */
PD({sec:'alerts',id:'alerts-and',order:55,ic:D.bell,t:'Alerts',sub:{t:'Android notifications, sent by the app',c:'ok'},show:function(){return H.kind==='android'&&!AS.has()},
  acts:[{label:'Alerts: set in the Android app (App settings › Alert me)',run:andSettings}]});
PD({sec:'alerts',id:'alerts-win',order:55,ic:D.bell,t:'Alerts',sub:{t:'Windows notifications, sent by the app',c:'ok'},show:function(){return H.kind==='windows'&&!AS.has()},
  acts:[{label:'Alerts: sent by the Windows app',run:function(){toast('Sent by the Windows app')}}]});
P({dv:1,sec:'alerts',id:'alerts',order:55,kind:'switch',show:function(){return !WINAPP},ic:D.bell,t:'Alerts',pt:'Menu: Alerts on this device',pal:true,w:'alerts push notification phone',h:'Notify me when a session needs me',
  sub:alState,on:function(){return AL.on},disabled:function(){return AL.dis||AL.busy},
  toggle:function(){var V=window.boardView;if(V&&V.alerts){V.alerts(alBtn,true);setTimeout(function(){if(alTxt&&alTxt!=='Alerts…')toast(alTxt)},1500)}},
  after:function(){var V=window.boardView;if(!WINAPP&&!alAsked&&V&&V.alerts){alAsked=true;V.alerts(alBtn,false)}}});

/* the app's own rows, drawn from AS.s (only when the app answered getSettings); each one is a normal switch, row or stepper of the one Settings page */
function micSt(){var s=AS.s;if(!s)return 'unset';return s.mic_state||(s.mic_granted?'granted':'denied')}
function asOn(w){return function(){return AS.ok()&&(!w||w())}}
function asw(o){PD({sec:o.sec,id:o.id,order:o.order,kind:'switch',ic:o.ic,t:o.t,sub:o.sub?{t:o.sub}:null,show:asOn(o.when),on:function(){return !!AS.s[o.key]},toggle:function(){AS.set(o.key,!AS.s[o.key])}})}
var isAnd=function(){return H.kind==='android'},isWin=function(){return H.kind==='windows'};
/* Connection: where this app is linked, who it is signed in as, the address, sign out */
M.add({sec:'account',id:'connection',order:6,kind:'page',ic:D.phone,t:'Connection',pt:'Menu: Connection',pal:true,w:'connection address linked signed in sign out phone server url',h:'The server this app uses and who it is signed in as',sect:'Connection',groups:1,nohero:1,sets:[['conn','']],show:asOn(function(){return !andConnOk()})});
/* the Android app has its own Connection screen, which also works while the server is asleep: open that one, not a second copy */
M.add({sec:'account',id:'connection-app',order:6,ic:D.phone,t:'Connection',w:'connection address linked signed in sign out phone server url tailscale',h:'The server, how this phone reaches it, and signing in',show:andConnOk,acts:[{label:'Connection',run:andConn}]});
PC({sec:'conn',id:'as-link',order:10,kind:'info',ic:D.phone,get t(){return AS.s&&AS.s.signed_in?'Connected and signed in':'Connected, not signed in'},show:asOn(),
  sub:function(){var s=AS.s||{};return {t:s.board_host+(s.signed_in&&s.device_name?' · '+s.device_name:''),c:s.signed_in?'ok':'warn'}}});
PC({sec:'conn',id:'conn-ts',order:10,ic:D.phone,t:'Built-in Tailscale',sub:{t:'Reach the server without the Tailscale app'},w:'built-in tailscale sign in vpn',show:function(){return andConnOk()},acts:[{label:'Built-in Tailscale: switch it on and sign in',run:andConn}]});
PC({sec:'conn',id:'as-url',order:20,kind:'field',ic:IC.set,t:'Claude Control address',show:asOn(function(){return isAnd()||(isWin()&&!!AS.s.board_url)}),sub:{t:'Where the app finds the server'},value:function(){return AS.s?AS.s.board_url:''},st:null,
  editing:function(){return AS.ed},edit:function(on){AS.ed=!!on;M.redraw()},
  save:function(v){var b=AS.br();if(!b)return;
    var done=function(r){if(r==='asked'){AS.ed=false;toast('Confirm the change in the window that opened');M.redraw()}else if(r==='ok'){AS.ed=false;M.redraw()}else toast(r==='refused'?'The app refused that change':r)};
    if(H.kind==='windows'){AS.call('board_url',v).then(done);return}
    var r;try{r=b.setBoardUrl(String(v),window.__ccSettingsKey||'')}catch(e){r='error'}
    done(r)}});
PC({sec:'conn',id:'as-out',order:30,ic:IC.x,t:'Sign out of this phone',sub:{t:'You will sign in again here'},show:asOn(function(){return isAnd()&&AS.s.signed_in}),
  acts:[{label:'Sign out of this phone',keep:1,run:function(){var b=AS.br(),r;try{r=b.signOut(window.__ccSettingsKey||'')}catch(e){r='error'}if(r==='asked')toast('Confirm in the window that opened');else toast(r==='refused'?'The app refused that':r)}}]});
/* Notifications */
PD({sec:'alerts',id:'as-perm',order:51,ic:D.bell,t:'Allow notifications',sub:{t:'Off for this app in Android',c:'warn'},show:asOn(function(){return isAnd()&&!AS.s.notifications_allowed}),
  acts:[{label:'Allow notifications',keep:1,run:function(){var b=AS.br();try{b.requestPermission('notifications',window.__ccSettingsKey||'')}catch(e){}}}]});
asw({sec:'alerts',id:'as-needs',order:52,ic:D.bell,t:'Alert me when a session needs you',sub:'A notification from the app',key:'needs_alerts'});
asw({sec:'alerts',id:'as-unotify',order:53,ic:IC.sound,t:'Show usage in a notification',sub:'Kept in the notification shade',key:'usage_notify',when:isAnd});
asw({sec:'alerts',id:'as-ualerts',order:54,ic:D.usage,t:'Alert me at 70% and 90%',sub:'Once per limit window',key:'usage_alerts'});
asw({sec:'alerts',id:'as-ufast',order:56,ic:D.usage,t:'Check usage every minute',sub:'Otherwise alerts can be 15 min late',key:'usage_fast',when:isAnd});
asw({sec:'alerts',id:'as-buzz',order:62,ic:IC.buzz,t:'Buzz when agents finish',sub:'Or when one needs you',key:'agent_haptics',when:isAnd});
/* Quiet hours (Windows): on = 22:00 to 07:00, then the two times */
function qOn(){return !!(AS.s&&AS.s.quiet_start&&AS.s.quiet_end)}
function qStep(key){return function(){var t=(AS.s&&AS.s[key])||'22:00',h=+t.slice(0,2);return [{t:'−',label:'One hour earlier',keep:1,run:function(){AS.set(key,('0'+((h+23)%24)).slice(-2)+t.slice(2))}},{t:t,cls:'num',label:key==='quiet_start'?'Quiet from':'Quiet until',keep:1,run:function(){}},{t:'+',label:'One hour later',keep:1,run:function(){AS.set(key,('0'+((h+1)%24)).slice(-2)+t.slice(2))}}]}}
PD({sec:'alerts',id:'as-quiet',order:57,kind:'switch',ic:D.bell,t:'Quiet hours',sub:{t:'No alerts about sessions or limits'},show:asOn(isWin),on:qOn,toggle:function(){AS.set('quiet_start',qOn()?'':'22:00')}});
PD({sec:'alerts',id:'as-qs',order:58,kind:'step',ic:D.bell,t:'Quiet from',sub:{t:'Every day, London time'},show:asOn(function(){return isWin()&&qOn()}),acts:qStep('quiet_start')});
PD({sec:'alerts',id:'as-qe',order:59,kind:'step',ic:D.bell,t:'Quiet until',sub:{t:'Every day, London time'},show:asOn(function(){return isWin()&&qOn()}),acts:qStep('quiet_end')});
/* Voice: the microphone (the reader, speed and sending are the page's own rows above) */
PD({sec:'voice',id:'as-mic',order:80,kind:'switch',ic:D.mic,t:'Microphone',w:'microphone mic dictation permission allow',show:asOn(isAnd),
  sub:function(){var m=micSt();return m==='granted'?{t:'Allowed: dictation works',c:'ok'}:m==='denied'?{t:'Off in Android: tap to change it there',c:'warn'}:{t:'Not set yet: dictation needs it'}},
  on:function(){return micSt()==='granted'},btn:function(){return micSt()==='unset'},btnLabel:'Allow',
  toggle:function(){var b=AS.br();try{b.requestPermission('mic',window.__ccSettingsKey||'')}catch(e){}}});
/* This app: the car, the agents chip, widgets (Android); the window and start-up (Windows) */
asw({sec:'app',id:'as-car',order:10,ic:D.flow,t:'Moving pictures in the car',sub:'A turning ring and a blink',key:'car_motion',when:isAnd});
asw({sec:'app',id:'as-chip',order:12,ic:D.focus,t:'“Agents working” chip',sub:'A small count over the page',key:'agent_chip',when:isAnd});
asw({sec:'app',id:'as-tray',order:10,ic:D.tray,t:'Closing the window keeps it in the tray',sub:'Off: closing the window quits',key:'close_to_tray',when:isWin});
asw({sec:'app',id:'as-start',order:12,ic:D.power,t:'Start with Windows',sub:'Opens in the tray when you sign in',key:'start_with_windows',when:isWin});
asw({sec:'app',id:'as-ontop',order:14,ic:D.tray,t:'Keep pop-out windows on top',sub:'They stay in front of other windows',key:'wall_on_top',when:function(){return isWin()&&typeof AS.s.wall_on_top==='boolean'}});
/* the native Android settings (the shell adds ClaudeControlAndroid.openSettings): only offered where it exists (an app older than 1.6.0) */
PD({sec:'app',id:'t-andset',order:10,ic:D.phone,t:'App options',sub:{t:'Link to @@HOST@@, usage, alerts, the car'},w:'android app options settings link usage notification widgets car',show:function(){return andSettingsOk()&&!AS.has()},acts:[{label:'Claude Control for Android: link to @@HOST@@, usage, alerts, the car',run:andSettings}]});
PD({sec:'app',id:'t-andconn',order:11,ic:D.phone,t:'Built-in Tailscale',sub:{t:'Reach the server without the Tailscale app'},w:'android connection built-in tailscale sign in vpn link',show:function(){return andConnOk()&&!AS.has()},acts:[{label:'Built-in Tailscale: switch it on and sign in',run:andConn}]});
PD({sec:'app',id:'t-wintray',order:10,ic:D.tray,t:'Tray options',sub:{t:'Close to tray, start with Windows, quiet hours'},w:'windows tray close to tray start with windows quiet hours',show:function(){return H.kind==='windows'&&!AS.has()},
  acts:[{label:'Tray options: right-click the Claude Control tray icon, then More',run:function(){toast('Right-click the Claude Control icon in the notification area, then More')}}]});

/* ---------- the Board group, and the Tools / Developer groups of Settings ---------- */
function ctl(){return window.boardControl||null}
function narrow(w){return !!(window.matchMedia&&matchMedia('(max-width:'+(w||520)+'px)').matches)}
/* 0.107.0: a phone (<= 400 px) has no room for Open and New project in the header; they are the first rows here (same actions) */
M.add({sec:'board',id:'t-openses',order:1,pal:false,ic:'@IC_OPEN@',t:'Open a session',show:function(){var c=ctl();return !!(c&&c.openPicker&&narrow())},acts:[{label:'Open any project\u2019s session',run:function(){ctl().openPicker()}}]});
M.add({sec:'board',id:'t-newproj',order:2,pal:false,ic:'@IC_NEWTERM@',t:'New project',show:function(){var c=ctl();return !!(c&&c.newProject&&narrow())},acts:[{label:'New project',run:function(){ctl().newProject()}}]});
M.add({sec:'board',id:'t-questions',order:3,pal:false,ic:'M9.5 9a2.6 2.6 0 1 1 3.6 2.4c-.8.4-1.1.9-1.1 1.6M12 17h.01M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z',t:'Questions waiting for you',show:function(){var n=window.boardNeeds;return !!(n&&n.count&&n.count()&&narrow(300))},acts:[{label:'Questions sessions asked you',run:function(){window.boardNeeds.open()}}]});
M.add({sec:'board',id:'go-files',order:20,pal:false,ic:'@IC_FILES@',t:'Files',w:'files shared with you bridge pages inbox upload',st:function(){var n=document.getElementById('sharesn');return n&&!n.hidden&&n.textContent?{t:n.textContent,c:'need'}:null},acts:[{run:function(){A.shares()}}]});
M.add({sec:'board',id:'go-secrets',order:21,pal:false,ic:'@IC_LOCK@',t:'Secrets',w:'secrets credentials password token key single-use vault',st:function(){var n=document.getElementById('secretsn');return n&&!n.hidden&&n.textContent?{t:n.textContent,c:'need'}:null},acts:[{run:function(){if(window.boardSecretsBadge)window.boardSecretsBadge.open();else location.href='/secrets/'}}]});
M.add({sec:'board',id:'t-search',order:10,ic:D.search,t:'Search',kbd:'Ctrl K',pal:false,acts:[{label:'Search sessions and commands',run:function(){window.boardPalette.open()}}]});
M.add({sec:'board',id:'t-focus',order:40,ic:D.focus,t:'Focus mode',kbd:'F',pal:false,acts:[{run:function(){window.boardFocus.open()}}]});
M.add({sec:'board',id:'t-usage',order:30,ic:D.usage,t:'Usage details',pal:false,show:function(){return !!window.boardUsage},acts:[{run:function(){window.boardUsage.open()}}]});
M.add({sec:'board',id:'t-dictate',order:50,pal:false,ic:D.mic,t:'Dictate to a session',show:function(){return !!ctl()},acts:[{run:function(){window.boardFocus.open(null,false,true)}}]});
M.add({sec:'board',id:'t-end',order:60,pal:false,ic:D.power,t:'End idle sessions…',show:function(){var c=ctl();return !!(c&&c.endIdle)},acts:[{run:function(){ctl().endIdle()}}]});
/* the terminal voice menu's settings, here too: the same prefs (board-voice-*) the terminal's voice menu reads and writes */
function vp(k,d){var c=ctl();return c&&c.pref?c.pref(k,d):d}
function vset(k,v){var c=ctl();if(c&&c.setPref)c.setPref(k,v);try{AS.mirror(k,v)}catch(e){}M.redraw()}
function vhas(){var c=ctl();return !!(c&&c.setPref&&c.pref)}
P({sec:'voice',id:'v-name',order:20,kind:'step',ic:D.mic,t:'Reader',show:vhas,acts:function(){var c=ctl(),o=c.names&&c.order?c.order:[],v=vp('name','af_heart'),i=o.indexOf(v);
  function mv(d){return function(){if(o.length)vset('name',o[(i+d+o.length)%o.length])}}
  return [{t:'‹',label:'Previous reader',keep:1,run:mv(-1)},{t:(c.names&&c.names[v])||v,cls:'num',label:'Reader',keep:1,run:mv(1)},{t:'›',label:'Next reader',keep:1,run:mv(1)}]}});
P({sec:'voice',id:'v-speed',order:30,kind:'step',ic:D.mic,t:'Reading speed',show:vhas,acts:function(){var sp=+vp('speed','1');
  function ch(d){return function(){vset('speed',Math.max(0.7,Math.min(1.6,Math.round((+vp('speed','1')+d)*10)/10)))}}
  return [{t:'−',label:'Slower',keep:1,run:ch(-.1)},{t:sp.toFixed(1)+'×',cls:'num',label:'Speed',keep:1,run:function(){}},{t:'+',label:'Faster',keep:1,run:ch(.1)}]}});
P({sec:'voice',id:'v-send',order:40,kind:'switch',ic:D.mic,t:'Send straight after dictating',sub:{t:'Off: check the text first'},show:vhas,on:function(){return vp('send','0')==='1'},toggle:function(){vset('send',vp('send','0')==='1'?'0':'1')}});
P({sec:'voice',id:'v-barge',order:50,kind:'switch',ic:D.flow,t:'Interrupt by voice',sub:{t:'Conversation: talking over a reply stops it'},show:vhas,on:function(){return vp('flow-barge','off')==='on'},toggle:function(){vset('flow-barge',vp('flow-barge','off')==='on'?'off':'on')}});
P({sec:'voice',id:'v-car',order:60,kind:'switch',ic:D.flow,t:'In the car',sub:{t:'Conversation: replies play through the car speakers'},show:vhas,on:function(){return vp('flow-car','off')==='on'},
  toggle:function(){var on=vp('flow-car','off')!=='on';if(window.boardFlow&&window.boardFlow.car){window.boardFlow.car(on);M.redraw()}else vset('flow-car',on?'on':'off')}});
P({sec:'voice',id:'v-prog',order:70,kind:'switch',ic:D.flow,t:'Spoken progress lines',sub:{t:'Conversation: short updates while Claude works'},show:vhas,on:function(){return vp('flow-progress','normal')!=='quiet'},toggle:function(){vset('flow-progress',vp('flow-progress','normal')==='quiet'?'normal':'quiet')}});
/* 0.108.0: the Conversation Flow tests and Reload live on the Developer page, which exists only once unlocked (About, ten taps on Build) */
(window.boardDevActs=window.boardDevActs||[]).push(function(){return {t:'Conversation Flow tests',href:'/flow-test',blank:1}},function(){return {t:'Reload Claude Control',keep:1,run:function(){location.reload()}}});
/* the palette: the app actions that had no command of their own */
(window.boardCommands=window.boardCommands||[]).push(function(){return canInstall()?{ic:'mnu-inst',d:D.inst,t:'Install Claude Control on this device',h:'its own window and a home-screen or taskbar shortcut',run:function(){window.boardInstall.go()},w:'install app pwa'}:null});
(window.boardCommands=window.boardCommands||[]).push(function(){return !M.devOn()?null:{ic:'mnu-flow',d:D.flow,t:'Open the Conversation Flow tests',h:'a page of its own',run:function(){window.open('/flow-test','_blank','noopener')},w:'flow test'}});
})();
</script>"""
OWNER_JS = board_icons.apply(OWNER_JS)
