//go:build windows

// The main window: showing it, saving its place, opening board views, and the messages its page sends.
package main

import (
	"log"
	"os"
	"os/exec"
	"strconv"
	"strings"
	"time"

	"github.com/wailsapp/wails/v3/pkg/application"

	"claudecontrol/internal/install"
	"claudecontrol/internal/settings"
	"claudecontrol/internal/usage"
)

// workAreas are the screens' work areas now, in the units window positions use.
func (c *ccw) workAreas() []settings.Rect {
	var out []settings.Rect
	for _, s := range c.screens() {
		out = append(out, s.Area)
	}
	return out
}

func (c *ccw) saveWindow() {
	if c.win == nil {
		return
	}
	w := &settings.Window{Maximised: c.win.IsMaximised()}
	if !w.Maximised && !c.win.IsMinimised() {
		w.X, w.Y = c.win.Position()
		w.W, w.H = c.win.Size()
	} else if old := c.st.Window; old != nil {
		w.X, w.Y, w.W, w.H = old.X, old.Y, old.W, old.H // keep the normal size under a maximised window
	}
	if !w.Sane() && !w.Maximised {
		return
	}
	c.mu.Lock()
	c.st.Window = w
	c.mu.Unlock()
	c.save()
}

func (c *ccw) show() {
	if c.win == nil {
		return
	}
	select { // a good moment to see whether anything was installed since
	case c.lookNow <- struct{}{}:
	default:
	}
	// a monitor may have gone while it was hidden: bring it back where it can be seen
	if !c.win.IsVisible() && !c.win.IsMaximised() {
		x, y := c.win.Position()
		w, h := c.win.Size()
		if !(&settings.Window{X: x, Y: y, W: w, H: h}).OnScreen(c.workAreas()) {
			log.Printf("window: %d,%d %dx%d is off every screen: centring it", x, y, w, h)
			c.win.Center()
		}
	}
	c.win.Show()
	if c.maxOnShow.CompareAndSwap(true, false) {
		c.win.Maximise()
	}
	if c.win.IsMinimised() {
		c.win.UnMinimise()
	}
	c.win.Focus()
}

// openSession shows the window on one project's own page of the board (/?p=<id>).
func (c *ccw) openSession(project string) {
	c.show()
	if c.boardShown.Load() {
		c.win.SetURL(c.origin + usage.SessionPath(project))
	}
}

func (c *ccw) openUsage() {
	c.show()
	if !c.boardShown.Load() {
		return // the launcher says why; the board (and this) follows once it answers
	}
	c.win.SetURL(c.origin + "/#usage")
}

func (c *ccw) openShares() {
	c.show()
	if !c.boardShown.Load() {
		return
	}
	c.win.ExecJS(`(function(){var b=document.getElementById('sharesbtn');if(b)b.click()})()`)
	c.mu.Lock()
	c.st.SharesSeen = float64(time.Now().Unix())
	c.state.Shares = 0
	st := c.state
	c.mu.Unlock()
	c.save()
	c.refreshTray(st)
}

// secondInstance: another launch (the Start menu, a toast, or a newly installed copy) brings this one forward, or,
// when a newer copy was just installed over this one (-upgraded), hands over to it.
func (c *ccw) secondInstance(d application.SecondInstanceData) {
	args := d.Args
	if len(args) > 0 && !strings.HasPrefix(args[0], "-") {
		args = args[1:]
	}
	a := install.ParseArgs(args)
	if a.Upgraded && c.env.Valid() && !a.Force {
		// an older download put itself in place (builds before 1.1.0 did not check): keep this one
		if nv := fileVersion(c.env.Exe()); install.Downgrade(version, nv) {
			log.Printf("an older copy (%s) was installed over %s: putting %s back", nv, version, version)
			if err := keepNewer(c.env); err != nil {
				log.Printf("could not put %s back: %v", version, err)
			} else {
				go registerInstalled(c.env, version) // the older copy may have written its version there
				c.toast("downgrade", "Claude Control "+version+" kept",
					"The download was the older "+strings.TrimSuffix(nv, ".0")+", so it has not replaced this version. "+
						"To install it anyway, quit Claude Control and run it with -force.", nil)
				c.show()
				return
			}
		}
	}
	if a.Upgraded && c.env.Valid() {
		log.Printf("a newer copy was installed: restarting into it")
		if err := exec.Command(c.env.Exe(), "-after", strconv.Itoa(os.Getpid()), "-updated").Start(); err == nil {
			c.quit()
			return
		}
	}
	if !a.Tray {
		c.show()
	}
}

// message handles what the page script posts (shim.go): links for the default browser, and "try again".
func (c *ccw) message(w application.Window, msg string, from *application.OriginInfo) {
	if strings.HasPrefix(msg, "ccw:auth:") {
		if kind, text, ok := authMessage(msg, w.Name()); ok {
			c.authFromWindow(kind, text)
		}
		return
	}
	if strings.HasPrefix(msg, "ccw:wall:") {
		c.wallMessageFrom(w, msg, from)
		return
	}
	if strings.HasPrefix(msg, "ccw:settings:") {
		c.settingsMessage(msg, from)
		return
	}
	switch {
	case msg == "ccw:signin":
		if from != nil && sameOrigin(from.Origin, c.origin) {
			c.onSigninPage()
		}
	case msg == "ccw:retry":
		c.kick()
	case msg == "ccw:wake":
		// only the launcher page (the app's own HTML, shown while Claude Control cannot be reached) has this button
		if from == nil || !sameOrigin(from.Origin, c.origin) {
			go c.wakeServer()
		}
	case strings.HasPrefix(msg, "ccw:open:"):
		src := ""
		if from != nil {
			src = from.Origin
		}
		if u := openTarget(msg, src, c.origin); u != "" {
			// the board's pop-out buttons (window.open of its own /wall page) become windows of their own;
			// everything else still goes to the default browser
			if t, ok := ClassifyWall(u, c.origin); ok && c.detachEnabled() {
				go c.openDetached(t)
				return
			}
			if err := c.app.Browser.OpenURL(u); err != nil {
				log.Printf("open %s: %v", u, err)
			}
		} else {
			log.Printf("ignored an open request from %q", src)
		}
	}
}

