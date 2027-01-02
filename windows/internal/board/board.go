// Package board is the app's HTTP side: the owner-only calls it makes to Claude Control on the server, through
// tailscale serve (Tailscale says who is asking; the app holds no secret).
//
//	GET  /api/usage                  the limits (board_usage.py), once a minute
//	GET  /api/state                  only for the "Shared with you" count, every few minutes
//	GET  /api/windows/latest.json    the newest published build (board_windows.py)
//	GET  /api/windows/ClaudeControl.exe
//	GET  /api/control/apps/wake      what Wake-on-LAN needs (board_wake.py, 0.148.0)
//	POST /api/control/apps/report    what is installed on this PC (board_apps.py, 0.50.0)
package board

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"strings"
	"sync"
	"time"

	"claudecontrol/internal/report"
	"claudecontrol/internal/update"
	"claudecontrol/internal/usage"
	"claudecontrol/internal/wake"
)

// Client talks to one board.
type Client struct {
	Base string // scheme://host[:port], no path
	UA   string
	HTTP *http.Client

	once   sync.Once
	hc     *http.Client // HTTP with the redirect rule, built once
	hcLong *http.Client // the same without a timeout, for downloads

	// Sign-in (auth.go). All optional: with none set, nothing about the calls changes.
	Token            func() string                                        // this PC's device token ("" when none); sent as X-Board-Device
	OnDeviceRequired func()                                               // the board answered 401 device_required (no token seen; a held token is NOT proven bad)
	OnDeviceInvalid  func()                                               // the board answered 401 device_invalid: the token we sent is revoked, unknown or bad
	PromptStepUp     func(ctx context.Context, wrong bool) (string, bool) // ask for the 6-digit code; ok=false: cancelled
}

// New makes a client for a board address (anything NormaliseBase accepts).
func New(addr, version string) (*Client, error) {
	base, err := NormaliseBase(addr)
	if err != nil {
		return nil, err
	}
	return &Client{Base: base, UA: "ClaudeControlWindows/" + version + " (Windows)", HTTP: &http.Client{Timeout: 20 * time.Second}}, nil
}

// NormaliseBase turns what someone typed into scheme://host[:port]: https is assumed, a path is dropped.
func NormaliseBase(addr string) (string, error) {
	a := strings.TrimSpace(addr)
	if a == "" {
		return "", errors.New("no Claude Control address")
	}
	if !strings.Contains(a, "://") {
		a = "https://" + a
	}
	u, err := url.Parse(a)
	if err != nil || u.Host == "" || (u.Scheme != "https" && u.Scheme != "http") || u.User != nil {
		return "", fmt.Errorf("%q is not a Claude Control address (https://<name>)", addr)
	}
	// as a page's location.origin has it: lower case, no default port (the page script compares the two)
	host := strings.ToLower(u.Host)
	if (u.Scheme == "https" && strings.HasSuffix(host, ":443")) || (u.Scheme == "http" && strings.HasSuffix(host, ":80")) {
		host = host[:strings.LastIndex(host, ":")]
	}
	return u.Scheme + "://" + host, nil
}

// Problem is an error worded for the tray. Unreachable: no HTTP answer at all (as opposed to the board refusing).
type Problem struct {
	Words       string
	Unreachable bool
	NeedSignIn  bool // 401 device_required or device_invalid: this PC needs to sign in
	Invalid     bool // 401 device_invalid: a token WAS presented and the board refused it (only this clears it)
	CantConfirm bool // 403 not_owner: the board could not confirm the owner just now; keep the token, try again
	NeedStepUp  bool // 403 stepup_required: the 6-digit code is wanted (do asks for it)

	Status int   // the HTTP status, 0 when there was no answer
	Err    error // what went wrong underneath, for the log and for sorting (internal/conn); never in Words
}

// ErrRedirect is a redirect to another host, which is refused: a network's own sign-in page, usually.
var ErrRedirect = errors.New("refusing a redirect to another host")

// Unreachable says whether err means the board could not be reached at all.
func Unreachable(err error) bool {
	var p *Problem
	return errors.As(err, &p) && p.Unreachable
}

func (p *Problem) Error() string { return p.Words }

func (p *Problem) Unwrap() error { return p.Err }

// httpClient is c.HTTP with a redirect rule: a redirect to another host is refused, so the device token header (set
// by hand on the first request) is never sent anywhere but the board. Same-host redirects are followed as usual.
func (c *Client) httpClient() *http.Client {
	c.once.Do(func() {
		c.hc = c.redirectRule()
		lc := *c.hc
		lc.Timeout = 0
		c.hcLong = &lc
	})
	return c.hc
}

func (c *Client) redirectRule() *http.Client {
	cp := *c.HTTP
	prev := cp.CheckRedirect
	cp.CheckRedirect = func(req *http.Request, via []*http.Request) error {
		if len(via) > 0 && !strings.EqualFold(req.URL.Host, via[0].URL.Host) {
			return ErrRedirect
		}
		if prev != nil {
			return prev(req, via)
		}
		if len(via) >= 10 {
			return errors.New("stopped after 10 redirects")
		}
		return nil
	}
	return &cp
}

func (c *Client) host() string {
	if u, err := url.Parse(c.Base); err == nil {
		return u.Hostname()
	}
	return c.Base
}

