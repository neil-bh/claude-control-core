package tailnet

import (
	"net"
	"strconv"
	"strings"

	"tailscale.com/net/netmon"
)

// parseInterfaces reads Host.Interfaces. A line it cannot read is left out.
func parseInterfaces(text string) []netmon.Interface {
	var out []netmon.Interface
	for _, line := range strings.Split(text, "\n") {
		f := strings.Fields(line)
		if len(f) < 4 {
			continue
		}
		index, err1 := strconv.Atoi(f[1])
		mtu, err2 := strconv.Atoi(f[2])
		if err1 != nil || err2 != nil {
			continue
		}
		var flags net.Flags
		for _, c := range f[3] {
			switch c {
			case 'u':
				flags |= net.FlagUp | net.FlagRunning
			case 'b':
				flags |= net.FlagBroadcast
			case 'l':
				flags |= net.FlagLoopback
			case 'p':
				flags |= net.FlagPointToPoint
			case 'm':
				flags |= net.FlagMulticast
			}
		}
		itf := netmon.Interface{Interface: &net.Interface{Index: index, MTU: mtu, Name: f[0], Flags: flags}, AltAddrs: []net.Addr{}}
		for _, a := range f[4:] {
			if ip, n, err := net.ParseCIDR(a); err == nil {
				itf.AltAddrs = append(itf.AltAddrs, &net.IPNet{IP: ip, Mask: n.Mask})
			}
		}
		out = append(out, itf)
	}
	return out
}
