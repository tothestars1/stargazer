import threading
import unittest

from stargazer import geo
from stargazer.appnames import SYSTEM, AppName
from stargazer.monitor import Monitor
from stargazer.netspeed import Speed
from stargazer.sockets import SsError, parse

from .fixtures import SS_ALL
from .test_geo import CSV


class FakeNamer:
    def name_for(self, pid, comm):
        return SYSTEM if pid is None else AppName(comm.title())


class FakeResolver:
    def get(self, ip):
        return {"203.0.113.10": "example.org"}.get(ip)

    def is_pending(self, ip):
        return ip == "198.51.100.7"


class FakeSpeed:
    def sample(self, now):
        return Speed(rx_rate=1.0)


class MonitorTests(unittest.TestCase):
    def make(self, texts):
        clock = iter(range(100, 200))
        texts = iter(texts)

        def runner(args):
            text = next(texts)
            if isinstance(text, Exception):
                raise text
            return parse(text)

        return Monitor(post=None, namer=FakeNamer(), resolver=FakeResolver(), geo=geo.build(CSV.splitlines()),
                       netspeed=FakeSpeed(), runner=runner, clock=lambda: float(next(clock)),
                       port_range=(32768, 60999))

    def test_snapshot_contents(self):
        m = self.make([SS_ALL])
        snap = m.read()
        self.assertIsNone(snap.error)
        rows = {(r.proto, r.peer_ip, r.port): r for r in snap.active}
        firefox = rows[("tcp", "203.0.113.10", 443)]
        self.assertEqual((firefox.app.name, firefox.country, firefox.host, firefox.service), ("Firefox", "FR", "example.org", "HTTPS"))
        discord = rows[("udp", "198.51.100.7", 443)]
        self.assertEqual((discord.country, discord.host, discord.host_pending, discord.service), ("DE", None, True, "QUIC"))
        self.assertIsNone(discord.rx_rate)
        dhcp = rows[("udp", "192.168.1.1", 67)]
        self.assertEqual((dhcp.app, dhcp.country, dhcp.host_pending), (SYSTEM, None, False))
        local = rows[("tcp", "127.0.0.1", 5679)]
        self.assertEqual(local.host, "localhost")
        self.assertEqual(snap.speed.rx_rate, 1.0)
        self.assertEqual(len(snap.listening), 10)
        spotify = next(r for r in snap.listening if r.port == 57621)
        self.assertEqual((spotify.app.name, spotify.protos, spotify.scope), ("Spotify", "TCP + UDP", "net"))
        self.assertIn("Spotify Connect", spotify.purpose)

    def test_closed_rows(self):
        first = SS_ALL
        second = "\n".join(line for line in SS_ALL.splitlines() if "firefox" not in line)
        m = self.make([first, second])
        m.read()
        snap = m.read()
        self.assertEqual([(r.app.name, r.peer_ip, r.closed) for r in snap.closed], [("Firefox", "203.0.113.10", 101.0)])
        self.assertTrue(snap.closed[0].early)

    def test_ss_failure(self):
        m = self.make([SsError("ss is missing")])
        snap = m.read()
        self.assertEqual(snap.error, "ss is missing")
        self.assertIsNone(snap.listening)
        self.assertEqual(snap.active, [])

    def test_thread_posts_and_stops(self):
        posted = threading.Event()
        m = self.make([SS_ALL] * 50)
        m.post = lambda snap: posted.set()
        m.start()
        try:
            self.assertTrue(posted.wait(3))
        finally:
            m.stop()
        self.assertIsNone(m._thread)
