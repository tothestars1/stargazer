import os
import tempfile
import unittest

from stargazer.history import KEEP, Entry, History


def entry(closed, app="Firefox", **kw):
    values = dict(app=app, desktop_id=None, system=False, proto="tcp", direction="out", scope="internet",
                  peer_ip="203.0.113.10", port=443, host="example.org", country="FR",
                  opened=closed - 60, early=False, closed=closed, rx=1000, tx=100)
    values.update(kw)
    return Entry(**values)


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "data", "history.db")
        self.h = History(self.path)

    def tearDown(self):
        self.h.close()
        self.tmp.cleanup()

    def test_add_and_load_newest_first(self):
        self.h.start_session(1000.0)
        self.h.add([entry(1100.0), entry(1200.0, app="Steam", proto="udp", rx=None, tx=None, early=True)])
        rows = self.h.load(0)
        self.assertEqual([r.app for r in rows], ["Steam", "Firefox"])
        self.assertTrue(rows[0].early)
        self.assertIsNone(rows[0].rx)
        self.assertIsInstance(rows[1].id, int)
        self.assertEqual([r.app for r in self.h.load(1150.0)], ["Steam"])
        self.assertEqual([r.app for r in self.h.load(0, limit=1)], ["Steam"])
        self.assertEqual(oct(os.stat(os.path.dirname(self.path)).st_mode & 0o777), "0o700")

    def test_gaps_between_runs(self):
        self.h.start_session(1000.0)
        self.h.touch(2000.0)
        self.h.end_session(2000.0)
        self.h.start_session(2030.0)        # a 30 s break: no marker
        self.h.end_session(3000.0)
        self.h.start_session(9000.0)
        markers = self.h.markers(0, 9500.0)
        self.assertEqual([(m.kind, m.start, m.end) for m in markers], [("closed", 3000.0, 9000.0)])

    def test_crash_leaves_last_touch_as_end(self):
        self.h.start_session(1000.0)
        self.h.touch(1600.0)
        self.h.pause(1500.0)
        self.h.close()
        self.h = History(self.path)          # Stargazer was killed: no end_session
        self.h.start_session(5000.0)
        markers = sorted((m.kind, m.start, m.end) for m in self.h.markers(0, 5000.0))
        self.assertEqual(markers, [("closed", 1600.0, 5000.0), ("paused", 1500.0, 1600.0)])

    def test_pause_and_resume(self):
        self.h.start_session(1000.0)
        self.h.pause(1100.0)
        self.h.pause(1150.0)                 # already paused: no second marker
        self.assertEqual([(m.kind, m.end) for m in self.h.markers(0, 1200.0)], [("paused", None)])
        self.h.resume(1300.0)
        self.assertEqual([(m.start, m.end) for m in self.h.markers(0, 1400.0)], [(1100.0, 1300.0)])
        self.assertEqual(self.h.markers(1350.0, 1400.0), [])

    def test_prune_keeps_five_days(self):
        now = 10 * 86400.0
        self.h.start_session(now - KEEP - 500)
        self.h.end_session(now - KEEP - 400)
        self.h.start_session(now)
        self.h.add([entry(now - KEEP - 10), entry(now - KEEP + 10)])
        self.h.prune(now)
        self.assertEqual(len(self.h.load(0)), 1)
        self.assertEqual(self.h.markers(0, now), [])

    def test_clear(self):
        self.h.start_session(1000.0)
        self.h.add([entry(1100.0)])
        self.h.pause(1200.0)
        self.h.clear(1300.0)
        self.assertEqual(self.h.load(0), [])
        self.assertEqual([(m.kind, m.start, m.end) for m in self.h.markers(0, 1400.0)], [("paused", 1300.0, None)])
