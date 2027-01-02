// Package settings is the app's own small settings file, %APPDATA%\Claude Control\settings.json. Missing fields keep
// their defaults, so an older file still works after an update.
package settings

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"

	"claudecontrol/internal/usage"
)

// DefaultBoard is only a placeholder: the first-run page asks for the real address of your Claude Control server.
const DefaultBoard = "https://cc.example.com"

// Window is where the main window was.
type Window struct {
	X, Y, W, H int
	Maximised  bool
}

// Settings are the user's choices. Start with Windows is not here: the Run value in the registry is its only record.
type Settings struct {
	Board                 string                `json:"board"`         // the board's address
	CloseToTray           bool                  `json:"close_to_tray"` // the window's X hides it (Quit is in the tray menu)
	UsageAlerts           bool                  `json:"usage_alerts"`  // a toast when a limit crosses 70% or 90% (off by default, like the Android app)
	NeedAlerts            bool                  `json:"need_alerts"`   // a toast when a session starts waiting on the owner
	Window                *Window               `json:"window,omitempty"`
	Walls                 map[string]*WallPlace `json:"walls,omitempty"` // detached views (wall.go): where each was, by view name
	WallOnTop             bool                  `json:"wall_on_top"`     // detached views stay above other windows
	SharesSeen            float64               `json:"shares_seen"`     // when "Shared with you" was last opened from the tray
	FirstRunDone          bool                  `json:"first_run_done"`
	OldTrayCheckedVersion string                `json:"old_tray_checked_version,omitempty"` // the version that last found no old tray (the PowerShell scan is skipped after)
	SignOutDebt           string                `json:"sign_out_debt,omitempty"`            // the address whose sign-in cookie the window still holds after a sign-out (removed on its next load)
	Quiet                 usage.Quiet           `json:"quiet_hours"`                        // toasts about sessions and limits are held back in this daily window (off when empty)
}

// Defaults are the settings of a new install.
func Defaults() Settings {
	return Settings{Board: DefaultBoard, CloseToTray: true, UsageAlerts: false, NeedAlerts: true}
}

// Load reads path; anything missing or unreadable falls back to the defaults.
func Load(path string) Settings {
	s := Defaults()
	if b, err := os.ReadFile(path); err == nil {
		_ = json.Unmarshal(b, &s)
	}
	if strings.TrimSpace(s.Board) == "" {
		s.Board = DefaultBoard
	}
	return s
}

// Save writes path atomically (a temporary file, then a rename).
func Save(path string, s Settings) error {
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		return err
	}
	b, err := json.MarshalIndent(s, "", "  ")
	if err != nil {
		return err
	}
	f, err := os.CreateTemp(filepath.Dir(path), ".settings-*.tmp") // a name of its own: two saves never share one
	if err != nil {
		return err
	}
	tmp := f.Name()
	_, err = f.Write(append(b, '\n'))
	if cerr := f.Close(); err == nil {
		err = cerr
	}
	if err == nil {
		err = os.Rename(tmp, path)
	}
	if err != nil {
		_ = os.Remove(tmp)
	}
	return err
}

// Sane says whether a saved window is worth restoring (not tiny, not far off any reasonable screen).
func (w *Window) Sane() bool {
	return w != nil && w.W >= 480 && w.H >= 360 && w.W <= 10000 && w.H <= 10000 && w.X > -4000 && w.Y > -4000 && w.X < 16000 && w.Y < 16000
}

// Rect is a screen's work area (the same units as Window's position and size).
type Rect struct{ X, Y, W, H int }

// OnScreen says whether a saved window can be grabbed where it is: a strip of its title bar (the top 32 units,
// less 48 at each end for the icon and the buttons) overlaps some screen's work area by at least 120 x 16. False
// after a monitor it was on has gone, so it opens centred instead of off-screen. With no screens known it trusts
// the saved place.
func (w *Window) OnScreen(screens []Rect) bool {
	if w == nil {
		return false
	}
	if len(screens) == 0 {
		return true
	}
	tx0, tx1, ty0, ty1 := w.X+48, w.X+w.W-48, w.Y, w.Y+32
	for _, s := range screens {
		ox := min(tx1, s.X+s.W) - max(tx0, s.X)
		oy := min(ty1, s.Y+s.H) - max(ty0, s.Y)
		if ox >= 120 && oy >= 16 {
			return true
		}
	}
	return false
}