func (c *Client) doOnce(ctx context.Context, method, path string, body []byte, limit int64) ([]byte, http.Header, error) {
	var rd io.Reader
	if body != nil {
		rd = bytes.NewReader(body)
	}
	req, err := http.NewRequestWithContext(ctx, method, c.Base+path, rd)
	if err != nil {
		return nil, nil, err
	}
	req.Header.Set("User-Agent", c.UA)
	if c.Token != nil {
		if t := c.Token(); t != "" {
			req.Header.Set("X-Board-Device", t)
		}
	}
	if body != nil {
		req.Header.Set("Content-Type", "application/json")
		req.Header.Set("X-Board", "1") // the board's same-origin rule for a POST (board_control.same_origin)
	}
	hc := c.httpClient()
	if limit > 1<<20 && hc.Timeout != 0 { // a download: bounded by ctx, not by the 20 s a reading may take
		hc = c.hcLong
	}
	resp, err := hc.Do(req)
	if err != nil {
		var ne net.Error
		if errors.As(err, &ne) && ne.Timeout() {
			return nil, nil, &Problem{Words: "no answer from " + c.host() + " (timed out)", Unreachable: true, Err: err}
		}
		return nil, nil, &Problem{Words: "no answer from " + c.host(), Unreachable: true, Err: err}
	}
	defer resp.Body.Close()
	data, err := io.ReadAll(io.LimitReader(resp.Body, limit+1))
	if err != nil {
		return nil, nil, &Problem{Words: "Claude Control's answer was cut off", Status: resp.StatusCode, Err: err}
	}
	if int64(len(data)) > limit {
		return nil, nil, &Problem{Words: "Claude Control's answer is larger than expected"}
	}
	switch {
	case resp.StatusCode == http.StatusUnauthorized && authError(data) == "device_invalid":
		return nil, nil, &Problem{Words: "Claude Control no longer accepts this PC's sign-in", NeedSignIn: true, Invalid: true, Status: resp.StatusCode}
	case resp.StatusCode == http.StatusUnauthorized && authError(data) == "device_required":
		return nil, nil, &Problem{Words: "Claude Control needs this PC to sign in", NeedSignIn: true, Status: resp.StatusCode}
	case resp.StatusCode == http.StatusForbidden && authError(data) == "not_owner":
		return nil, nil, &Problem{Words: "Claude Control can't confirm you right now, try again in a moment", CantConfirm: true, Status: resp.StatusCode}
	case resp.StatusCode == http.StatusForbidden && authError(data) == "stepup_required":
		return nil, nil, &Problem{Words: "Claude Control wants your authenticator code for this", NeedStepUp: true, Status: resp.StatusCode}
	case resp.StatusCode == http.StatusForbidden:
		return nil, nil, &Problem{Words: "Claude Control does not see this PC as its owner (is Tailscale signed in?)", Status: resp.StatusCode}
	case resp.StatusCode == http.StatusNotFound:
		return nil, resp.Header, &Problem{Words: "Claude Control does not have " + path, Status: resp.StatusCode}
	case resp.StatusCode/100 != 2:
		return nil, nil, &Problem{Words: fmt.Sprintf("Claude Control answered %d", resp.StatusCode), Status: resp.StatusCode}
	}
	return data, resp.Header, nil
}

// Usage reads the limits.
func (c *Client) Usage(ctx context.Context) (usage.Reading, error) {
	b, _, err := c.do(ctx, "GET", "/api/usage", nil, 1<<20)
	if err != nil {
		return usage.Reading{}, err
	}
	return usage.Parse(b)
}

// SharesCount is the "Shared with you" count since seen (-1: not known yet).
func (c *Client) SharesCount(ctx context.Context, seen float64) (int, error) {
	b, _, err := c.do(ctx, "GET", "/api/state", nil, 16<<20)
	if err != nil {
		return -1, err
	}
	return usage.SharesCount(b, seen)
}

// WakeInfo reads what is needed to wake the server (owner only; a board before 0.148.0 answers 404).
func (c *Client) WakeInfo(ctx context.Context) (wake.Info, error) {
	b, _, err := c.do(ctx, "GET", "/api/control/apps/wake", nil, 64<<10)
	if err != nil {
		return wake.Info{}, err
	}
	return wake.Parse(b)
}

// Latest reads the newest published build's details.
func (c *Client) Latest(ctx context.Context) (update.Latest, error) {
	b, _, err := c.do(ctx, "GET", "/api/windows/latest.json", nil, 64<<10)
	if err != nil {
		return update.Latest{}, err
	}
	return update.ParseLatest(b)
}

// Download fetches the build latest.json describes and checks it (size, SHA-256, a Windows program).
func (c *Client) Download(ctx context.Context, l update.Latest) ([]byte, error) {
	b, _, err := c.do(ctx, "GET", update.ExePath, nil, update.MaxSize)
	if err != nil {
		return nil, err
	}
	if err := update.Verify(b, l); err != nil {
		return nil, err
	}
	return b, nil
}

// Report sends one report. A board without the endpoint (before 0.50.0) answers 404: that is reported as such and
// the app carries on.
func (c *Client) Report(ctx context.Context, r report.Report) error {
	body, _ := json.Marshal(r)
	_, _, err := c.do(ctx, "POST", "/api/control/apps/report", body, 64<<10)
	return err
}
