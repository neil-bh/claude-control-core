package main

import (
	"strings"
	"testing"
)

func TestClassifyWallAccepts(t *testing.T) {
	ok := map[string]WallTarget{
		origin + "/wall?view=tower":                                                   {View: "tower", Key: "tower", URL: origin + "/wall?view=tower"},
		origin + "/wall?view=feed&p=claude-control":                                   {View: "feed", Project: "claude-control", Key: "feed", URL: origin + "/wall?p=claude-control&view=feed"},
		origin + "/wall/?view=orbits#x":                                               {View: "orbits", Key: "orbits", URL: origin + "/wall?view=orbits"},
		origin + "/wall?view=office&p=my-game--visual":                           {View: "office", Project: "my-game--visual", Key: "office", URL: origin + "/wall?p=my-game--visual&view=office"},
		strings.ToUpper("HTTPS://") + "MY-SERVER.example.ts.net/wall?view=sessions": {View: "sessions", Key: "sessions", URL: origin + "/wall?view=sessions"},
		origin + "/wall":                 {View: "wall", Key: "wall", URL: origin + "/wall"},
		origin + "/wall?view=tower&fs=1": {View: "tower", Key: "tower", URL: origin + "/wall?fs=1&view=tower"},
	}
	for raw, want := range ok {
		got, good := ClassifyWall(raw, origin)
		if !good {
			t.Errorf("%q should be a wall target", raw)
			continue
		}
		// URL parameters are sorted by url.Values.Encode: compare field by field
		if got.View != want.View || got.Project != want.Project || got.Key != want.Key || got.URL != want.URL {
			t.Errorf("%q: got %+v want %+v", raw, got, want)
		}
	}
}

func TestClassifyWallRefuses(t *testing.T) {
	for _, raw := range []string{
		"https://evil.example/wall?view=tower",
		"https://my-server.example.ts.net.evil.example/wall?view=tower",
		"http://my-server.example.ts.net/wall?view=tower", // another scheme
		"https://my-server.example.ts.net:8443/wall?view=tower",
		"https://user:pw@my-server.example.ts.net/wall?view=tower",
		origin + "/walls?view=tower",
		origin + "/wall/x?view=tower",
		origin + "/api/wall?view=tower",
		origin + "/?view=tower",
		origin + "/wall?view=Tower",
		origin + "/wall?view=../x",
		origin + "/wall?view=tower&p=a/b",
		origin + "/wall?view=tower&p=a&p=b",
		origin + "/wall?view=tower&x=<script>",
		origin + "/wall?view=tower&Bad=1",
		"javascript:alert(1)", "file:///C:/x", "mailto:a@b.c", "", "/wall?view=tower",
		origin + "/wall?view=tower\r\nx",
		origin + "/wall?view=" + strings.Repeat("a", 40),
	} {
		if got, ok := ClassifyWall(raw, origin); ok {
			t.Errorf("%q must go to the browser, got %+v", raw, got)
		}
	}
}

func TestWallTitleAndNames(t *testing.T) {
	if wallTitle("tower") != "Claude Control: Tower" || wallTitle("feed") != "Claude Control: Live feed" || wallTitle("my-new_view") != "Claude Control: My new view" {
		t.Fatal(wallTitle("tower"), wallTitle("feed"), wallTitle("my-new_view"))
	}
	if !isWallWindow(wallWindowName("tower")) || isWallWindow("main") || isWallWindow("signin") {
		t.Fatal("window names")
	}
}

func TestWallMessage(t *testing.T) {
	w := wallWindowName("tower")
	for msg, want := range map[string]string{"ccw:wall:fullscreen": "fullscreen", "ccw:wall:exitfs": "exitfs", "ccw:wall:togglefs": "togglefs", "ccw:wall:close": "close", "ccw:wall:other": "", "ccw:wall:": "", "x": ""} {
		if got := wallMessage(msg, w, origin+"/wall?view=tower", origin); got != want {
			t.Errorf("%q: %q want %q", msg, got, want)
		}
	}
	if wallMessage("ccw:wall:fullscreen", "main", origin+"/", origin) != "" {
		t.Error("the main window is not a detached view")
	}
	if wallMessage("ccw:wall:fullscreen", w, "https://evil.example/", origin) != "" {
		t.Error("a foreign page must be ignored")
	}
}

func TestAwakeHold(t *testing.T) {
	var a awakeHold
	step := func(key string, full, wantOn, wantChanged bool) {
		t.Helper()
		on, ch := a.Set(key, full)
		if on != wantOn || ch != wantChanged {
			t.Fatalf("Set(%s,%v) = %v,%v want %v,%v", key, full, on, ch, wantOn, wantChanged)
		}
	}
	step("tower", true, true, true)
	step("feed", true, true, false) // a second full-screen view: still on, nothing to do
	step("tower", false, true, false)
	step("feed", false, false, true) // the last one left: release the display
	step("feed", false, false, false)
}

func TestShimSendsWallLinksToTheHost(t *testing.T) {
	// the page script still posts every new-window request as ccw:open: and the host decides (ClassifyWall)
	js := pageJS(origin, "1.7.0")
	if !strings.Contains(js, "window.open=function") || !strings.Contains(js, "post('ccw:open:'+x.href)") {
		t.Fatal("window.open must still reach the host as ccw:open:")
	}
	// and a wall link the host classifies passes the same origin check the browser route uses
	msg := "ccw:open:" + origin + "/wall?view=tower"
	u := openTarget(msg, origin+"/", origin)
	if _, ok := ClassifyWall(u, origin); !ok {
		t.Fatalf("%q", u)
	}
	if openTarget(msg, "https://evil.example/", origin) != "" {
		t.Fatal("a foreign page cannot open detached views")
	}
}

func TestWallJSQuotesSafely(t *testing.T) {
	js := wallJS(`https://x.ts.net"</script><script>alert(1)//`)
	if strings.Contains(js, "</script>") || !strings.Contains(js, `var B="https://x.ts.net\"\u003c/script\u003e`) {
		t.Fatal("origin not quoted safely")
	}
	for _, need := range []string{"ccw:wall:fullscreen", "ccw:wall:exitfs", "ccw-nocursor", "__ccwFS", "3000", "Escape"} {
		if !strings.Contains(wallJS(origin), need) {
			t.Errorf("wallJS lacks %q", need)
		}
	}
}
