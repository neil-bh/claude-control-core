#!/usr/bin/env python3
"""Proves the header pill's 'not live yet' signal (server/bin/board_pending.py): restart by mtime, unpushed count against a bare
upstream, uncommitted tracked changes, apps newer than published, the cache, and every failure meaning no signal."""
import os, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "server", "bin"))
import board_pending as bp  # noqa: E402

fails = 0
def check(n, c):
    global fails
    print(("  PASS " if c else "  FAIL ") + n)
    fails += 0 if c else 1

tmp = tempfile.mkdtemp(prefix="pending-test-", dir=os.environ.get("TMPDIR"))
def git(cwd, *a):
    subprocess.run(["git", "-C", cwd, "-c", "user.email=t@t", "-c", "user.name=t", *a], check=True, capture_output=True)
bare, repo, nonrepo = (os.path.join(tmp, d) for d in ("bare.git", "repo", "plain"))
os.makedirs(repo); os.makedirs(nonrepo)
subprocess.run(["git", "init", "-q", "--bare", bare], check=True)
subprocess.run(["git", "init", "-q", "-b", "main", repo], check=True)
open(os.path.join(repo, "a.txt"), "w").write("1")
git(repo, "add", "a.txt"); git(repo, "commit", "-qm", "one")
check("no upstream: nothing unpushed", bp.git_counts(repo) == (0, 0))
git(repo, "remote", "add", "origin", bare); git(repo, "push", "-q", "-u", "origin", "main")
check("in step with the upstream: 0 unpushed", bp.git_counts(repo) == (0, 0))
open(os.path.join(repo, "a.txt"), "w").write("2"); git(repo, "commit", "-qam", "two")
open(os.path.join(repo, "a.txt"), "w").write("3"); git(repo, "commit", "-qam", "three")
check("two commits ahead of the bare upstream", bp.git_counts(repo)[0] == 2)
open(os.path.join(repo, "a.txt"), "w").write("4")
open(os.path.join(repo, "untracked.txt"), "w").write("x")
check("one tracked change counts, an untracked file does not", bp.git_counts(repo) == (2, 1))
check("not a repository: no signal, no error", bp.git_counts(nonrepo) == (0, 0))

b = os.path.join(tmp, "bin"); os.makedirs(os.path.join(b, "pwa"))
for f in ("board", "board_x.py", "x.js", "pwa/sw.js"):
    open(os.path.join(b, f), "w").write("x")
past = time.time() - 1000
for f in ("board", "board_x.py", "x.js", "pwa/sw.js"):
    os.utime(os.path.join(b, f), (past, past))
check("files older than the process: no restart", not bp.restart_needed(b, time.time()))
os.utime(os.path.join(b, "pwa", "sw.js"), None)
check("a pwa file newer than the process: restart", bp.restart_needed(b, time.time() - 500))
open(os.path.join(b, "notes.txt"), "w").write("x")
check("an unrelated file is ignored", not bp.restart_needed(b, time.time() + 5))
check("a missing folder: no signal", not bp.restart_needed(os.path.join(tmp, "nope"), 0))

r = bp.compute(repo=repo, bin_dir=b, started=time.time() - 500, apps_fn=lambda _r: [{"name": "Android app", "repo": "1.2.0", "published": "0.5.0"}])
check("compute carries all three", r["restart"] and r["unpushed"] == 2 and r["uncommitted"] == 1 and r["apps"][0]["repo"] == "1.2.0")
check("a failing apps probe is no signal, never an error", bp.compute(repo=repo, bin_dir=b, started=0, apps_fn=lambda _r: 1 / 0) == bp.empty())

# apps newer than published, through the real probe, on stand-in folders
os.makedirs(os.path.join(repo, "windows"), exist_ok=True)
open(os.path.join(repo, "windows", "VERSION"), "w").write("1.4.0\n")
os.environ["BOARD_WINDOWS_DIR"] = os.path.join(tmp, "nowin"); os.environ["BOARD_COMPANION_DIR"] = os.path.join(tmp, "nocomp")
os.environ["BOARD_ANDROID_SRC"] = repo
os.makedirs(os.path.join(repo, "android-auto", "app"))
open(os.path.join(repo, "android-auto", "app", "build.gradle.kts"), "w").write('versionName = "1.2.0"\n')
check("nothing published anywhere: no signal (nothing to compare)", bp.apps_unpublished(repo) == [])
import board_releases  # noqa: E402
board_releases._CACHE[board_releases.IDS["companion"]] = (time.time(), {"version": "0.5.0"}, "")
board_releases._CACHE[board_releases.IDS["windows"]] = (time.time(), {"version": "1.4.0"}, "")
a = bp.apps_unpublished(repo)
check("Android 1.2.0 in the repo vs 0.5.0 published is listed, Windows at 1.4.0 is not", a == [{"name": "Android app", "repo": "1.2.0", "published": "0.5.0"}])
board_releases._CACHE[board_releases.IDS["companion"]] = (time.time(), {"version": "1.2.0"}, "")
check("published caught up: no signal", bp.apps_unpublished(repo) == [])

# the cache: a second call inside the TTL does not probe again; a stale one answers at once
calls = []
orig = bp.compute
bp.compute = lambda *a, **k: (calls.append(1), {"restart": False, "unpushed": len(calls), "uncommitted": 0, "apps": []})[1]
bp.reset()
v1 = bp.get(now=1000.0); v2 = bp.get(now=1005.0)
check("cached within the TTL", len(calls) == 1 and v1 == v2)
bp._STATE["at"] = 1000.0 - bp.TTL - 1  # stale: the old answer returns at once
v3 = bp.get(now=1000.0)
for _ in range(50):
    if len(calls) == 2: break
    time.sleep(0.05)
check("stale: answered from cache at once, refreshed behind it", v3 == v1 and len(calls) == 2)
bp.compute = lambda *a, **k: 1 / 0
bp.reset(); check("compute blowing up: empty signal from get()", bp.get(now=5000.0) == bp.empty())
bp.compute = orig
os.environ["BOARD_PENDING_FAKE"] = '{"restart":true,"unpushed":3,"uncommitted":0,"apps":[]}'
check("BOARD_PENDING_FAKE replaces the answer", bp.get()["unpushed"] == 3)
os.environ["BOARD_PENDING_FAKE"] = "not json"
check("a bad fake is empty", bp.get() == bp.empty())
sys.exit(1 if fails else 0)
