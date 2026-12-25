# Telegram inbound (Claude Control 0.67.0, pass B of retiring the claude-bridge)

`server/bin/claude-telegram` (logic in `server/bin/board_telegram.py`) long-polls Telegram's `getUpdates` (50 s, `message`
updates only) and handles what the owner sends the bot. Ported from `claude-bridge/bridge/daemon.py` (read only).

## What it does
- **Locked to one chat.** Every update from another chat id is dropped and counted (shown in `claude-control health`),
  never answered, never stored, its id never logged. Without both config keys it refuses to start (no pairing mode).
- **Files.** photo (largest size), document, video, audio, voice, animation, video note, with caption -> a Files item
  "from you" (`dir: in`, seen, never notified), made by `board_store.receive` (same path as the upload and Share
  sheet). Item meta adds `via: telegram` and `tg: {unique: <file_unique_id>, message_id, update_id}`; a file already in
  Files with that `unique` is not saved again (a replay answers "Already in Files"). Text that is not a command ->
  a `.txt` note (`tg.unique = msg<message_id>`). Receipt: `Saved to Files: <name>`, plus `<base>/s/<id>` only when
  `BOARD_URL` (or `--base-url`) is set. Over 20 MB (Telegram's bot cap): a short reply, nothing saved.
- **Commands** `/sessions`, `/reconnect <project>` (id checked against `^[a-z0-9][a-z0-9_-]*(--[a-z0-9_-]+)?$` first),
  `/help` (unknown commands get the help) via the server-reconnect spool `~/.local/state/claude-board/reconnect-spool/{req,res}`
  (`BOARD_RECONNECT_SPOOL` overrides; 20 s timeout). Registered with `setMyCommands` at start.
- **Errors.** HTTP 409 (another poller) -> back off 30 s x n (max 300) and `last_error: Conflict409`; 429 -> waits the
  `Retry-After` Telegram gives; network errors -> 2, 4, 8 ... 60 s. A failed download retries the same update (offset
  does not move); one bad update never stops the poller.
- **Offset** `~/.local/state/claude-board/telegram-offset` (atomic). No offset file: process everything Telegram still holds
  (it keeps unconfirmed updates ~24 h), unless `--skip-backlog` (start after the newest waiting update).
- **Heartbeat.** `<Files store>/.telegram-inbound` (a unix time, rewritten every poll cycle and during back-off; the store
  is `~/.local/state/claude-board/shares` unless `BOARD_SHARES_DIR`) and `.telegram-inbound.json` beside it (last message,
  dropped-foreign count, last error class). `claude-control health` reads both: fresh within 180 s = `running`.

## Config (key names only; the file is mode 600, never in chat or git)
`~/.config/claude-board/telegram.env` (`board_notify.tg_env_file()`; `BOARD_TELEGRAM_ENV` overrides): `BRIDGE_BOT_TOKEN`,
`BRIDGE_ALLOWED_CHAT_ID`. The same file sends notifications. Files stays Tailscale-only; there is no data-return channel.

## Cut-over (owner, with the Bridge session)
1. `tools/install-telegram --dry-run` (checks the config file, its mode and that both keys are set).
2. Bridge side: stop its container (its poller and ours must never run together: Telegram answers 409).
3. `tools/install-telegram` (writes `~/.config/systemd/user/claude-telegram.service`, enables and starts it). Add
   `--skip-backlog` to the unit's ExecStart only if you do not want anything Telegram still holds.
4. Check: `claude-control health` shows `telegram inbound: running`; `journalctl --user -u claude-telegram -n 20`
   (or `claude-control logs`); send the bot a photo with a caption, `/sessions` and `/help`.
5. **Rollback:** `tools/install-telegram --remove`, then the Bridge session starts its container again. The offset is
   Telegram's: whichever poller runs next picks up what is unconfirmed.

Tests: `tools/test-board-telegram.py` (a fake Telegram HTTP server, fake spool, temp config and store).
