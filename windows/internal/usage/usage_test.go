package usage

import (
	"strings"
	"testing"
	"time"
)

func f(v float64) *float64 { return &v }

// a reply shaped exactly as board_usage.payload sends it (light shape), at 12:00 London on a summer day (BST)
func init() { Now = func() time.Time { return time.Unix(1781866800, 0) } }

const reply = `{"ok": true, "now": 1781866800, "tz": "Europe/London", "demo": false,
 "fh": {"pct": 42.4, "reset": 1781872200, "start": 1781854200, "span": 18000, "rate_h": 6.25, "eta": null, "at_reset": 51.8, "rate_from": "samples"},
 "sd": {"pct": 61, "reset": 1782118800, "start": 1781514000, "span": 604800, "rate_h": 0.4, "eta": null, "at_reset": 89, "rate_from": "average"},
 "age": 40, "stale": false, "verdict": "OK",
 "sessions": {"needs": 2, "working": 3, "idle": 7, "total": 12},
 "needs": [{"project": "my-game--visual", "who": "visual", "what": "Which lobby backdrop?"}, {"project": "my-app", "who": "", "what": ""}],
 "busiest": null, "tray": {"version": "1.0.0"}}`

func TestParseTheBoardsReply(t *testing.T) {
	r, err := Parse([]byte(reply))
	if err != nil {
		t.Fatal(err)
	}
	if r.FH == nil || *r.FH.Pct != 42.4 || *r.SD.Pct != 61 || r.Sessions.Needs != 2 || len(r.Needs) != 2 {
		t.Fatalf("parsed wrong: %+v", r)
	}
	if r.FH.Eta != nil || r.FH.AtReset == nil {
		t.Fatal("null eta must stay nil, at_reset must be read")
	}
	if _, err := Parse([]byte(`{"ok":false,"error":"owner only"}`)); err == nil {
		t.Fatal("an owner-only refusal must be an error, not a zero reading")
	}
	if _, err := Parse([]byte(`<html>`)); err == nil {
		t.Fatal("HTML must be an error")
	}
	r, err = Parse([]byte(`{"ok":true,"fh":null,"sd":{"pct":null}}`))
	if err != nil || r.FH != nil || r.SD.Pct != nil {
		t.Fatalf("missing windows must parse as nil: %+v %v", r, err)
	}
}

func TestBands(t *testing.T) {
	cases := []struct {
		p     *float64
		stale bool
		want  Band
	}{{nil, false, Idle}, {f(0), false, Accent}, {f(69.9), false, Accent}, {f(70), false, Warn}, {f(89.9), false, Warn},
		{f(90), false, Need}, {f(120), false, Need}, {f(95), true, Idle}}
	for _, c := range cases {
		if got := BandOf(c.p, c.stale); got != c.want {
			t.Errorf("BandOf(%v, %v) = %v, want %v", c.p, c.stale, got, c.want)
		}
	}
}

func init() { // the tests' expectations are written in London time
	if l, err := time.LoadLocation("Europe/London"); err == nil {
		zone = l
	}
}

func TestTimesAreLondon(t *testing.T) {
	// 1781872200 = 2026-06-19 12:30 UTC = 13:30 BST; a winter time must not be shifted
	if got := At(1781872200, 1781866800); got != "13:30" {
		t.Errorf("summer reset shown as %q, want 13:30 (BST, not the 12:30 UTC)", got)
	}
	winter := float64(time.Date(2026, 12, 4, 9, 15, 0, 0, time.UTC).Unix())
	if got := At(winter, winter-600); got != "09:15" {
		t.Errorf("winter time shown as %q, want 09:15 (GMT)", got)
	}
	if got := At(1782118800, 1781866800); got != "Mon 10:00" {
		t.Errorf("a reset days away must carry its day: %q", got)
	}
	for in, want := range map[float64]string{0: "0m", 59: "0m", 2520: "42m", 3600: "1h 00m", 11100: "3h 05m", 187200: "2d 4h", -5: "0m"} {
		if got := Dur(in); got != want {
			t.Errorf("Dur(%v) = %q, want %q", in, got, want)
		}
	}
}

