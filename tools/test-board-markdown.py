#!/usr/bin/env python3
"""A shared .md opens formatted, and nothing a session wrote into it can run.

Renderer (board_markdown) on its own: headings, nested lists, task lists, tables, code, front-matter; raw
<script>, <img onerror>, <iframe>, javascript: links in every spelling come out inert; local images are never
fetched; the plain-text fallback when the markdown package is missing. Then a throwaway board (fake HOME, spare
port, no real project or tmux) serves a handed-over .md: raw as before, ?view=1 formatted with a CSP that has no
script-src and a sandbox; a non-owner gets 403; a file over 2 MB falls back to plain text with a note."""
import builtins, json, os, re, shutil, socket, subprocess, sys, tempfile, time, urllib.error, urllib.request

HERE = os.path.dirname(os.path.realpath(__file__))
BIN = os.path.join(HERE, "..", "server", "bin")
sys.path.insert(0, BIN)
import board_markdown as bm  # noqa: E402

fails = 0
def check(name, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + name + (f"  ({extra})" if extra and not cond else ""))
    fails += 0 if cond else 1


SAMPLE = """---
title: Weekly report
date: 2026-11-17
tags:
  - board
  - shares
---
# Weekly report

Intro paragraph with **bold**, `code` and a link to https://example.com/page.
- first
  - nested two-space item
- [ ] still to do
- [x] done already

| Item | Count |
|:-----|------:|
| alpha | 3 |

```python
print("<b>not bold</b>")
```

> a quote

<details><summary>More</summary>inside</details>
"""
EVIL = """# Title
<script>document.title='pwned'</script>
<img src=x onerror="alert(1)">
<iframe src="https://evil.example/"></iframe>
<svg onload=alert(1)><circle/></svg>
<a href="javascript:alert(1)">a</a> <a href=" JaVaScRiPt:alert(1)">b</a> <a href="java&#x09;script:alert(1)">c</a>
[x](javascript:alert(1)) [y](data:text/html,<script>alert(1)</script>) [z](vbscript:msgbox)
![local](../../secret.png) ![d](data:image/svg+xml,<svg onload=alert(1)>)
<div onclick="alert(1)" style="background:url(https://evil.example/)">click</div>
<form action="https://evil.example/"><input name=q><button>go</button></form>
<style>body{display:none}</style><object data="x"></object><embed src="x">
<a href="https://ok.example/" onmouseover="alert(1)">ok</a>
"""

out = bm.render(SAMPLE, "report.md").decode()
body = out[out.index("<main>"):]
check("a complete page: doctype, viewport, title from the file name, light + dark",
      out.startswith("<!doctype html>") and 'name="viewport"' in out and "<title>report.md</title>" in out
      and "prefers-color-scheme:dark" in out and ":root[data-theme=dark]" in out)
check("headings rendered (with anchors)", '<h1 id="weekly-report">Weekly report</h1>' in body)
check("front-matter is a small key/value box, not a heading or a rule",
      '<dl class="fm"><dt>title</dt><dd>Weekly report</dd>' in body and "<dt>tags</dt><dd>board, shares</dd>" in body
      and "<hr" not in body and "<h2>title" not in body)
check("a list straight under a paragraph is a list, two-space nesting survives",
      re.search(r"<li>first<ul>\s*<li>nested two-space item</li>", body) is not None)
check("task lists are disabled checkboxes",
      '<li class="task"><input type="checkbox" disabled>still to do' in body
      and '<li class="task done"><input type="checkbox" disabled checked>done already' in body)
check("tables in a scroll wrapper, alignment kept",
      '<div class="tbl"><table>' in body and '<td class="al-r">3</td>' in body)
check("fenced code keeps its language and escapes its text",
      '<code class="language-python">print(&quot;&lt;b&gt;not bold&lt;/b&gt;&quot;)' in body
      or '<code class="language-python">print("&lt;b&gt;not bold&lt;/b&gt;")' in body)
check("blockquote, inline code, bare URL linked to a new tab",
      "<blockquote>" in body and "<code>code</code>" in body
      and '<a href="https://example.com/page" target="_blank" rel="noopener noreferrer">' in body)
check("<details> survives the allowlist", "<details><summary>More</summary>inside</details>" in body)

ev = bm.render(EVIL, "evil.md").decode()
eb = ev[ev.index("<main>"):]
low = eb.lower()
check("no <script>, <iframe>, <svg>, <object>, <embed>, <form>, <style> left in the body",
      not re.search(r"<(script|iframe|svg|object|embed|form|style|button)\b", low), eb[:300])
check("no event handler attribute anywhere", not re.search(r"<[^>]*\son[a-z]+\s*=", low))
check("javascript:/data:/vbscript: links neutralised (no href), in every spelling",
      not re.search(r'href="\s*(javascript|data|vbscript|java)', low) and low.count('class="nolink"') >= 6)
check("local and svg-data images are never fetched, alt text shown",
      "<img" not in low and "[local]" in eb and "[d]" in eb)
