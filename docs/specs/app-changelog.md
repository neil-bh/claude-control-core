# App changelog contract (Claude Control family, 0.57.0)

the owner, 18 Nov 2026: *"a change log for all the apps would be a good addition"*. Claude Control's menu shows each app's
"What's new" from one file shape, whatever project builds the app.

## The file

`changelog.json`, UTF-8, at most 1 MB:

```json
{
  "app": "tunnel",
  "entries": [
    {"version": "1.7.1", "date": "2026-11-18", "title": "Tidies up after older versions",
     "notes": ["Removes what older versions left behind.", "Shortcuts that pointed at an old copy now open the installed one."]}
  ]
}
```

- `app`: one of `claude_control`, `files`, `companion`, `windows`, `tunnel`, `rbv`. A file for another app is refused.
- `entries`: newest first (the board sorts by version number anyway). One entry per released version.
  - `version`: numbers and dots (`1.7.1`). An entry with any other version, or no title, is skipped.
  - `date`: the release day, `YYYY-MM-DD`, as a calendar day in Europe/London. It is shown as it is ("18 Nov 2026"),
    never shifted by a timezone.
  - `title`: one short line saying what changed, for the owner (not for developers). Up to 120 characters are shown.
  - `notes`: one to three plain-English lines (up to six are shown, 400 characters each). No markdown, code, routes or
    test names.
  - `server_only` (optional, `true`): the release changed only the server's side, so there was no app update. A title
    ending in `(server only)` means the same; the board shows a "Server only" tag and drops the suffix.
- Any other field is ignored.

## Where each app's changelog lives

| App | Source of truth | What the board reads |
|---|---|---|
| Claude Control | `BASELINE.md`, "## Changes" (`- **x.y.z (d Mon yyyy):** **Title.** …`) | parsed: the title and the first plain sentences, cached by mtime |
| Files | `board_files.FILES_CHANGELOG`, next to `FILES_VERSION` | that list |
| Claude Control for Windows | `windows/CHANGELOG.json` | `changelog.json` beside the published exe (`windows/tools/publish` copies it); until then the repo's, up to the published version |
| CC Companion | `android-auto/CHANGELOG.json` | `changelog.json` beside the published APK (`android-auto/tools/publish` copies it); until then the repo's, up to the published version |
| Tunnel Control | its own project | `~/.local/share/tunnel-control/release/changelog.json`, beside `release.json` |
| RBV Control | its own project | `~/projects/remote-browser/client/build/release/changelog.json`, beside `RBVControl.json` |

When Tunnel or RBV Control has no `changelog.json`, the board says "No changelog published yet" and shows the
`notes` field of its release file, if it has one.

## The rule

Every version bump adds its entry in the same change. `tools/test-board-changelog.py` fails while `BASELINE_VERSION`,
`FILES_VERSION`, `windows/VERSION` or the Companion's `versionName` has no entry; the publish tools warn when the
version being published has none.

## The board's side

`server/bin/board_changelog.py`. `GET /api/control/apps/changelog?app=<id>|all` (owner only, `X-Board: 1`, same
origin) answers `{ok, apps: {<id>: {app, name, entries, problem, release_notes}}}`. `GET /api/control/apps` carries
`changelog_latest` (`{version, title}` or null) for each app, for the menu's What's new rows.
