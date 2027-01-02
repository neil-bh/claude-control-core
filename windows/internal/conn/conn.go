// Package conn sorts what happened when the app asked for the server into the few states a person can act on: a title,
// one plain line, and whether Wake the Server can help. The technical error never goes into either; Detail has it, for
// the log and the folded "Help with a problem".
package conn

import (
	"crypto/tls"
	"crypto/x509"
	"errors"
	"net"
	"net/http"
	"strings"

	"claudecontrol/internal/board"
)

// State is the kind of connection problem, if any.
type State int

const (
	Connecting State = iota
	Connected
	NotAnswering // no answer, with this PC's network fine: asleep or switched off
	Offline      // this PC has no network, or its Tailscale is off
	SignIn
	Wrong     // something answered, but Claude Control cannot be used
	NoAddress // no address has been set yet
)

func (s State) String() string {
	return [...]string{"connecting", "connected", "not answering", "offline", "sign in", "wrong", "no address"}[s]
}

// View is one state in words.
type View struct {
	State State
	Title string
	Line  string
	Wake  bool // offer Wake the Server: only when nothing answered and this PC is on a network
	Awake bool // the server itself answered
	Opens bool // Claude Control's own page can be shown (it explains a refusal or a sign-in itself)
	Retry bool // trying again can help
}

// Net is what is known about this PC's own network.
type Net struct {
	Up        bool // some network card other than Tailscale's has an address
	Tailscale bool // Tailscale is connected
}

// Name is what to call the server: the name its settings give it, else the first part of a Tailscale address, else the
// whole host. host may carry a port.
func Name(told, host string) string {
	switch t := strings.TrimSpace(told); strings.ToLower(t) {
	case "", "server", "the server", "this computer":
	default:
		return t
	}
	h := hostname(host)
	if short, rest, ok := strings.Cut(h, "."); ok && short != "" && strings.HasSuffix("."+rest, ".ts.net") {
		return short
	}
	return h
}

func hostname(host string) string {
	if h, _, err := net.SplitHostPort(host); err == nil {
		return h
	}
	return host
}

// Start is the state before the first answer.
func Start(name string) View {
	return View{State: Connecting, Title: "Connecting to " + name + "…", Retry: true}
}

// Unset is the state while the address is still the placeholder.
func Unset() View {
	return View{State: NoAddress, Title: "Where is your server?", Line: "Enter its address to start using Claude Control."}
}

// Sort turns the result of asking host for the usage reading into a state. name is from Name.
func Sort(err error, name, host string, n Net) View {
	if err == nil {
		return View{State: Connected, Title: "Connected to " + name, Awake: true, Opens: true}
	}
	wrong := View{State: Wrong, Awake: true, Retry: true}
	var p *board.Problem
	if !errors.As(err, &p) {
		p = &board.Problem{} // an answer that could not be read
	}
	switch {
	case p.NeedSignIn:
		return View{State: SignIn, Title: "Sign in to use Claude Control", Line: "This PC isn't signed in yet.", Awake: true, Opens: true}
	case errors.Is(err, board.ErrRedirect):
		wrong.Title, wrong.Line = "Something else answered for "+name, "This network may want you to sign in to it first."
		wrong.Awake = false
		return wrong
	case insecure(err):
		wrong.Title, wrong.Line = "The connection isn't secure", "The security certificate that came back isn't one this PC trusts, so Claude Control stopped here."
		wrong.Retry = false
		return wrong
	case cutOff(err):
		wrong.Title, wrong.Line = "The connection isn't secure", "The server ended the secure connection. That can happen just after it starts."
		return wrong
	case p.Unreachable:
		return unreachable(name, host, n)
	case p.Status >= 502 && p.Status <= 504:
		wrong.Title, wrong.Line = "Claude Control isn't running on "+name, "The server is awake, but Claude Control hasn't started on it. It may still be starting."
		return wrong
	}
	// Claude Control itself answered. Its page is still worth showing: it says what this person may and may not see.
	wrong.Opens = true
	switch {
	case p.CantConfirm:
		wrong.Title, wrong.Line = name+" can't confirm who you are", "This usually passes. Trying again shortly."
	case p.Status == http.StatusForbidden:
		wrong.Title, wrong.Line = name+" refused this PC", "Check that Tailscale is signed in with the right account."
	default:
		wrong.Title, wrong.Line = "Claude Control had a problem", "It answered, but not in a way this app understands."
	}
	return wrong
}

func unreachable(name, host string, n Net) View {
	v := View{State: Offline, Retry: true}
	switch {
	case !n.Up && !n.Tailscale:
		v.Title, v.Line = "This PC is offline", "Connect to Wi-Fi or plug in a network cable."
	case !n.Tailscale && strings.HasSuffix(strings.ToLower(hostname(host)), ".ts.net"):
		v.Title, v.Line = "Tailscale is off on this PC", "Turn Tailscale on, then try again."
	default:
		v.State, v.Wake = NotAnswering, true
		v.Title, v.Line = name+" isn't answering", "It may be asleep or switched off."
	}
	return v
}

// insecure says whether the connection was refused over its certificate, or was not a secure one at all. Something did
// answer, so waking is no help.
func insecure(err error) bool {
	var (
		verify  *tls.CertificateVerificationError
		record  tls.RecordHeaderError
		alert   tls.AlertError
		unknown x509.UnknownAuthorityError
		host    x509.HostnameError
		invalid x509.CertificateInvalidError
	)
	return errors.As(err, &verify) || errors.As(err, &record) || errors.As(err, &alert) || errors.As(err, &unknown) ||
		errors.As(err, &host) || errors.As(err, &invalid) || errors.Is(err, http.ErrSchemeMismatch)
}

// cutOff says whether the other side refused the secure connection (a TLS alert). Go reports that with a type of its own
// that only shows in the operation's name. It did answer, and it can pass: a server just started may not have its
// certificate yet.
func cutOff(err error) bool {
	var op *net.OpError
	return errors.As(err, &op) && op.Op == "remote error"
}

// Detail is the technical error on one line, for the log and "Help with a problem".
func Detail(err error) string {
	if err == nil {
		return ""
	}
	s := err.Error()
	var p *board.Problem
	if errors.As(err, &p) && p.Err != nil {
		s += ": " + p.Err.Error()
	}
	s = strings.Join(strings.Fields(s), " ")
	if r := []rune(s); len(r) > 400 {
		s = string(r[:399]) + "…"
	}
	return s
}

// Facts reads this PC's network from the addresses of its network cards that are up. A virtual card can make a PC look
// connected when it is not; the answer is then "isn't answering", which is the safer mistake.
func Facts(addrs []net.Addr) Net {
	var n Net
	for _, a := range addrs {
		ipn, ok := a.(*net.IPNet)
		if !ok {
			continue
		}
		switch ip := ipn.IP; {
		case tailnet4.Contains(ip) || tailnet6.Contains(ip):
			n.Tailscale = true
		case ip.IsGlobalUnicast():
			n.Up = true
		}
	}
	return n
}

var tailnet4, tailnet6 = cidr("100.64.0.0/10"), cidr("fd7a:115c:a1e0::/48")

func cidr(s string) *net.IPNet {
	_, n, err := net.ParseCIDR(s)
	if err != nil {
		panic(err)
	}
	return n
}
