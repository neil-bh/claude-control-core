"""Every line-icon drawing of Claude Control, in one place: the app headers (board_appbar.py), Files (board_files.py),
Secrets (board_secrets_client.js), the command palette and its layer (board_next.py) and the side menu (board_menu.py)
each name the ones they use here and hold no path data of their own, so a change reaches every surface that shows it.
All on a 24px grid. A value starting with '<' is SVG markup with its own paint; otherwise it is one path's `d`.
Where two surfaces draw the same idea differently, both drawings are kept under their own names.
The JS strings carry @IC_*@ marks and pass through apply().
Not here: the Overview's two-tone status set (board_overview.js IC), which is built from its own geometry helpers."""
import json

# OPEN a project's session: an open folder
OPEN = ("M3 18V6.500a1.500 1.500 0 0 1 1.500-1.500h4l2 2.200h6.500A1.500 1.500 0 0 1 18.500 8.700V10"
        "M3.500 18.500l2.300-7.200a1.500 1.500 0 0 1 1.400-1H20.500a1 1 0 0 1 .95 1.300L19.300 18a1.500 1.500 0 0 1-1.400 1H3.500z")
# NEW project: a tinted terminal with the yellow "new" asterisk on its bottom-right corner
NEWTERM = ('<rect x="2" y="4" width="18" height="14.5" rx="2.6" fill="currentColor" fill-opacity=".22"/>'
           '<path d="M5.8 9l3 2.4-3 2.4M11 14h4.4"/>'
           '<g stroke="#f7b500" stroke-width="2.7" fill="none"><path d="M18.6 13.4v8M15.14 15.4l6.92 4M22.06 15.4l-6.92 4"/></g>')
# FILES, outline form for the menus (the header chip draws the solid form, board_overview.js IC.files)
FILES = ("M8.200 7V5.200a1.700 1.700 0 0 1 1.700-1.700h6.100l4 4v9.300a1.700 1.700 0 0 1-1.700 1.700H17"
         "M4 8.800a1.700 1.700 0 0 1 1.700-1.700h5.800L16 11.600v8.700a1.700 1.700 0 0 1-1.700 1.700H5.700A1.700 1.700 0 0 1 4 20.300z"
         "M11.500 7.100v4.500H16M7.500 15.600h5M7.500 18.600h3")


