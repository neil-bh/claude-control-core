# Status

- Version 0.149.0 (board), Windows 1.7.13, Android 1.14.4: the first state of this repository, split out of the
  maintainer's private project on 25 Dec 2026. See `CHANGELOG.md`.
- Gate: `tools/check`. Release check: `tools/selftest-board`, `windows/tools/test`, `./gradlew test`.
- Known limits: built around one setup (a headless Linux box, `tmux`, Tailscale); see `docs/template-inputs.md`.
- Verified before the first publish (25 Dec 2026): `tools/check` PASS; full `tools/selftest-board` 7055 checks, one failing suite
  (`store-ui`, phone layout: "a failed delivery says not delivered on its row"), which fails the same way in the
  maintainer's private checkout at that hour, so it is not a split regression; the rest pass (browser suites that
  fail under load pass alone). `windows/tools/test` 13 PASS. `./gradlew test` 392 tests, 0 failures. Not run: gitleaks,
  anything on a real Windows PC or phone, the app update feeds (empty by default).
- One Development branding (badge, intro, About signature, Publisher default) is kept on purpose: the maintainer's mark (decided 25 Dec 2026).
