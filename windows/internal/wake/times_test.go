package wake

import (
	"sync"
	"testing"
	"time"
)

func TestWasOff(t *testing.T) {
	e := Estimates{Sleep: 30 * time.Second, Off: 2 * time.Minute}
	for _, c := range []struct {
		guessed bool
		took    int
		want    bool
	}{{true, 45, false}, {true, 46, true}, {true, 120, true}, {false, 74, false}, {false, 75, true}, {false, 20, false}} {
		if got := e.WasOff(c.guessed, time.Duration(c.took)*time.Second); got != c.want {
			t.Errorf("guessed off %v, took %ds: %v", c.guessed, c.took, got)
		}
	}
}

func TestLearnConverges(t *testing.T) {
	var m Times
	for i := 0; i < 5; i++ {
		m.Learn(m.Estimates(Info{}), true, 70*time.Second)
		if m.Off != 70 || m.Sleep != 0 {
			t.Fatalf("round %d: %+v", i, m)
		}
	}
	m.Learn(Estimates{Sleep: 30 * time.Second, Off: 2 * time.Minute}, false, 9*time.Second)
	if m.Sleep != 0 {
		t.Errorf("far under the estimate is no wake: %+v", m)
	}
	m.Learn(Estimates{Sleep: 30 * time.Second, Off: 2 * time.Minute}, false, 11*time.Second)
	if m.Sleep != 11 || m.Off != 70 {
		t.Errorf("a quick wake: %+v", m)
	}
}

func TestWatch(t *testing.T) {
	type look struct {
		at             int
		awake, offline bool
	}
	t0 := time.Unix(1_800_000_000, 0)
	for name, c := range map[string]struct {
		arrived bool
		looks   []look
		want    bool
	}{
		"a wake":                  {true, []look{{5, false, false}, {12, false, false}, {14, true, false}}, true},
		"started, then ready":     {true, []look{{5, false, false}, {12, true, false}, {14, true, false}}, true},
		"could not arrive":        {false, []look{{5, false, false}, {12, true, false}}, false},
		"awake all along":         {true, []look{{1, true, false}}, false},
		"awake, not running":      {true, []look{{1, true, false}, {4, true, false}}, false},
		"network lost on the way": {true, []look{{5, false, false}, {12, false, true}, {14, true, false}}, false},
		"this PC slept":           {true, []look{{5, false, false}, {605, true, false}}, false},
		"slept, then more looks":  {true, []look{{5, false, false}, {605, false, false}, {612, true, false}}, false},
		"clock put back":          {true, []look{{5, false, false}, {2, true, false}}, false},
		"no look":                 {true, nil, false},
	} {
		w := Watch{Arrived: c.arrived}
		w.Start(t0)
		for _, l := range c.looks {
			w.Look(t0.Add(time.Duration(l.at)*time.Second), l.awake, l.offline)
		}
		if got := w.Real(); got != c.want {
			t.Errorf("%s: %v", name, got)
		}
	}
}

func TestKeptTogether(t *testing.T) {
	path := t.TempDir() + "/wake-times.json"
	k := Keep(path)
	var wg sync.WaitGroup
	for i := 0; i < 40; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			if err := k.Update(func(t *Times) { t.Seen++ }); err != nil {
				t.Error(err)
			}
		}()
	}
	wg.Wait()
	if got := LoadTimes(path); got.Seen != 40 || got != k.Times() {
		t.Errorf("the file must end on the newest: %+v, in use %+v", got, k.Times())
	}
}
