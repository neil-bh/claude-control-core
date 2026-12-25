// Package tailnet is Tailscale inside the Android app: a userspace node (tsnet) and a proxy on the phone's
// loopback that the app's own web view and HTTP client use to reach the server. gomobile turns the exported
// functions into the AAR the app links (tools/build-tsnet).
package tailnet

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"net"
	"os"
	"path/filepath"
	"sync"
	"time"

	"tailscale.com/net/netmon"
	"tailscale.com/tsnet"
)

// Host is what Android has to tell Go: since Android 11 an app may not list the network interfaces over
// netlink, so Java does it (the same job Tailscale's own Android app does).
type Host interface {
	// Interfaces is one line per interface: "name index mtu flags addr/prefix addr/prefix ...",
	// flags a subset of "ublpm" (up, broadcast, loopback, point-to-point, multicast) or "-".
	Interfaces() string
}

var (
	mu    sync.Mutex
	srv   *tsnet.Server
	front *proxy
	last  string // the last start-up error
	reg   sync.Once

	controlURL string // tests only: a stand-in control server
)

// Start brings the node and the proxy up; calling it again while they run does nothing. stateDir is private
// app storage, hostname the name shown in the Tailscale admin console, allowed the "host:port" list
// (comma separated) the proxy may dial: nothing else.
func Start(stateDir, hostname, allowed string, host Host) error {
	mu.Lock()
	defer mu.Unlock()
	if front != nil {
		front.allow(allowed)
		return nil
	}
	if err := os.MkdirAll(stateDir, 0o700); err != nil {
		return fail(err)
	}
	os.Setenv("HOME", stateDir)
	os.Setenv("TS_LOGS_DIR", stateDir)
	os.Setenv("TS_NO_LOGS_NO_SUPPORT", "true") // nothing is uploaded to Tailscale's log service
	if host != nil {
		reg.Do(func() {
			netmon.RegisterInterfaceGetter(func() ([]netmon.Interface, error) { return parseInterfaces(host.Interfaces()), nil })
		})
	}
	logf := func(string, ...any) {}
	if path := os.Getenv("CC_TAILNET_LOG"); path != "" { // the Mac app sets this to see why a sign-in does not start
		if f, err := os.OpenFile(path, os.O_CREATE|os.O_WRONLY|os.O_TRUNC, 0o600); err == nil {
			logf = func(format string, a ...any) { fmt.Fprintf(f, time.Now().Format("15:04:05 ")+format+"\n", a...) }
		}
	}
	s := &tsnet.Server{Dir: filepath.Join(stateDir, "node"), Hostname: hostname, Logf: logf, UserLogf: logf, ControlURL: controlURL}
	if err := s.Start(); err != nil {
		s.Close()
		return fail(err)
	}
	pw := make([]byte, 24)
	if _, err := rand.Read(pw); err != nil {
		s.Close()
		return fail(err)
	}
	p, err := newProxy(hex.EncodeToString(pw), allowed, func(ctx context.Context, addr string) (net.Conn, error) {
		if err := waitRunning(ctx, s); err != nil {
			return nil, err
		}
		return s.Dial(ctx, "tcp", addr)
	})
	if err != nil {
		s.Close()
		return fail(err)
	}
	srv, front, last = s, p, ""
	return nil
}

func fail(err error) error {
	last = err.Error()
	return err
}

// waitRunning holds a request while a just-started node connects; it gives up at once when only a person can
// move things on (sign in, approve the device).
func waitRunning(ctx context.Context, s *tsnet.Server) error {
	lc, err := s.LocalClient()
	if err != nil {
		return err
	}
	for {
		st, err := lc.StatusWithoutPeers(ctx)
		if err != nil {
			return err
		}
		switch st.BackendState {
		case "Running":
			return nil
		case "NeedsLogin", "NeedsMachineAuth":
			// a starting node passes through NeedsLogin; it is only stuck once there is a page for a person to visit
			if st.AuthURL != "" || st.BackendState == "NeedsMachineAuth" {
				return errors.New("Tailscale: " + st.BackendState)
			}
		}
		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-time.After(200 * time.Millisecond):
		}
	}
}

// Stop shuts the proxy and the node down. The sign-in is kept.
func Stop() {
	mu.Lock()
	defer mu.Unlock()
	if front != nil {
		front.close()
		front = nil
	}
	if srv != nil {
		srv.Close()
		srv = nil
	}
}

// ProxyPort is the loopback port of the proxy, 0 when it is not running.
func ProxyPort() int {
	mu.Lock()
	defer mu.Unlock()
	if front == nil {
		return 0
	}
	return front.port
}

// ProxyPassword is made afresh at each start: other apps share the phone's loopback.
func ProxyPassword() string {
	mu.Lock()
	defer mu.Unlock()
	if front == nil {
		return ""
	}
	return front.password
}

// State is what the app shows. State is "Off", "Starting", "NeedsLogin", "NeedsMachineAuth" or "Running".
type state struct {
	State   string `json:"state"`
	AuthURL string `json:"authURL,omitempty"`
	Account string `json:"account,omitempty"`
	Expiry  string `json:"expiry,omitempty"`
	Error   string `json:"error,omitempty"`
}

func current() *tsnet.Server {
	mu.Lock()
	defer mu.Unlock()
	return srv
}

// Status answers in JSON (see state).
func Status() string {
	out := state{State: "Off"}
	mu.Lock()
	s, failed := srv, last
	mu.Unlock()
	out.Error = failed
	if s != nil {
		out.State = "Starting"
		ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		defer cancel()
		lc, err := s.LocalClient()
		if err == nil {
			st, err2 := lc.StatusWithoutPeers(ctx)
			err = err2
			if err == nil {
				if st.BackendState != "NoState" && st.BackendState != "" {
					out.State = st.BackendState
				}
				out.AuthURL = st.AuthURL
				if st.Self != nil {
					if u, ok := st.User[st.Self.UserID]; ok {
						out.Account = u.LoginName
					}
					if st.Self.KeyExpiry != nil {
						out.Expiry = st.Self.KeyExpiry.UTC().Format(time.RFC3339)
					}
				}
			}
		}
		if err != nil {
			out.Error = err.Error()
		}
	}
	b, _ := json.Marshal(out)
	return string(b)
}

// Login asks Tailscale for a sign-in page; it appears in Status as authURL.
func Login() error {
	s := current()
	if s == nil {
		return errors.New("Tailscale is not started")
	}
	lc, err := s.LocalClient()
	if err != nil {
		return err
	}
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
	defer cancel()
	return lc.StartLoginInteractive(ctx)
}

// Logout removes this device's sign-in.
func Logout() error {
	s := current()
	if s == nil {
		return errors.New("Tailscale is not started")
	}
	lc, err := s.LocalClient()
	if err != nil {
		return err
	}
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
	defer cancel()
	return lc.Logout(ctx)
}
