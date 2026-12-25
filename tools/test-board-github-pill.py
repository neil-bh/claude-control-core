#!/usr/bin/env python3
"""The Open picker's GitHub pill: state per project folder from fake git/gh stubs on PATH (no network, no real gh)."""
import os, subprocess, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "server", "bin"))
import board_github as g  # noqa: E402

fails = 0
def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1

root = tempfile.mkdtemp(prefix="ghpill-")
stubs = os.path.join(root, "bin"); os.makedirs(stubs)
log = os.path.join(root, "gh.log")
def stub(name, body):
    p = os.path.join(stubs, name)
    open(p, "w").write("#!/bin/bash\n" + body + "\n"); os.chmod(p, 0o755)
# fake git: the remote comes from a file `remote` in the -C dir
stub("git", 'd="$2"; [ -f "$d/remote" ] && { cat "$d/remote"; exit 0; }; exit 2')
def gh_ok():
    stub("gh", 'echo "$*" >> %s\n'
         'if [ "$1 $2" = "repo list" ]; then echo \'[{"nameWithOwner":"acme/priv","visibility":"PRIVATE"},{"nameWithOwner":"acme/pub","visibility":"PUBLIC"}]\'; exit 0; fi\n'
         'if [ "$1 $2" = "repo view" ]; then echo \'{"visibility":"PUBLIC"}\'; exit 0; fi; exit 1' % log)
gh_ok()
os.environ["PATH"] = stubs + os.pathsep + os.environ["PATH"]

def proj(name, remote=None, repo=True):
    d = os.path.join(root, name); os.makedirs(d)
    if repo: os.makedirs(os.path.join(d, ".git"))
    if remote: open(os.path.join(d, "remote"), "w").write(remote + "\n")
    return d
def calls(): return open(log).read().splitlines() if os.path.exists(log) else []

check("url forms parse", g.parse("git@github.com:acme/priv.git") == ("acme", "priv") and g.parse("https://github.com/acme/pub") == ("acme", "pub")
      and g.parse("https://x@github.com/acme/pub.git/") == ("acme", "pub") and g.parse("git@gitlab.com:a/b.git") is None)
a, b, c, d = proj("a", "git@github.com:acme/priv.git"), proj("b", "https://github.com/acme/pub.git"), proj("c"), proj("d", repo=False)
check("private (ssh url)", g.info(a, wait=True).get("state") == "private", str(g.info(a, wait=True)))
check("public (https url)", g.info(b, wait=True).get("state") == "public")
check("local only: a repo with no remote", g.info(c, wait=True) == {"state": "local"})
check("not a repo", g.info(d, wait=True) == {"state": "none"})
check("a non-GitHub remote is 'remote'", g.info(proj("e", "git@gitlab.com:a/b.git"), wait=True) == {"state": "remote"})
check("one gh repo list per owner, not per repo", [x for x in calls() if x.startswith("repo list")] == ["repo list acme --json nameWithOwner,visibility --limit 300"], str(calls()))
f = proj("f", "git@github.com:acme/other.git")
check("an owner-list miss falls back to one repo view", g.info(f, wait=True).get("state") == "public" and sum(x.startswith("repo view") for x in calls()) == 1, str(calls()))
n = len(calls()); g.info(a, wait=True); g.info(b, wait=True); g.info(f, wait=True)
check("cache: no more gh calls inside the TTL", len(calls()) == n, str(calls()))
g.reset(); g.TTL = 0.2; n = len(calls())
g.info(a, wait=True); n1 = len(calls()); time.sleep(0.3); g.info(a, wait=True)
check("cache expires after the TTL", n1 > n and len(calls()) > n1)
g.TTL = 600
# gh failing: neutral GitHub pill, no crash
g.reset(); stub("gh", "exit 1")
check("gh failing: neutral 'github' state", g.info(a, wait=True).get("state") == "github")
# gh missing
g.reset(); os.remove(os.path.join(stubs, "gh"))
bare = os.path.join(root, "bare"); os.makedirs(bare)
for tool in ("bash", "cat", "sleep"): os.symlink(subprocess.check_output(["which", tool], text=True).strip(), os.path.join(bare, tool))
os.environ["PATH"] = bare + os.pathsep + stubs  # git stub and basic tools, no gh
st = g.info(a, wait=True)
check("gh missing: neutral 'github' state, no crash", st.get("state") == "github" and st.get("owner") == "acme", str(st))
# off the request path: a slow gh must not block info()
g.reset(); gh_slow = os.path.join(stubs, "gh"); open(gh_slow, "w").write("#!/bin/bash\nsleep 3\necho '[]'\n"); os.chmod(gh_slow, 0o755)
t = time.time(); st = g.info(a)
check("a slow gh does not block the request", time.time() - t < 1.5 and st.get("state") == "github", "%.2fs %s" % (time.time() - t, st))
# dates for the picker's Started / Last active columns: real git in a throwaway repo, and a folder fallback
os.environ["PATH"] = os.environ.get("PATH", "")
real = subprocess.run(["bash", "-c", "command -v git"], capture_output=True, text=True, env={"PATH": "/usr/bin:/bin"}).stdout.strip()
if real:
    rd = os.path.join(root, "realrepo"); os.makedirs(rd)
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t", PATH="/usr/bin:/bin")
    def git(*a, when=None):
        e = dict(env, **({"GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when} if when else {}))
        subprocess.run([real, "-C", rd] + list(a), check=True, capture_output=True, env=e)
    git("init", "-q"); open(os.path.join(rd, "f"), "w").write("1")
    git("add", "f"); git("commit", "-qm", "one", when="2026-01-02T10:00:00Z")
    open(os.path.join(rd, "f"), "w").write("2"); git("commit", "-qam", "two", when="2026-03-04T10:00:00Z")
    os.environ["PATH"] = "/usr/bin:/bin"; g.reset()
    dd = g.dates(rd)
    check("dates: started = first commit, active = last commit", dd.get("started") == 1767348000 and dd.get("active") == 1772618400, str(dd))
os.environ["PATH"] = bare + os.pathsep + stubs
plain = proj("plain", repo=False)
check("dates: a folder that is not a repo reports its own modified time", abs(g.dates(plain).get("active", 0) - os.path.getmtime(plain)) < 2 and "started" not in g.dates(plain))
check("dates: a missing folder is empty, not an error", g.dates(os.path.join(root, "nope")) == {})
print("FAIL" if fails else "ok"); sys.exit(1 if fails else 0)
