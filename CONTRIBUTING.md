# Contributing

This project was built for one person's setup and is shared as it is. Patches that make it work on other setups are
welcome: configuration instead of hard-coded names, graceful behaviour when an optional tool is missing, tests.

- **Gate:** run `tools/check` before sending anything (about 20 s). Before a release, `tools/selftest-board` runs every
  suite (about 10 minutes; it needs Node 20+ with `playwright-core`, set `RB` to its server folder if the browser suites skip).
- **Apps:** `windows/tools/test` for the Windows app; `cd android-auto && ./gradlew test` for the Android app.
- **Keep the server nearly dependency-free:** Python standard library plus `cryptography`, `markdown` and `pillow` (see `requirements.txt`), no build step.
- **No personal data** in code, tests or fixtures: no real hostnames, addresses, names, tokens or paths. Fixtures use
  `my-server.example.ts.net`, `my-app` and the like.
- Small, focused changes; say what you ran and what you did not. Every version bump needs a `CHANGELOG.md` entry
  (and `windows/CHANGELOG.json` / `android-auto/CHANGELOG.json` for an app).
- By contributing you agree that your work is licensed under the MIT licence of this repository.
- Be kind: see the [Code of Conduct](CODE_OF_CONDUCT.md).