func TestMenuLines(t *testing.T) {
	r, _ := Parse([]byte(reply))
	got := strings.Join(MenuLines(State{Reading: &r}, FiveHour), "\n")
	for _, w := range []string{"5-hour: 42% · resets 13:30 (in 1h 30m)", "6.2%/h · about 52% at reset", "Weekly: 61% · resets Mon 10:00 (in 2d 22h)",
		"9.6%/day · about 89% at reset"} {
		if !strings.Contains(got, w) {
			t.Errorf("menu lacks %q:\n%s", w, got)
		}
	}
	if strings.Contains(got, "waiting on you") {
		t.Errorf("two waiting sessions have their own rows, so no count line:\n%s", got)
	}
	r.Sessions.Needs = NeedRows + 2
	if got := strings.Join(MenuLines(State{Reading: &r}, FiveHour), "\n"); !strings.Contains(got, "5 sessions waiting on you") {
		t.Errorf("more waiting sessions than rows need a count line:\n%s", got)
	}
	if l := MenuLines(State{Offline: true, Status: "my-server isn't answering"}, FiveHour); len(l) != 1 || l[0] != "my-server isn't answering" {
		t.Errorf("offline menu: %q", l)
	}
	l := MenuLines(State{Reading: &r, Status: "Connected to my-server"}, Weekly)
	if l[0] != "Connected to my-server" || !strings.HasPrefix(l[1], "Weekly: 61%") {
		t.Errorf("the weekly icon leads with its own limit: %q", l)
	}
}

func reading(fh, sd float64, reset float64) Reading {
	return Reading{OK: true, Now: reset - 3600, FH: &Window{Pct: f(fh), Reset: f(reset)}, SD: &Window{Pct: f(sd), Reset: f(reset + 5*86400)}}
}

func TestLimitAlertsOncePerLevelPerWindow(t *testing.T) {
	var m Memory
	if a := LimitAlerts(&m, reading(75, 10, 1e9)); len(a) != 0 {
		t.Fatalf("start-up must not alert (it would repeat on every restart): %v", a)
	}
	if a := LimitAlerts(&m, reading(80, 10, 1e9)); len(a) != 0 {
		t.Fatalf("already past 70 at start: %v", a)
	}
	a := LimitAlerts(&m, reading(91, 10, 1e9))
	if len(a) != 1 || a[0].Key != "fh-90" || !strings.Contains(a[0].Title, "5-hour 91%") {
		t.Fatalf("crossing 90 must alert once: %v", a)
	}
	if a := LimitAlerts(&m, reading(95, 10, 1e9)); len(a) != 0 {
		t.Fatalf("staying above 90 must not repeat: %v", a)
	}
	if a := LimitAlerts(&m, reading(5, 10, 1e9+18000)); len(a) != 0 {
		t.Fatalf("a new window starting low: %v", a)
	}
	if a := LimitAlerts(&m, reading(72, 71, 1e9+18000)); len(a) != 2 {
		t.Fatalf("both crossing 70 in the new window: %v", a)
	}
	st := reading(99, 99, 1e9+18000)
	st.Stale = true
	if a := LimitAlerts(&m, st); len(a) != 0 {
		t.Fatalf("an old reading announces nothing: %v", a)
	}
}

func TestNeedAlerts(t *testing.T) {
	r, _ := Parse([]byte(reply))
	var m Memory
	if a := NeedAlerts(&m, r, true); len(a) != 0 {
		t.Fatalf("first reading: %v", a)
	}
	if a := NeedAlerts(&m, r, false); len(a) != 0 {
		t.Fatalf("same sessions: %v", a)
	}
	r.Needs = append(r.Needs, Waiting{Project: "family-game-night", What: "Approve the rules draft?"})
	a := NeedAlerts(&m, r, false)
	if len(a) != 1 || a[0].Title != "Family Game Night needs you" || a[0].Body != "Approve the rules draft?" {
		t.Fatalf("a new waiting session: %v", a)
	}
	r.Needs = r.Needs[:1]
	NeedAlerts(&m, r, false)
	r.Needs = append(r.Needs, Waiting{Project: "my-app"})
	if a := NeedAlerts(&m, r, false); len(a) != 1 || a[0].Body != "Waiting on you" {
		t.Fatalf("a session that stopped and started waiting again is news again: %v", a)
	}
	if Title("my-game--visual") != "My Game · Visual" {
		t.Fatal(Title("my-game--visual"))
	}
}

