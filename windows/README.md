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
(changeable in the tray menu), and removes the old PowerShell tray if one is there. An older download never replaces a
newer install. Remove it from Settings, Apps, or `ClaudeControl.exe -uninstall [-quiet] [-purge]` (`-purge` also
deletes its settings and logs).

Command line: `ClaudeControl.exe [-tray] [-board URL] [-portable] [-force] [-uninstall [-quiet] [-purge]]`. `-tray`
starts hidden; `-portable` (or `CLAUDE_CONTROL_PORTABLE=1`) runs without installing; `-force` lets an older build
replace a newer one. Settings are `%APPDATA%\Claude Control\settings.json` (`board`, `quiet_hours`
`{"start":"22:00","end":"07:00"}`, and more); the log and WebView2 data are in `%LOCALAPPDATA%\Claude Control\`.

The server address starts as the placeholder `https://cc.example.com`. Set yours with the tray menu, More, "Claude
Control address..." (a Change or Cancel box, Cancel by default), then the app restarts on it.

## The tray

Two number icons: the 5-hour and the weekly usage (green up to 50%, blending to amber at 70% and to red at 90%, grey when
the reading is old; an orange dot when a session waits on you, a hollow ring when the server is out of reach). Left-click raises the window;
right-click opens the menu:

- Open Claude Control, Usage details, Files, a row for each session waiting on you, and Send wake signal (shown only when the
  server cannot be reached).
- Detached views: bring to front or close each open pop-out, close all, and an Always on top option.
- More: alert and start-up options, the server address, sign in or out (only when the server's sign-in is on), links to
  Tunnel Control and RBV Control when those apps are installed, Check for updates, About.
- Quit.

Alerts (off for usage, on for waiting sessions by default) arrive as Windows notifications and can be held back in
quiet hours.

## Detached views

The pop-out buttons on Claude Control's cards open a window of their own (own taskbar button) instead of the browser.
Drag it to another monitor, snap it with Win+arrow, press F11 for full screen on its monitor (Esc leaves; the pointer
hides and the display stays awake). Each view remembers its place, monitor and full-screen state. Closing the main
window keeps the app in the tray while any view is open. Only same-origin `/wall` addresses open this way; any other
link goes to your browser.

## Send wake signal

When the server cannot be reached the launcher page and tray menu offer Send wake signal: it sends a Wake-on-LAN packet over the
local network, or, when away and set up, through Home Assistant. Connect once at home first so the app learns how.

## Signing

The exe is not code-signed, so SmartScreen warns on first run: More info, then Run anyway. Verify a download against the
SHA-256 in `latest.json`.

## Layout

`main_windows.go` (start-up), `tray_windows.go`, `poll_windows.go` (polling, update, report), `window_windows.go`,
`detach*.go`, `wake_windows.go`, `shim.go` (the page script and launcher page), `internal/` (`icon`, `usage`,
`install`, `oldtray`, `update`, `settings`, `report`, `board`, `devtoken`, `wake`), `assets/` (`appicon.ico`,
`appicon-256.png`, rendered from `../branding/claude-control-mark.svg`), `build/wails.exe.manifest`.

Third-party licences: `THIRD_PARTY_NOTICES.md`. The project's own licence is `../LICENSE`.
