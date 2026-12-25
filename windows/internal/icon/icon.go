// Package icon draws the two tray icons at run time, in the manner of claude-usage-widget
// (github.com/SlavomirDurej/claude-usage-widget): one for the 5-hour limit and one for the weekly limit, each a
// filled rounded tile coloured by the value it shows (the owner, 18 Nov): green up to 50%, blending to amber at 70% and to
// red at 90% and over, the same scale for both limits (the tooltip says which is which); grey with no reading, an old
// reading, or no board. White on a saturated tile reads the same on a light or a dark
// taskbar, so one image serves both.
//
// Every size Windows asks for (16 px at 100% scaling, 20 at 125%, 24 at 150%, 32 at 200%, and the larger ones)
// is drawn natively rather than scaled, with 4x4 supersampling, and all are packed into one .ico so Windows picks
// the exact one. Digits are seven-segment strokes: they stay legible at 16 px where a font hints to mush.
// 100% and over shows "!!"; no reading shows a dash. Pure Go (image/png only): tested and previewed on Linux.
package icon

import (
	"bytes"
	"encoding/binary"
	"image"
	"image/color"
	"image/png"
	"math"
	"strconv"
	"sync"

	"claudecontrol/internal/usage"
)

// Sizes are the sizes packed into a tray icon.
var Sizes = []int{16, 20, 24, 32, 40, 48, 64}

// Tile colours. Each is dark enough for white digits (contrast 3.6:1 or more) and saturated enough to stand out on
// a light (#eeeeee) or a dark (#1f1f1f) taskbar.
var (
	green = rgb(0x24854a) // up to 50%
	amber = rgb(0xb56b00) // 70% and over
	red   = rgb(0xd03b3b) // 90% and over (the board's "need" red)
	grey  = rgb(0x687083) // no reading, an old one, or no board
	white = color.RGBA{0xff, 0xff, 0xff, 0xff}
)

func rgb(v uint32) color.RGBA { return color.RGBA{uint8(v >> 16), uint8(v >> 8), uint8(v), 0xff} }

// Face is what one icon shows.
type Face struct {
	Limit usage.Limit // which limit (the tooltip names it; the colour is by value)
	Pct   *float64    // the %, nil for none
	Band  usage.Band  // the level
	Badge Badge       // the activity dot in the tile's corner (none when idle)
	Pulse bool        // the light frame of the "sessions are working" pulse (the tile is a little brighter)
}

// Badge is the small dot in the top-right corner: it says what the sessions are doing, apart from the usage number.
// Working has no dot (the tile pulses instead), idle has none either: a calm icon is a quiet one.
type Badge int

const (
	BadgeNone         Badge = iota
	BadgeNeeds              // a session waits on you: a bright orange dot with a white ring
	BadgeDisconnected       // the board cannot be reached: a hollow ring
)

// BadgeOf maps the tray's activity to a badge.
func BadgeOf(a usage.Activity) Badge {
	switch a {
	case usage.ActNeeds:
		return BadgeNeeds
	case usage.ActDisconnected:
		return BadgeDisconnected
	}
	return BadgeNone
}

var orange = rgb(0xff9a1f)

// FaceOf is the face of one limit's icon for a tray state.
func FaceOf(s usage.State, l usage.Limit) Face {
	f := Face{Limit: l, Band: s.BandOf(l), Badge: BadgeOf(usage.ActivityOf(s))}
	f.Pct = s.Pct(l) // the last known figure, also when old or the board is out of reach (the tooltip says so)
	return f
}

// Colour is the tile's colour, by the value shown: green to 50%, blending to amber at 70%, then to red at 90%.
func (f Face) Colour() color.RGBA {
	if f.Pct == nil || f.Band == usage.Idle {
		return grey
	}
	if f.Pulse {
		g := f
		g.Pulse = false
		return mix(g.Colour(), white, 0.22)
	}
	p := *f.Pct
	switch {
	case p <= 50:
		return green
	case p < 70:
		return mix(green, amber, (p-50)/20)
	case p < 90:
		return mix(amber, red, (p-70)/20)
	}
	return red
}

