package main

import (
	"encoding/json"
	"path/filepath"
	"strings"
	"testing"

	"claudecontrol/internal/settings"
)

func TestSettingsJSONHasEveryKeyAndNoSecret(t *testing.T) {
	st := settings.Defaults()
	var m map[string]any
	if err := json.Unmarshal([]byte(settingsJSON(st, true, "1.2.3", true)), &m); err != nil {
		t.Fatal(err)
	}
	for _, k := range SettingKeys {
		if _, ok := m[k]; !ok {
			t.Errorf("missing %s", k)
		}
	}
	if m["board_host"] != "cc.example.com" || m["platform"] != "windows" {
		t.Errorf("facts: %v", m)
	}
	for k := range m {
		l := strings.ToLower(k)
		if strings.Contains(l, "token") || strings.Contains(l, "secret") || strings.Contains(l, "password") {
			t.Errorf("a secret-looking field: %s", k)
		}
	}
}

func TestApplySettingValidates(t *testing.T) {
	st := settings.Defaults()
	if _, err := applySetting(&st, "close_to_tray", "false"); err != nil || st.CloseToTray {
		t.Fatalf("close_to_tray: %v %v", err, st.CloseToTray)
	}
	if _, err := applySetting(&st, "wall_on_top", "true"); err != nil || !st.WallOnTop {
		t.Fatalf("wall_on_top: %v %v", err, st.WallOnTop)
	}
	for _, bad := range []string{"1", "yes", "", "TRUE"} {
		if _, err := applySetting(&st, "usage_alerts", bad); err == nil {
			t.Errorf("accepted %q", bad)
		}
	}
	if st.UsageAlerts {
		t.Error("a refused value changed the setting")
	}
	start, err := applySetting(&st, "start_with_windows", "true")
	if err != nil || start == nil || !*start {
		t.Fatalf("start_with_windows: %v %v", start, err)
	}
	for _, k := range []string{"board", "window", "first_run_done", "shares_seen", "", "../x"} {
		if _, err := applySetting(&st, k, "true"); err == nil {
			t.Errorf("accepted the key %q", k)
		}
	}
	if st.Board != settings.DefaultBoard {
		t.Error("the address changed")
	}
}

func TestQuietHours(t *testing.T) {
	st := settings.Defaults()
	if _, err := applySetting(&st, "quiet_start", "23:30"); err != nil {
		t.Fatal(err)
	}
	if st.Quiet.Start != "23:30" || st.Quiet.End != DefaultQuiet.End {
		t.Errorf("setting one fills the other: %+v", st.Quiet)
	}
	for _, bad := range []string{"24:00", "7:00", "22:60", "noon", "22:00 "} {
		if _, err := applySetting(&st, "quiet_end", bad); err == nil {
			t.Errorf("accepted %q", bad)
		}
	}
	if _, err := applySetting(&st, "quiet_end", ""); err != nil || st.Quiet.Start != "" || st.Quiet.End != "" {
		t.Errorf("clearing turns quiet hours off: %v %+v", err, st.Quiet)
	}
}

func TestParseSettingsMsg(t *testing.T) {
	if op, id, _, _, ok := parseSettingsMsg("ccw:settings:get:abc12"); !ok || op != "get" || id != "abc12" {
		t.Error("get")
	}
	op, id, k, v, ok := parseSettingsMsg("ccw:settings:set:x1:quiet_start:22:00")
	if !ok || op != "set" || id != "x1" || k != "quiet_start" || v != "22:00" {
		t.Errorf("set: %v %v %v %v %v", op, id, k, v, ok)
	}
	for _, bad := range []string{"ccw:settings:", "ccw:settings:get", "ccw:settings:get:BAD ID", "ccw:settings:get:a:b", "ccw:settings:set:a", "ccw:settings:drop:a:b", "ccw:open:x", "ccw:settings:set:" + strings.Repeat("a", 40) + ":k:v"} {
		if _, _, _, _, ok := parseSettingsMsg(bad); ok {
			t.Errorf("accepted %q", bad)
		}
	}
}

func TestSettingsReplyAndPageScript(t *testing.T) {
	js := settingsReplyJS("a1", `{"a":"</script>"}`)
	if strings.Contains(js, "</script") {
		t.Error("reply breaks out of a script tag")
	}
	p := pageJS("https://b.example", "1.0.0")
	for _, w := range []string{"getSettings", "setSetting", "window!==window.top", "ccw:settings:"} {
		if !strings.Contains(p, w) {
			t.Errorf("page script lacks %s", w)
		}
	}
}

func TestBoardChange(t *testing.T) {
	ok := map[string]string{
		"https://cc.example.com":         "https://cc.example.com",
		" cc.example.com/ ":              "https://cc.example.com",
		"HTTPS://MY-server.example.net/": "https://my-server.example.net",
	}
	for in, want := range ok {
		if got, err := BoardChange(in); err != nil || got != want {
			t.Errorf("BoardChange(%q) = %q, %v; want %q", in, got, err, want)
		}
	}
	for _, in := range []string{"", "http://cc.example.com", "https://user@cc.example.com", "https://cc.example.com:8443",
		"https://cc.example.com/x", "https://cc.example.com/?a=1", "https://cc.example.com/#f", "https://localhost", "https://10.0.0.1",
		"https://xn--pple-43d.example.com", "https://bad host.example.com", "ftp://cc.example.com", "https://" + strings.Repeat("a", 210) + ".com"} {
		if got, err := BoardChange(in); err == nil {
			t.Errorf("BoardChange(%q) = %q, want a refusal", in, got)
		}
	}
}

func TestSaveBoardToKeepsTheRestAndWritesTheNewAddress(t *testing.T) {
	path := filepath.Join(t.TempDir(), "settings.json")
	st := settings.Settings{Board: "https://old.example.com", CloseToTray: false, NeedAlerts: true}
	if err := settings.Save(path, st); err != nil {
		t.Fatal(err)
	}
	if err := saveBoardTo(path, "https://cc.example.com"); err != nil {
		t.Fatal(err)
	}
	got := settings.Load(path)
	if got.Board != "https://cc.example.com" || got.CloseToTray != false || !got.NeedAlerts {
		t.Errorf("after the switch the file holds %+v", got)
	}
}

func TestIsMainFrame(t *testing.T) {
	b := "https://my-server.example.ts.net/?p=x"
	if !isMainFrame(false, b, b) || !isMainFrame(true, "", "") {
		t.Error("the top document must count as the main frame")
	}
	if isMainFrame(false, "https://evil.example/", b) || isMainFrame(false, "", "") || isMainFrame(false, "", b) {
		t.Error("a child frame, or an unknown source, must not")
	}
}
