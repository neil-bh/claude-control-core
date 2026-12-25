# What the board reads from outside itself

Everything below sits outside this repository. For each input: **required** (the board is poor or empty without it)
or **optional** (a feature disappears, nothing breaks), what shows when it is missing, and the setting that moves it.

Evidence: written from reading `server/bin/*.py` and the tools (E1). The "missing" behaviour is what the code says
(every call is wrapped in try/except or returns None); I did not run the board on a machine with these pieces removed,
except for the Google tiles and the Files data folder, which have tests (`tools/test-board-gemini.py`,
`tools/test-board-upload.py`).

## Settings in `board.json`

`<config dir>/board.json`, config dir = `BOARD_CONFIG_DIR`, default `~/.config/claude-board`. Re-read every 5 s.
Every key is optional.

| key | meaning | default |
|---|---|---|
| `owner_name` | how the Ask box names the owner to a session | "The owner" |
| `server_name` | what the interface calls this computer ("the server") | "this computer" |
| `server_short` | the one-word tab label | "Server" |
| `groups` | `{"<group>": {"roles": [...], "default": "<role>"}}`: project folders whose children are standing roles | none |
| `url` | the address the CLI prints in links when a custom name fronts the board (or `BOARD_URL`) | Tailscale name, else `http://127.0.0.1:<port>` |
| `files_dir` | where Files keeps its inbox (`<dir>/inbox`) and upload spool (`<dir>/.partial`); or `BOARD_FILES_DATA` | `~/.local/share/claude-board/files` |
| `auth` | `"off"` turns sign-in off (`BOARD_AUTH`) | on |
| `hosts` | extra host names the board answers to | none |

## Claude Code itself (the main input)

