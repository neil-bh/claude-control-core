# Customising Claude Control with an overlay

Claude Control is published as a **core**: this repository. It is the whole product, and it holds nothing that
belongs to one person or one machine. Everything that is yours (your settings, your address and certificate, your app
id and update feed, small commands of your own) lives in a second, private repository that sits on top of the core: an
**overlay**. You never have to fork the core or edit its files to make it yours.

## How the core works

The core is a Python web server (the board) that reads what Claude Code and `tmux` already write on your machine and
shows it on one page, plus the Windows and Android apps that show that page natively. The
[README](../README.md#what-it-does) describes it. What matters here is where the core reads something from **outside
itself**, because those are the only places an overlay needs to touch:

| The core reads | From | Default when absent |
|---|---|---|
| settings (owner name, server name, address, groups, sign-in) | `~/.config/claude-board/board.json` | neutral values written by `install.sh` |
| paths and optional tools | `BOARD_*` environment variables on its systemd units | the defaults listed in [template-inputs.md](template-inputs.md) |
| which checkout the services run from | the `ExecStart` lines of the units in `systemd/` | the checkout `install.sh` was run from |
| Windows app publisher, time zone and update feed | `FEED_REPO`, `FEED_LATEST_URL`, `FEED_DOWNLOADS`, `PUBLISHER`, `DISPLAY_ZONE` at build time ([windows/README.md](../windows/README.md)) | no update feed |
| Android app id, update feed, link host and signing | Gradle properties `appId`, `feedUrl`, `boardHost`, `keystoreProperties` ([android-auto/README.md](../android-auto/README.md)) | `app.claudecontrol`, no update feed |
| optional helpers (`handoff`, `progress`, `claude-session`, `usage-weekly-warn`) | commands on `PATH` | that part of the page is left out |

These are the core's **extension points**. [template-inputs.md](template-inputs.md) is the full list, and a
changelog entry says so when one changes. There is no plug-in folder: the board is extended by settings, by the
commands it finds, and by contributions to the core.

## What an overlay is

A small private git repository of your own, holding only your differences from the core:

- **a pin**: the exact core commit your overlay is tested against;
- **your values** for the core's settings and environment variables;
- **your additions**: commands and services of your own that use the core's command line;
- **your build settings**, for apps that carry your app id and update from your own feed;
- **one install script** that puts the pinned core and your differences together.

An overlay holds no copy of the core's code. If you need the core itself to behave differently, that is a change to
the core: open an issue or a pull request ([CONTRIBUTING.md](../CONTRIBUTING.md)), and everyone gets it.

## How an overlay is applied over the core

1. **Pin and export.** The overlay names one core commit. Its install script checks that commit out into a folder of
   its own (`~/.local/share/claude-control/core`), never the working tree you develop in, so the running board only
   changes when you move the pin.
2. **Point the services at it.** The install script writes the core's units from `systemd/` with their paths set to
   that folder, and links the core's commands (`board`, `claude-control`) into `~/.local/bin`.
3. **Add on.** Your values go in as systemd drop-ins (`<unit>.service.d/*.conf` with `Environment=BOARD_…` lines) and
   in `board.json`. A drop-in adds to a unit without replacing it, so a new core version keeps its own unit and your
   lines still apply. Your own commands are linked beside the core's; they call the core, they do not replace it.
4. **Overwrite, only at build time.** For the apps, the overlay passes its app id, feed address and publisher to the
   core's own build tools. Nothing in the source is edited; the same commit builds the neutral app or yours.
5. **Restart with a way back.** Units are restarted one at a time and each must come back active; otherwise the
   previous units are restored.

An overlay must not edit files inside the exported core folder: the next install replaces them.

## Example: the maintainer's own overlay

The maintainer runs Claude Control through a private overlay. It is not published, but this is what it holds, as a
model for yours:

| In the overlay | What it does |
|---|---|
| `overlay/CORE_PIN` | the core commit in use; going back is the previous value and the installer again |
| `overlay/install.sh` | steps 1 to 5 above; shows what it would do by default, and acts with `--apply` |
| the drop-ins it writes | this machine's values for `BOARD_*` settings the core leaves empty, such as where a project template lives |
| `overlay/front/` | an nginx front that serves the board under the maintainer's own host name with its own certificate, in place of `tailscale serve` |
| `overlay/official.env` | the Android app id, the update feed addresses, the Windows publisher and the time zone of the official builds |
| `overlay/windows/publish`, `overlay/android/publish` | build the core's apps with those settings and publish them to the feed |
| `overlay/bin/` | a few short commands of the maintainer's own, built on `claude-control put` and `claude-control inbox` |
| `overlay/branding/` | the publisher's badge and intro clip used by the official builds |
| `overlay/check` | the overlay's own gate: its scripts parse, the installer's dry run works, the pinned commit exists |
| `docs/` | the private record: plans, decisions, history |

## Start your own overlay

```sh
git clone https://github.com/neil-bh/claude-control-core ~/src/claude-control-core     # the core
mkdir -p ~/src/my-claude-control-overlay/overlay && cd ~/src/my-claude-control-overlay && git init
git -C ~/src/claude-control-core rev-parse HEAD > overlay/CORE_PIN                      # the pin

cat > overlay/install.sh <<'SH'
#!/usr/bin/env bash
# Install the pinned core into its own folder, then apply this overlay's values.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
src=${CORE_SRC:-$HOME/src/claude-control-core}
pin=$(tr -d '[:space:]' < "$here/CORE_PIN")
dest=$HOME/.local/share/claude-control/core
git -C "$src" cat-file -e "$pin^{commit}"                       # the pin must exist
[ -d "$dest/.git" ] || git clone -q "$src" "$dest"
git -C "$dest" fetch -q "$src" && git -C "$dest" checkout -q --detach "$pin"
drop=$HOME/.config/systemd/user/claude-board-web.service.d
mkdir -p "$drop"
[ ! -f "$here/board.env.conf" ] || cp "$here/board.env.conf" "$drop/overlay.conf"   # your BOARD_* values
"$dest/install.sh"                                              # the core's own installer, run from the pinned copy
SH
chmod +x overlay/install.sh && overlay/install.sh
```

`overlay/board.env.conf` is an ordinary systemd drop-in, for example:

```ini
[Service]
Environment=BOARD_USAGE_PLAN=Max
```

Your `board.json` stays in `~/.config/claude-board/`; the core's installer writes a first one and never overwrites
it. Keep the overlay repository **private** if it holds host names, addresses or anything else about your systems,
and never commit a `board.json`, a keystore or a token to either repository ([SECURITY.md](../SECURITY.md)).

## Updating to a new core version

1. `git -C ~/src/claude-control-core pull`, and read [CHANGELOG.md](../CHANGELOG.md) for changes to the extension
   points.
2. Write the new commit into `overlay/CORE_PIN`.
3. Run `overlay/install.sh`, then open the board and its Health page.
4. To go back: restore the previous pin and run `overlay/install.sh` again.

## Contributing to the core while keeping your overlay private

Having an overlay does not stop you contributing, and contributing never exposes your overlay. The two live in
separate repositories, and a pull request to the core contains core files only.

**Which repository does a change belong in?**

| The change | Where it goes |
|---|---|
| A fix or feature anyone running the product would want | the core, by pull request |
| A new setting, hook or extension point your overlay needs | the core, by pull request, so every overlay can use it |
| Your addresses, names, branding, choices and small personal commands | your overlay |

A quick test: if the change names your machine, your people or your accounts, it is overlay. If a stranger would
benefit from it, it is core.

**How to work on a core change with your overlay in place**

1. Fork the core on GitHub and make a branch in your fork.
2. Point your overlay's pin at a commit on that branch, run your install script, and use the change on your own setup.
3. Run the core's own checks against the plain core, with no overlay applied, as [CONTRIBUTING.md](../CONTRIBUTING.md)
   describes. A change must work for someone who has no overlay at all.
4. Open the pull request from your fork. Leave your overlay out of it: describe your use case in words, without your
   host names or other private values.
5. When it is merged, move your pin to the merged commit on the upstream core and install again. Your overlay is back
   on the public core, now with your change in it.

If the core is missing something your overlay needs, please do not patch your copy of the core: local patches are lost
at the next update. Open an issue or a pull request for the extension point instead.
