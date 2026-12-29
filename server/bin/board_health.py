"""board_health: `claude-control health` and `claude-control logs` (0.66.0, retiring the bridge: its `status` and `logs`).

health says whether the parts that hand the owner a file are working, without ever printing a secret:
  notifier        the running board's heartbeat (board_store.notifier_alive)
  telegram send   whether the bot token and chat id are configured: only the key NAMES and whether each is set
  telegram inbound  whether the phone's share-sheet poller is running ("not running" until it exists: a later pass)
  last delivery   the newest receipt the notifier wrote (when, which item, which way, ok or the reason)
  files           what the store holds (sent, received, imported, pinned, aliases, size) and the disk
Exit 0 all ok, 1 degraded (notifier down, Telegram not configured, or the last delivery failed in every way), 3 store
unreadable. --json prints the same facts as one JSON object. logs shows the recent claude-control / notifier lines.
"""
import json
import os
import re
import subprocess
import time

import board_notify
import board_store
import board_util

KEYS = ("BRIDGE_BOT_TOKEN", "BRIDGE_ALLOWED_CHAT_ID")
INBOUND_FRESH = 180
LOG_UNITS = ("claude-board-web", "claude-telegram")
LOG_WANT = re.compile(r"notif|telegram|pin:|retention|secrets|import|alias|receipt|delivered|push|prune", re.I)
TOKEN_RE = re.compile(r"bot\d+:[A-Za-z0-9_-]{20,}")


def tilde(p):
    h = os.path.expanduser("~")
    return "~" + p[len(h):] if p.startswith(h + os.sep) else p


def telegram_state():
    """{file, file_present, keys: {name: "set"|"missing"}, configured, reason}: names and presence only, never a value."""
    path = board_notify.tg_env_file()
    keys = {k: "missing" for k in KEYS}
    present = False
    try:
        with open(path, encoding="utf-8") as f:
            present = True
            for line in f:
                k, eq, v = line.strip().partition("=")
                k = k.strip().removeprefix("export ").strip()
                if eq and k in keys and v.strip().strip('"').strip("'"):
                    keys[k] = "set"
    except OSError:
        pass
    _, _, why = board_notify.telegram_config()
    return {"file": tilde(path), "file_present": present, "keys": keys, "configured": why is None, "reason": why}


def inbound_state(now=None):
    """Whether Telegram's inbound poller beats: <store>/.telegram-inbound (a unix time claude-telegram writes every poll
    cycle). Its details sit beside it in .telegram-inbound.json: last update, dropped-foreign count, last error class."""
    now = time.time() if now is None else now
    base = os.path.join(board_store.root(), ".telegram-inbound")
    try:
        with open(base, encoding="utf-8") as f:
            t = float(f.read().strip() or 0)
    except (OSError, ValueError):
        return {"running": False, "state": "not running"}
    age = now - t
    ok = age <= INBOUND_FRESH
    out = {"running": ok, "state": "running" if ok else "not running", "age": round(age)}
    try:
        with open(base + ".json", encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict):
            out.update(last_update=d.get("last_update"), dropped_foreign=int(d.get("dropped_foreign") or 0),
                       last_error=re.sub(r"[^A-Za-z0-9_]", "", str(d.get("last_error") or ""))[:40])
    except (OSError, ValueError, TypeError):
        pass
    return out


def last_delivery(items):
    best = None
    for m in items:
        rc = m.get("notified") or {}
        if rc.get("imported") or not rc.get("at"):
            continue
        if best is None or float(rc["at"]) > float(best[1]["at"]):
            best = (m, rc)
    if not best:
        return None
    m, rc = best
    res = {b: {"ok": bool(r.get("ok")), **({"err": str(r.get("err"))[:120]} if r.get("err") else {}), **({"fallback": True} if r.get("fallback") else {})}
           for b, r in rc.items() if b in board_store.NOTIFIERS and isinstance(r, dict)}
    return {"id": m["id"], "title": m.get("title") or m.get("name"), "version": rc.get("v"), "at": float(rc["at"]), "results": res,
            "ok": any(r["ok"] for r in res.values()) if res else None}


