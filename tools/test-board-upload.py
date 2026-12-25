#!/usr/bin/env python3
"""Resumable uploads (0.53.0, board_upload.py): the chunked protocol, the streamed Share sheet and this computer inbox.
Throwaway boards only (fake HOME, BOARD_NO_PUSH, BOARD_OWNER_LOGIN, BOARD_FILES_INBOX/BOARD_SHARES_DIR/
BOARD_BRIDGE_INBOX in the test folder): nothing under the real /data or the real home is touched.

Proves: create -> PATCH chunks -> done makes a From you item and a plain file in the inbox (a hard link, so a 4 GB file
is not stored twice); an upload cut off mid-chunk keeps what arrived and carries on from the server's offset; a wrong
offset is 409 with the right one; a second chunk while one is still arriving is 409 busy; a checksum mismatch (at
create or on the last chunk) is 422 and drops the partial; the size caps (file, chunk, past the end); the free-space
guard (507, and a file that would cross the margin while a small one fits); a visitor and a cross-site caller are
refused at every step; names are sanitised (../, NUL, very long, Unicode, leading dot) and never chosen by the client;
stale partials go after 24 h; cancel removes the partial; a 200 MB upload and a 150 MB Share-sheet POST stream to disk
with the board's peak memory staying low; the streaming multipart parser handles bodies split anywhere; setup() makes
the inbox and ~/Inbox once (idempotent, logged) and falls back beside the store when /data/files cannot be made."""
import hashlib, http.client, io, json, os, shutil, socket, subprocess, sys, tempfile, time, urllib.parse

HERE = os.path.dirname(os.path.realpath(__file__))
BIN = os.path.join(HERE, "..", "server", "bin")
sys.path.insert(0, BIN)
fails = 0
MB = 1048576


def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""), flush=True)
    fails += 0 if cond else 1


work = tempfile.mkdtemp(prefix="board-upload-")
home = os.path.join(work, "home")
store = os.path.join(work, "store")
inbox = os.path.join(work, "files", "inbox")
bridge = os.path.join(work, "bridge-inbox")
for d in (os.path.join(home, ".claude", "sessions"), bridge):
    os.makedirs(d)
os.environ.update(HOME=home, BOARD_SHARES_DIR=store, BOARD_BRIDGE_INBOX=bridge, BOARD_FILES_INBOX=inbox, BOARD_NO_PUSH="1")
os.environ.pop("BOARD_FILES_MIN_FREE", None)
import board_store as bs  # noqa: E402
import board_upload as bu  # noqa: E402

boards = []


def start(**extra):
    env = dict(os.environ, BOARD_OWNER_LOGIN="owner@test", BOARD_USAGE_SAMPLER="0", BOARD_FILES_MAX=str(300 * MB),
               CLAUDE_ACTIVITY_DIR=os.path.join(home, "act"), BOARD_CONTROL_AUDIT=os.path.join(home, "audit.log"), **extra)
    sk = socket.socket()
    sk.bind(("127.0.0.1", 0))
    port = sk.getsockname()[1]
    sk.close()
    p = subprocess.Popen([os.path.join(BIN, "board"), "--serve", f"127.0.0.1:{port}"], env=env, cwd=work,
                         stdout=open(os.path.join(work, f"board-{port}.log"), "w"), stderr=subprocess.STDOUT)
    boards.append(p)
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), 0.5).close()
            break
        except OSError:
            time.sleep(0.1)
    return p, port


OWNER = {"Tailscale-User-Login": "owner@test", "X-Board": "1"}


def call(port, method, path, body=None, headers=None, owner=True):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    h = dict(OWNER if owner else {}, **(headers or {}))
    if isinstance(body, dict):
        body, h["Content-Type"] = json.dumps(body).encode(), "application/json"
    try:
        c.request(method, path, body=body, headers=h)
        r = c.getresponse()
        data = r.read()
        try:
            j = json.loads(data) if data else {}
        except ValueError:
            j = {}
        return r.status, j, dict(r.getheaders())
    finally:
        c.close()


def create(port, name, size, **kw):
    return call(port, "POST", "/api/files/uploads", dict(name=name, size=size, **kw))


