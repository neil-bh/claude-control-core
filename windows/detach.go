package main

// Detached views, the pure parts (the Windows window code is detach_windows.go).
//
// The board's pop-out buttons call window.open('/wall?view=tower[&p=<project>]'). The page script (shim.go) posts
// that as "ccw:open:<url>"; the host asks ClassifyWall whether it is one of the board's own wall pages. If so it
// becomes an independent app window; every other address still goes to the default browser.

import (
	"net/url"
	"regexp"
	"sort"
	"strings"
)

// WallTarget is a board /wall page the app can open in a window of its own.
type WallTarget struct {
	View    string // "tower", "feed", ... ("wall" when the address has no view)
	Project string // "" or a project id (&p=)
	URL     string // the canonical address to load
	Key     string // one window per view: the name settings and the window list use
}

var (
	viewRe     = regexp.MustCompile(`^[a-z][a-z0-9_-]{0,31}$`)
	projectRe  = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$`)
	paramKeyRe = regexp.MustCompile(`^[a-z][a-z_]{0,15}$`)
	paramValRe = regexp.MustCompile(`^[A-Za-z0-9._-]{0,80}$`)
)

// ClassifyWall says whether raw is a same-origin board /wall address, and returns it cleaned. Nothing else qualifies:
// another host, port or scheme, a user-info part, another path, an odd view or project name. The caller has already
// checked that the request came from the board's own page (openTarget).
func ClassifyWall(raw, origin string) (WallTarget, bool) {
	var none WallTarget
	if len(raw) > 2048 || strings.ContainsAny(raw, "\r\n\x00\\") {
		return none, false
	}
	u, err := url.Parse(strings.TrimSpace(raw))
	o, oerr := url.Parse(strings.TrimRight(origin, "/"))
	if err != nil || oerr != nil || o.Host == "" || u.User != nil {
		return none, false
	}
	if !strings.EqualFold(u.Scheme, o.Scheme) || !strings.EqualFold(u.Host, o.Host) {
		return none, false
	}
	if u.Path != "/wall" && u.Path != "/wall/" {
		return none, false
	}
	q := u.Query()
	view := q.Get("view")
	if view == "" {
		view = "wall"
	}
	if !viewRe.MatchString(view) {
		return none, false
	}
	t := WallTarget{View: view, Key: view}
	out := url.Values{}
	if view != "wall" {
		out.Set("view", view)
	}
	for k, vs := range q {
		switch {
		case k == "view":
		case k == "p":
			if len(vs) != 1 || !projectRe.MatchString(vs[0]) {
				return none, false
			}
			t.Project = vs[0]
			out.Set("p", vs[0])
		case paramKeyRe.MatchString(k) && len(vs) == 1 && paramValRe.MatchString(vs[0]):
			out.Set(k, vs[0]) // other simple options the board may add (never anything free-form)
		default:
			return none, false
		}
	}
	t.URL = strings.TrimRight(origin, "/") + "/wall"
	if len(out) > 0 {
		t.URL += "?" + out.Encode()
	}
	return t, true
}

// wallTitle is the window title and taskbar text: "Claude Control: Tower".
func wallTitle(view string) string {
	names := map[string]string{"orbits": "Orbits", "office": "Office", "tower": "Tower", "sessions": "Sessions", "feed": "Live feed", "wall": "Wall"}
	n, ok := names[view]
	if !ok {
		n = strings.ToUpper(view[:1]) + strings.ReplaceAll(strings.ReplaceAll(view[1:], "-", " "), "_", " ")
	}
	return "Claude Control: " + n
}

// wallWindowName is the window's Wails name.
func wallWindowName(key string) string { return "wall-" + key }

// isWallWindow says whether a window name is a detached view's.
func isWallWindow(name string) bool { return strings.HasPrefix(name, "wall-") }

// wallMessage checks a "ccw:wall:" message from a page: only a detached view's window, only from the board's origin.
// It returns the action ("fullscreen", "exitfs", "togglefs") or "".
func wallMessage(msg, window, from, origin string) string {
	const p = "ccw:wall:"
	if !strings.HasPrefix(msg, p) || !isWallWindow(window) || !sameOrigin(from, origin) {
		return ""
	}
	switch a := msg[len(p):]; a {
	case "fullscreen", "exitfs", "togglefs", "close":
		return a
	}
	return ""
}

// awakeHold tracks which detached views are full screen, to keep the display awake while any is.
type awakeHold struct{ full map[string]bool }

// Set records one view's full-screen state and reports whether the display should now be held awake, and whether
// that answer changed.
func (a *awakeHold) Set(key string, full bool) (on, changed bool) {
	before := len(a.full) > 0
	if a.full == nil {
		a.full = map[string]bool{}
	}
	if full {
		a.full[key] = true
	} else {
		delete(a.full, key)
	}
	on = len(a.full) > 0
	return on, on != before
}

// sortedKeys of a set of views.
func sortedKeys[T any](m map[string]T) []string {
	ks := make([]string, 0, len(m))
	for k := range m {
		ks = append(ks, k)
	}
	sort.Strings(ks)
	return ks
}

// wallJS runs in every detached view's page (after pageJS): the small full-screen button that shows when the mouse
// moves, Esc to leave full screen, the cursor hidden after three idle seconds in full screen (good on a TV), and
// window.claudeControlWindows.fullscreen() for the board's own button. The host tells it the state through
// window.__ccwFS(true|false). It only acts on the board's own origin, and only in the top frame.
func wallJS(origin string) string {
	return `(function(){
if(window.__ccwWall||window!==window.top)return;
var B=` + jsString(origin) + `;if(location.origin!==B)return;window.__ccwWall=1;
var full=false,hideT=null,btnT=null,btn=null;
function post(m){try{window.chrome.webview.postMessage(m)}catch(e){}}
function toggle(){post(full?'ccw:wall:exitfs':'ccw:wall:fullscreen')}
try{window.claudeControlWindows=window.claudeControlWindows||{};window.claudeControlWindows.fullscreen=toggle;window.claudeControlWindows.detached=true;window.claudeControlWindows.close=function(){post('ccw:wall:close')}}catch(e){}
function mk(){
  if(document.querySelector('[data-ccw-fs]'))return; // the board brings its own button
  var st=document.createElement('style');
  st.textContent='html.ccw-nocursor,html.ccw-nocursor *{cursor:none!important}'
   +'#ccw-fs{position:fixed;top:8px;right:8px;z-index:2147483646;font:600 12px "Segoe UI",system-ui,sans-serif;padding:6px 10px;border-radius:8px;border:1px solid rgba(255,255,255,.28);background:rgba(16,19,28,.72);color:#eef0f6;cursor:pointer;opacity:0;pointer-events:none;transition:opacity .2s}'
   +'#ccw-fs.on{opacity:.9;pointer-events:auto}@media(prefers-reduced-motion:reduce){#ccw-fs{transition:none}}';
  btn=document.createElement('button');btn.id='ccw-fs';btn.type='button';btn.setAttribute('aria-label','Toggle full screen (F11)');
  btn.onclick=function(e){e.stopPropagation();toggle()};
  var host=document.body||document.documentElement;host.appendChild(st);host.appendChild(btn);label();
}
function label(){if(btn)btn.textContent=full?'Exit full screen (Esc)':'Full screen (F11)'}
function wake(){
  document.documentElement.classList.remove('ccw-nocursor');
  if(btn){btn.classList.add('on');clearTimeout(btnT);btnT=setTimeout(function(){btn.classList.remove('on')},2500)}
  clearTimeout(hideT);if(full)hideT=setTimeout(function(){document.documentElement.classList.add('ccw-nocursor')},3000);
}
['mousemove','mousedown','wheel','touchstart'].forEach(function(n){document.addEventListener(n,wake,true)});
document.addEventListener('keydown',function(e){if(e.key==='Escape'&&full){post('ccw:wall:exitfs')}wake()},true);
window.__ccwFS=function(f){full=!!f;label();wake()};
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',mk);else mk();
})();`
}
