package install

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

var env = Env{LocalAppData: `C:\Users\owner\AppData\Local`, AppData: `C:\Users\owner\AppData\Roaming`}

func TestPathsFollowTheContract(t *testing.T) {
	for got, want := range map[string]string{
		env.Exe():         `C:\Users\owner\AppData\Local\Programs\Claude Control\ClaudeControl.exe`,
		env.Shortcut():    `C:\Users\owner\AppData\Roaming\Microsoft\Windows\Start Menu\Programs\One Development\Claude Control.lnk`,
		env.SettingsDir(): `C:\Users\owner\AppData\Roaming\Claude Control`,
		env.DataDir():     `C:\Users\owner\AppData\Local\Claude Control`,
		UninstallKey:      `Software\Microsoft\Windows\CurrentVersion\Uninstall\OneDevelopment.ClaudeControl`,
	} {
		if got != want {
			t.Errorf("got %s\nwant %s", got, want)
		}
	}
	if !env.IsInstalled(`c:/users/OWNER/appdata/local/programs/claude control/claudecontrol.exe`) {
		t.Error("the installed copy must be recognised whatever the case or slashes")
	}
	if env.IsInstalled(`C:\Users\owner\Downloads\ClaudeControl.exe`) || (Env{}).IsInstalled(`ClaudeControl.exe`) {
		t.Error("a downloaded copy, or one with no environment, is not the installed one")
	}
}

func TestUninstallEntry(t *testing.T) {
	now := time.Date(2026, 11, 18, 10, 0, 0, 0, time.UTC)
	vals := UninstallValues(env.Exe(), "1.0.0", 12345, "", now)
	got := map[string]RegValue{}
	for _, v := range vals {
		got[v.Name] = v
	}
	for name, want := range map[string]string{
		"DisplayName": "Claude Control", "DisplayVersion": "1.0.0", "Publisher": "One Development",
		"InstallLocation": `C:\Users\owner\AppData\Local\Programs\Claude Control`, "DisplayIcon": env.Exe() + ",0",
		"UninstallString":      `"` + env.Exe() + `" -uninstall`,
		"QuietUninstallString": `"` + env.Exe() + `" -uninstall -quiet`, "InstallDate": "20261118",
	} {
		if got[name].Str != want || got[name].IsDW {
			t.Errorf("%s = %q, want %q", name, got[name].Str, want)
		}
	}
	for name, want := range map[string]uint32{"NoModify": 1, "NoRepair": 1, "EstimatedSize": 12345} {
		if !got[name].IsDW || got[name].DWord != want {
			t.Errorf("%s = %+v, want DWORD %d", name, got[name], want)
		}
	}
	if len(vals) != 11 {
		t.Errorf("%d values, want the contract's 11", len(vals))
	}
	again := UninstallValues(env.Exe(), "1.0.1", 1, "20261001", now)
	for _, v := range again {
		if v.Name == "InstallDate" && v.Str != "20261001" {
			t.Error("an update must keep the first install date")
		}
	}
}

func TestUninstallPlan(t *testing.T) {
	p := UninstallPlan(env, false, "{ABC}")
	var kinds []string
	for _, s := range p {
		kinds = append(kinds, s.Kind+" "+s.Target)
	}
	all := strings.Join(kinds, "\n")
	if p[0].Kind != "stop-others" || p[len(p)-1].Kind != "dir-after-exit" || p[len(p)-1].Target != env.Dir() {
		t.Fatalf("stop first, the install folder last:\n%s", all)
	}
	for _, want := range []string{"run-value " + RunKey + `\Claude Control`, "shortcut " + env.Shortcut(), "reg-key " + UninstallKey,
		`reg-key Software\Classes\CLSID\{ABC}`, `reg-key Software\Classes\AppUserModelId\Claude Control`} {
		if !strings.Contains(all, want) {
			t.Errorf("plan lacks %q:\n%s", want, all)
		}
	}
	if strings.Contains(all, env.SettingsDir()) || strings.Contains(all, env.DataDir()+"\n") {
		t.Errorf("settings must be kept without -purge:\n%s", all)
	}
	purge := UninstallPlan(env, true, "")
	n := 0
	for _, s := range purge {
		if s.Kind == "dir" && (s.Target == env.SettingsDir() || s.Target == env.DataDir()) {
			n++
		}
	}
	if n != 2 {
		t.Errorf("-purge must remove settings and data: %+v", purge)
	}
	for _, s := range append(p, purge...) {
		if strings.Contains(s.Target, "Claude Control Tray") || strings.Contains(s.Target, "Tunnel") || strings.Contains(s.Target, "RBV") {
			t.Errorf("uninstall must touch only its own things: %+v", s)
		}
	}
}

