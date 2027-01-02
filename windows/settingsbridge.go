package main

// The app's settings for the board's one Settings page (board_menu.py, the "Claude Control for Windows" group).
//
// Contract (the same as the Android app's ClaudeControlAndroid.getSettings/setSetting, but asynchronous because the page and
// the host talk by messages): the page script (shim.go) offers, in the board's MAIN frame only,
//   window.claudeControlWindows.getSettings()            -> Promise of an object (see settingsJSON)
//   window.claudeControlWindows.setSetting(key, value)   -> Promise of "ok" or the reason it was refused
// The host (window_windows.go message) answers a request only when it came from the board's origin AND the main frame
// (application.OriginInfo.IsMainFrame), so a sandboxed or foreign iframe cannot change anything. Keys are a small whitelist
// with a type each; the sign-in and anything secret are not in it. The board address is the one deliberate exception and is
// NOT a plain setting: "board_url" only ever proposes a change, which the host then asks the person to confirm in a native
// dialog outside the page (BoardChange, window_windows.go), because a page that could repoint the app could send the device
// token to another host.

import (
	"encoding/json"
	"fmt"
	"net/url"
	"regexp"
	"strings"

	"claudecontrol/internal/settings"
	"claudecontrol/internal/usage"
)

// SettingKeys are the settings the page may read and change, in the order the page shows them.
var SettingKeys = []string{"close_to_tray", "start_with_windows", "wall_on_top", "need_alerts", "usage_alerts", "quiet_start", "quiet_end"}

var hhmm = regexp.MustCompile(`^([01][0-9]|2[0-3]):[0-5][0-9]$`)

// DefaultQuiet is what turning quiet hours on from the page sets (the page then offers the two times).
var DefaultQuiet = usage.Quiet{Start: "22:00", End: "07:00"}

// settingsJSON is every setting plus read-only facts, as JSON. No address token, no sign-in secret.
func settingsJSON(st settings.Settings, startWithWindows bool, version string, signedIn bool) string {
	b, _ := json.Marshal(map[string]any{
		"platform":           "windows",
		"version":            version,
		"board_host":         hostOnly(st.Board),
		"board_url":          strings.TrimRight(st.Board, "/") + "/",
		"signed_in":          signedIn,
		"close_to_tray":      st.CloseToTray,
		"start_with_windows": startWithWindows,
		"wall_on_top":        st.WallOnTop,
		"need_alerts":        st.NeedAlerts,
		"usage_alerts":       st.UsageAlerts,
		"quiet_start":        st.Quiet.Start,
		"quiet_end":          st.Quiet.End,
		"keys":               SettingKeys,
	})
	return string(b)
}

// BoardChange checks an address the page proposes and returns it as the app stores it (https://host, no path). Stricter than
// board.NormaliseBase, which also takes http and bare hosts typed into the settings file: https only, a plain DNS name with
// a dot, no user-info, port, path, query or fragment, no look-alike (xn--) labels, no all-numeric name.
func BoardChange(raw string) (string, error) {
	v := strings.TrimSpace(raw)
	if v == "" || len(v) > 200 {
		return "", fmt.Errorf("enter the address, like https://cc.example.com")
	}
	if !strings.Contains(v, "://") {
		v = "https://" + v
	}
	u, err := url.Parse(v)
	if err != nil || u.Scheme != "https" || u.User != nil || u.Port() != "" || u.RawQuery != "" || u.Fragment != "" || (u.Path != "" && u.Path != "/") {
		return "", fmt.Errorf("use an https address with just the name, like https://cc.example.com")
	}
	host := strings.ToLower(u.Hostname())
	if !boardHost.MatchString(host) || strings.Contains(host, "xn--") || allDigitsTLD(host) {
		return "", fmt.Errorf("that is not a plain address name")
	}
	return "https://" + host, nil
}

var boardHost = regexp.MustCompile(`^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$`)

func allDigitsTLD(host string) bool {
	tld := host[strings.LastIndex(host, ".")+1:]
	for _, r := range tld {
		if r < 'a' || r > 'z' {
			return true
		}
	}
	return false
}

// saveBoardTo writes the confirmed address into the settings file, keeping every other setting as the file has it.
func saveBoardTo(path, next string) error {
	disk := settings.Load(path)
	disk.Board = next
	return settings.Save(path, disk)
}

