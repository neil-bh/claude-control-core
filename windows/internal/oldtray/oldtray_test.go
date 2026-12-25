package oldtray

import (
	"strings"
	"testing"

	"claudecontrol/internal/install"
)

var env = install.Env{LocalAppData: `C:\Users\owner\AppData\Local`, AppData: `C:\Users\owner\AppData\Roaming`}

// The paths must be exactly what server/tray/install.ps1 creates ([Environment]::GetFolderPath('Programs') and
// ('Startup') are under %APPDATA%\Microsoft\Windows\Start Menu\Programs).
func TestPlanMatchesTheOldInstaller(t *testing.T) {
	p := PlanFor(env, `C:\Users\owner\OneDrive\Desktop`, `C:\ProgramData`)
	want := []string{
		`C:\Users\owner\AppData\Roaming\Microsoft\Windows\Start Menu\Programs\Startup\Claude Control Tray.lnk`,
		`C:\Users\owner\AppData\Roaming\Microsoft\Windows\Start Menu\Programs\Claude Control Tray.lnk`,
		`C:\Users\owner\AppData\Local\Programs\Claude Control Tray`,
		`C:\Users\owner\AppData\Local\Claude Control Tray`,
		`C:\Users\owner\AppData\Roaming\Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar\Claude Control Tray.lnk`,
		`C:\Users\owner\OneDrive\Desktop\Claude Control Tray.lnk`,
		`C:\ProgramData\Microsoft\Windows\Start Menu\Programs\Startup\Claude Control Tray.lnk`,
		`C:\ProgramData\Microsoft\Windows\Start Menu\Programs\Claude Control Tray.lnk`,
		`C:\ProgramData\Claude Control Tray`,
	}
	if len(p.Paths()) != len(want) {
		t.Fatalf("%d paths, want %d: %v", len(p.Paths()), len(want), p.Paths())
	}
	for i, got := range p.Paths() {
		if got != want[i] {
			t.Errorf("path %d = %s\nwant %s", i, got, want[i])
		}
	}
	// never anything of Claude Control's own
	for _, x := range p.Paths() {
		if install.SamePath(x, env.Dir()) || install.SamePath(x, env.DataDir()) || install.SamePath(x, env.Shortcut()) || !strings.Contains(x, "Claude Control Tray") {
			t.Errorf("the old-tray plan must not touch %s", x)
		}
	}
}

func TestPresent(t *testing.T) {
	p := PlanFor(env, "", "")
	if len(p.Paths()) != 5 {
		t.Fatalf("without a desktop or ProgramData only the user's own paths and the taskbar pin: %v", p.Paths())
	}
	have := map[string]bool{p.Dir: true, p.Startup: true}
	got := p.Present(func(s string) bool { return have[s] })
	if len(got) != 2 || got[0] != p.Startup || got[1] != p.Dir {
		t.Fatalf("present = %v (the Startup entry first)", got)
	}
	if len(p.Present(func(string) bool { return false })) != 0 {
		t.Fatal("nothing present must plan nothing (and no toast)")
	}
}

func TestIsTrayProcess(t *testing.T) {
	yes := `"C:\WINDOWS\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "C:\Users\owner\AppData\Local\Programs\Claude Control Tray\ClaudeControlTray.ps1"`
	if !IsTrayProcess(yes) {
		t.Fatal("the tray's own command line")
	}
	for _, no := range []string{`"C:\...\ClaudeControl.exe" -tray`, `powershell.exe -Command Get-Process`, `notepad ClaudeControlTray.ps1`} {
		if IsTrayProcess(no) {
			t.Errorf("not the tray: %s", no)
		}
	}
}

func TestIsTrayCommand(t *testing.T) {
	for _, yes := range []string{`wscript.exe "C:\Users\owner\AppData\Local\Programs\Claude Control Tray\ClaudeControlTray.vbs"`,
		`powershell -File "D:\x\CLAUDECONTROLTRAY.PS1"`} {
		if !IsTrayCommand(yes) {
			t.Errorf("tray: %s", yes)
		}
	}
	for _, no := range []string{`"C:\Users\owner\AppData\Local\Programs\Claude Control\ClaudeControl.exe" -tray`, `C:\Tools\ClaudeControlTrayHelper.exe`, ``} {
		if IsTrayCommand(no) {
			t.Errorf("not the tray: %s", no)
		}
	}
}

func TestMessage(t *testing.T) {
	p := PlanFor(env, "", "")
	got := Message([]string{Describe(p, p.Startup), Describe(p, p.Dir), "the Run value \"Claude Control Tray\""})
	if !strings.Contains(got, "Removed: its Startup shortcut; its program folder; the Run value") {
		t.Errorf("%q", got)
	}
}
