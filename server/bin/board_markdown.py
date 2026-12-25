"""board_markdown: a shared .md file shown formatted in the board's viewer, safely.

render(text, title) -> bytes is a complete, self-contained HTML page: readable type, light and dark, phone-sized,
nothing fetched from anywhere but https images. Shared files are written by sessions and may hold any HTML, so
the Markdown is rendered and then every tag and attribute goes through an allowlist (anything else is dropped,
its text kept as text); links may only be http(s), mailto or #fragments, images only https or raster data:. The
board serves the page with a CSP that has no script-src at all and sandboxes it, so this is the second wall.

Without the `markdown` package the same page shows the text in a <pre>, escaped, with a note.
"""
import html
import os
import re
import subprocess
import sys
import threading
from html.parser import HTMLParser

MAX_RENDER = 512 * 1024  # bytes; bigger files are shown as plain text with a note
RENDER_TIMEOUT = 8  # seconds; Python-Markdown is super-linear on some inputs (a few KB of "[" or "`" take minutes)
_SLOTS = threading.BoundedSemaphore(2)  # at most two renders at once, whatever is clicked

CSS = """
:root{color-scheme:light;--bg:#ffffff;--fg:#10131c;--fg2:#414859;--mut:#6c7489;--line:#dfe3ed;--line2:#c5ccdb;
--soft:#f5f6fb;--code:#f0f2f8;--accent:#2a78d6;--brand:#cb5a32;--mark:#fff3c4}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){color-scheme:dark;--bg:#0b0e17;--fg:#eef0f6;--fg2:#bcc2d3;
--mut:#8a92a8;--line:#232a3e;--line2:#34405e;--soft:#10141f;--code:#171c2b;--accent:#6ba4ff;--brand:#ec8a63;--mark:#4a3d12}}
:root[data-theme=dark]{color-scheme:dark;--bg:#0b0e17;--fg:#eef0f6;--fg2:#bcc2d3;--mut:#8a92a8;--line:#232a3e;--line2:#34405e;
--soft:#10141f;--code:#171c2b;--accent:#6ba4ff;--brand:#ec8a63;--mark:#4a3d12}
*,*::before,*::after{box-sizing:border-box}
html{-webkit-text-size-adjust:100%;text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.65 system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;
overflow-wrap:break-word;-webkit-font-smoothing:antialiased}
main{max-width:72ch;margin:0 auto;padding:28px 16px 64px}
h1,h2,h3,h4,h5,h6{line-height:1.25;margin:1.8em 0 .6em;font-weight:650;letter-spacing:-.01em;scroll-margin-top:12px}
h1{font-size:1.85em;margin-top:.4em;letter-spacing:-.02em}
h2{font-size:1.4em;padding-bottom:.3em;border-bottom:1px solid var(--line)}
h3{font-size:1.18em}h4{font-size:1.02em}h5,h6{font-size:.92em;color:var(--fg2)}
main>:first-child{margin-top:0}
p,ul,ol,dl,pre,table,blockquote,details,.tbl{margin:0 0 1.05em}
a{color:var(--accent);text-decoration:underline;text-decoration-thickness:1px;text-underline-offset:2px}
a:hover{text-decoration-thickness:2px}
.nolink{color:var(--fg2);border-bottom:1px dotted var(--mut)}
strong,b{font-weight:650}
ul,ol{padding-left:1.6em}li{margin:.25em 0}li>ul,li>ol{margin:.25em 0 .4em}li>p{margin:.4em 0}
li::marker{color:var(--mut)}
li.task{list-style:none;position:relative}
li.task>input:first-child{position:absolute;left:-1.5em;top:.3em;margin:0;width:1.05em;height:1.05em;-webkit-appearance:none;
appearance:none;border:1.5px solid var(--line2);border-radius:4px;background:var(--bg) center/80% no-repeat;opacity:1}
li.task>input:checked{border-color:var(--accent);background-color:var(--accent);background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16'%3E%3Cpath d='M3.5 8.5l3 3 6-7' fill='none' stroke='white' stroke-width='2.2' stroke-linecap='round' stroke-linejoin='round'/%3E%3C/svg%3E")}
li.task.done{color:var(--fg2)}
hr{border:0;border-top:1px solid var(--line2);margin:2em 0}
blockquote{margin-left:0;margin-right:0;padding:.2em 1em;border-left:3px solid var(--line2);color:var(--fg2);background:var(--soft);border-radius:0 6px 6px 0}
blockquote>:last-child{margin-bottom:.4em}blockquote>:first-child{margin-top:.4em}
code,kbd,pre{font-family:ui-monospace,"SF Mono","Cascadia Mono",Menlo,Consolas,"Liberation Mono",monospace;font-size:.88em}
:not(pre)>code{background:var(--code);border:1px solid var(--line);border-radius:5px;padding:.08em .35em;overflow-wrap:anywhere}
kbd{border:1px solid var(--line2);border-bottom-width:2px;border-radius:4px;padding:0 .35em;background:var(--soft)}
pre{background:var(--code);border:1px solid var(--line);border-radius:8px;padding:12px 14px;overflow-x:auto;line-height:1.5;
white-space:pre;-webkit-overflow-scrolling:touch;tab-size:4}
pre code{font-size:inherit;background:none;border:0;padding:0}
.tbl{overflow-x:auto;-webkit-overflow-scrolling:touch;border:1px solid var(--line);border-radius:8px}
table{border-collapse:collapse;width:100%;font-size:.94em;margin:0}
th,td{padding:7px 12px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{background:var(--soft);font-weight:600;color:var(--fg2);white-space:nowrap}
tr:last-child td{border-bottom:0}
td code{overflow-wrap:normal;white-space:nowrap}
.al-r{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}.al-c{text-align:center;white-space:nowrap}
img{max-width:100%;height:auto;border-radius:6px}
.noimg{display:inline-block;color:var(--mut);font-size:.9em;border:1px dashed var(--line2);border-radius:6px;padding:.1em .5em}
details{border:1px solid var(--line);border-radius:8px;padding:.5em 1em;background:var(--soft)}
summary{cursor:pointer;font-weight:600;color:var(--fg2)}details[open]>summary{margin-bottom:.5em}
mark{background:var(--mark);color:inherit;border-radius:3px;padding:0 .15em}
dt{font-weight:600}dd{margin:0 0 .5em 1.2em}
.fm{display:grid;grid-template-columns:max-content 1fr;gap:4px 14px;margin:0 0 1.8em;padding:10px 14px;font-size:.84em;
color:var(--mut);background:var(--soft);border:1px solid var(--line);border-radius:8px}
.fm dt{font-weight:600;color:var(--fg2)}.fm dd{margin:0;min-width:0;overflow-wrap:anywhere}
.note{font-size:.88em;color:var(--mut);background:var(--soft);border:1px solid var(--line);border-radius:8px;padding:8px 12px;margin:0 0 1.4em}
pre.raw{white-space:pre-wrap;overflow-wrap:anywhere;background:transparent;border:0;padding:0;font-size:.86em}
@media (max-width:520px){body{font-size:15.5px}main{padding:20px 16px 48px}h1{font-size:1.6em}h2{font-size:1.3em}
th,td{padding:6px 9px}pre{padding:10px 12px;border-radius:6px;font-size:.8em}}
@media print{main{max-width:none}pre,.tbl{overflow:visible}}
"""