func mix(a, b color.RGBA, t float64) color.RGBA {
	l := func(x, y uint8) uint8 { return uint8(float64(x) + (float64(y)-float64(x))*t + 0.5) }
	return color.RGBA{l(a.R, b.R), l(a.G, b.G), l(a.B, b.B), 0xff}
}

// Text is what goes on the tile: the whole percentage, "!!" at 100% and over (three digits do not fit), "-" with no
// reading.
func (f Face) Text() string {
	switch {
	case f.Pct == nil:
		return "-"
	case *f.Pct >= 99.5:
		return "!!"
	}
	return strconv.Itoa(int(math.Round(*f.Pct)))
}

// Key identifies what the icon looks like, to skip redrawing an unchanged one.
func (f Face) Key() string {
	k := f.Text() + "|" + strconv.Itoa(int(f.Limit)) + "|" + f.Band.String()
	if f.Pulse {
		k += "|pulse"
	}
	if f.Badge != BadgeNone {
		k += "|badge" + strconv.Itoa(int(f.Badge))
	}
	return k
}

// ---------------------------------------------------------------------------------------------- shapes

type pt struct{ x, y float64 }

type shape interface{ in(p pt) bool }

// bar is an axis-aligned stroke from a to b, r either side and past each end (square caps: crisp at 16 px).
type bar struct {
	a, b pt
	r    float64
}

func (c bar) in(p pt) bool {
	x0, x1 := math.Min(c.a.x, c.b.x)-c.r, math.Max(c.a.x, c.b.x)+c.r
	y0, y1 := math.Min(c.a.y, c.b.y)-c.r, math.Max(c.a.y, c.b.y)+c.r
	return p.x >= x0 && p.x <= x1 && p.y >= y0 && p.y <= y1
}

// disc is a filled circle (the badge).
type disc struct {
	c pt
	r float64
}

func (d disc) in(p pt) bool { return math.Hypot(p.x-d.c.x, p.y-d.c.y) <= d.r }

// BadgeGeometry is the badge's centre and radius for a size: top-right, about a quarter of the tile.
func BadgeGeometry(size int) (cx, cy, r float64) {
	s := float64(size)
	r = math.Max(3, math.Round(s*0.2))
	return s - r - 0.5, r + 0.5, r
}

type layer struct {
	shapes []shape
	col    color.RGBA
	alpha  float64 // 0..1
}

// ---------------------------------------------------------------------------------------------- digits

// Seven segments: a top, b top right, c bottom right, d bottom, e bottom left, f top left, g middle.
var segs = map[rune]string{
	'0': "abcdef", '1': "bc", '2': "abged", '3': "abgcd", '4': "fgbc", '5': "afgcd",
	'6': "afgedc", '7': "abc", '8': "abcdefg", '9': "abcdfg", '-': "g",
}

// mid is the centre of a vertical stroke of radius r at x, on the pixel grid: a pixel's middle for an odd width,
// a pixel edge for an even one, so the stroke covers whole pixels.
func mid(x, r float64) float64 {
	if int(math.Round(2*r))%2 == 1 {
		return math.Floor(x) + 0.5
	}
	return math.Round(x)
}

func glyph(ch rune, x, y, w, h, r float64) []shape {
	if ch == '!' {
		cx := mid(x+w/2, r)
		return []shape{bar{pt{cx, y}, pt{cx, y + h - 4*r}, r}, bar{pt{cx, y + h}, pt{cx, y + h}, r}}
	}
	if ch == '1' { // one bar in the middle of the digit's box: the right-hand pair alone looks like a gap
		cx := mid(x+w/2, r)
		return []shape{bar{pt{cx, y}, pt{cx, y + h}, r}}
	}
	var out []shape
	m := y + h/2
	L, R, T, B := x, x+w, y, y+h
	for _, s := range segs[ch] {
		switch s {
		case 'a':
			out = append(out, bar{pt{L, T}, pt{R, T}, r})
		case 'b':
			out = append(out, bar{pt{R, T}, pt{R, m}, r})
		case 'c':
			out = append(out, bar{pt{R, m}, pt{R, B}, r})
		case 'd':
			out = append(out, bar{pt{L, B}, pt{R, B}, r})
		case 'e':
			out = append(out, bar{pt{L, m}, pt{L, B}, r})
		case 'f':
			out = append(out, bar{pt{L, T}, pt{L, m}, r})
		case 'g':
			out = append(out, bar{pt{L, m}, pt{R, m}, r})
		}
	}
	return out
}

