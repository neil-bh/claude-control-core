#!/usr/bin/env python3
"""The owner's profile (0.93.0): name, picture, colour, stored with the auth state and served as "You" at /api/avatar.
Throwaway everything (own HOME, BOARD_CONFIG_DIR, BOARD_AUTH_DIR, BOARD_NO_PUSH, a board on a free 127.0.0.1 port).
Proves: picture validation (type by content, size, pixels, truncated files, metadata stripped, with and without Pillow);
routes are explicit and sensitive; writes need a device with a step-up (an owner with no device, or a stranger, is refused);
a local-token caller can write; /api/avatar serves the picture to the owner only, with the right type, ETag and 304, falls
back to initials then to the legacy avatar.png; removing the picture falls back again; the audit log carries no picture bytes."""
import http.client
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import zlib

HERE = os.path.dirname(os.path.realpath(__file__))
BIN = os.path.join(HERE, "..", "server", "bin")
sys.path.insert(0, BIN)
work = tempfile.mkdtemp(prefix="board-auth-profile-")
CFG, ST, HOME = os.path.join(work, "config"), os.path.join(work, "state"), os.path.join(work, "home")
os.makedirs(HOME)
os.environ.update(BOARD_CONFIG_DIR=CFG, BOARD_AUTH_DIR=ST, BOARD_OWNER_LOGIN="owner@test", HOME=HOME, BOARD_NO_PUSH="1")
os.environ.pop("BOARD_AUTH", None)
import board_auth as A  # noqa: E402

fails = 0


def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1


def chunk(t, d):
    return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)


