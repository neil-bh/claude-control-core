//go:build windows

package main

// Detached views: the board's pop-out cards (Tower, Live feed, Office, ...) as real windows of their own, so they can
// be dragged to another monitor or a TV, snapped, made full screen, and left up while the main window is minimised.
// Each is its own top-level WebView2 window (no parent, so minimising or hiding the main window never touches it),
// sharing the app's WebView2 profile so the sign-in cookie applies. The decisions are pure and tested on Linux
// (detach.go, internal/settings/wall.go); this file only does the Windows work.

import (
	"fmt"
	"log"
	"runtime"
	"sync"
	"sync/atomic"
	"time"

	"github.com/wailsapp/wails/v3/pkg/application"
	"github.com/wailsapp/wails/v3/pkg/events"
	"golang.org/x/sys/windows"

	"claudecontrol/internal/settings"
)

const maxDetached = 8 // the tray menu has this many rows for them

// detWin is one detached view.
type detWin struct {
	key     string
	t       WallTarget
	win     *application.WebviewWindow // nil while it is being made
	rect    settings.Rect              // the last normal (not full screen) bounds, kept while it is full screen
	timer   *time.Timer
	started atomic.Bool // the first-page work (icons, full-screen restore) has run
	want    bool        // open full screen (a saved state)
}

// detState is the app's detached views.
type detState struct {
	mu    sync.Mutex
	m     map[string]*detWin
	order []string // the tray menu's rows, in order
	hold  awakeHold
}

// detachEnabled says whether new-window requests for board wall pages should become windows of their own.
func (c *ccw) detachEnabled() bool { return c.app != nil && !c.quitting.Load() }

// openDetached opens (or raises) the window for a wall page. Anything that goes wrong falls back to the default
// browser, as before.
func (c *ccw) openDetached(t WallTarget) {
	if c.tryDetach(t) {
		return
	}
	log.Printf("detached view %s: could not open a window; using the browser", t.Key)
	if err := c.app.Browser.OpenURL(t.URL); err != nil {
		log.Printf("open %s: %v", t.URL, err)
	}
}

func (c *ccw) screens() []settings.Screen {
	var out []settings.Screen
	for _, s := range c.app.Screen.GetAll() {
		if s != nil {
			out = append(out, settings.Screen{Name: s.Name, Primary: s.IsPrimary,
				Area: settings.Rect{X: s.WorkArea.X, Y: s.WorkArea.Y, W: s.WorkArea.Width, H: s.WorkArea.Height}})
		}
	}
	return out
}

