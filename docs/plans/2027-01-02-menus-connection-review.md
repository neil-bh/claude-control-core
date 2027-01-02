# Menus and the Connection screen: design review

2 January 2027. A review only: no product code was changed. File and line references are to commit `1a428f7`.
While this was written, the "Wake the Server" rename and countdown were being built in the working tree
(`windows/internal/wake/estimate.go`, `windows/shim.go`, `android-auto/.../wake/WakeEstimate.kt`, `phone/WakeRing.kt`),
so a few line numbers in those files will have moved.

**Scope.** Every right-click menu in the Windows app, every long-press menu in the Android app, and the Connection
screen on both: what is there, what is wrong, what it should be, and how to build it.

## 1. Summary

The menus work, but they grew one item at a time, and the result is three separate problems.

1. **"Connection" is not one thing.** On Android it is three different screens (the error page, a page in the menu,
   and a native screen titled "Device settings"). On Windows it is five (the start-up page, a page in the menu, rows
   inside the tray's "More", a hand-edited `settings.json`, and the About box). None of them shows the whole picture,
   and the one that explains most (the menu page) cannot be opened when the server cannot be reached, which is the
   only time anyone looks for it.
2. **The menus are ordered by when things were added, not by what people reach for.** The tray hides sign-in, the
   address, updates and four switches in a submenu called "More". The Android launcher menu offers Settings,
   Connection and Reload, all with the same icon, and not the things a long press is for (wake, Files, Usage).
3. **Problems are reported in the program's words.** "Get https://…/api/usage: dial tcp: i/o timeout", "Edit `board`
   in settings.json", "is Tailscale on?" when the server is simply asleep.

The recommendation, in one line: **one Connection screen per app with the same layout and the same seven states,
"Wake the Server" as its main button whenever the server does not answer, and menus regrouped so the top of each
one is "what needs me now".**

## 2. What was looked at, and how

| Screen | How it was judged |
|---|---|
| Session row menu (right-click / long press), desktop width and phone width | **Seen rendered** (throwaway server, demo data, app shell faked with the app's user-agent token and a stub settings bridge) |
| Menu › Connection page, as Windows app and as Android app, signed in and signed out | **Seen rendered**, same way |
| The main menu inside each app | **Seen rendered**, same way |
| Windows start-up page: connecting, cannot reach, waking (old wording and the in-progress ring) | **Seen rendered** from the HTML in `windows/shim.go`, opened as a file |
| Windows tray menu, Detached views submenu, sign-in window, About and address boxes, toasts | Code only |
| WebView2's own right-click menu in the window | Code only (Wails source shows it is switched on; the items are WebView2's, not listed in this repository) |
| Android error page, native "Device settings" screen, sign-in screen, loading screen, launcher shortcuts | Code only |
| Files list menu | Code only |

Nothing was run against a live server, a real phone or a real PC. The throwaway server was started and stopped by
its own process id.

## 3. Inventory: what exists today

### 3.1 Windows

**A. Tray icon menu** (both icons, 5-hour and weekly, carry the same menu). `windows/tray_windows.go:57-112`.

| # | Item | Notes | Line |
|---|---|---|---|
| 1 | *(greyed lines)* "Connecting to Claude Control…", then usage lines, or "Can't reach Claude Control: *raw error*" | text built in `internal/usage/text.go:103-150` | 61-63 |
| — | separator | | 64 |
| 2 | Open Claude Control | | 65 |
| 3 | Usage details | | 66 |
| 4 | Files / Files (3) | | 67 |
| 5 | Needs you: *session* (up to 3, hidden when none) | | 68-71 |
| 6 | Send wake signal (only while the server cannot be reached) | label in `wake_windows.go:67`; states "Sending wake signal…", "Wake signal sent, waiting…" at `:78-91` | 72 |
| — | separator | | 73 |
| 7 | **Detached views ▸** | `detach_windows.go:418-434` | 74 |
| | · None open (greyed) | | d:420 |
| | · *View*: bring to front, then *View*: close (two rows per open view, up to 8 views) | labels at d:473-474 | d:421-425 |
| | · Close all detached views | | d:427 |
| | · ☑ Always on top | | d:428 |
| 8 | **More ▸** | | 76 |
| | · ☑ Alert me at 70% and 90% | | 77 |
| | · ☑ Alert me when a session needs me | | 80 |
| | · ☑ Closing the window keeps it in the tray | | 83 |
| | · ☑ Start with Windows | | 86 |
| | · Claude Control address… (shows a box, then opens `settings.json` in an editor: `window_windows.go:331-337`) | | 98 |
| | · Signed in on this PC (greyed) / Sign out of Claude Control / Sign in to Claude Control… (shown as they apply: `auth_windows.go:356-365`) | | 99-101 |
| | · Two family apps, when installed | | 102-105 |
| | · Check for updates | | 107 |
| | · About Claude Control | | 108 |
| — | separator | | 109 |
| 9 | Quit | | 110 |

Left click on either icon opens the window (`:49`).

**B. Right-click inside the window.**

- On a session row or card: the **session menu** (section 3.3).
- In Files, on a file: the **file menu** (section 3.3).
- Everywhere else, in the main window, every detached view and the sign-in window: **WebView2's own browser menu**.
  Nothing switches it off: `createMainWindow` (`main_windows.go:232-256`) and the detached window
  (`detach_windows.go:120-139`) never set `DefaultContextMenuDisabled`, and Wails 3.2.0 enables the default menu
  unless that is set. So a right-click on the background offers browser items such as Back, Refresh, Save as and
  Print.

**C. Title bar and taskbar.** The standard Windows system menu (Restore, Move, Size, Minimise, Maximise, Close) and
the standard taskbar menu. The app adds nothing; there is no jump list.

**D. Toasts.** Alerts carry one button, "Open" (`main_windows.go:212-228`).

**E. The screens that stand in for "Connection".**

| Surface | What it shows | Where |
|---|---|---|
| Start-up page | "Connecting to Claude Control at *host*…"; when it fails: the raw error with a countdown to the next try, three hints (one says *Edit `board` in settings.json*), **Try now**, **Send wake signal** | `shim.go:88-120` |
| Menu › Connection (in the page) | "Linked and signed in · *host*", "Claude Control address · Change". No status, no sign in or out, no wake | `server/bin/board_menu.py:806-816` |
| Tray › More | address, signed in, sign out, sign in | above |
| About box | address, program path, settings path | `window_windows.go:315-329` |
| Sign-in window | its own small window | `auth_windows.go:91-130`, `authui.go:105-118` |

After the first successful load, the start-up page is never shown again (`launcherHTML` is only the window's first
page: `main_windows.go:240`). If the server goes to sleep while the window is open, the window keeps the stale page
or WebView2's error page until the server answers (`poll_windows.go:96-113`); the only wake control is in the tray.

### 3.2 Android

**A. Long press on the launcher icon** (`phone/BoardActivity.kt:930-944`). Three shortcuts, all with the app's own
icon:

| # | Label | Opens |
|---|---|---|
| 1 | Settings | the Settings page inside Claude Control (or the native screen when no server is linked) |
| 2 | Connection | the native screen, whose title is "Device settings" |
| 3 | Reload | reloads the page |

**B. Long press inside the app.**

- On a session row or card: the **session menu** as a bottom sheet (section 3.3). Native code adds nothing; the menu
  is the page's.
- In Files, on a file: starts selecting (no menu).
- On text: Android's own selection bar (Copy, Share, Select all).
- On links, images, widgets' contents: nothing of the app's. No native view has a long-press handler.

**C. The screens that stand in for "Connection".**

| Surface | What it shows | Where |
|---|---|---|
| Loading screen | "Connecting to *host*", then after 7 s "Still connecting. Is Tailscale on?" | `phone/LoadingView.kt:41-45` |
| Error page | a title and a paragraph, then up to six same-sized buttons in this order: **Retry**, Sign in to Tailscale, Use built-in Tailscale, Open Tailscale, Send wake signal, Settings | `BoardActivity.kt:788-835`; words in `web/LoadProblem.kt` |
| Menu › Connection (in the page) | "Linked and signed in · *host* · *phone name*", Built-in Tailscale (jumps to the native screen), Claude Control address · Change, Sign out of this phone | `board_menu.py:806-818` |
| Native screen "Device settings" | six cards: Get started, Claude Control (linked to, Open, address box, Save), Connection (Built-in Tailscale switch, its state, sign in/out, shared links), Sign-in, Settings ("…are now in Settings inside Claude Control"), Developer (Test connection), About (version, update, what's new, other apps, licences) | `phone/SettingsActivity.kt:138-447` |
| Sign-in screen, Confirm-it's-you screen | native | `SignInActivity.kt`, `StepUpActivity.kt` |

### 3.3 Menus that belong to the page (the same on both apps)

**Session menu**: right-click, or a half-second press. `server/bin/board_end.py:546-577`.

| # | Item | Shown when |
|---|---|---|
| — | *(heading: session name)* | |
| 1 | Open its page | more than one project on screen |
| 2 | Terminal | |
| 3 | Send a message | |
| 4 | Add a note / Change the note | notes available |
| 5 | Rename… | |
| 6 | Focus mode | |
| 7 | Select (several sessions) / Deselect (several sessions) | in the list |
| 8 | End session… (red) | |

There are no separators, "Add a note" and "Rename…" carry the same pencil icon, and no keyboard hint is shown
although Focus (F) and End (X) have keys.

**File menu** (Files, right-click with a mouse only): Open / Open the page · Download · Send to session… · Pin to
top / Unpin · Add a caption / Edit caption · Copy link · Select · Delete… (`server/bin/board_files.py:780-789`,
`:985-986`). On a touch screen a long press starts selecting instead (`:980-983`).

## 4. Problems, most important first

1. **There is no single Connection screen, and the fullest one disappears when it is needed.** The page in the menu
   only exists while connected. When the server cannot be reached, Windows offers a start-up page with no address
   change and no sign-in, and Android offers a stack of buttons. A person cannot answer "what am I connected to, is it
   awake, am I signed in, and what do I press?" in one place on either app.
2. **On Windows, a server that falls asleep mid-session leaves a dead window.** The start-up page with its wake
   button is only ever the first page. Later, the window shows a stale page or a browser error, and the wake control
   is two clicks away in the tray. This will make "Wake the Server" hard to find exactly when it matters, however
   good the new animation is.
3. **The tray menu buries what matters under "More" and "Detached views".** Sign-in, the address and updates sit
   beside four switches under a name that says nothing. "Detached views" takes a permanent top-level slot to say
   "None open", and gives every open view two rows. There is no "Settings" item, yet the page tells people to
   "right-click the Claude Control icon…, then Settings" (`board_menu.py:846-849`).
4. **Problems are explained in technical words, and sometimes the wrong ones.**
   - The raw network error is shown on the start-up page and in the tray (`poll_windows.go:110`,
     `usage/text.go:106-111`): seen rendered as "Can't reach Claude Control (Get https://…/api/usage: dial tcp: i/o
     timeout)".
   - "Changed the address? Edit `board` in settings.json" (`shim.go:111`), and the tray's address item opens that
     file in an editor (`window_windows.go:331-337`), while the page already has a proper Change field with a
     confirmation box.
   - Android says "Can't reach the server: is Tailscale on?" for a plain timeout with Tailscale already up
     (`LoadProblem.kt:37`), where a sleeping server is the likelier cause.
   - Android offers the wake button when the server answered with 502 to 504 (`LoadProblem.kt:17`, `:59`): it is
     awake, and waking it does nothing.
   - The Connection page reads "This computer this app is linked to" and "Reach this computer without the Tailscale
     app" (seen rendered): the server's name placeholder falls back to "this computer", which on a phone means the
     phone.
   - "Linked", "connected", "signed in" and "set up" are used for overlapping ideas.
5. **The Android launcher menu and error page do not put the useful thing first.** "Reload" is a shortcut although
   pulling down does it; "Connection" opens a screen titled "Device settings"; all three icons are identical. On the
   error page the wake button is fifth of six, styled like the rest, and Retry is always the main button even when
   retrying cannot help.
6. **The session menu is a flat list.** Eight items with no grouping, two identical icons, wording that explains
   itself ("Open its page", "Select (several sessions)"), and the same first item whether the session is idle or
   waiting for an answer.
7. **A browser menu appears inside an app.** Right-clicking the background of the Windows window offers browser
   items. Some do nothing useful here, and they sit one pixel away from the app's own session menu.
8. **Small inconsistencies.** Windows has no sign-out on its Connection page and Android has no sign-in on its
   (signed out, the page shows an amber host name and no button: seen rendered). A long press means "menu" on the
   Overview and "select" in Files. The two tray icons show the same first line. Three Android strings still say "the
   board" (`strings.xml:32`, `:91`, `:109`).

## 5. One vocabulary

Use these words everywhere, and no others for the same idea.

| Word | Means | Replaces |
|---|---|---|
| **the server** | the computer Claude Control runs on (or its name, when one is set) | "this computer", "the board", "host" |
| **address** | where the app looks for it | "board URL", "`board` in settings.json", "linked to" |
| **connected** | the server answered just now | "linked", "reachable" |
| **signed in** | this device is approved | "linked and signed in", "set up" |
| **asleep / switched off** | why it is not answering | "down", "offline", "no answer" |
| **Wake the Server** | the button, always these three words with this capitalisation | "Send wake signal" |

## 6. The Connection screen

### 6.1 Principle

One screen, called **Connection**, built **natively in each app** so it works whether or not the server answers.
It has the same layout on both apps. The app shows its top half, full size, whenever Claude Control cannot be shown;
the whole screen opens from the menus when everything is fine.

- **Windows:** a small window of its own (about 460 × 620), made the same way as the existing sign-in window. The
  start-up page becomes the same status block, full window. When the server stops answering mid-session, the main
  window switches to that block and returns to where it was once the server answers.
- **Android:** the existing native screen, retitled **Connection** and reordered. The error page becomes the same
  status block, full screen.
- **The Connection row in the page's menu** stays where it is (under Account) but opens the native screen directly
  on both apps, instead of a second, thinner copy.

### 6.2 Layout

```
┌──────────────────────────────────────────────┐
│  ← Connection                                │
│                                              │
│            ( state picture )                 │   a tick, working dots, a sleeping face,
│          Connected to my-server              │   or the wake ring
│    Answered a moment ago · signed in         │
│                                              │
│     [  main button for this state  ]         │   one filled button, at most one quiet one
│          quiet second action                 │
├──────────────────────────────────────────────┤
│  SERVER                                      │
│  my-server                                   │
│  my-server.example.ts.net          Change    │
│  Wake the Server                       ›     │   always here; says "Awake" when connected
├──────────────────────────────────────────────┤
│  HOW THIS DEVICE REACHES IT                  │
│  Android: Built-in Tailscale        [ on ]   │
│           Connected as me@example.com        │
│           until 3 Mar 2027        Sign out   │
│  Windows: Tailscale on this PC               │   one line and "Open Tailscale"
├──────────────────────────────────────────────┤
│  SIGN-IN                                     │
│  Signed in as My phone            Sign out   │
├──────────────────────────────────────────────┤
│  ▸ Help with a problem                       │   folded: Test the connection, the technical
│                                              │   error, last answered, copy details
│  Claude Control for Android 1.15.1 · Update  │
└──────────────────────────────────────────────┘
```

What leaves the Android screen: the "Settings" card that only says settings moved (becomes one line, "All
settings", at the bottom), the always-open address box and Save (becomes a row with Change), "Developer" (becomes
"Help with a problem"), and the long About card (version and Update stay as one line; what's new, other apps and
licences already live in Apps and About inside Claude Control). "Open links in this app" moves to the Settings page
under This device.

### 6.3 States

The same seven states on both apps, each with one title, one line, and one main button.

| State | Picture | Title | Line under it | Main button | Quiet action |
|---|---|---|---|---|---|
| **Connected** | tick | Connected to *my-server* | Answered a moment ago · signed in as *My phone* | Open Claude Control | — |
| **Connecting** | working dots | Connecting to *my-server*… | after 7 s: "Taking a while. It may be asleep." | — (after 7 s: Wake the Server) | Connection details |
| **Not answering** (timeout, refused, name not found, with the network fine) | sleeping | *my-server* isn't answering | It may be asleep or switched off. Trying again in 12 s. | **Wake the Server** | Try now |
| **Waking** | ring with countdown | Waking *my-server* | see 6.4 | — | Stop waiting |
| **This device is offline** (no network, or Tailscale off) | broken link | This phone is offline / Tailscale is off on this PC | Connect to Wi-Fi or mobile data. / Turn Tailscale on, then try again. | Try now (Android, Tailscale app installed: Open Tailscale) | Use built-in Tailscale (Android) |
| **Sign-in needed** (Claude Control's own, or the built-in Tailscale's) | key | Sign in to use Claude Control / Sign in to Tailscale | This PC isn't signed in yet. / Needed once, and again when it runs out. | Sign in | Connection details |
| **Something else is wrong** (server awake but Claude Control not running; certificate not trusted; refused) | warning | Claude Control isn't running on *my-server* / The connection isn't secure / *my-server* refused this device | one plain sentence each | Try now (none for "not secure") | Help with a problem |

Rules that go with the table:

- **Wake the Server is the main button only in "Not answering"**, and is never offered when the server answered
  (502 to 504), when the device itself is offline, or for a certificate problem.
- If the wake details have never been fetched, the button is still shown in "Not answering" but opens one line:
  "Connect once at home first, so this phone learns how to wake *my-server*."
- The technical error is never in the title or the line. It lives under "Help with a problem".
- Colour: red only for "Something else is wrong". A sleeping server is normal and is shown calm (the muted colour),
  not as an error.

### 6.4 Wake the Server: waiting, success, overdue

Taking the in-progress ring (seen rendered: a ring with "0:18", "Waking the server", "Usually back in about 30
seconds") as the base:

| Moment | Ring | Title | Line | Buttons |
|---|---|---|---|---|
| Sending (first second or two) | empty, gentle pulse | Waking *my-server* | Sending the wake signal… | Stop waiting |
| Waiting, judged **asleep** | fills as the clock counts down: "0:24" | Waking *my-server* | Back in about 30 seconds. | Stop waiting |
| Waiting, judged **switched off** | same, longer clock: "1:50" | Starting *my-server* | It looks switched off, so this takes about 2 minutes. | Stop waiting |
| Sleep estimate passed, now treated as off | the ring eases back to its new position (no jump), the clock restarts from the longer estimate | Starting *my-server* | Not back yet, so it was probably switched off. About 1:30 more. | Stop waiting |
| **Overdue** (past the longer estimate, still inside the give-up time) | amber, slow pulse, no clock; shows time over: "+0:20" | Taking longer than usual | Still trying. Some starts take a few minutes. | Try now · Stop waiting |
| **Back** | ring completes, tick for about a second | *my-server* is back | Opening Claude Control… | — (the page loads by itself) |
| **Gave up** | sleeping picture | *my-server* didn't answer | Check it has power and is on its network. From away from home, the wake signal needs the relay. | **Wake the Server again** · Connection details |
| Could not send | sleeping picture | Couldn't send the wake signal | Try again on the home network. | Wake the Server · Connection details |

Details:

- Say **"about"** with every time. It is an estimate, and after a real wake the app corrects it.
- "Stop waiting" only stops the countdown and returns to "Not answering"; it cannot un-wake the server.
- With reduced motion: no pulse and no sweep, the clock text alone.
- For screen readers: announce the title on each change of row in the table above, not every second.
- **In the Windows tray**, the row reads "Wake the Server"; while waiting it is greyed and reads "Waking the
  server… about 0:25" (updated every five seconds), then "Waking the server… taking longer than usual". The tray
  icons' tooltip says the same. One toast on success, "*my-server* is back"; one on giving up. Clicking either toast
  opens the window.
- **On the Connection screen when connected**, the Wake row in the Server card reads "Awake" and is not a button.

## 7. Proposed menus

### 7.1 Windows tray

> **Superseded the same day.** The menu below still had too many rows. What was built is four rows on an ordinary day
> (Open Claude Control, Settings…, About and help…, Quit Claude Control), no submenus, and situational rows only when they
> apply. The switches are in Settings and under About and help…. See `windows/traymenu.go`.

```
Connected to my-server                        ← one status line, greyed. Otherwise:
5-hour 59% · resets 14:20 (in 56 min)           "my-server isn't answering"
Weekly 43% · resets Thu 03:44                   "Waking the server… about 0:25"
─────────────────────────                       "Sign in needed"
Wake the Server                               ← only when not answering; first, so it is under the pointer
Sign in to Claude Control…                    ← only when sign-in is needed
Needs you: my-app                             ← up to three
─────────────────────────
Open Claude Control                           ← the default item (bold)
Files (3)
Usage
─────────────────────────
Pop-out windows ▸                             ← only while at least one is open
    Tower                                        click: bring to front
    Live feed
    ─────
    Close all
Connection…                                   ← opens the Connection window
Options ▸
    ☑ Tell me when a session needs me
    ☑ Tell me at 70% and 90% of a limit
    ─────
    ☑ Start with Windows
    ☑ Keep running when the window is closed
    ☑ Keep pop-out windows on top
    ─────
    All settings…                             ← opens Settings in the window
Other apps ▸                                  ← only when one is installed
─────────────────────────
Check for updates
About Claude Control
Quit Claude Control
```

Changes and why:

- **"What needs me" first.** Wake, sign-in and waiting sessions sit directly under the status, above the everyday
  three.
- **"More" is gone.** Its switches become **Options**; the address and sign-in rows become **Connection…**; updates
  and About come up to the bottom group where people expect them.
- **"Detached views" becomes "Pop-out windows"**, is hidden when none is open, and has one row per window. A window
  is closed with its own X.
- **Wording.** "Usage details" → "Usage". "Closing the window keeps it in the tray" → "Keep running when the window
  is closed". "Alert me at 70% and 90%" → "Tell me at 70% and 90% of a limit". "Quit" → "Quit Claude Control".
- **Status line in plain words**, built from the state in 6.3, never the raw error.
- Each icon's menu leads with its own limit (the weekly icon shows the Weekly line first).

### 7.2 Right-click inside the Windows window

- Keep the **session menu** and the **file menu**.
- **Switch off the browser's menu** except where it helps: on selected text (Copy) and in a box you can type in
  (Cut, Copy, Paste, Select all). On the background, cards and links, right-click then does nothing unless the page
  has a menu of its own there. This is a few lines in the page script the app already injects.
- Leave the title bar and taskbar menus as Windows provides them.

### 7.3 Session menu (both apps)

```
my-app · working 25 s                         ← name and state in the heading
─────────────────────────
Answer…                                       ← only when it is waiting on you; first and highlighted
Open
Open terminal
Send a message…
─────────────────────────
Rename…
Add a note… / Edit note…
Focus mode                              F
Select
─────────────────────────
End session…                            X     ← red
```

- Grouped: go to it · change it · end it. Thin separators between groups.
- "Open its page" → "Open". "Terminal" → "Open terminal" (as the header button says). "Change the note" → "Edit
  note…". "Select (several sessions)" → "Select"; the Select bar that appears explains the rest.
- An ellipsis on every item that asks something before acting, and only on those.
- A different icon for the note (a note) from Rename (a pencil).
- Key hints on desktop only, and only for keys that already exist.
- On a phone it stays a bottom sheet with the same order; add a grab handle and let a swipe down close it.

### 7.4 Android launcher icon (long press)

| # | Label | Icon | Does |
|---|---|---|---|
| 1 | Wake the Server | power | opens the app straight into the wake countdown (or says "*my-server* is already awake" and opens it) |
| 2 | Files | files | opens Files |
| 3 | Usage | rings | opens Usage |
| 4 | Connection | link | opens the Connection screen |

Android shows the first nearest the icon. "Settings" and "Reload" go: Settings is one tap away in the menu and on
the system's app-info page, and pulling down reloads. Each shortcut gets its own single-colour icon. A shortcut tap
is a deliberate tap, so this keeps the rule that the server is only ever woken by one.

### 7.5 Android error page

Replaced by the status block of 6.2 and 6.3: one filled button, at most one quiet one, and a "Connection details"
link that opens the full screen. The six-button stack goes.

### 7.6 Long press elsewhere on Android

Leave text selection to Android. Leave Files as it is (long press selects, as file lists do on Android); the
Overview keeps "long press opens the menu, and Select is in it". Document the difference in `docs/board.md` rather
than forcing one rule on both.

## 8. How it fits the rest of the product

- **The menu in the page:** Account › Connection stays, and opens the native screen. Its one-line summary under
  Account reads "Connected to *my-server* · signed in".
- **Settings › This device** keeps device switches (start with Windows, alerts, the car). Nothing about the address,
  sign-in or Tailscale lives there; it carries one row, "Connection", that opens the same screen.
- **Widgets and the car** already say whether the phone can reach Claude Control; their "can't reach" wording should
  use the titles in 6.3.
- **The sign-in window (Windows) and sign-in screen (Android)** stay separate screens, opened from the Connection
  screen's Sign-in card and from the "Sign-in needed" state.
- **One wording source:** a short `docs/specs/connection-states.md` holding the tables in 6.3 and 6.4, which both
  apps' strings and tests are checked against.

## 9. Implementation breakdown

### 9.1 Quick wins (wording, order, small logic; no new screens)

| File | Change |
|---|---|
| `windows/tray_windows.go` | Rebuild `buildMenu` in the order of 7.1: attention rows first, "Options" and "Connection…" in place of "More", updates and About at the bottom, new labels. "Connection…" can open the page's Connection page until the window in 9.2 exists. |
| `windows/detach_windows.go` (`addDetachedMenu`, `refreshDetMenus`) | Rename to "Pop-out windows", hide the submenu when none is open, one row per window, move "on top" to Options. |
| `windows/internal/usage/text.go` (`MenuLines`) and `windows/poll_windows.go:110` | Plain status line; keep the raw error for the log and the details fold only. Add a small pure function that sorts an error into the states of 6.3 (with tests). |
| `windows/shim.go` (`launcherHTML`) | New titles and lines from 6.3; drop the `settings.json` hint; add a folded "Help with a problem" holding the technical error; "Wake the Server" as the filled button. |
| `windows/shim.go` (`pageJS`) | Suppress the browser's right-click menu except on selected text and editable boxes (7.2). |
| `windows/window_windows.go` (`boardAddress`, `about`) | The address item stops opening `settings.json`; it opens Connection. About drops the two file paths (move them under "Help with a problem"). |
| `windows/wake_windows.go` | Toast and row wording from 6.4. |
| `android-auto/.../web/LoadProblem.kt` | Timeout with Tailscale up → "isn't answering" with wake as the main action; no wake for 502 to 504; titles and lines from 6.3. Update its tests. |
| `android-auto/.../phone/BoardActivity.kt` (`buildErrorBox`, `showProblem`) | One filled button chosen by state, one quiet button, a "Connection details" link; wake is no longer fifth. |
| `android-auto/.../phone/BoardActivity.kt` (`publishShortcuts`) | The four shortcuts of 7.4 with their own icons (new vector drawables), and a wake action for the first. |
| `android-auto/.../phone/SettingsActivity.kt` | Title "Connection"; order: status, Server, How this phone reaches it, Sign-in, Help with a problem, version line. Remove the "Settings moved" card. |
| `android-auto/app/src/main/res/values/strings.xml` | New wording; remove "the board" from `tailnet_failed`, `signin_first`, `signin_out_done`; `settings_device` → "Connection". |
| `android-auto/.../phone/LoadingView.kt` | "Taking a while. It may be asleep." in place of "Is Tailscale on?". |
| `server/bin/board_end.py` (`openMenu`) | Order, separators, wording, icons, state heading, the "Answer…" first item, key hints (7.3). |
| `server/bin/board_menu.py:806-818`, `:846-849` | Fix the two "this computer" lines (do not use the server-name placeholder there); add Sign in when signed out and Sign out on Windows; correct the toast that points at a tray item that does not exist. |
| Changelogs and versions | `CHANGELOG.md`, both app changelog JSON files, the three version files. |

### 9.2 Larger changes

| Piece | Files | Notes |
|---|---|---|
| **One state model for both apps** | new `windows/internal/conn/` (pure Go, tested on Linux); new `android-auto/.../web/ConnState.kt` taking over from `LoadProblem`; new `docs/specs/connection-states.md` | Same seven state names and the same strings on both sides; tests compare each app's strings with the spec. |
| **Windows Connection window** | new `windows/connection_windows.go` and `windows/connui.go`, modelled on `auth_windows.go` and `authui.go`; `window_windows.go` (`message`: a new message from the page's Connection row); `settingsbridge.go` (facts: connected, last answered, wake ready) | The status block's HTML is shared with `launcherHTML` so the two cannot drift. |
| **Windows: the window follows the connection mid-session** | `windows/poll_windows.go`, `windows/main_windows.go` | After two failed checks in a row, remember the current address, show the status block in the main window, and go back to that address when the server answers. Closes problem 2. |
| **Android: one status view** | new `android-auto/.../phone/ConnectionView.kt` used by both `BoardActivity` (full screen) and `SettingsActivity` (top card) | Replaces `buildErrorBox`; hosts the wake ring. |
| **Page's Connection row opens the native screen** | `server/bin/board_menu.py`; `windows/shim.go`; Android already has `openConnection` (`phone/BoardBridges.kt:69-70`) | The thin page version remains only for app versions that predate the native screen. |
| **Wake states** | the in-progress wake files on both apps | Add "Stop waiting", the eased hand-over from asleep to switched off, the overdue look, and the give-up screen of 6.4. |
| **Tests** | a pure "menu spec" function for the tray so its order is tested on Linux; `tools/test-board-menu.js` and the end-session UI test for 7.3 and the Connection rows; Kotlin tests for state mapping and shortcuts | |

Suggested order: 9.1 in the same release as the wake rename (they touch the same strings), then the state model and
the two Connection screens in the next.

## 10. Not verified

- **WebView2's right-click items** were not seen. That the menu is enabled is read from the Wails 3.2.0 source; which
  items appear, and whether "open link in new window" escapes the app's link handling, needs a look on a PC.
- **The tray menu, the Detached views submenu, toasts and the sign-in window** were judged from code. Whether Wails
  can bold a default item or hide an empty submenu cleanly was not tried (`SetHidden` exists on items; bitmaps and
  tooltips exist too).
- **Android native screens and the launcher shortcut menu** were judged from code; no emulator or phone was used.
  Whether the long press on a session row also starts Android's text selection on some phones was not tested.
- **The rendered Connection page** used a stub in place of each app's settings bridge, and the demo server's default
  server name; an installation with a name set will read differently in the two lines flagged in problem 4.
- **The wake ring** was rendered once from the working tree mid-change; it may look different by release.
- **Switching the main window to the status block and back** assumes the window can be given HTML and later an
  address again (`SetHTML` exists in Wails 3.2.0); whether the page script is re-registered cleanly after that was
  not tried.