// settingsMessage answers the board's Settings page (settingsbridge.go). Only the board's origin, and only its main frame, may read
// or change anything: a sandboxed or foreign frame is ignored. Every change is validated against a whitelist first.
func (c *ccw) settingsMessage(msg string, from *application.OriginInfo) {
	if from == nil || !isMainFrame(from.IsMainFrame, from.Origin, from.TopOrigin) || !sameOrigin(from.Origin, c.origin) {
		log.Printf("ignored a settings request from %q", func() string {
			if from == nil {
				return ""
			}
			return from.Origin
		}())
		return
	}
	op, id, key, val, ok := parseSettingsMsg(msg)
	if !ok {
		return
	}
	reply := func(payload string) { c.win.ExecJS(settingsReplyJS(id, payload)) }
	if op == "get" {
		c.mu.Lock()
		st := c.st
		c.mu.Unlock()
		reply(settingsJSON(st, startWithWindows(), version, c.auth != nil && !c.auth.needed.Load()))
		return
	}
	if key == "board_url" {
		c.proposeBoard(val, reply)
		return
	}
	c.mu.Lock()
	next := c.st
	start, err := applySetting(&next, key, val)
	if err == nil {
		c.st = next
	}
	c.mu.Unlock()
	if err != nil {
		reply(err.Error())
		return
	}
	if start != nil {
		exe := selfPath()
		if c.installed {
			exe = c.env.Exe()
		}
		if e := setStartWithWindows(*start, exe); e != nil {
			log.Printf("start with Windows: %v", e)
			reply("could not change it: " + e.Error())
			return
		}
	}
	// keep the tray menus' ticks in step with what the page just set
	c.eachMenu(func(t *trayMenu) {
		t.alertsItem.SetChecked(next.UsageAlerts)
		t.needsItem.SetChecked(next.NeedAlerts)
		t.closeItem.SetChecked(next.CloseToTray)
		t.startItem.SetChecked(startWithWindows())
	})
	c.save()
	reply("ok")
}

// proposeBoard is the page asking to use another address. Nothing changes until the person says Change in a native dialog
// the page cannot reach; then the address is saved and the app restarts into it (the sign-in is per address, so it asks again).
func (c *ccw) proposeBoard(raw string, reply func(string)) {
	next, err := BoardChange(raw)
	if err != nil {
		reply(err.Error())
		return
	}
	if next == c.origin {
		reply("ok")
		return
	}
	if !c.askingBoard.CompareAndSwap(false, true) {
		reply("already asking")
		return
	}
	reply("asked") // the box blocks until it closes: answer the page first
	// A plain Windows box, not the Wails question dialog: that one falls back to Yes/No with Yes as the default
	// whenever its task-dialog path is unavailable (a dev build). Here Cancel is always the default.
	if messageBox(BoardChangeText(next, c.origin), BoardChangeFlags) == IDOK {
		go c.switchBoard(next)
	}
	c.askingBoard.Store(false)
}

func (c *ccw) switchBoard(next string) {
	if !c.switching.CompareAndSwap(false, true) {
		return
	}
	// its own write, not c.save(): save keeps a hand edit of the file over the in-memory address, which here is the old one
	c.saveMu.Lock()
	err := saveBoardTo(c.setPath, next)
	if err == nil {
		c.mu.Lock()
		c.st.Board = next
		c.boardAtStart = next
		c.mu.Unlock()
	}
	c.saveMu.Unlock()
	if err != nil {
		log.Printf("settings: %v", err)
		c.switching.Store(false)
		c.toast("board", "Address not changed", "The settings file could not be written.", nil)
		return
	}
	exe := selfPath()
	if c.installed {
		exe = c.env.Exe()
	}
	args := []string{"-after", strconv.Itoa(os.Getpid())}
	if c.args.Portable {
		args = append(args, "-portable")
	}
	if err := exec.Command(exe, args...).Start(); err != nil {
		log.Printf("restart into %s: %v", next, err)
		c.toast("board", "Address saved", "Quit Claude Control and start it again to use "+next+".", nil)
		return
	}
	c.quit()
}

func (c *ccw) about() {
	where := selfPath()
	if !c.installed {
		where += " (not the installed copy)"
	}
	built := version
	if commit != "" {
		built += " (" + commit + ")"
	}
	c.app.Dialog.Info().SetTitle("About Claude Control").SetMessage(
		"Claude Control for Windows " + built + "\nby " + install.Publisher + "\n\n" +
			"Address: " + c.origin + "\nProgram: " + where + "\nSettings: " + c.setPath + "\n\n" +
			"The window is Claude Control on the server; the two notification-area icons are your 5-hour and weekly usage " +
			"(Claude has no monthly limit).").Show()
}

func (c *ccw) boardAddress() {
	c.app.Dialog.Info().SetTitle("Claude Control address").SetMessage(
		"Claude Control is showing " + c.origin + ".\n\nTo use another address, change \"board\" in the settings file " +
			"that opens next, save it, then Quit and start Claude Control again. (Settings in the window also has this.)").Show()
	c.save()
	openPath(c.setPath)
}
