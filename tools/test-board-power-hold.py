#!/usr/bin/env python3
"""board_snapshot.power(): holds are one file per owner in holds/<owner> (expiry epoch, 0 = none); the old keepawake still counts."""
import os, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "server", "bin"))
import board_snapshot as bs  # noqa: E402
fails = 0
def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else "")); fails += 0 if cond else 1
d = tempfile.mkdtemp(prefix="power-"); os.environ["BOARD_POWER_DIR"] = d
open(os.path.join(d, "status"), "w").write("awake|in use|0|0|1800|0|0|%d\n" % time.time())
check("no hold files: no hold", bs.power()["hold"] is False)
os.makedirs(os.path.join(d, "holds")); now = int(time.time())
open(os.path.join(d, "holds", "nell"), "w").write(str(now + 3600))
p = bs.power(); check("one per-owner hold counts, with its expiry", p["hold"] and p["until"] == now + 3600, str(p))
open(os.path.join(d, "holds", "claude"), "w").write(str(now + 7200))
check("two holds: the latest expiry", bs.power()["until"] == now + 7200)
open(os.path.join(d, "holds", "forever"), "w").write("0")
p = bs.power(); check("a hold that never expires makes it open-ended", p["hold"] and p["until"] is None, str(p))
for n in ("nell", "claude", "forever"): os.remove(os.path.join(d, "holds", n))
open(os.path.join(d, "holds", "old"), "w").write(str(now - 5))
check("an expired hold file is ignored", bs.power()["hold"] is False)
open(os.path.join(d, "keepawake"), "w").write(str(now + 600))
check("the old single keepawake file still counts", bs.power()["hold"] is True)
print("FAIL" if fails else "ok"); sys.exit(1 if fails else 0)
