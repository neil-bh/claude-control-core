package settings

import (
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestDefaultsAndRoundTrip(t *testing.T) {
	p := filepath.Join(t.TempDir(), "x", "settings.json")
	s := Load(p)
	if s.Board != DefaultBoard || !s.CloseToTray || s.UsageAlerts || !s.NeedAlerts {
		t.Fatalf("defaults: %+v", s)
	}
	s.UsageAlerts, s.Window = true, &Window{X: 10, Y: 20, W: 1200, H: 800}
	if err := Save(p, s); err != nil {
		t.Fatal(err)
	}
	if got := Load(p); !got.UsageAlerts || got.Window == nil || got.Window.W != 1200 {
		t.Fatalf("round trip: %+v", got)
	}
	os.WriteFile(p, []byte(`{"usage_alerts":true}`), 0o600)
	if got := Load(p); got.Board != DefaultBoard || !got.CloseToTray || !got.UsageAlerts {
		t.Fatalf("an older file must keep the defaults for what it lacks: %+v", got)
	}
	os.WriteFile(p, []byte(`garbage`), 0o600)
	if got := Load(p); got.Board != DefaultBoard {
		t.Fatal("an unreadable file falls back to the defaults")
	}
}

func TestSaneWindow(t *testing.T) {
	if (&Window{W: 100, H: 100}).Sane() || (*Window)(nil).Sane() || (&Window{X: -32000, Y: -32000, W: 800, H: 600}).Sane() {
		t.Error("tiny, missing, or Windows' minimised position (-32000) must not be restored")
	}
	if !(&Window{X: -8, Y: -8, W: 1936, H: 1056}).Sane() {
		t.Error("a maximised-looking window on the main screen is fine")
	}
}

// A window saved on a second monitor that has since gone must not reopen off-screen.
func TestOnScreen(t *testing.T) {
	laptop := Rect{0, 0, 1920, 1032}
	right := Rect{1920, 0, 2560, 1400}
	w := &Window{X: 2200, Y: 100, W: 1280, H: 860}
	if !w.OnScreen([]Rect{laptop, right}) {
		t.Fatal("on the second monitor while it is there")
	}
	if w.OnScreen([]Rect{laptop}) {
		t.Fatal("the second monitor has gone: off-screen")
	}
	if !(&Window{X: 1700, Y: 50, W: 1280, H: 860}).OnScreen([]Rect{laptop}) {
		t.Fatal("hanging off the right edge but its title bar is grabbable")
	}
	if (&Window{X: 100, Y: -40, W: 1280, H: 860}).OnScreen([]Rect{laptop}) {
		t.Fatal("title bar above the top of the screen")
	}
	if (&Window{X: 100, Y: 1020, W: 1280, H: 860}).OnScreen([]Rect{laptop}) {
		t.Fatal("only a sliver showing at the bottom")
	}
	if !w.OnScreen(nil) {
		t.Fatal("no screens known: trust the saved place")
	}
	if (*Window)(nil).OnScreen([]Rect{laptop}) {
		t.Fatal("nil")
	}
}

func TestQuietHoursPersist(t *testing.T) {
	p := filepath.Join(t.TempDir(), "s.json")
	s := Defaults()
	if s.Quiet.In(time.Now()) {
		t.Fatal("quiet hours are off by default")
	}
	s.Quiet.Start, s.Quiet.End = "22:00", "07:00"
	if err := Save(p, s); err != nil {
		t.Fatal(err)
	}
	if got := Load(p).Quiet; got != s.Quiet {
		t.Errorf("round trip: %+v", got)
	}
}

func TestOldTrayCheckedVersionRoundTrips(t *testing.T) {
	p := filepath.Join(t.TempDir(), "s.json")
	s := Defaults()
	s.OldTrayCheckedVersion = "1.2.3"
	if err := Save(p, s); err != nil {
		t.Fatal(err)
	}
	if got := Load(p).OldTrayCheckedVersion; got != "1.2.3" {
		t.Fatalf("got %q", got)
	}
}
