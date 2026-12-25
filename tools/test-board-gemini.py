#!/usr/bin/env python3
"""board_gemini: the worker's run log and process list become helpers, feed lines and a usage summary. No real
worker, no real log: BOARD_GEMINI_DIR is a temp folder."""
import atexit, json, os, shutil, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "server", "bin"))
work = tempfile.mkdtemp(prefix="gem-")
os.environ["BOARD_GEMINI_DIR"] = work
atexit.register(shutil.rmtree, work, True)
import board_gemini as g

fails = []


def check(name, ok, got=""):
    print(("  PASS " if ok else "  FAIL ") + name + ("" if ok else f"  [{got}]"))
    ok or fails.append(name)


now = time.time()
stamp = lambda t: time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(t))
os.makedirs(os.path.join(work, "logs"))
with open(os.path.join(work, "logs", "runs.jsonl"), "w") as f:
    f.write("not json\n[1]\n")
    for i, (status, ago) in enumerate((("OK", 100), ("QUOTA_EXHAUSTED", 50))):
        f.write(json.dumps({"ts": stamp(now - ago), "task_id": f"g{i}", "type": "review", "status": status,
                            "seconds": 90, "tokens": 1000, "caller_dir": "/p/alpha", "prompt": "SECRET"}) + "\n")

past = g.finished()
check("good rows read, junk lines skipped", [r["id"] for r in past] == ["g0", "g1"], past)
check("nothing but the listed fields (never a prompt)", "SECRET" not in json.dumps(past))
check("start is end minus seconds", past[0]["end"] - past[0]["start"] == 90, past[0])
check("a task command line is recognised", g.parse(["python3", "/x/agy-worker", "--type", "review", "--tier=deep", "q"]) == ("review", "deep", "gemini-4-neon"))
check("build is its own kind", g.parse(["/x/agy-worker", "build", "--cwd", ".", "q"]) == ("build", "", "gemini-4-carbon"))
check("prompt text never becomes a kind or tier", g.parse(["agy-worker", "--type", "my secret words", "--", "--tier=deep"]) == ("task", "", "gemini-4-carbon"))
check("--model wins over the tier", g.parse(["agy-worker", "--tier", "fast", "--model", "gemini-4-argon-high"])[2] == "gemini-4-argon-high")
check("status, log and other programs are not tasks", not any(g.parse(a) for a in (
    ["python3", "/x/agy-worker", "status"], ["python3", "/x/agy-worker", "log"], ["grep", "-r", "agy-worker"])))

row = {"project": "alpha", "state": "working", "since": now, "sid": "abc", "who": "alpha", "helper_list": [], "span_list": []}
events, done = [], []
g.merge([row], events, done, now, 86400, lambda d: os.path.basename(d),
        [{"id": "p1", "kind": "build", "tier": "deep", "start": int(now - 10), "dir": "/p/alpha"},
         {"id": "p2", "kind": "review", "tier": "", "start": int(now - 5), "dir": "/p/nosession"}], past)
check("a running task is a helper of its session", [h["type"] for h in row["helper_list"]] == ["Gemini build"], row["helper_list"])
check("finished runs are spans and history", len(row["span_list"]) == 2 and len(done) == 2, done)
check("a failure says why", any("failed (quota exhausted)" in e["text"] for e in events), [e["text"] for e in events])
check("a folder with no session stays off the page", not any(e["project"] == "nosession" for e in events))
s = g.summary(now)
check("today's runs, failures and tokens", s["runs"] <= 2 and s["failed"] <= 1 and s["quota"] is None and s["running"] == 0, s)
check("today by model", all(set(m) == {"runs", "tokens"} for m in s["models"].values()) and "compute" in s, s)
fake = os.path.join(work, "colab-gpu")
for body, want in (('{"ok": true, "balance": 360.0, "rate_per_hr": 1.32, "active_assignments": 1, "hours_remaining": 272.7, "as_of": "2026-12-13T00:32:41+0000"}', 360.0),
                   ('{"ok": false, "error": "not signed in"}', 360.0), ("nonsense", 360.0)):
    with open(fake, "w") as f:
        f.write("#!/bin/sh\necho '%s'\n" % body)
    os.chmod(fake, 0o700)
    g.COLAB = fake
    g._fetch_compute()
    check("compute units read, and a bad answer keeps the last one", g._CU["data"]["balance"] == want and g._CU["data"]["active"] == 1 and g._CU["data"]["at"] > 0, g._CU["data"])
