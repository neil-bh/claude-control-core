# Claude Control for Android

The Android app for [Claude Control](../README.md). One APK that:

- opens your Claude Control board full screen in the system WebView (only the board; other links open in the
  browser). When it cannot be reached, a native page says why and offers the one thing that helps: **Wake the Server**
  when the server may be asleep or switched off, opening Tailscale, signing in, or trying again. It keeps asking by
  itself and opens once the server answers;
- **wakes the server** (Wake-on-LAN, and a relay if the server names one) with a countdown to when it should be back. It
  only ever does so for a tap: the button, or the launcher shortcut below. The time is an estimate that each real wake
  corrects, kept per server address;
- has a **Connection** screen that works without the server: the connection's state, the server's address, Tailscale,
  sign-in, checks and technical details under *Help with a problem*, and the app's version and updates;
- has launcher shortcuts (long-press the icon): **Wake the Server**, **Files**, **Usage** and **Connection**;
- shows usage (5-hour and weekly limits) in a notification and home-screen widgets, and can alert you when a
  session needs you;
- runs on **Android Auto** (Google's Android for Cars App Library, `IOT` category): sessions list, read the
  latest reply aloud, dictate a reply, approve a permission prompt;
- can update itself from a GitHub update feed (off unless you configure one, see below);
- optionally carries its own Tailscale node (**Built-in Tailscale**, off by default), so the phone needs no
  separate Tailscale app to reach a board on a tailnet.

Package/namespace `app.claudecontrol`; Kotlin; minSdk 29, target/compile SDK 36.

### Wake the Server and other apps

`BoardActivity` has to be exported, so any app can send it an Intent. It wakes the server only for one that carries the key
of a tap made in this app moments before (`wake/WakeTap.kt`: random, in memory, good once, for 15 seconds). The shortcut
opens `WakeActivity`, which is not exported and makes that key; Android starts a shortcut as the app that published it.
A screen rebuilt by Android, or reopened from Recents, wakes nothing.

## Requirements

- JDK 21 (Gradle's Kotlin toolchain is 21; the code targets Java 17).
- Android SDK with platform 36 and build-tools (`ANDROID_HOME`, or a `local.properties` with `sdk.dir=`).
- **`app/libs/tailnet.aar`**, the Go side of the built-in Tailscale. It is not committed; build it once with
  `tools/build-tsnet` (needs Go on `PATH` or `GO=`, and the Android NDK under `$ANDROID_HOME/ndk/` or
  `ANDROID_NDK_HOME`; caches go in `~/.cache/claude-control-android-go`, or `CC_ANDROID_GO`).
  `tools/build-tsnet --test` runs only the Go tests; `--emulator` adds x86_64.
  No Tailscale auth key or tailnet name is built in: the node signs in interactively on the phone, as its own
  device named `claude-control-phone`, and only ever dials the one board host you link.
- Python 3 and a checkout of the whole repository, only for `tools/e2e.sh` (it starts a throwaway board from
  `../server/bin`).

## Build, test, install

```sh
cd android-auto
tools/build-tsnet                  # once: app/libs/tailnet.aar
./gradlew test                     # unit tests (Robolectric, MockWebServer); no device needed
./gradlew assembleDebug            # app/build/outputs/apk/debug/
adb install -r app/build/outputs/apk/debug/*.apk
./gradlew lint
tools/e2e.sh                       # live tests against a throwaway board (optional)
```

The debug build is minified like release and its application id gets a `.debug` suffix, so it installs next to a
release build of the same app.

## Build settings

Each is a Gradle property (`-P` on the command line, or a line in `gradle.properties` /
`~/.gradle/gradle.properties`).

| Property | Default | What it does |
|---|---|---|
| `appId` (or env `CC_APP_ID`) | `app.claudecontrol` | The Android `applicationId`. A debug build appends `.debug`. Keep it the same between builds if you want installs to update in place. The manifest and the update file provider use `${applicationId}`; nothing else hard-codes it. |
| `feedUrl` (or env `CC_FEED_URL`) | empty | Where the app looks for newer builds (`BuildConfig.FEED_URL`). **Empty means no update feed**: the GitHub check is skipped, "Check for updates" says "No update feed is configured for this build", and only the board's own copy of the app (if it has one) is offered. Set it to one `latest.json` URL, or to a base URL holding `<id>/latest.json` and `<id>/CHANGELOG.json` for each app. It must be a `github.com` or `raw.githubusercontent.com` address: release files are accepted only from `https://github.com/<owner>/<repo>/releases/download/<tag>/<asset>` of that same repository. |
| `boardHost` (or env `CC_BOARD_HOST`) | `cc.example.com` | The host name in the links Claude Control sends (the host of `BOARD_URL`). `https` links to it under `/s/` and `/files/` can open in the app, as the item in Files. On Android 12+ each phone allows this once: the app's Connection screen, **Open links in this app**, **Add link**. |
| `keystoreProperties` (or env `CC_KEYSTORE_PROPERTIES`) | none | Path to a properties file with `storeFile`, `storePassword`, `keyAlias`, `keyPassword`. When given, release and debug builds are signed with it, so updates install over each other. Keep the file and keystore out of the repository (`*.jks`, `*.keystore`, `keystore.properties` are git-ignored). Without it, debug uses Android's default debug key and release is unsigned. |

Example: `./gradlew assembleDebug -PappId=com.example.cc -PboardHost=my-server.example.ts.net -PfeedUrl=https://raw.githubusercontent.com/you/releases/main/apps`

The `latest.json` contract (one per app id): `{app, version, tag, asset, url, sha256, size, date, notes_title}`,
with `url` exactly `https://github.com/<owner>/<repo>/releases/download/<tag>/<asset>`. The app downloads the APK
and installs it only if its size and SHA-256 match. This app is looked up under the ids `claude-control-android`,
`claude-control` and `cc-companion`; the highest version wins.

## How it finds the board

Open the app and it asks for the board's address (an `https://` host name, normally your server's Tailscale
name). A setup link does the same in one tap: **`cccc://setup?board=https://your-server.example.ts.net`**; the board's
**Android app** sheet offers it. The app only proposes the address and asks "Link to this board?". It refuses
anything that is not a plain `https` host (no user info, path, query or look-alike letters) and warns when the host
is not a Tailscale name or is on a different tailnet from the one linked now.

To get the APK onto a phone from your own board, publish it there: `tools/publish` builds the debug APK and copies
it, with its version, size and SHA-256, to `$BOARD_COMPANION_DIR` (default `~/.local/share/claude-board/companion`),
where the board serves it to its owner. `tools/publish --apk FILE --version V --code N` publishes a ready-made APK.
Bump `versionCode`/`versionName` in `app/build.gradle.kts` and add an entry to `CHANGELOG.json` first.

## Android Auto notes

- The car UI is Google's own template set: lists, messages and buttons. While driving, lists are shorter and text
  is clipped; nothing here gets around those rules. Dictation needs car app API level 5 or later.
- An app not installed from Google Play is listed by Android Auto only with developer settings on: in Android Auto's
  settings tap **Version** about ten times, open **Developer settings**, tick **Unknown sources**, restart Android
  Auto, then enable the app under **Customise launcher**.
- Android Auto lists the app only while Google Play is its recorded installer, which is what UnknownAuto
  (`com.mag.unknownauto`) provides. When it is on the phone, an update is downloaded, checked and handed to it;
  without it the app installs the update itself and Android Auto may stop listing it.
- Approve presses "1" in the session without Enter, after checking again that the same prompt is still showing.

## Layout

- `app/src/main/java/app/claudecontrol/`: `phone/` (activities), `car/` (Android Auto screens), `web/`, `net/`
  (the Tailscale proxy), `usage/` and `glance/` (notification and widgets), `update/`, `api/`, `audio/`.
- `tsnet/`: the Go library behind `app/libs/tailnet.aar`.
- `branding/` and `tools/make-icons`: icon sources and the script that regenerates every icon (`--preview DIR`).
- `CHANGELOG.json`: plain-English release notes, shown in the app and on the board.
