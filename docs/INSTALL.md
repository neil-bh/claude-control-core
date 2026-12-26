# Install and run

The short version is in the [README](../README.md#quick-start). This page is the full path.

> **Built for one setup, shared as it is.** It was written for a single headless Linux box reached over Tailscale and
> `tmux`. It is looked after in spare time and you should expect to adapt it. [template-inputs.md](template-inputs.md)
> lists everything it reads from your machine and what it shows when a piece is missing.

## What you need

- Linux (with systemd if you want it as a service), Python 3.10 or newer, `tmux` and Claude Code sessions running in it.
- Optional: Tailscale (to reach the board from other devices), `ttyd` (the web terminal), `git` and `gh` (repository pills).

The server is Python's standard library plus inline JavaScript and three packages (`cryptography`, `markdown`,
`pillow`): no build step, no database. Install them with `pip install -r requirements.txt` or
`apt install python3-cryptography python3-markdown python3-pil`.

## Try it

```sh
git clone https://github.com/neil-bh/claude-control-core
cd claude-control-core
server/bin/board --serve 127.0.0.1:8787     # then open http://127.0.0.1:8787/?demo=1 for sample data
```

Open `/` instead of `/?demo=1` for your own sessions.

## Keep it running

`./install.sh` installs a `systemd --user` service on 127.0.0.1:8787 and writes `~/.config/claude-board/board.json`.
It is safe to re-run and touches only `~/.config/claude-board` and `~/.config/systemd/user`.

## Settings

Your settings live in `~/.config/claude-board/board.json`: `owner_name`, `server_name`, `server_short`, `url`,
`groups`, `hosts`, `auth`. Every key is optional. See [template-inputs.md](template-inputs.md) for each one.

To keep your settings, address and certificate in a private repository of your own, see the
[overlay guide](OVERLAY.md).

## The activity hook

Install the activity hook so the board sees what each session is doing: copy `hooks/activity-log` somewhere on your
PATH and register it as a Claude Code hook for the events named in the docstring at the top of the file. It writes
`~/.local/state/claude-activity/<project>.jsonl`, which the board reads (`CLAUDE_ACTIVITY_DIR` overrides). See
[template-inputs.md](template-inputs.md).

## Reach it from other devices

Reach it from other devices only through an authenticated tunnel, for example
`tailscale serve --bg --https=443 http://127.0.0.1:8787`. Read [SECURITY.md](../SECURITY.md) first.

The board can type into your Claude sessions, so it is fenced: loopback only, owner identity from Tailscale, device
tokens and a second step for sensitive actions ([board.md](board.md)).

## Check your copy

```sh
tools/check                  # the fast gate, about 20 s: syntax of every file, invariants, the quick board suites
tools/selftest-board         # every board suite including the browser ones (10 to 12 minutes; needs Node 20+, playwright-core)
windows/tools/test           # the Windows app: vet, test, cross-compile
cd android-auto && ./gradlew test
```

For the browser suites, point `RB` at the folder that contains `node_modules/playwright-core`.
