"""board_chat: the terminal panel's Conversation view read as a chat (0.42.0, the owner 17 Nov 2026).

the owner: "the conversation history should read more like a chat between him and Claude", with handoffs from other
sessions shown "occasionally", code blocks "shown differently", and a smoother switch from the live terminal.

- items(tp): a Claude session's recent conversation as a list of small dicts (what the owner asked, what Claude said,
  each tool call with the start of its result, notes from other sessions, system noise), read from the transcript's
  tail. board_control.history() sends it as `items` when the page asks for it (`chat: 1`), with a `key` that
  changes with the transcript, so a page holding a copy can ask "anything new?" (`have`) and get `same: true`.
- CHAT_JS: the page side, window.boardChat.render(scroller, items, h): the owner's messages right with his picture,
  Claude's left with its mark, Markdown drawn as DOM nodes (never as HTML: every piece of text goes in through
  textContent, links only http(s)/mailto), tool calls folded into one-line chips, code blocks with a language
  label, a copy button and "Show all", day separators and times in Europe/London, notes from other sessions as
  small centred cards, system messages hidden behind a toggle. Owner only: appended to board_control.CONTROL_JS.
"""
import hashlib
import json
import os
import re
import time

SYS_TAGS = re.compile(r"^<(system-reminder|local-command-stdout|local-command-caveat|local-command-stderr|bash-stdout|bash-stderr|"
                      r"artifact-content-authored-by-others|task-notification|user-prompt-submit-hook|tools-used-before-summary)\b")
REMINDER = re.compile(r"<system-reminder>(.*?)</system-reminder>", re.S)
CROSS = re.compile(r"<cross-session-message\b([^>]*)>(.*?)(?:</cross-session-message>|\Z)", re.S)
AGENT = re.compile(r"<agent-message\b([^>]*)>(.*?)(?:</agent-message>|\Z)", re.S)
ATTR = re.compile(r'([a-z-]+)="([^"]*)"')
HANDOFF = re.compile(r"^\[(handoff(?: from ([^\]]+)|-wake))\]\s*")
LABEL = re.compile(r"^\[([a-z][a-z0-9-]{2,40}(?: from [a-z0-9-]{2,60})?)\]\s+")
TAG = re.compile(r"<([a-z-]+)>(.*?)</\1>", re.S)


def key(tp):
    """Changes whenever the transcript does (path, size, mtime): the page's cheap "anything new?"."""
    try:
        st = os.stat(tp)
    except OSError:
        return ""
    return hashlib.sha1(f"{tp}:{st.st_size}:{st.st_mtime_ns}".encode()).hexdigest()[:16]


def _cut(s, n):
    s = str(s or "")
    return s if len(s) <= n else s[: n - 1] + "…"


def _tags(txt):
    """The <tag>value</tag> pairs inside a harness message (its outer wrapper, if any, unwrapped first)."""
    m = re.match(r"^\s*<([a-z-]+)>(.*)</\1>\s*$", txt, re.S)
    inner = m.group(2) if m and m.group(1) in ("task-notification",) else txt
    return {t.group(1): t.group(2).strip() for t in TAG.finditer(inner)}


def _report(body):
    """A subagent hand-back: the report itself (the harness frames it and indents every line by two spaces)."""
    i = body.find("The report follows:")
    if i < 0:
        return body.strip()
    out = []
    for ln in body[i + len("The report follows:"):].lstrip("\n").split("\n"):
        if ln.strip() and not ln.startswith("  "):
            break  # the frame again, at column zero
        out.append(ln[2:] if ln.startswith("  ") else ln)
    return "\n".join(out).strip()


def _peer(txt, origin):
    """A message another session (or a helper) posted into this one, as a card: who from, a one-line title, the body."""
    txt = re.sub(r"^Another Claude session sent a message:\s*", "", txt)
    m = AGENT.search(txt)
    if m:
        body = m.group(2).strip()
        if "[Subagent hand-back]" in body:
            rep = _report(body)
            first = next((ln.strip(" #*") for ln in rep.splitlines() if ln.strip()), "")
            return {"k": "card", "c": "back", "from": "helper", "title": "helper finished: " + _cut(first, 140), "body": _cut(rep, 20000)}
        frm = dict(ATTR.findall(m.group(1))).get("from", "helper")
        return {"k": "card", "c": "peer", "from": _cut(origin.get("name") or frm, 60), "title": _cut(body.splitlines()[0] if body else "", 140), "body": _cut(body, 20000)}
    m = CROSS.search(txt)
    if m:
        a, body = dict(ATTR.findall(m.group(1))), m.group(2).strip()
        frm = a.get("from-name") or origin.get("name") or "another session"
        h = HANDOFF.match(body)
        if h:
            body = body[h.end():]
        return {"k": "card", "c": "peer", "from": _cut(frm, 60), "title": _cut((body.splitlines() or [""])[0], 140), "body": _cut(body, 20000)}
    h = HANDOFF.match(txt)
    if h:
        body = txt[h.end():].strip()
        frm = h.group(2) or "handoff"
        return {"k": "card", "c": "peer", "from": _cut(frm, 60), "title": _cut((body.splitlines() or [""])[0], 140), "body": _cut(body, 20000), "handoff": 1}
    return {"k": "card", "c": "peer", "from": _cut(origin.get("name") or "another session", 60),
            "title": _cut((txt.strip().splitlines() or [""])[0], 140), "body": _cut(txt.strip(), 20000)}


def _sys(txt, why=""):
    """System noise (reminders, task notifications, command output, context the harness added): hidden by default."""
    t = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", txt).strip()
    m = re.match(r"^<([a-z-]+)", t)
    tag = m.group(1) if m else ""
    if tag == "task-notification":
        g = _tags(t)
        title = "↩ " + (g.get("summary") or ("task " + (g.get("status") or "update")))
        return {"k": "sys", "title": _cut(title, 160), "body": _cut(g.get("result") or g.get("event") or "", 4000)}
    inner = re.sub(r"</?[a-z-]+(?: [^>]*)?>", "", t).strip()
    label = {"system-reminder": "System reminder", "local-command-stdout": "Command output", "bash-stdout": "Shell output",
             "bash-stderr": "Shell output", "local-command-caveat": "Note", "artifact-content-authored-by-others": "Note"}.get(tag, why or "Context added")
    return {"k": "sys", "title": _cut(label + (": " + inner.splitlines()[0] if inner else ""), 160), "body": _cut(inner, 4000)}


