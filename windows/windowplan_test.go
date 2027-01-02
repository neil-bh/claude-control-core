package main

import (
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"

	"claudecontrol/internal/report"
	"claudecontrol/internal/settings"
)

// What the window does when the server answers.
func TestFollowPlan(t *testing.T) {
	for name, c := range map[string]struct {
		in   followIn
		want followOut
	}{
		"launcher up, all well: open Claude Control":        {followIn{Fine: true}, followOut{Do: followShowBoard, ClearWake: true}},
		"About and help… stays while connected":             {followIn{Stay: "all", Fine: true}, followOut{Do: followStay, Keep: true, ClearWake: true}},
		"Settings… stays while something is wrong":          {followIn{Held: true}, followOut{Do: followStay, Keep: true, ClearWake: true}},
		"Settings… lets go once all is well":                {followIn{Held: true, Fine: true}, followOut{Do: followShowBoard, ClearWake: true}},
		"a wake being followed opens the page itself":       {followIn{Waking: true, Stay: "all"}, followOut{Do: followWake, Keep: true}},
		"the page is up and a look was missed: mend it":     {followIn{BoardShown: true, Missed: true, Fine: true}, followOut{Do: followHeal, ClearWake: true}},
		"the page is up and nothing happened":               {followIn{BoardShown: true, Fine: true}, followOut{ClearWake: true}},
		"About over a page kept for its typing stays put":   {followIn{BoardShown: true, Stay: "all", Fine: true}, followOut{Do: followStay, Keep: true, ClearWake: true}},
		"a failed wake's ending goes when the server is up": {followIn{Stay: "all", Fine: true, Missed: true}, followOut{Do: followStay, Keep: true, ClearWake: true}},
	} {
		if got := followPlan(c.in); got != c.want {
			t.Errorf("%s: %+v, want %+v", name, got, c.want)
		}
	}
	// finding 4: "Wake the Server again" must not outlive a server that answers, and must not be cleared under a wake
	if !followPlan(followIn{Stay: "all"}).ClearWake || followPlan(followIn{Waking: true}).ClearWake {
		t.Error("the last wake's ending is cleared exactly when the server answers and no wake is running")
	}
}

// finding 6: only a click takes About and help… away.
func TestMayShowBoard(t *testing.T) {
	if mayShowBoard("all", false) {
		t.Error("a look or a wake that went well must leave About and help… up")
	}
	if !mayShowBoard("all", true) || !mayShowBoard("", false) {
		t.Error("a click always may, and so may anything when About is not up")
	}
}

// findings 2 and 5: a click that wants a page of Claude Control.
func TestGoPlan(t *testing.T) {
	if got := goPlan(false, false, 0); got != (goOut{Do: goQueue}) {
		t.Errorf("the app's own page is up (About, connected): it must let go and look now, not do nothing: %+v", got)
	}
	if got := goPlan(true, true, 0); got != (goOut{Do: goLoad, Ask: true}) {
		t.Errorf("unsent typing: ask before loading another page: %+v", got)
	}
	if got := goPlan(true, false, 0); got != (goOut{Do: goLoad}) {
		t.Errorf("nothing typed: just load: %+v", got)
	}
	if got := goPlan(true, true, 2); got != (goOut{Do: goLater}) {
		t.Errorf("the page is only up to keep its typing: leave it, remember the page: %+v", got)
	}
}

