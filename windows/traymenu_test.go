package main

import (
	"strings"
	"testing"
)

func drawn(rows []row) string {
	s := ""
	for _, r := range rows {
		switch r.Kind {
		case rowLine:
			s += "--\n"
		case rowText:
			s += "(" + r.Label + ")\n"
		default:
			s += r.Label + "\n"
		}
	}
	return s
}

// an ordinary day: four rows, no submenu, no switch
const everyday = `Open Claude Control
Settings…
About and help…
--
Quit Claude Control
`

func TestTrayOrder(t *testing.T) {
	quiet := trayFacts{Lines: []string{"Connected to my-server", "5-hour: 59%", "    2.0%/h · about 70% at reset", "Weekly: 43%"}}
	if got, want := drawn(trayRows(quiet)), "(Connected to my-server)\n(5-hour: 59%)\n(Weekly: 43%)\n--\n"+everyday; got != want {
		t.Errorf("connected:\n%s", got)
	}
	if got := drawn(trayRows(trayFacts{})); got != everyday {
		t.Errorf("nothing known yet:\n%s", got)
	}
	full := trayFacts{Lines: []string{"my-server isn't answering"}, Wake: true, SignIn: true, Needs: []popout{{"my-app", "My App"}}, Files: 3, Popouts: 2}
	want := `(my-server isn't answering)
--
Wake the Server
Sign in to Claude Control…
Needs you: My App
Files: 3 new
--
Open Claude Control
Close pop-out windows (2)
Settings…
About and help…
--
Quit Claude Control
`
	if got := drawn(trayRows(full)); got != want {
		t.Errorf("everything:\n%s", got)
	}
	full.Waking = "Waking the server… about 0:25"
	if got := drawn(trayRows(full)); !strings.Contains(got, "--\n(Waking the server… about 0:25)\nSign in") || strings.Contains(got, "Wake the Server") {
		t.Errorf("waking:\n%s", got)
	}
}

// Every row acts on a click, and everything the menu no longer carries is on the app's own page, which needs no server.
func TestTrayNothingLost(t *testing.T) {
	for _, r := range trayRows(trayFacts{Wake: true, SignIn: true, Files: 1, Popouts: 1}) {
		if r.Kind == rowItem && (r.ID == "" || aboutDoes(r.ID)) {
			t.Errorf("row %q: %q", r.Label, r.ID)
		}
	}
	ids := ""
	for _, r := range aboutRows(true, false, true, false, true) {
		if !aboutDoes(r.ID) {
			t.Errorf("the page offers %q and the app would refuse it", r.ID)
		}
		ids += r.ID + map[bool]string{true: "+ ", false: "- "}[r.On]
	}
	if ids != "needalerts+ usagealerts- atstart+ keep- ontop+ " {
		t.Errorf("switches: %s", ids)
	}
	if !aboutDoes("update") || !aboutDoes("signout") || aboutDoes("quit") || aboutDoes("wake") || aboutDoes("") {
		t.Error("the page may ask for its own switches, Check for updates and Sign out, and nothing else")
	}
	h := launcherHTML(launcherInfo{Version: "1.0.0 (abc1234)", Publisher: "the owner"}, screen{})
	for _, want := range []string{"Settings on this PC", "Check for updates", "Sign out", "ccw:do:", "Publisher"} {
		if !strings.Contains(h, want) {
			t.Errorf("the app's own page lacks %q", want)
		}
	}
	if js := aboutJS(aboutState{Rows: []aboutRow{{"x", "</script>", true}}, Open: "all"}); strings.Contains(js, "</script>") || !strings.Contains(js, `"open":"all"`) {
		t.Errorf("aboutJS: %s", js)
	}
}

func TestTrayShape(t *testing.T) {
	a := trayFacts{Lines: []string{"x"}, Waking: "about 0:25", Files: 2, Popouts: 1}
	b := a
	b.Waking, b.Files, b.Popouts = "about 0:20", 4, 3
	if trayShape(trayRows(a)) != trayShape(trayRows(b)) {
		t.Error("a label or a count must not rebuild the menu")
	}
	b.Waking = ""
	if trayShape(trayRows(a)) == trayShape(trayRows(b)) {
		t.Error("a row that goes must")
	}
}
