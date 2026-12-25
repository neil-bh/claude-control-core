# Claude Control for Windows

Claude Control in a window, and your usage in the Windows notification area as two numbers (5-hour and weekly, like
[claude-usage-widget](https://github.com/SlavomirDurej/claude-usage-widget); Claude has no monthly limit): one exe,
no PowerShell. Go + Wails v3
(WebView2), the same stack as Tunnel Control and RBV Control. Installs per the family contract,
`docs/specs/windows-app-install.md`.

| | |
|---|---|
| `tools/build` | cross-compile `build/out/ClaudeControl.exe` on the server (version from `VERSION`, commit linked in) |
| `tools/publish` | build, then hand it to the board (`~/.local/share/claude-board/windows/`, previous build kept, `CHANGELOG.json` copied beside it as `changelog.json`); `--github` also publishes it to [app-releases](https://github.com/owner/app-releases) (`apps/claude-control-windows/`), where the app updates from first |
| `CHANGELOG.json` | what changed in each version, for Claude Control's "What's new" (`docs/specs/app-changelog.md`): add an entry with every `VERSION` bump |
| `tools/test` | Go vet + unit tests + a Windows cross-compile (run by `tools/selftest`) |
| `internal/` | the pure parts, tested on Linux: `icon` (the two tray icons), `usage` (readings, tooltips, alerts), `install` (paths, registry values, uninstall plan, swap, downgrade check), `oldtray` (every remnant of the PowerShell tray), `update`, `settings` (incl. the on-screen check), `report` (what to send, when), `board` (the HTTP client) |
| `assets/` | `appicon.ico` and `appicon-256.png` are copies of the board's own app icon (`server/bin/pwa/favicon.ico`, `icon-256.png`), which `tools/make-brand` generates from `branding/claude-control-mark.svg`; a test fails if they drift |
| `main_windows.go` (start-up, window), `tray_windows.go`, `poll_windows.go`, `window_windows.go`, `winsys_windows.go`, `uninstall_windows.go`, `shim.go` | the app: window, tray, polling, update, report; Windows plumbing; the page script |

Board side: `server/bin/board_windows.py` (`/api/windows/latest.json`, `/api/windows/ClaudeControl.exe`, owner only).

## Command line

`ClaudeControl.exe [-tray] [-board URL] [-portable] [-force] [-uninstall [-quiet] [-purge]]`. `-tray` starts hidden
(what Start with Windows uses). `-force` lets an older download replace a newer install (otherwise it says so and
starts the installed one). `-portable` (or `CLAUDE_CONTROL_PORTABLE=1`) runs without installing. Settings:
`%APPDATA%\Claude Control\settings.json` (`board` changes the address; `quiet_hours` `{"start":"22:00","end":"07:00"}` holds toasts back); log and WebView2 data:
`%LOCALAPPDATA%\Claude Control\`.

## What it does on its own

- **Two tray icons**: the 5-hour % (blue under 70%) and the weekly % (violet under 70%), both amber from 70%, red
  from 90%, grey when the reading is old or Claude Control is out of reach (with a dash when there is no number);
  "!!" at 100%. Each has its own tooltip (its %, reset time in Europe/London and how long until then); left-click
  raises the window, right-click gives the same menu on both. Previews: `CCW_PREVIEW_DIR=dir go test ./internal/icon`.
- **User agent**: WebView2's user agent ends `ClaudeControlWindows/<version>`, so Claude Control's menu knows it is
  inside the app.
- **Installed apps**: the HKCU Uninstall entries of Tunnel Control and RBV Control are read every 5 minutes and when
  the window is shown; Claude Control gets `POST /api/control/apps/report` when anything changed, and everything again
  at least every 6 hours.
- **Clean-up**: the old PowerShell tray is removed at start-up: its folders under `%LOCALAPPDATA%`, its Start menu and
  Startup shortcuts, a taskbar pin or desktop shortcut named "Claude Control Tray", the same names under
  `%ProgramData%`, HKCU Run values and scheduled tasks that start `ClaudeControlTray.ps1/.vbs`, and a running copy.
  Everything removed is logged with its full path (`%LOCALAPPDATA%\Claude Control\claudecontrol.log`).
- **Sign-in (1.4.0; only when the board's sign-in is on)**: the device token is kept sealed with Windows DPAPI
  (current user) in `%LOCALAPPDATA%\Claude Control\device.dpapi.json` (`internal/devtoken`); every call to the board
  sends it as `X-Board-Device`, and the window gets it as the `board_device` cookie (set from the page script, so it
  is not HttpOnly there; WebView2 stores its cookies encrypted itself). On 401 `device_required`, or when the window
  reaches `/signin`, a small sign-in window opens: the first device types the server's bootstrap code
  (`claude-control auth bootstrap`) and is shown the ten recovery codes once; later devices see a short code to
  approve from a signed-in device or on the server, and the app collects the token once. A 403 `stepup_required` on
  the app's own calls (for example the update download) asks for the 6-digit code, posts `/api/auth/stepup`, and
  retries once. The tray menu shows "Signed in on this PC" and "Sign out of Claude Control" (deletes the token), or
  "Sign in to Claude Control…". With sign-in off none of this appears. The authenticator itself is still set up in
  Claude Control's Settings, Security. Not tested on a real PC.

## Detached views (1.7.0)

The board's pop-out buttons (`.wpop`) call `window.open('/wall?view=orbits|office|tower|sessions|feed[&p=<project>]')`.
In the app that no longer goes to the default browser: the page script still posts it as `ccw:open:<url>`, and the
host (`window_windows.go`, `message`) asks `ClassifyWall` (`detach.go`) whether it is a same-origin board `/wall`
address (same scheme, host and port, no user-info, an exact `/wall` path, view and project names of plain characters
only). If so it opens a **window of its own** (`detach_windows.go`); everything else, and any failure to make the
window, goes to the default browser exactly as before. The shim's own safety rules are unchanged (only the board's
origin may ask, http/https/mailto only).

- **A real top-level window**: its own WebView2, no parent, its own taskbar button, title `Claude Control: Tower`
  (also Orbits, Office, Sessions, Live feed), the app icon. It shares the app's WebView2 profile, so the device
  sign-in cookie applies. Minimising, hiding or closing the main window does not touch it.
- **Full screen**: F11, or the small button that appears when the mouse moves (the board may bring its own button
  marked `data-ccw-fs`, or call `window.claudeControlWindows.fullscreen()`, or post `ccw:wall:fullscreen` /
  `ccw:wall:exitfs` / `ccw:wall:togglefs`). It fills the monitor the window is on (Wails: MonitorFromWindow); **Esc**
  leaves it. A double-click on the native title bar is Windows' own maximise (it cannot be intercepted without
  subclassing the window), so the button and F11 are the toggles.
- **In full screen** the mouse pointer hides after 3 idle seconds and returns on any movement, and the display and
  system are kept awake (`SetThreadExecutionState`, on one pinned OS thread) until the last full-screen view leaves
  full screen or closes.
- **Remembered per view** in `settings.json` under `walls` (key = view name: `tower`, `feed`, ...): normal bounds,
  monitor name, full-screen state, saved 2 s after a move or resize and on close and quit. On opening, a saved place
  whose title bar is still on a screen is kept (trimmed to that screen's work area); if the monitor has gone or the
  layout or scaling changed it is centred on the monitor it was on if that still exists, else on the primary one, at
  its saved size trimmed to fit, and full screen is kept (it fills whichever monitor it lands on). The rules are
  `internal/settings/wall.go`, unit-tested.
- **One window per view**: opening a view that is already open brings it to the front (minimised: restored) and, if
  the address names another project, loads that in it.
- **Tray menu, Detached views**: one "bring to front" and one "close" row per open view (up to 8; a ninth goes to
  the browser), "Close all detached views", and an **Always on top** check (applies to all, remembered as
  `wall_on_top`).
- **Quitting**: Quit in the tray closes everything, saving each place first. Closing the main window while any
  detached view is open always hides it to the tray (even with "Closing the window keeps it in the tray" off), so the
  views stay up; with none open that setting applies as before. If the board becomes reachable again after an
  outage, the views reload with the main window.
- **High DPI**: the app is per-monitor DPI aware (Wails manifest); positions are in the same device-independent units
  as the main window's.

Manual test (a second monitor or a TV; none of this can be tested on the server):

1. Open Claude Control, find a card with the pop-out button (Robot Tower, Live feed). Click it: a new window titled
   `Claude Control: Tower` appears with its own taskbar button and the app icon; your browser does not open.
2. Drag the Tower window to monitor 2, press F11: it fills monitor 2 only. Wait 3 s: the mouse pointer hides; move
   the mouse: it returns, with a small "Exit full screen (Esc)" button at the top right.
3. Pop out the Live feed. Drag it to monitor 1 and press Win+Right: it snaps to the right edge. (Also Win+Left, and
   drag to a screen edge.)
4. Minimise the main window, and click its X as well (it goes to the tray). Both detached windows stay up and keep
   updating. Work in another app on the left of monitor 1.
5. Tray, right-click either icon, Detached views: both listed. "Tower: bring to front" raises it; "Always on top"
   keeps the feed above other windows; "Feed: close" closes it; "Close all detached views" closes the rest.
6. With Tower full screen on monitor 2 and the monitor's sleep timer set to 1 minute (Settings, System, Power), leave
   the PC alone for 3 minutes: the screen stays on. Esc, wait: it may sleep again.
7. Pop out Tower again while it is open: the existing window is raised, no second one. Minimise Tower and pop it
   out again from the main window: the same window is restored.
8. Quit from the tray and start the app again; open Tower and Live feed: Tower is back full screen on monitor 2, the
   feed snapped on the right of monitor 1, in the same places.
9. Quit, unplug monitor 2 (or disconnect the TV), start again, open Tower: it opens full screen on monitor 1 (or
   centred, if it was not full screen). Plug monitor 2 back in and change its scaling to 150%: the feed still opens
   on screen and usable.
10. Pop-out of something that is not a wall page (a link to another site) still opens the default browser.

Check in the log (`%LOCALAPPDATA%\Claude Control\claudecontrol.log`): `detached view tower opened at ...`.

## Trying it on Windows (none of this can be tested on the server)

1. Download from Claude Control (`/api/windows/ClaudeControl.exe`) and run it. SmartScreen will warn (unsigned):
   More info, Run anyway. It should copy itself to `%LOCALAPPDATA%\Programs\Claude Control`, start from there, and
   say it is installed. The PowerShell tray should vanish, with a notification listing what was removed.
2. The window shows "Connecting…" then Claude Control. Its title bar and taskbar button show its orange app icon
   (the same as the web app had), not a generic one. Click a link to another site: it opens in your browser. The
   the menu should recognise the app (its Windows row says this app is the one in use).
3. Two tray icons, weekly then 5-hour, each a coloured square with a number: check they read at your scaling
   (Settings, Display, 100/125/150/200%) on a light and a dark taskbar (Settings, Personalisation, Colours). Hover
   each: its own tooltip with the reset time. Right-click either: the same menu; left-click: the window.
4. Installed apps: install Tunnel Control while this runs; within 5 minutes (or on opening the window) Claude Control's
   menu shows it as installed.
5. Close the window: it stays in the tray. Quit from the menu; start again from Start, One Development.
6. Window position: move the window to a second monitor, quit, unplug that monitor, start again: it opens centred
   on the remaining screen. Same if the monitor goes while the window is hidden in the tray.
7. Downgrade: with 1.1.0 installed and running, run a downloaded 1.0.0: 1.1.0 puts itself back and says "Claude
   Control 1.1.0 kept" (1.0.0 has no check of its own, so it is the running copy that undoes it). From 1.1.0 on, an
   older download also refuses by itself when the newer one is not running ("…is installed… starts instead").
   `-force` installs the older one anyway (quit Claude Control first). Settings, Apps should show 1.1.0 throughout.
8. Settings, Apps: Claude Control by One Development, with Uninstall.
9. Updates: publish a higher `VERSION` (`tools/publish --github`), then Check for updates: it comes from GitHub
    (the log says `from GitHub`). With GitHub blocked (e.g. a hosts entry for raw.githubusercontent.com), it comes
    from Claude Control instead (`from Claude Control`).

**Every new `VERSION` needs its entry in `CHANGELOG.json`** (version, date, title, plain-English notes for the owner;
`docs/specs/app-changelog.md`). `tools/publish` copies it beside the exe for Claude Control's "What's new", and
`tools/test-board-changelog.py` fails while the version has no entry.
