#!/usr/bin/env python3
"""A background copy of a session (kind "bg": a fork or fleet job with the same name, no terminal) is not a second robot
(board_snapshot.merge_registry, 0.136.2). Pure function, no board, no tmux."""
import os
import sys
import time

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "server", "bin"))
import board_snapshot as bs

fails = 0


def check(name, ok, extra=""):
    global fails
    print(("  PASS " if ok else "  FAIL ") + name + ("" if ok else "  " + str(extra)))
    fails += 0 if ok else 1


now = time.time()


def ent(sid, kind, cwd="/home/user/projects/web-shop-storefront", name="web-shop-storefront", tmux="web-shop-storefront"):
    return {"pid": 1, "sid": sid + "-0000-0000", "cwd": cwd, "name": name, "kind": kind, "status": "idle", "status_at": now,
            "started": now, "tmux": tmux if kind == "interactive" else "", "sock": ""}


bs.project_of = lambda cwd: os.path.basename(cwd)
reg = {"856cc358": ent("856cc358", "bg"), "613d0bfe": ent("613d0bfe", "interactive")}
rows = bs.merge_registry([], reg, now)
check("a bg copy folds into the interactive session: one row", len(rows) == 1 and rows[0]["sid"] == "613d0bfe", [r["sid"] for r in rows])
rows = bs.merge_registry([], {"856cc358": ent("856cc358", "bg"), "ecd61f3c": ent("ecd61f3c", "bg")}, now)
check("with no other session in the project, the first bg row still shows (and only one)", len(rows) == 1, [r["sid"] for r in rows])
other = ent("aaaaaaaa", "bg", cwd="/home/user/projects/other", name="other")
rows = bs.merge_registry([], {"613d0bfe": ent("613d0bfe", "interactive"), "aaaaaaaa": other}, now)
check("a bg session in a different project is its own row", len(rows) == 2, [r["sid"] for r in rows])
print("ok: bg fold (%d failing)" % fails)
sys.exit(1 if fails else 0)
