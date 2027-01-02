// Package usage reads the board's GET /api/usage reply and turns it into what the tray shows: the colour band,
// the tooltip, the menu's lines, and the alerts (a limit crossing 70% or 90%, a session newly waiting on the owner).
// Pure Go: everything here is tested on Linux.
package usage

import (
	"encoding/json"
	"errors"
	"fmt"
	"math"
	"time"
	_ "time/tzdata" // a zone database on a Windows PC, whatever its own holds
)

// Window is one limit window as the board reports it (board_usage.window, the light shape without "hist").
type Window struct {
	Pct     *float64 `json:"pct"`
	Reset   *float64 `json:"reset"`
	Start   *float64 `json:"start"`
	Span    float64  `json:"span"`
	RateH   *float64 `json:"rate_h"`
	Eta     *float64 `json:"eta"`
	AtReset *float64 `json:"at_reset"`
}

// Waiting is one session waiting on the owner.
type Waiting struct {
	Project string  `json:"project"`
	Who     string  `json:"who"`
	What    string  `json:"what"`
	Since   float64 `json:"since"` // when the wait began (Unix seconds; 0 when the board does not say)
}

// Sessions counts the board's sessions by state.
type Sessions struct {
	Needs   int `json:"needs"`
	Working int `json:"working"`
	Idle    int `json:"idle"`
	Total   int `json:"total"`
}

// Reading is the reply of GET /api/usage.
type Reading struct {
	OK       bool      `json:"ok"`
	Now      float64   `json:"now"`
	FH       *Window   `json:"fh"`
	SD       *Window   `json:"sd"`
	Age      *float64  `json:"age"`
	Stale    bool      `json:"stale"`
	Sessions Sessions  `json:"sessions"`
	Needs    []Waiting `json:"needs"`
}

// Parse reads a reply. A reply that is not the board's (no "ok": true) is an error, not a zero reading.
func Parse(b []byte) (Reading, error) {
	var r Reading
	if err := json.Unmarshal(b, &r); err != nil {
		return Reading{}, fmt.Errorf("Claude Control's usage reply is not JSON: %w", err)
	}
	if !r.OK {
		return Reading{}, errors.New("Claude Control's usage reply does not say ok")
	}
	for _, w := range []*Window{r.FH, r.SD} {
		if w != nil && w.Pct != nil && (math.IsNaN(*w.Pct) || *w.Pct < 0) {
			w.Pct = nil
		}
	}
	return r, nil
}

// Band is the colour a reading is drawn in, as the board's rings: blue under 70%, amber from 70%, red from 90%,
// grey when there is no reading, it is old, or the board cannot be reached.
type Band int

const (
	Idle Band = iota
	Accent
	Warn
	Need
)

func (b Band) String() string { return [...]string{"idle", "accent", "warn", "need"}[b] }

// BandOf is the band for a percentage (nil: no reading).
func BandOf(pct *float64, stale bool) Band {
	switch {
	case pct == nil || stale:
		return Idle
	case *pct >= 90:
		return Need
	case *pct >= 70:
		return Warn
	}
	return Accent
}

// State is everything the tray draws from: the last good reading (if any) and whether the board answered lately.
type State struct {
	Reading *Reading
	Offline bool   // the last poll failed
	Status  string // the connection in plain words ("Connected to my-server"), never a raw error
	Waking  string // while Wake the Server is being followed: "Waking the server… about 0:25"
	Shares  int    // "Shared with you" items the owner has not looked at (-1: not known)
}

// Limit is one of the two limits Claude has: the 5-hour (session) one and the weekly one. There is no monthly limit.
type Limit int

const (
	FiveHour Limit = iota
	Weekly
)

// Name is the limit as the tray says it.
func (l Limit) Name() string {
	if l == Weekly {
		return "Weekly"
	}
	return "5-hour"
}

// Window is the limit's window in the reading, or nil.
func (s State) Window(l Limit) *Window {
	if s.Reading == nil {
		return nil
	}
	if l == Weekly {
		return s.Reading.SD
	}
	return s.Reading.FH
}

// Now is the clock (tests replace it).
var Now = time.Now

// Pct is the limit's % to draw, or nil. A window whose reset time has passed shows 0: the limit has started again,
// and the board's figure only refreshes when a Claude session next runs (the owner, 18 Nov: the icons "go grey after a
// while" because the reading ages while no session is working, not because the number is wrong).
func (s State) Pct(l Limit) *float64 {
	if w := s.Window(l); w != nil {
		if w.Pct != nil && w.Reset != nil && float64(Now().Unix()) >= *w.Reset {
			z := 0.0
			return &z
		}
		return w.Pct
	}
	return nil
}

