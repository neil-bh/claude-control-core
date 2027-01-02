package main

// The sign-in window's page and the small scripts around sign-in. No Windows-only code here, so the tests run on
// Linux. The window is a second, small WebView2 window the app owns (not the board's page): Go decides what it shows
// (board.SignIn drives it) and pushes each state with window.ccwAuth(...); the page sends back only
//
//	ccw:auth:code:<text>   a typed code (the server's one-time code, or the 6-digit authenticator code)
//	ccw:auth:confirm       "I have saved the recovery codes"
//	ccw:auth:retry         start the sign-in again after a failure
//	ccw:auth:cancel        close it
//
// The host accepts those only from the window named authWindowName.

import (
	"encoding/json"
	"html"
	"strings"

	"claudecontrol/internal/board"
)

const authWindowName = "signin"

// PhaseStepUp is the window's extra phase for a 6-digit code (not part of the sign-in flow itself).
const phaseStepUp = "stepup"

// authState is what the page is told, as JSON.
type authState struct {
	Phase    string   `json:"phase"`
	Message  string   `json:"message,omitempty"`
	Code     string   `json:"code,omitempty"`
	Recovery []string `json:"recovery,omitempty"`
}

func authStateOf(s board.State) authState {
	return authState{Phase: string(s.Phase), Message: s.Message, Code: s.Code, Recovery: s.Recovery}
}

// authStateJS is the script that shows a state in the sign-in page.
func authStateJS(s authState) string {
	b, _ := json.Marshal(s)
	return "window.ccwAuth&&window.ccwAuth(" + strings.ReplaceAll(string(b), "</", `<\/`) + ")"
}

// authMessage checks a message from the sign-in window: the kind ("code", "confirm", "retry", "cancel") and its
// text. ok is false for anything else, or when it did not come from the sign-in window.
func authMessage(msg, windowName string) (kind, text string, ok bool) {
	const p = "ccw:auth:"
	if windowName != authWindowName || !strings.HasPrefix(msg, p) || len(msg) > 200 {
		return "", "", false
	}
	rest := msg[len(p):]
	switch {
	case strings.HasPrefix(rest, "code:"):
		t := strings.TrimSpace(rest[5:])
		if t == "" || strings.ContainsAny(t, "\r\n\x00") {
			return "", "", false
		}
		return "code", t, true
	case rest == "confirm" || rest == "retry" || rest == "cancel":
		return rest, "", true
	}
	return "", "", false
}

// cookieJS puts the device token in the board_device cookie of the board's own page, so the embedded view is signed
// in as this PC is. It does nothing on any other origin. The cookie is the same one the board sets itself (name,
// Secure, SameSite=Strict, Path=/, a year); it cannot be HttpOnly from script, which is the one difference.
// (Checked 20 Nov 2026 for finding 10: WebView2's cookie manager, which could set it HttpOnly, exists only inside
// wails/v3's internal/webview2 package; Go forbids importing it and wails v3.1.0's public WebviewWindow exposes no
// cookie API, only ExecJS. So the script route stays until wails exposes one. Sign out deletes it by the same route.) When the
// view had no such cookie yet the page is reloaded once (a session flag stops a second reload). Removing it: windowplan.go.
func cookieJS(origin, token string) string {
	return `(function(){try{var B=` + jsString(origin) + `;if(location.origin!==B)return;sessionStorage.removeItem('ccw_out');` +
		`if(document.cookie.indexOf('board_device=')>=0&&document.cookie.indexOf('board_device=` + "'" + `+` + jsString(token) + `)>=0)return;` +
		`document.cookie='board_device='+` + jsString(token) + `+'; Max-Age=31536000; Path=/; Secure; SameSite=Strict';` +
		`if(!sessionStorage.getItem('ccw_ck')){sessionStorage.setItem('ccw_ck','1');location.reload()}}catch(e){}})()`
}

// putCookieJS puts the cookie in and nothing else: for the sign-in page, which the app itself then leaves.
func putCookieJS(origin, token string) string {
	return `(function(){try{if(location.origin!==` + jsString(origin) + `)return;sessionStorage.removeItem('ccw_out');` +
		`document.cookie='board_device='+` + jsString(token) + `+'; Max-Age=31536000; Path=/; Secure; SameSite=Strict'}catch(e){}})()`
}

// authReadyJS tells Wails the sign-in page is up (it has no other page script).
const authReadyJS = `(function(){function r(){try{window.chrome.webview.postMessage('wails:runtime:ready')}catch(e){}}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',r);else r()})();`

