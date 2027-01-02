//go:build windows

package main

// Sign-in on this PC (docs/board.md "Sign-in enforcement and /api/auth/"), the Windows side: the DPAPI token store,
// the small sign-in window, the tray rows and the step-up prompt. The logic is in internal/board (SignIn, do's
// step-up retry) and internal/devtoken, both tested; this file only joins them to Wails. With the board's sign-in
// off none of it ever runs: no call gets a 401, no token is stored, the tray rows stay hidden.

import (
	"context"
	"log"
	"os"
	"path/filepath"
	"sync"
	"sync/atomic"
	"time"

	"github.com/wailsapp/wails/v3/pkg/application"
	"github.com/wailsapp/wails/v3/pkg/events"

	"claudecontrol/internal/board"
	"claudecontrol/internal/devtoken"
)

// authKit is the app's sign-in state.
type authKit struct {
	tokens *devtoken.Store

	win     *application.WebviewWindow // the sign-in window, created hidden at start
	ready   atomic.Bool
	mu      sync.Mutex // last state, to show again once the page is ready
	last    *authState
	session sync.Mutex // one sign-in or step-up prompt at a time

	in      chan string   // a typed code
	confirm chan struct{} // recovery codes saved
	retry   chan struct{}
	closed  chan struct{} // the window was closed or cancelled

	signing    atomic.Bool // a sign-in is running
	asked      atomic.Bool // the window has been opened once for this lack of a token (not again every poll)
	lastReload time.Time   // when onSigninPage last reloaded the view with the stored token
	needed     atomic.Bool // the board said device_required and no token is stored: the tray offers "Sign in…"
}

func newAuthKit(dataDir, origin string) *authKit {
	k := &authKit{
		tokens:  &devtoken.Store{Path: filepath.Join(dataDir, "device.dpapi.json"), P: devtoken.DPAPI{}},
		in:      make(chan string, 1),
		confirm: make(chan struct{}, 1),
		retry:   make(chan struct{}, 1),
		closed:  make(chan struct{}, 1),
	}
	if _, err := k.tokens.Load(origin); err == nil {
		log.Printf("sign-in: a device token is stored")
	}
	return k
}

func drain[T any](c chan T) {
	for {
		select {
		case <-c:
		default:
			return
		}
	}
}

// wireAuth connects the client's hooks. Called before anything polls.
func (c *ccw) wireAuth(dataDir string) {
	c.auth = newAuthKit(dataDir, c.origin)
	c.client.Token = c.auth.tokens.Token
	c.client.OnDeviceRequired = c.deviceRequired
	c.client.OnDeviceInvalid = c.deviceInvalid
	c.client.PromptStepUp = c.promptStepUp
}

// startScript is what Wails registers, once, to run as every document of the window starts. It never holds the token:
// a registered script cannot be taken back, so one that did would put the cookie in again after a sign-out.
func (c *ccw) startScript() string { return pageJS(c.origin, version) }

// pageScript is run in each page once it has loaded: the page script again (it does nothing twice), then the device
// cookie for the view, with the token as it is now. While a sign-out's cookie is still owed nothing is put in.
func (c *ccw) pageScript() string {
	js := pageJS(c.origin, version)
	if c.auth != nil && !owes(c.debt(), c.origin) {
		if t := c.auth.tokens.Token(); t != "" {
			js += "\n" + cookieJS(c.origin, t)
		}
	}
	return js
}

// debt is the address whose sign-in cookie the window still holds after a sign-out ("" when none).
func (c *ccw) debt() string {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.st.SignOutDebt
}

func (c *ccw) setDebt(change func(string) string) {
	c.mu.Lock()
	was := c.st.SignOutDebt
	now := change(was)
	c.st.SignOutDebt = now
	c.mu.Unlock()
	if now != was {
		c.save()
		c.refreshMenus() // the app's own page says what is still owed
	}
}

// load opens one of the server's addresses in the main window. While a sign-out's cookie is owed there, the load is
// marked, and the page script removes the cookie before anything shows (windowplan.go).
func (c *ccw) load(u string) { c.win.SetURL(loadURL(u, c.origin, c.debt())) }

// payDebt asks a page that has just loaded to remove the owed cookie. It is the second way, for a page of the server
// that came up without load() (a pop-out window, a page mended after an error).
func (c *ccw) payDebt(run func(string)) {
	if owes(c.debt(), c.origin) {
		run(signOutNowJS(c.origin))
	}
}