# ---------- the allowlist: what may come out, whatever went in ----------
TAGS = {"h1", "h2", "h3", "h4", "h5", "h6", "p", "br", "hr", "ul", "ol", "li", "dl", "dt", "dd", "strong", "em", "b",
        "i", "u", "s", "del", "ins", "mark", "small", "sub", "sup", "code", "kbd", "samp", "var", "pre", "blockquote",
        "a", "img", "table", "thead", "tbody", "tfoot", "tr", "th", "td", "caption", "details", "summary", "span",
        "div", "abbr", "input", "figure", "figcaption", "cite", "q"}
VOID = {"br", "hr", "img", "input"}
# dropped with everything inside them (the rest is dropped tag by tag, its text kept as text); a stray opening tag
# with no closing one would swallow the rest of the file, so sanitize() then runs again keeping the text
DROP_WITH_CONTENT = {"script", "style"}
ATTRS = {"a": {"href", "title"}, "img": {"src", "alt", "title", "width", "height"}, "th": {"colspan", "rowspan"},
         "td": {"colspan", "rowspan"}, "ol": {"start"}, "abbr": {"title"}, "details": {"open"}}
CLASSES = {"task", "done", "tbl", "al-r", "al-c", "nolink", "noimg"}
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
LANG_RE = re.compile(r"^language-[A-Za-z0-9_+#.-]{1,30}$")
DATA_IMG_RE = re.compile(r"^data:image/(png|gif|jpeg|webp);base64,[A-Za-z0-9+/=\s]+$", re.I)
NUM_RE = re.compile(r"^\d{1,4}$")


