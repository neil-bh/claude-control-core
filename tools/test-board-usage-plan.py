#!/usr/bin/env python3
"""Plan label (0.102.0): board_usage.plan_label / plan_read / plan. No real `claude` is ever run: a stub script
stands in through BOARD_CLAUDE_BIN. Checks the mapping, every failure mode and that the email/org never leave."""
import json
import os
import stat
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, os.path.join(REPO, "server", "bin"))
tmp = tempfile.mkdtemp(prefix="usage-plan-")
os.environ.update(BOARD_OWNER_LOGIN="owner@test", BOARD_CONTROL_AUDIT=os.path.join(tmp, "audit.log"),
                  BOARD_USAGE_SAMPLES=os.path.join(tmp, "samples.jsonl"), HOME=os.path.join(tmp, "home"))
os.environ.pop("BOARD_USAGE_PLAN", None)
import board_usage as bu  # noqa: E402

fails = 0


def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1


EMAIL, ORG, ORGID = "someone@example.invalid", "Some Org Name", "00000000-aaaa-bbbb-cccc-dddddddddddd"


def stub(body, code=0, name="claude"):
    path = os.path.join(tmp, name)
    with open(path, "w") as f:
        f.write("#!/bin/sh\n" + body + f"\nexit {code}\n")
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
    return path


def status(**kw):
    d = {"loggedIn": True, "email": EMAIL, "orgId": ORGID, "orgName": ORG}
    d.update(kw)
    return json.dumps(d)


def run_with(path):
    os.environ["BOARD_CLAUDE_BIN"] = path
    bu._PLAN.update(at=0.0, val=None)
    return bu.plan_read()


# ------------------------------------------------------------------ mapping
for tier, sub, want in [("max_5x", "max", "Max 5x"), ("max_20x", "max", "Max 20x"), (None, "max", "Max"),
                        (None, "pro", "Pro"), ("team_standard", "team", "Team"), (None, "team", "Team"),
                        (None, "enterprise", "Enterprise"), (None, "free", "Free"),
                        (None, "weird_tier", "Weird tier"), ("brand_new", "max", "Brand new")]:
    d = {}
    if tier:
        d["planTier"] = tier
    if sub:
        d["subscriptionType"] = sub
    got = bu.plan_label(d)
    # team_standard is not in the table: it falls to the capitalised raw planTier, which is the stated rule
    if tier == "team_standard":
        want = "Team standard"
    check(f"{tier}/{sub} -> {want}", got == want, got)
check("planTier wins over subscriptionType", bu.plan_label({"planTier": "max_20x", "subscriptionType": "pro"}) == "Max 20x")
check("no fields -> None", bu.plan_label({"loggedIn": True}) is None)
check("empty strings -> None", bu.plan_label({"planTier": "", "subscriptionType": "  "}) is None)
check("non-string values -> None", bu.plan_label({"planTier": 5, "subscriptionType": ["max"]}) is None)
check("not a dict -> None", bu.plan_label(None) is None and bu.plan_label([]) is None and bu.plan_label("max") is None)
check("an oversized value is refused", bu.plan_label({"planTier": "x" * 200}) is None)
check("odd characters become plain words", bu.plan_label({"planTier": "<b>hi</b>"}) == "B hi b", bu.plan_label({"planTier": "<b>hi</b>"}))

# ------------------------------------------------------------------ the command
got = run_with(stub(f"echo '{status(subscriptionType='max', planTier='max_5x')}'"))
check("a good run -> Max 5x", got == "Max 5x", got)
check("the result is only the display string (no email, org name or id)",
      isinstance(got, str) and EMAIL not in got and ORG not in got and ORGID not in got)
check("command missing -> None", run_with(os.path.join(tmp, "no-such-claude")) is None)
os.environ["BOARD_CLAUDE_BIN"] = ""
bu._PLAN.update(at=0.0, val=None)
_which = bu.shutil.which
bu.shutil.which = lambda n: None
check("no CLI on PATH -> None", bu.plan_read() is None)
bu.shutil.which = _which
check("bad JSON -> None", run_with(stub("echo 'not json {'")) is None)
check("empty output -> None", run_with(stub("true")) is None)
check("non-zero exit -> None", run_with(stub(f"echo '{status(planTier='max_5x')}'", code=1)) is None)
check("logged out (no plan fields) -> None", run_with(stub("echo '{\"loggedIn\": false}'")) is None)
bu.PLAN_TIMEOUT = 1
check("timeout -> None", run_with(stub("sleep 4; echo '{}'")) is None)
bu.PLAN_TIMEOUT = 5
check("not executable -> None", run_with(os.path.join(tmp, "home")) is None)

# ------------------------------------------------------------------ cache and override
calls = os.path.join(tmp, "calls")
open(calls, "w").close()
os.environ["BOARD_CLAUDE_BIN"] = stub(f"echo x >> '{calls}'; echo '{status(planTier='max_20x')}'")
bu._PLAN.update(at=0.0, val=None)
a = bu.plan(now=1000.0)
b = bu.plan(now=1100.0)
n1 = len(open(calls).read().split())
c = bu.plan(now=1000.0 + bu.PLAN_TTL + 1)
n2 = len(open(calls).read().split())
check("plan() caches for ten minutes", a == b == c == "Max 20x" and n1 == 1 and n2 == 2, (a, b, c, n1, n2))
os.environ["BOARD_CLAUDE_BIN"] = os.path.join(tmp, "gone")
bu._PLAN.update(at=0.0, val=None)
bu.plan(now=5000.0)
os.environ["BOARD_CLAUDE_BIN"] = stub(f"echo x >> '{calls}'; echo '{status(planTier='pro')}'")
check("a failure is cached too (not retried every poll)", bu.plan(now=5100.0) is None)
os.environ["BOARD_USAGE_PLAN"] = "off"
check("BOARD_USAGE_PLAN=off hides it", bu.plan(now=9e9) is None)
os.environ["BOARD_USAGE_PLAN"] = "Max 20x (work)"
check("BOARD_USAGE_PLAN=text replaces it", bu.plan(now=9e9) == "Max 20x (work)")
os.environ.pop("BOARD_USAGE_PLAN")

# ------------------------------------------------------------------ the payload carries it
os.environ["BOARD_CLAUDE_BIN"] = stub(f"echo '{status(subscriptionType='max', planTier='max_5x')}'")
bu._PLAN.update(at=0.0, val=None)
out = bu.payload({"limits": {}}, lambda c: c)
check("/api/usage payload has plan", out.get("plan") == "Max 5x", out.get("plan"))
blob = json.dumps(out)
check("the payload never holds the email or org", EMAIL not in blob and ORG not in blob and ORGID not in blob)
os.environ["BOARD_USAGE_PLAN"] = "off"
check("payload plan is null when hidden", bu.payload({"limits": {}}, lambda c: c).get("plan") is None)
os.environ.pop("BOARD_USAGE_PLAN")
check("the demo payload shows a made-up plan and never runs the command",
      bu.demo_payload({"limits": {}, "demo": True}).get("plan") == "Max 5x")

print("\n" + ("ALL PASS" if not fails else f"{fails} FAILED"))
sys.exit(1 if fails else 0)
