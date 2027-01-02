package wake

import (
	"bytes"
	"context"
	"net"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func TestPacket(t *testing.T) {
	for _, m := range []string{"aa:bb:cc:dd:ee:0F", "AA-BB-CC-DD-EE-0f"} {
		p, err := Packet(m)
		if err != nil || len(p) != 102 {
			t.Fatalf("%s: %v len %d", m, err, len(p))
		}
		if !bytes.Equal(p[:6], bytes.Repeat([]byte{0xFF}, 6)) {
			t.Fatal("header")
		}
		hw := []byte{0xaa, 0xbb, 0xcc, 0xdd, 0xee, 0x0f}
		for i := 0; i < 16; i++ {
			if !bytes.Equal(p[6+6*i:12+6*i], hw) {
				t.Fatalf("repeat %d", i)
			}
		}
	}
}

func TestPacketRejects(t *testing.T) {
	for _, m := range []string{"", "aa:bb:cc:dd:ee", "aa:bb:cc:dd:ee:ff:00", "aa:bb:cc:dd:ee:gg", "aabbccddeeff", "a:b:c:d:e:f", "aa:bb-cc:dd:ee:ff", "aa:bb:cc:dd:ee:fff"} {
		if _, err := Packet(m); err == nil {
			t.Errorf("%q accepted", m)
		}
	}
}

func TestSendToUDP(t *testing.T) {
	pc, err := net.ListenPacket("udp4", "127.0.0.1:0")
	if err != nil {
		t.Skip(err)
	}
	defer pc.Close()
	if err := sendTo("aa:bb:cc:dd:ee:ff", []string{pc.LocalAddr().String()}, 3, time.Millisecond); err != nil {
		t.Fatal(err)
	}
	buf := make([]byte, 200)
	for i := 0; i < 3; i++ {
		_ = pc.SetReadDeadline(time.Now().Add(time.Second))
		n, _, err := pc.ReadFrom(buf)
		if err != nil || n != 102 {
			t.Fatalf("packet %d: %v n=%d", i, err, n)
		}
	}
	if err := sendTo("bad", []string{pc.LocalAddr().String()}, 1, 0); err == nil {
		t.Error("bad MAC sent")
	}
}

func TestOnLAN(t *testing.T) {
	_, n, _ := net.ParseCIDR("192.168.1.20/24")
	n.IP = net.ParseIP("192.168.1.20")
	a := []net.Addr{n}
	if !OnLAN("192.168.1.255", a) || OnLAN("10.0.0.255", a) || OnLAN("", a) {
		t.Error("OnLAN")
	}
}

func TestRelayHTTPSOnly(t *testing.T) {
	for _, u := range []string{"http://x.example/h", "ftp://x", "", "/h", "https://"} {
		if err := Relay(context.Background(), u); err == nil {
			t.Errorf("%q accepted", u)
		}
	}
	var got string
	var n int
	s := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		got, n = r.Method, int(r.ContentLength)
	}))
	defer s.Close()
	if err := relayWith(context.Background(), s.Client(), s.URL+"/api/webhook/secretid"); err != nil || got != "POST" || n > 0 {
		t.Fatalf("%v %q %d", err, got, n)
	}
	s.Close()
	err := relayWith(context.Background(), s.Client(), s.URL+"/api/webhook/secretid")
	if err == nil || strings.Contains(err.Error(), "secretid") {
		t.Errorf("error leaks or missing: %v", err)
	}
}

func TestParse(t *testing.T) {
	i, err := Parse([]byte(`{"ok":true,"mac":"aa:bb:cc:dd:ee:ff","broadcast":"192.168.1.255","relay":"http://no","name":"server"}`))
	if err != nil || i.Relay != "" || i.Name != "server" {
		t.Fatalf("%+v %v", i, err)
	}
	if _, err := Parse([]byte(`{"ok":true,"mac":""}`)); err == nil {
		t.Error("empty mac")
	}
}
