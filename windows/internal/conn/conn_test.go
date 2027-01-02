package conn

import (
	"context"
	"crypto/tls"
	"crypto/x509"
	"errors"
	"io"
	"log"
	"net"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"claudecontrol/internal/board"
)

const host = "my-server.example.ts.net"

var online = Net{Up: true, Tailscale: true}

func down(cause error) error {
	return &board.Problem{Words: "no answer", Unreachable: true, Err: cause}
}

func TestSort(t *testing.T) {
	dns := &net.DNSError{Err: "no such host", Name: host, IsNotFound: true}
	for _, c := range []struct {
		name  string
		err   error
		net   Net
		state State
		title string
		wake  bool
		opens bool
	}{
		{"fine", nil, online, Connected, "Connected to my-server", false, true},
		{"timeout", down(context.DeadlineExceeded), online, NotAnswering, "my-server isn't answering", true, false},
		{"refused", down(errors.New("connectex: refused")), online, NotAnswering, "my-server isn't answering", true, false},
		{"no name", down(dns), online, NotAnswering, "my-server isn't answering", true, false},
		{"no network", down(dns), Net{}, Offline, "This PC is offline", false, false},
		{"tailscale off", down(dns), Net{Up: true}, Offline, "Tailscale is off on this PC", false, false},
		{"sign in", &board.Problem{Words: "x", Status: 401, NeedSignIn: true}, online, SignIn, "Sign in to use Claude Control", false, true},
		{"502", &board.Problem{Words: "x", Status: 502}, online, Wrong, "Claude Control isn't running on my-server", false, false},
		{"503", &board.Problem{Words: "x", Status: 503}, online, Wrong, "Claude Control isn't running on my-server", false, false},
		{"504", &board.Problem{Words: "x", Status: 504}, online, Wrong, "Claude Control isn't running on my-server", false, false},
		{"500", &board.Problem{Words: "x", Status: 500}, online, Wrong, "Claude Control had a problem", false, true},
		{"403", &board.Problem{Words: "x", Status: 403}, online, Wrong, "my-server refused this PC", false, true},
		{"not sure", &board.Problem{Words: "x", Status: 403, CantConfirm: true}, online, Wrong, "my-server can't confirm who you are", false, true},
		{"certificate", down(x509.UnknownAuthorityError{}), online, Wrong, "The connection isn't secure", false, false},
		{"certificate, network unsure", down(x509.HostnameError{Certificate: &x509.Certificate{}}), Net{}, Wrong, "The connection isn't secure", false, false},
		{"redirect", down(board.ErrRedirect), online, Wrong, "Something else answered for my-server", false, false},
		{"unreadable", errors.New("invalid character '<'"), online, Wrong, "Claude Control had a problem", false, true},
	} {
		v := Sort(c.err, "my-server", host, c.net)
		if v.State != c.state || v.Title != c.title || v.Wake != c.wake || v.Opens != c.opens {
			t.Errorf("%s: %+v", c.name, v)
		}
		if c.err != nil && v.Line == "" {
			t.Errorf("%s: no line", c.name)
		}
		if v.Wake && v.Awake {
			t.Errorf("%s: waking a server that answered", c.name)
		}
	}
	if v := Sort(down(dns), "cc.example.com", "cc.example.com", Net{Up: true}); v.State != NotAnswering {
		t.Errorf("an address outside Tailscale does not need it: %+v", v)
	}
	if v := Sort(down(dns), "my-server", host+":8443", Net{Up: true}); v.State != Offline {
		t.Errorf("with a port: %+v", v)
	}
}

// The real errors the client makes, not hand-built ones.
func TestSortRealErrors(t *testing.T) {
	code := 502
	h := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(code); io.WriteString(w, "raw") })
	ask := func(base string) View {
		c, err := board.New(base, "1.0.0")
		if err != nil {
			t.Fatal(err)
		}
		_, err = c.Usage(context.Background())
		if err == nil {
			t.Fatalf("%s: no error", base)
		}
		if d := Detail(err); d == "" || strings.Contains(d, "\n") {
			t.Errorf("detail: %q", d)
		}
		return Sort(err, "x", "x", online)
	}
	plain := httptest.NewServer(h)
	if v := ask(plain.URL); v.Opens || v.Wake || !v.Awake {
		t.Errorf("502: %+v", v)
	}
	if v := ask("https://" + strings.TrimPrefix(plain.URL, "http://")); v.Title != "The connection isn't secure" {
		t.Errorf("plain http behind https: %+v", v)
	}
	plain.Close()
	if v := ask(plain.URL); v.State != NotAnswering || !v.Wake {
		t.Errorf("closed port: %+v", v)
	}
	secure := httptest.NewTLSServer(h)
	defer secure.Close()
	if v := ask(secure.URL); v.Title != "The connection isn't secure" || v.Wake {
		t.Errorf("untrusted certificate: %+v", v)
	}
	alert := httptest.NewUnstartedServer(h)
	alert.TLS = &tls.Config{GetConfigForClient: func(*tls.ClientHelloInfo) (*tls.Config, error) { return nil, errors.New("no certificate yet") }}
	alert.Config.ErrorLog = log.New(io.Discard, "", 0)
	alert.StartTLS()
	defer alert.Close()
	if v := ask(alert.URL); v.Title != "The connection isn't secure" || v.Wake || !v.Retry || !v.Awake || v.Opens {
		t.Errorf("an alert from the other side: %+v", v)
	}
	away := httptest.NewServer(http.RedirectHandler("http://portal.example/login", http.StatusFound))
	defer away.Close()
	if v := ask(away.URL); !strings.HasPrefix(v.Title, "Something else answered") || v.Wake {
		t.Errorf("redirect to another host: %+v", v)
	}
}

func TestName(t *testing.T) {
	for _, c := range [][3]string{{"", host, "my-server"}, {"Workshop", host, "Workshop"}, {"this computer", host, "my-server"}, {"server", host + ":8443", "my-server"},
		{"", "cc.example.com", "cc.example.com"}, {"", "192.0.2.4:8788", "192.0.2.4"}, {"", "box", "box"}} {
		if got := Name(c[0], c[1]); got != c[2] {
			t.Errorf("Name(%q, %q) = %q, want %q", c[0], c[1], got, c[2])
		}
	}
}

func TestFacts(t *testing.T) {
	mk := func(ss ...string) (out []net.Addr) {
		for _, s := range ss {
			ip, n, err := net.ParseCIDR(s)
			if err != nil {
				t.Fatal(err)
			}
			n.IP = ip
			out = append(out, n)
		}
		return
	}
	for _, c := range []struct {
		in   []net.Addr
		want Net
	}{
		{mk("127.0.0.1/8", "::1/128", "169.254.3.4/16", "fe80::1/64"), Net{}},
		{mk("192.168.1.20/24"), Net{Up: true}},
		{mk("192.168.1.20/24", "100.101.102.103/32"), Net{Up: true, Tailscale: true}},
		{mk("fd7a:115c:a1e0::1/128"), Net{Tailscale: true}},
	} {
		if got := Facts(c.in); got != c.want {
			t.Errorf("%v: %+v", c.in, got)
		}
	}
}
