#!/usr/bin/env python3
"""Auth enforcement and the /api/auth/ API (server/bin/board_auth.py; 0.76.0, phase 2 of docs/plans/2026-11-20-auth.md).
Throwaway everything: a board on 127.0.0.1 with its own HOME, config dir (BOARD_CONFIG_DIR), auth state (BOARD_AUTH_DIR),
BOARD_NO_PUSH; the real board, tmux, ~/.config/claude-board and ~/.local/state/claude-board are never touched.
Proves: every route in the board's source has an explicit class (a new route cannot be silently public); off changes
nothing; observe only logs; on allows and refuses each class with and without a device and a step-up; bootstrap is
one-shot; enrol -> approve -> claim; cookie flags; the local token; the rate limit over HTTP; revoke bites on the next
request; the CLI mode switch refuses `on` without a device and TOTP; Telegram notices carry name and time only; no token,
code or secret in any log or audit line."""
import glob
import http.client
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import importlib.machinery

HERE = os.path.dirname(os.path.realpath(__file__))
BIN = os.path.join(HERE, "..", "server", "bin")
sys.path.insert(0, BIN)
work = tempfile.mkdtemp(prefix="board-auth-http-")
CFG, ST, HOME = os.path.join(work, "config"), os.path.join(work, "state"), os.path.join(work, "home")
os.makedirs(HOME)
os.environ.update(BOARD_CONFIG_DIR=CFG, BOARD_AUTH_DIR=ST, BOARD_OWNER_LOGIN="owner@test", HOME=HOME)
os.environ.pop("BOARD_AUTH", None)
os.environ["BOARD_NO_PUSH"] = "1"  # nothing here may reach a real Telegram chat
import board_auth as A  # noqa: E402

fails = 0


def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1


# ------------------------------------------------------------------ 1. the route table: every route has a class
def route_literals():
    seen = set()
    pat = re.compile(r'\b(path|p|sub|rest|route|self\.path)\b\s*(==|!=|in\b|\.startswith|\.endswith)|startswith\(\(?"/|BRIDGE_PATHS|PWA_FILES|STATIC|^\s+"/[a-z]')
    for f in [os.path.join(BIN, "board")] + sorted(glob.glob(os.path.join(BIN, "board_*.py"))):
        if f.endswith("board_auth.py"):
            continue
        for line in open(f, encoding="utf-8"):
            if pat.search(line):
                for m in re.findall(r'"(/[A-Za-z0-9_/.\-]*)"', line):
                    seen.add(m)
    # indirection: a route held in a module constant (board_themes.PREFIX) is checked as its own literal
    sys.path.insert(0, BIN)
    import board_themes
    seen.add(board_themes.PREFIX)
    return seen


lits = route_literals()
check("the route scan found the board's routes", len(lits) > 60 and "/api/control/prompt" in lits and "/api/files/feed" in lits, str(len(lits)))
DISPATCH = {"/api/control/", "/api/control/received/", "/api/control/secrets/"}  # dispatcher prefixes: each child route is its own literal
unc = sorted(p for p in lits if not (A.explicit(p) or (p.endswith("/") and p not in DISPATCH and A.explicit(p + "x"))) and p not in DISPATCH)
check("every route literal in the board's source has an explicit class", not unc, str(unc))
main = importlib.machinery.SourceFileLoader("boardmain", os.path.join(BIN, "board")).load_module()
unc2 = sorted(k for k in main.PWA_FILES if not A.explicit(k))
check("every entry of the board's real PWA_FILES table has an explicit class", len(main.PWA_FILES) > 30 and not unc2, str(unc2))
check("PWA_FILES entries are public (static files only)", all(A.classify("GET", k) == "public" for k in main.PWA_FILES))
for kind in ("files", "secrets"):
    mod = __import__("board_files" if kind == "files" else "board_secrets_app")
    check(f"every {kind} static route is public and explicit", all(A.explicit(k) and A.classify("GET", k) == "public" for k in mod.STATIC))
check("the styles' /theme/ stylesheet and fonts are public and explicit (sign-in needs them)", all(A.explicit(k) and A.classify("GET", k) == "public" for k in ("/theme/bridge-0123abcd.css", "/theme/fonts/antonio.woff2")))
check("an unlisted path is owner (closed) and flagged unclassified", A.classify("GET", "/zz-new") == "owner" and not A.explicit("/zz-new"))
check("a lookalike prefix is not swallowed (/filesx, /termx)", not A.explicit("/filesx") and not A.explicit("/termx"))
C = A.classify
check("class table: terminal typing, Secrets reveal and send, End, installs, Devices, approvals are sensitive",
      all(C("POST", p) == "sensitive" for p in ("/api/control/prompt", "/api/control/secrets/reveal", "/api/control/secrets/send",
                                                "/api/control/end", "/api/control/apps/RBVControl.exe", "/api/control/companion/apk",
                                                "/api/auth/devices", "/api/auth/devices/revoke", "/api/auth/approve", "/term/ws")))
check("class table: Files, Secrets list, controls, voice, usage detail are owner",
      all(C("GET", p) == "owner" for p in ("/files/", "/api/files/feed", "/api/control/secrets", "/secrets/", "/api/control/profiles",
                                           "/api/control/speak", "/api/control/tts/x", "/api/usage", "/api/control/shares", "/s/abc")))
check("class table: Overview reads are read, enrol and status are reachable by an unenrolled device",
      C("GET", "/") == "read" and C("GET", "/api/state") == "read" and C("GET", "/events") == "read"
      and C("POST", "/api/auth/enrol") == "enrol" and C("GET", "/api/auth/status") == "enrol" and C("POST", "/api/auth/claim") == "enrol"
      and C("GET", "/api/control/whoami") == "enrol")

# ------------------------------------------------------------------ 2. a throwaway board
s_ = socket.socket()
s_.bind(("127.0.0.1", 0))
port = s_.getsockname()[1]
s_.close()
TPL = os.path.join(work, "tpl")
os.makedirs(os.path.join(TPL, "profiles", "python"))
json.dump({"description": "Python."}, open(os.path.join(TPL, "profiles", "python", "profile.json"), "w"))
CTL_AUDIT = os.path.join(work, "control-audit.log")
LOGS = (os.path.join(work, "board.out"), os.path.join(work, "board.err"))
env = dict(os.environ, BOARD_TEMPLATE_DIR=TPL, BOARD_CONTROL_AUDIT=CTL_AUDIT, BOARD_NO_PUSH="1", BOARD_USAGE_SAMPLER="0",
           BOARD_TTYD="127.0.0.1:1", BOARD_TAILNET_NAME="box.tail1.ts.net,box")  # the terminal relay must never reach the real ttyd (0.79.0)
