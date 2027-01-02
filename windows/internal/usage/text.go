// The words the tray shows: times, durations, the tooltips and the menu's lines.
package usage

import (
	"fmt"
	"math"
	"strings"
)

// At is a clock time in the display zone: "14:30", or with the day when it is not within the next 20 hours ("Fri 09:00").
func At(t, now float64) string {
	if t-now > 20*3600 || t < now-3600 {
		return epoch(t).Format("Mon 15:04")
	}
	return epoch(t).Format("15:04")
}

// Dur is a short duration: "42m", "3h 05m", "2d 4h".
func Dur(sec float64) string {
	s := int64(math.Max(0, math.Floor(sec)))
	switch {
	case s < 3600:
		return fmt.Sprintf("%dm", s/60)
	case s < 86400:
		return fmt.Sprintf("%dh %02dm", s/3600, (s%3600)/60)
	}
	return fmt.Sprintf("%dd %dh", s/86400, (s%86400)/3600)
}

func pct(p *float64) string {
	if p == nil {
		return "–"
	}
	return fmt.Sprintf("%d%%", int(math.Round(*p)))
}

func plural(n int, one, many string) string {
	if n == 1 {
		return one
	}
	return many
}

// LimitTooltip is the tooltip of one limit's tray icon: what it is, its %, when it resets (in the display zone, with how
// long until then), and the same warnings as Tooltip. Under Windows' 127-character cap.
func LimitTooltip(s State, l Limit) string {
	lines := []string{"Claude " + l.Name() + " usage"}
	r := s.Reading
	w := s.Window(l)
	switch {
	case w == nil || w.Pct == nil:
		if s.Offline && r == nil {
			lines[0] += ": –"
		} else if r == nil {
			lines[0] += ": waiting for the first reading"
		} else {
			lines[0] += ": no reading"
		}
	default:
		lines[0] += ": " + pct(w.Pct)
		if w.Reset != nil {
			lines = append(lines, "Resets "+At(*w.Reset, r.Now)+" (in "+Dur(*w.Reset-r.Now)+")")
		}
	}
	if s.Waking != "" {
		lines = append(lines, s.Waking)
	} else if s.Offline {
		lines = append(lines, s.status())
	} else if r != nil {
		if l == FiveHour {
			if n := r.Sessions.Needs; n > 0 {
				t := fmt.Sprintf("%d %s waiting on you", n, plural(n, "session", "sessions"))
				if o, ok := OldestWait(r); ok {
					t += " (oldest " + Dur(o) + ")"
				}
				lines = append(lines, t)
			}
			if n := r.Sessions.Working; n > 0 {
				lines = append(lines, fmt.Sprintf("%d working", n))
			}
		}
		if r.Stale {
			if r.Age != nil {
				lines = append(lines, "As of "+Dur(*r.Age)+" ago (no session since)")
			} else {
				lines = append(lines, "Reading is old")
			}
		}
	}
	return clip(strings.Join(lines, "\n"), 127)
}

func clip(s string, n int) string {
	r := []rune(s)
	if len(r) <= n {
		return s
	}
	return string(r[:n-1]) + "…"
}

// NeedRows is how many waiting sessions get their own tray row (the tray menu has the same number).
const NeedRows = 3

func (s State) status() string {
	if s.Status == "" && s.Offline {
		return "The server isn't answering"
	}
	return s.Status
}

// MenuLines are the tray menu's information rows (shown greyed, above the actions): the connection, then the limits,
// the icon's own one (lead) first.
func MenuLines(s State, lead Limit) []string {
	r := s.Reading
	var out []string
	if t := s.status(); t != "" {
		out = append(out, t)
	}
	if r == nil {
		if !s.Offline {
			out = append(out, "Waiting for the first reading…")
		}
		return out
	}
	type row struct {
		name string
		w    *Window
		far  bool
	}
	rows := []row{{"5-hour", r.FH, false}, {"Weekly", r.SD, true}}
	if lead == Weekly {
		rows[0], rows[1] = rows[1], rows[0]
	}
	for _, x := range rows {
		if x.w == nil || x.w.Pct == nil {
			out = append(out, x.name+": no reading")
			continue
		}
		t := x.name + ": " + pct(x.w.Pct)
		if x.w.Reset != nil {
			t += " · resets " + At(*x.w.Reset, r.Now) + " (in " + Dur(*x.w.Reset-r.Now) + ")"
		}
		out = append(out, t)
		if x.w.RateH != nil {
			rate := fmt.Sprintf("%.1f%%/h", *x.w.RateH)
			if x.far {
				rate = fmt.Sprintf("%.1f%%/day", *x.w.RateH*24)
			}
			switch {
			case x.w.Eta != nil:
				out = append(out, "    "+rate+" · limit at "+At(*x.w.Eta, r.Now)+" (in "+Dur(*x.w.Eta-r.Now)+")")
			case x.w.AtReset != nil:
				out = append(out, fmt.Sprintf("    %s · about %d%% at reset", rate, int(math.Round(*x.w.AtReset))))
			}
		}
	}
	// The first few waiting sessions have their own "Needs you" rows; the count line only says how many more there are.
	if n := r.Sessions.Needs; n > NeedRows {
		out = append(out, fmt.Sprintf("%d %s waiting on you", n, plural(n, "session", "sessions")))
	}
	if r.Stale && r.Age != nil {
		out = append(out, "Reading is "+Dur(*r.Age)+" old")
	}
	return out
}
