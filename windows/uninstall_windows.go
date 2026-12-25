//go:build windows

// The uninstall, and the removal of the old PowerShell tray (plans in internal/install and internal/oldtray).
package main

import (
	"fmt"
	"io"
	"log"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"time"

	"golang.org/x/sys/windows"
	"golang.org/x/sys/windows/registry"

	"claudecontrol/internal/install"
	"claudecontrol/internal/oldtray"
)

// stopOthers ends every process running from dir except this one.
func stopOthers(dir string) {
	ps := "Get-Process | Where-Object { $_.Id -ne " + strconv.Itoa(os.Getpid()) + " -and $_.Path -and $_.Path.StartsWith(" +
		psQuote(dir+`\`) + ", 'OrdinalIgnoreCase') } | Stop-Process -Force -ErrorAction SilentlyContinue"
	_ = powershell(ps)
}

func toastCLSID() string {
	k, err := registry.OpenKey(registry.CURRENT_USER, install.ToastAUMIDKey, registry.QUERY_VALUE)
	if err != nil {
		return ""
	}
	defer k.Close()
	v, _, _ := k.GetStringValue("CustomActivator")
	if !strings.HasPrefix(v, "{") || !strings.HasSuffix(v, "}") || len(v) > 40 {
		return ""
	}
	return v
}

func deleteKeyTree(path string) {
	k, err := registry.OpenKey(registry.CURRENT_USER, path, registry.ENUMERATE_SUB_KEYS)
	if err == nil {
		subs, _ := k.ReadSubKeyNames(-1)
		k.Close()
		for _, s := range subs {
			deleteKeyTree(path + `\` + s)
		}
	}
	_ = registry.DeleteKey(registry.CURRENT_USER, path)
}

// runUninstall carries out install.UninstallPlan.
func runUninstall(e install.Env, quiet, purge bool) {
	if !e.Valid() {
		return
	}
	if !quiet && messageBox("Remove Claude Control from this computer?\n\nYour settings are kept unless you remove them with -purge.",
		windows.MB_YESNO|windows.MB_ICONQUESTION|windows.MB_DEFBUTTON2) != 6 {
		return
	}
	if logFile != nil { // the log is in the data folder -purge removes: let go of it
		log.SetOutput(io.Discard)
		_ = logFile.Close()
	}
	var afterExit []string
	for _, s := range install.UninstallPlan(e, purge, toastCLSID()) {
		switch s.Kind {
		case "stop-others":
			stopOthers(s.Target)
		case "run-value":
			_ = setStartWithWindows(false, "")
		case "shortcut":
			_ = os.Remove(s.Target)
		case "folder-if-empty":
			_ = os.Remove(s.Target) // fails, harmlessly, while another family app is there
		case "reg-key":
			deleteKeyTree(s.Target)
		case "dir":
			if os.RemoveAll(s.Target) != nil {
				afterExit = append(afterExit, s.Target) // WebView2 helpers may still hold files: try again later
			}
		case "dir-after-exit":
			self := selfPath()
			entries, _ := os.ReadDir(s.Target)
			for _, en := range entries {
				p := filepath.Join(s.Target, en.Name())
				if !install.SamePath(p, self) {
					_ = os.RemoveAll(p)
				}
			}
			afterExit = append(afterExit, s.Target)
		}
	}
	if !quiet { // before the clean-up starts: this copy must have exited for its folder to go
		messageBox("Claude Control has been removed.", windows.MB_OK|windows.MB_ICONINFORMATION)
	}
	// this copy is still running from the install folder: a short-lived cmd removes what is left once it has
	// exited, trying every 2 s for about 30 s
	for _, d := range afterExit {
		cmd := hidden(exec.Command("cmd.exe", "/c", removeLaterCmd(d)))
		cmd.Dir = os.TempDir()
		_ = cmd.Start()
	}
}

func removeLaterCmd(dir string) string {
	return fmt.Sprintf(`for /L %%i in (1,1,15) do (ping -n 3 127.0.0.1 >nul & rmdir /s /q "%s" 2>nul & if not exist "%s" exit /b 0)`, dir, dir)
}

// removeOldTray takes away the PowerShell tray, whatever of it is here: its files and shortcuts (oldtray.PlanFor),
// any HKCU Run value and scheduled task that starts it, and a running copy. It returns what was removed, in words
// for the notification (the full paths go to the log); nothing removed, nothing said. With skipTaskScan (a clean
// pass was already recorded for this version) the PowerShell scheduled-task scan is skipped; the file and Run-value
// checks are cheap and always run. clean is true when nothing was found and the task scan ran and succeeded.
func removeOldTray(e install.Env, skipTaskScan bool) (removed []string, clean bool) {
	desktop, _ := windows.KnownFolderPath(windows.FOLDERID_Desktop, 0)
	p := oldtray.PlanFor(e, desktop, os.Getenv("ProgramData"))
	found := p.Present(func(s string) bool { _, err := os.Stat(s); return err == nil })
	runVals := trayRunValues()
	var tasks []string
	scanned := false
	if !skipTaskScan {
		tasks, scanned = trayTasks(false)
	}
	if len(found) == 0 && len(runVals) == 0 && len(tasks) == 0 {
		return nil, scanned
	}
	if skipTaskScan { // something is here after all: look for its task too
		tasks, _ = trayTasks(false)
	}
	// what would start it again goes first: the Run values and tasks, then a running copy, then its files
	if len(runVals) > 0 {
		if k, err := registry.OpenKey(registry.CURRENT_USER, install.RunKey, registry.SET_VALUE); err == nil {
			for _, n := range runVals {
				if err := k.DeleteValue(n); err == nil {
					log.Printf("old tray: removed the Run value %q", n)
					removed = append(removed, "the start-with-Windows entry \""+n+"\"")
				}
			}
			k.Close()
		}
	}
	for _, n := range func() []string { n, _ := trayTasks(true); return n }() {
		log.Printf("old tray: removed the scheduled task %q", n)
		removed = append(removed, "the scheduled task \""+n+"\"")
	}
	// stop a running copy (it holds its folder); the same match its own installer used
	_ = powershell("Get-CimInstance Win32_Process -Filter \"Name = 'powershell.exe'\" -ErrorAction SilentlyContinue | " +
		"Where-Object { $_.CommandLine -like '*" + oldtray.Script + "*' } | " +
		"ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }")
	time.Sleep(500 * time.Millisecond)
	for _, x := range found {
		if err := os.RemoveAll(x); err != nil {
			log.Printf("old tray: could not remove %s: %v", x, err)
			continue
		}
		log.Printf("old tray: removed %s", x)
		removed = append(removed, oldtray.Describe(p, x))
	}
	log.Printf("old tray: removed %d item(s)", len(removed))
	return removed, false
}

// trayRunValues are the names of HKCU Run values that start the old tray.
func trayRunValues() []string {
	k, err := registry.OpenKey(registry.CURRENT_USER, install.RunKey, registry.QUERY_VALUE)
	if err != nil {
		return nil
	}
	defer k.Close()
	names, _ := k.ReadValueNames(-1)
	var out []string
	for _, n := range names {
		if v, _, err := k.GetStringValue(n); err == nil && oldtray.IsTrayCommand(v) {
			out = append(out, n)
		}
	}
	return out
}

// trayTasks lists (and with remove, unregisters) this user's scheduled tasks whose action starts the old tray.
func trayTasks(remove bool) ([]string, bool) {
	act := ""
	if remove {
		act = "; $t | Unregister-ScheduledTask -Confirm:$false -ErrorAction SilentlyContinue"
	}
	script := "[Console]::OutputEncoding=[Text.Encoding]::UTF8; $t = @(Get-ScheduledTask -ErrorAction SilentlyContinue | " +
		"Where-Object { $a = ($_.Actions | ForEach-Object { [string]$_.Execute + ' ' + [string]$_.Arguments }) -join ' '; " +
		"$a -match 'ClaudeControlTray\\.(ps1|vbs)' }); $t | ForEach-Object { $_.TaskPath + $_.TaskName }" + act
	out, err := hidden(exec.Command("powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script)).Output()
	if err != nil {
		return nil, false
	}
	var names []string
	for _, l := range strings.Split(strings.ReplaceAll(string(out), "\r", ""), "\n") {
		if l = strings.TrimSpace(l); l != "" {
			names = append(names, l)
		}
	}
	return names, true
}
