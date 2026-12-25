"""board_tower: the Tower map style (0.68.0), the third way to draw the live sessions beside Orbits and Office.

  what        a cutaway building, one room per state (Control room = needs input, Workshop = working, Lounge = idle,
              Charging bay = quiet for ten minutes or ended), one robot per session, small robots for its helpers,
              a lift the robots ride when their state changes.
  the robot   CC ("See-See"), the same astro buddy as the 2D mascot: a big rounded white helmet with a dark visor and
              two glowing eyes, ear pods and sleeves in the colour it wears (baked teal on the sheet; the page paints
              the session's colour over them from the wear pass: a session's own `colour` when the state carries
              one, else the page's accent like its 2D figure, a helper its type's colour), a
              ball-tipped antenna, a short white torso with a round chest window, glove hands, and no legs: it
              hovers on a small thruster, so "walk" frames are a glide. Eyes, antenna tip, chest light and thruster
              flame are the light pass.
  art         modelled and rendered in Blender by tools/tower-art/ (build.py, pack.py; `tools/tower-art/build` runs
              both): four building pictures (wide and tall, day and night), a sheet of robot frames, the same
              sheet's light pass (tinted per state by the page) and wear pass (robots-wear.webp: grey shading of
              the coloured parts, alpha = where they show; the page multiplies a colour into it), the lift car, and tower.json with the camera
              matrix so the page places sprites in the building's own 3D space. All under pwa/tower/, served by
              the board's static table (PWA_FILES) and fetched only when Tower is chosen.
  script      pwa/tower/tower.js, put into the page here (the page's Content-Security-Policy allows inline script
              only). Plain 2D canvas, no WebGL; about 30 frames a second while on screen, asleep when hidden;
              one still frame with state badges under reduced motion or ?still=1; a visually hidden list of links
              says the same in words.
  the page    board: the Tower button (data-sky="tower"), ?sky=tower, #tower's CSS, renderSky() calling
              window.boardTower.render(), and boardApp.mapTip/mapOpen/helperTip/sl/selected for the same tooltip
              and click as the other two styles. The remembered choice and the V key are board_next's.
  tests       tools/test-board-tower.py (files, sizes, wiring), tools/test-board-tower-ui.js (a real browser).
"""
import os

DIR = os.path.join(os.path.dirname(os.path.realpath(__file__)), "pwa", "tower")
FILES = ("tower.json", "tower-wide-night.webp", "tower-wide-day.webp", "tower-tall-night.webp", "tower-tall-day.webp",
         "robots.webp", "robots-glow.webp", "robots-wear.webp", "gemini.webp", "gemini-glow.webp", "boss.webp", "lift.webp")
BUDGET = 6 * 1024 * 1024  # everything the view adds to a device that opens it, script included


def _js():
    with open(os.path.join(DIR, "tower.js"), encoding="utf-8") as f:
        return f.read()


TOWER_JS = "<script>\n" + _js().replace("</script", "<\\/script") + "</script>"
