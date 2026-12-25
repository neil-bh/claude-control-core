// Alerts: a limit crossing 70% or 90%, a session newly waiting on the owner, and the quiet hours.
package usage

import (
	"fmt"
	"math"
	"sort"
	"strings"
	"time"
)

// Alert is one notification to show.
type Alert struct {
	Key   string // what it is about, for de-duplication: "fh-90", "need:<project>|<who>"
	Title string
	Body  string
	// Project is the session's project id when the alert is about one session ("session needs you"), so a click
	// can open that session's page.
	Project string
}

// Memory is what the alert logic remembers between polls.
type Memory struct {
	Level map[string]int     // window -> the highest level (0, 70, 90) already announced in its current period
	Reset map[string]float64 // window -> the reset time of that period
	Needs map[string]bool    // sessions already known to be waiting
	Init  bool               // false until the first reading has been seen (nothing is announced on start-up)
}

func level(p float64) int {
	switch {
	case p >= 90:
		return 90
	case p >= 70:
		return 70
	}
	return 0
}

// LimitAlerts says which limits have newly crossed 70% or 90% since the last reading. Each level is announced once
// per window period (a new reset time starts a new period). A reading that is old announces nothing. The first
// reading after start-up only sets the memory, so restarting the app does not repeat an alert.
func LimitAlerts(m *Memory, r Reading) []Alert {
	if m.Level == nil {
		m.Level, m.Reset = map[string]int{}, map[string]float64{}
	}
	var out []Alert
	for _, x := range []struct {
		key, name string
		w         *Window
	}{{"fh", "5-hour", r.FH}, {"sd", "Weekly", r.SD}} {
		if x.w == nil || x.w.Pct == nil || r.Stale {
			continue
		}
		reset := 0.0
		if x.w.Reset != nil {
			reset = *x.w.Reset
		}
		if prev, ok := m.Reset[x.key]; !ok || math.Abs(prev-reset) > 900 {
			m.Reset[x.key], m.Level[x.key] = reset, 0
		}
		lv := level(*x.w.Pct)
		if lv > m.Level[x.key] {
			if m.Init {
				body := fmt.Sprintf("%s limit at %s.", x.name, pct(x.w.Pct))
				if x.w.Reset != nil {
					body += " It resets at " + At(*x.w.Reset, r.Now) + " (in " + Dur(*x.w.Reset-r.Now) + ")."
				}
				out = append(out, Alert{Key: fmt.Sprintf("%s-%d", x.key, lv), Title: fmt.Sprintf("Claude usage: %s %s", x.name, pct(x.w.Pct)), Body: body})
			}
			m.Level[x.key] = lv
		} else if lv < m.Level[x.key] {
			m.Level[x.key] = lv // dropped back (a correction): crossing again is news again
		}
	}
	m.Init = true
	return out
}

// NeedAlerts says which sessions have started waiting on the owner since the last reading (the board lists the first five).
// The first reading only sets the memory.
func NeedAlerts(m *Memory, r Reading, first bool) []Alert {
	now := map[string]bool{}
	var out []Alert
	for _, n := range r.Needs {
		k := n.Project + "|" + n.Who
		now[k] = true
		if !first && m.Needs != nil && !m.Needs[k] {
			title := Title(n.Project)
			if n.Who != "" && n.Who != n.Project {
				title += " · " + n.Who
			}
			body := strings.TrimSpace(n.What)
			if body == "" {
				body = "Waiting on you"
			}
			out = append(out, Alert{Key: "need:" + k, Title: title + " needs you", Body: body, Project: n.Project})
		}
	}
	m.Needs = now
	sort.Slice(out, func(i, j int) bool { return out[i].Key < out[j].Key })
	return out
}

// Title is a project id as the board shows it: "my-game--visual" -> "My Game · Visual".
func Title(project string) string {
	var words []string
	for _, w := range strings.Split(strings.ReplaceAll(strings.ReplaceAll(project, "--", " · "), "-", " "), " ") {
		if w == "" {
			continue
		}
		r := []rune(w)
		words = append(words, strings.ToUpper(string(r[:1]))+string(r[1:]))
	}
	if len(words) == 0 {
		return "A session"
	}
	return strings.Join(words, " ")
}

// CoalesceNeeds folds several "session needs you" alerts into one toast, so five sessions asking at once do not
// bury the screen. A single alert is returned untouched (its click opens that session); several become one alert
// that opens the board, listing up to three of them. Other alerts pass through, after it.
func CoalesceNeeds(in []Alert) []Alert {
	var needs, rest []Alert
	for _, a := range in {
		if strings.HasPrefix(a.Key, "need:") {
			needs = append(needs, a)
		} else {
			rest = append(rest, a)
		}
	}
	if len(needs) < 2 {
		return in
	}
	var parts []string
	for i, a := range needs {
		if i == 3 {
			parts = append(parts, fmt.Sprintf("and %d more", len(needs)-3))
			break
		}
		t := strings.TrimSuffix(a.Title, " needs you")
		parts = append(parts, t+": "+clip(a.Body, 40))
	}
	one := Alert{Key: "need:many", Title: fmt.Sprintf("%d sessions need you", len(needs)), Body: strings.Join(parts, "\n")}
	return append([]Alert{one}, rest...)
}

// Quiet is a daily window in which toasts are held back ("22:00" to "07:00" may span midnight). Both empty: off.
type Quiet struct {
	Start string `json:"start"`
	End   string `json:"end"`
}

func minutes(hhmm string) (int, bool) {
	t, err := time.Parse("15:04", strings.TrimSpace(hhmm))
	if err != nil {
		return 0, false
	}
	return t.Hour()*60 + t.Minute(), true
}

// In says whether t (any zone: it is read in the display zone, see Zone) falls inside the quiet hours.
func (q Quiet) In(t time.Time) bool {
	a, ok1 := minutes(q.Start)
	b, ok2 := minutes(q.End)
	if !ok1 || !ok2 || a == b {
		return false
	}
	l := t.In(zone)
	m := l.Hour()*60 + l.Minute()
	if a < b {
		return m >= a && m < b
	}
	return m >= a || m < b
}