// authHTML is the sign-in window's page.
func authHTML(version string) string {
	return `<!doctype html><html lang="en-GB"><head><meta charset="utf-8"><title>Sign in to Claude Control</title>
<meta name="color-scheme" content="light dark"><style>
:root{--bg:#f3f4f8;--fg:#10131c;--mut:#6c7489;--accent:#2a78d6;--need:#d03b3b;--line:#dfe3ed;--card:#fff}
@media (prefers-color-scheme:dark){:root{--bg:#07090f;--fg:#eef0f6;--mut:#8a92a8;--accent:#6ba4ff;--need:#ff6471;--line:#232a3e;--card:#10141f}}
html,body{height:100%;margin:0}body{background:var(--bg);color:var(--fg);font:15px/1.5 "Segoe UI Variable Text","Segoe UI",system-ui,sans-serif;display:grid;place-items:center}
main{width:min(400px,calc(100% - 32px));text-align:center}h1{font-size:19px;margin:0 0 6px;font-weight:600}
p{margin:8px 0;color:var(--mut)}#m.bad{color:var(--need)}
#code{font:600 32px/1.2 Consolas,"Cascadia Mono",monospace;letter-spacing:.12em;margin:14px 0;padding:12px;border:1px solid var(--line);border-radius:10px;background:var(--card);color:var(--fg);user-select:all}
input[type=text]{width:100%;box-sizing:border-box;font:600 22px Consolas,"Cascadia Mono",monospace;letter-spacing:.1em;text-align:center;padding:10px;border-radius:8px;border:1px solid var(--line);background:var(--card);color:var(--fg)}
input[type=text]:focus-visible,button:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
button{font:600 14px "Segoe UI",system-ui,sans-serif;padding:8px 18px;margin:12px 4px 0;border-radius:8px;border:1px solid var(--line);background:transparent;color:var(--fg);cursor:pointer}
button.go{background:var(--accent);border-color:var(--accent);color:#fff}button:disabled{opacity:.45;cursor:default}
ul{list-style:none;padding:12px;margin:12px 0;border:1px solid var(--line);border-radius:10px;background:var(--card);font:600 15px Consolas,"Cascadia Mono",monospace;columns:2;text-align:left;user-select:all}
label{display:block;margin-top:8px;color:var(--mut);font-size:13px}[hidden]{display:none}small{display:block;margin-top:18px;color:var(--mut);font-size:12px}
</style></head><body><main>
<h1 id="t">Sign in to Claude Control</h1><p id="m" role="status" aria-live="polite">Starting…</p>
<div id="code" hidden></div>
<form id="f" hidden><input id="i" type="text" autocomplete="off" spellcheck="false" aria-labelledby="t"><button class="go" type="submit">Continue</button></form>
<ul id="r" hidden></ul><label id="l" hidden><input id="c" type="checkbox"> I have saved these codes</label>
<button id="ok" class="go" hidden disabled>Continue</button><button id="again" hidden>Try again</button><button id="x">Cancel</button>
<small>Claude Control for Windows ` + html.EscapeString(version) + `</small></main><script>
function $(i){return document.getElementById(i)}function post(m){try{window.chrome.webview.postMessage(m)}catch(e){}}
var titles={'ask-code':'First sign-in on this PC','waiting':'Waiting for approval','recovery':'Recovery codes','done':'Signed in','failed':'Could not sign in','stepup':'Confirm it’s you'};
window.ccwAuth=function(s){var p=s.phase;$('t').textContent=titles[p]||'Sign in to Claude Control';var m=$('m');m.textContent=s.message||'';m.className=p==='failed'?'bad':'';
$('code').hidden=p!=='waiting';$('code').textContent=s.code||'';
var ask=p==='ask-code'||p==='stepup';$('f').hidden=!ask;if(ask){var i=$('i');i.value='';i.placeholder=p==='stepup'?'6-digit code':'One-time code';i.inputMode=p==='stepup'?'numeric':'text';i.maxLength=p==='stepup'?6:40;setTimeout(function(){i.focus()},50)}
var rec=p==='recovery';$('r').hidden=!rec;$('l').hidden=!rec;$('ok').hidden=!rec;$('r').textContent='';
if(rec){(s.recovery||[]).forEach(function(c){var li=document.createElement('li');li.textContent=c;$('r').appendChild(li)});$('c').checked=false;$('ok').disabled=true}
$('again').hidden=p!=='failed';$('x').textContent=(p==='done')?'Close':'Cancel'};
$('f').onsubmit=function(e){e.preventDefault();var v=$('i').value.trim();if(v)post('ccw:auth:code:'+v)};
$('c').onchange=function(){$('ok').disabled=!$('c').checked};
$('ok').onclick=function(){post('ccw:auth:confirm')};$('again').onclick=function(){post('ccw:auth:retry')};$('x').onclick=function(){post('ccw:auth:cancel')};
</script></body></html>`
}
