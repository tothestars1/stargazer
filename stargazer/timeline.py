"""The Recent list as rows: day headers, notes where the record has a gap, and connections.

Kept apart from the window so it can be tested without a screen.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import datetime

from . import fmt, services
from .history import Entry, Marker


@dataclass
class DayRow:
    day: datetime.date
    label: str
    count: int

    @property
    def count_text(self) -> str:
        if self.count == 0:
            return "no connections"
        return f"{self.count} connection{'' if self.count == 1 else 's'}"


@dataclass
class GapRow:
    kind: str           # "closed" or "paused"
    text: str
    start: float = 0.0


def gap_text(marker: Marker, now: float) -> str:
    if marker.kind == "paused":
        if marker.end is None:
            return f"Recording paused · since {fmt.clock(marker.start)}"
        return f"Recording paused · {_gap_span(marker.start, marker.end, now)}"
    return f"Stargazer was closed · {_gap_span(marker.start, marker.end, now)}"


def _gap_span(start: float, end: float, now: float) -> str:
    """'19:00 – 19:30', or just '19:00' for a gap that began and ended within that minute."""
    if fmt.day_key(start) == fmt.day_key(end) and fmt.clock(start) == fmt.clock(end):
        return fmt.clock(start)
    return fmt.span(start, end, now)


def build(entries: list[Entry], markers: list[Marker], now: float, group=None) -> list:
    """Newest first. Each day starts with its header; a gap note sits where recording resumed.

    group(entries, where), if given, turns the connections between two notes (or day starts)
    into rows (one per app); where tells those stretches apart and stays the same as rows come.
    """
    events = [(e.closed, 1, e) for e in entries]
    events += [(m.end if m.end is not None else now, 2, m) for m in markers]
    events.sort(key=lambda event: (event[0], event[1]), reverse=True)
    counts = Counter(fmt.day_key(e.closed) for e in entries)
    today = fmt.day_key(now)
    rows: list = []
    stretch: list = []
    current = None

    def flush(below: float) -> None:
        if stretch:
            rows.extend(group(list(stretch), (current.toordinal(), below)) if group else stretch)
            stretch.clear()

    for when, _, thing in events:
        day = fmt.day_key(when)
        if day != current:
            flush(0.0)
            current = day
            rows.append(DayRow(day, fmt.day_label(day, today), counts.get(day, 0)))
        if isinstance(thing, Marker):
            flush(thing.start)
            rows.append(GapRow(thing.kind, gap_text(thing, now), thing.start))
        else:
            stretch.append(thing)
    flush(0.0)
    return rows


def range_start(choice: str, now: float, keep: float) -> float:
    """'hour', 'today' or 'all' (the 5 days Recent keeps)."""
    if choice == "hour":
        return now - 3600
    if choice == "today":
        midnight = datetime.datetime.combine(fmt.day_key(now), datetime.time())
        return midnight.timestamp()
    return now - keep


def matches(entry: Entry, search: str, hide_local: bool, app: str | None, names: dict[str, str]) -> bool:
    if hide_local and entry.scope != "internet":
        return False
    if app is not None and entry.app != app:
        return False
    if search:
        country = names.get(entry.country or "", "")
        place = {"lan": "your network lan", "pc": "this pc"}.get(entry.scope, "")
        text = " ".join((entry.app, entry.host or "", entry.peer_ip, entry.country or "", country, place,
                         str(entry.port), services.service_name(entry.proto, entry.port))).lower()
        return search in text
    return True


def open_text(entry: Entry) -> str:
    return f"{fmt.clock(entry.opened)} – {fmt.clock(entry.closed)}"


def duration_text(entry: Entry) -> str:
    text = fmt.duration(entry.closed - entry.opened)
    return text + "+" if entry.early else text