func TestSwapKeepsTheOldCopyUntilTheNewOneIsIn(t *testing.T) {
	dir := t.TempDir()
	dst := filepath.Join(dir, "ClaudeControl.exe")
	os.WriteFile(dst, []byte("old"), 0o700)
	nw := filepath.Join(dir, "ClaudeControl.new.exe")
	os.WriteFile(nw, []byte("new"), 0o700)
	aside, err := Swap(nw, dst)
	if err != nil {
		t.Fatal(err)
	}
	if b, _ := os.ReadFile(dst); string(b) != "new" {
		t.Fatalf("dst = %q", b)
	}
	if b, _ := os.ReadFile(filepath.Join(dir, "ClaudeControl.old.exe")); string(b) != "old" {
		t.Fatal("the old copy must be moved aside, not deleted (it may be running)")
	}
	if _, err := Swap(filepath.Join(dir, "missing.exe"), dst); err == nil {
		t.Fatal("swapping in a missing file must fail")
	}
	if b, _ := os.ReadFile(dst); string(b) != "new" {
		t.Fatal("a failed swap must put the current copy back")
	}
	CleanOld(dir)
	left, _ := filepath.Glob(filepath.Join(dir, "*"))
	if len(left) != 1 {
		t.Fatalf("CleanOld left %v", left)
	}
	_ = aside
}

func TestRestoreUndoesASwap(t *testing.T) {
	dir := t.TempDir()
	dst := filepath.Join(dir, "ClaudeControl.exe")
	os.WriteFile(dst, []byte("old"), 0o700)
	nw := filepath.Join(dir, "ClaudeControl.new.exe")
	os.WriteFile(nw, []byte("new"), 0o700)
	aside, err := Swap(nw, dst)
	if err != nil || aside == "" {
		t.Fatal(aside, err)
	}
	if err := Restore(dst, aside); err != nil {
		t.Fatal(err)
	}
	if b, _ := os.ReadFile(dst); string(b) != "old" {
		t.Fatalf("after Restore dst = %q, want the old build back", b)
	}
	if left, _ := filepath.Glob(filepath.Join(dir, "*")); len(left) != 1 {
		t.Fatalf("Restore left %v", left)
	}
}

func TestParseArgs(t *testing.T) {
	a := ParseArgs([]string{"-tray", "-after", "4242", "-updated", "-board", "https://x.ts.net", "-Embedding"})
	if !a.Tray || a.After != 4242 || !a.Updated || a.Board != "https://x.ts.net" || a.Uninstall {
		t.Fatalf("%+v", a)
	}
	if a := ParseArgs([]string{"-uninstall", "-quiet", "-purge"}); !a.Uninstall || !a.Quiet || !a.Purge {
		t.Fatalf("%+v", a)
	}
	if RunCommand(env.Exe()) != `"`+env.Exe()+`" -tray` {
		t.Fatal(RunCommand(env.Exe()))
	}
}

func TestDowngrade(t *testing.T) {
	for _, c := range []struct {
		inst, self string
		want       bool
	}{{"1.1.0", "1.0.0", true}, {"1.1.0", "1.1.0", false}, {"1.0.0", "1.1.0", false}, {"1.10", "1.9.9", true},
		{"", "1.0.0", false}, {"1.1.0", "dev", false}, {"garbage", "1.0.0", false}} {
		if got := Downgrade(c.inst, c.self); got != c.want {
			t.Errorf("Downgrade(%q, %q) = %v", c.inst, c.self, got)
		}
	}
	if a := ParseArgs([]string{"-force"}); !a.Force {
		t.Error("-force")
	}
	if m := DowngradeMessage("1.1.0", "1.0.0"); !strings.Contains(m, "-force") {
		t.Error(m)
	}
}
