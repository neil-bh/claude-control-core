"""board_import: bring the legacy-bridge gallery into the share store (0.40.0, phase 6 of
docs/plans/2026-11-17-shared-replaces-bridge.md). Used by `claude-control import-bridge`.

What it reads, the way the gallery app does (legacy-bridge web/app/store.py, read only):
- outbox/ (what sessions published: `bridge show`, `tell-owner`): every non-hidden regular file that is not internal
  scratch (.part .caption .tmp) and not a caption sidecar. A sidecar is `<asset>.json` beside its asset (pair
  detection), or an orphan with a double extension whose keys are all sidecar keys. Caption = the sidecar's
  "caption" (else "title"). Time = the file's mtime (the gallery sorts and shows it); created = the UTC stamp in its
  name (`20261117T093000Z_<stem>.<ext>`) when there is one. Title = the name without that stamp (an HTML page's
  <title> when it has one). The bridge recorded no project, so imported items have none (they show as "from the
  bridge" and only on the all-projects board).
- inbox/ (what the owner sent: Telegram, gallery uploads): the same rules, imported as received items (dir "in"); the
  inbox file stays where it is and is the path sessions are given. Files the board itself put there (their sidecar
  names a board_id) are already in the store and are skipped.

Every imported item is marked seen and already notified, with no way to notify ("notify": []), so the board's
notifier never pings for it. Thumbnails are not made here: /s/<id>/thumb makes one the first time it is asked for.

Since 0.70.0 the store OWNS its bytes: files are copied in (a reflink where the filesystem has them, else a plain
copy, sha256 checked against what was planned), mode "auto" and "copy". A hard link let an outside writer (a script that
cp's over a published page, an editor in ~/Inbox) change the stored item behind its sha256, so it is now only an
explicit opt-in: mode "link" (--link) hard-links, and stops before writing when the filesystems differ. Copies are
checked against free space first (RESERVE kept free). `claude-control repair-links` turns links made earlier into copies.

Idempotent: each item records imported = {src, sha256, box, size, mtime_ns, ino}; a file already imported (same path,
size and mtime, the same inode and size, or same path and bytes) is skipped, and so is any file whose bytes the store
already holds in the same direction (a `tell-owner` since 0.36.0 put a copy in the store as well as the outbox).
0.70.0: durable. Every import is also a row in the store's import ledger (board_store.LEDGER), which delete, prune and
keep_days never touch, so an item the owner deleted is not brought back by the next run; only `--reimport` (plan(reimport=True))
ignores the ledger. Items already in the store still block a duplicate either way.
"""
import datetime
import hashlib
import json
import os
import re
import shutil
import time

import board_store as bs
import board_util

SKIP_SUFFIXES = (".caption", ".part", ".tmp")
SIDECAR_KEYS = frozenset({"caption", "title", "filename", "saved_as", "from", "received_at", "size_bytes", "chat_id",
                          "telegram_file_id", "device", "project", "board_id"})
STAMP_RE = re.compile(r"^(\d{8}T\d{6}Z)_(.+)$")
# 0.66.0: pages the bridge re-publishes in place under a fixed name (a project's publish script):
# the item gets a slug, so a re-publish is a new version of the same item and /s/<slug> always opens the newest
STABLE_SLUGS = {"level-editor.html": "level-editor", "chart-editor.html": "chart-editor"}
NEVER_IMPORT = re.compile(r"HASS_TOKEN", re.I)   # the rotation register's trace of a leaked token: never goes into Files
RESERVE = 2 * 1024 ** 3
MAX_IMPORT = 2 * 1024 ** 3   # a single file bigger than this is skipped (the bridge's biggest is ~180 MB)


def bridge_dirs():
    """(outbox, inbox) to import from: BOARD_BRIDGE_OUTBOX / BOARD_BRIDGE_INBOX only. The legacy-bridge project and its
    folders were deleted on 3 Dec 2026, so there is no default any more; unset means nothing to import."""
    return (os.environ.get("BOARD_BRIDGE_OUTBOX") or "", os.environ.get("BOARD_BRIDGE_INBOX") or "")


def _bridge_pins(outbox):
    """The link pins of the bridge's favourites list (outbox/.pins.json): [{id, label, url}]. Only http(s) links."""
    try:
        with open(os.path.join(outbox, ".pins.json"), encoding="utf-8") as f:
            rows = json.load(f)
    except (OSError, ValueError, UnicodeDecodeError):
        return []
    out = []
    for r in rows if isinstance(rows, list) else []:
        if isinstance(r, dict) and r.get("kind") == "link" and isinstance(r.get("url"), str) and re.match(r"^https?://\S+$", r["url"]) \
                and re.fullmatch(r"[A-Za-z0-9_-]{1,40}", str(r.get("id") or "")):
            out.append({"id": str(r["id"]), "label": bs.clean_text(r.get("label") or r["url"], 120), "url": r["url"][:2000]})
    return out