| input | need | when missing | setting |
|---|---|---|---|
| **Activity log**: one JSONL file per project in `CLAUDE_ACTIVITY_DIR`, default `~/.local/state/claude-activity/<project>.jsonl`, written by Claude Code hooks | required for the live Overview (without it the board relies on the session registry alone: names, state, no helpers, spans or feed) | an empty Overview | `CLAUDE_ACTIVITY_DIR` |
| **Session registry** `~/.claude/sessions/*.json` (Claude Code's own: `pid`, `sessionId`, `cwd`, `name`, `status` busy/idle/waiting/shell, `startedAt`, `statusUpdatedAt` in ms, `tmux`, `messagingSocketPath`) | strongly recommended: tells live from dead sessions | sessions known only from the log, with no "alive" check | `CLAUDE_SESSIONS_DIR` (set `CLAUDE_ACTIVITY_DIR` alone and the registry is ignored: a sandbox) |
| **Transcripts** `~/.claude/projects/<folder>/<session>*.jsonl` and `<session>/subagents/agent-*.jsonl` | optional: token counts, model, context size, compactions, the Usage page's "where the tokens went" | those numbers are blank | fixed path (`PROJECTS_DIR`) |
| **`claude` binary** | optional: asked for the plan name shown in Usage | no plan label | `BOARD_CLAUDE_BIN`, `BOARD_USAGE_PLAN` |

### Activity log line format (as `board_snapshot.fold` parses it)

One JSON object per line, newline-terminated (a half-written last line is left for the next read). Required: `ts`
(unix seconds, number). Common: `ev`, `sid` (session id, 8+ chars), `tmux` (tmux session name), `tp` (transcript path),
`aid` (helper id; present means the record belongs to a helper, not the main agent), `atype` (helper type), `what`
(short label), `tool`, `ok`, `to`, `sys`, `ntype`, `chars`, `file`.

| `ev` | effect |
|---|---|
| `SessionStart` | session appears, idle (`what` = how it started) |
| `UserPromptSubmit` | working; `what` is the task; `sys:1` marks an injected message (a task notification, a cross-session message), not a person |
| `Stop` (no `aid`) | turn finished, idle |
| `Notification` | `ntype` in `permission_prompt`, `elicitation_dialog`, `agent_needs_input`, or a message containing "permission"/"needs your", means needs-input; anything else ends the turn |
| `SubagentStart` / `SubagentStop` | a helper starts/stops (`aid`, `atype`, `what`) |
| `Tool` | what it is doing now (`tool`, `what`; with `aid` it belongs to that helper) |
| `Msg` | a message to another agent (`to`, `what`, `ok`) for the flow view |
| `AgentDone` | a helper returned its result (`atype`, `what`, `ok`) |
| `PreCompact` / `Compact` | compaction began / finished (`what` trigger, `chars`, `file`) |
| `SessionEnd` | session ended |

The hook that writes these is not in this repository (it is the project template's `activity-log` hook); a stranger
must supply an equivalent that writes this format, or run with only the registry.

## Terminal and network

| input | need | when missing | setting |
|---|---|---|---|
| **tmux** | required for live control (Terminal, Ask, end session, "needs you" typing); not needed to watch | control actions answer an error; Overview still works from the logs | `BOARD_TMUX_SOCKET` (a private server, used by tests) |
| **ttyd** on `127.0.0.1:7681` behind `tailscale serve /term` | optional: the web Terminal | the Terminal shows a failure with Retry | `BOARD_TTYD` |
| **tailscale** | optional: names the owner (`tailscale status --json`), the board's public name, and the sign-in identity that decides who the owner is | owner not recognised (use device sign-in instead), links fall back to the local port | `BOARD_OWNER_LOGIN`, `BOARD_URL`, `BOARD_TAILNET_NAME` |
| **systemd `--user`** units in `systemd/` | optional: how the live board is kept running; `journalctl` feeds the Health page | no log lines on Health | none |
| **`gh`, `git`** | optional: the Open picker's private/public/local badges, the Gemini builder branches, the end-session checks | badges absent or "local" | none |

## Projects and the project template

| input | need | when missing | setting |
|---|---|---|---|
| **`projid`** (maps a folder to a project id and lists group children) | optional | the folder's basename is the id; groups need it | on PATH |
| **Template folder** (`profiles/<name>/profile.json`, `PROJECT_FILES_VERSION`, `tools/baseline-check`) | optional: New-project sheet profiles, the "baseline" badge and its gaps list | the New project sheet has no profile list, no badge | `BOARD_TEMPLATE_DIR` (default `~/.local/share/claude-control/template`) |
| **`claude-session`** (`ensure`) | optional: opening a closed project, a new terminal panel | those actions answer "claude-session is not installed" | on PATH, or `$HOME/.local/bin/claude-session` |
| **`handoff`** command and `~/projects/_handoff/*.md` (lines starting `- [YYYY-MM-DD HH:MM]`) | optional: the pending-notes counts, Ask's cross-project message | no counts, Ask cannot hand off | `HANDOFF_DIR` |
| **`progress` files** `~/.claude/progress/<tmux-session>.txt` (first line `t|kind|eta|step|text`) | optional: the ETA/step on a session row (ignored when over 120 min old) | no progress text | `PROGRESS_DIR` |

## Usage, limits and power

| input | need | when missing | setting |
|---|---|---|---|
| **`usage-weekly-warn --json`** (`sd_pct`, `sd_reset`, `fh_pct`, `fh_reset`, `record_age_sec`, `verdict`) | optional but it is the 5-hour and weekly rings and the Usage history | rings read "no reading" | `BOARD_LIMITS_FILE` (a JSON file of the same shape), `BOARD_USAGE_PLAN` |
| **Server Auto Sleep snapshot** `/run/server-autosleep/{holds/,status}` | optional: the power/keep-awake pill | no pill | `BOARD_POWER_DIR` |
| **`agy-worker`** (Gemini) and its home `~/.config/claude-gemini` (`logs/runs.jsonl`) | optional | no Gemini tile, runs list or Usage section | `BOARD_GEMINI_DIR` |
| **`~/.claude/skills/colab-gpu/colab-gpu`** (`stats --json`) | optional | no Colab tile or Usage section | none (path fixed) |

The Gemini and Colab tiles are independent: each shows only when its own tool is installed (since this change).

## Phone and chat

| input | need | when missing | setting |
|---|---|---|---|
| **Telegram**: `~/.config/claude-board/telegram.env` with `BRIDGE_BOT_TOKEN` and `BRIDGE_ALLOWED_CHAT_ID` | optional | "Telegram is not set up", no inbound or outbound chat | `BOARD_TELEGRAM_ENV`, `BOARD_TELEGRAM_API` |
| **Web push**: a VAPID key generated on first use at `~/.config/claude-board/vapid.pem` | optional (generated by the board) | no push; nothing to supply | `BOARD_CONFIG_DIR` |
| **GitHub releases feed** `owner/app-releases` (`apps/<id>/latest.json`), read for the app update menu | optional | the menu offers the server's own copies | `BOARD_APP_RELEASES_BASE` (`off` disables); the repo name is still fixed in `board_releases.REPO` |
| **Published app files** `~/.local/share/claude-board/{windows,companion}` | optional | no app download entries | `BOARD_WINDOWS_DIR`, `BOARD_COMPANION_DIR` |

## State the board writes (not an input, but where it lives)

`~/.local/state/claude-board/` (override `BOARD_STATE_DIR`; shares in `shares/`, `BOARD_SHARES_DIR`), the config dir above,
`~/.local/share/claude-board/`, the Files data folder (`files_dir`), and the audit log at
`~/.local/state/claude-activity/control-audit.log` (`BOARD_CONTROL_AUDIT`).

## Versions the tests need

Python 3.9 or newer is needed (`str.removeprefix`, dict `|`, `zoneinfo`); developed and run on 3.12.3. Standard library only for the board itself;
push needs the `cryptography` package. Node 18 or newer for the `.js` tests (run on v24.22.1); `tools/check` uses
plain `node` for a syntax pass. The browser suites need `playwright-core` and a Chromium from the installed `rbv` core:
export `RB="$(dirname "$(readlink -f "$(command -v rbv)")")/.."` (default `~/projects/remote-browser/server`) and
`TMPDIR` to a private folder; each prints a "shared browser(s)" header when it found one, or SKIPs. `tools/check`
(~20 s) needs only python3, node and bash. Windows tests need Go, Android tests Gradle and a JDK; both are outside the
board's own gate.
