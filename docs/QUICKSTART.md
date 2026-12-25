# Quick start

1. Needs Linux with systemd, Python 3.10+ with the packages in `requirements.txt` (`pip install -r requirements.txt`), and `tmux` with Claude Code sessions running in it.
2. `./install.sh` installs a `systemd --user` service on 127.0.0.1:8787 and writes `~/.config/claude-board/board.json`.
3. Open `http://127.0.0.1:8787/?demo=1` for sample data, or `/` for your own sessions.
4. Install the activity hook so the board sees what each session is doing: copy `hooks/activity-log` somewhere on your
   PATH and register it as a Claude Code hook for the events named in the docstring at the top of the file. It writes `~/.local/state/claude-activity/<project>.jsonl`, which the board reads
   (`CLAUDE_ACTIVITY_DIR` overrides). See `docs/template-inputs.md`.
5. Remote access: `tailscale serve` to the loopback port, after reading `SECURITY.md`.

Check your copy: `tools/check` (about 20 s). Full suite: `tools/selftest-board` (about 12 minutes, needs Node 20+ and
`playwright-core`; point `RB` at the folder that contains `node_modules/playwright-core`).
