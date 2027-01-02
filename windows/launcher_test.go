package main

import (
	"encoding/json"
	"errors"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"claudecontrol/internal/board"
	"claudecontrol/internal/conn"
	"claudecontrol/internal/wake"
)

var testInfo = launcherInfo{Origin: origin, Version: "1.0.0", Program: `C:\x\ClaudeControl.exe`}

func TestLauncherPage(t *testing.T) {
	h := launcherHTML(testInfo, connScreen(conn.Start("my-server"), 0, ""))
	for _, want := range []string{`role="status"`, "prefers-reduced-motion", "Connecting to my-server", "Help with a problem", "ccw:launcher",
		"Change the address", "ClaudeControl.exe", "contextmenu"} {
		if !strings.Contains(h, want) {
			t.Errorf("launcher lacks %q", want)
		}
	}
	if strings.Contains(h, "settings.json") || strings.Contains(h, "the board") {
		t.Error("the launcher must not send people to a settings file")
	}
	bad := launcherHTML(launcherInfo{Origin: `https://<b>x</b>`, Version: `1"><script>`}, screen{Title: "</script><script>alert(1)"})
	if strings.Contains(bad, "<b>x</b>") || strings.Contains(bad, `1"><script>`) || strings.Contains(bad, "</script><script>alert") {
		t.Error("the launcher must escape what it shows")
	}
}

func TestConnScreens(t *testing.T) {
	on := conn.Net{Up: true, Tailscale: true}
	no := &board.Problem{Words: "no answer", Unreachable: true}
	at := func(err error, n conn.Net) screen {
		return connScreen(conn.Sort(err, "my-server", "my-server.example.ts.net", n), 11500*time.Millisecond, "raw")
	}
	asleep := at(no, on)
	if asleep.Main != wakeButton || asleep.Quiet != tryButton || asleep.Next != 12 || asleep.Pic != "sleep" || asleep.Detail != "raw" {
		t.Errorf("not answering: %+v", asleep)
	}
	for name, s := range map[string]screen{"offline": at(no, conn.Net{}), "502": at(&board.Problem{Words: "x", Status: 502}, on), "redirect": at(&board.Problem{Words: "x", Unreachable: true, Err: board.ErrRedirect}, on)} {
		if s.Main != tryButton || s.Quiet != nil {
			t.Errorf("%s: %+v", name, s)
		}
	}
	if s := at(&board.Problem{Words: "x", NeedSignIn: true}, on); s.Main != loginButton || s.Next != 0 {
		t.Errorf("sign in: %+v", s)
	}
	if s := at(errors.New("odd"), on); s.Pic != "warn" {
		t.Errorf("wrong: %+v", s)
	}
	if s := connScreen(conn.Unset(), 0, ""); !s.Ask || s.Main != nil {
		t.Errorf("no address: %+v", s)
	}
	if s := connScreen(conn.Start("x"), 0, ""); s.Main != nil || s.Slow == nil || s.Slow.Main != wakeButton {
		t.Errorf("connecting: %+v", s)
	}
}

func TestWakeScreens(t *testing.T) {
	e := wake.Estimates{Sleep: 30 * time.Second, Off: 2 * time.Minute}
	if s := wakeScreen(wake.ViewSending("x")); s.Pic != "ring" || s.Clock != "" || s.Quiet != stopButton || s.Main != nil {
		t.Errorf("sending: %+v", s)
	}
	if s := wakeScreen(e.View("x", false, 6*time.Second)); s.Clock != "0:24" || s.Quiet != stopButton || s.Late {
		t.Errorf("waiting: %+v", s)
	}
	if s := wakeScreen(e.View("x", true, 140*time.Second)); s.Clock != "+0:20" || !s.Late || s.Main != tryButton || s.Quiet != stopButton {
		t.Errorf("overdue: %+v", s)
	}
	if s := wakeScreen(wake.ViewBack("x")); s.Pic != "tick" || s.Main != nil || s.Quiet != nil || s.Part != 1 {
		t.Errorf("back: %+v", s)
	}
	if s := gaveUpScreen("x", false); s.Main.Act != "wake" || s.Main.Label != "Wake the Server again" || !strings.Contains(s.Line, "relay") {
		t.Errorf("gave up: %+v", s)
	}
	if s := gaveUpScreen("x", true); strings.Contains(s.Line, "relay") {
		t.Errorf("gave up with a relay: %+v", s)
	}
	js := showJS(notSentScreen())
	var back screen
	if err := json.Unmarshal([]byte(strings.TrimSuffix(strings.TrimPrefix(js, "window.ccwShow&&window.ccwShow("), ")")), &back); err != nil || back.Title != notSentScreen().Title {
		t.Errorf("showJS: %v %+v", err, back)
	}
}

func TestFromLauncher(t *testing.T) {
	for _, o := range []string{"", "about:blank", "data:text/html;charset=utf-8;base64,AAAA", launcherURL} {
		if !fromLauncher(o, o) {
			t.Errorf("%q is the launcher", o)
		}
	}
	for _, c := range [][2]string{{origin + "/", origin + "/"}, {"about:blank", origin + "/"}, {"data:text/html,x", origin + "/"}, {launcherURL, origin + "/"},
		{"http://wails.localhost.evil.example/", "http://wails.localhost.evil.example/"}, {"chrome-error://chromewebdata/", "chrome-error://chromewebdata/"}} {
		if fromLauncher(c[0], c[1]) {
			t.Errorf("%q in %q is not the launcher", c[0], c[1])
		}
	}
}

func TestLauncherServer(t *testing.T) {
	h := launcherServer(func() string { return "<!doctype html>hi" })
	for path, want := range map[string]int{launcherPath: 200, "/": 404, "/other": 404} {
		w := httptest.NewRecorder()
		h.ServeHTTP(w, httptest.NewRequest("GET", "http://wails.localhost"+path, nil))
		if w.Code != want {
			t.Errorf("%s: %d", path, w.Code)
		}
	}
}

func TestReturnAddress(t *testing.T) {
	for in, want := range map[string]string{
		origin + "/?p=my-app":               origin + "/?p=my-app",
		origin + "/#usage":                  origin + "/#usage",
		origin + "/signin":                  origin + "/",
		origin + "/#q=100%":                 origin + "/",
		origin + "/?q=100%25":               origin + "/?q=100%25",
		origin + "/signin?next=x":           origin + "/",
		origin + "/signing":                 origin + "/signing",
		"https://evil.example/":             "",
		origin + ".evil.example/":           "",
		origin + "@evil.example/":           "",
		"javascript:alert(1)":               "",
		origin + "/\r\nx":                   "",
		origin + strings.Repeat("/a", 2000): "",
	} {
		if got := returnAddress("ccw:at:"+in, origin); got != want {
			t.Errorf("%q: %q, want %q", in[:min(len(in), 60)], got, want)
		}
	}
	if returnAddress("ccw:open:"+origin+"/", origin) != "" {
		t.Error("only a ccw:at: message")
	}
}