def patch(port, uid, off, data, sha=None, headers=None):
    h = {"Upload-Offset": str(off), "Content-Type": "application/offset+octet-stream", **(headers or {})}
    if sha:
        h["Upload-Sha256"] = sha
    return call(port, "PATCH", f"/api/files/uploads/{uid}", data, h)


def send_all(port, uid, data, start=0, chunk=8 * MB, sha=True):
    off, r = start, None
    while off < len(data):
        piece = data[off:off + chunk]
        last = off + len(piece) == len(data)
        r = patch(port, uid, off, piece, hashlib.sha256(data).hexdigest() if (sha and last) else None)
        if r[0] != 200:
            return r
        off = r[1]["offset"]
    return r


def rss(pid):
    out = {}
    for line in open(f"/proc/{pid}/status"):
        k, _, v = line.partition(":")
        if k in ("VmRSS", "VmHWM"):
            out[k] = int(v.split()[0]) * 1024
    return out


def status(port, uid):
    return call(port, "GET", f"/api/files/uploads/{uid}")


try:
    # ---------------- the multipart parser, unit ----------------
    class Trickle(io.RawIOBase):
        """A body that arrives a few bytes at a time (boundaries split across reads)."""
        def __init__(self, data, step):
            self.b, self.step = io.BytesIO(data), step

        def read(self, n=-1):
            return self.b.read(min(n, self.step) if n and n > 0 else self.step)

    bnd = "XyZ--b0und"
    body = (f"--{bnd}\r\nContent-Disposition: form-data; name=\"title\"\r\n\r\nMy title\r\n"
            f"--{bnd}\r\nContent-Disposition: form-data; name=\"files\"; filename=\"a \\\"q\\\".bin\"\r\nContent-Type: x/y\r\n\r\n").encode() \
        + (b"\r\n--" + bnd[:-2].encode() + b"\r\n") * 3 + b"payload\r\n" + f"\r\n--{bnd}\r\nContent-Disposition: form-data; name=\"files\"; filename*=UTF-8''%C3%A9t%C3%A9.txt\r\n\r\nsecond\r\n--{bnd}--\r\n".encode()
    payload = (b"\r\n--" + bnd[:-2].encode() + b"\r\n") * 3 + b"payload\r\n"
    ok = True
    for step in (1, 3, 7, 64, 1 << 20):
        f, files = bu.share_stream(Trickle(body, step), len(body), f"multipart/form-data; boundary={bnd}")
        got = [(n, open(p, "rb").read(), sz, d) for n, p, sz, d in files]
        for x in files:
            os.unlink(x[1])
        ok = ok and f == {"title": "My title"} and [g[0] for g in got] == ['a "q".bin', "été.txt"] and got[0][1] == payload \
            and got[0][3] == hashlib.sha256(payload).hexdigest() and got[1][1] == b"second" and got[1][2] == 6
    check("multipart parser: fields and files, near-boundary bytes and filename* kept, at any read size", ok)
    for bad in (body[:-30], b"garbage without a boundary " * 10):
        try:
            bu.share_stream(io.BytesIO(bad), len(bad), f"multipart/form-data; boundary={bnd}")
            ok = False
        except bu.FormError:
            ok = True
        check(f"multipart parser: a {'cut-short' if bad is not body else 'bad'} body is refused, its temp files removed", ok and not [n for n in os.listdir(bu.spool()) if n.startswith(".share-")])

    # ---------------- setup(): the inbox and ~/Inbox ----------------
    h2 = os.path.join(work, "home2")
    os.makedirs(h2)
    saved = dict(os.environ)
    real = bu._real_home
    logs = []
    try:
        os.environ.update(HOME=h2, BOARD_FILES_DATA=os.path.join(work, "data", "files"))
        os.environ.pop("BOARD_FILES_INBOX", None)
        bu._real_home = lambda: True
        t1 = bu.setup(logs.append)
        n1 = len(logs)
        t2 = bu.setup(logs.append)
        check("setup: makes /data/files/inbox (here a test folder) and links ~/Inbox to it, saying so",
              t1 == os.path.join(work, "data", "files", "inbox") and os.path.isdir(t1) and os.readlink(os.path.join(h2, "Inbox")) == t1
              and any("made the inbox" in m for m in logs) and any("linked ~/Inbox" in m for m in logs), "; ".join(logs))
        check("setup: run again it changes nothing and says nothing (idempotent)", t2 == t1 and len(logs) == n1, "; ".join(logs[n1:]))
        check("…and the spool sits beside the inbox, not in /tmp", os.path.isdir(os.path.join(work, "data", "files", ".partial")))
        # /data/files cannot be made (a read-only parent): beside the store instead, then re-linked once it can
        h3 = os.path.join(work, "home3")
        ro = os.path.join(work, "ro")
        os.makedirs(h3)
        os.makedirs(ro)
        os.chmod(ro, 0o500)
        os.environ.update(HOME=h3, BOARD_FILES_DATA=os.path.join(ro, "files"))
        logs.clear()
        t3 = bu.setup(logs.append)
        fb = bu._fallback_inbox()
        check("setup: when /data/files cannot be made, uses a folder beside the store and says how to fix it",
              t3 == fb and os.path.isdir(fb) and os.readlink(os.path.join(h3, "Inbox")) == fb and any("sudo install -d" in m for m in logs), "; ".join(logs))
        os.chmod(ro, 0o700)
        logs.clear()
        t4 = bu.setup(logs.append)
        check("…and re-links ~/Inbox to /data/files/inbox once that can be made", t4 == os.path.join(ro, "files", "inbox") and os.readlink(os.path.join(h3, "Inbox")) == t4
              and any("re-linked" in m for m in logs), "; ".join(logs))
        os.makedirs(os.path.join(h2, "x"))
        os.unlink(os.path.join(h2, "Inbox"))
        os.makedirs(os.path.join(h2, "Inbox"))
        os.environ.update(HOME=h2, BOARD_FILES_DATA=os.path.join(work, "data", "files"))
        logs.clear()
        bu.setup(logs.append)
        check("…an ~/Inbox that is Nell's own folder is left alone", os.path.isdir(os.path.join(h2, "Inbox")) and not os.path.islink(os.path.join(h2, "Inbox"))
              and any("left alone" in m for m in logs))
        bu._real_home = real
        os.environ.update(HOME=os.path.join(work, "home4"), BOARD_NO_PUSH="1")
        os.makedirs(os.environ["HOME"])
        bs.INBOX = None
        check("a throwaway board (no BOARD_FILES_INBOX) makes no inbox and no ~/Inbox", bu.setup(logs.append) is None
              and not os.path.lexists(os.path.join(os.environ["HOME"], "Inbox")) and bs.files_inbox() is None)
    finally:
        bu._real_home = real
        os.environ.clear()
        os.environ.update(saved)
        bs.INBOX = None

    # ---------------- the protocol, on a board ----------------
    srv, port = start()
    data = os.urandom(20 * MB + 12345)
    c, j, hd = create(port, "holiday video.mp4", len(data), caption="for the edit", project="demo-sess")
    uid = j.get("id", "")
    check("create: 201 with an id, offset 0 and the chunk size", c == 201 and bu.ID_RE.match(uid) and j["offset"] == 0 and j["chunk"] == 8 * MB
          and hd.get("Location") == f"/api/files/uploads/{uid}", f"{c} {j}")
    r = patch(port, uid, 0, data[:8 * MB])
    check("PATCH: the first 8 MB, offset 8 MB", r[0] == 200 and r[1].get("offset") == 8 * MB and r[2].get("Upload-Offset") == str(8 * MB), str(r[:2]))
    c, j, hd = call(port, "HEAD", f"/api/files/uploads/{uid}")
    check("HEAD says the offset (Upload-Offset, Upload-Length)", c == 200 and hd.get("Upload-Offset") == str(8 * MB) and hd.get("Upload-Length") == str(len(data)))
    r = patch(port, uid, 0, data[:8 * MB])
    check("a wrong offset is 409 with the right one, and changes nothing", r[0] == 409 and r[1].get("offset") == 8 * MB and status(port, uid)[1].get("offset") == 8 * MB, str(r[:2]))
    r = patch(port, uid, 8 * MB, os.urandom(17 * MB))
    check("a chunk over 16 MB is 413", r[0] == 413)
    r = patch(port, uid, 8 * MB, os.urandom(13 * MB))
    check("a chunk running past the end of the file is 413", r[0] == 413 and status(port, uid)[1].get("offset") == 8 * MB, str(r[:2]))
    # a dropped link: the client sends 3 MB of an 8 MB chunk and vanishes
    s = socket.create_connection(("127.0.0.1", port))
    s.sendall((f"PATCH /api/files/uploads/{uid} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nTailscale-User-Login: owner@test\r\nX-Board: 1\r\n"
               f"Upload-Offset: {8 * MB}\r\nContent-Length: {8 * MB}\r\n\r\n").encode() + data[8 * MB:11 * MB])
    time.sleep(0.4)
    r = patch(port, uid, 8 * MB, data[8 * MB:16 * MB])
    check("while a chunk is still arriving, another PATCH is 409 busy", r[0] == 409 and r[1].get("busy") is True, str(r[:2]))
    s.close()
    off = None
    for _ in range(50):
        st_ = status(port, uid)[1]
        off = st_.get("offset")
        if off == 11 * MB and st_.get("busy") is False:
            break
        time.sleep(0.1)
    check("an upload cut off mid-chunk keeps what arrived: the server offset is 11 MB, and it is free again", off == 11 * MB and st_.get("busy") is False, str(st_))
    r = send_all(port, uid, data, off)
    it = (r[1] or {}).get("item") or {}
    m = bs.get(it.get("id", "")) or {}
    check("…and carries on from there to the end: done, with the item", r[0] == 200 and r[1].get("done") and it.get("dir") == "in" and it.get("size") == len(data), str(r[:2])[:300])
    check("…the kept file is byte for byte what was sent (sha256 checked)", m.get("sha256") == hashlib.sha256(data).hexdigest()
          and hashlib.sha256(open(bs.file_of(m), "rb").read()).hexdigest() == m["sha256"])
    ib = m.get("inbox") or ""
    today = time.strftime("%Y-%m-%d")
    check("…and it is a plain file in the inbox, inbox/<date>/<name>", ib == os.path.join(os.path.realpath(inbox), today, "holiday video.mp4") and os.path.isfile(ib), ib)
    check("…its own copy, never a hard link to the store's bytes (0.70.0)", not os.path.samefile(ib, bs.file_of(m))
          and os.stat(ib).st_nlink == 1 and os.stat(bs.file_of(m)).st_nlink == 1 and open(ib, "rb").read() == open(bs.file_of(m), "rb").read())
    check("…with its caption and project; the partial is gone", m.get("caption") == "for the edit" and m.get("project") == "demo-sess"
          and status(port, uid)[0] == 404 and not os.listdir(bu.spool()), str(os.listdir(bu.spool())))
    check("…no copy in the bridge inbox over 100 MB? (here 20 MB: still copied, as before)", bool(m.get("bridge")) and os.path.isfile(m["bridge"]))
    check("received_path() hands sessions the ~/Inbox file", bs.received_path(m) == ib)
    out = subprocess.run([os.path.join(BIN, "claude-control"), "inbox", "3"], capture_output=True, text=True,
                         env=dict(os.environ, BOARD_INBOX_DIRS=bridge)).stdout
    check("claude-control inbox lists it at its ~/Inbox path, framed as untrusted", ib in out and "UNTRUSTED" in out and out.count(ib) == 1, out[:400])
    r = create(port, "holiday video.mp4", 5)
    send_all(port, r[1]["id"], b"12345")
    m2 = bs.received(1)[0]
    check("the same name again lands as 'name (2).ext', never over the first", m2.get("inbox", "").endswith("holiday video (2).mp4") and open(ib, "rb").read() == data)

    # checksum mismatch: at create, and on the last chunk
    c, j, _ = create(port, "x.bin", 10, sha256="0" * 64)
    r = patch(port, j["id"], 0, b"0123456789")
    check("a sha256 given at create that does not match: 422, and the partial is dropped", r[0] == 422 and "checksum" in r[1].get("error", "")
          and status(port, j["id"])[0] == 404, str(r[:2]))
    c, j, _ = create(port, "y.bin", 10)
    r = patch(port, j["id"], 0, b"0123456789", sha="f" * 64)
    check("…a wrong Upload-Sha256 on the last chunk: 422 too", r[0] == 422 and status(port, j["id"])[0] == 404)
    n_in = len(bs.received(999))
    c, j, _ = create(port, "z.bin", 10, sha256="nothex")
    check("a malformed sha256 is 400", c == 400)
    check("…and none of those made an item", len(bs.received(999)) == n_in)

    # size caps
    c, j, _ = create(port, "big.iso", 300 * MB + 1)
    check("over the file cap (BOARD_FILES_MAX) is 413 and says the cap", c == 413 and "300 MB" in j.get("error", "") and j.get("max") == 300 * MB, str(j))
    check("an empty or negative size is 413", create(port, "e", 0)[0] == 413 and create(port, "e", -5)[0] == 413)
    check("a bad project is 400", create(port, "p.txt", 3, project="../etc")[0] == 400)

    # owner only, same origin, at every step
    c, j, _ = create(port, "keep.txt", 4)
    kid = j["id"]
    vis = {"Tailscale-User-Login": "someone@else", "X-Board": "1"}
    res = [call(port, m_, p_, b_, h_, owner=False)[0] for m_, p_, b_, h_ in (
        ("POST", "/api/files/uploads", {"name": "a", "size": 1}, vis), ("GET", "/api/files/uploads", None, vis),
        ("GET", f"/api/files/uploads/{kid}", None, vis), ("HEAD", f"/api/files/uploads/{kid}", None, vis),
        ("PATCH", f"/api/files/uploads/{kid}", b"abcd", dict(vis, **{"Upload-Offset": "0"})), ("DELETE", f"/api/files/uploads/{kid}", None, vis),
        ("POST", "/api/files/uploads", {"name": "a", "size": 1}, {"X-Board": "1"}))]
    check("a visitor (another login, or none) gets 403 at every step", res == [403] * 7, str(res))
    noxb = {"Tailscale-User-Login": "owner@test"}
    res = [call(port, "POST", "/api/files/uploads", {"name": "a", "size": 1}, noxb, owner=False)[0],
           call(port, "PATCH", f"/api/files/uploads/{kid}", b"abcd", dict(noxb, **{"Upload-Offset": "0"}), owner=False)[0],
           call(port, "DELETE", f"/api/files/uploads/{kid}", None, noxb, owner=False)[0],
           call(port, "POST", "/api/files/uploads", {"name": "a", "size": 1}, {"Origin": "https://evil.example"})[0],
           call(port, "PATCH", f"/api/files/uploads/{kid}", b"abcd", {"Upload-Offset": "0", "Origin": "https://evil.example"})[0]]
    check("cross-site (no X-Board, or another Origin) is refused at every step", res == [403] * 5, str(res))
    check("…and the upload they aimed at is untouched", status(port, kid)[1].get("offset") == 0)
    check("an id that is not one of ours is 404 (no path in the id)", call(port, "GET", "/api/files/uploads/..%2f..%2fetc%2fpasswd")[0] == 404
          and call(port, "PATCH", "/api/files/uploads/" + "a" * 23 + "/", b"x", {"Upload-Offset": "0"})[0] == 404)
    c, j, _ = call(port, "DELETE", f"/api/files/uploads/{kid}")
    check("cancel (DELETE) removes the partial", c == 200 and status(port, kid)[0] == 404 and not [n for n in os.listdir(bu.spool()) if n.startswith(kid)])

    # names: the server picks every name on disk
    names = {"../../etc/passwd": "passwd", "a\x00b.txt": "ab.txt", "..": "file", ".bashrc": "bashrc", "C:\\Users\\x\\evil.exe": "evil.exe",
             "Fotó 📷 été.JPG": "Fotó 📷 été.JPG", "\u202egnp.exe": "gnp.exe", "x" * 400 + ".pdf": "x" * 146 + ".pdf", "a/b\\c<d>:e?.txt": "c_d__e_.txt"}
    ok, why = True, []
    for raw, want in names.items():
        c, j, _ = create(port, raw, 3)
        r = patch(port, j["id"], 0, b"abc")
        mm = bs.get(((r[1] or {}).get("item") or {}).get("id", "")) or {}
        p = mm.get("inbox", "")
        good = r[0] == 200 and os.path.basename(p) == want and os.path.dirname(p) == os.path.join(os.path.realpath(inbox), today) \
            and "/" not in mm.get("name", "/") and not mm["name"].startswith(".") and len(mm["name"]) <= 100 and "\x00" not in mm.get("title", "")
        if not good:
            ok = False
            why.append(f"{raw[:20]!r}->{p[-40:]!r} {mm.get('name')!r}")
    check("names: ../, NUL, '..', a leading dot, Windows paths, bidi tricks, very long, <>:? are made safe; Unicode kept", ok, "; ".join(why))
    mm = bs.received(999)
    check("…a very long name keeps its extension in the store too (it still opens as a PDF)", any(x["name"].endswith(".pdf") and len(x["name"]) == 100 for x in mm))
    check("…nothing landed outside inbox/<date>/", all(os.path.dirname(p) == os.path.join(os.path.realpath(inbox), today)
                                                      for p in (os.path.join(dp, f) for dp, _, fs in os.walk(os.path.realpath(inbox)) for f in fs)))

    # stale partials
    c, j, _ = create(port, "old.bin", 100)
    patch(port, j["id"], 0, b"x" * 40)
    old = j["id"]
    c, j, _ = create(port, "new.bin", 100)
    fresh = j["id"]
    t = time.time() - 25 * 3600
    for p in bu._paths(old):
        os.utime(p, (t, t))
    lst = call(port, "GET", "/api/files/uploads")[1].get("uploads", [])
    check("a partial untouched for 24 h is removed; a fresh one is kept", [u["id"] for u in lst] == [fresh] and not os.path.exists(bu._paths(old)[1]), str(lst))
    call(port, "DELETE", f"/api/files/uploads/{fresh}")

    # 200 MB: streamed, never held
    big = 200 * MB
    before = rss(srv.pid)
    c, j, _ = create(port, "big-stream.bin", big)
    bid, off, h = j["id"], 0, hashlib.sha256()
    seed = os.urandom(MB)
    while off < big:
        piece = bytes(b ^ (off // MB & 255) for b in seed[:64]) + seed[64:]  # each MB a little different
        piece = (piece * 8)[:min(8 * MB, big - off)]
        h.update(piece)
        last = off + len(piece) == big
        r = patch(port, bid, off, piece, h.hexdigest() if last else None)
        if r[0] != 200:
            break
        off = r[1]["offset"]
    after = rss(srv.pid)
    mb = bs.get(((r[1] or {}).get("item") or {}).get("id", "")) or {}
    check("a 200 MB upload in 25 chunks arrives whole (sha256 checked)", r[0] == 200 and mb.get("size") == big and mb.get("sha256") == h.hexdigest(), str(r[:2])[:200])
    grow = after["VmHWM"] - max(before["VmHWM"], before["VmRSS"])
    check("…streamed: the board's peak memory grew by under 48 MB", grow < 48 * MB, f"peak {after['VmHWM'] // MB} MB, was {before['VmHWM'] // MB} MB")
    check("…over 100 MB it is not copied to the bridge inbox (that folder is on /)", mb.get("bridge") == "" and os.path.isfile(mb.get("inbox", "")))

    # the Share sheet, 150 MB, streamed
    bnd = "----shareBoundary7"
    pre = f"--{bnd}\r\nContent-Disposition: form-data; name=\"title\"\r\n\r\nA big one\r\n--{bnd}\r\nContent-Disposition: form-data; name=\"files\"; filename=\"phone video.mp4\"\r\nContent-Type: video/mp4\r\n\r\n".encode()
    post = f"\r\n--{bnd}--\r\n".encode()
    total = 150 * MB
    before = rss(srv.pid)
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=120)
    conn.putrequest("POST", "/share-target")
    for k, v in {"Tailscale-User-Login": "owner@test", "Sec-Fetch-Site": "none", "User-Agent": "Mozilla/5.0 (Linux; Android 14) Mobile",
                 "Content-Type": f"multipart/form-data; boundary={bnd}", "Content-Length": str(len(pre) + total + len(post))}.items():
        conn.putheader(k, v)
    conn.endheaders()
    conn.send(pre)
    hs, sent = hashlib.sha256(), 0
    while sent < total:
        piece = seed[:min(MB, total - sent)]
        conn.send(piece)
        hs.update(piece)
        sent += len(piece)
    conn.send(post)
    resp = conn.getresponse()
    loc = resp.getheader("Location") or ""
    resp.read()
    conn.close()
    after = rss(srv.pid)
    rid = urllib.parse.parse_qs(loc.partition("?")[2]).get("received", [""])[0]
    sm = bs.get(rid) or {}
    check("a 150 MB Share-sheet POST becomes one item (redirect to From you)", resp.status == 303 and sm.get("size") == total and sm.get("sha256") == hs.hexdigest()
          and sm.get("via") == "share" and sm.get("caption") == "A big one" and os.path.basename(sm.get("inbox", "")) == "phone video.mp4", f"{resp.status} {loc}")
    grow = after["VmHWM"] - max(before["VmHWM"], before["VmRSS"])
    check("…streamed to disk: the board's peak memory grew by under 48 MB", grow < 48 * MB, f"peak {after['VmHWM'] // MB} MB, was {before['VmHWM'] // MB} MB")
    check("…and no share temp file is left in the spool", not [n for n in os.listdir(bu.spool()) if n.startswith(".share-")])

    # the free-space guard
    srv.terminate()
    free = shutil.disk_usage(bu.spool()).free
    _, port2 = start(BOARD_FILES_MIN_FREE=str(free * 4))
    c, j, _ = create(port2, "any.bin", 1)
    check("not enough room: create is 507 with a plain message", c == 507 and "Not enough room on this computer" in j.get("error", "") and "spare" in j["error"], str(j))
    bnd = "b1"
    sb = f"--{bnd}\r\nContent-Disposition: form-data; name=\"files\"; filename=\"a.txt\"\r\n\r\nhi\r\n--{bnd}--\r\n".encode()
    c2 = call(port2, "POST", "/share-target", sb, {"Content-Type": f"multipart/form-data; boundary={bnd}", "Sec-Fetch-Site": "none"})[0]
    c3 = call(port2, "POST", "/api/control/receive", b"hello", {"X-Filename": "a.txt"})[0]
    check("…the Share sheet and the one-request route are refused the same way (507)", c2 == 507 and c3 == 507, f"{c2} {c3}")
    boards[-1].terminate()
    free = shutil.disk_usage(bu.spool()).free
    _, port3 = start(BOARD_FILES_MIN_FREE=str(free - 250 * MB))
    c_big = create(port3, "would-cross.bin", 290 * MB)[0]
    c_small = create(port3, "fits.bin", 1 * MB)
    check("a file that would take the disk below the margin is refused; a small one still fits", c_big == 507 and c_small[0] == 201, f"{c_big} {c_small[0]}")
    c_two = create(port3, "fits-too.bin", 120 * MB)[0]
    c_three = create(port3, "now-too-much.bin", 200 * MB)[0]
    check("…and what unfinished uploads still need counts against the room", c_two == 201 and c_three == 507, f"{c_two} {c_three}")
finally:
    for p in boards:
        try:
            p.kill()
            p.wait(5)
        except Exception:
            pass
    shutil.rmtree(work, ignore_errors=True)

# files_data(): env, then board.json files_dir, then the default under ~/.local/share/claude-board
import board_util  # noqa: E402
_cd = tempfile.mkdtemp(); _old = {k: os.environ.pop(k, None) for k in ("BOARD_FILES_DATA", "BOARD_CONFIG_DIR")}
os.environ["BOARD_CONFIG_DIR"] = _cd; board_util._CFG["at"] = 0
check("files_data defaults under ~/.local/share/claude-board", bu.files_data() == os.path.expanduser("~/.local/share/claude-board/files"))
open(os.path.join(_cd, "board.json"), "w").write(json.dumps({"files_dir": "/srv/x/files"})); board_util._CFG["at"] = 0
check("files_data reads files_dir from board.json", bu.files_data() == "/srv/x/files")
os.environ["BOARD_FILES_DATA"] = "/srv/y"
check("BOARD_FILES_DATA wins", bu.files_data() == "/srv/y")
for k, v in _old.items():
    os.environ.pop(k, None)
    if v is not None: os.environ[k] = v
board_util._CFG["at"] = 0; shutil.rmtree(_cd, ignore_errors=True)

print("FAIL: " + str(fails) + " upload check(s)" if fails else "OK: all upload checks passed")
sys.exit(1 if fails else 0)
