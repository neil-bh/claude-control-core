package tailnet

import (
	"context"
	"crypto/subtle"
	"encoding/base64"
	"io"
	"net"
	"net/http"
	"strings"
	"sync"
	"time"
)

// ProxyUser is the user name the app sends with ProxyPassword.
const ProxyUser = "cc"

// proxy is an HTTPS (CONNECT) proxy on the loopback: password required, listed destinations only. TLS runs
// end to end through it, so it never sees what is said.
type proxy struct {
	port     int
	password string
	dial     func(context.Context, string) (net.Conn, error)
	server   *http.Server

	mu      sync.Mutex
	allowed map[string]bool
	open    map[net.Conn]bool
}

func newProxy(password, allowed string, dial func(context.Context, string) (net.Conn, error)) (*proxy, error) {
	l, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		return nil, err
	}
	p := &proxy{port: l.Addr().(*net.TCPAddr).Port, password: password, dial: dial, open: map[net.Conn]bool{}}
	p.allow(allowed)
	p.server = &http.Server{Handler: p, ReadHeaderTimeout: 10 * time.Second}
	go p.server.Serve(l)
	return p, nil
}

func (p *proxy) allow(list string) {
	m := map[string]bool{}
	for _, h := range strings.Split(list, ",") {
		if h = strings.ToLower(strings.TrimSpace(h)); h != "" {
			m[h] = true
		}
	}
	p.mu.Lock()
	p.allowed = m
	p.mu.Unlock()
}

func (p *proxy) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	want := "Basic " + base64.StdEncoding.EncodeToString([]byte(ProxyUser+":"+p.password))
	if subtle.ConstantTimeCompare([]byte(r.Header.Get("Proxy-Authorization")), []byte(want)) != 1 {
		w.Header().Set("Proxy-Authenticate", `Basic realm="claude-control"`)
		w.WriteHeader(http.StatusProxyAuthRequired)
		return
	}
	target := strings.ToLower(r.Host)
	p.mu.Lock()
	ok := p.allowed[target]
	p.mu.Unlock()
	if r.Method != http.MethodConnect || !ok {
		w.WriteHeader(http.StatusForbidden)
		return
	}
	ctx, cancel := context.WithTimeout(r.Context(), 15*time.Second)
	defer cancel()
	up, err := p.dial(ctx, target)
	if err != nil {
		w.WriteHeader(http.StatusBadGateway)
		return
	}
	down, buf, err := http.NewResponseController(w).Hijack()
	if err != nil {
		up.Close()
		return
	}
	p.track(up, down)
	defer p.drop(up, down)
	if _, err := down.Write([]byte("HTTP/1.1 200 Connection established\r\n\r\n")); err != nil {
		return
	}
	done := make(chan struct{}, 2)
	go func() { io.Copy(up, buf); done <- struct{}{} }()
	go func() { io.Copy(down, up); done <- struct{}{} }()
	<-done // either side closing ends the tunnel
}

func (p *proxy) track(c ...net.Conn) {
	p.mu.Lock()
	defer p.mu.Unlock()
	for _, x := range c {
		p.open[x] = true
	}
}

func (p *proxy) drop(c ...net.Conn) {
	p.mu.Lock()
	defer p.mu.Unlock()
	for _, x := range c {
		x.Close()
		delete(p.open, x)
	}
}

func (p *proxy) close() {
	p.server.Close()
	p.mu.Lock()
	defer p.mu.Unlock()
	for c := range p.open {
		c.Close()
	}
}
