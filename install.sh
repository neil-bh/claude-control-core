#!/usr/bin/env bash
# install.sh: run Claude Control as a systemd --user service from this checkout. Safe to re-run; nothing outside
# ~/.config/claude-board and ~/.config/systemd/user is touched. Remove: systemctl --user disable --now claude-board-web.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
port="${BOARD_PORT:-8787}"
python3 - <<'PY' || { echo "Python 3.10 or newer is required" >&2; exit 1; }
import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)
PY
command -v tmux >/dev/null || echo "note: tmux not found; Claude Control lists sessions that run in tmux (see docs/template-inputs.md)"
cfg="${BOARD_CONFIG_DIR:-$HOME/.config/claude-board}"
mkdir -p "$cfg"; chmod 700 "$cfg"
if [ ! -f "$cfg/board.json" ]; then
  printf '{\n  "owner_name": "%s",\n  "server_name": "this computer",\n  "server_short": "Server"\n}\n' "${BOARD_OWNER_NAME:-$(id -un)}" > "$cfg/board.json"
  chmod 600 "$cfg/board.json"; echo "wrote $cfg/board.json (edit it: owner_name, server_name, url)"
fi
unit="$HOME/.config/systemd/user/claude-board-web.service"
mkdir -p "$(dirname "$unit")"
sed -e "s|^ExecStart=.*|ExecStart=$here/server/bin/board --serve 127.0.0.1:$port|" "$here/systemd/claude-board-web.service" > "$unit"
systemctl --user daemon-reload
systemctl --user enable --now claude-board-web
sleep 2
systemctl --user is-active claude-board-web
echo "Claude Control is on http://127.0.0.1:$port/  (add ?demo=1 for sample data)"
echo "To reach it from other devices: tailscale serve --bg --https=443 http://127.0.0.1:$port   (read SECURITY.md first)"
