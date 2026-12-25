package main

import (
	"bytes"
	"os"
	"strings"
	"testing"
	"time"
)

const origin = "https://my-server.example.ts.net"

func TestOpenTarget(t *testing.T) {
	ok := map[string]string{
		"ccw:open:https://claude.ai/artifact/abc":               "https://claude.ai/artifact/abc",
		"ccw:open:mailto:someone@example.com":                   "mailto:someone@example.com",
		"ccw:open:https://my-server.example.ts.net/flow-test": "https://my-server.example.ts.net/flow-test",
	}
	for msg, want := range ok {
		if got := openTarget(msg, origin+"/?p=x", origin); got != want {
			t.Errorf("openTarget(%q) = %q, want %q", msg, got, want)
		}
	}
	for _, msg := range []string{"ccw:open:file:///C:/Windows/System32/calc.exe", "ccw:open:javascript:alert(1)", "ccw:open:ms-settings:",
		"ccw:open:https://x\r\nfoo", "other", "ccw:open:" + strings.Repeat("a", 5000)} {
		if got := openTarget(msg, origin+"/", origin); got != "" {
			t.Errorf("must refuse %q, got %q", msg[:min(len(msg), 60)], got)
		}
	}
	for _, from := range []string{"https://evil.example/", "https://my-server.example.ts.net.evil.example/", "about:blank", ""} {
		if openTarget("ccw:open:https://claude.ai/", from, origin) != "" {
			t.Errorf("a message from %q must be ignored", from)
		}
	}
}

func TestScriptsQuoteSafely(t *testing.T) {
	js := pageJS(`https://x.ts.net"</script><script>alert(1)//`, "1.0.0")
	if strings.Contains(js, "</script>") || !strings.Contains(js, `var B="https://x.ts.net\"\u003c/script\u003e`) {
		t.Fatalf("origin not quoted safely:\n%s", js[:200])
	}
	if !strings.Contains(pageJS(origin, "1.0.0"), "if(window.__ccwShim)return;") {
		t.Fatal("the page script is also run after each navigation: it must install itself once per page")
	}
	if !strings.Contains(pageJS(origin, "1.0.0"), "wails:runtime:ready") {
		t.Fatal("the page must signal Wails' runtime-ready, or the app can never run script in the window")
	}
	h := launcherHTML(`https://<b>x</b>.ts.net`, `1.0.0"><script>`)
	if strings.Contains(h, "<b>x</b>") || strings.Contains(h, `1.0.0"><script>`) {
		t.Fatal("the launcher page must escape what it shows")
	}
}

func TestUserAgent(t *testing.T) {
	ua := userAgent("131.0.2903.112", "1.1.0")
	want := "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0 ClaudeControlWindows/1.1.0"
	if ua != want {
		t.Fatalf("%s\nwant %s", ua, want)
	}
	if a := userAgentArg(ua); a != `--user-agent="`+want+`"` {
		t.Fatalf("arg: %s", a)
	}
	for _, bad := range []string{"", "x.y", "12345.0", "1;rm"} {
		if u := userAgent(bad, "1.1.0"); !strings.Contains(u, "Chrome/142.0.0.0") || !strings.HasSuffix(u, " ClaudeControlWindows/1.1.0") {
			t.Errorf("runtime %q: %s", bad, u)
		}
	}
}

// The window's and the taskbar's icon is Claude Control for Windows' own (blue ground, window badge; the board's and the
// Android app's differ): the exe's icon resource is assets/appicon.ico (native 16..256, the badge-less head at 16..32) and
// the PNG Wails falls back to is the 256 px icon. tools/make-brand writes both and tools/test-brand-icons.py proves they
// are byte-for-byte what it makes; here we check they are really there, and not the board's.
func TestAppIconIsWindows(t *testing.T) {
	ico, err1 := os.ReadFile("assets/appicon.ico")
	png, err2 := os.ReadFile("assets/appicon-256.png")
	if err1 != nil || err2 != nil || len(ico) < 22 || len(png) < 24 {
		t.Fatalf("assets/appicon.ico and appicon-256.png must exist (run tools/make-brand): %v %v", err1, err2)
	}
	if ico[0] != 0 || ico[1] != 0 || ico[2] != 1 || ico[3] != 0 || ico[4] != 7 {
		t.Errorf("appicon.ico must be an icon file of 7 native sizes, header % x", ico[:6])
	}
	if !bytes.HasPrefix(png, []byte("\x89PNG")) || png[16] != 0 || png[17] != 0 || png[18] != 1 || png[19] != 0 {
		t.Errorf("appicon-256.png must be a 256 px PNG")
	}
	if boards, err := os.ReadFile("../server/bin/pwa/icon-256.png"); err == nil && bytes.Equal(png, boards) {
		t.Errorf("appicon-256.png must be the Windows icon, not the board's")
	}
}

func TestBackoff(t *testing.T) {
	prev := time.Duration(0)
	for i := -1; i < 12; i++ {
		d := Backoff(i)
		if d < 3*time.Second || d > 30*time.Second || d < prev {
			t.Fatalf("Backoff(%d) = %v (prev %v): must grow from 3s and stop at 30s", i, d, prev)
		}
		prev = d
	}
	if Backoff(0) != 3*time.Second || Backoff(99) != 30*time.Second {
		t.Error("ends of the ladder")
	}
}

func TestLauncherStates(t *testing.T) {
	h := launcherHTML("https://board.example:8443", "1.3.1")
	for _, want := range []string{"Connecting to Claude Control at board.example:8443", "role=\"status\"", "prefers-reduced-motion",
		"Is Tailscale connected", "Try now", "ccwStatus=function(t,off,next)", "Trying again in"} {
		if !strings.Contains(h, want) {
			t.Errorf("launcher lacks %q", want)
		}
	}
	if strings.Contains(launcherHTML(`https://x"><script>`, "1"), `"><script>`) {
		t.Error("address must be escaped")
	}
}

func TestPageJSLoadingVeil(t *testing.T) {
	js := pageJS("https://b.example", "1.3.1")
	for _, want := range []string{"ccw-load", "prefers-reduced-motion", "opacity", "addEventListener('load'"} {
		if !strings.Contains(js, want) {
			t.Errorf("page script lacks %q", want)
		}
	}
	// the veil sits after the origin check, so it never covers another site
	if strings.Index(js, "ccw-load") < strings.Index(js, "if(location.origin!==B)return;") {
		t.Error("loading veil must only run on the board's origin")
	}
	// and never inside a child frame (the terminal iframe)
	if g := strings.Index(js, "window!==window.top"); g < 0 || g > strings.Index(js, "ccw-load") {
		t.Error("loading veil must be a no-op in iframes")
	}
}

func TestLauncherWakeButton(t *testing.T) {
	h := launcherHTML("https://board.example", "1.0.0")
	for _, want := range []string{`id="w" hidden`, "window.ccwWake=function", "ccw:wake"} {
		if !strings.Contains(h, want) {
			t.Errorf("launcher lacks %q", want)
		}
	}
}