env.pop("BOARD_AUTH", None)
srv = subprocess.Popen([os.path.join(BIN, "board"), "--serve", f"127.0.0.1:{port}"], env=env,
                       stdout=open(LOGS[0], "w"), stderr=open(LOGS[1], "w"))
secrets_seen = []  # every token, code and secret that was handed out: none may reach a log


def req(method, path, headers=None, body=None, raw=False):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=120)  # a cold board takes ~18 s for its first page
    h = dict(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    c.request(method, path, body=data, headers=h)
    r = c.getresponse()
    txt = r.read().decode("utf-8", "replace")
    out = (r.status, txt, r.getheaders())
    c.close()
    return out


def jreq(method, path, headers=None, body=None):
    code, txt, hdrs = req(method, path, headers, body)
    try:
        return code, json.loads(txt), hdrs
    except ValueError:
        return code, txt, hdrs


OWN = {"Tailscale-User-Login": "owner@test", "X-Board": "1"}
STRANGER = {"Tailscale-User-Login": "x@y", "X-Board": "1"}
ANON = {"X-Board": "1"}


def cookie_of(hdrs):
    return [v for k, v in hdrs if k.lower() == "set-cookie"]


def cli(*args, env_extra=None):
    e = dict(os.environ, **(env_extra or {}))
    e.pop("BOARD_AUTH", None)
    return subprocess.run([sys.executable, os.path.join(BIN, "claude-control"), "auth", *args], capture_output=True, text=True, env=e)


def boot_code():
    """A bootstrap code minted the way Nell does it: on this computer, into a mode-600 file (never printed)."""
    f = os.path.join(work, "boot-code.txt")
    r = cli("bootstrap", "--out", f)
    assert r.returncode == 0, r.stderr
    code = open(f).read().strip()
    secrets_seen.append(code)
    return code


def audit_text():
    try:
        return open(os.path.join(ST, "audit.log")).read()
    except OSError:
        return ""


try:
    for _ in range(100):
        try:
            req("GET", "/api/control/whoami")
            break
        except OSError:
            time.sleep(0.3)

    # ------------------------------------------------------------ 3. auth = off: nothing changes
    check("off is the default", A.mode() == "off")
    c, t, _h = req("GET", "/api/state?demo=1")
    check("off: the Overview state is served to anyone, as before", c == 200 and "{" in t, str(c))
    c, t, _h = req("GET", "/manifest.webmanifest")
    check("off: a static file is served", c == 200)
    check("off: a stranger's control POST is still refused by the board itself (403)", req("POST", "/api/control/prompt", STRANGER, {})[0] == 403)
    check("off: an anonymous control POST is still 403 (not 401)", req("POST", "/api/control/prompt", ANON, {})[0] == 403)
    check("off: the owner's control POST reaches the route (no such session: 404)", req("POST", "/api/control/prompt", OWN, {"session": "no-such-zz", "text": "x"})[0] == 404)
    check("off: the owner's POST without X-Board is still refused by the board (403)", req("POST", "/api/control/prompt", {"Tailscale-User-Login": "owner@test"}, {})[0] == 403)
    check("off: a request writes no auth audit and creates no auth state", not os.path.exists(os.path.join(ST, "audit.log")) and not os.path.exists(os.path.join(ST, "devices.json")))
    check("off: the new API answers the owner (so a device can be enrolled before `on`)", req("GET", "/api/auth/status", OWN)[0] == 200)
    check("off: the new API refuses a stranger (403) and an anonymous caller (403)", req("GET", "/api/auth/status", STRANGER)[0] == 403 and req("GET", "/api/auth/status", ANON)[0] == 403)
    check("off: an unknown auth route is 404", req("GET", "/api/auth/nope", OWN)[0] == 404)

    # ------------------------------------------------------------ 4. the CLI refuses `on` until it is safe
    r = cli("mode", "on")
    check("mode on is refused with no device and no TOTP", r.returncode == 1 and "refusing" in r.stderr, r.stderr)
    check("the refusal leaves the flag off", A.mode() == "off")

    # ------------------------------------------------------------ 5. observe: logs only
    r = cli("mode", "observe")
    check("mode observe works with no restart", r.returncode == 0 and A.mode() == "observe", r.stderr)
    c1 = req("POST", "/api/control/prompt", OWN, {"session": "no-such-zz", "text": "x"})[0]
    c2 = req("POST", "/api/control/prompt", ANON, {})[0]
    c3 = req("GET", "/api/state?demo=1", OWN)[0]
    check("observe: answers are exactly the off answers (404, 403, 200)", (c1, c2, c3) == (404, 403, 200), str((c1, c2, c3)))
    time.sleep(0.2)
    log = audit_text()
    check("observe: it logged what it would have done", "would-deny" in log or "would-stepup" in log, log[-300:])
    check("observe: denied is not logged (nothing was refused)", '"event": "denied"' not in log)

    # ------------------------------------------------------------ 6. first-run bootstrap, one shot
    c, st, _h = jreq("GET", "/api/auth/status", OWN)
    check("status says only that a bootstrap code is needed before any device (no `bootstrap: open`)", c == 200 and st["bootstrap_code_needed"] is True and "bootstrap" not in st and st["device"] is None and st["mode"] == "observe", str(st))
    check("a stranger cannot enrol (403)", req("POST", "/api/auth/enrol", STRANGER, {"name": "x"})[0] == 403)
    check("an enrol POST without X-Board is refused (403)", req("POST", "/api/auth/enrol", {"Tailscale-User-Login": "owner@test"}, {"name": "x"})[0] == 403)
    check("an enrol POST from another site is refused (403)", req("POST", "/api/auth/enrol", dict(OWN, Origin="https://evil.example"), {"name": "x"})[0] == 403)
    check("nothing was enrolled by the refusals", not os.path.exists(os.path.join(ST, "devices.json")))
    c, bx, _h = jreq("POST", "/api/auth/enrol", OWN, {"name": "laptop"})
    check("bootstrap: the owner's identity alone is not enough: no code -> 403 bootstrap_code_required, nothing enrolled",
          c == 403 and bx.get("error") == "bootstrap_code_required" and not os.path.exists(os.path.join(ST, "devices.json")), str(bx))
    c, bx, _h = jreq("POST", "/api/auth/enrol", OWN, {"name": "laptop", "bootstrap_code": "ZZZZ-ZZZZ-ZZZZ"})
    check("bootstrap: a code nobody minted -> 403", c == 403 and "token" not in bx and not os.path.exists(os.path.join(ST, "devices.json")), str(bx))
    BC = boot_code()
    c, b1, h1 = jreq("POST", "/api/auth/enrol", OWN, {"name": "laptop", "bootstrap_code": BC})
    check("bootstrap: the owner's first device is enrolled with a code minted on this computer", c == 200 and b1.get("bootstrap") is True and b1.get("token") and b1.get("device"), str(b1)[:200])
    TOK1, DEV1, CODES = b1["token"], b1["device"], b1["recovery_codes"]
    secrets_seen += [TOK1] + CODES
    check("bootstrap: ten recovery codes, shown in that one response", len(CODES) == 10)
    ck = cookie_of(h1)
    check("bootstrap: one board_device cookie holding the token", len(ck) == 1 and ck[0].startswith(f"board_device={TOK1};"), str(ck)[:80])
    flags = ck[0].lower()
    check("cookie flags: HttpOnly, Secure, SameSite=Strict, Path=/", all(x in flags for x in ("httponly", "secure", "samesite=strict", "path=/")), ck[0].split(";", 1)[1])
    check("cookie has a long Max-Age", re.search(r"max-age=(\d+)", flags) and int(re.search(r"max-age=(\d+)", flags).group(1)) > 86400 * 30)
    c, b2x, _h = jreq("POST", "/api/auth/enrol", OWN, {"name": "intruder", "bootstrap_code": BC})
    check("bootstrap: the code is one-shot (a reuse is just a request, never a token)", c == 200 and "token" not in b2x)
    c, b2, _h = jreq("POST", "/api/auth/enrol", OWN, {"name": "intruder"})
    check("bootstrap cannot repeat once a device exists: a request, never a token", c == 200 and b2.get("bootstrap") is False and "token" not in b2 and "recovery_codes" not in b2 and b2.get("id") and b2.get("code"), str(b2)[:200])
    secrets_seen += [b2["id"], b2["code"]]
    c, st, _h = jreq("GET", "/api/auth/status", OWN)
    check("status: no bootstrap code needed any more", st["bootstrap_code_needed"] is False)
    c, st, _h = jreq("POST", "/api/auth/status", OWN, {"id": b2["id"]})
    check("status of a waiting id: pending", st.get("request") == "pending", str(st))
    check("claiming before approval gives no token (409)", jreq("POST", "/api/auth/claim", OWN, {"id": b2["id"]})[0] == 409)

    # ------------------------------------------------------------ 7. TOTP enrolment and the switch to on
    D1 = {"Cookie": f"board_device={TOK1}", **OWN}
    c, tb, _h = jreq("POST", "/api/auth/totp/begin", D1, {})
    check("first TOTP enrolment needs this computer's bootstrap code too (403 without)", c == 403 and tb.get("error") == "bootstrap_code_required", str(tb))
    c, tb, _h = jreq("POST", "/api/auth/totp/begin", D1, {"bootstrap_code": "ZZZZ-ZZZZ-ZZZZ"})
    check("... and a wrong one is refused (403)", c == 403 and "secret" not in tb)
    TBC = boot_code()
    c, tb, _h = jreq("POST", "/api/auth/totp/begin", D1, {"bootstrap_code": TBC})
    check("totp begin gives the secret and a URI to the device", c == 200 and tb.get("secret") and tb["uri"].startswith("otpauth://"), str(tb)[:100])
    raw = A._b32(tb["secret"])
    secrets_seen.append(tb["secret"])
    c, _b, _h = jreq("POST", "/api/auth/totp/confirm", D1, {"code": "000000", "bootstrap_code": TBC})
    check("a wrong TOTP confirm is refused (400)", c == 400)
    c, _b, _h = jreq("POST", "/api/auth/totp/confirm", D1, {"code": "000000"})
    check("a TOTP confirm without the bootstrap code is refused (403)", c == 403)
    now = time.time()
    c, _b, _h = jreq("POST", "/api/auth/totp/confirm", D1, {"code": A.totp(raw, now), "bootstrap_code": TBC})
    check("a right TOTP confirm enrols it", c == 200)
    check("... and spends the bootstrap code", not os.path.exists(os.path.join(ST, "bootstrap.json")))
    check("totp begin without a device is refused (401 in on / owner-only in observe: here 401)", jreq("POST", "/api/auth/totp/begin", OWN, {})[0] == 401)
    r = cli("mode", "on")
    check("mode on is accepted now (a device and TOTP exist)", r.returncode == 0 and A.mode() == "on", r.stderr + r.stdout)
    check("the board picked it up with no restart", jreq("GET", "/api/auth/status", D1)[1]["mode"] == "on")

    # ------------------------------------------------------------ 8. on: each class, with and without device / step-up
    def expect(name, resp, code, err=None):
        c, b, _h = resp
        check(name, c == code and (err is None or (isinstance(b, dict) and b.get("error") == err)), f"{c} {str(b)[:120]}")

    expect("on: anonymous (a visitor) no longer reads the Overview state (0.111.0)", jreq("GET", "/api/state?demo=1", ANON), 403, "not_owner")
    expect("on: a stranger no longer reads it", jreq("GET", "/api/state?demo=1", STRANGER), 403, "not_owner")
    for pth in ("/", "/wall", "/events", "/api/avatar"):
        check(f"on: a visitor is refused {pth}", req("GET", pth, ANON)[0] == 403, str(req("GET", pth, ANON)[0]))
    check("on: the push public key stays public", req("GET", "/api/push/key", ANON)[0] in (200, 404, 503))
    check("on: a static file is public", req("GET", "/manifest.webmanifest")[0] == 200)
    expect("on: anonymous control POST -> 403 not_owner (0.80.0 contract: never device_required for a non-owner)", jreq("POST", "/api/control/profiles", ANON, {}), 403, "not_owner")
    expect("on: stranger control POST -> 403 not_owner", jreq("POST", "/api/control/profiles", STRANGER, {}), 403, "not_owner")
    code, txt, _h = req("POST", "/api/control/profiles", ANON, {})
    check("on: the refusal body is exactly {error}, no data", json.loads(txt) == {"error": "not_owner"}, txt)
    expect("on: owner with no device: Overview read -> 200 (Tailscale identity alone; the apps and car companion rely on it until phase 4)", jreq("GET", "/api/state?demo=1", OWN), 200)
    expect("on: owner with no device: owner route -> 401", jreq("POST", "/api/control/profiles", OWN, {}), 401, "device_required")
    expect("on: owner with no device: sensitive -> 401", jreq("POST", "/api/control/prompt", OWN, {"session": "a", "text": "x"}), 401, "device_required")
    expect("on: owner with no device: Files feed (owner class) -> 401", jreq("GET", "/api/files/feed", OWN), 401, "device_required")
    nv = req("GET", "/s/abc", dict(OWN, **{"Sec-Fetch-Mode": "navigate", "Accept": "text/html"}))
    check("on: owner with no device opening a share link in a browser -> 302 to /signin?next=/s/abc (not raw JSON)",
          nv[0] == 302 and dict((k.lower(), v) for k, v in nv[2]).get("location") == "/signin?next=/s/abc", str(nv[:2]))
    expect("on: the same GET as a fetch() (no navigation) stays 401 device_required", jreq("GET", "/s/abc", dict(OWN, **{"Sec-Fetch-Mode": "cors"})), 401, "device_required")
    check("on: an /api/ GET is never redirected, even asking for html", req("GET", "/api/files/feed", dict(OWN, Accept="text/html"))[0] == 401)
    expect("on: the unenrolled owner can still reach status", jreq("GET", "/api/auth/status", OWN), 200)
    expect("on: ... and whoami", jreq("GET", "/api/control/whoami", OWN), 200)
    expect("on: ... and an app's installed-version report (RBV and Tunnel have no device token)", jreq("POST", "/api/control/apps/report", OWN, {"app": "nope", "version": "1"}), 400)
    expect("on: ... but a stranger's report is refused (403)", jreq("POST", "/api/control/apps/report", STRANGER, {"app": "rbv", "version": "1.0"}), 403, "not_owner")
    c, w, _h = jreq("POST", "/api/auth/enrol", OWN, {"name": "phone"})
    check("on: ... and enrol (a request)", c == 200 and w.get("id"))
    secrets_seen += [w.get("id", ""), w.get("code", "")]
    expect("on: ... but not approve (401)", jreq("POST", "/api/auth/approve", OWN, {"code": w["code"]}), 401, "device_required")
    expect("on: ... nor the devices list (401)", jreq("GET", "/api/auth/devices", OWN), 401, "device_required")
    expect("on: device: Overview read -> 200", jreq("GET", "/api/state?demo=1", D1), 200)
    expect("on: device via the X-Board-Device header (apps) -> 200", jreq("GET", "/api/state?demo=1", {"X-Board-Device": TOK1, **OWN}), 200)
    expect("on: device: owner route reaches the route -> 200", jreq("POST", "/api/control/profiles", D1, {}), 200)
    expect("on: device, no step-up: sensitive -> 403 stepup_required", jreq("POST", "/api/control/prompt", D1, {"session": "no-such-zz", "text": "x"}), 403, "stepup_required")
    expect("on: device, no step-up: Secrets reveal -> 403 stepup_required", jreq("POST", "/api/control/secrets/reveal", D1, {"id": "x"}), 403, "stepup_required")
    expect("on: device, no step-up: End -> 403 stepup_required", jreq("POST", "/api/control/end", D1, {"session": "x"}), 403, "stepup_required")
    expect("on: device, no step-up: the terminal may be VIEWED (0.79.0: past the gate, then no ttyd here -> 502; typing is judged per frame, tools/test-board-term.py)", jreq("GET", "/term/", D1), 502)
    expect("on: no device: the terminal path -> 401 device_required", jreq("GET", "/term/", OWN), 401, "device_required")
    expect("on: device, no step-up: the devices list -> 403", jreq("GET", "/api/auth/devices", D1), 403, "stepup_required")
    expect("on: a stranger holding the device cookie is still refused (not the owner)", jreq("POST", "/api/control/profiles", {"Cookie": f"board_device={TOK1}", **STRANGER}, {}), 403, "not_owner")
    expect("on: a tampered token is a presented-but-bad device -> 401 device_invalid", jreq("POST", "/api/control/profiles", {"Cookie": f"board_device={TOK1}x", **OWN}, {}), 401, "device_invalid")
    expect("on: a junk X-Board-Device header -> 401 device_invalid", jreq("POST", "/api/control/profiles", {"X-Board-Device": "junk", **OWN}, {}), 401, "device_invalid")
    expect("on: a presented token on a sensitive route, stranger -> 403 not_owner", jreq("POST", "/api/control/prompt", {"X-Board-Device": TOK1, **STRANGER}, {"session": "a", "text": "x"}), 403, "not_owner")
    expect("on: step-up with a bad token -> 401 device_invalid", jreq("POST", "/api/auth/stepup", {"X-Board-Device": "junk", **OWN}, {"code": "111111"}), 401, "device_invalid")
    expect("on: /api/auth/ for a stranger -> 403 not_owner", jreq("POST", "/api/auth/stepup", STRANGER, {"code": "111111"}), 403, "not_owner")
    expect("on: a wrong step-up code is refused (400)", jreq("POST", "/api/auth/stepup", D1, {"code": "111111"}), 400, "bad_code")
    expect("on: step-up needs a device (401)", jreq("POST", "/api/auth/stepup", OWN, {"code": "111111"}), 401)
    code15 = A.totp(raw, time.time() + 30)  # the next step: inside +-1 and newer than the confirm's
    expect("on: a right TOTP code grants the step-up", jreq("POST", "/api/auth/stepup", D1, {"code": code15}), 200)
    expect("on: replaying that code is refused (400)", jreq("POST", "/api/auth/stepup", D1, {"code": code15}), 400, "bad_code")
    expect("on: with a step-up, sensitive reaches the route (no such session: 404)", jreq("POST", "/api/control/prompt", D1, {"session": "no-such-zz", "text": "x"}), 404)
    expect("on: ... and the board's own X-Board check still applies (403 without it)", jreq("POST", "/api/control/prompt", {"Cookie": f"board_device={TOK1}", "Tailscale-User-Login": "owner@test"}, {}), 403)
    expect("on: ... and its same-origin check (403 cross-site)", jreq("POST", "/api/control/prompt", dict(D1, Origin="https://evil.example"), {}), 403)
    st = jreq("GET", "/api/auth/status", D1)[1]
    check("status shows the step-up window", st["stepup"] is True and 800 < st["stepup_secs"] <= 900, str(st))
    # idle-based window (0.80.6)
    time.sleep(3)
    s_idle = jreq("GET", "/api/auth/status", D1)[1]["stepup_secs"]
    check("idle: with no activity the window runs down", s_idle <= 897, str(s_idle))
    expect("idle: a sensitive request with a valid step-up is allowed (404 no such session)", jreq("POST", "/api/control/prompt", D1, {"session": "no-such-zz", "text": "x"}), 404)
    s_act = jreq("GET", "/api/auth/status", D1)[1]["stepup_secs"]
    check("idle: ... and it slid the window back to the full length", s_act >= 899 and s_act > s_idle + 1, f"{s_idle} -> {s_act}")
    time.sleep(2)
    c, ka, _h = jreq("POST", "/api/auth/keepalive", D1, {})
    check("keepalive: with a valid step-up it extends and reports the seconds left", c == 200 and ka.get("ok") is True and ka.get("stepup_secs", 0) >= 899, str(ka))
    c, ka2, _h = jreq("POST", "/api/auth/keepalive", D1, {})
    check("keepalive: a second call within 15 s is rate limited (429)", c == 429 and ka2.get("error") == "rate_limited", str((c, ka2)))
    expect("keepalive: needs a device token (401)", jreq("POST", "/api/auth/keepalive", OWN, {}), 401)
    expect("keepalive: a stranger is refused (403 not_owner)", jreq("POST", "/api/auth/keepalive", STRANGER, {}), 403, "not_owner")

    # ------------------------------------------------------------ 9. enrol -> approve -> claim, second device
    c, e2, _h = jreq("POST", "/api/auth/enrol", OWN, {"name": "tablet"})
    secrets_seen += [e2["id"], e2["code"]]
    expect("approve with a wrong code is refused (400)", jreq("POST", "/api/auth/approve", D1, {"code": "ZZZZZZZZ"}), 400, "bad_code")
    expect("approve from a device with a step-up works", jreq("POST", "/api/auth/approve", D1, {"code": e2["code"]}), 200)
    expect("the code is single use (400)", jreq("POST", "/api/auth/approve", D1, {"code": e2["code"]}), 400, "bad_code")
    c, cl, h2 = jreq("POST", "/api/auth/claim", OWN, {"id": e2["id"]})
    check("the waiting device claims its token", c == 200 and cl.get("token") and cl.get("device"), str(cl)[:100])
    TOK2, DEV2 = cl["token"], cl["device"]
    secrets_seen.append(TOK2)
    check("claim sets the cookie too", len(cookie_of(h2)) == 1 and "HttpOnly" in cookie_of(h2)[0] and "SameSite=Strict" in cookie_of(h2)[0] and "Secure" in cookie_of(h2)[0])
    expect("the token is collected once (404)", jreq("POST", "/api/auth/claim", OWN, {"id": e2["id"]}), 404)
    D2 = {"Cookie": f"board_device={TOK2}", **OWN}
    check("the new device works", jreq("GET", "/api/auth/status", D2)[1]["device"] == DEV2)
    expect("the new device has no step-up of its own: approve -> 403", jreq("POST", "/api/auth/approve", D2, {"code": "ABCDEFGH"}), 403, "stepup_required")
    c, ka, _h = jreq("POST", "/api/auth/keepalive", D2, {})
    check("keepalive: with no step-up it answers 200 ok:false (no sheet) and creates none", c == 200 and ka.get("ok") is False and ka.get("stepup_secs") == 0
          and jreq("GET", "/api/auth/status", D2)[1]["stepup"] is False, str((c, ka)))
    c, dl, _h = jreq("GET", "/api/auth/devices", D1)
    txt = json.dumps(dl)
    check("devices list: both, current marked, no secret or token", c == 200 and len(dl["devices"]) == 2 and any(d["current"] for d in dl["devices"])
          and TOK1 not in txt and TOK2 not in txt and "secret_hash" not in txt, txt[:200])
    expect("rename", jreq("POST", "/api/auth/devices/rename", D1, {"id": DEV2, "name": "Alex's tablet"}), 200)
    check("the rename shows", any(d["name"] == "Alex's tablet" for d in jreq("GET", "/api/auth/devices", D1)[1]["devices"]))
    # "Keep me confirmed for" (stepup_len): sensitive route, five values, audited, per device
    expect("stepup-length without a step-up (device 2) -> 403 stepup_required", jreq("POST", "/api/auth/devices/stepup-length", D2, {"secs": 3600}), 403, "stepup_required")
    check("status reports the default 900 for a device that never chose", jreq("GET", "/api/auth/status", D1)[1].get("stepup_len") == 900)
    expect("stepup-length 7 seconds is rejected 400", jreq("POST", "/api/auth/devices/stepup-length", D1, {"secs": 7}), 400, "bad_secs")
    expect("stepup-length 99999999 is rejected 400 (no silent clamp to a non-choice)", jreq("POST", "/api/auth/devices/stepup-length", D1, {"secs": 99999999}), 400, "bad_secs")
    expect("stepup-length '3600' as a string is rejected 400", jreq("POST", "/api/auth/devices/stepup-length", D1, {"secs": "3600"}), 400, "bad_secs")
    check("a rejected value changed nothing", jreq("GET", "/api/auth/status", D1)[1].get("stepup_len") == 900)
    expect("stepup-length 4 hours with a step-up -> 200", jreq("POST", "/api/auth/devices/stepup-length", D1, {"secs": 14400}), 200)
    check("status now reports 14400 for this device", jreq("GET", "/api/auth/status", D1)[1].get("stepup_len") == 14400)
    check("... and device 2 is unaffected (per device)", jreq("GET", "/api/auth/status", D2)[1].get("stepup_len") == 900)
    check("the change is in the audit log as stepup-length with the seconds only", '"event": "stepup-length"' in audit_text() and '"outcome": "14400"' in audit_text())
    expect("stepup-length back to the default 15 minutes", jreq("POST", "/api/auth/devices/stepup-length", D1, {"secs": 900}), 200)
    expect("revoking an unknown device is 404", jreq("POST", "/api/auth/devices/revoke", D1, {"id": "dnope"}), 404)
    expect("revoke device 2", jreq("POST", "/api/auth/devices/revoke", D1, {"id": DEV2}), 200)
    expect("revoke takes effect on the very next request (401, on an owner route: reads stay open to the owner)", jreq("POST", "/api/control/profiles", D2, {}), 401, "device_invalid")
    check("an expired or unknown request id is 404", jreq("POST", "/api/auth/claim", OWN, {"id": "nope"})[0] == 404)

    # ------------------------------------------------------------ 10. the local token (server-side tools)
    TOKFILE = os.path.join(CFG, "local.token")
    check("the local token file exists, mode 600", os.path.isfile(TOKFILE) and oct(os.stat(TOKFILE).st_mode & 0o777) == "0o600")
    LOC = open(TOKFILE).read().strip()
    secrets_seen.append(LOC)
    c, lb, _h = jreq("GET", "/api/auth/local", {"X-Board-Local": LOC})
    check("on: /api/auth/local answers a valid local token (true)", c == 200 and lb["local"] is True, str(lb))
    c, lb, _h = jreq("GET", "/api/auth/local", {"X-Board-Local": "wrong"})
    check("on: ... a wrong one is false, not an error", c == 200 and lb["local"] is False)
    expect("on: a local-token caller passes the auth layer on a read (Overview state)", jreq("GET", "/api/state?demo=1", {"X-Board-Local": LOC}), 200)
    expect("on: ... and on an owner route: through auth, then the board's own owner check says 403 (not 401)", jreq("POST", "/api/control/profiles", {"X-Board-Local": LOC, "X-Board": "1"}, {}), 403)
    expect("on: ... a wrong local token on an owner route is 401", jreq("POST", "/api/control/profiles", {"X-Board-Local": "wrong", "X-Board": "1"}, {}), 403, "not_owner")
    expect("on: local approval via the API (a waiting request, no device or step-up needed)", jreq("POST", "/api/auth/approve", {"X-Board-Local": LOC, "X-Board": "1"}, {"code": "ABCDEFGH"}), 400, "bad_code")
    r = cli("check", "--url", f"http://127.0.0.1:{port}")
    check("`claude-control auth check` sends the token automatically and the board accepts it", r.returncode == 0 and "accepted" in r.stdout, r.stdout + r.stderr)
    check("the CLI never prints the token", LOC not in r.stdout + r.stderr)
    r = cli("token-file")
    check("token-file prints the path, not the value", r.stdout.strip() == TOKFILE and LOC not in r.stdout)
    c, e3, _h = jreq("POST", "/api/auth/enrol", OWN, {"name": "server-approved"})
    secrets_seen += [e3["id"], e3["code"]]
    r = cli("approve", e3["code"])
    check("server-local `auth approve CODE` approves a waiting device", r.returncode == 0, r.stderr)
    c, cl3, _h = jreq("POST", "/api/auth/claim", OWN, {"id": e3["id"]})
    check("... which then claims its token", c == 200 and cl3.get("token"))
    secrets_seen.append(cl3.get("token", ""))
    DEV3, D3 = cl3["device"], {"Cookie": f"board_device={cl3['token']}", **OWN}

    # ------------------------------------------------------------ 11. recovery code as a step-up, and the rate limit
    expect("device 3: no step-up yet (403)", jreq("POST", "/api/control/prompt", D3, {"session": "no-such-zz", "text": "x"}), 403, "stepup_required")
    expect("a recovery code gives a step-up", jreq("POST", "/api/auth/stepup", D3, {"recovery": CODES[0]}), 200)
    expect("... and now the sensitive route is reached (404)", jreq("POST", "/api/control/prompt", D3, {"session": "no-such-zz", "text": "x"}), 404)
    jreq("POST", "/api/auth/stepup", D3, {"recovery": CODES[1]})
    expect("a recovery code is single use (400)", jreq("POST", "/api/auth/stepup", D3, {"recovery": CODES[0]}), 400, "bad_code")
    for i in range(6):
        jreq("POST", "/api/auth/stepup", D1, {"code": f"{i:06d}"})
    expect("rate limit over HTTP: after five wrong codes, even the right one is 429", jreq("POST", "/api/auth/stepup", D1, {"code": A.totp(raw, time.time() + 30)}), 429, "rate_limited")
    expect("a locked device is refused without its body even being read (429)", jreq("POST", "/api/auth/stepup", D1, {"code": "x"}), 429, "rate_limited")
    s_raw = socket.create_connection(("127.0.0.1", port), timeout=5)  # headers promise a body that never comes: the limit answers first
    s_raw.sendall(("POST /api/auth/stepup HTTP/1.1\r\nHost: 127.0.0.1\r\nTailscale-User-Login: owner@test\r\nX-Board: 1\r\n"
                   f"Cookie: board_device={TOK1}\r\nContent-Type: application/json\r\nContent-Length: 3000\r\n\r\n").encode())
    first_line = s_raw.recv(200).split(b"\r\n")[0]
    s_raw.close()
    check("limit is checked BEFORE the body is read (429 arrives with no body sent)", b"429" in first_line, str(first_line))
    expect("the thief hammering one device does not lock the owner's other device out of step-up (recovery code, 200)", jreq("POST", "/api/auth/stepup", D3, {"recovery": CODES[2]}), 200)
    expect("... and that device can still revoke the hammering one from the web", jreq("POST", "/api/auth/devices/revoke", D3, {"id": DEV1}), 200)
    expect("... which is dead on its next request (401)", jreq("POST", "/api/control/profiles", D1, {}), 401)
    time.sleep(0.5)
    check("the burst was noticed once (audit says a notice was attempted; BOARD_NO_PUSH: off, nothing sent)",
          audit_text().count('"action": "burst"') == 1 and '"outcome": "off"' in audit_text(), audit_text()[-300:])
    check("new-device notices were attempted for the enrolments too", audit_text().count('"action": "enrolled"') >= 3 and '"action": "requested"' in audit_text())

    # ------------------------------------------------------------ 12. sign out everywhere, bootstrap stays shut
    c, so, hso = jreq("POST", "/api/auth/devices/signout-all", D3, {})
    check("sign out everywhere: 200 and the cookie is cleared (Max-Age=0)", c == 200 and any("Max-Age=0" in x for x in cookie_of(hso)), str(hso)[:100])
    expect("every device is dead at once (401)", jreq("POST", "/api/control/profiles", D3, {}), 401)
    expect("... device 1 too", jreq("POST", "/api/control/profiles", D1, {}), 401)
    st = jreq("GET", "/api/auth/status", OWN)[1]
    check("bootstrap is still closed after a sign-out (a stolen identity cannot re-bootstrap)", st["bootstrap_code_needed"] is False)
    c, e4x, _h = jreq("POST", "/api/auth/enrol", OWN, {"name": "again", "bootstrap_code": boot_code()})
    check("... even with a freshly minted code a revoked estate is not re-bootstrapped", "token" not in e4x)
    c, e4, _h = jreq("POST", "/api/auth/enrol", OWN, {"name": "again"})
    check("a re-enrol is a request, never a free token", e4.get("bootstrap") is False and "token" not in e4)

    # ------------------------------------------------------------ 13. back to observe, back to off: behaviour restored
    r = cli("mode", "observe")
    check("on -> observe with no restart: the same owner request is served again", r.returncode == 0 and jreq("GET", "/api/state?demo=1", OWN)[0] == 200)
    r = cli("mode", "off")
    check("observe -> off", r.returncode == 0 and A.mode() == "off" and jreq("POST", "/api/control/prompt", ANON, {})[0] == 403)
    r = cli("mode", "on", "--force")
    check("--force turns `on` with nothing enrolled (documented lock-out risk)", r.returncode == 0 and A.mode() == "on")
    r = cli("mode", "off")

    # ------------------------------------------------------------ 13b. Host allowlist (0.80.0, finding 9) and the owner lookup cache (finding 2)
    EV = {"Host": "evil.example"}
    expect("host: a state-changing route with a foreign Host -> 421", jreq("POST", "/api/control/profiles", {**OWN, **EV}, {}), 421, "misdirected_host")
    expect("host: /api/auth/status with a foreign Host -> 421", jreq("GET", "/api/auth/status", {**OWN, **EV}), 421, "misdirected_host")
    expect("host: /term with a foreign Host -> 421 (never reaches ttyd)", jreq("GET", "/term/", {**OWN, **EV}), 421, "misdirected_host")
    expect("host: a DNS-rebinding name that merely contains ours -> 421", jreq("POST", "/api/control/profiles", {**OWN, "Host": "box.tail1.ts.net.evil.example"}, {}), 421, "misdirected_host")
    expect("host: a plain read of the Overview keeps working under any Host", jreq("GET", "/api/state?demo=1", {**OWN, **EV}), 200)
    for hv in (f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}", "box", "box:8787", "box.tail1.ts.net", "BOX.tail1.ts.net:443"):
        c, _b, _h = jreq("POST", "/api/control/profiles", {**OWN, "Host": hv}, {})
        check(f"host: {hv} is allowed", c != 421, str(c))
    cfg_p = os.path.join(CFG, "board.json")
    cfg = A._load(cfg_p, {})
    cfg["hosts"] = ["extra.example"]
    A._save(cfg_p, cfg)
    check("host: a name added under `hosts` in board.json is allowed", jreq("POST", "/api/control/profiles", {**OWN, "Host": "extra.example:8787"}, {})[0] != 421)
    cfg.pop("hosts")
    A._save(cfg_p, cfg)
    check("host: ... and refused again once removed", jreq("POST", "/api/control/profiles", {**OWN, "Host": "extra.example"}, {})[0] == 421)

    class _H:  # a request whose tailnet name cannot be determined must allow, and say so once
        headers = {"Host": "anything.example"}
    real = A._tailnet_names
    A._tailnet_names = lambda: None
    try:
        before = open(os.path.join(ST, "audit.log")).read().count("host-allowlist-off")
        ok1, ok2 = A.host_ok(_H), A.host_ok(_H)
        after = open(os.path.join(ST, "audit.log")).read().count("host-allowlist-off")
    finally:
        A._tailnet_names = real
    check("host: tailnet name unknown -> allowed (no lock-out), logged once", ok1 and ok2 and after - before == 1, f"{ok1} {ok2} {before} {after}")

    import board_control as BC
    saved_env = os.environ.pop("BOARD_OWNER_LOGIN")
    calls = {"n": 0, "fail": True}

    class _R:
        stdout = json.dumps({"Self": {"UserID": 7}, "User": {"7": {"LoginName": "o@x"}}})

    def fake_run(*a, **k):
        calls["n"] += 1
        if calls["fail"]:
            raise OSError("no tailscale")
        return _R()
    real_run = BC.subprocess.run
    BC.subprocess.run = fake_run
    try:
        BC._OWNER.update(at=0, login=None)
        r1 = BC.owner_login()
        r2 = BC.owner_login()
        check("owner lookup: a failed lookup is not cached for long (second call within 10 s does not retry, returns None)", r1 is None and r2 is None and calls["n"] == 1, str(calls))
        BC._OWNER["at"] = time.time() - 11
        calls["fail"] = False
        r3 = BC.owner_login()
        check("owner lookup: ... and is retried after 10 s", r3 == "o@x" and calls["n"] == 2, f"{r3} {calls}")
        BC._OWNER["at"] = time.time() - 11
        r4 = BC.owner_login()
        check("owner lookup: a success stays cached (no retry after 11 s)", r4 == "o@x" and calls["n"] == 2, f"{r4} {calls}")
    finally:
        BC.subprocess.run = real_run
        os.environ["BOARD_OWNER_LOGIN"] = saved_env

    # ------------------------------------------------------------ 14. nothing secret in any log or audit line
    time.sleep(0.5)
    blobs = {"auth audit": audit_text()}
    for nm, p in (("control audit", CTL_AUDIT), ("board stdout", LOGS[0]), ("board stderr", LOGS[1])):
        try:
            blobs[nm] = open(p, errors="replace").read()
        except OSError:
            blobs[nm] = ""
    for nm, text in blobs.items():
        leaked = [x for x in secrets_seen if x and x in text]
        check(f"no token, code, request id or secret in the {nm}", not leaked, str(len(leaked)))
    check("the auth audit has the sign-in events", all(e in blobs["auth audit"] for e in ("bootstrap", "approval-granted", "device-revoked", "revoke-all", "stepup", "mode")))
    bad = [f for dp, _d, fs in os.walk(CFG) for f in fs if oct(os.stat(os.path.join(dp, f)).st_mode & 0o777) != "0o600"]
    bad += [f for dp, _d, fs in os.walk(ST) for f in fs if oct(os.stat(os.path.join(dp, f)).st_mode & 0o777) != "0o600"]
    check("every auth file is mode 600", not bad, str(bad))
    check("the real config and state were never used", not os.path.exists(os.path.join(HOME, ".config", "claude-board", "board.json")))
finally:
    srv.terminate()
    try:
        srv.wait(10)
    except subprocess.TimeoutExpired:
        srv.kill()

# ------------------------------------------------------------------ 15. notices in-process: text is name and time, never a code
class Hd:
    def __init__(self, path, headers, body=None, client=("127.0.0.1", 1)):
        self.path, self.client_address = path, client
        self.headers = {"Content-Length": str(len(body or b"")), **headers}
        self.rfile, self.wfile = io.BytesIO(body or b""), io.BytesIO()
        self.status, self.out_headers, self.close_connection = None, [], False

    def send_response(self, c):
        self.status = c

    def send_header(self, k, v):
        self.out_headers.append((k, v))

    def end_headers(self):
        pass


class HeadersDict(dict):
    def get(self, k, d=None):
        for kk, v in self.items():
            if kk.lower() == k.lower():
                return v
        return d


def call(method, path, headers, body=None):
    raw = None if body is None else json.dumps(body).encode()
    h = Hd(path, HeadersDict({"Tailscale-User-Login": "owner@test", "X-Board": "1", **headers}), raw)
    h.headers["Content-Length"] = str(len(raw or b""))
    A.handle_http(h, method)
    out = h.wfile.getvalue()
    return h.status, (json.loads(out) if out else None)


for d in (CFG, ST):
    shutil.rmtree(d, ignore_errors=True)
A.LIMITER.fails.clear()
A.GLOBAL.fails.clear()
A.STRIKES.fails.clear()
sent = []
A.TEXT_SENDER = lambda text: sent.append(text) or True
os.environ["BOARD_AUTH"] = "off"
try:
    BCODE = A.bootstrap_mint()
    c, b = call("POST", "/api/auth/enrol", {}, {"name": "kitchen \x07tablet", "bootstrap_code": BCODE})
    check("in-process: bootstrap enrolment", c == 200 and b["bootstrap"] is True)
    tok = b["token"]
    c, b = call("POST", "/api/auth/enrol", {}, {"name": "phone"})
    rid, code = b["id"], b["code"]
    A.approve(code)
    c, b = call("POST", "/api/auth/claim", {}, {"id": rid})
    tok2 = b["token"]
    A.totp_begin()
    st = A._totp_state()
    st["secret"], st["last"] = st.pop("pending"), -1
    A._save(os.path.join(ST, "totp.json"), st)
    for i in range(6):
        call("POST", "/api/auth/stepup", {"X-Board-Device": tok}, {"code": f"{i:06d}"})
    time.sleep(0.5)
    check("in-process: three kinds of notice were sent (first device, a request, a claim) plus one burst", len(sent) == 4, str(len(sent)))
    check("notices say who and when", all(re.search(r"\d\d:\d\d on \d\d \w{3}", t) for t in sent) and any("kitchen" in t for t in sent) and any("phone" in t for t in sent))
    check("notices hold no code, token, request id or control character", not any(x in t for t in sent for x in (code, rid, tok, tok2, BCODE, BCODE.replace("-", ""))) and not any("\x07" in t for t in sent))
    check("the burst notice names the device but no code", any("wrong confirmation attempts" in t for t in sent) and not any(re.search(r"\b\d{6}\b", t) for t in sent))
finally:
    A.TEXT_SENDER = None
    os.environ.pop("BOARD_AUTH", None)

import board_notify  # noqa: E402
calls = []
os.environ["BOARD_NO_PUSH"] = "1"
r = board_notify.send_text("hello", post=lambda *a, **k: calls.append(a) or {"ok": True})
check("BOARD_NO_PUSH: send_text sends nothing", r["ok"] is False and not calls)
del os.environ["BOARD_NO_PUSH"]
envf = os.path.join(work, "tg.env")
with open(envf, "w") as f:
    f.write("BRIDGE_BOT_TOKEN=123:fake\nBRIDGE_ALLOWED_CHAT_ID=42\n")
os.environ["BOARD_TELEGRAM_ENV"] = envf
r = board_notify.send_text("hello", post=lambda tok, m, fields: calls.append((m, fields)) or {"ok": True})
check("send_text posts a plain message to the owner's chat", r["ok"] and calls == [("sendMessage", {"chat_id": "42", "text": "hello", "disable_web_page_preview": True})], str(calls))
r = board_notify.send_text("hello", post=lambda *a: (_ for _ in ()).throw(OSError("boom 123:fake")))
check("a failure never shows the bot token", r["ok"] is False and "123:fake" not in json.dumps(r), str(r))

# the handler wiring: off must stay byte-for-byte what it was (observe + one no-op line, no decide in the board)
src = open(os.path.join(BIN, "board")).read()
check("the board calls enforce() after observe() on every method, and never decide() itself",
      src.count("board_auth.enforce(self") == 3 and src.count("board_auth.observe(self") == 3 and "board_auth.decide" not in src)
check("enforce() returns at once unless the flag is on", "if mode() != \"on\":\n        return False" in open(os.path.join(BIN, "board_auth.py")).read())

shutil.rmtree(work, ignore_errors=True)
print("OK" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
