package main

// What is in the tray menu, in what order. Pure, so the order is tested on Linux; tray_windows.go draws it.

import (
	"fmt"
	"strings"
)

type rowKind int

const (
	rowItem rowKind = iota
	rowText         // greyed, not a button
	rowLine         // a separator
)

// row is one line of the menu. ID says what a click does and stays the same while the label changes.
type row struct {
	Kind  rowKind
	ID    string
	Label string
}

type popout struct{ Key, Title string }

// trayFacts is everything the menu depends on.
type trayFacts struct {
	Lines   []string // the connection, then the limits
	Wake    bool     // offer Wake the Server
	Waking  string   // while one is being followed: what to say instead
	SignIn  bool
	Needs   []popout // sessions waiting on you: Key is the project
	Files   int      // not looked at yet
	Popouts int      // pop-out windows open
}

// trayRows is the menu: what is going on, what wants doing now, and four things a tray icon is for. Rows that do not
// apply are left out, and so is a separator with nothing on one side of it. There are no switches and no submenus:
// every setting is on the Settings page, and on the app's own page (aboutRows in launcher.go) while that cannot load.
func trayRows(f trayFacts) []row {
	var top, need []row
	for _, l := range f.Lines {
		if strings.HasPrefix(l, " ") { // the rate under a limit: the Usage page has it
			continue
		}
		top = append(top, row{Kind: rowText, ID: fmt.Sprint("line:", len(top)), Label: l})
	}
	switch {
	case f.Waking != "":
		need = append(need, row{Kind: rowText, ID: "waking", Label: f.Waking})
	case f.Wake:
		need = append(need, row{ID: "wake", Label: wakeLabel})
	}
	if f.SignIn {
		need = append(need, row{ID: "signin", Label: "Sign in to Claude Control…"})
	}
	for _, n := range f.Needs {
		need = append(need, row{ID: "need:" + n.Key, Label: "Needs you: " + n.Title})
	}
	if f.Files > 0 {
		need = append(need, row{ID: "files", Label: fmt.Sprintf("Files: %d new", f.Files)})
	}
	use := []row{{ID: "open", Label: "Open Claude Control"}}
	if f.Popouts > 0 {
		use = append(use, row{ID: "popclose", Label: fmt.Sprintf("Close pop-out windows (%d)", f.Popouts)})
	}
	use = append(use, row{ID: "settings", Label: "Settings…"}, row{ID: "about", Label: "About and help…"})
	return tidy(top, need, use, []row{{ID: "quit", Label: "Quit Claude Control"}})
}

// tidy joins groups with one separator between each two that have rows.
func tidy(groups ...[]row) []row {
	var out []row
	for _, g := range groups {
		if len(g) == 0 {
			continue
		}
		if len(out) > 0 {
			out = append(out, row{Kind: rowLine})
		}
		out = append(out, g...)
	}
	return out
}

// trayShape changes when rows come or go, and not when only a label does: then the menu that is there is kept.
func trayShape(rows []row) string {
	s := ""
	for _, r := range rows {
		s += fmt.Sprintf("%d %q", r.Kind, r.ID)
	}
	return s
}
