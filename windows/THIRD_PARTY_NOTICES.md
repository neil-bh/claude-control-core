# Third-party notices (Claude Control for Windows)

The exe statically links the Go standard library and the modules below (`go.mod`; licences read from the module
cache at the versions pinned in `go.sum`). Each licence requires its copyright notice and permission text to travel
with copies of the software, so a binary distribution should include this file together with the licence texts from the
module sources.

| Module | Version | Licence |
|---|---|---|
| github.com/wailsapp/wails/v3 | v3.1.0 | MIT (c) Lea Anthony |
| git.sr.ht/~jackmordaunt/go-toast/v2 | v2.0.3 | Unlicense or MIT (dual) |
| github.com/coder/websocket | v1.8.14 | ISC (c) Coder |
| github.com/ebitengine/purego | v0.11.1 | Apache-2.0 |
| github.com/go-ole/go-ole | v1.3.0 | MIT (c) Yasuhiro Matsumoto |
| github.com/godbus/dbus/v5 | v5.2.2 | BSD-2-Clause (c) Georg Reinke, Google |
| golang.org/x/sys | v0.48.0 | BSD-3-Clause (c) The Go Authors |
| golang.org/x/term | v0.46.0 | BSD-3-Clause (c) The Go Authors |
| Go standard library | go1.27 | BSD-3-Clause (c) The Go Authors |

Obligations in short: MIT, ISC and BSD require keeping the copyright notice and licence text; Apache-2.0 (purego)
additionally requires a copy of the licence and states changes (none are made here); the Unlicense option of go-toast
imposes none. Wails also bundles its JavaScript runtime and WebView2 loader code under its own MIT licence. Microsoft's
WebView2 runtime is not bundled: it is a Windows component installed separately.

Icons and images: `assets/appicon.ico` and `assets/appicon-256.png` are rendered from this project's own mark
(`../branding/claude-control-mark.svg`) and are covered by the project licence. No other image, font or sound is
embedded in the exe.
