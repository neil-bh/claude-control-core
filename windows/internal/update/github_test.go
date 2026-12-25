package update

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
)

// fakeGitHub is a local stand-in for raw.githubusercontent.com and the release download: nothing here reaches GitHub.
type fakeGitHub struct {
	srv       *httptest.Server
	latest    func(base string) (int, string)
	asset     []byte
	downloads atomic.Int32
}

func newFake(t *testing.T) *fakeGitHub {
	f := &fakeGitHub{}
	f.srv = httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch {
		case r.URL.Path == "/latest.json":
			code, body := f.latest(f.srv.URL)
			w.WriteHeader(code)
			_, _ = w.Write([]byte(body))
		case r.URL.Path == "/releases/download/claude-control-windows-v9.0.0/ClaudeControl-9.0.0.exe":
			// GitHub answers with a redirect to its storage host
			http.Redirect(w, r, "/storage/blob", http.StatusFound)
		case r.URL.Path == "/storage/blob":
			f.downloads.Add(1)
			_, _ = w.Write(f.asset)
		default:
			http.NotFound(w, r)
		}
	}))
	t.Cleanup(f.srv.Close)
	return f
}

func (f *fakeGitHub) source() *GitHub {
	return &GitHub{LatestURL: f.srv.URL + "/latest.json", Downloads: f.srv.URL + "/releases/download/", UA: "test", HTTP: f.srv.Client()}
}

func releaseJSON(base string, b []byte, mod func(*Release)) string {
	l := latestFor(b, "9.0.0")
	r := Release{App: AppID, Version: "9.0.0", Tag: "claude-control-windows-v9.0.0", Asset: "ClaudeControl-9.0.0.exe",
		URL: base + "/releases/download/claude-control-windows-v9.0.0/ClaudeControl-9.0.0.exe", SHA256: l.SHA256, Size: l.Size,
		Date: "2026-11-18", NotesTitle: "Updates from GitHub"}
	if mod != nil {
		mod(&r)
	}
	j, _ := json.Marshal(r)
	return string(j)
}

func TestGitHubLatestAndDownload(t *testing.T) {
	f := newFake(t)
	f.asset = exe(4096)
	f.latest = func(base string) (int, string) { return 200, releaseJSON(base, f.asset, nil) }
	g := f.source()
	l, err := g.Latest(context.Background())
	if err != nil {
		t.Fatal(err)
	}
	if l.Version != "9.0.0" || l.From != FromGitHub || l.Title != "Updates from GitHub" || !Newer(l, "1.2.0") {
		t.Fatalf("unexpected %+v", l)
	}
	b, err := g.Download(context.Background(), l)
	if err != nil || len(b) != 4096 {
		t.Fatalf("download: %v (%d bytes)", err, len(b))
	}
}

func TestGitHubDownloadMustMatch(t *testing.T) {
	f := newFake(t)
	good := exe(4096)
	f.latest = func(base string) (int, string) { return 200, releaseJSON(base, good, nil) }
	f.asset = append([]byte{}, good...)
	f.asset[100] ^= 0xff // same size, other bytes
	g := f.source()
	l, err := g.Latest(context.Background())
	if err != nil {
		t.Fatal(err)
	}
	if _, err := g.Download(context.Background(), l); err == nil || !strings.Contains(err.Error(), "SHA-256 GitHub gave") {
		t.Fatalf("a tampered download must be refused, got %v", err)
	}
	f.asset = exe(5000) // larger than latest.json said: cut at size+1 and refused
	if _, err := g.Download(context.Background(), l); err == nil {
		t.Fatal("an oversized download must be refused")
	}
	l.URL = "https://example.com/ClaudeControl.exe"
	if _, err := g.Download(context.Background(), l); err == nil || !strings.Contains(err.Error(), "not from the release feed") {
		t.Fatalf("a URL outside the release feed must never be fetched, got %v", err)
	}
}

func TestParseReleaseRefuses(t *testing.T) {
	b := exe(1000)
	base := "https://github.com/neil-bh/claude-control-core"
	for name, mod := range map[string]func(*Release){
		"other app":     func(r *Release) { r.App = "tunnel-control" },
		"bad version":   func(r *Release) { r.Version = "9.0.0-beta" },
		"no sha":        func(r *Release) { r.SHA256 = "" },
		"huge":          func(r *Release) { r.Size = MaxSize + 1 },
		"url elsewhere": func(r *Release) { r.URL = "https://evil.example/ClaudeControl-9.0.0.exe" },
		"url mismatch":  func(r *Release) { r.URL = base + "/releases/download/claude-control-windows-v9.0.0/Other.exe" },
		"not an exe": func(r *Release) {
			r.Asset = "ClaudeControl-9.0.0.msi"
			r.URL = base + "/releases/download/" + r.Tag + "/" + r.Asset
		},
		"dotdot": func(r *Release) { r.Tag = ".."; r.URL = base + "/releases/download/../" + r.Asset },
	} {
		if _, err := ParseRelease([]byte(releaseJSON(base, b, mod)), testDownloads); err == nil {
			t.Errorf("%s: accepted", name)
		}
	}
	if l, err := ParseRelease([]byte(releaseJSON(base, b, nil)), testDownloads); err != nil || l.URL != testDownloads+"claude-control-windows-v9.0.0/ClaudeControl-9.0.0.exe" {
		t.Errorf("the real shape must pass: %v %+v", err, l)
	}
}

