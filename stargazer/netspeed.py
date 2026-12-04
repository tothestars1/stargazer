"""Download and upload speed of the whole PC, from the kernel's per-interface counters.

Only real network hardware counts (Wi-Fi, Ethernet, USB tethering): loopback, Docker bridges
and VPN tunnels are left out, because their traffic also passes through the real hardware
and would be counted twice.
"""
from __future__ import annotations

import os
from collections import deque
from dataclasses import dataclass, field

HISTORY = 60    # samples kept for the little graphs, one per second


@dataclass
class Speed:
    rx_rate: float = 0.0        # bytes per second, down
    tx_rate: float = 0.0        # bytes per second, up
    rx_total: int = 0           # bytes since Stargazer started
    tx_total: int = 0
    history: list = field(default_factory=list)   # [(rx_rate, tx_rate)], oldest first


def parse_dev(text: str) -> dict[str, tuple[int, int]]:
    """/proc/net/dev -> {interface: (bytes received, bytes sent)}"""
    counters = {}
    for line in text.splitlines()[2:]:
        if ":" not in line:
            continue
        name, data = line.split(":", 1)
        fields = data.split()
        if len(fields) >= 9:
            counters[name.strip()] = (int(fields[0]), int(fields[8]))
    return counters


class NetSpeed:
    def __init__(self, dev_path: str = "/proc/net/dev", sys_net: str = "/sys/class/net"):
        self.dev_path = dev_path
        self.sys_net = sys_net
        self._last: dict[str, tuple[int, int]] | None = None
        self._last_time = 0.0
        self._history: deque = deque(maxlen=HISTORY)
        self.speed = Speed()

    def is_hardware(self, name: str) -> bool:
        return os.path.exists(os.path.join(self.sys_net, name, "device"))

    def sample(self, now: float) -> Speed:
        try:
            with open(self.dev_path, encoding="ascii") as f:
                counters = {k: v for k, v in parse_dev(f.read()).items() if self.is_hardware(k)}
        except OSError:
            counters = {}
        rx = tx = 0
        if self._last is not None:
            for name, (r, t) in counters.items():
                old = self._last.get(name)
                if old is not None:     # a new or reset interface counts from its next sample
                    rx += max(0, r - old[0])
                    tx += max(0, t - old[1])
        gap = now - self._last_time
        speed = self.speed
        if self._last is not None and 0 < gap <= 30:
            speed.rx_rate, speed.tx_rate = rx / gap, tx / gap
        else:
            speed.rx_rate = speed.tx_rate = 0.0
        speed.rx_total += rx
        speed.tx_total += tx
        self._history.append((speed.rx_rate, speed.tx_rate))
        speed.history = list(self._history)
        self._last, self._last_time = counters, now
        return Speed(speed.rx_rate, speed.tx_rate, speed.rx_total, speed.tx_total, list(speed.history))
