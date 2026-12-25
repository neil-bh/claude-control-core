#!/usr/bin/env python3
"""pack.py <render-dir> <dest-dir> [boss]: turn the Blender renders of tools/tower-art/build.py into the files the page
loads (server/bin/pwa/tower/): the four building pictures and the lift as WebP, the robot frames as one sheet, their
light pass as a second sheet (white, alpha = light, with a soft bloom, so the page can tint it per state), the parts
that wear the session's colour as a third (grey shading, alpha = where those parts show: the page multiplies a colour
into it and lays it over the robot) and one
tower.json holding every number the page needs. With the word `boss` after the two folders only the boss sheet is
packed (boss.webp, and its entry in the existing tower.json), so the building and robot files stay byte-identical;
with the word `robots` only the robot sheet, its light pass and its wear pass (and the robots entry in the existing tower.json)."""
import json, os, sys
from PIL import Image, ImageFilter, ImageChops

src, dst = sys.argv[1], sys.argv[2]
os.makedirs(dst, exist_ok=True)
COLS = 8
BOSS_ONLY = len(sys.argv) > 3 and sys.argv[3] == 'boss'
ROBOTS_ONLY = len(sys.argv) > 3 and sys.argv[3] == 'robots'


def light(path, size):
    """A light-pass render as white with a soft bloom in its alpha, for the page to tint per state."""
    m = Image.open(path).convert('L').point(lambda v: min(255, int(v * 1.25)))
    b1 = m.filter(ImageFilter.GaussianBlur(4)).point(lambda v: min(255, int(v * 0.85)))
    b2 = m.filter(ImageFilter.GaussianBlur(11)).point(lambda v: min(255, int(v * 0.6)))
    cell = Image.new('RGBA', size, (255, 255, 255, 0))
    cell.putalpha(ImageChops.lighter(m, ImageChops.lighter(b1, b2)))
    return cell


