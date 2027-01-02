package main

// The launcher: the app's own page, in the window while Claude Control cannot be shown. It is the first page, and the
// window comes back to it when the server stops answering. Everything here is pure and tested on Linux.
//
// Go decides what it says (a screen) and pushes it with window.ccwShow(...). The page sends back only
//
//	ccw:launcher         it has loaded: send the current screen
//	ccw:retry            try now
//	ccw:wake             Wake the Server
//	ccw:wake:stop        stop waiting
//	ccw:login            open the sign-in window
//	ccw:address:<text>   use another address (a native box asks first)
//	ccw:do:<id>          a switch or button under "Settings on this PC" (aboutDoes)
//
// and the host takes them only from the launcher itself (fromLauncher).

import (
	"encoding/json"
	"html"
	"net/http"
	"strings"
	"time"

	"claudecontrol/internal/conn"
	"claudecontrol/internal/report"
	"claudecontrol/internal/wake"
)

// launcherURL is where the app serves the launcher to its own window. Wails keeps this host inside the app: nothing
// goes over the network. A real address is used, not Wails' SetHTML, because SetHTML only swaps the markup of the page
// already showing: its scripts would not run and the old page's would.
const (
	launcherPath = "/ccw-launcher"
	launcherURL  = "http://wails.localhost" + launcherPath
)

// button is one of the page's buttons; Act is the message it posts, without "ccw:".
type button struct {
	Label string `json:"label"`
	Act   string `json:"act"`
}

// screen is everything the launcher shows.
type screen struct {
	Pic    string  `json:"pic"` // dots, sleep, link, key, warn, server, ring, tick
	Title  string  `json:"title"`
	Line   string  `json:"line"`
	Clock  string  `json:"clock,omitempty"` // in the ring
	Part   float64 `json:"part"`            // how full the ring is, 0..1
	Late   bool    `json:"late,omitempty"`  // past the estimate: amber
	Main   *button `json:"main,omitempty"`
	Quiet  *button `json:"quiet,omitempty"`
	Next   int     `json:"next,omitempty"`   // seconds to the next try
	Slow   *screen `json:"slow,omitempty"`   // what to change to when this takes more than a few seconds
	Ask    bool    `json:"ask,omitempty"`    // the address box is open and is the thing to do
	Detail string  `json:"detail,omitempty"` // the technical error, folded away
}

const wakeLabel = "Wake the Server"

var (
	wakeButton  = &button{wakeLabel, "wake"}
	tryButton   = &button{"Try now", "retry"}
	stopButton  = &button{"Stop waiting", "wake:stop"}
	loginButton = &button{"Sign in", "login"}
)

// connScreen shows a connection state. next is when the app will try again (0: not said).
func connScreen(v conn.View, next time.Duration, detail string) screen {
	s := screen{Title: v.Title, Line: v.Line, Detail: detail}
	if v.Retry && v.State != conn.Connecting {
		s.Next = int((max(next, 0) + time.Second - 1) / time.Second)
	}
	switch v.State {
	case conn.Connecting:
		s.Pic = "dots"
		s.Slow = &screen{Pic: "dots", Title: v.Title, Line: "Taking a while. It may be asleep.", Main: wakeButton}
	case conn.NotAnswering:
		s.Pic, s.Quiet = "sleep", tryButton
		if v.Wake {
			s.Main = wakeButton
		}
	case conn.Offline:
		s.Pic, s.Main = "link", tryButton
	case conn.SignIn:
		s.Pic, s.Main = "key", loginButton
	case conn.NoAddress:
		s.Pic, s.Ask = "server", true
	case conn.Connected:
		s.Pic, s.Main = "tick", &button{"Open Claude Control", "retry"}
	default:
		s.Pic = "warn"
		if v.Retry {
			s.Main = tryButton
		}
	}
	return s
}

// wakeScreen shows a wake being waited for.
func wakeScreen(v wake.View) screen {
	s := screen{Pic: "ring", Title: v.Title, Line: v.Note, Clock: v.Clock, Part: v.Part, Main: nil, Quiet: stopButton}
	switch v.Phase {
	case wake.Overdue:
		s.Late, s.Main = true, tryButton
	case wake.Back:
		s.Pic, s.Quiet = "tick", nil
	}
	return s
}

