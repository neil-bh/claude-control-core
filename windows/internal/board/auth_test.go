package board

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"
)

// fakeBoard is a board with sign-in on: a device token, a step-up window, and the /api/auth/ routes.
type fakeBoard struct {
	mu          sync.Mutex
	token       string // the one valid device token ("" = none issued yet)
	stepped     bool
	code        string // the right 6-digit code
	usageCalls  int
	devHeaders  []string
	stepupCalls int
	approved    bool
	claimed     int
	bootstrap   bool // no device ever existed
	mode        string
	tokenLeaked bool // a body or URL carried the token
}

func (f *fakeBoard) handler() http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		f.mu.Lock()
		defer f.mu.Unlock()
		dev := r.Header.Get("X-Board-Device")
		f.devHeaders = append(f.devHeaders, dev)
		var body map[string]any
		b, _ := io.ReadAll(r.Body)
		_ = json.Unmarshal(b, &body)
		if f.token != "" && (strings.Contains(string(b), f.token) || strings.Contains(r.URL.String(), f.token)) {
			f.tokenLeaked = true
		}
		js := func(st int, s string) { w.WriteHeader(st); io.WriteString(w, s) }
		mode := f.mode
		if mode == "" {
			mode = "on"
		}
		switch r.URL.Path {
		case "/api/usage":
			f.usageCalls++
			if mode == "on" && (f.token == "" || dev != f.token) {
				js(401, `{"error":"device_required"}`)
				return
			}
			js(200, `{"ok":true,"now":1,"fh":{"pct":12},"sd":{"pct":3},"sessions":{"needs":0}}`)
		case "/api/windows/latest.json": // a sensitive route: needs the step-up
			if mode == "on" && !f.stepped {
				js(403, `{"error":"stepup_required"}`)
				return
			}
			js(200, `{"version":"9.9.9","sha256":"0000000000000000000000000000000000000000000000000000000000000000","size":1,"url":"/api/windows/ClaudeControl.exe"}`)
		case "/api/auth/stepup":
			f.stepupCalls++
			if body["code"] == f.code {
				f.stepped = true
				js(200, `{"ok":true,"stepup_secs":900}`)
				return
			}
			js(400, `{"ok":false,"error":"bad_code"}`)
		case "/api/auth/status":
			st := `{"ok":true,"mode":"` + mode + `","bootstrap_code_needed":` + map[bool]string{true: "true", false: "false"}[f.bootstrap]
			if body["id"] != nil {
				if f.approved {
					st += `,"request":"approved"`
				} else {
					st += `,"request":"pending"`
				}
			}
			js(200, st+`}`)
		case "/api/auth/enrol":
			if f.bootstrap {
				if body["bootstrap_code"] != "ABCD-1234" {
					js(403, `{"ok":false,"error":"bad_bootstrap_code"}`)
					return
				}
				f.token, f.bootstrap = "fresh-token-1", false
				js(200, `{"ok":true,"bootstrap":true,"token":"fresh-token-1","recovery_codes":["r1","r2"]}`)
				return
			}
			js(200, `{"ok":true,"bootstrap":false,"id":"req1","code":"K7P2QX9M"}`)
		case "/api/auth/claim":
			f.claimed++
			if !f.approved || f.claimed > 1 {
				js(409, `{"ok":false,"error":"pending"}`)
				return
			}
			f.token = "issued-token-2"
			js(200, `{"ok":true,"device":"d1","token":"issued-token-2"}`)
		default:
			js(404, `{}`)
		}
	})
}

func newFake(t *testing.T, f *fakeBoard) *Client {
	srv := httptest.NewServer(f.handler())
	t.Cleanup(srv.Close)
	c, err := New(srv.URL, "1.0.0")
	if err != nil {
		t.Fatal(err)
	}
	return c
}

func TestHeaderAttachedOnlyWithToken(t *testing.T) {
	f := &fakeBoard{mode: "off"}
	c := newFake(t, f)
	if _, err := c.Usage(context.Background()); err != nil {
		t.Fatal(err)
	}
	tok := "tok-abc"
	c.Token = func() string { return tok }
	if _, err := c.Usage(context.Background()); err != nil {
		t.Fatal(err)
	}
	if f.devHeaders[0] != "" || f.devHeaders[1] != "tok-abc" {
		t.Fatalf("headers: %q", f.devHeaders)
	}
	// with sign-in off and no hooks, nothing else changes: no sign-in or step-up call was made
	if f.stepupCalls != 0 {
		t.Fatal("unexpected step-up")
	}
}

func TestDeviceRequiredCallsHook(t *testing.T) {
	f := &fakeBoard{token: "good"}
	c := newFake(t, f)
	var asked int
	c.OnDeviceRequired = func() { asked++ }
	_, err := c.Usage(context.Background())
	var p *Problem
	if !errors.As(err, &p) || !p.NeedSignIn || p.Unreachable {
		t.Fatalf("error: %v", err)
	}
	if asked != 1 {
		t.Fatalf("hook called %d times", asked)
	}
	c.Token = func() string { return "good" }
	if _, err := c.Usage(context.Background()); err != nil {
		t.Fatalf("with the token: %v", err)
	}
	if asked != 1 {
		t.Fatal("hook called for a signed-in call")
	}
}

