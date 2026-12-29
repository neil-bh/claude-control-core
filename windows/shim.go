package main

// The window shows the board itself, unchanged: the board's own page from the server, in WebView2. Two small pieces
// of this app go in with it.
//
// launcherHTML is the window's first page, shown until the board answers (and again with a reason while it cannot
// be reached at start-up).
//
// pageJS is registered to run at the start of every document the window loads (WebView2's
// AddScriptToExecuteOnDocumentCreated, which Wails uses for a window's JS when it starts from HTML). On the board it
// sends links that leave the board, and links and window.open calls meant for a new window, to the default browser
// (the host checks the message came from the board before opening anything). On every page it tells Wails its
// runtime is ready, which is what lets this app run script in the window later (Wails waits for that signal, and an
// external page never sends it).

import (
	"encoding/json"
	"html"
	"strings"
	"time"
)

func jsString(s string) string {
	b, _ := json.Marshal(s)
	// json.Marshal escapes <, > and & already; also break "</script" defensively
	return strings.ReplaceAll(string(b), "</", `<\/`)
}

// pageJS is the document-start script for a board at origin (scheme://host[:port]).
func pageJS(origin, version string) string {
	return `(function(){
if(window.__ccwShim)return;window.__ccwShim=1;
var B=` + jsString(origin) + `,V=` + jsString(version) + `;
function post(m){try{window.chrome.webview.postMessage(m)}catch(e){}}
function ready(){post('wails:runtime:ready')}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',ready);else ready();
if(location.origin!==B)return;
try{window.claudeControlWindows={version:V};document.documentElement.setAttribute('data-ccw-app',V)}catch(e){}
if(window===window.top&&/^\/signin(\/|$)/.test(location.pathname))post('ccw:signin'); // the board sent the view to its sign-in page: the app signs in natively
(function(){ // in-window loading state: a calm veil with the working dots until the board has loaded
  try{
    if(window!==window.top)return; // the terminal is a same-origin iframe: no light veil over its dark page
    var d=document.createElement('div');d.id='ccw-load';d.setAttribute('aria-hidden','true');
    d.innerHTML='<style>#ccw-load{position:fixed;inset:0;z-index:2147483647;display:grid;place-items:center;background:#07090f;transition:opacity .35s ease}'
     +'@media(prefers-color-scheme:light){#ccw-load{background:#f3f4f8}#ccw-load i{background:#2a78d6}}'
     +'#ccw-load b{display:flex;gap:10px}#ccw-load i{width:10px;height:10px;border-radius:50%;background:#6ba4ff;opacity:.25;animation:ccwd 1.2s ease-in-out infinite}'
     +'#ccw-load i:nth-child(2){animation-delay:.15s}#ccw-load i:nth-child(3){animation-delay:.3s}'
     +'@keyframes ccwd{0%,100%{opacity:.25;transform:scale(.8)}40%{opacity:1;transform:scale(1.15)}}'
     +'@media(prefers-reduced-motion:reduce){#ccw-load i{animation:none;opacity:.7}#ccw-load{transition:none}}</style><b><i></i><i></i><i></i></b>';
    document.documentElement.appendChild(d);
    var gone=false;function drop(){if(gone)return;gone=true;d.style.opacity='0';setTimeout(function(){try{d.remove()}catch(e){}},400)}
    window.addEventListener('load',function(){setTimeout(drop,120)});setTimeout(drop,9000);
  }catch(e){}
})();
function abs(u){try{return new URL(u,location.href)}catch(e){return null}}
function out(u){var x=abs(u);if(!x||!/^(https?|mailto):$/.test(x.protocol))return false;post('ccw:open:'+x.href);return true}
document.addEventListener('click',function(e){
  if(e.defaultPrevented||e.button>1)return;
  var a=e.target&&e.target.closest?e.target.closest('a[href]'):null;if(!a||a.hasAttribute('download'))return;
  var x=abs(a.href);if(!x)return;
  var away=x.origin!==B,blank=(a.target||'').toLowerCase()==='_blank'||e.ctrlKey||e.shiftKey||e.metaKey||e.button===1;
  if((away||blank)&&out(x.href))e.preventDefault();
},true);
document.addEventListener('auxclick',function(e){if(e.button!==1)return;var a=e.target&&e.target.closest?e.target.closest('a[href]'):null;if(a&&out(a.href))e.preventDefault()},true);
var wo=window.open;
window.open=function(u){if(u&&String(u)!=='about:blank'&&out(String(u)))return null;return wo.apply(window,arguments)};
` + settingsPageJS + `
})();`
}

