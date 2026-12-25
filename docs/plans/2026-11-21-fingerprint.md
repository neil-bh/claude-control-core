# Plan: fingerprint "Confirm it's you" (21 Nov 2026)

the owner: a quicker way than typing the 6-digit authenticator code. The code stays as the fallback and for recovery; fingerprint is an
ADDITIONAL step-up method that one device opts into. Built on the idle-based step-up (0.80.6): a fingerprint grants exactly what a
code grants (`_grant`: the device's own length, the same idle sliding, the same 12 h ceiling).

## Design (as built)

**Phone key.** Android Keystore, EC P-256, purpose SIGN, SHA-256. `setUserAuthenticationRequired(true)` with per-use auth
(`setUserAuthenticationParameters(0, AUTH_BIOMETRIC_STRONG)` on API 30+, validity -1 on API 29), `setInvalidatedByBiometricEnrollment(true)`,
StrongBox when the phone has it, else the TEE. No device-credential (PIN/pattern) fallback. The alias carries the device id
(`cc_bio_v1_<id>`), so a phone that signs out and comes back as a new device record starts with no key. The private key cannot leave.

**Board.** `devices.json` gets `bio_pub` (base64url X.509 DER) and `bio_at` on THAT device only; one key per device. A device list or token
check shows only `bio: true/false`. Revoking a device or "sign out everywhere" deletes the key.

| route | class | what |
|---|---|---|
| `POST /api/auth/biometric/enrol` `{pub}` | sensitive | needs a current step-up AND an enrolled authenticator; replaces any earlier key; 5 attempts / 5 min / device |
| `POST /api/auth/biometric/remove` | sensitive | drops the key |
| `POST /api/auth/biometric/challenge` | owner (device token) | 32 random bytes, single use, 60 s, bound to the device, held in memory only; 10 per minute per device; no key on the device: plain 400 |
| `POST /api/auth/biometric/verify` `{nonce, sig}` | owner (device token) | ECDSA-SHA256 (DER) over `b"cc-stepup-v1|" + device_id + b"|" + nonce`; grants the step-up |

Verify counts the attempt BEFORE checking (same limiter as codes: 5 bad per 300 s, then 429, then repeated attempts while locked freeze the
device), consumes the nonce whether the signature is good or bad (so no second guess, no replay), compares the nonce in constant time, and
answers every failure (wrong, expired, other device, no key, bad signature, replay) with the same `400 bad_request`. Audit events:
`biometric-enrolled` (new/replaced), `biometric-removed`, `biometric-stepup` (granted/denied/rate-limited), never key material. A burst of
bad fingerprints raises the same Telegram notice as wrong codes.

**App.** `BioKeys` (Keystore) and `BioPrompter` (the system `android.hardware.biometrics.BiometricPrompt`, strong only) sit behind
interfaces so `BiometricStepUp` (confirm / enrol / remove) is unit tested with fakes. The platform prompt is used rather than
`androidx.biometric` because that library is not in the offline Gradle cache; minSdk 29 has the platform class.
- Notification path: `StepUpActivity` shows "Use fingerprint" (and starts it once on open) when a key exists; the code field is always there.
- WebView: a second bridge `CCBio` (`available()`, `confirm(cb)`, `enrol(cb)`, `remove(cb)`), main-frame-origin checked like the existing
  `ClaudeControlAndroid` bridge. The phone does the whole exchange itself and answers the page one word through
  `window.boardBio._done(cb, word)`: the page never sees a key, nonce or signature, and never trusts the word (after `ok` it re-reads
  `/api/auth/status` and only believes a real step-up). The "Confirm it's you" sheet adds "Use fingerprint" only when `CCBio` exists,
  the board says this device has a key, and the phone says `ready`. Settings > Devices and sign-in shows a "Fingerprint" card only inside
  the app: Turn on (asks for the code once through the normal sheet) / Turn off.

## Hardening after the independent review (same day)
- **Enrol, replace and remove need a CODE-earned step-up from the last 5 minutes.** `_grant(how)` records `stepup_how` ("code" or "bio")
  and `stepup_code_at` (a fingerprint never refreshes it). `code_fresh()` gates enrol and remove (403 `stepup_required`, which the page and app
  already read as "ask for the code"); the page's code sheet for that case hides the fingerprint button. Every enrol, replace and remove
  sends a Telegram notice ("turned on" / "turned off", device name and time only). Remove shares enrol's attempt limit.
- **Fingerprint first, nonce second.** The app unlocks the key, THEN asks for the nonce, so its 60 s never includes human time. While a
  device's fingerprint tries are locked, `/challenge` answers 429 without counting a strike. Only one confirm/enrol/remove runs at a time in the
  app (a second start answers "cancelled" and asks the board for nothing).
- **A refused enrol never costs the working key.** The Keystore has two slots (a/b); a new key is made in the idle one and replaces the old
  only after the board answers 200.
- **The `CCBio` bridge is reachable from every frame** (`androidx.webkit`'s `addWebMessageListener`, which could restrict it to the main
  frame, is not in the offline Gradle cache). So: turning it on or off is never silent: a NATIVE dialog (the page cannot tap it) asks first.
  Confirm still needs a real fingerprint on a prompt that names the board's host and uses explicit confirmation. RESIDUAL RISK, stated
  plainly: script in a foreign frame (a sandboxed HTML share) could raise a confirm prompt; it cannot read the result beyond one word, cannot
  use the step-up (its origin has no board cookie), and cannot enrol or remove. A person could still be tricked into touching the sensor.
  Fix when `androidx.webkit` is available: `WebViewCompat.addWebMessageListener` with the board origin and `isMainFrame`.
- The burst notice is neutral ("several wrong confirmation attempts").

## Deviations from the brief
- Platform `BiometricPrompt` instead of `androidx.biometric` (offline cache), as above.
- The signature never passes through the page: the app calls the board itself (it has the device token), which is stricter than returning it
  through the JS callback.
- Nonces are in memory (a board restart only makes the phone ask again); the brief said "stored server-side": that holds.

## What could not be tested here (everything on the phone)
Keystore key generation, StrongBox fallback, the invalidate-on-new-fingerprint behaviour, the real BiometricPrompt and its cancel/lockout
errors, API 29 vs 30+ differences, and the WebView bridge end to end. Robolectric has neither a Keystore nor a sensor. Needs the owner's install
and one real turn-on / confirm / turn-off / add-a-fingerprint cycle (E5). The cryptography on both sides is tested against each other in
software (E2): the same message bytes, a P-256 DER key, a DER ECDSA signature.

## Windows Hello: feasibility only (not built)
The Windows app is a Go/wails shell around WebView2. Options:
1. **WebAuthn (passkey) in WebView2.** The page calls `navigator.credentials.create/get` with `authenticatorAttachment: "platform"` and
   `userVerification: "required"`; Edge/WebView2 hands it to Windows Hello. No native code, and the same server-side idea (a public key per
   device, a signed challenge) with the WebAuthn assertion format instead of ours. Needs: server-side WebAuthn verification (authenticator
   data, clientDataJSON, origin and rpId checks: ~150 lines with `cryptography`, or the `webauthn` package), a secure-context origin
   (the `*.ts.net` HTTPS name is one) and a test on the real laptop that WebView2 in this app shows the Hello prompt (embedded WebView2 hosts
   sometimes need the `WebAuthn` permission handled; unknown until tried). Browsers on the laptop would get it for free.
2. **Native Passport key (the Microsoft Passport Key Storage Provider / `KeyCredentialManager`)** from Go: sign the nonce message after a
   Hello prompt. IMPORTANT: Passport keys are RSA-2048 only (no P-256), so the wire format would need an RSA branch for Windows (PKCS#1 v1.5
   or PSS over SHA-256, and `bio_pub` carrying the algorithm), unlike Android's ECDSA. It also needs CGO or `golang.org/x/sys` syscalls (or
   WinRT bindings for `KeyCredentialManager`), a bridge into the page like `CCBio`, and a window handle for the prompt. More code, more ways
   to fail silently.
3. **Do nothing.** Windows is a desk machine; the authenticator code works.

Recommendation: option 1, later, if the owner wants it. It is the smaller build and also serves the plain browser; spend one hour proving the Hello
prompt appears in the app's WebView2 before writing any server code. If it does not, option 3 beats option 2.
