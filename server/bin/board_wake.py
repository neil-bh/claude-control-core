"""What an app needs to wake this computer when it is asleep (GET /api/control/apps/wake, owner only).

The computer cannot answer while it sleeps, so the apps ask for this while it is awake and keep it: the network card's
MAC address, the LAN broadcast address, and (if set in board.json) a wake relay URL for when the app is away from home.
  "wake_iface":   "enp0s25"   the card to wake (default: the one the default route uses)
  "wake_relay":   "https://..."  (or a one-line mode-600 file wake-relay.url beside board.json) an HTTPS URL that sends the magic packet from inside the home network (a Home Assistant
                                 webhook, say). Treated as a secret: only the owner is given it, never logged.
  "wake_seconds":     30      how long it takes to answer after a wake from sleep (the apps' countdown starts from this)
  "wake_off_seconds": 120     the same from switched off
  "wake_off_after":   9000    not reached for this many seconds: the apps guess it is switched off, not asleep
These three are left out of the answer when not set; the apps then use their own figures and learn from real wakes.
Nothing here sends a packet; the apps do, or the relay does."""
import ipaddress
import os
import re
import subprocess

import board_util

_MAC = re.compile(r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$")


def _run(args):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=3)
        return r.stdout if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _iface():
    n = board_util.board_config().get("wake_iface")
    if isinstance(n, str) and re.match(r"^[A-Za-z0-9._-]{1,15}$", n):
        return n
    m = re.search(r"\bdev (\S+)", _run(["ip", "-4", "route", "show", "default"]))
    if m:
        return m.group(1)
    try:
        for n in sorted(os.listdir("/sys/class/net")):
            if n != "lo" and os.path.exists("/sys/class/net/%s/address" % n) and not n.startswith(("docker", "br-", "veth", "tailscale")):
                return n
    except OSError:
        pass
    return ""


def _estimates():
    """The wake times set in board.json, as {"wake_seconds", ...}: whole seconds in range only."""
    cfg, out = board_util.board_config(), {}
    for key, low, high in (("wake_seconds", 5, 600), ("wake_off_seconds", 5, 600), ("wake_off_after", 60, 30 * 86400)):
        v = cfg.get(key)
        if isinstance(v, int) and not isinstance(v, bool) and low <= v <= high:
            out[key] = v
    return out


def info():
    """{"ok", "mac", "broadcast", "ip", "iface", "relay", "name"} and any wake times set; mac is "" when no usable card was found."""
    nic = _iface()
    mac = ""
    if nic:
        try:
            with open("/sys/class/net/%s/address" % nic) as f:
                mac = f.read().strip().lower()
        except OSError:
            mac = ""
    if not _MAC.match(mac) or mac == "00:00:00:00:00:00":
        mac = ""
    ip = bc = ""
    m = re.search(r"inet (\d+\.\d+\.\d+\.\d+/\d+)", _run(["ip", "-4", "-o", "addr", "show", "dev", nic])) if nic else None
    if m:
        try:
            net = ipaddress.ip_interface(m.group(1))
            ip, bc = str(net.ip), str(net.network.broadcast_address)
        except ValueError:
            pass
    relay = board_util.board_config().get("wake_relay")
    if not relay:  # or a mode-600 file beside board.json, so the URL never passes through chat or a repo
        try:
            with open(os.path.join(os.environ.get("BOARD_CONFIG_DIR") or os.path.expanduser("~/.config/claude-board"), "wake-relay.url")) as f:
                relay = f.read(500)
        except OSError:
            relay = ""
    relay = relay.strip() if isinstance(relay, str) and relay.strip().startswith("https://") and len(relay) < 400 else ""
    return {"ok": True, "mac": mac, "broadcast": bc, "ip": ip, "iface": nic, "relay": relay, "name": board_util.server_name(), **_estimates()}