// Backoff is how long the launcher waits before its next try at reaching the board: quick at first (the board is
// usually only waking, or Tailscale is still coming up), then calmer, never more than 30 seconds so it is back soon
// after the network is.
func Backoff(failures int) time.Duration {
	steps := []time.Duration{3, 5, 8, 12, 20, 30}
	if failures < 0 {
		failures = 0
	}
	if failures >= len(steps) {
		failures = len(steps) - 1
	}
	return steps[failures] * time.Second
}

// launcherHTML is the first page. window.ccwStatus(text, offline, nextSeconds) is how the app updates it: while
// offline it counts down to the next try and lists what usually fixes it. The last address is shown, so a wrong one
// (edited in settings.json) is obvious.
func launcherHTML(origin, version string) string {
	host := strings.TrimPrefix(strings.TrimPrefix(origin, "https://"), "http://")
	return `<!doctype html><html lang="en-GB"><head><meta charset="utf-8"><title>Claude Control</title>
<meta name="color-scheme" content="light dark"><style>
:root{--bg:#f3f4f8;--fg:#10131c;--mut:#6c7489;--accent:#2a78d6;--need:#d03b3b;--line:#dfe3ed}
@media (prefers-color-scheme:dark){:root{--bg:#07090f;--fg:#eef0f6;--mut:#8a92a8;--accent:#6ba4ff;--need:#ff6471;--line:#232a3e}}
html,body{height:100%;margin:0}body{background:var(--bg);color:var(--fg);font:15px/1.5 "Segoe UI Variable Text","Segoe UI",system-ui,sans-serif;display:grid;place-items:center}
main{max-width:440px;padding:24px;text-align:center;animation:f .45s ease-out both}h1{font-size:20px;margin:18px 0 4px;font-weight:600}
p{margin:6px 0;color:var(--mut)}#s.off{color:var(--need)}
.orbit{position:relative;width:64px;height:64px;margin:auto}
.orbit i{position:absolute;left:50%;top:50%;width:10px;height:10px;margin:-5px;border-radius:50%;background:var(--accent);box-shadow:0 0 14px var(--accent);transform:rotate(calc(var(--k)*120deg)) translateY(-24px);animation:o 1.8s ease-in-out infinite;animation-delay:calc(var(--k)*-.6s)}
.orbit::after{content:"";position:absolute;inset:18px;border-radius:50%;background:var(--accent);opacity:.18;animation:b 1.8s ease-in-out infinite}
.orbit.stop i{animation:none;opacity:.35;background:var(--need);box-shadow:none}.orbit.stop::after{animation:none;background:var(--need);opacity:.12}
@keyframes o{0%,100%{opacity:.35;transform:rotate(calc(var(--k)*120deg)) translateY(-24px) scale(.8)}50%{opacity:1;transform:rotate(calc(var(--k)*120deg + 40deg)) translateY(-24px) scale(1.2)}}
@keyframes b{0%,100%{transform:scale(.8);opacity:.1}50%{transform:scale(1.15);opacity:.28}}
@keyframes f{from{opacity:0;transform:translateY(6px)}}
ul{text-align:left;margin:14px auto 0;padding:0 0 0 20px;color:var(--mut);font-size:13px;max-width:340px}
button:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
@media (prefers-reduced-motion:reduce){main{animation:none}.orbit i,.orbit::after{animation:none;opacity:.7}}
button{margin-top:16px;font:600 14px inherit;font-family:inherit;padding:8px 18px;border-radius:8px;border:1px solid var(--line);background:transparent;color:var(--fg);cursor:pointer}
button:hover{border-color:var(--accent)}[hidden]{display:none}small{display:block;margin-top:20px;color:var(--mut);font-size:12px}
</style></head><body><main><div class="orbit" id="sp"><i style="--k:0"></i><i style="--k:1"></i><i style="--k:2"></i></div><h1>Claude Control</h1>
<p id="s" role="status" aria-live="polite">Connecting to Claude Control at ` + html.EscapeString(host) + `…</p>
<ul id="h" hidden><li>Is Tailscale connected on this PC?</li><li>Is the server switched on? If it is asleep, send it a wake signal and give it a minute.</li><li>Changed the address? Edit <code>board</code> in settings.json.</li></ul>
<button id="b" hidden>Try now</button> <button id="w" hidden>Send wake signal</button>
<small>Claude Control for Windows ` + html.EscapeString(version) + `</small></main><script>
var tm=null;
window.ccwStatus=function(t,off,next){var s=document.getElementById('s');clearInterval(tm);s.className=off?'off':'';
document.getElementById('sp').className='orbit'+(off?' stop':'');document.getElementById('b').hidden=!off;document.getElementById('h').hidden=!off;if(!off)document.getElementById('w').hidden=true;
if(off&&next>0){var n=next;var tick=function(){s.textContent=t+' Trying again in '+n+'s.';if(n>0)n--};tick();tm=setInterval(tick,1000)}else{s.textContent=t}};
window.ccwWake=function(label,busy){var w=document.getElementById('w');w.textContent=label;w.disabled=!!busy;w.hidden=!label};
document.getElementById('w').onclick=function(){try{window.chrome.webview.postMessage('ccw:wake')}catch(e){}};
document.getElementById('b').onclick=function(){window.ccwStatus('Trying again…',false);try{window.chrome.webview.postMessage('ccw:retry')}catch(e){}};
</script></body></html>`
}

