#!/usr/bin/env python3
"""Secrets as an app of its own (board_secrets_app.py, 0.62.9), server side. Throwaway board (fake HOME, BOARD_SECRETS_DIR,
BOARD_NO_PUSH); every value is made up for this run. Proves: the page, badge, manifest and icons are routed (the page and badge
owner only); the list and history payloads never hold a value, a token or a digest; the audit trail records made / revealed /
fetched / sent / discarded / expired by id and name only; the badge counts what is waiting for Nell apart from what he sent;
SECRETS_VERSION has a changelog entry, is in /api/control/apps and in What's new; old /files/?secret= links redirect; Files'
badge no longer counts secrets and the Files page no longer carries the vault's script; a visitor sees no header button."""
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.realpath(__file__))
BIN = os.path.join(HERE, "..", "server", "bin")
sys.path.insert(0, BIN)
fails = 0


def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1


work = tempfile.mkdtemp(prefix="board-secrets-app-")
home = os.path.join(work, "home")
store = os.path.join(work, "secrets")
os.makedirs(os.path.join(home, ".claude", "sessions"))
os.environ.update(HOME=home, BOARD_SECRETS_DIR=store, BOARD_NO_PUSH="1", BOARD_CONTROL_AUDIT=os.path.join(work, "audit.log"),
                  BOARD_SHARES_DIR=os.path.join(work, "shares"))
import board_secrets as bs  # noqa: E402
import board_secrets_app as app  # noqa: E402
import board_changelog as bc  # noqa: E402

V = []


def val():
    v = "tv-" + secrets.token_hex(12)
    V.append(v)
    return v


# ---- the trail and the payloads (module level)
v1, v2, v3, v4 = val(), val(), val(), val()
m1, t1 = bs.put("TRAIL_REVEAL", v1, 600, notify=[])
m2, t2 = bs.put("TRAIL_FETCH", v2, 600, direction=bs.TO_SESSION)
m3, t3 = bs.put("TRAIL_RM", v3, 600, notify=[])
m4, t4 = bs.put("TRAIL_EXP", v4, 1, notify=[])
bs.mark_sent(m2["id"], "demo-sess")
bs.reveal(m1["id"])
bs.get(t2)
bs.remove(m3["id"])
time.sleep(1.2)
bs.purge()
ev = {(r["name"], r["ev"]) for r in bs.history()}
check("the trail has made, revealed, fetched, sent, discarded and expired",
      all(x in ev for x in [("TRAIL_REVEAL", "made"), ("TRAIL_REVEAL", "revealed"), ("TRAIL_FETCH", "fetched"), ("TRAIL_FETCH", "sent"),
                            ("TRAIL_RM", "discarded"), ("TRAIL_EXP", "expired")]), str(sorted(ev)))
raw = open(os.path.join(store, "history.jsonl")).read()
check("…and holds no value and no token", not any(x in raw for x in V + [t1, t2, t3, t4]))
check("…in a mode-600 file", oct(os.stat(os.path.join(store, "history.jsonl")).st_mode & 0o777) == "0o600")
check("history() is newest first and has only public fields", bs.history()[0]["t"] >= bs.history()[-1]["t"]
      and all(set(r) == {"t", "id", "name", "dir", "ev", "to"} for r in bs.history()))
vl = val()
ml, tl = bs.put("LISTED", vl, 600, notify=[])
code, out = bs.handle("/api/control/secrets", {}, "owner")
txt = json.dumps(out)
check("the list payload has no value, token or digest", code == 200 and vl not in txt and tl not in txt and "token_sha256" not in txt
      and all(set(i) >= {"id", "name", "dir", "created", "expires", "ttl"} for i in out["items"]))
code, out = bs.handle("/api/control/secrets/history", {}, "owner")
check("the history route answers with no value or token", code == 200 and vl not in json.dumps(out) and tl not in json.dumps(out) and out["items"])
bs.remove(ml["id"])
for i in range(bs.HISTORY_MAX * 2 + 5):
    bs._hist("made", {"id": "0" * 12, "name": "N", "dir": bs.TO_OWNER})
bs.purge()
check("…a trail over twice the cap is trimmed on the next purge", len(open(os.path.join(store, "history.jsonl")).read().splitlines()) <= bs.HISTORY_MAX + 2)

# ---- versions
check("SECRETS_VERSION has a SECRETS_CHANGELOG entry and the reader keeps all of them",
      app.SECRETS_VERSION in [e["version"] for e in bc.clean({"entries": app.SECRETS_CHANGELOG}, "secrets")[0]]
      and len(bc.clean({"entries": app.SECRETS_CHANGELOG}, "secrets")[0]) == len(app.SECRETS_CHANGELOG))
check("What's new knows the Secrets app", bc.changelog("secrets")["entries"] and bc.changelog("secrets")["name"] == "Secrets")

