// Package devtoken keeps this PC's Claude Control device token (the one /api/auth/claim hands out once) in a file
// under the app's data folder, sealed with Windows DPAPI for the current user: only this Windows account on this PC
// can open it, and the token is never on disk or in a log in the clear. The sealing is behind the Protector
// interface so tests (and Linux builds) use a fake.
package devtoken

import (
	"encoding/base64"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"sync"
)

// Protector seals and opens bytes for the current user (DPAPI on Windows).
type Protector interface {
	Protect(plain []byte) ([]byte, error)
	Unprotect(sealed []byte) ([]byte, error)
}

// Store is the token file. The file also names the board the token belongs to (not secret), so a changed board
// address never sends one board's token to another.
type Store struct {
	Path string
	P    Protector

	mu    sync.Mutex
	cache string
	have  bool
}

type fileV1 struct {
	V      int    `json:"v"`
	Origin string `json:"origin"`
	Blob   string `json:"blob"` // base64 of the DPAPI-sealed token
}

// ErrNone means no token is stored for that board.
var ErrNone = errors.New("no device token stored")

// Save seals and stores the token for origin, replacing any earlier one (written to a temporary file and renamed).
func (s *Store) Save(origin, token string) error {
	token = strings.TrimSpace(token)
	if token == "" {
		return errors.New("empty device token")
	}
	sealed, err := s.P.Protect([]byte(token))
	if err != nil {
		return errors.New("could not seal the device token: " + err.Error())
	}
	b, _ := json.Marshal(fileV1{V: 1, Origin: origin, Blob: base64.StdEncoding.EncodeToString(sealed)})
	if err := os.MkdirAll(filepath.Dir(s.Path), 0o700); err != nil {
		return err
	}
	tmp := s.Path + ".tmp"
	if err := os.WriteFile(tmp, b, 0o600); err != nil {
		return err
	}
	if err := os.Rename(tmp, s.Path); err != nil {
		_ = os.Remove(tmp)
		return err
	}
	s.mu.Lock()
	s.cache, s.have = token, true
	s.mu.Unlock()
	return nil
}

// Load opens the stored token for origin. A missing file, another board's token or an unreadable file is ErrNone
// (an unreadable file is removed: it can never work again, for instance after a Windows account change).
func (s *Store) Load(origin string) (string, error) {
	raw, err := os.ReadFile(s.Path)
	if err != nil {
		return "", ErrNone
	}
	var f fileV1
	if json.Unmarshal(raw, &f) != nil || f.V != 1 || f.Origin != origin {
		return "", ErrNone
	}
	sealed, err := base64.StdEncoding.DecodeString(f.Blob)
	if err != nil {
		_ = os.Remove(s.Path)
		return "", ErrNone
	}
	plain, err := s.P.Unprotect(sealed)
	if err != nil || len(plain) == 0 {
		_ = os.Remove(s.Path)
		return "", ErrNone
	}
	s.mu.Lock()
	s.cache, s.have = string(plain), true
	s.mu.Unlock()
	return string(plain), nil
}

// Token is the last loaded or saved token ("" when none); cheap, for every request.
func (s *Store) Token() string {
	s.mu.Lock()
	defer s.mu.Unlock()
	if !s.have {
		return ""
	}
	return s.cache
}

// Clear deletes the token (sign out).
func (s *Store) Clear() error {
	s.mu.Lock()
	s.cache, s.have = "", false
	s.mu.Unlock()
	if err := os.Remove(s.Path); err != nil && !os.IsNotExist(err) {
		return err
	}
	return nil
}