G = {
    "all": 'M4 7.5l3 3 5-5.5M4 15.5l3 3 5-5.5M15 8h5M15 16h5',
    "app": 'M4 7.5l8-4 8 4v9l-8 4-8-4zM4 7.5l8 4 8-4M12 11.5v9',
    "arrow_up": 'M12 19V5M6 11l6-6 6 6',
    "audio": 'M9 18V5.5l10-2V16M9 18a2.5 2.5 0 1 1-5 0a2.5 2.5 0 0 1 5 0zM19 16a2.5 2.5 0 1 1-5 0a2.5 2.5 0 0 1 5 0z',
    "back": 'M19 12H5.5M11 5.5L4.5 12l6.5 6.5',
    "back_chevron": 'M15 5.5L8.5 12l6.5 6.5',
    "bell": 'M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 2h-15zM10 20.5a2 2 0 0 0 4 0',
    "bell_flat": 'M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 2h-15zM10 20.5h4',
    "burst": 'M12 3v4.5M12 16.5V21M3 12h4.5M16.5 12H21M5.6 5.6l3 3M15.4 15.4l3 3M18.4 5.6l-3 3M8.6 15.4l-3 3',
    "buzz": 'M8 4h8v16H8zM4.5 9v6M19.5 9v6',
    "camera": 'M3.5 8h3.5l2-2.5h6L17 8h3.5v11h-17zM12 16.5a3.5 3.5 0 1 0 0-7a3.5 3.5 0 0 0 0 7z',
    "cc": ('<path d="M12 2.5v4M12 17.5v4M2.5 12h4M17.5 12h4M5.3 5.3l2.8 2.8M15.9 15.9l2.8 2.8M18.7 5.3l-2.8 2.8M8.1 15.9l-2.'
        '8 2.8"/><circle cx="12" cy="12" r="2.4" fill="currentColor" stroke="none"/>'),
    "cc_ring": ('M12 1.7v4.5M12 17.8v4.5M1.7 12h4.5M17.8 12h4.5M5.5 5.5l2.5 2.5M16 16l2.5 2.5M18.5 5.5L16 8M8 16l-2.5 2.5M12 9.5a'
        '2.5 2.5 0 1 0 0 5a2.5 2.5 0 0 0 0-5z'),
    "check": 'M5 12.5l4.5 4.5L19 7.5',
    "chev": 'M9.5 5.5l6.5 6.5-6.5 6.5',
    "clock": 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zm0 4v5l3 2',
    "server": 'M3.5 5h17v11h-17zM8.5 20h7M12 16v4',
    "dl": 'M12 4.5v11M7.5 11l4.5 4.5 4.5-4.5M4.5 19.5h15',
    "doc": 'M6.5 3.5h7.5l4.5 4.5v12.5h-12zM14 3.5V8h4.5M9 12.5h6.5M9 16h6.5',
    "down_bar": 'M12 4v12m0 0l-5-5m5 5l5-5M5 20h14',
    "edit": 'M4.5 19.5l4-1 10.2-10.2a2.1 2.1 0 0 0-3-3L5.5 15.5zM14 7l3 3',
    "ext": 'M13.5 4.5h6v6M19.5 4.5L11 13M17.5 14v5.5h-13v-13H10',
    "eye": 'M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12zm10 3a3 3 0 1 0 0-6 3 3 0 0 0 0 6z',
    "file": 'M6.5 3.5h7.5l4.5 4.5v12.5h-12zM14 3.5V8h4.5',
    "focus": ('M4 9V6a2 2 0 0 1 2-2h3M15 4h3a2 2 0 0 1 2 2v3M20 15v3a2 2 0 0 1-2 2h-3M9 20H6a2 2 0 0 1-2-2v-3M9.5 12a2.5 2.5 0 '
        '1 0 5 0a2.5 2.5 0 0 0-5 0'),
    "gone": 'M12 21a9 9 0 1 0 0-18a9 9 0 0 0 0 18zM5.6 5.6l12.8 12.8',
    "grid": 'M4.5 4.5h6v6h-6zM13.5 4.5h6v6h-6zM4.5 13.5h6v6h-6zM13.5 13.5h6v6h-6z',
    "hand": ('M8 12.5V6.2a1.4 1.4 0 0 1 2.8 0V11M10.8 10.5V4.8a1.4 1.4 0 0 1 2.8 0v5.7M13.6 10.5V6a1.4 1.4 0 0 1 2.8 0v6.5M16.'
        '4 11.5V9a1.3 1.3 0 0 1 2.6 0v5.5c0 3.6-2.4 6-6 6-2.6 0-4.200-1.200-5.400-3.300L5.300 13.200a1.400 1.400 0 0 1 2.'
        '400-1.400l.900 1.500'),
    "help": 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM9.6 9.4a2.5 2.5 0 1 1 3.6 2.2c-.8.5-1.2 1-1.2 1.9m0 2.5v.01',
    "help_ring": 'M12 3.5a8.5 8.5 0 1 0 0 17a8.5 8.5 0 0 0 0-17zM9.6 9.6a2.5 2.5 0 1 1 3.4 2.3c-.7.3-1 .8-1 1.5v.6M12 16.8h.01',
    "help_ring_b": 'M12 3.5a8.5 8.5 0 1 0 0 17a8.5 8.5 0 0 0 0-17zM9.8 9.6a2.3 2.3 0 1 1 3.4 2c-.8.5-1.2 1-1.2 1.9M12 16.6h.1',
    "home": 'M4 11l8-6.5 8 6.5M6.5 9.5V19h11V9.5',
    "image": 'M4.5 5h15v14h-15zM4.5 15.5l4-4 3.5 3.5 2.5-2.5 5 5M15.5 9h.01',
    "info": 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zm0 8v5m0-8.5v.01',
    "info_ring": 'M12 3.5a8.5 8.5 0 1 0 0 17a8.5 8.5 0 0 0 0-17zM12 11v5.5M12 7.8h.01',
    "kbd": 'M3.5 7h17v10h-17zM7 10.5h.01M10.5 10.5h.01M14 10.5h.01M17 10.5h.01M8 14h8',
    "keys": ('M4 6.5h16a1.5 1.5 0 0 1 1.5 1.5v8a1.5 1.5 0 0 1-1.5 1.5H4A1.5 1.5 0 0 1 2.5 16V8A1.5 1.5 0 0 1 4 6.5zM6.5 10h.1M'
        '10 10h.1M13.5 10h.1M17 10h.1M7.5 14h9'),
    "link": 'M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1',
    "list": '<path d="M9 6.5h11M9 12h11M9 17.5h11M4.5 6.5h.01M4.5 12h.01M4.5 17.5h.01" stroke-width="2"/>',
    "list_rows": 'M8.5 6.5h11M8.5 12h11M8.5 17.5h11M4.6 6.5h.1M4.6 12h.1M4.6 17.5h.1',
    "lock": 'M6 10.5h12v9.5H6zM8.5 10.5V8a3.5 3.5 0 0 1 7 0v2.5M12 14.5v2',
    "lock_solid": ('M12 2a5 5 0 0 0-5 5v3H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-8a2 2 0 0 0-2-2h-1V7a5 5 0 0 0-5-5zm-3 8'
        'V7a3 3 0 1 1 6 0v3H9z'),
    "menu": 'M4 6.5h16M4 12h16M4 17.5h16',
    "mic": 'M12 3a3 3 0 0 0-3 3v5a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM5.5 11a6.5 6.5 0 0 0 13 0M12 17.5v3.5M8.5 21h7',
    "more": '<path stroke-width="3" d="M12 5.5h.01M12 12h.01M12 18.5h.01"/>',
    "msg": 'M5 5h14a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-6l-4.500 3.500V17H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2z',
    "next": 'M9.5 5.5L16 12l-6.5 6.5',
    "once": 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM10 9.8L12.4 8v8',
    "open": 'M13.5 4.5h6v6M19.5 4.5l-8 8M18 14v5.5H4.5V6H10',
    "openf": OPEN,
    "orbit": ('M12 9.2a2.8 2.8 0 1 0 0 5.6a2.8 2.8 0 0 0 0-5.6zM3.5 12c0-2.2 3.8-4 8.5-4s8.5 1.8 8.5 4-3.8 4-8.5 4-8.5-1.8-8.5-'
        '4z'),
    "orbit_moon": ('M12 9.2a2.8 2.8 0 1 0 0 5.6a2.8 2.8 0 0 0 0-5.6zM3.5 12c0-2.2 3.8-4 8.5-4s8.5 1.8 8.5 4-3.8 4-8.5 4-8.5-1.8-8.5-'
        '4zM19.5 6.2h.1'),
    "page": 'M3.5 5h17v14h-17zM3.5 9h17M6.5 7h.01M9 7h.01',
    "paste": 'M8.5 4h7v3h-7zM8.5 5.5H5.5v15h13v-15h-3',
    "pause": '<path d="M8.5 5.5v13M15.5 5.5v13" stroke-width="2.2"/>',
    "pin": 'M9.5 3.5h5l-.8 5.2 3.3 3v2.3H7v-2.3l3.3-3zM12 14v6.5',
    "play": 'M7.5 5l11 7-11 7z',
    "plus": 'M12 5v14M5 12h14',
    "power": 'M12 3.5v8M7.2 6.6a7 7 0 1 0 9.6 0',
    "prev": 'M14.5 5.5L8 12l6.5 6.5',
    "question": 'M12 21a9 9 0 1 0 0-18a9 9 0 0 0 0 18zM9.6 9.3a2.5 2.5 0 1 1 3.4 2.3c-.6.3-1 .8-1 1.5v.4M12 16.8h.01',
    "reload": 'M19.5 12a7.500 7.500 0 1 1-2.200-5.300M19.500 4.500v4h-4',
    "retry": 'M19.5 12a7.5 7.5 0 1 1-2.2-5.3M19.5 4.5v4.5H15',
    "search": 'M10.8 4.2a6.6 6.6 0 1 0 0 13.2a6.6 6.6 0 0 0 0-13.2zM15.6 15.6l4.6 4.6',
    "send": 'M4.5 12L20 4.5l-5.5 15.5-3-6.5zM11.5 13.5L20 4.5',
    "send_wedge": 'M4.5 12L20 4.5 16 20l-4-6.5zM12 13.5L20 4.5',
    "set": 'M4 7h9M17 7h3M4 17h3M11 17h9M15 5v4M9 15v4',
    "share": 'M5 5h14v14H5zM8.5 9.5h7M8.5 13h4',
    "size": 'M4 18l4.5-12L13 18M5.6 14h5.8M15 18l3-8 3 8M15.9 15.6h4.2',
    "size_wide": 'M4 18l4.500-11 4.500 11M5.600 14.500h5.800M15 18l2.800-7 2.800 7M16 15.800h3.600',
    "sound": 'M4 9.5h3.5L12 5.5v13l-4.5-4H4zM15.5 9a4 4 0 0 1 0 6M18 6.5a7.5 7.5 0 0 1 0 11',
    "spk": 'M4 9.5h3.5L12.5 5v14l-5-4.5H4zM16 9a4.2 4.2 0 0 1 0 6M18.6 6.4a8 8 0 0 1 0 11.2',
    "stars": ('M12 3.5l1.9 5.1 5.1 1.9-5.1 1.9L12 17.5l-1.9-5.1L5 10.5l5.1-1.9zM18.5 15.5l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-'
        '.8 2.2-.8z'),
    "stop": 'M7 7h10v10H7z',
    "term": 'M4.5 4.5h15a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2h-15a2 2 0 0 1-2-2v-11a2 2 0 0 1 2-2zM6.6 9.6l3 2.4-3 2.4M12 14.6h5',
    "theme": 'M12 3.5a8.5 8.5 0 1 0 0 17zM12 3.5a8.5 8.5 0 0 1 0 17',
    "time_ring": 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7.5V12l3 2',
    "time": 'M4 6.5h9M4 12h16M4 17.5h6M17 6.5h3M14 17.5h6',
    "trash": 'M4.5 7h15M9.5 7V4.5h5V7M6.5 7l1 12.5h9l1-12.5M10 11v5M14 11v5',
    "up_bar": 'M12 20V8m0 0l-5 5m5-5l5 5M5 4h14',
    "upload": 'M12 15.5v-11M7.5 9L12 4.5 16.5 9M4.5 19.5h15',
    "video": 'M3.5 6.5h11.5v11H3.5zM15 10.5l5.5-3v9l-5.5-3',
    "x": 'M6 6l12 12M18 6L6 18',
    "x_small": 'M6.5 6.5l11 11M17.5 6.5l-11 11',
}

