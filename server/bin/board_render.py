"""The board's renderers: the plain-text table (`claude-board`), the no-JavaScript fallback page, and the whole page for one
snapshot with the owner's layers composed in.

render_html(snap) cuts board_page.PAGE at its placeholders; compose_index(page, owner, ua) adds the intro and, for the
owner, the settings script and the controls. board.serve hands both to the routes through ctx; the CLI calls render_text
and render_html (`--html`) directly. Nothing here reads the logs: the snapshot comes in as an argument."""
import html
import shutil
import time

import board_auth_ui
import board_control
import board_files
import board_intro
import board_menu
import board_secrets_app
import board_settings
import board_store
from board_page import PAGE
from board_snapshot import COLOUR, RESET, TIMELINE_HOURS, board_version, dur


def render_text(table, finished, history, now, colour):
    width = shutil.get_terminal_size((150, 40)).columns
    stamp = time.strftime("%a %d %b %H:%M:%S", time.localtime(now))
    lines = [f"Claude Control · {stamp} · {len(table)} session(s)", ""]
    if not table:
        lines.append("  (no active sessions)")
    else:
        heads = ("PROJECT", "SESSION", "STATE", "FOR", "CTX", "OUT", "HELPERS", "TASK")
        wp = max(9, max(len(r["label"]) for r in table))
        ws = max(7, max(len(r["who"]) for r in table))
        wh = min(44, max(7, max(len(r["helper_text"]) for r in table)))
        wt = max(10, width - (wp + ws + 11 + 6 + 5 + 5 + wh + 18))
        fmt = f"  {{:<{wp}}}  {{:<{ws}}}  {{:<11}}  {{:>6}}  {{:>5}}  {{:>5}}  {{:<{wh}}}  {{}}"
        lines.append(fmt.format(*heads))
        for r in table:
            task = r["task"] or (f"({r['name']} · no hook data until it restarts)" if r["src"] == "registry" else "")
            task = task if len(task) <= wt else task[: wt - 1] + "…"
            line = fmt.format(r["label"], r["who"], r["state"], r["for"], r["ctx"], r["out"], r["helper_text"][:wh], task)
            lines.append(COLOUR.get(r["state"], "") + line + RESET if colour else line)
    lines += ["", "  ◆ uses the project template, · not on it yet   CTX = current context size   OUT = output tokens so far"]
    if history:
        lines += ["", f"  Last {history} finished helper runs"]
        for f in sorted(finished, key=lambda f: f["start"])[-history:]:
            t = time.strftime("%H:%M", time.localtime(f["start"]))
            lines.append(f"    {t}  {f['project']:<24} {f['who']:<24} {f['type']:<22} ran {dur(f['secs'])}")
    return "\n".join(lines)


