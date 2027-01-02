//go:build windows

// Claude Control for Windows: Claude Control (the board on the server) as a Windows app, with its usage in the
// notification area. The window is the board's own page, unchanged, in WebView2; two tray icons show the 5-hour and
// the weekly usage as numbers (like claude-usage-widget), each with its own tooltip, and one menu carries both
// limits, their resets and who is waiting on the owner; optional alerts arrive as Windows notifications. It installs
// itself per user (the family contract, docs/specs/windows-app-install.md), updates itself from its release feed (the board as fallback), removes
// the old PowerShell tray and the board's browser web-app installs it replaces, and tells the board what is
// installed here, again whenever that changes.
// Go + Wails v3, like Tunnel Control and RBV Control.
package main

import (
	"context"
	_ "embed"
	"log"
	"os"
	"path/filepath"
	"sync"
	"sync/atomic"
	"time"

	"github.com/wailsapp/wails/v3/pkg/application"
	"github.com/wailsapp/wails/v3/pkg/events"
	"github.com/wailsapp/wails/v3/pkg/services/notifications"

	"claudecontrol/internal/board"
	"claudecontrol/internal/conn"
	"claudecontrol/internal/devtoken"
	"claudecontrol/internal/icon"
	"claudecontrol/internal/install"
	"claudecontrol/internal/oldtray"
	"claudecontrol/internal/report"
	"claudecontrol/internal/settings"
	"claudecontrol/internal/usage"
	"claudecontrol/internal/wake"
)

// version and commit are set at build time (windows/tools/build: -X main.version=... -X main.commit=...).
var (
	version = "dev"
	commit  = ""
)

//go:embed assets/appicon-256.png
var appIcon []byte

const (
	pollEvery    = 60 * time.Second
	sharesEvery  = 3 * time.Minute
	updatesEvery = 4 * time.Hour
	needRowsN    = usage.NeedRows // sessions waiting on you that get their own menu row (click: that session)
)

type ccw struct {
	env       install.Env
	setPath   string
	installed bool
	args      install.Args

	mu    sync.Mutex
	pulse atomic.Bool // the light frame of the working pulse is showing
	st    settings.Settings
	state usage.State
	mem   usage.Memory
	seen  bool        // a reading has been seen (NeedAlerts' first-reading rule)
	icons *icon.Cache // rendered icons by face, so the pulse and a repeated face cost nothing
	faces [2]string   // the icons last drawn (5-hour, weekly), to skip redrawing an unchanged one

	client *board.Client
	origin string
	auth   *authKit // sign-in on this PC (auth_windows.go)
	det    detState // detached views: the board's pop-out cards as windows of their own (detach_windows.go)

	app   *application.App
	win   *application.WebviewWindow
	trays [2]*application.SystemTray // usage.FiveHour, usage.Weekly
	menus [2]*trayMenu
	notes *notifications.NotificationService

	failures     atomic.Int32 // consecutive failed tries at reaching the board before it first showed (the launcher's backoff)
	boardShown   atomic.Bool
	draft        atomic.Bool  // the page in the window holds typing that has not been sent
	downPolls    atomic.Int32 // looks in a row that found Claude Control cannot be shown
	maxOnShow    atomic.Bool  // started hidden from a maximised window: maximise on the first show
	saveMu       sync.Mutex   // one save at a time
	iconMu       sync.Mutex   // one icon update at a time
	boardAtStart string       // the address read at start; an edit made to the file since is kept
	quitting     atomic.Bool
	askingBoard  atomic.Bool // an address-change dialog is open: one at a time
	switching    atomic.Bool // the confirmed address change is under way: once
	updating     atomic.Bool
	iconsSet     atomic.Bool
	pollNow      chan struct{}
	lookNow      chan struct{} // read the installed apps again (the window was shown)
	reportMu     sync.Mutex
	wakeStore    *devtoken.Store // the cached wake details, DPAPI-sealed like the device token (wake_windows.go)
	wakeInfo     wake.Info       // the same, in memory (mu)
	waking       atomic.Bool     // a Wake tap is being followed
	wakeTimes    *wake.Kept      // when the server last answered, and how long real wakes took
	sched        report.Schedule

	// what the window is on (launcher_windows.go); all under mu
	conn     conn.View          // the connection at the last look
	connErr  string             // ...and its technical error, for "Help with a problem"
	retryAt  time.Time          // when the next look is due, while the launcher shows
	held     bool               // "Settings…" was asked for while it could not load: leave the launcher up until things are fine
	stay     string             // "About and help…" was asked for: leave the launcher up, with these folds open ("set", "all")
	queued   string             // what to do once Claude Control's page has loaded: "files"
	launch   [2]report.Launcher // the companion apps found on this PC, as last read
	ret      string             // the address to come back to, on the configured origin
	menuPage string             // a page of its menu to open once the Overview has loaded
	wakeScr  *screen            // a wake being followed, or how the last one ended
	wakeStop context.CancelFunc // Stop waiting

	paintNow, menuNow, wakeLook chan struct{} // redraw the launcher, redraw the menus, look for the server now
}

