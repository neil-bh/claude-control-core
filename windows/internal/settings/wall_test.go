package settings

import (
	"path/filepath"
	"reflect"
	"testing"
)

var twoScreens = []Screen{
	{Name: "L", Area: Rect{0, 0, 1920, 1040}, Primary: true},
	{Name: "R", Area: Rect{1920, 0, 2560, 1400}},
}

func TestWallResolveKeepsAGoodPlace(t *testing.T) {
	p := &WallPlace{X: 2000, Y: 100, W: 1200, H: 800, Full: true, Screen: "R"}
	got := p.Resolve(twoScreens)
	want := Placement{X: 2000, Y: 100, W: 1200, H: 800, Full: true, Saved: true}
	if got != want {
		t.Fatalf("got %+v want %+v", got, want)
	}
}

func TestWallResolveNothingSavedCentresOnPrimary(t *testing.T) {
	got := (*WallPlace)(nil).Resolve(twoScreens)
	if got.W != WallDefaultW || got.H != WallDefaultH || got.X != (1920-WallDefaultW)/2 || got.Saved || got.Full {
		t.Fatalf("%+v", got)
	}
	if g := (*WallPlace)(nil).Resolve(nil); g.W != WallDefaultW || g.Saved {
		t.Fatalf("no screens: %+v", g)
	}
}

func TestWallResolveMonitorGone(t *testing.T) {
	// saved on the right monitor, which is unplugged: centred on the primary one, still full screen
	p := &WallPlace{X: 2000, Y: 100, W: 1200, H: 800, Full: true, Screen: "R"}
	got := p.Resolve(twoScreens[:1])
	if got.Saved || !got.Full || got.X != 360 || got.Y != 120 || got.W != 1200 || got.H != 800 {
		t.Fatalf("%+v", got)
	}
}

func TestWallResolveSameMonitorNewLayout(t *testing.T) {
	// the saved bounds are now off every screen, but monitor R still exists (moved): centre on R, not on primary
	moved := []Screen{twoScreens[0], {Name: "R", Area: Rect{0, -1400, 2560, 1400}}}
	p := &WallPlace{X: 2000, Y: 100, W: 1000, H: 600, Screen: "R"}
	got := p.Resolve(moved)
	if got.Saved || got.X != 780 || got.Y != -1000 {
		t.Fatalf("%+v", got)
	}
}

func TestWallResolveTrimsToSmallerScreen(t *testing.T) {
	p := &WallPlace{X: 0, Y: 0, W: 3000, H: 2000}
	got := p.Resolve(twoScreens)
	if !got.Saved || got.W != 1920 || got.H != 1040 {
		t.Fatalf("%+v", got)
	}
}

func TestWallResolveInsane(t *testing.T) {
	for _, p := range []*WallPlace{{W: 10, H: 10}, {X: 99999, W: 500, H: 500}, {W: 50000, H: 500}} {
		if got := p.Resolve(twoScreens); got.Saved {
			t.Errorf("%+v should not be trusted: %+v", p, got)
		}
	}
}

func TestWallNarrowSnappedStripIsKept(t *testing.T) {
	p := &WallPlace{X: 1500, Y: 0, W: 420, H: 1040, Screen: "L"} // snapped to the right edge of monitor 1
	if got := p.Resolve(twoScreens); !got.Saved || got.W != 420 {
		t.Fatalf("%+v", got)
	}
}

func TestScreenOf(t *testing.T) {
	if n := ScreenOf(2100, 50, 500, 500, twoScreens); n != "R" {
		t.Fatal(n)
	}
	if n := ScreenOf(1800, 50, 500, 500, twoScreens); n != "R" { // 120 wide on L, 380 on R: the larger share wins
		t.Fatal(n)
	}
	if n := ScreenOf(9000, 9000, 10, 10, twoScreens); n != "" {
		t.Fatal(n)
	}
}

func TestWallPlacesPersist(t *testing.T) {
	path := filepath.Join(t.TempDir(), "s.json")
	s := Defaults()
	s.WallOnTop = true
	s.Walls = map[string]*WallPlace{"tower": {X: 1, Y: 2, W: 800, H: 600, Full: true, Screen: "R"}, "feed": {X: 5, Y: 6, W: 400, H: 900}}
	if err := Save(path, s); err != nil {
		t.Fatal(err)
	}
	got := Load(path)
	if !reflect.DeepEqual(got.Walls, s.Walls) || !got.WallOnTop {
		t.Fatalf("%+v", got)
	}
	if k := got.WallKeys(); !reflect.DeepEqual(k, []string{"feed", "tower"}) {
		t.Fatal(k)
	}
	// an older settings file (no walls) still loads
	old := Load(filepath.Join(t.TempDir(), "none.json"))
	if old.Walls != nil || old.WallOnTop {
		t.Fatal("defaults")
	}
}