def _is_sidecar(d, name, names):
    if not name.lower().endswith(".json"):
        return False
    asset = name[:-5]
    if asset in names:
        return True
    if "." not in asset:
        return False  # a single-extension .json is a file the owner really sent
    p = os.path.join(d, name)
    try:
        if os.path.getsize(p) > 64 * 1024:
            return False
        with open(p, encoding="utf-8") as f:
            meta = json.load(f)
    except (OSError, ValueError, UnicodeDecodeError):
        return False
    return isinstance(meta, dict) and bool(meta) and set(meta) <= SIDECAR_KEYS


def _sidecar(path):
    try:
        if os.path.getsize(path + ".json") > 64 * 1024:
            return {}
        with open(path + ".json", encoding="utf-8") as f:
            m = json.load(f)
        return m if isinstance(m, dict) else {}
    except (OSError, ValueError, UnicodeDecodeError):
        return {}


def _stamp_time(name):
    m = STAMP_RE.match(name)
    if not m:
        return None
    try:
        return datetime.datetime.strptime(m.group(1), "%Y%m%dT%H%M%SZ").replace(tzinfo=datetime.timezone.utc).timestamp()
    except ValueError:
        return None


def _iso_time(text):
    try:
        t = datetime.datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=datetime.timezone.utc)
    return t.timestamp()


def scan(d, box):
    """The bridge's items in folder d (box "outbox" or "inbox"): [{src, name, title, caption, created, updated, size,
    mtime_ns, dev, ino, via, board_id}], oldest first."""
    try:
        names = os.listdir(d)
    except OSError:
        return []
    have = set(names)
    out = []
    for n in names:
        if n.startswith(".") or n.lower().endswith(SKIP_SUFFIXES) or NEVER_IMPORT.search(n) or _is_sidecar(d, n, have):
            continue
        p = os.path.join(d, n)
        try:
            st = os.lstat(p)
        except OSError:
            continue
        if not os.path.isfile(p) or os.path.islink(p):
            continue
        side = _sidecar(p) if n + ".json" in have else {}
        display = STAMP_RE.sub(r"\2", n)
        stamp = _stamp_time(n)
        created = (_iso_time(side.get("received_at")) if box == "inbox" else None) or stamp or st.st_mtime
        cap = side.get("caption") or side.get("title") or ""
        title = ""
        if display.lower().endswith((".html", ".htm")):
            title = bs._html_title(p)
        out.append({"src": os.path.realpath(p), "orig": n, "slug": STABLE_SLUGS.get(display) if box == "outbox" else None,
                    "name": bs.safe_name(display), "title": bs.clean_text(title or display, 120),
                    "caption": bs.clean_text(cap, 500), "created": min(created, st.st_mtime), "updated": st.st_mtime,
                    "size": st.st_size, "mtime_ns": st.st_mtime_ns, "dev": st.st_dev, "ino": st.st_ino, "box": box,
                    "via": "telegram" if str(side.get("from") or "").lower().startswith("telegram") or side.get("chat_id") else "bridge",
                    "board_id": str(side.get("board_id") or "")})
    out.sort(key=lambda x: (x["updated"], x["src"]))
    return out


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(1 << 20)
            if not b:
                return h.hexdigest()
            h.update(b)


def _store_dev():
    """(st_dev, root) of the store, without creating it (a dry run writes nothing): the nearest existing folder."""
    r = bs.root()
    d = r
    while not os.path.isdir(d) and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.stat(d).st_dev, r, d


class _Seen:
    """What has already been imported: the items in the store and (unless reimport) the ledger of everything ever
    imported. A candidate is seen when its path (size and mtime), its inode (and size) or its name+size+mtime matches
    a record, or, once hashed, its path and bytes do."""

    def __init__(self):
        self.by_src, self.by_sig, self.by_ino = {}, {}, {}

    def add(self, r):
        if not isinstance(r, dict) or not r.get("src"):
            return
        self.by_src.setdefault(r["src"], []).append(r)
        self.by_sig[(os.path.basename(r["src"]), r.get("size"), r.get("mtime_ns"))] = r
        if r.get("ino"):
            self.by_ino[(r["ino"], r.get("size"))] = r

    def quick(self, c):
        for r in self.by_src.get(c["src"], []):
            if r.get("size") == c["size"] and r.get("mtime_ns") == c["mtime_ns"]:
                return r
        return self.by_ino.get((c["ino"], c["size"])) or self.by_sig.get((os.path.basename(c["src"]), c["size"], c["mtime_ns"]))

    def same_bytes(self, c, sha):
        return any(r.get("sha256") == sha for r in self.by_src.get(c["src"], []))


