#!/usr/bin/env python3
"""The viewer's server side (0.38.0): thumbnails, pins and versions. Throwaway store and board (fake HOME,
BOARD_NO_PUSH, BOARD_OWNER_LOGIN); never touches real tmux or the real store.

Proves: /s/<id>/thumb is owner only (a visitor and another Tailscale user get 403), makes a small picture (Pillow or
ffmpeg) cached in the item's folder, serves the cached copy the second time, makes a new one for a new version (the
old one goes); a video gets its first frame when ffmpeg is there; a file with no picture gets 404 (the drawer shows
an icon); a damaged picture gets 404 and is not decoded again. Pins: `pin` / `unpin` keep an item at the top (the
page's list says pinned), the owner's POST pin route works and a visitor's is refused; `pin <slug> --latest <glob>`
copies the newest match in, a newer file becomes a new version once it has settled (not while it is still being
written), /s/<slug> serves it, unpinning stops the following; refused: no match, a pattern escaping --dir. Versions:
/s/<id>?v=N serves a kept earlier version (owner only), a pruned or bad one is 404; the page's item lists the kept
versions; an earlier version opened does not count as "seen"."""
import json, os, shutil, socket, subprocess, sys, tempfile, time, urllib.request, urllib.error

HERE = os.path.dirname(os.path.realpath(__file__))
BIN = os.path.join(HERE, "..", "server", "bin")
sys.path.insert(0, BIN)
fails = 0


def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1


work = tempfile.mkdtemp(prefix="board-viewer-")
home = os.path.join(work, "home")
os.makedirs(os.path.join(home, ".claude", "sessions"))
store = os.path.join(home, ".local", "state", "claude-board", "shares")
os.environ["HOME"] = home
os.environ["BOARD_SHARES_DIR"] = store
import board_store as bs  # noqa: E402

try:
    from PIL import Image
except ImportError:
    Image = None
FFMPEG = shutil.which("ffmpeg")