func main() {
	a := install.ParseArgs(os.Args[1:])
	e := install.FromOS()
	openLog(e)
	log.Printf("Claude Control %s (%s) starting %q", version, commit, os.Args[1:])
	if a.Uninstall { // Add/Remove Programs (or a person) asked to remove it: nothing else starts
		runUninstall(e, a.Quiet, a.Purge)
		return
	}
	if selfInstall(e, a) { // a downloaded copy put itself in place and started that copy
		return
	}
	if a.After > 0 { // restarted by an update: let the old copy finish first
		waitForExit(a.After, 30*time.Second)
	}
	c := &ccw{env: e, args: a, pollNow: make(chan struct{}, 1), lookNow: make(chan struct{}, 1),
		paintNow: make(chan struct{}, 1), menuNow: make(chan struct{}, 1), wakeLook: make(chan struct{}, 1)}
	c.installed = isInstalledCopy(e)
	if e.Valid() {
		c.setPath = filepath.Join(e.SettingsDir(), "settings.json")
	} else {
		c.setPath = filepath.Join(filepath.Dir(selfPath()), "settings.json")
	}
	c.st = settings.Load(c.setPath)
	if a.Board != "" {
		if b, err := board.NormaliseBase(a.Board); err == nil {
			c.st.Board = b
		}
	}
	cl, err := board.New(c.st.Board, version)
	if err != nil {
		log.Printf("board address %q: %v; using the default", c.st.Board, err)
		cl, _ = board.New(settings.DefaultBoard, version)
	}
	c.client, c.origin = cl, cl.Base
	c.boardAtStart = settings.Load(c.setPath).Board

	first := !c.st.FirstRunDone
	if c.installed {
		go registerInstalled(e, version)
		// start with Windows: on by default for a new install (it replaces a tray that always started with Windows);
		// afterwards the Run value is kept pointing at the installed copy only if it is on
		if first || startWithWindows() {
			_ = setStartWithWindows(true, e.Exe())
		}
	}
	c.st.FirstRunDone = true
	c.save()
	c.run(first)
}

func (c *ccw) save() {
	c.saveMu.Lock()
	defer c.saveMu.Unlock()
	c.mu.Lock()
	s := c.st
	c.mu.Unlock()
	// the file may have been edited by hand since: never write the old address back over it
	if disk := settings.Load(c.setPath); disk.Board != c.boardAtStart {
		s.Board = disk.Board
	}
	if err := settings.Save(c.setPath, s); err != nil {
		log.Printf("settings: %v", err)
	}
}

func (c *ccw) run(first bool) {
	c.notes = notifications.New()
	dataDir := filepath.Join(os.TempDir(), "Claude Control")
	if c.env.Valid() {
		dataDir = c.env.DataDir()
	}
	c.wireAuth(dataDir)
	c.loadWake(dataDir)
	c.conn = c.startView()
	c.app = c.newApp(dataDir)
	c.setupToasts()
	c.createMainWindow(first)
	c.createAuthWindow()
	c.watchWindowMoves()
	c.setupTray()
	c.startOnReady(first)
	if err := c.app.Run(); err != nil {
		log.Fatal(err)
	}
}

// newApp builds the Wails application: single instance, the raw message handler, the WebView2 data directory.
func (c *ccw) newApp(dataDir string) *application.App {
	return application.New(application.Options{
		Name:        install.DisplayName,
		Description: "Claude Control: your Claude sessions, and your usage in the notification area",
		Icon:        appIcon,
		Services:    []application.Service{application.NewService(c.notes)},
		SingleInstance: &application.SingleInstanceOptions{
			UniqueID:               install.AppID,
			OnSecondInstanceLaunch: c.secondInstance,
		},
		RawMessageHandler: c.message,
		Assets:            application.AssetOptions{Handler: launcherServer(c.launcherPage), DisableLogging: true},
		Windows: application.WindowsOptions{
			WebviewUserDataPath: filepath.Join(dataDir, "WebView2"),
			// the board's menu knows it is inside this app by the token at the end of the user agent
			AdditionalBrowserArgs: []string{userAgentArg(userAgent(webView2Version(), version))},
		},
		OnShutdown: func() { c.saveWindow(); c.saveDetached() },
	})
}

// setupToasts registers the "Open" toast category and what a click on a toast opens.
func (c *ccw) setupToasts() {
	if err := c.notes.RegisterNotificationCategory(notifications.NotificationCategory{
		ID: openCategory, Actions: []notifications.NotificationAction{{ID: "open", Title: "Open"}},
	}); err != nil {
		log.Printf("toast category: %v", err)
	}
	c.notes.OnNotificationResponse(func(r notifications.NotificationResult) {
		c.show()
		if ui := r.Response.UserInfo; ui != nil {
			// on their own goroutine: a page with unsent typing is asked about first, and that box waits for its answer
			if ui["open"] == "usage" {
				go c.openUsage()
			} else if pr, _ := ui["project"].(string); ui["open"] == "session" && pr != "" {
				go c.openSession(pr)
			}
		}
	})

}

