package devtoken

import (
	"bytes"
	"errors"
	"os"
	"path/filepath"
	"testing"
)

// fake "seals" by xor and reversing, so a test can see the file holds no plain token.
type fake struct{ failOpen bool }

func (fake) Protect(p []byte) ([]byte, error) {
	o := []byte("SEALED:")
	for i := len(p) - 1; i >= 0; i-- {
		o = append(o, p[i]^0x5a)
	}
	return o, nil
}
func (f fake) Unprotect(s []byte) ([]byte, error) {
	if f.failOpen || !bytes.HasPrefix(s, []byte("SEALED:")) {
		return nil, errors.New("not yours")
	}
	s = s[7:]
	o := make([]byte, len(s))
	for i := range s {
		o[len(s)-1-i] = s[i] ^ 0x5a
	}
	return o, nil
}

const origin = "https://my-server.example.ts.net"

func TestRoundTripNoPlaintext(t *testing.T) {
	p := filepath.Join(t.TempDir(), "sub", "device.json")
	s := &Store{Path: p, P: fake{}}
	const tok = "tok.super-secret-value"
	if err := s.Save(origin, tok); err != nil {
		t.Fatal(err)
	}
	raw, _ := os.ReadFile(p)
	if bytes.Contains(raw, []byte(tok)) || bytes.Contains(raw, []byte("super-secret")) {
		t.Fatal("token is in the file in the clear")
	}
	if s.Token() != tok {
		t.Fatal("cache")
	}
	s2 := &Store{Path: p, P: fake{}}
	if got, err := s2.Load(origin); err != nil || got != tok || s2.Token() != tok {
		t.Fatalf("load: %q %v", got, err)
	}
}

func TestOtherBoardAndBadFile(t *testing.T) {
	p := filepath.Join(t.TempDir(), "d.json")
	s := &Store{Path: p, P: fake{}}
	s.Save(origin, "abc")
	if _, err := (&Store{Path: p, P: fake{}}).Load("https://other.ts.net"); !errors.Is(err, ErrNone) {
		t.Fatal("another board's token was offered")
	}
	// cannot be opened (another Windows account): reported as none, and the file is removed
	if _, err := (&Store{Path: p, P: fake{failOpen: true}}).Load(origin); !errors.Is(err, ErrNone) {
		t.Fatal("unreadable file")
	}
	if _, err := os.Stat(p); !os.IsNotExist(err) {
		t.Fatal("unreadable file kept")
	}
	if _, err := (&Store{Path: filepath.Join(t.TempDir(), "none"), P: fake{}}).Load(origin); !errors.Is(err, ErrNone) {
		t.Fatal("missing")
	}
}

func TestClearAndEmpty(t *testing.T) {
	p := filepath.Join(t.TempDir(), "d.json")
	s := &Store{Path: p, P: fake{}}
	if s.Save(origin, "  ") == nil {
		t.Fatal("saved an empty token")
	}
	s.Save(origin, "abc")
	if err := s.Clear(); err != nil || s.Token() != "" {
		t.Fatal("clear")
	}
	if _, err := os.Stat(p); !os.IsNotExist(err) {
		t.Fatal("file kept")
	}
	if err := s.Clear(); err != nil {
		t.Fatal("clearing twice")
	}
}
