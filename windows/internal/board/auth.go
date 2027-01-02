package board

// The board's sign-in (docs/board.md "Sign-in enforcement and /api/auth/"), from this app's side:
//
//	POST /api/auth/status {id?}      mode, this device, bootstrap_code_needed, and the state of request id
//	POST /api/auth/enrol  {name, bootstrap_code?}  a short code to approve (or, for the first device, the token)
//	POST /api/auth/claim  {id}       the token, once, after approval
//	POST /api/auth/stepup {code}     the 6-digit authenticator code: 15 minutes of step-up for this device
//
// Every call carries X-Board-Device when a token is stored. With the board's sign-in off, none of this is reached.

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"strings"
	"time"
)

// authError is the "error" word of a JSON answer ("" when there is none).
func authError(data []byte) string {
	var m struct {
		Error string `json:"error"`
	}
	_ = json.Unmarshal(data, &m)
	return m.Error
}

// do is one call, with the step-up handling of sensitive routes: a 403 stepup_required asks for the 6-digit code
// (PromptStepUp), posts it to /api/auth/stepup and retries the call once. A 401 device_invalid tells OnDeviceInvalid
// (the token is revoked: the app drops it and opens its sign-in window); a 401 device_required tells OnDeviceRequired
// (no token was seen: a held token is kept). Both are returned as an error. A 403 not_owner is a calm "try again".
func (c *Client) do(ctx context.Context, method, path string, body []byte, limit int64) ([]byte, http.Header, error) {
	data, h, err := c.doOnce(ctx, method, path, body, limit)
	var p *Problem
	if !errors.As(err, &p) {
		return data, h, err
	}
	if p.Invalid && c.OnDeviceInvalid != nil {
		c.OnDeviceInvalid()
	} else if p.NeedSignIn && c.OnDeviceRequired != nil {
		c.OnDeviceRequired()
	}
	if !p.NeedStepUp || c.PromptStepUp == nil {
		return data, h, err
	}
	if serr := c.askStepUp(ctx); serr != nil {
		return nil, nil, serr
	}
	return c.doOnce(ctx, method, path, body, limit) // once: a second refusal is returned as it is
}

// askStepUp asks for the code up to three times (a wrong code asks again), then posts it.
func (c *Client) askStepUp(ctx context.Context) error {
	wrong := false
	for i := 0; i < 3; i++ {
		code, ok := c.PromptStepUp(ctx, wrong)
		code = strings.TrimSpace(code)
		if !ok || code == "" {
			return &Problem{Words: "Claude Control needs your authenticator code for this, and it was not given"}
		}
		st, ans, err := c.AuthPost(ctx, "/api/auth/stepup", map[string]any{"code": code})
		switch {
		case err != nil:
			return err
		case st/100 == 2:
			return nil
		case st == http.StatusTooManyRequests:
			return &Problem{Words: "Too many wrong codes: wait a few minutes and try again"}
		case st == http.StatusBadRequest && ans.Error == "bad_code":
			wrong = true
		default:
			return &Problem{Words: "Claude Control would not take the code (" + ans.Error + ")"}
		}
	}
	return &Problem{Words: "Three wrong codes: try again later"}
}

// Answer is the JSON an /api/auth/ call returns.
type Answer struct {
	OK                  bool     `json:"ok"`
	Error               string   `json:"error"`
	Mode                string   `json:"mode"`
	Device              string   `json:"device"`
	Name                string   `json:"name"`
	BootstrapCodeNeeded bool     `json:"bootstrap_code_needed"`
	ID                  string   `json:"id"`
	Code                string   `json:"code"`
	Bootstrap           bool     `json:"bootstrap"`
	Token               string   `json:"token"`
	RecoveryCodes       []string `json:"recovery_codes"`
	Request             string   `json:"request"` // status of the asked-about request: pending | approved | expired
}

// AuthPost posts a JSON body to an /api/auth/ route and returns the HTTP status and the parsed answer, whatever the
// status is (the sign-in flow needs the refusals' words). It does not trigger the sign-in or step-up handling.
func (c *Client) AuthPost(ctx context.Context, path string, body map[string]any) (int, Answer, error) {
	b, _ := json.Marshal(body)
	req, err := http.NewRequestWithContext(ctx, "POST", c.Base+path, bytes.NewReader(b))
	if err != nil {
		return 0, Answer{}, err
	}
	req.Header.Set("User-Agent", c.UA)
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("X-Board", "1")
	if c.Token != nil {
		if t := c.Token(); t != "" {
			req.Header.Set("X-Board-Device", t)
		}
	}
	resp, err := c.httpClient().Do(req)
	if err != nil {
		return 0, Answer{}, &Problem{Words: "no answer from " + c.host(), Unreachable: true, Err: err}
	}
	defer resp.Body.Close()
	data, _ := io.ReadAll(io.LimitReader(resp.Body, 64<<10))
	var a Answer
	_ = json.Unmarshal(data, &a)
	return resp.StatusCode, a, nil
}

// ---------------------------------------------------------------------------------------------- the sign-in flow

// Phase is where the sign-in window is.
type Phase string

const (
	PhaseAskCode  Phase = "ask-code" // first device: type the one-time code the server showed
	PhaseWaiting  Phase = "waiting"  // a short code is showing: approve it from a signed-in device
	PhaseRecovery Phase = "recovery" // first device: the ten recovery codes, shown once
	PhaseDone     Phase = "done"
	PhaseFailed   Phase = "failed"
)

