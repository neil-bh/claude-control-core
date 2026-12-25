"""The board's live feed: the Hub (one shared snapshot per mode) and what /events sends each viewer.

stream_message(sent, seen, public) builds one /events message for one viewer; it sends only what that viewer does not hold
(stream_delta, list_tail, list_head). board.serve makes the Hub and hands stream_message to the routes through ctx."""
import hashlib
import json
import threading
import time

from board_snapshot import REFRESH, snapshot


class Hub:
    """One shared snapshot per mode, rebuilt at most every REFRESH seconds and only while someone asks:
    ten open pages cost the same as one, and no open page costs nothing."""

    def __init__(self, project, all_time):
        self.project, self.all_time = project, all_time
        self.lock = threading.Lock()
        self.cache = {}
        self.streams = 0

    def get(self, demo, view=None):
        key = (demo, json.dumps(view, sort_keys=True))
        with self.lock:
            hit = self.cache.get(key)
            if hit and time.time() - hit[0] < REFRESH * 0.9:
                return hit[1], hit[2]
            if len(self.cache) > 40:
                self.cache.clear()
            snap = snapshot(self.project, self.all_time, demo, view=view)
            body = {k: v for k, v in snap.items() if not k.startswith("_") and k != "now"}
            sig = hashlib.md5(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()
            self.cache[key] = (time.time(), snap, sig)
            return snap, sig


HIST_KEYS = ("spans", "spark", "spans_t", "spark_t")


def _digest(v):
    return hashlib.md5(json.dumps(v, sort_keys=True, default=str).encode()).digest()


def list_tail(prev, new, keep):
    """[drop, tail] when `new` is `prev` with only its last few entries changed or added (and possibly its oldest
    dropped): the viewer drops `drop` entries off the end of its copy and appends `tail`. None when it is not."""
    head = new[:max(0, len(new) - keep)]
    if not head:
        return None
    try:
        i = prev.index(head[0])
    except ValueError:
        return None
    if prev[i:i + len(head)] != head:
        return None
    return [len(prev) - (i + len(head)), new[len(head):]]


def list_head(prev, new):
    """[fresh, n] when `new` (newest first, n long) is `prev` with `fresh` put on top: the viewer does the same."""
    if not prev or not new:
        return None
    try:
        j = new.index(prev[0])
    except ValueError:
        return None
    if j == 0 or new[j:] != prev[:len(new) - j]:
        return None
    return [new[:j], len(new)]


def stream_delta(seen, public):
    """What one /events viewer has not been sent yet. The first message is the whole snapshot; after that only
    the top-level parts and the sessions that differ from what this viewer holds, plus the order of every
    session ("d": 1 marks it; the page keeps the rest). `seen` is that viewer's memory and is updated here.
    A snapshot is about 70 kB and most of it is the same from one two-second tick to the next."""
    first = not seen
    out = {"now": public["now"]}
    for k, v in public.items():
        if k in ("now", "sessions"):
            continue
        d = _digest(v)
        if seen.get(("top", k)) != d:
            seen[("top", k)] = d
            out[k] = v
    changed = []
    for s in public["sessions"]:
        d = _digest({k: v for k, v in s.items() if k not in HIST_KEYS})
        if seen.get(("s", s["id"])) != d or any(k in s for k in HIST_KEYS):
            seen[("s", s["id"])] = d
            changed.append(s)
    live = {("s", s["id"]) for s in public["sessions"]}
    for k in [k for k in seen if k[0] == "s" and k not in live]:
        del seen[k]
    if first:
        return public
    out["sessions"], out["order"], out["d"] = changed, [s["id"] for s in public["sessions"]], 1
    return out


def stream_message(sent, seen, public):
    """One /events message for one viewer (`sent` and `seen` are that viewer's memory, updated here). History the
    viewer already holds is not sent again: a session's spans and 5-minute token buckets go as their new tail,
    the feed as its new head, and everything else only when it changed (stream_delta)."""
    public = dict(public)
    slim = []
    for s in public["sessions"]:
        s = dict(s)
        for key, keep in (("spans", 2), ("spark", 3)):
            prev, new = sent.get((s["id"], key)), s[key]
            sent[(s["id"], key)] = new
            if prev is not None and prev == new:
                del s[key]
            elif prev:
                tail = list_tail(prev, new, keep)
                if tail:
                    del s[key]
                    s[key + "_t"] = tail
        slim.append(s)
    public["sessions"] = slim
    live = {s["id"] for s in slim}  # a session that left and comes back is sent whole again: the page dropped it
    for k in [k for k in sent if isinstance(k, tuple) and k[0] not in live]:
        del sent[k]
    head = list_head(sent.get("events"), public["events"])
    sent["events"] = public["events"]
    if head:
        # the viewer's feed is now the full new one: remember THAT, or a feed that later returns to an earlier
        # whole one (the new event dropped out again) would look unchanged and never be sent
        seen[("top", "events")] = _digest(public["events"])
        del public["events"]
        public["events_h"] = head
    seen.pop(("top", "events_h"), None)  # a head is never "the same as last time": it is always applied
    return stream_delta(seen, public)