func TestSharesCount(t *testing.T) {
	state := `{"sessions":[],"shares":{"ready":true,"items":[
	  {"kind":"question","ts":100,"answered":false},{"kind":"question","ts":100,"answered":true},
	  {"kind":"artifact","ts":500},{"kind":"file","ts":50}]}}`
	if n, err := SharesCount([]byte(state), 200); err != nil || n != 2 {
		t.Fatalf("count = %d, %v; want 2 (one open question, one newer item)", n, err)
	}
	if n, _ := SharesCount([]byte(`{"shares":{"ready":false,"items":[]}}`), 0); n != -1 {
		t.Fatalf("not ready yet must be unknown, not zero: %d", n)
	}
}

// Each of the two tray icons has its own tooltip: its limit, its %, its reset in London time.
func TestLimitTooltip(t *testing.T) {
	r, _ := Parse([]byte(reply))
	st := State{Reading: &r}
	fh := LimitTooltip(st, FiveHour)
	if fh != "Claude 5-hour usage: 42%\nResets 13:30 (in 1h 30m)\n2 sessions waiting on you\n3 working" {
		t.Errorf("5-hour tooltip:\n%s", fh)
	}
	wk := LimitTooltip(st, Weekly)
	if wk != "Claude Weekly usage: 61%\nResets Mon 10:00 (in 2d 22h)" {
		t.Errorf("weekly tooltip (no sessions line: that belongs to the 5-hour icon):\n%s", wk)
	}
	if got := LimitTooltip(State{Offline: true}, Weekly); got != "Claude Weekly usage: –\nThe server isn't answering" {
		t.Errorf("offline with no reading: %q", got)
	}
	if got := LimitTooltip(State{Offline: true, Status: "x", Waking: "Waking the server… about 0:25"}, Weekly); got != "Claude Weekly usage: –\nWaking the server… about 0:25" {
		t.Errorf("while waking: %q", got)
	}
	if got := LimitTooltip(State{}, FiveHour); !strings.Contains(got, "waiting for the first reading") {
		t.Errorf("before the first reading: %q", got)
	}
	r.Stale = true
	age := 2400.0
	r.Age = &age
	if got := LimitTooltip(State{Reading: &r}, Weekly); !strings.HasSuffix(got, "As of 40m ago (no session since)") {
		t.Errorf("stale: %q", got)
	}
	if (State{Reading: &r}).BandOf(Weekly) != Accent || *(State{Reading: &r}).Pct(Weekly) != 61 {
		t.Error("a stale weekly reading keeps its colour and its number (the owner: the icons went grey after a while)")
	}
	r.Stale = false
	if (State{Reading: &r}).BandOf(Weekly) != Accent || (State{Reading: &r, Offline: true}).BandOf(Weekly) != Accent || (State{}).BandOf(Weekly) != Idle {
		t.Error("weekly band: coloured with a reading (even offline), grey only with none")
	}
	// a window whose reset has passed reads 0 (the limit started again)
	old := Now
	defer func() { Now = old }()
	past := float64(Now().Add(-time.Minute).Unix())
	w := *r.SD
	w.Reset = &past
	r2 := r
	r2.SD = &w
	if p := (State{Reading: &r2}).Pct(Weekly); p == nil || *p != 0 {
		t.Error("a passed reset must read 0%")
	}
}

func TestSessionPathAndWorking(t *testing.T) {
	if SessionPath("my-game--visual") != "/?p=my-game--visual" || SessionPath("a&b") != "/" || SessionPath("") != "/" {
		t.Fatal("SessionPath")
	}
	if (State{}).Working() != 0 {
		t.Fatal("no reading")
	}
	if (State{Reading: &Reading{Sessions: Sessions{Working: 2}}}).Working() != 2 {
		t.Fatal("working")
	}
	if (State{Offline: true, Reading: &Reading{Sessions: Sessions{Working: 2}}}).Working() != 0 {
		t.Fatal("offline")
	}
}