// State is what the window shows.
type State struct {
	Phase    Phase
	Code     string   // the short code (waiting)
	Message  string   // a line of words for the person
	Recovery []string // recovery codes (PhaseRecovery)
}

// SignIn runs one sign-in: it is driven by callbacks so the window is only a view.
type SignIn struct {
	C         *Client
	Name      string                                   // this PC's name for the Devices list
	Save      func(token string) error                 // store the token (DPAPI)
	Show      func(State)                              // update the window
	AskCode   func(ctx context.Context) (string, bool) // first device: the server's bootstrap code; ok=false: closed
	Confirmed func(ctx context.Context) bool           // recovery codes seen and saved (the window's button)
	Poll      time.Duration                            // between status checks (2 s)
}

// Run does the sign-in. It returns nil when the token is stored (or the board's sign-in is off), else the reason.
// The token is held only in local variables, handed to Save, never logged.
func (s *SignIn) Run(ctx context.Context) error {
	if s.Poll <= 0 {
		s.Poll = 2 * time.Second
	}
	fail := func(msg string) error {
		s.Show(State{Phase: PhaseFailed, Message: msg})
		return errors.New(msg)
	}
	st, a, err := s.C.AuthPost(ctx, "/api/auth/status", map[string]any{})
	if err != nil {
		return fail("Claude Control cannot be reached.")
	}
	if st == http.StatusForbidden && a.Error == "not_owner" {
		return fail("Claude Control can't confirm you right now. Try again in a moment.")
	}
	if st == http.StatusForbidden && a.Error == "owner_only" {
		return fail("This PC is not signed in to Tailscale as the owner.")
	}
	if st/100 != 2 {
		return fail("Claude Control would not give its sign-in status.")
	}
	if a.Mode == "off" {
		s.Show(State{Phase: PhaseDone, Message: "Sign-in is off."})
		return nil
	}
	if a.BootstrapCodeNeeded { // no device has ever existed: the server's one-time code
		return s.bootstrap(ctx, fail)
	}
	st, a, err = s.C.AuthPost(ctx, "/api/auth/enrol", map[string]any{"name": s.Name})
	if err != nil {
		return fail("Claude Control cannot be reached.")
	}
	switch {
	case st == http.StatusTooManyRequests:
		return fail("Too many sign-in requests are waiting. Try again in a few minutes.")
	case st/100 != 2 || a.ID == "":
		return fail("Claude Control would not start a sign-in (" + a.Error + ").")
	}
	id := a.ID
	s.Show(State{Phase: PhaseWaiting, Code: a.Code, Message: "Approve this code from a device that is already signed in (Settings, Security, Devices and sign-in), or on the server: claude-control auth approve " + a.Code})
	for {
		select {
		case <-ctx.Done():
			return errors.New("sign-in cancelled")
		case <-time.After(s.Poll):
		}
		st, a, err = s.C.AuthPost(ctx, "/api/auth/status", map[string]any{"id": id})
		if err != nil {
			continue // a blip: keep waiting
		}
		switch a.Request {
		case "expired":
			return fail("The code expired before it was approved. Start again.")
		case "approved":
			st, a, err = s.C.AuthPost(ctx, "/api/auth/claim", map[string]any{"id": id})
			if err != nil {
				continue
			}
			if st/100 != 2 || a.Token == "" {
				if st == http.StatusConflict {
					continue
				}
				return fail("The approval could not be collected. Start again.")
			}
			if err := s.Save(a.Token); err != nil {
				return fail("The token could not be stored safely: " + err.Error())
			}
			s.Show(State{Phase: PhaseDone, Message: "This PC is signed in."})
			return nil
		}
	}
}

func (s *SignIn) bootstrap(ctx context.Context, fail func(string) error) error {
	msg := "No device has signed in yet. On the server run: claude-control auth bootstrap   and type the code it shows."
	for {
		s.Show(State{Phase: PhaseAskCode, Message: msg})
		code, ok := s.AskCode(ctx)
		code = strings.TrimSpace(code)
		if !ok {
			return errors.New("sign-in cancelled")
		}
		if code == "" {
			continue
		}
		st, a, err := s.C.AuthPost(ctx, "/api/auth/enrol", map[string]any{"name": s.Name, "bootstrap_code": code})
		if err != nil {
			return fail("Claude Control cannot be reached.")
		}
		switch {
		case st == http.StatusTooManyRequests:
			return fail("Too many wrong codes. Wait a few minutes, then run claude-control auth bootstrap again.")
		case st/100 == 2 && a.Token != "":
			if err := s.Save(a.Token); err != nil {
				return fail("The token could not be stored safely: " + err.Error())
			}
			if len(a.RecoveryCodes) > 0 {
				s.Show(State{Phase: PhaseRecovery, Recovery: a.RecoveryCodes, Message: "Keep these ten recovery codes somewhere safe. They are shown once."})
				if s.Confirmed != nil && !s.Confirmed(ctx) {
					return errors.New("sign-in cancelled") // the device IS signed in; only the window was closed
				}
			}
			s.Show(State{Phase: PhaseDone, Message: "This PC is signed in. Set up the authenticator in Claude Control: Settings, Security."})
			return nil
		case a.Error == "bad_bootstrap_code" || a.Error == "bootstrap_code_required":
			msg = "That code was not right. Run claude-control auth bootstrap again for a new one."
		default:
			return fail("Claude Control would not take the code (" + a.Error + ").")
		}
	}
}
