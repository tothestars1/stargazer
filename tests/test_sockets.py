import subprocess
import unittest

from stargazer import sockets
from stargazer.sockets import Proc, parse, parse_line, pick_proc, scope_of, split_endpoint

from .fixtures import SS_ALL


class EndpointTests(unittest.TestCase):
    def test_shapes(self):
        self.assertEqual(split_endpoint("203.0.113.10:443"), ("203.0.113.10", 443))
        self.assertEqual(split_endpoint("[2001:db8::20]:39170"), ("2001:db8::20", 39170))
        self.assertEqual(split_endpoint("127.0.0.53%lo:53"), ("127.0.0.53", 53))
        self.assertEqual(split_endpoint("[fe80::1]%wlan0:546"), ("fe80::1", 546))
        self.assertEqual(split_endpoint("192.168.1.20%wlan0:68"), ("192.168.1.20", 68))
        self.assertEqual(split_endpoint("*:27036"), ("*", 27036))
        self.assertEqual(split_endpoint("0.0.0.0:*"), ("0.0.0.0", 0))
        self.assertEqual(split_endpoint("[::]:*"), ("::", 0))

    def test_ipv4_seen_through_ipv6(self):
        self.assertEqual(split_endpoint("[::ffff:203.0.113.50]:61000"), ("203.0.113.50", 61000))
        self.assertEqual(sockets.normalize_ip("2001:db8::1"), "2001:db8::1")


class ParseTests(unittest.TestCase):
    def setUp(self):
        self.socks = parse(SS_ALL)

    def test_every_line_parses(self):
        self.assertEqual(len(self.socks), len(SS_ALL.strip().splitlines()))

    def test_tcp_with_counters(self):
        s = self.socks[0]
        self.assertEqual((s.proto, s.state, s.local_ip, s.local_port), ("tcp", "ESTAB", "192.168.1.20", 53772))
        self.assertEqual((s.peer_ip, s.peer_port), ("203.0.113.10", 443))
        self.assertEqual(s.procs, [Proc("firefox", 4242)])
        self.assertEqual((s.rx, s.tx), (5121, 452))

    def test_udp_has_no_counters(self):
        s = self.socks[2]
        self.assertEqual(s.proto, "udp")
        self.assertIsNone(s.rx)
        self.assertIsNone(s.tx)

    def test_socket_without_app_belongs_to_another_user(self):
        s = self.socks[3]
        self.assertEqual(s.procs, [])
        self.assertEqual((s.local_ip, s.peer_ip, s.peer_port), ("192.168.1.20", "192.168.1.1", 67))

    def test_app_name_with_a_space(self):
        self.assertEqual(self.socks[4].procs, [Proc("n8n task-runner", 6657)])

    def test_sent_falls_back_to_acked(self):
        self.assertEqual((self.socks[4].rx, self.socks[4].tx), (300, 90))

    def test_wildcard_peer_means_not_connected(self):
        s = self.socks[10]
        self.assertEqual((s.state, s.local_ip, s.local_port, s.peer_ip, s.peer_port), ("UNCONN", "*", 27036, "", 0))

    def test_listen_has_no_counters(self):
        s = next(s for s in self.socks if s.state == "LISTEN" and s.local_port == 57621)
        self.assertIsNone(s.rx)

    def test_several_owners(self):
        s = self.socks[9]
        self.assertEqual([p.name for p in s.procs], ["wineserver", "WoW.exe"])
        self.assertEqual(pick_proc(s.procs).name, "WoW.exe")
        self.assertEqual(pick_proc([Proc("wineserver", 1)]).name, "wineserver")
        self.assertIsNone(pick_proc([]))

    def test_counters_missing_while_zero(self):
        s = parse_line("tcp ESTAB 0 0 192.168.1.20:1 203.0.113.1:443 users:((\"x\",pid=1,fd=2)) cubic")
        self.assertEqual((s.rx, s.tx), (0, 0))

    def test_junk_is_skipped(self):
        self.assertIsNone(parse_line(""))
        self.assertIsNone(parse_line("Netid State Recv-Q"))
        self.assertIsNone(parse_line("u_str ESTAB 0 0 * 1 * 2"))


class ScopeTests(unittest.TestCase):
    def test_scopes(self):
        for ip in ("127.0.0.1", "::1", "0.0.0.0", "::", "*"):
            self.assertEqual(scope_of(ip), "pc", ip)
        for ip in ("192.168.1.1", "10.1.2.3", "172.20.0.1", "fe80::1", "fd00::5", "224.0.0.251",
                   "239.255.255.250", "100.100.1.1", "169.254.3.4", "ff02::fb"):
            self.assertEqual(scope_of(ip), "lan", ip)
        for ip in ("203.0.113.10", "2001:db8:1::5", "198.51.100.7", "1.1.1.1"):
            self.assertEqual(scope_of(ip), "internet", ip)
        self.assertEqual(scope_of("not an ip"), "internet")


class RunTests(unittest.TestCase):
    def test_runs_without_a_shell_and_parses(self):
        calls = []

        def runner(argv, **kw):
            calls.append((argv, kw))
            return subprocess.CompletedProcess(argv, 0, SS_ALL, "")

        socks = sockets.run_ss(sockets.ALL_ARGS, runner=runner)
        self.assertEqual(len(socks), len(SS_ALL.strip().splitlines()))
        argv, kw = calls[0]
        self.assertEqual(argv[0], "ss")
        self.assertNotIn("shell", kw)
        self.assertEqual(kw["env"]["LC_ALL"], "C")

    def test_errors(self):
        def missing(argv, **kw):
            raise FileNotFoundError(argv[0])

        def failing(argv, **kw):
            return subprocess.CompletedProcess(argv, 1, "", "ss: bad option\n")

        with self.assertRaisesRegex(sockets.SsError, "iproute2"):
            sockets.run_ss(("-t",), runner=missing)
        with self.assertRaisesRegex(sockets.SsError, "bad option"):
            sockets.run_ss(("-t",), runner=failing)