def plan(since=None, mode="auto", outbox=None, inbox=None, hasher=_sha, reimport=False):
    """What an import would do: {"items": [(candidate, action, sha256)], "skips": {reason: n}, ...}. action is "copy"
    (a reflink or a copy; the store owns its bytes), "version" or, only for mode "link", "link". `since` is a unix
    time: only files changed since then. `reimport`: ignore the ledger of what was imported and deleted. Nothing is
    written."""
    if mode not in ("auto", "link", "copy"):
        raise bs.BadInput("mode is auto, link or copy")
    ob, ib = bridge_dirs()
    ob, ib = outbox or ob, inbox or ib
    dev, root, near = _store_dev()
    every = bs.all_items()
    seen = _Seen()
    done = {}       # src -> imported record (an alias's too), for the link pins
    shas = {"out": set(), "in": set()}
    byhash = {}     # (direction, sha256) -> the item id that holds those bytes
    for m in every:
        imp = m.get("imported") or {}
        if imp.get("src"):
            done[imp["src"]] = imp
            seen.add(imp)
        for a in m.get("aliases") or []:
            if isinstance(a, dict) and a.get("src"):
                done[a["src"]] = a
                seen.add(a)
        dr = "in" if m.get("dir") == "in" else "out"
        for h in [m, *(m.get("history") or [])]:
            if isinstance(h, dict) and h.get("sha256"):
                shas[dr].add(h["sha256"])
                byhash.setdefault((dr, h["sha256"]), m["id"])
    if not reimport:
        for r in bs.ledger_load():
            seen.add(r)
            done.setdefault(r["src"], r)
    pins = [x for x in _bridge_pins(ob) if ("pin:" + x["id"]) not in done]
    res = {"items": [], "aliases": [], "pins": pins, "skips": {}, "dirs": {"outbox": ob, "inbox": ib}, "store": root, "mode": mode, "same_fs": {}}
    firsts = {}     # (direction, sha256) -> src of the first new item with those bytes in this run
    skip = lambda why: res["skips"].__setitem__(why, res["skips"].get(why, 0) + 1)
    for box, d in (("outbox", ob), ("inbox", ib)):
        cands = scan(d, box)
        res["same_fs"][box] = bool(cands) and all(c["dev"] == dev for c in cands) if cands else None
        direction = "in" if box == "inbox" else "out"
        for c in cands:
            if since is not None and c["updated"] < since:
                skip("older than --since")
                continue
            if c["board_id"]:
                skip("put there by Claude Control (already in the store)")
                continue
            if c["size"] <= 0 or c["size"] > MAX_IMPORT:
                skip("empty or over 2 GB")
                continue
            if seen.quick(c):
                skip("already imported")
                continue
            try:
                sha = hasher(c["src"])
            except OSError:
                skip("unreadable")
                continue
            if seen.same_bytes(c, sha):
                skip("already imported")
                continue
            if sha in shas[direction]:
                # 0.66.0: the same bytes under another name or caption are not lost: the second name stays on the item
                # as an alias (searchable), once per file
                res["aliases"].append((dict(c, target=byhash.get((direction, sha)), target_src=firsts.get((direction, sha))), "alias", sha))
                continue
            shas[direction].add(sha)  # the same bytes twice in one folder are imported once
            firsts[(direction, sha)] = c["src"]
            action = "link" if mode == "link" and c["dev"] == dev else "copy"
            if mode == "link" and action != "link":
                raise bs.BadInput(f"--link: {d} is on another filesystem than the store ({root}); nothing was imported")
            if c.get("slug") and bs.by_slug(c["slug"]):
                action = "version"   # a re-published page: a new version of the item that holds the slug
            res["items"].append((c, action, sha))
    res["copy_bytes"] = sum(c["size"] for c, a, _ in res["items"] if a == "copy")
    res["link_bytes"] = sum(c["size"] for c, a, _ in res["items"] if a == "link")
    du = shutil.disk_usage(near)
    res["free"] = du.free
    res["room"] = res["copy_bytes"] <= du.free - max(RESERVE, du.total // 20)
    return res


def _place(src, dest, action, mode, sha=None):
    """Put src's bytes at dest and return how: "copy" or "clone" (the store's own bytes: checked against `sha` when
    copied; a file that changed since planning is refused and picked up by the next run), or "link" (only on request)."""
    if action == "link":
        os.link(src, dest)   # mode "link": an OSError (another mount) stops the run, as it was asked to
        return "link"
    du = shutil.disk_usage(os.path.dirname(dest))
    if du.free - os.path.getsize(src) < max(RESERVE, du.total // 20):
        raise bs.StoreError("the store's disk is down to its reserve")
    tmp = dest + ".tmp-import"
    bs.unlink(tmp)
    try:
        how, got = bs.clone_or_copy(src, tmp)
        if got is not None and sha and got != sha:
            raise bs.StoreError("the file changed while it was being imported; the next run takes it")
        os.replace(tmp, dest)
    except BaseException:
        bs.unlink(tmp)
        raise
    return how


def run(p, now=None, log=None):
    """Carry out a plan(). Returns {"sent": n, "received": n, "linked": n, "copied": n, "bytes": n, "failed": [..]}."""
    if not p["room"]:
        raise bs.StoreError(f"not enough room: copying {p['copy_bytes'] / 1024 ** 3:.2f} GB would leave the store's disk under "
                            f"its reserve ({p['free'] / 1024 ** 3:.1f} GB free)")
    now = time.time() if now is None else now
    got = {"sent": 0, "received": 0, "linked": 0, "copied": 0, "bytes": 0, "failed": [], "aliased": 0, "pinned": 0, "slugged": 0, "orphans": 0}
    made = {}   # src -> item id, for an alias whose twin was imported in this same run
    for c, action, sha in p["items"]:
        try:
            if c.get("slug") and bs.by_slug(c["slug"]):
                action = "version"   # the slug was taken earlier in this run: this one is its next version
            if action == "version":
                m = bs.put(c["src"], c["caption"], "", c["title"], c["slug"], "", [])
                imp = {"src": c["src"], "box": c["box"], "sha256": sha, "size": c["size"], "mtime_ns": c["mtime_ns"], "ino": c["ino"], "at": now, "how": "version"}
                bs.update(m["id"], lambda x: x.update(imported=imp, dir="out", seen={"at": now, "v": x.get("versions") or 1},
                                                      notified={"v": x.get("versions") or 1, "sha256": sha, "at": now, "imported": True}))
                bs.ledger_add([dict(imp, name=c["name"], id=m["id"])])
                made[c["src"]] = m["id"]
                got["sent"] += 1
                got["copied"] += 1
                got["bytes"] += c["size"]
                if log:
                    log(f"imported: {m['id']}  new version of {c['slug']}  {c['name']}")
                continue
            with bs._Lock():
                r = bs._ensure_root()
                while True:
                    sid = bs.new_id()
                    d = os.path.join(r, sid)
                    try:
                        os.mkdir(d, 0o700)
                        break
                    except FileExistsError:
                        continue
                try:
                    did = _place(c["src"], os.path.join(d, c["name"]), action, p["mode"], sha)
                    inn = c["box"] == "inbox"
                    meta = {"id": sid, "title": c["title"] or c["name"], "caption": c["caption"], "project": "", "session": "",
                            "kind": "file", "name": c["name"], "mime": bs._mime(c["name"]), "size": c["size"], "sha256": sha,
                            "created": c["created"], "updated": c["updated"], "versions": 1, "slug": c.get("slug"),
                            "src": "" if inn else c["src"], "history": [], "notify": [], "dir": "in" if inn else "out",
                            "seen": {"at": now, "v": 1}, "notified": {"v": 1, "sha256": sha, "at": now, "imported": True},
                            "imported": {"src": c["src"], "box": c["box"], "sha256": sha, "size": c["size"],
                                         "mtime_ns": c["mtime_ns"], "ino": c["ino"], "at": now, "how": did}}
                    if inn:
                        meta.update({"from": "", "via": c["via"], "bridge": c["src"]})
                    bs._save_meta(d, meta)
                except BaseException:
                    shutil.rmtree(d, ignore_errors=True)
                    raise
            bs.ledger_add([dict(meta["imported"], name=c["name"], id=sid)])
            made[c["src"]] = sid
            got["received" if c["box"] == "inbox" else "sent"] += 1
            got["linked" if did == "link" else "copied"] += 1
            got["bytes"] += c["size"]
            if log:
                log(f"imported: {sid}  {did}  {c['box']}  {c['name']}")
        except (OSError, bs.StoreError) as e:
            got["failed"].append(f"{os.path.basename(c['src'])}: {type(e).__name__}")
    for c, _, sha in p.get("aliases", []):
        try:
            tid = c.get("target") or made.get(c.get("target_src") or "")
            rec = {"name": c["name"], "orig": c.get("orig") or os.path.basename(c["src"]), "title": c["title"], "caption": c["caption"],
                   "src": c["src"], "box": c["box"], "sha256": sha, "size": c["size"], "mtime_ns": c["mtime_ns"], "ino": c["ino"], "at": now}
            if tid and bs.update(tid, lambda x: x.setdefault("aliases", []).append(rec)):
                got["aliased"] += 1
                bs.ledger_add([dict(rec, id=tid)])
                if log:
                    log(f"alias: {tid}  {rec['orig']}")
            else:
                bs.ledger_add([dict(rec, id="")])   # its twin is gone: not proposed again on every run (--reimport brings it back)
                got["orphans"] += 1
        except (OSError, bs.StoreError) as e:
            got["failed"].append(f"{os.path.basename(c['src'])}: {type(e).__name__}")
    for pin in p.get("pins", []):
        try:
            if _carry_pin(pin, now):
                got["pinned"] += 1
        except (OSError, bs.StoreError) as e:
            got["failed"].append(f"pin {pin['id']}: {type(e).__name__}")
    got["slugged"] = apply_slugs()
    return got


def _carry_pin(pin, now):
    """A link pin of the bridge becomes a pinned .url item (what a link shared from the phone already is)."""
    import tempfile
    slug = re.sub(r"[^a-z0-9]+", "-", pin["label"].lower()).strip("-")[:60] or "link"
    d = tempfile.mkdtemp(prefix="board-pin-")
    try:
        f = os.path.join(d, slug + ".url")
        with open(f, "w", encoding="utf-8") as fh:
            fh.write(f"[InternetShortcut]\r\nURL={pin['url']}\r\n")
        m = bs.put(f, pin["label"], "", pin["label"], slug if not bs.by_slug(slug) else None, "", [])
    finally:
        shutil.rmtree(d, ignore_errors=True)
    imp = {"src": "pin:" + pin["id"], "box": "outbox", "sha256": m.get("sha256"), "size": m.get("size"), "mtime_ns": 0, "at": now, "how": "pin"}
    bs.update(m["id"], lambda x: x.update(imported=imp, pinned=True, dir="out", seen={"at": now, "v": 1},
                                          notified={"v": 1, "sha256": x.get("sha256"), "at": now, "imported": True}))
    return True


def apply_slugs():
    """Give the stable-name pages already imported their slug (the newest copy of each holds it). Returns how many."""
    n = 0
    for name, slug in STABLE_SLUGS.items():
        if bs.by_slug(slug):
            continue
        cands = [m for m in bs.all_items() if m.get("imported") and m.get("dir") != "in" and m.get("name") == name and not m.get("slug")]
        if cands:
            top = max(cands, key=bs._order)
            if bs.update(top["id"], lambda x: x.update(slug=slug)):
                n += 1
    return n


human = board_util.human


def summary(p):
    """Lines describing a plan (the dry run's output)."""
    sent = [x for x in p["items"] if x[0]["box"] == "outbox"]
    recv = [x for x in p["items"] if x[0]["box"] == "inbox"]
    sz = lambda xs: human(sum(c["size"] for c, _, _ in xs))
    lines = [f"from: {p['dirs']['outbox']} (sent) and {p['dirs']['inbox']} (received)",
             f"into: {p['store']}",
             f"would import: {len(sent)} sent ({sz(sent)}) and {len(recv)} received ({sz(recv)})",
             f"how: {sum(1 for x in p['items'] if x[1] == 'link')} hard-linked ({human(p['link_bytes'])}, no extra space; --link), "
             f"{sum(1 for x in p['items'] if x[1] == 'copy')} copied ({human(p['copy_bytes'])}; the store keeps its own bytes)"]
    if p.get("aliases"):
        lines.append(f"also: {len(p['aliases'])} file(s) with the same bytes as one already kept: their names and captions go on that item as aliases")
    if p.get("pins"):
        lines.append(f"also: {len(p['pins'])} link pin(s) from the bridge's favourites")
    for box in ("outbox", "inbox"):
        if p["same_fs"].get(box) is False:
            lines.append(f"note: the {box} is on another filesystem than the store, so its files are copied")
    lines.append(f"disk: {human(p['free'])} free where the store is; "
                 + ("room enough" if p["room"] else "NOT enough room for the copies (a real run refuses)"))
    for why, n in sorted(p["skips"].items()):
        lines.append(f"skip: {n} {why}")
    return lines
