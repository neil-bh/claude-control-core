package wake

import (
	"encoding/json"
	"os"
	"path/filepath"
	"sync"
	"time"
)

// Times is what this PC remembers between runs to estimate a wake: when it last reached the server, and how long the
// last real wake of each kind took. Nothing secret: whole seconds only.
type Times struct {
	Seen  int64 `json:"seen,omitempty"`  // unix time the server last answered
	Sleep int   `json:"sleep,omitempty"` // seconds, measured
	Off   int   `json:"off,omitempty"`
}

// LoadTimes reads the file; missing or damaged is simply nothing remembered.
func LoadTimes(path string) Times {
	var t Times
	if b, err := os.ReadFile(path); err != nil || json.Unmarshal(b, &t) != nil {
		return Times{}
	}
	return t
}

// Save writes the file in one step, so a crash cannot leave half of it.
func (t Times) Save(path string) error {
	b, err := json.Marshal(t)
	if err != nil {
		return err
	}
	tmp := filepath.Join(filepath.Dir(path), filepath.Base(path)+".new")
	if err := os.WriteFile(tmp, b, 0o600); err != nil {
		return err
	}
	return os.Rename(tmp, path)
}

// SeenAt is when the server last answered; zero when it never has.
func (t Times) SeenAt() time.Time {
	if t.Seen <= 0 {
		return time.Time{}
	}
	return time.Unix(t.Seen, 0)
}

// WasOff says which kind a finished wake was, from the guess made at the start and how long it took. Guessed off, only a
// time close to a wake from sleep says otherwise; guessed asleep, it must be nearer a start from off. (The Android app
// has the same rule.)
func (e Estimates) WasOff(guessedOff bool, took time.Duration) bool {
	e = e.Filled()
	if guessedOff {
		return took > e.Sleep*3/2
	}
	return took >= (e.Sleep+e.Off)/2
}

// Learn keeps how long a wake really took, under the kind it turned out to be. e is what was expected. A time far under
// that is no wake: something else brought the server back.
func (t *Times) Learn(e Estimates, guessedOff bool, took time.Duration) {
	e = e.Filled()
	off := e.WasOff(guessedOff, took)
	kept, expected := &t.Sleep, e.Sleep
	if off {
		kept, expected = &t.Off, e.Off
	}
	if took < minEstimate || took > maxEstimate || took < expected/3 {
		return
	}
	*kept = int(took.Round(time.Second) / time.Second)
}

// Watch follows the looks for an answer during a wait, to tell a wake worth learning from out of one that is not. Arrived
// says the signal could have reached the server.
type Watch struct {
	Arrived bool
	last    time.Time
	looked  bool
	spoilt  bool
}

// lookGap is the longest two looks can be apart while this PC is awake: a look lasts 5 seconds at most, then 2 of rest.
const lookGap = 15 * time.Second

// Start is when the signal had gone.
func (w *Watch) Start(at time.Time) { w.last = at.Round(0) }

// Look notes one look. awake: the server itself answered, whatever it said. offline: this PC's own network was the problem.
func (w *Watch) Look(at time.Time, awake, offline bool) {
	at = at.Round(0) // the wall clock: it also runs while this PC sleeps
	gap := at.Sub(w.last)
	if gap < 0 || gap > lookGap || offline || (awake && !w.looked) {
		w.spoilt = true
	}
	w.last, w.looked = at, true
}

// Real says whether the wait was for a real wake, all of it seen.
func (w *Watch) Real() bool { return w.Arrived && w.looked && !w.spoilt }

// Kept is the Times in use and their file. Safe from several goroutines.
type Kept struct {
	path string
	save sync.Mutex // one write at a time; the copy written is taken inside it, so an older one never lands last
	mu   sync.Mutex
	t    Times
}

func Keep(path string) *Kept { return &Kept{path: path, t: LoadTimes(path)} }

func (k *Kept) Times() Times {
	k.mu.Lock()
	defer k.mu.Unlock()
	return k.t
}

// Update changes the times, and writes them when that changed anything.
func (k *Kept) Update(change func(*Times)) error {
	k.mu.Lock()
	old := k.t
	change(&k.t)
	same := k.t == old
	k.mu.Unlock()
	if same {
		return nil
	}
	k.save.Lock()
	defer k.save.Unlock()
	return k.Times().Save(k.path)
}

// Estimates is what to expect: a real wake seen from here first, then what the server's settings say, then defaults.
func (t Times) Estimates(i Info) Estimates {
	pick := func(measured, told int) time.Duration {
		if measured > 0 {
			return time.Duration(measured) * time.Second
		}
		return time.Duration(told) * time.Second
	}
	return Estimates{
		Sleep:    pick(t.Sleep, i.WakeSeconds),
		Off:      pick(t.Off, i.WakeOffSeconds),
		OffAfter: time.Duration(i.WakeOffAfter) * time.Second,
	}.Filled()
}
