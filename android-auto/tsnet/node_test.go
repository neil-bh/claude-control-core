package tailnet

import (
	"bufio"
	"context"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"tailscale.com/net/netns"
	"tailscale.com/tsnet"
	"tailscale.com/tstest/integration"
	"tailscale.com/tstest/integration/testcontrol"
	"tailscale.com/types/logger"
)

// The whole path against a stand-in control server: the node joins, and a CONNECT through the proxy reaches
// another node of the tailnet (playing the server).
func TestNodeEndToEnd(t *testing.T) {
	netns.SetEnabled(false)
	defer netns.SetEnabled(true)
	control := &testcontrol.Server{DERPMap: integration.RunDERPAndSTUN(t, logger.Discard, "127.0.0.1"), Logf: logger.Discard}
	control.HTTPTestServer = httptest.NewUnstartedServer(control)
	control.HTTPTestServer.Start()
	defer control.HTTPTestServer.Close()

	ctx, cancel := context.WithTimeout(context.Background(), 60*time.Second)
	defer cancel()
	server := &tsnet.Server{Dir: t.TempDir(), Hostname: "server", ControlURL: control.HTTPTestServer.URL, Logf: logger.Discard, UserLogf: logger.Discard}
	defer server.Close()
	st, err := server.Up(ctx)
	if err != nil {
		t.Fatal(err)
	}
	l, err := server.Listen("tcp", ":443")
	if err != nil {
		t.Fatal(err)
	}
	go func() {
		for {
			c, err := l.Accept()
			if err != nil {
				return
			}
			go func() { io.Copy(c, c); c.Close() }()
		}
	}()
	target := net.JoinHostPort(st.TailscaleIPs[0].String(), "443")

	controlURL = control.HTTPTestServer.URL
	defer func() { controlURL = "" }()
	if err := Start(t.TempDir(), "phone", target, nil); err != nil {
		t.Fatal(err)
	}
	defer Stop()
	conn, err := net.Dial("tcp", fmt.Sprintf("127.0.0.1:%d", ProxyPort()))
	if err != nil {
		t.Fatal(err)
	}
	defer conn.Close()
	conn.SetDeadline(time.Now().Add(30 * time.Second))
	auth := base64.StdEncoding.EncodeToString([]byte(ProxyUser + ":" + ProxyPassword()))
	fmt.Fprintf(conn, "CONNECT %s HTTP/1.1\r\nHost: %s\r\nProxy-Authorization: Basic %s\r\n\r\n", target, target, auth)
	r := bufio.NewReader(conn)
	res, err := http.ReadResponse(r, &http.Request{Method: http.MethodConnect})
	if err != nil || res.StatusCode != 200 {
		t.Fatalf("CONNECT: %v %v", res, err)
	}
	fmt.Fprint(conn, "across\n")
	if line, err := r.ReadString('\n'); line != "across\n" {
		t.Fatalf("got %q %v", line, err)
	}
	var s state
	if err := json.Unmarshal([]byte(Status()), &s); err != nil || s.State != "Running" || strings.TrimSpace(s.Account) == "" {
		t.Fatalf("status %s", Status())
	}
}
