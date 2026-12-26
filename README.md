<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/banner-dark.svg">
  <img src="docs/images/banner-light.svg" alt="Claude Control: its icon beside the words Every Claude Code session on one page, and a list of four sessions, two working, one that needs you and one idle" width="880">
</picture>

**One page for every [Claude Code](https://claude.com/claude-code) session on a machine, and apps to take it with you.**

Which sessions are working, which need an answer, what changed, with a web terminal, file hand-off and usage figures.

[What it is](#what-it-is) &nbsp;|&nbsp; [Quick start](#quick-start) &nbsp;|&nbsp; [The apps](#the-apps) &nbsp;|&nbsp;
[Make it yours](#make-it-yours) &nbsp;|&nbsp; [Contributing](#contributing) &nbsp;|&nbsp;
[Sponsor](https://github.com/sponsors/neil-bh)

<img src="docs/images/overview-desktop.png" alt="The Claude Control Overview in demo mode: counts of sessions needing input, working and idle, usage rings, an Orbits view of every session, a six-hour timeline and a live feed" width="880">

</div>

## What it is

Claude Control is a small web server (the **board**) that watches the Claude Code sessions running in `tmux` on one
Linux machine and shows them on one page you can open from your laptop or phone:

- **Overview**: every session and whether it is working, idle or waiting on you; a banner when one needs an answer;
  helpers and their runs; a timeline of the last hours; a live feed of what just happened.
- **Web terminal** for each session (through `ttyd`), docked beside the page, with a message box, history, key row and voice.
- **Files** and **Secrets**: hand a file or a credential to a session (or take one from it) without pasting it into a chat.
- **Usage**: the 5-hour and weekly Claude limits, burn rate and projections, per project and model.
- **Notifications**: web push and Telegram when a session is blocked on you.
- **Windows and Android apps** that show the same page natively, with a tray icon, widgets, Android Auto and a Wake button.

The server is Python's standard library plus inline JavaScript and three packages (`cryptography`, `markdown`, `pillow`): no build step, no database. Install it with `pip install -r requirements.txt` or `apt install python3-cryptography python3-markdown python3-pil`.

<p align="center"><img src="docs/images/overview-phone.png" alt="The same Overview on a phone" width="300"></p>

> **Built for one setup, shared as it is.** It was written for a single headless Linux box reached over Tailscale and
> `tmux`. It is looked after in spare time and you should expect to adapt it. `docs/template-inputs.md` lists everything
> it reads from your machine and what it shows when a piece is missing.

## Quick start

You need Linux, Python 3.10 or newer, `tmux` and Claude Code sessions running in it. Optional: Tailscale (to reach the
board from other devices), `ttyd` (the web terminal), `git` and `gh` (repository pills).

```sh
git clone https://github.com/neil-bh/claude-control-core
cd claude-control-core
server/bin/board --serve 127.0.0.1:8787     # then open http://127.0.0.1:8787/?demo=1 for sample data
```

To keep it running as a `systemd --user` service: `./install.sh` (safe to re-run; it touches only
`~/.config/claude-board` and `~/.config/systemd/user`). Your settings live in `~/.config/claude-board/board.json`:
`owner_name`, `server_name`, `server_short`, `url`, `groups`, `hosts`, `auth`. See `docs/template-inputs.md`.

Reach it from other devices only through an authenticated tunnel, for example
`tailscale serve --bg --https=443 http://127.0.0.1:8787`. Read [SECURITY.md](SECURITY.md) first.

## The apps

| | |
|---|---|
| **Windows** (`windows/`) | A Go and Wails app: Claude Control in a window of its own, your usage in the notification area, detachable views, Wake. Build with `windows/tools/build` (runs on Linux or Windows); see [`windows/README.md`](windows/README.md). |
| **Android** (`android-auto/`) | A Kotlin app: the board on your phone, widgets, alerts, Android Auto, an optional built-in Tailscale, Wake. Build with `./gradlew assembleDebug`; see [`android-auto/README.md`](android-auto/README.md). |

Both apps ask for your board's address the first time (or open a `cccc://setup?board=https://your-board` link) and check
a release feed for newer builds; the feed is a build-time setting.

## Make it yours

This repository is the **core**: the whole product, with nothing in it that belongs to one person or one machine.
Your own settings, your address and certificate, your app id and update feed, and any small commands of your own
belong in a second, private repository that sits on top of it: an **overlay**. The overlay pins one core commit,
installs it to a folder of its own and applies your differences, so you never fork the core or edit its files, and
moving to a new version is one line. [docs/OVERLAY.md](docs/OVERLAY.md) explains how, with the maintainer's own
overlay as the worked example, and how to send improvements to the core by pull request while your overlay stays
private.

## Checks

```sh
tools/check                  # the fast gate, about 20 s: syntax of every file, invariants, the quick board suites
tools/selftest-board         # every board suite including the browser ones (about 10 minutes; needs Node 20+, playwright-core)
windows/tools/test           # the Windows app: vet, test, cross-compile
cd android-auto && ./gradlew test
```

## Security

The board can type into your Claude sessions, so it is fenced: loopback only, owner identity from Tailscale, device
tokens and a second step for sensitive actions (`docs/board.md`). Read [SECURITY.md](SECURITY.md) before exposing it.

## Contributing

Patches that make it work on other setups are welcome: configuration instead of hard-coded names, graceful behaviour
when an optional tool is missing, tests. See [CONTRIBUTING.md](CONTRIBUTING.md) and [SUPPORT.md](SUPPORT.md); please follow the
[Code of Conduct](CODE_OF_CONDUCT.md). Questions go to Discussions, security reports to [SECURITY.md](SECURITY.md).

## Support the project

Claude Control is free and open source. If it saves you time, you can
[sponsor the project](https://github.com/sponsors/neil-bh) with the **Sponsor** button at the top of the page.
Sponsoring is optional and changes nothing about what you can use. A star, a bug report or a kind word in Discussions
helps as well.

## Licence

MIT, see [LICENSE](LICENSE). Third-party components: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

&copy; One Development and Claude Control contributors. Claude Control is an independent project: it is not
affiliated with, endorsed by or sponsored by Anthropic, Tailscale, Telegram, Google or Microsoft. Those names, and
"Claude" and "Claude Code", are used only to describe what it works with, and belong to their owners.
