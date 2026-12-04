"""Listening ports: where an app waits for others to connect, and who can reach it."""
from __future__ import annotations

from dataclasses import dataclass, field

from .sockets import WILDCARDS, Sock, pick_proc, scope_of

DEFAULT_PORT_RANGE = (32768, 60999)


@dataclass
class Listener:
    proc: str | None            # process name; None when the app is hidden (root)
    pid: int | None
    port: int
    scope: str                  # "pc": only this computer; "net": other devices can try
    protos: set[str] = field(default_factory=set)
    addrs: list[str] = field(default_factory=list)
    app: object = None          # filled in by the monitor (appnames.AppName)

    @property
    def key(self) -> tuple:
        return (self.proc, self.port, self.scope)

    @property
    def proto_text(self) -> str:
        return " + ".join(p.upper() for p in sorted(self.protos, key=lambda p: (p != "tcp", p)))

    @property
    def addr_text(self) -> str:
        """'127.0.0.1, ::1', or 'all (0.0.0.0, ::)' for a port open on every address."""
        wild = [a for a in self.addrs if a in WILDCARDS and a != "*"]
        if any(a in WILDCARDS for a in self.addrs):
            return f"all ({', '.join(wild)})" if wild else "all"
        return ", ".join(self.addrs)


def port_range(path: str = "/proc/sys/net/ipv4/ip_local_port_range") -> tuple[int, int]:
    """The ports the system hands out for short-lived client sockets."""
    try:
        with open(path, encoding="ascii") as f:
            low, high = (int(x) for x in f.read().split()[:2])
        return low, high
    except (OSError, ValueError):
        return DEFAULT_PORT_RANGE


def reach(ip: str) -> str:
    """'pc' when only this computer can connect, 'net' when other devices can try."""
    if ip in WILDCARDS:
        return "net"
    return "pc" if scope_of(ip) == "pc" else "net"


def listeners(socks: list[Sock], known: set[int], ports: tuple[int, int] = DEFAULT_PORT_RANGE) -> list[Listener]:
    found: dict[tuple, Listener] = {}
    for sock in socks:
        if not ((sock.proto == "tcp" and sock.state == "LISTEN") or (sock.proto == "udp" and sock.state == "UNCONN")):
            continue
        # A UDP socket on a port from the short-lived range is an app's reply socket
        # (a DNS lookup, a QUIC connection), not a service waiting for others.
        if sock.proto == "udp" and ports[0] <= sock.local_port <= ports[1] and sock.local_port not in known:
            continue
        proc = pick_proc(sock.procs)
        item = Listener(proc=proc.name if proc else None, pid=proc.pid if proc else None,
                        port=sock.local_port, scope=reach(sock.local_ip))
        item = found.setdefault(item.key, item)
        item.protos.add(sock.proto)
        if sock.local_ip not in item.addrs:
            item.addrs.append(sock.local_ip)
    return sorted(found.values(), key=lambda i: (i.scope != "net", i.proc is None, (i.proc or "").lower(), i.port))
