#!/usr/bin/env python3
"""Design-token lint (0.138.0): the core colours live ONLY in board_tokens.css, and the literal font sizes in the Overview stylesheet
may not grow (move them onto the --t-* scale when you touch them, then lower FONT_SIZE_BASELINE)."""
import json
import os
import re

BIN = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "server", "bin")
FONT_SIZE_BASELINE = 107
CORE = ["bg", "panel", "panel2", "line", "line2", "fg", "fg2", "mut", "work", "need", "warn", "accent", "brand", "idle", "h1", "h2", "h3", "h4", "h5"]
fails = 0


def check(name, ok, extra=""):
    global fails
    print(("  PASS " if ok else "  FAIL ") + name + ("" if ok else "  " + extra))
    if not ok:
        fails += 1


def read(n):
    return open(os.path.join(BIN, n), encoding="utf-8").read()


for n in ["board_overview.css", "board_appbar.py", "board_auth_ui.py"]:
    s = "\n".join(l for l in read(n).split("\n") if "prefers-contrast" not in l and not l.startswith(" :root"))  # high-contrast overrides are allowed
    bad = [c for c in CORE if re.search(r"(?<![\w-])--" + c + r":\s*#", s)]
    check(n + ": no copy of the core colour tokens (they come from board_tokens.css)", not bad, str(bad))
t = read("board_tokens.css")
check("board_tokens.css defines every core token for light and dark", all(("--" + c + ":") in t for c in CORE) and t.count("--panel:") == 3)
ab = read("board_appbar.py")
check("the shared button set (board_appbar.py BASE_CSS) has primary, ghost, danger and the compact size", all(k in ab for k in [".btn.pri{", ".btn.ghost{", ".btn.dz{", ".btn.sm{"]))
# the Terminal (ttyd's own theme and the board's frame around it) comes from the dark tokens
dark = dict(re.findall(r"--([\w-]+):(#[0-9a-fA-F]{6})", re.search(r":root\[data-theme=dark\]\{([^}]*)\}", t).group(1)))


def mix(a, b, w):
    p, q = ([int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in (a, b))
    return "#" + "".join("%02x" % round(x + (y - x) * w) for x, y in zip(p, q))


base = {"black": dark["panel2"], "red": dark["need"], "green": dark["work"], "yellow": dark["warn"], "blue": dark["accent"],
        "magenta": dark["h3"], "cyan": mix(dark["work"], dark["accent"], .5), "white": dark["fg2"]}
want = dict(base, background=dark["bg"], foreground=dark["fg"], cursor=dark["accent"], cursorAccent=dark["bg"],
            selectionBackground=dark["line2"], brightBlack=dark["idle"], brightWhite=dark["fg"])
for k in ["red", "green", "yellow", "blue", "magenta", "cyan"]:  # the bright six: a quarter of the way to the text colour
    want["bright" + k.title()] = mix(base[k], dark["fg"], .25)
unit = open(os.path.join(BIN, "..", "..", "systemd", "claude-term.service"), encoding="utf-8").read()
m = re.search(r"-t 'theme=(\{[^']*\})'", unit)
check("the Terminal theme in claude-term.service is the dark tokens, all 16 colours", bool(m) and json.loads(m.group(1)) == want,
      "expected theme=" + json.dumps(want, separators=(",", ":")))
check("the Terminal font stack starts with the board's terminal face", "-t 'fontFamily=Board Mono, " in unit)
ctl = read("board_control.py")
check("the terminal window around the frame uses the terminal's background, not a stock grey",
      ".ctl-term iframe{flex:1;width:100%;border:0;background:" + dark["bg"] + ";" in ctl and "TBG='" + dark["bg"] + "'" in ctl
      and "--ctl-tbg,#2b2b2b" not in ctl and "--ctl-tbg,#1e1e1e" not in ctl)
# one icon source: these surfaces name their drawings in board_icons.py and hold none of their own
for f, mark in (("board_appbar.py", "ICONS = board_icons.elements(board_icons.APPBAR)"), ("board_files.py", "ICONS = board_icons.elements(board_icons.FILES_PAGE)"),
                ("board_secrets_client.js", "var IC = __ICONS__;"), ("board_secrets_client.js", "var RAILI = __RAIL__;"),
                ("board_next.py", "var NI=@IC_PALETTE@;"), ("board_menu.py", "var IC=@IC_MENU@;")):
    check(f + ": " + mark.split("=")[0].strip() + " comes from board_icons.py", mark in read(f))
fs = len(re.findall(r"font-size:\s*\d+(?:\.\d+)?px", read("board_overview.css")))
check("literal font sizes in board_overview.css do not grow (%d, limit %d)" % (fs, FONT_SIZE_BASELINE), fs <= FONT_SIZE_BASELINE)
print("ok: token lint (%d failing)" % fails)
raise SystemExit(1 if fails else 0)
