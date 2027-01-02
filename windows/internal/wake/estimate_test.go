package wake

import (
	"testing"
	"time"
)

func TestEstimatesFilled(t *testing.T) {
	if got := (Estimates{}).Filled(); got != (Estimates{DefaultSleep, DefaultOff, DefaultOffAfter}) {
		t.Fatalf("defaults: %+v", got)
	}
	if got := (Estimates{Sleep: time.Hour, Off: time.Second}).Filled(); got.Sleep != DefaultSleep || got.Off != DefaultOff {
		t.Fatalf("absurd values kept: %+v", got)
	}
	if got := (Estimates{Sleep: 3 * time.Minute}).Filled(); got.Off != 3*time.Minute {
		t.Fatalf("off shorter than sleep: %+v", got)
	}
}

func TestProbablyOff(t *testing.T) {
	now := time.Unix(1_800_000_000, 0)
	e := Estimates{OffAfter: time.Hour}
	for _, c := range []struct {
		seen time.Time
		want bool
	}{{time.Time{}, false}, {now.Add(time.Hour), false}, {now.Add(-59 * time.Minute), false}, {now.Add(-time.Hour), true}} {
		if got := e.ProbablyOff(c.seen, now); got != c.want {
			t.Errorf("%v: %v", c.seen, got)
		}
	}
}

func TestProgress(t *testing.T) {
	e := Estimates{Sleep: 20 * time.Second, Off: 100 * time.Second}
	if p := e.At(false, 5*time.Second); p.Off || p.Left != 15*time.Second || p.Part != 0.25 || p.Overdue {
		t.Errorf("sleep: %+v", p)
	}
	if p := e.At(false, 20*time.Second); !p.Off || p.Left != 80*time.Second || p.Overdue {
		t.Errorf("sleep that ran over: %+v", p)
	}
	if p := e.At(true, 200*time.Second); p.Left != 0 || !p.Overdue || p.Part >= 1 {
		t.Errorf("overdue: %+v", p)
	}
	if g := e.GiveUp(); g != 200*time.Second {
		t.Errorf("give up: %v", g)
	}
	if s := Clock(64100 * time.Millisecond); s != "1:05" {
		t.Errorf("clock: %s", s)
	}
}

func TestAbout(t *testing.T) {
	for in, want := range map[time.Duration]string{0: "5 seconds", 22 * time.Second: "20 seconds", 30 * time.Second: "30 seconds", 54 * time.Second: "55 seconds",
		56 * time.Second: "1 minute", 70 * time.Second: "1 minute", 90 * time.Second: "1½ minutes", 2 * time.Minute: "2 minutes", 170 * time.Second: "3 minutes"} {
		if got := About(in); got != want {
			t.Errorf("About(%v) = %q, want %q", in, got, want)
		}
	}
}

func TestView(t *testing.T) {
	e := Estimates{Sleep: 30 * time.Second, Off: 2 * time.Minute}
	for _, c := range []struct {
		off                      bool
		at                       time.Duration
		phase                    Phase
		title, note, clock, tray string
	}{
		{false, 6 * time.Second, Waiting, "Waking my-server", "It was probably asleep. Back in about 30 seconds.", "0:24", "Waking the server… about 0:25"},
		{true, 10 * time.Second, Waiting, "Starting my-server", "It looks switched off, so this takes about 2 minutes.", "1:50", "Waking the server… about 1:50"},
		{false, 30 * time.Second, Waiting, "Starting my-server", "Not back yet, so it was probably switched off. About 1½ minutes more.", "1:30", "Waking the server… about 1:30"},
		{true, 140*time.Second + 900*time.Millisecond, Overdue, "Taking longer than usual", "Still trying. Some starts take a few minutes.", "+0:20", "Waking the server… taking longer than usual"},
	} {
		v := e.View("my-server", c.off, c.at)
		if v.Phase != c.phase || v.Title != c.title || v.Note != c.note || v.Clock != c.clock {
			t.Errorf("%v %v: %+v", c.off, c.at, v)
		}
		if got := e.TrayLabel(c.off, c.at); got != c.tray {
			t.Errorf("%v %v: tray %q", c.off, c.at, got)
		}
	}
	// the words hold still while the clock runs
	if a, b := e.View("x", false, time.Second), e.View("x", false, 20*time.Second); a.Title != b.Title || a.Note != b.Note || a.Clock == b.Clock {
		t.Errorf("%+v / %+v", a, b)
	}
}

func TestTimes(t *testing.T) {
	path := t.TempDir() + "/wake-times.json"
	if got := LoadTimes(path); got != (Times{}) {
		t.Fatalf("missing file: %+v", got)
	}
	var m Times
	m.Seen = 1_800_000_000
	m.Learn(Estimates{}, false, 22400*time.Millisecond)
	m.Learn(Estimates{}, true, time.Hour) // not believable: not kept
	if err := m.Save(path); err != nil {
		t.Fatal(err)
	}
	got := LoadTimes(path)
	if got != m || got.Sleep != 22 || got.Off != 0 {
		t.Fatalf("kept: %+v", got)
	}
	e := got.Estimates(Info{WakeSeconds: 40, WakeOffSeconds: 90, WakeOffAfter: 3600})
	if e != (Estimates{22 * time.Second, 90 * time.Second, time.Hour}) {
		t.Fatalf("estimates: %+v", e)
	}
}
