package update

// Since 1.2.0 the app updates from app-releases on GitHub first (the owner, 18 Nov 2026: one public repo every app checks
// and updates from; the contract is that repo's docs/RELEASES.md), and from the board only when GitHub cannot be
// reached or has nothing published yet:
//
//	GET https://raw.githubusercontent.com/owner/app-releases/main/apps/claude-control-windows/latest.json
//	    {app, version, tag, asset, url, sha256, size, date, notes_title, min_os?}
//	GET <url>   https://github.com/owner/app-releases/releases/download/<tag>/<asset> (redirects to GitHub's storage)
//
// The bytes are checked exactly as the board's are (size, SHA-256, a Windows program) before anything is swapped.
// No token: the repo is public. A GitHub answer that is there but wrong (bad JSON, another app, a URL outside the
// repo, a download that fails its checksum) stops the update and is said; it never quietly falls back to the board.

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"strings"
	"time"
)

const (
	// AppID is this app's folder in app-releases.
	AppID = "claude-control-windows"
	// GitHubLatest is where its latest.json is read (raw.githubusercontent.com: a CDN, no API rate limit).
	GitHubLatest = "https://raw.githubusercontent.com/owner/app-releases/main/apps/" + AppID + "/latest.json"
	// GitHubDownloads is the only place a download may come from.
	GitHubDownloads = "https://github.com/owner/app-releases/releases/download/"
)

// Sources: where a Latest came from (Latest.From), said in the tray's words.
const (
	FromGitHub = "GitHub"
	FromBoard  = "Claude Control"
)

// Source is somewhere updates come from: GitHub (below) or the board (board.Client).
type Source interface {
	Latest(ctx context.Context) (Latest, error)
	Download(ctx context.Context, l Latest) ([]byte, error)
}

// ErrUnavailable means a source could not be reached, or has nothing published: the next source is tried.
type ErrUnavailable struct{ Why string }

func (e ErrUnavailable) Error() string { return e.Why }

// Pick asks the sources in order and returns the first answer, moving on only while a source is unavailable
// (unreachable, or nothing published: fallback says which errors of a non-GitHub source mean that). Any other
// error, for example an answer that fails its checks, stops there.
func Pick(ctx context.Context, fallback func(error) bool, sources ...Source) (Latest, Source, error) {
	var tried []string
	for _, s := range sources {
		l, err := s.Latest(ctx)
		if err == nil {
			return l, s, nil
		}
		var un ErrUnavailable
		var np ErrNothingPublished
		if errors.As(err, &un) || errors.As(err, &np) || (fallback != nil && fallback(err)) {
			tried = append(tried, err.Error())
			continue
		}
		return Latest{}, nil, err
	}
	if len(tried) == 0 {
		return Latest{}, nil, errors.New("nowhere to check for updates")
	}
	return Latest{}, nil, ErrUnavailable{strings.Join(tried, "; ")}
}

// Release is app-releases' latest.json.
type Release struct {
	App        string `json:"app"`
	Version    string `json:"version"`
	Tag        string `json:"tag"`
	Asset      string `json:"asset"`
	URL        string `json:"url"`
	SHA256     string `json:"sha256"`
	Size       int64  `json:"size"`
	Date       string `json:"date"`
	NotesTitle string `json:"notes_title"`
	MinOS      string `json:"min_os,omitempty"`
}

// ParseRelease reads and checks app-releases' latest.json against the download prefix it must point into.
func ParseRelease(b []byte, downloads string) (Latest, error) {
	var r Release
	if err := json.Unmarshal(b, &r); err != nil {
		return Latest{}, fmt.Errorf("GitHub's latest.json is not JSON: %w", err)
	}
	r.SHA256 = strings.ToLower(r.SHA256)
	want := downloads + r.Tag + "/" + r.Asset
	switch {
	case r.App != AppID:
		return Latest{}, fmt.Errorf("GitHub's latest.json is for %q, not this app", r.App)
	case !verRe.MatchString(r.Version):
		return Latest{}, errors.New("GitHub's latest.json: the version is not numbers and dots")
	case !shaRe.MatchString(r.SHA256):
		return Latest{}, errors.New("GitHub's latest.json: no SHA-256")
	case r.Size <= 0 || r.Size > MaxSize:
		return Latest{}, errors.New("GitHub's latest.json: the size is not believable")
	case r.Tag == "" || r.Asset == "" || strings.ContainsAny(r.Tag+r.Asset, "/\\?#%") || strings.Contains(r.Tag+r.Asset, ".."):
		return Latest{}, errors.New("GitHub's latest.json: the tag or file name is not plain")
	case !strings.HasSuffix(strings.ToLower(r.Asset), ".exe"):
		return Latest{}, errors.New("GitHub's latest.json names a file that is not a Windows program")
	case r.URL != want:
		return Latest{}, errors.New("GitHub's latest.json names a download outside app-releases")
	}
	return Latest{Version: r.Version, SHA256: r.SHA256, Size: r.Size, Built: r.Date, URL: r.URL, From: FromGitHub, Title: r.NotesTitle}, nil
}

