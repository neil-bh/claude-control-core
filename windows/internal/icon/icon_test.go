package icon

import (
	"bytes"
	"encoding/binary"
	"image"
	"image/color"
	"image/draw"
	"image/png"
	"math"
	"os"
	"path/filepath"
	"testing"

	"claudecontrol/internal/usage"
)

func f64(v float64) *float64 { return &v }

type sample struct {
	name string
	face Face
}

var samples = []sample{
	{"5h-42", Face{Limit: usage.FiveHour, Pct: f64(42), Band: usage.Accent}},
	{"5h-7", Face{Limit: usage.FiveHour, Pct: f64(7), Band: usage.Accent}},
	{"wk-61", Face{Limit: usage.Weekly, Pct: f64(61), Band: usage.Accent}},
	{"wk-18", Face{Limit: usage.Weekly, Pct: f64(18), Band: usage.Accent}},
	{"amber-76", Face{Limit: usage.FiveHour, Pct: f64(76), Band: usage.Warn}},
	{"red-93", Face{Limit: usage.Weekly, Pct: f64(93), Band: usage.Need}},
	{"red-100", Face{Limit: usage.FiveHour, Pct: f64(100), Band: usage.Need}},
	{"stale-55", Face{Limit: usage.FiveHour, Pct: f64(55), Band: usage.Idle}},
	{"unknown", Face{Limit: usage.Weekly, Band: usage.Idle}},
	{"digits-0123", Face{Limit: usage.FiveHour, Pct: f64(23), Band: usage.Accent}},
	{"digits-4589", Face{Limit: usage.FiveHour, Pct: f64(89), Band: usage.Warn}},
	{"digits-60", Face{Limit: usage.Weekly, Pct: f64(60), Band: usage.Accent}},
}

func TestText(t *testing.T) {
	for _, c := range []struct {
		p    *float64
		want string
	}{{nil, "-"}, {f64(0), "0"}, {f64(9.4), "9"}, {f64(42.5), "43"}, {f64(99.4), "99"}, {f64(99.6), "!!"}, {f64(130), "!!"}} {
		if got := (Face{Pct: c.p}).Text(); got != c.want {
			t.Errorf("Text(%v) = %q, want %q", c.p, got, c.want)
		}
	}
}

func TestFaceOf(t *testing.T) {
	r := &usage.Reading{OK: true, FH: &usage.Window{Pct: f64(91)}, SD: &usage.Window{Pct: f64(40)}}
	fh := FaceOf(usage.State{Reading: r}, usage.FiveHour)
	wk := FaceOf(usage.State{Reading: r}, usage.Weekly)
	if fh.Band != usage.Need || *fh.Pct != 91 || wk.Band != usage.Accent || *wk.Pct != 40 || wk.Limit != usage.Weekly {
		t.Fatalf("live faces wrong: %+v %+v", fh, wk)
	}
	if fh.Colour() != red || wk.Colour() != green {
		t.Fatal("colours by value: red at 91%, green at 40%")
	}
	at := func(p float64) color.RGBA { return Face{Limit: usage.Weekly, Pct: &p, Band: usage.Accent}.Colour() }
	if at(70) != amber || at(50) != green || at(95) != red || at(60) == green || at(60) == amber || at(80) == amber || at(80) == red {
		t.Fatal("colours must blend green -> amber (70%) -> red (90%) by value, the same for both limits")
	}
	for p := 0.0; p <= 100; p += 2.5 {
		c := at(p)
		if k := 1.05 / (relLum(c) + 0.05); k < 3.5 {
			t.Errorf("%.1f%%: white contrast %.2f, want 3.5 or more", p, k)
		}
	}
	f := FaceOf(usage.State{Reading: r, Offline: true}, usage.Weekly)
	if f.Band == usage.Idle || f.Pct == nil || f.Colour() == grey {
		t.Fatalf("offline keeps the last reading's number and colour (the owner: icons went grey after a while): %+v", f)
	}
	if g := FaceOf(usage.State{Offline: true}, usage.Weekly); g.Text() != "-" || g.Colour() != grey {
		t.Fatalf("no reading at all: grey with a dash: %+v", g)
	}
	r.Stale = true
	if f = FaceOf(usage.State{Reading: r}, usage.FiveHour); f.Band == usage.Idle || f.Pct == nil {
		t.Fatalf("an old reading keeps its colour and number: %+v", f)
	}
	if FaceOf(usage.State{Reading: r}, usage.FiveHour).Key() == FaceOf(usage.State{Reading: r}, usage.Weekly).Key() {
		t.Fatal("the two icons' keys must differ")
	}
}

