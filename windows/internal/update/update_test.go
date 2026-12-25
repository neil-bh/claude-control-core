package update

import (
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"strings"
	"testing"
)

func TestCompare(t *testing.T) {
	for _, c := range []struct {
		a, b string
		want int
	}{{"1.0.0", "1.0.0", 0}, {"1.0.10", "1.0.9", 1}, {"1.2", "1.2.0", 0}, {"0.9.9", "1.0", -1}, {"2", "1.99.99", 1}} {
		if got := Compare(c.a, c.b); got != c.want {
			t.Errorf("Compare(%s, %s) = %d, want %d", c.a, c.b, got, c.want)
		}
	}
	if Newer(Latest{Version: "9.9.9"}, "dev") {
		t.Error("a development build must never replace itself")
	}
	if !Newer(Latest{Version: "1.0.1"}, "1.0.0") || Newer(Latest{Version: "1.0.0"}, "1.0.0") || Newer(Latest{Version: "0.9"}, "1.0.0") {
		t.Error("newer only when strictly greater (never a downgrade)")
	}
}

func exe(n int) []byte {
	b := make([]byte, n)
	b[0], b[1] = 'M', 'Z'
	for i := 2; i < n; i++ {
		b[i] = byte(i)
	}
	return b
}

func latestFor(b []byte, ver string) Latest {
	s := sha256.Sum256(b)
	return Latest{Version: ver, SHA256: hex.EncodeToString(s[:]), Size: int64(len(b)), URL: ExePath}
}

func TestParseLatest(t *testing.T) {
	l := latestFor(exe(100), "1.0.1")
	good := fmt.Sprintf(`{"version":"1.0.1","sha256":"%s","size":100,"built":"18 Nov 2026 21:00","url":"/api/windows/ClaudeControl.exe"}`, l.SHA256)
	got, err := ParseLatest([]byte(good))
	if err != nil || got.Version != "1.0.1" || got.SHA256 != l.SHA256 {
		t.Fatalf("%+v %v", got, err)
	}
	for _, bad := range []string{
		`{"version":"1.0.1; rm","sha256":"` + l.SHA256 + `","size":100}`,
		`{"version":"1.0.1","sha256":"abc","size":100}`,
		`{"version":"1.0.1","sha256":"` + l.SHA256 + `","size":0}`,
		`{"version":"1.0.1","sha256":"` + l.SHA256 + `","size":100,"url":"https://evil.example/x.exe"}`,
		`not json`,
	} {
		if _, err := ParseLatest([]byte(bad)); err == nil {
			t.Errorf("accepted %s", bad)
		}
	}
}

func TestVerify(t *testing.T) {
	b := exe(4096)
	l := latestFor(b, "1.0.1")
	if err := Verify(b, l); err != nil {
		t.Fatal(err)
	}
	tampered := append([]byte{}, b...)
	tampered[100] ^= 1
	if Verify(tampered, l) == nil {
		t.Error("a changed byte must fail the SHA-256 check")
	}
	if Verify(b[:4000], l) == nil {
		t.Error("a short download must fail")
	}
	notExe := append([]byte{}, b...)
	notExe[0] = 'P'
	if Verify(notExe, latestFor(notExe, "1.0.1")) == nil {
		t.Error("something that is not a Windows program must fail even with a matching sum")
	}
}

func TestParseLatestNothingPublished(t *testing.T) {
	_, err := ParseLatest([]byte(`{"ok":true,"available":false,"problem":"No Windows build has been published on this board yet.","version":"","sha256":"","size":0,"url":"/api/windows/ClaudeControl.exe"}`))
	var np ErrNothingPublished
	if !errors.As(err, &np) || !strings.Contains(err.Error(), "No Windows build") {
		t.Fatalf("want ErrNothingPublished with the board's words, got %v", err)
	}
}