# nothing configured: no Colab helper means no compute reading and colab False; the Gemini flag follows the worker home
_keep = g.COLAB
g.COLAB = os.path.join(work, "no-such-colab")
s2 = g.summary(now)
check("no Colab helper: compute None, colab False, gemini True", s2["compute"] is None and s2["colab"] is False and s2["gemini"] is True, s2)
check("a Colab helper that exists turns colab on", (setattr(g, "COLAB", fake), g.summary(now)["colab"])[1] is True)
g.COLAB = _keep
d_run, d_fin, d_sum = g.demo(now)
check("the demo shows both tiles", d_sum["gemini"] is True and d_sum["colab"] is True)
# ---------------------------------------------------------------- recent runs, one result, builder branches
import subprocess
genv = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
            GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
git = lambda *a: subprocess.run(["git", *a], check=True, capture_output=True, text=True, env=genv).stdout.strip()
os.environ["BOARD_GEMINI_DIR"] = work
src = os.path.join(work, "src", "my project")  # a space: the worker does not quote the path in review_command
git("init", "-q", "-b", "main", src)
git("-C", src, "commit", "-q", "--allow-empty", "-m", "base")


def put(tid, **res):
    d = os.path.join(work, "runs", tid)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "result.json"), "w") as f:
        json.dump(dict({"task_id": tid, "status": "OK", "model": "gemini-4-carbon-medium"}, **res), f)
    for name in ("prompt.txt", "stdout.json", "stderr.txt"):
        with open(os.path.join(d, name), "w") as f:
            f.write("SECRET-PROMPT")


def log(tid, kind, ago, status="OK", **more):
    with open(os.path.join(work, "logs", "runs.jsonl"), "a") as f:
        f.write(json.dumps(dict({"ts": stamp(now - ago), "task_id": tid, "type": kind, "status": status, "seconds": 9,
                                 "model": "gemini-4-neon-high", "caller_dir": src}, **more)) + "\n")


def build(tid, change=False):
    """A build as the worker leaves it: a branch in builds/<tid>/repo.git and the command to fetch it."""
    tree = os.path.join(work, "tree-" + tid)
    git("clone", "-q", "--no-local", src, tree)
    git("-C", tree, "checkout", "-q", "-b", "gemini/" + tid)
    if change:  # a real edit, so a squash of it has something to carry
        with open(os.path.join(tree, tid + ".txt"), "w") as f:
            f.write(tid + "\n")
        git("-C", tree, "add", tid + ".txt")
    git("-C", tree, "commit", "-q", "--allow-empty", "-m", "Gemini builder: SECRET-PROMPT " + tid)
    repo = os.path.join(work, "builds", tid, "repo.git")
    os.makedirs(os.path.dirname(repo))
    shutil.move(os.path.join(tree, ".git"), repo)
    ref = f"gemini/{tid}"
    put(tid, task_type="build", branch=ref, base="abc", diffstat="1 file changed", review_flags=["symbolic link: x"],
        report="done", repo=repo, review_command=f"git -C {src} fetch -q {repo} {ref}:{ref} && git -C {src} diff abc...{ref}")
    return repo


log("old-build", "build", 5000, cwd=".")
repo = build("old-build")
for i in range(10):
    log(f"r{i}", "review", 1000 - i)
put("r9", result={"summary": "s" * 9000, "findings": [{"title": "<img src=x>", "detail": "d", "severity": "high", "evidence": "e"}, "plain"],
                  "recommendations": ["do"], "risks": [{"risk": "a", "why": "b"}], "confidence": "low"}, prompt_chars=5)
log("broken", "review", 1, "TIMEOUT")
lst = g.recent()
ids = [r["id"] for r in lst["runs"]]
check("about eight runs, a waiting branch first even when old", len(ids) == 8 and ids[0] == "old-build" and ids[1] == "broken" and ids[2] == "r9", ids)
check("and it is counted", lst["waiting"] == 1 and lst["runs"][0]["state"] == "waiting", lst)
check("project folder, model family, took, ok/failed", lst["runs"][0]["project"] == "my project" and lst["runs"][1]["family"] == "Neon"
      and lst["runs"][1]["secs"] == 9 and lst["runs"][1]["ok"] is False, lst["runs"][:2])


def state():
    return g.detail("old-build")["state"]


def files():
    return sorted((p, os.stat(os.path.join(p, n)).st_mtime_ns, n) for p, _, ns in os.walk(src) for n in ns)


