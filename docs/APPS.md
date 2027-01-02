# The apps

The board is a web page, so any browser works. Two apps show the same page natively and add what a browser cannot.

| | |
|---|---|
| **Windows** (`windows/`) | A Go and Wails app: Claude Control in a window of its own, your usage in the notification area, detachable views, a Wake the Server button with a countdown. Build with `windows/tools/build` (runs on Linux or Windows); see [`windows/README.md`](../windows/README.md). |
| **Android** (`android-auto/`) | A Kotlin app: the board on your phone, widgets, alerts, Android Auto, an optional built-in Tailscale, a Wake the Server button with a countdown. Build with `./gradlew assembleDebug`; see [`android-auto/README.md`](../android-auto/README.md). |

Pictures of the Windows app and its tray tiles are in the [tour](TOUR.md#in-the-windows-app).

Both apps ask for your board's address the first time (or open a `cccc://setup?board=https://your-board` link) and check
a release feed for newer builds; the feed is a build-time setting.

There are no pictures of the two apps here yet. The page they show is the same one as in the [tour](TOUR.md).
