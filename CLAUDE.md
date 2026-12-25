# Claude Control (core): standing instructions for Claude

The **public** repository: the board server, the Windows app and the Android app. A private overlay repo
(`claude-control-overlay`) holds the maintainer's own layer (his `board.json`, release and publishing scripts, signing,
his hosts and notes) and installs a pinned commit of this one. **Nothing personal ever goes in here.**

## Facts
- **Layout:** `server/bin/` the board and services (Python stdlib, inline JS) · `server/fonts` · `systemd/` ·
  `tools/` gate, selftests, `test-board-*` · `windows/` (Go, Wails) · `android-auto/` (Kotlin, Gradle, `tsnet/` Go) ·
  `branding/` · `docs/` (board.md, ask.md, template-inputs.md, images).
- **Version:** `VERSION` (the board), `windows/VERSION`, `android-auto/app/build.gradle.kts`. Every version needs a
  `CHANGELOG.md` entry (and the app changelog JSON for an app): `tools/test-board-changelog.py` guards it.
- **Gate (every change):** `tools/check` (~20 s). **Release check:** `tools/selftest-board` (every board suite, browser
  tests included); `windows/tools/test`; `cd android-auto && ./gradlew test`.
- **See it working:** `server/bin/board --serve 127.0.0.1:8788` then `rbv render 'http://127.0.0.1:8788/?demo=1'`.
  Tests use throwaway boards only; never the real tmux server or a real project.

## Rules
1. **No private data, ever:** no real hostnames, tailnet names, personal domains, e-mail addresses, people's names,
   project names, tokens, keys, keystores or absolute home paths in code, tests, fixtures, docs or screenshots.
   Fixtures use `my-server.example.ts.net`, `my-app`, `the owner`. The `.gitignore` covers `board.json`, keystores and
   `.env`. Read `git status` before every commit.
2. **Values that differ per installation are configuration or build-time settings** (`board.json`, env vars, Gradle
   properties, `-ldflags -X`), never constants. The overlay supplies the maintainer's.
3. **Server stays nearly dependency-free** (Python standard library plus `cryptography`, `markdown`, `pillow`, listed in `requirements.txt`; no build step). Add no other package without a decision.
4. **Evidence levels** on every claim: E0 assumed · E1 read the code · E2 a test · E3 the gate or full check ·
   E4 seen running · E5 a person used it.
5. Commit by explicit path, never `git add -A`; commit and push only when asked.
