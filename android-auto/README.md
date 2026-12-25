# Claude Control for Android (until 1.0.0: Claude Control Companion, "CC Companion")

**Since app 1.0.0 (18 Nov 2026) this is Claude Control itself on Android**, by One Development: one APK that opens
your board full screen, the way Claude Control for Windows does on the PC, and replaces the board's installed web
app (PWA). the owner: *"convert the PWA version of this app on the Android into a full Android native Android device app
instead so that the companion app can actually be migrated into just the one Android APK."* Plan and what is
deferred: `docs/plans/2026-11-18-android-native-app.md`. What the one APK holds:

- **The board, full screen** (`phone/BoardActivity`, the launcher tile "Claude Control"): the linked board in the
  system WebView, and only the board: any other link opens in the browser (`web/LinkRouter`, `web/BoardOrigin`).
  The microphone is granted to the board's origin only (`web/WebPermissions`; Android asks for it the first time
  the board wants it), sound plays without a tap first, file uploads and downloads work (downloads land in
  Downloads), storage and cookies last, Back goes back in the board, turning the phone never reloads it. When the
  board cannot be loaded a native page says why (`web/LoadProblem`: offline, "Can't reach the server: is Tailscale
  on?", board not running, insecure certificate) with **Retry**, **Open Tailscale** and **Settings**. The page
  can tell it is in the app from the user agent's `ClaudeControlAndroid/<version>` and calls
  `window.ClaudeControlAndroid.openSettings()` / `.reload()` / `.version()` (board origin only).
- **Settings** (`phone/SettingsActivity`, the old CC Companion screen): touch and hold the app icon and choose
  **Settings** (or **Reload**), or tap Settings on the error page. Board link, updates, usage, the car's voice, and
  **Remove the old web app** (finds the board installed from Chrome and opens Android's own uninstall question).
- **Usage notification and widgets**, **updates** from app-releases, and **Android Auto**: as below, except that
  tapping the notification or a widget now opens the board in this app. Since 1.1.0 the car says "Claude Control".
- **1.1.0: updates that keep Android Auto.** Android Auto lists the car app only while Google Play is its recorded
  installer, which is what UnknownAuto (`com.mag.unknownauto`) gives it. When UnknownAuto is on the phone, **Get the
  update** downloads and checks the APK (size and SHA-256) and opens UnknownAuto with it; tap **Install** there.
  Without UnknownAuto the app installs the update itself and says Android Auto may then stop showing it
  (`update/UpdateRoute`).
- **1.1.0: "needs you" alerts.** The board's web alerts (Web Push) cannot reach a WebView, so Settings has **Alert me
  when a session needs you**: the usage refresh notices each session that starts waiting on you and posts a
  notification (tap: that project on the board), taken back once it is answered. Within about a minute while the
  screen is on or charging with "Update every minute", otherwise within 15 minutes.

**Upgrade:** same package (`app.claudecontrol.debug`, the debug build signed with the server's debug
key), so 1.0.0 installs over CC Companion and keeps the board link, settings and permissions. The home-screen icon
may need adding again (the launcher entry moved from the settings screen to the board).

## 1.14.0: Tailscale built in

With **Built-in Tailscale** on (launcher icon long-press, **Connection**; off by default) the app needs no Tailscale
app: it is its own device on the tailnet (`claude-control-phone`), signed in once. `tsnet/` is the Go side (a
Tailscale `tsnet` node and a loopback HTTPS proxy with a per-start password that dials the board's host only);
`net/Tailnet.kt` points OkHttp at it and `web/TailnetWeb.kt` the web view. Only the board's host goes that way.
Downloads are then made by the app itself (DownloadManager cannot use it). Pages opened in the phone's browser
(other services on the server) still need the Tailscale app.

**Build:** `tools/build-tsnet` (arm64) before any Gradle build; `--emulator` adds x86_64; `--test` runs the Go
tests, which include a whole join against a stand-in control server. The AAR is not committed. `tools/publish`
builds it itself.

## Before 1.0.0: the companion

**The name.** Until app 0.4.0 (board 0.43.0) this was **Claude Control Car Companion (CCCC)**, when the car was
all it did; it was renamed when it became the board's general Android companion. The full name, "Claude Control
Companion", is what the installer, the phone's app list, the notification header and the phone screen show. Where
a name gets cut short (the launcher tile on the phone and in the car, car screen titles) it is **CC Companion**:
the full name would be cut to "Claude Contr…", which is what the board's own installed app is called, and the two
would be indistinguishable. **The icon** is Claude Control's own mark with a small phone badge at the lower right
(`branding/`, made by `tools/make-icons`; the same icon in the car). Kept from the old name on purpose: this
folder (`android-auto/`, tooling depends on the path), the package id (so updates install over the top and keep
the link), the `cccc://setup` link, the `branding/cccc-*` file names and `CCCC_PREVIEW_DIR`.

**In the car.** It uses Google's own Android for Cars App Library and its standard templates: lists, messages and buttons.
Android Auto draws those templates itself and applies its driving rules to them. Lists are shorter and text
is clipped while you drive, there is no keyboard, and there is no web page or video. Nothing in this app
gets around those rules.

## How it hangs off the board

- **You get it from the board.** On your Android phone, open Claude Control and tap the **Android app**
  button in the header (the Claude Control mark with a phone badge), or search the palette for "Android
  app" (or "companion"). The button is there only for the board's owner, only on an Android phone, and not on a
  car-sized screen: where the app cannot be installed, the board does not offer it. The sheet shows the
  published version and its checksum, **Download the app**, and **Set up the app with this board**.
- **The board sets it up.** "Set up the app" opens CC Companion with the board's address. CC Companion shows the address
  and asks **Link to this board?** Nothing changes until you tap **Link**. A link can come from anywhere
  (a web page, a message), so the app refuses anything that is not a plain `https://` host name, warns when
  the address is not a Tailscale one or is on a different Tailscale network from the board linked now, and
  never takes an address without asking. If a question like this
  appears when you did not just tap "Set up the app" on your own board, tap **Cancel**.
- **The phone screen says what it is linked to**: "Companion of Claude Control 0.28.0 at
  my-server.example.ts.net", whether the board can be reached and knows you as its owner, and whether
  the two fit together: "Up to date", "Update available" (with **Get the update from the board**, which
  opens the board's companion sheet), "This app is too old for the board", or "This board is too old".
  **Open Claude Control** opens the board in the browser.
- **In the car it exists only under Android Auto.** There is no car screen without Android Auto running
  on the phone. On the phone there is a launcher tile, "CC Companion", kept on purpose: setup, the microphone
  permission and the connection test need a way in that does not depend on the board being reachable.
  The same screen also opens from the board's setup link and from "App settings" on the system's
  app-info page.

## Install it (one time)

1. **Get the APK from the board.** On the phone, open Claude Control, tap **Android app**, then
   **Download the app**. (Nothing there yet? On the server run `android-auto/tools/publish`; see "For
   developers". Sending the file by Telegram or the bridge gallery still works too.)
2. **Allow the install.** Open the downloaded file. Android asks whether the app you opened it from
   (Chrome, Files or Telegram) may install apps. Tap **Settings**, turn on **Allow from this source**, then
   go back and tap **Install**. If Play Protect warns about an unknown developer, choose **More details →
   Install anyway**. It is your own debug build.
   - **Coming from 0.1.0 ("Claude Control", the orange star)?** Just install over it: the package name
     has not changed, so your settings, the microphone permission and the car launcher position are kept.
     Nothing needs uninstalling.
3. **Link it to the board.** Back on the board's companion sheet, tap **Set up the app with this
   board**. CC Companion opens and asks "Link to this board?" with the address; check it is yours and tap **Link**.
   (Or open "CC Companion" from the phone's launcher: the address is filled in already,
   `https://my-server.example.ts.net/`.) Then, in CC Companion:
   - Tap **Allow the microphone** and choose **While using the app**. Dictation needs this.
   - Choose a voice and speed if you like. Leave **Send dictation without asking first** off for now. You
     will then see what it heard and choose Send or Try again.
   - The screen tests the connection by itself; **Test connection** runs it again. You should see "Board:
     reached, you are the owner", a session count, "Speech service: running", and under "Companion of"
     the board's version and "Up to date".
4. **Turn on Android Auto's developer mode** (this is Google's own documented setting):
   1. Open Android Auto's settings. On most phones that is **Settings → Connected devices → Connection
      preferences → Android Auto**, or search Settings for "Android Auto".
   2. Scroll to the bottom and tap **Version** about ten times, until it asks "Allow development
      settings?". Tap **OK**.
   3. Tap the **⋮** menu at the top right and choose **Developer settings**.
   4. Tick **Unknown sources**.
   5. Restart Android Auto. Unplug from the car and plug back in, or force-stop Android Auto in the
      phone's app settings.
5. **Put it on the car's launcher if it's missing.** In Android Auto's settings, tap **Customise
   launcher** (on some versions it is under **Display**). Tick **CC Companion** (the Claude Control mark with a phone
   badge) and drag it where you want it.
6. **Make sure Tailscale is connected on the phone.** The app reaches the server only through Tailscale.
   The board checks that it's you from your Tailscale login, so there is no password or token in the app.

## Using it in the car

- **Sessions list.** Sessions that need you come first (red "Needs you"), then working ones (green), then
  idle ones. Under each name is what it is waiting for, what it is working on, or what it last said. The
  list refreshes itself every few seconds while it is on screen.
- **Tap a session** to see its latest reply, shortened, and these buttons:
  - **Read aloud / Stop.** The server's voice reads the reply through the car speakers and music dips under
    it. If the server's speech service is off, the phone's own voice reads it instead.
  - **Reply** (or **Answer** when it asked a question). Speak after the screen says "Listening…". It stops
    when you pause, or you can tap **Done**. The server writes down what you said. You then tap **Send** or
    **Try again**, or it sends straight away if auto-send is on.
  - **Approve.** This shows only when the session is waiting on a permission prompt. It first checks
    the board again. It sends nothing if the prompt has been answered, or if a different prompt has
    taken its place; if so it says "The question changed: have a look again" and shows the new one.
    Otherwise it presses "1" (Yes) in the session, without pressing Enter after it, so it can't confirm
    another prompt queued behind this one.
- **While driving versus parked.** Android Auto decides this, not the app. While you drive, lists can be
  shorter (the app shows "CC Companion: 6 of 9" when it has to cut), long text is clipped, and anything that needs
  the phone screen (such as granting the microphone) has to wait until you're parked. Reading aloud,
  dictating, sending and approving all work while you drive.

## Usage on the phone: notification and widgets (0.3.0)

The same reading the board's Windows tray app shows, on the phone: the 5-hour and weekly limits, from the board's
owner-only `GET /api/usage`. Nothing logs in anywhere; Tailscale says it is you.

- **Turn it on.** Open CC Companion on the phone. Under **Usage notification**, switch on **Show usage in a notification**.
  On Android 13 and later the phone asks whether CC Companion may send notifications: tap **Allow**. (Refused it once? The
  **Allow notifications** button then opens the app's notification settings.)
  - The notification is quiet (no sound, no pop-up) and stays: title `5h 59% · wk 43%`, then
    `resets 21:27 · 2 waiting · limit ≈ 20:55 at this rate`. Pull it down for both windows with their pace, who is
    waiting on you and the fullest context. Its status-bar icon is the 5-hour ring with its number. Tap it for the
    board (the installed board app if you have one); **Open usage** opens the board's usage sheet.
  - **Alert me at 70% and 90%** (separate switch): a notification that does pop up, once per limit window, for
    the 5-hour and the weekly limit. Jumping straight past 90% gives one alert, not two.
  - **Update every minute while the screen is on or charging**: off, the reading refreshes every 15 minutes, the
    most often Android lets an app refresh in the background. On, it refreshes about every minute while the screen is
    on or the phone is charging; it starts within 15 minutes of the screen coming on, at once when you plug in or
    open CC Companion. No permanent background service, so nothing extra sits in the notification shade.
- **Widgets.** Touch and hold the home screen, choose **Widgets**, then **CC Companion**: "Claude usage (small)" (2x1: the
  5-hour ring with its %, the weekly % and the reset beside it) or "Claude usage" (4x2: both rings with their resets
  and pace, who is waiting, the fullest context, when it was read). Tap a ring for the board's usage sheet, anywhere
  else for the board. Placing a widget is enough: it refreshes on the same timing as the notification, whether the
  notification is on or not.
- **More widgets (1.10.0).** Six more under the same **Widgets** list, all refreshed by the same background run as the
  usage widgets (no polling of their own; the session list is one extra call in that run, made only while one of them
  is placed): **Needs you** (2x2: how many wait for you, the first three by name), **Sessions** (4x3: up to five with a
  red/green/grey dot), **Quick reply** (3x1: one tap into the session that needs you, else the busiest), **Live feed**
  (4x2: the last three events in words), **Usage strip** (4x1: both rings with reset times and countdowns) and **server**
  (2x2: held awake or idle, how many sessions are busy, whether Claude Control is reachable). Tapping a name opens that
  session's page in the app. They show only session names, states and times: never a task, message or command. On Android
  12 and later their accent follows the wallpaper; before that it is the brand blue. Code: `glance/` (`GlanceData`,
  `GlanceWidgets`); tests: `GlanceWidgetsTest` (regenerate the preview PNGs with the command in its header).
- **Colours** are the board's rings: blue under 70%, amber from 70%, red from 90%, in the home screen's light or dark
  theme. **Grey** means the numbers are the last known, not current: the board could not be reached ("Tailscale
  off?"), CC Companion is not linked to a board yet ("Not linked"), the board is from before usage existed ("Board too
  old"), or the reading is more than 45 minutes old. The reason is written under the numbers.
- Times are the server's (Europe/London), like the board's.

## Troubleshooting

- **No usage notification.** Check the switch is on and **Notifications: allowed** shows under it. On Android 14 and
  later an ongoing notification can be swiped away; it comes back at the next refresh.
- **The widget is grey and says "Tailscale off?"** Connect Tailscale; it turns current again at the next refresh, or
  open CC Companion to refresh at once.

- **"Can't reach the server: is Tailscale on?"** Open Tailscale on the phone and connect. If the server is
  asleep, wake it first. The list keeps the last sessions it saw and says "Offline: last known".
- **"The board refused…" or "controls are refused".** The phone's Tailscale is signed in to a different
  account. Sign in with the account that owns the server.
- **"The server answered, but the board is not running on it."** Start the board service on the server.
- **Read aloud uses a robotic phone voice.** The server's speech service is off. Run
  `systemctl --user start claude-speech` on the server.
- **Dictation says "needs the microphone".** Open CC Companion on the phone, while parked, and tap
  **Allow the microphone**.
- **"This board is too old to know about its companion app."** The board is from before the companion. Update
  Claude Control on the server. The car screens still work with what that board has.
- **"This app is too old for the board."** Tap **Get the update from the board** and install the new build.
- **Tapping "Set up the app" does nothing.** The app is not installed yet: download and install it first.
- **The Android app button is not on the board.** It shows only on an Android phone, signed in to
  Tailscale as the server's owner. On a desktop, an iPhone, a tablet or a car-sized screen it is hidden.
- **"This car's Android Auto is too old for the car microphone".** Dictation needs car app API level 5 or
  later, which comes with recent Android Auto versions. Update Android Auto from the Play Store. The list
  and read-aloud still work.
- **The app isn't in the car at all.** Check that Unknown sources is ticked (step 4), restart Android
  Auto, and check Customise launcher (step 5).
- **Approve did nothing.** Someone had already answered the prompt, or a new prompt had arrived. The app
  sent nothing and said so. Look at the new question and approve again if it's right.

## For developers

- Gradle project, Kotlin. Run `./gradlew assembleDebug` to build and `./gradlew testDebugUnitTest lint` to
  test and lint (set `ANDROID_HOME=~/Android/Sdk` in a fresh worktree). Run `tools/e2e.sh` for live tests
  against a throwaway board with a fake HOME; it does a real speak-then-dictate round trip when the server's
  speech service is running, and checks the companion route against a stand-in build. It never touches a
  real session.
- **Publishing a build to the board:** `tools/publish` builds the debug APK and copies it to
  `~/.local/share/claude-board/companion/` (outside git) as `ClaudeControlCompanion-<version>.apk` (before 0.4.0: `CCCC-<version>.apk`, still served) with a `companion.json`
  holding its version, size and SHA-256. The board serves only that file, only to its owner, and only while
  the bytes still match the SHA-256. The build published before is kept for one step back. Bump
  `versionCode` and `versionName` in `app/build.gradle.kts` first, or phones will not see an update, and add
  the version's entry to `CHANGELOG.json` (plain-English notes for the owner; `docs/specs/app-changelog.md`): publish
  copies it beside the APK as `changelog.json` for the board's "What's new", and `tools/test-board-changelog.py`
  fails while the version has no entry.
- **The board's side** is `server/bin/board_companion.py` (tests: `tools/test-board-companion.py` and
  `tools/test-board-companion-ui.js`):
  `GET /api/control/companion` gives `{api, board_version, min_app_version, available, latest_version,
  latest_code, apk_sha256, …}` and `GET /api/control/companion/apk` gives the APK; both owner only. The app
  reads the first (`BoardApi.companion`) and `Compat.judge` turns it into one of: up to date, update
  available, app too old (`min_app_version`, set in board_companion.py), board too old (no route, or `api`
  below `Compat.NEEDS_BOARD_API`), nothing published.
- **The setup link** is `cccc://setup?board=<https origin>` (`SetupLink`). It only proposes: https only, a
  plain host name (no user@, no numbers-only address, no look-alike `xn--` letters), nothing after the
  origin. `SettingsActivity.propose` shows it and saves only on "Link".
- **Package name:** still `app.claudecontrol` (`.debug` for the debug build). It was left
  alone on purpose: renaming it would make Android treat CC Companion as a different app, so the old one would have
  to be uninstalled by hand and its settings, microphone permission and car-launcher position would be lost,
  for no gain anyone can see. If it is ever renamed, say so here: it means uninstall, then reinstall.
- **Icons:** `tools/make-icons` writes everything from one definition: `branding/*.svg` (the sources), the
  adaptive icon's vector drawables (background, foreground, a one-colour version for Android 13 themed
  icons), the adaptive `mipmap-anydpi` XML, the legacy `mipmap-*dpi` PNGs, `branding/cccc-icon-512.png`, and
  `server/bin/pwa/companion.svg` for the board. Since 1.3.0 the mark's centre is the bot's head. Run it with
  `--preview DIR` for a sheet to look at. The car uses the app icon (`Action.APP_ICON`).
- Screens: `car/SessionsScreen` (ListTemplate), `car/SessionScreen` (MessageTemplate), and
  `car/TalkScreen` (MessageTemplate steps: listening, writing it down, review). The phone screen is
  `phone/SettingsActivity`. HTTP is in `api/HttpBoardApi`, read-aloud in `audio/ReplyReader`, and the car
  microphone in `audio/VoiceRecorder` (CarAudioRecord, 16 kHz PCM sent to the server as WAV).
- Category: `androidx.car.app.category.IOT`. Minimum car API level 2; the microphone is checked for level 5
  at run time.
- **Usage** is `usage/`: `Usage.kt` (parse `/api/usage`, the words in Europe/London, `UsageAlerts` once per
  window, the board's colours), `UsageState.kt` (`UsageFetch`: fetch and keep, or keep the last answer and record the
  `Problem`; `UsageView`: what to show, greyed or not), `UsageNotifier`, `UsageWidgets` (two `AppWidgetProvider`s,
  RemoteViews; ring arcs are drawn white and tinted day/night with `setColorInt`), `UsageSchedule` (WorkManager: a
  15-minute periodic job, a one-off "now", and in fast mode a one-minute chain plus a run-when-plugged-in job),
  `RingArt`. `BoardApi.usageJson` is the one new call. Previews: `CCCC_PREVIEW_DIR=/dir ./gradlew testDebugUnitTest
  --tests '*UsagePreviewTest*'` draws the widgets and the notification, light and dark, with Robolectric.
- The longer reply text comes from `POST /api/control/car-reply` (`server/bin/board_car.py`). On a board
  without that route, the app shows the board's short `say` line.
- Approve calls `POST /api/control/prompt {session, text:"1", enter:false}`. With `enter:false` it types
  the keys only; any other value, or none, types the text and then Enter as before.