// How a wake can end without the server.
func gaveUpScreen(name string, relay bool) screen {
	line := "Check it has power and is on its network."
	if !relay {
		line += " From away from home, the wake signal needs the relay."
	}
	return screen{Pic: "sleep", Title: name + " didn't answer", Line: line, Main: &button{wakeLabel + " again", "wake"}, Quiet: tryButton}
}

func notSentScreen() screen {
	return screen{Pic: "sleep", Title: "Couldn't send the wake signal", Line: "Try again on the home network.", Main: wakeButton, Quiet: tryButton}
}

func notLearntScreen(name string) screen {
	return screen{Pic: "sleep", Title: "Can't wake " + name + " yet", Line: "Connect once at home first, so this PC learns how to wake it.", Quiet: tryButton}
}

// aboutRow is one switch under "Settings on this PC".
type aboutRow struct {
	ID    string `json:"id"`
	Label string `json:"label"`
	On    bool   `json:"on"`
}

// aboutState is that fold: the switches the tray menu used to carry, and whether Sign out applies. It is the one home
// of the app's own settings that needs nothing from the server, so they can be changed while it is asleep.
type aboutState struct {
	Rows     []aboutRow `json:"rows"`
	SignedIn bool       `json:"signedIn"`
	Note     string     `json:"note"` // a sign-out whose last step is still owed (signOutNote)
	Apps     []aboutRow `json:"apps"` // the companion apps installed on this PC: a button each
	Open     string     `json:"open"` // folds to open: "" none, "set" this one, "all" Help with a problem too
}

func aboutRows(needAlerts, usageAlerts, atStart, keepRunning, onTop bool) []aboutRow {
	return []aboutRow{
		{"needalerts", "Tell me when a session needs me", needAlerts},
		{"usagealerts", "Tell me at 70% and 90% of a limit", usageAlerts},
		{"atstart", "Start with Windows", atStart},
		{"keep", "Keep running when the window is closed", keepRunning},
		{"ontop", "Keep pop-out windows on top", onTop},
	}
}

// aboutApps are the buttons for the companion apps that are installed. The page is given an id and a label, never a path.
func aboutApps(found []report.Launcher) []aboutRow {
	out := []aboutRow{}
	for _, l := range found {
		if l.Visible {
			out = append(out, aboutRow{ID: "app:" + l.App, Label: l.Label})
		}
	}
	return out
}

// aboutDoes says whether id is something that fold may ask for: its switches, Check for updates, Sign out, and a
// companion app by one of the ids this app knows. Nothing the page sends is ever a path or a command.
func aboutDoes(id string) bool {
	switch id {
	case "needalerts", "usagealerts", "atstart", "keep", "ontop", "update", "signout":
		return true
	}
	if app, ok := strings.CutPrefix(id, "app:"); ok {
		for _, f := range report.Family {
			if f.App == app {
				return true
			}
		}
	}
	return false
}

func aboutJS(a aboutState) string {
	b, _ := json.Marshal(a)
	return "window.ccwAbout&&window.ccwAbout(" + strings.ReplaceAll(string(b), "</", `<\/`) + ")"
}

// showJS is the script that puts a screen on the page. On any other page it does nothing.
func showJS(s screen) string {
	b, _ := json.Marshal(s)
	return "window.ccwShow&&window.ccwShow(" + strings.ReplaceAll(string(b), "</", `<\/`) + ")"
}

// fromLauncher says whether a message came from the launcher: the top page, and one of the app's own. The first one is
// loaded from text, so its address is blank or a data: one.
func fromLauncher(origin, top string) bool {
	if origin != top {
		return false
	}
	return origin == "" || origin == "about:blank" || strings.HasPrefix(origin, "data:text/html") || sameOrigin(origin, "http://wails.localhost")
}

// launcherServer answers the window's requests for launcherPath, and nothing else.
func launcherServer(page func() string) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != launcherPath {
			http.NotFound(w, r)
			return
		}
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.Header().Set("Cache-Control", "no-store")
		w.Header().Set("X-Frame-Options", "DENY")
		_, _ = w.Write([]byte(page()))
	})
}

// launcherInfo is what "Help with a problem" lists. It is also the app's About.
type launcherInfo struct{ Origin, Version, Publisher, Program, Settings, Log string }

