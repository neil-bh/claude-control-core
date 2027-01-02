package main

// The window shows the board itself, unchanged: the board's own page from the server, in WebView2. Two small pieces
// of this app go in with it.
//
// launcherHTML (launcher.go) is the app's own page, shown while the board cannot be.
//
// pageJS is registered to run at the start of every document the window loads (WebView2's
// AddScriptToExecuteOnDocumentCreated, which Wails uses for a window's JS when it starts from HTML). On the board it
// sends links that leave the board, and links and window.open calls meant for a new window, to the default browser
// (the host checks the message came from the board before opening anything). On every page it tells Wails its
// runtime is ready, which is what lets this app run script in the window later (Wails waits for that signal, and an
// external page never sends it).

import (
	"encoding/json"
	"net/url"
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
` + quietMenuJS + `
if(window===window.top&&location.origin!==B)post('ccw:draft:0'); // the launcher, or the browser's error page: nothing typed here to keep
if(location.origin!==B)return;
` + signOutStartJS + `try{window.claudeControlWindows={version:V};document.documentElement.setAttribute('data-ccw-app',V)}catch(e){}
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
` + whereJS + settingsPageJS + `
})();`
}

// quietMenuJS switches off the browser's own right-click menu where it is no help. It stays on selected text, in a box
// you can type in, and in the terminal (its copy and paste). It listens last and only ever stops the browser's menu, so
// a menu the page opens itself is never affected.
const quietMenuJS = `window.addEventListener('contextmenu',function(e){
  if(e.defaultPrevented)return;
  var t=(e.composedPath&&e.composedPath()[0])||e.target;if(t&&t.nodeType!==1)t=t.parentElement;
  if(!t||!t.closest)return;
  if(t.closest('.xterm')||t.isContentEditable)return;
  var f=t.closest('input,textarea');
  if(f&&!f.disabled&&(f.tagName==='TEXTAREA'||!/^(button|submit|reset|checkbox|radio|range|color|file|image|hidden)$/i.test(f.type)))return;
  var s=window.getSelection&&window.getSelection();
  if(s&&!s.isCollapsed&&String(s).trim()){
    if(e.button!==2)return; // the menu key acts on the selection, wherever the focus is
    for(var i=0;i<s.rangeCount;i++){var q=s.getRangeAt(i).getClientRects();
      for(var j=0;j<q.length;j++)if(e.clientX>=q[j].left-2&&e.clientX<=q[j].right+2&&e.clientY>=q[j].top-2&&e.clientY<=q[j].bottom+2)return}
  }
  e.preventDefault();
});`

// whereJS tells the app which address the window is on, so it can come back to it after the server was away.
const whereJS = `
(function(){
  if(window!==window.top)return;
  var last='';function at(){var h=location.href;if(h!==last&&h.length<=2048){last=h;post('ccw:at:'+h)}}
  ['pushState','replaceState'].forEach(function(k){var f=history[k];history[k]=function(){var r=f.apply(this,arguments);at();return r}});
  ['hashchange','popstate','pageshow'].forEach(function(k){window.addEventListener(k,at)});at();
  // unsent typing: the app then leaves this page up when the server goes away. A yes or no only, never the text.
  var typed=null;function draft(){var d=[].some.call(document.querySelectorAll('textarea,input:not([type]),input[type=text]'),function(e){return !e.readOnly&&!e.disabled&&e.value.trim()&&e.value!==e.defaultValue&&e.getClientRects().length>0});
    if(d!==typed){typed=d;post('ccw:draft:'+(d?1:0))}}
  window.addEventListener('pageshow',function(){typed=null;draft()}); // also a page brought back whole by the Back button
  document.addEventListener('input',draft,true);setInterval(draft,3000);draft();
})();`

// menuPageJS opens a page of Claude Control's menu. Some of its pages (Files, Secrets) have no menu: with ask, the app is
// then told, and goes to the Overview for it.
func menuPageJS(id string, ask bool) string {
	wait, miss := "n>0", "" // on the Overview it is only a matter of time
	if ask {
		wait = "document.readyState!=='complete'&&n>0"
		miss = ";else try{window.chrome.webview.postMessage('ccw:menu:'+I)}catch(e){}"
	}
	return "(function w(n){var I=" + jsString(id) + ";if(window.boardMenu)window.boardMenu.open(I);else if(" + wait + ")setTimeout(w,100,n-1)" + miss + "})(200)"
}

// menuPageOf is the page a "ccw:menu:" message asks for, "" when it is not one the tray offers.
func menuPageOf(msg string) string {
	switch id, _ := strings.CutPrefix(msg, "ccw:menu:"); id {
	case "connection", "settings":
		return id
	}
	return ""
}

// LeaveTypingText asks before the window leaves a page with unsent typing on it. Cancel is the default.
const LeaveTypingText = "You have typed something in Claude Control that has not been sent.\n\nOnly press OK if you can lose it. Cancel keeps the page as it is."

// returnAddress is the address to come back to, from a "ccw:at:" message: only one on the configured origin, and never
// its sign-in page ("" for anything else).
func returnAddress(msg, origin string) string {
	u, ok := strings.CutPrefix(msg, "ccw:at:")
	if !ok || len(u) > 2048 || !sameOrigin(u, origin) {
		return ""
	}
	for _, r := range u {
		if r < ' ' || r == 0x7f {
			return ""
		}
	}
	if _, err := url.Parse(u); err != nil {
		return origin + "/" // a browser takes it (a stray % after the #, say) but the app could not open it again
	}
	path := u[len(strings.TrimRight(origin, "/")):]
	if p := strings.TrimRight(path, "/"); p == "/signin" || strings.HasPrefix(path, "/signin/") || strings.HasPrefix(path, "/signin?") || strings.HasPrefix(path, "/signin#") {
		return origin + "/"
	}
	return u
}

// healJS runs when the server answers again after one missed look. The page is left alone, with whatever is being typed
// in it, unless what is showing is not Claude Control at all: the browser's error page, or its offline page.
func healJS(origin, back string) string {
	return "if(location.origin!==" + jsString(origin) + "||/offline$|^50[234]\\b/i.test(document.title))location.replace(" + jsString(back) + ")"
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
