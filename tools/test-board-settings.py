#!/usr/bin/env python3
"""Settings saved with the profile (0.99.0) and the profile name used everywhere. Throwaway everything (own HOME, BOARD_CONFIG_DIR,
BOARD_AUTH_DIR, a board on a free 127.0.0.1 port). Proves:
  - the allow-list: a theme, a fold, a voice choice pass; a token, the board URL, biometrics, a history key, a bad value, an oversize
    value and a bad key are refused;
  - merge is last-write-wins per key, a stale write loses, a write stamped far ahead is refused, a removal is a tombstone;
  - settings.json is mode 600 and holds only allow-listed keys;
  - over HTTP: GET is class read, save is class owner, both need the owner; an oversize body is refused; a stranger is refused;
  - two "devices" (two clients) end with the same settings; the page is served with the seed (window.__BSET / __ME) before any other script;
  - the profile name: default is the sign-in login's first name part, else "You"; a profile name wins; status carries login and display."""
import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.realpath(__file__))
BIN = os.path.join(HERE, "..", "server", "bin")
sys.path.insert(0, BIN)
work = tempfile.mkdtemp(prefix="board-settings-")
CFG, ST, HOME = os.path.join(work, "config"), os.path.join(work, "state"), os.path.join(work, "home")
os.makedirs(HOME)
os.environ.update(BOARD_CONFIG_DIR=CFG, BOARD_AUTH_DIR=ST, BOARD_OWNER_LOGIN="nell.smith@example.com", HOME=HOME, BOARD_NO_PUSH="1")
os.environ.pop("BOARD_AUTH", None)
import board_auth as A  # noqa: E402
import board_settings as S  # noqa: E402

fails = 0


def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1


# ------------------------------------------------------------------ 1. the allow-list
OK = [("board-focus-size", "827.3333129882812"), ("board-theme", "dark"), ("board-tl-zoom", "1.4"), ("board-cc-ov-p-feed", "1"), ("board-cc-dv-p-helpers", "0"), ("board-voice-name", "af_heart"),
      ("board-voice-name2", "on"), ("board-focus-auto", "1"), ("board-haptics", "off"), ("board-sky", "tower"), ("board-term-font-phone", "16")]
NO = [("board-zoom", "1.4"), ("board-dock-w", "800"), ("board-voice-flow-car", "on"), ("board-voice-auto-my-app", "1"), ("board-pwa-seen", "1"), ("board-install-dismissed", "1"), ("board-ask-hist", "[]"), ("board-theme", "purple"), ("board-tl-zoom", "huge"),
      ("board-cc-ov-x", "yes"), ("device-token", "abc"), ("board-url", "https://x"), ("board-biometric", "1"), ("board-sync-meta", "{}"),
      ("board-theme", "d" * 300), ("x" * 100, "1"), ("board-voice-name", 5), ("board-cc-ov-p/../x", "1")]
check("allowed keys pass the schema", all(S.check(k, v) is None for k, v in OK), str([(k, S.check(k, v)) for k, v in OK if S.check(k, v)]))
check("secrets, tokens, URLs, device-local keys, bad values and bad keys are refused", all(S.check(k, v) for k, v in NO),
      str([(k, S.check(k, v)) for k, v in NO if not S.check(k, v)]))
check("a removal (null) needs only an allowed key", S.check("board-theme", None) is None and S.check("board-pwa-seen", None) == "not_allowed")

# ------------------------------------------------------------------ 2. merge: last write wins per key
now = int(time.time() * 1000)
doc, rej = S.merge({"board-theme": {"v": "dark", "t": now}, "board-tl-zoom": {"v": "1.2", "t": now}, "board-pwa-seen": {"v": "1", "t": now}})
check("merge stores allowed keys and rejects the rest", doc["keys"]["board-theme"]["v"] == "dark" and "board-pwa-seen" not in doc["keys"]
      and [r["why"] for r in rej] == ["not_allowed"], str(rej))