// finding 1: the last step of a sign-out.
func TestSignOutDebt(t *testing.T) {
	const other = "https://other.example.com"
	if owes("", origin) || !owes(origin, origin) || owes(other, origin) || owes(origin, origin+".evil.example") {
		t.Error("owes")
	}
	// the load that pays it is marked, whatever the address already carries; nothing else is
	for u, want := range map[string]string{
		origin + "/":        origin + "/?ccw_signout=1",
		origin + "/?p=x#go": origin + "/?ccw_signout=1&p=x#go",
		origin + "/#usage":  origin + "/?ccw_signout=1#usage",
	} {
		if got := loadURL(u, origin, origin); got != want {
			t.Errorf("loadURL(%q) = %q, want %q", u, got, want)
		}
		if got := loadURL(u, origin, ""); got != u {
			t.Errorf("nothing owed: %q became %q", u, got)
		}
		if got := loadURL(u, origin, other); got != u {
			t.Errorf("owed elsewhere: %q became %q", u, got)
		}
	}
	if got := loadURL(launcherURL, origin, origin); got != launcherURL {
		t.Errorf("the app's own page is never marked: %q", got)
	}
	// only the owed server's own top page clears it
	page := origin + "/?ccw_signout=1"
	if cookiePaid(origin, cookieGoneMsg, page, page) != "" {
		t.Error("the page that removed the cookie clears the debt")
	}
	for name, c := range map[string][3]string{
		"another site":    {cookieGoneMsg, "https://evil.example/", "https://evil.example/"},
		"a frame":         {cookieGoneMsg, origin + "/x", origin + "/"},
		"the launcher":    {cookieGoneMsg, launcherURL, launcherURL},
		"no sender":       {cookieGoneMsg, "", ""},
		"another message": {"ccw:retry", page, page},
	} {
		if cookiePaid(origin, c[0], c[1], c[2]) != origin {
			t.Errorf("%s must not clear the debt", name)
		}
	}
	// a new sign-in here owes nothing here; a debt for the address used before is kept, and said
	if debtAfterSignIn(origin, origin) != "" || debtAfterSignIn(other, origin) != other {
		t.Error("debtAfterSignIn")
	}
	if n := signOutNote(origin, origin); !strings.Contains(n, "still holds") || !strings.Contains(n, "next time") {
		t.Errorf("an unfinished sign-out must say what is left: %q", n)
	}
	if n := signOutNote(other, origin); !strings.Contains(n, "other.example.com") {
		t.Errorf("a cookie for the old address must be named: %q", n)
	}
	if signOutNote("", origin) != "" {
		t.Error("nothing owed, nothing said")
	}
	// it survives a restart, and an address change (saveBoardTo keeps the rest of the file)
	p := filepath.Join(t.TempDir(), "settings.json")
	st := settings.Defaults()
	st.Board, st.SignOutDebt = origin, origin
	if err := settings.Save(p, st); err != nil {
		t.Fatal(err)
	}
	if err := saveBoardTo(p, other); err != nil {
		t.Fatal(err)
	}
	if got := settings.Load(p); got.SignOutDebt != origin || got.Board != other {
		t.Errorf("after a restart and an address change: %+v", got)
	}
}

// The script Wails registers for every document can never be taken back, so it must never hold a token; and it must
// carry the step that pays the debt, after its check that the page is the server's.
func TestStartScriptHoldsNoToken(t *testing.T) {
	js := pageJS(origin, "1.0.0")
	if strings.Contains(js, "board_device='+") || strings.Contains(js, "Max-Age=31536000") {
		t.Error("the page script must not put a cookie in")
	}
	i, j := strings.Index(js, signOutParam), strings.Index(js, "if(location.origin!==B)return;")
	if i < 0 || j < 0 || i < j {
		t.Error("the marked load is handled, and only on the server's own page")
	}
}

const fakePage = `var posted=[],cookies=[],store={},replaced='',reloaded=0;
var window={chrome:{webview:{postMessage:function(m){posted.push(m)}}}};window.top=window;
var sessionStorage={getItem:function(k){return store[k]||null},setItem:function(k,v){store[k]=v},removeItem:function(k){delete store[k]}};
var document={documentElement:{style:{}}};Object.defineProperty(document,'cookie',{set:function(v){cookies.push(v)},get:function(){return ''}});
function post(m){window.chrome.webview.postMessage(m)}
function at(href){var u=new URL(href);return {href:href,origin:u.origin,search:u.search,replace:function(x){replaced=x},reload:function(){reloaded++}}}
`

func node(t *testing.T, src string) string {
	bin, err := exec.LookPath("node")
	if err != nil {
		t.Skip("node is not here")
	}
	p := filepath.Join(t.TempDir(), "x.js")
	if err := os.WriteFile(p, []byte(src), 0o600); err != nil {
		t.Fatal(err)
	}
	out, err := exec.Command(bin, p).CombinedOutput()
	if err != nil {
		t.Fatalf("node: %v\n%s", err, out)
	}
	return strings.TrimSpace(string(out))
}

