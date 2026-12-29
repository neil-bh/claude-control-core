//go:build windows

// The tray: two icons (5-hour, weekly), their shared menu, and the working pulse.
package main

import (
	"fmt"
	"log"
	"os/exec"
	"time"

	"github.com/wailsapp/wails/v3/pkg/application"

	"claudecontrol/internal/icon"
	"claudecontrol/internal/report"
	"claudecontrol/internal/usage"
)

// trayMenu is one tray icon's menu: each icon has its own copy (Wails ties a menu item to one native menu), and the
// two are kept the same.
type trayMenu struct {
	menu                                                    *application.Menu
	info                                                    []*application.MenuItem
	sharesItem, alertsItem, needsItem, closeItem, startItem *application.MenuItem
	signedItem, signOutItem, signInItem                     *application.MenuItem            // sign-in rows (shown only when it matters)
	family                                                  [2]*application.MenuItem         // Tunnel Control, RBV Control
	needRows                                                [needRowsN]*application.MenuItem // sessions waiting on you
	wakeItem                                                *application.MenuItem            // Send wake signal, shown only while Claude Control cannot be reached
	detNone, detCloseAll, detTop                            *application.MenuItem            // the Detached views submenu (detach_windows.go)
	detRows                                                 [maxDetached][2]*application.MenuItem
}

// setIcons gives the window the board's app icon at both sizes (winsys: setWindowIcons).
func (c *ccw) setIcons() {
	if c.win == nil || !c.iconsSet.CompareAndSwap(false, true) {
		return
	}
	if h := c.win.NativeWindow(); h != nil {
		setWindowIcons(uintptr(h))
	}
}

func (c *ccw) setupTray() {
	// the weekly icon first, so the 5-hour one sits to its right, nearest the clock (as claude-usage-widget does)
	for _, l := range []usage.Limit{usage.Weekly, usage.FiveHour} {
		t := c.app.SystemTray.New()
		t.SetTooltip("Claude " + l.Name() + " usage\nConnecting…")
		t.OnClick(c.show)
		c.menus[l] = c.buildMenu()
		t.SetMenu(c.menus[l].menu)
		c.trays[l] = t
	}
	c.refreshTray(usage.State{Shares: -1})
}

// buildMenu is one tray icon's menu (both icons have the same one).
func (c *ccw) buildMenu() *trayMenu {
	m := c.app.NewMenu()
	tm := &trayMenu{menu: m}
	for i := 0; i < infoRows; i++ {
		tm.info = append(tm.info, m.Add("").SetEnabled(false).SetHidden(i > 0))
	}
	tm.info[0].SetLabel("Connecting to Claude Control…")
	m.AddSeparator()
	m.Add("Open Claude Control").OnClick(func(*application.Context) { c.show() })
	m.Add("Usage details").OnClick(func(*application.Context) { c.openUsage() })
	tm.sharesItem = m.Add("Files").OnClick(func(*application.Context) { go c.openShares() })
	for i := range tm.needRows {
		i := i
		tm.needRows[i] = m.Add("").SetHidden(true).OnClick(func(*application.Context) { c.openNeed(i) })
	}
	tm.wakeItem = m.Add(wakeLabel).SetHidden(true).OnClick(func(*application.Context) { go c.wakeServer() })
	m.AddSeparator()
	c.addDetachedMenu(m, tm)
	// Everything used rarely lives in one "More" submenu, so the menu itself stays short.
	set := m.AddSubmenu("More")
	tm.alertsItem = set.AddCheckbox("Alert me at 70% and 90%", c.st.UsageAlerts).OnClick(func(*application.Context) {
		c.toggle(&c.st.UsageAlerts, func(t *trayMenu) *application.MenuItem { return t.alertsItem })
	})
	tm.needsItem = set.AddCheckbox("Alert me when a session needs me", c.st.NeedAlerts).OnClick(func(*application.Context) {
		c.toggle(&c.st.NeedAlerts, func(t *trayMenu) *application.MenuItem { return t.needsItem })
	})
	tm.closeItem = set.AddCheckbox("Closing the window keeps it in the tray", c.st.CloseToTray).OnClick(func(*application.Context) {
		c.toggle(&c.st.CloseToTray, func(t *trayMenu) *application.MenuItem { return t.closeItem })
	})
	tm.startItem = set.AddCheckbox("Start with Windows", startWithWindows()).OnClick(func(*application.Context) {
		exe := selfPath()
		if c.installed {
			exe = c.env.Exe()
		}
		if err := setStartWithWindows(!startWithWindows(), exe); err != nil {
			log.Printf("start with Windows: %v", err)
		}
		on := startWithWindows()
		c.eachMenu(func(t *trayMenu) { t.startItem.SetChecked(on) })
	})
	set.AddSeparator()
	set.Add("Claude Control address…").OnClick(func(*application.Context) { c.boardAddress() })
	tm.signedItem = set.Add("Signed in on this PC").SetEnabled(false).SetHidden(true)
	tm.signOutItem = set.Add("Sign out of Claude Control").SetHidden(true).OnClick(func(*application.Context) { go c.signOut() })
	tm.signInItem = set.Add("Sign in to Claude Control…").SetHidden(true).OnClick(func(*application.Context) { c.startSignIn() })
	for i := range tm.family { // Tunnel Control and RBV Control: shown only when installed on this PC
		i := i
		tm.family[i] = set.Add(report.Family[i].Name).SetHidden(true).OnClick(func(*application.Context) { c.openFamily(i) })
	}
	set.AddSeparator()
	set.Add("Check for updates").OnClick(func(*application.Context) { go c.checkUpdate(true) })
	set.Add("About Claude Control").OnClick(func(*application.Context) { c.about() })
	m.AddSeparator()
	m.Add("Quit").OnClick(func(*application.Context) { go c.quit() })
	return tm
}

