import unittest

from stargazer import listening, services
from stargazer.connections import Tracker, listening_set
from stargazer.sockets import Sock, parse, Proc

from .fixtures import SS_ALL


def tcp(local_port, peer, rx=0, tx=0, state="ESTAB", proc=("firefox", 4242), local="192.168.1.20", peer_port=443):
    procs = [Proc(*proc)] if proc else []
    return Sock("tcp", state, local, local_port, peer, peer_port, procs, rx, tx)


class TrackerTests(unittest.TestCase):
    def test_states_and_directions_from_fixture(self):
        socks = parse(SS_ALL)
        listen = listening_set(socks)
        self.assertIn(("*", 22), listen)
        self.assertIn(("127.0.0.1", 5679), listen)
        active, closed = Tracker().update(socks, 100.0, listen)
        self.assertEqual(closed, [])
        by_port = {(c.proto, c.local_port): c for c in active}
        # TIME-WAIT is closed; SYN-SENT counts as opening.
        self.assertNotIn(("tcp", 50000), by_port)
        self.assertIn(("tcp", 50002), by_port)
        # Not connected UDP sockets and listening ones are not connections.
        self.assertNotIn(("udp", 27036), by_port)
        ssh = by_port[("tcp", 22)]
        self.assertEqual((ssh.direction, ssh.port, ssh.peer_ip, ssh.scope), ("in", 22, "203.0.113.50", "internet"))
        runner_side = by_port[("tcp", 5679)]
        self.assertEqual((runner_side.direction, runner_side.scope, runner_side.port), ("in", "pc", 5679))
        client_side = by_port[("tcp", 45412)]
        self.assertEqual((client_side.direction, client_side.port), ("out", 5679))
        dhcp = by_port[("udp", 68)]
        self.assertEqual((dhcp.proc, dhcp.pid, dhcp.scope, dhcp.rx_rate), (None, None, "lan", None))
        wow = by_port[("tcp", 41000)]
        self.assertEqual(wow.proc, "WoW.exe")
        self.assertTrue(all(c.early for c in active))

    def test_speed_new_and_closed(self):
        t = Tracker()
        active, _ = t.update([tcp(1000, "203.0.113.10", rx=1000, tx=100)], 10.0, set())
        self.assertEqual(active[0].rx_rate, 0.0)
        self.assertTrue(active[0].early)
        active, closed = t.update([tcp(1000, "203.0.113.10", rx=5000, tx=300),
                                   tcp(1001, "203.0.113.11", rx=50)], 12.0, set())
        rates = {c.local_port: (c.rx_rate, c.tx_rate) for c in active}
        self.assertEqual(rates[1000], (2000.0, 100.0))
        self.assertEqual(rates[1001], (0.0, 0.0))
        newer = next(c for c in active if c.local_port == 1001)
        self.assertFalse(newer.early)
        self.assertEqual(newer.first_seen, 12.0)
        active, closed = t.update([tcp(1001, "203.0.113.11", rx=50)], 13.0, set())
        self.assertEqual([c.local_port for c in closed], [1000])
        self.assertEqual(closed[0].first_seen, 10.0)
        self.assertEqual(closed[0].rx, 5000)

    def test_counter_reset_and_long_gap(self):
        t = Tracker()
        t.update([tcp(1000, "203.0.113.10", rx=5000)], 0.0, set())
        active, _ = t.update([tcp(1000, "203.0.113.10", rx=100)], 1.0, set())
        self.assertEqual(active[0].rx_rate, 0.0)
        active, _ = t.update([tcp(1000, "203.0.113.10", rx=900_000)], 300.0, set())
        self.assertEqual(active[0].rx_rate, 0.0)     # after a suspend, no fake spike

    def test_app_found_a_moment_later(self):
        t = Tracker()
        active, _ = t.update([tcp(1000, "203.0.113.10", proc=None)], 0.0, set())
        self.assertIsNone(active[0].pid)
        active, _ = t.update([tcp(1000, "203.0.113.10", proc=("firefox", 7))], 1.0, set())
        self.assertEqual((active[0].pid, active[0].proc), (7, "firefox"))

    def test_peer_is_own_address(self):
        active, _ = Tracker().update([tcp(1000, "192.168.1.20", peer_port=8080)], 0.0, set())
        self.assertEqual(active[0].scope, "pc")

    def test_duplicate_lines_count_once(self):
        active, _ = Tracker().update([tcp(1000, "203.0.113.10"), tcp(1000, "203.0.113.10")], 0.0, set())
        self.assertEqual(len(active), 1)


class ListeningTests(unittest.TestCase):
    def test_from_fixture(self):
        socks = [s for s in parse(SS_ALL) if s.state in ("LISTEN", "UNCONN")]
        found = listening.listeners(socks, services.known_ports(), (32768, 60999))
        rows = [(i.proc, i.port, i.proto_text, i.scope, i.addr_text) for i in found]
        self.assertEqual(rows, [
            ("python3", 8080, "TCP", "net", "all (::, 0.0.0.0)"),
            ("spotify", 57621, "TCP + UDP", "net", "all (0.0.0.0)"),
            ("steam", 5353, "UDP", "net", "224.0.0.251"),
            ("steam", 27036, "TCP + UDP", "net", "all (0.0.0.0)"),
            (None, 22, "TCP", "net", "all (0.0.0.0)"),
            (None, 546, "UDP", "net", "fe80::1"),
            ("n8n task-runner", 5679, "TCP", "pc", "127.0.0.1"),
            (None, 53, "TCP + UDP", "pc", "127.0.0.53"),
            (None, 631, "TCP", "pc", "::1, 127.0.0.1"),
            (None, 11434, "TCP", "pc", "127.0.0.1"),
        ])

    def test_port_range_file(self):
        self.assertEqual(listening.port_range("/nonexistent"), listening.DEFAULT_PORT_RANGE)
        low, high = listening.port_range()
        self.assertLess(low, high)


class ServiceTests(unittest.TestCase):
    def test_names(self):
        self.assertEqual(services.service_name("tcp", 443), "HTTPS")
        self.assertEqual(services.service_name("udp", 443), "QUIC")
        self.assertEqual(services.service_name("udp", 53), "DNS")
        self.assertEqual(services.service_name("tcp", 27040), "Steam")
        self.assertEqual(services.service_name("tcp", 0), "")
        self.assertEqual(services.service_name("tcp", 65000), "")

    def test_purpose(self):
        self.assertIn("Spotify Connect", services.purpose("udp", 57621))
        self.assertEqual(services.purpose("tcp", 8080), "HTTP")
        self.assertEqual(services.purpose("tcp", 64999), "—")
        self.assertIn(57621, services.known_ports())