// White text on every tile colour must have a contrast of at least 3:1 (WCAG's floor for bold text), or the
// number does not read at 16 px.
func TestTileContrast(t *testing.T) {
	lum := func(c color.RGBA) float64 {
		ch := func(v uint8) float64 {
			x := float64(v) / 255
			if x <= 0.03928 {
				return x / 12.92
			}
			return math.Pow((x+0.055)/1.055, 2.4)
		}
		return 0.2126*ch(c.R) + 0.7152*ch(c.G) + 0.0722*ch(c.B)
	}
	for name, c := range map[string]color.RGBA{"green": green, "amber": amber, "red": red, "grey": grey} {
		if k := (1.05) / (lum(c) + 0.05); k < 3.5 {
			t.Errorf("%s: white contrast %.2f, want 3.5 or more", name, k)
		}
	}
}

// Every face must come out legibly at each size: the tile in its colour, and enough solid white text pixels, with
// the text inside the tile and clear of its edge (the number must not touch the rounded corners).
func TestRenderedFaces(t *testing.T) {
	for _, smp := range samples {
		for _, s := range Sizes {
			img := Render(smp.face, s)
			want := smp.face.Colour()
			tile, text := 0, 0
			minX, maxX := s, -1
			for y := 0; y < s; y++ {
				for x := 0; x < s; x++ {
					c := img.NRGBAAt(x, y)
					if c.A != 255 {
						continue
					}
					switch {
					case c.R == want.R && c.G == want.G && c.B == want.B:
						tile++
					case c.R == 255 && c.G == 255 && c.B == 255:
						text++
						minX, maxX = min(minX, x), max(maxX, x)
					}
				}
			}
			if tile < s*s/3 {
				t.Errorf("%s at %d px: only %d tile pixels", smp.name, s, tile)
			}
			if text < s/2 {
				t.Errorf("%s at %d px: only %d white text pixels", smp.name, s, text)
			}
			if text > 0 && (minX < 1 || maxX > s-2) {
				t.Errorf("%s at %d px: text runs to the edge (x %d..%d)", smp.name, s, minX, maxX)
			}
			if img.NRGBAAt(0, 0).A > 128 {
				t.Errorf("%s at %d px: the corner must be rounded off", smp.name, s)
			}
		}
	}
}

// At 16 px the two digits must be separate: a column of tile colour between them.
func TestDigitsStaySeparateAt16(t *testing.T) {
	img := Render(Face{Limit: usage.FiveHour, Pct: f64(88), Band: usage.Accent}, 16)
	gapCols := 0
	for x := 4; x < 12; x++ {
		white := false
		for y := 0; y < 16; y++ {
			if c := img.NRGBAAt(x, y); c.R == 255 && c.G == 255 && c.B == 255 {
				white = true
			}
		}
		if !white {
			gapCols++
		}
	}
	if gapCols == 0 {
		t.Fatal("88 at 16 px: the two 8s run together")
	}
}

func TestICOHasEverySize(t *testing.T) {
	b, err := ICO(Face{Pct: f64(42), Band: usage.Accent})
	if err != nil {
		t.Fatal(err)
	}
	if binary.LittleEndian.Uint16(b[2:]) != 1 || int(binary.LittleEndian.Uint16(b[4:])) != len(Sizes) {
		t.Fatalf("bad ICO header % x", b[:6])
	}
	for i, s := range Sizes {
		e := b[6+16*i:]
		if int(e[0]) != s || int(e[1]) != s {
			t.Errorf("entry %d is %dx%d, want %d", i, e[0], e[1], s)
		}
		size, off := binary.LittleEndian.Uint32(e[8:]), binary.LittleEndian.Uint32(e[12:])
		img, err := png.Decode(bytes.NewReader(b[off : off+size]))
		if err != nil || img.Bounds().Dx() != s {
			t.Errorf("entry %d is not a %d px PNG: %v", i, s, err)
		}
	}
}