func TestSignOutScriptsRun(t *testing.T) {
	start := func(href string) string {
		return node(t, fakePage+`var location=at(`+jsString(href)+`);store.ccw_ck='1';
var went=(function(){`+signOutStartJS+`return 'on'})();
console.log([went,posted.join(),cookies.length&&/Max-Age=0/.test(cookies[0]),replaced,store.ccw_ck||'',document.documentElement.style.visibility||''].join(' | '))`)
	}
	if got, want := start(origin+"/?p=x&ccw_signout=1#go"), "| ccw:cookiegone | true | "+origin+"/?p=x#go |  | hidden"; got != want {
		t.Errorf("the marked load:\n got %s\nwant %s", got, want)
	}
	if got, want := start(origin+"/?p=x"), "on |  | 0 |  | 1 |"; got != want {
		t.Errorf("an ordinary load must be left alone:\n got %s\nwant %s", got, want)
	}
	now := func(href string, twice bool) string {
		run := signOutNowJS(origin) + ";"
		if twice {
			run += run
		}
		return node(t, fakePage+`var location=at(`+jsString(href)+`);`+run+`console.log([posted.join(),cookies.length,reloaded].join(' | '))`)
	}
	if got := now(origin+"/", false); got != "ccw:cookiegone | 1 | 1" {
		t.Errorf("a page of the server: %s", got)
	}
	if got := now(origin+"/", true); got != "ccw:cookiegone | 1 | 1" {
		t.Errorf("asked twice, it must not load again and again: %s", got)
	}
	if got := now(launcherURL, false); got != "| 0 | 0" {
		t.Errorf("the launcher (where Sign out now is) cannot remove it, and must not say it did: %s", got)
	}
}

// finding 3: the companion apps open from "Settings on this PC", by id only.
func TestAboutApps(t *testing.T) {
	found := report.Launchers([]report.Found{{AppID: report.Family[0].AppID, Location: `C:\x`}})
	apps := aboutApps(found)
	if len(apps) != 1 || apps[0].ID != "app:"+report.Family[0].App || strings.Contains(apps[0].Label+apps[0].ID, `C:\`) {
		t.Fatalf("only the installed one, by id, with no path: %+v", apps)
	}
	if len(aboutApps(report.Launchers(nil))) != 0 {
		t.Error("none installed, none offered")
	}
	for _, f := range report.Family {
		if !aboutDoes("app:" + f.App) {
			t.Errorf("%s must be allowed", f.App)
		}
	}
	for _, bad := range []string{"app:", "app:calc", `app:C:\Windows\System32\calc.exe`, "app:" + report.Family[0].App + " --x", "app"} {
		if aboutDoes(bad) {
			t.Errorf("%q must be refused", bad)
		}
	}
	if js := aboutJS(aboutState{Apps: apps, Note: "x"}); !strings.Contains(js, `"apps":[{"id":"app:`) || !strings.Contains(js, `"note":"x"`) {
		t.Errorf("aboutJS: %s", js)
	}
}

// On the sign-in page the cookie goes in by itself: no reload there, since a second visit to that page within half a
// minute is taken to mean the token is no good.
func TestPutCookieOnSigninPage(t *testing.T) {
	page := func(at string) string {
		return `var set='',reloads=0,window=this;globalThis.location={origin:'` + at + `',reload(){reloads++}};
globalThis.sessionStorage={removeItem(){},getItem(){return null},setItem(){}};
globalThis.document={get cookie(){return set},set cookie(v){set=v}};
` + putCookieJS("https://my-server.example.ts.net", "abc.def") + `;console.log(set.split(';')[0]+'|'+reloads)`
	}
	if got := strings.TrimSpace(node(t, page("https://my-server.example.ts.net"))); got != "board_device=abc.def|0" {
		t.Errorf("sign-in page: %q", got)
	}
	if got := strings.TrimSpace(node(t, page("https://other.example.com"))); got != "|0" {
		t.Errorf("another origin: %q", got)
	}
}
