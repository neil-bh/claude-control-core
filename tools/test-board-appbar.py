#!/usr/bin/env python3
"""board_appbar (0.90.0): Files and Secrets share one page header. Offline: renders both pages and compares the markup
and the CSS rules that give the same height, type, version chip and 44 px touch targets."""
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "server", "bin"))
import board_appbar as ab
import board_files
import board_secrets_app

fails = 0


def check(name, ok):
    global fails
    print(("  PASS " if ok else "  FAIL ") + name)
    fails += 0 if ok else 1


def header(page):
    m = re.search(r'<header class="abar[^"]*".*?</header>', page, re.S)
    return m.group(0) if m else ""


files = header(board_files.PAGE.replace("__APPVER__", board_files.FILES_VERSION))
secrets = header(board_secrets_app.PAGE.replace("__SBAR__", board_secrets_app._BAR).replace("__APPVER__", board_secrets_app.SECRETS_VERSION))
check("both pages have the shared header", bool(files) and bool(secrets))
back = ab.ICONS["back"]
check("the back arrow is the same icon in both", back in files and back in secrets.replace("&quot;", '"'))
for name, h, v in (("Files", files, board_files.FILES_VERSION), ("Secrets", secrets, board_secrets_app.SECRETS_VERSION)):
    check(name + ": the title carries its own version as a chip", re.search(r'<span class="ab-ver"[^>]*>v%s</span>' % re.escape(v), h) is not None)
    check(name + ": every button has an accessible name", all('aria-label="' in b for b in re.findall(r"<button[^>]*>", h)))
check("Files keeps search, view and the 3-dots menu", all(i in files for i in ('id="fsearch"', 'id="fview"', 'id="fmore"', 'id="fq"')))
check("Files and Secrets each have one primary action", files.count("ab-pri") == 1 and secrets.count("ab-pri") == 1)
check("Secrets keeps help and New secret", 'id="helpbtn"' in secrets and 'id="newbtn"' in secrets)
check("the shared CSS makes every header button 44 x 44 and the bar 56 px",
      "width:44px;height:44px" in ab.CSS and "--ab-h:56px" in ab.CSS)
full = (board_files.PAGE, ab.page_css(board_secrets_app.PAGE))
check("the tokens, reset, shell and left rail are the shared ones, once, in both pages (no copy-paste, no placeholder left)",
      all(x.strip()[:60] in pg for pg in full for x in (ab.BASE_CSS, ab.SHELL_CSS, ab.RAIL_CSS))
      and not any(m in pg for pg in full for m in ("__BASE_CSS__", "__SHELL_CSS__", "__RAIL_CSS__"))
      and all(pg.count(":root{--bg:") == 1 and pg.count("width:256px") == 1 for pg in full))
check("the pages carry the shared CSS and none of the old per-app bar rules",
      ".abar{" in board_files.PAGE.replace("__APPBAR_CSS__", ab.CSS) and "\n.bar{" not in board_files.PAGE and "\n.bar{" not in board_secrets_app.PAGE)
js = board_secrets_app.client_js()
check("Secrets' script draws the shared back arrow, not its old chevron", "M15 5l-7 7 7 7" not in js and "M19 12H5.5" in js)
print("OK: app header" if not fails else "FAILED: %d" % fails)
sys.exit(1 if fails else 0)
