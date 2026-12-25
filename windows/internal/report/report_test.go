package report

import (
	"strings"
	"testing"
	"time"
)

func TestReports(t *testing.T) {
	got := Reports("1.0.0", `C:\Users\owner\AppData\Local\Programs\Claude Control\ClaudeControl.exe`, []Found{
		{AppID: "OneDevelopment.RBVControl", Version: "v1.4.2", Location: `C:\Users\owner\AppData\Local\Programs\RBV Control`},
		{AppID: "OneDevelopment.TunnelControl", Version: "2.3.0", Location: "bad\npath"},
		{AppID: "Some.Other.App", Version: "9.9"},
	})
	if len(got) != 3 || got[0].App != "windows" || got[1].App != "tunnel" || got[2].App != "rbv" {
		t.Fatalf("%+v", got)
	}
	if got[2].Version != "1.4.2" || got[1].Path != "" || !got[0].Installed {
		t.Fatalf("version trimmed, a path with a control character dropped: %+v", got)
	}
	if r := Reports("dev", "x", []Found{{AppID: "OneDevelopment.TunnelControl", Version: ""}}); len(r) != 0 {
		t.Fatalf("a dev build and an entry with no version are not reported: %+v", r)
	}
}

// Tunnel Control installed after the app started (18 Nov): the next look must send it, without waiting for a
// restart; nothing unchanged is sent again until six hours have passed; a failed POST is retried.
func TestSchedule(t *testing.T) {
	t0 := time.Date(2026, 11, 18, 9, 0, 0, 0, time.UTC)
	self := Report{App: "windows", Version: "1.1.0", Installed: true}
	rbv := Report{App: "rbv", Version: "1.4.2", Installed: true}
	tun := Report{App: "tunnel", Version: "2.3.0", Installed: true}
	var s Schedule
	all := func(n int) []bool {
		b := make([]bool, n)
		for i := range b {
			b[i] = true
		}
		return b
	}

	cur := []Report{self, rbv}
	due := s.Due(t0, cur)
	if len(due) != 2 {
		t.Fatalf("first look sends everything: %+v", due)
	}
	if s.Started() {
		t.Fatal("nothing sent yet")
	}
	s.Done(t0, cur, due, all(len(due)))
	if !s.Started() {
		t.Fatal("started")
	}
	if d := s.Due(t0.Add(LookEvery), cur); len(d) != 0 {
		t.Fatalf("nothing changed: nothing to send, got %+v", d)
	}
	// Tunnel Control appears
	cur = []Report{self, tun, rbv}
	due = s.Due(t0.Add(2*LookEvery), cur)
	if len(due) != 1 || due[0] != tun {
		t.Fatalf("only the new app is sent: %+v", due)
	}
	s.Done(t0.Add(2*LookEvery), cur, due, []bool{false}) // the board was down
	if d := s.Due(t0.Add(3*LookEvery), cur); len(d) != 1 || d[0] != tun {
		t.Fatalf("a failed send is tried again: %+v", d)
	}
	s.Done(t0.Add(3*LookEvery), cur, []Report{tun}, []bool{true})
	// an update changes RBV's version
	rbv2 := rbv
	rbv2.Version = "1.5.0"
	cur = []Report{self, tun, rbv2}
	if d := s.Due(t0.Add(4*LookEvery), cur); len(d) != 1 || d[0] != rbv2 {
		t.Fatalf("a new version is sent: %+v", d)
	}
	s.Done(t0.Add(4*LookEvery), cur, []Report{rbv2}, []bool{true})
	// six hours after the first full send, everything again
	late := t0.Add(RefreshEvery)
	if d := s.Due(late, cur); len(d) != 3 {
		t.Fatalf("after 6 h everything is sent again: %+v", d)
	}
	s.Done(late, cur, cur, []bool{true, false, true})
	if d := s.Due(late.Add(LookEvery), cur); len(d) != 3 {
		t.Fatalf("a full send with a failure keeps the refresh due: %+v", d)
	}
	s.Done(late.Add(LookEvery), cur, cur, all(3))
	if d := s.Due(late.Add(2*LookEvery), cur); len(d) != 0 {
		t.Fatalf("after a good full send, quiet again: %+v", d)
	}
}

// the owner, 18 Nov: the board showed RBV Control as running but never Tunnel Control. Each report now says whether the
// app's process runs; starting or stopping it is sent at the next look, and a running app is said again every
// AliveEvery so the board (which believes "running" for 12 minutes) stops showing it once the PC sleeps.
func TestRunning(t *testing.T) {
	got := Reports("1.2.1", "x", []Found{{AppID: "OneDevelopment.TunnelControl", Version: "1.8.0", Running: true},
		{AppID: "OneDevelopment.RBVControl", Version: "1.4.0"}})
	if len(got) != 3 || !got[0].Running || !got[1].Running || got[2].Running {
		t.Fatalf("self running, tunnel running, rbv not: %+v", got)
	}
	t0 := time.Date(2026, 11, 18, 18, 0, 0, 0, time.UTC)
	tun := Report{App: "tunnel", Version: "1.8.0", Installed: true}
	var s Schedule
	cur := []Report{tun}
	s.Done(t0, cur, s.Due(t0, cur), []bool{true})
	up := tun
	up.Running = true
	cur = []Report{up}
	if d := s.Due(t0.Add(LookEvery), cur); len(d) != 1 || !d[0].Running {
		t.Fatalf("starting Tunnel Control is sent at the next look: %+v", d)
	}
	s.Done(t0.Add(LookEvery), cur, cur, []bool{true})
	if d := s.Due(t0.Add(2*LookEvery), cur); len(d) != 0 {
		t.Fatalf("still running 2 min later: nothing yet: %+v", d)
	}
	if d := s.Due(t0.Add(LookEvery+AliveEvery), cur); len(d) != 1 {
		t.Fatalf("still running after AliveEvery: said again: %+v", d)
	}
	s.Done(t0.Add(LookEvery+AliveEvery), cur, cur, []bool{true})
	if d := s.Due(t0.Add(LookEvery+AliveEvery+LookEvery), []Report{tun}); len(d) != 1 || d[0].Running {
		t.Fatalf("closing it is sent at the next look: %+v", d)
	}
	s.Done(t0.Add(3*LookEvery+AliveEvery), []Report{tun}, []Report{tun}, []bool{true})
	if d := s.Due(t0.Add(3*LookEvery+3*AliveEvery), []Report{tun}); len(d) != 0 {
		t.Fatalf("a closed app is not said again until the 6-hour refresh: %+v", d)
	}
}

func TestLaunchers(t *testing.T) {
	l := Launchers([]Found{{AppID: "OneDevelopment.RBVControl", Version: "1.0.0", Location: `C:\Apps\RBV\`, Running: true}})
	if len(l) != 2 || l[0].App != "tunnel" || l[0].Visible {
		t.Fatalf("tunnel should be hidden: %+v", l)
	}
	if !l[1].Visible || l[1].Label != "RBV Control · running (show)" || l[1].Exe != `C:\Apps\RBV\RBVControl.exe` {
		t.Fatalf("rbv: %+v", l[1])
	}
	if got := Launchers(nil)[0].Label; got != "Open Tunnel Control" {
		t.Fatal(got)
	}
	for _, x := range l {
		if strings.Contains(strings.ToLower(x.Label), "companion") {
			t.Fatal("Companion is Android only")
		}
	}
}
