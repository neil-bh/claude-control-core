//go:build windows

// The background loops: usage and shares polling, the install report, update checks, and toasts.
package main

import (
	"context"
	"fmt"
	"log"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"time"

	"github.com/wailsapp/wails/v3/pkg/services/notifications"

	"claudecontrol/internal/board"
	"claudecontrol/internal/conn"
	"claudecontrol/internal/install"
	"claudecontrol/internal/report"
	"claudecontrol/internal/update"
	"claudecontrol/internal/usage"
)

func (c *ccw) kick() {
	select {
	case c.pollNow <- struct{}{}:
	default:
	}
}

func (c *ccw) loop() {
	var sharesAt, updatesAt, wakeAt time.Time
	updatesAt = time.Now().Add(30 * time.Second)
	for {
		reachable := c.pollUsage()
		if reachable && time.Since(sharesAt) >= sharesEvery {
			sharesAt = time.Now()
			c.pollShares()
		}
		if reachable && time.Since(wakeAt) >= wakeEvery {
			wakeAt = time.Now()
			go c.refreshWake()
		}
		if reachable && time.Now().After(updatesAt) {
			updatesAt = time.Now().Add(updatesEvery)
			go c.checkUpdate(false)
		}
		wait := pollEvery
		if !c.boardShown.Load() {
			wait = Backoff(int(c.failures.Load()) - 1)
		} else if c.downPolls.Load() > 0 {
			wait = confirmAfter // one missed look may only be a blip: look again soon before leaving the page (or typing kept it up)
		}
		select {
		case <-time.After(wait):
		case <-c.pollNow:
		}
	}
}

// After a first missed look with Claude Control in the window: when to look again, and how long to give that one.
const (
	confirmAfter = 15 * time.Second
	confirmFor   = 12 * time.Second
)

// pollUsage reads the limits, redraws the tray, puts the right page in the window, and raises alerts. It returns
// whether Claude Control can be shown.
func (c *ccw) pollUsage() bool {
	if c.noAddress() {
		c.failures.Add(1)
		c.mu.Lock()
		c.state.Offline, c.state.Status = true, "No server address yet"
		st := c.state
		c.mu.Unlock()
		c.refreshTray(st)
		return false
	}
	patience := 25 * time.Second
	if c.downPolls.Load() > 0 {
		patience = confirmFor
	}
	ctx, cancel := context.WithTimeout(context.Background(), patience)
	defer cancel()
	r, err := c.client.Usage(ctx)
	if err == nil || !board.Unreachable(err) {
		c.sawServer()
	}
	view := c.sort(err)
	reachable := view.Opens

	c.mu.Lock()
	c.conn, c.connErr = view, conn.Detail(err)
	c.state.Status = view.Title
	if view.State == conn.SignIn {
		c.state.Status = "Sign in needed"
	}
	if err != nil {
		c.state.Offline = !reachable || c.state.Reading == nil
	} else {
		c.state.Offline, c.state.Reading = false, &r
	}
	var alerts []usage.Alert
	if err == nil {
		lim := usage.LimitAlerts(&c.mem, r)
		need := usage.NeedAlerts(&c.mem, r, !c.seen)
		c.seen = true
		if c.st.UsageAlerts {
			alerts = append(alerts, lim...)
		}
		if c.st.NeedAlerts {
			alerts = append(alerts, need...)
		}
	}
	st := c.state
	c.mu.Unlock()

	if err != nil {
		log.Printf("usage: %s (%s)", conn.Detail(err), view.State)
	}
	c.followWindow(view, err == nil)
	c.refreshTray(st)
	c.mu.Lock()
	quiet := c.st.Quiet
	c.mu.Unlock()
	if quiet.In(time.Now()) && len(alerts) > 0 {
		log.Printf("quiet hours: holding back %d toast(s); the tray icon still shows them", len(alerts))
		alerts = nil
	}
	for _, a := range usage.CoalesceNeeds(alerts) {
		data := map[string]any{"open": "board"}
		if a.Project != "" {
			data["open"], data["project"] = "session", a.Project
		}
		if strings.HasPrefix(a.Key, "fh-") || strings.HasPrefix(a.Key, "sd-") {
			data["open"] = "usage"
		}
		c.toastWithOpen(a.Key, a.Title, a.Body, data)
	}
	return reachable
}

