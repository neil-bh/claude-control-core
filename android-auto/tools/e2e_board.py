#!/usr/bin/env python3
"""A throwaway board for the app's live tests: fake HOME, one fake session `zz-car` with a transcript,
owner = owner@test. The /api/control/car-reply route is patched in at run time only when
board_control.py does not route it yet (no file is edited). The fake session's registry entry has no tmux pane id, so
/api/control/prompt can only answer 404: nothing is ever typed into a real tmux pane.

  e2e_board.py <port> <scratch-dir>      (serves until killed)
"""
import json, os, runpy, sys, time

port, scratch = sys.argv[1], sys.argv[2]
BIN = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "..", "server", "bin")
home = os.path.join(scratch, "home")
sid = "0000cccc-1111-2222-3333-444455556666"
os.makedirs(os.path.join(home, ".claude", "sessions"), exist_ok=True)
os.makedirs(os.path.join(home, ".claude", "projects", "zz"), exist_ok=True)
with open(os.path.join(home, ".claude", "sessions", "1.json"), "w") as f:
    json.dump({"pid": os.getpid(), "sessionId": sid, "tmux": "zz-car:@1", "status": "idle", "cwd": scratch}, f)
ts = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
with open(os.path.join(home, ".claude", "projects", "zz", sid + ".jsonl"), "w") as f:
    f.write(json.dumps({"type": "user", "timestamp": ts, "message": {"role": "user", "content": "status?"}}) + "\n")
    f.write(json.dumps({"type": "assistant", "timestamp": ts, "message": {"stop_reason": "end_turn", "content": [
        {"type": "text", "text": "The build passed. Everything is published and the stamp reads back."}]}}) + "\n")

os.environ.update(HOME=home, BOARD_OWNER_LOGIN="owner@test", BOARD_NO_PUSH="1",
                  CLAUDE_ACTIVITY_DIR=os.path.join(scratch, "act"), BOARD_CONTROL_AUDIT=os.path.join(scratch, "audit.log"),
                  TMUX_TMPDIR=os.path.join(scratch, "tmux"))
os.environ.pop("TMUX", None)
os.makedirs(os.environ["TMUX_TMPDIR"], exist_ok=True)
sys.path.insert(0, BIN)
import board_control  # noqa: E402

import inspect  # noqa: E402
_orig = board_control.handle_post
def handle_post(handler, path, body):
    if path == "/api/control/car-reply" and board_control.allowed(handler) and board_control.same_origin(handler):
        import board_car
        return board_car.reply(body.get("session", ""), board_control._session_transcript)
    return _orig(handler, path, body)
if "/api/control/car-reply" not in inspect.getsource(_orig):  # older board: patch the route in
    board_control.handle_post = handle_post

sys.argv = [os.path.join(BIN, "board"), "--serve", f"127.0.0.1:{port}"]
runpy.run_path(os.path.join(BIN, "board"), run_name="__main__")