func (c *ccw) openNeed(i int) {
	c.mu.Lock()
	p := c.needs[i]
	c.mu.Unlock()
	if p != "" {
		c.openSession(p)
	}
}

// openFamily starts Tunnel Control or RBV Control (each raises itself when already running).
func (c *ccw) openFamily(i int) {
	c.mu.Lock()
	l := c.launch[i]
	c.mu.Unlock()
	if l.Exe == "" {
		c.toast("family", report.Family[i].Name, "Its install folder is not known; start it from the Start menu.", nil)
		return
	}
	if err := exec.Command(l.Exe).Start(); err != nil {
		log.Printf("open %s: %v", l.Exe, err)
		c.toast("family", report.Family[i].Name, "Could not start it: "+err.Error(), nil)
	}
}

// setFamily shows the family apps found on this PC in both tray menus, with their running state.
func (c *ccw) setFamily(found []report.Found) {
	ls := report.Launchers(found)
	c.mu.Lock()
	copy(c.launch[:], ls)
	c.mu.Unlock()
	c.eachMenu(func(t *trayMenu) {
		for i, l := range ls {
			if t.family[i] != nil {
				t.family[i].SetLabel(l.Label).SetHidden(!l.Visible)
			}
		}
	})
}

func (c *ccw) eachMenu(f func(*trayMenu)) {
	for _, m := range c.menus {
		if m != nil {
			f(m)
		}
	}
}

// toggle flips a setting and ticks its item in both menus.
func (c *ccw) toggle(field *bool, item func(*trayMenu) *application.MenuItem) {
	c.mu.Lock()
	*field = !*field
	on := *field
	c.mu.Unlock()
	c.eachMenu(func(t *trayMenu) { item(t).SetChecked(on) })
	c.save()
}

func (c *ccw) refreshTray(st usage.State) {
	c.iconMu.Lock()
	defer c.iconMu.Unlock()
	c.refreshTrayLocked(st)
}

// refreshTrayLocked is refreshTray with iconMu already held by the caller.
func (c *ccw) refreshTrayLocked(st usage.State) {
	if c.trays[0] == nil || c.trays[1] == nil {
		return
	}
	for _, l := range []usage.Limit{usage.FiveHour, usage.Weekly} {
		f := icon.FaceOf(st, l)
		f.Pulse = l == usage.FiveHour && st.Working() > 0 && c.pulse.Load()
		if k := f.Key(); k != c.faces[l] {
			if ico, err := c.iconCache().Get(f); err == nil {
				c.faces[l] = k
				c.trays[l].SetIcon(ico) // white on a coloured tile: the same on a light or a dark taskbar
			}
		}
		c.trays[l].SetTooltip(usage.LimitTooltip(st, l))
	}
	lines := usage.MenuLines(st)
	label := "Files"
	if st.Shares > 0 {
		label = fmt.Sprintf("Files (%d)", st.Shares)
	}
	var needLabels [needRowsN]string
	c.mu.Lock()
	c.needs = [needRowsN]string{}
	if st.Reading != nil && !st.Offline {
		for i, n := range st.Reading.Needs {
			if i >= needRowsN {
				break
			}
			c.needs[i] = n.Project
			needLabels[i] = "Needs you: " + usage.Title(n.Project)
		}
	}
	c.mu.Unlock()
	c.eachMenu(func(t *trayMenu) {
		for i, it := range t.needRows {
			if needLabels[i] != "" {
				it.SetLabel(needLabels[i]).SetHidden(false)
			} else {
				it.SetHidden(true)
			}
		}
		for i, it := range t.info {
			if i < len(lines) {
				it.SetLabel(lines[i]).SetHidden(false)
			} else {
				it.SetHidden(true)
			}
		}
		t.sharesItem.SetLabel(label)
	})
	c.showWakeItem(st.Offline)
}

func (c *ccw) iconCache() *icon.Cache {
	if c.icons == nil { // only ever reached under iconMu
		c.icons = icon.NewCache()
	}
	return c.icons
}

// redrawPulse swaps only the 5-hour icon (from the cache): the pulse changes nothing else, and menus and tooltips
// only change when a poll lands. iconMu held.
func (c *ccw) redrawPulse(st usage.State) {
	if c.trays[0] == nil {
		return
	}
	f := icon.FaceOf(st, usage.FiveHour)
	f.Pulse = st.Working() > 0 && c.pulse.Load()
	if k := f.Key(); k != c.faces[usage.FiveHour] {
		if ico, err := c.iconCache().Get(f); err == nil {
			c.faces[usage.FiveHour] = k
			c.trays[usage.FiveHour].SetIcon(ico)
		}
	}
}

// pulseLoop makes the 5-hour icon breathe (two frames, every 1.5 s) while at least one session is working, and does
// nothing at all otherwise: the icon is static when idle or when the board is out of reach.
func (c *ccw) pulseLoop() {
	t := time.NewTicker(1500 * time.Millisecond)
	defer t.Stop()
	for range t.C {
		// Read the state under iconMu, the lock every redraw holds: a poll that lands between a copy here and the redraw
		// can then never be overwritten by the older copy (old % and "Needs you" rows coming back).
		c.iconMu.Lock()
		c.mu.Lock()
		st := c.state
		c.mu.Unlock()
		if st.Working() == 0 {
			if c.pulse.Swap(false) {
				c.redrawPulse(st) // back to the still frame
			}
		} else {
			c.pulse.Store(!c.pulse.Load())
			c.redrawPulse(st)
		}
		c.iconMu.Unlock()
	}
}