def collect(now=None):
    now = time.time() if now is None else now
    items = board_store.all_items()
    alive, age = board_store.notifier_alive(now)
    out_n = sum(1 for m in items if m.get("dir") != "in")
    store = {"items": len(items), "sent": out_n, "received": len(items) - out_n, "imported": sum(1 for m in items if m.get("imported")),
             "pinned": sum(1 for m in items if m.get("pinned") or m.get("pin")), "aliases": sum(len(m.get("aliases") or []) for m in items),
             "bytes": sum(board_store.item_bytes(m) for m in items)}
    try:
        import shutil
        p = board_store.root()
        while p and not os.path.exists(p):
            p = os.path.dirname(p)
        store["disk_free"] = shutil.disk_usage(p or "/").free
    except OSError:
        store["disk_free"] = None
    tg = telegram_state()
    ld = last_delivery(items)
    problems = []
    if not alive:
        problems.append("the notifier is not running" + (f" (last beat {age:.0f} s ago)" if age is not None else " (no heartbeat)"))
    if not tg["configured"]:
        problems.append(tg["reason"] or "Telegram is not configured")
    if ld and ld["ok"] is False:
        problems.append(f"the last delivery failed in every way: {ld['title']}")
    return {"ok": not problems, "status": "ok" if not problems else "degraded", "problems": problems,
            "notifier": {"alive": alive, "age": None if age is None else round(age, 1)},
            "telegram": {"send": tg, "inbound": inbound_state(now)}, "last_delivery": ld, "store": store, "at": now}


human = board_util.human


def lines(h):
    n, tg, ld, st = h["notifier"], h["telegram"], h["last_delivery"], h["store"]
    out = [f"Claude Control health: {h['status'].upper()}"]
    out.append("notifier: " + (f"running (beat {max(n['age'], 0):.0f} s ago)" if n["alive"] else "NOT running"
                               + (f" (last beat {n['age']:.0f} s ago)" if n["age"] is not None else " (no heartbeat)")))
    s = tg["send"]
    names = ", ".join(f"{k} {v}" for k, v in s["keys"].items())
    out.append("telegram send: " + (f"configured ({s['file']}: {names})" if s["configured"] else f"NOT configured: {s['reason']} ({s['file']}{'' if s['file_present'] else ', file absent'}: {names})"))
    ib = tg["inbound"]
    line = f"telegram inbound: {ib['state']}"
    if "dropped_foreign" in ib:
        lu = time.strftime("%d %b %H:%M", time.localtime(ib["last_update"])) if ib.get("last_update") else "none yet"
        line += f" (inbound polling: last message {lu}, {ib['dropped_foreign']} dropped from other chats, last error: {ib.get('last_error') or 'none'})"
    out.append(line)
    if ld:
        when = time.strftime("%d %b %H:%M", time.localtime(ld["at"]))
        ways = ", ".join(f"{b} " + (("ok" if r["ok"] else f"FAILED ({r.get('err') or 'failed'})") + (" (fallback: the first way had no taker)" if r.get("fallback") else "")) for b, r in ld["results"].items()) or "no way to send it"
        out.append(f"last delivery: {when}  {ld['title']}  v{ld['version']}: {ways}")
    else:
        out.append("last delivery: none yet")
    out.append(f"files: {st['items']} items ({st['sent']} from Claude, {st['received']} from you; {st['imported']} imported from the bridge, "
               f"{st['pinned']} pinned, {st['aliases']} alias names), {human(st['bytes'])}"
               + (f", {human(st['disk_free'])} free on {board_util.server_name()}" if st.get("disk_free") is not None else ""))
    for p in h["problems"]:
        out.append(f"problem: {p}")
    return out


def run_health(as_json=False):
    try:
        h = collect()
    except (OSError, board_store.StoreError) as e:
        print(f"claude-control: store error: {e}")
        return 3
    if as_json:
        print(json.dumps(h, indent=2, sort_keys=True))
    else:
        for line in lines(h):
            print(line)
    return 0 if h["ok"] else 1


def log_lines(n):
    """(lines, source, failed) of the newest n claude-control / notifier lines, tokens scrubbed. CLAUDE_CONTROL_LOG_FILE names a
    file to read instead of the journal (tests)."""
    f = os.environ.get("CLAUDE_CONTROL_LOG_FILE")
    if f:
        try:
            with open(f, encoding="utf-8", errors="replace") as fh:
                raw = fh.read().splitlines()
        except OSError as e:
            return [], f"{f}: {e.strerror}", True
        src = tilde(f)
    else:
        cmd = ["journalctl", "--user", "--no-pager", "-o", "short-iso", "-n", "2000"] + [x for u in LOG_UNITS for x in ("-u", u)]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        except (OSError, subprocess.SubprocessError) as e:
            return [], f"journalctl: {type(e).__name__}", True
        if r.returncode != 0:
            return [], "journalctl: " + (r.stderr.strip().splitlines() or ["failed"])[0][:120], True
        raw, src = r.stdout.splitlines(), "journalctl --user (" + ", ".join(LOG_UNITS) + ")"
    keep = [TOKEN_RE.sub("bot<token>", x)[:400] for x in raw if LOG_WANT.search(x)]
    return keep[-n:], src, False


def run_logs(n):
    got, src, failed = log_lines(n)
    if not got:
        print(f"no recent claude-control or notifier log lines ({src})")
        return 1 if failed else 0
    print(f"== {len(got)} recent line(s) from {src}")
    for line in got:
        print(line)
    return 0