func hostOnly(board string) string {
	s := strings.TrimSpace(board)
	s = strings.TrimPrefix(strings.TrimPrefix(s, "https://"), "http://")
	if i := strings.IndexAny(s, "/?#"); i >= 0 {
		s = s[:i]
	}
	return s
}

// applySetting validates key and value (the page's strings) and applies them to st. startWithWindows is returned (non-nil)
// when the Run value must change, which only the caller can do. Nothing is applied on an error.
func applySetting(st *settings.Settings, key, raw string) (start *bool, err error) {
	boolOf := func() (bool, error) {
		switch raw {
		case "true":
			return true, nil
		case "false":
			return false, nil
		}
		return false, fmt.Errorf("%s needs true or false", key)
	}
	switch key {
	case "close_to_tray", "need_alerts", "usage_alerts", "start_with_windows", "wall_on_top":
		v, err := boolOf()
		if err != nil {
			return nil, err
		}
		switch key {
		case "close_to_tray":
			st.CloseToTray = v
		case "wall_on_top": // the caller also tells the pop-out windows that are open
			st.WallOnTop = v
		case "need_alerts":
			st.NeedAlerts = v
		case "usage_alerts":
			st.UsageAlerts = v
		case "start_with_windows":
			return &v, nil
		}
		return nil, nil
	case "quiet_start", "quiet_end":
		if raw != "" && !hhmm.MatchString(raw) {
			return nil, fmt.Errorf("%s needs a time like 22:00, or empty to turn quiet hours off", key)
		}
		q := st.Quiet
		if key == "quiet_start" {
			q.Start = raw
		} else {
			q.End = raw
		}
		// quiet hours are on only with both times; clearing either turns them off, setting one on an empty pair fills the other
		if raw == "" {
			q = usage.Quiet{}
		} else {
			if q.Start == "" {
				q.Start = DefaultQuiet.Start
			}
			if q.End == "" {
				q.End = DefaultQuiet.End
			}
		}
		st.Quiet = q
		return nil, nil
	}
	return nil, fmt.Errorf("unknown setting")
}

var msgID = regexp.MustCompile(`^[a-z0-9]{1,16}$`)

// parseSettingsMsg reads "ccw:settings:get:<id>" and "ccw:settings:set:<id>:<key>:<value>" (the value may contain ":").
func parseSettingsMsg(msg string) (op, id, key, val string, ok bool) {
	rest, found := strings.CutPrefix(msg, "ccw:settings:")
	if !found {
		return
	}
	p := strings.SplitN(rest, ":", 4)
	if len(p) < 2 || !msgID.MatchString(p[1]) {
		return
	}
	switch {
	case p[0] == "get" && len(p) == 2:
		return "get", p[1], "", "", true
	case p[0] == "set" && len(p) >= 3:
		v := ""
		if len(p) == 4 {
			v = p[3]
		}
		return "set", p[1], p[2], v, true
	}
	return
}

// settingsReplyJS delivers an answer to the page script; payload is JSON text (an object, or a quoted string).
func settingsReplyJS(id, payload string) string {
	return "window.claudeControlWindows&&window.claudeControlWindows._reply&&window.claudeControlWindows._reply(" + jsString(id) + "," + jsString(payload) + ")"
}

// settingsPageJS is the page half, added to pageJS: main frame of the board only.
const settingsPageJS = `
(function(){
  if(window!==window.top||!window.claudeControlWindows)return;
  var W=window.claudeControlWindows,P={},n=0;
  function ask(m){return new Promise(function(res){var id=(Date.now().toString(36)+(n++)).replace(/[^a-z0-9]/g,'').slice(-16);P[id]=res;post('ccw:settings:'+m.replace('#',id));setTimeout(function(){if(P[id]){delete P[id];res('no answer')}},8000)})}
  W.getSettings=function(){return ask('get:#').then(function(s){try{return JSON.parse(s)}catch(e){return null}})};
  W.setSetting=function(k,v){return ask('set:#:'+String(k).replace(/[^a-z_]/g,'')+':'+String(v))};
  W._reply=function(id,s){var r=P[id];if(r){delete P[id];r(s)}};
})();`

// isMainFrame says whether a web message came from the top document. Wails 3.1.0 never fills OriginInfo.IsMainFrame on Windows
// (only macOS and Linux do), so every settings request was refused since 1.5.0. On Windows the two sources are the sending
// frame's URL and the top document's URL: they match only for the main frame.
func isMainFrame(flag bool, origin, top string) bool {
	return flag || (origin != "" && origin == top)
}