doc, rej = S.merge({"board-theme": {"v": "light", "t": now - 5000}})
check("an older write loses", doc["keys"]["board-theme"]["v"] == "dark" and not rej)
doc, rej = S.merge({"board-theme": {"v": "light", "t": now + 1000}, "board-tl-zoom": {"v": "1.3", "t": now}})
check("a newer write wins; an equal time keeps what is stored", doc["keys"]["board-theme"]["v"] == "light" and doc["keys"]["board-tl-zoom"]["v"] == "1.2")
doc, rej = S.merge({"board-sky": {"v": "office", "t": now + 3 * 24 * 3600 * 1000}})
check("a write stamped days ahead is refused", [r["why"] for r in rej] == ["future"] and "board-sky" not in doc["keys"])
doc, rej = S.merge({"board-tl-zoom": {"v": None, "t": now + 2000}})
check("a removal is a tombstone that wins over older values", doc["keys"]["board-tl-zoom"] == {"v": None, "t": now + 2000})
doc, rej = S.merge({"board-tl-zoom": {"v": "2", "t": now + 1500}})
check("and loses to nothing newer than itself", doc["keys"]["board-tl-zoom"]["v"] is None)
doc, rej = S.merge({"board-theme": {"v": "dark", "t": "yesterday"}, "board-sky": "tower", "board-tab": {"v": "sky"}})
check("bad times and shapes are rejected", sorted(r["why"] for r in rej) == ["bad_request", "bad_time", "bad_time"], str(rej))
big = {f"board-cc-ov-k{i}": {"v": "1", "t": now} for i in range(S.KEYS_MAX + 20)}
doc, rej = S.merge(big)
check("the document is bounded", len(doc["keys"]) <= S.KEYS_MAX and any(r["why"] == "too_many" for r in rej))
p = os.path.join(ST, "settings.json")
check("settings.json is mode 600", oct(os.stat(p).st_mode & 0o777) == "0o600")
check("it holds only allow-listed keys", all(S.check(k, e["v"]) is None for k, e in json.load(open(p))["keys"].items()))
S.reset()
check("reset forgets it", S.load()["keys"] == {} and not os.path.exists(p))

# ------------------------------------------------------------------ 3. the profile name
check("first name from a login", (A.first_name("nell.smith@example.com"), A.first_name("OWNER@test"), A.first_name("a_b+c@x"), A.first_name(""), A.first_name("@x")) == ("Nell", "Owner", "A", "", ""))
check("display: profile name wins, else the login's first name, else You",
      (A.display_name("Alex", "nell@x"), A.display_name("", "nell@x"), A.display_name("", ""), A.display_name(None, None)) == ("Alex", "Nell", "You", "You"))
pp = A.profile_public()
check("profile_public carries login and display (default: the sign-in first name)", pp["login"] == "nell.smith@example.com" and pp["display"] == "Nell" and not pp["set"], str(pp))
A.profile_set("Alex", "#112233")
pp = A.profile_public()
check("a profile name replaces it", pp["display"] == "Alex" and pp["set"] and pp["colour"] == "#112233")
A.profile_set("", "")

# ------------------------------------------------------------------ 4. ROUTES
check("GET /api/auth/settings is explicit and read", A.explicit("/api/auth/settings") and A.classify("GET", "/api/auth/settings") == "read")
check("POST /api/auth/settings/save is explicit and owner", A.explicit("/api/auth/settings/save") and A.classify("POST", "/api/auth/settings/save") == "owner")

# ------------------------------------------------------------------ 5. over HTTP
s_ = socket.socket()
s_.bind(("127.0.0.1", 0))
port = s_.getsockname()[1]
s_.close()
TPL = os.path.join(work, "tpl")
os.makedirs(os.path.join(TPL, "profiles", "python"))
json.dump({"description": "Python."}, open(os.path.join(TPL, "profiles", "python", "profile.json"), "w"))
env = dict(os.environ, BOARD_TEMPLATE_DIR=TPL, BOARD_CONTROL_AUDIT=os.path.join(work, "control-audit.log"), BOARD_USAGE_SAMPLER="0", BOARD_TTYD="127.0.0.1:1")
srv = subprocess.Popen([os.path.join(BIN, "board"), "--serve", f"127.0.0.1:{port}"], env=env,
                       stdout=open(os.path.join(work, "b.out"), "w"), stderr=open(os.path.join(work, "b.err"), "w"))
OWN = {"Tailscale-User-Login": "nell.smith@example.com", "X-Board": "1"}
STR = {"Tailscale-User-Login": "x@y", "X-Board": "1"}


