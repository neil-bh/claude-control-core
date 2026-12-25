#!/usr/bin/env python3
"""Proves the One Development assets (0.64.1; server/bin/board_intro.py): the badge is a true circle with transparent corners at every
served size in PNG and WebP, the masters are kept, the intro clip is small, short, square, H.264 and has NO audio track (so it cannot
sound, and the watermark corner of the 1280x720 source is cropped away), the poster exists, and every file is routed by the board."""
import os, re, subprocess, sys
HERE = os.path.dirname(os.path.realpath(__file__)); REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, "server", "bin"))
fails = 0
def check(name, ok, extra=""):
    global fails
    print(("  PASS " if ok else "  FAIL ") + name + ("" if ok or not extra else "  (" + str(extra) + ")"))
    fails += 0 if ok else 1
try:
    from PIL import Image
except ImportError:
    print("  SKIP intro assets: no PIL"); sys.exit(0)
PWA = os.path.join(REPO, "server", "bin", "pwa")
import board_intro
for n in board_intro.FILES:
    check("served file exists: " + n, os.path.getsize(os.path.join(PWA, n)) > 500)
for n in (32, 64, 128, 256):
    for e in ("png", "webp"):
        im = Image.open(os.path.join(PWA, f"one-development-{n}.{e}")); a = im.convert("RGBA")
        c = a.getpixel((n // 2, n // 2)); k = a.getpixel((0, 0)); k2 = a.getpixel((n - 1, n - 1)); e1 = a.getpixel((n // 2, 0))
        check(f"{n}px {e}: {n}x{n}, opaque centre, transparent corners", im.size == (n, n) and c[3] == 255 and k[3] == 0 and k2[3] == 0, (im.size, c, k))
im = Image.open(os.path.join(PWA, "one-development-512.webp")).convert("RGBA")
check("512px webp: 512x512, circular alpha", im.size == (512, 512) and im.getpixel((256, 256))[3] == 255 and im.getpixel((2, 2))[3] == 0)
# the circle is really round: the alpha edge is the same distance from the centre at the 4 sides (no vignette square left)
a = Image.open(os.path.join(PWA, "one-development-256.png")).convert("RGBA")
def edge(x0, y0, dx, dy):
    x, y, d = x0, y0, 0
    while 0 <= x < 256 and 0 <= y < 256 and a.getpixel((x, y))[3] < 128: x += dx; y += dy; d += 1
    return d
sides = [edge(0, 128, 1, 0), edge(255, 128, -1, 0), edge(128, 0, 0, 1), edge(128, 255, 0, -1)]
check("the badge is a centred circle (equal margin on all 4 sides)", max(sides) - min(sides) <= 2 and 2 <= sides[0] <= 8, sides)
check("a cropped master is kept in branding/one-development/", os.path.getsize(os.path.join(REPO, "branding/one-development/one-development-badge-master.png")) > 100000
      and os.path.getsize(os.path.join(REPO, "branding/one-development/one-development-intro-master.mp4")) > 10000)
p = Image.open(os.path.join(PWA, "one-development-poster.webp"))
check("poster: square WebP", p.size[0] == p.size[1] and p.format == "WEBP", p.size)
mp4 = os.path.join(PWA, "one-development-intro.mp4")
check("clip is small (<= 1.5 MB)", os.path.getsize(mp4) <= 1.5 * 1048576, os.path.getsize(mp4))
total = sum(os.path.getsize(os.path.join(PWA, n)) for n in board_intro.FILES)
check("all served One Development files together <= 1.0 MB", total <= 1048576, total)
try:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,codec_name,width,height,duration", "-of", "csv=p=0", mp4], capture_output=True, text=True).stdout
except OSError:
    out = None
if out is None:
    print("  SKIP clip probe: no ffprobe")
else:
    lines = [l for l in out.splitlines() if l.strip()]
    check("clip: one H.264 video stream and no audio", len(lines) == 1 and lines[0].startswith("h264,") and "audio" not in out, lines)
    nums = re.findall(r"[\d.]+", lines[0]) if lines else []
    w, h = (int(nums[1]), int(nums[2])) if len(nums) >= 3 else (0, 0)
    check("clip: square (the 1280x720 source's watermark corner is cropped away)", w == h and 200 <= w <= 720, (w, h))
    dur = float(re.findall(r"[\d.]+\.[\d]+", lines[0])[-1]) if lines else 99
    check("clip: at most 3 seconds", dur <= 3.0, dur)
s = board_intro.intro_html(True)
check("intro: video made muted, playsinline, no loop, aria-hidden; plays once", all(t in s for t in ("v.muted=true", "'playsinline'", "v.loop=false", "'aria-hidden','true'")) and "loop=true" not in s)
check("intro: still carries alt text; clip is owner only", 'alt="One Development"' in s and 'data-owner="1"' in s and 'data-owner="0"' in board_intro.intro_html(False))
print("OK" if not fails else "FAIL: %d" % fails); sys.exit(1 if fails else 0)