func TestActivityOf(t *testing.T) {
	mk := func(n, w int) State { return State{Reading: &Reading{Sessions: Sessions{Needs: n, Working: w}}} }
	cases := []struct {
		s    State
		want Activity
	}{
		{State{}, ActIdle}, {State{Offline: true}, ActDisconnected}, {mk(0, 0), ActIdle}, {mk(0, 2), ActWorking},
		{mk(1, 2), ActNeeds}, {State{Offline: true, Reading: &Reading{Sessions: Sessions{Needs: 3}}}, ActDisconnected},
	}
	for i, c := range cases {
		if got := ActivityOf(c.s); got != c.want {
			t.Errorf("case %d: %v, want %v", i, got, c.want)
		}
	}
}

func TestOldestWaitAndTooltip(t *testing.T) {
	r := &Reading{OK: true, Now: 10000, Sessions: Sessions{Needs: 2, Working: 3},
		Needs: []Waiting{{Project: "a", Since: 9000}, {Project: "b", Since: 9700}, {Project: "c"}}}
	if o, ok := OldestWait(r); !ok || o != 1000 {
		t.Fatalf("oldest = %v %v", o, ok)
	}
	if _, ok := OldestWait(&Reading{Needs: []Waiting{{Project: "x"}}}); ok {
		t.Error("no start times should give no oldest")
	}
	tip := LimitTooltip(State{Reading: r}, FiveHour)
	for _, want := range []string{"2 sessions waiting on you (oldest 16m)", "3 working"} {
		if !strings.Contains(tip, want) {
			t.Errorf("tooltip %q lacks %q", tip, want)
		}
	}
	if n := len([]rune(tip)); n > 127 {
		t.Errorf("tooltip is %d characters", n)
	}
	if strings.Contains(LimitTooltip(State{Reading: r}, Weekly), "working") {
		t.Error("weekly tooltip should stay about the week")
	}
}

func TestCoalesceNeeds(t *testing.T) {
	one := []Alert{{Key: "need:a|x", Title: "A needs you", Body: "ok?", Project: "a"}}
	if got := CoalesceNeeds(one); len(got) != 1 || got[0].Project != "a" {
		t.Errorf("a single need must stay as it is: %+v", got)
	}
	in := []Alert{
		{Key: "need:a|x", Title: "Alpha needs you", Body: "approve the plan", Project: "a"},
		{Key: "fh-70", Title: "Claude usage: 5-hour 70%"},
		{Key: "need:b|y", Title: "Beta needs you", Body: "pick a colour", Project: "b"},
		{Key: "need:c|z", Title: "Gamma needs you", Body: "yes or no", Project: "c"},
		{Key: "need:d|z", Title: "Delta needs you", Body: "?", Project: "d"},
	}
	got := CoalesceNeeds(in)
	if len(got) != 2 || got[0].Title != "4 sessions need you" || got[0].Project != "" || got[1].Key != "fh-70" {
		t.Fatalf("got %+v", got)
	}
	if !strings.Contains(got[0].Body, "Alpha: approve the plan") || !strings.Contains(got[0].Body, "and 1 more") {
		t.Errorf("body %q", got[0].Body)
	}
}

func TestQuietHours(t *testing.T) {
	lon := London()
	at := func(h, m int) time.Time { return time.Date(2026, 11, 19, h, m, 0, 0, lon) }
	night := Quiet{Start: "22:00", End: "07:00"}
	for h, want := range map[int]bool{21: false, 22: true, 23: true, 3: true, 6: true, 7: false, 12: false} {
		if got := night.In(at(h, 30)); got != want {
			t.Errorf("night at %d:30 = %v, want %v", h, got, want)
		}
	}
	day := Quiet{Start: "09:00", End: "17:00"}
	if !day.In(at(12, 0)) || day.In(at(8, 59)) || day.In(at(17, 0)) {
		t.Error("same-day window wrong")
	}
	for _, q := range []Quiet{{}, {Start: "22:00"}, {Start: "bad", End: "07:00"}, {Start: "08:00", End: "08:00"}} {
		if q.In(at(23, 0)) {
			t.Errorf("%+v must be off", q)
		}
	}
	if !night.In(time.Date(2026, 11, 19, 23, 30, 0, 0, time.UTC)) { // Nov: London == UTC
		t.Error("UTC input")
	}
}