def items(tp, max_bytes=20_000_000, max_out=1_200_000):
    """The conversation's tail as a list of items (oldest first), each with its time `t` (epoch seconds):
    me (text, i: picture ids, spoken), ai (md), tool (n name, a arg, f file, d description, r first result line,
    m more lines, e error, s seconds, i pictures), card (c peer|back, from, title, body), sys (title, body),
    compact, took (s seconds, t0, live)."""
    import board_control as bc
    try:
        size = os.path.getsize(tp)
        with open(tp, "rb") as fh:
            fh.seek(max(0, size - max_bytes))
            data = fh.read()
    except OSError:
        return []
    if size > max_bytes:
        data = data[data.find(b"\n") + 1:]
    out, tools = [], {}
    turn = {"t0": 0, "last": 0}

    def end_turn(final=False):
        if turn["t0"] and turn["last"] > turn["t0"]:
            out.append({"k": "took", "t": turn["last"], "t0": turn["t0"], "s": int(turn["last"] - turn["t0"]),
                        "live": bool(final and time.time() - turn["last"] < 120)})
        turn.update(t0=0, last=0)

    def start_turn(ts):
        end_turn()
        turn.update(t0=ts, last=ts)

    for raw in data.split(b"\n"):
        try:
            r = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(r, dict) or r.get("isSidechain") or r.get("type") not in ("user", "assistant"):
            continue
        origin = r.get("origin") if isinstance(r.get("origin"), dict) else {}
        kind = origin.get("kind")
        ts = bc._ts(r)
        if r.get("isCompactSummary"):
            out.append({"k": "compact", "t": ts})
            continue
        c = (r.get("message") or {}).get("content")
        if isinstance(c, str):
            c = [{"type": "text", "text": c}]
        if not isinstance(c, list):
            continue
        for b in c:
            if not isinstance(b, dict):
                continue
            t = b.get("type")
            if r["type"] == "user" and t == "text":
                txt = str(b.get("text") or "").strip()
                if not txt:
                    continue
                if kind == "peer":
                    start_turn(ts)
                    out.append(dict(_peer(txt, origin), t=ts))
                    continue
                if kind == "task-notification" or txt.startswith("<task-notification"):
                    out.append(dict(_sys(txt), t=ts))
                    continue
                if r.get("isMeta"):
                    out.append(dict(_sys(txt, "Context added"), t=ts))
                    continue
                tagm = LABEL.match(txt)
                if tagm:  # "[integrator] …", "[context-watch] …": typed into the pane by another session or a watcher
                    start_turn(ts)
                    body = txt[tagm.end():].strip()
                    out.append({"k": "card", "c": "peer", "t": ts, "from": tagm.group(1), "title": _cut((body.splitlines() or [""])[0], 140), "body": _cut(body, 20000)})
                    continue
                if txt.startswith("[Request interrupted"):
                    out.append({"k": "sys", "t": ts, "title": "Interrupted", "body": ""})
                    continue
                g = _tags(txt) if txt.startswith("<") else {}
                if "command-name" in g:  # a slash command the owner typed
                    start_turn(ts)
                    out.append({"k": "me", "t": ts, "text": (g["command-name"] + " " + g.get("command-args", "")).strip()})
                    continue
                if "bash-input" in g:  # a ! command the owner typed
                    out.append({"k": "me", "t": ts, "text": "! " + g["bash-input"], "sh": 1})
                    continue
                if SYS_TAGS.match(txt) and not REMINDER.sub("", txt).strip():
                    out.append(dict(_sys(txt), t=ts))
                    continue
                if SYS_TAGS.match(txt) and not txt.startswith("<system-reminder"):
                    out.append(dict(_sys(txt), t=ts))
                    continue
                # the owner's own message; reminders the harness tucked into it go out as system items
                rem = REMINDER.findall(txt)
                txt = REMINDER.sub("", txt).strip()
                txt = re.sub(r"</?pasted_content(?: [^>]*)?>", "", txt).strip()
                txt, spoken = bc.FLOW_MARK.subn("", txt)
                ids = bc._attached(txt)
                if ids:
                    txt = re.sub(r"\[attached: .+?\.(?:png|jpe?g|gif|webp)\](?=\s|$)\s*", "", txt, flags=re.I).strip()
                if txt or ids:
                    start_turn(ts)
                    it = {"k": "me", "t": ts, "text": _cut(txt, 20000)}
                    if ids:
                        it["i"] = ids
                    if spoken:
                        it["spoken"] = 1
                    out.append(it)
                for x in rem:
                    out.append(dict(_sys("<system-reminder>" + x + "</system-reminder>"), t=ts))
                continue
            if t == "image":
                i = bc.keep_img((b.get("source") or {}).get("media_type"), bc.b64((b.get("source") or {}).get("data")))
                if i:
                    if out and out[-1]["k"] == "me":
                        out[-1].setdefault("i", []).append(i)
                    else:
                        out.append({"k": "pics", "t": ts, "i": [i]})
                continue
            turn["last"] = max(turn["last"], ts)
            if r["type"] == "assistant" and t == "text":
                txt = str(b.get("text") or "").strip()
                if txt:
                    out.append({"k": "ai", "t": ts, "md": _cut(txt, 60000)})
            elif t == "tool_use":
                inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                arg = inp.get("command") or inp.get("file_path") or inp.get("pattern") or inp.get("url") or inp.get("query") \
                    or inp.get("prompt") or inp.get("skill") or inp.get("notebook_path") or ""
                it = {"k": "tool", "t": ts, "n": _cut(b.get("name") or "tool", 80), "a": bc.short(arg, 300)}
                fp = inp.get("file_path") or inp.get("notebook_path")
                if fp:
                    it["f"] = os.path.basename(str(fp))[:120]
                if inp.get("description"):
                    it["d"] = bc.short(inp.get("description"), 120)
                tools[b.get("id")] = it
                out.append(it)
            elif t == "tool_result":
                it = tools.pop(b.get("tool_use_id"), None)
                rc = b.get("content")
                pics = [bc.keep_img((x.get("source") or {}).get("media_type"), bc.b64((x.get("source") or {}).get("data")))
                        for x in rc if isinstance(x, dict) and x.get("type") == "image"] if isinstance(rc, list) else []
                pics = [p for p in pics if p]
                if isinstance(rc, list):
                    rc = " ".join(x.get("text", "") for x in rc if isinstance(x, dict) and x.get("type") == "text")
                lines = [ln for ln in str(rc or "").splitlines() if ln.strip()]
                if it is None:
                    continue
                it["done"] = 1
                if lines:
                    it["r"] = bc.short(lines[0], 200)
                    if len(lines) > 1:
                        it["m"] = len(lines) - 1
                if b.get("is_error"):
                    it["e"] = 1
                if it["t"] and ts - it["t"] >= 2:
                    it["s"] = int(ts - it["t"])
                if pics:
                    it["i"] = pics
    end_turn(final=True)
    # keep the newest items within the size cap
    total, keep = 0, 0
    for it in reversed(out):
        total += len(json.dumps(it, ensure_ascii=False))
        if total > max_out:
            break
        keep += 1
    return out[len(out) - keep:]