func TestStepUpPromptsThenRetriesOnce(t *testing.T) {
	f := &fakeBoard{token: "good", code: "123456"}
	c := newFake(t, f)
	c.Token = func() string { return "good" }
	var prompts []bool
	c.PromptStepUp = func(_ context.Context, wrong bool) (string, bool) {
		prompts = append(prompts, wrong)
		if len(prompts) == 1 {
			return "000000", true // wrong first
		}
		return "123456", true
	}
	if _, err := c.Latest(context.Background()); err != nil {
		t.Fatalf("latest: %v", err)
	}
	if len(prompts) != 2 || prompts[0] || !prompts[1] {
		t.Fatalf("prompts: %v", prompts)
	}
	if f.stepupCalls != 2 {
		t.Fatalf("stepup calls %d", f.stepupCalls)
	}
	// the window is now open: the next call needs no prompt
	if _, err := c.Latest(context.Background()); err != nil || len(prompts) != 2 {
		t.Fatalf("second call: %v prompts %d", err, len(prompts))
	}
}

func TestStepUpCancelledAndNoPrompt(t *testing.T) {
	f := &fakeBoard{token: "good", code: "123456"}
	c := newFake(t, f)
	c.Token = func() string { return "good" }
	if _, err := c.Latest(context.Background()); err == nil { // no prompter: the refusal is returned
		t.Fatal("expected a refusal")
	} else if p := new(*Problem); !errors.As(err, p) || !(*p).NeedStepUp {
		t.Fatalf("error: %v", err)
	}
	c.PromptStepUp = func(context.Context, bool) (string, bool) { return "", false }
	if _, err := c.Latest(context.Background()); err == nil || f.stepupCalls != 0 {
		t.Fatalf("cancelled prompt: %v calls %d", err, f.stepupCalls)
	}
	n := 0
	c.PromptStepUp = func(context.Context, bool) (string, bool) { n++; return "999999", true }
	if _, err := c.Latest(context.Background()); err == nil || n != 3 {
		t.Fatalf("three wrong codes: %v after %d prompts", err, n)
	}
}

func TestRetryIsOnce(t *testing.T) {
	// the board accepts the code but keeps refusing the route: no loop
	calls := 0
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/api/auth/stepup" {
			io.WriteString(w, `{"ok":true}`)
			return
		}
		calls++
		w.WriteHeader(403)
		io.WriteString(w, `{"error":"stepup_required"}`)
	}))
	defer srv.Close()
	c, _ := New(srv.URL, "1.0.0")
	c.PromptStepUp = func(context.Context, bool) (string, bool) { return "123456", true }
	if _, err := c.Latest(context.Background()); err == nil || calls != 2 {
		t.Fatalf("calls %d err %v", calls, err)
	}
}

func runSignIn(t *testing.T, f *fakeBoard, ask func() (string, bool)) (error, []State, *string) {
	c := newFake(t, f)
	var saved string
	var states []State
	var mu sync.Mutex
	s := &SignIn{C: c, Name: "TEST-PC", Poll: 5 * time.Millisecond,
		Save:      func(tok string) error { saved = tok; return nil },
		Show:      func(st State) { mu.Lock(); states = append(states, st); mu.Unlock() },
		AskCode:   func(context.Context) (string, bool) { return ask() },
		Confirmed: func(context.Context) bool { return true },
	}
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	go func() { // the owner approves a moment later, from another device
		time.Sleep(40 * time.Millisecond)
		f.mu.Lock()
		f.approved = true
		f.mu.Unlock()
	}()
	err := s.Run(ctx)
	return err, states, &saved
}

func TestSignInApprovalFlow(t *testing.T) {
	f := &fakeBoard{}
	err, states, saved := runSignIn(t, f, func() (string, bool) { return "", false })
	if err != nil {
		t.Fatal(err)
	}
	if *saved != "issued-token-2" {
		t.Fatalf("saved %q", *saved)
	}
	if states[0].Phase != PhaseWaiting || states[0].Code != "K7P2QX9M" || states[len(states)-1].Phase != PhaseDone {
		t.Fatalf("states: %+v", states)
	}
	if f.claimed != 1 {
		t.Fatalf("claimed %d times (the token comes once)", f.claimed)
	}
	if f.tokenLeaked {
		t.Fatal("token in a body or URL")
	}
}

func TestSignInBootstrapWrongThenRight(t *testing.T) {
	f := &fakeBoard{bootstrap: true}
	codes := []string{"WRONG", "ABCD-1234"}
	err, states, saved := runSignIn(t, f, func() (string, bool) { c := codes[0]; codes = codes[1:]; return c, true })
	if err != nil || *saved != "fresh-token-1" {
		t.Fatalf("err %v saved %q", err, *saved)
	}
	var sawRecovery, sawRetry bool
	for _, st := range states {
		sawRecovery = sawRecovery || (st.Phase == PhaseRecovery && len(st.Recovery) == 2)
		sawRetry = sawRetry || strings.Contains(st.Message, "not right")
	}
	if !sawRecovery || !sawRetry {
		t.Fatalf("states: %+v", states)
	}
}