// launcherHTML is the page, showing first until the app says otherwise.
func launcherHTML(i launcherInfo, first screen) string {
	e := html.EscapeString
	facts := ""
	for _, f := range [][2]string{{"Address", i.Origin}, {"Version", i.Version}, {"Publisher", i.Publisher}, {"Program", i.Program}, {"Settings", i.Settings}, {"Log", i.Log}} {
		if f[1] != "" {
			facts += "<dt>" + f[0] + "</dt><dd>" + e(f[1]) + "</dd>"
		}
	}
	return launcherTop + facts + launcherRest + e(i.Version) + `</small></main><script>` + quietMenuJS + launcherJS + showJS(first) + `;post('ccw:launcher')</script></body></html>`
}

const launcherTop = `<!doctype html><html lang="en-GB"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Claude Control</title>
<meta name="color-scheme" content="light dark"><style>
:root{--bg:#f3f4f8;--fg:#10131c;--mut:#5c6479;--accent:#2a78d6;--on:#fff;--need:#c93535;--late:#b36b00;--line:#d5dae6;--card:#fff}
@media (prefers-color-scheme:dark){:root{--bg:#07090f;--fg:#eef0f6;--mut:#949cb2;--accent:#6ba4ff;--on:#07090f;--need:#ff6471;--late:#f0b04a;--line:#232a3e;--card:#10141f}}
*{box-sizing:border-box}[hidden]{display:none!important}
html,body{min-height:100%;margin:0}body{background:var(--bg);color:var(--fg);font:15px/1.5 "Segoe UI Variable Text","Segoe UI",system-ui,sans-serif;display:grid;place-items:center;min-height:100vh;user-select:none}
main{width:min(420px,100%);padding:24px;text-align:center}
#pic{width:132px;height:132px;margin:0 auto 18px;position:relative;display:grid;place-items:center;color:var(--mut)}
#pic svg{width:76px;height:76px;fill:none;stroke:currentColor;stroke-width:2.2;stroke-linecap:round;stroke-linejoin:round}
#pic[data-p=warn]{color:var(--need)}#pic[data-p=key],#pic[data-p=server],#pic[data-p=tick]{color:var(--accent)}
#pic>*{display:none}#pic[data-p=dots] .dots,#pic[data-p=sleep] .sleep,#pic[data-p=link] .link,#pic[data-p=key] .key,#pic[data-p=warn] .warn,#pic[data-p=server] .server,#pic[data-p=ring] .ring,#pic[data-p=tick] .ring,#pic[data-p=tick] .tick{display:block;grid-area:1/1}
.dots{width:64px;height:64px;position:relative}.dots i{position:absolute;left:50%;top:50%;width:10px;height:10px;margin:-5px;border-radius:50%;background:var(--accent);transform:rotate(calc(var(--k)*120deg)) translateY(-24px);animation:o 1.8s ease-in-out infinite;animation-delay:calc(var(--k)*-.6s)}
@keyframes o{0%,100%{opacity:.35;transform:rotate(calc(var(--k)*120deg)) translateY(-24px) scale(.8)}50%{opacity:1;transform:rotate(calc(var(--k)*120deg + 40deg)) translateY(-24px) scale(1.2)}}
.sleep .z{animation:z 3.2s ease-in-out infinite}.sleep .z+.z{animation-delay:.5s}@keyframes z{0%,100%{opacity:.35}50%{opacity:1}}
.ring{position:absolute;inset:0}#pic .ring svg{width:100%;height:100%;transform:rotate(-90deg);stroke-width:7}.ring circle{stroke:var(--line)}.ring #wr{stroke:var(--accent);stroke-dasharray:0 100;transition:stroke-dasharray 1s linear}
.ring.ease #wr{transition:stroke-dasharray .9s cubic-bezier(.4,0,.2,1)}.ring.none #wr{opacity:0}
.ring::before{content:"";position:absolute;inset:16px;border-radius:50%;background:var(--accent);opacity:.12;animation:b 2.4s ease-in-out infinite}
.ring b{position:absolute;inset:0;display:grid;place-items:center;font-size:30px;font-weight:600;font-variant-numeric:tabular-nums;color:var(--fg)}
.late #wr{stroke:var(--late)}.late::before{background:var(--late);animation-duration:3.6s}[data-p=tick] .ring::before{animation:none}
@keyframes b{0%,100%{transform:scale(.85);opacity:.08}50%{transform:scale(1.1);opacity:.2}}
#pic .tick{width:60px;height:60px;stroke-width:2.6;z-index:1}
h1{font-size:21px;line-height:1.3;margin:0 0 6px;font-weight:600;overflow-wrap:anywhere;text-wrap:balance}p{margin:0;color:var(--mut);text-wrap:balance}#n{min-height:1.5em;font-variant-numeric:tabular-nums}
.row{display:flex;flex-wrap:wrap;gap:8px;justify-content:center;min-height:38px;margin-top:16px}
button{font:600 14px/20px "Segoe UI Variable Text","Segoe UI",system-ui,sans-serif;padding:8px 18px;border-radius:8px;border:1px solid var(--line);background:transparent;color:var(--fg);cursor:pointer}
button:hover{border-color:var(--accent)}button.go{background:var(--accent);border-color:var(--accent);color:var(--on)}button.go:hover{filter:brightness(1.08)}
button:focus-visible,summary:focus-visible,input:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
details{margin-top:28px;border-top:1px solid var(--line);padding-top:12px;text-align:left;font-size:13px}summary{cursor:pointer;color:var(--mut);text-align:center}
#e,dd{user-select:text}#e{margin:10px 0;padding:8px 10px;border-radius:8px;background:var(--card);border:1px solid var(--line);overflow-wrap:anywhere;color:var(--fg)}
dl{display:grid;grid-template-columns:auto 1fr;gap:4px 12px;margin:10px 0}dt{color:var(--mut)}dd{margin:0;overflow-wrap:anywhere}
form{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px;text-align:left;font-size:13px}label{width:100%;color:var(--mut)}input{width:100%;font:14px "Segoe UI",system-ui,sans-serif;padding:8px 10px;border-radius:8px;border:1px solid var(--line);background:var(--card);color:var(--fg)}
#am{width:100%;min-height:1.5em}details+details{margin-top:12px}
label.sw{display:flex;align-items:center;gap:10px;padding:6px 0;color:var(--fg);font-size:14px;cursor:pointer}.sw input{width:18px;height:18px;padding:0;margin:0;flex:none;accent-color:var(--accent)}
#ol{margin-top:8px}.hint{font-size:13px;margin-top:6px}details .row{justify-content:flex-start;margin-top:12px}small{display:block;margin-top:18px;color:var(--mut);font-size:12px}
@media (prefers-reduced-motion:reduce){*,*::before{animation:none!important;transition:none!important}.dots i{opacity:.75}}
</style></head><body><main>
<div id="pic" aria-hidden="true">
<div class="dots"><i style="--k:0"></i><i style="--k:1"></i><i style="--k:2"></i></div>
<svg class="sleep" viewBox="0 0 48 48"><circle cx="22" cy="28" r="16"/><path d="M13 27q3 3 6 0M25 27q3 3 6 0M19 35q3 1.6 6 0"/><path class="z" d="M34 12h5l-5 6h5"/><path class="z" d="M41 3h4l-4 5h4"/></svg>
<svg class="link" viewBox="0 0 48 48"><path d="M20 14h-6a10 10 0 0 0 0 20h6M28 14h6a10 10 0 0 1 0 20h-6M24 5v6M15 6l3 5M33 6l-3 5"/></svg>
<svg class="key" viewBox="0 0 48 48"><circle cx="15" cy="24" r="8"/><path d="M23 24h20v7M35 24v5"/></svg>
<svg class="warn" viewBox="0 0 48 48"><path d="M24 7 43 40H5zM24 19v10M24 34.5v.1"/></svg>
<svg class="server" viewBox="0 0 48 48"><rect x="7" y="9" width="34" height="13" rx="3"/><rect x="7" y="26" width="34" height="13" rx="3"/><path d="M14 15.5v.1M14 32.5v.1M22 15.5h12M22 32.5h12"/></svg>
<div class="ring" id="rg"><svg viewBox="0 0 120 120"><circle cx="60" cy="60" r="52"/><circle id="wr" cx="60" cy="60" r="52" pathLength="100"/></svg><b id="wc"></b></div>
<svg class="tick" viewBox="0 0 48 48"><path d="m12 25 9 9 16-19"/></svg></div>
<div role="status" aria-live="polite"><h1 id="t"></h1><p id="s"></p></div><p id="n" aria-hidden="true"></p>
<div class="row"><button id="b" class="go" type="button" hidden></button><button id="q" type="button" hidden></button></div>
<form id="a" hidden><label for="ai">Server address</label><input id="ai" type="text" autocomplete="off" spellcheck="false" placeholder="https://my-server.example.ts.net"><button id="ag" type="submit">Use this address</button><p id="am" role="status"></p></form>
<details id="h"><summary>Help with a problem</summary><p id="e" hidden></p><dl>`

