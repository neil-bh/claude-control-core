# Claude Control

One web page for every [Claude Code](https://claude.com/claude-code) session running on a machine: which are working,
which need an answer, what changed, with a web terminal, file hand-off and usage figures. Python standard library plus
inline JavaScript; no build step, no database.

> **Built for one setup, patches welcome.** This was written for a single headless Linux box reached over Tailscale and
> tmux. It is shared as-is. Expect to adapt it. See `docs/template-inputs.md` for what it reads from your machine and
> what it does when a piece is missing.

## What you need
- Linux, Python 3.10+, `tmux`, Claude Code sessions running in tmux.
- Optional: Tailscale (to reach it from other devices, with `tailscale serve`), `ttyd` (web terminal), Node 20+ and
  `playwright-core` (browser tests only), `git` and `gh` (repository pills).

## Run it
```
server/bin/board --serve 127.0.0.1:8787      # then open http://127.0.0.1:8787/?demo=1 for sample data
tools/check                                  # fast checks, about 20 s
```
Settings live in `~/.config/claude-board/board.json` (`BOARD_CONFIG_DIR` overrides): `url`, `owner_name`,
`server_name`, `server_short`, `groups`, `hosts`, `auth`. See `docs/template-inputs.md`.

## Security
The board can type into your Claude sessions, so it is fenced: loopback only, owner identity from Tailscale, device
tokens and a second step for sensitive actions (`docs/board.md`). Read `SECURITY.md` before exposing it.

## Licence
MIT. See `LICENSE`.