// followWindow puts the right page in the window after a look: Claude Control when it can be shown, and the launcher
// once two looks in a row say it cannot.
func (c *ccw) followWindow(view conn.View, fine bool) {
	if view.Opens {
		missed := c.downPolls.Swap(0)
		c.mu.Lock()
		p := followPlan(followIn{Waking: c.waking.Load(), Held: c.held, Stay: c.stay, Fine: fine, BoardShown: c.boardShown.Load(), Missed: missed > 0})
		if p.ClearWake {
			c.wakeScr = nil // "didn't answer" from an earlier wake is not true of a server that answers
		}
		c.mu.Unlock()
		if !p.Keep {
			c.failures.Store(0)
		}
		switch p.Do {
		case followWake:
			nudge(c.wakeLook) // the wake shows "is back" first, and then opens it
		case followStay:
			c.lookLater()
			c.paint()
		case followShowBoard:
			c.showBoard(false)
		case followHeal:
			c.win.ExecJS(healJS(c.origin, c.back()))
		}
		if missed > 0 {
			c.reloadDetached()
		}
		return
	}
	n := c.downPolls.Add(1)
	if c.boardShown.Load() {
		if n >= 2 && c.draft.Load() {
			// leaving the page would throw away what is typed on it: stay, say so once, and go when it is sent or cleared
			if n == 2 {
				c.toast("draft", view.Title, "What you've typed is still in the window. Copy it if you need it, or right-click the Claude Control icon to wake the server.", nil)
			}
		} else if n >= 2 {
			log.Printf("window: Claude Control cannot be shown (%s): showing the launcher", view.State)
			c.showLauncher()
		}
	}
	if c.boardShown.Load() {
		return
	}
	c.lookLater()
	c.mu.Lock()
	c.queued = "" // Files was asked for and cannot be shown: the page says why, and the row is still there
	if view.State != conn.NotAnswering && !c.waking.Load() {
		c.wakeScr = nil // the last wake's ending no longer describes it
	}
	c.mu.Unlock()
	c.paint()
}

// lookLater makes the next look from the launcher a little later than the last one; loop waits the same time.
func (c *ccw) lookLater() {
	wait := Backoff(int(c.failures.Add(1)) - 1)
	c.mu.Lock()
	c.retryAt = time.Now().Add(wait)
	c.mu.Unlock()
}

func (c *ccw) pollShares() {
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	c.mu.Lock()
	seen := c.st.SharesSeen
	c.mu.Unlock()
	n, err := c.client.SharesCount(ctx, seen)
	if err != nil {
		log.Printf("shares: %v", err)
		return
	}
	c.mu.Lock()
	c.state.Shares = n
	st := c.state
	c.mu.Unlock()
	c.refreshTray(st)
}

// reportLoop tells the board what is installed here: this app and the family apps in Add/Remove Programs, read
// again every few minutes and whenever the window is shown, sent when anything changed and at least every six
// hours (report.Schedule). So an app installed after this one started (Tunnel Control, 18 Nov) shows on the board
// within minutes, not at the next restart.
func (c *ccw) reportLoop() {
	for {
		wait := report.LookEvery
		if c.boardShown.Load() && c.downPolls.Load() == 0 {
			c.report()
		}
		if !c.sched.Started() {
			wait = 15 * time.Second // the board has not taken a report yet: try again soon
		}
		select {
		case <-time.After(wait):
		case <-c.lookNow:
		}
	}
}

