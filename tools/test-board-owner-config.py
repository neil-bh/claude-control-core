#!/usr/bin/env python3
"""The server carries no owner-specific names: the owner's name and project groups come from board.json, and a machine
without `projid` still lists its projects (OSS scrub, 23 Dec 2026)."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "server", "bin"))
cfg = tempfile.mkdtemp(prefix="owner-cfg-")
os.environ["BOARD_CONFIG_DIR"] = cfg
import board_util as bu  # noqa: E402

fails = 0
def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1

def setcfg(d):
    with open(os.path.join(cfg, "board.json"), "w") as f:
        json.dump(d, f)
    bu._CFG["at"] = 0.0

setcfg({})
check("no board.json settings: a neutral owner name", bu.owner_name() == "The owner", bu.owner_name())
check("no groups configured: no group", bu.group_cfg("my-game") is None)
setcfg({"owner_name": " Sam ", "groups": {"app": {"roles": ["lead", 3, "qa"], "default": "lead"}, "bad": "x"}})
check("owner_name is read and trimmed", bu.owner_name() == "Sam", bu.owner_name())
check("a group's roles and default are read, non-strings dropped", bu.group_cfg("app") == {"roles": ("lead", "qa"), "default": "lead"}, str(bu.group_cfg("app")))
check("a malformed group entry is ignored", bu.group_cfg("bad") is None)
check("server_name defaults to 'this computer'", bu.server_name() == "this computer")
check("the host placeholders default, str and bytes, with a capital at a sentence start",
      bu.fill("on @@HOST@@. @@Host@@ is up. Tab @@SHORT@@") == "on this computer. This computer is up. Tab Server"
      and bu.fill(b"x @@HOST@@") == b"x this computer" and bu.fill("plain") == "plain")
setcfg({"server_name": " the server ", "server_short": "server"}); bu._CFG["at"] = 0.0
check("server_name and server_short come from board.json",
      bu.fill("on @@HOST@@. @@Host@@ ok. @@SHORT@@") == "on the server. The server ok. server", bu.fill("on @@HOST@@"))
open(os.path.join(cfg, "board.json"), "w").write("{not json"); bu._CFG["at"] = 0.0
check("an unreadable board.json gives the defaults, never an error", bu.owner_name() == "The owner")

os.environ["PATH"] = "/nonexistent"  # no projid, no tmux
import board_control as bc  # noqa: E402
code, out = bc.projects(); rows = out["projects"]
check("projects() without projid still answers (only ad-hoc)", [r["id"] for r in rows] == ["ad-hoc"], str(rows))
sys.exit(1 if fails else 0)
