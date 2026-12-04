"""Hostnames for IP addresses, by reverse lookup in a few background threads.

A lookup asks the DNS server which name belongs to an address. It can take a few seconds or
find nothing, so it never runs on the window's thread: the first ask returns None and starts
a lookup, and later asks get the answer from memory. Big cloud providers often answer with a
generic name like "ec2-3-120-54-12.eu-central-1.compute.amazonaws.com".
"""
from __future__ import annotations

import ipaddress
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor

RETRY_AFTER = 600.0     # seconds before trying again an address that had no name
MAX_PENDING = 256
MAX_CACHE = 20_000


def clean(name: str | None, ip: str) -> str | None:
    """Only printable text, no trailing dot, and nothing that just repeats the address."""
    if not name:
        return None
    name = "".join(ch for ch in name if ch.isprintable() and not ch.isspace()).rstrip(".")[:253]
    if not name or name == ip:
        return None
    if name == "_gateway":          # systemd-resolved's own name for the default gateway
        return "your router"
    return name


class Resolver:
    def __init__(self, workers: int = 4, lookup=socket.gethostbyaddr, clock=time.monotonic):
        self._lookup = lookup
        self._clock = clock
        self._cache: dict[str, tuple[str | None, float]] = {}
        self._pending: set[str] = set()
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="stargazer-dns")
        self._closed = False

    def get(self, ip: str) -> str | None:
        """The name if known; otherwise None, and a lookup starts in the background."""
        try:
            address = ipaddress.ip_address(ip)
        except ValueError:
            return None
        if address.is_loopback:
            return "localhost"
        if address.is_unspecified or address.is_multicast:
            return None
        now = self._clock()
        with self._lock:
            hit = self._cache.get(ip)
            if hit and (hit[0] or now - hit[1] < RETRY_AFTER):
                return hit[0]
            if self._closed or ip in self._pending or len(self._pending) >= MAX_PENDING:
                return hit[0] if hit else None
            self._pending.add(ip)
        try:
            self._pool.submit(self._work, ip)
        except RuntimeError:            # shutting down
            with self._lock:
                self._pending.discard(ip)
        return hit[0] if hit else None

    def is_pending(self, ip: str) -> bool:
        """True while a lookup for this address is still running."""
        with self._lock:
            return ip in self._pending

    def _work(self, ip: str) -> None:
        try:
            name = clean(self._lookup(ip)[0], ip)
        except (OSError, UnicodeError, ValueError):
            name = None
        with self._lock:
            if len(self._cache) > MAX_CACHE:
                self._cache.clear()
            self._cache[ip] = (name, self._clock())
            self._pending.discard(ip)

    def close(self) -> None:
        with self._lock:
            self._closed = True
        self._pool.shutdown(wait=False, cancel_futures=True)
