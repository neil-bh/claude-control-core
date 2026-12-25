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
		}
		select {
		case <-time.After(wait):
		case <-c.pollNow:
		}
	}
}

// pollUsage reads the limits, redraws the tray, shows the board once it answers, and raises alerts. It returns
// whether the board answered at all.
func (c *ccw) pollUsage() bool {
	ctx, cancel := context.WithTimeout(context.Background(), 25*time.Second)
	defer cancel()
	r, err := c.client.Usage(ctx)
	reachable := err == nil || !board.Unreachable(err)

	c.mu.Lock()
	if err != nil {
		c.state.Offline, c.state.Problem = !reachable || c.state.Reading == nil, err.Error()
		if reachable && c.state.Reading == nil {
			c.state.Offline = true // the board answered but would not give the reading (e.g. not its owner)
		}
	} else {
		c.state.Offline, c.state.Problem, c.state.Reading = false, "", &r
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
		log.Printf("usage: %v", err)
	}
	if reachable && c.boardShown.CompareAndSwap(false, true) {
		c.win.SetURL(c.origin + "/")
		if c.installed {
			install.CleanOld(c.env.Dir()) // this build works: the copy it replaced can go
		}
	} else if reachable && c.boardDown.Load() {
		c.win.Reload() // the page may be WebView2's error page from while it was down
		c.reloadDetached()
	} else if !reachable && !c.boardShown.Load() {
		n := int(c.failures.Add(1))
		if !c.waking.Load() { // while waking, the launcher keeps saying so
			c.showWakeButton()
		}
		if !c.waking.Load() {
			c.win.ExecJS("window.ccwStatus&&window.ccwStatus(" + jsString("Can't reach Claude Control ("+shortErr(err)+").") +
				",true," + strconv.Itoa(int(Backoff(n-1)/time.Second)) + ")")
		}
	}
	if reachable {
		c.failures.Store(0)
	}
	c.boardDown.Store(!reachable)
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
		if c.boardShown.Load() && !c.boardDown.Load() {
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

// shortErr is an error for the launcher: one line, no more than 80 characters.
func shortErr(err error) string {
	m := strings.Join(strings.Fields(err.Error()), " ")
	if r := []rune(m); len(r) > 80 {
		m = string(r[:79]) + "…"
	}
	return m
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