// openTarget checks a "ccw:open:" message: it must come from the board's own page, and name an http(s) or mailto
// address. It returns the address to open, or "".
func openTarget(msg, from, origin string) string {
	const p = "ccw:open:"
	if !strings.HasPrefix(msg, p) || !sameOrigin(from, origin) {
		return ""
	}
	u := strings.TrimSpace(msg[len(p):])
	l := strings.ToLower(u)
	if len(u) > 4096 || !(strings.HasPrefix(l, "https://") || strings.HasPrefix(l, "http://") || strings.HasPrefix(l, "mailto:")) {
		return ""
	}
	if strings.ContainsAny(u, "\r\n\x00") {
		return ""
	}
	return u
}

// sameOrigin compares a WebView2 message source (a full URL) with the board's origin.
func sameOrigin(source, origin string) bool {
	s := strings.ToLower(source)
	o := strings.ToLower(strings.TrimRight(origin, "/"))
	return s == o || strings.HasPrefix(s, o+"/")
}

// UAToken is what the board's menu looks for to know it is inside this app.
const UAToken = "ClaudeControlWindows/"

// userAgent is WebView2's user agent with this app's token on the end: Edge's own (reduced) user agent for the
// installed WebView2 runtime version, then "ClaudeControlWindows/<version>". WebView2 has no "append" setting that
// Wails exposes, so the app passes the whole string as --user-agent; the Chrome and Edge parts follow Chromium's
// reduced form (major version, then .0.0.0), as the stock WebView2 sends. runtime "" (unknown) uses a recent one.
func userAgent(runtime, appVersion string) string {
	major := runtime
	if i := strings.IndexByte(major, '.'); i >= 0 {
		major = major[:i]
	}
	ok := major != "" && len(major) <= 4
	for _, r := range major {
		ok = ok && r >= '0' && r <= '9'
	}
	if !ok {
		major = "142"
	}
	return "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/" + major +
		".0.0.0 Safari/537.36 Edg/" + major + ".0.0.0 " + UAToken + appVersion
}

// userAgentArg is the WebView2 browser argument that sets it (Wails joins the arguments with spaces, so it is quoted).
func userAgentArg(ua string) string { return `--user-agent="` + strings.ReplaceAll(ua, `"`, "") + `"` }
