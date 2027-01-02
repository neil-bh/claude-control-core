//go:build windows

// The tray: two icons (5-hour, weekly), their shared menu, and the working pulse.
package main

import (
	"log"
	"os/exec"
	"strings"
	"time"

	"github.com/wailsapp/wails/v3/pkg/application"

	"claudecontrol/internal/icon"
	"claudecontrol/internal/report"
	"claudecontrol/internal/usage"
)

// trayMenu is one tray icon's menu: each icon has its own copy (Wails ties a menu item to one native menu). Only uiLoop
// touches it once the app runs.
type trayMenu struct {
	menu  *application.Menu
	shape string
	items map[string]*application.MenuItem // by row ID
	said  map[string]string                // the label each one has now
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
	st := usage.State{Shares: -1, Status: c.conn.Title}
	if c.noAddress() {
		st.Status = "No server address yet"
	}
	c.state = st
	f := c.facts(st)
	for _, l := range []usage.Limit{usage.Weekly, usage.FiveHour} {
		t := c.app.SystemTray.New()
		t.SetTooltip("Claude " + l.Name() + " usage\nConnecting…")
		t.OnClick(c.show)
		f.Lines = usage.MenuLines(st, l)
		rows := trayRows(f)
		c.menus[l] = &trayMenu{menu: c.app.NewMenu()}
		c.fillMenu(c.menus[l], rows, trayShape(rows))
		t.SetMenu(c.menus[l].menu)
		c.trays[l] = t
	}
	c.refreshTray(st)
}

// drawMenus brings both menus up to date. Rows that only change their words are changed in place; the menu is
// built again only when rows come or go (Wails waits for an open menu to close before swapping it).
func (c *ccw) drawMenus() {
	c.mu.Lock()
	st := c.state
	c.mu.Unlock()
	f := c.facts(st)
	for _, l := range []usage.Limit{usage.FiveHour, usage.Weekly} {
		t := c.menus[l]
		if t == nil {
			continue
		}
		f.Lines = usage.MenuLines(st, l)
		rows := trayRows(f)
		if shape := trayShape(rows); shape != t.shape {
			t.menu.Clear()
			c.fillMenu(t, rows, shape)
			t.menu.Update()
			continue
		}
		t.change(rows)
	}
}

func (c *ccw) fillMenu(t *trayMenu, rows []row, shape string) {
	t.shape, t.items, t.said = shape, map[string]*application.MenuItem{}, map[string]string{}
	c.addRows(t, t.menu, rows)
}

func (c *ccw) addRows(t *trayMenu, m *application.Menu, rows []row) {
	for _, r := range rows {
		var it *application.MenuItem
		switch r.Kind {
		case rowLine:
			m.AddSeparator()
			continue
		case rowText:
			it = m.Add(menuText(r.Label)).SetEnabled(false)
		default:
			it = m.Add(menuText(r.Label))
		}
		if r.Kind != rowText {
			id := r.ID
			it.OnClick(func(*application.Context) { go c.trayDo(id) })
		}
		t.items[r.ID], t.said[r.ID] = it, r.Label
	}
}

// menuText keeps an & in a label an &: Windows takes a single one as the underline mark.
func menuText(s string) string { return strings.ReplaceAll(s, "&", "&&") }

func (t *trayMenu) change(rows []row) {
	for _, r := range rows {
		it := t.items[r.ID]
		if it == nil {
			continue
		}
		if t.said[r.ID] != r.Label {
			t.said[r.ID] = r.Label
			it.SetLabel(menuText(r.Label))
		}
	}
}

// facts gathers what the menu depends on, but for its first lines, which differ per icon.
func (c *ccw) facts(st usage.State) trayFacts {
	have := c.auth != nil && c.auth.tokens.Token() != ""
	f := trayFacts{Waking: st.Waking, SignIn: c.auth != nil && c.auth.needed.Load() && !have, Files: st.Shares, Popouts: c.detCount()}
	if st.Reading != nil && !st.Offline {
		for i, n := range st.Reading.Needs {
			if i >= needRowsN {
				break
			}
			f.Needs = append(f.Needs, popout{n.Project, usage.Title(n.Project)})
		}
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	f.Wake = c.conn.Wake
	return f
}

// trayDo is a click on a row of the menu (traymenu.go) or on the app's own page (aboutRows in launcher.go), by its ID.
func (c *ccw) trayDo(id string) {
	kind, arg, _ := strings.Cut(id, ":")
	switch kind {
	case "wake":
		c.show()
		c.wakeServer()
	case "signin":
		c.startSignIn()
	case "need":
		c.openSession(arg)
	case "open": // never leaves a page of Claude Control that is up, so unsent typing is safe
		if !c.boardShown.Load() {
			c.leaveLauncher()
		}
		c.show()
	case "files":
		c.openShares()
	case "popclose":
		c.closeDetached("")
	case "settings":
		c.openMenuPage(kind)
	case "about":
		c.openAbout()
	case "needalerts":
		c.toggle(&c.st.NeedAlerts)
	case "usagealerts":
		c.toggle(&c.st.UsageAlerts)
	case "keep":
		c.toggle(&c.st.CloseToTray)
	case "ontop":
		c.mu.Lock()
		on := !c.st.WallOnTop
		c.mu.Unlock()
		c.setWallOnTop(on)
	case "atstart":
		exe := selfPath()
		if c.installed {
			exe = c.env.Exe()
		}
		if err := setStartWithWindows(!startWithWindows(), exe); err != nil {
			log.Printf("start with Windows: %v", err)
		}
		c.refreshMenus()
	case "signout":
		c.signOut()
	case "app": // a companion app, by its id: the path comes from this PC's own install records, never from the page
		for i, f := range report.Family {
			if f.App == arg {
				c.openFamily(i)
			}
		}
	case "update":
		c.checkUpdate(true)
	case "quit":
		c.quit()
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
		c.toast("family", report.Family[i].Name, "It could not be started. Try it from the Start menu.", nil)
	}
}

// setFamily notes the companion apps found on this PC, with their running state, for "Settings on this PC".
func (c *ccw) setFamily(found []report.Found) {
	c.mu.Lock()
	copy(c.launch[:], report.Launchers(found))
	c.mu.Unlock()
	c.refreshMenus()
}

// toggle flips a setting.
func (c *ccw) toggle(field *bool) {
	c.mu.Lock()
	*field = !*field
	c.mu.Unlock()
	c.refreshMenus()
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
	c.refreshMenus()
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