// createMainWindow makes the board's window (hidden when started to the tray) and hooks its close and navigation.
func (c *ccw) createMainWindow(first bool) {
	opts := application.WebviewWindowOptions{
		Name:               "main",
		Title:              "Claude Control",
		Width:              1280,
		Height:             860,
		MinWidth:           380,
		MinHeight:          480,
		HTML:               c.launcherPage(),
		JS:                 c.startScript(),
		Hidden:             c.args.Tray && !first,
		BackgroundColour:   application.NewRGB(7, 9, 15),
		InitialPosition:    application.WindowCentered,
		ZoomControlEnabled: true,
		// The window only ever shows the board (other links open in the browser). Microphone (Voice and Ask bar) and clipboard read (terminal and Files Paste) are allowed without a
		// prompt; everything else the page could ask for is refused rather
		// than prompting again and again. (WebView2 keys this per kind, not per origin: the page shim sends every
		// link that leaves the board to the browser, so the window never shows another origin.)
		Permissions: boardPermissions(),
		Windows:     application.WindowsWindow{Theme: application.SystemDefault}, // title bar follows the system, live
		KeyBindings: map[string]func(application.Window){
			"F5":     func(application.Window) { c.reload() },
			"Ctrl+R": func(application.Window) { c.reload() },
		},
	}
	screens := c.workAreas()
	if w := c.st.Window; w.Sane() && w.OnScreen(screens) {
		opts.X, opts.Y, opts.Width, opts.Height = w.X, w.Y, w.W, w.H
		opts.InitialPosition = application.WindowXY
		if w.Maximised {
			if opts.Hidden {
				c.maxOnShow.Store(true) // maximising would show it: do that when it is first opened
			} else {
				opts.StartState = application.WindowStateMaximised
			}
		}
	}
	c.win = c.app.Window.NewWithOptions(opts)
	c.win.RegisterHook(events.Common.WindowClosing, func(ev *application.WindowEvent) {
		c.saveWindow()
		if c.quitting.Load() {
			return
		}
		ev.Cancel()
		c.mu.Lock()
		toTray := c.st.CloseToTray
		c.mu.Unlock()
		if toTray || c.detCount() > 0 { // detached views keep running: the app stays in the tray while any is open
			c.win.Hide()
			return
		}
		go c.quit()
	})

	// after a WebView2 restart Wails does not register the page script again: put it in each loaded page (it
	// runs once per page; on a page that already has it, it does nothing)
	c.win.OnWindowEvent(events.Windows.WebViewNavigationCompleted, func(*application.WindowEvent) {
		c.win.ExecJS(c.pageScript())
		c.payDebt(c.win.ExecJS)
	})
}

// watchWindowMoves saves the window's place shortly after its last move or resize.
func (c *ccw) watchWindowMoves() {
	// remember the place and size shortly after the last move or resize (not only on close), so a crash or a
	// power cut does not lose them
	var moveTimer *time.Timer
	var moveMu sync.Mutex
	later := func(*application.WindowEvent) {
		moveMu.Lock()
		defer moveMu.Unlock()
		if moveTimer != nil {
			moveTimer.Stop()
		}
		moveTimer = time.AfterFunc(2*time.Second, c.saveWindow)
	}
	c.win.OnWindowEvent(events.Common.WindowDidMove, later)
	c.win.OnWindowEvent(events.Common.WindowDidResize, later)
}

// startOnReady starts the background loops once the launcher page is running.
func (c *ccw) startOnReady(first bool) {
	// polling starts once the app (and so the window's WebView) is running: SetURL before that would only change
	// the window's options, not its page
	// and only once the launcher page has run the page script: Wails registers that script for every later page
	// while it loads the launcher, and a board address set before then would skip it
	var once sync.Once
	c.win.OnWindowEvent(events.Common.WindowRuntimeReady, func(*application.WindowEvent) {
		c.setIcons()
		once.Do(func() {
			go c.uiLoop()
			go c.startup(first)
			go c.loop()
			go c.reportLoop()
			go c.pulseLoop()
		})
	})
}

// startup is the one-off work once the app is up: the old tray, the welcome, the report.
func (c *ccw) startup(first bool) {
	time.Sleep(2 * time.Second)
	if c.env.Valid() {
		c.mu.Lock()
		skip := c.st.OldTrayCheckedVersion == version
		c.mu.Unlock()
		removed, clean := removeOldTray(c.env, skip)
		if len(removed) > 0 {
			c.toast("old-tray", "Claude Control", oldtray.Message(removed), nil)
		}
		if clean && !skip {
			c.mu.Lock()
			c.st.OldTrayCheckedVersion = version
			c.mu.Unlock()
			c.save()
		}
	}
	switch {
	case c.args.Updated:
		c.toast("updated", "Claude Control updated", "Now running version "+version+".", nil)
	case first && c.installed:
		c.toast("welcome", "Claude Control is installed",
			"It lives in the notification area, showing your 5-hour and weekly usage. It starts with Windows (right-click an icon, then About and help…, to change that).", nil)
	}
}

func (c *ccw) quit() {
	c.quitting.Store(true)
	c.saveWindow()
	c.saveDetached()
	c.app.Quit()
}

// ---------------------------------------------------------------------------------------------- the tray

// ---------------------------------------------------------------------------------------------- polling