func TestSignInOffAndUnreachable(t *testing.T) {
	f := &fakeBoard{mode: "off"}
	err, states, saved := runSignIn(t, f, func() (string, bool) { return "", false })
	if err != nil || *saved != "" || states[len(states)-1].Phase != PhaseDone {
		t.Fatalf("off: %v %q %+v", err, *saved, states)
	}
	c, _ := New("http://127.0.0.1:1", "1.0.0")
	var last State
	s := &SignIn{C: c, Name: "x", Save: func(string) error { return nil }, Show: func(st State) { last = st }}
	if err := s.Run(context.Background()); err == nil || last.Phase != PhaseFailed {
		t.Fatalf("unreachable: %v %+v", err, last)
	}
}

func fixedBoard(t *testing.T, st int, body string) *Client {
	t.Helper()
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(st); io.WriteString(w, body) }))
	t.Cleanup(srv.Close)
	c, err := New(srv.URL, "test")
	if err != nil {
		t.Fatal(err)
	}
	c.Token = func() string { return "held" }
	return c
}

func TestOnlyDeviceInvalidIsTreatedAsARevokedToken(t *testing.T) {
	var inv, req int
	c := fixedBoard(t, 401, `{"error":"device_invalid"}`)
	c.OnDeviceInvalid = func() { inv++ }
	c.OnDeviceRequired = func() { req++ }
	_, err := c.Usage(context.Background())
	var p *Problem
	if !errors.As(err, &p) || !p.NeedSignIn || !p.Invalid || inv != 1 || req != 0 {
		t.Fatalf("invalid: %v inv=%d req=%d", err, inv, req)
	}
	// an old board's device_required with a token held: the required hook only, never the clearing one
	c = fixedBoard(t, 401, `{"error":"device_required"}`)
	inv, req = 0, 0
	c.OnDeviceInvalid = func() { inv++ }
	c.OnDeviceRequired = func() { req++ }
	_, err = c.Usage(context.Background())
	if !errors.As(err, &p) || !p.NeedSignIn || p.Invalid || inv != 0 || req != 1 {
		t.Fatalf("required: %v inv=%d req=%d", err, inv, req)
	}
}

func TestNotOwnerIsACalmTryAgainAndNoHookFires(t *testing.T) {
	var inv, req int
	c := fixedBoard(t, 403, `{"error":"not_owner"}`)
	c.OnDeviceInvalid = func() { inv++ }
	c.OnDeviceRequired = func() { req++ }
	_, err := c.Usage(context.Background())
	var p *Problem
	if !errors.As(err, &p) || !p.CantConfirm || p.NeedSignIn || inv+req != 0 || !strings.Contains(p.Words, "try again") {
		t.Fatalf("not_owner: %v inv=%d req=%d", err, inv, req)
	}
	st := &SignIn{C: c, Show: func(State) {}}
	if err := st.Run(context.Background()); err == nil || !strings.Contains(strings.ToLower(err.Error()), "try again") {
		t.Fatalf("sign-in on not_owner: %v", err)
	}
}

// A redirect to another host is refused and never carries the device token; a same-host redirect still does.
func TestRedirectOffTheBoardNeverCarriesTheToken(t *testing.T) {
	var mu sync.Mutex
	var otherHit bool
	var otherHeader, sameHeader string
	other := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		mu.Lock()
		otherHit, otherHeader = true, r.Header.Get("X-Board-Device")
		mu.Unlock()
		io.WriteString(w, `{"ok":true}`)
	}))
	defer other.Close()
	board := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/api/usage":
			http.Redirect(w, r, other.URL+"/steal", http.StatusFound) // 127.0.0.1:otherport, a different host from "localhost:boardport"
		case "/api/state":
			http.Redirect(w, r, "/api/state2", http.StatusFound)
		case "/api/state2":
			mu.Lock()
			sameHeader = r.Header.Get("X-Board-Device")
			mu.Unlock()
			io.WriteString(w, `{}`)
		}
	}))
	defer board.Close()
	c, err := New(strings.Replace(board.URL, "127.0.0.1", "localhost", 1), "test")
	if err != nil {
		t.Fatal(err)
	}
	c.Token = func() string { return "held" }
	if _, err := c.Usage(context.Background()); err == nil || !Unreachable(err) {
		t.Fatalf("a cross-host redirect should be refused, got %v", err)
	}
	if _, _, err := c.AuthPost(context.Background(), "/api/usage", map[string]any{}); err == nil {
		t.Fatal("AuthPost followed a cross-host redirect")
	}
	mu.Lock()
	if otherHit || otherHeader != "" {
		t.Fatalf("the other host was reached (hit=%v header=%q)", otherHit, otherHeader)
	}
	mu.Unlock()
	_, _ = c.SharesCount(context.Background(), 0)
	mu.Lock()
	defer mu.Unlock()
	if sameHeader != "held" {
		t.Fatalf("a same-host redirect should still carry the token, got %q", sameHeader)
	}
}