def png(w=8, h=8, extra=b""):
    raw = b"".join(b"\x00" + b"\xec\x8a\x63" * w for _ in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + extra
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


EXIF_PNG = chunk(b"tEXt", b"Comment\x00SECRET-GPS-1234") + chunk(b"eXIf", b"SECRET-EXIF")


def jpeg(w=8, h=8, app=b""):
    sof = b"\xff\xc0" + struct.pack(">HBHHB", 11, 8, h, w, 1) + b"\x01\x11\x00"
    sos = b"\xff\xda" + struct.pack(">HBBB", 8, 1, 1, 0) + b"\x00\x3f\x00"
    return b"\xff\xd8" + app + sof + sos + b"\x00\x01\x02" + b"\xff\xd9"


def webp(w=8, h=8, extra=b""):
    vp8l = b"\x2f" + (((h - 1) << 14) | (w - 1)).to_bytes(4, "little") + b"\x00\x00\x00"
    body = b"WEBP" + extra + b"VP8L" + struct.pack("<I", len(vp8l)) + vp8l + (b"\x00" if len(vp8l) & 1 else b"")
    return b"RIFF" + struct.pack("<I", len(body)) + body


def big_png(w, h):  # header-only: refused on its size before anything is decoded
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", b"\x00") + chunk(b"IEND", b"")


def refused(data):
    try:
        A.picture_clean(data)
        return None
    except ValueError as e:
        return str(e)


# ------------------------------------------------------------------ 1. picture validation, structural path (no Pillow)
A._PIL = None
out, ct = A.picture_clean(png(extra=EXIF_PNG))
check("png: accepted, metadata chunks dropped", ct == "image/png" and b"SECRET" not in out and out.startswith(b"\x89PNG") and out.endswith(chunk(b"IEND", b"")))
out, ct = A.picture_clean(jpeg(app=b"\xff\xe1" + struct.pack(">H", 14) + b"Exif\x00\x00SECRET"))
check("jpeg: accepted, APP1/EXIF dropped", ct == "image/jpeg" and b"SECRET" not in out and out[:2] == b"\xff\xd8" and out[-2:] == b"\xff\xd9")
exif_chunk = b"EXIF" + struct.pack("<I", 8) + b"SECRET!!"
out, ct = A.picture_clean(webp(extra=exif_chunk))
check("webp: accepted, EXIF chunk dropped, RIFF length fixed", ct == "image/webp" and b"SECRET" not in out and struct.unpack("<I", out[4:8])[0] + 8 == len(out))
check("a GIF is refused by content (bad_type)", refused(b"GIF89a" + b"\x00" * 40) == "bad_type")
check("an SVG named .png is refused (bad_type)", refused(b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>") == "bad_type")
check("HTML is refused", refused(b"<html><script>1</script></html>") == "bad_type")
check("empty is refused", refused(b"") == "bad_image")
check("a truncated png is refused", refused(png()[:-20]) == "bad_image")
check("a truncated jpeg is refused", refused(jpeg()[:-4]) == "bad_image")
check("over 1 MB is refused (too_big)", refused(png(extra=chunk(b"IDAT", b"\x00" * (1024 * 1024)))) == "too_big")
check("a 20000 x 20000 png header is refused before any decode (too_large_px)", refused(big_png(20000, 20000)) == "too_large_px")
check("a 5000 px wide jpeg is refused (too_large_px)", refused(jpeg(5000, 10)) == "too_large_px")

# ------------------------------------------------------------------ 2. with Pillow (when present): re-encoded square png
A._PIL = None
try:
    from PIL import Image as PILI
    A._PIL = PILI
except Exception:
    pass
if A._PIL:
    out, ct = A.picture_clean(png(40, 20, extra=EXIF_PNG))
    from PIL import Image
    import io
    im = Image.open(io.BytesIO(out))
    check("pillow: re-encoded as a square png (cropped to the shorter side), no metadata", ct == "image/png" and im.size == (20, 20) and b"SECRET" not in out)
    check("pillow: a structurally fine but undecodable png is refused", refused(png()[:60] + b"\x00" * 30 + chunk(b"IEND", b"")) in ("bad_image",))
else:
    print("  SKIP pillow checks (Pillow not installed)")

# ------------------------------------------------------------------ 3. name, colour, initials
check("initials: two words, one word, none", (A.initials("Nell Bryant"), A.initials("nell"), A.initials("   "), A.initials("")) == ("NB", "NE", "", ""))
p = A.profile_set("  Nell\n  <b>Bryant</b> " + "x" * 80, "#ABCDEF")
check("name is cleaned and bounded, colour lower-cased", len(p["name"]) <= A.NAME_MAX and "\n" not in p["name"] and p["colour"] == "#abcdef", str(p))
check("a bad colour is dropped, not stored", A.profile_set("Nell", "red; background:url(x)")["colour"] == "" and A.profile_set("Nell", "#12")["colour"] == "")
check("profile.json is mode 600", oct(os.stat(os.path.join(ST, "profile.json")).st_mode & 0o777) == "0o600")

# ------------------------------------------------------------------ 4. routes are explicit and sensitive
for r in ("/api/auth/profile", "/api/auth/profile/picture", "/api/auth/profile/picture/remove"):
    check(f"{r}: explicit and sensitive", A.explicit(r) and A.classify("POST", r) == "sensitive")
check("/api/avatar stays a read route", A.explicit("/api/avatar") and A.classify("GET", "/api/avatar") == "read")
check("sensitive needs a step-up: owner + device without one -> stepup, none at all -> deny",
      A.decide({"klass": "sensitive", "owner": True, "device": True, "stepup": False}) == "stepup"
      and A.decide({"klass": "sensitive", "owner": True, "device": False}) == "deny"
      and A.decide({"klass": "sensitive", "owner": False, "device": True, "stepup": True}) == "deny")

# ------------------------------------------------------------------ 5. over HTTP on a throwaway board
A.picture_remove()
A.profile_set("", "")
s_ = socket.socket()
s_.bind(("127.0.0.1", 0))
port = s_.getsockname()[1]
s_.close()
TPL = os.path.join(work, "tpl")
os.makedirs(os.path.join(TPL, "profiles", "python"))
json.dump({"description": "Python."}, open(os.path.join(TPL, "profiles", "python", "profile.json"), "w"))
env = dict(os.environ, BOARD_TEMPLATE_DIR=TPL, BOARD_CONTROL_AUDIT=os.path.join(work, "control-audit.log"), BOARD_USAGE_SAMPLER="0",
           BOARD_TTYD="127.0.0.1:1")
srv = subprocess.Popen([os.path.join(BIN, "board"), "--serve", f"127.0.0.1:{port}"], env=env,
                       stdout=open(os.path.join(work, "b.out"), "w"), stderr=open(os.path.join(work, "b.err"), "w"))
OWN = {"Tailscale-User-Login": "owner@test", "X-Board": "1"}
STR = {"Tailscale-User-Login": "x@y", "X-Board": "1"}


def req(method, path, headers, body=None, ctype="application/json"):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=120)
    h = dict(headers)
    if isinstance(body, (dict, list)):
        body = json.dumps(body).encode()
    if body is not None:
        h["Content-Type"] = ctype
    c.request(method, path, body=body, headers=h)
    r = c.getresponse()
    data = r.read()
    hd = {}
    for k, v in r.getheaders():
        hd[k.lower()] = hd[k.lower()] + ", " + v if k.lower() in hd else v  # repeated headers (two CSPs) are all kept
    out = (r.status, data, hd)
    c.close()
    return out


def js(t):
    try:
        return json.loads(t[1])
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
    r0 = req("GET", "/api/avatar", OWN)
    check("avatar: no profile and no legacy file: the sign-in name's initial (0.99.0)", r0[0] == 200 and b">OW<" in r0[1], r0[:2])
    check("profile write: an owner with no device is refused (401)", req("POST", "/api/auth/profile", OWN, {"name": "Nell"})[0] == 401)
    check("profile write: a stranger is refused (403 not_owner)", js(req("POST", "/api/auth/profile", STR, {"name": "Nell"})).get("error") == "not_owner")
    check("picture write: an owner with no device is refused (401)", req("POST", "/api/auth/profile/picture", OWN, png(), "image/png")[0] == 401)
    r = req("POST", "/api/auth/profile", LOC, {"name": "Nell Bryant", "colour": "#3366cc"})
    check("profile write (local token): 200 and returned", r[0] == 200 and js(r)["profile"]["name"] == "Nell Bryant" and js(r)["profile"]["initials"] == "NB", str(r[1][:200]))
    st = js(req("GET", "/api/auth/status", OWN))
    check("status carries the profile for the owner", st.get("profile", {}).get("name") == "Nell Bryant" and st["profile"]["picture"] is False, str(st)[:200])
    r = req("GET", "/api/avatar", OWN)
    check("avatar falls back to an initials svg", r[0] == 200 and r[2]["content-type"].startswith("image/svg+xml") and b">NB<" in r[1] and b"#3366cc" in r[1], str(r[1][:100]))
    check("avatar svg is sandboxed (nosniff + CSP)", r[2].get("x-content-type-options") == "nosniff" and "sandbox" in r[2].get("content-security-policy", ""), str(r[2]))
    check("avatar is owner only: a stranger gets 404", req("GET", "/api/avatar", STR)[0] == 404 and req("GET", "/api/avatar", {})[0] == 404)
    r = req("POST", "/api/auth/profile/picture", LOC, png(32, 32, extra=EXIF_PNG), "image/png")
    check("picture upload (local token): 200, picture flag and version set", r[0] == 200 and js(r)["profile"]["picture"] and js(r)["profile"]["v"], str(r[1][:200]))
    r = req("GET", "/api/avatar", OWN)
    check("avatar now serves the picture as png, no metadata", r[0] == 200 and r[2]["content-type"] == "image/png" and r[1][:4] == b"\x89PNG" and b"SECRET" not in r[1])
    etag = r[2]["etag"]
    r2 = req("GET", "/api/avatar", {**OWN, "If-None-Match": etag})
    check("ETag revalidation answers 304 with no body", r2[0] == 304 and r2[1] == b"", str(r2[0]))
    check("avatar is private, never a public cache", "private" in r[2]["cache-control"])
    r = req("POST", "/api/auth/profile/picture", LOC, b"GIF89a" + b"\x00" * 50, "image/png")
    check("a gif sent as image/png is refused 400 bad_type", r[0] == 400 and js(r)["error"] == "bad_type")
    # Only the headers are sent: the board must answer from Content-Length alone. Sending the megabyte as well raced the
    # board closing the connection (it never reads the body), and now and then ended in BrokenPipeError on a slow machine.
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=120)
    c.putrequest("POST", "/api/auth/profile/picture")
    for k, v in {**LOC, "Content-Type": "image/png", "Content-Length": str(A.PIC_MAX + 10)}.items():
        c.putheader(k, v)
    c.endheaders()
    r = c.getresponse()
    r.read()
    c.close()
    check("an oversize body is refused 413 before it is read", r.status == 413, str(r.status))
    check("the old picture survives a refused upload", req("GET", "/api/avatar", OWN)[2]["content-type"] == "image/png")
    r = req("POST", "/api/auth/profile/picture/remove", LOC, {})
    check("remove picture: 200, back to initials", r[0] == 200 and not js(r)["profile"]["picture"] and b">NB<" in req("GET", "/api/avatar", OWN)[1])
    check("the picture file is gone from disk", not os.path.exists(os.path.join(ST, "profile-picture.bin")))
    req("POST", "/api/auth/profile", LOC, {"name": "", "colour": ""})
    r1 = req("GET", "/api/avatar", OWN)
    check("no name, no picture: the sign-in initial again", r1[0] == 200 and b">OW<" in r1[1], r1[:2])
    os.makedirs(CFG, exist_ok=True)
    open(os.path.join(CFG, "avatar.png"), "wb").write(png())
    r = req("GET", "/api/avatar", OWN)
    check("the legacy <config>/avatar.png still serves when there is no profile", r[0] == 200 and r[2]["content-type"] == "image/png")
    audit = open(os.path.join(ST, "audit.log"), encoding="utf-8").read() if os.path.exists(os.path.join(ST, "audit.log")) else ""
    check("audit records profile events with no picture bytes or name", "profile_picture_set" in audit and "SECRET" not in audit and "Nell" not in audit)
finally:
    srv.terminate()
    try:
        srv.wait(10)
    except Exception:
        srv.kill()
shutil.rmtree(work, ignore_errors=True)
print("OK" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