# ---- the server
senv = dict(os.environ, BOARD_OWNER_LOGIN="owner@test", BOARD_USAGE_SAMPLER="0")
import socket
s0 = socket.socket()
s0.bind(("127.0.0.1", 0))
port = s0.getsockname()[1]
s0.close()
srv = subprocess.Popen([os.path.join(BIN, "board"), "--serve", f"127.0.0.1:{port}"], env=senv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
base = f"http://127.0.0.1:{port}"
OWNER = {"Tailscale-User-Login": "owner@test"}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


op = urllib.request.build_opener(NoRedirect)


def req(path, hdr=None, method="GET", body=None):
    r = urllib.request.Request(base + path, headers=dict(hdr or {}), method=method, data=body)
    try:
        with op.open(r, timeout=10) as f:
            return f.status, dict(f.headers), f.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


try:
    for _ in range(60):
        try:
            req("/api/state")
            break
        except Exception:
            time.sleep(0.25)
    sv = val()
    ms, ts = bs.put("SRV_WAIT", sv, 600, notify=[])
    sc, sh, sb = req("/secrets/", OWNER)
    page = sb.decode()
    check("the owner's /secrets/ page is served, with its version and its client", sc == 200 and "v" + app.SECRETS_VERSION in page and "boardSecretsApp" in page)
    check("…whose markup holds no value and no token and is not cached", sv not in page and ts not in page and "no-store" in sh.get("Cache-Control", ""))
    check("…and sets a CSP with no outside connections", "connect-src 'self'" in sh.get("Content-Security-Policy", "") and "default-src 'none'" in sh.get("Content-Security-Policy", ""))
    check("a visitor gets 403 for the page and the badge", req("/secrets/")[0] == 403 and req("/api/secrets/badge")[0] == 403)
    sc, _, sb = req("/api/secrets/badge", OWNER)
    b = json.loads(sb)
    check("the badge counts the secrets waiting for Nell, apart from the ones he sent", sc == 200 and b["waiting"] >= 1 and b["pending"] == 0 and b["version"] == app.SECRETS_VERSION, str(b))
    mq, tq = bs.put("SRV_OUT", val(), 600, direction=bs.TO_SESSION)
    b2 = json.loads(req("/api/secrets/badge", OWNER)[2])
    check("…and a secret he sealed for a session counts as pending, not waiting", b2["pending"] == 1 and b2["waiting"] == b["waiting"], str(b2))
    check("the badge holds no value", sv not in json.dumps(b2))
    check("the manifest and icons are public static files", all(req(p)[0] == 200 for p in ("/secrets/manifest.webmanifest", "/secrets/icon.svg", "/secrets/icon-192.png", "/secrets/icon-512.png", "/secrets/icon-maskable-512.png")))
    man = json.loads(req("/secrets/manifest.webmanifest")[2])
    check("…the manifest is an app of its own, scoped to /secrets/", man["scope"] == "/secrets/" and man["start_url"] == "/secrets/" and man["short_name"] == "Secrets")
    sc, sh2, _ = req("/files/?secret=" + ms["id"], OWNER)
    check("an old /files/?secret= push link redirects to Secrets", sc == 302 and sh2.get("Location") == "/secrets/?secret=" + ms["id"], f"{sc} {sh2.get('Location')}")
    sc, sh2, _ = req("/?shared=1&secret=" + ms["id"], OWNER)
    check("…and so does the oldest /?shared=1&secret= form", sc == 302 and sh2.get("Location") == "/secrets/?secret=" + ms["id"], f"{sc} {sh2.get('Location')}")
    fb = json.loads(req("/api/files/badge", OWNER)[2])
    check("Files' badge no longer counts secrets", fb["secrets"] == 0, str(fb))
    files = req("/files/", OWNER)[2].decode()
    check("the Files page no longer carries the vault's script, only a link to Secrets", "window.boardSecrets=" not in files and "/secrets/" in files)
    home_page = req("/?demo=1", OWNER)[2].decode()
    # the big scripts and styles are hashed files since the page was split (board_static.py): the page as the browser assembles it
    for ref in re.findall(r'(?:src|href)="(/static/[^"]+)"', home_page):
        home_page += req(ref, OWNER)[2].decode()
    check("the owner's board has the header Secrets button beside Files, and the menu entry", "secretsbtn" in home_page and "app-secrets" in home_page and home_page.index("sharesbtn") < home_page.index("secretsbtn"))
    check("a visitor's board has neither", "secretsbtn" not in req("/?demo=1")[2].decode() and "app-secrets" not in req("/?demo=1")[2].decode())
    apps = json.loads(urllib.request.urlopen(urllib.request.Request(base + "/api/control/apps", headers=dict(OWNER, **{"X-Board": "1"})), timeout=15).read())
    check("/api/control/apps lists Secrets with its own version, built in, and a newest changelog line",
          apps["secrets"]["version"] == app.SECRETS_VERSION and apps["secrets"]["status"]["state"] == "builtin" and (apps["secrets"].get("changelog_latest") or {}).get("version") == app.SECRETS_VERSION, str(apps.get("secrets")))
    # the vault's own routes still need the owner and same origin
    c, _, _ = req("/api/control/secrets/history", {"Content-Type": "application/json"}, "POST", b"{}")
    check("the vault's routes (history included) refuse a visitor", c in (401, 403), str(c))
finally:
    srv.terminate()
    srv.wait(10)

hay = b""
for dp, _, fs in os.walk(work):
    for n in fs:
        try:
            hay += open(os.path.join(dp, n), "rb").read()
        except OSError:
            pass
check("a grep of the whole test tree finds no value in the clear", not any(x.encode() in hay for x in V))
print("OK: secrets app" if not fails else f"FAIL: secrets app ({fails} failed)")
sys.exit(1 if fails else 0)