check("style attributes dropped (no CSS fetch), a safe https link keeps working",
      "style=" not in low and '<a href="https://ok.example/" target="_blank" rel="noopener noreferrer">ok</a>' in eb)
check("the text of dropped script/style is gone, not shown", "pwned" not in eb and "display:none" not in eb)
check("raw HTML in a title is escaped", "<title>&lt;b&gt;.md</title>" in bm.render("x", "<b>.md").decode())

# the sanitizer alone, against fragments that are not from Markdown at all
s = bm.sanitize('<a href="&#106;avascript:alert(1)">x</a><img src="https://a/b.png" onerror=x>'
                '<p><scr<script>ipt>alert(1)</script></p><xmp><img src=x onerror=1></xmp><!-- c -->')
check("entity-encoded javascript:, split tags, xmp, comments: all inert",
      "href" not in s and not re.search(r"<[^>]*onerror", s) and "<!--" not in s and "<script" not in s.lower(), s)

# review fixes: a stray tag keeps the rest; URLs inside raw HTML attributes stay whole; one link per URL
st = bm.render("Use an <iframe> tag here.\n\nMore text after.\n\n## Heading\n\nA <script> mention too.\n\nEnd.", "s.md").decode()
check("a stray <iframe>/<script> in prose does not swallow the rest", "More text after." in st and "Heading</h2>" in st
      and "End." in st and "<script" not in st[st.index("<main>"):].lower())
at = bm.render('<img alt="see https://foo.com/x" src="https://a.com/i.png">\n\n[https://x.com](https://x.com)', "a.md").decode()
check("bare-URL linking leaves attributes alone and never nests links",
      'src="https://a.com/i.png"' in at and at.count("<a ") == 1 and 'alt="see https://foo.com/x"' in at, at[at.index("<main>"):])
fr = bm.render("[jump](#sec)\n\n## Sec", "f.md", framed=True).decode()
check("framed: #links open a new tab; not framed: they jump in place",
      '<a target="_blank" rel="noopener noreferrer" href="#sec">' in fr and '<a href="#sec">' in bm.render("[jump](#sec)", "f.md").decode())

# fallback: the markdown package missing
real_import = builtins.__import__
def no_markdown(name, *a, **k):
    if name == "markdown" or name.startswith("markdown."):
        raise ImportError("simulated")
    return real_import(name, *a, **k)
builtins.__import__ = no_markdown
try:
    fb = bm.render(SAMPLE + EVIL, "report.md").decode()
finally:
    builtins.__import__ = real_import
fbb = fb[fb.index("<main>"):]
check("without the markdown package: escaped <pre> with a note, same page, front-matter box kept",
      '<pre class="raw">' in fbb and "not installed" in fbb and '<dl class="fm">' in fbb
      and "<script" not in fbb.lower() and "&lt;script&gt;" in fbb and "prefers-color-scheme" in fb)

# ---------- through a throwaway board ----------
tmp = tempfile.mkdtemp(prefix="board-md-", dir=os.environ.get("TMPDIR"))
home = os.path.join(tmp, "home")
proj = os.path.join(home, "projects", "zz-md")
tdir = os.path.join(home, ".claude", "projects", "zz-md")
for d in (proj, tdir, os.path.join(home, ".claude", "sessions")):
    os.makedirs(d)
files = {"report.md": SAMPLE, "evil.md": EVIL, "big.md": "# big\n" + ("word " * 100 + "\n") * 4500, "notes.txt": "plain",
         "slow.md": "`" * 4000, "slow2.md": "[" * 6000, "edge.bin": "", "huge.bin": ""}
SHARE_MAX = 30 * 1024 * 1024
for n, t in files.items():
    open(os.path.join(proj, n), "w").write(t)
for n, size in (("edge.bin", SHARE_MAX), ("huge.bin", SHARE_MAX + 1)):  # sparse: exactly at the /api/share read cap, and one byte over
    os.truncate(os.path.join(proj, n), size)
rows = []
for i, n in enumerate(files):
    rows.append({"cwd": proj, "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                 "message": {"content": [{"type": "tool_use", "id": f"t{i}", "name": "Bash",
                                          "input": {"command": f"tell-owner {proj}/{n} \"the {n}\""}}]}})
    rows.append({"cwd": proj, "message": {"content": [{"type": "tool_result", "tool_use_id": f"t{i}",
                                                       "content": f"DELIVERED: {n}"}]}})
open(os.path.join(tdir, "22222222-md.jsonl"), "w").write("\n".join(json.dumps(r) for r in rows) + "\n")
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
env = dict(os.environ, HOME=home, BOARD_OWNER_LOGIN="owner@test", BOARD_NO_PUSH="1",
           CLAUDE_ACTIVITY_DIR=os.path.join(tmp, "act"), BOARD_CONTROL_AUDIT=os.path.join(tmp, "audit.log"))
