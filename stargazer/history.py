"""Recent: closed connections, kept for 5 days in a small SQLite file.

Next to the connections it remembers when Stargazer ran (sessions) and when recording was
paused, so the Recent tab can show where its list has gaps instead of hiding them.
Everything here runs on the window's thread; it only writes a few rows a second at most.
"""
from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass

KEEP = 5 * 24 * 3600
MIN_GAP = 60.0          # shorter breaks between two runs aren't worth a marker
SCHEMA = """
CREATE TABLE IF NOT EXISTS closed(
    id INTEGER PRIMARY KEY,
    app TEXT NOT NULL, desktop_id TEXT, system INTEGER NOT NULL DEFAULT 0,
    proto TEXT NOT NULL, direction TEXT NOT NULL, scope TEXT NOT NULL,
    peer_ip TEXT NOT NULL, port INTEGER NOT NULL,
    host TEXT, country TEXT,
    opened REAL NOT NULL, early INTEGER NOT NULL DEFAULT 0, closed REAL NOT NULL,
    rx INTEGER, tx INTEGER);
CREATE INDEX IF NOT EXISTS closed_time ON closed(closed);
CREATE TABLE IF NOT EXISTS sessions(id INTEGER PRIMARY KEY, start REAL NOT NULL, end REAL NOT NULL);
CREATE TABLE IF NOT EXISTS pauses(id INTEGER PRIMARY KEY, start REAL NOT NULL, end REAL);
"""
COLUMNS = ("app", "desktop_id", "system", "proto", "direction", "scope", "peer_ip", "port",
           "host", "country", "opened", "early", "closed", "rx", "tx")


@dataclass
class Entry:
    app: str
    desktop_id: str | None
    system: bool
    proto: str
    direction: str
    scope: str
    peer_ip: str
    port: int
    host: str | None
    country: str | None
    opened: float
    early: bool
    closed: float
    rx: int | None
    tx: int | None
    id: int | None = None


@dataclass
class Marker:
    kind: str           # "closed": Stargazer wasn't running; "paused": recording was off
    start: float
    end: float | None   # None: still paused right now


class History:
    def __init__(self, path: str):
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, mode=0o700, exist_ok=True)
        self.path = path
        self.db = sqlite3.connect(path)
        self.db.executescript(SCHEMA)
        self.db.commit()
        self.session_id: int | None = None

    def close(self) -> None:
        self.db.close()

    # Runs and pauses

    def start_session(self, now: float) -> None:
        last = self.db.execute("SELECT MAX(end) FROM sessions").fetchone()[0]
        # A pause still open from a run that ended without saying so ended with that run.
        self.db.execute("UPDATE pauses SET end = ? WHERE end IS NULL", (last if last else now,))
        cur = self.db.execute("INSERT INTO sessions(start, end) VALUES (?, ?)", (now, now))
        self.session_id = cur.lastrowid
        self.db.commit()

    def touch(self, now: float) -> None:
        """Mark the run as still going (called every minute), so a crash leaves a small gap."""
        if self.session_id is not None:
            self.db.execute("UPDATE sessions SET end = ? WHERE id = ?", (now, self.session_id))
            self.db.commit()

    def end_session(self, now: float) -> None:
        self.touch(now)
        self.db.execute("UPDATE pauses SET end = ? WHERE end IS NULL", (now,))
        self.db.commit()

    def pause(self, now: float) -> None:
        if not self.db.execute("SELECT 1 FROM pauses WHERE end IS NULL").fetchone():
            self.db.execute("INSERT INTO pauses(start, end) VALUES (?, NULL)", (now,))
            self.db.commit()

    def resume(self, now: float) -> None:
        self.db.execute("UPDATE pauses SET end = ? WHERE end IS NULL", (now,))
        self.db.commit()

    # Connections

    def add(self, entries: list[Entry]) -> None:
        if not entries:
            return
        rows = [tuple(int(v) if isinstance(v, bool) else v for v in (getattr(e, c) for c in COLUMNS)) for e in entries]
        cur = self.db.cursor()
        for entry, row in zip(entries, rows):
            cur.execute(f"INSERT INTO closed({', '.join(COLUMNS)}) VALUES ({', '.join('?' * len(COLUMNS))})", row)
            entry.id = cur.lastrowid
        self.db.commit()

    def load(self, since: float, limit: int = -1) -> list[Entry]:
        """Closed connections since a time, newest first (at most `limit`; -1: all)."""
        rows = self.db.execute(f"SELECT {', '.join(COLUMNS)}, id FROM closed WHERE closed >= ? "
                               "ORDER BY closed DESC, id DESC LIMIT ?", (since, limit)).fetchall()
        entries = []
        for row in rows:
            values = dict(zip(COLUMNS + ("id",), row))
            values["system"] = bool(values["system"])
            values["early"] = bool(values["early"])
            entries.append(Entry(**values))
        return entries

    def markers(self, since: float, now: float) -> list[Marker]:
        """Gaps in the list since a time: Stargazer closed, or recording paused."""
        found = []
        sessions = self.db.execute("SELECT start, end FROM sessions ORDER BY start").fetchall()
        for (_, end), (start, _) in zip(sessions, sessions[1:]):
            if start - end >= MIN_GAP and start >= since:
                found.append(Marker("closed", end, start))
        for start, end in self.db.execute("SELECT start, end FROM pauses ORDER BY start").fetchall():
            if end is None or end >= since:
                found.append(Marker("paused", start, end))
        return found

    def prune(self, now: float) -> None:
        cutoff = now - KEEP
        self.db.execute("DELETE FROM closed WHERE closed < ?", (cutoff,))
        self.db.execute("DELETE FROM sessions WHERE end < ? AND id IS NOT ?", (cutoff, self.session_id))
        self.db.execute("DELETE FROM pauses WHERE end IS NOT NULL AND end < ?", (cutoff,))
        self.db.commit()

    def clear(self, now: float) -> None:
        """Forget every closed connection and every past gap; the current run starts now."""
        self.db.execute("DELETE FROM closed")
        self.db.execute("DELETE FROM sessions WHERE id IS NOT ?", (self.session_id,))
        self.db.execute("UPDATE sessions SET start = ? WHERE id = ?", (now, self.session_id))
        self.db.execute("DELETE FROM pauses WHERE end IS NOT NULL")
        self.db.execute("UPDATE pauses SET start = ? WHERE end IS NULL", (now,))
        self.db.commit()
        self.db.execute("VACUUM")