def _scheme(url):
    """The URL's scheme as a browser would read it (controls and whitespace ignored), '' for relative."""
    u = re.sub(r"[\x00-\x20\x7f]+", "", html.unescape(url or "")).lower()
    m = re.match(r"^([a-z][a-z0-9+.-]*):", u)
    return m.group(1) if m else ""


class _Clean(HTMLParser):
    # only script/style read as raw text: a stray <iframe>, <xmp> or <title> in prose must not turn the rest of the
    # file into one text run (none of those tags is ever written out, so the browser never sees one either)
    CDATA_CONTENT_ELEMENTS = ("script", "style")
    RCDATA_CONTENT_ELEMENTS = ()

    def __init__(self, drop=DROP_WITH_CONTENT):
        super().__init__(convert_charrefs=True)
        self.drop = drop
        self.out, self.stack, self.skip = [], [], 0

    def handle_starttag(self, tag, attrs):
        self._start(tag, attrs, False)

    def handle_startendtag(self, tag, attrs):
        self._start(tag, attrs, True)

    def _start(self, tag, attrs, closed):
        tag = tag.lower()
        if self.skip:
            if tag in self.drop and not closed:
                self.skip += 1
            return
        if tag in self.drop:
            if not closed:
                self.skip = 1
            return
        if tag not in TAGS:
            return
        a, keep = dict((k.lower(), v if v is not None else "") for k, v in attrs), []
        for k in sorted(ATTRS.get(tag, ())):
            if k in a:
                v = a[k]
                if k in ("colspan", "rowspan", "start", "width", "height") and not NUM_RE.match(v):
                    continue
                keep.append((k, v))
        if tag == "a":
            href = a.get("href", "").strip()
            sch = _scheme(href)
            keep = [(k, v) for k, v in keep if k != "href"]
            if href.startswith("#") and ID_RE.match(href[1:] or "-"):
                keep.append(("href", href))
            elif sch in ("http", "https", "mailto"):
                keep += [("href", href), ("target", "_blank"), ("rel", "noopener noreferrer")]
            else:  # javascript:, data:, relative paths to files the board does not serve, ...
                keep.append(("class", "nolink"))
                if href:
                    keep.append(("title", "link not followed: " + href[:200]))
        elif tag == "img":
            src = a.get("src", "").strip()
            if not (_scheme(src) == "https" or DATA_IMG_RE.match(src)):  # local files are never fetched
                alt = a.get("alt", "") or "image"
                self.out.append('<span class="noimg" title="not shown: local image">[' + html.escape(alt) + "]</span>")
                return
            keep = [(k, v) for k, v in keep if k != "src"] + [("src", src), ("loading", "lazy"),
                                                              ("referrerpolicy", "no-referrer")]
        elif tag == "input":
            if a.get("type", "").lower() != "checkbox":
                return
            keep = [("type", "checkbox"), ("disabled", "")] + ([("checked", "")] if "checked" in a else [])
        if "id" in a and ID_RE.match(a["id"]) and tag in ("h1", "h2", "h3", "h4", "h5", "h6", "a", "li", "sup", "div"):
            keep.append(("id", a["id"]))
        cls = [c for c in a.get("class", "").split() if c in CLASSES or (tag == "code" and LANG_RE.match(c))]
        if cls:
            keep.append(("class", " ".join(cls)))
        st = re.sub(r"\s+", "", a.get("style", "")).lower().rstrip(";")
        if tag in ("th", "td") and st in ("text-align:right", "text-align:center"):
            keep.append(("class", "al-r" if st.endswith("right") else "al-c"))
        self.out.append("<" + tag + "".join(" " + k + ("" if v == "" and k in ("disabled", "checked", "open")
                                                        else '="' + html.escape(v, quote=True) + '"')
                                            for k, v in keep) + ">")
        if tag not in VOID and not closed:
            self.stack.append(tag)
        elif tag not in VOID and closed:
            self.out.append("</" + tag + ">")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if self.skip:
            if tag in self.drop:
                self.skip -= 1
            return
        if tag in VOID or tag not in self.stack:
            return
        while self.stack:
            t = self.stack.pop()
            self.out.append("</" + t + ">")
            if t == tag:
                break

    def handle_data(self, data):
        if not self.skip:
            self.out.append(html.escape(data, quote=False))

    def close_all(self):
        self.close()
        while self.stack:
            self.out.append("</" + self.stack.pop() + ">")
        return "".join(self.out)