srv = subprocess.Popen([os.path.join(BIN, "board"), "--serve", f"127.0.0.1:{port}"], env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
base = f"http://127.0.0.1:{port}"


def get(path, owner=True):
    req = urllib.request.Request(base + path, headers={"Tailscale-User-Login": "owner@test"} if owner else {})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


try:
    ids = {}
    for _ in range(100):
        try:
            st = json.loads(get("/api/state")[2])
            ids = {i["title"]: i["id"] for i in st["shares"]["items"] if i["kind"] == "file" and i.get("available")}
            if len(ids) == len(files):
                break
        except Exception:
            pass
        time.sleep(0.3)
    check("the board lists the handed-over files", len(ids) == len(files), str(ids))
    rid = ids.get("report.md", "x")
    code, h, raw = get(f"/api/share/{rid}")
    check("raw route unchanged: the file as written, text/plain", code == 200 and h.get("Content-Type", "").startswith("text/plain")
          and raw.decode() == SAMPLE)
    code, h, page = get(f"/api/share/{rid}?view=1")
    csp = h.get("Content-Security-Policy", "")
    check("?view=1 returns the formatted page", code == 200 and h.get("Content-Type") == "text/html; charset=utf-8"
          and b'<h1 id="weekly-report">' in page)
    check("its CSP: sandboxed, nothing by default, no script-src at all, no scripts allowed by sandbox",
          csp.startswith("sandbox allow-popups allow-popups-to-escape-sandbox;") and "default-src 'none'" in csp
          and "script" not in csp and "allow-scripts" not in csp and "allow-same-origin" not in csp, csp)
    check("nosniff, no-referrer, no-store", h.get("X-Content-Type-Options") == "nosniff"
          and h.get("Referrer-Policy") == "no-referrer" and h.get("Cache-Control") == "no-store")
    check("the board's theme choice reaches the page; anything else is ignored",
          b'<html lang="en" data-theme="dark">' in get(f"/api/share/{rid}?view=1&theme=dark")[2]
          and b'<html lang="en"><head>' in get(f"/api/share/{rid}?view=1&theme=%22%3E%3Cscript%3E")[2])
    code, h, epage = get(f"/api/share/{ids.get('evil.md', 'x')}?view=1")
    check("a hostile .md through the route: nothing runnable",
          code == 200 and not re.search(rb"<(script|iframe|svg|object|embed|form)\b|\son[a-z]+\s*=|href=\"\s*javascript", epage.lower()))
    for path in (f"/api/share/{rid}", f"/api/share/{rid}?view=1"):
        check(f"non-owner gets 403 ({'formatted' if 'view' in path else 'raw'})", get(path, owner=False)[0] == 403)
    code, h, spage = get(f"/api/share/{rid}?view=src")
    check("?view=src: the source as text in the same safe page (front-matter as written, nothing formatted)",
          code == 200 and h.get("Content-Security-Policy") == csp and b'<pre class="raw">---\ntitle: Weekly report' in spage
          and b"<h1" not in spage and b'<dl class="fm">' not in spage)
    code, h, sepage = get(f"/api/share/{ids.get('evil.md', 'x')}?view=src")
    check("?view=src of a hostile file: every tag shown as text", b"&lt;script&gt;" in sepage and b"<script" not in sepage.lower())
    code, h, bpage = get(f"/api/share/{ids.get('big.md', 'x')}?view=1")
    check("over 512 KB: plain text with a note, not formatted, capped",
          code == 200 and b"Too big to format" in bpage and b'<pre class="raw">' in bpage and b"<h1" not in bpage
          and len(bpage) < bm.MAX_RENDER + 20000)
    code, h, edge = get(f"/api/share/{ids.get('edge.bin', 'x')}")
    check("a file exactly at the 30 MB cap is served whole", code == 200 and len(edge) == SHARE_MAX, f"{code} {len(edge)}")
    code, h, huge = get(f"/api/share/{ids.get('huge.bin', 'x')}")
    check("a file over the 30 MB cap is refused (413), not silently cut", code == 413 and b"too big" in huge and len(huge) < 200, f"{code} {len(huge)}")
    for n in ("slow.md", "slow2.md"):  # Python-Markdown takes minutes on these; the board must not
        t0 = time.time()
        code, h, slow = get(f"/api/share/{ids.get(n, 'x')}?view=1")
        took = time.time() - t0
        check(f"a file that formats too slowly ({n}) comes back as text within the limit, board still answering",
              code == 200 and b"took too long" in slow and took < bm.RENDER_TIMEOUT + 4 and get("/api/state")[0] == 200, f"{took:.1f}s")
    code, h, fpage = get(f"/api/share/{rid}?view=frame")
    check("?view=frame: formatted, same CSP", code == 200 and h.get("Content-Security-Policy") == csp and b"<h1" in fpage)
    code, h, tpage = get(f"/api/share/{ids.get('notes.txt', 'x')}?view=1")
    check("?view=1 on a non-Markdown file is just the raw file", code == 200 and tpage == b"plain"
          and h.get("Content-Type", "").startswith("text/plain"))
    check("an unknown id is 404 either way", get("/api/share/nope?view=1")[0] == 404)
finally:
    srv.terminate()
    try:
        srv.wait(5)
    except Exception:
        srv.kill()
    shutil.rmtree(tmp, ignore_errors=True)
sys.exit(1 if fails else 0)