# ------------------------------------------------------------------------- static fallback (no JS)
def timeline_svg(table, now, hours=TIMELINE_HOURS):
    t0 = now - hours * 3600
    label_w, width = 230, 1000
    plot_w = width - label_w - 30
    x = lambda ts: label_w + max(0.0, min(1.0, (ts - t0) / (now - t0))) * plot_w
    rows_svg, y = [], 24
    for r in table:
        spans = [tuple(sp) for sp in r["spans"]]
        if r.get("work_start") is not None:
            spans.append((r["work_start"], now, "work", r["task"]))
        if r.get("wait_start") is not None:
            spans.append((r["wait_start"], now, "wait", r.get("wait_what", "")))
        for aid, h in r["helpers"].items():
            spans.append((h["start"], now, "helper", h["type"]))
        spans = [sp for sp in spans if sp[1] >= t0]
        # parallel helpers get their own lanes so overlapping runs stay visible
        lanes, placed = [], []
        for sp in sorted((sp for sp in spans if sp[2] == "helper"), key=lambda sp: sp[0]):
            for i, lane_end in enumerate(lanes):
                if sp[0] >= lane_end:
                    lanes[i] = sp[1]
                    placed.append((sp, i))
                    break
            else:
                lanes.append(sp[1])
                placed.append((sp, len(lanes) - 1))
        row_h = 16 + 8 * max(1, len(lanes))
        rows_svg.append(f"<text x='4' y='{y + 13}' class='lbl'>{html.escape(r['label'][:30])}</text>")
        rows_svg.append(f"<line x1='{label_w}' x2='{width - 30}' y1='{y + row_h}' y2='{y + row_h}' class='grid'/>")
        lane_of = {id(sp): i for sp, i in placed}
        for sp in spans:
            start, end, kind, what = sp
            x1, x2 = x(start), max(x(end), x(start) + 2)
            yy, hh = (y + 15 + 8 * lane_of.get(id(sp), 0), 6) if kind == "helper" else (y + 3, 10)
            tip = html.escape(f"{what} · {time.strftime('%H:%M', time.localtime(start))}–{time.strftime('%H:%M', time.localtime(end))} ({dur(end - start)})")
            rows_svg.append(f"<rect x='{x1:.1f}' y='{yy}' width='{x2 - x1:.1f}' height='{hh}' rx='2' class='{kind}'><title>{tip}</title></rect>")
        y += row_h + 4
    ticks = []
    for i in range(hours + 1):
        ts = t0 + i * 3600
        ticks.append(f"<text x='{x(ts):.1f}' y='14' class='tick' text-anchor='middle'>{time.strftime('%H:%M', time.localtime(ts))}</text>")
        ticks.append(f"<line x1='{x(ts):.1f}' x2='{x(ts):.1f}' y1='18' y2='{y}' class='grid'/>")
    return (f"<svg viewBox='0 0 {width} {y + 6}' width='100%' role='img' aria-label='Timeline of the last {hours} hours'>"
            + "".join(ticks) + "".join(rows_svg) + "</svg>")


def fallback_html(table, finished, history, now):
    """The plain page: a table and a static timeline. Shown when JavaScript is off, blocked (a sandboxed
    gallery) or has thrown, so the board never goes blank."""
    stamp = html.escape(time.strftime("%a %d %b %Y %H:%M:%S", time.localtime(now)))
    body = "".join(
        f"<tr class='{r['state']}'><td>{html.escape(r['label'])}</td><td>{html.escape(r['who'])}</td>"
        f"<td><span class='pill'>{r['state']}</span></td><td>{r['for']}</td><td class='num'>{r['ctx']}</td>"
        f"<td class='num'>{r['out']}</td><td>{html.escape(r['helper_text'])}</td><td class='task'>{html.escape(r['task'])}</td></tr>"
        for r in table) or "<tr><td colspan=8>No active sessions</td></tr>"
    hist = "".join(
        f"<tr><td>{time.strftime('%H:%M', time.localtime(f['start']))}</td><td>{html.escape(f['project'])}</td>"
        f"<td>{html.escape(f['who'])}</td><td>{html.escape(f['type'])}</td><td>{dur(f['secs'])}</td></tr>"
        for f in sorted(finished, key=lambda f: f["start"])[-(history or 15):][::-1])
    counts = {k: sum(1 for r in table if r["state"] == k) for k in ("needs-input", "working", "idle")}
    return f"""<h1>Claude Control</h1><p>{stamp} · plain view (scripts are off or failed) · ◆ uses the project template, · not on it yet</p>
<div class="fkpi"><div class="n"><b>{counts['needs-input']}</b>needs input</div><div class="w"><b>{counts['working']}</b>working</div><div><b>{counts['idle']}</b>idle</div></div>
<div class="wrap"><table><tr><th>Project</th><th>Session</th><th>State</th><th>For</th><th>Context</th><th>Output</th><th>Helpers running</th><th>Last asked</th></tr>{body}</table></div>
<h2>Last {TIMELINE_HOURS} hours</h2><p class="legend"><span style="background:var(--work)"></span>working<span style="background:var(--need)"></span>waiting on you<span style="background:var(--h2)"></span>helper running · hover a bar for details</p>
<div class="wrap">{timeline_svg(table, now)}</div>
<h2>Recent helper runs</h2><div class="wrap"><table><tr><th>Started</th><th>Project</th><th>Session</th><th>Helper</th><th>Ran</th></tr>{hist}</table></div>"""