// TestPreviews writes what the tray will look like, when CCW_PREVIEW_DIR is set: each face at 16, 20, 24 and 32 px
// on a dark and a light taskbar, blown up 8x on the left and at real size on the right (one sheet per taskbar), a
// strip of the two icons side by side as Windows shows them, plus each raw icon.
func TestPreviews(t *testing.T) {
	dir := os.Getenv("CCW_PREVIEW_DIR")
	if dir == "" {
		t.Skip("set CCW_PREVIEW_DIR to write preview PNGs")
	}
	if err := os.MkdirAll(dir, 0o755); err != nil {
		t.Fatal(err)
	}
	sizes := []int{16, 20, 24, 32}
	const zoom, pad = 8, 8
	for _, name := range []string{"dark", "light"} {
		bg := color.RGBA{0x1f, 0x1f, 0x1f, 0xff} // Windows 11 dark taskbar
		if name == "light" {
			bg = color.RGBA{0xee, 0xee, 0xee, 0xff}
		}
		sheetW := 0
		for _, s := range sizes {
			sheetW += s*zoom + pad
		}
		W := pad + sheetW + 104 + pad
		H := pad + len(samples)*(32*zoom+pad)
		sheet := image.NewRGBA(image.Rect(0, 0, W, H))
		draw.Draw(sheet, sheet.Bounds(), &image.Uniform{bg}, image.Point{}, draw.Src)
		for row, smp := range samples {
			y := pad + row*(32*zoom+pad)
			x := pad
			for _, s := range sizes {
				img := Render(smp.face, s)
				for py := 0; py < s; py++ {
					for px := 0; px < s; px++ {
						c := img.NRGBAAt(px, py)
						r := image.Rect(x+px*zoom, y+py*zoom, x+(px+1)*zoom, y+(py+1)*zoom)
						draw.Draw(sheet, r, &image.Uniform{c}, image.Point{}, draw.Over)
					}
				}
				rx := pad + sheetW + map[int]int{16: 0, 20: 20, 24: 44, 32: 72}[s]
				draw.Draw(sheet, image.Rect(rx, y, rx+s, y+s), img, image.Point{}, draw.Over)
				x += s*zoom + pad
				if name == "dark" {
					var b bytes.Buffer
					_ = png.Encode(&b, img)
					_ = os.WriteFile(filepath.Join(dir, smp.name+"-"+itoa(s)+".png"), b.Bytes(), 0o644)
				}
			}
		}
		writePNG(t, filepath.Join(dir, "sheet-"+name+".png"), sheet)

		// the tray as it will look: pairs (5-hour, weekly) at each size, at real size and 4x
		pairs := [][2]Face{
			{{Limit: usage.FiveHour, Pct: f64(42), Band: usage.Accent}, {Limit: usage.Weekly, Pct: f64(61), Band: usage.Accent}},
			{{Limit: usage.FiveHour, Pct: f64(76), Band: usage.Warn}, {Limit: usage.Weekly, Pct: f64(93), Band: usage.Need}},
			{{Limit: usage.FiveHour, Pct: f64(100), Band: usage.Need}, {Limit: usage.Weekly, Pct: f64(8), Band: usage.Accent}},
			{{Limit: usage.FiveHour, Pct: f64(55), Band: usage.Accent}, {Limit: usage.Weekly, Pct: f64(64), Band: usage.Accent}},
			{{Limit: usage.FiveHour, Pct: f64(82), Band: usage.Warn}, {Limit: usage.Weekly, Pct: f64(88), Band: usage.Warn}},
			{{Limit: usage.FiveHour, Band: usage.Idle}, {Limit: usage.Weekly, Band: usage.Idle}},
		}
		const z = 4
		colW := 2*32*z + 3*z + 24
		strip := image.NewRGBA(image.Rect(0, 0, 16+len(sizes)*colW, 8+len(pairs)*(32*z+12)))
		draw.Draw(strip, strip.Bounds(), &image.Uniform{bg}, image.Point{}, draw.Src)
		for row, p := range pairs {
			y := 8 + row*(32*z+12)
			for si, s := range sizes {
				for i, f := range p {
					img := Render(f, s)
					x := 8 + si*colW + i*(s*z+3*z)
					for py := 0; py < s; py++ {
						for px := 0; px < s; px++ {
							r := image.Rect(x+px*z, y+py*z, x+(px+1)*z, y+(py+1)*z)
							draw.Draw(strip, r, &image.Uniform{img.NRGBAAt(px, py)}, image.Point{}, draw.Over)
						}
					}
				}
			}
		}
		writePNG(t, filepath.Join(dir, "tray-"+name+".png"), strip)
	}
}

