package settings

// Detached views: the board's pop-out cards (Tower, Live feed, Office, ...) open as their own windows. Each view
// name keeps its last place here, so it comes back where it was, on the same monitor and full screen if it was. All
// of this is pure (no Windows calls), so the clamping rules are tested on Linux.

import "sort"

// WallPlace is where one detached view was: its normal (not full screen) bounds, the monitor it was on, and whether
// it was full screen.
type WallPlace struct {
	X, Y, W, H int
	Full       bool
	Screen     string // the monitor's name when saved (a hint: the bounds decide)
}

// Screen is one monitor: its name, work area, and whether it is the primary one.
type Screen struct {
	Name    string
	Area    Rect
	Primary bool
}

// Default size of a detached view with no saved place.
const (
	WallDefaultW, WallDefaultH = 1100, 700
	wallMinW, wallMinH         = 240, 180 // small on purpose: a card snapped to a screen edge can be narrow
)

// Placement is what to open the window with.
type Placement struct {
	X, Y, W, H int
	Full       bool
	Saved      bool // the saved place was used as it was; false: centred on a screen
}

// Sane says whether a saved place is worth restoring at all.
func (p *WallPlace) Sane() bool {
	return p != nil && p.W >= wallMinW && p.H >= wallMinH && p.W <= 10000 && p.H <= 10000 &&
		p.X > -20000 && p.Y > -20000 && p.X < 30000 && p.Y < 30000
}

func primaryOf(screens []Screen) Screen {
	for _, s := range screens {
		if s.Primary {
			return s
		}
	}
	return screens[0]
}

func clampSize(w, h int, a Rect) (int, int) {
	if a.W > 0 && w > a.W {
		w = a.W
	}
	if a.H > 0 && h > a.H {
		h = a.H
	}
	return w, h
}

func centreIn(w, h int, a Rect) (int, int) { return a.X + (a.W-w)/2, a.Y + (a.H-h)/2 }

// Resolve decides where a detached view opens. A saved place whose title strip can still be grabbed on some screen
// is used as it was (its size only trimmed to that screen's work area, for a changed resolution or scaling). When it
// cannot (a monitor was unplugged, the layout or scaling changed), the window is centred on the monitor it was on if
// that is still there, else on the primary one, at its saved size trimmed to fit; full screen is kept, so it fills
// whichever monitor it lands on. With nothing saved: default size, centred on the primary monitor. With no screens
// known it trusts the saved place.
func (p *WallPlace) Resolve(screens []Screen) Placement {
	if !p.Sane() {
		if len(screens) == 0 {
			return Placement{W: WallDefaultW, H: WallDefaultH}
		}
		a := primaryOf(screens).Area
		w, h := clampSize(WallDefaultW, WallDefaultH, a)
		x, y := centreIn(w, h, a)
		return Placement{X: x, Y: y, W: w, H: h}
	}
	out := Placement{X: p.X, Y: p.Y, W: p.W, H: p.H, Full: p.Full, Saved: true}
	if len(screens) == 0 {
		return out
	}
	rects := make([]Rect, len(screens))
	for i, s := range screens {
		rects[i] = s.Area
	}
	if (&Window{X: p.X, Y: p.Y, W: p.W, H: p.H}).OnScreen(rects) {
		if i := bestScreen(p.X, p.Y, p.W, p.H, screens); i >= 0 {
			out.W, out.H = clampSize(p.W, p.H, screens[i].Area)
		}
		return out
	}
	target := primaryOf(screens)
	for _, s := range screens {
		if p.Screen != "" && s.Name == p.Screen {
			target = s
			break
		}
	}
	out.W, out.H = clampSize(p.W, p.H, target.Area)
	out.X, out.Y = centreIn(out.W, out.H, target.Area)
	out.Saved = false
	return out
}

// bestScreen is the index of the screen a window overlaps most, or -1.
func bestScreen(x, y, w, h int, screens []Screen) int {
	best, area := -1, 0
	for i, s := range screens {
		ox := min(x+w, s.Area.X+s.Area.W) - max(x, s.Area.X)
		oy := min(y+h, s.Area.Y+s.Area.H) - max(y, s.Area.Y)
		if ox > 0 && oy > 0 && ox*oy > area {
			best, area = i, ox*oy
		}
	}
	return best
}

// ScreenOf names the screen a window is on (the one it overlaps most), "" when it is on none.
func ScreenOf(x, y, w, h int, screens []Screen) string {
	if i := bestScreen(x, y, w, h, screens); i >= 0 {
		return screens[i].Name
	}
	return ""
}

// WallKeys is the saved view names, sorted.
func (s Settings) WallKeys() []string {
	var ks []string
	for k := range s.Walls {
		ks = append(ks, k)
	}
	sort.Strings(ks)
	return ks
}