CHAT_JS = r"""<style>
/* the Conversation view as a chat (0.42.0): fonts and colours from the board's theme, light and dark */
.ctl-hpend{position:absolute;left:50%;transform:translateX(-50%);z-index:4;display:none;align-items:center;gap:8px;padding:7px 14px;border-radius:999px;
  background:color-mix(in srgb,var(--panel,#10141f) 92%,transparent);color:var(--fg,#eef0f6);border:1px solid var(--line,#232a3e);font:600 13px system-ui,sans-serif;box-shadow:0 6px 20px #0006;pointer-events:none}
.ctl-hpend i{width:14px;height:14px;border-radius:50%;border:2px solid color-mix(in srgb,var(--fg,#eef0f6) 25%,transparent);border-top-color:var(--brand,#ec8a63);animation:ctlspin .8s linear infinite}
.ctl-term.hwait .ctl-hpend{display:inline-flex}
.ctl-term-hist.chat{background:var(--bg2,#0b0e17)!important}
.ctl-term-hist.chat>pre{white-space:normal;word-break:normal;line-break:auto;overflow-wrap:break-word;overflow-x:hidden;font:15px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
  color:var(--fg,#eef0f6);background:var(--bg2,#0b0e17);padding:10px 12px 72px;letter-spacing:normal}
.ctl-term-hist.chat .ht{min-width:0}.ctl-term-hist .hsys{flex:0 1 auto;min-width:0;overflow:hidden;text-overflow:ellipsis;display:none;border:1px solid #fff5;background:transparent;color:#fff;border-radius:999px;padding:2px 9px;font:600 11.5px system-ui,sans-serif;cursor:pointer;white-space:nowrap}
.ctl-term-hist.chat .hsys{display:inline-block}.ctl-term-hist.chat .hsys[aria-pressed=true]{background:#fff;color:#111}
.cv{max-width:780px;margin:0 auto;display:flex;flex-direction:column;gap:10px;min-width:0}
.cday{display:flex;align-items:center;gap:10px;color:var(--mut,#8a92a8);font:600 12px system-ui,sans-serif;margin:8px 0 2px}
.cday::before,.cday::after{content:'';flex:1;border-top:1px solid var(--line,#232a3e)}
.cm{display:flex;gap:8px;align-items:flex-end;min-width:0;position:relative}
.cm.you{justify-content:flex-end;padding-left:18%}
.cm.ai{align-items:flex-start;padding-right:2%}
.cm .cb{min-width:0;max-width:100%;border-radius:16px;padding:9px 13px;overflow-wrap:break-word}
.cm.you .cb{background:color-mix(in srgb,var(--brand,#ec8a63) 20%,var(--panel,#10141f));border:1px solid color-mix(in srgb,var(--brand,#ec8a63) 45%,transparent);border-bottom-right-radius:5px;white-space:pre-wrap}
.cm.you.sh .cb{font-family:ui-monospace,'Board Mono',monospace;font-size:13.5px}
.cm.ai .cb{background:var(--panel,#10141f);border:1px solid var(--line,#232a3e);border-top-left-radius:5px;flex:1}
.cav{flex:none;width:30px;height:30px;border-radius:50%;background:var(--me,var(--brand,#ec8a63)) url(/api/avatar) center/cover;box-shadow:0 0 0 2px var(--me,var(--brand,#ec8a63))}
.cmk{flex:none;width:30px;height:30px;border-radius:50%;display:flex;align-items:center;justify-content:center;background:color-mix(in srgb,#d97757 18%,var(--panel,#10141f));border:1px solid color-mix(in srgb,#d97757 40%,transparent)}
.cmk svg{width:18px;height:18px;fill:#d97757}
.ct{position:absolute;top:-17px;font:500 11px system-ui,sans-serif;color:var(--mut,#8a92a8);opacity:0;transition:opacity .12s;pointer-events:none;white-space:nowrap}
.cm.you .ct{right:40px}.cm.ai .ct{left:40px}
.cm:hover .ct,.cm.tt .ct{opacity:1}
.cm .spk{font-size:11.5px;color:var(--mut,#8a92a8);margin-top:3px;white-space:normal}
.cm .thumbs{display:flex;flex-wrap:wrap;gap:6px;margin-top:6px;white-space:normal}
.ctl-term-hist.chat .thumb{margin:0;border-color:var(--line,#232a3e)}
.cb.long{max-height:26em;overflow:hidden;position:relative}
.cb.long::after{content:'';position:absolute;left:0;right:0;bottom:0;height:4em;background:linear-gradient(transparent,var(--panel,#10141f))}
.cmore{display:block;align-self:flex-start;margin:-4px 0 0 38px;border:0;background:none;color:var(--accent,#6ba4ff);font:600 13px system-ui,sans-serif;cursor:pointer;padding:2px 0}
/* Markdown inside Claude's replies */
.md>:first-child{margin-top:0}.md>:last-child{margin-bottom:0}
.md p,.md ul,.md ol,.md blockquote,.md .ctbl,.md .ccode{margin:0 0 .7em}
.md h1,.md h2,.md h3,.md h4,.md h5,.md h6{margin:.9em 0 .4em;line-height:1.3;font-weight:650}
.md h1{font-size:1.3em}.md h2{font-size:1.18em}.md h3{font-size:1.06em}.md h4,.md h5,.md h6{font-size:1em}
.md ul,.md ol{padding-left:1.4em}.md li{margin:.15em 0}.md li>ul,.md li>ol{margin:.15em 0}
.md a{color:var(--accent,#6ba4ff);text-decoration:underline;text-underline-offset:2px;overflow-wrap:anywhere}
.md blockquote{border-left:3px solid var(--line2,var(--line,#34405e));padding:.1em .9em;color:var(--fg2,#bcc2d3)}
.md hr{border:0;border-top:1px solid var(--line,#232a3e);margin:1em 0}
.md code,.cm.you .cb code{font-family:ui-monospace,'Board Mono',Menlo,monospace;font-size:.88em;background:color-mix(in srgb,var(--fg,#eef0f6) 9%,transparent);
  border:1px solid color-mix(in srgb,var(--fg,#eef0f6) 14%,transparent);border-radius:5px;padding:.05em .35em;overflow-wrap:anywhere}
.ctbl{overflow-x:auto;max-width:100%;-webkit-overflow-scrolling:touch}
.ctbl table{border-collapse:collapse;font-size:.92em}
.ctbl th,.ctbl td{border:1px solid var(--line,#232a3e);padding:4px 9px;text-align:left;vertical-align:top}
.ctbl th{background:color-mix(in srgb,var(--fg,#eef0f6) 6%,transparent);font-weight:650}
.ctbl .al-r{text-align:right}.ctbl .al-c{text-align:center}
/* code blocks: a dark panel whatever the theme, its language, Copy, and "Show all" past 15 lines */
.ccode{background:#0d1117;color:#e6edf3;border:1px solid #30363d;border-radius:10px;overflow:hidden;max-width:100%;min-width:0}
.cch{display:flex;align-items:center;gap:8px;padding:4px 6px 4px 12px;background:#161b22;border-bottom:1px solid #30363d;font:600 11.5px system-ui,sans-serif;color:#9da7b3}
.cch .lang{flex:1;text-transform:lowercase;letter-spacing:.03em}
.cch button,.ccode .cmore2{border:1px solid #30363d;background:#21262d;color:#e6edf3;border-radius:6px;padding:3px 9px;font:600 11.5px system-ui,sans-serif;cursor:pointer}
.ccode pre{margin:0;padding:10px 12px;overflow-x:auto;overflow-y:hidden;white-space:pre;font:13px/1.45 ui-monospace,'Board Mono',Menlo,monospace;-webkit-overflow-scrolling:touch;tab-size:4;
  word-break:normal;overflow-wrap:normal;background:none;color:inherit;max-width:100%}
.ccode pre code{background:none;border:0;padding:0;font-size:inherit;overflow-wrap:normal}
.ccode.fold pre{max-height:calc(15 * 1.45 * 13px + 10px);position:relative}
.ccode .cmore2{display:none;margin:0 10px 8px}.ccode.fold .cmore2,.ccode.unfold .cmore2{display:inline-block}
/* tool calls: one-line chips, tap for the detail */
.ctools{display:flex;flex-wrap:wrap;gap:6px;margin-left:38px;min-width:0}
.chip2{display:inline-flex;align-items:center;gap:6px;max-width:100%;min-width:0;border:1px solid var(--line,#232a3e);background:color-mix(in srgb,var(--panel,#10141f) 70%,transparent);
  color:var(--fg2,#bcc2d3);border-radius:999px;padding:3px 11px;font:500 12.5px system-ui,sans-serif;cursor:pointer;text-align:left}
.chip2 span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
.chip2 b{font-weight:700}.chip2 .ok{color:#3fb950}.chip2 .bad{color:#f85149}.chip2 .run{color:var(--mut,#8a92a8)}
.chip2[aria-expanded=true]{border-color:var(--accent,#6ba4ff)}
.chipd{flex-basis:100%;min-width:0;border:1px solid var(--line,#232a3e);border-radius:10px;padding:6px 10px;background:var(--panel,#10141f);font:12.5px/1.45 ui-monospace,'Board Mono',monospace;color:var(--fg2,#bcc2d3)}
.chipd[hidden]{display:none}
.chipd div{overflow-wrap:anywhere;padding:2px 0}.chipd div+div{border-top:1px dashed var(--line,#232a3e)}
.chipd .res{color:var(--mut,#8a92a8)}.chipd .res.bad{color:#f85149}
.cpics{display:flex;flex-wrap:wrap;gap:6px;margin-left:38px}
/* notes from other sessions: small centred cards, one line until tapped */
.ccard{align-self:center;max-width:min(92%,640px);min-width:0;border:1px dashed var(--line2,var(--line,#34405e));border-radius:12px;background:color-mix(in srgb,var(--accent,#6ba4ff) 7%,transparent);
  color:var(--fg2,#bcc2d3);font:500 12.5px/1.45 system-ui,sans-serif}
.ccard>button{display:flex;gap:6px;align-items:center;width:100%;border:0;background:none;color:inherit;font:inherit;padding:5px 12px;cursor:pointer;text-align:left;min-width:0}
.ccard>button span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
.ccard>button b{flex:none;color:var(--fg,#eef0f6)}
.ccard .cbody{padding:0 12px 8px;white-space:pre-wrap;overflow-wrap:anywhere;max-height:40vh;overflow-y:auto}
.ccard .cbody[hidden]{display:none}
.cm.hlat,.ctools.hlat,.ccard.hlat{animation:hlat 2.6s ease-out 1;border-radius:12px}
@keyframes hlat{0%,70%{box-shadow:0 0 0 3px var(--accent,#6ba4ff),0 0 18px color-mix(in srgb,var(--accent,#6ba4ff) 55%,transparent);background:color-mix(in srgb,var(--accent,#6ba4ff) 16%,transparent)}100%{box-shadow:0 0 0 3px transparent;background:transparent}}
@media (prefers-reduced-motion:reduce){.cm.hlat,.ctools.hlat,.ccard.hlat{animation:none;box-shadow:0 0 0 3px var(--accent,#6ba4ff);background:color-mix(in srgb,var(--accent,#6ba4ff) 16%,transparent)}}
.ccard.sys{display:none;border-style:dotted;background:transparent;opacity:.85}
.ctl-term-hist.showsys .ccard.sys{display:block}
.ctook{margin-left:38px;font:500 11.5px system-ui,sans-serif;color:var(--mut,#8a92a8)}
.ccomp{align-self:center;font:600 11.5px system-ui,sans-serif;color:var(--mut,#8a92a8)}
.cempty{color:var(--mut,#8a92a8);text-align:center;padding:30px 10px}
@media (max-width:520px){.hsys .w{display:none}.ctl-term-hist .hsys::first-letter{text-transform:uppercase}.ctl-term-hist.chat .hk{letter-spacing:.02em;padding:2px 6px}.ctl-term-hist.chat .hbar{gap:6px}.ctl-term-hist.chat .hn{display:none}.cm.you{padding-left:14%}.cav,.cmk{width:26px;height:26px}.cmk svg{width:15px;height:15px}.ctools,.cpics,.ctook,.cmore{margin-left:34px}.ctl-term-hist.chat>pre{padding:10px 8px 72px;font-size:14.5px}}
</style>
<script>
(function(){
  var TZ='Europe/London';
  function fmt(t,o){try{return new Intl.DateTimeFormat('en-GB',Object.assign({timeZone:TZ},o)).format(new Date(t*1000))}catch(x){return new Date(t*1000).toLocaleString()}}
  function dayKey(t){return fmt(t,{year:'numeric',month:'2-digit',day:'2-digit'})}
  function dayLabel(t){var k=dayKey(t),now=Date.now()/1000;if(k===dayKey(now))return 'Today';if(k===dayKey(now-86400))return 'Yesterday';
    return fmt(t,{weekday:'short',day:'numeric',month:'short'})+(fmt(t,{year:'numeric'})!==fmt(now,{year:'numeric'})?' '+fmt(t,{year:'numeric'}):'')}
  function hm(t){return fmt(t,{hour:'2-digit',minute:'2-digit',hour12:false})}
  function full(t){return fmt(t,{weekday:'short',day:'numeric',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false})}
  function dur(s){s=Math.max(0,s|0);return s<60?s+'s':s<3600?Math.floor(s/60)+'m '+('0'+s%60).slice(-2)+'s':Math.floor(s/3600)+'h '+('0'+Math.floor(s%3600/60)).slice(-2)+'m'}
  function el(tag,cls,txt){var e=document.createElement(tag);if(cls)e.className=cls;if(txt!=null)e.textContent=txt;return e}
  function base(p){return String(p||'').split('/').pop()}
  function safeUrl(u){u=String(u||'').trim();return /^(https?:\/\/|mailto:)/i.test(u)?u:''}
  /* ---------- Markdown as DOM: every piece of text goes in through textContent ---------- */
  var INL=/(`+)([\s\S]*?[^`])\1(?!`)|\*\*([^*\n](?:[\s\S]*?[^*\n])?)\*\*|__([^_\n](?:[\s\S]*?[^_\n])?)__|~~([^~\n]+)~~|\[([^\]\n]+)\]\(([^)\s]+)(?:\s+"[^"]*")?\)|<((?:https?:\/\/|mailto:)[^>\s]+)>|(https?:\/\/[^\s<>()\[\]"'`]*[^\s<>()\[\]"'`.,;:!?*_])|(^|[^\w*])\*([^*\s](?:[^*\n]*[^*\s])?)\*(?![\w*])|(^|[^\w_])_([^_\s](?:[^_\n]*[^_\s])?)_(?![\w_])/;
  function inline(s,par){var m;while(s&&(m=INL.exec(s))){var i=m.index,pre=s.slice(0,i),node=null;
      if(m[1]!=null){var cs=m[2];if(/^ [\s\S]*\S[\s\S]* $/.test(cs))cs=cs.slice(1,-1);node=el('code',null,cs)}
      else if(m[3]!=null||m[4]!=null){node=el('strong');inline(m[3]!=null?m[3]:m[4],node)}
      else if(m[5]!=null){node=el('del');inline(m[5],node)}
      else if(m[6]!=null){var u=safeUrl(m[7]);if(u){node=el('a');node.href=u;node.target='_blank';node.rel='noopener noreferrer';inline(m[6],node)}else{node=el('span');inline(m[6],node)}}
      else if(m[8]!=null||m[9]!=null){var u2=m[8]||m[9];node=el('a',null,u2);node.href=u2;node.target='_blank';node.rel='noopener noreferrer'}
      else if(m[11]!=null){pre+=m[10];node=el('em');inline(m[11],node)}
      else if(m[13]!=null){pre+=m[12];node=el('em');inline(m[13],node)}
      if(pre)par.appendChild(document.createTextNode(pre));if(node)par.appendChild(node);s=s.slice(i+m[0].length)}
    if(s)par.appendChild(document.createTextNode(s))}
  function para(lines,par){var p=el('p');lines.forEach(function(l,i){if(i)p.appendChild(el('br'));inline(l.replace(/\s+$/,''),p)});par.appendChild(p)}
  var LI=/^( *)([-*+]|\d{1,9}[.)])[ \t]+(.*)$/,FENCE=/^ {0,3}(```+|~~~+)\s*([\w+#.-]*)/,SEP=/^\s*\|?\s*:?-{1,}:?\s*(\|\s*:?-{1,}:?\s*)*\|?\s*$/;
  function cells(l){l=l.trim().replace(/^\|/,'').replace(/\|$/,'');var out=[],cur='',code=false;for(var i=0;i<l.length;i++){var c=l[i];
      if(c==='`')code=!code;if(c==='\\'&&l[i+1]==='|'){cur+='|';i++;continue}if(c==='|'&&!code){out.push(cur.trim());cur='';continue}cur+=c}out.push(cur.trim());return out}
  function codeBlock(lang,lines,par){var w=el('div','ccode'),h=el('div','cch'),cp=el('button',null,'Copy'),pr=el('pre'),cd=el('code'),txt=lines.join('\n');
    h.appendChild(el('span','lang',lang||'code'));cp.type='button';cp.className='ccopy';cp.title='Copy this code';h.appendChild(cp);
    cd.textContent=txt;pr.appendChild(cd);w.appendChild(h);w.appendChild(pr);w.__code=txt;
    if(lines.length>15){w.classList.add('fold');var mo=el('button','cmore2','Show all '+lines.length+' lines');mo.type='button';w.appendChild(mo)}
    par.appendChild(w)}
  function list(lines,par){/* lines all belong to one list (items + continuation lines) */
    var m0=LI.exec(lines[0]),ind=m0[1].length,ord=/\d/.test(m0[2]),L=el(ord?'ol':'ul');if(ord&&parseInt(m0[2],10)!==1)L.start=parseInt(m0[2],10);
    var items=[],cur=null;lines.forEach(function(l){var m=LI.exec(l);if(m&&m[1].length<=ind+1){cur={first:m[3],rest:[]};items.push(cur)}else if(cur)cur.rest.push(l)});
    items.forEach(function(it){var li=el('li'),task=/^\[([ xX])\]\s+/.exec(it.first),first=it.first;
      if(task){var cb=el('input');cb.type='checkbox';cb.disabled=true;cb.checked=task[1]!==' ';li.appendChild(cb);li.appendChild(document.createTextNode(' '));first=first.slice(task[0].length)}
      var sub=it.rest.map(function(l){return l.replace(new RegExp('^ {0,'+(ind+4)+'}'),'')});
      var lead=[first];while(sub.length&&sub[0].trim()&&!LI.test(sub[0])&&!FENCE.test(sub[0])){lead.push(sub.shift().trim())}
      lead.forEach(function(l,i){if(i)li.appendChild(el('br'));inline(l,li)});
      if(sub.some(function(l){return l.trim()}))blocks(sub,li);L.appendChild(li)});
    par.appendChild(L)}
  function indOf(l){return /^ */.exec(l)[0].length}
  function blocks(lines,par){var i=0,n=lines.length;
    while(i<n){var l=lines[i],m;
      if(!l.trim()){i++;continue}
      if((m=FENCE.exec(l))){var fence=m[1],body=[];i++;while(i<n&&!(lines[i].trim().indexOf(fence)===0&&!lines[i].trim().slice(fence.length).trim())){body.push(lines[i]);i++}i++;
        var ind0=/^ */.exec(l)[0].length;codeBlock(m[2],body.map(function(b){return ind0?b.replace(new RegExp('^ {0,'+ind0+'}'),''):b}),par);continue}
      if((m=/^ {0,3}(#{1,6})\s+(.*?)\s*#*\s*$/.exec(l))){var h=el('h'+m[1].length);inline(m[2],h);par.appendChild(h);i++;continue}
      if(/^ {0,3}([-*_])( *\1){2,}\s*$/.test(l)){par.appendChild(el('hr'));i++;continue}
      if(l.indexOf('|')>=0&&i+1<n&&SEP.test(lines[i+1])&&lines[i+1].indexOf('-')>=0){
        var hd=cells(l),al=cells(lines[i+1]).map(function(c){return /^:-+:$/.test(c)?'al-c':/-+:$/.test(c)?'al-r':''}),wrap=el('div','ctbl'),t=el('table'),th=el('thead'),tr=el('tr');
        hd.forEach(function(c,k){var e=el('th',al[k]||null);inline(c,e);tr.appendChild(e)});th.appendChild(tr);t.appendChild(th);var tb=el('tbody');i+=2;
        while(i<n&&lines[i].trim()&&lines[i].indexOf('|')>=0){var r=el('tr');cells(lines[i]).forEach(function(c,k){if(k>=hd.length)return;var e=el('td',al[k]||null);inline(c,e);r.appendChild(e)});tb.appendChild(r);i++}
        t.appendChild(tb);wrap.appendChild(t);par.appendChild(wrap);continue}
      if(/^ {0,3}>/.test(l)){var q=[];while(i<n&&/^ {0,3}>/.test(lines[i])){q.push(lines[i].replace(/^ {0,3}> ?/,''));i++}var bq=el('blockquote');blocks(q,bq);par.appendChild(bq);continue}
      if(LI.test(l)){var ind=LI.exec(l)[1].length,ls=[l];i++;
        while(i<n){var x=lines[i],mm=LI.exec(x);
          if(!x.trim()){var j=i+1;while(j<n&&!lines[j].trim())j++;var mj=j<n&&LI.exec(lines[j]);
            if(j<n&&(indOf(lines[j])>ind||(mj&&mj[1].length===ind))){ls.push('');i++;continue}break}
          if(mm&&mm[1].length<ind)break;
          if(mm||indOf(x)>ind){ls.push(x);i++;continue}
          if(FENCE.test(x)||/^ {0,3}(#{1,6}\s|>)/.test(x)||(x.indexOf('|')>=0&&i+1<n&&SEP.test(lines[i+1])))break;
          ls.push(x);i++}
        list(ls,par);continue}
      var pl=[];while(i<n&&lines[i].trim()&&!FENCE.test(lines[i])&&!/^ {0,3}#{1,6}\s/.test(lines[i])&&!(LI.test(lines[i])&&pl.length&&!/^ /.test(lines[i]))&&!/^ {0,3}>/.test(lines[i])&&
        !(lines[i].indexOf('|')>=0&&i+1<n&&SEP.test(lines[i+1])&&lines[i+1].indexOf('-')>=0)){pl.push(lines[i]);i++}
      if(!pl.length){pl.push(lines[i]);i++}para(pl,par)}}
  function md(src,par){blocks(String(src||'').replace(/\r\n?/g,'\n').split('\n'),par);return par}
  /* ---------- tool chips ---------- */
  function chipLabel(g){var n=g.n,k=g.items.length,files=[],seen={};g.items.forEach(function(x){var f=x.f||'';if(f&&!seen[f]){seen[f]=1;files.push(f)}});
    var one=k===1?g.items[0]:null,short=function(s,m){s=String(s||'');return s.length>m?s.slice(0,m-1)+'…':s};
    if(n==='Read')return files.length===1?'Read '+files[0]:'Read '+(files.length||k)+' files';
    if(n==='Edit'||n==='MultiEdit'||n==='NotebookEdit')return files.length===1?'Edited '+files[0]:'Edited '+files.length+' files';
    if(n==='Write')return files.length===1?'Wrote '+files[0]:'Wrote '+files.length+' files';
    if(n==='Bash')return one?'Ran '+short(one.d||one.a,48):'Ran '+k+' commands';
    if(n==='Grep'||n==='Glob')return one?'Searched '+short(one.a,40):'Searched '+k+' times';
    if(n==='Agent'||n==='Task')return one?'Helper: '+short(one.d||one.a,48):k+' helpers';
    if(n==='WebFetch')return one?'Fetched '+short((/^https?:\/\/([^\/]+)/.exec(one.a)||[0,one.a])[1],40):'Fetched '+k+' pages';
    if(n==='WebSearch')return one?'Searched the web: '+short(one.a,36):'Searched the web '+k+' times';
    if(n==='TodoWrite')return 'Updated the to-do list';
    if(n==='Skill')return one?'Used skill '+short(one.a,40):'Used '+k+' skills';
    if(n==='ToolSearch')return 'Loaded tools';
    var nm=n.replace(/^mcp__[^_]+(?:_[^_]+)*?__/,'').replace(/^mcp__/,'');return nm+(k>1?' ×'+k:'')}
  function chip(g,row,host){var b=el('button','chip2'),d=el('div','chipd'),err=g.items.some(function(x){return x.e}),run=g.items.some(function(x){return !x.done});
    b.type='button';b.setAttribute('aria-expanded','false');var sp=el('span',null,chipLabel(g));b.appendChild(sp);
    b.appendChild(el('b',err?'bad':run?'run':'ok',err?'✗':run?'…':'✓'));
    var secs=g.items.reduce(function(a,x){return a+(x.s||0)},0);b.title=g.items.length+' call'+(g.items.length>1?'s':'')+(secs?' · '+dur(secs):'')+' · tap for detail';
    d.hidden=true;g.items.forEach(function(x){var r=el('div');r.appendChild(el('b',null,x.n+' '));r.appendChild(document.createTextNode(x.a||''));
      if(x.r||x.s){var rs=el('div','res'+(x.e?' bad':''),'⎿ '+(x.r||'done')+(x.m?'  … +'+x.m+' lines':'')+(x.s?'  ('+dur(x.s)+')':''));r.appendChild(rs)}d.appendChild(r)});
    row.appendChild(b);row.appendChild(d)}
  function thumb(id){var th=el('span','thumb');th.dataset.img=id;th.style.backgroundImage='url("/api/control/img/'+id+'")';th.setAttribute('role','button');th.title='Open picture';return th}
  var MARK='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 1.8l1.6 6.3 5.6-3.4-3.4 5.6 6.4 1.7-6.4 1.6 3.4 5.6-5.6-3.4L12 22.2l-1.6-6.4-5.6 3.4 3.4-5.6L1.8 12l6.4-1.7-3.4-5.6 5.6 3.4z"/></svg>';
  function whoMe(){try{return window.boardMe?window.boardMe().name:'You'}catch(x){return 'You'}}
  function msg(cls,t){var m=el('div','cm '+cls);m.dataset.t=t||0;if(t){var tm=el('time','ct',(cls.indexOf('you')===0?whoMe()+' \u00b7 ':'')+hm(t));tm.title=full(t);m.title=full(t);m.appendChild(tm)}return m}
  function card(it,extra){var c=el('div','ccard '+(extra||'')),b=el('button'),body=el('div','cbody');b.type='button';b.setAttribute('aria-expanded','false');
    var who=it.k==='sys'?'':it.c==='back'?'↩ ':'↪ from '+(it.from||'another session')+': ';
    if(who)b.appendChild(el('b',null,who));b.appendChild(el('span',null,it.title||''));if(it.t){b.title=full(it.t)}c.dataset.t=it.t||0;
    body.hidden=true;body.textContent=it.body||'';c.appendChild(b);if(it.body)c.appendChild(body);return c}
  function render(pre,items,h){var v=el('div','cv'),marks=[],lastDay='',row=null,group=null,pics=null,nsys=0,lastAi=null;
    function day(t){if(!t)return;var k=dayKey(t);if(k!==lastDay){lastDay=k;v.appendChild(el('div','cday',dayLabel(t)))}}
    function flush(){row=null;group=null;pics=null}
    (items||[]).forEach(function(it){
      if(it.k==='tool'){if(!row){day(it.t);row=el('div','ctools');row.dataset.t=it.t||0;v.appendChild(row);marks.push({e:row,t:it.t})}
        if(!group||group.n!==it.n){group={n:it.n,items:[]};row.__groups=(row.__groups||[]);row.__groups.push(group)}group.items.push(it);
        if(it.i&&it.i.length){if(!pics){pics=el('div','cpics');v.appendChild(pics)}it.i.forEach(function(id){pics.appendChild(thumb(id))})}return}
      if(row){flushRow(row)}flush();
      if(it.k==='me'){day(it.t);var m=msg('you'+(it.sh?' sh':''),it.t),b=el('div','cb');b.textContent=it.text||'';
        if(it.spoken)b.appendChild(el('div','spk','🎙 spoken'));
        if(it.i&&it.i.length){var ts=el('div','thumbs');it.i.forEach(function(id){ts.appendChild(thumb(id))});b.appendChild(ts)}
        m.appendChild(b);var av=el('span','cav');av.title=whoMe();av.setAttribute('role','img');av.setAttribute('aria-label',whoMe());try{if(window.boardMe)av.style.backgroundImage='url('+window.boardMe().img+')'}catch(x){}m.appendChild(av);v.appendChild(m);marks.push({e:m,t:it.t})}
      else if(it.k==='ai'){day(it.t);var a=msg('ai',it.t),mk=el('span','cmk');mk.innerHTML=MARK;mk.title='Claude';var cb=el('div','cb md');md(it.md,cb);
        a.appendChild(mk);a.appendChild(cb);v.appendChild(a);marks.push({e:a,t:it.t});
        var lines=String(it.md||'').split('\n').length;if(it.md&&(it.md.length>2400||lines>45))a.__long=1;lastAi=a}
      else if(it.k==='card'){day(it.t);var c=card(it,it.c);v.appendChild(c);marks.push({e:c,t:it.t})}
      else if(it.k==='sys'){nsys++;var s=card(it,'sys');v.appendChild(s)}
      else if(it.k==='pics'){var pp=el('div','cpics');it.i.forEach(function(id){pp.appendChild(thumb(id))});v.appendChild(pp)}
      else if(it.k==='took'){v.appendChild(el('div','ctook',it.live?'… working since '+hm(it.t0)+' · '+dur(it.s)+' so far':'✓ took '+dur(it.s)+' · '+hm(it.t0)+' → '+hm(it.t)))}
      else if(it.k==='compact'){day(it.t);v.appendChild(el('div','ccomp','── conversation compacted ──'))}});
    if(row)flushRow(row);
    function flushRow(r){(r.__groups||[]).forEach(function(g){chip(g,r)});r.__groups=null}
    if(!v.children.length)v.appendChild(el('div','cempty','Nothing said yet.'));
    pre.appendChild(v);
    /* long replies fold (all but the newest one), with "Show more" */
    [].forEach.call(v.querySelectorAll('.cm.ai'),function(a){if(!a.__long||a===lastAi)return;var cb=a.querySelector('.cb');cb.classList.add('long');
      var mo=el('button','cmore','Show more');mo.type='button';a.parentNode.insertBefore(mo,a.nextSibling)});
    if(h){var bt=h.querySelector('.hsys');if(bt){bt.__n=nsys;sysLabel(bt,h.classList.contains('showsys'));bt.hidden=!nsys&&!h.classList.contains('showsys')}}
    return marks}
  /* "Show system messages (n)"; on a phone "System (n)", so the bar still fits (pressed = shown) */
  function sysLabel(b,on){b.textContent='';b.appendChild(el('span','w',on?'Hide ':'Show '));b.appendChild(document.createTextNode('system'));b.appendChild(el('span','w',' messages'));
    if(b.__n)b.appendChild(document.createTextNode(' ('+b.__n+')'));b.title=(on?'Hide':'Show')+' reminders, task notifications and other system messages'}
  function copy(t,btn){var done=function(){var o=btn.textContent;btn.textContent='Copied';setTimeout(function(){btn.textContent=o==='Copied'?'Copy':o},1400)};
    try{if(navigator.clipboard&&window.isSecureContext){navigator.clipboard.writeText(t).then(done,fb);return}}catch(x){}fb();
    function fb(){var ta=document.createElement('textarea');ta.value=t;ta.style.position='fixed';ta.style.opacity='0';document.body.appendChild(ta);ta.select();try{document.execCommand('copy')}catch(x){}ta.remove();done()}}
  /* taps inside the chat: chips, cards, copy, show all / more, the time of a message */
  document.addEventListener('click',function(e){var t=e.target;if(!t.closest||!t.closest('.ctl-term-hist.chat'))return;
    var b=t.closest('.chip2');if(b){var d=b.nextElementSibling,o=b.getAttribute('aria-expanded')!=='true';b.setAttribute('aria-expanded',String(o));if(d)d.hidden=!o;return}
    b=t.closest('.ccard>button');if(b){var bd=b.nextElementSibling,o2=b.getAttribute('aria-expanded')!=='true';b.setAttribute('aria-expanded',String(o2));if(bd)bd.hidden=!o2;return}
    b=t.closest('.ccopy');if(b){copy(b.closest('.ccode').__code||'',b);return}
    b=t.closest('.cmore2');if(b){var cc=b.closest('.ccode'),f=cc.classList.contains('fold');cc.classList.toggle('fold',!f);cc.classList.toggle('unfold',f);
      b.textContent=f?'Show less':'Show all '+(cc.__code.split('\n').length)+' lines';return}
    b=t.closest('.cmore');if(b){var a=b.previousElementSibling,cb=a&&a.querySelector('.cb');if(cb){var l=cb.classList.toggle('long');b.textContent=l?'Show more':'Show less'}return}
    var hb=t.closest('.hsys');if(hb){var h=hb.closest('.ctl-term-hist'),on=h.classList.toggle('showsys');hb.setAttribute('aria-pressed',String(on));
      sysLabel(hb,on);try{localStorage.setItem('board-chat-sys',on?'1':'0')}catch(x){}return}
    var m=t.closest('.cm');if(m&&!t.closest('a,.thumb')&&!(window.getSelection&&String(window.getSelection())))m.classList.toggle('tt')});
  window.boardChat={render:render,md:function(s){return md(s,el('div','md'))},sysPref:function(){try{return localStorage.getItem('board-chat-sys')==='1'}catch(x){return false}}};
})();
</script>
"""