type fakeSource struct {
	l   Latest
	err error
	n   int
}

func (s *fakeSource) Latest(context.Context) (Latest, error) { s.n++; return s.l, s.err }
func (s *fakeSource) Download(context.Context, Latest) ([]byte, error) {
	return nil, errors.New("not used")
}

func TestPickFallsBackOnlyWhenUnavailable(t *testing.T) {
	board := &fakeSource{l: Latest{Version: "1.1.2", From: FromBoard}}
	ctx := context.Background()
	// GitHub unreachable (a real dead address) or with nothing published: the board answers
	f := newFake(t)
	f.latest = func(string) (int, string) { return 404, "404: Not Found" }
	for name, gh := range map[string]Source{
		"404":         f.source(),
		"unreachable": &GitHub{LatestURL: "http://127.0.0.1:1/latest.json", Downloads: "http://127.0.0.1:1/", HTTP: &http.Client{}},
		"5xx":         &fakeSource{err: ErrUnavailable{"GitHub answered 503"}},
	} {
		l, src, err := Pick(ctx, nil, gh, board)
		if err != nil || src != board || l.From != FromBoard {
			t.Errorf("%s: want the board, got %v %v", name, src, err)
		}
	}
	// GitHub answers: the board is not asked
	board.n = 0
	gh := &fakeSource{l: Latest{Version: "1.2.0", From: FromGitHub}}
	if l, src, err := Pick(ctx, nil, gh, board); err != nil || src != gh || l.Version != "1.2.0" || board.n != 0 {
		t.Errorf("GitHub's answer must win: %v %v board asked %d", src, err, board.n)
	}
	// GitHub answers wrongly: stop, never quietly use the board
	bad := &fakeSource{err: errors.New("GitHub's latest.json names a download outside the release feed")}
	if _, _, err := Pick(ctx, nil, bad, board); err == nil || board.n != 0 {
		t.Errorf("a bad GitHub answer must stop the update, got %v, board asked %d", err, board.n)
	}
	// both unavailable: one error naming both
	off := &fakeSource{err: errors.New("no answer from the board")}
	_, _, err := Pick(ctx, func(error) bool { return true }, &fakeSource{err: ErrUnavailable{"GitHub could not be reached"}}, off)
	var un ErrUnavailable
	if !errors.As(err, &un) || !strings.Contains(err.Error(), "GitHub could not be reached; no answer from the board") {
		t.Errorf("want both reasons, got %v", err)
	}
}

func TestRedirectStaysHTTPS(t *testing.T) {
	https, _ := http.NewRequest("GET", "https://github.com/x", nil)
	plain, _ := http.NewRequest("GET", "http://objects.example/x", nil)
	if httpsOnly(plain, []*http.Request{https}) == nil {
		t.Error("a redirect from HTTPS to plain HTTP must be refused")
	}
	if httpsOnly(https, []*http.Request{https}) != nil {
		t.Error("an HTTPS redirect must be followed")
	}
}

const testDownloads = "https://github.com/neil-bh/claude-control-core/releases/download/"

func setFeed(t *testing.T, repo, latest, downloads string) {
	t.Helper()
	r, l, d := FeedRepo, FeedLatestURL, FeedDownloads
	FeedRepo, FeedLatestURL, FeedDownloads = repo, latest, downloads
	t.Cleanup(func() { FeedRepo, FeedLatestURL, FeedDownloads = r, l, d })
}

func TestNoFeedByDefault(t *testing.T) {
	if FeedRepo != "" || FeedLatestURL != "" || FeedDownloads != "" {
		t.Fatal("a source build must have no update feed")
	}
	if Configured() || LatestURL() != "" || Downloads() != "" {
		t.Fatal("no feed configured: URLs must be empty")
	}
	board := &fakeSource{l: Latest{Version: "2.0.0", From: FromBoard}}
	if s := Sources("1.0.0", board); len(s) != 1 || s[0] != Source(board) {
		t.Fatalf("with no feed only the board is asked, got %d sources", len(s))
	}
}

func TestFeedFromRepoOrURLs(t *testing.T) {
	setFeed(t, "acme/app", "", "")
	if !Configured() || LatestURL() != "https://github.com/acme/app/releases/latest/download/latest.json" ||
		Downloads() != "https://github.com/acme/app/releases/download/" {
		t.Fatalf("repo feed wrong: %q %q", LatestURL(), Downloads())
	}
	board := &fakeSource{}
	if s := Sources("1.0.0", board); len(s) != 2 {
		t.Fatalf("feed then board, got %d", len(s))
	}
	setFeed(t, "", "https://feed.example/apps/x/latest.json", "https://feed.example/dl/")
	if !Configured() || LatestURL() != "https://feed.example/apps/x/latest.json" || Downloads() != "https://feed.example/dl/" {
		t.Fatal("explicit URLs not used")
	}
	setFeed(t, "", "https://feed.example/latest.json", "")
	if Configured() {
		t.Fatal("a latest.json URL without a downloads prefix is not a usable feed")
	}
}
