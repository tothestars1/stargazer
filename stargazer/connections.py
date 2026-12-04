"""Follow open connections from one `ss` read to the next.

Each read gives a list of sockets. Comparing it with the previous read tells us which
connections are new, which are gone (closed), and how many bytes moved in between (speed).
Linux counts bytes per connection only for TCP, so UDP connections have no speed.
"""
from __future__ import annotations

from dataclasses import dataclass

from .sockets import Sock, pick_proc, scope_of

# Connections in these states are shown. TIME-WAIT and the other closing states mean the
# app is done with the connection, so for us it has closed.
ACTIVE_STATES = frozenset({"ESTAB", "SYN-SENT", "SYN-RECV"})
MAX_GAP = 30.0  # seconds between reads; after a longer pause (suspend) speeds start fresh


@dataclass
class Conn:
    key: tuple
    proto: str
    state: str
    local_ip: str
    local_port: int
    peer_ip: str
    peer_port: int
    pid: int | None
    proc: str | None            # process name from ss; None when the app is hidden (root)
    first_seen: float
    early: bool                 # it was already open when Stargazer started
    direction: str              # "out" (this PC connected) or "in" (something connected to us)
    scope: str                  # "pc", "lan" or "internet"
    rx: int | None = None
    tx: int | None = None
    rx_rate: float | None = None
    tx_rate: float | None = None
    last_seen: float = 0.0
    app: object = None          # filled in by the monitor (appnames.AppName)

    @property
    def port(self) -> int:
        """The port that says what the connection is: the far end's for outgoing
        connections, our own (the service) for incoming ones."""
        return self.local_port if self.direction == "in" else self.peer_port


def listening_set(socks: list[Sock]) -> set[tuple[str, int]]:
    """(address, port) of every listening TCP socket; '*' stands for all addresses."""
    found = set()
    for sock in socks:
        if sock.proto == "tcp" and sock.state == "LISTEN":
            address = "*" if sock.local_ip in ("0.0.0.0", "::", "*") else sock.local_ip
            found.add((address, sock.local_port))
    return found


def is_incoming(sock: Sock, listening: set[tuple[str, int]]) -> bool:
    if sock.proto != "tcp":
        return False
    return (sock.local_ip, sock.local_port) in listening or ("*", sock.local_port) in listening


class Tracker:
    def __init__(self):
        self.live: dict[tuple, Conn] = {}
        self.started: float | None = None

    def update(self, socks: list[Sock], now: float, listening: set[tuple[str, int]]):
        """Returns (open connections, connections that closed since the last read)."""
        first_read = self.started is None
        if first_read:
            self.started = now
        seen: dict[tuple, Conn] = {}
        for sock in socks:
            if sock.state not in ACTIVE_STATES or not sock.peer_ip:
                continue
            key = (sock.proto, sock.local_ip, sock.local_port, sock.peer_ip, sock.peer_port)
            if key in seen:         # ss can list a socket twice while it changes state
                continue
            proc = pick_proc(sock.procs)
            conn = self.live.get(key)
            if conn is None:
                scope = "pc" if sock.peer_ip == sock.local_ip else scope_of(sock.peer_ip)
                conn = Conn(key=key, proto=sock.proto, state=sock.state, local_ip=sock.local_ip,
                            local_port=sock.local_port, peer_ip=sock.peer_ip, peer_port=sock.peer_port,
                            pid=proc.pid if proc else None, proc=proc.name if proc else None,
                            first_seen=now, early=first_read,
                            direction="in" if is_incoming(sock, listening) else "out", scope=scope,
                            rx_rate=0.0 if sock.rx is not None else None,
                            tx_rate=0.0 if sock.tx is not None else None)
            else:
                gap = now - conn.last_seen
                if sock.rx is not None and conn.rx is not None and 0 < gap <= MAX_GAP:
                    conn.rx_rate = max(0, sock.rx - conn.rx) / gap
                    conn.tx_rate = max(0, (sock.tx or 0) - (conn.tx or 0)) / gap
                elif sock.rx is not None:
                    conn.rx_rate = conn.tx_rate = 0.0
                if conn.pid is None and proc is not None:   # ss sometimes finds the app a moment later
                    conn.pid, conn.proc = proc.pid, proc.name
            conn.state = sock.state
            conn.rx, conn.tx = sock.rx, sock.tx
            conn.last_seen = now
            seen[key] = conn
        closed = [conn for key, conn in self.live.items() if key not in seen]
        self.live = seen
        return list(seen.values()), closed
