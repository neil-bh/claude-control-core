// Package install is where Claude Control for Windows lives and how it is registered, per the family's shared
// contract (new-project-template docs/specs/windows-app-install.md): one per-user copy at
// %LOCALAPPDATA%\Programs\Claude Control\ClaudeControl.exe, an Add/Remove Programs entry under HKCU, a Start menu
// entry under the publisher folder, an optional "start with Windows" Run value, and -uninstall to take it all away.
// Nothing needs admin rights.
//
// The plan (paths, registry values, what an uninstall removes) is pure and tested on Linux; the Windows-only file
// carries it out.
package install

import (
	"io"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"time"

	"claudecontrol/internal/update"
)

// Publisher is the Start menu folder and the "Publisher" of the Add/Remove Programs entry. Build-time setting:
// -ldflags "-X claudecontrol/internal/install.Publisher=Your Name".
var Publisher = "One Development"

const (
	AppID       = "OneDevelopment.ClaudeControl"
	DisplayName = "Claude Control"
	ExeName     = "ClaudeControl.exe"

	UninstallKey = `Software\Microsoft\Windows\CurrentVersion\Uninstall\` + AppID
	RunKey       = `Software\Microsoft\Windows\CurrentVersion\Run`
	RunName      = DisplayName
	// ToastAUMIDKey is where Wails' notification service registers the app for toasts (its CustomActivator value
	// holds the CLSID it registered too).
	ToastAUMIDKey = `Software\Classes\AppUserModelId\` + DisplayName
)

// Env is the two folders everything hangs off (%LOCALAPPDATA% and %APPDATA%).
type Env struct{ LocalAppData, AppData string }

// FromOS reads them from the environment.
func FromOS() Env { return Env{os.Getenv("LOCALAPPDATA"), os.Getenv("APPDATA")} }

// Join joins Windows path parts with backslashes (whatever the OS running the tests).
func Join(parts ...string) string {
	var out []string
	for i, p := range parts {
		if i > 0 {
			p = strings.TrimLeft(p, `\/`)
		}
		if i < len(parts)-1 {
			p = strings.TrimRight(p, `\/`)
		}
		if p != "" {
			out = append(out, p)
		}
	}
	return strings.Join(out, `\`)
}

func (e Env) Dir() string         { return Join(e.LocalAppData, "Programs", DisplayName) }
func (e Env) Exe() string         { return Join(e.Dir(), ExeName) }
func (e Env) StartMenu() string   { return Join(e.AppData, `Microsoft\Windows\Start Menu\Programs`) }
func (e Env) Shortcut() string    { return Join(e.StartMenu(), Publisher, DisplayName+".lnk") }
func (e Env) SettingsDir() string { return Join(e.AppData, DisplayName) }      // kept on uninstall unless -purge
func (e Env) DataDir() string     { return Join(e.LocalAppData, DisplayName) } // WebView2 profile, log; same rule
func (e Env) Valid() bool         { return e.LocalAppData != "" && e.AppData != "" }

// SamePath compares two Windows paths as Windows does (case-insensitive, either slash).
func SamePath(a, b string) bool {
	n := func(s string) string { return strings.ToLower(strings.TrimRight(strings.ReplaceAll(s, "/", `\`), `\`)) }
	return n(a) == n(b)
}

// IsInstalled says whether exe is the installed copy.
func (e Env) IsInstalled(exe string) bool { return e.Valid() && SamePath(exe, e.Exe()) }

// RunCommand is the "start with Windows" command: the installed copy, straight to the tray.
func RunCommand(exe string) string { return `"` + exe + `" -tray` }

// RegValue is one value of the Add/Remove Programs entry.
type RegValue struct {
	Name  string
	Str   string
	DWord uint32
	IsDW  bool
}

// UninstallValues is the Add/Remove Programs entry, per the contract. installDate (yyyymmdd) is kept from an
// earlier entry so updating does not make it look newly installed; "" means today.
func UninstallValues(exe, version string, sizeKB uint32, installDate string, now time.Time) []RegValue {
	if installDate == "" {
		installDate = now.Format("20060102")
	}
	q := `"` + exe + `"`
	dir := exe[:max(0, strings.LastIndex(exe, `\`))]
	vals := []RegValue{
		{Name: "DisplayName", Str: DisplayName},
		{Name: "DisplayVersion", Str: version},
		{Name: "Publisher", Str: Publisher},
		{Name: "InstallLocation", Str: dir},
		{Name: "DisplayIcon", Str: exe + ",0"},
		{Name: "UninstallString", Str: q + " -uninstall"},
		{Name: "QuietUninstallString", Str: q + " -uninstall -quiet"},
		{Name: "InstallDate", Str: installDate},
		{Name: "NoModify", DWord: 1, IsDW: true},
		{Name: "NoRepair", DWord: 1, IsDW: true},
		{Name: "EstimatedSize", DWord: sizeKB, IsDW: true},
	}
	sort.Slice(vals, func(i, j int) bool { return vals[i].Name < vals[j].Name })
	return vals
}

// Step is one thing an uninstall does, in order.
type Step struct {
	Kind   string // stop-others | run-value | shortcut | folder-if-empty | reg-key | dir | dir-after-exit
	Target string
}

// UninstallPlan is what -uninstall removes, in order: the other running copies, the start-with-Windows value, the
// Start menu entry (and the publisher folder if no family app is left in it), the Add/Remove Programs entry,
// the toast registration, the settings and data only with purge, and last the install folder (after this copy exits).
func UninstallPlan(e Env, purge bool, toastCLSID string) []Step {
	steps := []Step{
		{"stop-others", e.Dir()},
		{"run-value", RunKey + `\` + RunName},
		{"shortcut", e.Shortcut()},
		{"folder-if-empty", Join(e.StartMenu(), Publisher)},
		{"reg-key", UninstallKey},
	}
	// the toast registration Wails' notifications make (AppUserModelId\<name> names the CLSID it registered)
	if toastCLSID != "" {
		steps = append(steps, Step{"reg-key", `Software\Classes\CLSID\` + toastCLSID})
	}
	steps = append(steps, Step{"reg-key", ToastAUMIDKey}, Step{"reg-key", `Software\` + DisplayName})
	if purge {
		steps = append(steps, Step{"dir", e.SettingsDir()}, Step{"dir", e.DataDir()})
	}
	return append(steps, Step{"dir-after-exit", e.Dir()})
}

// ---------------------------------------------------------------------------------------------- placing the exe

// Swap makes newPath the copy at dst. The copy already there may be running: Windows lets a running .exe be renamed
// (not deleted), so it is moved aside (ClaudeControl.old*.exe, removed by CleanOld at a later start). On a failed
// second rename the old copy is put back. aside is where the old copy went ("" when there was none), for Restore.
func Swap(newPath, dst string) (aside string, err error) {
	if _, err := os.Stat(dst); err != nil {
		return "", os.Rename(newPath, dst)
	}
	dir := filepath.Dir(dst)
	aside = filepath.Join(dir, "ClaudeControl.old.exe")
	if os.Remove(aside) != nil {
		if _, err := os.Stat(aside); err == nil { // still running from there: another name
			aside = filepath.Join(dir, "ClaudeControl.old-"+strconv.FormatInt(time.Now().UnixNano(), 36)+".exe")
		}
	}
	if err := os.Rename(dst, aside); err != nil {
		return "", err
	}
	if err := os.Rename(newPath, dst); err != nil {
		_ = os.Rename(aside, dst)
		return "", err
	}
	return aside, nil
}

// Restore undoes a Swap: the copy moved aside goes back to dst (the new one, never started, is removed).
func Restore(dst, aside string) error {
	if aside == "" {
		return nil
	}
	if err := os.Remove(dst); err != nil && !os.IsNotExist(err) {
		return err
	}
	return os.Rename(aside, dst)
}

// CleanOld removes copies an earlier update moved aside and a half-written download (one still running stays).
func CleanOld(dir string) {
	old, _ := filepath.Glob(filepath.Join(dir, "ClaudeControl.old*.exe"))
	for _, p := range old {
		_ = os.Remove(p)
	}
	_ = os.Remove(filepath.Join(dir, "ClaudeControl.new.exe"))
}

// CopyFile copies src to dst (a plain copy: the browser's "downloaded from the internet" mark does not come along).
func CopyFile(src, dst string) error {
	in, err := os.Open(src)
	if err != nil {
		return err
	}
	defer in.Close()
	out, err := os.OpenFile(dst, os.O_CREATE|os.O_TRUNC|os.O_WRONLY, 0o700)
	if err != nil {
		return err
	}
	if _, err := io.Copy(out, in); err != nil {
		out.Close()
		return err
	}
	return out.Close()
}

// ---------------------------------------------------------------------------------------------- start-up flags

// Args are the flags this app understands. Anything else is ignored (a toast activation passes its own).
type Args struct {
	Tray      bool // start in the tray (start with Windows)
	Portable  bool // run from where it is: no install, no registry
	Uninstall bool
	Quiet     bool
	Purge     bool
	Upgraded  bool // a newer copy was just placed: an older one still running hands over to it
	Updated   bool // started by this app's own self-update
	After     int  // wait for this pid (the copy being replaced) to exit first
	Board     string
	Force     bool // install even over a newer installed version
}

// ParseArgs reads the command line (without the program name).
func ParseArgs(args []string) Args {
	var a Args
	for i := 0; i < len(args); i++ {
		switch strings.ToLower(args[i]) {
		case "-tray", "--tray":
			a.Tray = true
		case "-portable", "--portable":
			a.Portable = true
		case "-uninstall", "--uninstall", "/uninstall":
			a.Uninstall = true
		case "-quiet", "--quiet", "/quiet":
			a.Quiet = true
		case "-purge", "--purge":
			a.Purge = true
		case "-force", "--force":
			a.Force = true
		case "-upgraded":
			a.Upgraded = true
		case "-updated":
			a.Updated = true
		case "-after":
			if i+1 < len(args) {
				a.After, _ = strconv.Atoi(args[i+1])
				i++
			}
		case "-board", "--board":
			if i+1 < len(args) {
				a.Board = args[i+1]
				i++
			}
		}
	}
	return a
}

// Downgrade says whether installing self over installed would put an older version in place: both real versions
// (numbers and dots) and installed newer. A development build, or an install with no readable version, is never
// a downgrade (there is nothing to compare).
func Downgrade(installed, self string) bool {
	return update.ValidVersion(installed) && update.ValidVersion(self) && update.Compare(installed, self) > 0
}

// DowngradeMessage is what the owner is told when a downgrade is refused.
func DowngradeMessage(installed, self string) string {
	return "Claude Control " + installed + " is installed, and this download is the older " + self + ", so it has not " +
		"replaced it. The installed version starts instead.\n\nTo install the older version anyway, run this file with -force."
}