// createAuthWindow makes the (hidden) sign-in window. It must be called with the app built, before Run.
func (c *ccw) createAuthWindow() {
	k := c.auth
	k.win = c.app.Window.NewWithOptions(application.WebviewWindowOptions{
		Name:             authWindowName,
		Title:            "Sign in to Claude Control",
		Width:            460,
		Height:           520,
		MinWidth:         380,
		MinHeight:        420,
		HTML:             authHTML(version),
		JS:               authReadyJS,
		Hidden:           true,
		BackgroundColour: application.NewRGB(7, 9, 15),
		InitialPosition:  application.WindowCentered,
		Windows:          application.WindowsWindow{Theme: application.SystemDefault},
	})
	k.win.RegisterHook(events.Common.WindowClosing, func(ev *application.WindowEvent) {
		if c.quitting.Load() {
			return
		}
		ev.Cancel()
		k.win.Hide()
		select {
		case k.closed <- struct{}{}:
		default:
		}
	})
	k.win.OnWindowEvent(events.Common.WindowRuntimeReady, func(*application.WindowEvent) {
		k.ready.Store(true)
		k.mu.Lock()
		s := k.last
		k.mu.Unlock()
		if s != nil {
			k.win.ExecJS(authStateJS(*s))
		}
	})
}

// authShow shows a state in the sign-in window and brings the window up.
func (c *ccw) authShow(s authState) {
	k := c.auth
	if k == nil || k.win == nil {
		return
	}
	k.mu.Lock()
	k.last = &s
	k.mu.Unlock()
	if k.ready.Load() {
		k.win.ExecJS(authStateJS(s))
	}
	k.win.Show()
	k.win.Focus()
}

func (c *ccw) authHide() {
	if c.auth != nil && c.auth.win != nil {
		c.auth.win.Hide()
	}
}

// authMessage routes the sign-in window's messages (called from c.message).
func (c *ccw) authFromWindow(kind, text string) {
	k := c.auth
	if k == nil {
		return
	}
	send := func(ch chan struct{}) {
		select {
		case ch <- struct{}{}:
		default:
		}
	}
	switch kind {
	case "code":
		select {
		case k.in <- text:
		default:
		}
	case "confirm":
		send(k.confirm)
	case "retry":
		send(k.retry)
	case "cancel":
		k.win.Hide()
		send(k.closed)
	}
}

// deviceInvalid is the client's hook for 401 device_invalid: the board saw this PC's token and refused it (revoked,
// unknown or bad), so it is dropped, the tray offers "Sign in…", and the window opens once. Only this clears a token.
func (c *ccw) deviceInvalid() {
	k := c.auth
	if k.tokens.Token() != "" {
		log.Printf("sign-in: the board no longer accepts this PC's device token; removed it")
		_ = k.tokens.Clear()
		c.expireViewCookie()
		k.asked.Store(false)
	}
	c.deviceRequired()
}

// deviceRequired is the client's hook for 401 device_required (the board saw no token). A token that IS held is kept (an
// old board answers this for a bad token too, and a transient fault must never sign the PC out): the tray offers
// "Sign in…" and the window opens once.
func (c *ccw) deviceRequired() {
	k := c.auth
	k.needed.Store(true)
	c.refreshMenus()
	if k.asked.CompareAndSwap(false, true) {
		c.startSignIn()
	}
}

// startSignIn runs the sign-in (idempotent: while one runs it only raises the window).
func (c *ccw) startSignIn() {
	k := c.auth
	if !k.signing.CompareAndSwap(false, true) {
		k.win.Show()
		return
	}
	go func() {
		defer k.signing.Store(false)
		k.session.Lock()
		defer k.session.Unlock()
		name, _ := os.Hostname()
		if name == "" {
			name = "Windows PC"
		}
		for {
			ctx, cancel := context.WithCancel(context.Background())
			stop := make(chan struct{})
			go func() { // closing the window cancels
				select {
				case <-k.closed:
					cancel()
				case <-stop:
				}
			}()
			drain(k.in)
			drain(k.confirm)
			drain(k.retry)
			drain(k.closed)
			wait := func(ctx context.Context) (string, bool) {
				select {
				case v := <-k.in:
					return v, true
				case <-ctx.Done():
					return "", false
				}
			}
			s := &board.SignIn{C: c.client, Name: name,
				Save:    func(tok string) error { return k.tokens.Save(c.origin, tok) },
				Show:    func(st board.State) { c.authShow(authStateOf(st)) },
				AskCode: wait,
				Confirmed: func(ctx context.Context) bool {
					select {
					case <-k.confirm:
						return true
					case <-ctx.Done():
						return false
					}
				},
			}
			err := s.Run(ctx)
			cancelled := ctx.Err() != nil // the window's Cancel or close (it already reported itself)
			close(stop)
			cancel()
			if err == nil {
				c.signedIn()
				time.AfterFunc(2*time.Second, c.authHide)
				return
			}
			if k.tokens.Token() != "" { // saved, then the window was closed at the recovery codes
				c.signedIn()
				return
			}
			log.Printf("sign-in: %v", err)
			if cancelled {
				return
			}
			select { // a failure stays on screen until "Try again" or Cancel
			case <-k.retry:
				continue
			case <-k.closed:
				return
			}
		}
	}()
}