func (c *ccw) tryDetach(t WallTarget) (ok bool) {
	defer func() {
		if r := recover(); r != nil {
			log.Printf("detached view %s: %v", t.Key, r)
			c.det.mu.Lock()
			if d := c.det.m[t.Key]; d != nil && d.win == nil {
				delete(c.det.m, t.Key)
			}
			c.det.mu.Unlock()
			ok = false
		}
	}()
	if !c.detachEnabled() {
		return false
	}
	c.det.mu.Lock()
	if c.det.m == nil {
		c.det.m = map[string]*detWin{}
	}
	if d := c.det.m[t.Key]; d != nil { // already open: take it to the front (a different project is shown in it)
		win, same := d.win, d.t.URL == t.URL
		d.t = t
		c.det.mu.Unlock()
		if win != nil {
			if !same {
				win.SetURL(t.URL)
			}
			c.raiseDetached(d)
		}
		return true
	}
	if len(c.det.m) >= maxDetached {
		c.det.mu.Unlock()
		return false
	}
	d := &detWin{key: t.Key, t: t}
	c.det.m[t.Key] = d
	c.det.mu.Unlock()

	c.mu.Lock()
	place := c.st.Walls[t.Key]
	onTop := c.st.WallOnTop
	c.mu.Unlock()
	pl := place.Resolve(c.screens())
	d.rect = settings.Rect{X: pl.X, Y: pl.Y, W: pl.W, H: pl.H}
	d.want = pl.Full

	opts := application.WebviewWindowOptions{
		Name:               wallWindowName(t.Key),
		Title:              wallTitle(t.View),
		Width:              pl.W,
		Height:             pl.H,
		MinWidth:           240,
		MinHeight:          180,
		URL:                t.URL,
		JS:                 c.detachedScript(),
		BackgroundColour:   application.NewRGB(7, 9, 15),
		AlwaysOnTop:        onTop,
		ZoomControlEnabled: true,
		Permissions:        boardPermissions(),
		Windows:            application.WindowsWindow{Theme: application.SystemDefault},
		KeyBindings: map[string]func(application.Window){
			"F5":     func(w application.Window) { w.Reload() },
			"Ctrl+R": func(w application.Window) { w.Reload() },
			"F11":    func(application.Window) { go c.toggleDetFull(d) },
		},
	}
	if pl.Saved || len(c.screens()) > 0 {
		opts.X, opts.Y = pl.X, pl.Y
		opts.InitialPosition = application.WindowXY
	} else {
		opts.InitialPosition = application.WindowCentered
	}
	w := c.app.Window.NewWithOptions(opts)

	w.RegisterHook(events.Common.WindowClosing, func(*application.WindowEvent) { c.detClosed(d) })
	later := func(*application.WindowEvent) { c.detSaveLater(d) }
	w.OnWindowEvent(events.Common.WindowDidMove, later)
	w.OnWindowEvent(events.Common.WindowDidResize, later)
	w.OnWindowEvent(events.Common.WindowFullscreen, func(*application.WindowEvent) { c.detFullChanged(d) })
	w.OnWindowEvent(events.Common.WindowUnFullscreen, func(*application.WindowEvent) { c.detFullChanged(d) })
	// the page script runs again in each loaded page (as the main window does after a WebView2 restart), and the
	// page learns the full-screen state
	w.OnWindowEvent(events.Windows.WebViewNavigationCompleted, func(*application.WindowEvent) {
		w.ExecJS(c.detachedScript())
		w.ExecJS(fsJS(w.IsFullscreen()))
		c.detStart(d)
	})
	w.OnWindowEvent(events.Common.WindowRuntimeReady, func(*application.WindowEvent) { c.detStart(d) })

	c.det.mu.Lock()
	d.win = w
	c.det.mu.Unlock()
	c.refreshDetMenus()
	log.Printf("detached view %s opened at %d,%d %dx%d (full screen %v)", t.Key, pl.X, pl.Y, pl.W, pl.H, pl.Full)
	return true
}

// detachedScript is the page script for a detached view: the board's own shim, the sign-in cookie, and the
// full-screen helpers.
func (c *ccw) detachedScript() string { return c.pageScript() + "\n" + wallJS(c.origin) }

func fsJS(on bool) string { return fmt.Sprintf("window.__ccwFS&&window.__ccwFS(%v)", on) }

// boardPermissions is what a board page may ask for in any of the app's windows (see run).
func boardPermissions() map[application.PermissionType]application.Permission {
	return map[application.PermissionType]application.Permission{
		application.PermissionMicrophone:    application.PermissionAllow,
		application.PermissionCamera:        application.PermissionDeny,
		application.PermissionGeolocation:   application.PermissionDeny,
		application.PermissionNotifications: application.PermissionDeny,  // toasts are the app's own
		application.PermissionClipboardRead: application.PermissionAllow, // the terminal's Paste key and Files' Paste from the clipboard
	}
}

// detStart is once per window, when its page is up: its icons, and full screen if it was full screen last time.
func (c *ccw) detStart(d *detWin) {
	c.det.mu.Lock()
	w := d.win
	c.det.mu.Unlock()
	if w == nil || !d.started.CompareAndSwap(false, true) { // not made yet: the next event tries again
		return
	}
	if h := w.NativeWindow(); h != nil {
		setWindowIcons(uintptr(h))
	}
	if d.want {
		go func() {
			time.Sleep(300 * time.Millisecond) // let the window settle on its monitor first
			w.Fullscreen()
		}()
	}
}

func (c *ccw) raiseDetached(d *detWin) {
	c.det.mu.Lock()
	w := d.win
	c.det.mu.Unlock()
	if w == nil {
		return
	}
	if !w.IsVisible() {
		w.Show()
	}
	if w.IsMinimised() {
		w.UnMinimise()
	}
	w.Focus()
}

// toggleDetFull switches one view between full screen (on the monitor it is on) and its normal place.
func (c *ccw) toggleDetFull(d *detWin) {
	c.det.mu.Lock()
	w := d.win
	c.det.mu.Unlock()
	if w == nil {
		return
	}
	c.setDetFull(d, !w.IsFullscreen())
}

