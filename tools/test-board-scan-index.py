#!/usr/bin/env python3
"""The share store's persisted scan index (board_store._scan_meta, 0.124.0). Throwaway store only.

Proves: a cold process (empty in-memory cache) reads the index and opens no meta.json; the listing is identical with
and without the index; adding, changing and deleting an item show up on the next scan; a changed meta.json is
re-parsed even when a stale index says otherwise; a corrupt, wrong-version or foreign-root index is ignored and
rebuilt; a symlinked item folder is never listed."""
import json, os, shutil, sys, tempfile

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "server", "bin"))
fails = 0


def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1


work = tempfile.mkdtemp(prefix="board-scan-index-")
os.environ["BOARD_SHARES_DIR"] = os.path.join(work, "store")
import board_store as bs  # noqa: E402

try:
    r = bs._ensure_root()
    index = os.path.join(r, bs.SCAN_INDEX)

    def mk(i, title=None):
        sid = "item%08d" % i
        d = os.path.join(r, sid)
        os.makedirs(d, exist_ok=True)
        m = {"id": sid, "title": title or "t%d" % i, "updated": 1000.0 + i, "versions": [], "current": 1}
        with open(os.path.join(d, "meta.json"), "w") as f:
            json.dump(m, f)
        return sid

    def rewrite(sid, **kw):
        """Replace meta.json the way the module does (new file, rename over): a new inode."""
        p = os.path.join(r, sid, "meta.json")
        m = json.load(open(p))
        m.update(kw)
        with open(p + ".n", "w") as f:
            json.dump(m, f)
        os.replace(p + ".n", p)

    def cold():
        bs._META_CACHE.clear()
        return bs._scan_meta()

    def ids(scan):
        return sorted(m["id"] for m, _ in scan)

    def titles(scan):
        return {m["id"]: m["title"] for m, _ in scan}

    for i in range(40):
        mk(i)
    s1 = cold()
    check("first cold scan lists every item", len(s1) == 40)
    check("the index was written, mode 600", os.path.exists(index) and oct(os.stat(index).st_mode & 0o777) == "0o600")

    opened = []
    real = bs._load_meta
    bs._load_meta = lambda d: (opened.append(d), real(d))[1]
    try:
        s2 = cold()
        check("cache hit: a cold scan with an index opens no meta.json", not opened, len(opened))
        check("the listing is identical with the index", sorted(s2, key=lambda x: x[0]["id"]) == sorted(s1, key=lambda x: x[0]["id"]))

        sid = "item%08d" % 7
        rewrite(sid, title="changed")
        opened.clear()
        s3 = cold()
        check("change: only the changed item is re-parsed", len(opened) == 1 and titles(s3)[sid] == "changed", opened)
        opened.clear()
        s3b = cold()
        check("change: the index was refreshed (next cold scan opens nothing)", not opened and titles(s3b)[sid] == "changed")

        new = mk(100)
        opened.clear()
        s4 = cold()
        check("add: the new item shows and is the only one parsed", new in ids(s4) and len(s4) == 41 and len(opened) == 1, opened)

        shutil.rmtree(os.path.join(r, new))
        opened.clear()
        s5 = cold()
        check("delete: the item is gone", new not in ids(s5) and len(s5) == 40 and not opened)
        cold()
        check("delete: the index no longer holds it", new not in json.load(open(index))["items"])

        # a stale index entry never wins over the file on disk
        stale = json.load(open(index))
        stale["items"]["item%08d" % 3][1]["title"] = "STALE"   # signature still matches: the index is trusted for this one
        sidc = "item%08d" % 4
        stale["items"][sidc][1]["title"] = "STALE"            # but this file changes below, so its signature stops matching
        rewrite(sidc, title="fresh")
        json.dump(stale, open(index, "w"))
        s6 = cold()
        check("stale index: a changed file wins over its index entry", titles(s6)[sidc] == "fresh")

        good = open(index).read()
        for label, blob in (("corrupt", "{not json"), ("truncated", good[:50]), ("empty", ""),
                            ("wrong version", json.dumps({"v": 99, "root": r, "items": {}})),
                            ("foreign root", json.dumps({"v": bs.SCAN_INDEX_V, "root": "/elsewhere", "items": {}})),
                            ("bad entries", json.dumps({"v": bs.SCAN_INDEX_V, "root": r, "items": {"item00000001": 5}})),
                            ("not a dict", "[1,2]")):
            with open(index, "w") as f:
                f.write(blob)
            opened.clear()
            s7 = cold()
            check(f"{label} index: falls back to a full scan", len(s7) == 40 and len(opened) == 40, len(opened))
            opened.clear()
            cold()
            check(f"{label} index: rebuilt for the next scan", not opened)

        # a symlinked item folder is not listed (what the old _inside check refused)
        outside = os.path.join(work, "outside")
        os.makedirs(outside)
        with open(os.path.join(outside, "meta.json"), "w") as f:
            json.dump({"id": "item%08d" % 200, "title": "x", "updated": 1.0}, f)
        os.symlink(outside, os.path.join(r, "item%08d" % 200))
        check("a symlinked item folder is not listed", "item%08d" % 200 not in ids(cold()))
    finally:
        bs._load_meta = real

    check("_all() still sorts newest first", [m["id"] for m in bs._all()][0] == "item%08d" % 39)
finally:
    shutil.rmtree(work, ignore_errors=True)
print("FAIL: %d scan index check(s)" % fails if fails else "OK: all scan index checks passed")
sys.exit(1 if fails else 0)
