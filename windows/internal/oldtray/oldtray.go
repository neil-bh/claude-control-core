// Package oldtray finds what the PowerShell "Claude Control Tray" (server/tray/install.ps1, board 0.37.0 to 0.50.x)
// left on this PC, so Claude Control for Windows, which has the tray built in, can take it away on its first run.
//
// What install.ps1 made (and nothing else is touched; in particular not "Claude Control" itself):
//
//	%LOCALAPPDATA%\Programs\Claude Control Tray\   ClaudeControlTray.ps1, ClaudeControlTray.vbs, *.download
//	%APPDATA%\...\Start Menu\Programs\Claude Control Tray.lnk
//	%APPDATA%\...\Start Menu\Programs\Startup\Claude Control Tray.lnk   (what started it with Windows)
//	%LOCALAPPDATA%\Claude Control Tray\            settings.json, tray.log (the script's own data)
//
// and a running copy: powershell.exe whose command line names ClaudeControlTray.ps1 (started through wscript and
// the .vbs, so no console window ever showed).
//
// The installer made nothing else (no Run value, no scheduled task, nothing under %ProgramData%), but a hand-made
// copy might have: the clean-up also looks for a taskbar pin and a desktop shortcut named "Claude Control Tray.lnk",
// the same name under %ProgramData%'s Start menu and Startup, a %ProgramData%\Claude Control Tray folder, HKCU Run
// values and scheduled tasks whose command names ClaudeControlTray (.ps1 or .vbs). Nothing is removed by any looser
// match than that name.
package oldtray

import (
	"strings"

	"claudecontrol/internal/install"
)

const (
	Name   = "Claude Control Tray"
	Script = "ClaudeControlTray.ps1"
)

// Plan is what to look for and remove.
type Plan struct {
	Startup   string // the Startup shortcut: removed first, so nothing restarts it
	StartMenu string
	Dir       string // the install folder
	Data      string // the script's own settings and log
	Extra     []string
}

// PlanFor is the plan for one user's folders. desktop and programData may be "" (not known: not looked at).
func PlanFor(e install.Env, desktop, programData string) Plan {
	sm := e.StartMenu()
	p := Plan{
		Startup:   install.Join(sm, "Startup", Name+".lnk"),
		StartMenu: install.Join(sm, Name+".lnk"),
		Dir:       install.Join(e.LocalAppData, "Programs", Name),
		Data:      install.Join(e.LocalAppData, Name),
	}
	if e.AppData != "" {
		p.Extra = append(p.Extra, install.Join(e.AppData, `Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar`, Name+".lnk"))
	}
	if desktop != "" {
		p.Extra = append(p.Extra, install.Join(desktop, Name+".lnk"))
	}
	if programData != "" {
		psm := install.Join(programData, `Microsoft\Windows\Start Menu\Programs`)
		p.Extra = append(p.Extra, install.Join(psm, "Startup", Name+".lnk"), install.Join(psm, Name+".lnk"), install.Join(programData, Name))
	}
	return p
}

// Paths are the plan's paths in removal order.
func (p Plan) Paths() []string {
	return append([]string{p.Startup, p.StartMenu, p.Dir, p.Data}, p.Extra...)
}

// IsTrayCommand says whether a Run value's data or a scheduled task's action starts the old tray (names its
// script or its .vbs launcher).
func IsTrayCommand(cmd string) bool {
	c := strings.ToLower(cmd)
	return strings.Contains(c, "claudecontroltray.ps1") || strings.Contains(c, "claudecontroltray.vbs")
}

// Present is the plan's paths that exist.
func (p Plan) Present(exists func(string) bool) []string {
	var out []string
	for _, x := range p.Paths() {
		if exists(x) {
			out = append(out, x)
		}
	}
	return out
}

// IsTrayProcess says whether a process command line is the old tray (powershell running ClaudeControlTray.ps1).
func IsTrayProcess(cmdline string) bool {
	c := strings.ToLower(cmdline)
	return strings.Contains(c, "powershell") && strings.Contains(c, strings.ToLower(Script))
}

// Message is what the toast says once it has been removed; removed are the items, as Describe names them.
func Message(removed []string) string {
	m := "The old PowerShell tray (Claude Control Tray) has been removed: its usage icons are now built into Claude Control."
	if len(removed) > 0 {
		m += " Removed: " + strings.Join(removed, "; ") + "."
	}
	return m
}

// Describe is a short name for a removed path, for the toast (the whole list goes to the log).
func Describe(p Plan, path string) string {
	switch {
	case path == p.Startup:
		return "its Startup shortcut"
	case path == p.StartMenu:
		return "its Start menu shortcut"
	case path == p.Dir:
		return "its program folder"
	case path == p.Data:
		return "its settings and log"
	}
	return path
}
