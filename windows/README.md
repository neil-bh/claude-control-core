# Claude Control for Windows

A small Windows app for [Claude Control](../README.md): your Claude Control server in a window of its own, plus your
Claude usage in the notification area as two tray numbers (5-hour and weekly). It shows Windows notifications when a
session needs you, can pop views out into their own windows (for a second monitor or a TV), and can send the server a
wake signal when it is asleep. One exe, Go + [Wails v3](https://v3.wails.io) (WebView2), no installer needed.

## Requirements

- To run: Windows 10 or 11, 64-bit, with the WebView2 runtime (part of Windows 11 and current Windows 10).
- To build or test: Go (the version in `go.mod`; built and tested here with Go 1.27) and, for `tools/build` only,
  `wails3` v3.2.0, the version `go.mod` names (`go install github.com/wailsapp/wails/v3/cmd/wails3@v3.2.0`). Linux, macOS or Windows (Git
  Bash/WSL) all work: the exe is cross-compiled with `CGO_ENABLED=0`.

## Build and test

```
windows/tools/test      # go vet, go test ./..., and a cross-compile for Windows; one PASS/FAIL/SKIP line each
windows/tools/build     # -> windows/build/out/ClaudeControl.exe, prints size and SHA-256 (--out FILE to choose)
```

Both find Go as `$GO`, else `go` on `PATH` (`tools/build` finds `wails3` the same way, as `$WAILS3`). `tools/test`
skips, rather than fails, when there is no Go or the modules cannot be downloaded. Most packages under `internal/`
are pure Go and tested on any OS; the Windows-only files carry the `_windows.go` suffix.

The version is in `VERSION` (numbers and dots) and the commit comes from git, with `-dirty` when `windows/` has
uncommitted changes; both are stamped into the exe's Windows details and shown in About. Builds use `-trimpath` and
no timestamps, so the same source, options and Go version give the same exe.

### Build-time options

Environment variables for `tools/build`, all optional. They become `-ldflags -X` values, so a fork or a private
distribution can brand and point the app elsewhere without editing code.

| Variable | What it sets | Default |
|---|---|---|
| `FEED_REPO` | GitHub `owner/repo` whose Releases carry `latest.json` and the exe | none (no feed) |
| `FEED_LATEST_URL` | where `latest.json` is read, if the feed is not plain GitHub Releases | with `FEED_REPO`: `https://github.com/<FEED_REPO>/releases/latest/download/latest.json` |
| `FEED_DOWNLOADS` | the only URL prefix a download may come from | with `FEED_REPO`: `https://github.com/<FEED_REPO>/releases/download/` |
| `PUBLISHER` | Start menu folder, Add/Remove Programs publisher, exe company name | `One Development` |
| `DISPLAY_ZONE` | time zone for reset times and quiet hours, such as `Europe/London` | the PC's own zone |

## Updates

**A build from source has no update feed**, so it never replaces itself with somebody else's build. Whoever
publishes builds (this project's official ones, or a fork) sets the feed when building, with `FEED_REPO` (a GitHub
repository's Releases) or `FEED_LATEST_URL` plus `FEED_DOWNLOADS` for any other place, for example
`FEED_REPO=you/your-repo windows/tools/build`. With no feed, "Check for updates" says "no update feed is configured
for this build; the board can offer one", and the app asks only your Claude Control server
(`/api/windows/latest.json`, `/api/windows/ClaudeControl.exe`, served by `server/bin/board_windows.py` when its
operator has published a build).

With a feed, the app reads its `latest.json` on start and every few hours:
`{app, version, tag, asset, url, sha256, size, date, notes_title, min_os?}` with `app` equal to
`claude-control-windows` and `url` equal to `<downloads prefix><tag>/<asset>` (an `.exe`). A newer version is
downloaded, its size and SHA-256 are checked, and it replaces the installed copy and restarts. If the feed cannot be
reached or has nothing published, the server is asked instead. A feed answer that is present but wrong stops the
update and says so; it never falls back quietly. To publish a release: build with the feed set, upload the exe to a
release with the tag you name in `latest.json`, and attach that `latest.json`. The maintainer's own release step is
outside this repository.

`CHANGELOG.json` holds what changed in each version for Claude Control's "What's new": add an entry for every `VERSION`
bump (the newest entry must match `VERSION`).

## Install and uninstall

Run `ClaudeControl.exe`. It copies itself to `%LOCALAPPDATA%\Programs\Claude Control`, adds a Start menu shortcut
under the publisher folder and an Add/Remove Programs entry (per user, no administrator rights), starts with Windows
(changeable in Settings), and removes the old PowerShell tray if one is there. An older download never replaces a
newer install. Remove it from Settings, Apps, or `ClaudeControl.exe -uninstall [-quiet] [-purge]` (`-purge` also
deletes its settings and logs).

Command line: `ClaudeControl.exe [-tray] [-board URL] [-portable] [-force] [-uninstall [-quiet] [-purge]]`. `-tray`
starts hidden; `-portable` (or `CLAUDE_CONTROL_PORTABLE=1`) runs without installing; `-force` lets an older build
replace a newer one. Settings are `%APPDATA%\Claude Control\settings.json` (`board`, `quiet_hours`
`{"start":"22:00","end":"07:00"}`, and more); the log and WebView2 data are in `%LOCALAPPDATA%\Claude Control\`.

The server address starts as the placeholder `https://cc.example.com`. The window asks for yours
on first run. To change it later: tray menu, About and help…, then Change the address… (or Connection in Claude Control's own menu). A Windows box asks first (Cancel by default), then the app
restarts on the new address. An address with a port or plain `http` can only be set in the `board` setting of `settings.json`.

## The tray

Two number icons: the 5-hour and the weekly usage (green up to 50%, blending to amber at 70% and to red at 90%, grey when
the reading is old; an orange dot when a session waits on you, a hollow ring when the server is out of reach). Left-click raises the window;
right-click opens the menu:

- The connection in plain words, then the two limits (each icon puts its own first). Greyed: they only tell you.
- Only when they apply: Wake the Server (the server is not answering), Sign in, a row for each session waiting on you, and
  Files when something new is there.
- Open Claude Control. While a pop-out window is open, Close pop-out windows is under it.
- Settings…: the Settings page. While the server cannot be reached, the app's own page with "Settings on this PC" open.
- About and help…: the app's own page, whatever the server is doing: the address and how to change it, the version, where the
  program, its settings and its log are, "Settings on this PC", Check for updates, and Sign out when this PC is signed in.
  Open Claude Control there goes back to the page you were on.
- Quit Claude Control.

That is four rows on an ordinary day, with no submenu and no switch. Both icons carry the same menu. "Settings on this PC" has
the switches that need nothing from the server: the two alerts, Start with Windows, Keep running when the window is closed and
Keep pop-out windows on top. The Settings page has them too, and quiet hours. Under the switches are Check for updates, Sign
out, and a button for Tunnel Control and for RBV Control when they are installed on this PC (the page names the app; the path
comes from this PC's own install records). To bring one pop-out window to the front, use its taskbar button. Files, Usage
and Connection are in Claude Control's own menu.

Sign out deletes this PC's token at once. The window also holds a sign-in cookie, which only a page of the server can remove.
If such a page is up (the main window or a pop-out) it is removed there and then. If not, it is written down as owed in
`settings.json` (`sign_out_debt`), the page says so under the button, and it is removed on the next load of Claude Control,
before the page shows. Signing in again clears what is owed. If the address is changed first, the cookie for the old address
stays, and the page goes on saying so: it is removed only if that address is used again.

A click on "Needs you", Files or a notification while the app's own page is up lets go of that page and opens what was asked
for. A page with unsent typing is never left without asking. A wake that works, or the server coming back, leaves About and
help… up: only Open Claude Control, or such a click, takes it away.

The order is a pure function (`traymenu.go`) with tests.

Alerts (off for usage, on for waiting sessions by default) arrive as Windows notifications and can be held back in
quiet hours.

## When Claude Control cannot be shown

The window then shows the app's own page: what is wrong in one line, and one button for it. It tells a server that is not
answering from a PC that is offline or has Tailscale off, a sign-in that is needed, and a server that is awake without Claude
Control running (`internal/conn`). The technical error is under "Help with a problem" and in the log.

If the server stops answering while the app is in use, the window moves to this page after two missed looks in a row, and goes
back to the address it was on once the server answers. One missed look leaves the page alone.
While a box on the page has something typed in it that has not been sent, the page stays up, a notification says why, and the
window moves once the text is sent or cleared. Text typed inside a session's terminal is not seen, so it does not hold the page.

Right-click shows the browser's own menu only on selected text, in boxes you can type in and in the terminal; Claude Control's own
menus are not affected.

## Pop-out windows

The pop-out buttons on Claude Control's cards open a window of their own (own taskbar button) instead of the browser.
Drag it to another monitor, snap it with Win+arrow, press F11 for full screen on its monitor (Esc leaves; the pointer
hides and the display stays awake). Each view remembers its place, monitor and full-screen state. Closing the main
window keeps the app in the tray while any view is open. Only same-origin `/wall` addresses open this way; any other
link goes to your browser.

## Wake the Server

When the server is not answering, the window and the tray menu offer Wake the Server: it sends a Wake-on-LAN packet over the
local network, or, when away and set up, through Home Assistant. Connect once at home first so the app learns how.

It then counts down to when the server should answer, and opens Claude Control when it does. Stop waiting ends the countdown, not
the wake. The server cannot say whether it is asleep or switched off, so the app
guesses from how long ago it last answered, and allows longer for a start from off. Each real wake corrects the estimate. The
first figures can be set in `board.json`: `wake_seconds`, `wake_off_seconds` and `wake_off_after` (all in seconds).

## Signing

The exe is not code-signed, so SmartScreen warns on first run: More info, then Run anyway. Verify a download against the
SHA-256 in `latest.json`.

## Layout

`main_windows.go` (start-up), `tray_windows.go`, `poll_windows.go` (polling, update, report), `window_windows.go`,
`detach*.go`, `wake_windows.go`, `traymenu.go` (the menu's order), `launcher*.go` (the page shown while Claude Control cannot be), `shim.go` (the page script), `internal/` (`icon`, `usage`,
`install`, `oldtray`, `update`, `settings`, `report`, `board`, `conn`, `devtoken`, `wake`), `assets/` (`appicon.ico`,
`appicon-256.png`, rendered from `../branding/claude-control-mark.svg`), `build/wails.exe.manifest`.

Third-party licences: `THIRD_PARTY_NOTICES.md`. The project's own licence is `../LICENSE`.
