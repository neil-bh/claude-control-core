package tailnet

import (
	"bufio"
	"context"
	"encoding/base64"
	"fmt"
	"io"
	"net"
	"net/http"
	"testing"
)

func connect(t *testing.T, p *proxy, target, password string) (int, net.Conn, *bufio.Reader) {
	t.Helper()
	c, err := net.Dial("tcp", fmt.Sprintf("127.0.0.1:%d", p.port))
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { c.Close() })
	auth := ""
	if password != "" {
		auth = "Proxy-Authorization: Basic " + base64.StdEncoding.EncodeToString([]byte(ProxyUser+":"+password)) + "\r\n"
	}
	fmt.Fprintf(c, "CONNECT %s HTTP/1.1\r\nHost: %s\r\n%s\r\n", target, target, auth)
	r := bufio.NewReader(c)
	res, err := http.ReadResponse(r, &http.Request{Method: http.MethodConnect})
	if err != nil {
		t.Fatal(err)
	}
	return res.StatusCode, c, r
}

func TestProxy(t *testing.T) {
	var dialled []string
	p, err := newProxy("secret", "server.example:443, other.example:8444", func(_ context.Context, addr string) (net.Conn, error) {
		dialled = append(dialled, addr)
		if addr == "other.example:8444" {
			return nil, fmt.Errorf("down")
		}
		a, b := net.Pipe()
		go func() { io.Copy(b, b) }() // echo
		return a, nil
	})
	if err != nil {
		t.Fatal(err)
	}
	defer p.close()

	for _, bad := range []string{"", "wrong"} {
		if code, _, _ := connect(t, p, "server.example:443", bad); code != 407 {
			t.Fatalf("password %q: %d, want 407", bad, code)
		}
	}
	for _, bad := range []string{"elsewhere.example:443", "server.example:22", "127.0.0.1:8787"} {
		if code, _, _ := connect(t, p, bad, "secret"); code != 403 {
			t.Fatalf("%s: %d, want 403", bad, code)
		}
	}
	if len(dialled) != 0 {
		t.Fatalf("refused requests dialled %v", dialled)
	}
	if code, _, _ := connect(t, p, "other.example:8444", "secret"); code != 502 {
		t.Fatalf("unreachable: %d, want 502", code)
	}
	code, c, r := connect(t, p, "SERVER.example:443", "secret")
	if code != 200 {
		t.Fatalf("allowed: %d", code)
	}
	fmt.Fprint(c, "hello\n")
	if line, _ := r.ReadString('\n'); line != "hello\n" {
		t.Fatalf("tunnel echoed %q", line)
	}
	p.close()
	if _, err := r.ReadByte(); err == nil {
		t.Fatal("closing the proxy left the tunnel open")
	}
}

func TestInterfaces(t *testing.T) {
	got := parseInterfaces("wlan0 30 1500 ubm 192.168.1.5/24 fe80::1/64\nlo 1 65536 ul 127.0.0.1/8\nrubbish\nx y z -")
	if len(got) != 2 || got[0].Name != "wlan0" || len(got[0].AltAddrs) != 2 || got[0].AltAddrs[0].String() != "192.168.1.5/24" {
		t.Fatalf("%+v", got)
	}
	if got[1].Flags&net.FlagLoopback == 0 || got[1].Flags&net.FlagUp == 0 {
		t.Fatalf("lo flags %v", got[1].Flags)
	}
}