// rrect is a rounded rectangle (the tile).
type rrect struct {
	x0, y0, x1, y1, r float64
}

func (q rrect) in(p pt) bool {
	if p.x < q.x0 || p.x > q.x1 || p.y < q.y0 || p.y > q.y1 {
		return false
	}
	cx := math.Max(q.x0+q.r, math.Min(p.x, q.x1-q.r))
	cy := math.Max(q.y0+q.r, math.Min(p.y, q.y1-q.r))
	return math.Hypot(p.x-cx, p.y-cy) <= q.r
}

// metrics are the pixel measures for one size: the tile's corner radius, the digit box, the stroke. Hand-tuned for
// the small sizes (where a half pixel decides whether a stroke is crisp), proportional above.
type metrics struct {
	corner, dh, dw, gap, stroke float64
}

func measure(size int) metrics {
	// dw, dh and gap are between stroke centres; a glyph is dw+stroke pixels wide, and gap-stroke pixels apart
	switch size {
	// digits fill the tile almost edge to edge (the owner, 18 Nov: "improve the readability"): taller digits at every size
	// (14 of 16 px), wider wherever a pixel of margin allows; digit heights even so the
	// middle stroke lands on whole pixels; corners kept small so no stroke is clipped
	case 16:
		return metrics{corner: 1.5, dw: 4, dh: 12, gap: 3, stroke: 2}
	case 20:
		return metrics{corner: 2, dw: 6, dh: 14, gap: 4, stroke: 2}
	case 24:
		return metrics{corner: 2.5, dw: 7, dh: 16, gap: 5, stroke: 3}
	case 32:
		return metrics{corner: 3, dw: 10, dh: 22, gap: 6, stroke: 4}
	case 40:
		return metrics{corner: 4, dw: 12, dh: 28, gap: 8, stroke: 5}
	case 48:
		return metrics{corner: 5, dw: 15, dh: 34, gap: 9, stroke: 6}
	}
	s := float64(size)
	return metrics{corner: s * 0.15, dh: s * 0.58, dw: s * 0.25, gap: s * 0.19, stroke: math.Round(s * 0.125)}
}

// ---------------------------------------------------------------------------------------------- drawing

// Render draws one size.
func Render(f Face, size int) *image.NRGBA {
	s := float64(size)
	m := measure(size)
	layers := []layer{{shapes: []shape{rrect{0, 0, s, s, m.corner}}, col: f.Colour(), alpha: 1}}

	// the number, centred
	text := f.Text()
	n := float64(len([]rune(text)))
	dw, gap := m.dw, m.gap
	if text == "!!" {
		dw, gap = 0, m.gap+m.dw/2
	}
	total := n*dw + (n-1)*gap
	x0 := s/2 - total/2
	y0 := s/2 - m.dh/2
	// stroke centres on the pixel grid, so a stroke covers whole pixels: an odd width centres on a pixel's middle,
	// an even one on a pixel edge
	if int(m.stroke)%2 == 1 {
		x0, y0 = math.Floor(x0)+0.5, math.Floor(y0)+0.5
	} else {
		x0, y0 = math.Round(x0), math.Round(y0)
	}
	var digits []shape
	for i, ch := range text {
		digits = append(digits, glyph(ch, x0+float64(i)*(dw+gap), y0, dw, m.dh, m.stroke/2)...)
	}
	layers = append(layers, layer{shapes: digits, col: white, alpha: 1})
	if f.Badge != BadgeNone {
		cx, cy, r := BadgeGeometry(size)
		ring := disc{pt{cx, cy}, r}
		switch f.Badge {
		case BadgeNeeds:
			layers = append(layers, layer{shapes: []shape{ring}, col: white, alpha: 1},
				layer{shapes: []shape{disc{pt{cx, cy}, r - math.Max(1, r*0.3)}}, col: orange, alpha: 1})
		case BadgeDisconnected: // hollow: a white ring round a dark centre
			layers = append(layers, layer{shapes: []shape{ring}, col: white, alpha: 1},
				layer{shapes: []shape{disc{pt{cx, cy}, r - math.Max(1, r*0.4)}}, col: rgb(0x3a4152), alpha: 1})
		}
	}
	return raster(size, layers)
}

