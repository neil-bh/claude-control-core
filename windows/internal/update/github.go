package update

// The app updates from a release feed first, and from the board only when the feed cannot be reached or has nothing
// published yet. The feed is a latest.json plus the release files it names:
//
//	GET <latest.json URL>   {app, version, tag, asset, url, sha256, size, date, notes_title, min_os?}
//	GET <url>               <downloads prefix><tag>/<asset> (redirects to GitHub's storage)
//
// There is NO default feed: a build from source never updates itself to somebody else's build. Whoever publishes
// builds sets the feed at build time (windows/tools/build: FEED_REPO, FEED_LATEST_URL, FEED_DOWNLOADS), for example
// a GitHub Releases repository, or one repository that several apps share. Without one the board is the only source.
//
// The bytes are checked exactly as the board's are (size, SHA-256, a Windows program) before anything is swapped.
// No token: the feed must be public. A feed answer that is there but wrong (bad JSON, another app, a URL outside
// the downloads prefix, a download that fails its checksum) stops the update and is said; it never quietly falls
// back to the board.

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

// AppID is this app's id inside latest.json ("app").
const AppID = "claude-control-windows"

// Build-time settings (go build -ldflags "-X claudecontrol/internal/update.FeedRepo=owner/repo ..."). All empty by
// default: no feed. FeedRepo alone derives both URLs; FeedLatestURL and FeedDownloads override them.
var (
	FeedRepo      = "" // GitHub "owner/repo" whose Releases carry latest.json and the exe
	FeedLatestURL = "" // where latest.json is read; with FeedRepo: the newest release's latest.json asset
	FeedDownloads = "" // the only prefix a download may come from; with FeedRepo: the repo's release downloads
)

// LatestURL is where latest.json is read ("" when no feed is configured).
func LatestURL() string {
	switch {
	case FeedLatestURL != "":
		return FeedLatestURL
	case FeedRepo != "":
		return "https://github.com/" + FeedRepo + "/releases/latest/download/latest.json"
	}
	return ""
}

// Downloads is the only place a download may come from ("" when no feed is configured).
func Downloads() string {
	switch {
	case FeedDownloads != "":
		return FeedDownloads
	case FeedRepo != "":
		return "https://github.com/" + FeedRepo + "/releases/download/"
	}
	return ""
}

// Configured says whether this build has an update feed (both URLs known).
func Configured() bool { return LatestURL() != "" && Downloads() != "" }

// Sources is the update sources to ask, in order: the feed only when this build has one, then the fallbacks.
func Sources(version string, fallbacks ...Source) []Source {
	if !Configured() {
		return fallbacks
	}
	return append([]Source{NewGitHub(version)}, fallbacks...)
}

// NoFeedNote is said when an update check finds nothing because this build has no feed.
const NoFeedNote = "no update feed is configured for this build; the board can offer one"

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

// Release is the feed's latest.json.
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

// ParseRelease reads and checks the feed's latest.json against the download prefix it must point into.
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
		return Latest{}, errors.New("GitHub's latest.json names a download outside the release feed")
	}
	return Latest{Version: r.Version, SHA256: r.SHA256, Size: r.Size, Built: r.Date, URL: r.URL, From: FromGitHub, Title: r.NotesTitle}, nil
}

// GitHub is the release feed as an update source. The fields are there so tests can point it at a local server.
type GitHub struct {
	LatestURL string // LatestURL()
	Downloads string // Downloads()
	UA        string
	HTTP      *http.Client
}

// NewGitHub is the real one.
func NewGitHub(version string) *GitHub {
	return &GitHub{LatestURL: LatestURL(), Downloads: Downloads(), UA: "ClaudeControlWindows/" + version + " (Windows)",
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
		return nil, errors.New("that download is not from the release feed")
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