def pack_gemini(meta):
    G = json.load(open(os.path.join(src, 'gemini.json')))
    gw, gh = G['cell']
    n = len(G['frames'])
    size = (COLS * gw, ((n + COLS - 1) // COLS) * gh)
    body = Image.new('RGBA', size, (0, 0, 0, 0))
    glow = Image.new('RGBA', size, (255, 255, 255, 0))
    for i in range(n):
        at = ((i % COLS) * gw, (i // COLS) * gh)
        body.paste(Image.open(os.path.join(src, 'gb_%02d.png' % i)).convert('RGBA'), at)
        glow.paste(light(os.path.join(src, 'gm_%02d.png' % i), (gw, gh)), at)
    body.save(os.path.join(dst, 'gemini.webp'), 'WEBP', quality=92, method=6, exact=False)
    glow.save(os.path.join(dst, 'gemini-glow.webp'), 'WEBP', quality=80, method=6, alpha_quality=85)
    meta['gemini'] = {'cell': G['cell'], 'ppu': G['ppu'], 'anchor': G['anchor'], 'frames': G['frames'], 'cols': COLS, 'chest': G['chest']}


def pack_boss(meta):
    B = json.load(open(os.path.join(src, 'boss.json')))
    bw, bh = B['cell']
    bn = len(B['frames'])
    bcols = 8
    sheet = Image.new('RGBA', (bcols * bw, ((bn + bcols - 1) // bcols) * bh), (0, 0, 0, 0))
    for i in range(bn):
        sheet.paste(Image.open(os.path.join(src, 'bb_%02d.png' % i)).convert('RGBA'), ((i % bcols) * bw, (i // bcols) * bh))
    sheet.save(os.path.join(dst, 'boss.webp'), 'WEBP', quality=84, method=6, alpha_quality=90, exact=False)
    meta['boss'] = {'cell': B['cell'], 'ppu': B['ppu'], 'anchor': B['anchor'], 'frames': B['frames'], 'cols': bcols}


if len(sys.argv) > 3 and sys.argv[3] == 'gemini':
    meta = json.load(open(os.path.join(dst, 'tower.json')))
    pack_gemini(meta)
    json.dump(meta, open(os.path.join(dst, 'tower.json'), 'w'), separators=(',', ':'))
    for f in ('gemini.webp', 'gemini-glow.webp'):
        print('%8d  %s' % (os.path.getsize(os.path.join(dst, f)), f))
    sys.exit(0)
if BOSS_ONLY:
    meta = json.load(open(os.path.join(dst, 'tower.json')))
    pack_boss(meta)
    json.dump(meta, open(os.path.join(dst, 'tower.json'), 'w'), separators=(',', ':'))
    print('%8d  boss.webp' % os.path.getsize(os.path.join(dst, 'boss.webp')))
    sys.exit(0)
R = json.load(open(os.path.join(src, 'robots.json')))
cw, ch = R['cell']
n = len(R['frames'])
rows = (n + COLS - 1) // COLS
body = Image.new('RGBA', (COLS * cw, rows * ch), (0, 0, 0, 0))
glow = Image.new('RGBA', (COLS * cw, rows * ch), (255, 255, 255, 0))
wear = Image.new('RGBA', (COLS * cw, rows * ch), (0, 0, 0, 0))
for i in range(n):
    at = ((i % COLS) * cw, (i // COLS) * ch)
    body.paste(Image.open(os.path.join(src, 'rb_%02d.png' % i)).convert('RGBA'), at)
    m = Image.open(os.path.join(src, 'rm_%02d.png' % i)).convert('L')
    m = m.point(lambda v: min(255, int(v * 1.25)))
    b1 = m.filter(ImageFilter.GaussianBlur(4)).point(lambda v: min(255, int(v * 0.85)))
    b2 = m.filter(ImageFilter.GaussianBlur(11)).point(lambda v: min(255, int(v * 0.6)))
    a = ImageChops.lighter(m, ImageChops.lighter(b1, b2))
    cell = Image.new('RGBA', (cw, ch), (255, 255, 255, 0))
    cell.putalpha(a)
    glow.paste(cell, at)
    # the wear pass: the neutral render's brightness, shown only where the coloured parts are. The coverage is pushed up
    # a little so the baked teal does not show as a fringe, and never past the robot's own outline.
    ra = Image.open(os.path.join(src, 'ra_%02d.png' % i)).convert('RGBA')
    k = Image.open(os.path.join(src, 'rk_%02d.png' % i)).convert('L').point(lambda v: min(255, int(v * 1.7)))
    w = Image.merge('RGBA', [ra.convert('L')] * 3 + [ImageChops.darker(k, ra.getchannel('A'))])
    wear.paste(w, at)
body.save(os.path.join(dst, 'robots.webp'), 'WEBP', quality=92, method=6, exact=False)
glow.save(os.path.join(dst, 'robots-glow.webp'), 'WEBP', quality=80, method=6, alpha_quality=85)
wear.save(os.path.join(dst, 'robots-wear.webp'), 'WEBP', quality=88, method=6, alpha_quality=92)
meta = json.load(open(os.path.join(dst, 'tower.json'))) if ROBOTS_ONLY else {}
meta['robots'] = {'cell': R['cell'], 'ppu': R['ppu'], 'anchor': R['anchor'], 'frames': R['frames'], 'cols': COLS}
if ROBOTS_ONLY:
    json.dump(meta, open(os.path.join(dst, 'tower.json'), 'w'), separators=(',', ':'))
    for f in ('robots.webp', 'robots-glow.webp', 'robots-wear.webp'):
        print('%8d  %s' % (os.path.getsize(os.path.join(dst, f)), f))
    sys.exit(0)
for kind in ('wide', 'tall'):
    meta[kind] = json.load(open(os.path.join(src, 'tower_%s.json' % kind)))
    for theme in ('day', 'night'):
        im = Image.open(os.path.join(src, 'tower_%s_%s.png' % (kind, theme))).convert('RGBA')
        im.save(os.path.join(dst, 'tower-%s-%s.webp' % (kind, theme)), 'WEBP', quality=93, method=6, alpha_quality=95)
meta['lift'] = json.load(open(os.path.join(src, 'lift.json')))
Image.open(os.path.join(src, 'lift.png')).convert('RGBA').save(os.path.join(dst, 'lift.webp'), 'WEBP', quality=90, method=6)
pack_boss(meta)
pack_gemini(meta)
json.dump(meta, open(os.path.join(dst, 'tower.json'), 'w'), separators=(',', ':'))
tot = 0
for f in sorted(os.listdir(dst)):
    b = os.path.getsize(os.path.join(dst, f))
    tot += b
    print('%8d  %s' % (b, f))
print('%8d  total' % tot)
