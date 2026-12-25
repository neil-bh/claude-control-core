// Package report is what Claude Control for Windows tells the board about this PC (POST /api/control/apps/report,
// board 0.50.0, board_apps.report): itself, and the family apps it finds in HKCU Add/Remove Programs, so a family
// app that never talks to the board (Tunnel Control) still shows as installed in the board's menu.
//
// The board accepts {app: "tunnel" | "rbv" | "windows", version, path?, running?}; one POST per app. Since 1.2.1 each
// report also says whether the app's process is running now (the owner, 18 Nov: the board showed RBV Control as running,
// from its tunnel, but never Tunnel Control, whose SSH forwards leave nothing on the server to see).
package report

import (
	"strings"
	"time"

	"claudecontrol/internal/update"
)

// Self is the board's name for this app.
const Self = "windows"

// Family maps the contract's AppIds (docs/specs/windows-app-install.md) to the board's names.
var Family = []struct{ AppID, App, Exe, Name string }{
	{"OneDevelopment.TunnelControl", "tunnel", "TunnelControl.exe", "Tunnel Control"},
	{"OneDevelopment.RBVControl", "rbv", "RBVControl.exe", "RBV Control"},
}

// How often the registry and the process list are read again; how often a running app's report is sent again even
// when nothing changed (the board believes "running" for 12 minutes after a report, so a PC that sleeps or closes this
// app stops showing as running); and how often everything is sent again regardless (so "seen <ago>" stays fresh).
const (
	LookEvery    = 2 * time.Minute
	AliveEvery   = 5 * time.Minute
	RefreshEvery = 6 * time.Hour
)

// Schedule decides what to send: a report that is new or different from the last one sent for its app, and
// everything once RefreshEvery has passed since the last full send. It only remembers what was sent successfully,
// so a failed POST is tried again on the next look. Not safe for concurrent use.
type Schedule struct {
	sent     map[string]Report    // app -> last report the board took
	sentAt   map[string]time.Time // app -> when
	lastFull time.Time
}

// Started says whether the board has taken any report yet.
func (s *Schedule) Started() bool { return len(s.sent) > 0 }

// Due is what to send now, given what is installed now.
func (s *Schedule) Due(now time.Time, cur []Report) []Report {
	if s.lastFull.IsZero() || now.Sub(s.lastFull) >= RefreshEvery {
		return cur
	}
	var out []Report
	for _, r := range cur {
		prev, ok := s.sent[r.App]
		// a running app is said again every AliveEvery (less a little, as the look loop is not exact)
		alive := r.Running && now.Sub(s.sentAt[r.App]) >= AliveEvery-30*time.Second
		if !ok || prev != r || alive {
			out = append(out, r)
		}
	}
	return out
}

// Done records the outcome of sending due (ok[i] for due[i]). When every report of a full send went through,
// the refresh clock restarts.
func (s *Schedule) Done(now time.Time, cur, due []Report, ok []bool) {
	if s.sent == nil {
		s.sent, s.sentAt = map[string]Report{}, map[string]time.Time{}
	}
	all := len(due) == len(cur) && len(cur) > 0
	for i, r := range due {
		if i < len(ok) && ok[i] {
			s.sent[r.App], s.sentAt[r.App] = r, now
		} else {
			all = false
		}
	}
	if all && (s.lastFull.IsZero() || now.Sub(s.lastFull) >= RefreshEvery) {
		s.lastFull = now
	}
}

// Found is one Uninstall entry as read from the registry.
type Found struct {
	AppID    string
	Version  string // DisplayVersion
	Location string // InstallLocation
	Running  bool   // its exe is running now (process list)
}

// Report is one POST body.
type Report struct {
	App       string `json:"app"`
	Version   string `json:"version"`
	Path      string `json:"path,omitempty"`
	Installed bool   `json:"installed"`
	Running   bool   `json:"running"`
}

// Reports are the bodies to send: this app first (when its version is a real one), then each family app found with
// a usable version. An entry with no version, or a version that is not numbers and dots, is left out rather than
// sent as something the board would refuse or misread.
func Reports(selfVersion, selfPath string, found []Found) []Report {
	var out []Report
	if update.ValidVersion(selfVersion) {
		out = append(out, Report{App: Self, Version: selfVersion, Path: clean(selfPath), Installed: true, Running: true})
	}
	for _, fam := range Family {
		for _, f := range found {
			if !strings.EqualFold(f.AppID, fam.AppID) {
				continue
			}
			v := strings.TrimPrefix(strings.TrimSpace(f.Version), "v")
			if !update.ValidVersion(v) {
				continue
			}
			out = append(out, Report{App: fam.App, Version: v, Path: clean(f.Location), Installed: true, Running: f.Running})
		}
	}
	return out
}

func clean(p string) string {
	p = strings.TrimSpace(p)
	if len(p) > 400 || strings.IndexFunc(p, func(r rune) bool { return r < 32 }) >= 0 {
		return ""
	}
	return p
}

// Launcher is one family app's row in the tray menu. Companion (CC Companion) is Android only and never appears here.
type Launcher struct {
	App     string // the board's name: "tunnel" or "rbv"
	Label   string // "Open Tunnel Control" or "Tunnel Control · running (show)"
	Exe     string // full path to start it (empty when the install location is unknown)
	Visible bool   // installed, so it is offered
}

// Launchers are the tray menu rows for the family apps, in Family order, one per app whether or not it is installed
// (an app that is not installed is hidden, not removed, so the menu can show it as soon as it is).
func Launchers(found []Found) []Launcher {
	out := make([]Launcher, len(Family))
	for i, fam := range Family {
		out[i] = Launcher{App: fam.App, Label: "Open " + fam.Name}
		for _, f := range found {
			if !strings.EqualFold(f.AppID, fam.AppID) {
				continue
			}
			out[i].Visible = true
			if f.Running {
				out[i].Label = fam.Name + " · running (show)"
			}
			if loc := clean(f.Location); loc != "" {
				out[i].Exe = strings.TrimRight(loc, `\/`) + `\` + fam.Exe
			}
		}
	}
	return out
}