def mk(name, data=None, size=None, colour=(200, 40, 40)):
    p = os.path.join(work, "src", name)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    if size and Image:
        Image.new("RGB", size, colour).save(p)
    elif size and FFMPEG:
        subprocess.run([FFMPEG, "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"color=c=red:s={size[0]}x{size[1]}", "-frames:v", "1", p], check=True)
    else:
        with open(p, "wb") as f:
            f.write(data if isinstance(data, bytes) else str(data).encode())
    return p


def run(*args, cwd=None):
    env = dict(os.environ, BOARD_URL="https://board.test")
    r = subprocess.run([os.path.join(BIN, "claude-control"), *args], capture_output=True, text=True, env=env, cwd=cwd or work, timeout=60)
    return r.returncode, r.stdout + r.stderr


try:
    tools = Image or FFMPEG
    pic = bs.put(mk("big.png", size=(1600, 900)), "a big picture", "demo-v")
    vid = None
    if FFMPEG:
        vp = os.path.join(work, "src", "clip.mp4")
        subprocess.run([FFMPEG, "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=10", "-t", "1",
                        "-pix_fmt", "yuv420p", vp], check=True)
        vid = bs.put(vp, "a clip", "demo-v")
    txt = bs.put(mk("notes.txt", "plain words"), "", "demo-v")
    broken = bs.put(mk("broken.png", b"\x89PNG not really"), "", "demo-v")
    ed = mk("editor.html", "<title>E</title>v1")
    v1 = bs.put(ed, "the editor", "demo-v", slug="ed")
    for i in (2, 3):
        mk("editor.html", f"<title>E</title>v{i}")
        bs.put(ed, slug="ed")

    # ---------------- unit: pins ----------------
    c, out = run("pin", txt["id"])
    check("pin <id> keeps it at the top (exit 0, pinned in meta, pinned on the page)", c == 0 and bs.get(txt["id"]).get("pinned")
          and bs.public(bs.get(txt["id"]))["pinned"], out)
    c, out = run("list")
    check("list marks it [pin]", c == 0 and f"{txt['id']}" in out and "[pin]" in out, out)
    c, out = run("unpin", txt["id"])
    check("unpin undoes it", c == 0 and not bs.get(txt["id"]).get("pinned"), out)
    check("pin of an unknown item: exit 2", run("pin", "nothing-here")[0] == 2)
    dist = os.path.join(work, "dist")
    os.makedirs(dist)
    check("pin --latest with nothing matching yet: exit 2", run("pin", "lvl", "--latest", "level-*.html", "--dir", dist)[0] == 2)
    check("pin --latest with a pattern leaving --dir: exit 2", run("pin", "lvl", "--latest", "../src/*.html", "--dir", dist)[0] == 2
          and run("pin", "lvl", "--latest", "/etc/*", "--dir", dist)[0] == 2)
    a1 = os.path.join(dist, "level-1.html")
    with open(a1, "w") as f:
        f.write("<title>Level editor</title>one")
    old = time.time() - 60
    os.utime(a1, (old, old))
    c, out = run("pin", "lvl", "Alex's", "level", "editor", "--latest", "level-*.html", "--dir", dist, "--project", "demo-v")
    lv = bs.by_slug("lvl")
    check("pin <slug> --latest copies the newest match in and prints where it follows",
          c == 0 and lv and lv["name"] == "level-1.html" and lv["pin"]["glob"] == "level-*.html" and lv["pinned"]
          and lv["caption"] == "Alex's level editor" and "follows level-*.html" in out and "/s/lvl" in out, out)
    pub = bs.public(lv)
    check("the page sees pinned + the pattern, never the folder", pub["pinned"] and pub["follows"] == "level-*.html"
          and dist not in json.dumps(pub), json.dumps(pub))
    a2 = os.path.join(dist, "level-2.html")
    with open(a2, "w") as f:
        f.write("<title>Level editor</title>two")
    check("a file still being written is not copied yet", bs.sync_pins() == [] and bs.by_slug("lvl")["versions"] == 1)
    os.utime(a2, (old + 10, old + 10))
    got = bs.sync_pins()
    lv = bs.by_slug("lvl")
    check("once settled, the newer match becomes version 2 of the pin", len(got) == 1 and lv["versions"] == 2 and lv["name"] == "level-2.html"
          and open(bs.file_of(lv)).read().endswith("two"), json.dumps(lv)[:300])
    check("…keeping the caption and the pin", lv["caption"] == "Alex's level editor" and lv["pin"]["glob"] == "level-*.html")
    check("nothing new: no version", bs.sync_pins() == [] and bs.by_slug("lvl")["versions"] == 2)
    a3 = os.path.join(dist, "level-3.html")
    with open(a3, "w") as f:
        f.write("three")
    os.utime(a3, (old + 20, old + 20))
    info = bs.serve_info("lvl")
    check("/s/<slug> serving follows the newest file even before the notifier polls", info and open(info[0]).read() == "three"
          and bs.by_slug("lvl")["versions"] == 3)
    c, out = run("unpin", "lvl")
    a4 = os.path.join(dist, "level-4.html")
    with open(a4, "w") as f:
        f.write("four")
    os.utime(a4, (old + 30, old + 30))
    check("unpin stops following", c == 0 and bs.sync_pins() == [] and bs.by_slug("lvl")["versions"] == 3 and not bs.by_slug("lvl").get("pin"))

    # ---------------- unit: versions ----------------
    m = bs.by_slug("ed")
    pub = bs.public(m)
    check("the page's item lists the kept versions, newest first", pub["kept"] == [3, 2, 1] and set(pub["vat"]) == {"1", "2"}, json.dumps(pub["kept"]))
    fp, name = bs.version_file(m, 1)
    check("version_file finds an earlier version under its own name", fp and open(fp).read().endswith("v1") and name == "editor.html", repr((fp, name)))
    check("…and None for one never made", bs.version_file(m, 9) == (None, None))

    # ---------------- server ----------------
    senv = {k: v for k, v in os.environ.items() if k != "BOARD_SHARES_DIR"}
    senv.update(HOME=home, BOARD_OWNER_LOGIN="owner@test", BOARD_NO_PUSH="1", CLAUDE_ACTIVITY_DIR=os.path.join(home, "act"),
                BOARD_CONTROL_AUDIT=os.path.join(home, "audit.log"))
    sk = socket.socket()
    sk.bind(("127.0.0.1", 0))
    port = sk.getsockname()[1]
    sk.close()
    srv = subprocess.Popen([os.path.join(BIN, "board"), "--serve", f"127.0.0.1:{port}"], env=senv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    OWNER = {"Tailscale-User-Login": "owner@test"}

    def req(path, headers=None, method="GET", body=None):
        r = urllib.request.Request(base + path, headers=headers or {}, method=method, data=body)
        try:
            with urllib.request.urlopen(r, timeout=30) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()

    def post(path, body, headers=OWNER):
        h = dict(headers, **{"X-Board": "1", "Content-Type": "application/json"})
        c, _, b = req(path, h, "POST", json.dumps(body).encode())
        try:
            return c, json.loads(b)
        except ValueError:
            return c, {}

    for _ in range(100):
        try:
            req("/api/control/whoami")
            break
        except OSError:
            time.sleep(0.2)
    try:
        pid = pic["id"]
        d = os.path.join(store, pid)
        check("a visitor gets 403 for /s/<id>/thumb", req(f"/s/{pid}/thumb")[0] == 403)
        check("another Tailscale user gets 403 too", req(f"/s/{pid}/thumb", {"Tailscale-User-Login": "x@y"})[0] == 403)
        thumbs = lambda: sorted(n for n in os.listdir(d) if n.startswith(".thumb-"))
        check("no thumbnail before anyone asks", thumbs() == [])
        c, h, b = req(f"/s/{pid}/thumb?v=1", OWNER)
        if tools:
            check("the owner gets a small picture (webp or jpeg, nosniff, no-referrer)", c == 200 and h.get("Content-Type") in ("image/webp", "image/jpeg")
                  and len(b) < 40000 and h.get("X-Content-Type-Options") == "nosniff" and h.get("Referrer-Policy") == "no-referrer", repr((c, h.get("Content-Type"), len(b))))
            if Image:
                import io
                with Image.open(io.BytesIO(b)) as im:
                    check("at most 480 px on its long side, aspect kept", max(im.size) == 480 and abs(im.size[0] / im.size[1] - 16 / 9) < 0.02, str(im.size))
            check("cached in the item's folder, mode 600", len(thumbs()) == 1 and oct(os.stat(os.path.join(d, thumbs()[0])).st_mode & 0o777) == "0o600", str(thumbs()))
            first = thumbs()[0]
            mt = os.stat(os.path.join(d, first)).st_mtime_ns
            c2, _, b2 = req(f"/s/{pid}/thumb?v=1", OWNER)
            check("the second ask serves the cached copy", c2 == 200 and b2 == b and os.stat(os.path.join(d, first)).st_mtime_ns == mt)
            check("asking for a thumbnail does not count as seen", not bs.get(pid).get("seen"))
            # a new version of the picture: a new thumbnail, the old one goes
            sp = bs.get(pid)
            bs._save_meta(d, dict(sp, slug="pic-slug"))
            bs.put(mk("big.png", size=(900, 1600), colour=(10, 120, 200)), slug="pic-slug")
            c3, _, b3 = req(f"/s/{pid}/thumb?v=2", OWNER)
            check("a new version gets a new thumbnail, the old one removed", c3 == 200 and b3 != b and len(thumbs()) == 1 and thumbs()[0] != first, str(thumbs()))
        else:
            print("  SKIP thumbnails: neither Pillow nor ffmpeg on this machine")
        if vid:
            c, h, b = req(f"/s/{vid['id']}/thumb", OWNER)
            check("a video's thumbnail is its first frame (ffmpeg, jpeg)", c == 200 and h.get("Content-Type") == "image/jpeg" and b[:2] == b"\xff\xd8", repr((c, h.get("Content-Type"))))
        check("a text file has no thumbnail (404: the drawer shows an icon)", req(f"/s/{txt['id']}/thumb", OWNER)[0] == 404)
        bd = os.path.join(store, broken["id"])
        check("a damaged picture is 404, not an error", req(f"/s/{broken['id']}/thumb", OWNER)[0] == 404)
        check("…and is remembered, not decoded again", any(n.endswith(".none") for n in os.listdir(bd)) and req(f"/s/{broken['id']}/thumb", OWNER)[0] == 404)
        check("thumb of an unknown item: 404", req("/s/AAAAAAAAAAAA/thumb", OWNER)[0] == 404)
        check("a page item says which have thumbnails", post("/api/control/shares", {})[1]["items"] and
              {i["id"]: i["thumb"] for i in post("/api/control/shares", {})[1]["items"]}.get(txt["id"]) is False
              and {i["id"]: i["thumb"] for i in post("/api/control/shares", {})[1]["items"]}.get(pid) is True)
        # versions over HTTP
        eid = v1["id"]
        c, h, b = req(f"/s/{eid}?v=1", OWNER)
        check("/s/<id>?v=1 serves the first version (sandboxed HTML)", c == 200 and b.endswith(b"v1") and "sandbox" in h.get("Content-Security-Policy", ""), repr((c, b[-10:])))
        check("opening an earlier version is not the seen receipt", not bs.get(eid).get("seen"))
        check("/s/<id> still serves the newest", req(f"/s/{eid}", OWNER)[2].endswith(b"v3"))
        check("…and /s/<id>/dl?v=2 downloads version 2", (lambda r: r[0] == 200 and r[2].endswith(b"v2") and "attachment" in r[1].get("Content-Disposition", ""))(req(f"/s/{eid}/dl?v=2", OWNER)))
        check("a visitor gets 403 for ?v=1", req(f"/s/{eid}?v=1")[0] == 403)
        check("a version never made, or a bad one: 404", req(f"/s/{eid}?v=9", OWNER)[0] == 404 and req(f"/s/{eid}?v=x", OWNER)[0] == 404
              and req(f"/s/{eid}?v=-1", OWNER)[0] == 404)
        # pin route
        c, j = post("/api/control/shares/pin", {"id": eid, "on": True})
        check("the owner pins from the page", c == 200 and j["item"]["pinned"] and bs.get(eid).get("pinned"), json.dumps(j)[:200])
        c, j = post("/api/control/shares/pin", {"id": eid, "on": False})
        check("…and unpins", c == 200 and not j["item"]["pinned"] and not bs.get(eid).get("pinned"))
        check("a visitor cannot pin (403)", post("/api/control/shares/pin", {"id": eid, "on": True}, {})[0] == 403 and not bs.get(eid).get("pinned"))
        check("pin of a bad id: 404", post("/api/control/shares/pin", {"id": "../x", "on": True})[0] == 404)
    finally:
        srv.kill()
        srv.wait()
finally:
    shutil.rmtree(work, ignore_errors=True)

print("FAIL: %d viewer check(s)" % fails if fails else "OK: all viewer checks passed")
sys.exit(1 if fails else 0)
