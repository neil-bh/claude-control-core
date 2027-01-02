#!/usr/bin/env python3
"""board_wake: what an app needs to wake the computer. MAC from the card, broadcast from its address, relay from config."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "server", "bin"))
cfg = tempfile.mkdtemp(prefix="wake-cfg-"); os.environ["BOARD_CONFIG_DIR"] = cfg
import board_util, board_wake  # noqa: E402

fails = 0
def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1
def setcfg(d):
    json.dump(d, open(os.path.join(cfg, "board.json"), "w")); board_util._CFG["at"] = 0.0

setcfg({})
i = board_wake.info()
check("answers ok with every field present", i.get("ok") is True and all(k in i for k in ("mac", "broadcast", "ip", "iface", "relay", "name")), str(i))
check("a MAC is empty or well formed, never garbage", i["mac"] == "" or board_wake._MAC.match(i["mac"]) is not None, i["mac"])
check("no relay unless configured", i["relay"] == "")
check("no wake times unless they are set", not any(x.startswith("wake_") for x in i))
setcfg({"wake_seconds": 25, "wake_off_seconds": "90", "wake_off_after": True})
j = board_wake.info()
check("a good wake time is passed on, a bad one is left out", j.get("wake_seconds") == 25 and "wake_off_seconds" not in j and "wake_off_after" not in j, j)
setcfg({"wake_iface": "lo"})
check("loopback (all-zero MAC) is not offered", board_wake.info()["mac"] == "")
setcfg({"wake_iface": "../etc"})
check("a bad interface name is ignored, not read from disk", board_wake.info()["iface"] != "../etc")
setcfg({"wake_relay": "http://insecure.example/x"})
check("a plain-http relay is refused", board_wake.info()["relay"] == "")
setcfg({"wake_relay": "https://ha.example/api/webhook/abc"})
check("an https relay is passed on", board_wake.info()["relay"] == "https://ha.example/api/webhook/abc")
setcfg({"server_name": "the server"})
check("carries the server name", board_wake.info()["name"] == "the server")
print("FAIL" if fails else "ok"); sys.exit(1 if fails else 0)
