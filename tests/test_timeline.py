import datetime
import unittest

from stargazer import timeline
from stargazer.history import Entry, Marker
from stargazer.timeline import DayRow, GapRow


def at(day, hour, minute=0):
    return datetime.datetime(2026, 12, day, hour, minute).timestamp()


def entry(closed, app="Firefox", **kw):
    values = dict(app=app, desktop_id=None, system=False, proto="tcp", direction="out", scope="internet",
                  peer_ip="203.0.113.10", port=443, host="example.org", country="FR", opened=closed - 300,
                  early=False, closed=closed, rx=10, tx=5)
    values.update(kw)
    return Entry(**values)


class BuildTests(unittest.TestCase):
    def test_days_and_gaps(self):
        now = at(4, 21, 5)
        entries = [entry(at(4, 21, 3)), entry(at(4, 20, 44), app="Steam"), entry(at(4, 17, 1), app="system"),
                   entry(at(3, 23, 0), app="Discord")]
        markers = [Marker("closed", at(4, 0, 55), at(4, 17, 0)), Marker("paused", at(4, 19, 0), at(4, 19, 30))]
        rows = timeline.build(entries, markers, now)
        shape = [(type(r).__name__, getattr(r, "label", None) or getattr(r, "text", None) or r.app) for r in rows]
        self.assertEqual(shape, [
            ("DayRow", "Today"),
            ("Entry", "Firefox"),
            ("Entry", "Steam"),
            ("GapRow", "Recording paused · 19:00 – 19:30"),
            ("Entry", "system"),
            ("GapRow", "Stargazer was closed · 00:55 – 17:00"),
            ("DayRow", "Yesterday"),
            ("Entry", "Discord"),
        ])
        self.assertEqual(rows[0].count_text, "3 connections")
        self.assertEqual(rows[6].count_text, "1 connection")

    def test_gap_across_midnight_and_ongoing_pause(self):
        now = at(4, 12)
        rows = timeline.build([], [Marker("closed", at(3, 23, 50), at(4, 0, 10)), Marker("paused", at(4, 11, 0), None)], now)
        self.assertIsInstance(rows[0], DayRow)
        self.assertEqual(rows[0].count_text, "no connections")
        self.assertEqual([r.text for r in rows if isinstance(r, GapRow)],
                         ["Recording paused · since 11:00", "Stargazer was closed · Thu 23:50 – 00:10"])
        short = Marker("paused", at(4, 11, 0) + 5, at(4, 11, 0) + 40)
        self.assertEqual(timeline.gap_text(short, now), "Recording paused · 11:00")

    def test_ranges(self):
        now = at(4, 12, 30)
        self.assertEqual(timeline.range_start("hour", now, 5 * 86400), now - 3600)
        self.assertEqual(timeline.range_start("today", now, 5 * 86400), at(4, 0))
        self.assertEqual(timeline.range_start("all", now, 5 * 86400), now - 5 * 86400)

    def test_matches(self):
        names = {"FR": "France"}
        e = entry(at(4, 12))
        self.assertTrue(timeline.matches(e, "france", False, None, names))
        self.assertTrue(timeline.matches(e, "https", False, None, names))
        self.assertFalse(timeline.matches(e, "steam", False, None, names))
        self.assertFalse(timeline.matches(e, "", False, "Steam", names))
        self.assertFalse(timeline.matches(entry(at(4, 12), scope="lan"), "", True, None, names))
        self.assertTrue(timeline.matches(entry(at(4, 12), scope="lan"), "your network", False, None, names))

    def test_texts(self):
        e = entry(at(4, 21, 3), opened=at(4, 20, 58))
        self.assertEqual(timeline.open_text(e), "20:58 – 21:03")
        self.assertEqual(timeline.duration_text(e), "5 min")
        self.assertEqual(timeline.duration_text(entry(at(4, 21), opened=at(4, 20), early=True)), "1 h+")
