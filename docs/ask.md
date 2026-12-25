# Ask Claude Control: talk to Claude Control (0.62.0 candidate)

A bar docked on the Overview page. Type or dictate; Claude Control answers questions from its own state, and relays
requests to the right project's own Claude after you press Send. Code: `server/bin/board_ask.py` (rules and route),
`server/bin/board_ask_client.js` (the bar). Tests: `tools/test-board-ask.py`, `tools/test-board-ask-ui.js`.

## Design decisions
- **Rules, not a model.** No `claude -p`, no API call: nothing is billed, nothing can be talked into anything. the owner's Max
  subscription stays for interactive work. Wording the rules do not know gets "I could not tell", never a guess.
- **Read-only answers are immediate; every write waits for a confirm card** ("Send to X: <exact line>", Send / Edit /
  Cancel). The server will not send anything without a `confirm_token` from an earlier call.
- **The board never runs git or anything else.** "Commit all the uncommitted files in my-game" becomes a request to
  that session: *"the owner asks (via Claude Control): commit all the uncommitted files. Follow this project's own commit rules,
  stage by explicit path, and report back when done."*
- **Delivery reuses the existing mechanisms:**
  - session running and not stopped on a prompt: `board_control.prompt` (typed into its tmux pane as one literal line, as
    from the keyboard, so its permission prompts still come to you);
  - session not running, or waiting on a permission prompt or question: the `handoff` command (a live session gets it in
    its inbox, never typed into its dialog; a closed one is opened, per the owner's standing rule).
- **Destructive wording** (delete, remove, rm, drop, wipe, force push, reset --hard, rebase, kill, overwrite...) turns the
  order into a question ("this is a question, not an order: would it be safe to ... Say what it would touch ... and wait for
  his answer") with a red card and "Send as a question".
- **Projects resolve fuzzily** against `projid list` plus every session on the board: exact words (longest run wins), then
  one distinctive word that belongs to one project ("my-app"), a bare standing role ("visual"), then a near spelling
  ("homelb"). A group name alone goes to its default role (`my-game` -> `my-game--integrator`); a group with no
  default, or a word shared by two projects ("claude"), asks which, with one-tap options. A name that matches nothing never
  becomes a target. A request with no project asks for one.
- **ETA is never invented.** Order of evidence: the session's own `progress` line (ETA, step, when it was set; past ETAs
  are reported as overdue); else "No ETA recorded; it has been working N min on <last request>", plus the median of its
  recent requests as a guide ("not an ETA"); waiting on you / idle / not on the board each say so.

## What it understands (examples, all tested)
| You say | Kind | What happens |
|---|---|---|
| what is remote-browser doing / how is my-app getting on / check on homelab | answer | state, how long, on what, own ETA if any |
| do you have an ETA for the remote-browser to finish its last task / when will X finish | answer | see ETA rules above |
| which sessions need me / what is blocked / is anything waiting on me | answer | the sessions waiting on you, and on what |
| what is everyone doing / what's going on / which sessions are idle | answer | counts and one line each |
| how much usage is left | answer | 5-hour and weekly from Claude Code's own reading |
| can you commit all the uncommitted files in the my-game project | confirm | to the integrator, commit wording |
| in the homelab session/project can you create another random 3d model house | confirm | "Create another random 3d model house." |
| tell X to ... / ask X to ... / let X know that ... / X: do ... | confirm | order / FYI |
| ask X what it is doing | answer | from Claude Control (the session is not bothered) |
| delete / force push / rm -rf ... in X | confirm (strong) | relayed as a question |
| anything else | clarify | "I could not tell...", what to try |

## `POST /api/ask` (owner only)
Fence as the other controls: the owner's Tailscale login (403 otherwise), `X-Board: 1` from the board's origin (403),
JSON body up to 20 kB. Audited to `control-audit.log` (`ask`: kind, session, size; `ask-send`: session, size, mode,
status; never the text). `"demo": true` runs against demo data and refuses every send.

Request, one of:
```
{"text": "what is remote-browser doing"}                  an utterance (max 600 characters)
{"text": "...", "project": "my-game--visual"}        the same, project already chosen (a clarify option)
{"confirm_token": "...", "message"?: "edited line"}        send what the card showed (message = the edited text)
{"cancel_token": "..."}                                    drop the card
```
Response (always JSON; `ok` is false only for `error`):
```
{"ok": true, "kind": "answer",  "text": "...", "speak": "one short sentence for a car", "evidence": "activity log", "session"?: "remote-browser"}
{"ok": true, "kind": "clarify", "text": "...", "speak": "...", "options"?: [{"label": "my-game › visual", "project": "my-game--visual"}]}
{"ok": true, "kind": "confirm", "text": "Send to X: \"...\"", "speak": "Confirm: send a message to X. Send it, or cancel?",
 "session": "homelab", "message": "the owner asks (via Claude Control): ...", "mode": "prompt|queue", "strong": false,
 "why": "it is running, so this is typed into its session ...", "confirm_token": "<24 hex>", "token": "<same>", "expires": 1800000600}
{"ok": true, "kind": "sent",    "text": "Sent to X at 14:05: ...", "speak": "Sent to X.", "session": "X", "at": "14:05", "mode": "prompt|queue", "message": "..."}
{"ok": false,"kind": "error",   "text": "...", "speak": "..."}     e.g. 404 when the pane is gone ("Nothing was sent"; the token stays valid), 410 expired/used token
```
Tokens: single use, tied to the asking login, 10 minute life, 50 at a time. A failed send keeps the token so the card can
be retried. `speak` is one short plain sentence (no markup, under 170 characters) for a car or a watch to read aloud.
Voice confirm: with a card waiting, "send" / "yes" / "go ahead" and "cancel" / "no" answer it (the page does this
locally; a car client may do the same with the token).

## The bar
Docked at the bottom of the overview (not on a project's page, not for visitors); above the phone's bottom bar. Focus
opens the conversation: answers type in (instantly with reduced motion), confirm cards, "Sent to X at hh:mm" with links to
the session and its terminal, example chips (including live ones: "ETA for <a working session>?"). Mic dictates through
`/api/control/stt` (the question goes at once; asking is safe, a request still waits for Send). The speaker button reads
answers aloud through the board's own voice (`/api/control/say` + `/tts`), falling back to the device voice. Also in the
palette (Ctrl+K) as "Ask Claude Control". `window.boardAsk = {open, close, ask(text), isOpen, speaking(on?), stop, pending}`
and the `board:ask-ready` event are the hooks for the voice unification: call `boardAsk.ask(text)` with a transcript
and `boardAsk.speaking(true)` to have answers read. If `window.boardDictate(cb)` exists the mic uses it instead of the
bar's own recorder.

## Known limits
- Rules cover plain English requests, not arbitrary phrasing; unknown wording asks instead of guessing.
- "Running" comes from the board's registry (a live session row, or the tmux pane); a stale row types into a missing pane:
  that fails with a 404 and nothing is sent.
- `handoff` to a closed project opens its session (the owner's standing rule): the card says so.
- Needs the `handoff` command on the board service's PATH (`~/.local/bin`) for queued sends.
  `handoff` names the sender from its working directory: set `BOARD_HANDOFF_FROM` to a project folder in the
  board service's environment to choose it (unset: the service's own working directory).
