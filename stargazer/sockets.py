"""Read the system's sockets with `ss` (from iproute2) and parse its one-line output.

This all works as a normal user: `ss` lists every socket on the system, and the app behind a
socket for the user's own processes. Sockets of root's processes come without an app, and the
window shows those as "system".

One line of `ss -H -O -n -p -i -t -u` looks like this (TCP info at the end only for TCP):

    tcp ESTAB 0 0 192.168.1.5:53772 140.82.121.4:443 users:(("firefox",pid=4242,fd=115)) cubic ...
        bytes_sent:452 bytes_acked:453 bytes_received:5121 ...
"""
from __future__ import annotations

import ipaddress
import os
import re
import subprocess
from dataclasses import dataclass, field

SS = "ss"
# Every TCP and UDP socket (connected and listening), with apps and TCP byte counters, one per
# line. One read costs about 50 ms, nearly all of it for finding the apps (-p), so the monitor
# reads once a second and takes both the connections and the listening ports from it.
ALL_ARGS = ("-H", "-O", "-n", "-p", "-i", "-a", "-t", "-u")
WILDCARDS = frozenset({"0.0.0.0", "::", "*"})
# Addresses that stay inside your home network: private ranges, link-local, carrier NAT
# (also used by Tailscale), multicast and broadcast for finding devices.
LAN_NETWORKS = tuple(ipaddress.ip_network(n) for n in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "100.64.0.0/10",
    "224.0.0.0/4", "255.255.255.255/32", "fc00::/7", "fe80::/10", "ff00::/8"))

# The app list ends with "))". App names can contain spaces ("n8n task-runner"), so these are
# matched with patterns instead of splitting the line on spaces.
_USERS = re.compile(r'users:\(\((.*?)\)\)(?=\s|$)')
_PROC = re.compile(r'"((?:[^"\\]|\\.)*)",pid=(\d+),fd=\d+')
_COUNTER = re.compile(r'\b(bytes_sent|bytes_acked|bytes_received):(\d+)')


class SsError(RuntimeError):
    """`ss` is missing or failed."""


@dataclass(frozen=True)
class Proc:
    name: str   # the kernel's process name (comm), at most 15 characters
    pid: int


@dataclass
class Sock:
    proto: str                  # "tcp" or "udp"
    state: str                  # ESTAB, SYN-SENT, TIME-WAIT, LISTEN, UNCONN, ...
    local_ip: str
    local_port: int
    peer_ip: str                # "" when the peer is a wildcard (not connected)
    peer_port: int              # 0 when the peer is a wildcard
    procs: list[Proc] = field(default_factory=list)
    rx: int | None = None       # bytes received over the connection's life (TCP only)
    tx: int | None = None       # bytes sent over the connection's life (TCP only)


def normalize_ip(host: str) -> str:
    """'::ffff:1.2.3.4' (IPv4 seen through an IPv6 socket) becomes '1.2.3.4'; others stay."""
    if host in WILDCARDS or ":" not in host:
        return host
    try:
        mapped = ipaddress.IPv6Address(host).ipv4_mapped
    except ValueError:
        return host
    return str(mapped) if mapped else host


def split_endpoint(text: str) -> tuple[str, int]:
    """'1.2.3.4:443', '[2001:db8::1]:443', '127.0.0.53%lo:53', '[fe80::1]%wlp1s0:546', '*:*'."""
    host, _, port = text.rpartition(":")
    if "%" in host:                 # interface scope, written after the address
        host = host.split("%", 1)[0]
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    try:
        number = int(port)
    except ValueError:              # "*" for a wildcard port
        number = 0
    return normalize_ip(host), number


def pick_proc(procs: list[Proc]) -> Proc | None:
    """The app to show for a socket several processes share. Under Wine, the wineserver
    holds every Windows program's sockets too, so the program itself is the better name."""
    for proc in procs:
        if proc.name != "wineserver":
            return proc
    return procs[0] if procs else None


def parse_line(line: str) -> Sock | None:
    parts = line.split()
    if len(parts) < 6 or parts[0] not in ("tcp", "udp"):
        return None
    proto, state = parts[0], parts[1]
    local_ip, local_port = split_endpoint(parts[4])
    peer_ip, peer_port = split_endpoint(parts[5])
    if peer_ip in WILDCARDS:
        peer_ip, peer_port = "", 0
    procs: list[Proc] = []
    users = _USERS.search(line)
    if users:
        procs = [Proc(name=name, pid=int(pid)) for name, pid in _PROC.findall(users.group(1))]
    rx = tx = None
    if proto == "tcp" and state != "LISTEN":
        counters = {key: int(value) for key, value in _COUNTER.findall(line)}
        # ss leaves a counter out while it is still zero.
        rx = counters.get("bytes_received", 0)
        tx = counters.get("bytes_sent", counters.get("bytes_acked", 0))
    return Sock(proto, state, local_ip, local_port, peer_ip, peer_port, procs, rx, tx)


def parse(text: str) -> list[Sock]:
    return [sock for sock in map(parse_line, text.splitlines()) if sock is not None]


def run_ss(args, runner=subprocess.run) -> list[Sock]:
    """Run ss with a fixed argument list (never through a shell) and parse what it prints."""
    env = dict(os.environ, LC_ALL="C")
    try:
        result = runner([SS, *args], capture_output=True, text=True, timeout=10, env=env, check=False)
    except FileNotFoundError as e:
        raise SsError("The ss command is missing. It comes with the iproute2 package.") from e
    except subprocess.TimeoutExpired as e:
        raise SsError("ss took too long to answer.") from e
    if result.returncode != 0:
        raise SsError((result.stderr or "").strip() or f"ss stopped with code {result.returncode}.")
    return parse(result.stdout)


def scope_of(ip: str) -> str:
    """'pc' for this computer, 'lan' for the local network, 'internet' for the rest."""
    if ip in WILDCARDS:
        return "pc"
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return "internet"
    if address.is_loopback or address.is_unspecified:
        return "pc"
    if any(address in network for network in LAN_NETWORKS):
        return "lan"
    return "internet"