def sanitize(fragment):
    """Rebuild an HTML fragment from the allowlist only. Comments, processing instructions, doctype: gone."""
    p = _Clean()
    p.feed(fragment)
    out = p.close_all()
    if p.skip:  # an unclosed <script>/<style> ate the rest: keep it, as escaped text
        p = _Clean(drop=set())
        p.feed(fragment)
        out = p.close_all()
    return out


# ---------- the Markdown side ----------
FM_RE = re.compile(r"\A﻿?---[ \t]*\r?\n(.*?)\r?\n(?:---|\.\.\.)[ \t]*(?:\r?\n|\Z)", re.S)
FENCE_RE = re.compile(r"^(```|~~~)")
LIST_RE = re.compile(r"^( *)([-*+]|\d{1,9}[.)])[ \t]")


def front_matter(text):
    """(pairs, rest): a leading --- block read as simple key: value lines (never executed as YAML)."""
    m = FM_RE.match(text)
    if not m:
        return [], text
    pairs = []
    for line in m.group(1).splitlines():
        kv = re.match(r"^([A-Za-z0-9_][\w .-]{0,40}):(?:\s+(.*)|\s*)$", line)
        if kv and not line[:1].isspace():
            pairs.append([kv.group(1), (kv.group(2) or "").strip()])
        elif pairs and line.strip():
            item = line.strip()
            pairs[-1][1] = (pairs[-1][1] + (", " if pairs[-1][1] and item.startswith("- ") else " ") + item.lstrip("- ")).strip()
    if not pairs:
        return [], text
    return [(k, v.strip("'\"")) for k, v in pairs], text[m.end():]


def _widen_lists(text):
    """Python-Markdown nests lists at 4 spaces; most files written by sessions nest at 2. When a file nests at 2,
    double the indent of lines inside lists (fenced code at the margin untouched) so the nesting survives. And a
    list or table written straight under a paragraph (no blank line) is given the blank line Python-Markdown needs."""
    lines, fence, two = text.split("\n"), None, False
    for ln in lines:
        if FENCE_RE.match(ln):
            fence = None if fence else ln[:3]
        elif not fence:
            m = LIST_RE.match(ln)
            if m and len(m.group(1)) % 4 == 2:
                two = True
                break
    if two:
        lines = _double(lines)
    out, fence, prev = [], None, ""
    for ln in lines:  # a list or table straight under a paragraph line still starts a list or table (as on GitHub)
        if FENCE_RE.match(ln):
            fence = None if fence else ln[:3]
        elif not fence and prev.strip() and not prev[:1].isspace() and not LIST_RE.match(prev) and \
                ((LIST_RE.match(ln) and not ln[:1].isspace()) or (ln.startswith("|") and not prev.lstrip().startswith("|"))):
            out.append("")
        out.append(ln)
        prev = "" if fence else ln
    return "\n".join(out)


def _double(lines):
    out, fence, in_list = [], None, False
    for ln in lines:
        if fence or FENCE_RE.match(ln):
            if FENCE_RE.match(ln):
                fence = None if fence else ln[:3]
            out.append(ln)
            continue
        if LIST_RE.match(ln):
            in_list = True
        elif ln.strip() and not ln[:1].isspace():
            in_list = False
        if in_list and ln[:1] == " ":
            n = len(ln) - len(ln.lstrip(" "))
            ln = " " * (n * 2) + ln[n:]
        out.append(ln)
    return out


