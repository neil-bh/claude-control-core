//go:build windows

// What the main window is on: Claude Control's own page, or the launcher (launcher.go) while that cannot be shown.
package main

import (
	"log"
	"net"
	"net/url"
	"strings"
	"time"

	"claudecontrol/internal/conn"
	"claudecontrol/internal/install"
	"claudecontrol/internal/settings"
)

func (c *ccw) host() string {
	if u, err := url.Parse(c.origin); err == nil && u.Host != "" {
		return u.Host
	}
	return c.origin
}

// name is what to call the server.
func (c *ccw) name() string {
	c.mu.Lock()
	told := c.wakeInfo.Name
	c.mu.Unlock()
	return conn.Name(told, c.host())
}

// noAddress says whether the address is still the placeholder.
func (c *ccw) noAddress() bool { return c.origin == settings.DefaultBoard }

func (c *ccw) startView() conn.View {
	if c.noAddress() {
		return conn.Unset()
	}
	return conn.Start(c.name())
}

// sort turns an answer into a state, with this PC's network as it is now.
func (c *ccw) sort(err error) conn.View { return conn.Sort(err, c.name(), c.host(), netNow()) }

func netNow() conn.Net {
	var up []net.Addr
	cards, _ := net.Interfaces()
	for _, i := range cards {
		if i.Flags&net.FlagUp == 0 || i.Flags&net.FlagLoopback != 0 {
			continue
		}
		if a, err := i.Addrs(); err == nil {
			up = append(up, a...)
		}
	}
	return conn.Facts(up)
}

// screenNow is what the launcher should say.
func (c *ccw) screenNow() screen {
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.wakeScr != nil {
		s := *c.wakeScr
		s.Detail = c.connErr
		return s
	}
	return connScreen(c.conn, time.Until(c.retryAt), c.connErr)
}

// launcherPage is the launcher as a whole page, already showing what it should.
func (c *ccw) launcherPage() string {
	i := launcherInfo{Origin: c.origin, Version: version, Publisher: install.Publisher, Program: selfPath(), Settings: c.setPath}
	if commit != "" {
		i.Version += " (" + commit + ")"
	}
	if logFile != nil {
		i.Log = logFile.Name()
	}
	if !c.installed {
		i.Program += " (not the installed copy)"
	}
	return launcherHTML(i, c.screenNow())
}

// aboutNow is "Settings on this PC" as it stands.
func (c *ccw) aboutNow() aboutState {
	atStart := startWithWindows()
	a := aboutState{SignedIn: c.auth != nil && c.auth.tokens.Token() != ""}
	c.mu.Lock()
	defer c.mu.Unlock()
	a.Note = signOutNote(c.st.SignOutDebt, c.origin)
	a.Apps = aboutApps(c.launch[:])
	a.Rows = aboutRows(c.st.NeedAlerts, c.st.UsageAlerts, atStart, c.st.CloseToTray, c.st.WallOnTop)
	if a.Open = c.stay; a.Open == "" && c.held {
		a.Open = "set"
	}
	return a
}

// paint and refreshMenus ask uiLoop to redraw; asking twice draws once. One goroutine does all of it, so an older state
// can never land on top of a newer one.
func (c *ccw) paint()        { nudge(c.paintNow) }
func (c *ccw) refreshMenus() { nudge(c.menuNow) }

func nudge(ch chan struct{}) {
	select {
	case ch <- struct{}{}:
	default:
	}
}

func (c *ccw) uiLoop() {
	for {
		select {
		case <-c.paintNow:
			if !c.boardShown.Load() {
				c.win.ExecJS(showJS(c.screenNow()) + ";" + aboutJS(c.aboutNow()))
			}
		case <-c.menuNow:
			c.drawMenus()
			if !c.boardShown.Load() { // a switch on the app's own page follows the setting too
				c.win.ExecJS(aboutJS(c.aboutNow()))
			}
		}
	}
}

// showLauncher puts the launcher in the window, if it is not there. The page asks for its screen once it has loaded.
func (c *ccw) showLauncher() {
	if c.boardShown.CompareAndSwap(true, false) {
		c.failures.Store(0)
		c.draft.Store(false)
		c.win.SetURL(launcherURL)
		return
	}
	c.paint()
}

// back is the address to return to. It is only ever one on the configured origin: see returnAddress.
func (c *ccw) back() string {
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.ret == "" {
		return c.origin + "/"
	}
	return c.ret
}

// showBoard puts Claude Control in the window, where it was. deliberate: the person asked for it with a click. Anything
// else (a look that went well, a wake that worked) leaves About and help… up: it is checked here, under the lock, so a
// look that was already on its way cannot take the page away just after it was asked for.
func (c *ccw) showBoard(deliberate bool) {
	c.mu.Lock()
	if !mayShowBoard(c.stay, deliberate) {
		c.mu.Unlock()
		c.paint()
		return
	}
	c.wakeScr, c.held, c.stay = nil, false, ""
	c.mu.Unlock()
	if !c.boardShown.CompareAndSwap(false, true) {
		return
	}
	c.downPolls.Store(0) // a look that was already under way may still say it is down: that is one miss, not two
	c.load(c.back())
	if c.installed {
		install.CleanOld(c.env.Dir()) // this build works: the copy it replaced can go
	}
}