func writePNG(t *testing.T, path string, img image.Image) {
	var b bytes.Buffer
	if err := png.Encode(&b, img); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, b.Bytes(), 0o644); err != nil {
		t.Fatal(err)
	}
}

func itoa(n int) string { return string(rune('0'+n/10)) + string(rune('0'+n%10)) }

func relLum(c color.RGBA) float64 {
	ch := func(v uint8) float64 {
		x := float64(v) / 255
		if x <= 0.03928 {
			return x / 12.92
		}
		return math.Pow((x+0.055)/1.055, 2.4)
	}
	return 0.2126*ch(c.R) + 0.7152*ch(c.G) + 0.0722*ch(c.B)
}

func TestPulseFrame(t *testing.T) {
	p := 30.0
	a := Face{Pct: &p, Band: usage.Accent}
	b := a
	b.Pulse = true
	if a.Key() == b.Key() || a.Colour() == b.Colour() {
		t.Fatal("the pulse frame must differ")
	}
}

func TestBadgeOf(t *testing.T) {
	for a, want := range map[usage.Activity]Badge{
		usage.ActIdle: BadgeNone, usage.ActWorking: BadgeNone, usage.ActNeeds: BadgeNeeds, usage.ActDisconnected: BadgeDisconnected,
	} {
		if got := BadgeOf(a); got != want {
			t.Errorf("BadgeOf(%v) = %v, want %v", a, got, want)
		}
	}
}

func TestBadgeKeysDifferAndPixelsShow(t *testing.T) {
	base := Face{Limit: usage.FiveHour, Pct: f64(42), Band: usage.Accent}
	needs, off := base, base
	needs.Badge, off.Badge = BadgeNeeds, BadgeDisconnected
	if base.Key() == needs.Key() || needs.Key() == off.Key() || base.Key() == off.Key() {
		t.Fatal("badge states must redraw the icon: keys equal")
	}
	for _, size := range Sizes {
		cx, cy, r := BadgeGeometry(size)
		if cx+r > float64(size) || cy-r < 0 {
			t.Errorf("size %d: badge leaves the tile", size)
		}
		a, b, c := base, needs, off
		px := func(f Face) color.NRGBA { return Render(f, size).NRGBAAt(int(cx), int(cy)) }
		if px(b) == px(a) || px(c) == px(a) || px(b) == px(c) {
			t.Errorf("size %d: badge centre pixel does not differ between states (%v %v %v)", size, px(a), px(b), px(c))
		}
	}
	n := Render(needs, 32).NRGBAAt(int(func() float64 { x, _, _ := BadgeGeometry(32); return x }()), 6)
	if n.R < 0xe0 || n.B > 0x80 {
		t.Errorf("needs-you dot should be orange, got %v", n)
	}
}

func TestFaceOfCarriesBadge(t *testing.T) {
	r := usage.Reading{OK: true, Sessions: usage.Sessions{Needs: 1}}
	if f := FaceOf(usage.State{Reading: &r}, usage.FiveHour); f.Badge != BadgeNeeds {
		t.Error("needs-you reading gives no badge")
	}
	if f := FaceOf(usage.State{Offline: true}, usage.Weekly); f.Badge != BadgeDisconnected {
		t.Error("offline gives no disconnected badge")
	}
}

func TestCacheRendersOncePerFace(t *testing.T) {
	n := 0
	c := &Cache{m: map[string][]byte{}, render: func(Face) ([]byte, error) { n++; return []byte{1}, nil }}
	a, b := Face{Limit: usage.FiveHour}, Face{Limit: usage.FiveHour, Pulse: true}
	for i := 0; i < 3; i++ {
		c.Get(a)
		c.Get(b)
	}
	if n != 2 {
		t.Fatalf("rendered %d times for two faces", n)
	}
	for i := 0; i < CacheMax*2; i++ {
		v := float64(i)
		c.Get(Face{Limit: usage.FiveHour, Pct: &v})
	}
	if len(c.m) > CacheMax {
		t.Fatalf("cache grew to %d", len(c.m))
	}
}
