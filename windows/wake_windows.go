//go:build windows

// Wake-on-LAN: while Claude Control cannot be reached, the launcher page and the tray offer "Wake the Server". It is only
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

	"claudecontrol/internal/conn"
	"claudecontrol/internal/devtoken"
	"claudecontrol/internal/wake"
)

const (
	wakeEvery   = time.Hour               // how often the cached details are refreshed while connected
	wakeLookGap = 2 * time.Second         // between looks for an answer after a wake
	wakeBackFor = 1100 * time.Millisecond // how long "is back" shows before Claude Control opens
)

// loadWake opens the cache (nothing cached yet is normal).
func (c *ccw) loadWake(dataDir string) {
	c.wakeTimes = wake.Keep(filepath.Join(dataDir, "wake-times.json"))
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
		log.Printf("wake: details not read: %v", err) // errors never carry the relay URL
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
}

// sawServer notes that the server answered just now: how long ago that was is the only clue to asleep or switched off.
func (c *ccw) sawServer() {
	now := time.Now().Unix()
	c.keepTimes(func(t *wake.Times) {
		if now-t.Seen >= 60 || now < t.Seen {
			t.Seen = now
		}
	})
}

func (c *ccw) keepTimes(change func(*wake.Times)) {
	if err := c.wakeTimes.Update(change); err != nil {
		log.Printf("wake: times not kept: %v", err)
	}
}

// wakeSay puts the wake on the launcher, and in the tray when its words change there.
func (c *ccw) wakeSay(s screen, tray string) {
	c.mu.Lock()
	c.wakeScr = &s
	changed := c.state.Waking != tray
	c.state.Waking = tray
	st := c.state
	c.mu.Unlock()
	c.paint()
	if changed {
		c.refreshTray(st)
	}
}

// stopWaiting ends the countdown. The signal has gone: the server may still wake.
func (c *ccw) stopWaiting() {
	c.mu.Lock()
	stop := c.wakeStop
	c.mu.Unlock()
	if stop != nil {
		stop()
	}
}

// look asks Claude Control once how things are.
func (c *ccw) look(ctx context.Context) conn.View {
	ctx, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()
	_, err := c.client.Usage(ctx)
	return c.sort(err)
}

// wakeServer is the Wake the Server tap: send the packet (and the relay when it helps), count down to when the server
// should answer, and open Claude Control when it does.
func (c *ccw) wakeServer() {
	if !c.waking.CompareAndSwap(false, true) {
		return
	}
	ctx, stop := context.WithCancel(context.Background())
	name := c.name()
	c.mu.Lock()
	c.wakeStop, c.held = stop, false // About and help… stays up if it was asked for: the wake shows in it
	info := c.wakeInfo
	c.mu.Unlock()
	times := c.wakeTimes.Times()
	c.wakeSay(wakeScreen(wake.ViewSending(name)), wake.TraySending)
	if !c.boardShown.Load() || !c.draft.Load() {
		c.showLauncher() // with unsent typing on the page, leave it there: the tray shows the countdown
	}

	var left *screen // what stays on the launcher when it did not come back
	back := false
	defer func() {
		stop()
		c.mu.Lock()
		c.wakeScr, c.wakeStop, c.state.Waking = left, nil, ""
		st := c.state
		c.mu.Unlock()
		c.waking.Store(false)
		c.refreshTray(st)
		if back {
			c.showBoard(false)
			c.reloadDetached()
		}
		c.paint()
		c.kick()
	}()
	end := func(s screen) { left = &s }

	if info.Mac == "" {
		end(notLearntScreen(name))
		return
	}
	est := times.Estimates(info)
	began := time.Now()
	off := est.ProbablyOff(times.SeenAt(), began)
	addrs, _ := net.InterfaceAddrs()
	onLAN := wake.OnLAN(info.Broadcast, addrs)
	sendErr := wake.Send(info)
	if sendErr != nil {
		log.Printf("wake: %v", sendErr)
	}
	relayed := false
	if info.Relay != "" && (sendErr != nil || !onLAN) {
		if err := wake.Relay(ctx, info.Relay); err != nil {
			log.Printf("wake: %v", err)
		} else {
			relayed = true
		}
	}
	if ctx.Err() != nil {
		return
	}
	if sendErr != nil && !relayed {
		end(notSentScreen())
		return
	}
	log.Printf("wake: sent (lan=%v relay=%v, probably off=%v)", onLAN, relayed, off)
	watch := wake.Watch{Arrived: relayed || (sendErr == nil && onLAN)}
	watch.Start(time.Now())

	seen := make(chan conn.View, 1)
	go func() {
		for {
			v := c.look(ctx)
			if ctx.Err() != nil {
				return
			}
			select {
			case seen <- v:
			case <-ctx.Done():
				return
			}
			select {
			case <-ctx.Done():
				return
			case <-c.wakeLook:
			case <-time.After(wakeLookGap):
			}
		}
	}()
	tick := time.NewTicker(time.Second)
	defer tick.Stop()
	var last conn.View
	for {
		select {
		case <-ctx.Done():
			log.Printf("wake: stopped waiting after %v", time.Since(began).Round(time.Second))
			if last.Title != "" {
				c.setConn(last)
			}
			return
		case last = <-seen:
			watch.Look(time.Now(), last.Awake, last.State == conn.Offline || (last.State == conn.Wrong && !last.Awake))
			if !last.Opens {
				if last.State == conn.Wrong && !last.Retry { // a certificate: waiting longer will not change it
					c.setConn(last)
					return
				}
				continue // no answer, or the server is up and Claude Control is still starting
			}
			took := time.Since(began)
			log.Printf("wake: answered after %v", took.Round(time.Second))
			c.keepTimes(func(t *wake.Times) {
				if watch.Real() {
					t.Learn(est, off, took)
				}
				t.Seen = time.Now().Unix()
			})
			c.setConn(last)
			c.wakeSay(wakeScreen(wake.ViewBack(name)), "")
			c.toast("wake", name+" is back", "Claude Control is ready.", nil)
			time.Sleep(wakeBackFor)
			back = true
			return
		case <-tick.C:
			waited := time.Since(began)
			if waited >= est.GiveUp() {
				log.Printf("wake: gave up after %v (last: %s)", waited.Round(time.Second), last.State)
				if last.Title != "" {
					c.setConn(last)
				}
				if !last.Awake && last.State != conn.Offline { // else say that instead: it woke without Claude Control, or this PC lost its network
					end(gaveUpScreen(name, info.Relay != ""))
				}
				c.toast("wake", name+" didn't answer", "Open Claude Control to try again.", nil)
				return
			}
			c.wakeSay(wakeScreen(est.View(name, off, waited)), est.TrayLabel(off, waited))
		}
	}
}

func (c *ccw) setConn(v conn.View) {
	c.mu.Lock()
	c.conn, c.state.Status = v, v.Title
	c.mu.Unlock()
}