before = files()
check("tip not in the project: waiting for review", state() == "waiting", state())
check("asking writes nothing in the project", files() == before)
git("-C", src, "fetch", "-q", repo, "gemini/old-build:gemini/old-build")
check("branch in the project, not in HEAD: fetched, not merged", state() == "fetched", state())
git("-C", src, "branch", "-q", "-D", "gemini/old-build")
check("object there, branch gone: looked at", state() == "looked", state())
git("-C", src, "fetch", "-q", repo, "gemini/old-build:gemini/old-build")
git("-C", src, "merge", "-q", "--ff-only", "gemini/old-build")
check("tip an ancestor of HEAD: merged", state() == "merged", state())
build("gone-build")
log("gone-build", "build", 3, cwd=src)
shutil.rmtree(os.path.join(work, "builds", "gone-build"))
d = g.detail("gone-build")
check("a pruned build is said plainly", d["pruned"] is True and d["state"] == "pruned", d)
shutil.rmtree(os.path.join(work, "builds", "old-build"))
d = g.detail("old-build")
check("pruned but merged earlier: still merged", d["pruned"] and d["state"] == "merged", d)
sq = build("sq-build", change=True)
git("-C", src, "fetch", "-q", sq, "gemini/sq-build:gemini/sq-build")
git("-C", src, "commit", "-q", "--allow-empty", "-m", "something else landed first")
check("a real edit not yet merged: fetched, not merged", g.detail("sq-build")["state"] == "fetched")
git("-C", src, "merge", "-q", "--squash", "gemini/sq-build")
git("-C", src, "commit", "-q", "-m", "squashed in")
check("squash-merged: merged", g.detail("sq-build")["state"] == "merged", g.detail("sq-build").get("state"))
git("-C", src, "branch", "-q", "-D", "gemini/sq-build")
check("squash-merged, branch then deleted: still merged", g.detail("sq-build")["state"] == "merged")
build("lost-build")
put("lost-build", branch="gemini/lost-build", review_command="git -C /nowhere/at/all fetch -q x y:y")
check("a project that is not there is unknown, never waiting", g.detail("lost-build")["state"] == "unknown")

code, out = g.read("r9")
run = out["run"]
check("a result: findings, lists, caps", code == 200 and len(run["findings"]) == 2 and run["findings"][1]["detail"] == "plain"
      and run["risks"] == ["a · b"] and len(run["summary"]) == 4000 and run["cut"], run)
check("never the prompt, the raw output or the commit message", "SECRET-PROMPT" not in json.dumps([out, g.read("gone-build"), g.read()]))
for bad in ("../r9", "..", "a/b", "r9\n", "x" * 81, 7, ["r9"]):
    check(f"refused as an id: {bad!r:.20}", g.read(bad)[0] == 400, g.read(bad))
check("an unknown id is 404", g.read("nothing-here")[0] == 404)
os.makedirs(os.path.join(work, "elsewhere"))
with open(os.path.join(work, "elsewhere", "result.json"), "w") as f:
    json.dump({"status": "OK", "response": "OUTSIDE"}, f)
os.symlink(os.path.join(work, "elsewhere"), os.path.join(work, "runs", "link"))
check("a link out of runs/ is not followed", g.read("link")[0] == 404 and g._result(work, "link") is None)
put("huge", response="z" * (g.RESULT_MAX + 1))
log("huge", "review", 2)
check("an oversized result is not read", g.detail("huge")["gone"] is True)

dl = g.read(demo=True)[1]
check("demo: a waiting build, a review and a failure, each with a result", dl["waiting"] == 1 and len(dl["runs"]) == 3
      and any(not r["ok"] for r in dl["runs"]) and all(g.read(r["id"], demo=True)[0] == 200 for r in dl["runs"]), dl)

# the route: the same gate as the history read (owner through Tailscale, same origin, a device token)
os.environ.update(BOARD_OWNER_LOGIN="owner@test", BOARD_CONTROL_AUDIT=os.path.join(work, "audit.log"))
import board_auth, board_control


class H:
    client_address = ("127.0.0.1", 1)

    def __init__(self, **headers):
        self.headers = headers


post = lambda h, body: board_control.handle_post(h, "/api/control/gemini-runs", body)
own = {"Tailscale-User-Login": "owner@test", "X-Board": "1"}
check("the owner gets the list", post(H(**own), {})[0] == 200)
check("a visitor is refused", post(H(**{"X-Board": "1"}), {})[0] == 403 and post(H(**dict(own, **{"Tailscale-User-Login": "x@y"})), {"id": "r9"})[0] == 403)
check("another origin is refused", post(H(**{"Tailscale-User-Login": "owner@test"}), {})[0] == 403)
check("the same sign-in class as history", board_auth.explicit("/api/control/gemini-runs")
      and board_auth.classify("POST", "/api/control/gemini-runs") == board_auth.classify("POST", "/api/control/history") == "owner")

os.environ.pop("BOARD_GEMINI_DIR")
os.environ["CLAUDE_ACTIVITY_DIR"] = work
check("a sandboxed board never reads the real worker", g.home() is None and g.summary(now) is None and g.running() == [])

if fails:
    sys.exit(f"FAILED: {len(fails)}")
print("OK: all gemini checks passed")