# which drawings each surface uses: "name", or "name-the-surface-uses:name-here"
APPBAR = "back grid help more plus search x"
FILES_PAGE = "all app audio back camera cc check server dl doc edit file gone grid image link list lock more open page paste pause pin play plus question retry search send spark:burst trash up:upload video x"
SECRETS = "check clock down:down_bar eye info lock:lock_solid once trash up:up_bar"
PALETTE = "bell focus hand home key:help_ring_b keys list:list_rows mic msg next openf orbit:orbit_moon plus power prev reload search send:send_wedge share size:size_wide spk stop term theme time x"
MENU = "back:back_chevron bell:bell_flat buzz cc:cc_ring chev ext info:info_ring kbd key:help_ring menu orbit set size sound spark:stars theme x:x_small"

SECRETS_RAIL = "you:lock send:arrow_up act:time_ring"


def pick(spec):
    """{the surface's name: the drawing} for one of the lists above."""
    return {p.partition(":")[0]: G[p.partition(":")[2] or p] for p in spec.split()}


def elements(spec):
    """The same as <path> markup, for a surface whose <svg> wrapper carries the paint."""
    return {k: v if v.startswith("<") else '<path d="%s"/>' % v for k, v in pick(spec).items()}


def painted(spec):
    """Secrets: each path carries its own stroke (its <svg> only sets the size); the lock is a filled shape."""
    own = {"check": ("2.2", True, True), "eye": ("2", False, True), "info": ("2", True, False)}  # (stroke width, round caps, round joins) where not 2, round, round
    out = {}
    for k, d in pick(spec).items():
        if k == "lock":
            out[k] = '<path d="%s"/>' % d
            continue
        w, cap, join = own.get(k, ("2", True, True))
        out[k] = ('<path d="%s" fill="none" stroke="currentColor" stroke-width="%s"' % (d, w)
                  + (' stroke-linecap="round"' if cap else "") + (' stroke-linejoin="round"' if join else "") + "/>")
    return out


def apply(text):
    for mark, glyph in (("@IC_OPEN@", OPEN), ("@IC_NEWTERM@", NEWTERM), ("@IC_FILES@", FILES), ("@IC_LOCK@", G["lock_solid"])):
        text = text.replace(mark, glyph)
    for mark, spec in (("@IC_PALETTE@", PALETTE), ("@IC_MENU@", MENU)):
        if mark in text:
            text = text.replace(mark, json.dumps(pick(spec), separators=(",", ":")))
    return text
