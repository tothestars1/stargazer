"""What a port number usually means, in words people know."""
from __future__ import annotations

import socket

# (protocol, port) entries win over port-only ones.
_NAMES = {
    ("tcp", 443): "HTTPS", ("udp", 443): "QUIC", ("tcp", 80): "HTTP", ("tcp", 8080): "HTTP",
    ("tcp", 8443): "HTTPS", ("udp", 3478): "WebRTC", ("udp", 19302): "WebRTC",
    53: "DNS", 853: "DNS over TLS", 123: "Time", 323: "Time", 22: "SSH", 21: "FTP",
    25: "Mail", 465: "Mail", 587: "Mail", 143: "Mail", 993: "Mail", 110: "Mail", 995: "Mail",
    5228: "Google push", 5223: "Apple push", 5938: "TeamViewer", 5939: "TeamViewer",
    1119: "Battle.net", 3724: "Battle.net", 57621: "Spotify Connect", 4070: "Spotify",
    6463: "Discord", 27036: "Steam", 27037: "Steam", 1900: "UPnP", 5353: "mDNS", 631: "Printing",
    67: "DHCP", 68: "DHCP", 546: "DHCPv6", 547: "DHCPv6", 137: "Windows sharing",
    138: "Windows sharing", 139: "Windows sharing", 445: "Windows sharing", 3389: "Remote desktop",
    5900: "Screen sharing", 11434: "Ollama", 5678: "n8n", 5679: "n8n", 8384: "Syncthing",
    22000: "Syncthing", 1716: "GSConnect", 51820: "WireGuard", 1194: "OpenVPN",
    3702: "WS-Discovery", 5357: "WS-Discovery",
}

# For the Listening tab: what an app waits for on that port.
_PURPOSES = {
    53: "DNS: looks up names for every app",
    631: "Printing (CUPS)",
    5353: "Finds printers, speakers and other devices (mDNS)",
    1900: "Finds media devices on your network (UPnP)",
    57621: "Spotify Connect: phones on your network find it",
    27036: "Steam Remote Play and game transfers",
    27037: "Steam Remote Play and game transfers",
    6463: "Lets websites talk to the Discord app",
    5939: "TeamViewer's local service",
    11434: "Ollama: local AI models",
    5678: "The n8n editor",
    5679: "n8n's task runner",
    323: "Keeps the clock right (chrony)",
    68: "Gets an address from your router (DHCP)",
    546: "Gets an IPv6 address (DHCPv6)",
    22: "SSH: remote login",
    3389: "Remote desktop",
    5900: "Screen sharing (VNC)",
    445: "Windows file sharing",
    8384: "Syncthing's web page",
    22000: "Syncthing",
    1716: "Phone link (GSConnect / KDE Connect)",
    3702: "Finds Windows PCs and shares on your network (wsdd)",
    5357: "Lets Windows PCs find this one (wsdd)",
}


def service_name(proto: str, port: int) -> str:
    """A short name like "HTTPS", or "" when the port means nothing in particular."""
    if not port:
        return ""
    name = _NAMES.get((proto, port)) or _NAMES.get(port)
    if name:
        return name
    if 27015 <= port <= 27050:
        return "Steam"
    try:
        return socket.getservbyport(port, proto).upper()     # from /etc/services
    except (OSError, OverflowError):
        return ""


def purpose(proto: str, port: int) -> str:
    """A plain sentence for the Listening tab, or the service name, or "—"."""
    return _PURPOSES.get(port) or service_name(proto, port) or "—"


def known_ports() -> set[int]:
    """Ports that are real services even when they fall in the range the system
    hands out for short-lived client sockets."""
    return {port for port in _PURPOSES} | {key for key in _NAMES if isinstance(key, int)}
