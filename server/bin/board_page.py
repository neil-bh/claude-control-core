"""The owner's Overview page: HTML head, stylesheet (board_overview.css), markup and script (board_overview.js) as four sections, joined into PAGE.

PAGE keeps its placeholders (__NOSCRIPT__, __FALLBACK__, __VER__, __BOOT__) for board.render_html; the next layer's
styles and scripts (board_next, board_menu, board_motion, board_tower, board_wall) are substituted in here, once, at import."""
import os
import board_next  # the layer over the page: command palette, shortcuts, focus mode, phone bar, toasts
import board_menu  # the menu: the drawer behind the header's three-line button; View and About for everyone
import board_motion  # the motion layer: working sheen, panel and menu easing, press feedback
import board_tower  # the Tower map style (a Blender-rendered building, a room per state)
import board_themes  # the two styles (Default, Bridge): the early head script and the stylesheet registry
import board_wall  # /wall (the Orbits on a screen of its own) and the Pop out button


def _read(name):
    with open(os.path.join(os.path.dirname(os.path.realpath(__file__)), name), encoding="utf-8", newline="") as f:
        return f.read()


# ---- head: doctype, meta, the head scripts, and the opening <style>
HEAD = r"""<!doctype html><html lang="en"><head><meta charset="utf-8">__NOSCRIPT__
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover,interactive-widget=resizes-content"><meta name="color-scheme" content="dark light">
<title>Claude Control</title>
<link rel="manifest" href="/manifest.webmanifest"><meta name="theme-color" content="#0b0e17"><meta name="mobile-web-app-capable" content="yes"><link rel="apple-touch-icon" sizes="180x180" href="/pwa/icon-180.png">
<link rel="icon" type="image/png" sizes="32x32" href="/pwa/icon-32.png"><link rel="icon" type="image/png" sizes="16x16" href="/pwa/icon-16.png">
<link rel="icon" type="image/svg+xml" href="/pwa/favicon.svg">
<script>/* Board text size on a touch screen (the owner, 16 Nov): the page is laid out at the chosen scale, so everything
   reflows bigger and nothing runs off the edge. The browser's own pinch-zoom is turned off (it magnified the page
   past the screen edges); a two-finger pinch sets this scale instead. A laptop keeps its browser's Ctrl +/-. */
window.boardZoom=function(z){var d=document.documentElement,m=document.querySelector('meta[name=viewport]');
  if(!(window.matchMedia&&matchMedia('(pointer:coarse)').matches)||!m)return 1;
  z=Math.round(Math.max(.8,Math.min(2,+z||1))*20)/20;
  m.setAttribute('content','initial-scale='+z+',minimum-scale='+z+',viewport-fit=cover,interactive-widget=resizes-content');
  d.style.setProperty('--bz',z);return z};
/* every device starts at 100% (0.138.0: the old phone default of 140% laid the page out at 278 px and clipped it). Anyone who wants bigger text sets it once (pinch, or Text size in the menu) and it is kept on that device. */
window.boardZoomDefault=1;
(function(){var z=boardZoomDefault;try{z=+localStorage.getItem('board-zoom')||boardZoomDefault}catch(e){}boardZoom(z)})();
(function(){var d=document.documentElement;d.classList.add('js');try{var u=new URLSearchParams(location.search);d.classList.add(u.get('p')||u.get('g')?'dv':'ov');if(u.get('p')&&u.get('p').indexOf(',')<0&&!u.get('g'))d.classList.add('solo');var q=u.get('theme')||localStorage.getItem('board-theme');if(q==='dark'||q==='light')d.dataset.theme=q}catch(e){d.classList.add('ov')}})()</script>
__STYLE_JS__<style>"""

# ---- stylesheet (board_overview.css)
CSS = _read("board_tokens.css") + _read("board_overview.css")

