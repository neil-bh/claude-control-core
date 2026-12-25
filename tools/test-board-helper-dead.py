#!/usr/bin/env python3
"""A helper whose transcript went quiet (or ended on an API error) is no longer listed as running
(server/bin/board_snapshot.py helper_dead; yt-guardian's 'running for days' helpers, 19 Dec 2026)."""
import json, os, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "server", "bin"))
import board_snapshot as bs

fails = 0
def check(name, cond):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name)
    fails += 0 if cond else 1

d = tempfile.mkdtemp(prefix="helper-dead-")
NOW = time.time()
def mk(name, rows, age):
    p = os.path.join(d, name)
    with open(p, "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    os.utime(p, (NOW - age, NOW - age))
    return p
ok = [{"type": "assistant", "message": {"content": "hi"}}, {"type": "file-history-snapshot"}]
err = [{"type": "assistant", "message": {"content": "x"}},
       {"type": "assistant", "isApiErrorMessage": True, "error": "rate_limit"}, {"type": "last-prompt"}]
check("fresh transcript: running", not bs.helper_dead(mk("a", ok, 5), NOW))
check("quiet 10 min, normal last row: still running (a long tool call)", not bs.helper_dead(mk("b", ok, 600), NOW))
check("quiet over 30 min: dead", bs.helper_dead(mk("c", ok, 31 * 60), NOW))
check("rate_limit last row, just written: not yet dead", not bs.helper_dead(mk("d", err, 30), NOW))
check("rate_limit last row, quiet 3 min: dead", bs.helper_dead(mk("e", err, 180), NOW))
check("missing transcript proves nothing", not bs.helper_dead(os.path.join(d, "nope"), NOW))
sys.exit(1 if fails else 0)
