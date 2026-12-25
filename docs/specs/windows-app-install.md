# One way to install a Windows app (Claude Control family)

the owner, 18 Nov 2026: *"The Tunnel Control app should ideally have a mini installer that puts the binary and any
dependencies in the normal expected place for an app on Windows, and register itself with Add/Remove programs.
Then reporting on if it's installed or not can be a cleaner check. Likewise, RBV Control should follow the same
practice."* The same applies to the coming **Claude Control for Windows** desktop app. This is the shared contract;
each app's own project builds it. Nothing here needs admin rights.

## The contract

1. **Per-user install, the normal place.** `%LOCALAPPDATA%\Programs\<Display Name>\<Exe>.exe` (what VS Code, Discord,
   etc. use for per-user installs). Dependencies (WebView2 is already on Windows 11; anything else) sit beside it.
   RBV Control's `client/install.go` already does the placement part: reuse that pattern.
2. **The installer is the app itself (no NSIS needed).** Running a downloaded copy that is not the installed one
   copies itself into place (swapping in even while the old one runs), then relaunches from there. `-portable`
   (or `<APP>_PORTABLE=1`) skips it. Updates from the server land at the same path.
3. **Register with Add/Remove Programs** under
   `HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\<AppId>` with at least: `DisplayName`, `DisplayVersion`,
   `Publisher` = `One Development`, `InstallLocation`, `DisplayIcon` (the exe), `UninstallString`
   (`"<exe>" -uninstall`), `QuietUninstallString`, `NoModify`=1, `NoRepair`=1, `EstimatedSize` (KB), `InstallDate`
   (yyyymmdd). Re-written on every update so the version stays right.
4. **Uninstall** (`-uninstall`): stop the running copy, remove Start menu shortcut, startup entry (if any), the
   registry key and the install folder (schedule the exe's own deletion via a short `cmd /c` after exit). User
   settings under `%APPDATA%\<Display Name>` are kept unless `-purge`.
5. **Start menu shortcut** `Programs\One Development\<Display Name>.lnk`; optional "start with Windows" via
   `HKCU\...\Run`, user-controlled from the app.
6. **Report.** On start and after an update, POST to the board (owner path over Tailscale, same as its other calls)
   `{app, version, path, installed: true}`; the board shows it in the menu's Apps as "Installed · <ver> · seen <ago>".
   Claude Control for Windows also reads the HKCU Uninstall keys of the family apps and reports them, so a
   family app that never talks to the board still shows correctly: it reads them again every 5 minutes and when
   its window is shown, and reports when anything changed and at least every 6 hours (app 1.1.0), so an app
   installed after it started shows within minutes.
7. **No downgrade by accident.** An older download does not replace a newer install unless run with `-force`.

## AppIds
| App | AppId | Display name | Owner project |
|---|---|---|---|
| Claude Control for Windows | `OneDevelopment.ClaudeControl` | Claude Control | new-project-template |
| Tunnel Control | `OneDevelopment.TunnelControl` | Tunnel Control | game-dev-lab (EXP-008) |
| RBV Control | `OneDevelopment.RBVControl` | RBV Control | remote-browser |
