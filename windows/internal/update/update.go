// Package update is the self-update. Since 1.2.0 it comes from app-releases on GitHub first (github.go); the board
// is the fallback, as it was the only source before. The board serves the newest published build (windows/tools/publish puts it in
// ~/.local/share/claude-board/windows/, server/bin/board_windows.py serves it, owner only):
//
//	GET /api/windows/latest.json     {version, sha256, size, built, url}
//	GET /api/windows/ClaudeControl.exe
//
// The app checks on start and every few hours; a newer version is downloaded, its size and SHA-256 checked against
// latest.json, swapped in place (install.Swap) and started, and this copy quits. Pure parts here, tested on Linux.
package update

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"regexp"
	"strconv"
	"strings"
)

// ExePath is the one download route; latest.json must name it (the app never follows another URL from the board).
const ExePath = "/api/windows/ClaudeControl.exe"

// MaxSize bounds a download.
const MaxSize = 100 << 20

// Latest is the board's latest.json.
type Latest struct {
	Version string `json:"version"`
	SHA256  string `json:"sha256"`
	Size    int64  `json:"size"`
	Built   string `json:"built"`
	URL     string `json:"url"`
	// the board's own fields: Available false (with Problem) means nothing usable is published
	Available *bool  `json:"available,omitempty"`
	Problem   string `json:"problem,omitempty"`
	// From says where this came from (FromGitHub or FromBoard); Title is the release's one-line notes (GitHub only)
	From  string `json:"-"`
	Title string `json:"-"`
}

// ErrNothingPublished: the board answered, but has no Windows build to offer.
type ErrNothingPublished struct{ Problem string }

func (e ErrNothingPublished) Error() string {
	if e.Problem != "" {
		return e.Problem
	}
	return "Claude Control has no Windows build published"
}

var (
	verRe = regexp.MustCompile(`^\d{1,4}(\.\d{1,4}){0,3}$`)
	shaRe = regexp.MustCompile(`^[0-9a-f]{64}$`)
)

// ValidVersion says whether v is numbers and dots.
func ValidVersion(v string) bool { return verRe.MatchString(v) }

// ParseLatest reads and checks latest.json.
func ParseLatest(b []byte) (Latest, error) {
	var l Latest
	if err := json.Unmarshal(b, &l); err != nil {
		return Latest{}, fmt.Errorf("latest.json is not JSON: %w", err)
	}
	l.SHA256 = strings.ToLower(l.SHA256)
	if l.Available != nil && !*l.Available {
		return Latest{}, ErrNothingPublished{l.Problem}
	}
	switch {
	case !verRe.MatchString(l.Version):
		return Latest{}, errors.New("latest.json: the version is not numbers and dots")
	case !shaRe.MatchString(l.SHA256):
		return Latest{}, errors.New("latest.json: no SHA-256")
	case l.Size <= 0 || l.Size > MaxSize:
		return Latest{}, errors.New("latest.json: the size is not believable")
	case l.URL != "" && l.URL != ExePath:
		return Latest{}, errors.New("latest.json names a download this app does not use")
	}
	l.From = FromBoard
	return l, nil
}

// Compare compares two dotted versions numerically: -1, 0 or 1. Missing parts count as 0 ("1.2" == "1.2.0").
func Compare(a, b string) int {
	pa, pb := strings.Split(a, "."), strings.Split(b, ".")
	for i := 0; i < len(pa) || i < len(pb); i++ {
		var x, y int
		if i < len(pa) {
			x, _ = strconv.Atoi(pa[i])
		}
		if i < len(pb) {
			y, _ = strconv.Atoi(pb[i])
		}
		if x != y {
			if x < y {
				return -1
			}
			return 1
		}
	}
	return 0
}

// Newer says whether l is newer than the running version. A development build ("dev") never updates itself.
func Newer(l Latest, running string) bool {
	return ValidVersion(running) && Compare(l.Version, running) > 0
}

func from(l Latest) string {
	if l.From == "" {
		return FromBoard
	}
	return l.From
}

// Verify checks downloaded bytes against latest.json: the exact size, the SHA-256, and that it is a Windows program.
func Verify(data []byte, l Latest) error {
	if int64(len(data)) != l.Size {
		return fmt.Errorf("the download is %d bytes, %s said %d", len(data), from(l), l.Size)
	}
	sum := sha256.Sum256(data)
	if hex.EncodeToString(sum[:]) != l.SHA256 {
		return fmt.Errorf("the download does not match the SHA-256 %s gave", from(l))
	}
	if len(data) < 2 || data[0] != 'M' || data[1] != 'Z' {
		return errors.New("the download is not a Windows program")
	}
	return nil
}