def _md():
    """A configured Markdown converter, or None when the package is missing."""
    try:
        import markdown
        from markdown.extensions import Extension
        from markdown.inlinepatterns import InlineProcessor, SimpleTagInlineProcessor
        from markdown.treeprocessors import Treeprocessor
        import xml.etree.ElementTree as etree
    except Exception:
        return None

    class BareURL(InlineProcessor):
        ANCESTOR_EXCLUDES = ("a",)  # not inside a link's text; registered after raw HTML so attributes stay whole

        def handleMatch(self, m, data):
            el = etree.Element("a")
            el.set("href", m.group(0))
            el.text = m.group(0)
            return el, m.start(0), m.end(0)

    class Tidy(Treeprocessor):
        """Task-list items become disabled checkboxes; tables get a scroll wrapper."""
        def run(self, root):
            for li in root.iter("li"):
                host = li
                if (li.text or "").strip() == "" and len(li) and li[0].tag == "p":
                    host = li[0]
                m = re.match(r"^\s*\[([ xX])\]\s+", host.text or "")
                if not m:
                    continue
                box = etree.Element("input")
                box.set("type", "checkbox")
                if m.group(1) != " ":
                    box.set("checked", "checked")
                box.tail = host.text[m.end():]
                host.text = ""
                host.insert(0, box)
                li.set("class", "task" + (" done" if m.group(1) != " " else ""))
            for parent in list(root.iter()):
                for i, child in enumerate(list(parent)):
                    if child.tag == "table":
                        wrap = etree.Element("div")
                        wrap.set("class", "tbl")
                        wrap.tail, child.tail = child.tail, None
                        parent.remove(child)
                        wrap.append(child)
                        parent.insert(i, wrap)

    class Board(Extension):
        def extendMarkdown(self, md):
            md.inlinePatterns.register(SimpleTagInlineProcessor(r"()~~(.+?)~~", "del"), "del", 175)
            md.inlinePatterns.register(BareURL(r"(?<![\w(\"'<=/\]])https?://[^\s<>()\[\]\"']*[^\s<>()\[\]\"'.,;:!?*_]", md),
                                       "bareurl", 85)
            md.treeprocessors.register(Tidy(md), "boardtidy", 1)

    return markdown.Markdown(extensions=["fenced_code", "tables", "sane_lists", "def_list", "toc", Board()],
                             extension_configs={"toc": {"permalink": False}}, output_format="html")


BRIDGE_CSS = """
:root[data-style=bridge]{--bg:#F8F1E7;--fg:#24170B;--fg2:#5B4767;--mut:#6B5878;--line:#C7B49C;--line2:#85708F;--soft:#F3E8D6;--code:#EDE1CF;
--accent:#1D5B8F;--brand:#8A4800;--mark:#F2C560;--h1:#1D5B8F;--h2:#9A3E0E;--h3:#6E3F78;--h4:#6E5000;--bar:#F29100;--bt:#1A0F05}
@media (prefers-color-scheme:dark){:root[data-style=bridge]:not([data-theme=light]){--bg:#000;--fg:#FFE6CC;--fg2:#C4B3D2;--mut:#A99BB8;--line:#3C2F48;--line2:#8F7FA0;
--soft:#120D18;--code:#1A1324;--accent:#99CCFF;--brand:#FF9900;--mark:#4A3600;--h1:#99CCFF;--h2:#FF9966;--h3:#CC99CC;--h4:#FFCC66;--bar:#FF9900;--bt:#000}}
:root[data-style=bridge][data-theme=dark]{--bg:#000;--fg:#FFE6CC;--fg2:#C4B3D2;--mut:#A99BB8;--line:#3C2F48;--line2:#8F7FA0;
--soft:#120D18;--code:#1A1324;--accent:#99CCFF;--brand:#FF9900;--mark:#4A3600;--h1:#99CCFF;--h2:#FF9966;--h3:#CC99CC;--h4:#FFCC66;--bar:#FF9900;--bt:#000}
[data-style=bridge] body{font-family:"Inter Tight","Nimbus Sans","Segoe UI",system-ui,sans-serif;border-top:10px solid var(--bar)}
[data-style=bridge] h1,[data-style=bridge] h2,[data-style=bridge] h3,[data-style=bridge] h4,[data-style=bridge] h5,[data-style=bridge] h6,[data-style=bridge] th{
font-family:Antonio,"Arial Narrow","Liberation Sans Narrow","Nimbus Sans Narrow","Roboto Condensed",sans-serif;font-stretch:condensed;text-transform:uppercase;letter-spacing:.04em;font-weight:700}
[data-style=bridge] h1{color:var(--h1);font-size:2.1em}
[data-style=bridge] h2{color:var(--h2);border-bottom:4px solid var(--bar);border-radius:0 0 4px 0}
[data-style=bridge] h3{color:var(--h3)}[data-style=bridge] h4{color:var(--h4)}
[data-style=bridge] blockquote{border-left:8px solid var(--h3);border-radius:0 16px 16px 0}
[data-style=bridge] pre{border:0;border-left:8px solid var(--bar);border-radius:0 14px 14px 0}
[data-style=bridge] :not(pre)>code{border-radius:3px}
[data-style=bridge] th{background:var(--bar);color:var(--bt)}
[data-style=bridge] .tbl,[data-style=bridge] details{border-radius:0 14px 14px 0}
[data-style=bridge] hr{border-top:4px solid var(--bar);border-radius:2px}
[data-style=bridge] mark{border-radius:2px}
@media (forced-colors:active){[data-style=bridge] body{border-top-color:CanvasText}}
"""


