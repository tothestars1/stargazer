"""The reader: once a second, in a background thread, it asks `ss` for the sockets, works out
speeds and closed connections, adds names, countries and hostnames, and hands the result to
the window as a Snapshot. The window's thread never waits for the network or for `ss`.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field

from . import listening as listening_mod
from . import services
from .appnames import AppName, Namer
from .connections import Conn, Tracker, listening_set
from .netspeed import NetSpeed, Speed
from .sockets import ALL_ARGS, SsError, run_ss

log = logging.getLogger(__name__)

TICK = 1.0


@dataclass
class ConnRow:
    """One open or just-closed connection, ready to show."""
    key: tuple
    app: AppName
    proto: str
    state: str
    direction: str
    scope: str
    peer_ip: str
    port: int
    service: str
    host: str | None
    host_pending: bool
    country: str | None
    first_seen: float
    early: bool
    rx: int | None
    tx: int | None
    rx_rate: float | None
    tx_rate: float | None
    closed: float | None = None


@dataclass
class ListenRow:
    key: tuple
    app: AppName
    port: int
    protos: str
    addrs: str
    scope: str          # "net": other devices can try to connect; "pc": only this computer
    purpose: str


@dataclass
class Snapshot:
    when: float
    active: list[ConnRow] = field(default_factory=list)
    closed: list[ConnRow] = field(default_factory=list)
    listening: list[ListenRow] | None = None    # None when the read failed: keep the last list
    speed: Speed = field(default_factory=Speed)
    error: str | None = None


class Monitor:
    def __init__(self, post, namer: Namer, resolver, geo=None, netspeed: NetSpeed | None = None,
                 runner=run_ss, clock=time.time, port_range=None):
        self.post = post                    # called from the reader thread with each Snapshot
        self.namer = namer
        self.resolver = resolver
        self.geo = geo                      # set later, once the country index has loaded
        self.netspeed = netspeed or NetSpeed()
        self.runner = runner
        self.clock = clock
        self.tracker = Tracker()
        self.known_ports = services.known_ports()
        self.port_range = port_range or listening_mod.port_range()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is None:
            self._stop.clear()
            self._thread = threading.Thread(target=self._loop, name="stargazer-reader", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=3)
            self._thread = None

    def _loop(self) -> None:
        next_tick = time.monotonic()
        while not self._stop.is_set():
            try:
                snapshot = self.read()
            except Exception as e:      # keep running; the window shows the problem
                log.exception("reading the network failed")
                snapshot = Snapshot(when=self.clock(), error=str(e) or e.__class__.__name__)
            if not self._stop.is_set():
                self.post(snapshot)
            next_tick += TICK
            delay = next_tick - time.monotonic()
            if delay < 0:               # running late (suspend, busy PC): don't try to catch up
                next_tick, delay = time.monotonic(), 0
            self._stop.wait(delay)

    def read(self) -> Snapshot:
        now = self.clock()
        snapshot = Snapshot(when=now)
        try:
            socks = self.runner(ALL_ARGS)
        except SsError as e:
            snapshot.error = str(e)
            snapshot.speed = self.netspeed.sample(now)
            return snapshot
        listen_socks = [s for s in socks if s.state in ("LISTEN", "UNCONN")]
        listening = listening_set(listen_socks)
        snapshot.listening = [self._listen_row(item) for item in
                              listening_mod.listeners(listen_socks, self.known_ports, self.port_range)]
        active, closed = self.tracker.update(socks, now, listening)
        snapshot.active = [self._conn_row(conn) for conn in active]
        snapshot.closed = [self._conn_row(conn, closed=now) for conn in closed]
        snapshot.speed = self.netspeed.sample(now)
        return snapshot

    def _conn_row(self, conn: Conn, closed: float | None = None) -> ConnRow:
        # Name the app once; a connection first seen without its app gets named when ss finds it.
        if conn.app is None or (conn.app.system and conn.pid is not None):
            conn.app = self.namer.name_for(conn.pid, conn.proc)
        country = None
        geo = self.geo
        if conn.scope == "internet" and geo is not None:
            country = geo.lookup(conn.peer_ip)
        if conn.scope == "pc":
            host, pending = "localhost", False
        else:
            host = self.resolver.get(conn.peer_ip)
            pending = host is None and self.resolver.is_pending(conn.peer_ip)
        return ConnRow(key=conn.key, app=conn.app, proto=conn.proto, state=conn.state,
                       direction=conn.direction, scope=conn.scope, peer_ip=conn.peer_ip, port=conn.port,
                       service=services.service_name(conn.proto, conn.port), host=host,
                       host_pending=pending, country=country, first_seen=conn.first_seen,
                       early=conn.early, rx=conn.rx, tx=conn.tx, rx_rate=conn.rx_rate,
                       tx_rate=conn.tx_rate, closed=closed)

    def _listen_row(self, item: listening_mod.Listener) -> ListenRow:
        app = self.namer.name_for(item.pid, item.proc)
        proto = "tcp" if "tcp" in item.protos else "udp"
        return ListenRow(key=(app.name, item.port, item.scope), app=app, port=item.port,
                         protos=item.proto_text, addrs=item.addr_text, scope=item.scope,
                         purpose=services.purpose(proto, item.port))
