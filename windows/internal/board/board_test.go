package board

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"claudecontrol/internal/report"
)

func TestNormaliseBase(t *testing.T) {
	for in, want := range map[string]string{
		"my-server.example.ts.net":                  "https://my-server.example.ts.net",
		"https://my-server.example.ts.net/":         "https://my-server.example.ts.net",
		" https://my-server.example.ts.net/?p=x#u ": "https://my-server.example.ts.net",
		"http://127.0.0.1:8787":                     "http://127.0.0.1:8787",
	} {
		if got, err := NormaliseBase(in); err != nil || got != want {
			t.Errorf("NormaliseBase(%q) = %q, %v; want %q", in, got, err, want)
		}
	}
	for _, bad := range []string{"", "ftp://x", "https://user:pw@x.ts.net", "https://"} {
		if _, err := NormaliseBase(bad); err == nil {
			t.Errorf("accepted %q", bad)
		}
	}
}

func TestCalls(t *testing.T) {
	exe := append([]byte("MZ"), []byte(strings.Repeat("x", 1000))...)
	sum := sha256.Sum256(exe)
	var reports []map[string]any
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if !strings.HasPrefix(r.Header.Get("User-Agent"), "ClaudeControlWindows/1.0.0") {
			w.WriteHeader(400)
			return
		}
		switch r.URL.Path {
		case "/api/usage":
			io.WriteString(w, `{"ok":true,"now":1,"fh":{"pct":12},"sd":{"pct":3},"sessions":{"needs":1}}`)
		case "/api/state":
			io.WriteString(w, `{"shares":{"ready":true,"items":[{"kind":"file","ts":10}]}}`)
		case "/api/windows/latest.json":
			fmt.Fprintf(w, `{"version":"1.0.1","sha256":"%s","size":%d,"url":"/api/windows/ClaudeControl.exe"}`, hex.EncodeToString(sum[:]), len(exe))
		case "/api/windows/ClaudeControl.exe":
			w.Write(exe)
		case "/api/control/apps/report":
			if r.Method != "POST" || r.Header.Get("X-Board") != "1" || r.Header.Get("Content-Type") != "application/json" {
				w.WriteHeader(403)
				return
			}
			var m map[string]any
			json.NewDecoder(r.Body).Decode(&m)
			reports = append(reports, m)
			io.WriteString(w, `{"ok":true}`)
		default:
			w.WriteHeader(404)
		}
	}))
	defer srv.Close()
	c, err := New(srv.URL, "1.0.0")
	if err != nil {
		t.Fatal(err)
	}
	ctx := context.Background()
	r, err := c.Usage(ctx)
	if err != nil || *r.FH.Pct != 12 || r.Sessions.Needs != 1 {
		t.Fatalf("usage: %+v %v", r, err)
	}
	if n, err := c.SharesCount(ctx, 5); err != nil || n != 1 {
		t.Fatalf("shares: %d %v", n, err)
	}
	l, err := c.Latest(ctx)
	if err != nil || l.Version != "1.0.1" {
		t.Fatalf("latest: %+v %v", l, err)
	}
	if b, err := c.Download(ctx, l); err != nil || len(b) != len(exe) {
		t.Fatalf("download: %v", err)
	}
	l.SHA256 = strings.Repeat("0", 64)
	if _, err := c.Download(ctx, l); err == nil {
		t.Fatal("a download that does not match must be refused")
	}
	if err := c.Report(ctx, struct2report()); err != nil || len(reports) != 1 || reports[0]["app"] != "windows" {
		t.Fatalf("report: %v %v", err, reports)
	}
}

func TestProblemsAreWorded(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(403)
		io.WriteString(w, `{"ok":false,"error":"owner only"}`)
	}))
	c, _ := New(srv.URL, "1.0.0")
	_, err := c.Usage(context.Background())
	if err == nil || !strings.Contains(err.Error(), "owner") || Unreachable(err) {
		t.Fatalf("403: %v (a refusal is an answer: the board is reachable)", err)
	}
	srv.Close()
	_, err = c.Usage(context.Background())
	if err == nil || !strings.Contains(err.Error(), "no answer from 127.0.0.1") || !Unreachable(err) {
		t.Fatalf("down: %v", err)
	}
}

func struct2report() report.Report {
	return report.Report{App: "windows", Version: "1.0.0", Path: `C:\x\ClaudeControl.exe`, Installed: true}
}

func TestNormaliseBaseMatchesPageOrigin(t *testing.T) {
	for in, want := range map[string]string{
		"https://MY-server.example.net:443/x": "https://my-server.example.net",
		"http://Box:80":                       "http://box",
		"box.ts.net:8443":                     "https://box.ts.net:8443",
	} {
		if got, err := NormaliseBase(in); err != nil || got != want {
			t.Errorf("NormaliseBase(%q) = %q, %v; want %q", in, got, err, want)
		}
	}
}