// onSigninPage is the view reaching the board's /signin page (the page script told us). With a token stored the
// first answer is "the view just lacked the cookie": put it in and load the board again. If that does
// not help within half a minute the token is no good: drop it and sign in.
func (c *ccw) onSigninPage() {
	k := c.auth
	if k.tokens.Token() != "" && time.Since(k.lastReload) > 30*time.Second {
		k.lastReload = time.Now()
		c.win.ExecJS(putCookieJS(c.origin, k.tokens.Token())) // first, or the load below comes straight back here
		c.load(c.origin + "/")
		return
	}
	if k.tokens.Token() != "" {
		_ = k.tokens.Clear()
		c.expireViewCookie()
	}
	k.needed.Store(true)
	c.refreshMenus()
	c.startSignIn()
}

// signedIn follows a stored token: tray rows, the view's cookie, an early poll.
func (c *ccw) signedIn() {
	k := c.auth
	k.needed.Store(false)
	k.asked.Store(false)
	c.refreshMenus()
	c.setDebt(func(d string) string { return debtAfterSignIn(d, c.origin) }) // the new sign-in must not be signed out
	c.mu.Lock()
	c.held, c.stay = false, "" // signing in was asked for: go on to Claude Control
	c.mu.Unlock()
	// the page script puts the cookie in as the page loads; a page with unsent typing is asked about first
	if p := goPlan(c.boardShown.Load(), c.draft.Load(), c.downPolls.Load()); p.Do == goLoad && (!p.Ask || c.mayLeave()) {
		c.load(c.origin + "/")
	}
	c.kick()
}

// signOut deletes the token, and the view's cookie as soon as a page of the server can do it. The board is not told:
// revoking the device is done in Settings > Security > Devices and sign-in, which needs a step-up.
func (c *ccw) signOut() {
	k := c.auth
	if err := k.tokens.Clear(); err != nil {
		log.Printf("sign-out: %v", err)
	}
	k.asked.Store(true) // signing out is on purpose: do not pop the window up by itself
	c.expireViewCookie()
	c.refreshMenus()
	c.kick()
}

// expireViewCookie removes the view's cookie. Only script on a page of the server can, so the cookie is first written
// down as owed (in the settings file: the server may be asleep, and the app may be restarted before it is back).
// Every window that may be on such a page is then asked; the one that does it says so, and only that clears the debt
// (message: cookiePaid). With none, the next load of the server's page pays it before the page shows (load).
func (c *ccw) expireViewCookie() {
	c.setDebt(func(was string) string {
		if was != "" && !owes(was, c.origin) {
			log.Printf("sign-out: the cookie for %s was never removed (that address has not been opened since); now tracking %s", hostOnly(was), hostOnly(c.origin))
		}
		return c.origin
	})
	js := signOutNowJS(c.origin)
	if c.win != nil && c.boardShown.Load() {
		c.win.ExecJS(js)
	}
	for _, d := range c.detList() {
		if d.win != nil {
			d.win.ExecJS(js)
		}
	}
}

// promptStepUp asks for the 6-digit code in the sign-in window. ok=false: cancelled.
func (c *ccw) promptStepUp(ctx context.Context, wrong bool) (string, bool) {
	k := c.auth
	k.session.Lock()
	defer k.session.Unlock()
	drain(k.in)
	drain(k.closed)
	msg := "Claude Control wants your authenticator code for this. Type the 6-digit code from your authenticator app."
	if wrong {
		msg = "That code was not right. Type the current 6-digit code."
	}
	c.authShow(authState{Phase: phaseStepUp, Message: msg})
	defer c.authHide()
	select {
	case code := <-k.in:
		return code, true
	case <-k.closed:
		return "", false
	case <-ctx.Done():
		return "", false
	case <-time.After(3 * time.Minute):
		return "", false
	}
}