const ss = 4 // supersamples per pixel, per axis

func raster(size int, layers []layer) *image.NRGBA {
	img := image.NewNRGBA(image.Rect(0, 0, size, size))
	for y := 0; y < size; y++ {
		for x := 0; x < size; x++ {
			var r, g, b, a float64 // premultiplied
			for _, l := range layers {
				cov := 0
				for sy := 0; sy < ss; sy++ {
					for sx := 0; sx < ss; sx++ {
						p := pt{float64(x) + (float64(sx)+0.5)/ss, float64(y) + (float64(sy)+0.5)/ss}
						for _, sh := range l.shapes {
							if sh.in(p) {
								cov++
								break
							}
						}
					}
				}
				k := float64(cov) / (ss * ss)
				if k == 0 {
					continue
				}
				al := k * l.alpha
				r = float64(l.col.R)/255*al + r*(1-al)
				g = float64(l.col.G)/255*al + g*(1-al)
				b = float64(l.col.B)/255*al + b*(1-al)
				a = al + a*(1-al)
			}
			if a > 0 {
				img.SetNRGBA(x, y, color.NRGBA{uint8(math.Round(r / a * 255)), uint8(math.Round(g / a * 255)), uint8(math.Round(b / a * 255)), uint8(math.Round(a * 255))})
			}
		}
	}
	return img
}

// ICO is the tray icon: every size in Sizes, each a PNG, in one .ico (Windows picks the size it needs).
func ICO(f Face) ([]byte, error) {
	var pngs [][]byte
	for _, s := range Sizes {
		var b bytes.Buffer
		if err := png.Encode(&b, Render(f, s)); err != nil {
			return nil, err
		}
		pngs = append(pngs, b.Bytes())
	}
	return PackICO(Sizes, pngs)
}

// Cache holds rendered .ico bytes by Face.Key(), so a face seen before (the two pulse frames, a band seen earlier)
// is not rendered again. Bounded: when full it is emptied, which only costs a re-render.
type Cache struct {
	mu     sync.Mutex
	m      map[string][]byte
	render func(Face) ([]byte, error)
}

// CacheMax is how many icons a Cache keeps.
const CacheMax = 24

// NewCache makes a Cache over ICO.
func NewCache() *Cache { return &Cache{m: map[string][]byte{}, render: ICO} }

// Get is ICO(f), from the cache when this face was drawn before. The bytes are shared: do not modify them.
func (c *Cache) Get(f Face) ([]byte, error) {
	k := f.Key()
	c.mu.Lock()
	b, ok := c.m[k]
	c.mu.Unlock()
	if ok {
		return b, nil
	}
	b, err := c.render(f)
	if err != nil {
		return nil, err
	}
	c.mu.Lock()
	if len(c.m) >= CacheMax {
		c.m = map[string][]byte{}
	}
	c.m[k] = b
	c.mu.Unlock()
	return b, nil
}

// PackICO wraps PNG images into an .ico file (PNG entries: Windows Vista and later).
func PackICO(sizes []int, pngs [][]byte) ([]byte, error) {
	var b bytes.Buffer
	w := func(v any) { _ = binary.Write(&b, binary.LittleEndian, v) }
	w(uint16(0))
	w(uint16(1))
	w(uint16(len(pngs)))
	off := 6 + 16*len(pngs)
	for i, p := range pngs {
		d := byte(sizes[i])
		if sizes[i] >= 256 {
			d = 0
		}
		b.WriteByte(d)
		b.WriteByte(d)
		b.WriteByte(0)
		b.WriteByte(0)
		w(uint16(1))
		w(uint16(32))
		w(uint32(len(p)))
		w(uint32(off))
		off += len(p)
	}
	for _, p := range pngs {
		b.Write(p)
	}
	return b.Bytes(), nil
}