def render_html(snap, history=0, live=False):
    """The whole page for one snapshot. `live` pages then follow /events; a written file stays a snapshot."""
    public = {k: v for k, v in snap.items() if not k.startswith("_")}
    public["live"] = bool(live)
    boot = board_store.script_json(public, ensure_ascii=False, separators=(",", ":"))
    a, b, c, d, e = _page_parts()
    return "".join((a, "<noscript><meta http-equiv='refresh' content='10'></noscript>" if live else "", b,
                    fallback_html(snap["_rows"], snap["_finished"], history, snap["now"]), c,
                    html.escape(board_version()), d, boot, e))


_PARTS = [None, None]


def _page_parts():
    """PAGE cut around its four placeholders (__NOSCRIPT__, __FALLBACK__, __VER__, __BOOT__, each once and in this
    order), done once instead of four full-page replaces per request. PAGE is final once the module has loaded."""
    if _PARTS[0] is not PAGE:
        a, rest = PAGE.split("__NOSCRIPT__")
        b, rest = rest.split("__FALLBACK__")
        c, rest = rest.split("__VER__")
        d, e = rest.split("__BOOT__")
        _PARTS[:] = [PAGE, (a, b, c, d, e)]
    return _PARTS[1]


_OWNER_MID = []


def _owner_tail(ua):
    """Everything the owner's page gets before </body></html>, in order: the controls, the Android app entry (only on an
    Android phone), the usage sheet, then the blocks that never change (joined once), then Ask Claude Control."""
    import board_companion  # CCCC hook: the owner's "Android app" (Claude Control Companion) entry
    import board_updatebar
    import board_ask
    import board_usage
    if not _OWNER_MID:
        _OWNER_MID.append(board_menu.OWNER_JS + board_updatebar.UPDATEBAR_JS + board_auth_ui.OWNER_JS
                          + board_files.BOARD_JS + board_secrets_app.BOARD_JS)
    return "".join((board_control.CONTROL_JS, board_companion.page_js(ua), board_usage.page_js(), _OWNER_MID[0], board_ask.page_js()))


_STATIC = []


def _static_chunks():
    """The parts of the owner's page that never change between requests (board_static moves their big blocks out of the page)."""
    if not _STATIC:
        import board_ask
        import board_usage
        _owner_tail("")  # fills _OWNER_MID
        parts = _page_parts()
        b, e = parts[1], parts[4]
        _STATIC.extend([b, e, board_control.CONTROL_JS, board_usage.page_js(), _OWNER_MID[0], board_ask.page_js()])
    return _STATIC


def compose_index(page, owner, ua=""):
    """The overview as served: the One Development intro after <body> (owner: the clip; anyone else: the still), and for the
    owner the settings script after <meta charset> plus the owner's controls before </body></html>. Every spot is found once
    in the finished page and the pieces are joined in one pass (this was nine whole-page replaces)."""
    tag, body, end = '<meta charset="utf-8">', "<body>", "</body></html>"
    cuts = []
    if owner:
        at = page.find(tag)
        if at >= 0:
            cuts.append((at + len(tag), board_settings.head_script(True)))
    at = page.find(body)
    if at >= 0:
        cuts.append((at + len(body), board_intro.intro_html(owner)))
    if owner:
        at = page.find(end)
        if at >= 0:
            cuts.append((at, _owner_tail(ua)))
    cuts.sort(key=lambda c: c[0])
    out, last = [], 0
    for at, text in cuts:
        out += [page[last:at], text]
        last = at
    out.append(page[last:])
    return "".join(out)