func (c *ccw) setDetFull(d *detWin, on bool) {
	c.det.mu.Lock()
	w := d.win
	c.det.mu.Unlock()
	if w == nil || w.IsFullscreen() == on {
		return
	}
	if on {
		c.captureRect(d, w) // the normal place, from the monitor it is on now, before it fills that monitor
		w.Fullscreen()
	} else {
		w.UnFullscreen()
	}
}

// captureRect remembers the window's normal bounds (not while full screen, minimised or hidden).
func (c *ccw) captureRect(d *detWin, w *application.WebviewWindow) {
	if w.IsFullscreen() || w.IsMinimised() {
		return
	}
	x, y := w.Position()
	ww, h := w.Size()
	r := settings.Rect{X: x, Y: y, W: ww, H: h}
	if (&settings.WallPlace{X: x, Y: y, W: ww, H: h}).Sane() {
		d.rect = r
	}
}

// detFullChanged runs after a window entered or left full screen: tell the page (cursor hiding), keep the display
// awake while any view is full screen, and remember the state.
func (c *ccw) detFullChanged(d *detWin) {
	c.det.mu.Lock()
	w := d.win
	c.det.mu.Unlock()
	if w == nil {
		return
	}
	full := w.IsFullscreen()
	w.ExecJS(fsJS(full))
	c.det.mu.Lock()
	on, changed := c.det.hold.Set(d.key, full)
	c.det.mu.Unlock()
	if changed {
		keepDisplayAwake(on)
	}
	c.detSaveNow(d)
}

func (c *ccw) detSaveLater(d *detWin) {
	c.det.mu.Lock()
	defer c.det.mu.Unlock()
	if d.timer != nil {
		d.timer.Stop()
	}
	d.timer = time.AfterFunc(2*time.Second, func() { c.detSaveNow(d) })
}

// detSaveNow writes the view's place into the settings.
func (c *ccw) detSaveNow(d *detWin) {
	c.det.mu.Lock()
	w := d.win
	c.det.mu.Unlock()
	if w == nil {
		return
	}
	full := w.IsFullscreen()
	if !full && w.IsVisible() {
		c.captureRect(d, w)
	}
	r := d.rect
	p := &settings.WallPlace{X: r.X, Y: r.Y, W: r.W, H: r.H, Full: full, Screen: settings.ScreenOf(r.X, r.Y, r.W, r.H, c.screens())}
	if !p.Sane() {
		return
	}
	c.mu.Lock()
	if c.st.Walls == nil {
		c.st.Walls = map[string]*settings.WallPlace{}
	}
	c.st.Walls[d.key] = p
	c.mu.Unlock()
	c.save()
}

// detClosed runs when a detached view's window is closing (the X, Alt+F4, Close in the tray, or the app quitting).
func (c *ccw) detClosed(d *detWin) {
	c.detSaveNow(d)
	c.det.mu.Lock()
	if d.timer != nil {
		d.timer.Stop()
	}
	delete(c.det.m, d.key)
	on, changed := c.det.hold.Set(d.key, false)
	c.det.mu.Unlock()
	if changed {
		keepDisplayAwake(on)
	}
	if !c.quitting.Load() {
		c.refreshDetMenus()
	}
}

// saveDetached writes every open view's place (at quit).
func (c *ccw) saveDetached() {
	for _, d := range c.detList() {
		c.detSaveNow(d)
	}
}

func (c *ccw) detList() []*detWin {
	c.det.mu.Lock()
	defer c.det.mu.Unlock()
	var out []*detWin
	for _, k := range sortedKeys(c.det.m) {
		out = append(out, c.det.m[k])
	}
	return out
}

func (c *ccw) detCount() int {
	c.det.mu.Lock()
	defer c.det.mu.Unlock()
	return len(c.det.m)
}

// reloadDetached reloads every view (the board came back after being out of reach).
func (c *ccw) reloadDetached() {
	for _, d := range c.detList() {
		if d.win != nil {
			d.win.Reload()
		}
	}
}

// closeDetached closes one view, or all of them when key is "".
func (c *ccw) closeDetached(key string) {
	for _, d := range c.detList() {
		if (key == "" || d.key == key) && d.win != nil {
			d.win.Close()
		}
	}
}

// setWallOnTop is the "Always on top" choice for every detached view.
func (c *ccw) setWallOnTop(on bool) {
	c.mu.Lock()
	c.st.WallOnTop = on
	c.mu.Unlock()
	for _, d := range c.detList() {
		if d.win != nil {
			d.win.SetAlwaysOnTop(on)
		}
	}
	c.eachMenu(func(t *trayMenu) { t.detTop.SetChecked(on) })
	c.save()
}

