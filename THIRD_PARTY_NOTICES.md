# Third-party notices

Claude Control's own code is MIT (see `LICENSE`). It is built on, bundles or depends on the following. Nothing here
is modified.

## Bundled in this repository

| What | Where | Licence |
|---|---|---|
| DejaVu Sans / Sans Mono 2.37 (subset WOFF2) | `server/bin/pwa/fonts/` | Bitstream Vera Fonts licence, DejaVu changes public domain |
| Noto Sans Symbols, Symbols 2, Math (subset WOFF2) | `server/bin/pwa/fonts/` | SIL Open Font License 1.1 |

The server is the Python standard library plus `cryptography` (Apache-2.0 or BSD-3-Clause), `markdown` (BSD-3-Clause) and `pillow` (MIT-CMU/HPND), installed separately from `requirements.txt`, not bundled, and the pages are hand-written HTML/JS: there is no bundled
JavaScript framework. The QR encoder (`server/bin/board_qr.js`) is this project's own.

## Used at run time, installed separately (not bundled)

| What | Use | Licence |
|---|---|---|
| ttyd | the web terminal, started by `systemd/claude-term.service` | MIT |
| tmux | the sessions it shows | ISC |
| Tailscale | reaching the board (`tailscale serve`) | BSD-3-Clause |
| Playwright / Chromium (`rbv`) | browser tests only | Apache-2.0 / BSD-3-Clause |
| Speech models (optional `claude-speech`) | downloaded by `tools/install-speech`, never shipped here | each model's own licence: read it before use |

## The Windows app (`windows/`)

Go modules, listed with their licences and obligations in [`windows/THIRD_PARTY_NOTICES.md`](windows/THIRD_PARTY_NOTICES.md).

## The Android app (`android-auto/`)

| What | Licence |
|---|---|
| AndroidX (car-app, core, activity, lifecycle, work, webkit) | Apache-2.0 |
| Kotlin and kotlinx.coroutines | Apache-2.0 |
| OkHttp 4.12 | Apache-2.0 |
| Tailscale `tsnet` (built into `app/libs/tailnet.aar` by `tools/build-tsnet`, not committed) and its Go dependencies | BSD-3-Clause (and each module's own) |
| Test only: JUnit (EPL-2.0), Robolectric (MIT), org.json (JSON licence) | |

Third-party app names (for example the Android Auto installer mentioned in the README) belong to their owners and
are named only to say how to install.