def req(method, path, headers, body=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    h = dict(headers)
    if isinstance(body, (dict, list)):
        body = json.dumps(body).encode()
    if body is not None:
        h["Content-Type"] = "application/json"
    c.request(method, path, body=body, headers=h)
    r = c.getresponse()
    data = r.read()
    c.close()
    return r.status, data


def js(r):
    try:
        return json.loads(r[1])
    except ValueError:
        return {}


try:
    for _ in range(300):
        try:
            if req("GET", "/api/auth/local", OWN)[0] in (200, 401, 403):
                break
        except OSError:
            time.sleep(0.2)
    LOC = {**OWN, "X-Board-Local": open(A.local_token()).read().strip()}
    t0 = int(time.time() * 1000)
    _i1, TK1 = A.create_device("laptop")
    _i2, TK2 = A.create_device("phone")
    D1, D2 = {"Cookie": f"board_device={TK1}", **OWN}, {"Cookie": f"board_device={TK2}", **OWN}
    r = req("POST", "/api/auth/settings/save", OWN, {"keys": {"board-theme": {"v": "dark", "t": t0}}})
    check("save: with sign-in off the Tailscale owner may save (preferences are not a sensitive control)", r[0] == 200 and js(r)["ok"], str(r))
    check("with sign-in on, class owner needs a device token (decide)", A.decide({"klass": "owner", "owner": True, "device": False}) == "deny"
          and A.decide({"klass": "owner", "owner": True, "device": True}) == "allow")
    S.reset()
    r = req("GET", "/api/auth/settings", OWN)
    check("GET: an empty document at first", r[0] == 200 and js(r)["keys"] == {} and js(r)["ok"], str(r))
    r = req("GET", "/api/auth/settings", STR)
    check("GET: a stranger is refused (not_owner)", r[0] == 403 and js(r).get("error") == "not_owner")
    r = req("POST", "/api/auth/settings/save", STR, {"keys": {"board-theme": {"v": "dark", "t": t0}}})
    check("save: a stranger is refused", r[0] == 403)
    # device A saves, device B reads: the same settings on a new device
    r = req("POST", "/api/auth/settings/save", D1, {"keys": {"board-theme": {"v": "dark", "t": t0}, "board-cc-ov-p-feed": {"v": "1", "t": t0},
                                                              "board-voice-speed": {"v": "1.2", "t": t0}, "board-pwa-seen": {"v": "1", "t": t0}}})
    j = js(r)
    check("save: 200, merged document and what was rejected", r[0] == 200 and j["ok"] and j["keys"]["board-theme"]["v"] == "dark" and [x["key"] for x in j["rejected"]] == ["board-pwa-seen"], str(r))
    r = req("GET", "/api/auth/settings", D2)
    j = js(r)
    check("a second device reading gets the same settings", sorted(j["keys"]) == ["board-cc-ov-p-feed", "board-theme", "board-voice-speed"], str(j))
    r = req("POST", "/api/auth/settings/save", D2, {"keys": {"board-theme": {"v": "light", "t": t0 - 99999}}})
    check("a stale write from an old device does not win", js(req("GET", "/api/auth/settings", D1))["keys"]["board-theme"]["v"] == "dark")
    r = req("POST", "/api/auth/settings/save", D2, {"keys": {"board-theme": {"v": "light", "t": t0 + 5}}})
    check("a newer one does", js(req("GET", "/api/auth/settings", D1))["keys"]["board-theme"]["v"] == "light")
    r = req("POST", "/api/auth/settings/save", D1, b'{"keys": {"board-tab": {"v": "' + b"x" * 70000 + b'", "t": 1}}}')
    check("an oversize body is refused 400 before it is stored", r[0] == 400)
    r = req("POST", "/api/auth/settings/save", D1, b"not json")
    check("a body that is not JSON is refused 400", r[0] == 400)
    r = req("POST", "/api/auth/settings/save", D1, {"keys": ["x"]})
    check("keys must be an object", r[0] == 200 and js(r)["rejected"] and not js(r)["rejected"][0]["key"])
    st = js(req("POST", "/api/auth/status", OWN, {}))
    check("status carries the profile with login and display", st["profile"]["login"] == "nell.smith@example.com" and st["profile"]["display"] == "Nell", str(st.get("profile")))
    # the page: the seed comes before any other script
    r = req("GET", "/", OWN)
    page = r[1].decode("utf-8", "replace")
    i_b, i_m, i_scr = page.find("window.__BSET="), page.find("window.__ME="), page.find("<script", page.find("<script") + 1)
    check("the Overview is served with the settings seed and the owner's name, before the page's own scripts",
          r[0] == 200 and 0 < i_m < i_b < page.find("(function(){var z=boardZoomDefault") and '"display": "Nell"' in page, str((i_m, i_b)))
    check("the seed carries the saved values", '"board-theme": {"t": ' in page or '"board-theme"' in page and '"light"' in page)
    check("a visitor's page gets neither", "window.__BSET=" not in req("GET", "/", STR)[1].decode("utf-8", "replace"))
    r = req("GET", "/wall", OWN)
    check("the wall gets the owner's name", r[0] == 200 and b"window.__ME=" in r[1])
    # the profile name flows to the page seed
    req("POST", "/api/auth/profile", LOC, {"name": "Alex", "colour": "#336699"})
    page = req("GET", "/", OWN)[1].decode("utf-8", "replace")
    check("a profile name replaces the default in the page seed", '"display": "Alex"' in page and '"colour": "#336699"' in page)
    req("POST", "/api/auth/profile", LOC, {"name": "", "colour": ""})
    check("the audit log records saves without values", "settings_save" in open(os.path.join(ST, "audit.log"), encoding="utf-8").read()
          and "dark" not in open(os.path.join(ST, "audit.log"), encoding="utf-8").read())
finally:
    srv.terminate()
    try:
        srv.wait(10)
    except Exception:
        srv.kill()
shutil.rmtree(work, ignore_errors=True)
print("OK" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