// BandOf is the colour band of one limit's tray icon. It keeps the colour of the last known value when that reading is
// old or the board is out of reach (nothing new is being used while no session runs, and a passed reset reads as 0);
// grey only when there has never been a reading. The tooltip says how old the figure is.
func (s State) BandOf(l Limit) Band {
	if s.Reading == nil {
		return Idle
	}
	return BandOf(s.Pct(l), false)
}

// ---------------------------------------------------------------------------------------------- time and words

// Zone names the time zone every time is shown in (reset times, quiet hours), for example "Europe/London".
// Empty (the default) means this PC's own zone. Build-time setting:
// -ldflags "-X claudecontrol/internal/usage.Zone=Europe/London".
var Zone = ""

var zone = loadZone()

func loadZone() *time.Location {
	if Zone != "" {
		if l, err := time.LoadLocation(Zone); err == nil {
			return l
		}
	}
	return time.Local
}

// London is kept as the name of the display zone (see Zone); it is the PC's own zone unless Zone is set.
func London() *time.Location { return zone }

func epoch(f float64) time.Time { return time.Unix(int64(math.Floor(f)), 0).In(zone) }

// ---------------------------------------------------------------------------------------------- alerts

// ---------------------------------------------------------------------------------------------- shares

// ShareItem is the part of a "Shared with you" item the count needs (from GET /api/state's "shares").
type ShareItem struct {
	Kind     string  `json:"kind"`
	TS       float64 `json:"ts"`
	Answered *bool   `json:"answered"`
}

// SharesCount is what the menu shows beside "Shared with you": items newer than the last time the owner opened it from
// here, plus questions still waiting for an answer. state is the reply of GET /api/state.
func SharesCount(state []byte, seen float64) (int, error) {
	var s struct {
		Shares struct {
			Ready bool        `json:"ready"`
			Items []ShareItem `json:"items"`
		} `json:"shares"`
	}
	if err := json.Unmarshal(state, &s); err != nil {
		return -1, err
	}
	if !s.Shares.Ready {
		return -1, nil
	}
	n := 0
	for _, it := range s.Shares.Items {
		open := it.Kind == "question" && it.Answered != nil && !*it.Answered
		if open || it.TS > seen {
			n++
		}
	}
	return n, nil
}

// SessionPath is the board path of one project's own page ("/?p=<id>"), or "/" when the id is not a plain project id.
func SessionPath(project string) string {
	if project == "" {
		return "/"
	}
	for _, r := range project {
		if !(r >= 'a' && r <= 'z' || r >= 'A' && r <= 'Z' || r >= '0' && r <= '9' || r == '-' || r == '_' || r == '.') {
			return "/"
		}
	}
	return "/?p=" + project
}

// Working is how many sessions are working now (0 when the reading is missing or the board is out of reach).
func (s State) Working() int {
	if s.Reading == nil || s.Offline {
		return 0
	}
	return s.Reading.Sessions.Working
}

// OldestWait is how long the longest-waiting session has waited, in seconds, from the board's own clock. ok is false
// when no waiting session carries a start time.
func OldestWait(r *Reading) (sec float64, ok bool) {
	if r == nil {
		return 0, false
	}
	for _, n := range r.Needs {
		if n.Since > 0 && r.Now >= n.Since && (!ok || r.Now-n.Since > sec) {
			sec, ok = r.Now-n.Since, true
		}
	}
	return sec, ok
}

// Activity is what the sessions are doing, as far as the tray can tell: the one fact the icon badge shows.
type Activity int

const (
	ActIdle         Activity = iota // nothing working, nothing waiting
	ActWorking                      // at least one session is working
	ActNeeds                        // at least one session waits on you (wins over working)
	ActDisconnected                 // the board cannot be reached
)

func (a Activity) String() string {
	return [...]string{"idle", "working", "needs", "disconnected"}[a]
}

// ActivityOf is the tray's activity state for a reading.
func ActivityOf(s State) Activity {
	switch {
	case s.Offline:
		return ActDisconnected
	case s.Reading == nil:
		return ActIdle
	case s.Reading.Sessions.Needs > 0:
		return ActNeeds
	case s.Reading.Sessions.Working > 0:
		return ActWorking
	}
	return ActIdle
}