const launcherRest = `</dl><button id="ac" type="button">Change the address…</button></details>
<details id="o"><summary>Settings on this PC</summary><div id="ol"></div>
<p class="hint">Quiet hours and everything else are in Settings inside Claude Control.</p>
<div class="row"><button id="ou" type="button">Check for updates</button><button id="oo" type="button" hidden>Sign out</button></div>
<p id="on" class="hint" role="status"></p><div class="row" id="oa" hidden></div></details>
<small>Claude Control for Windows `

const launcherJS = `
function $(i){return document.getElementById(i)}function post(m){try{window.chrome.webview.postMessage(m)}catch(e){}}
var tick=null,slow=null,long=false,part=0,mine=false;
function text(i,t){if($(i).textContent!==t)$(i).textContent=t}
function btn(i,b){var e=$(i);e.hidden=!b;if(b){text(i,b.label);e.onclick=function(){if(b.act==='retry'){clearInterval(tick);text('n','Trying now…')}post('ccw:'+b.act)}}}
window.ccwShow=function(v){
  clearInterval(tick);if(!v.slow){clearTimeout(slow);slow=null;long=false}else if(long)v=v.slow;
  $('pic').dataset.p=v.pic;text('t',v.title);text('s',v.line);btn('b',v.main);btn('q',v.quiet);
  var g=$('rg');g.className='ring'+(v.late?' late':'')+(v.part<part?' ease':'')+(v.part>0?'':' none');part=v.part;
  text('wc',v.pic==='ring'?v.clock||'':'');$('wr').style.strokeDasharray=v.part*100+' 100';
  var n=v.next||0;function say(){text('n',n>0?'Trying again in '+n+' s.':n===0&&v.next?'Trying now…':'');n--}say();if(n>=0)tick=setInterval(say,1000);
  if(v.slow&&!slow)slow=setTimeout(function(){long=true;window.ccwShow(v)},7000);
  $('e').hidden=!v.detail;text('e',v.detail||'');$('a').hidden=!(v.ask||mine);$('ag').className=v.ask?'go':'';$('b').parentNode.hidden=!!v.ask;$('ac').hidden=!!(v.ask||mine);
};
var opened='';
window.ccwAbout=function(a){var l=$('ol');
  if(l.childNodes.length!==a.rows.length){l.textContent='';a.rows.forEach(function(r){var b=document.createElement('label'),i=document.createElement('input');b.className='sw';i.type='checkbox';i.id='o-'+r.id;
    i.onchange=function(){post('ccw:do:'+r.id)};b.appendChild(i);b.appendChild(document.createTextNode(r.label));l.appendChild(b)})}
  a.rows.forEach(function(r){$('o-'+r.id).checked=r.on});$('oo').hidden=!a.signedIn;text('on',a.note||'');
  var p=$('oa'),k=JSON.stringify(a.apps||[]);if(p.dataset.k!==k){p.dataset.k=k;p.textContent='';(a.apps||[]).forEach(function(r){var b=document.createElement('button');b.type='button';b.textContent=r.label;
    b.onclick=function(){post('ccw:do:'+r.id)};p.appendChild(b)})}p.hidden=!(a.apps||[]).length;
  if(a.open!==opened){opened=a.open;if(a.open){$('o').open=true;if(a.open==='all')$('h').open=true;$('o').scrollIntoView({block:'nearest'})}}
};
$('ou').onclick=function(){post('ccw:do:update')};$('oo').onclick=function(){post('ccw:do:signout')};
window.ccwAddress=function(t){text('am',t)};
$('ac').onclick=function(){mine=true;$('a').hidden=false;$('ac').hidden=true;$('ai').focus()};
$('a').onsubmit=function(e){e.preventDefault();var v=$('ai').value.trim();if(v.length>200)v='';text('am','');post('ccw:address:'+v)};
`
