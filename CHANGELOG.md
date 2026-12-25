# Claude Control: changelog

Claude Control's own release history, newest first. The board's **What's new** reads the `## Changes` list below
(`server/bin/board_changelog.py`), so every version in `VERSION` needs an entry here (`tools/test-board-changelog.py`
guards it). Until 0.60.0 Claude Control was built inside `~/projects/new-project-template` and shared its version
number (`BASELINE_VERSION`); those entries are copied from that repo's `BASELINE.md` unchanged, so they also
describe template (skeleton, plugin, profile) changes of the time. Template sha's in them map to this repo's
through `docs/history.md`.

## Changes

- **0.149.0 (25 Dec 2026):** **Typing goes into the terminal you just opened.** Opening a session's terminal, clicking its Terminal button again, pinning, unpinning, maximising, restoring, moving or resizing it, or clicking its title bar now puts the cursor in that terminal, so the next keys are typed there and never trigger one of the page's one-key shortcuts. It leaves touch screens alone (focus would raise the keyboard) and gives way if you have already clicked somewhere else. **Open a session shows a project's real icon or logo** in its tile when it has one (a `.project-icon.png` or `.svg` in the project folder wins, else the usual logo/icon file), and keeps the initials tile otherwise. The Windows app's tray menu is shorter too (Windows 1.7.13).
- **0.148.0 (25 Dec 2026):** **The Windows and Android apps can wake the server.** When Claude Control cannot be reached, the apps now offer a Wake button. It sends the wake signal over your home network and, if you have set up a relay, through Home Assistant when you are away. Claude Control gives the apps the server's network address while it is awake (`/api/control/apps/wake`); the apps keep it for when it is asleep. Also fixed: the Overview's keep-awake indicator reads the server's new per-owner holds again, so it no longer shows "no hold" while one is on.
- **0.147.1 (24 Dec 2026):** **Open a session is now a table.** Each session has an icon tile with a running dot, its name and state, whether it is on the template, its GitHub state (private, public, local only), when it was started and when it was last active. Tap a heading to sort by it, tap again to reverse (on a phone the headings are chips above the list). A count line shows how many sessions match and how many are running.
- **0.147.0 (24 Dec 2026):** **Open a session shows each project's GitHub status, and the server's name is yours to set.** The picker shows a lock, a globe or a neutral pill for private, public or unknown repositories. The computer's name and the Overview tab label now come from your settings (`server_name`, `server_short`), so the pages no longer assume one particular machine. The Files folder comes from `files_dir`. Gemini and Colab tiles only appear when those tools are installed. New app icons for Windows and Android.
- **0.146.2 (23 Dec 2026):** **RBV Control and Tunnel Control can tell Claude Control which version is installed again.** With sign-in on, their report was refused (401 device_required) because those desktop apps have no device token. The report route now accepts your Tailscale identity alone, as the phone's sign-in page does; it still only notes a version number, and anyone else is refused.
- **0.146.1 (19 Dec 2026):** **Helpers that were cut off no longer show as running for days.** A usage-limit stop or a compaction can kill a background helper before it reports finishing. A helper whose own transcript has had no new row for 30 minutes, or ended on an API error and has been quiet for 2 minutes, is now left out of Helpers, the counts and the session chips.
- **0.146.0 (15 Dec 2026):** **Gemini's work can be read in Usage.** Recent runs are listed there; tap one to read its result. Builder branches waiting for your review come first, with the command to review each. In the Orbit style, a long Output figure now shrinks to fit instead of being cut off. Also in Orbit, a narrow session list no longer breaks "from 00:32" a few letters per line. In Bridge, "Needs input !" is no longer cut off at about 1100 px.
- **0.145.0 (13 Dec 2026):** **The Google tiles match the Claude ones.** Gemini and Colab are ring tiles like 5-hour and Weekly, in the same row instead of a slim row of their own (on a phone, all four share one row). Colab's ring shows the units left. The five count tiles are a little narrower, and Output no longer repeats the session count.
- **0.144.1 (13 Dec 2026):** The Usage details no longer have a Nano Banana and Google Flow section: there is no figure to show for either.
- **0.144.0 (13 Dec 2026):** **Google AI Pro tiles.** Beside the 5-hour and Weekly rings (on a slim second row below them on screens narrower than 1800 px), a Gemini ring shows the weekly quota used and when it resets, and a Compute units tile shows the Colab balance and any GPU running. Press either for the details: Gemini tasks by model, compute units, and a note that Nano Banana and Google Flow publish no usage figure.
- **0.143.0 (11 Dec 2026):** **Gemini has its own robot.** A crystal head with twin antenna fins, a spark for an eye, loose hands and a hover ring, in blue, violet and rose, with the model on its chest: Ne (Neon), C (Carbon), H (Hydrogen). It replaces the borrowed figure in Orbits, Office, Tower, the session lists, the Live feed and the key; the Helpers tile says how many are Gemini.
- **0.142.0 (11 Dec 2026):** **Gemini shows up as a helper.** When a session sends work to Gemini, it appears with that session like any other helper (its own colour, a G on its chest), in the Live feed, the timeline and the helper history, with failures saying why. Usage has a Gemini section: 5-hour and weekly quota left, and today's tasks and tokens. Read only: Claude Control does not start or steer Gemini, and never reads a task's prompt.
- **0.141.5 (9 Dec 2026):** **Files and Secrets are line icons like Open a session.** The header's blue Files and green Secrets icons now match the Open icon in style, so the four app buttons read as one family (New project keeps its tile). At 600-1100 px the Weekly usage tile no longer collides with the plan label or cuts its reset time, and a narrow Live feed keeps its title and "needs you" chip.
- **0.141.4 (9 Dec 2026):** **One size for the header's app buttons.** Open a session, New project, Files and Secrets draw their icons at the same size (22 px), and from 521 to 780 px every header button is the same 40 px circle. On a phone a session's status line gets three lines before it is cut; on a wide, short screen (a car's 1920x720) each status keeps to one line so all seven sessions fit with someone waiting. The last links to the deleted claude-bridge folder are gone (Telegram reads only Claude Control's own telegram.env; `import-bridge` says there is nothing to import; its 15-minute timer is removed).
- **0.141.3 (8 Dec 2026):** **The Overview names itself like a session page does.** On a phone or narrow window the big Overview tile is gone; a breadcrumb-style row under the header reads "Overview · 7 sessions", in the same place and type as a session's "Overview / name". Files and Secrets are icons only up to 780 px wide.
- **0.141.2 (8 Dec 2026):** **A phone scrolled down stays there, and a tidier header.** On a phone the Overview no longer jumps back to the top every few seconds while you scroll the Sessions list or Live feed. Between 521 and 780 px wide the header's buttons are one size and shape, the squeezed wordmark steps aside, and the picture gives way last if the row is still full. **Built-in Tailscale is on the Connection page.** In the Android app (1.14.1), Menu › Connection now has a Built-in Tailscale row; the separate App row is renamed to match.
- **0.141.1 (8 Dec 2026):** **A Connection row in the Android app's menu.** It opens the screen for Built-in Tailscale (needs Android app 1.14.1; other devices do not see the row).
- **0.141.0 (4 Dec 2026):** **Status text you can read, one look throughout.** On desktop, a session's step, tool and finish time have their own line instead of ending in "…". Empty screens in Secrets, Files and the Overview now offer the next action. Icons come from one place, and the Terminal's colours and font match the rest.
- **0.140.14 (2 Dec 2026):** **The menu matches the header, and an ended session says so.** The side menu (the phone's way in) now uses the open folder for Open a session, the terminal with the yellow asterisk for New project and the stacked documents for Files. When the session you are viewing ends, a bar says so and counts down to the Overview, with Overview now and Stay.
- **0.140.13 (2 Dec 2026):** **/exit takes you back to the Overview.** When the session you are viewing ends, its page waits about 4 seconds (a restart that brings it straight back keeps you there), then returns to the Overview with a note naming it, instead of leaving a blank session with no terminal. A page opened on an already-ended session stays put, so its history can still be read.
- **0.140.12 (30 Nov 2026):** **The Files icon is solid, like Secrets.** The header's Files chip draws its stacked documents filled (a solid front page with the fold and text lines cut out, a solid back edge) instead of outlined, so it sits in the same style as the Secrets lock.
- **0.140.11 (30 Nov 2026):** **Files is no longer a folder.** The Files chip in the header shows two stacked documents, so it cannot be mistaken for Open (now an open folder).
- **0.140.10 (30 Nov 2026):** **New is the terminal with the asterisk; Open is an open folder.** The Overview header's New project button (and its command-palette entry) now shows the terminal with a yellow "new" asterisk instead of a plus, and Open a project's session shows an open folder, so neither looks like Open terminal. The side menu's New project item keeps its plus.
- **0.140.9 (30 Nov 2026):** **"Open a session" is a terminal with a yellow asterisk.** The play-in-a-ring of 0.140.8 was not obvious; the Overview header's Open button (and its command-palette entry) now shows a tinted terminal with a yellow "new" asterisk on its bottom-right corner, drawn larger (22 px) so the asterisk reads. Open terminal keeps the plain terminal icon.
- **0.140.8 (30 Nov 2026):** **"Open a session" has its own icon.** The Overview header's Open button (and its command-palette entry) used the same terminal icon as Open terminal; it is now a play-in-a-ring, so the two differ at a glance. New project keeps its plus.
- **0.140.7 (30 Nov 2026):** **Maximise unpins; Unpin is never maximised.** Maximising a pinned terminal now unpins it first (the other pinned terminals close up), so the Pin button offers to dock it back to the edge. Unpin always gives a floating window of a reasonable size, never a maximised one (a size remembered from a maximised window is no longer used). The double-click on the title bar does the same as the Maximise button.
- **0.140.6 (30 Nov 2026):** **Share links use the cc name.** A link to a Files item (copy link, the new-file push/Telegram link, and what `claude-control put` prints) now uses `https://cc.example.com` instead of the tailnet name, whichever address the page was opened on. `BOARD_URL` still overrides it.
- **0.140.5 (30 Nov 2026):** **A taller terminal on a phone.** With the terminal up, the note strip under the name row steps aside (the terminal bar already carries the note), so the terminal starts right under the name row and gains that height.
- **0.140.4 (29 Nov 2026):** **No power badge on a session page's robot.** The header already has Terminal and End, so the orb's own power badge is gone there; on the Overview the robot keeps it.
- **0.140.3 (29 Nov 2026):** **The orb loses its terminal badge.** On a session's page the small Terminal badge that sat on the robot's ring (over the progress arc, next to the power badge) is gone; the Terminal button is in the header beside power, and tapping the robot still opens the terminal.
- **0.140.2 (29 Nov 2026):** **The terminal matches the phone.** A wide window now opens with the same message box as the phone (text field, **Microphone**, **Attach**, Send); the menu gains a **Message box: on/off** item (remembered) and its separate Attach item steps aside while the box is showing. On a session's page the header drops the Conversation Flow headphones (it stays in the terminal's Voice menu) and gets a **Terminal** button right beside power (End).
- **0.140.1 (29 Nov 2026):** **Terminal title bar, second pass.** Dictate and Voice were two buttons for one job, so there is now one **Voice** button (its menu has Tap to talk, Listen to replies and Conversation, and the button shows what the voice is doing). The **menu (…)** moves to the far left of the buttons, and each menu opens right under its own button. The menu no longer repeats History, Pin, Maximise and Own window, which are on the bar. On a phone the bar is the menu, Voice, History and Close at touch size; Pin, Maximise and Own window are for wide windows only.
- **0.140.0 (29 Nov 2026):** **A better terminal title bar.** On a terminal window the top-right buttons are now Dictate, Voice, **History**, **Pin / Unpin**, **Maximise / Restore**, **Open in its own window**, the menu and Close. Pin and Maximise change with the window: a pinned window offers Unpin, a floating one offers Pin, a maximised one offers Restore. Pin, Maximise and Own window show on a wide screen only; a phone keeps the shorter bar.
- **0.139.2 (29 Nov 2026):** **Fix: the clock sat in the middle of the Ask bar** in the Windows app when terminals are pinned beside the Overview. The left dock was placed from the window's width, which is not the page's width in that layout; it is now placed from the Ask bar's own left edge, the same way the right dock is. A test now checks the docks never overlap the bar.
- **0.139.1 (29 Nov 2026):** **One button set** for Files, Secrets and the other app pages: primary, secondary, ghost, danger and a compact size, all in one shared place, and always a 44 px target on a touch screen. The Terminal now uses the dark Claude Control colours.
- **0.139.0 (29 Nov 2026):** **Design sweep, part 2.** Session rows on a wide screen wrap their status text onto a second line before cutting it off with "…". Secrets' empty screens each gain a one-line explanation. The Terminal's colours now follow the dark Claude Control palette (this takes effect when the terminal service next restarts).
- **0.138.0 (29 Nov 2026):** **Design sweep, part 1** (from project-improver's UI survey). One colour file, `board_tokens.css`, now feeds the Overview, Files, Secrets and sign-in, so the apps no longer carry an older, paler amber and green and a slightly different dark background. A phone now starts at **100%** text size instead of 140% (the old default laid the page out only 278 px wide and clipped it); set your size once with a pinch or Text size in the menu and it is kept on that device. Quieter greys are darker (idle grey in light; the dark theme's divider lines are clearer), smallest text is 12 px, every control shows a keyboard focus ring, and the timeline's "now" no longer collides with the last hour label. A token lint test stops the colours being copied back into pages.
- **0.137.2 (29 Nov 2026):** **The bottom row's stats match the Ask bar.** The clock, server chip, needs-you button and N-at-work pill now sit in capsules with the Ask bar's own shape, height, glass and shadow, so the row reads as one dock: plain segments divided by hairlines, with the live items (needs you, at work) as tinted pills inside. Also fixed: in some styles and window widths (seen in Deck Signal in the Windows app) the clock and the at-work pill hopped between the header and the dock over and over; their place is now decided once per layout, and a test watches for it.
- **0.137.1 (29 Nov 2026):** **A lighter header.** The "LIVE - N Pending" pill is gone (the small green connection dot stays, and still spells out a lost connection). The **N at work** pill moves to the bottom row beside the needs-you button where there is room. On a session or group page the page tile and title are dropped from the top row (and the phone title row), because the breadcrumb already names the page; the Overview keeps its title.
- **0.137.0 (29 Nov 2026):** **The bottom row uses its width.** Where the Ask Claude Control bar has room either side (about 1000 px and wider), the server chip and the clock move down beside it on the left, and a **needs you** button sits on the right: it shows how many sessions are waiting and opens the next one (the N key); with nobody waiting it says so. The header gets the room back. Narrower screens and phones are unchanged.
- **0.136.2 (28 Nov 2026):** **One robot per session.** A background copy of a session (a fork or a fleet job with the same name and no terminal) no longer appears as a second robot in Orbits and the Sessions list; while the project has another live session it folds into it. That second copy was also what made the history view unreliable.
- **0.136.1 (28 Nov 2026):** **The Android app has one id in the Apps list.** The Apps list and update checks now read the Android app as `claude-control-android` (was `cc-companion`); the old feed stays as a mirror, so installed older copies still update. The Android publish tool publishes under the new id.
- **0.136.0 (28 Nov 2026):** **The way back is part of the page.** The accent-tinted "← Overview" button looked bolted on, so it is now the first step of a breadcrumb: a small chevron and the word Overview in the page's own muted type, a hairline slash, then the project name. No border or fill; it still has a 44 px touch target and darkens with a soft tint on hover or press.
- **0.135.0 (27 Nov 2026):** **The way back is easy to find.** On a session or group page the bare back arrow is now a labelled button, **← Overview**, tinted in the accent colour and 40 px tall, so it reads as the way home on desktop and phone alike.
- **0.134.0 (27 Nov 2026):** **A proper page title instead of the pill.** After the logo, set off by a hairline, the header now has a title block: a coloured tile with the page's glyph, the page's name in large type and a live line under it. The Overview shows "7 sessions · 1 needs you" in Claude Control's coral; a session's page shows "Session" and the project's name in that project's CC colour; a group page shows the group. On a phone the same block is a title bar under the header, above the needs-you bar. When the header is crowded the live line goes first, then the name, then the whole block (the Bridge rail theme names the page itself).
- **0.133.0 (27 Nov 2026):** **You can always tell which page you are on.** The header now names the page in a filled chip next to the logo: **Overview** (in Claude Control's coral) on the home page, and **Session** (or **Sessions** / **Group**) on a project's page, tinted in that project's own CC colour. The browser tab says "Overview · Claude Control" on the home page. On a phone the chip sits on its own slim row under the header (the header has no room); on a crowded desktop header it shrinks to its icon first. The phone's bottom tab that was called Now is now **Sessions**, and so is the first tab of the small-window panel switch.
- **0.132.1 (27 Nov 2026):** **CC reaches the last places.** "No live sessions" on the map and the timeline now shows CC, and the Overview's tab icon is CC inside the usage ring (the ring still shows the 5-hour reading and a red dot when a session needs you; the percentage stays in the tab title and the app badge). The Windows and Android apps get CC as their icon in their own releases.
- **0.132.0 (27 Nov 2026):** **CC becomes Claude Control's face.** The favicon, home-screen and install icons and the notification badge are now CC's head; the sign-in page has CC waving with a greeting; CC sits in the empty states of Files, Secrets, the questions sheet and the Overview. The Windows and Android app icons keep the sunburst until their own releases (file list in docs/design/cc/README.md). Map speech bubbles are placed by a new layout that keeps them clear of robots, helper desks and each other, and a needs-you reason is shown in full when there is room (the layout is cached so it stays cheap while figures move; a click on a bubble can no longer hit a neighbour's close button). The model letter on CC's chest is bigger in list rows. Also: an overlay fix for the gradient element CC added in 0.130.0, and the flaky collapse test now waits for settings to sync.
- **0.131.0 (27 Nov 2026):** **CC polish after the phone check.** Each project now wears its own colour (one of six, picked from the project's name, so it never changes) on CC's ear pods, antenna and sleeves in the Sessions list, Focus, palette, Orbits, Office and the Tower, where a third art sheet tints them per session. Map speech bubbles are laid out together so they no longer land on the robots (Office and Orbits). On a phone the Map tab uses a compact layout: rows of small figures with just their names, no bubbles. At list-row size CC gets simple arm stubs, a bigger chest letter and a solid red needs-you eye. In the Tower, rooms pack tighter on a phone so three workers and their helpers no longer overlap. New: when a session finishes its turn CC gives a short cheer (not with reduced motion).
- **0.130.0 (27 Nov 2026):** **Meet CC, Claude Control's new robot.** A floating astro buddy replaces the old blob-built robot everywhere: a glossy white helmet with a dark visor and glowing state-coloured eyes, ear pods, antenna tip and sleeves in the project's colour, a short torso with the model's letter (H, S, O or F) in a chest window, and a thruster flame instead of legs. Idle: eyes closed, arms hanging. Working: both hands on a glowing holo-keyboard. Needs you: waving with an open hand. Long step: hands together. Helpers are small CC heads with a thruster. He appears in the Sessions list, Focus, Orbits and Office, and in 3D in the Tower (rebuilt in Blender: hover-glide walk, crate carry, typing, waving, sleeping on the charging pads).
- **0.129.2 (26 Nov 2026):** **Tactile replaces Orbit: Claude Control as a hardware instrument.** A metal-grey (light) or graphite (dark) faceplate with keycap buttons that press down, and a dot-matrix display for everything live: the summary strip is one bezelled screen with a status line and clock, session states are small display windows, and dialog titles are display strips. Light is a reflective LCD, dark a backlit teal-on-black one. No gradients, glows or floating overlays, so nothing covers the Ask box, Files or dialogs any more. Fixes the overlapping Weekly tile and clipped panel corners from Orbit, and the gradient button and purple tint on dialogs. Adds the Doto display font (bundled).
- **0.129.1 (26 Nov 2026):** **Orbit replaces Aurora as the flagship style.** Instrument panels with corner marks, a live state ring (needs you / working / idle) and a floating magnetic dock of the apps on a desktop, a light sweeping along working sessions and a bright arc orbiting the ones that need you. Graphite with acid lime in dark, paper and ink in light. Motion stops under reduced motion. Aurora is removed (it falls back to Default).
- **0.129.0 (26 Nov 2026):** **A flagship style: Aurora.** A slowly drifting aurora of coloured light behind frosted-glass panels with gradient hairline edges. State is light: working sessions breathe a soft green glow, a session that needs you glows magenta, and the summary numerals are light-weight gradients. Deep space in dark mode, pearl and indigo in light. The motion stops when your device asks for reduced motion. Settings → Style, sixth card.
- **0.128.2 (26 Nov 2026):** **Signal Board, Deck Signal and Transit on a phone.** The summary tiles no longer clip or double their labels (they use the short names, smaller numerals), and the status blocks and session names are more compact.
- **0.128.1 (26 Nov 2026):** **Signal Board, Deck Signal and Transit look like their mocks.** Status blocks (solid WORKING, outlined IDLE), a filled row for a session that needs you (yellow in Signal Board, orange in Deck Signal, a red edge and tag in Transit), big numerals on the summary tiles, square tabs and toasts, and the mocks' own typefaces (Barlow Condensed, Archivo, IBM Plex Sans, bundled).
- **0.128.0 (26 Nov 2026):** **Three new styles: Signal Board, Deck Signal and Transit** (design mocks B, C and F). Settings → Style now offers Default, Bridge and these three, each in light and dark. This first pass carries the colours, square corners, no shadows and the type; the mocks' block-style status rows and giant numerals follow in later versions.
- **0.127.10 (26 Nov 2026):** **Renamed sessions show their new name in the Open a session list.** A session renamed from the Overview (Rename) still appeared under its tmux name in the picker. The list now shows the name you gave it, keeps the tmux id as the small line under it, and the filter finds it by either.
- **0.127.9 (25 Nov 2026):** **Close in a detached view, without waiting for the app's helper script.** 0.127.8 still depended on a script the Windows app injects into the pop-out, which evidently did not reach the page in time. In the Windows app the pop-out's Back now becomes Close by itself (the window was opened straight on the page), and Close sends the close request to the app directly. A pop-out that cannot be closed this way still goes back to the Overview after 1.5 s.
- **0.127.8 (25 Nov 2026):** **The detached view's Close button really appears.** 0.127.7 looked for the Windows app's window object once, before the app had added it, so the button kept saying Back. The page now looks again each time and relabels itself within a second. No new Windows app needed (1.7.9 is right).
- **0.127.7 (25 Nov 2026):** **A detached view's Back button is now Close.** In a popped-out window (Windows app 1.7.9 and newer) the button reads Close and closes just that window, instead of sending the pop-out back to the Overview and leaving two copies of it. A browser pop-out and the phone are unchanged.
- **0.127.6 (25 Nov 2026):** **Focus polish and very narrow windows.** In Focus, the reply panel is only as tall as its text (no big empty box), and a long session name in the band bounces instead of ending in "…". In a window about 200 px wide (split screen, freeform) the bottom navigation no longer overlaps (only the current tab keeps its label) and the coloured Bridge dock fits its labels.
- **0.127.5 (25 Nov 2026):** **The Live feed's "last event" time can be read.** In the Bridge style the coloured title bar ran straight through it; it now sits on its own background like the other pane hints.
- **0.127.4 (25 Nov 2026):** **The session card's prefixes match.** "You asked", "Running" and "Claude replied" share one look (small orange caps) and a thin separator line before the text.
- **0.127.3 (25 Nov 2026):** **0.127.2's last-request label now shows, and the note is gone from under the robot.** The card's headline request reads "You asked …" (it was only added in the progress view), and a session page no longer draws the note under the robot, since it is in the pinned header strip.
- **0.127.2 (25 Nov 2026):** **The session card says who wrote each line.** The last request is prefixed "You asked", Claude's latest reply is "Claude replied" (was Said), and the tool in progress is "Running" (was Doing), each with a hover explanation.
- **0.127.1 (25 Nov 2026):** **No second copy of the note on a session page.** The note under the session card is gone; it lives in the pinned header strip at the top.
- **0.127.0 (25 Nov 2026):** **Connection moves under Account.** In the Android and Windows apps the menu's Account section now has a Connection row (right under Account) that opens a page with the link status, the Claude Control address and Sign out of this phone. Settings no longer has a Connection group. A browser sees no change.
- **0.126.0 (25 Nov 2026):** **Tidier Focus view on a phone.** The orange band is slimmer: a smaller robot, tighter rows, and the status line under the name is readable again (it was orange on orange). "Read new replies" is now a clear chip you can see and tap. The metadata line wraps to two lines instead of being cut off, and Speak is the one filled button, and every button keeps the same height, with Read aloud and Terminal quieter beside it.
- **0.125.1 (25 Nov 2026):** **The robot wears a terminal badge.** On a session's page a small terminal icon sits on the robot's ring (tap it or the robot to open the terminal); the caption pill is gone. **Back from a session page:** the terminal that opens by itself when a session page loads no longer puts a history entry on the stack (a browser skips entries a page adds without a tap, which could make Back appear to do nothing there); one Back now leaves the session page.
- **0.125.0 (24 Nov 2026):** **Nothing is cut off, and the session header is tighter.** A pane title that is too long for its pill ("Tokens and context, last 24 hours") now shrinks, and its hint steps aside if it still does not fit; session names and anything else that overflows bounce slowly inside their slot instead of ending in an ellipsis. The session page header is smaller (less padding, a smaller back arrow and diamond, a slightly smaller name). The header's Terminal button is gone: the robot opens the terminal, and a caption under it says so. The Files icon in the header is centred in its pill, the count no longer pushes it off centre on tablets, and the New project plus is a drawn icon, centred. The Note button is gone from the session header group: the note is one thin strip under the name with a small note icon at its left (tap it to edit; "Add a note" when empty), so the dot that looked like an unseen notification went with it.
- **0.124.0 (24 Nov 2026):** **Files lists faster after a restart.** The first read of the Files store used to take about a third of a second for ~1,200 items, mostly spent on path checks; it now takes about 0.03 s because the store keeps a small index of what it last read and only reopens items that changed. Nothing changes in what you see.
- **0.123.0 (24 Nov 2026):** **Change the address from the Windows app.** Settings shows the Claude Control address row in Windows app 1.7.5 and newer, as the Android app already did. Saving only asks; the app confirms in its own box before it changes anything.
- **0.122.1 (24 Nov 2026):** **A shared link now opens the sign-in page, not a line of code.** Opening a link from Telegram in a browser that isn't signed in used to show `{"error": "device_required"}`. It now takes you to sign-in and back to the link afterwards. Apps and background requests still get the plain error.
- **0.122.0 (24 Nov 2026):** **Files opens with its frame, and Secrets is designed like Files.** Files (1.6.0) used to paint an empty page and then add its tabs, filters and list one piece at a time, and it made you wait for the server to finish reading the whole store before the first byte left. Now the frame (header, side list, tabs, filter chips and placeholder rows) is sent first and is on screen at once; your files follow in the same response and replace the placeholders without anything moving. Secrets (1.1.0) uses the same frame and placeholders (so "Nothing sealed" no longer flashes before your secrets arrive), its rows are Files' rows with a status chip and a single-use / time-left chip, New secret and the sealed token open in Files' sheet, Activity has icons, and the footer line and filler wording are gone. Placeholders stop shimmering with Reduce motion; Default and Bridge both use the page's colour tokens.
- **0.121.2 (24 Nov 2026):** **Your picture is back, and it opens your account.** The picture at the top right had stopped showing (a broken link after the page was split up); it shows again. It now opens Account, and the menu's first row is Account with your picture, name and sign-in status, in place of "Devices and sign-in". A small dot on the picture means a device is waiting for approval. Settings no longer carries the "All options in one place" line.
- **0.121.1 (24 Nov 2026):** **Fixed: a clipped label in Bridge.** On the Overview, between about 1040 and 1250 px wide (for instance with a terminal docked beside it), the "Output today" tile's label was cut off. The labels are a little smaller there so every word shows. Nothing changes in the Default style.
- **0.121.0 (24 Nov 2026):** **Bridge and the terminal.** Docking a terminal beside the Overview used to squeeze the page below Bridge's desktop width, so the rail turned into the phone's bottom bar running under the dock. The page now keeps its rail, and a terminal docks only on windows wide enough for both (about 1400 px or more; narrower ones float it as before). The rail's Terminal block now opens the "Open a session" list instead of a bare terminal page that had no session to show. The Default style is unchanged.
- **0.120.0 (24 Nov 2026):** **Bridge reaches the Markdown viewer and the wall.** Markdown files shown in Files (the viewer and the new-tab page) now follow the Bridge style: black or cream page, orange top bar, condensed capital headings, block-coloured tables and code. On the wall, the live line no longer has the rule running through its words. Default is unchanged.
- **0.119.1 (24 Nov 2026):** **Files and Secrets sit better in Bridge.** Their own side list is narrower beside Bridge's rail, and the extra "Open Claude Control" link is gone there (the rail's Overview block does that). Nothing changes in the Default style.
- **0.119.0 (24 Nov 2026):** **Bridge's top bar is live.** On the Overview, the coloured bar along the top of Bridge now shows your sessions: red for those waiting on you, yellow for working, blue for idle, each as wide as its share. Other pages keep the plain bar. The Default style is unchanged.
- **0.118.0 (24 Nov 2026):** **Bridge gets its frame.** In the Bridge style a slim rail of colour blocks (Overview, Files, Secrets, Usage, Terminal, Settings) now runs down the left of every page, joined by a rounded elbow to a strip across the top; the current page is the orange block. Below about 1040 px (and on phones) the rail becomes a bottom bar of large tap targets. Default is unchanged.
- **0.117.0 (24 Nov 2026):** **Themes: pick Bridge.** Settings > Appearance has a new Style choice, Default (the familiar look) or Bridge (a colour-block console style with condensed capitals, block status words and segmented gauges). It sits beside Light, Dark and Auto, follows you across devices, and applies to every page, including the sign-in page. Default is unchanged and downloads nothing extra.
- **0.116.0 (23 Nov 2026):** **The Overview loads far less on repeat visits.** The page's large scripts and styles are now separate files with a fingerprint in their name, kept by the browser for a year and sent only to the owner. A repeat load is about 73 KB instead of about 317 KB, and a new version gets new file names so nothing stale runs. The page's security policy now lets it load its own files (`'self'`); inline code was already allowed, so nothing new can run. Visitors and every other page are unchanged.
- **0.115.0 (23 Nov 2026):** **One shared fetch helper; Secrets 1.0.3.** The ten near-identical request helpers on the Overview, Files and Secrets pages are now one shared helper that keeps each page's own error behaviour, so a fix lands everywhere at once. Secrets is 1.0.3 (the side-rail layout on a wide screen, compressed pages). Android 1.12.0 (redrawn widgets, live stream in the car) and Windows 1.7.2 (lighter tray icon) are published.
- **0.114.0 (23 Nov 2026):** **Wide-screen session bar, quieter server, faster pages.** On Windows the session's name, buttons and note sit in one bar, with the usage pills in two lines beside it and the note running the full width. Apps in About that are not for this device are muted and do nothing when clicked. Secrets on a wide screen has Files' side rail and one panel. Under the hood: the Files scan streams transcripts (about 2.4 GB of memory down to about 30 MB), the 3-second notifier checks the store once instead of twice, Files and Secrets pages are sent compressed (about 70% smaller), the page build and snapshot do less repeated work, the feed ticker sleeps when resting, and the fast check runs in 13 s instead of 57 s. Android widgets are redrawn and the Windows tray draws its icon once per state; both apps are built but not yet published.
- **0.113.0 (23 Nov 2026):** **The session row, tidied; Secrets looks like Files.** On a session's page the prompt box is gone from the Session card. The template diamond is now a tiny mark just before the session name (its details are in the tooltip), and Note, Terminal, Conversation Flow and End sit in one joined group attached to the name row. Note opens a small input only when you press it; a saved note shows as a thin one-line strip you can tap to edit. The Secrets app now has Files' look: same header, tabs, rows, empty states and footer. In About, app rows that are not for this device are no longer greyed while still tappable, and the Android app row is never muted inside the Android app.
- **0.112.0 (22 Nov 2026):** **One look for every pane, a pinned session row, and far less text.** Every popup and page now shares the hamburger menu's title bar: a round close or back button on the left, the title, a divider (Usage, Needs, End, Key, Rename, Notes, Focus, the Android sheet, Files, Secrets and the file viewer). On a session's page the quick prompt at the bottom is gone; the session name is now a pinned row with rename, the template chip, a tinted note line with an edit button, and Terminal, headset (Conversation Flow) and power buttons. The session card has a SESSION heading and folds like Live feed and Helpers. In the menu, Files and Secrets open straight into their apps, and every app's version page (Claude Control, Files, Secrets, Android, Windows, Tunnel, RBV) now lives under About, with an Update chip on the row when one is available. Sign in and devices is a compact list like Settings (316 words down to 97), the Note button has its own icon instead of the Rename pencil, and about 90 other texts were cut by roughly 1,100 words.
- **0.111.0 (22 Nov 2026):** **The Overview is closed to visitors.** Until now anyone on the tailnet who was not you could still read the Overview, its live feed (`/events`), `/api/state`, `/wall` and your profile picture: session names, the start of each task, what Claude last said, waiting questions, usage and the titles of shared files. They now get a refusal (403 not_owner), the same as every other control. You, your trusted devices, the apps and the car companion read as before, because they come in as the Tailscale owner or with the local token. The push public key stays open (it is not secret). Tests: the sign-in decision table and the HTTP suite now expect the refusal.
- **0.110.4 (22 Nov 2026):** **Two small layout slips fixed.** On a very narrow phone (a zoomed 278 or 311 px screen) the Sessions map card's header (key, Orbits/Office/Tower, pop-out) was wider than the card, so the whole page could be dragged sideways by a pixel or more; the header now wraps onto a second line. On a short desktop screen (1280x720, 1366x768) with the terminal docked, the Helpers card was squeezed to a bare header; it now always keeps its header and two rows, and the side column above it scrolls instead.
- **0.110.3 (22 Nov 2026):** **Desktop cards no longer end in a half-cut row or header.** The Helpers table shows its whole "Tokens" header beside a docked terminal (the little bar drops out when the card is narrow). A card that scrolls inside itself (Live feed, Sessions, Helpers, the side column) now fades at its bottom edge while more rows wait below, so a partly visible row reads as "scroll", not as cut off. A speech bubble in Orbits that would be cut ("Waiting on yo...") widens up to the panel and then wraps to a second line. New layout checks at 1440 x 900 and 1920 x 1080, dark and light.
- **0.110.2 (22 Nov 2026):** **Four phone fixes from the last independent check.** Focus mode: the Speak, Read aloud and Terminal buttons now put the icon above the label, so no label runs into the next button at any width or text size. The needs-you bar on a phone shows the session name and, under it, the reason (two lines at most) instead of cutting to "home-assistant ne…"; at 340 px and narrower its Open button is just the icon. The docked or phone terminal's title is whole: on a narrow panel the terminal glyph and the pencil leave the bar and the note is the first line of the More menu ("Note"). The phone Sessions list is at least about four rows tall (a row's detail is two lines at most) or the page scrolls so every row shows, instead of two and a half rows in a small box. New layout checks at 436 x 897, 311 and 278 px.
- **0.110.1 (22 Nov 2026):** **The Tower is easier to read.** Name tags on a big screen now shorten by whole words ("family-game-night" becomes "family-game", "SA › director" becomes "director") instead of cutting off after nine letters, and a session that needs you keeps its full name. On a phone the small tower now names the sessions that need you, and whichever one you point at. The roof sign on the tall building reads "CLAUDE CONTROL" instead of being cut to "CONTROL", and the Control room's label moved onto the roof so it no longer covers the screens.
- **0.110.0 (22 Nov 2026):** **Files and Secrets look finished on a phone.** The version chip no longer shows as "v..." beside the title on a phone (it is hidden under 520 px; the full version stays in the app's footer and About). Secrets' round + keeps the same 12 px margin as the rest of the page instead of sitting 4 px from the edge. The selected tab in Files and Secrets is now filled with the accent colour, clearly different from its neighbours in light and dark. Files' tab row now has the same 12 px gutter as Secrets.
- **0.109.1 (22 Nov 2026):** **The update bar appears the moment a build is published.** Claude Control used to remember what GitHub said about the apps for ten minutes, so a new Android or Windows build could take that long to show in the update bar. The publish tools now tell Claude Control straight away, and it checks again on the next look.
- **0.109.0 (22 Nov 2026):** **An update bar inside the Android and Windows apps.** When a newer Claude Control for Android (or for Windows) is published, a slim orange bar at the top of the page says so straight away ("Claude Control for Android 1.12.0 is ready") with an Update button, instead of waiting for you to open the menu. Later hides it for a day for that version; a newer version brings it back. Tap the text for What's new. It checks when the page opens, every 15 minutes and when the app comes back to the screen. It shows only to you, only inside the app, never over the terminal or the header.
- **0.108.2 (22 Nov 2026):** **A closed terminal stays closed.** On a project's page the terminal opens by itself the first time. If you close it, Claude Control now remembers that on this device: going to Files or the menu and coming back (or swiping back, or reloading) no longer opens it again. Opening it by hand, with the Terminal button, clears the memory.
- **0.108.1 (22 Nov 2026):** **Back closes the thing on top, then goes back a page.** Found while fixing the phone's Back swipe: closing a pane inside a menu page or a modal left a second history entry behind, so the next Back appeared to do nothing. Now one Back closes exactly one thing (a menu page, then the menu, a sheet, the terminal, a viewer) and then walks to the previous page. In the Android app (1.11.0) the first Back at the Overview shows "Swipe back again to exit" and a second within two seconds leaves; the menu gains a Close app row (Android app only) that leaves at once. A new test (`tools/test-board-back-ui.js`) checks the history depth at 436 and 1440 px.
- **0.108.0 (22 Nov 2026):** **Developer options, hidden until you ask for them.** The Conversation Flow tests, Reload, the screen-size line and the facts about where an app build comes from (its source, its checksum, "in this repo") no longer clutter the menu, Settings, search or the app pages. Tap the Build line in About ten times (each tap within 5 seconds of the last) and a Developer page appears after About, with the screen size, the Flow tests, Reload and a "Hide developer options" button. From the fourth tap a small note counts down the taps left. It is remembered on that device only.
- **0.107.1 (22 Nov 2026):** **About shows the screen size.** A "Screen" row in About (Claude Control) reads the layout width and height in pixels, the phone's screen width and the text size, so a layout can be checked against the real phone.
- **0.107.0 (22 Nov 2026):** **The Overview header is one row on a real phone.** At 400 px and narrower, the Open and New project buttons leave the header and are the first rows of the menu (Open a session, New project), with the same actions. At 300 px and narrower (the phone at 140% zoom, 278 wide) the questions chip also folds into the menu, as Questions waiting for you, and the needs-you bar still names whoever asks. Every button left in the header keeps its full 40 px touch size. Wider screens are unchanged.
- **0.106.1 (22 Nov 2026):** **The Sessions list re-checks its room.** On a short phone the list could shrink after the first layout check and stay squeezed; it now looks again when its box changes size or a session is renamed.
- **0.106.0 (22 Nov 2026):** **The phone screens fit.** Found by an independent scorer, now measured by a test at 278, 360, 390 and 411 px. The Overview header stays on one row (round buttons shrink to 36 px, the Open and New project buttons move to Search at 278 px), the Sessions list keeps at least about half the screen and the page scrolls instead of the list showing one and a half rows, the group chip shows its name, the Live feed time is no longer cut by the "needs you" chip, and the plan label no longer sits on "Weekly" (it hides under 440 px). Files: the title and the three tabs are whole at 278 and 390 px and the version chip gives way before the title does. A project page no longer scrolls sideways at 278 to 330 px, and its header stays on one row beside a docked terminal. Light theme: the DEMO pill, the muted labels and the blue step text reach 4.5:1.
- **0.105.0 (22 Nov 2026):** **One name for a session everywhere, Tower name tags that never overlap, and a friendly terminal failure in about 4 seconds.** A session now has one display name wherever it is printed: the Live feed (card, wall and a session's page), Usage by project and context, the Tower tags, the palette and the notices all use the same helper as the Sessions list, so `my-game--director` reads `SA › director` and a rename (0.99.0) shows at once in all of them, including an open Usage sheet. Only what is shown changes; ids, folders and keys do not. In the Tower, name tags are placed so that no two overlap: a rider in the lift, a crowded room or the boss's head steps to the nearest free spot (down or up a tag height, then sideways) in a fixed order, and a tag that moved keeps a short leader line to its robot. When ttyd shows its own grey "Press Enter to Reconnect", the terminal panel now shows its "Can't connect to the terminal" panel with Retry after about 4 seconds of it (it was 12 to 15), hides ttyd's overlay, and stops reconnecting by itself once it shows; a slow but healthy connection has no such overlay and is not called a failure.
- **0.104.0 (22 Nov 2026):** **The boss walks the building, and his skin is a medium brown.** In the Tower the boss no longer only paces at his desk. About once a minute, when nobody is waiting on you, he goes on a round: out of the control room, by the lift, to a robot in two or three other rooms (lounge, workshop, charging bay), where he stops beside it for a few seconds with a tablet check, a point or a cheer, then rides back to his desk. While sessions need you he walks to the nearest one that needs input, stands beside it with the alarm or point pose, goes back to the desk and later visits the next. His name tag, the "N waiting" bubble and his hover tip go with him, and he never stands on a robot. If something changes under him (a session needs you mid-round, the layout switches between the wide and phone building, the tab was hidden for a while) he heads home or is put back at the desk, never left in the lift or off screen. Reduced motion (and `?still=1`) keeps him still at the desk. His skin, hands and hair were re-rendered a clear step darker (a medium brown, with dark hair and a reddish-brown mouth so the face still reads at game size, day and night); the building and robot pictures are byte-for-byte unchanged. Debug: `?bossround=<seconds>`, `?bossat=<room>`.
- **0.103.0 (22 Nov 2026):** **The Tower's owner is now a boss.** The round picture frame is gone: the owner is a modelled character (built in Blender from primitives like the robots: teal suit, coral tie, headset with a glowing mic, a watch) standing at the far end of the control room. Calm, it idles, sips coffee, checks a tablet, conducts an invisible orchestra with a baton (notes float up) or paces. While sessions need you it checks its watch, takes phone calls, waves both arms with an alarm mark, facepalms and paces faster, still with the "N waiting" bubble. When a session finishes it cheers with sparkles; when one starts to need you it points. The moves follow the clock (nothing jitters), reduced motion or `?still=1` leaves a still frame, `?boss=conduct` (or any move) pins one for a look. The name tag, hover tip and "click does nothing" are unchanged, and your profile picture is still used everywhere else. New `boss.webp` (177 KB); `tools/tower-art/build boss` renders only it, so the building and robot pictures are untouched.
- **0.102.7 (22 Nov 2026):** **The menu's title is a header, not a row.** The Claude Control name at the top of the menu now sits on a softly tinted band with a line under it, so it no longer looks like a menu item.
- **0.102.6 (22 Nov 2026):** **A popped-out Live feed or Sessions window fills its size.** The text and rows now scale with the window's area (snap it to half the screen and the text gets bigger and the list reflows to the new shape) instead of staying small inside a 1100 by 620 stage. The Orbits, Office and Tower views are unchanged.
- **0.102.5 (22 Nov 2026):** **One divider under Devices and sign-in.** The menu drew two lines there (the section divider plus one I had added); now just the one.
- **0.102.4 (22 Nov 2026):** **Pace on the session page too, and a plainer menu divider.** The 5-hour and Weekly chips on a session page now get the same pace colour, pulse and hover tip as the Overview rings. "Devices and sign-in" keeps its divider but loses the extra "Account" heading.
- **0.102.3 (22 Nov 2026):** **The 5-hour and Weekly rings and chips show pace.** Below pace they stay calm and soft; on pace they are plain; ahead of pace they turn amber, then red, and pulse faster the further ahead you are (nothing moves with reduced motion). The hover tip says how far through the window you are. **Devices and sign-in sits under an Account heading with a divider at the top of the menu.** **Windows pop-out opens a window of its own, and the map is "Orbits" again.** The pop-out button in the Windows app used to fill the current window (the board's page treated every app as single-window); with Windows app 1.7.0 or newer it now asks the app for a detached window. The map's name goes back to "Orbits" on the switcher, the title, the menu, the keyboard help and /wall, matching its `orbits` setting and `?sky=orbits` links.
- **0.102.2 (22 Nov 2026):** **Files version sits beside "Files".** On wide screens and in the Windows app the version chip moves from the page title ("From Claude") to the "Files" name at the top of the side rail; on narrow screens it stays in the header.
- **0.102.1 (21 Nov 2026):** **One name, fewer captions, version beside the title.** The map is called Constellation everywhere you see it (the switcher, the menu's Map setting and its "Draw sessions as" command, the keyboard help, /wall); the stored setting and links keep their old `orbits` value, so nothing breaks. The grey explanatory line next to the Constellation, Office and Tower card titles is gone (the Key button explains it). Every app page in the menu (Files, Secrets, Claude Control, Windows, Android, Tunnel, RBV) now shows its version as a small chip beside the title, as the app header does.
- **0.102.0 (22 Nov 2026):** **Usage looks like the rest of Claude Control, and says which plan you are on.** The Usage window's tabs are now the same switch as the sky and timeline views (no separate pill), its stat tiles are the Overview tiles (same card, shadow, 12 px labels), its section headings are the panel headings (small caps with the coloured bar), and spacing follows the 4/8 rhythm. A quiet pill beside the title shows your Claude plan ("Max 5x", "Pro"... or "No subscription detected"), and the Weekly card on the Overview carries a small "Claude Max 5x" label. The plan is read from the Claude Code on the server itself (`claude auth status`, kept for 10 minutes, nothing leaves the machine, your email and organisation are never read) and is in `/api/usage` as `plan` for the apps. Set `BOARD_USAGE_PLAN=off` to hide it.
- **0.101.0 (21 Nov 2026):** **The Live feed is a live ticker.** The full-screen Live feed no longer drifts through old history: the newest events stay at the top, new ones slide in and the newest is tinted for a few seconds, a live dot shows "last event 12:04" (the wall adds a clock), and when nothing is new a long list drifts slowly a little way down and then eases back to the live edge, so you are never left in the past. The Live feed card on the Overview and a session's page behaves the same way, but yields to you: no drift while you hover, touch or focus it, a hand-scrolled card stays where you put it with a round Back to live button and returns by itself after 20 s, and reduced motion turns the movement off. The Sessions wall view keeps sessions that need you at the top instead of drifting past them. "newest first" is no longer written in the card header. On the wall pages, Fullscreen is now a small round icon button (F key, Esc; F11 left to the browser or the Windows app). One shared implementation (`boardTicker`) serves both.
- **0.100.1 (21 Nov 2026):** **Shorter wording.** The pill that says a project uses the template now reads "Template - v0.64.0 - Custom" (and "No template" when it is not on it). The gap count stays in the hover text and the amber colour. The header pill now reads "LIVE - 3 Pending" instead of "LIVE · 3 not live yet". Devices and sign-in is now the first row of the menu (it was inside Settings). The Now card no longer spells out "ring = context, tick = auto-compact" (the Key explains it).
- **0.100.0 (21 Nov 2026):** **You are in the Tower.** The Tower now has a figure for the owner among the robots: your profile picture (else your initials) in a round frame in your profile colour, on a bust in the same colour, at a desk at the far end of the control room, with your name on a tag beside the robots' tags. While sessions need you it gets the room's coral ring and a "N waiting" speech bubble; otherwise it breathes quietly (nothing moves with reduced motion or ?still=1). Pointing at it shows your name and "waiting on you: N" (or "nobody is waiting on you"); clicking it does nothing, and it is listed in the hidden list for screen readers. It is drawn on the canvas, so it works in day and night, the wide and tall buildings, a phone's Now room and /wall. The painted pictures are unchanged and the control room's robots simply make room for the desk.
- **0.99.0 (21 Nov 2026):** **Your name instead of "You", settings saved with your profile, session names.** (1) Everywhere the board said "You" for the owner it now uses the profile name (else the first name of the sign-in, else "You"), picture and colour: the Constellation, Tower and Office figure, chat and terminal labels, Files, Secrets, the sign-in and confirm sheets. The profile card is fuller and shows "Signed in as <login>". (2) Settings follow the profile: theme, zoom, layout choices, folded panels, Focus and voice choices are saved on the server (`settings.json`, last write wins per key) and a new device starts with them; localStorage stays the offline copy. (3) Every session shows its tmux session name unless you rename it; Rename is on a session's page and row menu (display only: the tmux session, folder and memory keep their names), with "Reset every session to its tmux name". Audit of today's names: `docs/session-names.md`.
- **0.98.0 (21 Nov 2026):** **Five fixes from using the apps.** (1) Multi-select on a desktop or in the Windows app: the bulk-action bar is now a clear rectangular bar with an accent outline, sitting above the ask bar (it was a small pill that overlapped it), with "N selected", an accent **Open N as a view** and Done; the Select chip carries a check-square icon. (2) The Usage sheet follows the app header: a 56 px bar, a 21 px / 600 title, and the close button is a 44 px round icon button flush to the right edge (it floated beside the title because its alignment rule named a class the button did not have). (3) The Quick prompt button on a phone's pinned row is a rounded rectangle at the text input's radius again, not a pill; the icon buttons beside it stay round. (4) The project page's back arrow is the app header's arrow (same path, 2 px stroke, 22 px glyph in a 44 px round button, no "Overview" text). (5) The template diamond is one drawing in every variant and place: viewBox 12 with whole-pixel vertices so the painted shape is exactly 12 x 12 filled or outline, and the outline carries a faint tint so it has the same visual weight as the filled one; the footer and the project cards on the control row had their own old 16-unit copies and now share it. Tests measure the painted pixels.
- **0.97.0 (21 Nov 2026):** **Phone polish: one Live feed behaviour, a bar that stays put, icon-only Notes, one template diamond, one icon style.** (1) The Live feed is an ordinary foldable panel: the one-line "tick" mode, the "close" chip and the extra hide/feed button are gone; on a phone it starts folded and the chevron opens and folds it (your choice is remembered), tapping an item still opens its session. (2) The bottom bar is pinned to the screen edge on every phone page, whatever the page's height (folded cards, a short page, a project page above its prompt row). (3) Selecting several sessions: the check is a ring at the row's right edge and a picked row is tinted and outlined; nothing sits on the robot. (4) The Notes button on a session page is a round icon (name kept for screen readers); the template diamond is one 12px mark everywhere (filled when on the template, an outline when not) instead of a text glyph, a pill glyph and a badge glyph at different sizes. (5) Icon style: bare glyphs inline, every tappable icon button is a circle of one size (40 px touch, 32 px pointer, 28 px inside panel headers); written down in docs/board.md.
- **0.96.0 (21 Nov 2026):** **One Claude Control icon everywhere.** There is now a single master mark (`branding/claude-control-mark.svg`: eight rays round a core) and one script, `tools/make-brand`, that generates every icon from it: the browser tab and PWA icons, the favicon, the notification badge, the Windows app/title-bar/taskbar/shortcut icon (a multi-size .ico, every size drawn natively), and, through `android-auto/tools/make-icons`, the Android launcher, round, themed and Android Auto icons. The Android app icon (1.9.0) drops the robot head and phone badge so it is the same mark as the page header and Windows (1.6.0). `tools/test-brand-icons.py` fails if any shipped icon stops matching the master. Rules and the full inventory: `docs/branding.md`.
- **0.94.0 (21 Nov 2026):** **Fold any panel, pop out Sessions and Live feed, jump to a feed item's moment.** Every panel on the Overview (Constellation, Last 6 hours, Sessions, Live feed) and on a session's page (Status, Constellation, Live feed, Helpers, charts, timeline) has a chevron in its header: tap it, or the title, to fold the panel to its header and again to open it. A short fade (none with reduced motion), remembered per panel in this browser; a folded header still shows how many sessions need you (or how many helpers run). Sessions and Live feed (Overview) and the Constellation and Live feed (a session's page) each have a Pop out button next to the Constellation's: it opens `/wall?view=sessions|feed` (and `&p=<session>` for one session's own) in its own window, or the same window with Back in the apps; read-only, live, scaled for a TV, with Fullscreen, Cast help and the view switcher, and a long list drifts slowly. Each Live feed item links to its session, which opens its terminal; an item about something older than 10 minutes opens the terminal's History scrolled to the message nearest that time, with it highlighted for a moment (`?p=<id>&at=<time>`; a time older than the history kept lands on the oldest message and says so).
- **0.93.0 (21 Nov 2026):** **Your profile.** One owner profile (name, picture, colour) kept with the sign-in state and used as "You" on every device signed in as you: set it once under Settings > Devices and sign-in > Your profile (upload, replace or remove a PNG/JPEG/WebP up to 1 MB; it is cropped square and its metadata removed; your initials show when there is no picture). Changing it asks for your code. `/api/avatar` now serves it (owner only, revalidated, no stale copy), then the initials badge, then the old `avatar.png`. The confirm sheet shows your picture. No accounts or permissions were added.
- **0.91.0 (21 Nov 2026):** **Phone Overview, Focus and project page.** Session rows use the full width: the tick box and end button are gone from phone rows. Press and hold a row for its menu (now with Select); once selecting, tap rows to pick them and a slim bar offers Open as a view and Done. The Select chip in the Sessions header, and Space on the highlighted row, do the same without a long press. Focus mode: every button is one size and style, Previous and Next are always visible on a phone, and a one-time hint explains changing session. On a project page the Note button moves beside the title, so the pinned row holds Quick prompt, Terminal, Flow and End.
- **0.90.0 (21 Nov 2026):** **One header for every app.** Files and Secrets (and the file viewer) now share the same page header: the same back arrow (or X when the page stands alone), the title with the app's own version beside it (Files now shows its version too, as Secrets does), then help, search and the one accent action on the right (Upload in Files, New secret in Secrets), with the 3-dots menu only where it is needed (Files keeps its search, view and select entries and the Claude Control version there). The bar is the same height, type size, focus ring and 44 px touch targets on a phone and on a desktop; Secrets' buttons no longer shrink to 40 px on a phone; Files' floating Upload button moves into the header. Files and Secrets icons use one stroke weight. Files 1.5.0, Secrets 1.0.2.
- **0.89.0 (21 Nov 2026):** **A tidier Settings and About.** "About & help" is now "About", and it lists Secrets with the other apps; the "The Claude Control family" line under One Development is gone. In Settings, Devices and sign-in sits in Connection next to Sign out, "Map style" is "Map", and the Widgets and Version and updates rows are gone (the app's version is one line in About; updates stay on the app's page in Apps). In the Android app the Microphone row is a real switch that follows the permission (an Allow button until it has been asked), and refreshes when you come back to the app.
- **0.88.1 (21 Nov 2026):** **Fixed: the bottom bar hid behind the prompt row.** At the end of a project page on a phone, Overview, Search and Focus slid up behind the pinned Quick prompt row, as if they had been removed. They now stay at the screen edge with the row above them.
- **0.88.0 (21 Nov 2026):** **Phone session rows, the wall toolbar, terminal failures and accessibility.** On a phone a session's name and status line wrap instead of ending in an ellipsis. The wall's controls wrap, stay on screen and sit at the bottom, clear of the robots. A terminal that refuses or never connects now says "Can't connect to the terminal" with a Retry button instead of a blank pane. The page has a main landmark and a skip link, the view and zoom buttons are bigger (44 px on touch), amber, green and the version text meet 4.5:1 in the light theme, and pinch zoom works again.
- **0.87.2 (21 Nov 2026):** **The pinned prompt row sits above the bottom bar.** On a project page the Quick prompt row is pinned just above the Overview, Search and Focus bar instead of covering it, so both stay in reach.
- **0.87.1 (21 Nov 2026):** **The prompt row stays put on phones.** On a project page the Quick prompt button and the Terminal, Flow, Note and End icons are pinned to the bottom of the screen, so they no longer scroll away with the feed.
- **0.87.0 (21 Nov 2026):** **Voice, with ideas from Booth.** Read aloud clips that stop mid-word are made again at a slightly different pace and the cleanest ending is kept, and every clip now fades out and ends with a little silence so nothing clicks or is clipped. The two Kokoro model files are pinned by size and SHA-256 (`server/speech-models.lock`); `tools/install-speech` checks and retries downloads and `claude-speech --verify` re-checks them. `tools/speech-report [--send]` bundles the voice logs and health into one zip (and puts it in Files). `server/bin/claude-speech-mcp` lets a Claude session speak: the audio is made on the server and delivered to the owner's phone in Files.
- **0.86.0 (21 Nov 2026):** **Tidier session card controls on phones.** The row under a session card is one line of icons: a "Quick prompt…" button (tap it and the prompt box opens, and folds away again when left empty), then Terminal, Flow, Note and End as icons only (40 px targets; the words stay as labels for screen readers and tooltips). Wider screens are unchanged.
- **0.85.1 (21 Nov 2026):** **Smaller back button on phones.** On a project page the "← Overview" button is now just a round arrow on phones (the Overview tab at the bottom does the same job), so the project name and its template icon fit on one line.
- **0.85.0 (21 Nov 2026):** **One Settings page, for real.** Everything the Android app's own "Device settings" screen held (the address, sign out, alerts, usage notifications, buzz, car, voice, permissions) now lives in the one Settings page, in the same style, with voice in a single place. The Windows app's tray options (close to tray, start with Windows, alerts, quiet hours) are in it too. Order: Connection, Appearance, Notifications, Voice, Security, this app, Tools, Developer. The old native screen remains only as a fallback for linking when the board cannot be reached. Needs Android 1.6.0 / Windows 1.5.0 for the app rows.
- **0.84.3 (21 Nov 2026):** **Template badge is an icon on phones.** The "Uses the project template" pill is now a small icon on phones (green diamond: on the template; amber: it has gaps; hollow grey: not on it yet), with the words kept for screen readers and the tooltip. Wider screens keep the full pill.
- **0.84.2 (21 Nov 2026):** **The Apps list only shows apps for your device.** On a phone or inside the Android or Windows app, apps that are not for that device (Tunnel Control and RBV Control on Android, the Android app on Windows, and so on) are no longer listed, not even greyed out. A desktop browser still lists them all.
- **0.84.1 (21 Nov 2026):** **Less crowded project header on phones.** The strip under a project's title now reads in three tidy lines: Overview and the name, then the template badge on its own line, then the 5-hour and weekly usage side by side at equal width.
- **0.84.0 (21 Nov 2026):** **Small-screen and robot tidy-up.** The End sheet fits very narrow screens (buttons stack, nothing clipped). Phone session rows give the name room (name and tokens on one line, request and state on the next; 40 px tap targets). The questions button shows just the number on phones. In Orbits, speech bubbles drawn together no longer cover each other; in the Tower, name tags no longer hide the room signs, and phones draw a little lighter.
- **0.83.0 (21 Nov 2026):** **Fingerprint sign-in (board side).** A phone can confirm "it's you" with its fingerprint instead of the 6-digit code: the phone keeps a key locked behind the fingerprint, the board checks a signed single-use challenge and grants the same confirmation window as a code. Turning it on needs a fresh authenticator code (and a native tap on the phone) and sends you a notice; the code always still works. Needs Android 1.5.0 on the phone.
- **0.82.0 (21 Nov 2026):** **Pop out the robots.** The Constellation (Orbits, Office, Tower) has a Pop out button: it opens a read-only, full-window view at `/wall` that fills any screen, from a laptop to a 4K TV, with Orbits/Office/Tower switching, Fullscreen (F or a double-click), and a note on casting the tab to a TV from the browser's own Cast menu. Controls fade after 3 seconds; nothing in it can act on a session. Inside the Windows and Android apps it opens in the same window with a Back button.
- **0.81.0 (21 Nov 2026):** **One Settings page; a tidier menu.** The separate "Device settings" page is gone: text size, haptics, alerts and the app rows now sit in the groups of the one Settings page (Appearance, Notifications, Voice, Security, then the app's own group, Tools, Developer). Inside the Windows app the menu no longer lists the Android app, and inside the Android app it no longer lists the Windows app (a browser still shows both). The "Keyboard shortcuts" button is gone from About (the ? key still works). Nothing you had set changes.
- **0.80.6 (21 Nov 2026):** **The confirmation window is idle-based.** A code from the authenticator app now lapses only after the chosen time with NO activity, not a fixed time after you gave it: typing in a terminal, taps, clicks and mouse movement keep it alive (hard ceiling 12 hours from the code). Before, it could run out while you were in the middle of typing.
- **0.80.5 (21 Nov 2026):** **"Keep me confirmed for".** In Settings, Devices and sign-in, each device now picks how long a code from the authenticator app lasts: 5 minutes, 15 minutes (still the default), 1 hour, 4 hours or 12 hours. It is per device, so the phone and the PC can differ; changing it needs a current code and is written to the audit log. The Android and Windows apps show the same pane.
- **0.80.4 (21 Nov 2026):** **Phone top bar, second pass.** When changes are waiting to go live, the pill is an amber dot with the count instead of the words "LIVE · 1". On a narrow screen, if the owner's terminal and New project buttons would push the bar onto a second row, the "Claude Control" name steps aside (the sun mark stays) so every button keeps one row.
- **0.80.3 (21 Nov 2026):** **Tidier top bar; the terminal asks for your code when you click into it.** The LIVE pill is now a small green dot (amber or red, with words, when the page is stale or offline); the "N at work" pill stays. On a phone the top bar fits one row, so Files and Secrets (folder and padlock with their counts) no longer wrap. Clicking into a terminal that cannot take typing yet now shows the "Confirm it's you" sheet (at most every 15 seconds). The test runners use an empty sign-in config and their own audit folder.
- **0.80.2 (20 Nov 2026):** **Terminal asks for your code instead of ignoring your typing.** With sign-in on, a terminal takes no keystrokes until you have given a code from your authenticator app (15 minutes). Opening or clicking a terminal now shows the "Confirm it's you" sheet when that is needed, at most once a minute.
- **0.80.1 (20 Nov 2026):** **Sign-in: a way in to set up the authenticator.** With a signed-in device but no authenticator yet, Settings, Devices and sign-in asked for a code from an authenticator that did not exist, a dead end. It now offers "Set up the authenticator", which opens the sign-in page's authenticator step.
- **0.80.0 (20 Nov 2026):** **Sign-in review fixes, server side (sign-in is still off by default).** The web terminal under sign-in `on` works in a browser again: it no longer lets ttyd compress frames, which made every browser terminal close. Refusals now say why: "device_required" (no device token), "device_invalid" (a token that is wrong or revoked) or "not_owner" (not you on Tailscale); a failed Tailscale lookup is retried after 10 seconds instead of 10 minutes. The terminal page can only be framed by Claude Control itself. **Changed with sign-in off too:** the terminal now needs you (the Tailscale owner, or a tool on the server with the local token); before, any tailnet login reached it. A keystroke message that is half sent when the authenticator code lapses is cut off, a message over 4 MB closes, and empty frames are dropped. The sign-in page's "next" address can no longer be bent to another site with a tab character. The board answers 421 to a Host that is not its own (loopback, box, its tailnet name, or one listed under `hosts` in board.json) on the sign-in API, the terminal and every state-changing route; if the tailnet name cannot be read it allows everything and logs that once. Tests: `tools/test-board-term.py`, `test-board-auth-http.py`, `test-board-signin-next.js`.
- **0.79.0 (20 Nov 2026):** **The web terminal can now sit behind sign-in (phase 5; sign-in is still off, and with it off the terminal behaves exactly as before).** The board gains its own /term relay (HTTP and WebSocket) in front of ttyd, which stays on loopback. With sign-in `on`, viewing a terminal needs you (your Tailscale identity) and a signed-in device; typing needs a recent authenticator code on top: without it the terminal is read-only (keystrokes are dropped, resizing and output still work), with it keys flow as usual. The open connection is re-checked every second, so revoking a device closes its terminals within a few seconds and a lapsed step-up makes the terminal read-only again; a connection opened while sign-in was off is closed when it is switched on (the page reconnects through the check). The WebSocket needs a matching Origin, frames over 1 MB end the connection, and at most 24 terminals run at once. `claude-control auth mode off` restores direct access with no restart. The cut-over is one `tailscale serve` change, written as `tools/install-term-proxy` (not run by this release). Tests: `tools/test-board-term.py` (a fake ttyd and a throwaway board).
- **0.78.0 (20 Nov 2026):** **Sign-in screens (phase 3; sign-in is still off by default, and with it off the only new thing is one Settings row).** A /signin page walks the first device through the server's one-time code, ten recovery codes shown once (copy button, an "I've saved them" tick), and the authenticator with a QR drawn in the page (no library) plus the plain key; a second device asks to sign in, shows a short code and finishes by itself once approved. A "Confirm it's you" sheet (a bottom sheet on a phone) opens whenever an action needs a fresh code, takes the 6-digit code or a recovery code, then retries the action once; Ask, answer, End, Secrets, app downloads and Devices are covered. Settings > Devices and sign-in lists devices (this one marked), renames, revokes, replaces the authenticator and signs out everywhere; a banner on the Overview offers to approve a waiting device. Tested in a real browser at 390 and 1440 wide, light and dark.
- **0.77.0 (20 Nov 2026):** **The sign-in layer is tougher (still off by default; with it off nothing changes).** Fixes from the independent review. The very first device can no longer be enrolled by anyone who merely has your Tailscale identity: `claude-control auth bootstrap --out FILE` (or `--telegram`) makes a one-time code, good for 10 minutes, that the first device and the first authenticator setup must present (it is never printed or logged). Wrong-code limits now count per device and are checked before anything is read, so two requests at once cannot both slip through, a thief hammering one device can no longer lock you out of step-up (it gets that device signed out instead), and you can always revoke it from another device or the server. The command line and the board can no longer overwrite each other's changes (a revoke can't be undone). A damaged `board.json` can no longer crash the board or silently switch sign-in off: it stays on, is noted in the audit log, and `claude-control auth mode off` repairs it. With sign-in `on`, you (on your Tailscale identity) can read the Overview without a device again, as the apps and the car companion need until phase 4. The authenticator code used to confirm setup can no longer be replayed. The pending-request list is capped per caller, `claude-control auth requests [--clear]` shows and empties it and `auth reset` clears it. The audit log writes repeated refusals once a minute and rotates at 512 KB. Tests: `tools/test-board-auth.py` and `tools/test-board-auth-http.py` (a regression test per finding).
- **0.76.0 (20 Nov 2026):** **Signing in can now be switched on, but it is still off.** The sign-in core gets its enforcement and its web API (phase 2). With the switch `auth` on, every request is checked before it runs: a device that has not signed in gets "device_required" and a sensitive action (typing into a session, revealing or sending a secret, ending a session, an app download, the devices list, approving a device) without a recent authenticator code gets "stepup_required"; the board's own owner, X-Board and same-origin checks still apply on top. Every route now has a class (public, read, owner or sensitive), and a test fails if a new route is added without one. New under /api/auth/: ask to enrol, approve with a short code, collect your token once (also set as a private cookie), step up with an authenticator or recovery code, set up the authenticator, list, rename, revoke and sign out every device. The very first device can enrol itself with no approval (and is shown its recovery codes once); that cannot be repeated once any device exists, even after a sign-out. A new device and several wrong step-up codes send you a short Telegram note (a name and a time, never a code). New: `claude-control auth mode off|observe|on` (takes effect at once; refuses `on` until a device is enrolled and the authenticator is confirmed, unless --force), `auth approve CODE`, `auth check`, `auth token-file`. Tools on the server reach the board with the private local token. The terminal is not covered yet (phase 5) and there is no sign-in screen yet (phase 3): leave `auth` off. Tests: `tools/test-board-auth-http.py`.
- **0.75.0 (20 Nov 2026):** **Groundwork for signing in to Claude Control; nothing changes for you yet.** A new sign-in core (`board_auth.py`) can enrol devices with signed, revocable tokens, approve a new device with a short single-use code, check an authenticator-app code (standard 30-second, 6-digit TOTP, never accepted twice) as a 15-minute step-up, keep single-use recovery codes, slow down repeated wrong codes, and write every sign-in event (never a code or token) to its own audit log. The switch `auth` (off, observe, on) defaults to off and this release enforces nothing: with `observe` it only writes down what it would have blocked. New: `claude-control auth status | devices | revoke <id> | reset --out FILE` (reset works on the server only and writes the new recovery codes to a private file, never to the screen). Tests: `tools/test-board-auth.py`.
- **0.74.1 (20 Nov 2026):** Deleting or pruning an item from the command line now also removes its copy in ~/Inbox, and the file viewer no longer reformats JSON holding very long numbers or huge exponents (it would have rounded them).
- **0.74.0 (20 Nov 2026):** **The old bridge inbox is an archive now.** Received files are no longer copied into the retired bridge's inbox folder, and `claude-control inbox` lists what is in Claude Control instead of reading that folder. The old folder stays on disk, read only; everything in it is already in Files.
- **0.73.0 (20 Nov 2026):** **Secrets and the Telegram link are more dependable.** A secret sent to you when no phone or browser has alerts switched on now reaches you on Telegram (its name and where to reveal it, never the value). The Telegram connection tries IPv4 first and gives up on a silent address after 10 seconds, so a half-working route no longer stalls alerts or makes `/sessions` slow. `claude-control repair-links` and the bridge import ran for real: every store file now holds its own bytes, and the old bridge names are searchable aliases.
- **0.72.0 (20 Nov 2026):** **Tower: a third way to watch your sessions.** Beside Orbits and Office, the map now has **Tower**: a cutaway building, modelled and lit in 3D, where every session is a robot and every room is a state. A session that needs you stands in the **Control room** (top, glowing red, with a ! over its head); working sessions are in the **Workshop** at holo-screens, amber with a clock when a step runs long; idle ones wait in the **Lounge**; sessions idle for over ten minutes, or ended, sleep in the **Charging bay**. When a session changes state its robot walks to the glass lift, rides to the new floor carrying a glowing crate and walks to its place. Helpers are small robots beside their session (three at most, coloured by kind) and cheer when they finish. Each room shows its count, each robot a name tag in its state colour; hovering shows the same details as the other styles, and a click (or shift-click for a group) opens the session exactly as before. Dark theme gets the building at night with neon, light theme gets it by day. A wide panel shows two floors side by side; a phone gets a four-floor tower. Choose it with the Orbits / Office / Tower buttons, the V key (now steps through all three), the menu's Map style or `?sky=tower`; the choice is remembered on that device. With reduced motion (or Android's Remove animations) it is a still picture with the same rooms, badges and tags, and a state change moves the robot at once. It draws nothing while the tab is hidden or another style is chosen, runs at 30 frames a second at most, uses a plain 2D canvas (no WebGL, so it is the same in the Android and Windows apps), and screen readers get a list of every session with its state and room. The pictures (0.8 MB in all, served by the server, nothing from outside) are fetched only when Tower is first chosen. How the art is made: `tools/tower-art/` (Blender). Tests: `tools/test-board-tower.py`, `tools/test-board-tower-ui.js`.
- **0.71.0 (20 Nov 2026):** **Every window and sheet opens, closes and behaves the same way, and nothing behind one can be reached.** Before, some had a back arrow, some a "close" or "Done" word, some an X, some closed when you clicked outside and some did not (New project had no Esc and ignored a click outside). Now: sheets and windows (Open a session, Pick from Files, New project, Notes, Needs, Usage, the key, Keyboard shortcuts, the Android app sheet) have one X in the corner, close on Esc and on a click outside, and the phone's Back closes just the top one. A page inside the menu drawer has a back arrow and no X (the X is on the first page of the drawer only). A confirm (End session, End idle sessions) is Cancel plus a button that says what it does, and a click outside it does not dismiss it; when ending several sessions has finished it shows an X instead of "Done" and "Close". New project ignores a click outside once you have typed in it. While any of these is open, everything behind it is switched off: you can no longer Tab into the session names, the Live feed or the header and press Enter, a screen reader no longer reads the page behind, and the page does not scroll. Tab stays inside the window and goes back to the button you opened it from when it closes. A test opens each one on a laptop and a phone and proves all of this.
- **0.70.0 (20 Nov 2026):** **Files: what you delete stays deleted, Files keeps its own bytes, and the review's other holes are closed** (Files 1.4.0; from the independent review of 20 Nov). (1) A file imported from the old bridge and then deleted (or removed by the keep-days or size rule) is no longer imported again by the next 15-minute run: every import is also written to an import ledger in the store that deleting never touches, and only `claude-control import-bridge --reimport` brings a deleted file back. (2) Files no longer shares disk blocks with anything outside it: imports and the ~/Inbox copies of what you send are real copies (instant copy-on-write ones where the disk supports them), so a script that overwrites a published page, or an edit made in ~/Inbox, cannot change a stored item behind its back. `--link` stays as an explicit opt-in. A new `claude-control repair-links [--dry-run]` gives every older hard-linked file in the store its own copy (checked byte for byte, swapped in atomically). (3) Claude Control and Files cannot be put inside another website's frame any more (`frame-ancestors 'self'` and `X-Frame-Options: SAMEORIGIN` on every response; our own viewer and terminal frames keep working). (4) A caption, title or name containing `<!--` and `<script` can no longer blank the Files page: every blob of data embedded in a page is now escaped the same careful way. (5) Deleting an item, pruning, and the size limit now also remove the copy in ~/Inbox and the copy Files made in the bridge inbox (never a file the bridge owns, never one you have edited since), so space is really freed. (6) A file you send from Telegram now also lands in ~/Inbox, like an upload. (7) `claude-control put` and `tell-owner` now reach you even when no phone has alerts on: when every chosen way fails and Telegram is set up, the notice goes to your Telegram chat (the file itself up to 20 MB, otherwise the link); the receipt says it was a fallback, `--wait` reports DELIVERED, and `claude-control health` counts that as fine (degraded only when every way failed). Also: `claude-control inbox` lists a file once when two inbox folders are the same folder; a file name with non-Latin letters no longer breaks a download; the viewer no longer rounds very large whole numbers when it tidies JSON; the Telegram service stops at once on a stop request instead of finishing a long back-off; a store read from two threads at once is locked. Tests: `tools/test-board-review.py` (new), `tools/test-board-history.py`, `tools/test-board-upload.py`, `tools/test-board-telegram.py`, `tools/test-board-notify.py` updated honestly where they asserted hard links.
- **0.67.0 (20 Nov 2026):** **Telegram sending to Claude Control now works both ways: what you send the bot lands in Files** (pass B of retiring the claude-bridge; not switched on by this release). A new small service, `claude-telegram`, listens to your Telegram chat and nobody else's: a message from any other chat is ignored, counted and never answered or saved. A photo (the largest size), file, video, audio or voice note, with its caption, is saved in Files as an item from you, and the bot replies "Saved to Files: <name>" (with a link only when an address is configured). Plain text that is not a command is saved as a note. The same photo sent twice never makes two items. Telegram only lets bots download files up to 20 MB, so a bigger file gets a short reply saying so. The commands `/sessions` (which projects are alive), `/reconnect <project>` and `/help` work through the same reconnect spool the bridge used, and are listed in Telegram's / menu. The bot's token and chat id are read from `~/.config/claude-board/telegram.env` (mode 600), never typed into chat. It backs off when another poller is using the bot (HTTP 409) or Telegram says slow down (it waits as long as Telegram asks), and `claude-control health` shows `telegram inbound: running` with the last message time, how many messages from other chats were ignored and the last error kind (never the token); `claude-control logs` now includes the service. Install with `tools/install-telegram` (`--dry-run` shows what it would do); the steps and the way back are in `docs/telegram.md`. Tests: `tools/test-board-telegram.py` (new, a fake Telegram, no real network).
- **0.66.0 (20 Nov 2026):** **Files can find everything the bridge held, and shows scripts properly** (Files 1.3.0; the first pass of retiring the claude-bridge). Search now looks in From Claude and From you at once, says how many are from each, and also matches the name the bridge gave a file (including the `20260610T160742Z_` date stamp), the other names and captions of files that were byte-for-byte the same (47 of them lost their second name before; they are kept as aliases now), and a pasted old bridge link. Old bridge links (`/in/<name>`, `/out/<name>`, `/raw/<name>`, `/item/<box>/<name>` and `/#<name>`) open the matching item in Files, or Files already searching for the name when nothing has it. Files imported from the bridge now show on project and group pages too. The two re-published pages `level-editor.html` and `chart-editor.html` get the addresses `/s/level-editor` and `/s/chart-editor` and a re-publish is a new version of the same item; the bridge's one favourite, the "HA Test Report" link, is carried over as a pinned link. A timer unit (`tools/install-import-bridge`, not switched on by this release) runs `claude-control import-bridge` every 15 minutes until the bridge is retired; the leaked-token file stays out of Files. The viewer colours code with a small built-in highlighter (no downloads): PowerShell, shell, batch (`.ps1 .sh .bat .cmd`), Python, JavaScript, JSON (still beautified), YAML, TOML, INI, CSS, HTML and XML (as source, never run), SQL, Lua, C-style languages and diffs, in light and dark; Markdown still opens formatted with no scripts; a web page has a View source chip; a `.url` has an Open link button. New commands: `claude-control health [--json]` (notifier, whether Telegram's token and chat id are set (names only), whether Telegram inbound is running (not yet), the last delivery, Files counts; exit 1 when degraded) and `claude-control logs [n]`. Telegram sending now reads `~/.config/claude-board/telegram.env` when it exists. Tests: `tools/test-board-files.py` (new), `tools/test-board-history.py`, `tools/test-board-files-ui.js`, `tools/test-board-viewer.js`.
- **0.65.0 (20 Nov 2026):** **Secrets keeps its tabs for secrets.** The "How it works" explanation no longer sits inside For you, To Claude or Activity. It now lives behind a round ? button in the Secrets header (named "How Secrets works"): it opens a sheet with the same commands (`claude-control secret put`, `get --out`, `get --stdout`), closes with its X, a tap outside or Esc, and puts focus back on the ? button. The header stays on one row on a phone. Secrets is now 1.0.1. `tools/test-board-secrets-ui.js` checks the tabs hold no explanation, the button, the sheet and its three ways to close, at desktop, 390px and the zoomed phone.
- **0.64.1 (20 Nov 2026):** **The One Development badge.** Claude Control now carries One Development's gold badge. About & help ends with the badge and the name as text (no link), and the menu has a small footer with the same signature; the badge sits on its own dark disc so it reads in light and dark. On a cold load the owner sees a short intro (about 2 seconds, no sound): the badge's gold ring lights up and settles, then it fades into the board. It plays once per browser session, never on a reload, never loops, and a tap or key skips it. Anyone else, anyone who asks for less motion (or Save-Data, or has a slow connection) sees the still badge for about a second instead, and a visitor never downloads the clip. The Android and Windows apps keep their own loading screen and do not play it. The badge files (a true circle, 32 to 512 px, PNG and WebP) and the 110 kB clip are served from the board's own files; the cropped masters are kept in `branding/one-development/`. Android app 1.3.3 adds the signature to its About card. Tests: `tools/test-board-intro.py` (sizes, circular alpha, no audio, small) and `tools/test-board-intro-ui.js`.
- **0.64.0 (19 Nov 2026):** **The product is called Claude Control, not "the board".** Everything you read in Claude Control (page text, buttons, messages, the Ask panel and its answers, notifications, spoken lines, the menu, Settings, Files and Secrets, the Android and Windows apps, the command-line help) now says "Claude Control" where it used to say "the board". The main live page is called the Overview. Nothing else changed: saved settings, addresses, commands, folders and the `claude-board` names are exactly as before.
- **0.63.1 (19 Nov 2026):** **A phone's header no longer wraps.** Below 520px wide (every phone, and the 140% zoomed 278px layout) the header's Files and Secrets buttons show only their icon, in a 40px touch target with the count badge on its corner (99+ at most), and keep their labels as the screen-reader name and tooltip; the owner's picture is hidden on phones (kept on desktop, where it fits). `tools/test-board-menu.js` checks icons only, targets, badges and no picture on a phone, and words and picture on a desktop.
- **0.63.0 (19 Nov 2026):** **Settings and Device settings.** The menu now has two settings pages that look exactly alike. Settings holds what follows you everywhere (theme, map style, chime, voice, tools, developer). Inside Claude Control for Android or for Windows, a second row, Device settings ("This Android phone" / "This Windows PC"), holds what belongs to that device: text size, haptics, the app's own alerts line, the version and updates, and a link to the app's own options (the phone's link to the server, usage, the car). Those rows are no longer on Settings, so nothing appears twice; in a plain browser there is only Settings, with everything on it as before. The small settings button on the Android and Windows app pages is gone. Android app 1.3.1 calls its own screen Device settings. Also gone from the menu: the "Key to the board" row in About & help and the "Show other apps" switch (apps that are not for this device now always sit in the list, muted and last).
- **0.62.12 (19 Nov 2026):** **`board-share` is now `claude-control`.** The command-line tool (put, get, inbox, secret put/get/…) has the product's name; every message, page and test uses it. The old name still works as a thin alias, so nothing that calls `board-share` breaks.
- **0.62.11 (19 Nov 2026):** **One session card everywhere.** The sessions inside a group page (My Game's integrator, director, visual and so on) now use the same condensed card as one project's page: a headline, a step bar with its ETA, one context gauge, helpers as chips, the long tail under Details, and a short "SA › integrator" name. The old card layout and its unused styles and code are gone; at 140% zoom the model label is dropped rather than cut.
- **0.62.10 (19 Nov 2026):** **The Ask bar stands out.** A soft accent halo, border and fade lift the docked Ask bar off the board (stronger while you type); on a phone it now has its own gap above the bottom bar so the last card scrolls clear of it.
- **0.62.9 (19 Nov 2026):** **Secrets, an app of its own.** The single-use secrets vault leaves Files: it has its own button in the header beside Files (with a count of secrets sealed for you), its own page at `/secrets/` that installs on its own, its own place in the menu's Apps list, and its own version (Secrets 1.0.0, in What's new). Each secret shows its name, direction (to you or to Claude), whether it is waiting or handed over, its age and a live countdown to when it destroys itself. Reveal once keeps the value hidden until Show, offers Copy and clears itself after 30 seconds; New secret picks how long it lives and can hand the command to a running session in one step; an Activity tab lists every secret made, read, handed over, discarded or expired (names and times, never values). Files keeps a one-line link to it, and old `/files/?secret=` push links redirect.
- **0.62.8 (19 Nov 2026):** **The board knows which app it is in.** Inside Claude Control for Android or for Windows, the menu's Apps list shows only that app's own entry (the plain "Claude Control" entry is hidden; in a browser it stays), the heading shows the app's own version (for example v1.2.10) instead of the board's, and the name reads "Claude Control for Android" or "for Windows". A browser looks as before.
- **0.62.7 (19 Nov 2026):** **Re-score fixes.** The car approves only a short list of read-only commands (a cut-short or multi-line command, Edit and Write all go to the phone); the board marks a cut command with "…" and a line break with "↵". The Ask panel fits a phone (close button always visible, wrapping chips), Ask answers an idle session's open progress line with its step and ETA, phone session rows show readable names (group sessions as "SA › integrator"), the desktop Ask bar no longer covers the timeline, session card buttons wrap, and the terminal Voice sheet uses Settings' labels with a link to Settings > Voice. Android 1.2.7.
- **0.62.6 (19 Nov 2026):** **Fixes found on a real Android Auto head unit.** The board read the first line of a permission
  dialog, which could be Claude's own hint ("Tip: auto mode…"), so the car's Approve showed the wrong text. It now reads the
  command from between the dialog's two dashed lines and says nothing when unsure; the car refuses to approve anything it
  cannot read. Android 1.2.6: session text no longer cut mid-word, the All grid shows "+N more" instead of hiding sessions,
  shorter Ask and microphone messages, one-line toasts, and Needs-you rows show the command.

- **0.62.5 (19 Nov 2026):** **Safer in the car, tighter everywhere.** The board now sends the real command of a permission
  prompt, so Android Auto's Approve shows and reads it (and refuses risky or unknown ones); Reply can no longer type into a
  permission prompt. Ask treats "reset the repo", "force the push", discard, uninstall and shut down as destructive and
  re-checks edited text; the microphone has one owner even on a double tap; the terminal waits for its font and size before
  it appears; Settings gains a Voice group, keeps one About, and the phone menu hides apps that are not for it. Apps:
  Android 1.2.5 (safer car approvals, tidier Settings status), Windows 1.3.3 (Paste works in the terminal and Files).

- **0.62.4 (19 Nov 2026):** **Tidier menu and Settings, a calmer terminal, a redesigned car.** The hamburger menu is down to
  11 rows in three groups, with one Settings page (Alerts, Voice, Display, Android options, a Developer group, About with
  a simple What's new). Each app has one Latest/Current row for this device, one Update button or "You are on the latest
  version", and a Details link; the Update tag shows only when a newer version really exists. The terminal no longer
  jitters when it opens: it appears once its size and first text have settled. Tapping a session's own robot opens the
  terminal every time, not just once. Android 1.2.4: a redesigned Android Auto (robot avatars with progress rings, a
  grid home, a hero session screen) and a cleaner native Settings and Apps screen.

- **0.62.3 (19 Nov 2026):** **Round two: motion, a working microphone, and a calmer Ask.** Rings ease and count up, a
  "N at work" strip appears in the header only while something is working, cards fade out as they go and panels
  animate closed (all off under reduced motion, in a hidden tab, and with `?still=1`). One microphone owner
  (`window.boardMic`) now serves dictate, Listen, Conversation and the Ask bar, so two captures never fight over the
  mic ("Could not start audio source" on Android); a busy mic says so plainly. Ask shows examples from your live
  sessions, has an `A` shortcut, and its errors say what to do. Apps: Android 1.2.3 fixes the microphone in Android
  Auto (the car library's `app-projected` part was missing), adds ETAs and a calm all-clear in the car and a finished
  Apps screen; Windows 1.3.1 has richer tray states, a connecting screen with backoff, one toast for several
  needs-you alerts, and remembers its window.

- **0.62.2 (19 Nov 2026):** **Family Game Night is no longer listed in Claude Control.** Its Apps-menu row and page, its
  What's new entry and its row in the Android app's Apps screen are gone (the Android app moves to 1.2.1, not yet
  published). The Claude project called family-game-night is unchanged, and so are its published releases in
  app-releases.

- **0.62.1 (19 Nov 2026):** **The pill beside the logo tells you when changes are not live yet.** It keeps "LIVE · push"
  when everything you have built is running and published; otherwise it turns amber ("LIVE · 2 not live yet") and a
  tap lists exactly what is pending and the command for each: board code changed on disk (restart the board), commits
  or edits not pushed to GitHub, and an Android or Windows app version in the repo that app-releases does not have
  yet. A stale or offline link still takes priority.

- **0.62.0 (19 Nov 2026):** **A premium pass across every surface, and Ask Claude Control.** *Board:* a slimmer menu
  (Board, Apps, Settings, Tools, About & help) with Alerts as a proper switch row; apps that are not for this device
  (the Android app on Windows; Tunnel, RBV Control and the Windows app on Android) are muted with a reason and no
  install action; "CC Companion" is now "Claude Control for Android"; Family Game Night is in Apps. The terminal
  panel's title bar is name, note, mic, Voice, More and Close; **one Voice control** (Tap to talk, Listen to replies,
  Conversation) replaces the separate speaker and headset, and Conversation takes the speaker and microphone while it
  runs. A calm sheen on working cards, eased panels and press feedback (all off under reduced motion, paused in a
  hidden tab). **Ask Claude Control**: a bar on the overview to ask for a status or ETA (never invented) or to tell a
  project's own session to do something (confirm card first, nothing is sent until you press Send; no model is
  called, so no usage). A `]` in an attached file's name no longer breaks `[attached: ...]`. *Apps:* Claude Control
  for Android 1.2.0 (Android Auto opens on Needs you with Approve, Ask Claude Control in the car, an Apps screen,
  loading and offline states, first-run card) and Claude Control for Windows 1.3.0 (grouped tray, Tunnel and RBV
  launchers, session toasts open that session, a pulsing tray icon while agents work).

- **0.61.0 (19 Nov 2026):** **Claude Control moves to its own project, `~/projects/claude-control`.** The board, web
  terminal, speech service, tray, Windows app and Android app left the project template with their full history
  (`plugin/bin/` is now `server/bin/`). The version continues from 0.60.0 so the apps and What's new never go
  backwards; it is now this repo's `VERSION`, and What's new reads this file. The template (profiles, the
  `baseline-check` fallback, `PROJECT_FILES_VERSION`) is read from `~/projects/new-project-template`
  (`BOARD_TEMPLATE_DIR`). Nothing changes for anyone using it: same address, same controls.

- **0.60.0 (18 Nov 2026):** **Claude Control for Android 1.1.0: updates keep Android Auto, "Claude Control" in the car,
  the board knows the app, native "needs you" alerts** (branch `android-next`). Android Auto lists a sideloaded car app
  only while Play is its recorded installer, so when UnknownAuto (`com.mag.unknownauto`) is on the phone "Get the
  update" hands the size- and SHA-256-checked APK to it (FileProvider `content://`, read-only grant) instead of
  installing it itself; without UnknownAuto it installs as before and warns that Android Auto may drop the app. The
  car's tile and titles say "Claude Control" (was "CC Companion"). The board reads `ClaudeControlAndroid/<version>` as
  `boardHost.kind` `android`: no web-app install card, install command or Web Push switch inside the app, the Apps
  list's Claude Control row says "Android" with the app's version, and the menu has **App settings**. The WebView gets
  no Web Push, so the app's usage refresh now alerts each session that starts waiting on you (opt-in, from
  `/api/usage`'s `needs`, which now carry `id` and `since`), and takes the alert back once it is answered.
- **0.59.0 (18 Nov 2026):** **Claude Control for Android, one native APK** (app 1.0.0, branch `android-native`).
  the owner: *"convert the PWA version of this app on the Android into a full Android native Android device app instead so
  that the companion app can actually be migrated into just the one Android APK."* CC Companion (`android-auto/`)
  becomes Claude Control by One Development: its launcher tile opens the linked board full screen in a WebView held to
  the board's origin (other links open in the browser), with the microphone for the board only, sound without a tap,
  uploads, downloads, lasting storage, Back, and a native "Can't reach the server: is Tailscale on?" page with Retry.
  The old screen becomes Settings (icon long-press, error page, `ClaudeControlAndroid.openSettings()`) and can remove
  the old Chrome-installed web app. Usage notification, widgets, updates and the car are kept. Same package and debug
  key, so it installs over CC Companion. Board side unchanged; follow-ups in `docs/plans/2026-11-18-android-native-app.md`.
- **0.58.7 (18 Nov 2026):** **Conversation Flow: In the car.** the owner, on Android Auto over Bluetooth: *"Your voice
  doesn't come through the car speaker, but it does say, do you want the details? That's the only part I actually
  hear."* Since 0.58.5 the mic is closed while a reply is read, so the phone plays it on the media route, which the
  car (on the call route) does not play; "Want the details?" came after the mic reopened, so it was heard. A new
  "In the car" setting (`board-voice-flow-car`, Off by default) keeps the mic open while replies are read, so they
  take the call route the car plays; voice barge-in still follows "Interrupt by voice" and the make-up gain stays.
  It is a row in the terminal's voice menu and a car button on the Flow bar (green when on; turning it on mid-reply
  reopens the mic at once). Off is 0.58.5 behaviour.
- **0.58.6 (18 Nov 2026):** **Conversation Flow in one tap.** the owner: *"it is a bit laborious to have to open the
  terminal window for the session, then go into the menu options and then choose conversation flow. it would have
  been a lot easier to somehow have a button that I can press to go straight to conversation flow for the current
  session that I am viewing."* A headset button ("Conversation Flow") now sits in every open terminal's title bar,
  beside Read aloud, and on the session's card (next to Terminal; it stays when the terminal is open). One tap starts
  Flow for that session through the same start as the menu (the tap is the gesture the mic needs); it lights green
  while Flow is on, and a second tap, or the Flow bar's off, turns it off and unlights every headset. Owner only.
  On the narrowest phones (under 300px wide) the title-bar buttons are 29px wide, so Close still fits.
- **0.58.5 (18 Nov 2026):** **Conversation Flow: louder, one voice.** the owner: *"can it be any louder? … in our tests
  it came out of a different set of speakers"* and *"still working … is not the same voice"*. With the mic open the
  phone/PC plays the page at call volume; the device tests played with it closed. Now the mic is closed while a reply
  is read and reopened straight after, unless "Interrupt by voice" is On (now Off by default, shown "Off (louder)"),
  and replies go through a compressor with 2.2x make-up gain. Progress and read-back lines use the chosen voice too.
- **0.58.4 (18 Nov 2026):** **Conversation Flow says why a read was silent.** the owner: *"I've got your response, but I
  didn't hear you speak."* The server side worked (reply found at once, its spoken part prepared, the speech service
  makes the audio in about 3 s), so the silence was on the device, where the flow kept its log only in the page.
  The playback now logs each piece (fetched, decoded, started, the audio context's state), shows a toast when a reply
  cannot be played, and after each read sends that log to the server (`flow-tests/<time>-live.json`, newest 30 kept).
- **0.58.3 (18 Nov 2026):** **Usage after a banked reset.** the owner: a banked reset on claude.ai took the weekly to
  ~67% and the 5-hour to 0%, but the usage monitor kept showing 98%. `usage-weekly-warn` (project-improver) raised
  the newest reading to the highest one with the same reset time, on the belief that a used % only rises within a
  window; a banked reset lowers it without moving the reset time, so idle sessions' hours-old 98% won. It now only
  lets readings from the last 20 min raise it. Here, `board_usage.window` takes the burn rate from the samples after
  the last drop, so the projection does not read a flat 0%/h across 98 -> 67.
- **0.58.2 (18 Nov 2026):** **Tunnel Control shows Running.** the owner: *"claude control can determine when the RBV
  Control app is 'running', but it doesn't seem to show 'running' when the Tunnel Control app is open"*. RBV's
  running state comes from its reverse tunnel listening on the server; Tunnel Control only makes local (-L) forwards, so
  nothing on the server shows it. Claude Control for Windows 1.2.1 now reads the process list (Toolhelp snapshot) with
  the Add/Remove Programs scan every 2 min and reports `running` per family app (POST /api/control/apps/report gains
  an optional bool), again every 5 min while it runs; the board believes it for 12 min (`RUN_FRESH`), so a sleeping PC
  drops back to Installed. RBV reported running with its tunnel down reads "Running … its tunnel to the server is not up".
- **0.58.1 (18 Nov 2026):** **Tray numbers stay coloured.** the owner: *"the usage icons in the tray are coloured, but
  they seem to go grey after a while?"* The board marks a usage reading stale after 30 min, because it only
  refreshes when a Claude session runs, and the tray drew stale (and board-unreachable) readings grey. Claude
  Control for Windows 1.2.0 now keeps the last figure's colour (nothing new is used while no session runs), shows
  0% once a limit's reset time has passed, and says "As of 40m ago (no session since)" in the tooltip; grey only
  before the first reading. `windows/internal/usage` `State.Pct/BandOf`, `windows/internal/icon` `FaceOf`.
- **0.58.0 (18 Nov 2026):** **Apps update from app-releases on GitHub.** the owner: *"I have a repo called app-releases
  which may be a better location to store the releases and allow for all the apps to check and update from ...
  update all the apps to use this as the source."* The public repo `owner/app-releases` holds `apps/<id>/`
  (README, CHANGELOG.json, latest.json) and one GitHub release per build (`<id>-v<version>`); its `tools/publish`
  checks the changelog, scans for secrets and writes latest.json. Contract: its docs/RELEASES.md; here
  docs/specs/app-releases.md. Claude Control for Windows 1.2.0 checks GitHub's latest.json first (Go `update.Pick`,
  board only when GitHub is unavailable; a wrong answer stops). CC Companion 0.5.0 downloads, checks size and SHA-256
  and installs in-app (PackageInstaller), GitHub first, board as fallback. Both publish tools gain `--github` /
  `--github-dry-run`. The board (`board_releases.py`) reads raw latest.json (10-min cache, 3 s, real board only;
  `BOARD_APP_RELEASES_BASE` for a stand-in or `off`), offers the newer of GitHub and the server on the menu with
  "From the server" beside it, and shows "from app-releases" and the app's README. Tests: test-board-app-releases.py,
  test-board-app-releases-ui.js, windows/internal/update github_test.go, android AppReleasesTest + PhoneAndReaderTest.
Every release adds its entry here, newest first, as `- **x.y.z (d Mon yyyy):** **Title.** …`: the board's menu shows
the title and the first plain sentences as Claude Control's "What's new" (so lead with what changed for the owner; tests,
routes and file names further down are left out). A release that bumps another app's version adds that app's entry
too: `board_files.FILES_CHANGELOG` for Files, `windows/CHANGELOG.json`, `android-auto/CHANGELOG.json`
(`docs/specs/app-changelog.md`). `tools/test-board-changelog.py` fails while any current version has no entry.

- **0.57.0 (18 Nov 2026):** **What's new, for every app.** Each app's page in the menu has a What's new row with its
  newest version and title; it opens that app's changelog, every version newest first with its date, title and a few
  plain lines, ten at a time with Show older. About has Changelog: all apps, every entry tagged with its app. Where the
  board knows the version a device has (CC Companion as seen, the Windows app inside itself or as reported, Tunnel and
  RBV Control as reported), the newer entries are marked New and the row counts them. the owner: *"a change log for all
  the apps would be a good addition"*. One contract for all six apps (`docs/specs/app-changelog.md`: `changelog.json` =
  `{app, entries: [{version, date, title, notes}]}`, newest first; an entry may be `server_only`). Sources: Claude
  Control from these Changes entries (title and the first plain sentences, code and tests left out; cached by mtime),
  Files from `board_files.FILES_CHANGELOG`, Claude Control for Windows and CC Companion from `windows/CHANGELOG.json`
  and `android-auto/CHANGELOG.json` (back-filled; their `tools/publish` copy them beside the build as `changelog.json`),
  Tunnel and RBV Control from the `changelog.json` their own projects publish beside `release.json` / `RBVControl.json`
  (until then: "No changelog published yet" and the release's notes). New owner-only route `GET
  /api/control/apps/changelog?app=<id>|all` (X-Board, same origin); `/api/control/apps` gains `changelog_latest` per
  app. A page's links open further pages and Back returns to the page they came from (`board_menu.py`). Guard:
  `tools/test-board-changelog.py` fails when BASELINE_VERSION, FILES_VERSION, `windows/VERSION` or the Companion's
  version has no entry. Tests: `tools/test-board-changelog.py`, `tools/test-board-changelog-ui.js` (desktop and phone,
  light and dark), the publish tests copy the changelog.
- **0.56.3 (18 Nov 2026):** **Files has its own version.** the owner: *"the Files section should be considered an App by
  reference even though it is built in, therefore for version tracking, it should have a version number"*.
  `board_files.FILES_VERSION` = 1.2.0 (1.0.0 = 0.52.0 the page and its own app, 1.1.0 = 0.53.0 resumable uploads,
  1.2.0 = 0.56.0 attachments through Files); bump it when Files itself changes. Shown at the foot of Files' ⋮ menu
  ("Files 1.2.0 · Claude Control 0.56.3"), on the menu's Files row and page, and as `files.version` in
  /api/control/apps. Tests: test-board-apps.py, test-board-files-ui.js.
- **0.56.2 (18 Nov 2026):** **Bigger tray numbers.** the owner: *"is it possible to improve the readability of the numbers
  in those small icon boxes?"* Claude Control for Windows 1.1.2: the digits fill the tile (14 of 16 px tall at
  100% scaling, wider wherever a pixel of margin allows, smaller corners), and every digit height is even so the
  middle stroke lands on whole pixels (24 and 32 px had a half-pixel blur). `windows/internal/icon` `measure()`.
- **0.56.1 (18 Nov 2026):** **Tray numbers coloured by their value.** the owner: *"shouldn't the numbers in the icon in
  the tray be coloured relative to the value it is showing?"* Claude Control for Windows 1.1.1: both tray tiles now
  use one scale by value, green to 50%, blending to amber at 70% and red from 90% (grey with no reading). The
  5-hour blue / weekly violet split is gone; the tooltip says which is which. Every shade keeps white digits at
  3.5:1 or better (tested across 0-100%). `windows/internal/icon`.
- **0.56.0 (18 Nov 2026):** **Attachments go through Files.** The message box's paperclip, a file dropped on a
  terminal panel, a picture pasted into it (Ctrl+V or the paste key) and the title bar's clip now upload through the
  resumable `/api/files/uploads` protocol of 0.53.0, using the one client both pages share
  (`plugin/bin/board_upload_client.js`, factored out of Files: SHA-256, 8 MB chunks, offsets, retries, IndexedDB
  resume; Files and the board each make an engine from it, neither keeps a copy). A chip per file shows its % and a
  bar, x cancels (the server drops the partial) or, once uploaded, deletes it again, and a failed one gets a retry
  button. The file lands in `~/Inbox` and in Files' From you, tagged with the session's project; when it is done the
  server answers with its path and the message gets `[attached: <path>]` exactly as before. A send (from the box or an
  Enter in the terminal) waits for uploads still going, however long a big file takes, says which file and how far
  it is, and stops with the file's name if one fails. The clip opens a menu: **Upload from this device** or **Pick
  from Files** (a searchable list of Files items; the chosen one's server path goes with the message). Uploads restored
  after a reload return to their panel. Big files: 8 MB slices on the page and streamed chunks on the server (150 MB
  measured at under 64 MB of board memory growth; 120 MB through the paperclip in the browser test).
  **`/api/control/upload` is retired** to a thin shim into the same store (old answer shape, owner and same origin
  only), kept so a page loaded before the update still works; no page of this version calls it (a test greps the
  rendered pages and the source). New: `POST /api/control/files/path` (an item's server path, for Pick from Files) and
  `/api/control/unattach` with `{id}` (deletes only an item made by an attach upload in the last day, with its
  `~/Inbox` and bridge copies). Tests: `tools/test-board-attach-files.py` and the extended `tools/test-board-attach.js`
  (progress chips, a send that waits, cancel, a dropped link, drop and paste on the terminal, Pick from Files, a reload
  mid-upload, a 120 MB file; desktop and phone, light and dark).
- **0.55.0 (18 Nov 2026):** **Claude Control for Windows 1.1.0: two usage numbers in the tray, the board's icon,
  and the laptop cleaned of the web app.** the owner's Windows requests of 18 Nov. **Tray:** two icons in the manner of
  claude-usage-widget, the 5-hour % and the weekly % (the owner wrote "monthly and weekly"; Claude has no monthly limit,
  so 5-hour and weekly), each a rounded tile in the level's colour (5-hour blue, weekly violet under 70%, amber from
  70%, red from 90%, grey when old or offline) with white seven-segment digits drawn natively at 16 to 64 px, "!!" at
  100% and a dash with no reading; each has its own tooltip (its %, reset in Europe/London and the time left), and
  both share one menu (two copies: Wails ties a menu item to one native menu). The "session waiting" dot is gone
  from the icon (the 5-hour tooltip and the alerts carry it). **Icon:** the exe, window and taskbar icon is the
  board's own app icon, `plugin/bin/pwa/favicon.ico` copied to `windows/assets/appicon.ico` (a test fails on drift),
  and the window now gets both its small and big icons at its DPI. **User agent:** WebView2's ends
  `ClaudeControlWindows/<version>` (passed as `--user-agent`, built from the installed WebView2 version), for the
  board's menu. **Reports:** the family apps' Uninstall entries are read every 5 min and when the window is shown,
  and posted when changed or every 6 h (`internal/report.Schedule`), so Tunnel Control installed after the app
  started no longer reads "can't tell". **Clean-up:** once, and from the tray's "Remove old web-app installs", the
  board's Edge/Chrome web-app installs (`internal/pwa`: a browser `--uninstall-app-id` entry named "Claude
  Control", "Claude Control Files" or "Shared with you", or tied to the board's origin by its entry or a shortcut's
  `--app-url`) are uninstalled with their own UninstallString, and their Start menu, desktop and taskbar shortcuts
  deleted; other web apps are kept (fixture tests). The old PowerShell tray clean-up now also takes Run values and
  scheduled tasks that start `ClaudeControlTray`, a taskbar pin or desktop shortcut of that name and the same names
  under `%ProgramData%`, and the notification lists what went. **Fixes:** an older download no longer silently
  downgrades the install (refused unless `-force`; a running 1.1.0 also undoes a 1.0.0 that swapped itself in), and
  a window saved on a monitor that has gone opens centred. Windows-side steps: `windows/README.md`.
- **0.54.0 (18 Nov 2026):** **The menu says how this device runs Claude Control, installed apps offer Update, and
  every overlay lies above the terminal.** The Claude Control row (`board_menu.py`) reads **Windows** (inside Claude
  Control for Windows: its WebView2 adds `ClaudeControlWindows/<version>` to the User-Agent; `window.boardHost` in
  `board`), **PWA** or **Browser**; it carries Claude Control for Windows (on a Windows PC: Download, from
  `/api/windows/latest.json` and `/ClaudeControl.exe`; inside the app: its version, and Update when a newer one is
  published), and the separate "Windows app" row is gone. "Claude Control Companion" is **CC Companion** in the menu.
  An installed app (Companion, Tunnel, RBV, the Windows app) shows **Update to <ver>** when older, **Up to date · <ver>**
  plus a plain Update when current, never Download. Duplicates from the move to the native app removed: the PowerShell
  tray installer (`irm … | iex` in the usage sheet; `/api/usage/install.ps1` now 410, `plugin/tray/install.ps1`
  deleted; an installed tray still self-updates from `tray.ps1`); inside the Windows app the web app's install (menu,
  card, palette, Files' ⋮), its install hints, the taskbar-badge setting and the Web Push Alerts switch (one line says
  the app sends Windows notifications); on a Windows PC the web-app install is no longer promoted (the card, the menu
  button and the palette command) in favour of the native app. **Files** has a close button at the top left on phone and
  desktop: back to the board when the board opened it (a `cc-files-from` flag in the tab's sessionStorage), else it closes
  its own window (`window.close`, falling back to `/`). The **usage sheet** is centred on the screen (safe areas kept).
  **One stacking scale** (`board_next.py`: `--z-term` 200, `--z-view` 10000, `--z-sheet` 99000, `--z-dialog` 99500,
  `--z-toast` 100000): the menu drawer (was 140), Needs (120), the key (8), focus mode (150), confirm dialogs (98) and the
  zoom HUD now lie above terminal panels, docked or floating, whose numbers `front()` keeps below 10000. Tests:
  `test-board-menu.js` (UA-token cases, CC Companion, Update-not-Download, every overlay above a docked and a floating
  terminal by `elementFromPoint`, no `irm|iex` in `plugin/`), `test-board-files-ui.js` (close returns to the board;
  standalone closes), `test-board-usage-ui.js` (centred), `test-board-usage.py` (installer retired).
- **0.53.0 (18 Nov 2026):** **Files: resumable uploads up to 4 GB, landing in `~/Inbox`** (phase B of
  `docs/plans/2026-11-18-shared-rework.md`). New `plugin/bin/board_upload.py`, a tus-like protocol under
  `/api/files/uploads`: `POST` creates (name, size, sha256, project; refuses over the cap with 413, a bad sha with 400,
  no room with 507), `PATCH <id>` with `Upload-Offset` appends one chunk (8 MB from the page, 16 MB at most; a wrong
  offset gets 409 with the right one, a second writer 409 busy), `HEAD`/`GET <id>` says how far it got, `DELETE`
  cancels. The last chunk checks size and sha256 (422 and start again on a mismatch) and files it like any other
  received item. Every step is owner-only, same-origin and needs `X-Board`; bodies stream to disk (200 MB measured
  under 48 MB of RSS growth); names are cleaned (`board_store.display_name`: no path parts, NUL, control or bidi
  characters, 150 bytes keeping the extension). Partials live in a spool beside the inbox and are swept after 24 h
  (`BOARD_FILES_PARTIAL_TTL`). Disk room is checked before every create and chunk (keeps 20 GB spare on the server).
  **The page.** Picker, drag-drop on the page, paste and the Share target all open the same send sheet; a tray shows
  a bar per file with %, size, speed and time left, two files at a time, Pause, Resume, Cancel and Retry. A dropped
  link waits with backoff and carries on from the server's offset when back; after a reload a file up to 64 MB carries
  on by itself (kept in IndexedDB), a bigger one asks to be chosen again and resumes from where it was. The page hashes
  as it sends (its own incremental SHA-256, checked against node's).
  **Where files land.** `/data/files/inbox`, linked as `~/Inbox`, made at board start only if missing and logged;
  while `/data/files` is root-owned the board uses `files/inbox` beside its store and says so (`sudo install -d -o
  owner /data/files`, then restart, re-links `~/Inbox`). Inbox files are hard links to the stored copy, by date. The
  bridge-inbox copy is made only up to 100 MB. The Share target now streams (no more whole-body read) and takes up
  to 4 GB; `/api/control/receive` streams too but keeps its 100 MB cap. `BOARD_FILES_INBOX`, `BOARD_FILES_SPOOL`,
  `BOARD_FILES_MAX` and `BOARD_FILES_MIN_FREE` override for tests. Tests: `tools/test-board-upload.py` (protocol,
  resume after a cut, caps, room, visitors, cross-site, names, sweep, streaming RSS) and
  `tools/test-board-upload-ui.js` (the tray on a slowed link at phone and desktop width, light and dark).
- **0.52.0 (18 Nov 2026):** **"Shared with you" is now Files** (phase A of `docs/plans/2026-11-18-shared-rework.md`).
  The drawer becomes a full page at `/files/` (`plugin/bin/board_files.py`) that looks like a phone Files / Google
  Drive app, and it installs as its own app: its own manifest (`id`, `scope` and `start_url` are `/files/`), icons,
  service worker and a `share_target` that posts to `/files/share-target`. The board keeps its own manifest, and
  that one keeps its share_target too. Login is unchanged (owner only; a visitor gets 403 and no Files button).
  **Layout.** Three tabs: *From Claude* (`/files/`), *From you* (`/files/from-you`) and *server* (`/files/dell`, a
  "coming next" placeholder). Tabs replace the address and add no Back steps.
  - **Phone:** an app bar with search, the tabs, a chip row and a + button.
  - **Desktop:** a left rail with Upload, the tabs and storage; a top bar with search, the grid toggle and ⋮; and,
    from 1200 px, a details pane. A click selects an item and a second click opens it.
  **List.** Rows are compact: a thumbnail for every picture, a kind icon otherwise, one line for the name and one for
  the project, time and size. Items are grouped by day, with a Pinned row first. There is a grid view (remembered),
  ⋮ menus (Open, Download, Send to session for From-you items, Pin, Edit caption, Copy link, Select, Delete) and
  Select (long press on a phone). The filter chips stay on one line and scroll sideways, with a fade that shows more
  are there (and wheel scrolling on a desktop).
  - **Storage:** the line counts only the tab shown, plus the server's free space.
  - **Uploads:** through an upload sheet (caption, project), paste or the Share sheet, never a form above the list.
  - **Secrets:** one "A secret for you" line opens the secrets sheet, and `?secret=<id>` deep links open it.
  - **Questions:** these moved to the board's **Needs** sheet (`#qbtn` chip in the header, `/?needs=1&q=<id>`); Files
    shows one "N questions waiting · Answer" line that goes there.
  **Board header and viewer.** The board's header button is labelled *Files*. The viewer (`plugin/bin/board_viewer.py`,
  shared by Files and the board) has a slimmer header, with the caption in a bottom strip.
  **Links.** Old links redirect:
  - `/?shared=1` → `/files/`
  - `?q=` → the Needs sheet
  - `?secret=` → `/files/?secret=`
  - `/?received=` → `/files/from-you?received=`
  Pushes now open `/files/i/<id>`. Back inside Files uses one history entry for the whole stack of sheets, the
  viewer and search, so Back after the viewer leaves Files in one step. `board_history.py` is folded into
  `board_files.py` and removed; `board_store.py` and `board_received.py` keep their APIs but lose their drawer UI.
  **Tests.** New `tools/test-board-files-ui.js` covers desktop, laptop and phone, light and dark: first paint, tabs,
  search, chips, thumbnails, the viewer, the manifest and share_target, visitor 403 and old-link redirects. The store,
  received, history, viewer, secrets, answer, markdown and menu tests are ported to Files.
- **0.51.0 (18 Nov 2026):** **Claude Control for Windows: the tray is part of the app.** the owner: *"I'm not keen on the
  idea of having to manually execute a powershell command in order to get the functionality of a system tray icon …
  This is something that should actually be built into Claude Control (and not be a separate app/script)."* New
  `windows/` (Go + Wails v3 with WebView2, like Tunnel Control and RBV Control): one exe, `ClaudeControl.exe`, that is
  the board in a window (the board's own page, unchanged; links that leave it go to the default browser; close keeps
  it in the tray, a setting; one copy at a time; size and place remembered) and the usage in the notification area:
  an icon drawn at run time with the 5-hour % (blue under 70, amber to 90, red from 90, grey when stale or the board
  cannot be reached; a light and a dark version for the taskbar's theme; a dot when a session is waiting), a tooltip
  with both limits, their resets in London time and who is waiting, and a menu (the readings, Open Claude Control,
  Usage details, Shared with you (n), alerts at 70%/90% (off by default), alerts when a session needs the owner (on;
  WebView2 has no Web Push, so these replace the board's push alerts on this PC), close-to-tray, Start with Windows,
  Check for updates, Board address, About, Quit). Polls `/api/usage` every 60 s. It installs itself per the family
  contract (`docs/specs/windows-app-install.md`: AppId `OneDevelopment.ClaudeControl`, %LOCALAPPDATA%\Programs\Claude
  Control, Add/Remove Programs, Start menu under One Development, `-uninstall [-quiet] [-purge]`), removes the old
  PowerShell tray on first run and says so in a notification, updates itself from the board (on start and every 4 h:
  download, size + SHA-256 + MZ check, swap in place, restart) and reports itself and the family apps it finds to
  `POST /api/control/apps/report` (app `windows`; board_apps.py, 0.50.0). Board side: `plugin/bin/board_windows.py`,
  owner only, exactly two paths: `GET /api/windows/latest.json` and `GET /api/windows/ClaudeControl.exe` (served only
  while its bytes match windows.json; another site cannot start the download). `windows/tools/build` cross-compiles on
  the server (version from `windows/VERSION`, commit linked in, icon and Windows details); `windows/tools/publish` puts it
  in `~/.local/share/claude-board/windows/`, keeping the build before. Tests: Go unit tests (icon faces at every size
  in both themes, usage parsing and the London-time tooltip, the install/uninstall registry plan, update checks, the
  old-tray plan, settings, report, the board client, the page script's link rule) plus a Windows cross-compile
  (`windows/tools/test`), and `tools/test-board-windows.py` (owner only, byte for byte, tamper and path checks, through
  a throwaway board); both in `tools/selftest`. **To wire at merge (board_menu.py not touched here):** the menu's
  Windows entry should offer this app (download `/api/windows/ClaudeControl.exe`, version from `latest.json`) in
  place of the PowerShell tray's install line.
- **0.50.0 (18 Nov 2026):** **The apps say whether they are installed, and how to get them.** the owner: "The apps should
  indicate if they're installed and if not, an option to download/install them." Each Apps row in the menu ends in a
  dot and a word (green *Installed* / *Running*, amber *Update*, grey ring *Not seen* / *Not installed* / *Can't
  tell*; on a phone the dot alone, its word kept for a screen reader); each app's page has a status line under its
  name and its main button follows the state (Download or Install when not installed, Update when outdated, Open or
  set up when installed). What is judged and how (`plugin/bin/board_apps.py`, `GET /api/control/apps`, owner only):
  **Claude Control** on this device: standalone, the browser's `getInstalledRelatedApps` (the manifest now lists the
  app itself), or opened as an app here before with no install offer since; otherwise *Not installed* with Install
  where the browser offers it and the browser's own steps where it does not. **Shared with you**: *Built in*.
  **Claude Control Companion**: noted whenever it calls the board (`User-Agent: ClaudeControlCompanion/<ver>`), as
  the owner only, per device (its Tailscale machine name via `tailscale whois`, or "Android phone"; no address is
  written down), in `~/.local/state/claude-board/apps-seen.json`; compared with the published APK. Off an Android
  phone it is *N/A on this device*, with nothing to install. **Tunnel Control**: *Can't tell from the server* (its
  update check is an `ssh … cat release.json`, which leaves nothing to read) plus the owner-only download of the
  published exe with its version and SHA-256. **RBV Control**: *Running* while its reverse tunnel listens on the server
  (`/proc/net/tcp`, port 9222), *Installed* (last up …) after, *Can't tell* before; its download likewise. **Claude
  Control for Windows** (the row formerly *Claude Control Tray*): *Coming*, a native desktop app with the tray built
  in; the PowerShell install line and its palette command are gone from the menu, and a tray still running is shown
  as the older tray it replaces. `POST /api/control/apps/report {app: tunnel|rbv|windows, version, path?}` (owner,
  same origin) is where that app will report what is installed on its PC; a report turns *Can't tell* into
  *Installed* or *Update*. Downloads: `GET /api/control/apps/{TunnelControl.exe,RBVControl.exe}`, fixed routes, owner
  only, started from the board itself only, served only while the bytes match the release's SHA-256 (and size).
  Tests: `tools/test-board-apps.py` (in the selftest) and `tools/test-board-menu.js` (each state on a phone, the
  report, visitors refused).

- **0.49.0 (18 Nov 2026):** **The menu looks like a menu.** the owner: the 0.47.0 menu read like a page of cards (a bold
  title, a version pill, a paragraph and an outlined button per entry). It is now a conventional navigation drawer
  (Material 3 / Gmail / iOS Settings; `plugin/bin/board_menu.py`): a header with the app mark, *Claude Control*, *by
  One Development* and a × icon button; small uppercase section labels (Apps, View, Tools, About) with thin dividers;
  and one full-width row per entry, 44 px (48 px on a touch screen) with a line icon, a one-line label (ellipsis,
  never a paragraph), a short trailing value and a pill-shaped hover/press highlight and focus ring. **Apps** and
  **About** rows carry a chevron and open a page inside the drawer that slides in over the list (back arrow, the
  section's name, ×): the app's description, a small facts table (platform, version, updates) and its buttons
  (*Install on this device*, *Open Shared with you*, *Install or set up*, the tray's install line with *Copy* and
  *Usage details*); About has the version, the build sha and the family with each version. The unseen count of
  Shared with you is a red badge on its row; an app not published here shows an amber dot on its icon (said in full
  on its page). **View**: Theme and Map style are segmented controls (Auto, Dark, Light; Orbits, Office), Text size
  a − value + stepper (tap the value to reset), Chime, Haptics and Alerts are switches (`role=switch`). **Tools**
  act at once from their row, with the desktop key hint (Ctrl K, F, ?) on the right. Esc and Back on a page return
  to the list at that row first, then close the drawer (still one Back entry on `window.boardBack`: Back on a page
  re-pushes the drawer's step); the arrow keys move between rows. Palette entries open the menu at that row, and
  *App: …* / *About Claude Control* straight at its page. Width 320 px on a desktop, about 90% on a phone (the board's
  140% leaves ~260-300 CSS px), where versions move to the app's page and, on the narrowest, a choice or stepper
  takes its own line. `window.boardMenu.page()` names the open page. Visitors still get View and About only.
  Tests: `tools/test-board-menu.js` rewritten for rows, pages, Esc/Back order, switches, deep links and phone fit;
  `tools/test-board-companion-ui.js` reaches *Install or set up* through the Companion page.
- **0.48.0 (18 Nov 2026):** **Reopening an ended session resumes Claude.** the owner: *"when a session is closed via the
  methods in Claude Control, returning to the session doesn't always start cleanly, sometimes I'm left at the server
  prompt rather than taken into the resumed claude cli session."* End types `/exit`: Claude quits, but its tmux
  session and shell stay. The Open picker called a project "running" when its tmux session existed, so it attached
  straight to that bare shell; a terminal opened from a session card or the row menu never checked either. Now
  (`plugin/bin/board_control.py`): **running** means Claude runs in a pane of that tmux session
  (`#{pane_current_command}` is `claude` or `node`, from one `tmux list-panes -a`), and a tmux session left without
  Claude reads **ended · resumes it** in the picker, which resumes it through `claude-session ensure` (its
  `cd <dir> && claude --continue` relaunch) before the terminal opens. Every **new** terminal panel, from anywhere,
  runs ensure first and attaches only when it answers, showing *Resuming…* meanwhile; a running session answers
  `alive` at once, so it does not wait; a tmux session that is not a project (ensure refuses) still opens as before.
  Fronting a panel already open runs nothing, and a panel restored after a reload attaches as it is. When End
  confirms a session closed, its open terminal panel closes too (it would only show the shell left behind, and
  fronting it later would skip the resume). `/api/control/ensure` answers an error, not a crash, when
  `claude-session` is missing or hangs, and reports its action (created, relaunched, alive). Tests:
  `tools/test-board-reopen.py` (the picker states and ensure's failure answers, subprocess stubbed) and
  `tools/test-board-reopen.js` (browser; stub `tmux`/`projid`/`claude-session` on a throwaway board's PATH).
  A board with a throwaway HOME (every test board) never runs the real `claude-session` (it drives the real tmux
  server and the real `~/projects` whatever HOME says, and demo sessions are named after real projects): only a stub
  at `$HOME/.local/bin/claude-session`, or none. **Selftest leak:** a run could leave one `board --serve` behind
  (its cwd the deleted `baseline-selftest.*` folder). Each browser test stopped its board only in its `finally`, so
  any exit that skipped it orphaned the board: `process.exit` from an `unhandledRejection` handler
  (`test-board-menu.js`), a throw before the `try` (`chromium.launch` in every test, `markdown-ui`'s page steps,
  `history-chat`'s first requests), or `await browser.close()` throwing in the `finally` before `srv.kill()`. Every
  `tools/test-board-*.js` now also stops its board, ttyd and sleeper from `process.on('exit')`, and the selftest
  checks at its end that no `board --serve` with its own working folder is still running (and stops one in its
  EXIT trap if interrupted).
- **0.47.0 (17 Nov 2026):** **The menu.** The board's header gets a three-line **menu** button at its left end, and a
  drawer that slides in from the left (phone and desktop alike) takes the header's less-used buttons and holds
  sections with information, buttons and links (`plugin/bin/board_menu.py`). **Apps** (owner only): the Claude
  Control family, each with a line on what it is, its version or status and what can be done from here: Claude
  Control itself (*Install on this device* when the browser offers it), **Shared with you** (*Open*; it keeps its
  quick-launch button and unseen count in the header), **Claude Control Companion** (Android; *Install or set up* on
  an Android phone, the published version everywhere), **Claude Control Tray** (Windows; the install line and
  *Copy* on a Windows PC), **Tunnel Control** (game-dev-lab EXP-008, the SSH forwards to the server; the version
  its `publish-release.sh` left in `~/.local/share/tunnel-control/release/release.json`) and **RBV Control**
  (`remote-browser/client`; the version in `client/build/release/RBVControl.json`). **View**: theme (Automatic, Dark,
  Light), text size on a touch screen, the map's Orbits or Office, chime, haptics (touch), alerts (owner), the key
  and the keyboard sheet. **Tools** (owner only): search, focus mode, dictation, usage details, end idle sessions,
  the Conversation Flow test page, reload. **About**: Claude Control's version and build, the family with each
  app's version where known, **by One Development**. Visitors get View and About only: Apps and Tools are sent
  only to the owner (`OWNER_JS`, beside the controls), so their entries never reach anyone else's page.
  `GET /api/control/apps` (owner only) gives the versions. Esc, the scrim, *close*, Back (the page's one Back stack)
  and, on a touch screen, a swipe to the left close it; focus stays inside it and goes back to its button; the
  board's single-letter keys wait while it is open. Every entry is in the command palette (*App: Tunnel Control*
  and so on open the menu at that entry; *Menu*, *Text size: larger/smaller/reset*, *Chime: turn on/off*, *Copy the
  Claude Control Tray install line* and *Install Claude Control on this device* act directly). Header before:
  Install, Search, Focus, Android app, Shared, Aa/bell, theme (plus Open and New project for the owner). After:
  menu, Open and New project (owner), Search (desktop), Shared; the link, demo, power and clock pills unchanged.
  Moved into the menu: Aa / the bell (its popup is gone: text size, alerts and chime are View entries), theme,
  Focus, Android app, Install. The phone's bottom bar is unchanged (Search and Focus stay under the thumb).
  Tests: `tools/test-board-menu.js` (new, in selftest); `test-board-companion-ui.js` and `test-board-companion.py`
  reach the Companion through the menu now.
- **0.46.0 (18 Nov 2026):** **Secrets in Claude Control** (phase 8 of
  `docs/plans/2026-11-17-shared-replaces-bridge.md`; 0.45.0 is the header menu). `board-share secret` is a
  single-use, encrypted vault that can replace `bridge secret`: `put <name> [--file p | stdin] [--ttl 15m] [--notify
  push|none]` (a value on the command line is refused) prints only the token and the get command; `get <token>` needs
  `--out PATH` (written mode 600, prints only the byte count; what a session uses) or `--stdout` (the owner's terminal) and
  destroys the entry on the first attempt, success or not (an existing --out file is refused unless --force, before
  anything is touched); `list` shows names, ages and expiry, `rm <id>`, `gc`.
  Default TTL 15 minutes. Store `~/.local/state/claude-board/secrets/` (700, or `BOARD_SECRETS_DIR`): Fernet
  (`cryptography`, as the bridge vault) with a key file made on first use (600); each entry is its ciphertext plus a
  `.json` holding the token's SHA-256 (compared with `hmac.compare_digest`), never the token or the value; tokens are
  128 random bits. Single use is an atomic rename claim; expired entries go on every access and from the board's
  notifier thread. **In the drawer** (owner only, same origin, every route audited by entry id only, `no-store`):
  a secret a session put is a **sealed card** on Sent to you (and in the badge) with **Reveal once**, which shows the
  value in a read-only field set by property (never in the markup) with Copy and Done, and destroys it on the server;
  Discard. **Received** has **Send a secret to a session**: name, a password field (autocomplete off) and expiry;
  Seal it shows the token and `board-share secret get <token> --out <path>` once, and **Send to session…** types only
  that line into a running session (`board_control.prompt`). A revealed value or a token on screen is forgotten on
  Done, after two minutes, or when the page is hidden. A push per sealed secret names it, never the value, and opens
  the drawer at it (`/?shared=1&secret=<id>`). Trade-off kept from the bridge: one key on the same host and user, so
  encryption at rest keeps values out of greps and backups, not away from a process running as owner; single use, a
  short TTL and no plaintext in chat, logs or pushes are the protections. `bridge secret` is unchanged; the plan says
  how phase 9 switches it. Tests: `tools/test-board-secrets.py` (CLI, crypto files, races, TTL, routes, owner gate,
  cross-site, a grep for values and tokens in the store, audit and board logs) and `tools/test-board-secrets-ui.js`
  (desktop and phone, stub tmux).
- **0.44.0 (17 Nov 2026):** **Answer a question from "Shared with you"** (phase 7 of
  `docs/plans/2026-11-17-shared-replaces-bridge.md`). An open AskUserQuestion in the drawer now shows its options as
  buttons (a multiple choice as ticks), **Other…** with a text box, and **Send**; a question with several parts takes
  one answer each. Send drives the live dialog in that session's own tmux pane the way the owner would at the keyboard
  (`board_answer.py`, `POST /api/control/answer`, owner only, same origin, audited as item id and outcome, never the
  answer): the session is found by its session id in Claude's registry (live pid, matching procStart, pane in its tmux
  session, process inside the pane, as `board_end`), the pane must not be in copy mode or synchronize-panes, and the
  screen's bottom must show **that** dialog: the question's own text, its options numbered 1..n with exactly the
  transcript's labels, a free-text or "Chat about this" row, then the key hints, and no input box below. Keys go one
  at a time with the screen read back after each (arrow keys to the row, Space to tick, typed text checked in the
  free-text row before Enter, the multiple choice's Submit, then the review screen's Submit answers), and the reply
  says "answered" only once the dialog has gone; otherwise a precise reason ("the question is no longer on screen;
  the session moved on", "the dialog on screen is a different question", "its terminal is scrolled back", "the
  dialog did not move with the arrow keys", how many of several were answered). Nothing is typed into a pane that is
  not showing the dialog. **Push:** one notification per new open question (`QuestionWatcher`, owner's subscribed
  devices, remembered across restarts, withdrawn once answered, off under `BOARD_NO_PUSH`); its tap opens
  `/?shared=1&q=<id>`, the drawer at that question. `board_shares` now records `multi` and labels up to 200
  characters. Tests: `tools/test-board-answer.py` and `tools/test-board-answer-ui.js` against
  `tools/fake-dialog-tmux`, a stub `tmux` drawing the dialog as Claude Code 2.1.32x does (read from its bundle);
  **not yet tried against a real Claude Code dialog**. Not done: a banner in the terminal panel (skipped, the
  drawer already shows it) and page data-return tokens (deferred, see the plan).
- **0.43.0 (17 Nov 2026):** **Claude Control Companion.** The Android app is no longer only the car's: it is Claude
  Control's general Android companion, with a growing list of capabilities (usage notification, widgets, Android
  Auto, more later). Renamed from Claude Control Car Companion (CCCC): full name **Claude Control Companion** (installer,
  app list, phone screen, notification header), **CC Companion** where a name is cut short (launcher tile, car screen
  titles such as `CC Companion: 2 need you`; still not the PWA's "Claude Contr…"). Icon: the board's mark with a
  **phone** badge in place of the car (`android-auto/tools/make-icons`; one icon everywhere, the car tile included).
  App 0.4.0 (code 4); the package id is unchanged, so it installs over 0.3.0 and keeps its board link and settings.
  Phone screen: the header and intro describe the general app; the Car section is now **Android Auto**. Board: the
  header button reads **Android app** (mark + phone badge), the palette entry is "Android app (Claude Control
  Companion)" (old words such as "car companion" still find it), and the sheet lists what the app does (usage
  notification and widgets, Android Auto, setup). `android-auto/tools/publish` now writes
  `ClaudeControlCompanion-<version>.apk`; a store published before keeps working (`companion.json` names the file,
  an old `CCCC-<version>.apk` is served, kept as the step back, then pruned), and the download is always named
  `ClaudeControlCompanion-<version>.apk`. Unchanged on purpose: the `android-auto/` folder, the `cccc://setup` link
  (installed apps answer it), `/api/control/companion*`, `companion.json`. The app's User-Agent is now
  `ClaudeControlCompanion/0.4`. Tests: `tools/test-board-companion.py` (+ the old-store cases),
  `tools/test-board-companion-ui.js`, the app's tests assert the new names; `UsagePreviewTest` also draws the phone
  screen. After updating, run `android-auto/tools/publish` once.
- **0.42.0 (17 Nov 2026):** **The Conversation view reads as a chat.** the owner: "the conversation history should read
  more like a chat between him and Claude", handoffs shown "occasionally", code blocks "shown differently", and the
  switch from the live view "should be smoother". The terminal panel's History, for a Claude session, now asks the
  board for structured items (`POST /api/control/history` with `chat: 1`; `board_chat.items()` reads the transcript
  tail) and draws them (`board_chat.CHAT_JS`, owner only): the owner's messages right in a tinted bubble with his picture,
  Claude's left with its mark and its Markdown drawn as DOM nodes (headings, lists, tables, links in a new tab, inline
  code; text only ever through textContent, links only http(s)/mailto) in a readable width; tool calls folded into
  one-line chips ("Read 3 files ✓", "Ran Run the selftest ✓", "Edited board_control.py ✓") that open on a tap; long
  replies folded with "Show more" (all but the newest); day separators and times on hover or tap, in Europe/London.
  Messages from other sessions, helper hand-backs and handoffs (`origin.kind == "peer"`, `[handoff from …]`,
  `[<session>] …` typed into the pane) are small centred one-line cards ("↪ from ai-financial-planner: …",
  "↩ helper finished: …"), never the owner's bubble; system reminders, task notifications, command output and context
  the harness added are hidden behind **Show system messages (n)** (remembered per device). Code blocks: a dark
  panel, language label, Copy, sideways scroll inside the block (never the page), folded past 15 lines with "Show
  all". **Smooth switch:** the page keeps each session's last history (fetched ahead on a finger on the terminal,
  the pointer over History, or a phone a moment after opening) and shows it at once, then asks "anything new?" with
  the transcript's `key` (`have`; answered `same: true` with nothing re-sent); with no copy yet the live terminal stays
  in view with a small "Loading history…" pill instead of a blank loading page. The view fades in and out over the
  terminal (0.16 s, none with reduced motion) anchored at the newest message, and keeps its content while fading
  back to Live. A page that does not ask for `chat` still gets the old text. Proof: `tools/test-board-history-chat.js`
  (real board, ttyd and a private tmux; laptop and phone, light and dark; every animation frame sampled during the
  switch), wired into `tools/selftest`; test-board-links waits for the history to be ready instead of for "on".
- **0.41.0 (17 Nov 2026):** **Usage on the Android phone.** CCCC (`android-auto/`, now 0.3.0, code 3) shows what the
  Windows tray app shows, from the same owner-only `GET /api/usage` (light shape; no new board route was needed):
  an opt-in, low-importance ongoing notification (title `5h 59% · wk 43%`, line `resets 21:27 · 2 waiting · limit ≈
  20:55 at this rate`, expanded: both windows with pace, who is waiting, the fullest context; status-bar icon = the
  5-hour ring with its number; tap opens the board, **Open usage** opens `/#usage`), opt-in high-importance alerts at
  70% and 90% once per limit window (the tray's rule: the window is keyed by its reset time, and 90% first covers
  70%), and two home-screen widgets (2x1: 5-hour ring + weekly %; 4x2: both rings with resets and pace, who is
  waiting, the fullest context, when it was read), in the board's ring colours light and dark, tap a ring for
  `/#usage`. When the board cannot be reached the last numbers stay, greyed, with the reason ("Can't reach the board
  (Tailscale off?)", "Not linked", "Board too old"). Refresh: WorkManager every 15 minutes (Android's floor), or
  optionally about every minute while the screen is on or the phone charging, with no foreground service. Android
  13+'s notification permission is asked only when a usage switch is turned on. The phone screen is now in sections
  (Board, Car, Usage notification, Widgets) so more features can be added. Board: the Car Companion sheet, header
  button title and palette entry mention the notification and widgets. Tests: 26 new app tests (parsing, London
  times across summer time, the once-per-window alerts, unreachable/not-linked states, the notification, the
  widgets rendered); previews drawn by Robolectric (`UsagePreviewTest`, set `CCCC_PREVIEW_DIR`).
- **0.40.0 (17 Nov 2026):** **History for "Shared with you"**, phase 6 of replacing claude-bridge
  (`docs/plans/2026-11-17-shared-replaces-bridge.md`). Kept items have no 14-day window any more: the drawer shows the
  newest 60 sent and 30 received (plus every pinned one) in **day groups** (Today, Yesterday, then dates, Europe/London)
  and fetches older ones a page at a time with **Load more** or by scrolling to the end (`/api/control/shares`
  `before` cursor); items read from transcripts keep their 14 days. **Search** (title, caption, file name, project;
  every word must match), debounced, runs on the server, with phone-friendly **filter chips** (Pictures, Video, Audio,
  Docs, Pages, Apps, Other, Pinned, Unseen) and a project picker; the tab is the direction. Results replace the list,
  so the viewer's prev/next walks the results. **Select** (or a long press) picks kept items; **Delete…** asks once
  and removes them (`POST /api/control/shares/delete-many`, owner only, audited). A footer shows what the store holds
  on the server, in total and per project. **Retention:** `~/.config/claude-board/shares.json`
  `{"keep_days": null|N, "max_gb": null|N, "keep_pinned": true}`, default keep forever (a missing or bad file keeps
  everything); `board-share prune [--dry-run] [--older-than DAYS] [--project P] [--kind K]` lists or removes, pinned
  items are never pruned, and the notifier applies the config once a day only when a limit is set. **Import:**
  `board-share import-bridge [--dry-run] [--since YYYY-MM-DD] [--link|--copy]` brings the bridge outbox (as sent) and
  inbox (as received) into the store with their original times and captions, seen and already notified (no ping),
  hard-linked when on the same filesystem, else copied (with a free-space check); it skips files the board itself
  wrote, scratch and dot files, and anything already imported (source path plus size/mtime or sha256), so a rerun adds
  only new files. Thumbnails are made on first view. Tests: `tools/test-board-history.py`,
  `tools/test-board-history-ui.js`.
- **0.39.0 (17 Nov 2026):** **Received: what the owner sends to the server**, phase 5 of replacing claude-bridge
  (`docs/plans/2026-11-17-shared-replaces-bridge.md`). "Shared with you" has two tabs, **Sent to you** and **Received
  (from you)**. Received has an upload area (file picker, several at once; drag and drop and paste-a-picture on a
  desktop), a caption and an optional "for project" (the board's project list); each file goes to owner-only,
  same-origin `POST /api/control/receive` (100 MB, `BOARD_RECEIVE_MAX`). **Phone:** the board's manifest has a
  `share_target`, so Android's Share → Claude Control posts files and title/text/url to `POST /share-target`
  (owner only; a browser cannot add `X-Board` there, so the cross-site guard is `Sec-Fetch-Site`/`Origin`:
  cross-site, same-site or another origin is refused, a null Origin only when the user started it); a text or link
  share becomes a `.txt` / `.url` item; the answer redirects to the board, which opens Received with a "Received N
  items" line. A received file is a share-store item with `dir: "in"`, its device (phone/laptop from the
  User-Agent) and project, never notified and seen from the start; it opens in the viewer like any item. A copy goes
  into `~/projects/claude-bridge/inbox` named the bridge's way (`<UTC stamp>_<stem><.ext>`, `_1` on a clash) with a
  `<name>.json` caption sidecar, so `bridge inbox`, `suno_intake.py` and My Game's `blend.py` see it unchanged.
  **Send to session…** on a received item lists the running sessions (its project first) and types
  `the owner sent you a file: <path> — <caption> (for <project>)` through `board_control.prompt`, the message box's own
  path; the row then says "sent to X HH:MM". **CLI:** `board-share inbox [n]` lists received items too (once, at the
  bridge copy, with device, project and id; UNTRUSTED framing unchanged) and `board-share get <id> [--out P]
  [--force]` copies an item out; `list` marks received items. The paperclip in the message box is unchanged. Tests:
  `tools/test-board-received.py` and `tools/test-board-received-ui.js` (desktop and phone; `tmux` and `projid` are
  stubs on PATH, so Send to session types into a stub pane), both in selftest.
- **0.38.0 (17 Nov 2026):** **the viewer upgrade**, phase 4 of replacing claude-bridge
  (`docs/plans/2026-11-17-shared-replaces-bridge.md`; 0.37.0 is the usage-cards work done in parallel). A shared file
  opens full screen over the board (still "open in new tab" too): pictures zoom (wheel, pinch, double-tap toggles
  zoom/fit) and pan; video and audio in the browser's own players (Range was already served); Markdown formatted
  with the raw chip; HTML in a sandboxed frame; text, logs, JSON and code in monospace with a wrap toggle (remembered
  per device; first 1 MB, JSON pretty-printed); PDF in the browser's viewer; anything else a card with type, size
  and Download. Prev/next follow the drawer's order (arrow keys, swipe, side buttons) with no history steps; Esc or
  Back closes. The header has title, caption, project, time and the receipt line, Download, Copy link and, for a
  kept item, Edit caption, Pin and Delete (with a confirm). `boardBack` no longer loses an entry pushed while its
  own `history.back()` is pending (a viewer closed and another opened at once). **Thumbnails:** owner-only
  `/s/<id>/thumb`, at most 480 px, cached in the item's folder as `.thumb-<sha>` (a new version, a new one; Pillow,
  else ffmpeg; a video's first frame with ffmpeg; one decode at a time, over 60 MP refused; a failure is remembered
  and the drawer shows the icon). The drawer has a list/grid toggle remembered per device. **Pins and versions:**
  `board-share pin <id|slug>` / `unpin` keep an item at the top (also from the ⋯ menu, `POST
  /api/control/shares/pin`); `board-share pin <slug> --latest '<glob>' [--dir D]` follows the newest matching file:
  copied in now, and each newer one becomes a new version once it has settled (2 s), checked by the notifier every
  poll and when `/s/<slug>` is opened (publish_editors.sh's use). Pinned items come first with a pin; the page sees
  the pattern, never the folder. `/s/<id>?v=N` (and `/dl?v=N`) serve a kept earlier version, owner only, not counted
  as "seen"; the viewer shows "v3 of 3" with a picker. Also: `.svg` now opens as a picture (served under the same
  sandbox CSP as HTML, before always a download) and common source/config types (`.py`, `.sh`, `.yaml`, …) are
  served as `text/plain` instead of downloading. Tests: `tools/test-board-viewer.py` (thumb route, pins, versions)
  and `tools/test-board-viewer.js` (desktop and phone), both in selftest.
- **0.37.0 (17 Nov 2026):** **usage in depth, and Claude Control in the Windows notification area**, after
  SlavomirDurej/claude-usage-widget (an Electron widget that logs in to claude.ai; here nothing logs in anywhere:
  the readings are Claude Code's own status-line ones, via `usage-weekly-warn --json`). New
  `plugin/bin/board_usage.py` + `board_usage_page.js` (owner only, injected like the controls):
  **(1)** the **5-hour and Weekly rings open a detail sheet** (also the chips on a project page, the palette's
  *Usage details*, and `/#usage`): the window (resets and start in UK time), **burn rate** (least squares over the
  last hour, or 24 h for the week; the window average until there are samples), **when the limit is reached at that
  rate** or the % at the reset, **pace** (time through the window against usage), a **history chart** (readings,
  even-pace line, projection, 70/90 lines, output tokens per 5 minutes), **where the tokens went** per project and
  per model (this window or the last 24 h, from the transcripts: each scanned from the last day only, bisected on
  timestamps, then incrementally), and **context per session**. **(2)** The installed app's **taskbar badge**
  (5-hour % by default; weekly, sessions waiting on you, or off, chosen in the sheet), the **window title**
  (`(1) 5h 59% · wk 43% — …`) and a **drawn page icon** (ring + number, red dot when someone waits) carry the
  reading while the board is minimised. **(3) Claude Control Tray** (`plugin/tray/`): a PowerShell 5.1 / WinForms
  tray app, no build and no admin: a ring icon with the 5-hour % (optionally a second with the weekly %), a tooltip,
  a menu (both windows with resets and rate, who is waiting, the fullest context, open the board or the sheet,
  start with Windows, remove), and balloon alerts at 70% and 90% once per window. Install on the laptop:
  `irm https://my-server.example.ts.net/api/usage/install.ps1 | iex` (the sheet shows the line, with a Copy
  button, on Windows); it updates itself when the board offers a newer `TRAY_VERSION`, checking the SHA-256 the
  board states. Routes: `GET /api/usage[?detail=1]`, `/api/usage/tray.ps1`, `/api/usage/install.ps1`, all
  403 for anyone but the owner; script downloads audited. A sampler thread records each new reading to
  `~/.local/state/claude-board/usage-samples.jsonl` (8 days; `BOARD_USAGE_SAMPLER=0` off, `BOARD_LIMITS_FILE`
  for tests). Visitors see what they saw before. Tests: `tools/test-board-usage.py` (45) and
  `tools/test-board-usage-ui.js` (30), in `tools/selftest`. The tray script is not run on Windows by the tests.
- **0.36.0 (17 Nov 2026):** **compat: the bridge commands also share through Claude Control**, phase 3 of
  replacing claude-bridge (`docs/plans/2026-11-17-shared-replaces-bridge.md`); additive, the old path keeps working.
  `tell-owner` (in `~/projects/claude-bridge/bin`) also runs `board-share put --notify push --wait` in parallel with
  `bridge send` + `bridge show`, keeps every line, exit code and the `outbox/.notified/<dest>` receipt, and adds one
  line: `board: DELIVERED (Claude Control push, <link>)`, `board: NOT DELIVERED (<reason>)` or `board: not available
  (board-share is not installed | Claude Control is not running | BRIDGE_MODE=bridge)`. If the bridge fails but the
  board delivered, the result is `DELIVERED: <name> reached Claude Control (...)`, exit 0. `bridge send` / `bridge
  show` keep a silent copy in the store too (send: `--notify none`, Telegram already rang; show: `--notify push`),
  so one share is one push; the same bytes put again within 60 s are one item and a later put that asks for a push
  adds it before the first notification (`bridge send` then `show`: one item, one push). A board that is not running
  gets the copy with no ping, so nothing pings minutes late. The switch: `BRIDGE_MODE` (or the first word of
  `~/.config/claude-bridge/mode`) = `both` (default) | `board` (skip the bridge; `board-share put --notify
  push,telegram --wait`, the same `DELIVERED: <name>` line, old exit codes 0-3, and the `.notified` receipt written
  by tell-owner; falls back to both without board-share) | `bridge`. `BRIDGE_NO_BOARD=1` turns the copy off.
  `board-share` gains `--quiet` (no `shared:` line), `alive` (the board's notifier now writes a heartbeat,
  `<store>/.notifier-alive`, every poll; fresh = within 30 s) and `inbox [n]` (the claude-bridge inbox plus the
  board's uploads folder, or `BOARD_INBOX_DIRS`, framed UNTRUSTED like `bridge inbox`). Test:
  `tools/test-board-compat.py` runs the real scripts against a fake HOME, stub curl and daemon, a throwaway store
  and mocked senders; in selftest. Until claude-board-web restarts on this version there is no heartbeat, so
  tell-owner reports the board "not running" and behaves exactly as before.
- **0.35.0 (17 Nov 2026):** **share notifications and receipts**, phase 2 of replacing claude-bridge
  (`docs/plans/2026-11-17-shared-replaces-bridge.md`). New `plugin/bin/board_notify.py`, a thread in the board that
  polls the share store every 3 s and tells the owner about each new item or new version ONCE, after its file has settled
  (the same version, sha256, size and mtime on two polls at least 3 s apart; a burst of versions is one ping for the
  last). Backends per item (`board-share put --notify push,telegram|none`, default push): **push** = Web Push to his
  subscribed devices ("Shared: <title>", the caption; a tap opens `/s/<id>` in a window of its own); **telegram** =
  the claude-bridge bot, always as a document (pictures arrive at full resolution), caption = title, caption, board
  link (over 50 MB: the link only). The bot token and chat id are read server side from the bridge's env file
  (`BRIDGE_BOT_TOKEN`, `BRIDGE_ALLOWED_CHAT_ID`; `BOARD_TELEGRAM_ENV` overrides the path) and never reach a page,
  log, receipt or error text. Receipts live in `meta.json` (`notified = {v, sha256, at, push|telegram: {at, ok, n,
  err?}}`, written under the store lock and only for the version they belong to), so a restarted board never
  pings twice; an un-notified version older than 15 minutes is left alone (no flood on first start).
  **Seen**: `seen = {at, v}` when the owner opens `/s/<id>` (or `/dl`) or his drawer shows the item (owner-only
  `POST /api/control/shares/seen`, audited). `board-share put --wait [SECS]` (60 s) adds `DELIVERED: <title>` (exit 0,
  at least one backend ok) or `NOT DELIVERED: <title> (<reason>)` (exit 1 all failed, 4 no receipt in time: the
  board is not running); `board-share status <id>` prints the receipts. Drawer: a receipt line per kept item
  ("sent to phone 19:04 · seen 19:06", "not delivered" in red with the reasons on hover), an unseen dot that the
  drawer opening or the item opening clears, and the Shared button counts unseen kept items (owner only; seen is
  now the server's record, not one browser's). `BOARD_NO_PUSH` now means nothing leaves the server at all: both backends
  record a failed receipt saying so. Tests: `tools/test-board-notify.py` (new, all senders mocked) and
  `tools/test-board-store-ui.js` (badge, dot, seen, receipt line), both in selftest.
- **0.34.0 (17 Nov 2026):** **a share store for "Shared with you"**, phase 1 of replacing claude-bridge inside
  Claude Control (the owner: "fully develop [the shared section] into a replacement claude-bridge upgrade, however it is
  integrated into the claude control app"; plan `docs/plans/2026-11-17-shared-replaces-bridge.md`). New CLI
  `plugin/bin/board-share put <file> [caption] [--project P] [--title T] [--slug S]` copies the file into the board's
  own store (`~/.local/state/claude-board/shares/<id>/`, file + `meta.json`, folders 700, files 600, atomic writes,
  200 MB at most), so a scratchpad clean-up no longer loses it; it prints `shared: <title> -> <board>/s/<id>` (exit 2
  bad arguments or file, 3 store error); also `list`, `rm`, `url`. The same slug again is a new version (five earlier
  ones kept) and `/s/<slug>` always opens the newest; the same bytes twice within a minute are one item. Owner only:
  `GET /s/<id-or-slug>` and `/s/<id>/dl`, behind the same gate as the transcript files. Inline only for pictures,
  video and audio (with Range, so seeking works on a phone), PDF and plain text; Markdown formatted by the existing
  viewer; HTML in a sandbox without allow-same-origin; apk, exe, zip, office and anything unknown always download;
  `nosniff` on all. In the drawer a kept file shows its size and a **Download** button, and a **⋯** menu edits its
  caption or deletes it (after a confirm; both audited without the words). Store items reach only the owner's page
  (`/api/control/shares`), never `/api/state`; a transcript hand-off of the same file (same bytes or path) is shown
  once, as the kept copy. Transcript-derived items work as before. Notifications and the `tell-owner`/`bridge`
  wrappers are later phases. `tools/test-board-store.py` and `tools/test-board-store-ui.js` (in `tools/selftest`).

- **0.33.0 (17 Nov 2026):** **session notes** on Claude Control (the owner: "a way of adding a small note to a
  terminal session so that I am able to remind myself at a glance what the session is doing or what my thinking
  is or what sort of thing I want to do next"). One line per session (by its tmux name, so the note survives a
  restart and comes back when the project is opened again), up to 280 characters, plain text (line breaks,
  control and bidi characters removed). Shown on the row, the card, under the robot, in focus mode and on a strip
  under the terminal's title bar; edited from the terminal's pencil, the card's Note button, the session menu or
  focus mode. Owner only: never in `/api/state` or `/events`. Audited by length, never by its words. Also: the
  session menu's actions now open after its own Back entry is gone (a sheet opened at once lost its entry, so a
  later Back could leave the board). `tools/test-board-notes.js` (in `tools/selftest`).

- **0.32.0 (17 Nov 2026):** three more profiles, so a new project rarely has to be `custom` (the owner: the
  list "needs expanding, but not too granular"). In use across the estate today: python 3, ops-config 3,
  game 2, flutter 1, custom 5; the custom ones were a Godot game, a documentation workspace, a Go and
  JavaScript tool, a console project and the ad-hoc session. New: **`web`** (website or web app), **`game`**
  (an engine other than game) and **`docs`** (documentation, research, planning). Eight in all: python,
  web, game, game, flutter, ops-config, docs, custom. Existing projects keep the profile they have (it
  is a label), so `PROJECT_FILES_VERSION` stays at 0.31.0. The **New project** dropdown on Claude Control
  reads the list from `profiles/` (project-improver, 52e15f2), with the chosen profile's description shown
  under it, so a profile added on disk appears without a code change.

- **0.31.0 (17 Nov 2026):** the two session tips on Claude Control become working rules in every project
  (the owner: "is there any other things from the session tips that we should incorporate into the template?").
  Rule 4 now says when to save `docs/STATUS.md`: at every milestone and before ending a turn that finished
  real work, because an idle compaction gives no warning. New rule 8: at a natural break, or once a session
  has compacted three times, write a resume note under 100 lines and tell the owner it is safe to `/clear`,
  instead of compacting dozens of times (game-dev-lab had reached 52 in one session). Project-owned text
  changed, so `PROJECT_FILES_VERSION` moves to 0.31.0 and every templated project updates itself.

- **0.30.0 (17 Nov 2026):** **CC Conversation Flow**, a hands-free voice mode for one session at a time
  (the owner: "the closest representation of a free flowing conversation back and forth with little to no manual
  key pressing", optional). Panel menu › Voice › **Conversation Flow** turns it on; the mic stays open and the
  pill at the bottom (top on a phone with the panel open) shows and sounds each state. How it behaves, from
  project-improver's design (`reports/CC Conversation Flow design.md`: conversation research by Fable, the
  technical stack by Opus): it waits **1.2 s** of silence before taking a sentence as finished, then a **2.5 s
  grace window** (3.5 s after "and", "um", "so"…) in which more speech adds to the message, "scratch that"
  drops it and "send it" sends at once. Short earcons say heard, sent, done and needs you; phones also buzz.
  Read back first and sent only on "send": anything with a risky word (delete, push, reset, publish…) and
  anything under three words. The prompt asks Claude for a one-to-three-sentence spoken part above a `---`
  line; only that is read, then "Want the details?" and the mic reopens for 8 s (20 s when Claude asked a
  question); after that a falling tone, and a tap or the space bar brings it back. While Claude works it stays
  quiet for 20 s, then says a short line from what it is doing at 20 s, 1, 2 and 5 minutes and every 5 minutes
  after (*Progress lines: Quiet* turns these off). Voice commands: cancel / scratch that, hold on (30 s), repeat
  that, details, status, stop flow. **Interrupt by voice** (on by default, menu toggle): talking over a reply
  ducks it at once; more than about a second of speech stops it and is heard as the next message; a short
  burst is transcribed while ducked, so "mm-hm" or "yeah" lets it carry on and "stop" stops it. the owner's device
  tests (below) showed the board's own voice is not heard by the mic on his phone or his laptop, which is what
  makes this safe. **A locked phone**: Chrome hands the page pure silence while the track still says "live",
  so Flow notices, stops listening, drops anything half-heard (a cut-off sentence is never sent) and, when the
  screen is back, says why and listens again, or holds a finished message for send or cancel. Flow keeps the
  screen awake (Wake Lock) while on; pocket and in-car use need the Android companion app (then CCCC, now Claude Control Companion; a later phase). Flow's
  instruction to Claude is hidden from History (shown as "🎙 spoken") and from the board's request line.
  **Read-aloud is quicker for everyone**: the reply is spoken about 0.25 s after the turn ends (the page waits on
  the server, long-poll, instead of asking every 3 s) and the first piece is cut at a clause, so the voice starts
  in about 1–1.5 s rather than 2.5–6 s; turning *Read new replies aloud* off and on again no longer misses the
  next reply. **Device test page** `/flow-test` (owner only): an echo test (plays the board's voice two ways and
  transcribes what the mic heard, then a barge-in round) and a locked-screen test (records, pings the server every
  5 s, finds three spoken markers); results are saved to `~/.local/state/claude-board/flow-tests/` and audited.
  the owner's runs, 17 Nov: phone (Android 10, Chrome 157) and laptop (Edge 157) both 0% of the board's words heard,
  "stop, stop, stop" said over it heard exactly; phone locked: silence from 2.4 s, page frozen at about 62 s;
  laptop with the page hidden for 2 minutes kept listening. New routes, owner only and audited:
  `POST /api/control/say` (a board-voice line), `speak` gains `part` (spoken / rest) and `wait`/`since`
  (long-poll), `GET /flow-test`, `POST /api/control/flow-sample|flow-ping|flow-result`. The page's CSP gains
  `media-src 'self' blob:`. Code: `plugin/bin/board_flow.py`. Tests: `tools/test-board-flow.js` (headless
  Chromium with a fake microphone speaking made-up sentences: hears, waits, sends with the spoken-part request,
  reads only the spoken part, offers details, a risky prompt is read back and not sent, "mm-hm" carries on,
  "stop" stops, a silenced mic while hidden pauses and resumes, the menu toggles), `tools/test-board-flowtest.js`
  (the device page) and new checks in `tools/test-board-voice.py`, all run by `tools/selftest`. Not built yet,
  from the design: approving permission prompts by voice, earbud or steering-wheel buttons (Media Session), the
  extra read-back for a prompt to another session and for a low-confidence transcript, "shorter", semantic
  end-of-turn (Smart Turn), live captions while speaking, and the pocket/car loop in the Android companion app (then CCCC).
  **Smaller changes since 0.29.0:** the end-session button is a power symbol, not an X; idle robots and idle
  rows on the home page have it too (owner only, same End session sheet); the phone panel's title bar keeps
  Close at the right edge and its speaker is a latch (tap: read now and every new reply; tap again: off); in
  History, the owner's messages show his picture at a readable size in one tinted block.

- **0.29.0 (17 Nov 2026):** **End session** from Claude Control, one at a time or several at once, so closing a
  session no longer means opening its terminal and typing `/exit`. It types exactly that into the session's
  Claude, as the owner would: the conversation is kept, the tmux session and its shell stay, and opening the project
  again picks it up with `--continue`. **It only ever types into a Claude that is idle at an empty input box**,
  checked again just before the keys go in: one live Claude in that tmux session (its pane asked of tmux, the
  process running inside that pane, its registry entry's start time matching), the registry saying idle, the
  pane not scrolled back, synchronize-panes off, the input box drawn between its two rules (a trust, permission
  or choice dialog's `❯ 1. Yes` is not), no "esc to interrupt", no helpers or background work listed under the
  box, and nothing typed in it (Claude's own greyed suggestion, drawn dim, does not count; colours are parsed
  properly, so a `2` inside a colour is not mistaken for dim). After typing, the whole test runs again with
  exactly `/exit` expected in the box; if anything changed (a handoff or wake-up started a turn) Enter is not
  pressed and `/exit` is taken back. "ended" is reported only once the process has gone (otherwise: "sent, not
  closed yet"). The uncommitted-change count uses `git --no-optional-locks`, so it never blocks a working
  session's own git. Where: right-click a session row or card (a long press on a phone) › End session…;
  an **End** button on full session cards and in focus mode's top bar; **X** on the selected session; the
  palette's per-session button (Alt+X) and its **End idle sessions…** command. Each asks first, in a sheet
  (a bottom sheet on a phone; Enter confirms, Esc cancels) that says whether it is idle and warns, without
  blocking, about uncommitted changes in its folder and its helper worktrees ("3 uncommitted changes: they stay
  on disk, nothing is lost") and about helpers still running. **End idle sessions…** lists every session with
  its state: idle ones ticked (an idle one with helpers running is listed but not ticked),
  working, waiting and unsent-text ones greyed with the reason; All idle / None; confirmed, they end one after
  another with progress per row (ending… / ended / refused: why). An ended row greys until the live stream drops
  it. Owner only, same gate, same-origin check and audit as every control: `POST /api/control/end` (audited,
  with the outcome) and `POST /api/control/end-check` (read-only), in `plugin/bin/board_end.py`. Checked against
  a real Claude on a throwaway tmux server (trust dialog, unsent text, a running `!` command all refused; idle
  ended in 1.4 to 2 s, its shell left as `/exit` leaves it). Reviewed by a fresh-context reviewer; its findings
  (colour parsing, a turn starting between typing and Enter, helpers, synchronize-panes, git locks, a reopened
  session shown as ended) are fixed and tested. Tests: `tools/test-board-end.py` (44 checks on
  a throwaway tmux server with fake Claudes, including that removing the checks makes the same panes get ended)
  and 21 more in `tools/test-board-next.js` (desktop, phone, and the non-owner view showing none of it), both run by `tools/selftest`.
  **One project's page leads with its Now stage, and its card reads at a glance** (the owner, 17 Nov: "a more visual
  focus needs to be shown"; of the card and Status, "too wordy and not easy on the eye"). On a project's own page
  the Now stage is the largest panel at every size: beside a docked terminal it takes 43% of the height with the
  live feed as the shorter strip under it; from 1500px the feed is a slimmer column at the side; on a wide, short
  screen (1920x720) the stage and the feed stand over a whole timeline, with helper runs and 24 h charts behind
  "24 h charts"; on a phone the stage comes first, then the card, then the feed as one line with a button that
  opens it. Under the robot the state is the headline ("Working · 3m27s"). The session card is in tiers: one
  headline (the step it is on, else the request); progress bar, step and ETA on one line; context as one gauge
  with the compaction count and any tip as small chips; more than two helpers fold into one chip; the reply as
  plain text without Markdown marks; the long tail under Details. In Status the baseline gaps are one line that
  opens to a list, and the empty lines are one muted line. Nothing was removed, only tiered; the overview is
  unchanged. `tools/test-board-next.js` proves the stage is the largest panel and above the fold at 1440x900,
  1920x1080, 1920x720 and 412x915.
  **Shared Markdown opens formatted.** A .md file in "Shared with you" opens as a readable page (headings, task
  lists, tables that scroll on a phone, code, quotes, a front-matter box) in the board's theme; a raw / formatted
  chip flips to the file as written. Nothing in a shared file can run: HTML is reduced to safe formatting or shown
  as text, script and local links are switched off, local images are never fetched, and the page is served with
  no scripts at all (CSP sandbox, no script-src), owner only. Formatting (`plugin/bin/board_markdown.py`) runs in
  a child process with an 8 s limit and a 512 KB cap, so an awkward file falls back to plain text instead of
  stalling the board. Tests: `tools/test-board-markdown.py`, `tools/test-board-markdown-ui.js`.
  **Attachments go with a message sent from the terminal itself.** Before, a picture attached in a terminal
  panel was added only when the message was sent from the board's message box; Enter typed in the terminal sent
  the words without it, the thumbnail stayed, and the leftover piled onto the next message. Now, when Claude is
  at its input box, Enter (or Shift+Enter) adds the `[attached: <path>]` references to the end of the line, sends
  it and clears the tray; anywhere else (a permission question, a line ending in `\`, a `/command` being typed)
  Enter does what it always did and a note says the attachment waits. An Enter while a file uploads waits for
  it. Tests: `tools/test-board-attach.js` (a real web terminal and fake Claudes on a private tmux server).
  **Claude Control Car Companion (CCCC).** The Android Auto app is the board's companion, named and drawn that
  way: "Claude Control Car Companion", "CCCC" where a name is cut short, the board's mark plus a car badge as its
  icon (app 0.2.0, same package name, installs over 0.1.0). `plugin/bin/board_companion.py`: `GET
  /api/control/companion` (`api`, `board_version`, `min_app_version`, `latest_version`, `apk_sha256`) and `GET
  /api/control/companion/apk`, owner only; the APK lives outside git in `~/.local/share/claude-board/companion/`,
  put there by `android-auto/tools/publish` with its SHA-256, and is served only while its bytes match and only
  for a download started from the board. The owner sees a "Car Companion" button and palette command only on an
  Android phone; its sheet offers the download and "Set up the app" (`cccc://setup?board=…`), which the app
  treats as a proposal: plain https host names only, the address shown, a warning off Tailscale or on another
  tailnet, nothing saved until "Link". The app's phone screen says which board it belongs to, whether it is
  reachable and whether the two fit. Tests: `tools/test-board-companion.py`, `tools/test-board-companion-ui.js`,
  and the app's own unit and e2e tests. After updating, run `android-auto/tools/publish` once.

- **0.28.0 (17 Nov 2026):** Claude Control, the next level: same features, a faster and slicker page, and new
  ways to drive it. Nothing was removed; `tools/board-fit` still passes at the four screens.
  **Speed (measured first, on the demo page in headless Chromium, per second of wall time):** the page was
  being laid out again 60 times a second, for ever, on every device: an animation on a shape *inside* an SVG
  (the robots' arms, eyes and cog, the heartbeat mark, the timeline's "now" ping) makes Chromium lay the whole
  page out each frame. Each moving part is now a small layer of its own, animated on the compositor; the row
  lights and the red "needs you" breathing moved to transform/opacity too. Layouts per second 60 → 4; layout
  work 54 → 6 ms/s on the overview, 42 → 5 on the phone; main-thread time 605 → 427 ms/s (overview), 556 → 106
  (group page), 210 → 49 (phone). The map's drawing loop asked for 60 frames a second and drew 30, and
  kept asking while hidden; it now asks only for frames it draws and sleeps when the map is off screen. A hidden
  tab draws nothing and catches up when looked at. Each snapshot redrew the whole timeline and re-measured
  every panel; both now run only when their inputs changed. The once-a-second tick writes only figures that
  changed. **The live stream sends changes, not snapshots:** the first message is whole, later ones carry only
  the sessions and parts that differ, history as its new tail and the feed as its new head (`stream_message`,
  `stream_delta`, `list_tail`, `list_head` in `board`; `/api/state` is unchanged). With the owner's 18 real sessions a
  typical update fell from about 34 kB to 0.5–4.5 kB. Python's side was never the cost (a real snapshot builds
  in 11–17 ms).
  **Look and feel:** design tokens for space, corners, type, elevation and motion (`--s*`, `--r*`, `--t-*`,
  `--e1..3`, `--d1..3`, `--ease`, `--spring`); a deeper dark theme (edge light, layered shadows, glass header on
  scrolling pages); a state rail down the left of every session row; lit count tiles; routine feed lines step
  back and "needs you" lines step forward; hover, press and keyboard-focus states everywhere;
  `prefers-contrast: more` is honoured alongside reduced motion; one drawn icon set for everything new.
  **Slickness:** view transitions (a short cross-fade) on tab, theme, Orbits/Office and focus-mode changes; rows
  ease in and glide when the order changes (measured only when it does); toasts stack (`window.boardToast`:
  kinds, an action button, update in place); a prompt is shown as sent at once (the box clears, a "Sending"
  toast turns into "Sent") and the text is put back if the server refuses it; a short buzz on touch screens
  (`window.boardBuzz`, palette › Haptics to turn off); skeleton placeholders while "Shared with you" is read.
  **Phone first:** the five counts are one line and the two usage rings the next (was three rows); a bottom bar
  under the thumb (Now, Map, Timeline, Search, Focus) replaces the tab strip, with safe-area insets; swipe
  between the three panels; the feed is one line (its newest event) until tapped, so the sessions get the room:
  three or more rows where one and a half showed. **Wide screens:** from 1700px the sessions get a full-height
  column of their own (all of them visible, no inner scroll); a wide-and-short screen (1920×720, a car's
  dashboard) gets three columns and a slim count strip. Panels adapt to their own width with container
  queries (list, feed, tiles). The docked-terminal reflow keeps a rule's height condition.
  **New ways in** (`plugin/bin/board_next.py`, for every viewer; anything that acts is owner-only through
  `window.boardControl`): a **command palette** (Ctrl/Cmd+K, `/`, the Search button): jump to a session, open
  its terminal, send it a message, focus on it, run any board command; **keyboard shortcuts** with a `?` sheet
  (J/K, Enter, T, M, F, N, O, S, D, V, `[` `]`; single letters are off while a terminal is open on the page);
  a **"needs you" bar** under the header naming who waits and why, with one tap to its terminal, or, when a
  reply ended with a question, to **Answer** (quick replies, type, or speak); the tab title carries the count;
  **focus mode** (F, the Focus button, `?focus=1`): one session at a time in big type, its latest reply (in
  full for the owner), a big microphone and speaker, "read new replies" hands-free, arrows or a swipe for the
  next session, the screen kept awake: made for a passenger on a car's screen and for the phone. Remembered
  per device: phone panel, timeline range, Orbits/Office, feed open, focus text size and session.
  **Fixed on the way:** closing one overlay and opening another in the same tick could step the browser's
  history one entry too far, off the board (found by the new browser test). **Security model unchanged:** same
  header, same owner gate, same-origin check and audit; one addition, owner-only: `POST /api/control/speak`
  with `peek` and `text` returns the latest reply's text for focus mode. Tests: `tools/test-board-next.py` (20
  checks: the stream round trip, the page layers, the header) and `tools/test-board-next.js` (51 checks in
  headless Chromium at desktop, car and phone sizes), both run by `tools/selftest`.

- **0.27.0 (17 Nov 2026):** what thirteen migrations in one night taught the template, and a way for
  projects to keep up with it. **`baseline-update`** (and the `/baseline:update` skill) brings a project's
  own files up to the current template: mechanical where that is safe, a printed list for the owner where
  it is not (section 10, "Keeping a project up to date"); `PROJECT_FILES_VERSION` says when project-owned
  files last changed, and `baseline-check` and Claude Control show a project that is behind it.
  **SessionStart slot:** the owner command is now the same in every project (it reads the id from `projid`
  and the profile from the marker) and runs `tools/session-start` for the project's own lines; five
  projects had spliced a folder check or a safety line into the command. **New `custom` profile** (five
  projects had no fitting profile): its gate is the syntax of the project's own scripts plus its hard
  invariants. **ops-config gate** accepts YAML tags (`!include`, `!secret`: it failed on every real Home
  Assistant config), checks Python, skips helper worktrees. **Skeleton:** `.gitattributes` keeps `tools/`
  scripts LF (a CRLF shebang killed the gate in helper worktrees under `core.autocrlf=true`);
  `tools/check` carries the common wrapper shapes as comments; the operating model says "the main branch
  (`main`; `master` in an older repo)" and covers PR-only main. **`baseline-check`** gains four rows: a
  git repository, `.claude/settings.json` not git-ignored, LF scripts, project files current.
  **Migrate skill:** git first (init, nested clones, `.claude/` ignore), verify state claims before
  copying them, grep repo and memory dir for a renamed state file, ADR folders and memory-held state
  kept, the gate must be proven to fail, slow gates recorded. Flutter profile notes the workspace
  (monorepo) case. **Claude Control:** the Open picker shows ad-hoc's template pill like any other
  project's (it was skipped by name); a project's baseline gaps are rechecked as soon as a file the check
  reads changes (a fresh migration showed its old gap for up to five minutes); the Status panel shows
  `docs/STATUS.md` lines properly (`_italic_` lost its underscores' meaning and paths such as
  `docs/experiment-register.md` were shown as "[masked].md": only key-shaped strings are masked now, and
  a glob's asterisk is kept); the context legend and tooltip no longer promise a red band a session can
  never reach, and the red "checkpoint now" band now starts at four fifths of the auto-compact window
  when that is under 300k (240k at today's 300k window), so it cannot vanish when the window is re-tuned.
  **Standing rule:** sessions keep themselves in step with the template (a SessionStart check in the
  plugin, and `baseline-update --notify` at release time).
  **Cost defaults** (section 7) rewritten as the owner's decision of 17 Nov: sonnet, medium effort, compact
  window 300k as a ceiling, raised per session; with a how-to for re-tuning the window from experience. `plugin.json` version brought back in step (it had
  sat at 0.15.4).

- **0.26.0 (17 Nov 2026):** Claude Control speaks and listens. A **mic** in each terminal panel (message row
  on a phone, title bar on a laptop) records in the browser; the server transcribes it locally with **Parakeet
  TDT 0.6B v3** (onnx-asr) and the words go into the message box at the cursor, to check before sending
  (or sent at once, by choice). A **speaker** in the title bar reads the session's latest reply aloud with
  **Kokoro 82M v1.0** (kokoro-onnx), cleaned for listening (code blocks announced, paths shortened to file
  names, links to their site, markdown marks dropped) and sent a piece at a time as Ogg Opus, so it starts in
  1–2 s and the rest is made while it plays; tap again to stop. The panel menu gains a Voice section: reader
  (nine Kokoro voices, Heart by default), speed, *Read new replies aloud* (per session) and *After dictating*.
  The engines run in a new loopback-only user service, `claude-speech` (`tools/install-speech` sets up its
  venv, pinned packages, models and unit, then proves a spoken sentence is heard back). Engine choice comes
  from project-improver's community research and a benchmark on the server's Xeon (AVX only, no GPU): Parakeet
  and Kokoro both run at about a third of real time; Whisper large-v3-turbo took 60 s for 11 s of speech and
  misheard two words. New routes, owner only and audited: `POST /api/control/speak`, `GET
  /api/control/tts/<id>/<n>`, `POST /api/control/stt` (the recording is never stored), `POST
  /api/control/speech`. Tests: `tools/test-board-voice.py` (which reply, what is said, pieces, refusals, a live
  speak-then-hear round trip) and `tools/test-board-voice-ui.js` (desktop and phone in headless Chromium with a
  fake microphone), both run by `tools/selftest`.

- **0.15.4 (16 Nov 2026):** on touch screens, scrolling back opens a **history view**: one fetch of the
  session's scrollback (owner-only `/api/control/history`, tmux capture-pane, 3000 lines, audited) shown as
  text the phone scrolls natively, instead of a round trip to the server per scroll step. Drag down on the
  terminal or tap ▲ Up to open it; ↓ Live (or ▼ Down at the bottom, or typing) returns to the terminal.
  The minimise button is hidden on phones so the title bar fits.

- **0.15.3 (16 Nov 2026):** phone terminal opens at 20px (the owner's chosen size). Touch scrolling is smoother:
  wheel notches are batched into one message per frame (one per 40px of drag), and a flick keeps scrolling and
  slows down like a normal page.

- **0.15.2 (16 Nov 2026):** phone terminal: larger default text (about 34 columns), a size readout in the title
  bar (columns × rows · px), ▲ Up / ▼ Down scroll buttons at the front of the key row, and drag-to-scroll that
  the browser can no longer take over (touch-action none inside the terminal; pull-to-refresh is off while a
  terminal is open).

- **0.15.1 (16 Nov 2026):** phone terminal fixes. Text size follows the screen (about 37 columns on a phone,
  56 on a tablet-width screen; A−/A+ remembered per screen class). Finger-drag scrolls tmux history (sent as
  mouse-wheel notches). Typing goes through a native compose box sent as one paste + Enter, because a phone
  keyboard typing straight into xterm repeats text when closed and reopened mid-word; tapping the terminal no
  longer raises the keyboard. The full-screen terminal follows the visual viewport so the keyboard never covers
  it. The WebGL renderer is dropped before a size change (it drew text 2x and cropped at phone densities).

- **0.15.0 (16 Nov 2026):** Claude Control installs as an app (PWA): a manifest, the starburst icon, a service worker
  that never caches live state (it only shows an offline page when the server is unreachable), and an **Install**
  button plus a one-time card ("Not now" hides it for 14 days) where the browser offers installation; HTTPS address
  only. Terminals on phones and touch screens: full-screen, bigger title-bar buttons, A−/A+ text size (remembered),
  and a key row under the terminal with Esc, Tab, Shift+Tab, arrows, Enter, Ctrl+C, Ctrl+R and /. The page resizes
  with the on-screen keyboard. Global `autoCompactWindow` set to 400000 (was 500000), per the compaction research.

- **0.14.0 (16 Nov 2026):** Claude Control knows about context and compaction. The fixed 150k/250k context
  thresholds are replaced by the policy from the compaction research (project-improver, `research_notes/Context
  compaction sweet spot`), in absolute tokens: under 150k fine, 150k to 300k "compact at next break" (amber), 300k
  up to the auto-compact point "checkpoint now" (red). Every context gauge (session card, list row, orbit ring,
  office desk bar, 24 h chart) is coloured by band and carries a bright tick where auto-compact fires; that point
  is read per project from settings (the value of `autoCompactWindow` only; `CLAUDE_CODE_AUTO_COMPACT_WINDOW` in
  the board's environment wins) and cached for a minute. Per session the board now reads compaction boundaries
  from the transcript (time, trigger, tokens before and after; never the summary) and the plugin's `PreCompact` /
  `Compact` log lines (was the summary saved): the card says "compacted 2× · last 41m ago (auto) · summary saved",
  the feed gets "compacted (auto · 312k → summary)" with its own icon, and the key explains the bands, the tick
  and the icon. Claude Code records an idle compaction as "auto"; the board tells them apart by the quiet before
  it (every idle one on record began 54 minutes after the session's last row). Notes on the card: amber from three
  compactions ("consider /clear + a resume note"), red when an auto or idle compaction in the last day had no
  `docs/STATUS.md` or memory `resume-*.md` written in the half hour before it (from file times; a state file
  written since the compaction cannot be judged and is not flagged). `/api/state` carries `compact` and
  `ctx_window` per session and the bands in `thresholds`. `?demo=1` spans the bands and has a session with three
  compactions. Selftest: 102 checks.
- **0.13.0 (16 Nov 2026):** the page is now called **Claude Control** (title, header, key, plain view; the
  commands and services keep their names) and has its own mark, a small warm sunburst round a core that is also
  the heartbeat: lit and flaring while the stream is live, dimmed when it runs late, grey round a red core when it
  is lost. The same mark is the tab icon. The version stamp sits under the name at every screen size (it used to
  vanish at 1100px and below). The dark theme is no longer one flat slate: a still warm-and-cool glow behind the
  page, a faint top light on every surface, each region on its own slightly different tone (counts, map, timeline,
  sessions, feed), a coral brand accent used sparingly (mark, panel-title ticks, the key button), softer state
  colours and brighter secondary text; the light theme gets the same touches. **Shared with you** now opens on the
  left (a bottom sheet on a narrow screen) and stops at the terminal dock, so it never covers a terminal. The
  symbol strip under the map is gone (it ran out of room); everything it listed is in the `key`, and the map gets
  the height.
- **0.12.0 (16 Nov 2026):** **Shared with you**: a header button (with a count of new items and open questions)
  opens a list of what sessions have put in front of you in the last 14 days: published artifacts (opens the
  claude.ai page), files handed over by `tell-owner`, `bridge send/show` or SendUserFile (open through the board,
  owner only, only while the file is still on the server; HTML runs sandboxed), and AskUserQuestion questions with
  their options (open ones first). Read from session transcripts by `board_shares.py`; only hand-offs the tool
  confirmed are listed (`tools/test-board-shares.py`). Project and group pages show only their own items.

- **0.11.0 (16 Nov 2026):** one project's page is redrawn around what you want at a glance beside its
  terminal. Gone: the five count tiles (0 or 1 for one project), the path line, "Sessions 1 live", the
  session id and "live process", the project name repeated on the card and on every feed line, the
  constellation's key strip and the timeline's name column. Smaller: the usage rings (now two chips in the
  title line), the constellation (a "Now" stage), the output sparkline. Promoted: progress and ETA to the
  top of the card, a "waiting on you" banner, handoff notes waiting and baseline gaps as flags in a Status
  panel with the `STATUS.md` lines, and the helper runs (on the page instead of behind a button). The
  Terminal button hides while that terminal is open; a long step stays on the card beside it. Wide boards
  (1500px+) also show the 24 h charts. Group and multi-project pages and the overview keep their layout;
  the header now sheds words ("synthetic data", the date, the version) before the brand truncates. In the
  Office view the model's letter is written on each robot's laptop lid (the desk covered its chest).

- **0.10.1 (16 Nov 2026):** a session robot shows its model as a letter on its chest (H Haiku, S Sonnet,
  O Opus, F Fable; a plain chest light for anything else) instead of antennas, crown or cap. Also: the web
  terminal no longer asks "Leave site?" when you navigate away.

- **0.10.0 (16 Nov 2026):** one project's page (`?p=<id>`) is a no-scroll cockpit on screens 900px+ wide
  (beside the dock): project facts and session cards on the left, flow view and feed on the right, timeline
  below; the 24 h charts and helper runs sit behind "Charts and helper runs". For the owner, that session's
  terminal opens pinned on arrival, and while it is open the card drops its DOING/SAID and request lines.

- **0.9.1 (16 Nov 2026):** a newly opened terminal is pinned to the right by default (floats only where the
  screen is too narrow to dock); a terminal you unpinned stays floating when the page reloads.

- **0.9.0 (16 Nov 2026):** terminal panels can be pinned to the right edge (pin button, or drag a panel
  against the edge). Pinned terminals share one dock, stacked top to bottom; the board shrinks to the space
  left and reflows as if the window were that narrow (it keeps at least 900px; too narrow and pinning is
  off). Drag the dock's left edge to resize it; drag a pinned title bar away to float it again. The dock
  survives moving between board pages. A small version stamp (`v0.9.0·<sha>`, `+` if uncommitted) sits
  beside the title. Header buttons go icon-only below 1300px (they pushed the Fold-inner header wide).

- **0.8.0 (16 Nov 2026):** the board gets a drawn cast and in-page terminals. One hand-built, inline SVG
  icon and character set (no images, fonts or anything fetched) replaces the dots and emoji everywhere: a
  session is a desk robot whose head shape says the model (Haiku, Sonnet, Opus, Fable) and whose eyes, arms
  and lamp say working, long step, waiting on you or idle; helpers are drones in their job colour; "You" is a
  person beside the device the page is open on; requests, replies, messages, results, handoff notes, progress
  lines and failures each have their own glyph, in the constellation, the office, the feed, the session rows
  and cards. New states: a **long step** (one tool call running over a minute: hourglass and elapsed time), a
  **question** told apart from a **permission** prompt, and a **failed** message or helper result. A `key`
  button opens the full legend (`?key=1`). Web terminals now open as resizable panels on the page, with
  detach (section 8). Selftest: 95 checks.

- **0.7.0 (16 Nov 2026):** the board gets hands. Over Tailscale HTTPS (`https://my-server.example.ts.net/`),
  for the owner only: New project and Ad-hoc buttons, a prompt box and a web terminal on every session card.
  The board now binds loopback; a `claude-term` (ttyd) service serves `/term`. See section 8.

- **0.6.0 (15 Nov 2026):** the web board becomes live mission control: a one-screen, no-scroll overview for
  the laptop, ultrawide and both Fold screens; a flow view (orbits or office) with thought bubbles, flying
  messages, helpers and results; project and group pages by URL (`?p=`, `?g=`); context gauges, usage rings,
  demo mode. The board now also reads Claude Code's live session registry, so sessions started before the
  plugin appear at once. The activity hook additionally logs a tool name and short safe label per tool call
  and the SendMessage/Agent edges (never a command, a message body or a path). `tools/board-fit`;
  77 selftest checks.

- **0.5.0 (15 Nov 2026):** Stop-hook gate enforcement (`gate-stamp`), post-compaction re-orientation,
  weekly usage in the owner start-up line, cost-default recommendation (47 selftest checks).

- **0.4.0 (15 Nov 2026):** project-type profiles (python, game, flutter, ops-config) via
  `--profile`; skills `migrate`, `release`, `learn`; `audit` workflow; `docs/learnings.md` in the skeleton;
  selftest covers every profile, skill and workflow (40 checks).

- **0.3.0 (15 Nov 2026):** live web board on the Tailscale address (timeline, context and output tokens
  per session and helper), `Ctrl+b B` popup, Telegram ping when a session is blocked on the owner.

- **0.2.0 (15 Nov 2026):** shared parts became the user-scope `baseline` plugin (no more per-project
  copies); `skeleton/` holds only project-owned files; `.baseline` marker identifies migrated projects;
  `baseline-check --all`; `claude-board` global with ◆ markers; `tools/selftest`; `new-project` uses the
  template by default; `handoff` delivers live to running sessions.
- **0.1.0 (15 Nov 2026):** first version: owner model, four helpers, plan/debug skills, review-diff
  workflow, activity log and board, baseline-check, new-from-template.
