# Security

Claude Control can send keystrokes to your Claude Code sessions and read their transcripts, so treat it like a remote
shell. Run it on loopback and reach it only through an authenticated tunnel (Tailscale serve). Do not publish its port.

## What is fenced, and how
- The board listens on loopback. Every request must come from the **owner**: the Tailscale identity that `tailscale serve`
  adds, or a local token. Anyone else gets 403 before anything is read or relayed.
- **Sign-in** (optional, `auth` in `board.json`): the owner's devices hold a device token, and typing into a terminal
  needs a recent step-up (a code from an authenticator app or the phone's fingerprint). The web terminal relay drops
  keystrokes without one. `docs/board.md` has the full list of controls and how each is fenced.
- **Secrets** (the vault behind `claude-control secret`) are encrypted with one key kept on the server, single-use, and
  never shown in an activity list; they are not zero-knowledge.
- Threat model in short: a stranger on the internet must not reach the board at all (never expose the port); another
  person on your tailnet must not be able to act as the owner; a web page you visit must not be able to call the board
  (same-origin and an `X-Board` header are required for writes); a compromised session must not be able to read other
  sessions' secrets.

## Reporting a vulnerability
Report a vulnerability privately through GitHub's "Report a vulnerability" (Security tab) rather than a public issue.
There is no bug bounty and no support promise; fixes are made as time allows.

## Before you publish a fork
Never commit a `board.json`, a keystore, a `.env` or a token. The `.gitignore` covers the usual names; read
`git status` before every commit.