func (c *ccw) report() {
	c.reportMu.Lock()
	defer c.reportMu.Unlock()
	now := time.Now()
	found := familyFound()
	c.setFamily(found)
	cur := report.Reports(version, selfPath(), found)
	due := c.sched.Due(now, cur)
	ok := make([]bool, len(due))
	for i, r := range due {
		ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
		err := c.client.Report(ctx, r)
		cancel()
		ok[i] = err == nil
		if err != nil {
			log.Printf("report %s %s: %v", r.App, r.Version, err)
			if strings.Contains(err.Error(), "does not have") {
				break // a board before 0.50.0: nothing to report to
			}
		} else {
			log.Printf("report: %s %s", r.App, r.Version)
		}
	}
	c.sched.Done(now, cur, due, ok)
}

// checkUpdate looks for a newer build (the release feed, else the board); a newer one is downloaded, checked, swapped in and started.
// manual: from the menu, so the outcome is always said.
func (c *ccw) checkUpdate(manual bool) {
	if !c.updating.CompareAndSwap(false, true) {
		return
	}
	defer c.updating.Store(false)
	say := func(title, body string) {
		log.Printf("update: %s: %s", title, body)
		if manual {
			c.toast("update", title, body, nil)
		}
	}
	if !c.installed {
		say("Updates are for the installed copy", "This copy runs from "+selfPath()+" (portable), so it does not update itself.")
		return
	}
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Minute)
	defer cancel()
	// the release feed first; the board only when it cannot be reached or has nothing published
	l, src, err := update.Pick(ctx, board.Unreachable, update.Sources(version, c.client)...)
	if err != nil {
		if !update.Configured() {
			err = fmt.Errorf("%s (%v)", update.NoFeedNote, err)
		}
		say("Couldn't check for updates", err.Error())
		return
	}
	if !update.Newer(l, version) {
		say("Claude Control is up to date", "Version "+version+" is the newest on "+l.From+".")
		return
	}
	if manual {
		c.toast("update", "Updating Claude Control", "Downloading version "+l.Version+" from "+l.From+"…", nil)
	}
	data, err := src.Download(ctx, l)
	if err != nil {
		say("Claude Control could not update", err.Error())
		return
	}
	tmp := filepath.Join(c.env.Dir(), "ClaudeControl.new.exe")
	if err := os.WriteFile(tmp, data, 0o700); err != nil {
		say("Claude Control could not update", err.Error())
		return
	}
	aside, err := install.Swap(tmp, c.env.Exe())
	if err != nil {
		_ = os.Remove(tmp)
		say("Claude Control could not update", err.Error())
		return
	}
	args := []string{"-after", strconv.Itoa(os.Getpid()), "-updated"}
	if !c.win.IsVisible() {
		args = append(args, "-tray")
	}
	if err := exec.Command(c.env.Exe(), args...).Start(); err != nil {
		// the new build will not start: put this one back
		if rerr := install.Restore(c.env.Exe(), aside); rerr != nil {
			log.Printf("update: could not put the old build back: %v", rerr)
		}
		say("Claude Control could not restart", err.Error())
		return
	}
	log.Printf("update: %s -> %s (from %s), restarting", version, l.Version, l.From)
	c.quit()
}

// openCategory is the toast category with one "Open" button; clicking the toast itself does the same.
const openCategory = "cc-open"

func (c *ccw) toast(id, title, body string, data map[string]any) {
	if c.notes == nil {
		return
	}
	err := c.notes.SendNotification(notifications.NotificationOptions{
		ID: id + "-" + strconv.FormatInt(time.Now().UnixNano(), 36), Title: title, Body: body, Data: data,
	})
	if err != nil {
		log.Printf("toast %s: %v", id, err)
	}
}

// toastWithOpen is a toast with an Open button (alerts about sessions and limits). If the button cannot be had, it
// falls back to a plain toast, which still opens on a click.
func (c *ccw) toastWithOpen(id, title, body string, data map[string]any) {
	if c.notes == nil {
		return
	}
	err := c.notes.SendNotificationWithActions(notifications.NotificationOptions{
		ID: id + "-" + strconv.FormatInt(time.Now().UnixNano(), 36), Title: title, Body: body, Data: data, CategoryID: openCategory,
	})
	if err != nil {
		log.Printf("toast %s with actions: %v", id, err)
		c.toast(id, title, body, data)
	}
}