// GitHub is app-releases as an update source. The fields are there so tests can point it at a local server.
type GitHub struct {
	LatestURL string // GitHubLatest
	Downloads string // GitHubDownloads
	UA        string
	HTTP      *http.Client
}

// NewGitHub is the real one.
func NewGitHub(version string) *GitHub {
	return &GitHub{LatestURL: GitHubLatest, Downloads: GitHubDownloads, UA: "ClaudeControlWindows/" + version + " (Windows)",
		HTTP: &http.Client{CheckRedirect: httpsOnly}}
}

// httpsOnly: GitHub's download redirects to its storage over HTTPS; never follow one anywhere else.
func httpsOnly(req *http.Request, via []*http.Request) error {
	if len(via) >= 5 {
		return errors.New("too many redirects")
	}
	if req.URL.Scheme != "https" && via[0].URL.Scheme == "https" {
		return errors.New("a redirect away from HTTPS")
	}
	return nil
}

func (g *GitHub) get(ctx context.Context, u string, limit int64, timeout time.Duration) ([]byte, error) {
	ctx, cancel := context.WithTimeout(ctx, timeout)
	defer cancel()
	req, err := http.NewRequestWithContext(ctx, "GET", u, nil)
	if err != nil {
		return nil, err
	}
	req.Header.Set("User-Agent", g.UA)
	resp, err := g.HTTP.Do(req)
	if err != nil { // no answer at all (offline, DNS, timed out, TLS): the board is asked instead
		return nil, ErrUnavailable{"GitHub could not be reached"}
	}
	defer resp.Body.Close()
	switch {
	case resp.StatusCode == http.StatusNotFound:
		return nil, ErrUnavailable{"GitHub has nothing published for this app yet"}
	case resp.StatusCode >= 500 || resp.StatusCode == http.StatusTooManyRequests:
		return nil, ErrUnavailable{fmt.Sprintf("GitHub answered %d", resp.StatusCode)}
	case resp.StatusCode/100 != 2:
		return nil, fmt.Errorf("GitHub answered %d", resp.StatusCode)
	}
	data, err := io.ReadAll(io.LimitReader(resp.Body, limit+1))
	if err != nil {
		return nil, errors.New("the download from GitHub was cut off")
	}
	if int64(len(data)) > limit {
		return nil, errors.New("GitHub's answer is larger than expected")
	}
	return data, nil
}

// Latest reads latest.json (3 seconds at most: an unreachable GitHub must not hold up the board's turn).
func (g *GitHub) Latest(ctx context.Context) (Latest, error) {
	b, err := g.get(ctx, g.LatestURL, 64<<10, 3*time.Second)
	if err != nil {
		return Latest{}, err
	}
	return ParseRelease(b, g.Downloads)
}

// Download fetches the release asset latest.json named and checks it before it is returned.
func (g *GitHub) Download(ctx context.Context, l Latest) ([]byte, error) {
	if !strings.HasPrefix(l.URL, g.Downloads) {
		return nil, errors.New("that download is not from app-releases")
	}
	b, err := g.get(ctx, l.URL, l.Size, 10*time.Minute)
	if err != nil {
		var un ErrUnavailable
		if errors.As(err, &un) { // reachable a moment ago: say it as a failed download, not as "try the board"
			return nil, errors.New("the download from GitHub failed: " + un.Why)
		}
		return nil, err
	}
	if err := Verify(b, l); err != nil {
		return nil, err
	}
	return b, nil
}