// goTo opens one of Claude Control's own addresses, now or as soon as it can be shown. It may wait for an answer
// (mayLeave), so it is never called on the UI thread.
func (c *ccw) goTo(path string) {
	c.show()
	p := goPlan(c.boardShown.Load(), c.draft.Load(), c.downPolls.Load())
	if p.Ask && !c.mayLeave() {
		return
	}
	c.mu.Lock()
	c.ret = c.origin + path
	c.mu.Unlock()
	switch p.Do {
	case goLoad:
		c.load(c.origin + path)
	case goQueue:
		c.leaveLauncher()
	}
}

// leaveLauncher is a click that wants Claude Control while the app's own page is up: let go of the page and look at
// the server now. The look puts Claude Control in the window if it can be shown, and says what is wrong if not.
func (c *ccw) leaveLauncher() {
	c.mu.Lock()
	c.held, c.stay = false, ""
	c.mu.Unlock()
	c.kick()
}

// openMenuPage opens a page of Claude Control's own menu. When it cannot be shown the launcher comes up instead, and
// stays up: it says what is wrong, and has the address and the settings that need no server.
func (c *ccw) openMenuPage(id string) {
	c.show()
	c.mu.Lock()
	up := c.conn.State == conn.Connected
	c.mu.Unlock()
	switch {
	case up && c.boardShown.Load():
		c.win.ExecJS(menuPageJS(id, true))
	case up: // on its way back to the window
		c.mu.Lock()
		c.menuPage, c.ret, c.held, c.stay = id, c.origin+"/", false, ""
		c.mu.Unlock()
		c.kick()
	case c.mayLeave():
		c.mu.Lock()
		c.held, c.stay = true, ""
		c.mu.Unlock()
		c.showLauncher()
	}
}

// openAbout is "About and help…": the app's own page with both folds open, whatever the server is doing. It stays
// until Open Claude Control is pressed there or in the tray menu.
func (c *ccw) openAbout() {
	c.show()
	if !c.mayLeave() {
		return
	}
	c.mu.Lock()
	c.stay = "all"
	c.mu.Unlock()
	c.showLauncher()
}

// menuFromOverview is for a page with no menu of its own: go to the Overview, and open it there (menuLoaded).
func (c *ccw) menuFromOverview(id string) {
	if !c.mayLeave() {
		return
	}
	c.mu.Lock()
	c.menuPage = id
	c.mu.Unlock()
	c.load(c.origin + "/")
}

// menuLoaded runs as each page of Claude Control starts to load.
func (c *ccw) menuLoaded() {
	c.mu.Lock()
	id, queued := c.menuPage, c.queued
	c.menuPage, c.queued = "", ""
	c.mu.Unlock()
	if id != "" {
		c.win.ExecJS(menuPageJS(id, false))
	}
	if queued == "files" {
		c.filesOpened()
	}
}

// mayLeave asks first when the page in the window has unsent typing. It waits for the answer: not for the main thread.
func (c *ccw) mayLeave() bool {
	return !c.boardShown.Load() || !c.draft.Load() || messageBox(LeaveTypingText, BoardChangeFlags) == IDOK
}

// retry is "Try now".
func (c *ccw) retry() {
	if c.waking.Load() {
		nudge(c.wakeLook)
		return
	}
	c.mu.Lock()
	c.wakeScr, c.held, c.stay = nil, false, ""
	c.mu.Unlock()
	c.kick()
}

// reload is F5. The launcher's first page has no address to load again, so there it means try now.
func (c *ccw) reload() {
	if c.boardShown.Load() {
		c.win.Reload()
	} else {
		c.retry()
	}
}

// launcherMessage handles what the launcher posts; anything else, from anywhere else, is left alone.
func (c *ccw) launcherMessage(msg, window, origin, top string) bool {
	act, ok := strings.CutPrefix(msg, "ccw:")
	if !ok {
		return false
	}
	addr, isAddr := strings.CutPrefix(act, "address:")
	do, isDo := strings.CutPrefix(act, "do:")
	switch {
	case isDo && aboutDoes(do):
	case act == "launcher", act == "retry", act == "wake", act == "wake:stop", act == "login", isAddr:
	default:
		return false
	}
	if window != "main" || !fromLauncher(origin, top) {
		log.Printf("ignored %q from another page", strings.SplitN(act, ":", 2)[0])
		return true
	}
	if isDo {
		go c.trayDo(do)
		return true
	}
	switch act {
	case "launcher":
		if c.boardShown.Load() { // the Back button, or a page brought back after a crash: go on to Claude Control
			c.load(c.back())
		} else {
			c.paint()
		}
	case "retry":
		c.retry()
	case "wake":
		go c.wakeServer()
	case "wake:stop":
		c.stopWaiting()
	case "login":
		c.startSignIn()
	default:
		go c.proposeBoard(addr, func(answer string) {
			switch answer {
			case "ok":
				answer = "That is the address in use."
			case "asked":
				answer = ""
			case "already asking":
				answer = "Answer the box that is already open."
			}
			c.win.ExecJS("window.ccwAddress&&window.ccwAddress(" + jsString(answer) + ")")
		})
	}
	return true
}
