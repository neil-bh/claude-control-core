// Package wake is Wake-on-LAN for the server: the magic packet, its UDP send, the optional HTTPS relay (a Home Assistant
// webhook that sends the packet from inside the home network), and whether this PC is on the server's LAN. It holds no
// state and never runs by itself: the app calls it only when someone taps Wake. The relay URL is a secret (anyone who
// has it can wake the server), so nothing here logs it or puts it in an error.
package wake

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net"
	"net/http"
	"net/url"
	"strings"
	"time"
)

// Info is what the board's GET /api/control/apps/wake returns (board_wake.py).
type Info struct {
	OK        bool   `json:"ok"`
	Mac       string `json:"mac"`
	Broadcast string `json:"broadcast"`
	IP        string `json:"ip"`
	Iface     string `json:"iface"`
	Relay     string `json:"relay"`
	Name      string `json:"name"`
	// Optional times from the server's settings, in seconds (see Estimates); 0 when not set.
	WakeSeconds    int `json:"wake_seconds,omitempty"`
	WakeOffSeconds int `json:"wake_off_seconds,omitempty"`
	WakeOffAfter   int `json:"wake_off_after,omitempty"`
}

// Parse reads the board's answer. An answer with no usable MAC is an error (the board found no card).
func Parse(b []byte) (Info, error) {
	var i Info
	if err := json.Unmarshal(b, &i); err != nil {
		return Info{}, errors.New("Claude Control's wake answer was not understood")
	}
	if _, err := Packet(i.Mac); err != nil {
		return Info{}, errors.New("Claude Control has no network card address to wake")
	}
	if !strings.HasPrefix(i.Relay, "https://") {
		i.Relay = ""
	}
	return i, nil
}

// Packet is the magic packet for mac (aa:bb:cc:dd:ee:ff or aa-bb-cc-dd-ee-ff): six 0xFF bytes, then the MAC 16 times.
func Packet(mac string) ([]byte, error) {
	mac = strings.TrimSpace(mac)
	sep := ":"
	if strings.Contains(mac, "-") {
		sep = "-"
	}
	parts := strings.Split(mac, sep)
	if len(parts) != 6 {
		return nil, errors.New("not a MAC address")
	}
	var hw [6]byte
	for i, p := range parts {
		if len(p) != 2 {
			return nil, errors.New("not a MAC address")
		}
		var v byte
		for _, ch := range []byte(strings.ToLower(p)) {
			switch {
			case ch >= '0' && ch <= '9':
				v = v<<4 | (ch - '0')
			case ch >= 'a' && ch <= 'f':
				v = v<<4 | (ch - 'a' + 10)
			default:
				return nil, errors.New("not a MAC address")
			}
		}
		hw[i] = v
	}
	out := make([]byte, 0, 102)
	for i := 0; i < 6; i++ {
		out = append(out, 0xFF)
	}
	for i := 0; i < 16; i++ {
		out = append(out, hw[:]...)
	}
	return out, nil
}

// Repeats and Gap are how the packet is sent: three times, 100 ms apart.
const (
	Repeats = 3
	Gap     = 100 * time.Millisecond
)

// Send sends the magic packet by UDP to <broadcast>:9 and 255.255.255.255:9. It succeeds if the packet left by at least one
// of the two; the error says why when neither did.
func Send(i Info) error {
	var dests []string
	if ip := net.ParseIP(i.Broadcast); ip != nil && ip.To4() != nil {
		dests = append(dests, net.JoinHostPort(ip.String(), "9"))
	}
	dests = append(dests, "255.255.255.255:9")
	return sendTo(i.Mac, dests, Repeats, Gap)
}

func sendTo(mac string, dests []string, repeats int, gap time.Duration) error {
	pkt, err := Packet(mac)
	if err != nil {
		return err
	}
	conns := make([]net.Conn, 0, len(dests))
	var last error
	for _, d := range dests {
		c, err := net.Dial("udp4", d)
		if err != nil {
			last = err
			continue
		}
		conns = append(conns, c)
	}
	defer func() {
		for _, c := range conns {
			_ = c.Close()
		}
	}()
	sent := false
	for r := 0; r < repeats; r++ {
		if r > 0 {
			time.Sleep(gap)
		}
		for _, c := range conns {
			if _, err := c.Write(pkt); err != nil {
				last = err
			} else {
				sent = true
			}
		}
	}
	if !sent {
		if last == nil {
			last = errors.New("no way to send")
		}
		return fmt.Errorf("could not send the wake packet: %w", last)
	}
	return nil
}

// OnLAN says whether broadcast lies inside one of this PC's own networks (so the packet can reach the server's LAN).
func OnLAN(broadcast string, addrs []net.Addr) bool {
	ip := net.ParseIP(broadcast)
	if ip == nil {
		return false
	}
	for _, a := range addrs {
		if n, ok := a.(*net.IPNet); ok && n.IP.To4() != nil && !n.IP.IsLoopback() && n.Contains(ip) {
			return true
		}
	}
	return false
}

// Relay POSTs an empty body to the relay URL over HTTPS (10 s timeout). Errors never include the URL.
func Relay(ctx context.Context, rawURL string) error {
	return relayWith(ctx, http.DefaultClient, rawURL)
}

func relayWith(ctx context.Context, hc *http.Client, rawURL string) error {
	u, err := url.Parse(strings.TrimSpace(rawURL))
	if err != nil || u.Scheme != "https" || u.Host == "" {
		return errors.New("the wake relay must be an https address")
	}
	ctx, cancel := context.WithTimeout(ctx, 10*time.Second)
	defer cancel()
	req, err := http.NewRequestWithContext(ctx, "POST", u.String(), nil)
	if err != nil {
		return errors.New("the wake relay address is not usable")
	}
	resp, err := hc.Do(req)
	if err != nil {
		var ue *url.Error
		if errors.As(err, &ue) {
			err = ue.Err // drop the URL the error carries
		}
		return fmt.Errorf("the wake relay did not answer: %w", err)
	}
	defer resp.Body.Close()
	if resp.StatusCode/100 != 2 {
		return fmt.Errorf("the wake relay answered %d", resp.StatusCode)
	}
	return nil
}