def _page(title, body, theme=None, style=None):
    th = (' data-theme="' + theme + '"' if theme in ("light", "dark") else "") + (' data-style="bridge"' if style == "bridge" else "")
    return ("<!doctype html>\n<html lang=\"en\"" + th + "><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            "<meta name=\"referrer\" content=\"no-referrer\"><meta name=\"color-scheme\" content=\"light dark\">"
            "<title>" + html.escape(title or "Shared file") + "</title><style>" + CSS + (BRIDGE_CSS if style == "bridge" else "") + "</style></head>"
            "<body><main>" + body + "</main></body></html>\n").encode("utf-8")


def render(text, title, theme=None, note="", plain=False, source=False, framed=False, style=None):
    """The whole page. plain=True (or no markdown package) shows the text escaped in a <pre>; source=True also
    leaves the front-matter as written (the viewer's "raw" mode). framed=True (the board's viewer) opens #links in
    a new tab: a jump inside the frame would add a history step the board's Back cannot see."""
    if isinstance(text, bytes):
        text = text.decode("utf-8", "replace")
    text = text.replace("\r\n", "\n").replace("\x00", "�")
    pairs, body = ([], text) if source else front_matter(text)
    fm = ""
    if pairs:
        fm = '<dl class="fm">' + "".join("<dt>" + html.escape(k) + "</dt><dd>" + (html.escape(v) or "&nbsp;") + "</dd>"
                                         for k, v in pairs[:30]) + "</dl>"
    md = None if plain else _md()
    if md is None:
        why = note or ("Shown as plain text: the Markdown formatter is not installed on @@HOST@@." if not plain else "")
        return _page(title, (('<p class="note">' + html.escape(why) + "</p>") if why else "") + fm +
                     '<pre class="raw">' + html.escape(body, quote=False) + "</pre>", theme, style)
    try:
        out = md.convert(_widen_lists(body))
    except Exception:  # a pathological file must not take the route down; show it as text
        return render(text, title, theme, "Shown as plain text: this file could not be formatted.", plain=True, style=style)
    out = sanitize(out)
    if framed:  # safe as plain text: sanitize() wrote every "<a" itself; text never holds a raw "<"
        out = out.replace('<a href="#', '<a target="_blank" rel="noopener noreferrer" href="#')
    return _page(title, (('<p class="note">' + html.escape(note) + "</p>") if note else "") + fm + out, theme, style)


def serve(data, title, theme=None, view="1", style=None):
    """What the board's route sends for ?view=1 (new tab), frame (the viewer) or src (as written): bytes in,
    page out. Formatting runs in a child process with a time limit, two at a time, so no file can stall the board;
    anything too big, too slow or too busy is shown as plain text with a note."""
    if view == "src":
        return render(data[:MAX_RENDER], title, theme, plain=True, source=True, style=style,
                      note="Over 512 KB: the first 512 KB. For the whole file, open a new tab." if len(data) > MAX_RENDER else "")
    if len(data) > MAX_RENDER:
        return render(data[:MAX_RENDER], title, theme, plain=True, style=style,
                      note="Too big to format (over 512 KB): the first 512 KB as plain text. For the whole file, switch to raw and open a new tab.")
    if not _SLOTS.acquire(timeout=RENDER_TIMEOUT):
        return render(data, title, theme, plain=True, style=style, note="Shown as plain text: @@HOST@@ is busy formatting other files.")
    try:
        r = subprocess.run([sys.executable, "-I", os.path.realpath(__file__), "--render", title, theme or "",
                            "1" if view == "frame" else "", style or ""], input=data, capture_output=True, timeout=RENDER_TIMEOUT)
        if r.returncode == 0 and r.stdout.startswith(b"<!doctype html>"):
            return r.stdout
    except (subprocess.TimeoutExpired, OSError):
        pass
    finally:
        _SLOTS.release()
    return render(data, title, theme, plain=True, style=style, note="Shown as plain text: this file took too long to format.")


if __name__ == "__main__" and sys.argv[1:2] == ["--render"]:
    _title, _theme, _framed, _style = (sys.argv[2:6] + ["", "", "", ""])[:4]
    sys.stdout.buffer.write(render(sys.stdin.buffer.read(), _title, _theme or None, framed=_framed == "1", style=_style or None))
