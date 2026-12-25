//go:build windows

package main

// Windows plumbing: the install (self-placing, Add/Remove Programs, Start menu, start with Windows), the uninstall,
// the old PowerShell tray's removal, and reading the family apps' Add/Remove Programs entries. The plans these carry
// out are pure functions in internal/install and internal/oldtray, tested on Linux.

import (
	"fmt"
	"log"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
	"golang.org/x/sys/windows/registry"

	"claudecontrol/internal/install"
	"claudecontrol/internal/report"
	"claudecontrol/internal/update"
)

const createNoWindow = 0x08000000

var logFile *os.File

func hidden(cmd *exec.Cmd) *exec.Cmd {
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: createNoWindow}
	return cmd
}

func powershell(script string) error {
	return hidden(exec.Command("powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script)).Run()
}

func psQuote(s string) string { return "'" + strings.ReplaceAll(s, "'", "''") + "'" }

func selfPath() string {
	exe, err := os.Executable()
	if err != nil {
		return ""
	}
	if p, err := filepath.EvalSymlinks(exe); err == nil {
		return p
	}
	return exe
}

// selfInstall: a copy started from anywhere but the install folder puts itself there and starts that copy, which
// takes over from an older one still running. True: this process should just exit. Anything that goes wrong leaves
// it running from where it is.
func selfInstall(e install.Env, a install.Args) bool {
	// -upgraded: started by an install just now; never install again from there (a loop if paths disagree)
	if a.Portable || a.Upgraded || os.Getenv("CLAUDE_CONTROL_PORTABLE") != "" || !e.Valid() {
		return false
	}
	exe := selfPath()
	if exe == "" || isInstalledCopy(e) {
		return false
	}
	// an older download must not silently replace a newer install: start the installed one instead
	if inst := installedVersion(); !a.Force && install.Downgrade(inst, version) {
		if _, err := os.Stat(e.Exe()); err == nil {
			log.Printf("install: refused: %s is installed, this copy is %s (no -force)", inst, version)
			messageBox(install.DowngradeMessage(inst, version), windows.MB_OK|windows.MB_ICONINFORMATION)
			if err := exec.Command(e.Exe()).Start(); err != nil {
				log.Printf("install: start the installed copy: %v", err)
				return false
			}
			return true
		}
	}
	if err := os.MkdirAll(e.Dir(), 0o700); err != nil {
		log.Printf("install: %v", err)
		return false
	}
	tmp := filepath.Join(e.Dir(), "ClaudeControl.new.exe")
	if err := install.CopyFile(exe, tmp); err != nil {
		log.Printf("install: copy: %v", err)
		return false
	}
	if _, err := install.Swap(tmp, e.Exe()); err != nil {
		log.Printf("install: swap: %v", err)
		_ = os.Remove(tmp)
		return false
	}
	args := []string{"-upgraded"}
	if a.Force {
		args = append(args, "-force") // a running newer copy accepts the hand-over only with it
	}
	if a.Board != "" {
		args = append(args, "-board", a.Board)
	}
	if err := exec.Command(e.Exe(), args...).Start(); err != nil {
		log.Printf("install: start: %v", err)
		return false
	}
	return true
}

// isInstalledCopy: is this process the installed exe? By file identity, so a junction, a short (8.3) name or a
// different spelling of %LOCALAPPDATA% cannot make the installed copy look like a stranger.
func isInstalledCopy(e install.Env) bool {
	if !e.Valid() {
		return false
	}
	self := selfPath()
	if e.IsInstalled(self) {
		return true
	}
	a, err1 := os.Stat(self)
	b, err2 := os.Stat(e.Exe())
	return err1 == nil && err2 == nil && os.SameFile(a, b)
}

// registerInstalled writes the Add/Remove Programs entry (on every start, so the version there is the one running)
// and makes sure the Start menu entry exists.
func registerInstalled(e install.Env, version string) {
	exe := e.Exe()
	var sizeKB uint32
	if fi, err := os.Stat(exe); err == nil {
		sizeKB = uint32((fi.Size() + 1023) / 1024)
	}
	k, _, err := registry.CreateKey(registry.CURRENT_USER, install.UninstallKey, registry.SET_VALUE|registry.QUERY_VALUE)
	if err != nil {
		log.Printf("register: %v", err)
		return
	}
	defer k.Close()
	date, _, _ := k.GetStringValue("InstallDate")
	for _, v := range install.UninstallValues(exe, version, sizeKB, date, time.Now()) {
		if v.IsDW {
			_ = k.SetDWordValue(v.Name, v.DWord)
		} else {
			_ = k.SetStringValue(v.Name, v.Str)
		}
	}
	ensureShortcut(e)
}

func ensureShortcut(e install.Env) {
	lnk := e.Shortcut()
	if _, err := os.Stat(lnk); err == nil {
		return
	}
	_ = os.MkdirAll(filepath.Dir(lnk), 0o700)
	ps := "$s=(New-Object -ComObject WScript.Shell).CreateShortcut(" + psQuote(lnk) + ");$s.TargetPath=" + psQuote(e.Exe()) +
		";$s.WorkingDirectory=" + psQuote(e.Dir()) + ";$s.Description='Claude Control: your Claude sessions and usage';$s.Save()"
	if err := powershell(ps); err != nil {
		log.Printf("shortcut: %v", err)
	}
}

// startWithWindows reports whether the Run value points at an exe.
func startWithWindows() bool {
	k, err := registry.OpenKey(registry.CURRENT_USER, install.RunKey, registry.QUERY_VALUE)
	if err != nil {
		return false
	}
	defer k.Close()
	v, _, err := k.GetStringValue(install.RunName)
	return err == nil && v != ""
}

func setStartWithWindows(on bool, exe string) error {
	k, _, err := registry.CreateKey(registry.CURRENT_USER, install.RunKey, registry.SET_VALUE)
	if err != nil {
		return err
	}
	defer k.Close()
	if !on {
		if err := k.DeleteValue(install.RunName); err != nil && err != registry.ErrNotExist {
			return err
		}
		return nil
	}
	return k.SetStringValue(install.RunName, install.RunCommand(exe))
}

// waitForExit waits (up to d) for the copy being replaced to end, so this one can take the single-instance lock.
func waitForExit(pid int, d time.Duration) {
	h, err := windows.OpenProcess(windows.SYNCHRONIZE, false, uint32(pid))
	if err != nil {
		return // already gone
	}
	defer windows.CloseHandle(h)
	_, _ = windows.WaitForSingleObject(h, uint32(d/time.Millisecond))
}

func messageBox(text string, flags uint32) int32 {
	t, _ := windows.UTF16PtrFromString(text)
	c, _ := windows.UTF16PtrFromString(install.DisplayName)
	r, _ := windows.MessageBox(0, t, c, flags)
	return r
}

// ---------------------------------------------------------------------------------------------- versions, icons

// fileVersion is an exe's file version (its VERSIONINFO, "1.1.0.0"), or "".
func fileVersion(path string) string {
	n, err := windows.GetFileVersionInfoSize(path, nil)
	if err != nil || n == 0 {
		return ""
	}
	buf := make([]byte, n)
	if windows.GetFileVersionInfo(path, 0, n, unsafe.Pointer(&buf[0])) != nil {
		return ""
	}
	var fi *windows.VS_FIXEDFILEINFO
	var l uint32
	if windows.VerQueryValue(unsafe.Pointer(&buf[0]), `\`, unsafe.Pointer(&fi), &l) != nil || fi == nil || l == 0 {
		return ""
	}
	return fmt.Sprintf("%d.%d.%d.%d", fi.FileVersionMS>>16, fi.FileVersionMS&0xffff, fi.FileVersionLS>>16, fi.FileVersionLS&0xffff)
}

// keepNewer puts this (newer) running build back as the installed copy after an older download swapped itself in
// (one from before 1.1.0, which did not check): the copy of this build moved aside by that swap is copied back.
func keepNewer(e install.Env) error {
	old, _ := filepath.Glob(filepath.Join(e.Dir(), "ClaudeControl.old*.exe"))
	for _, p := range old {
		if update.Compare(fileVersion(p), version) != 0 {
			continue
		}
		tmp := filepath.Join(e.Dir(), "ClaudeControl.new.exe")
		if err := install.CopyFile(p, tmp); err != nil {
			return err
		}
		var err error
		for i := 0; i < 10; i++ { // the older copy may take a moment to exit
			if _, err = install.Swap(tmp, e.Exe()); err == nil {
				return nil
			}
			time.Sleep(500 * time.Millisecond)
		}
		_ = os.Remove(tmp)
		return err
	}
	return fmt.Errorf("no copy of %s left in %s", version, e.Dir())
}

// installedVersion is the DisplayVersion of this app's Add/Remove Programs entry ("" if none).
func installedVersion() string {
	k, err := registry.OpenKey(registry.CURRENT_USER, install.UninstallKey, registry.QUERY_VALUE)
	if err != nil {
		return ""
	}
	defer k.Close()
	v, _, _ := k.GetStringValue("DisplayVersion")
	return v
}

// webView2Version is the installed WebView2 runtime's version, from Edge Update's registration ("" if not found).
func webView2Version() string {
	const client = `Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}`
	for _, at := range []struct {
		root registry.Key
		path string
	}{{registry.LOCAL_MACHINE, `SOFTWARE\WOW6432Node\` + client}, {registry.LOCAL_MACHINE, `SOFTWARE\` + client}, {registry.CURRENT_USER, `Software\` + client}} {
		k, err := registry.OpenKey(at.root, at.path, registry.QUERY_VALUE)
		if err != nil {
			continue
		}
		v, _, err := k.GetStringValue("pv")
		k.Close()
		if err == nil && v != "" && v != "0.0.0.0" {
			return v
		}
	}
	return ""
}

var (
	user32                     = windows.NewLazySystemDLL("user32.dll")
	procLoadImageW             = user32.NewProc("LoadImageW")
	procSendMessageW           = user32.NewProc("SendMessageW")
	procGetDpiForWindow        = user32.NewProc("GetDpiForWindow")
	procGetSystemMetricsForDpi = user32.NewProc("GetSystemMetricsForDpi")
)

// setWindowIcons gives the window both its icons from the exe's own icon resource (the board's app icon), each at
// the size Windows draws it for the window's DPI: the small one (title bar, and the taskbar at small sizes) and the
// big one (the taskbar button, Alt+Tab). Wails sets only the big one, at 32 px.
func setWindowIcons(hwnd uintptr) {
	if hwnd == 0 {
		return
	}
	dpi := uintptr(96)
	if procGetDpiForWindow.Find() == nil {
		if d, _, _ := procGetDpiForWindow.Call(hwnd); d != 0 {
			dpi = d
		}
	}
	size := func(metric uintptr, fallback int) uintptr {
		if procGetSystemMetricsForDpi.Find() == nil {
			if v, _, _ := procGetSystemMetricsForDpi.Call(metric, dpi); v != 0 {
				return v
			}
		}
		return uintptr(fallback * int(dpi) / 96)
	}
	var hinst windows.Handle
	_ = windows.GetModuleHandleEx(0, nil, &hinst)
	const (
		imageIcon  = 1
		wmSetIcon  = 0x0080
		smCxIcon   = 11
		smCxSmIcon = 49
		appIconID  = 3 // the icon group wails3 generate syso writes
	)
	for _, x := range []struct{ which, px uintptr }{{0, size(smCxSmIcon, 16)}, {1, size(smCxIcon, 32)}} {
		h, _, _ := procLoadImageW.Call(uintptr(hinst), appIconID, imageIcon, x.px, x.px, 0)
		if h != 0 {
			procSendMessageW.Call(hwnd, wmSetIcon, x.which, h)
		}
	}
}

// familyFound reads the family apps' Add/Remove Programs entries.
func familyFound() []report.Found {
	var out []report.Found
	for _, f := range report.Family {
		k, err := registry.OpenKey(registry.CURRENT_USER, `Software\Microsoft\Windows\CurrentVersion\Uninstall\`+f.AppID, registry.QUERY_VALUE)
		if err != nil {
			continue
		}
		v, _, _ := k.GetStringValue("DisplayVersion")
		loc, _, _ := k.GetStringValue("InstallLocation")
		k.Close()
		out = append(out, report.Found{AppID: f.AppID, Version: v, Location: loc})
	}
	if len(out) > 0 {
		run := runningExes()
		for i := range out {
			for _, f := range report.Family {
				if f.AppID == out[i].AppID {
					out[i].Running = run[strings.ToLower(f.Exe)]
				}
			}
		}
	}
	return out
}

// runningExes is the lower-cased exe names of this session's running processes (a process snapshot: no admin needed).
func runningExes() map[string]bool {
	out := map[string]bool{}
	h, err := windows.CreateToolhelp32Snapshot(windows.TH32CS_SNAPPROCESS, 0)
	if err != nil {
		return out
	}
	defer windows.CloseHandle(h)
	var e windows.ProcessEntry32
	e.Size = uint32(unsafe.Sizeof(e))
	for err = windows.Process32First(h, &e); err == nil; err = windows.Process32Next(h, &e) {
		out[strings.ToLower(windows.UTF16ToString(e.ExeFile[:]))] = true
	}
	return out
}

// openLog sends the log to %LOCALAPPDATA%\Claude Control\claudecontrol.log (started afresh past 1 MB).
func openLog(e install.Env) {
	if !e.Valid() {
		return
	}
	dir := e.DataDir()
	_ = os.MkdirAll(dir, 0o700)
	p := filepath.Join(dir, "claudecontrol.log")
	if fi, err := os.Stat(p); err == nil && fi.Size() > 1<<20 {
		_ = os.Remove(p)
	}
	if f, err := os.OpenFile(p, os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o600); err == nil {
		log.SetOutput(f)
		logFile = f
	}
}

// openPath opens a file or folder with its default program.
func openPath(p string) { _ = exec.Command("rundll32", "url.dll,FileProtocolHandler", p).Start() }
