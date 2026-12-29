//go:build windows

// Wake-on-LAN: while Claude Control cannot be reached, the launcher page and the tray offer "Send wake signal". It is only
// ever a tap: nothing here runs by itself except keeping the cached wake details fresh while connected. The details
// (network card address, broadcast address, optional relay URL) are cached sealed with DPAPI like the device token,
// because the relay URL is a secret; they are never logged.
package main

import (
	"context"
	"encoding/json"
	"log"
	"net"
	"path/filepath"
	"time"

	"claudecontrol/internal/board"
	"claudecontrol/internal/devtoken"
	"claudecontrol/internal/wake"
)

const (
	wakeEvery   = time.Hour       // how often the cached details are refreshed while connected
	wakeGiveUp  = 3 * time.Minute // how long to wait for Claude Control to answer after a wake
	wakeLookGap = 5 * time.Second
)

// loadWake opens the cache (nothing cached yet is normal).
func (c *ccw) loadWake(dataDir string) {
	c.wakeStore = &devtoken.Store{Path: filepath.Join(dataDir, "wake.dpapi.json"), P: devtoken.DPAPI{}}
	if s, err := c.wakeStore.Load(c.origin); err == nil {
		if i, err := wake.Parse([]byte(s)); err == nil {
			c.mu.Lock()
			c.wakeInfo = i
			c.mu.Unlock()
			log.Printf("wake: details cached for %q", i.Name)
		}
	}
}

// refreshWake fetches the details from Claude Control (owner only) and caches them when they changed.
func (c *ccw) refreshWake() {
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
	defer cancel()
	i, err := c.client.WakeInfo(ctx)
	if err != nil {
		log.Printf("wake: details not read: %v", shortErr(err)) // errors never carry the relay URL
		return
	}
	c.mu.Lock()
	same := c.wakeInfo == i
	c.wakeInfo = i
	c.mu.Unlock()
	if same {
		return
	}
	b, _ := json.Marshal(i)
	if err := c.wakeStore.Save(c.origin, string(b)); err != nil {
		log.Printf("wake: could not cache the details: %v", err)
		return
	}
	log.Printf("wake: details cached for %q", i.Name)
	c.showWakeButton()
}

// wakeLabel is the words on the wake button and menu item.
const wakeLabel = "Send wake signal"

// showWakeButton shows the button on the launcher page (only while it is the page in the window).
func (c *ccw) showWakeButton() {
	if c.boardShown.Load() || c.win == nil {
		return
	}
	c.win.ExecJS("window.ccwWake&&window.ccwWake(" + jsString(wakeLabel) + ",false)")
}

// showWakeItem shows or hides the tray row: shown while Claude Control cannot be reached.
func (c *ccw) showWakeItem(offline bool) {
	label, busy := wakeLabel, c.waking.Load()
	if busy {
		label = "Sending wake signal…"
		if c.wakeSent.Load() {
			label = "Wake signal sent, waiting…"
		}
	}
	c.eachMenu(func(t *trayMenu) {
		if t.wakeItem != nil {
			t.wakeItem.SetLabel(label).SetEnabled(!busy).SetHidden(!offline && !busy)
		}
	})
}

// wakeSay shows a line on the launcher (when it is the page) and in the tray row.
func (c *ccw) wakeSay(text string, offline bool) {
	if !c.boardShown.Load() && c.win != nil {
		c.win.ExecJS("window.ccwStatus&&window.ccwStatus(" + jsString(text) + "," + map[bool]string{true: "true", false: "false"}[offline] + ",0)")
	}
}

// wakeServer is the Wake tap: send the packet (and the relay when it helps), say "Sending wake signal…", then watch for Claude
// Control to answer, for up to three minutes.
func (c *ccw) wakeServer() {
	if !c.waking.CompareAndSwap(false, true) {
		return
	}
	defer func() {
		c.waking.Store(false)
		c.wakeSent.Store(false)
		c.mu.Lock()
		off := c.state.Offline
		c.mu.Unlock()
		c.showWakeItem(off)
		if !c.boardShown.Load() && c.win != nil {
			c.win.ExecJS("window.ccwWake&&window.ccwWake(" + jsString(wakeLabel) + ",false)")
		}
	}()
	c.mu.Lock()
	info := c.wakeInfo
	c.mu.Unlock()
	if info.Mac == "" {
		c.wakeSay("Connect once at home first, so this PC learns where to send the wake signal.", true)
		c.toast("wake", "Can't send a wake signal yet", "Connect once at home first.", nil)
		return
	}
	c.wakeSay("Sending wake signal…", false)
	if !c.boardShown.Load() && c.win != nil {
		c.win.ExecJS("window.ccwWake&&window.ccwWake(" + jsString("Sending wake signal…") + ",true)")
	}
	c.showWakeItem(true)

	addrs, _ := net.InterfaceAddrs()
	onLAN := wake.OnLAN(info.Broadcast, addrs)
	sendErr := wake.Send(info)
	if sendErr != nil {
		log.Printf("wake: %v", sendErr)
	}
	relayed := false
	if info.Relay != "" && (sendErr != nil || !onLAN) {
		if err := wake.Relay(info.Relay); err != nil {
			log.Printf("wake: %v", err)
		} else {
			relayed = true
		}
	}
	if sendErr != nil && !relayed {
		c.wakeSay("Couldn't send the wake signal from this PC.", true)
		c.toast("wake", "Wake signal not sent", "Try again on the home network.", nil)
		return
	}
	log.Printf("wake: sent (lan=%v relay=%v)", onLAN, relayed)
	c.wakeSent.Store(true)
	c.wakeSay("Wake signal sent. Waiting for an answer…", false)
	if !c.boardShown.Load() && c.win != nil {
		c.win.ExecJS("window.ccwWake&&window.ccwWake(" + jsString("Wake signal sent") + ",true)")
	}
	c.showWakeItem(true)

	deadline := time.Now().Add(wakeGiveUp)
	for time.Now().Before(deadline) {
		time.Sleep(wakeLookGap)
		ctx, cancel := context.WithTimeout(context.Background(), 8*time.Second)
		_, err := c.client.Usage(ctx)
		cancel()
		if err == nil || !board.Unreachable(err) {
			c.toast("wake", "Claude Control is back", "It answered after the wake signal.", nil)
			c.kick()
			return
		}
	}
	c.wakeSay("Claude Control did not answer after 3 minutes. It may be off, or this PC is not on its network. Try again.", true)
	c.toast("wake", "No answer yet", "Claude Control did not answer within 3 minutes of the wake signal.", nil)
}