// wallMessageFrom handles "ccw:wall:" messages (full screen toggles) from a detached view's page.
func (c *ccw) wallMessageFrom(w application.Window, msg string, from *application.OriginInfo) {
	src := ""
	if from != nil {
		src = from.Origin
	}
	act := wallMessage(msg, w.Name(), src, c.origin)
	if act == "" {
		return
	}
	for _, d := range c.detList() {
		if wallWindowName(d.key) != w.Name() {
			continue
		}
		switch act {
		case "close":
			go c.closeDetached(d.key)
		case "fullscreen":
			go c.setDetFull(d, true)
		case "exitfs":
			go c.setDetFull(d, false)
		default:
			go c.toggleDetFull(d)
		}
	}
}

// addDetachedMenu adds the "Detached views" submenu to a tray menu.
func (c *ccw) addDetachedMenu(m *application.Menu, tm *trayMenu) {
	sub := m.AddSubmenu("Detached views")
	tm.detNone = sub.Add("None open").SetEnabled(false)
	for i := range tm.detRows {
		i := i
		tm.detRows[i][0] = sub.Add("").SetHidden(true).OnClick(func(*application.Context) { go c.detRow(i, false) })
		tm.detRows[i][1] = sub.Add("").SetHidden(true).OnClick(func(*application.Context) { go c.detRow(i, true) })
	}
	sub.AddSeparator()
	tm.detCloseAll = sub.Add("Close all detached views").SetHidden(true).OnClick(func(*application.Context) { go c.closeDetached("") })
	tm.detTop = sub.AddCheckbox("Always on top", c.st.WallOnTop).OnClick(func(*application.Context) {
		c.mu.Lock()
		on := !c.st.WallOnTop
		c.mu.Unlock()
		c.setWallOnTop(on)
	})
}

// detRow acts on the i-th row of the Detached views submenu: bring it to the front, or close it.
func (c *ccw) detRow(i int, closeIt bool) {
	c.det.mu.Lock()
	var d *detWin
	if i < len(c.det.order) {
		d = c.det.m[c.det.order[i]]
	}
	c.det.mu.Unlock()
	if d == nil {
		return
	}
	if closeIt {
		c.closeDetached(d.key)
	} else {
		c.raiseDetached(d)
	}
}

// refreshDetMenus lists the open detached views in both tray menus.
func (c *ccw) refreshDetMenus() {
	c.det.mu.Lock()
	order := sortedKeys(c.det.m)
	c.det.order = order
	titles := make([]string, len(order))
	for i, k := range order {
		titles[i] = wallTitle(c.det.m[k].t.View)
	}
	c.det.mu.Unlock()
	c.eachMenu(func(t *trayMenu) {
		if t.detNone == nil {
			return
		}
		t.detNone.SetHidden(len(order) > 0)
		t.detCloseAll.SetHidden(len(order) == 0)
		for i, r := range t.detRows {
			if i < len(order) {
				name := titles[i][len("Claude Control: "):]
				r[0].SetLabel(name + ": bring to front").SetHidden(false)
				r[1].SetLabel(name + ": close").SetHidden(false)
			} else {
				r[0].SetHidden(true)
				r[1].SetHidden(true)
			}
		}
	})
}

// Display sleep: SetThreadExecutionState applies to the calling thread, so one goroutine locked to its own OS
// thread makes every call.
var (
	kernel32               = windows.NewLazySystemDLL("kernel32.dll")
	procSetThreadExecState = kernel32.NewProc("SetThreadExecutionState")
	awakeOnce              sync.Once
	awakeCh                = make(chan bool, 8)
)

const (
	esSystemRequired  = 0x00000001
	esDisplayRequired = 0x00000002
	esContinuous      = 0x80000000
)

// keepDisplayAwake holds the display (and the system) awake while a detached view is full screen, and releases it
// afterwards. It is released for good when the process ends.
func keepDisplayAwake(on bool) {
	awakeOnce.Do(func() {
		go func() {
			runtime.LockOSThread()
			for on := range awakeCh {
				flags := uintptr(esContinuous)
				if on {
					flags |= esSystemRequired | esDisplayRequired
				}
				procSetThreadExecState.Call(flags)
			}
		}()
	})
	awakeCh <- on
}
