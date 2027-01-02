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
		"ccw:open:https://claude.ai/artifact/abc":             "https://claude.ai/artifact/abc",
		"ccw:open:mailto:someone@example.com":                 "mailto:someone@example.com",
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
	if h := healJS(origin, origin+`/?x="</script>`); strings.Contains(h, "</script>") || !strings.Contains(h, `[234]\b/i`) {
		t.Errorf("heal script: %s", h)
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

// The window's and the taskbar's icon is the plain Claude Control icon, full size and with no device badge: the exe's icon
// resource is assets/appicon.ico (native 16..256) and the PNG Wails falls back to is the 256 px icon. Both are the board's
// own files, byte for byte. (The badged pictures in branding/ are only for listing the two apps side by side.)
func TestAppIconIsThePlainOne(t *testing.T) {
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
	for name, ours := range map[string][]byte{"icon-256.png": png, "favicon.ico": ico} {
		if boards, err := os.ReadFile("../server/bin/pwa/" + name); err == nil && !bytes.Equal(ours, boards) {
			t.Errorf("the Windows icon must be the board's own %s", name)
		}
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

// The right-click rule goes on every page, before the origin check; the address is only ever reported from the board's own.
func TestPageJSMenuAndAddress(t *testing.T) {
	js := pageJS(origin, "1.0.0")
	gate := strings.Index(js, "if(location.origin!==B)return;")
	if m := strings.Index(js, "'contextmenu'"); m < 0 || m > gate {
		t.Error("the right-click rule must come before the origin check")
	}
	if a := strings.Index(js, "'ccw:at:'"); a < gate {
		t.Error("the address must only be reported from the board's origin")
	}
	if d := strings.Index(js, "'ccw:draft:'"); d < gate {
		t.Error("unsent typing must only be reported from the board's origin")
	}
}

func TestMenuPage(t *testing.T) {
	for msg, want := range map[string]string{"ccw:menu:connection": "connection", "ccw:menu:settings": "settings", "ccw:menu:x');alert(1)": "", "ccw:menu:": "", "settings:": ""} {
		if got := menuPageOf(msg); got != want {
			t.Errorf("%q: %q", msg, got)
		}
	}
	if !strings.Contains(menuPageJS("connection", true), "ccw:menu:") || strings.Contains(menuPageJS("connection", false), "ccw:menu:") {
		t.Error("only the first try may ask the app to go to the Overview, or the two could go round for ever")
	}
	if js := pageJS(origin, "1.0.0"); strings.Index(js, "post('ccw:draft:0')") < 0 || strings.Index(js, "post('ccw:draft:0')") > strings.Index(js, "if(location.origin!==B)return;") {
		t.Error("a page that is not Claude Control must say it holds no typing")
	}
}
