# Android Auto Desktop Head Unit (DHU) on the server

Installed 19 Nov 2026 (SDK at `~/Android/Sdk`, 4.5 GB on `/`, which is 93% full; AVD on `/data`):
- `emulator` 37.2.13, `system-images;android-34;google_apis_playstore;x86_64`, `extras;google;auto` (DHU 2.0, configs in
  `~/Android/Sdk/extras/google/auto/config/`: `default_wide.ini`, `default_720p.ini`, ...).
- AVD `auto34` in `ANDROID_AVD_HOME=/data/android/avd`. Boots headless with KVM in ~90 s (E4: booted, adb OK, Android 14).
- Runner: `tools/dhu` (emu-start, install, run, shot, emu-stop). Xvfb and ImageMagick `import` are present.

## What is blocked (E4)
The Play image ships Android Auto (`com.google.android.projection.gearhead`) only as a **stub** (1.2.531830-stub): no
launcher activity, no settings, no head-unit-server. It becomes real only via a Play Store update, which needs a Google
account sign-in. Sideloading mirror APKs and signing in were deliberately not done. So the DHU cannot project from the emulator.

## What the owner has to do (once), then the runner works
Preferred: a real Pixel (one was already visible in `adb devices` over wireless debugging, serial `adb-49111FDKD0021D-...`):
1. Phone: Android Auto settings, tap Version 10 times, three-dot menu, **Developer settings**, **Start head unit server**.
2. On the server: `adb devices` must list it; `tools/dhu install <serial>`; `tools/dhu run <serial> 1280x720`
   (forwards 5277 and starts the DHU under Xvfb); in Developer settings enable **Unknown sources** so the debug build shows.
3. `tools/dhu shot docs/reviews/android-auto/real/<name>.png`, then Read the PNG.
Alternative: sign a throwaway Google account into the emulator's Play Store, update Android Auto, then use serial `emulator-5554`.
The app can point at a throwaway board: `HOME=$(mktemp -d) python3 server/bin/board --serve 127.0.0.1:<port>` (emulator host = 10.0.2.2).
Sizes: 1280x720 = `default_wide.ini`, 800x480 = `default.ini`.

## Result on 19 Nov (E4): projection to a real Pixel did NOT render
The phone's head-unit server accepts the DHU (`tools/dhu run <serial>`, forward :5277), the handshake and service
discovery complete, then the DHU 2.0 (build 2022-03-30) process shuts the socket and exits 0 within ~1 s, with no window
(Xvfb, with and without openbox, LIBGL_ALWAYS_SOFTWARE and GL version overrides all tried). The phone logs
`PROTOCOL_IO_ERROR READER_CLOSE` (the DHU closed). Cause unknown; DHU 2.0 is the newest SDK package. Untried: a real X display
(x11vnc/VNC to a desktop), an older/newer Android Auto on the phone, Android Studio's DHU on another machine.
The head-unit server also seems to accept one connection per start: restart it before each attempt.

Also tried (19 Nov, later): a real Xtigervnc X server with openbox (the VNC route): identical, the DHU still exits within a
second of connecting, so it is NOT a display or OpenGL problem. Next step is the DHU on the owner's Windows laptop with the
phone on USB (or `adb pair` to the laptop): same SDK package `extras;google;auto`, `adb forward tcp:5277 tcp:5277`,
`desktop-head-unit`.