# ---- markup: the end of <style>, the header and the page's own elements, and the opening <script>
MARKUP = r"""__NEXT_CSS__</style></head><body>
<a class="skip" href="#main">Skip to main content</a>
<div id="fallback">__FALLBACK__</div>
<div id="app">
<div id="err"></div>
<header>
  <button class="chip menubtn" id="menubtn" type="button" aria-label="Menu" aria-haspopup="dialog" aria-expanded="false" aria-controls="menud" title="Menu: apps, view, tools and about"><svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 6.5h16M4 12h16M4 17.5h16"/></svg></button>
  <div class="brand"><a id="home" href="./" title="Claude Control: all sessions"><span class="beat" id="beat"><svg class="rays" viewBox="0 0 24 24" width="26" height="26" aria-hidden="true" fill="none" stroke-linecap="round"><path class="rl" d="M12 1.7v4.5M12 17.8v4.5M1.7 12h4.5M17.8 12h4.5"/><path class="rs" d="M5.5 5.5l2.5 2.5M16 16l2.5 2.5M18.5 5.5L16 8M8 16l-2.5 2.5"/></svg><svg class="halo" viewBox="0 0 24 24" width="26" height="26" aria-hidden="true"><circle cx="12" cy="12" r="3.2"/></svg><svg class="core" viewBox="0 0 24 24" width="26" height="26" aria-hidden="true"><circle cx="12" cy="12" r="3.2"/></svg></span><span class="bt"><span class="bn"><b>Claude</b> Control</span><span class="ver" title="baseline version · commit (+ = uncommitted changes)">__VER__</span></span></a></div>
  <div class="pgt" id="pgn" role="status"></div>
  <span class="chip" id="link">connecting…</span>
  <span class="chip demo" id="demo" hidden>DEMO<span class="hide-s hide-m"> · synthetic data</span></span>
  <span class="spacer"></span>
  <span class="slot" id="slot-header" data-slot="header-actions"></span><!-- reserved: New project / Ad-hoc buttons -->
  <a class="chip shbtn" id="sharesbtn" href="/files/" hidden title="Files: what sessions handed you, and what you sent @@HOST@@" aria-label="Files"><i data-ic="files" data-c="fg"></i><span class="shl">Files</span><b id="sharesn" hidden></b></a>
  <span class="chip hide-m" id="power" hidden></span>
  <span class="chip num" id="clock"></span>
  <span id="me" hidden title="You" role="img" aria-label="You"></span>
</header>
<div class="pgrow" id="pgrow" aria-hidden="true"></div>
<div class="crumb dvonly" id="crumb"><span id="crumbl"></span><span class="spacer"></span><span id="crumbr"></span></div>
<section class="kpis" aria-label="Summary">
  <div class="tile" id="k-needs"><div class="l" data-s="Needs"><i data-ic="need" data-c="need"></i>Needs input</div><div class="v num">0</div><div class="s">waiting on you</div></div>
  <div class="tile" id="k-working"><div class="l" data-s="Working"><i data-ic="cog" data-c="work"></i>Working</div><div class="v num">0</div><div class="s">sessions mid-turn</div></div>
  <div class="tile" id="k-idle"><div class="l" data-s="Idle"><i data-ic="zz" data-c="idle"></i>Idle</div><div class="v num">0</div><div class="s">ready for a request</div></div>
  <div class="tile k2" id="k-helpers"><div class="l" data-s="Helpers"><i data-ic="drone" data-c="h2"></i>Helpers</div><div class="v num">0</div><div class="s" id="k-helpers-s">subagents running now</div></div>
  <div class="tile k2" id="k-out"><div class="l" data-s="Output"><i data-ic="bolt" data-c="accent"></i>Output today</div><div class="v num">0</div><div class="s">tokens since midnight</div></div>
  <div class="tile k2" id="k-fh"></div>
  <div class="tile k2" id="k-sd"></div>
  <div class="tile k2" id="k-gm" hidden></div>
  <div class="tile k2" id="k-cu" hidden></div>
</section>
<nav class="tabs" aria-label="Overview panels"><button type="button" data-tab="now">Sessions</button><button type="button" data-tab="sky">Sessions map</button><button type="button" data-tab="tl">Timeline</button></nav>
<div class="dvtop dvonly"><section class="metas" id="metas" aria-label="Project facts"></section>
<section class="cards" id="cards" aria-label="Sessions"></section></div>
<main id="main" data-tab="now" tabindex="-1">
  <div class="colL">
    <section class="panel" id="p-sky"><div class="ph"><h2 id="skyh">Orbits</h2><span class="hint" id="skyhint" hidden></span>
      <button class="chip" id="keybtn" type="button" title="What every figure, colour and symbol means" style="margin-left:auto"><i data-ic="question" data-c="brand"></i>key</button>
      <div class="seg" role="group" aria-label="How sessions are drawn" style="margin-left:0"><button type="button" data-sky="orbits">Orbits</button><button type="button" data-sky="office">Office</button><button type="button" data-sky="tower">Tower</button></div>
      <button class="chip wpop" id="wallpop" type="button" aria-label="Pop out the Orbits view into its own window" title="Pop out into its own window (for a second screen or a TV)"></button></div>
      <div class="pb" id="skyb"><canvas id="sky" role="img" aria-label="Orbits of live sessions; the same information is in the session list"></canvas></div></section>
    <section class="panel" id="p-tl"><div class="ph"><h2 id="tlh">Last 6 hours</h2><span class="hint hide-m">bar = working · red = waiting on you · thin = helpers · strip = output tokens per 5 min</span>
      <button class="chip" id="morebtn" type="button" title="Show the 24 h token and context charts below (the page then scrolls)">24 h charts</button><div class="seg" role="group" aria-label="Timeline range"><button type="button" data-z="1">1h</button><button type="button" data-z="6">6h</button><button type="button" data-z="24">24h</button></div></div>
      <div class="pb" id="tlb"><div id="tl"></div></div></section>
  </div>
  <div class="colR">
    <section class="panel ovonly" id="p-list"><div class="ph"><h2>Sessions</h2><span class="hint" id="listhint"></span><span class="selbar" id="selbar"></span><button class="chip wpop" id="listpop" type="button" data-wall="sessions" aria-label="Pop out the Sessions list into its own window" title="Pop out into its own window (read-only, for a second screen or a TV)"></button></div><div class="pb" id="listb"></div></section>
    <section class="panel" id="p-feed"><div class="ph"><h2>Live feed</h2><span class="hint" id="feedhint"></span><button class="chip wpop" id="feedpop" type="button" data-wall="feed" aria-label="Pop out the Live feed into its own window" title="Pop out into its own window (read-only, for a second screen or a TV)"></button></div><div class="pb" id="feedb"><ul id="feed"></ul></div></section>
  </div>
</main>
<div class="selact" id="selact" hidden></div>
<section class="slot dvonly" id="slot-detail" data-slot="detail-actions"></section><!-- reserved: prompt box / terminal for this view -->
<section class="panel dvonly" id="p-charts"><div class="ph"><h2>Tokens and context, last 24 hours</h2><span class="hint">from each session's transcript</span></div><div id="charts"></div></section>
<section class="panel dvonly" id="p-runs"><div class="ph"><h2>Helpers</h2><span class="hint" id="runshint">running now, then finished runs, newest first</span></div><div class="tw" id="runs"></div></section>
<footer class="dvonly"><svg class="tm on" viewBox="0 0 12 12" aria-hidden="true"><path d="M6 .75L11.25 6 6 11.25.75 6z" fill="currentColor" fill-opacity="1" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/></svg>uses the project template, <svg class="tm" viewBox="0 0 12 12" aria-hidden="true"><path d="M6 .75L11.25 6 6 11.25.75 6z" fill="currentColor" fill-opacity=".16" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/></svg>not on it yet · times are Europe/London · token figures are counts from transcripts, not money · context is in tokens: amber from 150k (compact at the next break), red from 300k (checkpoint now), the bright tick is where auto-compact fires</footer>
</div>
<div id="tip" role="tooltip"></div>
<div id="legend" hidden><div class="lgb" role="dialog" aria-label="Key to Claude Control"></div></div>
<div id="instcard" hidden><img class="instmark" src="/pwa/icon-96.png" width="36" height="36" alt=""><div><b>Install Claude Control</b><span>Its own window, plus a shortcut on this device</span></div><span class="sp"></span><button class="chip" id="instno" type="button">Not now</button><button class="chip" id="instyes" type="button" style="border-color:var(--brand);color:var(--brand)">Install</button></div>
<script id="boot" type="application/json">__BOOT__</script>
<script>"""

# ---- script (board_overview.js)
JS = _read("board_overview.js")

TAIL = r"""</script>__NEXT_JS__</body></html>"""

PAGE = HEAD.replace("__STYLE_JS__", board_themes.early_script()) + CSS + MARKUP + JS + TAIL
PAGE = (PAGE.replace("__NEXT_CSS__", board_next.NEXT_CSS + board_menu.MENU_CSS + board_motion.MOTION_CSS + board_wall.WALL_CSS)
        .replace("__NEXT_JS__", board_next.NEXT_JS + board_menu.MENU_JS + board_motion.MOTION_JS + board_tower.TOWER_JS + board_wall.WALL_JS))
