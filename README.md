<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/banner-dark.svg">
  <img src="docs/images/banner-light.svg" alt="Claude Control: its icon beside the words Every Claude Code session on one page, and a list of four sessions, two working, one that needs you and one idle" width="880">
</picture>

**One page for every [Claude Code](https://claude.com/claude-code) session on a machine, and apps to take it with you.**

Which sessions are working, which need an answer, what changed, with a web terminal, file hand-off and usage figures.

[What it does](#what-it-does) &nbsp;|&nbsp; [Quick start](#quick-start) &nbsp;|&nbsp; [Docs](#documentation) &nbsp;|&nbsp;
[Make it yours](#make-it-yours) &nbsp;|&nbsp; [Contributing](#contributing) &nbsp;|&nbsp;
[Sponsor](https://buymeacoffee.com/one.development)

</div>

Claude Control is a small web server that watches the Claude Code sessions running in `tmux` on one Linux machine
and shows them on one page you can open from your laptop or phone. It is for people who run several sessions at
once and want to know which one needs them.

<p align="center"><img src="docs/images/screenshots/overview-windows.png" alt="Claude Control for Windows, dark style: a banner with one session's question and an Answer button, counts of sessions needing input, working and idle, usage rings, the Tower view of eight sessions as robots in a building, and the session list" width="880"></p>

<p align="center">The real Windows app, with names changed.</p>

## What it does

- **Overview**: every session and whether it is working, idle or waiting on you, with a timeline and a live feed.
- **Web terminal** for each session, beside the page, with a message box, history and voice.
- **Files** and **Secrets**: hand a file or a credential to a session, or take one from it, without pasting it into a chat.
- **Usage**: the 5-hour and weekly Claude limits, burn rate and projections.
- **Notifications**: web push and Telegram when a session is blocked on you.
- **Windows and Android apps** that show the same page natively, with a tray icon, widgets and Android Auto.

More pictures of each screen are in the [tour](docs/TOUR.md).

## Quick start

You need Linux, Python 3.10 or newer, `tmux` and Claude Code sessions running in it.

```sh
git clone https://github.com/neil-bh/claude-control-core
cd claude-control-core
pip install -r requirements.txt
server/bin/board --serve 127.0.0.1:8787
```

Open `http://127.0.0.1:8787/?demo=1` for sample data, or `/` for your own sessions.

To keep it running as a service, set it up for your machine and reach it from other devices, see
[docs/INSTALL.md](docs/INSTALL.md). Read [SECURITY.md](SECURITY.md) before you expose it: the board can type into
your sessions.

## Make it yours

This repository is the **core**: the whole product, with nothing in it that belongs to one person or one machine.
Your own settings, your address and certificate, your app id and update feed, and any small commands of your own
belong in a second, private repository that sits on top of it: an **overlay**. The overlay pins one core commit,
installs it to a folder of its own and applies your differences, so you never fork the core or edit its files, and
moving to a new version is one line. [docs/OVERLAY.md](docs/OVERLAY.md) explains how, with the maintainer's own
overlay as the worked example, and how to send improvements to the core by pull request while your overlay stays
private.

## Documentation

| Page | What it answers |
|---|---|
| [Tour](docs/TOUR.md) | What does each screen look like? |
| [Install](docs/INSTALL.md) | How do I install it, keep it running, configure it, reach it from other devices and check my copy? |
| [The apps](docs/APPS.md) | What do the Windows and Android apps do, and how do I build them? |
| [Overlay guide](docs/OVERLAY.md) | How do I keep my own settings private and still send changes to the core? |
| [What the board reads](docs/template-inputs.md) | Which files, tools and settings does it need, and what shows when one is missing? |
| [Surfaces and fences](docs/board.md) | What is on each surface, and how are sign-in and the controls protected? |
| [Ask](docs/ask.md) | How does the Ask Claude Control bar answer and relay requests? |
| [Telegram](docs/telegram.md) | How does the Telegram bot take files and messages? |
| [Android Auto test rig](docs/dhu.md) | How do I test the car screens with the Desktop Head Unit? |
| [Changelog](CHANGELOG.md) | What changed in each version? |

Design notes for single features are in [`docs/specs/`](docs/specs) and [`docs/plans/`](docs/plans).

## Contributing

Patches that make it work on other setups are welcome: configuration instead of hard-coded names, graceful behaviour
when an optional tool is missing, tests. See [CONTRIBUTING.md](CONTRIBUTING.md) and [SUPPORT.md](SUPPORT.md); please follow the
[Code of Conduct](CODE_OF_CONDUCT.md). Questions go to Discussions, security reports to [SECURITY.md](SECURITY.md).

## Support the project

Claude Control is free and open source. If it saves you time, you can
[buy me a coffee](https://buymeacoffee.com/one.development), which is the preferred way,
or [sponsor on GitHub](https://github.com/sponsors/neil-bh).
Sponsoring is optional and changes nothing about what you can use. A star, a bug report or a kind word in Discussions
helps as well.

## Licence

MIT, see [LICENSE](LICENSE). Third-party components: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

&copy; One Development and Claude Control contributors. Claude Control is an independent project: it is not
affiliated with, endorsed by or sponsored by Anthropic, Tailscale, Telegram, Google or Microsoft. Those names, and
"Claude" and "Claude Code", are used only to describe what it works with, and belong to their owners.
