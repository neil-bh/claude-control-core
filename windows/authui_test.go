package main

import (
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"

	"claudecontrol/internal/board"
)

func TestAuthMessage(t *testing.T) {
	for msg, want := range map[string][2]string{
		"ccw:auth:code:123456":    {"code", "123456"},
		"ccw:auth:code:  AB-12  ": {"code", "AB-12"},
		"ccw:auth:confirm":        {"confirm", ""},
		"ccw:auth:retry":          {"retry", ""},
		"ccw:auth:cancel":         {"cancel", ""},
	} {
		k, txt, ok := authMessage(msg, authWindowName)
		if !ok || k != want[0] || txt != want[1] {
			t.Errorf("%q -> %q %q %v", msg, k, txt, ok)
		}
		if _, _, ok := authMessage(msg, "main"); ok {
			t.Errorf("%q accepted from the board's window", msg)
		}
	}
	for _, bad := range []string{"ccw:auth:code:", "ccw:auth:code:1\n2", "ccw:auth:other", "ccw:auth:code:" + strings.Repeat("9", 300), "ccw:open:https://x"} {
		if _, _, ok := authMessage(bad, authWindowName); ok {
			t.Errorf("accepted %q", bad[:min(len(bad), 40)])
		}
	}
}

func TestSignInHookInPageScript(t *testing.T) {
	js := pageJS(origin, "1.0.0")
	i, j := strings.Index(js, "post('ccw:signin')"), strings.Index(js, "if(location.origin!==B)return;")
	if i < 0 || j < 0 || i < j {
		t.Fatal("the /signin notice must exist, after the board-origin check")
	}
	if !strings.Contains(js, "window===window.top") {
		t.Fatal("only the top page may ask for sign-in")
	}
}

func TestCookieJS(t *testing.T) {
	js := cookieJS(origin, `tok"</script>`)
	if strings.Contains(js, "</script>") || !strings.Contains(js, "location.origin!==") || !strings.Contains(js, "Secure; SameSite=Strict") {
		t.Fatalf("cookie script:\n%s", js)
	}
	if !strings.Contains(signOutNowJS(origin), "Max-Age=0") || !strings.Contains(js, "removeItem('ccw_out')") {
		t.Fatal("signing out removes the cookie, and signing in lets a later sign-out run again")
	}
	// the scripts must at least parse: run them through node when it is here
	if node, err := exec.LookPath("node"); err == nil {
		dir := t.TempDir()
		for name, src := range map[string]string{"a.js": cookieJS(origin, "abc.def"), "b.js": signOutNowJS(origin), "c.js": authReadyJS,
			"d.js": authStateJS(authStateOf(board.State{Phase: board.PhaseRecovery, Recovery: []string{"a", "b"}}))} {
			p := filepath.Join(dir, name)
			os.WriteFile(p, []byte(src), 0o600)
			if out, err := exec.Command(node, "--check", p).CombinedOutput(); err != nil {
				t.Errorf("%s does not parse: %s", name, out)
			}
		}
		// and the page's own script
		h := authHTML("1.0.0")
		s := h[strings.Index(h, "</main><script>")+len("</main><script>") : strings.LastIndex(h, "</script>")]
		p := filepath.Join(dir, "page.js")
		os.WriteFile(p, []byte(s), 0o600)
		if out, err := exec.Command(node, "--check", p).CombinedOutput(); err != nil {
			t.Errorf("page script does not parse: %s", out)
		}
	}
}

func TestAuthStateJSAndHTML(t *testing.T) {
	js := authStateJS(authState{Phase: "waiting", Code: "K7P2QX9M", Message: `</script><b>`})
	if strings.Contains(js, "</script>") || !strings.Contains(js, "K7P2QX9M") || !strings.HasPrefix(js, "window.ccwAuth&&window.ccwAuth(") {
		t.Fatalf("state script: %s", js)
	}
	h := authHTML(`1"><script>`)
	if strings.Contains(h, `1"><script>`) {
		t.Fatal("version must be escaped")
	}
	for _, want := range []string{"ccw:auth:code:", "ccw:auth:confirm", "ccw:auth:cancel", "textContent", "prefers-color-scheme"} {
		if !strings.Contains(h, want) {
			t.Errorf("sign-in page lacks %q", want)
		}
	}
	if strings.Contains(h, "innerHTML") {
		t.Fatal("the page must set text with textContent only")
	}
}
