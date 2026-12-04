"""How numbers and times are written in the window."""
from __future__ import annotations

import datetime
import time


def _scaled(value: float, units: list[str]) -> str:
    for unit in units[:-1]:
        if value < 1000:
            return f"{value:.0f} {unit}" if unit == units[0] or value >= 10 else f"{value:.1f} {unit}"
        value /= 1000
    return f"{value:.1f} {units[-1]}" if value < 10 else f"{value:.0f} {units[-1]}"


def rate(bytes_per_second: float | None) -> str:
    """4.1 MB/s, 38 KB/s, 0 B/s; "—" when unknown (UDP)."""
    if bytes_per_second is None:
        return "—"
    return _scaled(max(0.0, bytes_per_second), ["B/s", "KB/s", "MB/s", "GB/s"])


def size(n: int | None) -> str:
    """8.4 GB, 640 KB, 90 B; "—" when unknown (UDP)."""
    if n is None:
        return "—"
    return _scaled(max(0, n), ["B", "KB", "MB", "GB", "TB"])


def duration(seconds: float) -> str:
    """40 s, 5 min, 1 h 15 min, 2 d 3 h."""
    seconds = max(0, int(round(seconds)))
    if seconds < 60:
        return f"{seconds} s"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} min"
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return f"{hours} h {minutes} min" if minutes else f"{hours} h"
    days, hours = divmod(hours, 24)
    return f"{days} d {hours} h" if hours else f"{days} d"


def ago(seconds: float) -> str:
    return "just now" if seconds < 10 else duration(seconds)


def clock(ts: float) -> str:
    return time.strftime("%H:%M", time.localtime(ts))


def day_key(ts: float) -> datetime.date:
    return datetime.date.fromtimestamp(ts)


def day_label(day: datetime.date, today: datetime.date) -> str:
    """Today, Yesterday, or 'Tuesday 2 December'."""
    if day == today:
        return "Today"
    if day == today - datetime.timedelta(days=1):
        return "Yesterday"
    return f"{day:%A} {day.day} {day:%B}"


def span(start: float, end: float, now: float) -> str:
    """'00:55 – 17:00', with the weekday on a time from an earlier day."""
    def part(ts):
        if day_key(ts) == day_key(end):
            return clock(ts)
        return f"{datetime.date.fromtimestamp(ts):%a} {clock(ts)}"
    return f"{part(start)} – {part(end)}"
