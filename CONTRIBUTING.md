# Contributing

This project was built for one person's setup and is shared as-is. Patches that make it work on other setups are
welcome: configuration instead of hardcoded names, graceful behaviour when an optional tool is missing, tests.

- Run `tools/check` before sending anything (about 20 s). The full `tools/selftest-board` takes about 12 minutes and
  needs Node 20+ with `playwright-core` (set `RB` to its server folder).
- Keep it dependency-free: Python standard library only, no build step.
- No personal data, hostnames or credentials in code, tests or fixtures.
- Small, focused changes; say what you ran and what you did not.
